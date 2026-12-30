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
  once, by one background thread (``schedule``): after the server started, a project was opened or restored, or an older
  model was evaluated. Neither a start nor a request waits for it or reads photo files for it: a model can have learned
  from many thousand large photos. Only a file whose content is the one recorded at training says anything
  (``_recorded``): a photo that was restored from elsewhere is no proof. The answer is kept with the model under
  ``evaluationOrientation``. Until it is there the model passes nothing. The facts say ``checking`` only while a check of
  the project runs or waits (``checking``), and otherwise that it is not known.
- A record of a check names every stored result that it looked at (``looked``). The model passes while they are the ones that
  are stored, and while no photo was measured beyond those that are known. An earlier record is asked again.
- What could not be read although it may be readable later (a file that is away or held open) is asked again by itself:
  ``ask_again``, from the loop that follows the project, after a minute and then less and less often.
- What was read is kept per photo (``_Looks``) until every model of the project is settled. After a stop, or when a
  photo is missing, the next start goes on from there: it looks for each open file and reads only what is new.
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
import threading
import time
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from backend.engine.checkpoint_paths import trusted_job_dir

from . import store, stored_results
from .errors import ApiV2Error

KEY = "evaluationOrientation"
READ = "readUpright"
LOOKED = "photo-orientation.jsonl"
KEEP_SECONDS = 2   # How often what was read is written down.
AGAIN_SECONDS, AGAIN_AT_MOST = 60, 3600   # When what could not be read is asked again; each time that changes nothing doubles it.
PNG = b"\x89PNG\r\n\x1a\n"


class TrainingOrientation(BaseModel):
    """The model learned from turned photos as stored. This stays true until a new training."""
    status: Literal["affected", "unknown"]
    photos: int
    # Photos whose orientation could not be determined.
    unread: int
    # The photos have not been examined yet. That happens by itself, in the background.
    checking: bool = False


class EvaluationOrientation(BaseModel):
    """The stored evaluation read turned photos as stored, so it does not describe what inspection judges.

    `unaffected` when only the training photos are concerned, or after a complete re-evaluation."""
    status: Literal["affected", "unknown", "unaffected", "inputs"]
    change: Literal["good", "labels", "gone", "photos", "region", "criterion", "unreadable"] | None = None
    photos: int
    # Photos whose orientation could not be determined.
    unread: int
    canReevaluate: bool
    checking: bool = False
    training: TrainingOrientation | None = None


class EvaluationRequired(BaseModel):
    """No figure of the stored evaluation is given as current. ``evaluatedAt`` dates the record that is left out."""
    status: Literal["affected", "unknown", "inputs", "files"]
    change: Literal["good", "labels", "gone", "photos", "region", "criterion", "unreadable"] | None = None
    photos: int
    unread: int
    canReevaluate: bool
    # Nothing is known yet: the photos are still to be examined, in the background. Evaluating again is not the answer.
    checking: bool = False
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


SOURCES = ("evaluation", "frozenResults", "resultSummary")


SAME = ("split", "total", "correct", "evaluatedAt", "confusion")   # what the result page copies of an evaluation


def _source(entry):
    return next((name for name in SOURCES if entry.get(name)), SOURCES[0])


def evaluation_of(entry):
    """The stored evaluation that this module dates and counts for a person: the record of the evaluation itself, or for a
    model that has none the results that were kept from it. Whether the model may pass is asked of all (``_stored``)."""
    return entry.get(_source(entry)) or {}


def _stored(entry):
    """``[(key, result)]``: every measurement that is stored with the model. Its readers do not all take the same one first
    (docs/rebuild/seams-second-2026-12-29.md lists them), so each has to be of upright photos before the model passes
    anything. The figures that the result page copied from one of them are no measurement of their own."""
    found = []
    for name in SOURCES:
        result = entry.get(name)
        if result and not any(all(result.get(key) == other.get(key) for key in SAME) for _, other in found):
            found.append((name, result))
    return found


def _names(entry):
    """What a record of a check says it speaks of (``_about``). ``looked``: every stored result, with its date, its part and
    its number of photos."""
    source = _source(entry)
    return dict(evaluatedAt=_evaluated_at(entry), **(dict(source=source) if source != SOURCES[0] else {}),
                looked={name: [result.get("evaluatedAt"), result.get("split"), _count(result)] for name, result in _stored(entry)})


def _about(record, entry):
    """Does this record of a check speak of what is stored now? One of an earlier version names one result and nothing of
    the photos beyond a part, which it did not count. What it found against the model stands. That it found nothing proves
    nothing."""
    names = _names(entry)
    if "looked" in record:
        return record["looked"] == names["looked"]
    return (record.get("status") != "unaffected" and record.get("evaluatedAt") == names["evaluatedAt"]
            and record.get("source", SOURCES[0]) == names.get("source", SOURCES[0]))


def _learned(entry):
    """What a check said about the training photos, or None. "Nothing found" of an earlier version is no answer (``_about``)."""
    record = entry.get(KEY) or {}
    told = record.get("training")
    return told if told and ("looked" in record or told.get("status") != "unaffected") else None


def _found_against(entry):
    """(evaluation, training): did a finished check answer that what is stored now is not known to be upright? Turned photos,
    or photos that nobody can name: either is an answer. Only what no check has answered is an open question."""
    record = entry.get(KEY) or {}
    return (record.get("status") in ("affected", "unknown") and _about(record, entry),
            (_learned(entry) or {}).get("status") in ("affected", "unknown"))


def _pending(entry, root):
    """What has no record of an upright reading: (a stored evaluation, validation scores)."""
    from backend.engine.getitune_runtime import Classifier

    return (any(not result.get(READ) for _, result in _stored(entry)),
            root is not None and (root / "classifier.onnx").is_file() and not Classifier.scores_read_upright(root))


def _learned_as_stored(entry, root):
    """Whether this model's engine read the training photos without their orientation."""
    from . import model_description, model_manifests

    if entry.get(model_manifests.PIXELS) == model_manifests.UPRIGHT or root is None:
        return False
    if (root / "best_model.pt").is_file():  # The earlier torch engine.
        return True
    path = root / "model_meta.json"
    return path.is_file() and model_description.file(path).get("engine") == "frozen_classifier"


def _answers(project, model_id, entry):
    """(the stored evaluation stands, the training photos were seen as inspection sees them)."""
    root = _folder(project, model_id)
    if not _applies(project, entry, root):
        return True, True
    record = entry.get(KEY) or {}
    return (not any(_pending(entry, root))
            or record.get("status") == "unaffected" and _about(record, entry),
            not _learned_as_stored(entry, root) or (_learned(entry) or {}).get("status") == "unaffected")


_but_for_the_check = ContextVar("but_for_the_check", default=False)


@contextmanager
def but_for_the_check():
    """Within it ``stands`` says what it would say if the photos of a model that its check has still to answer were upright.
    An answer that a finished check gave holds at once, also while other models are examined (``_found_against``). It gives nothing:
    whoever has to end the passes that were given before asks with it whether the running check is the only open question
    of a pass (``live_copies``, ``notice_follow``). Such a pass stays where it is and is asked again after the check."""
    token = _but_for_the_check.set(True)
    try:
        yield
    finally:
        _but_for_the_check.reset(token)


def supposing():
    return _but_for_the_check.get()


def stands(project, model_id, entry=None):
    """Whether the stored evaluation and validation scores may be used as evidence of what inspection does."""
    if project.get("task") != "classification":
        return True
    try:
        entry = stored_results.row(project, model_id, entry)
        if "training" in stored_results.kinds(entry.damaged):
            return False
        answers = _answers(project, model_id, entry)
        if supposing() and not all(answers) and not _settled(project, model_id, entry):   # else no check will answer
            answers = (answer or not found for answer, found in zip(answers, _found_against(entry)))
        return all(answers)
    except (ApiV2Error, OSError, ValueError, AttributeError, TypeError):
        return False


def _evaluated_at(entry):
    return evaluation_of(entry).get("evaluatedAt")


def _measured(entry):
    return _count(evaluation_of(entry))


def _count(evaluation):
    """How many photos this stored evaluation measured; 0 when it does not say."""
    total, rows = evaluation.get("total"), evaluation.get("predictionRows")
    if type(total) is int and total > 0:
        return total
    if isinstance(rows, list) and rows:
        return len(rows)
    cells = (evaluation.get("confusion") or {}).get("cells")
    return sum(map(sum, cells)) if cells else 0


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


class Stopped(Exception):
    """The service is stopping. What was read so far is kept."""


class _Looks:
    """What was read of each photo file, kept in the project while a model is not settled.

    One line per file: which record it was compared with, its size and time, and whether it is turned (null: it says
    nothing, for example because its content is another one). A file that changed is another file. One thread writes."""

    def __init__(self, project, stop=None):
        self.path, self.stop = store.v2_dir(project) / LOOKED, stop
        self.known, self.new, self.saved = {}, [], time.monotonic()
        self.unread = False   # something could not be read now, which says nothing about later
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            lines = []
        for line in lines:
            try:
                key, answer = json.loads(line)
                if answer in (True, False, None):
                    self.known[key] = answer
            except (ValueError, TypeError):  # The end of a line that a stop cut off.
                continue

    def at(self, key, path, judge):
        if self.stop is not None and self.stop.is_set():
            raise Stopped
        if key not in self.known:
            data = path.read_bytes()   # A file that cannot be opened now is not kept as one that says nothing.
            try:
                answer = judge(data)
            except MemoryError:
                raise
            except Exception:  # A refused or damaged image: it cannot be determined.
                answer = None
            self.known[key] = answer
            self.new.append(json.dumps([key, answer]))
            if time.monotonic() - self.saved > KEEP_SECONDS:
                self.keep()
        return self.known[key]

    def keep(self):
        # The folder is never made here: a project that was deleted meanwhile stays deleted.
        self.saved = time.monotonic()
        try:
            if self.new:
                with self.path.open("a", encoding="utf-8") as file:
                    file.write("\n" + "\n".join(self.new) + "\n")
            self.new = []
        except OSError:   # The answers in memory still count. Only the next start would read these photos again.
            logging.getLogger(__name__).warning("What was read of the photos could not be kept", exc_info=True)

    def drop(self):
        self.new = []
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass   # Held open by another program. Its lines stay true.


def _written(path):
    seen = path.stat()
    return f"{seen.st_size}:{seen.st_mtime_ns}"


def _examine(project, entry, root, looks):
    from . import inspection_region, model_manifests, region_geometry

    scores_pending = _pending(entry, root)[1]
    frozen_state, upright = _manifest(project, entry)
    photos, region = frozen_state.get("photos") or {}, frozen_state.get(inspection_region.APPLIED)
    looks.unread |= bool(entry.get("manifestDigest")) and not frozen_state
    # Such a training was given copies. What a copy proves depends on that training, a photo itself is the same to all.
    copies = bool(upright or region and region_geometry.has_mask(region))
    # ``beyond``: part -> how many photos were measured that the record does not have in it. Nobody knows which they were.
    # Without a record that is all of them. Two results of one part measured the same ones.
    wanted, unread, beyond = set(), 0, {}

    def cohort(part):
        """The photos of this part. One that is in no part was not measured by anything."""
        return {pid for pid, photo in photos.items() if part and photo.get("split") == part}

    for name, result in _stored(entry):
        if result.get(READ):
            continue
        rows, part = result.get("predictionRows"), result.get("split")
        known = cohort(part)
        if isinstance(rows, list) and rows:
            ids = [row.get("photoId") if isinstance(row, dict) else None for row in rows]
            valid = {pid for pid in ids if isinstance(pid, str) and pid}
            if known:
                valid &= known
                beyond[part] = max(beyond.get(part, 0), len(rows) - len(valid))
            if result.get("total", len(rows)) == len(rows):
                wanted.update(valid)
                if not known:
                    unread += sum(not isinstance(pid, str) or not pid for pid in ids)
                continue
        # Without complete rows the evaluation names a part.
        wanted |= known
        beyond[part or name] = max(beyond.get(part or name, 0), _count(result) - len(known), 0 if known else 1)
    if scores_pending:
        scores = stored_results.file(project, root.name, "validation_scores.json") or []
        wanted |= cohort("val")
        beyond["val"] = max(beyond.get("val", 0), len(scores) - len(cohort("val")))
    unread += sum(beyond.values())

    frozen = {pid: relative for relative, pid in (entry.get("photos") or {}).items()}
    source = (model_manifests.directory(project, entry["manifestDigest"]) / "photos" if entry.get("manifestDigest")
              else Path(entry["frozenSource"]) if entry.get("frozenSource") else None)
    home = Path(project["project_dir"]).resolve()

    def files(pid, digest):
        # The frozen copy is what the evaluation read: a masked copy is already upright. Otherwise the sealed original.
        if source is not None and pid in frozen:
            yield source / frozen[pid]
        yield model_manifests.object_path(project, digest)

    def look(pid):
        """Whether the model was given a turned photo; None when no file proves it."""
        digest = (photos.get(pid) or {}).get("sha256")
        if not digest:
            return None
        original = model_manifests.object_path(project, digest)
        for path in files(pid, digest):
            if not path.is_file() or not path.resolve().is_relative_to(home):
                continue
            key = f"{digest} {_written(path)}"
            if copies and path != original:
                key += f" {entry['manifestDigest']} {_written(original) if original.is_file() else '-'}"
            return looks.at(key, path, lambda data: turned(data) if _recorded(
                data, digest, path, original, region, upright) else None)
        looks.unread = True
        return None

    def counted(wanted, unread):
        found = 0
        for pid in sorted(wanted):
            try:
                answer = look(pid)
            except Stopped:
                raise
            except Exception:  # Not readable now, or no valid record of the photo.
                looks.unread, answer = True, None
            found += answer is True
            unread += answer is None
        return dict(status="affected" if found else "unknown" if unread else "unaffected", photos=found, unread=unread)

    record = dict(counted(wanted, unread), **_names(entry))
    if _learned_as_stored(entry, root):
        learned = {pid for pid in cohort("train") if photos[pid].get("label")}
        # Without a frozen record it is unknown which photos the model learned from, and of those beyond it as well.
        record["training"] = counted(learned, max(0, _training_count(entry) - len(cohort("train"))) if learned
                                     else _training_count(entry))
    return record


def _training_count(entry):
    return max(1, (entry.get("splitCounts") or {}).get("train") or 0)


def _open_questions(entry, root):
    """What of this model is not settled: (evaluation and validation scores, training photos)."""
    kept, known = entry.get(KEY) or {}, ("affected", "unaffected")
    whole = "looked" in kept or len(_stored(entry)) < 2   # one of an earlier version names only one of several results
    return (any(_pending(entry, root))
            and not (kept.get("status") in known and whole and _about(kept, entry)),
            _learned_as_stored(entry, root) and (_learned(entry) or {}).get("status") not in known)


def _settled(project, model_id, entry):
    if entry.get("kind") != "training" or entry.get("deletedAt") or project.get("task") != "classification":
        return True
    root = _folder(project, model_id)
    return root is None or not _applies(project, entry, root) or not any(_open_questions(entry, root))


def check(project, model_id, *, looks=None):
    """Read this model's evaluation and training photos and keep the answer with the model. True: it is settled."""
    entry = stored_results.row(project, model_id)
    if "training" in stored_results.kinds(entry.damaged):
        return False
    looks = looks or _Looks(project)
    try:
        if _settled(project, model_id, entry):
            return True
        root = _folder(project, model_id)
        record = _examine(project, entry, root, looks)
    except Stopped:
        raise
    except Exception:  # A person reads that it could not be determined, not that the check still runs.
        logging.getLogger(__name__).exception("Evaluation photos could not be checked for %s", model_id)
        looks.unread = True
        record = dict(status="unknown", photos=0, unread=_measured(entry), **_names(entry))
        if not _readable(project, model_id, entry)[1]:
            record["training"] = dict(status="unknown", photos=0, unread=_training_count(entry))
    kept = entry.get(KEY) or {}
    if {key: kept.get(key) for key in record} != record:
        with store.edit_job(project, model_id) as current:
            # An evaluation saved meanwhile asks for its own check.
            checked = stored_results.row(project, model_id, current)
            if "training" not in stored_results.kinds(checked.damaged) and _about(record, checked):
                current[KEY] = dict(record, checkedAt=datetime.now(timezone.utc).isoformat())
    return "unknown" not in (record["status"], (record.get("training") or {}).get("status"))


def check_project(project, stop=None):
    """One pass over the project's models, the operating model first. A photo shared by several models is read once.
    Returns whether something could not be read that may be readable later."""
    from . import photo_pages

    if project.get("task") != "classification" or not store.is_v2_project(Path(project["project_dir"])):
        return
    with photo_pages.connection(project) as db:
        operating = photo_pages.metadata(db)[0].get("activeModelId")
        models = [mid for mid, in db.execute("""SELECT id FROM jobs WHERE json_extract(body,'$.kind')='training'
                                                AND json_extract(body,'$.deletedAt') IS NULL""")]
    looks, settled = _Looks(project, stop), True
    try:
        for model_id in sorted(models, key=lambda mid: mid != operating):
            try:
                settled = check(project, model_id, looks=looks) and settled
            except Stopped:
                raise
            except Exception:  # Left unchecked, so its evaluation does not stand.
                settled, looks.unread = False, True
                logging.getLogger(__name__).exception("Evaluation photos could not be checked for %s", model_id)
        if settled:
            looks.drop()
    except Stopped:
        pass
    finally:
        looks.keep()
    return looks.unread


_work = threading.Condition()
_waiting = deque()   # Projects to examine, each once.
_running = None      # (project, the event that ends its check)
_worker = None
_again = {}          # project folder -> when what could not be read is asked again, after how long, and for which app


def checking(project):
    """A pending or running pass over this catalogue. A failed pass ends this wait as well."""
    directory = str(project.get("project_dir"))
    with _work:
        return bool((_running and str(_running[0]["project_dir"]) == directory)
                    or any(str(item["project_dir"]) == directory for item in _waiting))


def schedule(project, *, app=None):
    """Have the project's models examined in the background. Costs the same whatever the project holds."""
    global _worker
    if project.get("task") != "classification":
        return
    with _work:
        queued = next((item for item in _waiting if item["project_dir"] == project["project_dir"]), None)
        if queued is None:
            queued = dict(project)
            _waiting.append(queued)
        if app is not None:
            queued["_orientation_app"] = app
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_background, name="PhotoOrientation", daemon=True)
            try:
                _worker.start()
            except RuntimeError:
                _worker = None
                while _waiting:
                    pending = _waiting.popleft()
                    _ask_later(pending, pending.pop("_orientation_app", None), True)
                logging.getLogger(__name__).exception("Photo orientation check could not start")
        _work.notify_all()


def _ask_later(project, app, unread):
    """Note after a pass over the project whether, and when, it is asked again."""
    key = str(project["project_dir"])
    with _work:
        last = _again.pop(key, None)
        if unread:
            wait = min(last["wait"] * 2, AGAIN_AT_MOST) if last else AGAIN_SECONDS
            _again[key] = dict(at=time.monotonic() + wait, wait=wait, app=app, project=dict(project))


def ask_again(project):
    """From the loop that follows the project (``carried.follow_up``): what the last check could not read is read now, if
    its time has come. Costs nothing for a project without such a check."""
    with _work:
        due = _again.get(str(project["project_dir"]))
    if due and time.monotonic() >= due["at"] and not checking(project):
        schedule(due["project"], app=due["app"])   # the loop knows a project by its folder alone


def _background():
    global _running
    while True:
        with _work:
            _running = None
            _work.notify_all()
            while not _waiting:
                _work.wait()
            project, stop = _running = _waiting.popleft(), threading.Event()
        app = project.pop("_orientation_app", None)
        unread = True
        try:
            unread = check_project(project, stop)
            if app is not None and not stop.is_set():
                from . import drift_reference
                drift_reference.after_orientation(app, project)
        except Exception:
            logging.getLogger(__name__).exception("Photo orientation check failed for %s",
                                                  Path(project["project_dir"]).name)
        if not stop.is_set():
            _ask_later(project, app, unread)


def idle(timeout=None, *, drop=False):
    """Wait until nothing is left to examine. ``drop`` (the service is stopping): the check ends after the photo it is
    at, and the next start goes on from there."""
    with _work:
        if drop:
            _waiting.clear()
            if _running:
                _running[1].set()
        return _work.wait_for(lambda: not _waiting and _running is None, timeout)


def required(project, model_id, entry=None, *, state=None):
    """None, or why the stored evaluation may not be shown as what the model does now, and whether it can be redone.

    ``reevaluatedAt`` names a later complete re-evaluation. It has figures of its own and does not make the stored ones
    current."""
    if project.get("task") not in ("classification", "anomaly", "detection", "segmentation"):
        return None
    from . import model_manifests
    entry = stored_results.row(project, model_id, entry)
    if "training" in stored_results.kinds(entry.damaged):
        return None
    if entry.get("manifestDigest") and project.get("project_dir"):
        from . import model_binding
        changed = {}
        if model_binding.current_evaluation(project, model_id, entry, state, change=changed):
            return None
        if changed:
            return dict(status="inputs", **changed, unread=0, reevaluatedAt=None,
                        canReevaluate=model_manifests.can_reevaluate(project, entry))
        if state is None:
            state = store.metadata(project)[0]
        if change := model_manifests.input_change(state, entry):
            return dict(status="inputs", **change, unread=0, evaluatedAt=_evaluated_at(entry),
                        reevaluatedAt=None, canReevaluate=model_manifests.can_reevaluate(project, entry))
    return direction_required(project, model_id, entry)


def direction_required(project, model_id, entry):
    """Only the direction can invalidate a sweep explicitly shown as the training record."""
    from . import model_manifests
    if (project.get("task") != "classification" or "training" in stored_results.kinds(entry.damaged)
            or _readable(project, model_id, entry)[0]):
        return None

    record = entry.get(KEY) or {}
    # A record of an earlier evaluation says nothing about this one.
    told = _part(record if record and _about(record, entry) else None, _measured(entry), checking(project))
    return dict(told, canReevaluate=model_manifests.can_reevaluate(project, entry), evaluatedAt=_evaluated_at(entry),
                reevaluatedAt=None)


def _readable(project, model_id, entry):
    """``_answers``, or for a record that cannot be read: figures that do not stand, and nothing about the training."""
    try:
        return _answers(project, model_id, entry)
    except (ApiV2Error, OSError, ValueError, AttributeError, TypeError):
        return False, True


def _part(record, total, running):
    """``running``: a check of the project runs or waits. Without a record nothing is known; that it will be is said only then."""
    if not record:
        return dict(status="unknown", photos=0, unread=total, **(dict(checking=True) if running else {}))
    return dict(status="affected" if record.get("status") == "affected" else "unknown",
                photos=record.get("photos", 0), unread=record.get("unread", total))


AGAIN, WAITING = "다시 평가 필요", "방향 확인 중"
CHECKING = ("사진 방향 확인이 아직 끝나지 않았습니다. 확인은 자동으로 진행됩니다. "
            "끝날 때까지 이 모델은 자동으로 합격시키지 않습니다.")


def sentence(facts):
    """Why the stored figures are not current, for a report or a message."""
    if facts.get("status") == "files":
        return "지금의 모델 파일로 평가했는지 확인할 수 없습니다."
    if facts.get("status") == "inputs":
        n = facts.get("photos", 0)
        return {"labels": f"평가한 뒤 사진 {n:,}장의 이름표가 바뀌었습니다.",
                "gone": f"평가한 사진 {n:,}장이 현재 목록에 없습니다.",
                "photos": f"평가한 뒤 사진 {n:,}장의 파일이 바뀌었습니다.",
                "good": "평가한 뒤 양품 이름표가 바뀌었습니다.",
                "criterion": "다시 평가한 뒤 판정 기준이 바뀌었습니다.",
                "region": "평가한 뒤 검사 영역이 바뀌었습니다."}.get(facts.get("change"), "평가에 사용한 사진 기록을 확인할 수 없습니다.")
    if facts.get("checking"):
        return CHECKING
    if facts["status"] == "affected":
        return f"평가 사진 중 방향 정보가 있는 {facts['photos']:,}장을 검사와 다른 방향으로 읽었습니다."
    return (f"평가 사진 {facts['unread']:,}장의 방향 정보를 확인하지 못했습니다. "
            "원본을 열지 못한 사진은 서버가 자동으로 다시 확인합니다. 이 안내가 계속 남으면 " +
            ("다시 평가하십시오. 다시 평가한 결과는 자동 합격의 근거로 쓰지 않습니다." if facts.get("canReevaluate") else "다시 학습하십시오."))


def training(project, model_id, entry=None):
    """None, or what is known about turned training photos. Such a model needs a new training for automatic pass."""
    if project.get("task") != "classification":
        return None
    entry = stored_results.row(project, model_id, entry)
    if "training" in stored_results.kinds(entry.damaged) or _readable(project, model_id, entry)[1]:
        return None
    return _part(_learned(entry), _training_count(entry), checking(project))


def training_sentence(facts):
    """Why the model passes nothing although its evaluation stands."""
    if facts.get("checking"):
        return CHECKING
    if facts["status"] == "affected":
        return (f"학습 사진 중 방향 정보가 있는 {facts['photos']:,}장을 검사와 다른 방향으로 학습했습니다. "
                "다시 학습하십시오. 이 모델의 자동 합격은 보류됩니다.")
    return (f"학습 사진 {facts['unread']:,}장의 방향 정보를 확인하지 못했습니다. "
            "원본을 열지 못한 사진은 서버가 자동으로 다시 확인합니다. 이 안내가 계속 남으면 다시 학습하십시오. 이 모델의 자동 합격은 보류됩니다.")


def notice(project, model_id, entry):
    """What the result says about a model whose evaluation or training photos were read as stored, or None.

    A later complete re-evaluation measured the model upright, as inspection uses it, so the part about the figures is
    gone (``status`` is then ``unaffected``). The stored evaluation itself stays unusable for the pass rules. The part
    about the training photos (``training``) stays with the model."""
    from . import model_manifests

    facts, learned = required(project, model_id, entry), training(project, model_id, entry)
    measured = facts is None or bool(facts["reevaluatedAt"])
    if measured and learned is None:
        return None
    told = dict(status="unaffected", photos=0, unread=0) if measured else {
        key: facts[key] for key in ("status", "photos", "unread", "checking", "change") if key in facts}
    if learned:
        told["training"] = learned
    return dict(told, canReevaluate=model_manifests.can_reevaluate(project, entry))
