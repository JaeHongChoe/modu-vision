"""Proof that one opened model may judge photo after photo.

A graph can keep state between two runs, and its answer would then depend on the photos before. Folder and live
inspections keep one session for many photos only after a check of this model in this environment: up to ``LIMIT``
evaluation photos, judged twice in one session and once more with a fresh session for each. Every answer must be
exactly equal. Without that proof, and after any difference, every photo gets a fresh session. A line request always
does, and so does every photo of an anomaly model.

The proof needs at least one defect photo and one good photo that were really decoded: a check that compared nothing, or
only good photos, says nothing about the rejects. It names the photos it used and falls when one of them changes.
"""
from contextlib import contextmanager
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import sqlite3
import threading
from datetime import datetime, timezone

from backend.engine import inspection_session, model_files
from . import acceleration, model_binding

LIMIT = 100
GOODS = 10  # places kept for good photos when the defects alone would fill the limit
# Each is looked at by itself: a store of an earlier version has only a part of them.
COLUMNS = {"defects": "integer not null default 0", "goods": "integer not null default 0", "pictures": "text"}
_one = threading.Lock()
_checking = set()
log = logging.getLogger(__name__)


def _environment(root):
    record = inspection_session.read_record(root)
    applied = record["runtime"] if record and inspection_session.record_problem(root, record) is None else None
    return hashlib.sha256(json.dumps([inspection_session.versions(), inspection_session.reference_device(), applied],
                                     sort_keys=True).encode()).hexdigest()


@contextmanager
def _db(project):
    with acceleration._db(project) as db:
        db.execute("""create table if not exists session_reuse(model text, digest text, environment text, photos integer,
                      differing integer, at text, primary key(model,digest,environment))""")
        present = {row[1] for row in db.execute("pragma table_info(session_reuse)")}
        for name, kind in COLUMNS.items():
            if name not in present:
                try:
                    db.execute(f"alter table session_reuse add column {name} {kind}")
                except sqlite3.OperationalError:  # another process added it first
                    if name not in {row[1] for row in db.execute("pragma table_info(session_reuse)")}:
                        raise
        yield db


def _find(project, model_id, digest):
    if digest is None:
        return None
    environment = _environment(model_binding.folder(project, model_id))
    with _db(project) as db:
        row = db.execute("""select photos,differing,at,defects,goods,pictures from session_reuse
                            where model=? and digest=? and environment=?""", (model_id, digest, environment)).fetchone()
    return row and dict(photos=row[0], differing=row[1], at=row[2], defects=row[3], goods=row[4],
                        pictures=json.loads(row[5] or "[]"))


def _holds(project, found):
    """A proof made with a defect and a good photo, none of which has changed since."""
    if not found or found["differing"] or not (found["defects"] and found["goods"]):
        return False
    try:
        return bool(found["pictures"]) and all(
            model_files.file_digest(Path(project["project_dir"]) / name) == digest for name, digest in found["pictures"])
    except OSError:
        return False


def proven(project, model_id, digest):
    return _holds(project, _find(project, model_id, digest))


def state(project, model_id):
    """For the model's card. The digest is the recorded one: a card never reads the model files."""
    if project["task"] == "anomaly":
        return dict(state="always_fresh")
    from . import store
    recorded = model_binding.recorded(store.metadata(project)[0], model_id)
    found = _find(project, model_id, recorded and recorded["digest"])
    if found is None:
        return dict(state="checking" if (project["id"], model_id) in _checking else "unchecked")
    return dict(state="differs" if found["differing"] else "reused" if _holds(project, found) else "insufficient",
                photos=found["photos"], differing=found["differing"], defects=found["defects"], goods=found["goods"],
                checkedAt=found["at"])


def _answer(project, runtime, data):
    """Everything the engine says about one photo, before any rule is applied to it. An error is an answer too."""
    import numpy as np
    from PIL import Image, ImageOps
    from backend.engine.patch_runtime import Runtime
    try:
        if isinstance(runtime, Runtime):
            return repr(runtime.predict(io.BytesIO(data), overlay=False))
        with Image.open(io.BytesIO(data)) as opened:
            image = Image.fromarray(np.array(ImageOps.exif_transpose(opened).convert("RGB")))
        if project["task"] == "segmentation":
            mask, confidence = runtime.run(image)
            return hashlib.sha256(np.asarray(mask).tobytes() + np.asarray(confidence).tobytes()).hexdigest()
        if project["task"] == "detection":
            return repr((runtime.predict(image, minimum_score=.05), runtime.overflow_score))
        return repr(runtime.predict(image))
    except Exception as exc:  # engines raise several unrelated types
        return "failed: " + type(exc).__name__


def _spread(ids, count):
    return ids if len(ids) <= count else [ids[index * len(ids) // count] for index in range(count)]


def _chosen(kinds):
    """Up to ``LIMIT`` photos, defects first: the only defect is never the one that is left out."""
    defects, goods, unknown = (sorted(pid for pid, kind in kinds.items() if kind is wanted) for wanted in (True, False, None))
    taken = _spread(defects, LIMIT - min(GOODS, len(goods)))
    taken = taken + _spread(goods, LIMIT - len(taken))
    return taken + _spread(unknown, LIMIT - len(taken))


def check(project, model_id):
    """Judge the evaluation photos and record the outcome. Returns whether sessions may be reused, None if unknown."""
    from . import inspection, store
    files = model_binding.load(project, model_id)
    if files.digest is None:
        return None
    environment = _environment(files.root)
    _, photos = acceleration._photos(project, model_id)
    with model_files.using(files):
        kept = inspection.open_runtime(project, model_id)
    if not hasattr(kept, "load_files"):
        return None  # an older model format without a portable graph: its engine opens the file for every photo
    model_files.bind(kept, files)
    normal = acceleration._normal(kept, dict(store.metadata(project)[0], photos={}))
    kinds = {pid: acceleration.is_defect(project, photo, normal) for pid, photo in photos.items()}
    chosen = [(pid, data) for pid in _chosen(kinds) if (data := acceleration._read(project, photos[pid])) is not None]
    pictures = [data for _, data in chosen]
    first, second = ([_answer(project, kept, data) for data in pictures] for _ in range(2))
    differing = compared = defects = goods = 0
    used = []
    for (pid, data), once, again in zip(chosen, first, second, strict=True):
        with model_files.using(files):
            alone = model_files.bind(inspection.open_runtime(project, model_id), files)
        fresh = _answer(project, alone, data)
        if not once == again == fresh:
            differing += 1
        elif once.startswith("failed: "):
            continue  # not decoded or not judged: nothing was compared
        compared += 1
        located = acceleration._located(project, photos[pid])
        if located and located[1] == data:
            # Only a photo whose file can be looked at again supports the proof.
            used.append((os.path.relpath(located[0], project["project_dir"]), hashlib.sha256(data).hexdigest()))
            defects += kinds[pid] is True
            goods += kinds[pid] is False
    if _environment(files.root) != environment:
        return None  # accelerated inspection was applied or released meanwhile
    with _db(project) as db:
        db.execute("""insert or replace into session_reuse(model,digest,environment,photos,differing,at,defects,goods,pictures)
                      values(?,?,?,?,?,?,?,?,?)""",
                   (model_id, files.digest, environment, compared, differing, datetime.now(timezone.utc).isoformat(),
                    defects, goods, json.dumps(used)))
        db.commit()
    if differing:
        log.warning("Model %s answered %d of %d photos differently in a kept session; every photo gets a fresh one",
                    model_id, differing, len(pictures))
    return bool(defects and goods) and not differing


def schedule(project, model_id):
    """Check in the background, one model at a time. Until it is done every photo gets a fresh session."""
    key = (project["id"], model_id)
    if project["task"] not in ("classification", "detection", "segmentation") or key in _checking:
        return None

    def run():
        try:
            with _one:
                check(project, model_id)
        except Exception:
            log.warning("Session reuse of model %s could not be checked", model_id, exc_info=True)
        finally:
            _checking.discard(key)

    _checking.add(key)
    # Never waited for at shutdown: a check that did not finish has recorded nothing.
    thread = threading.Thread(target=run, name="session-reuse", daemon=True)
    thread.start()
    return thread
