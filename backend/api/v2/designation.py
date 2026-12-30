"""운영 모델: the one model a person designated for operation, and the append-only record of every designation.

Nothing becomes the operating model implicitly. A project keeps ``activeModelId`` (the designated model)
and ``designationHistory`` (oldest first) in its catalogue metadata, so the record travels with the project
through backup and restore. Projects from before this contract carry no history: when the server
starts, or when such a project is opened from a folder or restored, it records the model they effectively used
(the designated one, otherwise the latest completed model) as designated by migration, so nothing that worked
stops on upgrade. A project that came onto the disk after the start gets it before its first request (``repair_once``).

Line decisions and folder watches start only with a model that is currently designated. A one-off
inspection with any other model is a trial (``비운영 검사``) whose results never become field evidence.
"""
from __future__ import annotations

import copy
import hashlib
import json
import uuid
from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.assistant.catalogue import policy
from backend.engine import model_files
from backend.team_upgrade_precheck import implicit_goodbad, readable_review
from . import evidence_units, field_reviews, inspection_region, evaluation_orientation, later_results, missed_evidence, model_binding, model_description, model_version, read_form, release_answers, store, stored_results, stored_values
from .errors import ApiV2Error, NotKnownYet
from .evaluation_jobs import EvaluationPending
from .model_kind import active_model, designated, project_model_kind

router = APIRouter(prefix="/projects/{project_id}")

HISTORY = "designationHistory"
WHERE = "결과 확인의 ‘운영 모델로 지정’이나 운영 → 모델의 모델 목록에서 운영 모델을 지정한 뒤 다시 시작하십시오."
Origin = Literal["designation", "rollback", "migration", "reader"]
Warning = Literal["missed_defects", "missed_locations", "no_defect_comparison", "held_out_not_recomputed",
                  "model_files_changed", "results_unreadable", "evaluation_not_upright",
                  "evaluation_other_files", "evaluation_files_unrecorded", "classification_not_usable"]
UNREAD_RESULTS = stored_results.UNREAD


class CriterionInUse(BaseModel):
    """The criterion in use when it is not the one the stored evaluation was measured at at the training."""

    measured: float
    inUse: float
    counted: bool
    """Whether the counts beside it speak for ``inUse``. False: they are still those of ``measured``."""


class ValidationFacts(BaseModel):
    """The model's own recorded evaluation, as photos: defects it saw, defects it called good, good photos it called defective.

    ``missed`` is the one headline count every screen calls "missed defects": defective photos the model would pass
    (its verdict at the operating threshold, before the automatic-pass hold). ``missedLocations`` is a separate
    figure for detection and segmentation only: defective photos where the marked defect location was not found,
    even when the photo itself was rejected or sent to review for another reason.
    """
    split: str | None = None
    total: int | None = None
    defects: int
    missed: int
    overcalls: int | None = None
    missedLocations: int | None = None
    misclassifiedDefects: int | None = None
    """Defects classified as good, including low-confidence calls sent to review. Still blocks approval."""
    selectionMissed: int | None = None
    """Defects missed among the validation photos while the counts above describe the test photos. Blocks as well."""
    heldOutDefects: int | None = None
    """Defective test photos when the test part has none to show, so that the counts above describe validation."""
    units: int | None = None
    """The independent defects among the test photos, each part once (``evidence_units``). Only when it is another number
    than ``defects``."""
    leftOut: int | None = None
    """Defective test photos that belong to a photo the model learned from or was selected with. A miss on one still counts."""
    leftOutNames: list[str] | None = None
    criterion: CriterionInUse | None = None
    """Only for the stored-evaluation condition, and only when the criterion in use is another one."""


class Certification(BaseModel):
    """Whether a stored evaluation may open automatic pass, from which photos, and if not, why (``certification``)."""

    met: bool
    cohort: Literal["test"] | None = None
    reason: Literal["reevaluated", "no_evaluation", "validation_only", "other_criterion", "missed", "too_few"] | None = None
    notice: str | None = None
    basis: str | None = None
    """What else the counts need to be read: that they were taken again at the criterion in use, how many parts the photos
    show, and which photos are no independent evidence. Met or not."""


class KnownMisses(BaseModel):
    """The highest count that any record of the model to be designated gives. Never a sum: records share photos."""
    missed: int
    misclassifiedDefects: int
    missedLocations: int
    selectionMissed: int | None = None
    """Lower bound on validation photos with missed defects or locations. Not a false-pass count."""


class FieldAssessment(BaseModel):
    """Counts for selected field holdouts only. A trial can never support automatic pass."""
    total: int
    trial: int
    defects: int
    missed: int | None
    heldMissed: int
    goods: int
    overcalls: int | None
    review: int
    unavailable: int


class HeldOutReplay(BaseModel):
    """A recorded held-out result whose rows could not be recomputed. The stored figures stand."""
    reason: Literal["missing_photo", "missing_confidence", "duplicate_photo", "incomplete_record",
                    "confusion_mismatch", "fixed_results_mismatch", "manifest_mismatch", "used_for_selection"]
    rows: int
    unmatched: int


class ClassificationTraining(BaseModel):
    """Recorded model-list evidence, separate from a replay under the designation's normal class."""

    normal: list[str] | None = None
    designationNormal: list[str] | None = None
    evaluation: ValidationFacts | None = None
    validationMissed: int | None = None
    validationMisclassifiedDefects: int | None = None
    passThreshold: float | None = None


class PassCriterion(BaseModel):
    approvalRevision: str | None = None
    ruleRevision: int = 0
    regionRevision: int | None = None
    regionEvaluation: inspection_region.RegionEvaluation | None = None
    regionHold: inspection_region.RegionHold | None = None
    exceptionEnabled: bool | None = None
    exceptionReason: str | None = None
    minimumDefects: int
    facts: ValidationFacts | None = None
    rule: Literal["held", "stored_evaluation", "manager_exception", "legacy_allowance"]
    reason: str | None = None
    certification: Certification | None = None
    # What the exception dialog shows (exception_policy.describe). Absent where no model is designated.
    exceptionAvailable: bool | None = None
    exceptionNotice: str | None = None


class RegionStamp(BaseModel):
    revision: int
    digest: str


class DesignationEntry(BaseModel):
    viaAssistant: bool | None = None
    candidateField: FieldAssessment | None = None
    training: ClassificationTraining | None = None
    classificationMode: Literal["sorting", "inspection"] | None = None
    passCriterion: PassCriterion | None = None
    id: str
    at: str
    actor: str
    origin: Origin
    modelId: str
    modelDisplayName: str | None = None
    previousModelId: str | None = None
    previousModelDisplayName: str | None = None
    reason: str | None = None
    validation: ValidationFacts | None = None
    warning: Warning | None = None
    filesChanged: bool = False
    """The same model was designated again after its files had changed."""
    inspectionRegion: RegionStamp | None = None
    """The inspection region revision in force when the model was designated."""


class DesignationHistory(BaseModel):
    activeModelId: str | None
    previousModelId: str | None
    items: list[DesignationEntry]
    passCriterionHistory: list[dict] | None = None
    calibrationHistory: list[dict] | None = None
    """Day-one calibrations and their rollbacks, newest first (calibration.py)."""


class DesignationPhotoCounts(BaseModel):
    """The evaluation denominator and rejected good photos, independent of any missed-defect measure."""
    split: Literal["val", "test"]
    total: int
    defects: int
    overcalls: int


class InspectionRefusal(BaseModel):
    """Why a model may not inspect, by its own evaluation (``localization_gate.inspection_refusal``)."""
    reason: Literal["box_limit", "few_located", "few_photos", "evaluation_unreadable"]
    message: str


class DesignationPreview(BaseModel):
    candidatePhotos: list[DesignationPhotoCounts] | None = None
    currentPhotos: list[DesignationPhotoCounts] | None = None
    candidateField: FieldAssessment | None = None
    candidateTraining: ClassificationTraining | None = None
    currentTraining: ClassificationTraining | None = None
    normalRevision: int | None = None
    regionRevision: int = 0
    holdReason: Literal["confirmed_pass_miss", "unmeasured_pass_miss", "overdue_audit",
                        "redesignation_confirmation_required"] | None = None
    classificationMode: Literal["sorting", "inspection"] | None = None
    passCriterion: PassCriterion | None = None
    modelId: str
    modelDisplayName: str | None
    currentModelId: str | None
    currentModelDisplayName: str | None
    rollback: bool
    alreadyDesignated: bool
    candidate: ValidationFacts | None
    current: ValidationFacts | None
    candidateMisses: KnownMisses | None = None
    """Every miss that is known of the candidate, whichever record it comes from (``known_misses``)."""
    candidateTest: ValidationFacts | None = None
    currentTest: ValidationFacts | None = None
    candidateLaterResults: later_results.LaterResults | None = None
    """Set when an evaluation or a comparison that was stored after the training holds a miss under today's labels."""
    candidateHeldOut: HeldOutReplay | None = None
    candidateUnread: bool = False
    currentUnread: bool = False
    """A stored result of the model has a part that cannot be read: its figures are not known."""
    candidateReevaluation: evaluation_orientation.EvaluationRequired | None = None
    """The candidate's stored evaluation is not given: it did not measure what inspection judges."""
    currentReevaluation: evaluation_orientation.EvaluationRequired | None = None
    candidateEvaluationFiles: model_binding.EvaluationFilesNotice | None = None
    """Set when the shown evaluation is not known to have measured the files that would be designated."""
    candidateTrainingOrientation: evaluation_orientation.TrainingOrientation | None = None
    """The model learned from turned photos as stored, or that is not known: it passes nothing until a new training."""
    currentTrainingOrientation: evaluation_orientation.TrainingOrientation | None = None
    warning: Warning | None
    reasonRequired: bool
    fieldComparisonRequired: bool
    pretrainedRequired: bool = False
    evaluationBeforeChange: bool | None = None   # only for a model whose files changed (``figures_before_the_change``)
    inspectionRefusal: InspectionRefusal | None = None
    """Set when the candidate may not inspect, by its own evaluation: it cannot be designated either."""


class Designation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(default=None, max_length=500)
    expectedActiveModelId: str | None = None
    expectedNormalRevision: int | None = Field(default=None, ge=0, strict=True)
    expectedRegionRevision: int | None = Field(default=None, ge=0, strict=True)


class Designated(BaseModel):
    activeModelId: str
    entry: DesignationEntry


# ---------------------------------------------------------------- contract

def history(state) -> list[dict]:
    return list(state.get(HISTORY) or [])


def would_reenter(state, model_id):
    return state.get("activeModelId") != model_id and any(
        entry["modelId"] == model_id for entry in history(state))


def files_changed(state, model_id):
    """The operating model whose files changed since it was designated: it may be designated again (model_binding)."""
    return bool((model_binding.recorded(state, model_id) or {}).get("changedAt"))


def reentry_at(state, model_id):
    """Start of the most recent designation when the same model has served before."""
    items = history(state)
    if not items or items[-1]["modelId"] != model_id:
        return None
    entry = items[-1]
    if entry.get("previousModelId") == model_id and not entry.get("filesChanged"):
        return None
    if entry.get("filesChanged") or any(item["modelId"] == model_id for item in items[:-1]):
        return datetime.fromisoformat(entry["at"]).timestamp()
    return None


def can_designate(state, actor):
    from .access import allowed_actions, is_owner, role
    return (not actor or actor["administrator"] or
            (is_owner(state, actor) and "operate" in allowed_actions(role(state, actor))))


def require_designation_owner(request, state):
    actor = getattr(request.state, "team_actor", None)
    if not can_designate(state, actor):
        raise ApiV2Error(403, "designation_forbidden", "관리자 또는 프로젝트 소유자만 운영 모델을 지정할 수 있습니다.")


def previous_model(state) -> str | None:
    """The model designated before the current one, if any (the rollback target)."""
    items = [entry for entry in history(state) if entry.get("previousModelId") != entry["modelId"]]
    return items[-1].get("previousModelId") if items else None


def _actor(request) -> str:
    return getattr(getattr(request, "state", None), "team_actor", {}).get("username", "process-token") if request else "server"


def _name(project, model_id, zone=None):
    if not model_id:
        return None
    from .display_names import model_reference
    try:
        return model_reference(project, model_id, zone=zone)
    except ApiV2Error:
        return None


def _entry(project, *, model_id, actor, origin, previous, reason=None, validation=None, warning=None, training=None, candidate_field=None):
    return dict(id=uuid.uuid4().hex, at=datetime.now(timezone.utc).isoformat(), actor=actor, origin=origin,
                modelId=model_id, modelDisplayName=_name(project, model_id), previousModelId=previous,
                previousModelDisplayName=_name(project, previous), reason=reason,
                validation=validation, warning=warning, **({'candidateField': candidate_field} if candidate_field else {}),
                **({"training": training} if training else {}))


def _upgrade_normal_label(project, meta, counts):
    """Record the old effective good role once. Never guess between two candidate labels."""
    if project["task"] != "classification" or not implicit_goodbad(meta):
        return False
    from starlette.exceptions import HTTPException
    from . import inspection, verdict

    labels = counts.get("labels", {})
    names = {name for name, count in labels.items() if count} or set(meta.get("labels", []))
    candidates = verdict.normal_classes(names, [], None)
    label = next(iter(candidates)) if len(candidates) == 1 else None
    model = meta.get("activeModelId")
    if label and model:
        # The name in today's catalogue must also match the role used by the
        # designated model. A rename or a contradictory saved role needs review.
        try:
            _, previous = inspection._classification_roles(
                project, model, dict(meta, explicit_roles=False), labels=names)
        except (OSError, ValueError, TypeError, AttributeError, HTTPException):
            previous = set()
        if len(previous) != 1 or not store.same_label(next(iter(previous)), label):
            label = None
    meta.update(explicit_roles=True, normal_label=label, normal_aliases=[])
    if label:
        # Same operational role. Do not change the revision or cancel an existing approval here.
        reason = f"갱신 시 기존 판정에 쓰던 양품 이름표를 기록했습니다(‘{label}’)."
    else:
        store.ask_for_good_label(meta, "갱신 시 양품 이름표를 하나로 정할 수 없어 자동 합격과 라인 검사를 중지했습니다.", origin="upgrade")
        return True
    meta.setdefault("passCriterionHistory", []).append(dict(
        at=datetime.now(timezone.utc).isoformat(), actor="server", modelId=model,
        origin="upgrade", reason=reason, normalLabel=label))
    return True


def _end_missing_role(project, meta, db):
    """An earlier version deleted the good label and left its role behind."""
    return store.end_missing_role(
        project, meta, _labels_of_today(meta, db),
        lambda: db.execute("SELECT 1 FROM jobs WHERE json_extract(body,'$.kind')='training' LIMIT 1").fetchone(), origin="upgrade")


def _labels_of_today(meta, db):
    on_photos = [label for label, in db.execute("SELECT DISTINCT label FROM photos WHERE label IS NOT NULL")]
    return dict.fromkeys([*model_description.catalogue_labels(meta), *on_photos])


def _end_taken_names(project, meta, counts):
    """An earlier version let a photo bring a label with an earlier name of the good label, and it counted as good."""
    if project["task"] != "classification" or not meta.get("normal_label") or not meta.get("normal_aliases"):
        return False
    from . import label_names
    state = store.without_photos(meta, counts)
    kept = label_names.good_aliases(state)
    ended = [name for name in meta["normal_aliases"] if name not in kept]
    for name in ended:
        store.label_taken(meta, name)
    if ended:
        meta.setdefault("passCriterionHistory", []).append(dict(
            at=datetime.now(timezone.utc).isoformat(), actor="server", modelId=meta.get("activeModelId"),
            origin="upgrade", normalLabel=store.normal_label(state),
            reason=f"양품 이름표의 이전 이름(‘{'’, ‘'.join(ended)}’)을 다른 이름표가 사용하고 있어 더 이상 양품으로 판정하지 않습니다."))
    return bool(ended)


ROLE = "normal_label", "normal_aliases", "explicit_roles", "labelRenames", "normalLabelRequired"


def _keep_misses_of(project, meta, roles, db):
    """An update took the good role from a name (``roles``: what stood before). What only today's labels show as a miss under
    it goes into the record in the same commit (``label_requests.keep_all_found_misses``)."""
    from . import label_requests, missed_evidence, photo_pages, verdict
    if project["task"] != "classification":
        return
    labels = list(_labels_of_today(meta, db))
    before = store.copied(meta)
    for key in ROLE:
        before.pop(key, None)
    before.update(roles)
    if implicit_goodbad(before):
        before["explicit_roles"] = False   # such a project read the role from the name

    def good(state):
        names = [*labels, *(store.normal_names(state) or ())]
        return verdict.project_normal_classes(names, dict(state, labels=labels, photos={}))

    before.update(labels=labels, photos={})
    if good(before) <= good(dict(meta, labels=labels, photos={})):
        return
    before.update(photos=photo_pages.records(db, "photos"), jobs=photo_pages.records(db, "jobs"))
    label_requests.keep_all_found_misses(project, before, db)
    missed_evidence.settle(db, before)


_repaired = {}   # by its path, the catalogue of a project that this process has repaired


def _catalogue(project):
    """The file is another one after somebody put another copy of the project in its place."""
    path = store.v2_dir(project) / "catalog.sqlite"
    return path, path.stat().st_ino if path.is_file() else None


def repair_once(project) -> bool:
    """For ``access.enforce``: a project that came onto the disk after the start is repaired before its first request reads it."""
    path, file = _catalogue(project)
    if file and _repaired.get(path) == file:
        return False
    from .approval_revision import previewing
    reading = previewing.set(False)   # a preview of the assistant reads only; the repair is no part of what it shows
    try:
        return migrate(project)
    finally:
        previewing.reset(reading)


def migrate(project) -> bool:
    """Record earlier designations and retire a known unsafe model without choosing a substitute.

    Called when the server starts, when a project is brought in (opened from a folder or restored) and before the first
    request of one that came onto the disk since (``repair_once``): until it has run, the project has no operating model and its
    inspections are trials."""
    from . import photo_pages, routes
    if not store.is_v2_project(Path(project["project_dir"])):
        return False
    with store.project_lock(project), photo_pages.connection(project) as db:
        meta, counts = photo_pages.metadata(db)
        changed = HISTORY not in meta
        if changed:
            state = store.copied(meta, jobs=photo_pages.records(db, "jobs"))
            effective = designated(project, state) or routes._latest_model(state, kind=project_model_kind(project))
            meta[HISTORY] = []
            if effective:
                meta[HISTORY].append(_entry(project, model_id=effective, actor="server", origin="migration", previous=None))
                meta["activeModelId"] = effective
        roles = copy.deepcopy({key: meta[key] for key in ROLE if key in meta})
        if _upgrade_normal_label(project, meta, counts):
            changed = True
        if _end_taken_names(project, meta, counts):
            changed = True
        if _end_missing_role(project, meta, db):
            changed = True
        _keep_misses_of(project, meta, roles, db)
        model = meta.get("activeModelId")
        if model and db.execute("""SELECT 1 FROM jobs INDEXED BY model_input_issues
                                   WHERE json_extract(body,'$.inputFormatBlocked')=1 AND id=?""", (model,)).fetchone():
            _retire_designation(project, meta, model, INPUT_REMOVAL)
            changed = True
        if changed:
            db.execute("UPDATE meta SET body=? WHERE id=1", (json.dumps(meta),))
    _repaired.update([_catalogue(project)])
    return changed


def migrate_all(app) -> None:
    """Startup: every project that predates the explicit contract gets its migration record once."""
    import logging
    from backend.api.routes_project import _load_project_unfenced
    for directory in Path(app.state.project_dir).glob("*"):
        if directory.is_symlink() or not store.is_v2_project(directory):
            continue
        try:
            project = _load_project_unfenced(directory)
            changed = migrate(project)
            try:
                if model_binding.upgrade(project):
                    from . import session_reuse
                    session_reuse.schedule(project, store.metadata(project)[0]["activeModelId"])
            except Exception:
                # The first photo records the identity instead (``model_binding.load``). Until then no pass that the model
                # gave stands, and the steps below are still made.
                logging.getLogger(__name__).exception("The model files of %s could not be recorded at the start", directory.name)
            initialize_pass_policy(project)
            reconcile_pass_policy(project, app=app)
            from . import missed_evidence
            missed_evidence.refresh_at_start(project)
            if ((hasattr(app.state, "team_accounts") and undesignate_unapproved(project))
                    or (changed and store.metadata(project)[0].get("designationRemoval"))):
                from . import operations_status
                operations_status.queue_alerts(project)
        except Exception:
            logging.getLogger(__name__).exception("Model designation migration failed for %s", directory.name)


def require_designated(project, model_id, purpose: Literal["watch", "line"]) -> None:
    """Require the currently designated model."""
    state, _ = store.metadata(project)
    if HISTORY in state and model_id == state.get("activeModelId"):
        return
    what = "실시간 검사" if purpose == "watch" else "라인 판정"
    active = state.get("activeModelId") if HISTORY in state else None
    name = _name(project, active) or active
    current = f"현재 운영 모델은 ‘{name}’입니다." if name else "현재 지정된 운영 모델이 없습니다."
    raise ApiV2Error(409, "model_not_designated",
                     f"{what} 요청의 모델을 사용할 수 없습니다. {current} {WHERE}",
                     details={"modelId": model_id, "activeModelId": active, "activeModelDisplayName": name})


def _jobs(project):
    from . import photo_pages
    with photo_pages.connection(project) as db:
        return photo_pages.records(db, "jobs")


# ---------------------------------------------------------------- validation facts

def _counts(defects, missed, overcalls, total=None, split=None, locations=None):
    facts = stored_values.evaluation(dict(split=split, total=total, defects=defects, missed=missed,
                                          overcalls=overcalls, missedLocations=locations))
    if facts.bad or not facts["defects"]:
        return None
    if total == defects:
        facts["overcalls"] = None
    return dict(facts)


def would_pass(defective_rows):
    """Defective photos whose verdict at the threshold, before the automatic-pass hold, is a pass; None if unknown."""
    if any(row.get("verdictAtThreshold") not in ("OK", "NG", "REVIEW") for row in defective_rows):
        return None
    return sum(row["verdictAtThreshold"] == "OK" for row in defective_rows)


def has_misses(facts) -> bool:
    """A missed defect on either count keeps automatic pass closed and asks for a written reason."""
    return bool(facts and any(facts.get(key) for key in (
        "missed", "missedLocations", "misclassifiedDefects", "selectionMissed")))


VALIDATION_ONLY = "모델 선택에 쓴 검증 사진으로 측정한 결과는 자동 합격 근거로 인정하지 않습니다. "
COUNTED_AGAIN = "저장 평가를 같은 시험 사진으로 현재 판정 기준에서 다시 계산했습니다."
REEVALUATED = ("이름표를 고친 뒤 다시 평가한 결과는 자동 합격의 저장 평가 근거로 쓰지 않습니다. "
               "저장 평가 근거는 새로 학습할 때 만듭니다.")


def _percent(value):
    return f"{round(value * 100, 2):g}%"


def not_measured_here(criterion):
    """The stored evaluation speaks for another criterion and nobody measured the same photos at the present one."""
    return (f"이 기준에서 측정하지 않음 · 저장 평가는 판정 기준 {_percent(criterion['measured'])}에서 측정했고 현재 판정 기준은 {_percent(criterion['inUse'])}입니다. "
            "현재 기준에서 같은 시험 사진을 측정하기 전에는 자동 합격 근거로 인정하지 않습니다.")


def _independent(defects, units):
    return f"독립 시험 불량은 {defects:,}장이며 같은 부품을 한 번씩 세면 {units:,}건입니다."


def _left_out(facts):
    """Which test photos are no evidence, and why."""
    count, names = facts.get("leftOut"), facts.get("leftOutNames")
    if not count:
        return None
    names = [name for name in names if isinstance(name, str)] if isinstance(names, list) else []
    listed = ", ".join(names) + (f" 외 {count - len(names):,}장" if count > len(names) else "") if names else ""
    return (f"학습하거나 모델을 선택할 때 쓴 사진과 같은 부품이거나 같은 사진인 시험 불량 {count:,}장"
            f"{f'({listed})' if listed else ''}은 독립 시험 불량으로 세지 않았습니다.")


def test_defects_missing(defects, minimum, units=None):
    """The number now, the number needed and the steps that lead there. A new training alone changes nothing: photos
    of earlier trainings keep their side, and only photos added afterwards fill the test part (splits.assign).
    ``units``: the parts these photos show, when that is another number."""
    if units is not None and units != defects:
        return (f"독립 시험 불량은 {defects:,}장이며 같은 부품을 한 번씩 세면 {units:,}건입니다. 최소 {minimum:,}건이 필요합니다. "
                "시험 사진은 앞으로 추가해 이름표를 확인한 사진으로 채웁니다. "
                f"서로 다른 부품의 시험 불량이 {minimum:,}건 이상 모인 뒤 새로 학습해 주십시오.")
    return (f"독립 시험 불량은 {defects:,}장이며 최소 {minimum:,}장이 필요합니다. "
            "시험 사진은 앞으로 추가해 이름표를 확인한 사진으로 채웁니다. "
            f"시험 불량이 {minimum:,}장 이상 모인 뒤 새로 학습해 주십시오.")


def certification(facts, minimum, *, reevaluated=False) -> dict:
    """Which photos of a stored evaluation may open automatic pass, and if none, why not. Every task and screen asks here.

    Only photos that chose nothing count: not the checkpoint, not when to stop, not a cutoff. Those are the test
    photos. A result measured on validation photos is shown but never certifies, however good it is. A defect missed
    in either cohort keeps the pass closed. The counts must speak for the criterion in use (``criterion``). The number that
    has to reach the minimum is that of independent parts (``units``).
    """
    if facts is not None:
        facts = stored_values.evaluation(facts)
        if stored_values.marks(facts):
            facts = None
    criterion = (facts or {}).get("criterion")
    left = (facts or {}).get("leftOut") or 0
    photos = ((facts or {}).get("defects") or 0) - left
    units = photos if (facts or {}).get("units") is None else facts["units"]
    beside = [COUNTED_AGAIN if criterion and criterion["counted"] else None, _left_out(facts or {})]

    def basis(*more):
        said = " ".join(filter(None, (*beside, *more)))
        return dict(basis=said) if said else {}

    def closed(reason, notice, cohort=None):
        return dict(met=False, cohort=cohort, reason=reason, notice=notice, **(basis() if cohort else {}))

    if reevaluated:
        return closed("reevaluated", REEVALUATED)
    if not facts:
        return closed("no_evaluation", "자동 합격 기준에 쓸 평가 기록이 없습니다.")
    if facts.get("split") == "test":
        defects = facts.get("defects") or 0
    elif facts.get("heldOutDefects") == 0:
        defects = facts["heldOutDefects"]
    else:
        return closed("validation_only", VALIDATION_ONLY + test_defects_missing(0, minimum))
    if criterion and not criterion["counted"]:
        return closed("other_criterion", not_measured_here(criterion), "test")
    counted = f"{'시험 불량' if left else '독립 시험 불량'} {defects:,}장"
    if facts.get("split") == "test":
        for key, text in (("missed", "놓친 불량"), ("misclassifiedDefects", "양품으로 오분류"),
                          ("missedLocations", "위치를 찾지 못한 불량")):
            if facts.get(key):
                return closed("missed", f"{counted} 중 {text} {facts[key]:,}장", "test")
        if facts.get("missed") != 0:
            return closed("no_evaluation", "놓친 불량 수를 확인할 수 없는 평가 기록입니다.", "test")
    if facts.get("selectionMissed"):
        return closed("missed", f"모델 선택에 쓴 검증 사진 중 놓친 불량 {facts['selectionMissed']:,}장", "test")
    if facts.get("split") != "test":
        return closed("too_few", test_defects_missing(defects, minimum), "test")
    if units < minimum:
        return closed("too_few", test_defects_missing(photos, minimum, units), "test")
    return dict(met=True, cohort="test", reason=None, notice=None,
                **basis(_independent(photos, units) if units != photos else None))


def _with_selection(facts, photos, anomaly):
    """Add what validation missed to the counts of the test photos: it still closes the pass and asks for a reason."""
    defects = [row for row in photos if row.get("split") == "val"
               and (row.get("label") == "defect" if anomaly else row.get("defective") is True)]
    missed = sum(row.get("verdictAtThreshold") == "OK" for row in defects)
    unlocated = 0 if anomaly else sum(not any(c.get("found") for c in (row.get("perClass") or {}).values()) for row in defects)
    return dict(facts, selectionMissed=max(missed, unlocated)) if facts and max(missed, unlocated) else facts


def summarize(project, state, result) -> dict | None:
    """Missed defects and over-calls of the model's raw calls on its recorded evaluation photos; None when unknown."""
    from . import verdict as rule
    split = result.get("split")
    confusion = result.get("confusion")
    if isinstance(confusion, dict) and confusion.get("labels") and confusion.get("cells"):
        labels, cells = confusion["labels"], confusion["cells"]
        if (not isinstance(labels, list) or not isinstance(cells, list) or not all(isinstance(label, str) for label in labels)
                or len(set(labels)) != len(labels) or len(cells) != len(labels)
                or any(not isinstance(row, list) or len(row) != len(labels)
                       or any(type(n) is not int or n < 0 for n in row) for row in cells)):
            return None
        normal = rule.project_normal_classes(labels, state)
        if not normal:
            return None
        bad = [i for i, name in enumerate(labels) if name not in normal]
        good = [i for i, name in enumerate(labels) if name in normal]
        return _counts(sum(sum(cells[t]) for t in bad), sum(cells[t][p] for t in bad for p in good),
                       sum(cells[t][p] for t in good for p in bad), sum(map(sum, cells)), split)
    if project["task"] == "detection" and isinstance(result.get("defectivePhotos"), int):
        from .localization_gate import incomplete
        if incomplete(result):
            return None
        defects = result["defectivePhotos"]
        hit = result.get("photosWithMatchedDefect")
        if type(hit) is not int:
            return None
        counts = (result.get("validationPolicy") or {}).get("counts") or {}
        # Photo verdict: defective photos whose highest box stays below the review band at the saved cutoff.
        # Without that record (older results) the location count stands in, which never counts fewer misses.
        evidence = result.get("passEvidence", {})
        if not isinstance(evidence, dict):
            return None
        passes = evidence.get("falsePasses", defects - hit)
        facts = _counts(defects, passes, counts.get("rejected"), result.get("totalPhotos", counts.get("total")),
                       split or "val", defects - hit)
        return dict(facts, selectionMissed=result["selectionMissed"]) if facts and result.get("selectionMissed") else facts
    if project["task"] == "anomaly" and isinstance(result.get("photos"), list):
        rows = result["photos"]
        chosen = "test" if any(r.get("split") == "test" for r in rows) else "val"
        rows = [r for r in rows if r.get("split") == chosen]
        if any(r.get("score") is None and r.get("label") == "defect" for r in rows):
            return None
        rows = [r for r in rows if r.get("score") is not None]
        defects = [r for r in rows if r.get("label") == "defect"]
        if any(r.get("verdictAtThreshold") not in ("OK", "NG") for r in defects):
            return None
        facts = _counts(len(defects), sum(r.get("verdictAtThreshold") == "OK" for r in defects),
                        sum(r.get("label") != "defect" and r.get("verdictAtThreshold") == "NG" for r in rows),
                        len(rows), chosen)
        return _with_selection(facts, result["photos"], True) if chosen == "test" else facts
    recall = (result.get("validationRecall") or {}).get("photo")
    if isinstance(recall, dict) and type(recall.get("total")) is int and type(recall.get("hit")) is int:
        photos = result.get("photos")
        from .localization_gate import shown_split
        shown = shown_split(photos) if isinstance(photos, list) else "val"
        rows = [row for row in photos if row.get("split") == shown] if isinstance(photos, list) else None
        located = recall["total"] - recall["hit"]
        defective = [row for row in rows or [] if row.get("defective") is True]
        passes = would_pass(defective) if rows is not None and len(defective) == recall["total"] else None
        facts = _counts(recall["total"], located if passes is None else passes, None,
                        len(rows) if rows is not None else None, shown, located)
        return _with_selection(facts, photos, False) if shown == "test" else facts
    if result.get("family") == "patch":
        rows = result.get("photos") or []
        if not rows or any(not isinstance(r.get("defective"), bool)
                           or r.get("verdictAtThreshold") not in ("OK", "NG") for r in rows):
            return None
        return _counts(sum(r["defective"] for r in rows),
                       sum(r["defective"] and r["verdictAtThreshold"] == "OK" for r in rows),
                       sum(not r["defective"] and r["verdictAtThreshold"] == "NG" for r in rows),
                       len(rows), split)
    return None


def test_facts(project, state, result):
    """Missed defective photos from the held-out cohort shown on the result screen."""
    photos = [row for row in (result.get("photos") or []) if row.get("split") == "test"]
    if result.get("family") == "patch" and result.get("split") == "test":
        return summarize(project, state, result)
    if photos and project["task"] in ("anomaly", "segmentation"):
        anomaly = project["task"] == "anomaly"
        if not anomaly and any(type(row.get("defective")) is not bool for row in photos):
            return None
        defective = ([row for row in photos if row.get("label") == "defect"] if anomaly else
                     [row for row in photos if row["defective"]])
        if anomaly and any(row.get("score") is None for row in defective):
            return None
        # A person looks at a photo in the review band, so it is no miss there (``would_pass``).
        if any(row.get("verdictAtThreshold") not in (("OK", "NG") if anomaly else ("OK", "NG", "REVIEW")) for row in defective):
            return None
        locations = None
        if not anomaly and all(isinstance(row.get("perClass"), dict) and row["perClass"] for row in defective):
            locations = sum(not any(c["found"] for c in row["perClass"].values()) for row in defective)
        return _counts(len(defective), sum(row.get("verdictAtThreshold") == "OK" for row in defective),
                       None, len(photos), "test", locations)
    if result.get("split") == "test":
        return summarize(project, state, result)
    return None


def _preview_photo_counts(project, state, model_id, result):
    """Display-only counts. Good photos can measure over-rejection even without a single defective photo."""
    from . import verdict

    entry = state["jobs"].get(model_id, {})
    sizes = entry.get("splitCounts")
    photos = result.get("photos")
    if (result.get("inputFormatBlocked") or result.get("countsComplete") is False
            or not isinstance(sizes, dict) or not isinstance(photos, list) or not photos):
        return []
    task = project["task"]
    patch = result.get("family") == "patch"
    if task == "segmentation" and not patch:
        if not _segmentation_evaluation(result, sizes):
            return []
        # The figures beside these counts are those at the criterion in use.
        from .localization_gate import counted_at
        photos = counted_at(result, store.review_threshold(state))["photos"]
    elif patch or task == "anomaly":
        if patch and (type(result.get("total")) is not int or result["total"] != len(photos)):
            return []
        threshold = result.get("threshold")
        if type(threshold) not in (int, float) or not 0 <= threshold <= 1:
            return []
        labels = (result.get("confusion") or {}).get("labels", [])
        normal = verdict.project_normal_classes(labels, state) if task == "classification" else None
        seen = set()
        for row in photos:
            if not isinstance(row, dict):
                return []
            pid = row.get("photoId")
            score = row.get("score")
            if (row.get("split") not in ("val", "test") or not isinstance(pid, str) or not pid or pid in seen
                    or type(score) not in (float, int) or not 0 <= score <= 1
                    or row.get("verdictAtThreshold") != ("NG" if score >= threshold else "OK")):
                return []
            seen.add(pid)
            if patch:
                if type(row.get("defective")) is not bool or row["split"] != result.get("split"):
                    return []
                if normal is not None and (not normal or row.get("truth") not in labels
                        or (row["truth"] not in normal) != row["defective"]):
                    return []
            elif row.get("label") not in ("good", "defect"):
                return []
    else:
        return []

    counts = []
    for split in ("test", "val"):
        rows = [r for r in photos if r["split"] == split]
        if not rows:
            if not patch and sizes.get(split):
                return []
            continue
        if type(sizes.get(split)) is not int or sizes[split] != len(rows):
            return []
        if task == "anomaly" and not patch:
            good = [r for r in rows if r["label"] == "good"]
        else:
            good = [r for r in rows if not r["defective"]]
        if good:
            counts.append(dict(split=split, total=len(rows), defects=len(rows) - len(good),
                               overcalls=sum(r["verdictAtThreshold"] == "NG" for r in good)))
    return counts


def _photo_changed(exc):
    return isinstance(exc.details, dict) and bool(exc.details.get("evaluationPhoto"))


def validation_facts(request, project, state, model_id, photo_counts=None, results=None) -> dict | None:
    """None when there are no counts. A photo of the evaluation that is not the one of the training is told by name."""
    from . import routes
    import logging
    try:
        result = routes.model_results(project["id"], model_id, request)
        if not isinstance(result, dict) or result.get("deletedAt"):
            return None
        if photo_counts is not None:
            try:
                photo_counts.extend(_preview_photo_counts(project, state, model_id, result))
            except (KeyError, AttributeError, ValueError, TypeError):
                # Incomplete legacy rows must not hide any recorded misses or change the reason requirement.
                pass
        if results is not None:
            results.append(result)
        if latest := result.get("currentEvaluation"):
            if photo_counts is not None:
                photo_counts.clear()
            scores = latest["metrics"]
            return _counts(scores.get("defects"), scores.get("missed"), scores.get("falseRejects"),
                           latest["evaluated"], "test", scores.get("missedLocations"))
        return result.get("evaluationFacts")
    except NotKnownYet:
        raise   # not the same as a model without an evaluation: a manager decides on these counts
    except ApiV2Error as exc:
        if _photo_changed(exc):
            raise
        return None
    except Exception:
        # Unknown validation counts only make the designation ask for a reason; they never block it.
        logging.getLogger(__name__).warning("Validation counts unavailable for %s", model_id, exc_info=True)
        return None


def figures_before_the_change(request, project, state, model_id) -> bool:
    """Whether the shown figures of a model whose files changed were measured with the files as they were designated.

    Known only of an evaluation from before the designation. A later one may have read the new files: a detection model
    that was recorded without its evaluation, or has another threshold now, is evaluated with the files it has."""
    from . import routes

    measured = routes.model_results(project["id"], model_id, request).get("evaluatedAt")
    if measured is None:
        return True   # the evaluation of these tasks is one of the designated files, or was stored with the results
    designated = model_binding.recorded(state, model_id)["at"]

    def instant(value):
        when = datetime.fromisoformat(value)
        return when if when.tzinfo else when.replace(tzinfo=timezone.utc)

    return instant(measured) <= instant(designated)


def inspection_refusal(request, project, model_id):
    """What the result page of this model says about inspecting with it (``localization_gate.inspection_refusal``)."""
    if project["task"] not in ("detection", "segmentation"):
        return None
    from . import routes
    import logging
    try:
        return routes.model_results(project["id"], model_id, request).get("inspectionRefusal")
    except ApiV2Error:
        return None
    except Exception:
        # As with the validation counts: what cannot be read asks for a reason, it is not a finding against the model.
        logging.getLogger(__name__).warning("The evaluation of %s could not be read", model_id, exc_info=True)
        return None


def warning_for(facts) -> str | None:
    if not facts or not facts.get("defects"):
        return "no_defect_comparison"
    if facts.get("missed") or facts.get("selectionMissed"):
        return "missed_defects"
    if facts.get("missedLocations"):
        return "missed_locations"
    return None


# Every field of a preview that counts a miss, and the count of ``KnownMisses`` it belongs to. A new field is added here.
MISS_FIELDS = {"missed": "missed", "heldMissed": "missed", "validationMissed": "missed",
               "misclassifiedDefects": "misclassifiedDefects", "validationMisclassifiedDefects": "misclassifiedDefects",
               "missedLocations": "missedLocations", "selectionMissed": "selectionMissed"}


def known_misses(preview, listed=None):
    """THE ONE ANSWER to "is a miss known of this model": the numbers the dialog shows, and why a reason is required.

    It reads every record of ``preview`` that is about the candidate, at any depth: the stored validation and test, the
    comparison on line photos, the training record, the evaluation behind the pass rule, the newest evaluation under
    today's labels and region, and every later evaluation and stored comparison (``later_results``). ``listed``: the figures of the model list, which the dialog shows as well."""
    found = dict(missed=0, misclassifiedDefects=0, missedLocations=0)

    def read(value):
        if isinstance(value, dict):
            for name, item in value.items():
                if name in MISS_FIELDS:
                    if type(item) is int:
                        found[MISS_FIELDS[name]] = max(found.get(MISS_FIELDS[name], 0), item)
                else:
                    read(item)
        elif isinstance(value, list):
            for item in value:
                read(item)

    read({name: item for name, item in preview.items() if not name.startswith("current")})
    read(listed)
    return found


def _listed_metrics(request, project, state, model_id):
    """The figures of the model list for one model, or None where the list shows none."""
    from backend.engine.checkpoint_paths import trusted_job_dir
    from . import training_options

    folder, entry = trusted_job_dir(model_id, project_models_dir=project["models_dir"]), state["jobs"].get(model_id)
    if not folder or not entry:
        return None
    file = folder / ("patchcore-input.json" if project["task"] == "anomaly" else "model_meta.json")
    try:
        meta = stored_results.described(project, model_id, file.name) if not file.is_symlink() else {}
        return training_options.listed_metrics(
            request, project, folder, entry, store.copied(state, photos={}, labels=store.all_labels(state)), meta=meta,
            searched=_searched(state, model_id))[0]
    except (ApiV2Error, OSError, ValueError, KeyError, TypeError):
        return None


def _searched(state, model_id):
    """What the search that made this model recorded for it on the validation photos."""
    return next((candidate["validation"] for job in state["jobs"].values()
                 if job.get("kind") == "search" for candidate in job.get("candidates", [])
                 if candidate.get("jobId") == model_id and candidate.get("validation")), {})


REASON_CHARACTERS = 2


def reason_given(text):
    """A required reason has at least two readable characters, as the reason for calling a missed defect good has."""
    return sum(readable_review(character) for character in text or "") >= REASON_CHARACTERS


# ---------------------------------------------------------------- routes

PRETRAINED_REQUIRED = (
    "승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 사용할 수 없습니다. "
    "관리자에게 파일 설치와 사전 학습 설정 확인을 요청한 뒤 다시 학습하십시오."
)

NOT_DESIGNATED = "그래서 운영 모델로 지정할 수 없습니다."


def needs_pretrained_file(project, model_id):
    if project["task"] not in ("detection", "segmentation"):
        return False
    from backend.engine.training_recipes import dense_cache
    return model_description.needs_weights(project, model_id, dense_cache())


def held_out_sentence(problem):
    """One plain sentence for a held-out result that could not be recomputed."""
    if not problem:
        return "시험 사진 결과를 다시 계산하지 못해 저장된 결과로 판단했습니다."
    if problem.get("reason") == "manifest_mismatch":
        return "저장된 시험 사진 번호가 학습 기록과 일치하는지 확인할 수 없습니다. 다시 평가하십시오."
    return (f"시험 사진 {problem['rows']:,}장 중 {problem['unmatched']:,}장의 기록을 대조하지 못해 "
            "시험 결과를 다시 계산하지 못했고 저장된 결과로 판단했습니다.")


def classification_training(project, state, model_id, entry):
    """A change of normal class must not erase a miss from the designation review or its history."""
    if project["task"] != "classification":
        return None
    from . import training_options, verdict

    # Candidate selection can record a separate validation cohort; the main evaluation is often test only.
    missed = _searched(state, model_id).get("missed")
    record = {}
    saved = entry.get("frozenResults") or entry.get("resultSummary") or entry.get("evaluation") or {}
    labels = (saved.get("confusion") or {}).get("labels")
    trained = None
    if entry.get("manifestDigest") and isinstance(labels, list) and all(isinstance(x, str) for x in labels):
        trained = training_options.recorded_role_state(project, entry, state)
        if "labels" in trained or trained.get("photos"):
            record.update(normal=sorted(verdict.project_normal_classes(labels, trained)),
                          designationNormal=sorted(verdict.project_normal_classes(labels, state)),
                          evaluation=summarize(project, trained, saved))
    from . import classification_assessment
    same_role = bool(record.get("normal") and record["normal"] == record["designationNormal"])
    # The selection count belongs to the good class of then. After another choice the scores are replayed under
    # today's class, or the validation answer stays unknown. Where nobody recorded that class, the miss stays known.
    if record and not same_role:
        missed = None
    if type(missed) is int and missed >= 0:
        record["validationMissed"] = missed
    assessment = classification_assessment.read(project, state, model_id, entry)
    if assessment:
        val = assessment.facts("val")
        record["passThreshold"] = assessment.policy["effectiveThreshold"]
        record["validationMissed"] = val["missed"] if val else None
        # Retain the stricter warning measured by the selection job even if no
        # score survived. Never publish absence of evidence as a measured zero.
        errors = [n for n in (missed, (val or {}).get("misclassifiedDefects")) if type(n) is int and n >= 0]
        record["validationMisclassifiedDefects"] = max(errors, default=None)
        measured = assessment.facts(saved.get("split"))
        if same_role and (measured is not None or saved.get("split") != "test" or not assessment.unavailable(entry)):
            record["evaluation"] = measured
        # Otherwise keep the training-time evaluation: a held-out result that cannot be
        # replayed never reads as fewer misses than the stored record.
    return ClassificationTraining.model_validate(record).model_dump() if record else None


def _preview(request, project, model_id):
    """While a card or a designation collects what this would keep with the model, it is a reading (``read_form``)."""
    with read_form.reading() if read_form.collects() else nullcontext():
        return _compared(request, project, model_id)


def _compared(request, project, model_id):
    from . import field_evidence, routes
    from .inspection import classification_mode
    from .display_names import display_zone

    zone = display_zone(request)
    routes._model(request, project, model_id)
    state = store.read_state(project)
    current = active_model(project, state)
    from backend.engine.checkpoint_paths import trusted_job_dir
    from .training_options import held_out_problem, recorded_test_facts

    candidate_results = []

    def facts_for(mid, photos):
        if mid != model_id and model_description.unreadable(project, mid):
            return None, None, None, None, True, None
        if stored_results.damaged(project, mid):
            return None, None, None, None, True, None
        if again := evaluation_orientation.required(project, mid):
            # Nothing of that evaluation is shown as what the model does now, so nothing of it is returned either.
            return None, None, None, None, False, again
        try:
            seen = candidate_results if mid == model_id else []
            facts = validation_facts(request, project, state, mid, photos, seen)
            if seen and seen[0].get("currentEvaluation"):
                return facts, facts, None, None, False, None
            if mid != model_id and seen and seen[0].get("evaluationRequired"):
                photos.clear()
                return None, None, None, None, False, seen[0]["evaluationRequired"]
        except ApiV2Error as exc:
            # Nothing measured the model that is about to be designated, and a reason does not replace that. What the
            # model before it was measured on holds no other model back.
            if mid == model_id or not _photo_changed(exc):
                raise
            facts = None
        folder = trusted_job_dir(mid, project_models_dir=project["models_dir"])
        # Opening the first preview may have recorded the candidate's held-out results.
        entry = stored_results.row(project, mid, None if folder else state["jobs"].get(mid, {}))
        if entry.damaged:
            photos.clear()
            return None, None, None, None, True, None
        test = recorded_test_facts(project, folder, entry, state) if folder else None
        problem = held_out_problem(project, folder, entry, state) if folder else None
        return facts, test, classification_training(project, state, mid, entry), problem, False, None

    candidate_photos, current_photos = [], []
    candidate, candidate_test, training, held_out, unread, again = facts_for(model_id, candidate_photos)
    current_facts, current_test, current_training, _, current_unread, current_again = (
        facts_for(current, current_photos) if current and current != model_id else (None, None, None, None, False, None))
    # Such figures may stand and meet the criterion. The model still passes nothing, which the figures do not show.
    learned = evaluation_orientation.training(project, model_id)
    current_learned = evaluation_orientation.training(project, current) if current and current != model_id else None
    entry = state["jobs"].get(model_id, {})
    comparison = state.get("fieldComparisons", {}).get(model_id, {})
    candidate_field = comparison.get("facts", {}).get(model_id)
    field_required = False
    from .field_learning import comparison_stands, holdout_summary, trained_with_field_photos
    from_field = bool(current) and current != model_id and trained_with_field_photos(project, entry)
    if current and current != model_id and (from_field or candidate_field):
        holdout = holdout_summary(project, state)
        # A report made with other truths than the frozen photos have now is no report: it has to be made again.
        if (not holdout or holdout["unavailable"] or holdout["unverified"]
                or candidate_field and not comparison_stands(project, state, comparison)):
            candidate_field = None
            field_required = True
        elif from_field:
            field_required = bool(comparison.get("activeModelId") != current or not candidate_field
                                  or candidate_field["unavailable"] or candidate_field["total"] != holdout["count"])
    criterion = projected_criterion(project, state, model_id)
    records = dict(passCriterion=criterion, candidate=candidate, candidateField=candidate_field,
                   candidateTraining=training, candidateTest=candidate_test)
    if later := later_results.misses(project, state, model_id):
        records["candidateLaterResults"] = later
    # The figures of an evaluation that does not stand are not given, so the list's are not asked about either.
    new_test = candidate_results and candidate_results[0].get("currentEvaluation")
    listed = None if again or unread else _listed_metrics(request, project, state, model_id)
    if new_test:
        # A new test cannot erase a miss on the validation set. Use the record to
        # decide whether a reason is needed, but do not call it a current measurement.
        records["candidateTraining"] = classification_training(project, state, model_id, stored_results.row(project, model_id))
    misses = known_misses(records, listed)
    warning = warning_for(candidate)
    if misses["missed"] or misses["misclassifiedDefects"] or misses.get("selectionMissed"):
        # Require a reason under either role and on every cohort. Never add counts across cohorts.
        warning = "missed_defects"
    elif warning is None and misses["missedLocations"]:
        warning = "missed_locations"
    if new_test:
        records["candidateTraining"] = None
        misses = known_misses(records)
    if again and warning != "missed_defects":
        warning = "evaluation_not_upright"
    if warning is None and held_out:
        # The stored figures stand, but nobody could check them against the photos: ask why.
        warning = "held_out_not_recomputed"
    if warning is None and files_changed(state, model_id):
        # The evaluation below was made with the files as they were.
        warning = "model_files_changed"
    if unread:
        warning = "results_unreadable"
    shown = not unread and not again and (candidate or candidate_test or any((listed or {}).values()))
    # Opening the preview may have made the evaluation that is asked about.
    files = model_binding.evaluation_notice(project, model_id, store.job_entry(project, model_id)) if shown else None
    if warning is None and model_binding.in_doubt(files):
        warning = "evaluation_other_files" if files["status"] == "other" else "evaluation_files_unrecorded"
    if files and files["status"] != "noted" and not new_test:
        # An earlier miss can demand an explanation. The earlier figures cannot
        # describe today's model or enter the new designation as its validation.
        records.update(candidate=None, candidateTraining=None, candidateTest=None)
        candidate_photos.clear()
        misses = known_misses(records)
    stopped = {}
    if files_changed(state, model_id):
        stopped["evaluationBeforeChange"] = bool(records.get("candidate")) and figures_before_the_change(
            request, project, state, model_id)
    mode = classification_mode(project, model_id, state)
    if warning is None and mode != "sorting" and project["task"] in model_binding.EVALUATED_TASKS and candidate_results:
        # Ask exactly what the first card asks, reusing the evaluation already read for this preview.
        from .report_tables import model_rows
        result, _, _, policy, rows, known = model_rows(request, project, model_id, recorded_result=candidate_results[0])
        use = result.get("modelUse")
        if not use and (policy.get("regionMismatch") or policy.get("regionHold")):
            # The rows are of the evaluated region. A later change holds passes but cannot remove a reason to ask.
            from .model_use import display
            use = display(project, state, model_id, result, dict(policy, regionMismatch=None, regionHold=None), rows, known)
        if (use or {}).get("code") == "not_usable":
            warning = "classification_not_usable"
    hold = None
    if mode != "sorting" and project["task"] in ("classification", "detection", "segmentation", "anomaly"):
        # Show the stop in the preview itself, even if the separate workload forecast fails.
        hold = field_evidence.model_stop(project, model_id, state)
        if not hold and (would_reenter(state, model_id) or files_changed(state, model_id)):
            hold = field_evidence.REENTRY_REASON
    return state, current, dict(
        modelId=model_id, modelDisplayName=_name(project, model_id, zone),
        currentModelId=current, currentModelDisplayName=_name(project, current, zone),
        rollback=bool(current and previous_model(state) == model_id),
        alreadyDesignated=current == model_id and not files_changed(state, model_id),
        classificationMode=mode, holdReason=hold,
        normalRevision=state.get("normalRevision", 0) if project["task"] == "classification" else None,
        regionRevision=inspection_region.stamp(state)["revision"],
        **records, candidateMisses=misses, currentTraining=current_training,
        candidatePhotos=candidate_photos or None, currentPhotos=current_photos or None,
        current=current_facts, currentTest=current_test, candidateHeldOut=held_out,
        candidateUnread=unread, currentUnread=current_unread,
        **({"candidateReevaluation": again} if again else {}),
        **({"currentReevaluation": current_again} if current_again else {}),
        **({"candidateEvaluationFiles": files} if files else {}),
        **({"candidateTrainingOrientation": learned} if learned else {}),
        **({"currentTrainingOrientation": current_learned} if current_learned else {}),
        warning=warning, reasonRequired=warning is not None, fieldComparisonRequired=field_required,
        pretrainedRequired=needs_pretrained_file(project, model_id),
        inspectionRefusal=inspection_refusal(request, project, model_id), **stopped)


# The digest of everything a designation is judged by. The assistant's card sends it back with the approval.
EVIDENCE_HEADER = "X-Modu-Designation-Evidence"
# On a card only: the evaluation it shows was computed for it and is kept when the model is designated.
UNRECORDED_HEADER = "X-Modu-Designation-Unrecorded"
# Left out: names, which may change, and the project's own settings, which have revisions of their own.
_JUDGED = ("currentModelId", "candidate", "candidateTest", "candidateTraining", "candidateField", "candidateHeldOut",
           "candidatePhotos", "current", "currentTest", "currentTraining", "currentPhotos", "holdReason", "warning",
           "fieldComparisonRequired", "pretrainedRequired", "candidateMisses", "candidateLaterResults", "candidateUnread",
           "currentUnread", "inspectionRefusal", "evaluationBeforeChange")


def _records(project, model_id):
    """The stored evaluation itself: which photos, and what the model answered for each of them."""
    try:
        entry = store.job_entry(project, model_id)
    except ApiV2Error:
        entry = {}   # whether the model exists is decided by routes._model, not here
    # When the photos were measured is not what was measured: a card's own reading is repeated before the designation.
    kept = {key: {k: v for k, v in entry[key].items() if k != "evaluatedAt"} if isinstance(entry.get(key), dict)
            else entry.get(key) for key in ("frozenResults", "evaluation", "resultSummary", "evaluations")}
    return hashlib.sha256(json.dumps(kept, sort_keys=True, default=str).encode()).hexdigest()


def _evidence(project, model_id, preview, records):
    judged = {key: preview.get(key) for key in _JUDGED}
    return hashlib.sha256(json.dumps([judged, records, model_version.version(project, model_id)],
                                     sort_keys=True, default=str).encode()).hexdigest()


def _model_changed(current):
    return ApiV2Error(409, "designation_changed", "확인하는 동안 운영 모델이 바뀌었습니다. 내용을 다시 확인하십시오.",
                      details={"activeModelId": current})


def _reviewed(request, project, model_id):
    """A preview and the evaluation it was read from. The first reading of a model evaluates it, so the preview is
    read again when the records moved under it. As a card this keeps nothing (``read_form.would_record``).
    What a person sets must be the same in every reading: a second one never takes over another person's change."""
    records, first = _records(project, model_id), None
    for _ in range(3):
        answer = _preview(request, project, model_id)
        state, current = answer[:2]
        if first is None:
            first = (current, state.get("normalRevision", 0), inspection_region.stamp(state)["revision"])
        if current != first[0]:
            raise _model_changed(current)
        _check_revision(state, *first[1:])
        found = _records(project, model_id)
        if found == records:
            break
        records = found
    return answer, records


@router.get("/models/{model_id}/designation-preview", response_model=DesignationPreview, response_model_exclude_unset=True,
            responses={202: {"model": EvaluationPending}}, openapi_extra=policy("read"))
def designation_preview(project_id: str, model_id: str, request: Request, response: Response):
    """What designating this model changes, and its recorded validation next to the current model's."""
    from . import evaluation_jobs, routes
    project = routes._project(request)

    def read():
        # A card keeps nothing. It says instead which evaluation the designation will keep with the model.
        with read_form.collecting() if read_form.active() else nullcontext({}) as unrecorded:
            (_, _, preview), records = _reviewed(request, project, model_id)
            response.headers[EVIDENCE_HEADER] = _evidence(project, model_id, preview, records)
        if any(measured == model_id for measured, _ in unrecorded):
            response.headers[UNRECORDED_HEADER] = "1"
        return release_answers.public(preview)

    return evaluation_jobs.answered(read)


def _check_revision(state, normal, region):
    """Reject both a stale dialog and a change while server-side evaluation is running."""
    if normal is not None and normal != state.get("normalRevision", 0):
        raise ApiV2Error(409, "designation_changed",
                         "확인하는 동안 양품 이름표가 바뀌었습니다. 창을 닫고 지정할 모델의 평가 결과를 다시 확인하십시오.",
                         details={"setting": "normal"})
    if region is not None and region != inspection_region.stamp(state)["revision"]:
        raise ApiV2Error(409, "region_changed",
                         "확인하는 동안 검사 영역이 바뀌었습니다. 창을 닫고 현재 영역의 평가 결과를 다시 확인하십시오.")


def designate(request, project, model_id, body: Designation | None):
    """Make ``model_id`` the operating model with a record; the same action rolls back to the previous model."""
    require_designation_owner(request, store.metadata(project)[0])
    body = body or Designation()
    # The evaluation behind the preview may take a while; it runs outside the project lock. The write below reads
    # everything again under the lock and refuses when anything it was judged by changed meanwhile. A model without its
    # stored evaluation gets it first (``model_binding``), so that making it later is no such change.
    from .model_manifests import refusing
    with refusing():
        model_binding.finish_evaluation(project, model_id, designating=True)
    field_reviews.counted(project)   # the reading below says whether what was found in the field holds this model
    measured = {}   # what the reading below had to measure. It is kept with the designation, under the lock
    with read_form.with_recorded(measured):
        (checked, current, preview), records = _reviewed(request, project, model_id)
    evidence_changed = ApiV2Error(412, "designation_evidence_changed",
                                  "확인한 뒤 지정할 모델의 평가 결과나 모델 파일이 바뀌어 지정하지 않았습니다. "
                                  "평가 결과를 다시 확인하십시오.")
    evidence = _evidence(project, model_id, preview, records)
    if request.headers.get(EVIDENCE_HEADER, evidence) != evidence:
        raise evidence_changed
    if "expectedActiveModelId" in body.model_fields_set and body.expectedActiveModelId != current:
        raise _model_changed(current)
    _check_revision(checked, body.expectedNormalRevision, body.expectedRegionRevision)
    if current == model_id and not files_changed(checked, model_id):
        raise ApiV2Error(409, "already_designated", "이미 운영 모델입니다.")
    if preview.get("pretrainedRequired"):
        raise ApiV2Error(409, "pretrained_required", PRETRAINED_REQUIRED)
    compare_first = ApiV2Error(409, "field_comparison_required", "운영 모델과 고정 평가셋에서 먼저 비교하십시오.")
    if refusal := preview.get("inspectionRefusal"):
        raise ApiV2Error(409, "model_may_not_inspect", f"{refusal['message']} {NOT_DESIGNATED}",
                         details={"reason": refusal["reason"]})
    if preview["fieldComparisonRequired"]:
        raise compare_first
    reason = (body.reason or "").strip() or None
    if preview["reasonRequired"] and not reason_given(reason):
        if reason:
            raise ApiV2Error(422, "reason_required", "지정 사유를 읽을 수 있는 글자로 두 글자 이상 적으십시오.",
                             details={"warning": preview["warning"]})
        message = {"missed_defects": "놓친 불량 또는 불량을 양품으로 오분류한 사진이 있습니다. 지정 사유를 적으십시오.",
                   "classification_not_usable": "평가 결과가 검사에 부적합합니다. 지금 지정하려면 사유를 적으십시오.",
                   "results_unreadable": UNREAD_RESULTS + " 지정 사유를 적으십시오.",
                   "missed_locations": "평가에서 위치를 찾지 못한 불량 사진이 있는 모델입니다. 지정 사유를 적으십시오.",
                   "held_out_not_recomputed": held_out_sentence(preview.get("candidateHeldOut")) + " 지정 사유를 적으십시오.",
                   "evaluation_not_upright": evaluation_orientation.sentence(preview["candidateReevaluation"]) + " 지금 지정하려면 사유를 적으십시오."
                                             if (preview.get("candidateReevaluation") or {}).get("status") == "inputs" else
                                             evaluation_orientation.CHECKING + " 지금 지정하려면 사유를 적으십시오."
                                             if (preview.get("candidateReevaluation") or {}).get("checking") else
                                             "저장된 평가가 사진을 검사와 다른 방향으로 읽었거나 방향을 확인할 수 없어 다시 평가가 "
                                             "필요한 모델입니다. 지금 지정하려면 사유를 적으십시오.",
                   "evaluation_other_files": "표시한 평가는 지금의 모델 파일로 한 것이 아닙니다. 지금 파일의 결과를 보려면 다시 평가하고, "
                                             "지금 지정하려면 사유를 적으십시오.",
                   "evaluation_files_unrecorded": "표시한 평가를 지금의 모델 파일로 한 것인지 기록이 없습니다. 지금 파일의 결과를 보려면 "
                                                  "다시 평가하고, 지금 지정하려면 사유를 적으십시오.",
                   "model_files_changed": model_binding.RESTORE_FILES + " "
                                          + ("표시한 평가는 바뀌기 전 파일의 결과입니다. "
                                             if preview.get("evaluationBeforeChange") else "")
                                          + "다시 지정하는 사유를 적으십시오."}.get(
            preview["warning"], "비교할 검증 불량이 없는 모델입니다. 지정 사유를 적으십시오.")
        raise ApiV2Error(422, "reason_required", message, details={"warning": preview["warning"]})
    from . import drift_reference, drift_watch
    # Measuring the evaluation photos may take a while. A failure only leaves the watch without a reference.
    reference = drift_reference.build(request, project, model_id)
    model_description.require(project, model_id)
    files = model_binding.identity(project, model_id)  # a designation without one is refused and stores nothing
    if (preview["candidate"] or preview.get("candidateEvaluationFiles")) and not preview.get("candidateReevaluation"):
        with read_form.with_recorded(measured):
            now = model_binding.evaluation_notice(project, model_id, store.job_entry(project, model_id), files["files"])
        if model_binding.in_doubt(now) and not model_binding.in_doubt(preview.get("candidateEvaluationFiles")):
            raise ApiV2Error(409, "designation_changed",
                             "확인하는 동안 모델 파일이 바뀌었습니다. 창을 닫고 지정할 모델의 평가 결과를 다시 확인하십시오.",
                             details={"setting": "files"})
    with store.transaction(project) as fresh:
        require_designation_owner(request, fresh)
        if active_model(project, fresh) != current:
            raise _model_changed(active_model(project, fresh))
        _check_revision(fresh, preview.get("normalRevision"), preview.get("regionRevision"))
        if preview.get("candidateField"):
            # A frozen photo may have been decided again, and the comparison made again as well: then its new figures were
            # neither shown nor explained, and may ask for a reason.
            from .field_learning import comparison_stands
            report = fresh.get("fieldComparisons", {}).get(model_id, {})
            if (not comparison_stands(project, fresh, report)
                    or report.get("facts", {}).get(model_id) != preview["candidateField"]):
                raise compare_first
        # Nothing read before the lock is saved: the same reading again, over the same records and model file.
        with read_form.collecting() as recorded:
            (_, _, preview), records = _reviewed(request, project, model_id)
            if _evidence(project, model_id, preview, records) != evidence:
                raise evidence_changed
        read_form.record(fresh["jobs"], recorded)
        reference = drift_reference.build(request, project, model_id, reference)
        with read_form.with_recorded(recorded):
            entry = record_designation(project, fresh, request, model_id,
                                       origin="rollback" if preview["rollback"] else "designation",
                                       reason=reason, validation=preview["candidate"], warning=preview["warning"],
                                       training=preview.get("candidateTraining"),
                                       candidate_field=preview.get("candidateField"), files=files)
        drift_watch.designated(fresh, model_id, reference, drift_watch.position(store.v2_dir(project)))
    if recorded:
        evaluation_orientation.schedule(project)   # as after an evaluation that a page made
    drift_reference.resume_if_waiting(request, project, reference)
    from . import session_reuse
    session_reuse.schedule(project, model_id)
    return dict(activeModelId=model_id, entry=entry)


def record_designation(project, state, request, model_id, *, origin, files, **facts):
    """``files``: ``model_binding.identity`` of the model, read before the project lock was taken."""
    require_designation_owner(request, state)
    current = active_model(project, state)
    state.pop("autoOkOverride", None)
    state.pop("autoPassException", None)
    state.pop("legacyUnverifiedPass", None)
    state.pop("designationRemoval", None)
    from .shown import by_assistant
    entry = _entry(project, model_id=model_id, actor=_actor(request), origin=origin, previous=current, **facts)
    entry.update(by_assistant(request))
    if project["task"] == "classification":
        # Freeze the mode in effect here. A later role change must not reinterpret the designation.
        from .inspection import classification_mode
        entry["classificationMode"] = classification_mode(project, model_id, state)
    if model_binding.differs(state, model_id, files):
        # Other files than before under the same name: as after a return of a retired model, no pass rests on what the
        # earlier files earned (reentry_at).
        entry["filesChanged"] = True
    state["activeModelId"] = model_id
    model_binding.record(state, model_id, files, origin)
    if project["task"] in ("classification", "detection", "segmentation", "anomaly"):
        entry["passCriterion"] = projected_criterion(project, state, model_id)
        entry["inspectionRegion"] = inspection_region.stamp(state)
    state[HISTORY] = [*history(state), entry]
    return entry


@router.get("/designations", response_model=DesignationHistory, response_model_exclude_unset=True, openapi_extra=policy("read"))
def designations(project_id: str, request: Request):
    """Every designation of the operating model, newest first. Readable by every project role, inspectors included."""
    from . import calibration, routes
    from .display_names import display_zone

    zone = display_zone(request)
    project = routes._project(request)
    state, _ = store.metadata(project)
    state = store.copied(state, jobs=_jobs(project))
    items = []
    for record in reversed(history(state)):
        item = release_answers.record(dict(record))
        if item.get("viaAssistant") is not True:
            item.pop("viaAssistant", None)
        if item.get("validation") and not item["validation"].get("defects"):
            item["validation"] = None
        for id_key, name_key in (("modelId", "modelDisplayName"), ("previousModelId", "previousModelDisplayName")):
            model_id, recorded = item.get(id_key), item.get(name_key)
            entry = state["jobs"].get(model_id, {})
            if not recorded or (entry and entry.get("displayName") is None):
                item[name_key] = _name(project, model_id, zone) or recorded
        items.append(item)
    return dict(activeModelId=active_model(project, state), previousModelId=previous_model(state), items=items,
                **({"passCriterionHistory": state["passCriterionHistory"]} if state.get("passCriterionHistory") else {}),
                **({"calibrationHistory": calibration.public_history(state)} if state.get("calibrationHistory") else {}))


DEFAULT_DEFECT_MINIMUM = 30
MINIMUM_FLOOR = DEFAULT_DEFECT_MINIMUM


def minimum_defects(state):
    """The stored-evaluation minimum in force. It can be raised freely and never goes below the floor: a lower value an
    earlier version stored is read as the floor (and put back on upgrade, ``reset_low_minimum``)."""
    stored = state.get("autoPassMinimumDefects", MINIMUM_FLOOR)
    return stored if type(stored) is int and stored >= MINIMUM_FLOOR else MINIMUM_FLOOR


class PassCriterionChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(max_length=500)
    minimumDefects: int | None = Field(default=None, ge=1, strict=True)
    allowException: bool | None = Field(default=None, strict=True)
    expectedModelId: str | None
    expectedRevision: str = Field(pattern=r"^[0-9a-f]{64}$")
    confirmation: str | None = Field(default=None, max_length=32)
    expectedReleaseRevision: str | None = None
    expectedRuleRevision: int = Field(default=0, ge=0, strict=True)
    expectedRegionRevision: int = Field(default=0, ge=0, strict=True)


def _segmentation_evaluation(saved, split_counts):
    """Restore the same validation snapshot the result screen derives after freezing the rows."""
    from .localization_gate import segmentation_counts, validation_recall
    from .verdict import detection_verdict

    rows = saved["photos"]
    threshold = saved.get("threshold")
    if not isinstance(rows, list) or type(threshold) not in (int, float) or not 0 <= threshold <= 1:
        return None
    seen = set()
    sizes = {"val": 0, "test": 0}
    for row in rows:
        if not isinstance(row, dict) or row.get("split") not in sizes or type(row.get("defective")) is not bool:
            return None
        photo = row.get("photoId")
        if not isinstance(photo, str) or not photo or photo in seen:
            return None
        seen.add(photo)
        sizes[row["split"]] += 1
        # A rejected photo can still have no matched defect. Require both independent measurements.
        score = row.get("score")
        if type(score) not in (float, int) or not 0 <= score <= 1:
            return None
        raw = detection_verdict([dict(confidence=score)] if score else [], threshold)
        if raw != row.get("verdictAtThreshold"):
            return None
        matches = row.get("perClass")
        if not matches or not isinstance(matches, dict):
            return None
        targets = 0
        for values in matches.values():
            if not isinstance(values, dict):
                return None
            for name in ("found", "missed"):
                value = values.get(name)
                if type(value) is not int or value < 0:
                    return None
                targets += value
        if bool(targets) != row["defective"]:
            return None
    if not isinstance(split_counts, dict) or any(
            type(split_counts.get(key, 0)) is not int or split_counts.get(key, 0) != n for key, n in sizes.items()):
        return None
    recall = validation_recall("segmentation", saved, segmentation_counts(rows))
    recorded = saved.get("validationRecall") or {}
    # An earlier version always recorded the validation photos here.
    earlier = validation_recall("segmentation", saved, segmentation_counts(rows, "val"), "val")
    if recorded and not any(all(recorded["photo"][key] == one["photo"][key] for key in ("hit", "total"))
                            for one in (recall, earlier)):
        return None
    evidence = saved.get("passEvidence") or {}
    if not isinstance(evidence, dict):
        return None
    val = [row for row in rows if row["split"] == "val" and row["defective"]]
    passes = would_pass(val)
    if (evidence.get("defectiveValidationPhotos", len(val)) != len(val)
            or evidence.get("falsePasses", passes) != passes):
        return None
    return dict(saved, validationRecall=recall)


class PassFacts(dict):
    """The facts of a stored evaluation, and by which record it counts for the present files of the model
    (``model_binding.EvaluationFiles``). An upgrade note dates a record, but proves no measurement."""
    files: model_binding.EvaluationFiles | None = None


def _test_or_validation(project, state, saved):
    """The counts of the test photos when the result has some, else those of the validation photos.

    Both cohorts must be measured. What validation missed is carried along (``selectionMissed``): it closes the pass."""
    if project["task"] == "detection" and saved.get("family") != "patch":
        if "selectionMissed" in saved and saved["selectionMissed"] is None:
            return None  # a validation photo could not be measured
        return summarize(project, state, saved)
    rows = saved.get("photos")
    if project["task"] not in ("anomaly", "segmentation") or saved.get("family") == "patch" or not isinstance(rows, list):
        return summarize(project, state, saved)
    anomaly = project["task"] == "anomaly"
    parts = {split: [row for row in rows if row.get("split") == split] for split in ("val", "test")}
    from .localization_gate import segmentation_counts, validation_recall

    def measured(split):
        part = dict(saved, photos=parts[split])
        if not anomaly:
            part["validationRecall"] = validation_recall("segmentation", part, segmentation_counts(parts[split]))
        return summarize(project, state, part)

    validation = measured("val")
    if not parts["test"]:
        return validation
    # A known but unmeasured test defect cannot be cleared by a different cohort.
    defective = any(row.get("label") == "defect" if anomaly else row.get("defective") is not False for row in parts["test"])
    if not defective:
        return dict(validation, heldOutDefects=0) if validation else None
    test = test_facts(project, state, saved)
    if test is None or (validation is None and any(
            row.get("label") == "defect" if anomaly else row.get("defective") is not False for row in parts["val"])):
        return None
    return _with_selection(test, rows, anomaly)


def _differs(measured, in_use):
    return measured is not None and abs(measured - in_use) > 1e-9


def _at_criterion_in_use(project, state, model_id, folder, saved):
    """``(result, criterion)``: the stored result of the training, counted at the criterion in use.

    ``criterion`` is None while the criterion in use is the measured one. Only what the training recorded for its own
    photos is read. Anomaly and segmentation keep a score for each photo, so their verdicts are taken again, and for a
    segmentation the places as well (``localization_gate.counted_at``). A detector
    also has to find the marked places at the new cutoff: it uses the measurement the same model files made on the same
    photos (``Detector.recorded_evaluation``) and says so while there is none. Classification is counted in
    ``classification_assessment``."""
    task, override = project["task"], state.get("review_threshold")
    if saved.get("family") == "patch" or task not in ("anomaly", "segmentation", "detection"):
        return saved, None
    if task == "detection":
        from backend.engine.getitune_detection import Detector
        from .verdict import detection_threshold
        measured = saved.get("confidenceThreshold")
        if not all((folder / name).is_file() for name in ("detector.onnx", "model_meta.json", "getitune-input.json")):
            # Without its files nothing can be measured again.
            if override is None or measured is None:
                return saved, None
            return saved, dict(measured=measured, inUse=float(override), counted=False) if _differs(measured, override) else None
        detector = Detector(project, model_id)
        if not detector.unchanged():
            return None, None
        in_use = detection_threshold(detector.meta, override)
        if not _differs(measured, in_use):
            return saved, None
        criterion = dict(measured=measured, inUse=in_use, counted=False)
        evaluation = detector.recorded_evaluation(override)
        if not evaluation or any(evaluation.get(key) != saved.get(key) for key in ("split", "totalPhotos", "defectivePhotos")):
            return saved, criterion
        from .routes import _detection_results
        return _detection_results(project, model_id, state, evaluation, suspend=True), dict(criterion, counted=True)
    rows, measured = saved.get("photos"), saved.get("threshold")
    if not isinstance(rows, list) or measured is None and override is None:
        return saved, None
    if task == "segmentation":
        # Also at the measured criterion: the training counted an area as found however unsure the model was of it.
        from .localization_gate import counted_at
        in_use = store.review_threshold(state)
        return counted_at(saved, in_use), dict(measured=measured, inUse=in_use, counted=True) if _differs(measured, in_use) else None
    from .anomaly import assessment, verdict
    text = model_files.stored(folder / "patchcore-input.json")
    recipe = json.loads(text) if text is not None else {}
    in_use = assessment([dict(row) for row in rows], state, model_id, recipe.get("targetReviewShare"),
                        require_release=recipe.get("anomalyPolicyVersion") == 3)["threshold"]
    if measured is not None and not _differs(measured, in_use):
        return saved, None
    counted = dict(saved, threshold=in_use, photos=[dict(row, verdictAtThreshold=verdict(row.get("score"), in_use)) for row in rows])
    return counted, None if measured is None else dict(measured=measured, inUse=in_use, counted=True)


def stored_pass_facts(project, state, model_id, but_region=False):
    """The counts behind the stored-evaluation condition at the criterion in use. ``certification`` says whether they
    may open it.

    A model evaluated again on corrected labels or with photos left out ends here, before any criterion is looked at:
    those evaluations are kept with the job (``evaluations``) and never count.

    ``but_region``: the counts as if the inspection region were the measured one. They only say why a photo waits
    (``model_criterion``) and allow nothing."""
    if model_id is None or project["task"] not in ("classification", "anomaly", "detection", "segmentation"):
        return None
    from backend.engine.checkpoint_paths import trusted_job_dir
    from .missed_evidence import keep_misses
    from .training_options import _saved_results

    try:
        folder = trusted_job_dir(model_id, project_models_dir=project["models_dir"])
        entry = stored_results.row(project, model_id)
        # Re-evaluations use updated labels. Their metric "total" includes good
        # photos and their miss count follows the gated verdict. Neither establishes
        # a raw zero-miss comparison on the required number of defective photos.
        if entry.get("evaluations") or ("frozenResults" in entry and not entry["frozenResults"]):
            return None
        from . import model_manifests
        current = state
        if entry.get("manifestDigest") and "evaluationInputs" not in state:
            # A frozen inspection recipe carries its own thresholds, not the photo catalogue.
            current = store.metadata(project)[0]
        change = model_manifests.input_change(current, entry)
        if entry.damaged or change and not (but_region and change["change"] == "region"):
            return None
        # An evaluation that read turned photos as stored did not measure what inspection judges.
        if not evaluation_orientation.stands(project, model_id, entry):
            return None
        # Nor did one of other files, or one that does not say which files it measured.
        measured_files = model_binding.evaluation_files(project, model_id, entry)
        if not measured_files.same:
            return None

        def of_these_files(facts):
            facts = PassFacts(evidence_units.counted(current, entry, facts, strict=True) or {})
            if not facts:
                return None
            facts.files = measured_files
            return facts

        saved = _saved_results(project, folder, entry) if folder else None
        if not saved or entry.get("deletedAt"):
            return None
        # Read both cohorts from the same current evaluation. Designation history
        # describes what the operator saw then, even after that evidence is removed.
        if "photos" not in state:
            state = store.without_photos(state, store.metadata(project)[1])
        if project["task"] == "segmentation" and saved.get("family") != "patch" and saved.get("photos"):
            saved = _segmentation_evaluation(saved, entry.get("splitCounts") or saved.get("splitCounts"))
            if not saved:
                return None
        saved, criterion = _at_criterion_in_use(project, state, model_id, folder, saved)
        if not saved:
            return None
        facts = _test_or_validation(project, state, saved)
        if facts and criterion:
            facts = dict(facts, criterion=criterion)
        if facts and saved.get("usedForSelection") and facts.get("split") == "test":
            return None  # contradictory record
        if project["task"] == "classification" and saved.get("family") != "patch":
            from . import classification_assessment
            assessment = classification_assessment.read(project, state, model_id, entry)
            if assessment:
                # Keep exactly the existing cohort and class-error guard. A partial or
                # conflicting score record cannot certify the stored evaluation.
                measured = assessment.facts(saved.get("split"))
                if (not facts or not measured or measured["misclassifiedDefects"] != facts["missed"]
                        or measured["defects"] != facts["defects"] or measured["total"] != facts["total"]):
                    return None
                policy = assessment.policy
                if _differs(policy.get("selectedThreshold"), policy["effectiveThreshold"]):
                    measured = dict(measured, criterion=dict(measured=policy["selectedThreshold"],
                                                             inUse=policy["effectiveThreshold"], counted=True))
                retained = keep_misses(project, state, model_id, entry, measured, assessment)
                return retained and of_these_files(retained)
        retained = keep_misses(project, state, model_id, entry, facts)
        return retained and of_these_files(retained)
    except (ApiV2Error, OSError, TypeError, ValueError, KeyError, AttributeError, IndexError, ArithmeticError):
        return None


def projected_criterion(project, state, model_id):
    if project["task"] not in ("classification", "detection", "segmentation", "anomaly"):
        return None
    from . import drift_watch
    projected = state if state.get("activeModelId") == model_id else dict(
        state, activeModelId=model_id, autoPassException=None, autoOkOverride=None, legacyUnverifiedPass=None)
    # What a designation decides is the stored evaluation. It ends an earlier drift hold, and the watch starts to look
    # at the new model's photos only then: the dialog says so in a sentence of its own.
    projected = {**projected, drift_watch.HOLD: None, drift_watch.SETTINGS: dict(holdAt="off")}
    return operating_criterion(project, projected, model_id)


def _unread(project, model_id):
    try:
        return missed_evidence.unreadable(project, model_id, store.job_entry(project, model_id))
    except ApiV2Error:
        return []  # The model is gone.


def unlearned(project, state, model_id):
    """Why the labels of today hold the passes of this operating model: a defect label that it never learned, or a record
    that does not say what it learned. None: they do not."""
    from . import classification_gate, model_description

    spatial = project.get("task") in ("detection", "segmentation") and bool(project.get("models_dir"))
    if not (model_id and state.get("activeModelId") == model_id and
            (spatial or project.get("task") == "classification" and not state.get("normalLabelRequired"))
            and state.get("photoLabels") != []):
        return None
    try:
        classes = model_description.require(project, model_id).get("classes")
    except model_description.Unread:
        return UNREAD_RESULTS
    return "label_added_after_training" if classification_gate.unlearned_defect(state, classes, spatial=spatial) else None


def model_criterion(project, state, model_id, facts):
    """Check the labels of today even when the evaluation itself was cached or frozen."""
    inventory = getattr(facts, "files", None) and facts.files.origin == "upgrade"
    if inventory:
        facts = None
    criterion = pass_criterion(state, model_id, facts, reevaluated=not facts and reevaluated(project, model_id))
    if not facts and criterion["certification"]["reason"] == "no_evaluation" and model_id:
        from . import model_manifests
        entry = (state.get("jobs") or {}).get(model_id)
        if entry is None and state.get("evaluationInputs") and project.get("project_dir"):
            entry = store.job_entry(project, model_id)
        if inventory:
            criterion["certification"]["notice"] = "이전 평가에 쓴 모델 파일을 확인할 수 없습니다." + release_answers.said(
                " 다시 학습하십시오.", "")
        elif entry and "evaluationInputs" in state and (change := model_manifests.input_change(state, entry)):
            criterion["certification"]["reason"] = "other_criterion"
            criterion["certification"]["notice"] = (evaluation_orientation.sentence(dict(status="inputs", **change)) +
                                                       " 다시 학습하십시오.")
            if change["change"] == "region":
                measured = stored_pass_facts(project, state, model_id, True)
                if (measured and measured.files.origin != "upgrade"
                        and pass_criterion(state, model_id, measured)["rule"] != "held"):
                    criterion["regionHold"] = inspection_region.CHANGED_REASON  # Nothing else holds this model.
    if reason := unlearned(project, state, model_id):
        criterion.update(rule="held", reason=reason)
    return criterion


def held_reason(criterion):
    """The reason of a photo that the criterion holds. The changed region is named only where it alone holds."""
    if criterion["rule"] == "held":
        if criterion["reason"] == "label_added_after_training":
            return "label_added_after_training"
        return inspection_region.CHANGED_REASON if criterion.get("regionHold") == inspection_region.CHANGED_REASON else "pass_candidate_held"


def reevaluated(project, model_id):
    """Whether the model was evaluated again on corrected labels, which ends the use of its stored evaluation."""
    try:
        return bool(model_id and store.job_entry(project, model_id).get("evaluations"))
    except (ApiV2Error, OSError, KeyError, TypeError):
        return False  # without its record the model has no stored evaluation either


def operating_criterion(project, state, model_id):
    from .routes import _approval_revision

    criterion = model_criterion(project, state, model_id, stored_pass_facts(project, state, model_id))
    if model_id and criterion["rule"] == "held" and not criterion["reason"] and _unread(project, model_id):
        criterion["reason"] = UNREAD_RESULTS
    criterion.update(inspection_region.pass_context(project, model_id, state))
    from . import exception_policy
    criterion.update(exception_policy.describe(project, state, model_id, criterion))
    # Operations status only loads the active job. Use information common to that
    # view and the full transaction, including A -> B -> A model / approval changes.
    decisions = state.get("passCriterionHistory") or []
    designations = state.get(HISTORY) or []
    criterion["approvalRevision"] = _approval_revision(dict(
        model=model_id, criterion=criterion, normalRevision=state.get("normalRevision"),
        threshold=state.get("review_threshold"), target=store.miss_rate_target(state),
        designation=designations[-1].get("id") if designations else None,
        decisions=len(decisions), last=decisions[-1] if decisions else None,
    ))
    return criterion


def approval_basis(state, criterion, threshold, *, minimum=None, policy=None):
    """Keep the approved measurements with the event. Never backfill them from today's project."""
    basis = dict(minimumDefects=minimum or criterion["minimumDefects"], reviewThreshold=threshold,
                 regionRevision=criterion.get("regionRevision", 0), facts=criterion["facts"],
                 missRateTarget=store.miss_rate_target(state))
    if criterion.get("regionEvaluation"):
        basis["regionEvaluation"] = criterion["regionEvaluation"]
    if policy and policy.get("fieldEvidence") is not None:
        basis.update(fieldDefects=policy.get("independentDefects"), fieldMissed=policy.get("independentMisses"))
    return basis


def pass_criterion(state, model_id, facts, *, reevaluated=False):
    """The one rule that decides whether the stored evaluation allows an automatic pass.

    Only a stored evaluation on photos that chose nothing (``certification``) allows it, when it meets the minimum
    with no missed defect and no unlocated defect. No
    manager exception, release or starting mode does (exception_policy): a release stored by an earlier version
    is not read here, so it cannot pass a photo in any model type.

    A drift hold of the model (drift_watch.py) holds it as well, and so does a watch that has not seen a full window in
    range since the designation or the last release; they only ever turn an allowance into ``held``.
    field_evidence.current_controls asks without them and carries each as its own reason.
    """
    minimum = minimum_defects(state)
    certified = certification(facts, minimum, reevaluated=reevaluated)
    result = dict(minimumDefects=minimum, facts=facts, rule="held", reason=None, certification=certified,
                  ruleRevision=state.get("passRuleRevision", 0), exceptionEnabled=False, exceptionReason=None)
    if not model_id or state.get("activeModelId") != model_id or state.get("normalLabelRequired"):
        return result
    facts = stored_values.evaluation(facts) if facts is not None else None
    if not isinstance(state.get("photoLabels"), list):
        return result
    if certified["met"] and facts and not stored_values.marks(facts) and not has_misses(facts):
        result.update(rule="stored_evaluation", reason=None)
    if result["rule"] != "held":
        from . import drift_watch
        if drift_watch.held(state, model_id):
            result.update(rule="held", reason=drift_watch.CRITERION_REASON)
        elif reason := drift_watch.unwatched_text(state, model_id):
            result.update(rule="held", reason=reason)
    return result


def reviewed_criterion(project, state, model):
    """Bind this page to the reviewed evidence and writes, including changes away and back."""
    criterion = operating_criterion(project, state, model)
    writes = state.get("passCriterionHistory") or []
    assignments = history(state)
    settings = {key: state.get(key) for key in (
        "autoPassException", "autoOkOverride", "legacyUnverifiedPass", "goodOnlyStartingMode",
        "missRateTarget", "review_threshold", "normal_label", "normal_aliases",
    )}
    reviewed = [project["id"], model, criterion, settings, len(writes), writes[-1:],
                len(assignments), assignments[-1:]]
    return criterion, hashlib.sha256(json.dumps(reviewed, sort_keys=True).encode()).hexdigest()


def _required_confirmation(criterion, body):
    if body.minimumDefects is not None and body.minimumDefects < criterion["minimumDefects"]:
        return "기준 완화"
    return None


@router.put("/pass-criterion", response_model=PassCriterion, openapi_extra=policy("direct", PassCriterionChange))
def change_pass_criterion(project_id: str, request: Request, body: PassCriterionChange):
    return save_pass_criterion(project_id, request, body, legacy=True)


def save_pass_criterion(project_id: str, request: Request, body: PassCriterionChange, *, legacy=False):
    """Check the reviewed state and append history in one transaction for both routes."""
    from . import routes

    project = routes._project(request)
    reason = body.reason.strip()
    if not readable_review(reason):
        raise ApiV2Error(422, "reason_required", "변경 사유에 읽을 수 있는 문자를 입력하십시오.")
    if body.minimumDefects is None and body.allowException is None:
        raise ApiV2Error(422, "reason_required", "자동 합격 기준을 변경할 값과 사유를 입력하십시오.")
    with store.transaction(project) as state:
        require_designation_owner(request, state)
        if body.minimumDefects is not None and body.minimumDefects < MINIMUM_FLOOR:
            raise ApiV2Error(422, "minimum_below_floor",
                             f"저장 평가의 최소 불량 장수는 {MINIMUM_FLOOR}장보다 적게 정할 수 없습니다. "
                             "그보다 많게는 정할 수 있습니다.")
        model = active_model(project, state)
        # Keep the original route's 409 response to a different model.
        if legacy and model != body.expectedModelId:
            raise ApiV2Error(409, "designation_changed", "현재 운영 모델을 다시 확인하십시오.")
        criterion, revision = reviewed_criterion(project, state, model)
        minimum = minimum_defects(state)
        if body.allowException:
            from . import exception_policy
            exception_policy.require_available(project, state, model)
        if body.allowException or (body.minimumDefects is not None and body.minimumDefects < minimum):
            if state.get("normalLabelRequired"):
                raise ApiV2Error(409, "normal_label_required", "양품 이름표를 먼저 지정하십시오.")
            inspection_region.check_approval(project, model, state, body.expectedRegionRevision)
            if body.expectedRuleRevision != state.get("passRuleRevision", 0):
                raise ApiV2Error(409, "policy_changed", "판정 기준이 바뀌었습니다. 현재 기준과 자동 합격 근거를 다시 확인하십시오.")
        expected = request.headers.get("if-match")
        # Before designation the edit is scoped to the project minimum, with no model approval.
        if model is None and revision != body.expectedRevision:
            raise ApiV2Error(412, "pass_criterion_changed", "운영 모델이나 자동 합격 기준이 바뀌었습니다. 현재 기준을 다시 확인하십시오.")
        if expected is not None and expected != criterion["approvalRevision"]:
            raise ApiV2Error(409, "criterion_changed", "자동 합격 기준이나 근거가 바뀌었습니다. 현재 내용을 다시 확인하십시오.")
        policy = None
        threshold = state.get("review_threshold")
        if body.expectedReleaseRevision is not None:
            roles = routes._roles(project, state)
            policy = roles.get("validationPolicy") or {}
            if body.expectedReleaseRevision != policy.get("releaseRevision"):
                raise ApiV2Error(409, "criterion_changed", "자동 합격 근거가 바뀌었습니다. 현장 확인 결과를 다시 확인하십시오.")
            threshold = roles["reviewThreshold"]
        if project["id"] != project_id or model != body.expectedModelId or revision != body.expectedRevision:
            raise ApiV2Error(412, "pass_criterion_changed", "운영 모델이나 자동 합격 기준이 바뀌었습니다. 현재 기준을 다시 확인하십시오.")
        if model is None and body.allowException is not None:
            raise ApiV2Error(409, "designation_changed", "현재 운영 모델을 다시 확인하십시오.")
        if body.confirmation != _required_confirmation(criterion, body):
            raise ApiV2Error(422, "criterion_confirmation_required", "현재 기준과 변경 내용을 확인하고 확인 문구를 정확히 입력하십시오.")
        # A clear request may be retried. Keep prior decisions intact without
        # recording another withdrawal or a minimum that never changed.
        changed_minimum = body.minimumDefects if body.minimumDefects != minimum else None
        allow = body.allowException
        if allow is False and not state.get("legacyUnverifiedPass") and not any(
            (state.get(key) or {}).get("enabled") for key in ("autoPassException", "autoOkOverride")
        ):
            allow = None
        if allow is None:
            # A changed criterion is a changed fact: any release stored earlier goes with it, counted for the
            # administrator. (An explicit withdrawal below records itself.)
            from . import exception_policy
            exception_policy.withdraw(project, state)
        if changed_minimum is None and allow is None:
            return release_answers.public(criterion)
        now = datetime.now(timezone.utc)
        record = dict(at=now.isoformat(), actor=_actor(request),
                      modelId=model, reason=reason, minimumDefects=changed_minimum,
                      previousMinimumDefects=minimum, ruleRevision=state.get("passRuleRevision", 0),
                      reviewThreshold=state.get("review_threshold"), allowException=allow)
        state.setdefault("passCriterionHistory", []).append(record)
        if changed_minimum is not None:
            state["autoPassMinimumDefects"] = changed_minimum
        if allow is not None:
            # Only a withdrawal gets here: an exception is refused above for every type.
            state.pop("autoPassException", None)
            state.pop("autoOkOverride", None)
            state.pop("legacyUnverifiedPass", None)
        return release_answers.public(operating_criterion(project, state, model))


def initialize_pass_policy(project):
    from . import photo_pages

    with store.project_lock(project), photo_pages.connection(project) as db:
        meta, _ = photo_pages.metadata(db)
        # Earlier manager releases did not identify the cutoff or targets the owner approved.
        # Do not revive them under the current rule, even if it happens to be the default.
        exception = meta.get("autoPassException") or {}
        expired = exception.get("enabled") and "ruleRevision" not in exception
        if expired:
            store.invalidate_pass_exceptions(
                meta, "server", "이전 버전에서 예외를 허용한 판정 기준을 확인할 수 없어 자동 합격 예외를 해제했습니다.",
                origin="upgrade")
        if meta.get("autoPassPolicyVersion") == 1 and not expired:
            return
        meta["autoPassPolicyVersion"] = 1
        if (not expired and project["task"] == "anomaly" and meta.get("goodOnlyStartingMode") == "pass_while_unverified"
                and meta.get("activeModelId")):
            meta["legacyUnverifiedPass"] = meta["activeModelId"]
        db.execute("update meta set body=? where id=1", (json.dumps(meta),))


UPGRADE_REMOVAL = "승인된 사전 학습 파일 사용을 확인할 수 없어 운영 모델 지정이 해제되었습니다. 모델과 검사 기록은 보존되었습니다."
INPUT_REMOVAL = ("학습 또는 평가에 원본을 온전히 읽을 수 없는 사진이 포함되어 운영 모델 지정을 해제했습니다. "
                 "기존 검사 기록을 확인하고, 사진 형식을 바로잡은 뒤 처음부터 다시 학습하십시오.")


def _retire_designation(project, meta, model, reason):
    meta["activeModelId"] = None
    meta.pop("autoOkOverride", None)
    meta.pop("autoPassException", None)
    meta.pop("legacyUnverifiedPass", None)
    meta["designationRemoval"] = _entry(project, model_id=model, actor="server", origin="migration",
                                        previous=model, reason=reason)


def withdraw_unavailable_exceptions(project):
    """Turn off every stored automatic-pass release (an exception, a release of one evaluation, the unverified starting
    mode). No model type has one (exception_policy); this keeps the stored state and the count shown to the
    administrator in line with that."""
    from . import exception_policy, photo_pages

    if not store.is_v2_project(Path(project["project_dir"])):
        return False
    with store.project_lock(project), photo_pages.connection(project) as db:
        meta, _ = photo_pages.metadata(db)
        if not exception_policy.withdraw(project, meta):
            return False
        db.execute("update meta set body=? where id=1", (json.dumps(meta),))
    return True


MISS_TARGET_RESET = ("불량을 놓칠 수 있는 비율의 목표가 기본값({default})보다 느슨하게({previous}) 저장되어 있어 "
                     "기본값으로 되돌렸습니다. 이 목표에서만 열려 있던 자동 합격은 닫았고, 합격 후보는 사람이 확인합니다.")
MINIMUM_RESET = ("저장 평가의 최소 불량 장수가 {floor}장보다 적게({previous}장) 저장되어 있어 {floor}장으로 올렸습니다. "
                 "이 기준에서만 열려 있던 자동 합격은 닫았고, 합격 후보는 사람이 확인합니다.")


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _reset_stale_setting(project, *, key, notice, value, stale, message):
    """Put a stored setting that is looser than the rule in force back to it and close the gates it opened.

    Atomic in effect and safe to run again: the gates are rewritten for the state the reset will leave *before* it is
    saved, so an interruption leaves the loose value stored and the next run does everything again, and no run can
    leave a gate open on a value that has been reset. Returns the previous value, or None when nothing was reset."""
    from . import field_evidence, photo_pages

    if not store.is_v2_project(Path(project["project_dir"])):
        return None
    with store.project_lock(project):
        with photo_pages.connection(project) as db:
            meta, _ = photo_pages.metadata(db)
        previous = meta.get(key)
        if previous is None or not stale(previous):
            return None
        text = message(previous)

        def reset(target):
            target.pop(key, None)
            # The setting is part of the decision rule: approvals and in-flight runs of the looser rule expire with it.
            store.invalidate_pass_exceptions(target, "server", text, origin="upgrade")

        after = store.read_state(project)
        reset(after)
        passed = field_evidence.change_target(project, after)
        with photo_pages.connection(project) as db:
            meta, _ = photo_pages.metadata(db)
            reset(meta)
            # The decisions that passed automatically while the looser value was in force, for a person to look at again.
            meta["passesBeforeTightening"] = passed
            meta[notice] = dict(at=datetime.now(timezone.utc).isoformat(), previous=previous, value=value,
                                reason=text, passedEarlier=len(passed))
            db.execute("update meta set body=? where id=1", (json.dumps(meta),))
    return previous


def reset_loose_miss_target(project):
    """Reset a miss-rate target looser than the shipped default to the default and close the gates it opened.

    Returns the previous value, or None when nothing was reset."""
    default = store.DEFAULT_MISS_RATE_TARGET
    return _reset_stale_setting(
        project, key="missRateTarget", notice="missTargetReset", value=default,
        stale=lambda previous: _number(previous) and previous > default + 1e-12,
        message=lambda previous: MISS_TARGET_RESET.format(default=f"{default:.0%}", previous=f"{previous:.0%}"))


def reset_low_minimum(project):
    """Raise a stored-evaluation minimum below the floor to the floor and close the gates it opened.

    Returns the previous value, or None when nothing was reset."""
    return _reset_stale_setting(
        project, key="autoPassMinimumDefects", notice="minimumReset", value=MINIMUM_FLOOR,
        stale=lambda previous: not (type(previous) is int and previous >= MINIMUM_FLOOR),
        message=lambda previous: MINIMUM_RESET.format(floor=MINIMUM_FLOOR, previous=previous))


def reconcile_pass_policy(project, *, app=None):
    """Bring the stored automatic-pass policy in line with the rules in force. Idempotent and cheap when nothing is
    stale. Runs when the server starts, when a project is opened or restored, and whenever the facts a stored release or
    target depended on change (a new evaluation, a changed criterion, a new designation)."""
    if not store.is_v2_project(Path(project["project_dir"])):
        return False
    model_binding.note_earlier(project)
    from . import model_manifests, photo_pages
    with store.project_lock(project), photo_pages.connection(project) as db:
        meta = photo_pages.metadata(db)[0]
        if _compared_by_letters(project, db, meta):
            for key in ("evaluationInputs", evidence_units.KEY):
                meta.pop(key, None)
        if not {"evaluationInputs", evidence_units.KEY} <= meta.keys() and db.execute(
                "select 1 from jobs where json_extract(body,'$.manifestDigest') is not null limit 1").fetchone():
            model_manifests.check_catalogue(project, db, meta, photo_pages.records(db, "jobs"))
            if "evaluationInputs" in meta:
                db.execute("update meta set body=? where id=1", (json.dumps(meta),))
    released = withdraw_unavailable_exceptions(project)
    reset = reset_loose_miss_target(project)
    raised = reset_low_minimum(project)
    evaluation_orientation.schedule(project, app=app)   # in the background: no start and no opening waits for photos
    return bool(released or reset is not None or raised is not None)


def _compared_by_letters(project, db, meta):
    """An earlier version took another label that only looks like the good one for the good label when it compared the photos
    with a training. In a project that has such a label its answers are asked anew, once."""
    from . import input_answers, label_names
    if project["task"] != "classification" or "evaluationInputs" not in meta or not meta.get("normal_label"):
        return False
    state = dict(meta, photos={}, labels=list(_labels_of_today(meta, db)))
    return bool(label_names.apart(state)) and not input_answers.kept(db)


def undesignate_unapproved(project):
    from backend.engine.training_recipes import dense_cache
    from backend.team_upgrade_precheck import records_unapproved_weights
    from . import photo_pages

    if project["task"] not in ("detection", "segmentation"):
        return
    with store.project_lock(project), photo_pages.connection(project) as db:
        meta, _ = photo_pages.metadata(db)
        model = meta.get("activeModelId")
        if not model or not records_unapproved_weights(Path(project["project_dir"]), model, dense_cache()):
            return
        _retire_designation(project, meta, model, UPGRADE_REMOVAL)
        db.execute("update meta set body=? where id=1", (json.dumps(meta),))
    return True


def describe_field_policy(facts, criterion):
    """The gate of the operating model as it is shown: the reasons of the stored evaluation and the region first, the
    release lock last (``field_evidence.hold_for_release``)."""
    from . import field_evidence

    facts = dict(facts, passCriterion=criterion)
    if field_evidence.held_by_release_only(facts):
        facts.update(reason=None, reviewAllNormal=False)
    if (criterion.get("regionHold") and (
            criterion["regionHold"] == inspection_region.HIDDEN_REASON or facts.get("autoOkOverride") or facts.get("reason") not in
            ("scratch_initialization", "rotated_pass_not_offered", "insufficient_localization", "overdue_audit", "unverifiable_inputs",
             "confirmed_pass_miss", "unmeasured_pass_miss"))):
        return dict(facts, reason=criterion["regionHold"], reviewAllNormal=True, closedAgainReason=None,
                    autoOkOverride=None, verified=False, additionalZeroMissDefectsNeeded=None)
    field_held = facts.get("reviewAllNormal") or (facts.get("reason") and not facts.get("autoOkOverride"))
    if criterion["rule"] == "held" and not field_held:
        return dict(facts, reason="stored_evaluation_required", reviewAllNormal=True,
                    autoOkOverride=None, verified=False, additionalZeroMissDefectsNeeded=None)
    return field_evidence.hold_for_release(facts)
