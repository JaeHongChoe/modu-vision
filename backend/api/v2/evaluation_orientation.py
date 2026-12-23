"""Whether a model was trained and measured on the same pictures that inspection judges.

Inspection turns every photo upright (EXIF orientation) before a model sees it. Until this rule was applied everywhere,
the evaluation of a whole-photo classification model read the photo as stored. For a photo that carries an orientation
other than normal, such an evaluation and its validation scores describe a different picture from the one inspection
judges, so they must not let a photo pass without a person. The fast classifier and the earlier torch engine also
learned from the photo as stored. The fine-tuning library (GetiTune) applied the orientation in training from the first
release, so for its models only the evaluation is examined.

- An evaluation made now records ``readUpright``; the validation scores have a small receipt beside them.
- A training input staged now holds upright pixels, and its model records ``inputPixels: upright``.
- For anything without that record, the evaluation photos and, for the engines above, the training photos are read
  once: when the server starts, when a project is opened or restored, and when an older model is evaluated for the
  first time. Only a file whose content is the one recorded at training says anything (``_recorded``): a photo that was
  restored from elsewhere is no proof. The answer is kept with the model under ``evaluationOrientation``. No request
  reads photo files for this. What could not be determined is tried again at the next start or opening.
- ``stands`` is the only question the pass rules ask. A record that is affected, undetermined or not yet checked does
  not stand. The stored figures are never rewritten; the result says that they do not describe inspection. Evaluating
  again measures the model upright, so that sentence goes. What it was trained on does not change: the sentence about
  the training photos stays, and in both cases automatic pass needs a new training.
- ``required`` is the question of whoever shows figures: with an answer, the stored figures are not given as current
  anywhere. They may appear as a dated record that is named so. It is about the figures alone: a model that learned
  from turned photos and was measured upright has figures that describe inspection, and its passes are held all the same.

Every other task was upright in training, evaluation and inspection from its first release, as were classification with
photo enhancement and the patch models, so only whole-photo classification without enhancement is examined.
"""
import hashlib
import io
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from backend.engine.checkpoint_paths import trusted_job_dir

from . import store
from .errors import ApiV2Error

KEY = "evaluationOrientation"
READ = "readUpright"
PNG = b"\x89PNG\r\n\x1a\n"


class TrainingOrientation(BaseModel):
    """The model learned from turned photos as stored. This stays true until a new training."""
    status: Literal["affected", "unknown"]
    photos: int
    # Photos whose orientation could not be determined.
    unread: int


class EvaluationOrientation(BaseModel):
    """The stored evaluation read turned photos as stored, so it does not describe what inspection judges.

    `unaffected` when only the training photos are concerned, or after a complete re-evaluation."""
    status: Literal["affected", "unknown", "unaffected"]
    photos: int
    # Photos whose orientation could not be determined.
    unread: int
    canReevaluate: bool
    training: TrainingOrientation | None = None


class EvaluationRequired(BaseModel):
    """No figure of the stored evaluation is given as current. ``evaluatedAt`` dates the record that is left out."""
    status: Literal["affected", "unknown"]
    photos: int
    unread: int
    canReevaluate: bool
    evaluatedAt: str | None = None
    reevaluatedAt: str | None = None


def turned(photo):
    """Whether the photo (a path, or its bytes) carries an orientation other than normal. Reads headers only."""
    from PIL import Image

    with io.BytesIO(photo) if isinstance(photo, bytes) else Path(photo).open("rb") as stream:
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


def _learned_as_stored(entry, root):
    """Whether this model's engine read the training photos without their orientation."""
    from . import model_manifests

    if entry.get(model_manifests.PIXELS) == model_manifests.UPRIGHT or root is None:
        return False
    if (root / "best_model.pt").is_file():  # The earlier torch engine.
        return True
    path = root / "model_meta.json"
    return path.is_file() and json.loads(path.read_text(encoding="utf-8")).get("engine") == "frozen_classifier"


def _answers(project, model_id, entry):
    """(the stored evaluation stands, the training photos were seen as inspection sees them)."""
    root = _folder(project, model_id)
    if not _applies(project, entry, root):
        return True, True
    record = entry.get(KEY) or {}
    return (not any(_pending(entry, root))
            or record.get("status") == "unaffected" and record.get("evaluatedAt") == _evaluated_at(entry),
            not _learned_as_stored(entry, root) or (record.get("training") or {}).get("status") == "unaffected")


def stands(project, model_id, entry=None):
    """Whether the stored evaluation and validation scores may be used as evidence of what inspection does."""
    if project.get("task") != "classification":
        return True
    try:
        return all(_answers(project, model_id, store.job_entry(project, model_id) if entry is None else entry))
    except (ApiV2Error, OSError, ValueError):
        return False


def _evaluated_at(entry):
    return (entry.get("evaluation") or {}).get("evaluatedAt")


def _manifest(project, entry):
    """(the frozen state, whether the training input was staged upright), as sealed by the digest of the record."""
    from . import model_manifests

    digest = entry.get("manifestDigest")
    if not digest:
        return {}, False
    try:
        manifest = model_manifests.read(project, digest)
        return manifest["state"], manifest.get(model_manifests.PIXELS) == model_manifests.UPRIGHT
    except (ApiV2Error, OSError, ValueError, KeyError, TypeError):
        return {}, False


def _recorded(data, digest, path, original, region, upright):
    """Whether ``data`` is what training kept of the photo with this content: the photo itself, or the copy that was
    staged for it. Such a copy is upright, painted with a masked region or made for a photo with an orientation, and
    is compared with the original picture for picture. A copy is accepted only from a training that made copies:
    before (without ``inputPixels: upright`` and without a mask) an upright file is not what the model was given."""
    from . import inspection_region, region_geometry

    if not digest:
        return False
    if hashlib.sha256(data).hexdigest() == digest:
        return True
    if path == original or not (upright or region and region_geometry.has_mask(region)):
        return False
    source = original.read_bytes()
    return (hashlib.sha256(source).hexdigest() == digest
            and inspection_region.placed(io.BytesIO(source), io.BytesIO(data), region))


def _examine(project, entry, root, seen):
    from . import inspection_region, model_manifests

    evaluation_pending, scores_pending = _pending(entry, root)
    frozen_state, upright = _manifest(project, entry)
    photos, region = frozen_state.get("photos") or {}, frozen_state.get(inspection_region.APPLIED)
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

    def counted(wanted, unread):
        found = 0
        for pid in wanted:
            answer = None
            digest = (photos.get(pid) or {}).get("sha256")
            try:
                for path in files(pid):
                    if path.is_file() and path.resolve().is_relative_to(home):
                        key = path, digest
                        if key not in seen:
                            data = path.read_bytes()
                            original = model_manifests.object_path(project, digest) if digest else path
                            seen[key] = turned(data) if _recorded(data, digest, path, original, region, upright) else None
                        answer = seen[key]
                        break
            except Exception:  # An unreadable or refused image: it cannot be determined.
                answer = None
            found += answer is True
            unread += answer is None
        return dict(status="affected" if found else "unknown" if unread else "unaffected", photos=found, unread=unread)

    record = dict(counted(wanted, unread), evaluatedAt=_evaluated_at(entry))
    if _learned_as_stored(entry, root):
        cohort = {pid for pid, photo in photos.items() if photo.get("split") == "train" and photo.get("label")}
        # Without a frozen record it is unknown which photos the model learned from.
        record["training"] = counted(cohort, 0 if cohort else _training_count(entry))
    return record


def _training_count(entry):
    return max(1, (entry.get("splitCounts") or {}).get("train") or 0)


def check(project, model_id, *, seen=None):
    """Read this model's evaluation and training photos once and keep the answer with the model."""
    entry = store.job_entry(project, model_id)
    if entry.get("kind") != "training" or entry.get("deletedAt") or project.get("task") != "classification":
        return
    root = _folder(project, model_id)
    if root is None or not _applies(project, entry, root):
        return
    kept, known = entry.get(KEY) or {}, ("affected", "unaffected")
    if ((not any(_pending(entry, root))
         or kept.get("status") in known and kept.get("evaluatedAt") == _evaluated_at(entry))
            and (not _learned_as_stored(entry, root) or (kept.get("training") or {}).get("status") in known)):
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


def required(project, model_id, entry=None):
    """None, or why the stored evaluation may not be shown as what the model does now, and whether it can be redone.

    ``reevaluatedAt`` names a later complete re-evaluation. It has figures of its own and does not make the stored ones
    current."""
    if project.get("task") != "classification":
        return None
    entry = store.job_entry(project, model_id) if entry is None else entry
    if _readable(project, model_id, entry)[0]:
        return None
    from . import model_manifests

    total = (entry.get("evaluation") or {}).get("total")
    later = [item["evaluatedAt"] for item in entry.get("evaluations") or []
             if isinstance(item, dict) and item.get(READ) and not item.get("partial") and item.get("evaluatedAt")]
    return dict(_part(entry.get(KEY) or {}, total if type(total) is int else 0),
                canReevaluate=model_manifests.can_reevaluate(project, entry), evaluatedAt=_evaluated_at(entry),
                reevaluatedAt=datetime.fromtimestamp(max(later), timezone.utc).isoformat() if later else None)


def _readable(project, model_id, entry):
    """``_answers``, or for a record that cannot be read: figures that do not stand, and nothing about the training."""
    try:
        return _answers(project, model_id, entry)
    except (ApiV2Error, OSError, ValueError):
        return False, True


def _part(record, total):
    return dict(status="affected" if record.get("status") == "affected" else "unknown",
                photos=record.get("photos", 0), unread=record.get("unread", total))


def sentence(facts):
    """Why the stored figures are not current, for a report or a message."""
    if facts["status"] == "affected":
        return f"평가 사진 중 방향 정보가 있는 {facts['photos']:,}장을 검사와 다른 방향으로 읽었습니다."
    return f"평가 사진 {facts['unread']:,}장의 방향 정보를 확인하지 못했습니다."


def notice(project, model_id, entry):
    """What the result says about a model whose evaluation or training photos were read as stored, or None.

    A later complete re-evaluation measured the model upright, as inspection uses it, so the part about the figures is
    gone (``status`` is then ``unaffected``). The stored evaluation itself stays unusable for the pass rules. The part
    about the training photos (``training``) stays with the model."""
    if project.get("task") != "classification":
        return None
    from . import model_manifests

    facts, learned = required(project, model_id, entry), _readable(project, model_id, entry)[1]
    measured = facts is None or bool(facts["reevaluatedAt"])
    if measured and learned:
        return None
    told = dict(status="unaffected", photos=0, unread=0) if measured else {
        key: facts[key] for key in ("status", "photos", "unread")}
    if not learned:
        told["training"] = _part((entry.get(KEY) or {}).get("training") or {}, _training_count(entry))
    return dict(told, canReevaluate=model_manifests.can_reevaluate(project, entry))
