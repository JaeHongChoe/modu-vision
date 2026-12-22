"""Whether a stored evaluation measured the same pictures that inspection judges.

Inspection turns every photo upright (EXIF orientation) before a model sees it. Until this rule was applied everywhere,
the evaluation of a whole-photo classification model read the photo as stored. For a photo that carries an orientation
other than normal, such an evaluation and its validation scores describe a different picture from the one inspection
judges, so they must not let a photo pass without a person.

- An evaluation made now records ``readUpright``; the validation scores have a small receipt beside them.
- For anything without that record, the headers of the evaluation photos are read once: when the server starts, when a
  project is opened or restored, and when an older model is evaluated for the first time. The answer is kept with the
  model under ``evaluationOrientation``. No request reads photo files for this. What could not be determined is tried
  again at the next start or opening.
- ``stands`` is the only question the pass rules ask. A record that is affected, undetermined or not yet checked does
  not stand. The stored figures are never rewritten; the result says that they do not describe inspection.

Every other task was upright in training, evaluation and inspection from its first release, as were classification with
photo enhancement and the patch models, so only whole-photo classification without enhancement is examined.
"""
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from backend.engine.checkpoint_paths import trusted_job_dir

from . import store
from .errors import ApiV2Error

KEY = "evaluationOrientation"
READ = "readUpright"
PNG = b"\x89PNG\r\n\x1a\n"


def turned(path):
    """Whether the photo carries an orientation other than normal. Reads headers only."""
    from PIL import Image

    with Path(path).open("rb") as stream:
        if stream.read(len(PNG)) == PNG and not _png_may_turn(stream):
            return False
        stream.seek(0)
        with Image.open(stream) as image:
            return image.getexif().get(274, 1) in range(2, 9)


def _png_may_turn(stream):
    """Pillow decodes a whole PNG to look for its orientation. Skip that when no chunk can hold one."""
    while len(head := stream.read(8)) == 8:
        size, kind = int.from_bytes(head[:4], "big"), head[4:]
        if kind == b"IEND":
            return False
        if kind == b"eXIf":
            return True
        start = stream.tell()
        if kind in (b"iTXt", b"tEXt", b"zTXt") and stream.read(32).startswith((b"XML:com.adobe.xmp", b"Raw profile type")):
            return True
        stream.seek(start + size + 4)
    return True  # Cut short: let the image library decide.


def _folder(project, model_id):
    return trusted_job_dir(model_id, project_models_dir=project["models_dir"]) if project.get("models_dir") else None


def _applies(project, entry, root):
    return (project.get("task") == "classification" and not entry.get("enhancement")
            and not (root is not None and (root / "patch.onnx").is_file()))


def _pending(entry, root):
    """What has no record of an upright reading: (evaluation, validation scores)."""
    from backend.engine.getitune_runtime import Classifier

    evaluation = entry.get("evaluation") or entry.get("frozenResults") or entry.get("resultSummary")
    return (bool(evaluation) and not evaluation.get(READ),
            root is not None and (root / "classifier.onnx").is_file() and not Classifier.scores_read_upright(root))


def stands(project, model_id, entry=None):
    """Whether the stored evaluation and validation scores may be used as evidence of what inspection does."""
    if project.get("task") != "classification":
        return True
    try:
        entry = store.job_entry(project, model_id) if entry is None else entry
        root = _folder(project, model_id)
        if not _applies(project, entry, root) or not any(_pending(entry, root)):
            return True
    except (ApiV2Error, OSError, ValueError):
        return False
    record = entry.get(KEY) or {}
    return record.get("status") == "unaffected" and record.get("evaluatedAt") == _evaluated_at(entry)


def _evaluated_at(entry):
    return (entry.get("evaluation") or {}).get("evaluatedAt")


def _photos(project, entry):
    from . import model_manifests

    digest = entry.get("manifestDigest")
    if not digest:
        return {}
    try:
        return model_manifests.read(project, digest)["state"]["photos"]
    except (ApiV2Error, OSError, ValueError, KeyError, TypeError):
        return {}


def _examine(project, entry, root, seen):
    from . import model_manifests

    evaluation_pending, scores_pending = _pending(entry, root)
    photos = _photos(project, entry)
    wanted, unread = set(), 0
    if evaluation_pending:
        evaluation = entry.get("evaluation") or {}
        rows = evaluation.get("predictionRows")
        if isinstance(rows, list) and rows and evaluation.get("total", len(rows)) == len(rows):
            ids = [row.get("photoId") if isinstance(row, dict) else None for row in rows]
            wanted.update(pid for pid in ids if pid)
            unread += sum(not pid for pid in ids)
        else:
            cohort = {pid for pid, photo in photos.items() if photo.get("split") == evaluation.get("split")}
            wanted |= cohort
            unread += 0 if cohort else max(1, evaluation.get("total") or 0)
    if scores_pending:
        scores = json.loads((root / "validation_scores.json").read_text(encoding="utf-8"))
        cohort = {pid for pid, photo in photos.items() if photo.get("split") == "val"}
        wanted |= cohort
        # Without a frozen record it is unknown which photos these scores came from.
        unread += len(scores) if scores and not cohort else 0

    frozen = {pid: relative for relative, pid in (entry.get("photos") or {}).items()}
    source = (model_manifests.directory(project, entry["manifestDigest"]) / "photos" if entry.get("manifestDigest")
              else Path(entry["frozenSource"]) if entry.get("frozenSource") else None)
    home = Path(project["project_dir"]).resolve()

    def files(pid):
        # The frozen copy is what the evaluation read: a masked copy is already upright. Otherwise the sealed original.
        if source is not None and pid in frozen:
            yield source / frozen[pid]
        if digest := (photos.get(pid) or {}).get("sha256"):
            yield model_manifests.object_path(project, digest)

    found = 0
    for pid in wanted:
        answer = None
        try:
            for path in files(pid):
                if path.is_file() and path.resolve().is_relative_to(home):
                    if path not in seen:
                        seen[path] = turned(path)
                    answer = seen[path]
                    break
        except Exception:  # An unreadable or refused image: it cannot be determined.
            answer = None
        found += answer is True
        unread += answer is None
    return dict(status="affected" if found else "unknown" if unread else "unaffected", photos=found, unread=unread,
                evaluatedAt=_evaluated_at(entry))


def check(project, model_id, *, seen=None):
    """Read the headers of this model's evaluation photos once and keep the answer with the model."""
    entry = store.job_entry(project, model_id)
    if entry.get("kind") != "training" or entry.get("deletedAt") or project.get("task") != "classification":
        return
    root = _folder(project, model_id)
    if root is None or not _applies(project, entry, root) or not any(_pending(entry, root)):
        return
    kept = entry.get(KEY) or {}
    if kept.get("status") in ("affected", "unaffected") and kept.get("evaluatedAt") == _evaluated_at(entry):
        return
    record = _examine(project, entry, root, {} if seen is None else seen)
    if {key: kept.get(key) for key in record} == record:
        return
    with store.edit_job(project, model_id) as current:
        # An evaluation saved meanwhile is examined by its own request.
        if _evaluated_at(current) == record["evaluatedAt"]:
            current[KEY] = dict(record, checkedAt=datetime.now(timezone.utc).isoformat())


def check_project(project):
    """One pass over the project's models. Photos shared by several models are read once."""
    from . import photo_pages

    if project.get("task") != "classification":
        return
    with photo_pages.connection(project) as db:
        models = [mid for mid, in db.execute("""SELECT id FROM jobs WHERE json_extract(body,'$.kind')='training'
                                                AND json_extract(body,'$.deletedAt') IS NULL""")]
    seen = {}
    for model_id in models:
        try:
            check(project, model_id, seen=seen)
        except Exception:  # Left unchecked, so its evaluation does not stand.
            logging.getLogger(__name__).exception("Evaluation photos could not be checked for %s", model_id)


def notice(project, model_id, entry):
    """What the result says about an evaluation that does not stand, or None.

    A later complete re-evaluation measured the model upright, as inspection uses it, so the sentence is gone. The
    stored evaluation itself stays unusable for the pass rules."""
    if stands(project, model_id, entry) or any(
            isinstance(item, dict) and item.get(READ) and not item.get("partial") for item in entry.get("evaluations") or []):
        return None
    from . import model_manifests

    record = entry.get(KEY) or {}
    total = (entry.get("evaluation") or {}).get("total")
    return dict(status="affected" if record.get("status") == "affected" else "unknown", photos=record.get("photos", 0),
                unread=record.get("unread", total if type(total) is int else 0),
                canReevaluate=model_manifests.can_reevaluate(project, entry))
