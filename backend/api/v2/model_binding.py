"""A designated model does not change.

The identity of the operating model (``model_files``: every file of its folder that a runtime can read) is kept in
the project record, outside the model folder, from the moment it is designated. Every inspection loads the model from
bytes that were hashed and compared with that record. A difference is noted in the record as well, and from then on no
photo is judged by this model until a manager designates it again, even when the old files come back by themselves.

A run that has no designated model to compare with (a trial, or a model that is not operating) is bound to the files
it began with, in its own record.

Every other part of the product that asks whether a model file changed asks here. There are four questions:

- Is the operating model still the one that was designated? ``load`` for judging, ``changed_at`` for showing.
- Is a model still the one I noted earlier (on a card, in an inspection, before an upgrade)? Note ``fingerprint``, or
  ``ModelFiles.digest`` where the model was read anyway, and ask ``matches``.
- May a pass that the operating model gave earlier still be a pass? ``pass_stop``, with the record of that pass. It is
  asked in one place, the condition ``model_files`` of ``pass_stops``, which every exit asks.
- Was the stored evaluation of a model made with the files it has now? ``evaluation_files``. An evaluation counts only
  for the files that it measured: for the comparison table, for a designation and for the facts of a pass.

All compare the same identity. The reason a caller reports is ``REASON``, with its own sentence; ``pass_stop`` names its
reason itself.
"""
from contextlib import contextmanager, suppress
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Literal, NamedTuple

from pydantic import BaseModel

from backend.engine import model_files
from . import listed_files, photo_pages, read_form, store
from .errors import ApiV2Error

KEY = "modelFiles"
EVALUATED = "modelFiles"  # in an evaluation: the identity of the files that it measured
NOTED = "evaluatedFiles"  # in the record of a model: the files that its stored evaluation measured
NOTED_ONCE = "evaluationFilesNotedAt"  # in the project record: the models from before this version were noted
EVALUATED_TASKS = ("classification", "anomaly", "detection", "segmentation")
REASON = "model_files_changed"
UNCONFIRMED = "model_files_unconfirmed"
RESTORE_FILES = "운영 모델 파일이 없거나 바뀌었습니다. 확인된 전체 사본을 되돌려 놓은 뒤 운영 모델을 다시 지정하십시오."
NOTICE = RESTORE_FILES + " 자동 판정을 멈췄습니다. 들어오는 사진은 모두 재검으로 보냅니다."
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
EVIDENCE = model_files.EVIDENCE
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
    except ApiV2Error as exc:
        if exc.code == "evaluation_files_changed":
            raise
        log.warning("The evaluation of model %s was refused", model_id, exc_info=True)
    except Exception as exc:  # the engines raise several unrelated types
        # Without it the model still rejects. No empty photo passes: nothing says that it finds locations.
        from backend.engine.training_files import MissingPicture
        if not isinstance(exc, MissingPicture):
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


def after_measuring(project, model_id, before):
    """The identity of the model now that it was measured, or None when it is not the model that the measurement began
    with. ``before``: the digests of its files then. Scoring a candidate of a search first makes the stored evaluation
    that it has not had yet: one more file of the same model."""
    now = model_files.digests(folder(project, model_id))
    return model_files.digest_of(now) if model_files.agree(before, now) else None


def finish_evaluation(project, model_id, *, designating=False):
    """Before the stamp of the folder is taken for a photo: a model without a recorded identity gets its evaluation
    now, so that writing it does not look like a change of the model.

    ``designating``: before what a manager's designation is judged by is read. The operating model whose files changed gets
    the evaluation that it lost now as well; made between the two readings of ``designate``, it would be a change there."""
    found = recorded(store.metadata(project)[0], model_id)
    if not found:
        _finish(project, model_id)
    elif designating and found.get("changedAt"):
        with suppress(OSError, ValueError):   # ``identity`` says it, after what else speaks against it
            _finish(project, model_id, designating=True)


def threshold_evaluation(project, model_id, cutoff, detector, files):
    """The small projection of a recorded measurement for a bound detector.

    A missing projection falls through to Detector.saved_evaluation. Page and photo
    then share the very same measurement, including its refusal and its job.
    """
    found = recorded(store.metadata(project)[0], model_id)
    if not found or found.get("changedAt") or not model_files.same(found.get("digest"), files.digest):
        return None
    kept = found.get("thresholdEvaluation") or {}
    if (found.get("measurement") and kept.get("confidenceThreshold") == cutoff and "defectivePhotos" in kept
            and model_files.same(kept.get("measuredWith"), detector.identity())):
        return kept
    return None


def _counts(result):
    from .localization_gate import detection_counts, incomplete, validation_part

    kept = dict(confidenceThreshold=result["confidenceThreshold"], inclusiveCutoff=True,
                measuredWith=result.get("measuredWith"), countsComplete=not incomplete(result),
                perClass=detection_counts(result), defectivePhotos=result.get("defectivePhotos"),
                photosWithMatchedDefect=result.get("photosWithMatchedDefect"))
    if "validation" in result:
        chosen = validation_part(result)
        kept["validation"] = dict(perClass=detection_counts(chosen), countsComplete=not incomplete(chosen),
                                  defectivePhotos=chosen.get("defectivePhotos"),
                                  photosWithMatchedDefect=chosen.get("photosWithMatchedDefect"))
    return kept


def note_measurement(project, model_id, digest, result):
    """Keep which evaluation at another threshold the product made of the operating model. Its file lies in the model
    folder and is no part of the identity, so without this note it is no evidence (``Detector.recorded_evaluation``).
    Not noted when the files are not the designated ones."""
    found = recorded(store.metadata(project)[0], model_id)
    if not found or found.get("changedAt") or not matches(project, model_id, found["digest"]):
        return

    def change(meta):
        now = recorded(meta, model_id)
        if now and now["digest"] == found["digest"]:
            now["measurement"] = digest
            now["thresholdEvaluation"] = _counts(result)

    if not read_form.active():
        _update(project, change)


def _measurement(project, model_id):
    """What was measured before the designation is taken over with it, like the evaluation the model brings along."""
    if project["task"] != "detection":
        return {}
    from backend.engine.getitune_detection import Detector
    from . import stored_results
    try:
        digest = Detector(project, model_id).measurement()
    except (OSError, ValueError, stored_results.Unread):
        return {}
    return dict(measurement=digest) if digest else {}


def fingerprint(project, model_id):
    """The identity of a model as its files are now (``model_files.fingerprint``), or None when it cannot be said.
    Reads only: it neither designates, nor finishes an evaluation, nor notes a difference in the project record."""
    if listed_files.active():
        return model_files.digest_of(listed_files.digests(folder(project, model_id)) or {})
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
class EvaluationFiles(NamedTuple):
    """``same``: the stored evaluation measured the files that the model has now. None: nothing says which it measured.

    ``origin`` says who wrote the record and what it proves. ``evaluation``: the evaluation itself, about the files that
    it read. ``training``: the server, when it took the finished training into the record; not measured. ``upgrade``: the
    first start of this version, for a model from before it (``note_earlier``); not measured either. ``at``: when."""
    same: bool | None
    origin: Literal["evaluation", "training", "upgrade"] | None = None
    at: str | None = None


def evaluation_files(project, model_id, entry, present=None):
    """Was the stored evaluation of this model made with the files that the model has now? Asked here only.

    ``entry`` is the model's record. ``present``: the digests of the files, where the caller has read them; otherwise
    the files in force for the photo or the request, otherwise the folder. Reads only. Files that cannot be read now are
    not the ones that were measured."""
    root = folder(project, model_id)
    from . import stored_results
    entry = stored_results.row(project, model_id, entry)
    evaluation, noted = entry.get("evaluation") or {}, entry.get(NOTED)
    if not (evaluation.get(EVALUATED) if EVALUATED in evaluation else noted):
        return EvaluationFiles(None)
    if present is None:
        held = model_files.bundle(root)
        if held is not None:
            present = held.digests
        elif listed_files.active():
            at = evaluation.get("evaluatedAt") if EVALUATED in evaluation else noted.get("at")
            present = listed_files.digests(root, at, (noted or {}).get("files"))
            if present is None:
                return EvaluationFiles(None)
        else:
            present = model_files.digests(root)
    if EVALUATED in evaluation:  # a whole-photo classifier says it by itself
        own = evaluation[EVALUATED]
        return EvaluationFiles(bool(present) and own == model_files.digest_of(present), "evaluation",
                               evaluation.get("evaluatedAt"))
    kept = model_files.measured(root)  # an evaluation that was made after the note names its own files
    same = model_files.agree(noted["files"], present) and (kept is None or model_files.agree(kept, present))
    return EvaluationFiles(same, noted["origin"], noted["at"])


def listed_evaluation(project, model_id, entry):
    """A list may rely on the note only when no model file has changed since it.

    A missing note or a pending background reading
    cannot supply a figure. Do not turn a missing measurement into a note.
    """
    if project["task"] not in EVALUATED_TASKS:
        return True
    answer = evaluation_files(project, model_id, entry)
    if answer.same is not None:
        return answer.same
    evaluation = entry.get("evaluation") or {}
    noted = entry.get(NOTED) or {}
    recorded = (evaluation[EVALUATED] if EVALUATED in evaluation else
                noted.get("files"))
    return bool(recorded) and listed_files.unchanged_since_note(folder(project, model_id))


def other_files(project, model_id, entry=None):
    """Only a known difference invalidates an otherwise usable earlier result."""
    if project.get("task") not in EVALUATED_TASKS or not project.get("models_dir"):
        return False
    if entry is None:
        if not project.get("project_dir") or not (store.v2_dir(project) / "catalog.sqlite").is_file():
            return False  # No job record for an evaluation kept only in the model folder.
        entry = store.job_entry(project, model_id)
    return evaluation_files(project, model_id, entry).same is False


class CurrentEvaluation(BaseModel):
    """A list-sized view of a complete test measurement. No original training answers are replaced."""
    id: str
    evaluatedAt: str
    evaluated: int
    originalTotal: int
    metrics: dict[str, int | None]


def current_evaluation(project, model_id, entry, state=None, *, present=None, change=None):
    from . import model_manifests, review_counts, stored_results
    if not entry.get("evaluations") or project.get("task") not in EVALUATED_TASKS or entry.get("deletedAt"):
        return None
    entry = stored_results.row(project, model_id, entry)
    if entry.damaged:
        return None
    if state is None:
        state = store.metadata(project)[0]
    digest = None
    for item in reversed(entry.get("evaluations") or []):
        scores = item.get("metrics")
        if (not scores or item.get("partial") is not False or not item.get("readUpright")
                or not item.get(EVALUATED) or not item.get("manifestDigest")
                or item.get("trainingManifestDigest") != entry.get("manifestDigest")
                or not item.get("evaluatedAt")):
            continue
        difference = model_manifests.input_change(state, item)
        if difference and difference["change"] != "criterion":
            continue
        if not digest:
            digest = model_files.digest_of(present) if present is not None else fingerprint(project, model_id)
        if digest and digest == item[EVALUATED]:
            if difference:
                if change is not None:
                    change.update(difference, evaluatedAt=datetime.fromtimestamp(item["evaluatedAt"], timezone.utc).isoformat())
                return None
            scores = review_counts.held_scores(scores)
            fields = ("total", "correct", "wrong", "failed", "defects", "goods", "flaggedGood", "missed", "review", "recordedReview", "modelReview", "heldPasses", "falseRejects",
                      "missedLocations", "misclassifiedDefects")
            return dict(id=item["id"], evaluatedAt=datetime.fromtimestamp(item["evaluatedAt"], timezone.utc).isoformat(),
                        evaluated=item["evaluated"], originalTotal=item["originalTotal"],
                        metrics={key: scores[key] for key in fields if key in scores})
    return None


class EvaluationFilesNotice(BaseModel):
    """What a person is told where the stored evaluation is used for a decision.

    ``other``: it measured other files than the model has now. ``unrecorded``: nothing says which files it measured.
    ``noted``: the files are those of the first start of this version, which measured nothing; what the evaluation
    measured before that cannot be proved. ``reevaluatedAt``: a complete evaluation of the present files since then."""
    status: Literal["other", "unrecorded", "noted"]
    notedAt: str | None = None
    evaluatedAt: str | None = None
    reevaluatedAt: str | None = None
    canReevaluate: bool = False


def evaluation_notice(project, model_id, entry, present=None):
    """None when the evaluation is known to have measured the files that the model has now."""
    from . import model_manifests

    if listed_files.active() or project["task"] not in EVALUATED_TASKS or entry.get("deletedAt"):
        return None
    if present is None:
        present = model_files.digests(folder(project, model_id))
    from . import stored_results
    entry = stored_results.row(project, model_id, entry)
    found = evaluation_files(project, model_id, entry, present)
    if found.same and found.origin != "upgrade":
        return None
    latest = current_evaluation(project, model_id, entry, present=present)
    return dict(status="noted" if found.same else "unrecorded" if found.same is None else "other",
                notedAt=found.at if found.origin == "upgrade" else None,
                evaluatedAt=(entry.get("evaluation") or {}).get("evaluatedAt"),
                reevaluatedAt=latest["evaluatedAt"] if latest else None,
                canReevaluate=model_manifests.can_reevaluate(project, entry))


def in_doubt(notice):
    """Whether the figures of the stored evaluation may be those of other files, and no newer ones exist."""
    return bool(notice and notice["status"] != "noted" and not notice["reevaluatedAt"])


def note_training(project, model_id, entry, finished):
    """Part of the step that takes a finished training into the model's record, before anybody can designate or evaluate
    the model: which files its evaluation measured. The evaluation names them itself where the engine wrote them beside
    it (``model_files.measuring``). Otherwise the files of this moment are noted. Never over a record that exists."""
    if project["task"] not in EVALUATED_TASKS or entry.get(NOTED):
        return
    root = folder(project, model_id)
    measured = model_files.measured(root)
    files = model_files.digests(root) if measured is None else measured
    if files is None or measured is None and not files:
        log.warning("The files of model %s could not be noted at the end of its training", model_id)
        return
    entry[NOTED] = dict(files=files, origin="training" if measured is None else "evaluation",
                        at=datetime.now(timezone.utc).isoformat(), finishedAt=finished)


def note_earlier(project):
    """Once for the data of a project: the models that an earlier version finished get the record that they lack.

    Nothing proves which files their stored evaluation measured. The files of the first start of this version are noted
    (for the operating model those of its designation), and every change after that is found. The marker is kept in the
    project's own data, so data of an earlier version that is restored later has its first start then. No later start
    writes such a note: a model without a record stays without one. Returns whether this was the first start."""
    if store.metadata(project)[0].get(NOTED_ONCE):
        return False
    with photo_pages.connection(project) as db:
        names = [name for name, body in db.execute("select id,body from jobs") if _unnoted(project, name, json.loads(body))]
    if project["task"] not in EVALUATED_TASKS:
        names = []
    found = {name: model_files.digests(folder(project, name)) for name in names}  # a while for large models: no lock
    now = datetime.now(timezone.utc).isoformat()
    with store.project_lock(project), photo_pages.connection(project) as db:
        meta, _ = photo_pages.metadata(db)
        if meta.get(NOTED_ONCE):
            return False
        for name, files in found.items():
            row = db.execute("select body from jobs where id=?", (name,)).fetchone()
            entry = json.loads(row[0]) if row else {}
            operating = recorded(meta, name)
            files = operating["files"] if operating else files
            if files and _unnoted(project, name, entry):
                entry[NOTED] = dict(files=files, origin="upgrade", at=now)
                db.execute("update jobs set body=? where id=?", (json.dumps(entry), name))
        meta[NOTED_ONCE] = now
        db.execute("update meta set body=? where id=1", (json.dumps(meta),))
    return True


def _unnoted(project, model_id, entry):
    """A finished model whose record does not say which files its stored evaluation measured."""
    from . import stored_results
    if (entry.get("kind") != "training" or entry.get("last_state") != "done" or entry.get("deletedAt")
            or entry.get(NOTED)):
        return False
    checked = stored_results.row(project, model_id, entry)
    return "evaluation" not in checked.damaged and EVALUATED not in (checked.get("evaluation") or {})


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
    return dict(digest=files.digest, files=files.digests, **_measurement(project, model_id))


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
