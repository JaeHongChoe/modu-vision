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
- May a pass that the operating model gave earlier still be handed out? ``pass_stop``, with the record of that pass.

All compare the same identity. The reason a caller reports is ``REASON``, with its own sentence; ``pass_stop`` names its
reason itself.
"""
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
log = logging.getLogger(__name__)


class Changed(ApiV2Error):
    """Not an engine failure: the photo is not judged and waits for a person."""

    def __init__(self):
        super().__init__(409, REASON, NOTICE)


def folder(project, model_id):
    return Path(project["models_dir"]) / model_id


# The stored evaluation that decides where a verdict falls. Older models get it on first use, before the identity is read.
EVIDENCE = {"anomaly": "anomaly-results.json", "segmentation": "segmentation-results.json"}


def _read(project, model_id):
    if project["task"] in EVIDENCE:
        from . import training_options
        training_options.finish_evidence(project, folder(project, model_id), project["task"])
    return model_files.read(folder(project, model_id))


def fingerprint(project, model_id):
    """The identity of a model as its files are now (``model_files.fingerprint``), or None when it cannot be said.
    Reads only: it neither designates, nor finishes an evaluation, nor notes a difference in the project record."""
    return model_files.fingerprint(folder(project, model_id))


def matches(project, model_id, noted):
    """Whether the model is still the one whose identity was noted. False when either identity is unknown, so while
    its files are being replaced as well."""
    return bool(noted) and model_files.same(noted, fingerprint(project, model_id))


def pass_stop(state, record, current):
    """May this stored pass that the operating model gave by itself still be handed out, as far as the model is concerned?
    None, or the one reason code of the re-check it is instead.

    A stop, not a fact about the part: ask wherever a pass is handed out or repeated (the line's answer, its resend, a
    notice that has not gone out, a copy or an export taken as the truth about the part). A list, a count or a report of
    what was answered keeps its row and names this reason beside it.

    ``record`` says what judged the photo: ``modelId``, ``modelFingerprint`` and ``designationRevision``, stored with the
    decision and never filled in later. ``state`` is the project's state now, and ``current`` is
    ``fingerprint(project, state["activeModelId"])`` taken just before the pass leaves the server. An export takes it once
    before the first record and once after the last, and starts again when the two are not ``model_files.same``. Notes
    nothing: the next photo does. A pass that a person gave does not rest on the model's files: do not ask for one."""
    from . import designation
    from .field_evidence import REENTRY_REASON

    model_id, judged = record["modelId"], record.get("modelFingerprint")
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
    """What designation records. Read before the project lock is taken: hashing a large model takes a while."""
    try:
        files = _read(project, model_id)
    except (OSError, ValueError):
        log.warning("The files of model %s could not be read for its identity", model_id, exc_info=True)
        return None
    return dict(digest=files.digest, files=files.digests) if files.digest else None


def differs(state, model_id, current):
    """Whether designating ``model_id`` again accepts other files than the ones it was designated with."""
    record = recorded(state, model_id)
    return bool(record and (current or {}).get("digest") != record["digest"])


def record(state, model_id, current, origin):
    if current is None:
        state.pop(KEY, None)
    else:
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
    """The files of a model, read once. Raises ``Changed`` when the operating model is not what was designated."""
    found = recorded(store.metadata(project)[0], model_id)
    if found and found.get("changedAt"):
        raise Changed()
    try:
        files = _read(project, model_id)
    except (ValueError, FileNotFoundError):
        if found and _latch(project, model_id, None):
            raise Changed() from None
        raise
    if found is None:
        if files.digest and store.metadata(project)[0].get("activeModelId") == model_id:
            _adopt(project, model_id, files, "first_use")
    elif files.digest != found["digest"] and _latch(project, model_id, files.digest):
        raise Changed()
    return files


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


def pin(db, model_id, revision, digest):
    """Bind a run to the files it began with. Raises ``Changed`` when it began with others."""
    if digest is None:
        return
    db.execute("""create table if not exists model_files(model text, revision text, digest text not null,
                  primary key(model,revision))""")
    db.execute("insert or ignore into model_files values(?,?,?)", (model_id, str(revision), digest))
    began, = db.execute("select digest from model_files where model=? and revision=?", (model_id, str(revision))).fetchone()
    db.commit()
    if began != digest:
        raise Changed()


def upgrade(project):
    """Startup: record the identity of a model that an earlier version designated. Returns whether it did."""
    state = store.metadata(project)[0]
    model = state.get("activeModelId")
    if not model or recorded(state, model) or not folder(project, model).is_dir():
        return False
    try:
        files = model_files.read(folder(project, model))
    except (OSError, ValueError):
        return False
    if not files.digest or EVIDENCE.get(project["task"], "") not in ("", *files.digests):
        return False
    _adopt(project, model, files, "upgrade")
    return True
