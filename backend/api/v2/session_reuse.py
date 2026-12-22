"""Proof that one opened model may judge photo after photo.

A graph can keep state between two runs, and its answer would then depend on the photos before. Folder and live
inspections keep one session for many photos only after a check of this model in this environment: up to ``LIMIT``
evaluation photos, judged twice in one session and once more with a fresh session for each. Every answer must be
exactly equal. Without that proof, and after any difference, every photo gets a fresh session. A line request always
does, and so does every photo of an anomaly model.
"""
from contextlib import contextmanager
import hashlib
import io
import json
import logging
import threading
from datetime import datetime, timezone

from backend.engine import inspection_session, model_files
from . import acceleration, model_binding

LIMIT = 100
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
        yield db


def _find(project, model_id, digest):
    if digest is None:
        return None
    environment = _environment(model_binding.folder(project, model_id))
    with _db(project) as db:
        return db.execute("select photos,differing,at from session_reuse where model=? and digest=? and environment=?",
                          (model_id, digest, environment)).fetchone()


def proven(project, model_id, digest):
    row = _find(project, model_id, digest)
    return bool(row and row[0] and not row[1])


def state(project, model_id):
    """For the model's card. The digest is the recorded one: a card never reads the model files."""
    if project["task"] == "anomaly":
        return dict(state="always_fresh")
    from . import store
    recorded = model_binding.recorded(store.metadata(project)[0], model_id)
    row = _find(project, model_id, recorded and recorded["digest"])
    if row is None:
        return dict(state="checking" if (project["id"], model_id) in _checking else "unchecked")
    return dict(state="reused" if row[0] and not row[1] else "differs" if row[1] else "unchecked",
                photos=row[0], differing=row[1], checkedAt=row[2])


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


def check(project, model_id):
    """Judge the evaluation photos and record the outcome. Returns whether sessions may be reused, None if unknown."""
    from . import inspection
    files = model_binding.load(project, model_id)
    if files.digest is None:
        return None
    environment = _environment(files.root)
    _, photos = acceleration._photos(project, model_id)
    chosen = sorted(photos)
    if len(chosen) > LIMIT:
        chosen = [chosen[index * len(chosen) // LIMIT] for index in range(LIMIT)]
    pictures = [data for data in (acceleration._read(project, photos[pid]) for pid in chosen) if data is not None]
    kept = inspection.open_runtime(project, model_id)
    if not hasattr(kept, "load_files"):
        return None  # an older model format without a portable graph: its engine opens the file for every photo
    model_files.bind(kept, files)
    first, second = ([_answer(project, kept, data) for data in pictures] for _ in range(2))
    differing = 0
    for data, once, again in zip(pictures, first, second, strict=True):
        fresh = _answer(project, model_files.bind(inspection.open_runtime(project, model_id), files), data)
        differing += not once == again == fresh
    if _environment(files.root) != environment:
        return None  # accelerated inspection was applied or released meanwhile
    with _db(project) as db:
        db.execute("insert or replace into session_reuse values(?,?,?,?,?,?)",
                   (model_id, files.digest, environment, len(pictures), differing, datetime.now(timezone.utc).isoformat()))
        db.commit()
    if differing:
        log.warning("Model %s answered %d of %d photos differently in a kept session; every photo gets a fresh one",
                    model_id, differing, len(pictures))
    return bool(pictures) and not differing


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
