"""Resumable first-access transfer of originals from the legacy editable folders."""
import contextlib
import errno
from concurrent.futures import ThreadPoolExecutor, wait
import hashlib
import json
import logging
import os
import stat
import tempfile
import threading
import time

from . import model_manifests, photo_pages, read_form, store
from .errors import ApiV2Error

BATCH = 16
_guard = threading.Lock()
_workers = {}
_copy_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="original-copy")


def marker(project):
    return store.v2_dir(project) / "originals-ready"


def checkpoint(db):
    db.execute("""CREATE TABLE IF NOT EXISTS original_transfer(
        id INTEGER PRIMARY KEY, cursor TEXT, checked INTEGER, total INTEGER, errors TEXT)""")
    row = db.execute("SELECT cursor,checked,total,errors FROM original_transfer WHERE id=1").fetchone()
    if row:
        return row[0], row[1], row[2], json.loads(row[3])
    return "", 0, db.execute("SELECT count(*) FROM photos").fetchone()[0], {}


def copy_verified(source):
    pid, stream, staged, dest = source
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
        if staged is not None:
            staged.write(chunk)
    if digest.hexdigest() != dest.name:
        return pid, None, dest, False
    if staged is None:
        return pid, None, dest, True
    staged.flush()
    os.fsync(staged.fileno())
    return pid, staged.name, dest, True


def batch(project):
    batch_started = time.monotonic()
    with contextlib.ExitStack() as opened:
        with store.project_lock(project), photo_pages.connection(project) as db:
            cursor, checked, total, errors = checkpoint(db)
            rows = db.execute("SELECT id,body FROM photos WHERE id>? ORDER BY id LIMIT ?", (cursor,BATCH)).fetchall()
            sources = []
            for pid, body in rows:
                p = json.loads(body)
                try:
                    dest = model_manifests.object_path(project, p.get("sha256") or "")
                    existing = dest.exists() or dest.is_symlink()
                    path = dest if existing else store.photo_path(project,p)
                    if path.is_symlink() or path.parent.is_symlink() or not path.resolve().is_relative_to(store.v2_dir(project)):
                        errors[pid] = "photo_integrity"
                        continue
                    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
                    if not stat.S_ISREG(os.fstat(fd).st_mode):
                        os.close(fd)
                        errors[pid] = "photo_integrity"
                        continue
                    src = opened.enter_context(os.fdopen(fd, "rb"))
                except ApiV2Error:
                    errors[pid] = "photo_integrity"
                    continue
                except OSError as exc:
                    if exc.errno not in (errno.ENOENT, errno.EACCES, errno.EISDIR, errno.ELOOP, errno.ENOTDIR):
                        raise
                    errors[pid] = "photo_integrity"
                    continue
                sources.append((pid, src, dest, existing))
        copies = []
        for pid, src, dest, existing in sources:
            staged = None
            if not existing:
                dest.parent.mkdir(parents=True, exist_ok=True)
                staged = opened.enter_context(tempfile.NamedTemporaryFile(
                    dir=store.v2_dir(project), prefix=".original-transfer-"))
            copies.append((pid, src, staged, dest))
        # All readers finish before closing their file descriptors, including on write failure.
        futures = [_copy_pool.submit(copy_verified, row) for row in copies]
        if futures:
            wait(futures)
        verified = [future.result() for future in futures]
        with store.project_lock(project), photo_pages.connection(project) as db:
            for pid, staged_path, dest, valid in verified:
                if not valid:
                    errors[pid] = "photo_integrity"
                if staged_path is None:
                    continue
                try:
                    os.link(staged_path, dest)
                except FileExistsError:
                    pass
            checked += len(rows)
            # The catalogue can grow or shrink while this worker is copying originals.
            total = checked if len(rows) < BATCH else max(checked, total)
            db.execute("INSERT OR REPLACE INTO original_transfer VALUES(1,?,?,?,?)",
                       (rows[-1][0] if rows else cursor, checked,total,json.dumps(errors)))
            db.execute("CREATE TABLE IF NOT EXISTS transfer_rate(id INTEGER PRIMARY KEY, seconds REAL)")
            db.execute("INSERT INTO transfer_rate VALUES(1,?) ON CONFLICT(id) DO UPDATE SET seconds=seconds+excluded.seconds",
                       (time.monotonic()-batch_started,))
            if len(rows) < BATCH:
                db.commit()
                marker(project).touch()
                return False
    return True


def _run(project, key):
    try:
        with model_manifests.pin(project):
            if store.is_v2_project(store.v2_dir(project).parent):
                # A process killed before publishing its verified copy leaves a named temp file.
                for abandoned in store.v2_dir(project).glob(".original-transfer-*"):
                    abandoned.unlink(missing_ok=True)
                while batch(project):
                    pass
    except Exception:
        logging.getLogger(__name__).exception("Original transfer interrupted for %s", key)
    finally:
        with _guard:
            _workers.pop(key, None)


def start(project):
    if read_form.active():
        return None
    key = marker(project)
    with _guard:
        if key.is_file():
            return None
        if key not in _workers:
            thread = threading.Thread(target=_run, args=(project,key), daemon=True, name="original-transfer")
            _workers[key] = thread
            try:
                thread.start()
            except RuntimeError:
                _workers.pop(key, None)
                raise
        return _workers[key]


def progress(project):
    done = marker(project).is_file()
    with photo_pages.connection(project) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='original_transfer'").fetchone():
            return dict(state="done" if done else "queued", checked=0, total=0, failures={}, estimatedSeconds=0 if done else None)
        _, checked, total, errors = checkpoint(db)
        rate = (db.execute("SELECT seconds FROM transfer_rate WHERE id=1").fetchone() if
                db.execute("SELECT 1 FROM sqlite_master WHERE name='transfer_rate'").fetchone() else None)
    remaining = round(max(0,total-checked)*rate[0]/checked) if checked and rate else None
    return dict(state=("partial" if errors else "done") if done else "running",
                checked=checked, total=total, failures=errors, estimatedSeconds=0 if done else remaining)
