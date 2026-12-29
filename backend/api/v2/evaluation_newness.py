"""Is an inspected photo a photo the model already knew, saved again? (evaluation_sheets.py)

A file hash changes when a picture is saved again; its pixels do not. Two pixel hashes are compared, because each known
side stores its own kind:

* ``file``: ``pixelSha256`` of imported photos (duplicate_labels.pixel_digest), for training, validation, test and
  reserved comparison photos;
* ``shown``: ``pixels`` of an inspected photo (inspection_evidence.pixel_identity), for the inspections themselves.

Both are stored for every picture when it is inspected, in a store of the project (``v2/photo-pixels.sqlite``), and the
sheet compares only what is stored there. Nothing depends on what the server happens to have in memory. The line stores
them after its answer (``note``), read by a process of its own (photo_identity.py); a file of its own keeps that write
away from the decision ledger the line writes.

A picture inspected before this store existed is read once from the original the server kept (the inspection folder, or
the line photo kept for a reviewer) and stored (``catch_up``). Until that is done the sheet holds. A picture of which
nothing was kept stays without pixels for good: it is counted, and it does not carry a conclusion.

A picture whose inspection cannot be opened is not one of those: its pixels exist and nobody could read them. It is on
record as such (``unopened``) and looked for again at every computation. While one from before the criterion was fixed is
missing, any later photo could be the same picture in another file, so none counts as compared and the sheet holds.

Only the exact file that was judged is read (its hash must match the record). A photo that was compressed again, resized
or turned has other pixels and is not recognized.
"""
from __future__ import annotations

import hashlib
import json
import logging
import queue
import re
import sqlite3
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import closing, contextmanager
from pathlib import Path

from backend.kept_line_photos import kept_photo, which_kept
from . import decision_records, duplicate_labels, inspection, inspection_writes, model_manifests, store
from .errors import ApiV2Error
from .photo_identity import Helper, identities

FILE = "photo-pixels.sqlite"
WAIT_SECONDS = 10.
"""How long one request waits for originals that were never read. The reading goes on without the request."""
WORKERS = 4
BATCH = 64
QUEUE = 16
"""Line photos waiting to be read. When the line is faster than the reader, a photo beyond this is left out: it then
counts as a photo that cannot be compared, unless its original was kept."""


@contextmanager
def _open(project, *, timeout=15, shutdown=None):
    directory = store.v2_dir(project)
    if shutdown is not None and shutdown.is_set():
        raise inspection_writes.InspectionStopped
    with closing(sqlite3.connect(directory / FILE, timeout=timeout)) as db, db:
        if shutdown is not None:
            # Wait for both readers and writers here, before any change, not at commit.
            # A busy store can free up after the service's shutdown deadline.
            db.execute("begin exclusive")
            if shutdown.is_set():
                raise inspection_writes.InspectionStopped
        db.execute("create table if not exists photos(digest text primary key, file text, shown text)")
        db.execute("create table if not exists unopened(digest text primary key)")
        yield db
        if shutdown is not None and shutdown.is_set():
            db.rollback()


def put(project, rows, *, timeout=15, shutdown=None):
    """Store ``{file hash: (file, shown)}``. A value that is known is never replaced by one that is not."""
    with _open(project, timeout=timeout, shutdown=shutdown) as db:
        db.executemany("""insert into photos values(?,?,?) on conflict(digest) do update set
            file=coalesce(excluded.file,file), shown=coalesce(excluded.shown,shown)""",
                       [(digest, *found) for digest, found in rows.items()])


def stored(project):
    """{file hash: (file, shown)} of every picture of the project that was read. Either value may be None."""
    if not (store.v2_dir(project) / FILE).is_file():
        return {}
    try:
        with _open(project) as db:
            return {digest: (file, shown) for digest, file, shown in db.execute("select digest, file, shown from photos")}
    except sqlite3.DatabaseError as exc:
        raise ApiV2Error(409, "photo_pixels_unavailable",
                         "사진 대조 기록을 읽을 수 없어 평가표를 계산하지 못했습니다. 관리자에게 백업 확인을 요청하십시오.") from exc


def unopened(project):
    """The file hashes whose inspection could not be opened when they were looked for. One that was read since is in
    ``stored`` as well. Kept in the store: deleting the inspection afterwards does not make its photos known."""
    if not (store.v2_dir(project) / FILE).is_file():
        return set()
    with _open(project) as db:
        return {digest for digest, in db.execute("select digest from unopened")}


def keep(project, data, read=identities, *, writes=None):
    """Store the pixels of a picture that is being inspected. An inspection never fails because of it: without them the
    photo counts as one that cannot be compared."""
    try:
        if found := read(data):
            rows = {hashlib.sha256(data).hexdigest(): found}
            if writes is None:
                put(project, rows, timeout=0)
            else:
                # Decode outside admission. A late result cannot start a write after shutdown.
                with writes.store("line-photo-pixels"):
                    put(project, rows, shutdown=writes.shutdown)
    except inspection_writes.InspectionStopped:
        return
    except Exception:  # noqa: BLE001
        logging.exception("Storing the pixels of an inspected photo failed")


# ---------------------------------------------------------------- line photos: after the answer

# SimpleQueue.put never blocks. Claim a slot with one atomic pop, so a full queue costs
# neither a wait on the consumer nor even a log write on the line thread.
_readers = {}
_reader_guard = threading.Lock()


class _Reader(threading.Thread):
    def __init__(self, app):
        super().__init__(name="line-photo-pixels", daemon=True)
        self.root = Path(app.state.project_dir).resolve()
        self.writes = app.state.inspection_writes
        self.waiting = queue.SimpleQueue()
        self.slots = deque(range(QUEUE))
        self.helper = Helper()

    def run(self):
        try:
            while not self.writes.shutdown.is_set():
                # The inspection loops may be stopped together before service teardown
                # sends our wake-up. An idle reader must observe that signal too.
                try:
                    entry = self.waiting.get(timeout=.5)
                except queue.Empty:
                    continue
                if entry is None or self.writes.shutdown.is_set():
                    break
                if isinstance(entry, threading.Event):
                    entry.set()
                    continue
                slot, project, data = entry
                self.slots.append(slot)
                keep(project, data, self.helper.identities, writes=self.writes)
                del data, entry
        finally:
            self.helper.close()


def start_reader(app):
    """One queue per running service. A later start never inherits a stopped reader's photos."""
    reader = _Reader(app)
    reader.start()
    decision_records.background(app, reader)
    app.state.pixel_reader = reader
    with _reader_guard:
        _readers[reader.root] = reader


def stop_reader(app):
    """The inspection write gate is closed. Wake the reader for the service's thread join."""
    reader = getattr(app.state, "pixel_reader", None)
    if reader is not None:
        with _reader_guard:
            if _readers.get(reader.root) is reader:
                del _readers[reader.root]
        reader.waiting.put_nowait(None)
        reader.helper.stop()
        app.state.pixel_reader = None


def note(project, data):
    """Hand a committed line photo over without waiting. A skipped photo stays unverified."""
    # Project paths already come from the resolved service root. No file access or lock here.
    reader = _readers.get(Path(project["project_dir"]).parent)
    if reader is None or reader.writes.shutdown.is_set():
        return
    try:
        slot = reader.slots.pop()
    except IndexError:
        return
    reader.waiting.put_nowait((slot, {"project_dir": project["project_dir"]}, data))


def drain():
    """Wait for existing work only while its service is running (tests and measurements only)."""
    for reader in _readers.copy().values():
        done = threading.Event()
        reader.waiting.put_nowait(done)
        while not reader.writes.shutdown.is_set() and reader.is_alive() and not done.wait(.1):
            pass


# ---------------------------------------------------------------- originals that were never read

def _is_run(run):
    return isinstance(run, str) and re.fullmatch("[a-f0-9]{32}", run) is not None


def _run_folder(project, item):
    run = item.get("runId")
    if not _is_run(run):
        return None
    root = inspection.home(project) / run
    return None if root.is_symlink() or not (root / "run.sqlite").is_file() else root


def _read(path):
    try:
        return None if path.is_symlink() else path.read_bytes()
    except OSError:
        return None


def _run_pixels(root, items):
    """{file hash: pixels} as the inspection stored them with its records."""
    wanted = {item.get("rowId"): item["photoHash"] for item in items}
    with inspection.connection(root) as db:
        if not db.execute("select 1 from sqlite_master where name='evidence'").fetchone():
            return {}
        return {wanted[pid]: pixels for pid, pixels in db.execute(
            "select pid, json_extract(details,'$.pixels') from evidence") if pixels and pid in wanted}


def _kept_line_photos(directory, items):
    """The common reader also sees originals stored outside the ledger and those still being written."""
    with decision_records.connection(directory) as db:
        return which_kept(db, {item["photoHash"] for item in items})


def _line_originals(directory, digests):
    with decision_records.connection(directory) as db:
        return {digest: kept_photo(db, digest) for digest in digests}


def _catch_up(project, items, extra):
    """Read every original the server keeps of ``items``, in their order, and store what it shows. What was not kept is
    stored without pixels, so that it is not looked for again. What could not be read because its inspection cannot be
    opened, or is not there although nobody deleted it, is noted in ``unopened`` instead."""
    directory = store.v2_dir(project)
    deleted = inspection.deleted_run_ids(store.read_state(project))
    roots, runs, closed = {}, {}, set()
    for item in items:
        run = item.get("runId")
        if run not in roots:
            roots[run] = _run_folder(project, item)
            if roots[run] is None and _is_run(run) and run not in deleted:
                closed.add(run)
        if roots[run] is not None:
            runs.setdefault(roots[run], []).append(item)
    shown = {}
    for root, rows in runs.items():
        try:
            shown.update(_run_pixels(root, rows))
        except (sqlite3.Error, *decision_records.ODD):
            closed.add(root.name)  # the other inspections are still read
            logging.warning("The inspection %s could not be read for the evaluation sheet", root.name, exc_info=True)

    with _open(project) as db:
        noted = {key for key, in db.execute(
            "select digest from unopened where digest in (select value from json_each(?))",
            (json.dumps([item["photoHash"] for item in items]),))}
    shut = noted | {item["photoHash"] for item in items if item.get("runId") in closed}
    if shut - noted:
        with _open(project) as db:
            db.executemany("insert or ignore into unopened values(?)", [(digest,) for digest in shut - noted])

    def work(entry, kept):
        digest, item = entry
        if isinstance(item, Path):
            data = _read(item)
        elif (root := roots[item.get("runId")]) is not None:
            data = _read(root / str(item["rowId"])) if type(item.get("rowId")) is int else None
        else:
            data = kept.get(digest)
        found = identities(data) if data and hashlib.sha256(data).hexdigest() == digest else None
        return digest, found or (None, shown.get(digest))

    originals = _kept_line_photos(directory, items)
    entries, lost = [*extra.items()], {}
    for item in items:
        digest = item["photoHash"]
        if roots[item.get("runId")] is not None or digest in originals:
            entries.append((digest, item))
        elif digest not in shut:
            lost[digest] = None, None
    put(project, lost)
    with ThreadPoolExecutor(WORKERS, thread_name_prefix="photo-pixels") as pool:
        for at in range(0, len(entries), BATCH):
            batch = entries[at:at + BATCH]
            wanted = [digest for digest, item in batch
                      if not isinstance(item, Path) and roots[item.get("runId")] is None]
            kept = _line_originals(directory, wanted) if wanted else {}
            put(project, {digest: found for digest, found in pool.map(lambda entry: work(entry, kept), batch)
                          if any(found) or digest not in shut})


_running = {}
_running_guard = threading.Lock()
_background = ThreadPoolExecutor(1, thread_name_prefix="photo-pixels-catch-up")


def catch_up(project, items, extra=None):
    """Have the originals of ``items`` read (one record per file hash) and wait a while for it. ``extra`` names files
    by hash. The work of a project runs once, whoever asks, and goes on after the wait."""
    key = str(store.v2_dir(project))
    with _running_guard:
        job = _running.get(key)
        if job is None or job.done():
            if job is not None and job.exception():
                logging.error("Reading kept originals failed", exc_info=job.exception())
            job = _running[key] = _background.submit(_catch_up, dict(project), items, extra or {})
    wait([job], WAIT_SECONDS)


# ---------------------------------------------------------------- the comparison

def known_pixels(project, state, model, hashes, pixels):
    """{``file``} of the photos behind ``hashes``, and for how many of them it is known."""
    try:
        frozen = list(model_manifests.model_state(project, model)["photos"].values())
    except (ApiV2Error, OSError, ValueError):
        frozen = []
    # A photo imported before pixel hashes were kept got its hash later, in the project and not in the manifest.
    known = {}
    for photo in [*frozen, *(state.get("photos") or {}).values()]:
        if photo.get("sha256") in hashes and (picture := duplicate_labels.picture(state, photo)):
            known[photo["sha256"]] = picture
    for digest in set(state.get("fieldHoldout") or {}) & hashes - known.keys():
        if (pixels.get(digest) or (None,))[0]:
            known[digest] = pixels[digest][0]
    return set(known.values()), len(known)


def _reserved(project, state, pixels):
    """Files of the reserved comparison photos that were not read yet."""
    root = store.v2_dir(project) / "field-holdout"
    return {digest: root / digest for digest in state.get("fieldHoldout") or {}
            if digest not in pixels and re.fullmatch("[0-9a-f]{64}", digest)}


def sheet_pixels(project, digests, note=None):
    """Read just the requested files. Mark the pixel store while the same
    read transaction still holds both answers, including an earlier catch-up."""
    if not (store.v2_dir(project) / FILE).is_file():
        if note:
            note()
        return {}, set()
    try:
        with _open(project) as db:
            keys = json.dumps(list(digests))
            db.execute("begin")
            found = {digest: (file, shown) for digest, file, shown in db.execute(
                "select digest,file,shown from photos where digest in (select value from json_each(?))", (keys,))}
            shut = {digest for digest, in db.execute(
                "select digest from unopened where digest in (select value from json_each(?))", (keys,))}
            if note:
                note()
            return found, shut - found.keys()
    except sqlite3.DatabaseError as exc:
        raise ApiV2Error(409, "photo_pixels_unavailable",
                         "사진 대조 기록을 읽을 수 없어 평가표를 계산하지 못했습니다. 관리자에게 백업 확인을 요청하십시오.") from exc


def compare(project, state, model, hashes, seen, first, rest, note_pixels=None):
    """What the stored pixels say. ``seen`` are the records from before the criterion was fixed; ``first`` those whose
    comparison matters most (they are read first), ``rest`` every other record.

    Returns ``copies`` ({file hash: "training" or "before_fixed"}) and ``same`` ({file hash: the first file hash with
    the same pixels}) over all of them, ``compared`` (the file hashes with both values) and the counts of the sheet.
    ``gaps``, one record for each photo of ``seen`` whose inspection cannot be opened: while there is one, ``compared``
    is empty, because every other photo could be that picture in another file."""
    wanted = {item.get("photoHash") for item in [*first, *seen, *rest]}
    wanted.update(state.get("fieldHoldout") or {})
    pixels, shut = sheet_pixels(project, wanted, note_pixels)
    missing = {}
    for item in [*first, *seen, *rest]:
        digest = item.get("photoHash")
        if digest and digest not in pixels:
            missing.setdefault(digest, item)
    reserved = _reserved(project, state, pixels)
    if missing or reserved:
        catch_up(project, list(missing.values()), reserved)
        pixels, shut = sheet_pixels(project, wanted, note_pixels)
    unread = sum(digest not in pixels for digest in [*(missing.keys() - shut), *reserved])
    gaps = {item["photoHash"]: item for item in reversed(seen) if item.get("photoHash") in shut}
    trained, with_pixels = known_pixels(project, state, model, hashes, pixels)
    earlier = {item["photoHash"] for item in seen if item.get("photoHash")}
    earlier_shown = {pixels[digest][1] for digest in earlier if digest in pixels} - {None}
    copies, same, owner = {}, {}, {}
    for item in [*seen, *first, *rest]:
        digest = item.get("photoHash")
        if not digest or digest in same or digest not in pixels:
            continue
        file, shown = pixels[digest]
        if file in trained and digest not in hashes:
            copies[digest] = "training"
        elif shown in earlier_shown and digest not in earlier:
            copies[digest] = "before_fixed"
        same[digest] = owner.setdefault(shown, digest) if shown else digest
    compared = {digest for digest in same if None not in pixels[digest]} if not gaps else set()
    return copies, same, compared, dict(
        knownPhotos=len(hashes), knownWithPixels=with_pixels, unread=unread, gaps=list(gaps.values()),
        earlierPhotos=len(earlier),
        earlierWithPixels=sum(bool((pixels.get(digest) or (None, None))[1]) for digest in earlier))
