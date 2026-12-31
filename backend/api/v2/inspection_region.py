"""Per-project inspection region (ROI) and exclusion areas.

The region is stored in the project metadata (``inspectionRegion``) with a revision number and an
append-only change history (``inspectionRegionHistory``). The rules themselves live in
``region_geometry`` so that the exported package applies exactly the same pixels and verdicts.

Where the region applies:

* training: masked pixels are painted grey in the frozen training input (classification inside the
  training manifest, other tasks in a masked copy of the family snapshot); labelled defects that touch
  a masked area refuse training;
* evaluation and re-evaluation, inspection runs, folder watches and line requests: ``prepare`` and
  ``finish`` wrap every prediction (``routes._predict``);
* the operating model: a model passes photos automatically only under a region it was evaluated with
  (its training or a later re-evaluation). Changing the region after designation holds automatic
  passes (REVIEW, ``inspection_region_changed``) until the model is re-evaluated with the new region;
* a hidden area (handling ``mask``): the project gives no automatic pass on any route (REVIEW,
  ``inspection_region_hidden``). Nothing tells where the part lay under a fixed area, so a defect that slid
  under it would pass. No setting, evaluation or field evidence lifts this; a person or another handling does;
* the package: ``metadata.json`` carries the region and ``predict.py`` applies ``region_geometry``.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from functools import lru_cache
from math import isfinite
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from typing import Literal, NamedTuple

from fastapi import APIRouter, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from . import region_geometry as geometry
from .access import ROUTES
from . import label_names, review_counts, store
from .errors import ApiV2Error, not_found

router = APIRouter(prefix="/projects/{project_id}")
# Register the access policy and the assistant exclusions here so access.py stays untouched.
ROUTES.update(inspection_region="read", set_inspection_region="manage", inspection_region_preview="read")
EXCLUSIONS.update(
    set_inspection_region="검사 영역과 가릴 영역은 담당자가 사진 위에 직접 그리고 사유를 적습니다.",
    inspection_region_preview="담당자가 검사 영역 화면에서 모델이 보는 사진을 직접 확인합니다.",
)

KEY = "inspectionRegion"
APPLIED = "inspectionRegionApplied"
"""Manifest key: the region a training or evaluation input was built with (model states never carry KEY)."""
HISTORY = "inspectionRegionHistory"
HISTORY_LIMIT = 100
SUPPORTED = ("classification", "detection", "segmentation", "anomaly")
CHANGED_REASON = "inspection_region_changed"
HIDDEN_REASON = "inspection_region_hidden"
"""Something is hidden from the model: every photo it would pass goes to a person."""
UNREADABLE_REASON = "inspection_region_unreadable"
"""The region could not be read: nobody knows what the model may see, or whether a pass still stands."""
STOPS = frozenset((HIDDEN_REASON, CHANGED_REASON, UNREADABLE_REASON))   # why a stored pass is none any more
READ_ERRORS = (OSError, ValueError, sqlite3.Error)
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
GRID = 1024


# ---------------------------------------------------------------- models

class RegionShape(BaseModel):
    kind: Literal["rect", "polygon"]
    points: list[list[float]] = Field(min_length=2, max_length=geometry.MAX_POINTS)


class ExclusionShape(RegionShape):
    handling: Literal["review", "mask"] = "review"
    name: str | None = Field(default=None, max_length=40)
    reason: str | None = Field(default=None, max_length=200)


class RegionBody(BaseModel):
    """The whole region. Empty ``include`` means the whole photo is inspected."""
    expectedRevision: int = Field(ge=0)
    include: list[RegionShape] = Field(default_factory=list, max_length=geometry.MAX_SHAPES)
    outside: Literal["review", "mask"] = "review"
    outsideReason: str | None = Field(default=None, max_length=200)
    exclude: list[ExclusionShape] = Field(default_factory=list, max_length=geometry.MAX_SHAPES)
    note: str | None = Field(default=None, max_length=200)


class RegionRecord(BaseModel):
    revision: int
    digest: str
    include: list[RegionShape]
    outside: Literal["review", "mask"]
    outsideReason: str | None = None
    exclude: list[ExclusionShape]
    masked: bool
    whole: bool
    updatedAt: str | None = None
    updatedBy: str | None = None


class RegionChange(BaseModel):
    revision: int
    digest: str
    at: str
    actor: str
    include: int
    exclude: int
    masked: bool
    whole: bool
    note: str | None = None
    activeModelId: str | None = None
    activeModelName: str | None = None


class RegionEvaluation(BaseModel):
    """Latest test cohort re-evaluated with this geometry, separate from the training scores."""
    evaluationId: str | None = None
    defectPhotos: int | None = None
    """Defective test photos in this verified reassessment, independent of the training answers."""
    originalTotal: int
    evaluated: int
    missed: int | None = None
    falseRejects: int | None = None
    review: int | None = None


RegionHold = Literal["inspection_region_hidden", "inspection_region_changed", "inspection_region_incomplete", "inspection_region_missed",
                     "inspection_region_normal_changed"]


class RegionModelStatus(BaseModel):
    latestEvaluation: RegionEvaluation | None = None
    approvalBlockedBy: RegionHold | None = None
    modelId: str
    modelDisplayName: str | None = None
    evaluated: bool
    """Whether the model was trained or re-evaluated with the current region."""
    evaluatedRevisions: list[int]
    canReevaluate: bool
    passesHeld: bool
    """Region evaluation still pending. A completed assessment can independently block approval."""


class LabelConflict(BaseModel):
    photoId: str
    name: str


class InspectionRegionState(BaseModel):
    supported: bool
    region: RegionRecord
    history: list[RegionChange]
    activeModel: RegionModelStatus | None = None
    labelConflicts: list[LabelConflict]
    labelConflictCount: int
    canEdit: bool


# ---------------------------------------------------------------- stored region

def empty(revision=0):
    return dict(revision=revision, include=[], outside="review", outsideReason=None, exclude=[],
                updatedAt=None, updatedBy=None)


def current(state):
    return state.get(KEY) or empty()


def revision(state):
    """The one reading of the region's revision, for every answer and record that states it. No region yet is 0."""
    return (state.get(KEY) or {}).get("revision", 0)


def record(region):
    region = dict(empty(), **(region or {}))
    return dict(region, digest=geometry.digest(region), masked=geometry.has_mask(region),
                whole=geometry.is_whole(region))


def digest_of(region):
    return geometry.digest(region) if region else geometry.WHOLE_PHOTO


def hidden(state):
    """Whether something is hidden from the model under ``state``, so that nothing may pass automatically."""
    return geometry.has_mask(state.get(KEY) or {})


_in_force = ContextVar("inspection_region_in_force", default=None)


@contextmanager
def using(region):
    """Every prediction and preview inside this block applies ``region`` (None: the whole photo), read once before it."""
    token = _in_force.set((region,))
    try:
        yield
    finally:
        _in_force.reset(token)


def for_prediction(project, policy_state=None):
    """The region a prediction applies: the one frozen with the run, the one of this answer, else the current one."""
    if project.get("task") not in SUPPORTED:
        return None
    if policy_state is not None and KEY in policy_state:
        return policy_state[KEY]
    if held := _in_force.get():
        return held[0]
    return store.metadata(project)[0].get(KEY)


def prepare(project, data, policy_state=None):
    """Photo bytes as the model must see them for this prediction, and the region that applied."""
    region = for_prediction(project, policy_state)
    if not region or not geometry.has_mask(region):
        return data, region
    try:
        return geometry.masked_bytes(data, region), region
    except (OSError, ValueError, SyntaxError):
        return data, region  # The model path reports the unreadable photo itself.


def finish(result, region):
    if region and isinstance(result, dict) and not result.get("processingError"):
        geometry.apply(result, region, revision=region.get("revision"))
        # A pass that was held already is marked in one of three ways, by the kind of model.
        if geometry.has_mask(region) and (result.get("verdict") == "OK" or result.get("heldModelGood")
                                          or result.get("verdictAtThreshold") == "OK"
                                          or result.get("reason") == "unverified_empty_detection"):
            result["inspectionRegion"]["heldVerdict"] = result.get("verdict")
            _hold(result, HIDDEN_REASON)
    return result


def before_hold(result):
    """The answer without the hold of a hidden area. Two runtimes get the same hold, so comparing the held answers
    would not show that one of them is more lenient."""
    verdict = (result.get("inspectionRegion") or {}).get("heldVerdict")
    return dict(result, verdict=verdict) if verdict else result


def _hold(result, reason):
    """The model's own answer stays in ``verdictAtThreshold``: a missed defect still counts as missed."""
    result.setdefault("verdictAtThreshold", "OK")
    result.update(verdict="REVIEW", reason=reason, heldModelGood=True)


def unreadable(model_id, name):
    """The answer when the region cannot be read before a prediction: a person looks at the photo."""
    return dict(modelId=model_id, name=name, verdict="REVIEW", reason=UNREADABLE_REASON,
                processingError=UNREADABLE_REASON)


def scored_digest(result):
    """The region one stored result was scored under. A photo scored without one keeps no stamp."""
    return (result.get("inspectionRegion") or {}).get("digest", geometry.WHOLE_PHOTO)


def live(project):
    """The project's settings now, or None when they cannot be read."""
    try:
        return store.metadata(project)[0]
    except READ_ERRORS:
        return None


def ever_set(state):
    """Whether the project has, or ever had, a region: without one every photo was judged whole."""
    return bool(state.get(KEY) or state.get(HISTORY))


def repeats_decision(record):
    """Whether a record of the decision ledger repeats an earlier decision. Older versions kept only one of the marks."""
    return bool(record.get("decisionSourceRun") or record.get("carriedDecision"))


def recorded_digest(record):
    """The region a ledger record was judged under, or None when it does not say. A record whose inspection kept no
    policy has an empty one, or only what was added to it later: that is not "judged on the whole photo"."""
    policy = record.get("policy")
    if not isinstance(policy, dict):
        return None
    if KEY in policy:
        return policy[KEY].get("digest") if isinstance(policy[KEY], dict) else None
    return geometry.WHOLE_PHOTO if "reviewThreshold" in policy else None


def outlived(digest, state):
    """Why an automatic pass given under the region ``digest`` (None: not known) is not handed out under the region in
    ``state`` (see ``live``), or None.

    ``pass_stops.CONDITIONS`` asks this for every exit: the current verdict of such a pass is 재검 with this reason."""
    if state is None:
        return UNREADABLE_REASON
    if hidden(state):
        return HIDDEN_REASON
    if digest is None:
        return UNREADABLE_REASON if ever_set(state) else None
    return CHANGED_REASON if digest != digest_of(state.get(KEY)) else None


def outlived_record(row, state):
    """The same for one line answer of the decision ledger, whose region is in its policy. A pass that a person gave
    here is not the model's; one that repeats an earlier decision is asked."""
    if row.get("verdict") != "합격" or (row.get("humanVerdict") and not repeats_decision(row)):
        return None
    return outlived(recorded_digest(row), state)


def recheck(project, result):
    """Just before a single photo is answered: the region may have changed while the model was running."""
    if result.get("verdict") != "OK" or project.get("task") not in SUPPORTED:
        return
    if reason := outlived(scored_digest(result), live(project)):
        _hold(result, reason)


# ---------------------------------------------------------------- evaluation evidence

class EvaluationAnswers(NamedTuple):
    """Only ids and roles are needed to cross-check a stored region evaluation."""
    task: str
    source: str | None
    ids: frozenset[str]
    defective: frozenset[str]
    good: frozenset[str]     # as ``store.normal_names`` and the labels spell them
    normal_revision: int | None = None
    others: frozenset[str] = frozenset()   # ``label_names.apart``

    def called_good(self, name):
        """Whether a model that gave this name to a photo called it good."""
        return label_names.called_good(name, self.good, self.others)


def evaluation_answers(task, state, source=None):
    from . import verdict

    photos = state["photos"]
    good, others = set(), frozenset()
    if task == "classification":
        others = label_names.apart(state)
        names = store.normal_names(state)
        good = verdict.project_normal_classes(store.all_labels(state), state)
        if good:
            good.update(names or [])
        defective = {pid for pid, photo in photos.items()
                     if good and photo.get("label") and photo["label"] not in good}
    elif task == "anomaly":
        defective = {pid for pid, photo in photos.items() if photo.get("label") == "defect"}
    elif task == "detection":
        defective = {pid for pid, photo in photos.items() if photo.get("boxes")}
    else:
        defective = {pid for pid, photo in photos.items() if photo.get("defectPixels")}
    # A recorded miss counts as a defect even if its label has the good role today.
    defective |= {pid for pid, photo in photos.items() if photo.get("recordedMiss")}
    return EvaluationAnswers(task, source, frozenset(photos), frozenset(defective),
                             frozenset(good), others=others)


@lru_cache(maxsize=256)
def _verified_region(project_dir, digest, signature):
    """Only reuse a parsed manifest while the same file, contents and permissions are in place."""
    from . import model_manifests
    manifest = model_manifests.read({"project_dir": project_dir}, digest)
    state = manifest["state"]
    region = state.get(APPLIED)
    options = manifest.get("options") or {}
    source = options.get("evaluationOf")
    answers = evaluation_answers(manifest["task"], state, source) if source else None
    if answers and answers.task == "classification":
        answers = answers._replace(normal_revision=options.get("normalRevision"))
    return digest_of(region), (region or {}).get("revision", 0), answers


def _manifest_region(project_dir, digest):
    from . import model_manifests
    try:
        path = model_manifests.directory({"project_dir": project_dir}, digest) / "manifest.json"
        if path.is_symlink() or path.parent.is_symlink():
            return None
        stat = path.stat()
        signature = stat.st_dev, stat.st_ino, stat.st_ctime_ns, stat.st_mtime_ns, stat.st_size
        return _verified_region(project_dir, digest, signature)
    except (ApiV2Error, OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def evaluated(project, model_id, entry=None):
    """Region digests (with revisions) this model was trained or re-evaluated with."""
    entry = entry if entry is not None else store.job_entry(project, model_id)
    found = {}
    digests = [entry.get("manifestDigest")] + [
        e.get("manifestDigest") for e in (entry.get("evaluations") or []) if isinstance(e, dict)
    ] if isinstance(entry.get("evaluations") or [], list) else [entry.get("manifestDigest")]
    if not entry.get("manifestDigest"):
        found[geometry.WHOLE_PHOTO] = 0
    for digest in digests:
        if digest:
            fact = _manifest_region(str(Path(project["project_dir"]).resolve()), digest)
            if fact:
                found.setdefault(fact[0], fact[1])
    return found


INCOMPLETE = "inspection_region_incomplete"


def _count(value, maximum=None):
    return type(value) is int and value >= 0 and (maximum is None or value <= maximum)


def _scored(project, item, metrics, answers=None):
    """A review with no prediction is missing evidence, never a measured zero.

    A previous version recorded a failed anomaly prediction as REVIEW with a null distance.
    Check saved calls as well as the failure counter, even when totals look complete.
    """
    total = item.get("evaluated")
    if (not _count(total) or total == 0 or not _count(item.get("originalTotal"))
            or total != item["originalTotal"] or item.get("excluded", 0) != 0 or item.get("exclusions")
            or not _count(metrics.get("missed"), total)
            or metrics.get("failed", 0) != 0 or metrics.get("total", total) != total):
        return False
    if answers is not None:
        # A cohort with no actual defects measures neither a zero miss rate nor a safe release.
        if not answers.defective or answers.task != project.get("task") or len(answers.ids) != total:
            return False
    if "photos" not in metrics:
        return answers is None  # Aggregate-only legacy evaluations without per-photo evidence.
    rows = metrics["photos"]
    if not isinstance(rows, list) or len(rows) != total:
        return False
    seen = set()
    misses = 0
    for row in rows:
        if (not isinstance(row, dict) or not isinstance(row.get("photoId"), str)
                or row["photoId"] in seen or row.get("processingError")
                or row.get("modelVerdict") not in ("OK", "NG", "REVIEW")):
            return False
        score = row.get("anomalyScore" if project.get("task") == "anomaly" else "score")
        if type(score) not in (float, int) or not isfinite(score):
            return False
        if answers is not None:
            predicted_good = row["modelVerdict"] == "OK"
            if answers.task == "classification":
                label = row.get("prediction")
                if not isinstance(label, str) or not label or not 0 <= score <= 1:
                    return False
                predicted_good |= answers.called_good(label)
            missed = row["photoId"] in answers.defective and predicted_good
            if row.get("missed") is not missed:
                return False
            misses += missed
        seen.add(row["photoId"])
    return answers is None or (seen == answers.ids and misses == metrics["missed"])


def history_record(project, item):
    """Hide unsupported zeros and counts measured under another good label. Leave the audit row intact."""
    scores = item.get("metrics") or {}
    if (told := review_counts.held_scores(scores)) is not scores:
        item, scores = dict(item, metrics=told), told
    if project["task"] not in SUPPORTED or (project["task"] != "classification" and scores.get("missed") != 0):
        return item
    fact = _manifest_region(str(Path(project["project_dir"]).resolve()), item.get("manifestDigest"))
    answers = fact[2] if fact and len(fact) > 2 else None
    changed = (answers and answers.task == "classification"
               and _normal_changed(store.without_photos(*store.metadata(project)), answers))
    if changed or (scores.get("missed") == 0 and (not fact or (answers and not answers.defective))):
        return dict(item, rankingAllowed=False, metrics=dict(scores, missed=None))
    return item


def answered_calls(project, item):
    """The calls of a stored evaluation made again, each with ``defective``. An earlier version did not write it: it is then
    read from the photos frozen with that evaluation, and stays unknown where these do not give the stored sums."""
    scores = item.get("metrics") or {}
    calls = scores.get("photos") or []
    if not calls or all("defective" in call for call in calls):
        return calls
    digest = item.get("manifestDigest")
    fact = digest and _manifest_region(str(Path(project["project_dir"]).resolve()), digest)
    answers = fact[2] if fact and len(fact) > 2 else None
    if (not answers or answers.task == "classification" and not answers.good
            or {call["photoId"] for call in calls} != answers.ids
            or any(scores.get(key) not in (None, number) for key, number in (
                ("defects", len(answers.defective)), ("goods", len(answers.ids) - len(answers.defective))))):
        return calls
    return [dict(call, defective=call["photoId"] in answers.defective) for call in calls]


NORMAL_CHANGED = "inspection_region_normal_changed"


def _normal_changed(state, answers):
    if not answers or answers.task != "classification":
        return False
    if answers.normal_revision is not None and answers.normal_revision != state.get("normalRevision", 0):
        return True
    # Older reassessments did not store a revision. A rename preserves the old spelling as
    # an alias. Dropping it, assigning the role elsewhere or choosing sorting changes the rule.
    names = store.normal_names(state)
    if names is None:
        return bool(answers.good)
    if names:
        others = label_names.apart(state)
        return not answers.good or not {label_names.meaning(name, others) for name in answers.good} <= {
            label_names.meaning(name, others) for name in names}
    return False  # Legacy projects without explicit roles use the model's original classes.


def assessment(project, state, entry, model_id=None):
    """Only an intact, complete evaluation of the current region can release a region hold."""
    if not isinstance(entry, dict) or entry.get("deletedAt"):
        return None, INCOMPLETE
    if model_id is not None:
        from . import stored_results
        entry = stored_results.row(project, model_id, entry)
        if "evaluations" in entry.damaged:
            return None, INCOMPLETE
    target = digest_of(state.get(KEY))
    directory = str(Path(project["project_dir"]).resolve())
    original = _manifest_region(directory, entry["manifestDigest"]) if entry.get("manifestDigest") else (
        geometry.WHOLE_PHOTO, 0)
    if not original:
        return None, INCOMPLETE
    changed = target != original[0]
    history = entry.get("evaluations", [])
    if not isinstance(history, list):
        return None, INCOMPLETE
    for item in reversed(history):
        digest = item.get("manifestDigest") if isinstance(item, dict) else None
        applied = _manifest_region(directory, digest) if digest else None
        if not applied:
            # Its geometry is unknown. Skipping it could reinstate an older, superseded approval.
            return None, INCOMPLETE
        if target != applied[0]:
            continue
        scores = item.get("metrics") or {}
        if (not isinstance(scores, dict) or not _count(item.get("originalTotal"))
                or not _count(item.get("evaluated"), item["originalTotal"])):
            return None, INCOMPLETE
        summary = dict(evaluationId=item.get("id") if isinstance(item.get("id"), str) else None,
                       defectPhotos=None, originalTotal=item["originalTotal"], evaluated=item["evaluated"],
                       **{key: scores.get(key) if _count(scores.get(key), item["evaluated"]) else None
                          for key in ("missed", "falseRejects")})
        # Every photo that goes to a person now, as each other place tells it.
        work = review_counts.held_scores(scores).get("review")
        summary["review"] = work if _count(work, item["evaluated"]) else None
        answers = applied[2] if len(applied) > 2 else None
        current = state if "photos" in state else store.without_photos(state, store.metadata(project)[1])
        if _normal_changed(current, answers):
            # The previous measurements remain in history. With no normal class, only a
            # historical comparison can be shown and it can never authorize a pass.
            historical = store.explicit_roles(state) and not state.get("normal_label")
            return summary if historical else None, NORMAL_CHANGED
        if ((answers and answers.source != entry.get("manifestDigest")) or not _scored(project, item, scores, answers)):
            if scores.get("failed"):
                summary.update(missed=None, falseRejects=None, review=None)
            elif summary["evaluated"] == summary["originalTotal"] and not summary["missed"]:
                summary["missed"] = None
            return summary, INCOMPLETE
        if answers:
            summary["defectPhotos"] = len(answers.defective)
        return summary, "inspection_region_missed" if summary["missed"] else None
    return None, CHANGED_REASON if changed else None


def _blocked(state, reason):
    """What keeps automatic passes closed. A hidden area does whatever an evaluation says."""
    return HIDDEN_REASON if hidden(state) else reason


def pass_context(project, model_id, state):
    if project.get("task") not in SUPPORTED or not model_id:
        return {}
    try:
        entry = store.job_entry(project, model_id)
        summary, reason = assessment(project, state, entry, model_id)
    except (ApiV2Error, OSError, ValueError, sqlite3.DatabaseError):
        summary, reason = None, INCOMPLETE
    if not state.get(KEY) and not reason:
        return {}
    reason = _blocked(state, reason)
    return dict(regionRevision=revision(state),
                regionEvaluation=summary, regionHold=reason)


def check_approval(project, model_id, state, expected_revision):
    """Do not sign a different revision from the one shown to the approver."""
    if expected_revision != revision(state):
        raise ApiV2Error(409, "region_changed", "검사 영역이 바뀌었습니다. 현재 영역과 다시 평가한 결과를 확인하십시오.")
    from . import field_evidence
    field_evidence.check_release(project, model_id, state)
    if model_id and project.get("task") == "classification" and state.get("normal_label"):
        # A saved evaluation or an approval for another good class cannot open a pass.
        from backend.engine.getitune_runtime import classifier
        from .verdict import own_good_class, project_normal_classes
        runtime = classifier(model_id, Path(project["models_dir"]))
        if runtime is not None:
            current = state if "photos" in state else store.without_photos(state, store.metadata(project)[1])
            normal = project_normal_classes(runtime.metadata["classes"], current)
            if not own_good_class(state, normal, runtime.metadata):
                raise ApiV2Error(409, "normal_label_changed",
                                 "양품 이름표가 학습 당시와 다릅니다. 이름표를 확인하거나 다시 학습하십시오.")
    reason = pass_context(project, model_id, state).get("regionHold")
    if reason == HIDDEN_REASON:
        raise ApiV2Error(409, "limitation_changed",
                         "가린 곳이 있는 프로젝트에서는 자동 합격을 허용할 수 없습니다. 검사 영역에서 가린 곳을 없애거나 처리를 바꾸십시오.")
    if reason:
        raise ApiV2Error(409, "limitation_changed",
                         "현재 검사 영역에서 시험 사진 전체를 다시 평가하고 놓친 불량이 없어야 자동 합격 기준을 낮추거나 예외를 허용할 수 있습니다.")


def approval(state, key):
    """The stored approval under ``key``, or None. No stored release (a manager exception or an early release of
    one evaluation) is returned in any model type: none is an authority (exception_policy), so no rule or gate that asks
    for one can find it. An old, unscoped record of another kind is usable only where the region was never edited."""
    from .exception_policy import RELEASE_KEYS
    if key in RELEASE_KEYS:
        return None
    record = state.get(key)
    if record and record.get("ruleRevision", 0) != state.get("passRuleRevision", 0):
        return None
    if not record or (not state.get(KEY) and not record.get("regionDigest")):
        return record
    return record if record.get("regionDigest") == digest_of(state.get(KEY)) else None


def held(project, model_id, state):
    """Automatic passes wait for a usable assessment of a changed inspection rule."""
    return bool(pass_context(project, model_id, state).get("regionHold"))


def moved(recipe, current_state):
    """A folder watch re-freezes its recipe at the next batch when the region changed."""
    policy_state = recipe.get("policyState") or {}
    return KEY in policy_state and digest_of(policy_state[KEY]) != digest_of(current_state.get(KEY))


def run_held(project, recipe, current_state):
    """A run or line request admitted under another region, or a model not evaluated with the current one."""
    if project.get("task") not in SUPPORTED:
        return False
    frozen = (recipe.get("policyState") or {}).get(KEY)
    if digest_of(frozen) != digest_of(current_state.get(KEY)):
        return True
    return held(project, recipe["modelId"], current_state)


def stamp(state):
    """What a designation record keeps of the region in force."""
    region = state.get(KEY)
    return dict(revision=(region or {}).get("revision", 0), digest=digest_of(region))


def receipt(state):
    """The inspection rule frozen at admission. Exclude free text and drawing coordinates."""
    region = state.get(KEY)
    return dict(stamp(state), masked=geometry.has_mask(region), whole=geometry.is_whole(region))


def for_reevaluation(project, state, model_id):
    """Re-evaluate with the region in force today, never with the region frozen at training."""
    live = store.metadata(project)[0].get(KEY)
    if live:
        state[KEY] = live
    else:
        state.pop(KEY, None)
    entry = state.get("jobs", {}).get(model_id)
    if entry and digest_of(live) not in evaluated(project, model_id, entry):
        # Stored training predictions were made with another region.
        state["jobs"] = dict(state["jobs"], **{model_id: dict(entry, evaluation=None)})
    return state


def same_as_training(project, model_id, state):
    """Whether stored training predictions may stand for a prediction under ``state``'s region."""
    try:
        entry = store.job_entry(project, model_id)
    except ApiV2Error:
        return False
    fact = _manifest_region(str(Path(project["project_dir"]).resolve()), entry["manifestDigest"]) \
        if entry.get("manifestDigest") else (geometry.WHOLE_PHOTO, 0)
    return bool(fact) and fact[0] == digest_of(state.get(KEY))


def package_record(project, model_id):
    """The region the package applies, and whether the model was evaluated with it."""
    if project.get("task") not in SUPPORTED:
        return None
    state = store.metadata(project)[0]
    region = current(state)
    # A corrected answer can reveal a miss even on the original, unmasked whole photo.
    entry = store.job_entry(project, model_id)
    summary, reason = assessment(project, state, entry, model_id)
    if not reason and geometry.is_whole(region) and same_as_training(project, model_id, state):
        return None
    rule = geometry.canonical(region)
    digest = geometry.digest(rule)
    return dict(rule, revision=region.get("revision"), digest=digest,
                evaluated=reason != NORMAL_CHANGED and digest in evaluated(project, model_id, entry),
                latestEvaluation=summary, approvalBlockedBy=_blocked(state, reason))


# ---------------------------------------------------------------- training input

def _photo_size(project, photo):
    width, height = photo.get("width"), photo.get("height")
    if width and height:
        return int(width), int(height)
    from PIL import Image, ImageOps
    from .model_manifests import object_path
    try:
        with Image.open(object_path(project, photo["sha256"])) as image:
            upright = ImageOps.exif_transpose(image)
            return upright.width, upright.height
    except (ApiV2Error, OSError, ValueError, KeyError):
        return None


def _touches(codes, x, y, w, h, width, height):
    gh, gw = codes.shape
    x1, y1 = max(0, int(x / width * gw)), max(0, int(y / height * gh))
    x2, y2 = min(gw, int((x + w) / width * gw) + 1), min(gh, int((y + h) / height * gh) + 1)
    return x2 > x1 and y2 > y1 and bool((codes[y1:y2, x1:x2] == geometry.MASK).any())


def _photo_conflict(project, photo, region, task):
    import numpy as np
    boxes = []
    if task == "detection":
        boxes = [(b["x"], b["y"], b["w"], b["h"]) for b in photo.get("boxes", [])]
    elif task == "anomaly":
        for shape in photo.get("labelmeShapes") or []:
            pts = shape.get("points") or []
            if pts:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                boxes.append((min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)))
    elif task == "segmentation" and photo.get("defectPixels") and photo.get("maskPng"):
        import base64
        from PIL import Image
        with Image.open(io.BytesIO(base64.b64decode(photo["maskPng"]))) as mask:
            labels = np.asarray(mask.convert("L").resize((min(GRID, mask.width), min(GRID, mask.height)),
                                                         Image.NEAREST))
        codes = geometry.raster(region, labels.shape[1], labels.shape[0])
        return bool(((labels > 0) & (codes == geometry.MASK)).any())
    if not boxes:
        return False
    size = _photo_size(project, photo)
    if not size:
        return False
    width, height = size
    scale = min(1.0, GRID / max(width, height))
    codes = geometry.raster(region, max(1, round(width * scale)), max(1, round(height * scale)))
    return any(_touches(codes, *box, width, height) for box in boxes)


def label_conflicts(project, photos, region, limit=None):
    """Labelled defects that touch a masked area: the model would learn a defect on grey pixels."""
    task = project.get("task")
    if not region or not geometry.has_mask(region) or task not in ("detection", "segmentation", "anomaly"):
        return []
    found = []
    for pid, photo in sorted(photos.items(), key=lambda item: item[1].get("name") or item[1].get("file") or ""):
        if task == "detection" and not photo.get("reviewed"):
            continue
        if _photo_conflict(project, photo, region, task):
            found.append(dict(photoId=pid, name=photo.get("name") or photo.get("file") or pid))
            if limit and len(found) >= limit:
                break
    return found


def _refuse_conflicts(conflicts):
    names = ", ".join(c["name"] for c in conflicts[:5])
    raise ApiV2Error(409, "labels_in_masked_area",
                     f"가린 영역과 겹치는 불량 표시가 있는 사진이 {len(conflicts)}장 있습니다: {names}. "
                     "영역을 재검으로 바꾸거나 표시를 고친 뒤 다시 하십시오.",
                     details=[c["photoId"] for c in conflicts])


def masked_photo(source, region=None):
    """The picture that stands in a training input as a copy: upright, and masked when the region masks pixels. Whoever
    changes these steps changes what a frozen photo of an earlier training is compared with
    (``model_manifests.frozen_difference``)."""
    from PIL import Image, ImageOps
    with Image.open(source) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    return geometry.mask_image(image, region)


def _masked_file(source, target, region):
    # Lossless, upright and without EXIF: the same pixels prepare() gives the model at inference.
    masked_photo(source, region).save(target, format="PNG")


def applied(state):
    """For a frozen manifest: the region its photos and scores were made with."""
    return state.get(KEY)


def training_state(recorded):
    """The state of a frozen manifest as a state that a training starts from.

    A manifest keeps the region of its photos under ``APPLIED`` and a project keeps its own under ``KEY``, which is
    what a training reads. Whoever starts from a manifest again asks here, so that the region is not lost."""
    state = {key: value for key, value in recorded.items() if key != APPLIED}
    if recorded.get(APPLIED):
        state[KEY] = recorded[APPLIED]
    return state


def lost_in_search(project, entry):
    """Whether this model was trained with photos that show what its search had hidden: an earlier version gave the
    region only to the first candidate. The record of its training says so itself, no region, so the comparison of its
    photos with that record finds nothing. Its search says which region there was."""
    from . import model_manifests
    if not entry.get("searchId") or not entry.get("manifestDigest"):
        return False
    try:
        if model_manifests.read(project, entry["manifestDigest"])["state"].get(APPLIED):
            return False
        search = store.job_entry(project, entry["searchId"])
        if not search.get("manifestDigest"):
            return False   # each candidate of such a search read the project itself
    except (ApiV2Error, OSError, ValueError, KeyError):
        return False       # the evaluation says what is wrong with the record
    try:
        region = model_manifests.read(project, search["manifestDigest"])["state"].get(APPLIED)
    except (ApiV2Error, OSError, ValueError, KeyError):
        region = (search.get("policy") or {}).get(KEY)   # the first candidate was deleted, and its record with it
    return geometry.has_mask(region or {})


def place_photo(original, dest, region):
    """Put one training photo into a staged training input as a person sees it: upright, and masked when the region
    masks pixels. A photo without an orientation is the sealed original itself."""
    if region and geometry.has_mask(region):
        _masked_file(original, dest, region)
    else:
        from .model_manifests import upright_copy
        os.link(upright_copy(original), dest)


def placed(original, staged, region):
    """Whether a staged file still holds the picture ``place_photo`` puts there for this original."""
    from PIL import Image, ImageOps
    try:
        with Image.open(original) as opened, Image.open(staged) as found:
            image = ImageOps.exif_transpose(opened).convert("RGB")
            if region and geometry.has_mask(region):
                image = geometry.mask_image(image, region)
            return (found.getexif().get(274, 1) == 1 and found.size == image.size
                    and found.convert("RGB").tobytes() == image.convert("RGB").tobytes())
    except (OSError, ValueError, SyntaxError):
        return False


def training_source(project, state, source):
    """A masked copy of a family snapshot. Classification masks inside its manifest instead."""
    region = state.get(KEY)
    if project.get("task") not in SUPPORTED or not region or not geometry.has_mask(region):
        return source
    conflicts = label_conflicts(project, state["photos"], region)
    if conflicts:
        _refuse_conflicts(conflicts)
    if project["task"] == "classification":
        return source
    source = Path(source)
    # The drawn defects of a segmentation input lie beside the photos. They are the truth, not a photo: nothing is
    # painted on them. A copy of an earlier version did paint them, so it is not taken again.
    drawn = "-mask.png" if project["task"] == "segmentation" else None
    key = hashlib.sha256("\n".join(
        [str(source.resolve()), geometry.digest(region), *([drawn] if drawn else [])]).encode()).hexdigest()[:40]
    inputs = store.v2_dir(project) / "family-inputs"
    inputs.mkdir(exist_ok=True)
    dest = inputs / f"region-{key}"
    if dest.is_dir():
        return dest
    stage = Path(tempfile.mkdtemp(prefix=".region-", dir=inputs))
    try:
        for path in sorted(source.rglob("*")):
            target = stage / path.relative_to(source)
            if path.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if path.suffix.lower() in IMAGE_SUFFIXES and not (drawn and path.name.endswith(drawn)):
                _masked_file(path, target, region)
            else:
                try:
                    os.link(path, target)
                except OSError:
                    shutil.copy2(path, target)
        try:
            os.rename(stage, dest)
        except OSError:
            if not dest.is_dir():
                raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return dest


# ---------------------------------------------------------------- routes

def _actor(request):
    return getattr(request.state, "team_actor", {}).get("username", "process-token")


def _model_name(request, project, model_id, entry=None):
    from .display_names import display_zone, model_reference
    try:
        entry = entry or store.job_entry(project, model_id)
        return model_reference(project, model_id, entry=entry, zone=display_zone(request))
    except Exception:  # noqa: BLE001 - a display name is optional (the model may be deleted)
        return None


def _history(request, project, state):
    names = {}
    out = []
    for change in reversed(state.get(HISTORY, [])):
        model_id = change.get("activeModelId")
        if model_id and model_id not in names:
            names[model_id] = _model_name(request, project, model_id)
        out.append({**change, "activeModelName": names.get(model_id)})
    return out


def _model_status(request, project, state, model_id):
    from . import model_manifests
    try:
        entry = store.job_entry(project, model_id)
    except (ApiV2Error, OSError, ValueError, sqlite3.DatabaseError):
        return dict(modelId=model_id, evaluated=False, evaluatedRevisions=[], canReevaluate=False,
                    passesHeld=True, approvalBlockedBy=_blocked(state, INCOMPLETE))
    found = evaluated(project, model_id, entry)
    summary, reason = assessment(project, state, entry, model_id)
    ok = digest_of(state.get(KEY)) in found and reason not in (INCOMPLETE, NORMAL_CHANGED) and (
        not summary or summary["evaluated"] > 0)
    name = _model_name(request, project, model_id, entry)
    return dict(modelId=model_id, modelDisplayName=name, evaluated=ok,
                evaluatedRevisions=sorted(set(found.values())),
                canReevaluate=model_manifests.can_reevaluate(project, entry), passesHeld=not ok,
                latestEvaluation=summary, approvalBlockedBy=_blocked(state, reason))


def _view(request, project, state, photos=None):
    from .access import allowed_actions, role
    supported = project["task"] in SUPPORTED
    region = current(state)
    conflicts = []
    if photos is not None and supported:
        conflicts = label_conflicts(project, photos, region)
    active = state.get("activeModelId")
    actor = getattr(request.state, "team_actor", None)
    return dict(supported=supported, region=record(region),
                history=_history(request, project, state),
                activeModel=_model_status(request, project, state, active) if active and supported else None,
                labelConflicts=conflicts[:20], labelConflictCount=len(conflicts),
                canEdit=supported and "manage" in allowed_actions(role(state, actor)))


def _photos(project):
    from . import photo_pages
    with photo_pages.connection(project) as db:
        return photo_pages.records(db, "photos")


@router.get("/inspection-region", openapi_extra=policy("read"))
def inspection_region(project_id: str, request: Request) -> InspectionRegionState:
    """The project's inspection region, its change history and whether the operating model was evaluated with it."""
    from . import routes
    project = routes._project(request)
    state = store.metadata(project)[0]
    return _view(request, project, state, _photos(project) if geometry.has_mask(current(state)) else None)


def _clean(text):
    text = (text or "").strip()
    return text or None


@router.put("/inspection-region", openapi_extra=policy("direct"))
def set_inspection_region(project_id: str, request: Request, body: RegionBody) -> InspectionRegionState:
    """Replace the region. Masked areas need a written reason; labelled defects in masked areas refuse the change."""
    from . import photo_pages, routes
    project = routes._project(request)
    if project["task"] not in SUPPORTED:
        raise ApiV2Error(422, "region_unsupported", "이 검사 유형에는 검사 영역을 정할 수 없습니다.")
    draft = dict(include=[s.model_dump() for s in body.include], outside=body.outside,
                 outsideReason=_clean(body.outsideReason) if body.include and body.outside == "mask" else None,
                 exclude=[])
    for shape in body.exclude:
        item = shape.model_dump()
        item.update(name=_clean(shape.name), reason=_clean(shape.reason) if shape.handling == "mask" else None)
        draft["exclude"].append(item)
    try:
        rule = geometry.canonical(draft)
    except ValueError as exc:
        raise ApiV2Error(422, "invalid_region", "검사 영역의 모양을 확인하십시오.", details=str(exc)) from None
    # Store the normalised geometry with the names and reasons people wrote.
    draft["include"] = rule["include"]
    draft["outside"] = rule["outside"]
    for item, shape in zip(draft["exclude"], rule["exclude"]):
        item.update(shape)
    if rule["include"] and rule["outside"] == "mask" and not draft["outsideReason"]:
        raise ApiV2Error(422, "reason_required", "검사 영역 밖을 가리려면 사유를 적으십시오.")
    if any(s["handling"] == "mask" and not s["reason"] for s in draft["exclude"]):
        raise ApiV2Error(422, "reason_required", "가리는 제외 영역마다 사유를 적으십시오.")
    with store.project_lock(project), photo_pages.connection(project) as db:
        meta, _ = photo_pages.metadata(db)
        previous = current(meta)
        if previous["revision"] != body.expectedRevision:
            raise ApiV2Error(409, "region_changed", "확인하는 동안 다른 사람이 검사 영역을 바꿨습니다. 다시 확인하십시오.",
                             details={"revision": previous["revision"]})
        if geometry.has_mask(draft):
            conflicts = label_conflicts(project, photo_pages.records(db, "photos"), draft)
            if conflicts:
                _refuse_conflicts(conflicts)
        if geometry.digest(draft) == geometry.digest(previous) and all(
                draft.get(k) == previous.get(k) for k in ("outsideReason", "exclude")):
            return _view(request, project, meta)
        revision = previous["revision"] + 1
        now = datetime.now(timezone.utc).isoformat()
        region = dict(draft, revision=revision, updatedAt=now, updatedBy=_actor(request))
        if geometry.digest(region) != geometry.digest(previous):
            # Reverting to an earlier shape does not reinstate the approval. Keep its original audit trail.
            store.invalidate_pass_exceptions(
                meta, _actor(request), f"검사 영역 변경으로 자동 합격 예외를 해제했습니다. 판 {previous['revision']} → 판 {revision}",
                changed_rule=False, at=now)
        meta[KEY] = region
        meta[HISTORY] = [*meta.get(HISTORY, []), dict(
            revision=revision, digest=geometry.digest(region), at=now, actor=_actor(request),
            include=len(rule["include"]), exclude=len(rule["exclude"]), masked=geometry.has_mask(region),
            whole=geometry.is_whole(region), note=_clean(body.note), activeModelId=meta.get("activeModelId"),
        )][-HISTORY_LIMIT:]
        db.execute("UPDATE meta SET body=? WHERE id=1", (json.dumps(meta),))
    return _view(request, project, meta)


@router.get(
    "/photos/{photo_id}/region-preview.jpg",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
    openapi_extra=policy("read"),
)
def inspection_region_preview(project_id: str, photo_id: str, request: Request, size: int = 2048,
                              revision: int | None = None):
    """The photo as the model sees it under the saved region: masked areas painted grey, long side ``size``."""
    from PIL import Image, ImageOps
    from . import legacy_inputs, model_manifests, photo_pages, routes
    project = routes._project(request)
    with photo_pages.connection(project) as db:
        row = db.execute("SELECT body FROM photos WHERE id=?", (photo_id,)).fetchone()
        meta, _ = photo_pages.metadata(db)
    if not row:
        raise not_found("사진")
    photo = json.loads(row[0])
    legacy_inputs.require_readable(photo)
    region = current(meta) if project["task"] in SUPPORTED else empty()
    if revision is not None and revision != region["revision"]:
        raise ApiV2Error(409, "region_changed", "검사 영역이 바뀌었습니다. 최신 판을 불러온 뒤 다시 확인하십시오.",
                         details={"revision": region["revision"]})
    edge = max(64, min(int(size), 4096))
    try:
        with Image.open(model_manifests.preserve(project, photo)) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ApiV2Error(422, "unreadable", "사진을 열 수 없습니다.") from None
    image = geometry.mask_image(image, region)
    image.thumbnail((edge, edge))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=92, subsampling=0)
    return Response(out.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "private, no-store"})
