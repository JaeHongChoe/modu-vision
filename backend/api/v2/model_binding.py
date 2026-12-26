"""A designated model does not change.

The identity of the operating model (``model_files``: every file of its folder that a runtime can read) is kept in
the project record, outside the model folder, from the moment it is designated. Every inspection loads the model from
bytes that were hashed and compared with that record. A difference is noted in the record as well, and from then on no
photo is judged by this model until a manager designates it again, even when the old files come back by themselves.

A run that has no designated model to compare with (a trial, or a model that is not operating) is bound to the files
it began with, in its own record.

Every other part of the product that asks whether a model file changed asks here. There are three questions:

- Is the operating model still the one that was designated? ``load`` for judging, ``changed_at`` for showing.
- Is a model still the one I noted earlier (on a card, in an inspection, before an upgrade)? Note ``fingerprint``, or
  ``ModelFiles.digest`` where the model was read anyway, and ask ``matches``.
- May a pass that the operating model gave earlier still be a pass? ``pass_stop``, with the record of that pass. It is
  asked in one place, the condition ``model_files`` of ``pass_stops``, which every exit asks.

All compare the same identity. The reason a caller reports is ``REASON``, with its own sentence; ``pass_stop`` names its
reason itself.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import logging
from pathlib import Path

from backend.engine import model_files
from . import photo_pages, store
from .errors import ApiV2Error

KEY = "modelFiles"
REASON = "model_files_changed"
UNCONFIRMED = "model_files_unconfirmed"
NOTICE = ("운영 모델의 파일이 지정한 뒤에 바뀌어 자동 판정을 멈췄습니다. 들어오는 사진은 모두 재검으로 보냅니다. "
          "파일이 바뀐 이유를 확인하고, 운영 → 현황에서 운영 모델을 다시 지정하십시오.")
UNREADABLE = "모델 파일을 읽을 수 없어 운영 모델로 지정하지 못했습니다. 다시 시도해 주십시오."
log = logging.getLogger(__name__)


class Changed(ApiV2Error):
    """Not an engine failure: the photo is not judged and waits for a person."""

    def __init__(self):
        super().__init__(409, REASON, NOTICE)


class Unconfirmed(Changed):
    """The files and the record kept moving while they were compared. Asked again with the next photo."""

    def __init__(self):
        ApiV2Error.__init__(self, 409, UNCONFIRMED, "운영 모델의 파일이 지정한 파일과 같은지 확인하지 못했습니다. 잠시 후 다시 시도하십시오.")


def folder(project, model_id):
    return Path(project["models_dir"]) / model_id


# The stored evaluation that decides where a verdict falls. Older models get it on first use, before the identity is read.
# From then on it is one of the files of the model. Another evaluation through the product never changes it.
EVIDENCE = {"anomaly": "anomaly-results.json", "segmentation": "segmentation-results.json",
            "detection": "detection_evaluation.json"}
_unfinished = {}  # (folder, stamp of the detector) -> why its evaluation cannot be made, asked again after a restart


def _finish_detection(project, model_id):
    from backend.engine.getitune_detection import Detector
    root = folder(project, model_id)
    try:
        key = str(root), (root / "detector.onnx").stat().st_mtime_ns
    except OSError:
        return
    if key in _unfinished:
        return
    try:
        Detector(project, model_id).finish_evaluation()
    except Exception as exc:  # the engines raise several unrelated types
        # Without it the model still rejects. No empty photo passes: nothing says that it finds locations.
        _unfinished[key] = type(exc).__name__
        log.warning("The evaluation of model %s could not be made", model_id, exc_info=True)


def _read(project, model_id):
    return model_files.read(folder(project, model_id))


def stopped(project, model_id, state=None):
    """Whether a difference is recorded for this model, whoever noticed it and whatever its folder holds now."""
    found = recorded(state if state is not None else store.metadata(project)[0], model_id)
    return bool(found and found.get("changedAt"))


def require_evidence(project, model_id, name, unfinished):
    """For a reader that misses the stored evaluation ``name``. Raises ``Changed`` for a model with a recorded identity
    that had it, or that would get it only now (``unfinished``): a read adds no file to a designated model. Only the
    next load notes the difference in the project record."""
    found = recorded(store.metadata(project)[0], model_id)
    if found and (unfinished or name in (found.get("files") or {})):
        raise Changed()


def _finish(project, model_id, *, designating=False):
    """Make the stored evaluation of a model that has none yet. For one whose identity is recorded only when a manager
    designates it again."""
    if project["task"] in ("anomaly", "segmentation"):
        from . import training_options
        training_options.finish_evidence(project, folder(project, model_id), project["task"], designating=designating)
    elif project["task"] == "detection":
        _finish_detection(project, model_id)


def finish_evaluation(project, model_id):
    """Before the stamp of the folder is taken for a photo: a model without a recorded identity gets its evaluation
    now, so that writing it does not look like a change of the model."""
    if not recorded(store.metadata(project)[0], model_id):
        _finish(project, model_id)


def threshold_evaluation(project, model_id, cutoff, detector, files):
    """The found and missed locations of the operating detector at another threshold than its own.

    They decide whether a photo without a box may pass, so they are kept in the project record with the identity they
    were measured on, not in a file of the model folder. None for a model that is not the operating one."""
    from .localization_gate import detection_counts, incomplete

    found = recorded(store.metadata(project)[0], model_id)
    if not found:
        return None
    kept = found.get("thresholdEvaluation")
    if kept and kept["confidenceThreshold"] == cutoff:
        return kept
    if detector.files is None:
        model_files.bind(detector, files)
    result = detector.evaluate(cutoff)
    kept = dict(confidenceThreshold=cutoff, inclusiveCutoff=True, countsComplete=not incomplete(result),
                perClass=detection_counts(result))

    def change(meta):
        now = recorded(meta, model_id)
        if now and now["digest"] == files.digest:
            now["thresholdEvaluation"] = kept

    _update(project, change)
    return kept


def fingerprint(project, model_id):
    """The identity of a model as its files are now (``model_files.fingerprint``), or None when it cannot be said.
    Reads only: it neither designates, nor finishes an evaluation, nor notes a difference in the project record."""
    return model_files.fingerprint(folder(project, model_id))


def matches(project, model_id, noted):
    """Whether the model is still the one whose identity was noted. False when either identity is unknown, so while
    its files are being replaced as well."""
    return bool(noted) and model_files.same(noted, fingerprint(project, model_id))


@contextmanager
def changing(project):
    """Around a change of the files of a model that can be the operating one, made by the program itself.

    It holds the reservation of the ledger, which a file holds while it becomes visible in a pass folder
    (``live_copies``: the last look at the verdict and the rename are one step in it). So the files change before that
    look, which then sees it, or after the rename. Only for the change itself, a rename: a line waits for its answer
    meanwhile. A change by hand holds nothing; the next comparison finds it (``docs/manual/limits.md``)."""
    from . import decision_records

    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        yield   # an earlier kind of project, or one without a record: nothing is published
        return
    with decision_records.connection(directory) as db:
        db.commit()
        db.execute("begin immediate")
        yield


def pass_stop(state, record, current):
    """May this stored pass that the operating model gave by itself still be handed out, as far as the model is concerned?
    None, or the one reason code of the re-check it is instead.

    The condition ``model_files`` of ``pass_stops``: a stop, not a fact about the part. No exit calls this by itself.

    ``record`` says what judged the photo: ``modelId``, ``modelFingerprint`` and ``designationRevision``, stored with the
    decision and never filled in later. ``state`` is the project's state now, and ``current`` is
    ``fingerprint(project, state["activeModelId"])`` taken now, once for one ``pass_stops.Stops``. Notes nothing: the next
    photo does. A pass that a person gave does not rest on the model's files: it is asked about only when the line that
    sent the photo wants it once more (``Condition.to_line``)."""
    from . import designation
    from .field_evidence import REENTRY_REASON

    model_id, judged = record.get("modelId"), record.get("modelFingerprint")
    if state.get("activeModelId") != model_id:
        return "model_not_designated"
    if changed_at(state):
        return REASON
    found = recorded(state, model_id)
    if not (judged and found and current):
        return UNCONFIRMED  # an earlier version's record, or files that cannot be read now
    if not (model_files.same(judged, found["digest"]) and model_files.same(judged, current)):
        return REASON
    generation = record.get("designationRevision")
    if generation is None:
        return UNCONFIRMED
    # The same files under a later designation: the pass rested on what the earlier one had earned.
    return None if generation == len(designation.history(state)) else REENTRY_REASON


def recorded(state, model_id):
    """The identity recorded for ``model_id`` as the operating model, or None."""
    record = state.get(KEY)
    return record if record and record["modelId"] == model_id == state.get("activeModelId") else None


def changed_at(state):
    """When the files of the operating model were first found to differ, or None."""
    record = recorded(state, state.get("activeModelId"))
    return record and record.get("changedAt")


def identity(project, model_id):
    """What designation records. Read before the project lock is taken: hashing a large model takes a while.

    Raises when it cannot be said. A designation without an identity would accept whatever files come first. A photo
    that keeps the missing evaluation from being made is told by name."""
    from .model_manifests import refusing
    try:
        with refusing():
            _finish(project, model_id, designating=True)
        files = _read(project, model_id)
    except (OSError, ValueError):
        log.warning("The files of model %s could not be read for its identity", model_id, exc_info=True)
        files = None
    if files is None or not files.digest:
        raise ApiV2Error(409, "model_files_unreadable", UNREADABLE)
    return dict(digest=files.digest, files=files.digests)


def differs(state, model_id, current):
    """Whether designating ``model_id`` again accepts other files than the ones it was designated with."""
    record = recorded(state, model_id)
    return bool(record and (current or {}).get("digest") != record["digest"])


def record(state, model_id, current, origin):
    state[KEY] = dict(current, modelId=model_id, at=datetime.now(timezone.utc).isoformat(), origin=origin)


def _update(project, change):
    """Change the small project record alone, in one transaction."""
    with store.project_lock(project), photo_pages.connection(project) as db:
        meta, _ = photo_pages.metadata(db)
        result = change(meta)
        db.execute("update meta set body=? where id=1", (json.dumps(meta),))
    return result


def _latch(project, model_id, digest):
    def change(meta):
        found = recorded(meta, model_id)
        if found and found["digest"] != digest and not found.get("changedAt"):
            found["changedAt"] = datetime.now(timezone.utc).isoformat()
        return bool(found and found.get("changedAt"))

    changed = _update(project, change)
    if changed:
        log.warning("The files of the operating model %s changed since it was designated", model_id)
    return changed


def _adopt(project, model_id, files, origin):
    """A model designated by an earlier version has no recorded identity: keep the one of its first use."""
    def change(meta):
        if meta.get("activeModelId") == model_id and not recorded(meta, model_id):
            record(meta, model_id, dict(digest=files.digest, files=files.digests), origin)

    _update(project, change)


def load(project, model_id):
    """The files of a model, read once. Raises ``Changed`` when the operating model is not what was designated.

    What is returned for the operating model always equals the stored identity: after a first use, or when the
    designation moved during the read, the record is read back and decides."""
    for _ in range(3):
        found = recorded(store.metadata(project)[0], model_id)
        if found and found.get("changedAt"):
            raise Changed()
        try:
            if found is None:
                _finish(project, model_id)
            files = _read(project, model_id)
        except (ValueError, FileNotFoundError):
            if found and _latch(project, model_id, None):
                raise Changed() from None
            raise
        if found is None:
            if not files.digest or store.metadata(project)[0].get("activeModelId") != model_id:
                return files  # not the operating model: a run is bound to these files by its own record (``pin``)
            _adopt(project, model_id, files, "first_use")
            found = recorded(store.metadata(project)[0], model_id)
            if found is None:
                continue
            if found.get("changedAt"):
                raise Changed()
            if found["digest"] == files.digest:
                return files
            # Another process recorded other files first. Those are the model: read again and compare with them.
        elif files.digest == found["digest"]:
            return files
        elif _latch(project, model_id, files.digest):
            raise Changed()
    raise Unconfirmed()


def still(project, model_id, digest):
    """After the files moved while a photo was judged: whether the folder holds the same model as before."""
    try:
        return load(project, model_id).digest == digest
    except (ApiV2Error, OSError, ValueError):
        return False


def unchanged(project, model_id):
    """The same for the operating model, against its record."""
    found = recorded(store.metadata(project)[0], model_id)
    return bool(found) and still(project, model_id, found["digest"])


def pin_schema(db):
    """The table of ``pin`` in the record of a run. Each column is looked at by itself."""
    db.execute("""create table if not exists model_files(model text, revision text, digest text not null,
                  primary key(model,revision))""")


def pin(db, model_id, revision, digest):
    """Bind a run to the files it began with. Raises ``Changed`` when it began with others.

    Part of the caller's transaction: the caller commits, whether this raises or not."""
    if digest is None:
        return
    db.execute("insert or ignore into model_files(model,revision,digest) values(?,?,?)", (model_id, str(revision), digest))
    began, = db.execute("select digest from model_files where model=? and revision=?", (model_id, str(revision))).fetchone()
    if began != digest:
        raise Changed()


def upgrade(project):
    """Startup: record the identity of a model that an earlier version designated. Returns whether it did."""
    state = store.metadata(project)[0]
    model = state.get("activeModelId")
    if not model or recorded(state, model) or not folder(project, model).is_dir():
        return False
    try:
        files = _read(project, model)
    except (OSError, ValueError):
        return False
    if not files.digest or EVIDENCE.get(project["task"], "") not in ("", *files.digests):
        return False
    _adopt(project, model, files, "upgrade")
    return True
