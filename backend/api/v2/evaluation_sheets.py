"""품목 평가표: may the operating model be used more widely for this item? A frozen record, never a setting.

A sheet states, with their denominators, how many defective parts would have passed (정답이 불량인 부품 중 합격 후보)
and how much re-check work people had, and concludes ``expandable`` only when nothing speaks against it. It changes
no verdict, no threshold and no authority; it reads the decision ledger and the model's frozen input manifest.

What counts (every rule errs on the side of holding):

* The model and the criterion are fixed first. ``fixed_at`` is the latest of: the model's designation, every change of
  a part of its criterion (good label, inspection region, enhancement, cut-offs; a change back is one more change), the
  last record it made under another criterion. Only records after it belong to a sheet.
* The period chooses what is counted as new evidence. It never chooses what is known: which records show one part or
  one picture, which defects were missed and which records carry an open risk are worked out over the whole ledger
  before the period is applied (evaluation_records.py).
* A miss is a confirmed defect that the model with the criterion now in force would pass alone, whatever was held,
  re-checked or decided at the time. It holds wherever it lies. A part with a miss is never a catch.
* A photo is *new* when neither its bytes, its pixels (evaluation_newness.py) nor its part number or folder is among
  the photos the model was trained, validated or given its cut-offs on (model manifest, reserved comparison photos) nor
  among the photos it judged before ``fixed_at``. When the manifest cannot tell, the sheet says so and holds. A catch
  whose picture cannot be compared is shown, and the conclusion must stand without it.
* Defective parts are counted by part number (or the bundle or folder they were sent as). A number comes from the record
  itself; a photo that looks alike never lends its own. A defective photo without one is shown but is no evidence,
  unless the project's statement that such photos are one per part stands when the sheet is made (unnumbered_parts.py).
  Misses are counted per photo and never joined by number.
* A photo without a person's completed verdict is neither good nor defective. It is counted on its own and holds.
* Too little evidence holds: the upper 95% bound of the miss rate, from the defective parts examined
  (``sequential_gate``, the same rule that opens automatic pass, valid however often a sheet is made), must be at or
  below the project's miss-rate target. With the default 5% that takes 97 defective parts and no miss.
* The re-check limit of a shift is a project setting that starts unset. Unset, unobserved for a whole shift, or
  exceeded holds.
* After a restore from a backup nothing holds good silently: someone confirms the restored state first, statements are
  given again, and a sheet made before is marked (restored_state.py).

A sheet is written once (``v2/evaluation-sheets/<id>.json``) and its SHA-256 is kept in the project's metadata.
There is no route that changes or deletes one.
"""
from __future__ import annotations

import hashlib
import heapq
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
import uuid
from collections import OrderedDict
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from itertools import chain
from statistics import median
from typing import Literal, NamedTuple

from fastapi import APIRouter, Query, Request
from .one_press import Receipt
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.assistant.catalogue import policy
from backend.assistant.route_policy import EXCLUSIONS
from . import (access, decision_records, evaluation_jobs, field_evidence, field_links, inspection_region, restored_state,
               review_counts, routes, sheet_changes, sheet_workspace, store, unnumbered_parts)
from .errors import ApiV2Error, not_found
from .evaluation_records import (OPEN, REVIEW, criterion_of, instant, judged, mark_risks, numbered, read_records,
                                 recorded_pass, regions_of, group_of, unit_lookup, sheet_revision)
from .reports import ReportStatus, submit as submit_report
from .sequential_gate import needed, upper95

router = APIRouter(prefix="/projects/{project_id}")
access.ROUTES.update({
    "list_evaluation_sheets": "read", "preview_evaluation_sheet": "read", "read_evaluation_sheet": "read",
    "create_evaluation_sheet": "manage", "set_review_capacity": "manage", "create_evaluation_sheet_report": "read",
    "set_unnumbered_parts": "manage", "confirm_restored_state": "manage",
})
_ON_SCREEN = "품목 평가표는 담당자가 화면에서 분모와 보류 사유를 직접 확인합니다."
EXCLUSIONS.update({name: _ON_SCREEN for name in (
    "list_evaluation_sheets", "preview_evaluation_sheet", "read_evaluation_sheet", "create_evaluation_sheet",
    "create_evaluation_sheet_report")})
EXCLUSIONS["set_review_capacity"] = "교대당 재검 한도는 담당자가 화면에서 직접 정합니다."
EXCLUSIONS["confirm_restored_state"] = "백업에서 복원한 상태는 담당자가 복원 시각을 보고 화면에서 직접 확인합니다."
EXCLUSIONS["set_unnumbered_parts"] = "번호 없이 찍은 사진이 부품 하나에 한 장인지는 담당자가 화면에서 직접 확인합니다."

INDEX = "evaluationSheets"
CAPACITY = "reviewCapacity"
CAPACITY_AT = "reviewCapacityAt"
RULES = 3
"""Version of the counting rules. A sheet stored under earlier rules keeps its figures and is marked."""
FOLDER = "evaluation-sheets"
TASKS = ("classification", "anomaly", "detection", "segmentation")
MAX_RECORDS = 100_000
"""Records one sheet may freeze. A longer period is refused with advice, never cut short silently."""

HoldCode = Literal[
    "no_photos", "missed_defects", "missed_elsewhere", "inputs_unverified", "unconfirmed", "conflicting",
    "undetermined", "insufficient_defects", "safety_stop", "limit_unset", "load_unobserved", "load_over_limit",
    "unresolved_risk", "uncompared_defects", "comparing", "restore_unconfirmed", "unreadable_records",
    "unopened_inspections"]
Category = Literal["defect", "good", "unconfirmed", "conflicting", "unjudged", "undetermined",
                   "training", "before_fixed", "repeated", "ineligible", "linked", "missed_part", "opposed", "unidentified"]
FixedBy = Literal["designation", "threshold", "normal_label", "region", "enhancement", "criterion_change", "unknown"]


# ---------------------------------------------------------------- models

class ReviewCapacity(BaseModel):
    """How much re-check one shift can absorb. Both values, or neither (not set)."""
    model_config = ConfigDict(extra="forbid")
    shiftHours: int | None = Field(default=None, ge=1, le=24, strict=True)
    reviewsPerShift: int | None = Field(default=None, ge=1, le=1_000_000, strict=True)

    @model_validator(mode="after")
    def together(self):
        if (self.shiftHours is None) != (self.reviewsPerShift is None):
            raise ValueError("shiftHours and reviewsPerShift are set together")
        return self


class ReviewCapacityChange(ReviewCapacity):
    expected: ReviewCapacity


class SheetCriterion(BaseModel):
    version: str
    passThreshold: float | None
    rejectThreshold: float | None
    normalLabel: str | None
    regionRevision: int | None
    """None: the whole photo is inspected."""


class SheetBasis(BaseModel):
    modelId: str
    modelName: str | None
    modelNumber: str
    modelCreatedAt: str | None
    criterion: SheetCriterion
    fixedAt: str
    fixedBy: FixedBy
    """The last event that evidence is counted from. ``unknown``: no record says when the model was designated, so nothing proves which photos came later."""


class SheetSelection(BaseModel):
    kind: Literal["all", "period"]
    firstDay: date | None
    lastDay: date | None
    start: str
    end: str
    timeZone: str
    records: int
    skipped: int
    outsideRecords: int
    """Records of the same model and criterion after ``fixedAt`` that the chosen period leaves out."""
    outsideUnconfirmed: int
    photoSet: str
    lineRecords: int | None = None
    """Records a line sent. Their part number may be a running number of the trigger, which cannot tell two parts
    from one part triggered twice."""


class SheetPhotos(BaseModel):
    """Every distinct photo of the selection, in exactly one group."""
    total: int
    defect: int
    good: int
    unconfirmed: int
    conflicting: int
    unjudged: int
    undetermined: int
    training: int
    before_fixed: int
    repeated: int
    ineligible: int
    linked: int
    missed_part: int | None = None
    opposed: int | None = None
    """A manager settled the verdict and somebody's other opinion stands. No favourable evidence."""
    unidentified: int
    goodInDeletedRuns: int | None = None
    """Of ``good``: every record of the photo is of an inspection that was deleted. None on a sheet made before it was
    counted."""


class SheetMisses(BaseModel):
    defectiveParts: int
    missedParts: int
    defectivePhotos: int
    missedPhotos: int
    numberedParts: int
    """Defective parts told apart by a part number: the count without the photos below."""
    unnumberedPhotos: int
    """Defective photos of no numbered part. Different pictures; nothing says that they are different parts."""
    allParts: int
    """``numberedParts`` and every unnumbered photo as one part, except one that looks like a numbered part."""
    unnumberedCounted: bool
    """Whether ``defectiveParts`` is ``allParts``. Otherwise it is ``numberedParts`` and any unnumbered miss."""
    elsewhere: int
    """Photos the same model would pass at this criterion and a person rejected, outside the counts above."""
    missedRecords: int | None = None
    """Records of the ledger behind ``missedPhotos`` and ``elsewhere``: one photo may have been inspected twice. None,
    here and below, on a sheet of earlier rules, which did not count it."""
    unanswered: int | None = None
    """Rejected photos of an earlier criterion whose stored figures cannot say whether they would pass now."""
    risks: int | None = None
    """Pass candidates that somebody rejected and that nobody has settled, inside or outside the period."""


class SheetEvidence(BaseModel):
    upper95: float | None
    target: float
    requiredParts: int
    """Defective parts needed when none is missed."""
    additionalParts: int
    met: bool
    parts: int | None = None
    """The defective parts that carry ``upper95``: those of ``defectiveParts`` whose photos were compared, and every
    miss. None on a sheet of earlier rules, where every part carried it."""


class SheetLoad(BaseModel):
    """``records``, ``sent``, ``waiting`` and ``reviewRate`` are 판정한 사진, 처음 재검, 확인 대기 and 재검률 of
    review_counts.inspected, over this sheet's records. Only the busiest shift is counted here."""
    records: int
    sent: int
    waiting: int
    reviewRate: float | None
    capacity: ReviewCapacity
    peakShift: int | None
    """Most re-checks that arrived within any window as long as one shift. None while the limit is unset."""
    peakStart: str | None
    observedHours: float | None


class SheetTime(BaseModel):
    reviewed: int
    measured: int
    seconds: float | None
    medianSeconds: float | None


class SheetHold(BaseModel):
    code: HoldCode
    count: int | None = None


class SheetNewness(BaseModel):
    """How far "new" was checked by pixels, on top of file hashes and part numbers."""
    knownPhotos: int
    """Photos of the model's training, validation, test and comparison that a new photo must differ from."""
    knownWithPixels: int
    compared: int
    notCompared: int
    copies: int
    """Photos found to be one of the known or earlier ones saved again."""
    earlierPhotos: int | None = None
    """Photos judged before the criterion was fixed, from which a new photo must differ as well."""
    earlierWithPixels: int | None = None


class SheetInputs(BaseModel):
    """Everything the conclusion depends on besides the records, each with the time of its last change, so that a value
    that was changed and changed back is not the same. The save sends back the ones the person was looking at."""
    model_config = ConfigDict(extra="forbid")
    previewId: str | None = None
    """Opaque reference to the frozen rows. Older sheets have no preview reference."""
    modelId: str
    criterion: str
    fixedAt: str
    fixedBy: FixedBy
    capacity: ReviewCapacity
    capacityAt: str | None
    statementAt: str | None
    """The last statement or withdrawal."""
    target: float
    targetAt: str | None
    safetyStop: str | None
    restoreId: str | None
    restoreConfirmedAt: str | None


class SheetFigures(BaseModel):
    countedAt: str | None = None
    basis: SheetBasis
    selection: SheetSelection
    inputsVerified: bool
    statement: unnumbered_parts.Statement | None
    """The project's statement that photos without a part number are one per part, as it stood for this count."""
    newness: SheetNewness
    photos: SheetPhotos
    misses: SheetMisses
    evidence: SheetEvidence
    load: SheetLoad
    reviewTime: SheetTime
    holds: list[SheetHold]
    conclusion: Literal["hold", "expandable"]
    inputs: SheetInputs | None = None
    waitingPhotos: int | None = None
    """Every photo of the selection that waits for a person, the excluded ones included."""
    waitingRejected: int | None = None
    """Those of ``waitingPhotos`` that the product rejected and that nobody has confirmed: no re-check asks for them,
    so ``load.waiting`` does not hold them. None on a sheet made before this was counted."""
    restores: list[restored_state.Restore] = []
    """Restores the selection reaches back over. What was judged between backup and restore is not in the records."""


Outdated = Literal["rules", "restore"] | None
"""Why a stored sheet is not a conclusion about today: it was counted by earlier rules, or made before a restore."""


class EvaluationSheet(SheetFigures, Receipt):
    id: str
    number: str
    createdAt: str
    createdBy: str
    outdated: Outdated = None


class EvaluationSheetEntry(BaseModel):
    id: str
    number: str
    createdAt: str
    createdBy: str
    modelId: str
    modelName: str | None
    criterionVersion: str
    start: str
    end: str
    missedParts: int
    defectiveParts: int
    conclusion: Literal["hold", "expandable"]
    outdated: Outdated = None


class EvaluationSheetList(BaseModel):
    items: list[EvaluationSheetEntry]
    capacity: ReviewCapacity
    unnumberedParts: unnumbered_parts.UnnumberedParts
    canManage: bool
    restore: restored_state.Restore | None = None
    """The last restore of this installation from a backup."""
    unavailable: Literal["unsupported_task", "sorting", "no_model", "no_criterion"] | None = None


class SheetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    firstDay: date | None = None
    lastDay: date | None = None
    expected: SheetInputs
    """``inputs`` of the figures the person was looking at."""


# ---------------------------------------------------------------- the fixed model and criterion

def version_of(criterion):
    return hashlib.sha256(json.dumps(criterion, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def unavailable(project, state):
    from . import inspection
    if state.get("normalLabelRequired"):
        return "no_criterion"
    if project["task"] not in TASKS:
        return "unsupported_task"
    model = state.get("activeModelId")
    if not model:
        return "no_model"
    try:
        if project["task"] == "classification" and inspection.classification_mode(project, model, state) == "sorting":
            return "sorting"
    except (ApiV2Error, OSError, ValueError, KeyError, RuntimeError):
        return "no_criterion"
    return None


UNAVAILABLE = {
    "unsupported_task": "양품과 불량을 판정하는 검사에서만 평가표를 만들 수 있습니다.",
    "sorting": "종류만 나누는 분류에는 합격·불합격이 없어 평가표를 만들 수 없습니다.",
    "no_model": "운영 모델을 지정한 뒤 평가표를 만드십시오.",
    "no_criterion": "운영 모델의 판정 기준을 확인할 수 없습니다. 모델과 양품 이름표를 확인하십시오.",
}


def current_basis(project, state):
    """The operating model and its criterion as new inspections would freeze them now."""
    from . import inspection
    if why := unavailable(project, state):
        raise ApiV2Error(409, "evaluation_sheet_unavailable", UNAVAILABLE[why], details={"reason": why})
    model = state["activeModelId"]
    facts = inspection.freeze_policy(project, model)["policy"]
    criterion = criterion_of(facts)
    if criterion is None or criterion["passThreshold"] is None:
        raise ApiV2Error(409, "evaluation_sheet_unavailable", UNAVAILABLE["no_criterion"],
                         details={"reason": "no_criterion"})
    return model, criterion


def criterion_events(state, model):
    """[(time, what)]: the last designation and every recorded change of a part of the criterion. The photos seen until
    then may have been the reason for it, so evidence starts anew, also when the change was taken back."""
    from . import designation
    found = [(entry.get("at"), "designation") for entry in designation.history(state) if entry.get("modelId") == model][-1:]
    found += [(entry.get("at"), entry.get("kind")) for entry in state.get(store.CRITERION_EVENTS) or []
             if entry.get("kind") in ("threshold", "normal_label", "enhancement")]
    found += [(entry.get("at"), "threshold") for entry in state.get("calibrationHistory") or []
              if entry.get("modelId") == model]
    # Cut-offs changed before the setting recorded its own events.
    found += [(entry.get("at"), "threshold") for entry in state.get("accessHistory") or []
              if entry.get("event") == "policy_target_changed" and entry.get("field") == "reviewThreshold"]
    shape = inspection_region.digest_of(None)
    for entry in state.get(inspection_region.HISTORY) or []:
        if entry.get("digest") != shape:  # a new name or reason alone changes no verdict
            found.append((entry.get("at"), "region"))
        shape = entry.get("digest")
    return [(moment, what) for moment, what in ((instant(at), what) for at, what in found) if moment]


def peak_load(times, hours):
    """The most arrivals within any window of ``hours`` (half open), and when that window starts."""
    times = sorted(times)
    best, at, left = 0, None, 0
    for right, value in enumerate(times):
        while value - times[left] >= hours * 3600:
            left += 1
        if right - left + 1 > best:
            best, at = right - left + 1, times[left]
    return best, at


def review_time(rows, state):
    """Seconds the re-checked photos were on a reviewer's screen, over the records where every action measured it.

    Only a completed verdict counts: that somebody looked at a photo which still waits is what a first person did, and
    that is not told to the second one."""
    results = state.get("reviewResults") or {}
    seconds = []
    reviewed = 0
    for item in rows:
        if item["state"] in OPEN:
            continue
        events = [e for e in item["history"] if e.get("event") != "undo"
                  and (e.get("decision") is not None or e.get("event") == "disagreement")]
        if not events:
            continue
        reviewed += 1
        shown = [e.get("visibleMs") for e in events]
        for event in events:
            if event.get("pid") is not None and event.get("revision") is not None:
                second = results.get(f"second/inspection/{item.get('runId')}-{event['pid']}/{event['revision']}")
                if isinstance(second, dict) and second.get("action") in ("agree", "disagree"):
                    shown.append(second.get("visibleMs"))
        if all(type(value) is int for value in shown):
            seconds.append(sum(shown) / 1000)
    return dict(reviewed=reviewed, measured=len(seconds), seconds=round(sum(seconds), 1) if seconds else None,
                medianSeconds=round(median(seconds), 1) if seconds else None)


# ---------------------------------------------------------------- the sheet

def _bounds(first, last, fixed, now):
    from .operation_time import midnight_utc, server_zone
    zone = server_zone()
    if (first is None) != (last is None):
        raise ApiV2Error(422, "invalid_range", "시작일과 종료일을 함께 정하십시오.")
    if first is None:
        return fixed, now, zone
    if first > last or first > now.astimezone(zone).date():
        raise ApiV2Error(422, "invalid_range", "시작일은 종료일과 오늘보다 늦을 수 없습니다.")
    start = max(fixed, midnight_utc(first, zone))
    end = min(now, midnight_utc(last + timedelta(days=1), zone))
    if start >= end:
        raise ApiV2Error(422, "before_fixed",
                         "고른 기간은 모델과 판정 기준을 정하기 전입니다. 그 뒤의 날짜를 고르십시오.")
    return start, end, zone


def inputs_of(project, state, model, criterion, fixed, fixed_by):
    from . import drift_watch
    target_at = [entry.get("at") for entry in state.get("accessHistory") or []
                 if entry.get("event") == "policy_target_changed" and entry.get("field") == "missRateTarget"]
    restore = restored_state.last(project, state)
    stop = state.get(drift_watch.HOLD) if drift_watch.held(state, model) else None
    return SheetInputs(
        modelId=model, criterion=version_of(criterion), fixedAt=fixed.isoformat(), fixedBy=fixed_by,
        capacity=ReviewCapacity(**(state.get(CAPACITY) or {})), capacityAt=state.get(CAPACITY_AT),
        statementAt=unnumbered_parts.setting(project, state).at, target=store.miss_rate_target(state),
        targetAt=target_at[-1] if target_at else None, safetyStop=str(stop.get("holdId") or stop.get("at")) if stop else None,
        restoreId=restore.id if restore else None, restoreConfirmedAt=restore.confirmedAt if restore else None)


def fixed_at(state, model, criterion, records, now):
    """(time, event, whether a designation is on record). Only what arrived later is new evidence."""
    candidates = criterion_events(state, model)
    designated = any(what == "designation" for _, what in candidates)
    role = state.get("normalRevision", 0)
    latest = max(candidates, key=lambda entry: entry[0], default=None)
    earliest = None
    for item in records:
        if not latest and (earliest is None or item["arrived"] < earliest):
            earliest = item["arrived"]
        if latest and latest[0] >= item["moment"]:
            continue
        if item["criterion"] is not None and item["criterion"] != criterion:
            latest = item["moment"], "criterion_change"
        elif item.get("normalRevision") not in (None, role):
            latest = item["moment"], "normal_label"  # changed since, before the setting recorded a time
    if not latest:
        earliest = earliest or instant(criterion["modelCreatedAt"]) or now
        latest = earliest - timedelta(microseconds=1), "unknown"
    return *latest, designated


def _choices(db, model, lower):
    """Merge this model and the records with a lost model name. Release the ledger between pages."""
    from .evaluation_records import NAMELESS, PAGE
    cursor = {}
    while True:
        where = "and (moment,id)<(:moment,:id)" if cursor else ""
        select = f"""select moment,id,arrived,criterion,revision from mes.sheet_choices
                     where model={{}} and moment>=:lower {where}"""
        sql = select.format(":model")
        if model != NAMELESS:
            sql += " union all " + select.format(":lost")
        rows = db.execute(sql + " order by moment desc,id desc limit :size",
                          dict(model=model, lost=NAMELESS, lower=lower, size=PAGE, **cursor)).fetchall()
        yield from rows
        if len(rows) < PAGE:
            return
        cursor = dict(moment=rows[-1][0], id=rows[-1][1])


def _too_many(db, state, model, criterion, first, last, now):
    """Prove a refusal only. Every other sheet still needs read_records, even outside its period."""
    from . import operation_trends
    version = db.execute("pragma mes.data_version").fetchone()
    if not operation_trends.lookup_ready(db) or operation_trends._dirty_lookup(db):
        return False
    # read_records treats a missing ledger time as unreadable, even when the body has one.
    if (db.execute("select 1 from mes.decisions where at is null or at='' limit 1").fetchone()
            or db.execute("select 1 from mes.decisions where id is null limit 1").fetchone()):
        return False
    fixed = max((at for at, _ in criterion_events(state, model)), default=datetime.min.replace(tzinfo=timezone.utc))
    start, end, _ = _bounds(first, last, fixed, now)
    start, end, fixed = start.isoformat(), end.isoformat(), fixed.isoformat()
    role = state.get("normalRevision", 0)
    policy = lru_cache(16)(json.loads)
    # Keep the latest MAX_RECORDS+1 arrivals. A decision with an earlier receipt is not yet
    # certain to count: an older decision, even a trial, can move fixed_at past its receipt.
    latest = []
    for moment, _, arrived, key, revision in _choices(db, model, start):
        if len(latest) > MAX_RECORDS and latest[0] > moment:
            break  # no remaining decision (including a tie) can change the answer
        if moment <= fixed:
            break
        if revision not in (None, role) or key is not None and policy(key) != criterion:
            fixed = moment
            break
        if arrived and arrived > fixed and start <= arrived and (last is None or arrived < end):
            if len(latest) <= MAX_RECORDS:
                heapq.heappush(latest, arrived)
            else:
                heapq.heappushpop(latest, arrived)
    return (len(latest) > MAX_RECORDS and latest[0] > fixed
            and db.execute("pragma mes.data_version").fetchone() == version)


def _refuse_size(count):
    raise ApiV2Error(409, "evaluation_sheet_too_large",
                     f"한 평가표에는 {MAX_RECORDS:,}건까지 담을 수 있습니다. 기간을 나누어 지정하십시오.",
                     details={"records": count, "maximum": MAX_RECORDS})


IN_MEMORY = 4096


def figures(project, state, first=None, last=None, *, now=None, progress=None, output=None, note_pixels=None, snapshot=None):
    with sheet_workspace.workspace() as work:
        return _figures(project, state, first, last, now, progress, output, work, note_pixels, snapshot)


def _figures(project, state, first, last, now, progress, output, work, note_pixels, snapshot):
    """The sheet as the stored records support it now, one row per photo of the selection, and one row per photo outside
    its counts that holds it (a miss, an open risk, a record nobody can read, an earlier photo whose inspection cannot be
    opened) or that could not be judged again."""
    from . import display_names, drift_watch, evaluation_newness
    from .operation_time import zone_name
    now = now or datetime.now(timezone.utc)
    model, criterion = (snapshot.model, snapshot.criterion) if snapshot else current_basis(project, state)
    hashes, groups, known = field_evidence.excluded_inputs(project, model)
    hashes = hashes | set(state.get("fieldHoldout") or {})
    directory = store.v2_dir(project)

    with decision_records.connection(directory) as db:
        if _too_many(db, state, model, criterion, first, last, now):
            _refuse_size(MAX_RECORDS + 1)
        projection = None
        if snapshot is not None:
            now, projection = snapshot.scan(work, db, state, progress)
        large = projection is not None or db.execute("select 1 from mes.decisions limit 1 offset ?", (IN_MEMORY,)).fetchone()
        if large:
            (fixed, fixed_by, designated, start, end, zone, chosen, skipped_count, outside_count, outside_waiting,
             copies, compared, newness, picture, rows, tally, records, missed_records, unread) = (
                sheet_workspace.project_records(work, db, project, state, model, criterion, first, last, now,
                                                hashes, groups, progress, note_pixels, projection, snapshot))
        else:
            links, unread = [], []
            records = read_records(db, project, state, model, links, unread, criterion, None, progress)
    if not large:
        fixed, fixed_by, designated = fixed_at(state, model, criterion, records, now)
        start, end, zone = _bounds(first, last, fixed, now)
        eligible = [item for item in records if item["arrived"] > fixed and not item.get("trial")]
        seen = [item for item in records if item["arrived"] <= fixed or item.get("trial")]
        # A record stamped after ``now`` by a wrong clock stays in: leaving it out could hide what holds the sheet.
        inside = (lambda item: start <= item["arrived"] and (last is None or item["arrived"] < end))
        chosen_all = [item for item in eligible if inside(item)]
        skipped = [item for item in chosen_all if item.get("verdict") == "건너뜀"]
        chosen = [item for item in chosen_all if item.get("verdict") != "건너뜀"]
        if len(chosen) > MAX_RECORDS:
            _refuse_size(len(chosen))

        # What is known, over the whole ledger. The period plays no part in it.
        copies, same, compared, newness = evaluation_newness.compare(
            project, state, model, hashes, seen, [i for i in chosen if i["person"] == "NG"],
            [i for i in eligible if not (inside(i) and i["person"] == "NG")], note_pixels)
        picture = (lambda item: same.get(item.get("photoHash"), item.get("photoHash")) or item["decisionId"])
        with decision_records.connection(directory) as db:
            mark_risks(project["task"], records, criterion, picture, regions_of(db))
            joined = list(field_links.pairs(db))
        rows, tally = classify(chosen, seen, hashes, groups, copies, same, [*records, *links], joined=joined)

        outside = [i for i in eligible if not inside(i) and i.get("verdict") != "건너뜀"]
        skipped_count, outside_count = len(skipped), len(outside)
        outside_waiting = sum(i["state"] in OPEN for i in outside)
        missed_records = sum(i["miss"] for i in records)
    if snapshot is not None:
        require_unchanged(inputs_of(project, state, *current_basis(project, state), *snapshot.fixed), snapshot.expected)
    known = known and designated
    for row in rows:
        row["compared"] = all(digest in compared for digest in row.pop("files"))
        if not row["numbered"]:
            row["part"] = None  # nothing says which part it shows
    defects = [row for row in rows if row["category"] == "defect"]
    missed = {row["key"] for row in defects if row["passCandidate"]}
    undecided = {row["key"] for row in rows if row["category"] == "undetermined"}
    others = work.mapping() if large else {}

    def beside(kind, item):
        return dict(kind=kind, name=item.get("name"), partId=item.get("partId"), time=item["arrived"] if large else item["arrived"].isoformat(),
                    decisionId=item["decisionId"], runId=item.get("runId"), rowId=item.get("rowId"))

    for kind in ("miss", "risk", "unanswered"):
        for item in records:
            key = picture(item)
            if item[kind] and key not in others and key not in missed and not (
                    kind == "unanswered" and key in undecided):
                others[key] = beside(kind, item)
    counts = {kind: sum(row["kind"] == kind for row in others.values()) for kind in ("miss", "risk", "unanswered")}

    # A caught part is one unit however many photos show it. A miss stands for itself.
    parts_of = (lambda wanted: {row["unit"] for row in defects if row["numbered"] and wanted(row)})
    numbered_parts = parts_of(lambda row: True)
    loose = [row for row in defects if not row["numbered"]]
    # Looking like a numbered part never adds a part (and never lends its number).
    look = {row["look"] for row in defects if row["numbered"]}
    loose_parts = {row["unit"] for row in loose if row["passCandidate"] or row["look"] not in look}
    for row in rows:
        del row["look"]
    statement = unnumbered_parts.standing(project, state)
    every_part = numbered_parts | loose_parts
    missed_parts = {row["unit"] for row in defects if row["passCandidate"]}
    parts = every_part if statement else numbered_parts | missed_parts
    unseen = {row["unit"] for row in defects if not row["compared"]} - missed_parts
    carrying = parts - unseen
    target = store.miss_rate_target(state)
    bound = upper95(len(missed_parts), len(carrying))
    evidence = dict(upper95=bound, target=target, requiredParts=needed(0, 0, target), parts=len(carrying),
                    additionalParts=needed(len(missed_parts), len(carrying), target),
                    met=not missed_parts and bound is not None and bound <= target)
    whole = upper95(len(missed_parts), len(parts))

    from .operation_trends import initial_verdict
    # As in the operation trends, a request that ended without a model verdict is one that a person must judge.
    counted = review_counts.inspected((initial_verdict(i), i["now"], True) for i in chosen)
    reviews = [i for i in chosen if initial_verdict(i) in review_counts.REVIEW]
    capacity = ReviewCapacity(**(state.get(CAPACITY) or {}))
    times = [i["arrived"].timestamp() for i in chosen]
    peak = peak_at = None
    if capacity.shiftHours and chosen:
        peak, peak_at = peak_load([i["arrived"].timestamp() for i in reviews], capacity.shiftHours)
    observed = (max(times) - min(times)) / 3600 if times else None
    load = dict(records=counted["judged"], sent=counted["sent"], waiting=counted["waiting"],
                reviewRate=counted["reviewRate"], capacity=capacity, peakShift=peak,
                peakStart=datetime.fromtimestamp(peak_at, timezone.utc).isoformat() if peak_at else None,
                observedHours=round(observed, 2) if observed is not None else None)

    field_stop = snapshot.shared[sheet_changes.STOP] if snapshot else field_evidence.model_stop(project, model, state)
    stop = field_stop or drift_watch.held(state, model)
    waiting = sum(row["waiting"] for row in rows)
    waiting_rejected = sum([row.pop("rejected") for row in rows])
    restore = restored_state.last(project, state)
    holds = []

    def hold(code, when, count=None):
        if when:
            holds.append(dict(code=code, count=count))

    hold("restore_unconfirmed", restore and not restore.confirmedAt)
    hold("missed_defects", missed_parts, len(missed_parts))
    hold("missed_elsewhere", counts["miss"], counts["miss"])
    hold("unresolved_risk", counts["risk"], counts["risk"])
    hold("unreadable_records", unread, len(unread))
    gaps = newness["gaps"]
    hold("unopened_inspections", gaps, len(gaps))
    hold("no_photos", not chosen)
    hold("inputs_unverified", not known or tally["unidentified"], tally["unidentified"] or None)
    hold("comparing", newness["unread"], newness["unread"])
    hold("unconfirmed", waiting, waiting)
    hold("conflicting", tally["conflicting"], tally["conflicting"])
    hold("undetermined", tally["undetermined"], tally["undetermined"])
    if not missed_parts and not evidence["met"]:
        enough = whole is not None and whole <= target
        # With an inspection that cannot be opened no photo counts as compared; more parts would not help then.
        hold("uncompared_defects" if enough else "insufficient_defects", not (enough and gaps), evidence["additionalParts"])
    hold("safety_stop", stop)
    hold("limit_unset", capacity.reviewsPerShift is None)
    if capacity.reviewsPerShift is not None and chosen:
        hold("load_unobserved", observed < capacity.shiftHours)
        hold("load_over_limit", peak > capacity.reviewsPerShift, peak)

    files = {i["photoHash"] for i in chosen if i.get("photoHash")}
    entry = store.job_entry(project, model)
    chosen_ids = sorted((i["decisionId"], i.get("photoHash") or "") for i in chosen)
    region = state.get(inspection_region.KEY)
    sheet = dict(
        countedAt=now.isoformat(),
        basis=dict(modelId=model, modelName=display_names.model_reference(project, model, entry=entry, zone=zone),
                   modelNumber=display_names.model_number(model), modelCreatedAt=criterion["modelCreatedAt"],
                   criterion=dict({k: criterion[k] for k in ("passThreshold", "rejectThreshold", "normalLabel")},
                                  version=version_of(criterion),
                                  regionRevision=inspection_region.current(state)["revision"] if region else None),
                   fixedAt=fixed.isoformat(), fixedBy=fixed_by),
        selection=dict(kind="period" if first else "all", firstDay=first, lastDay=last, start=start.isoformat(),
                       end=end.isoformat(), timeZone=zone_name(zone), records=len(chosen), skipped=skipped_count,
                       outsideRecords=outside_count,
                       outsideUnconfirmed=outside_waiting,
                       photoSet=hashlib.sha256(json.dumps(chosen_ids).encode()).hexdigest(),
                       lineRecords=sum(i.get("source") == "api" for i in chosen)),
        inputsVerified=known and not tally["unidentified"], statement=statement,
        newness=dict({k: newness[k] for k in ("knownPhotos", "knownWithPixels", "earlierPhotos", "earlierWithPixels")},
                     compared=sum(f in compared for f in files), notCompared=sum(f not in compared for f in files),
                     copies=sum(f in copies for f in files)),
        photos=dict(tally, total=len(rows), goodInDeletedRuns=good_in_deleted_runs(rows, chosen, picture, state)),
        misses=dict(defectiveParts=len(parts), missedParts=len(missed_parts),
                    defectivePhotos=tally["defect"], missedPhotos=len(missed),
                    numberedParts=len(numbered_parts), unnumberedPhotos=len(loose), allParts=len(every_part),
                    unnumberedCounted=bool(statement and loose), elsewhere=counts["miss"],
                    missedRecords=missed_records,
                    unanswered=counts["unanswered"], risks=counts["risk"]),
        evidence=evidence, load=load, reviewTime=review_time(reviews, state), holds=holds,
        conclusion="hold" if holds else "expandable", waitingPhotos=waiting,
        waitingRejected=waiting_rejected,
        inputs=inputs_of(project, state, model, criterion, fixed, fixed_by),
        restores=restored_state.gaps(state, restore, start))
    appendix = work.ordered(chain(others.values(), (beside("unopened", item) for item in gaps), unread))
    if output is None:
        return SheetFigures(**sheet), rows, [json.loads(body) for body in appendix]
    # Keep only the figures in memory. Saving streams these exact rows, even if
    # every photo outside the chosen period has to be listed as a miss.
    output.write(b', "rows": [')
    for index, row in enumerate(rows):
        if index:
            output.write(b", ")
        output.write(json.dumps(row, ensure_ascii=False, allow_nan=False).encode())
    output.write(b'], "outside": [')
    for index, body in enumerate(appendix):
        if index:
            output.write(b", ")
        output.write(body.encode())
    output.write(b"]}")
    output.flush()
    return SheetFigures(**sheet), None, None


def good_in_deleted_runs(rows, chosen, picture, state):
    """The ledger keeps the records of a deleted inspection. How many good photos have no other record?"""
    from .inspection import deleted_run_ids
    deleted, kept = deleted_run_ids(state), set()
    for item in chosen:
        run = item.get("runId") or item["decisionId"].rpartition("-")[0]
        if item.get("source") not in ("run", "watch") or run not in deleted:
            kept.add(picture(item))
    return sum(row["category"] == "good" and row["key"] not in kept for row in rows)


def classify(chosen, before, hashes, groups, copies=None, same=None, known=None, *, mapping=dict, snapshot=None, joined=()):
    """Put every distinct photo of the selection in one group. Returns (rows, counts per group). ``copies`` and
    ``same`` name the photos that are another file of a known photo or of each other (evaluation_newness.compare).
    ``known`` is every record that may link two of them to one part, inside the selection or not. ``joined``: the
    bundles that the ledger says are one (``field_links.pairs``)."""
    copies, same = copies or {}, same or {}
    picture = (lambda item: same.get(item.get("photoHash"), item.get("photoHash")) or item["decisionId"])
    known = known if known is not None else [*before, *chosen]
    unit_of = unit_lookup(known, picture, mapping=mapping, joined=joined)
    passed = (lambda item: item["pass"] if "pass" in item else recorded_pass(item))
    is_miss = (lambda item: item["miss"] if "miss" in item else item.get("person") == "NG" and passed(item) is True)
    seen_photos, seen_parts = mapping(), mapping()
    tainted, missed_parts = mapping(), mapping()
    for i in before:
        if i.get("photoHash"):
            seen_photos[picture(i)] = True
        for value in group_of(i):
            seen_parts[value] = True
        tainted[unit_of(i)] = True

    def trained(item):
        digest = item.get("photoHash")
        return digest in hashes or copies.get(digest) == "training" or any(g in groups for g in group_of(item))

    excluded = (lambda item: bool((item.get("fieldAssignment") or {}).get("excluded")))
    part_of = unit_lookup(known, picture, looks=False, mapping=mapping)
    # Keep the exact groups that decide the sheet, including transitive
    # links through a picture outside the selected period.
    selected = {unit_of(i) for i in chosen} if snapshot else set()

    related = []
    for i in known:
        ineligible = trained(i) or excluded(i)
        if ineligible or selected:
            unit = unit_of(i)
            if ineligible:
                tainted[unit] = True
            if unit in selected:
                related.append(i)
                if len(related) == 500:
                    snapshot.remember(related)
                    related.clear()
        if is_miss(i):
            missed_parts[part_of(i)] = True
    if snapshot:
        snapshot.remember(related)
        snapshot.index.commit()
        snapshot.saving = True
    photos = {}
    for item in chosen:
        photos.setdefault(picture(item), []).append(item)

    def group(key, items, states):
        if not items[0].get("photoHash"):
            return "unidentified"
        if any(map(trained, items)):
            return "training"
        if key in seen_photos or any(value in seen_parts for i in items for value in group_of(i)):
            return "before_fixed"
        if any(map(excluded, items)):
            return "ineligible"
        if any(s in ("none", "pending") for s in states):
            return "unconfirmed"
        truths = {s for s in states if s in ("OK", "NG")}
        if len(truths) > 1 or "disputed" in states:
            return "conflicting"
        if truths and any(i["person"] not in (None, *truths) for i in items):
            return "conflicting"
        if "settled" in states:
            return "opposed"  # the verdict holds; somebody's other opinion stands, so it speaks for nothing
        if "unproven" in states:
            return "ineligible"
        if "closed" in states or not all(map(judged, items)):
            return "unjudged"
        if not truths:
            return "repeated"
        if any(passed(i) is None for i in items):
            return "undetermined"
        # Another view of a part the model already knew is not a new part. Its miss still counts elsewhere.
        if unit_of(items[0]) in tainted:
            return "linked"
        if any(i.get("barred") for i in items) and not any(map(is_miss, items)):
            return "ineligible"  # a held record can charge a miss but cannot supply evidence
        if truths == {"OK"}:
            return "good"
        return "missed_part" if part_of(items[0]) in missed_parts and not any(map(is_miss, items)) else "defect"

    tally = {name: 0 for name in Category.__args__}
    numbers, rows = {}, []
    for key, items in photos.items():
        states = [i["state"] for i in items]
        category = group(key, items, states)
        tally[category] += 1
        truths = [s for s in states if s in ("OK", "NG")]
        candidate = any(is_miss(i) or passed(i) is True for i in items)
        rejected = any(i.get("modelVerdict") == "NG" or (i.get("fieldAssignment") or {}).get("rejected") for i in items)
        look = unit_of(items[0])
        # A number may join two photos of one caught part. It never joins two misses: a trigger number starts again.
        own = any(map(numbered, items))
        unit = "photo:" + key if category == "defect" and (candidate or not own) else ":".join(map(str, look))
        rows.append(dict(key=key, unit=unit, look=":".join(map(str, look)),
                         part=numbers.setdefault(unit, len(numbers) + 1),
                         time=items[0]["arrived"].isoformat(), name=items[0].get("name"), partId=items[0].get("partId"),
                         decisionId=items[0]["decisionId"], runId=items[0].get("runId"), rowId=items[0].get("rowId"),
                         numbered=own, category=category, passCandidate=candidate,
                         files=sorted({i["photoHash"] for i in items if i.get("photoHash")}),
                         waiting=category == "unconfirmed" or any(
                             s in OPEN and i["now"] in REVIEW for i, s in zip(items, states)),
                         rejected=category == "unconfirmed" and any(
                             i["now"] in review_counts.REJECT for i in items)
                                  and not any(i["now"] in REVIEW for i in items),
                         model="pass" if candidate else "none" if not any(map(judged, items)) else
                               "reject" if rejected else "review",
                         person=truths[-1] if truths and category != "unconfirmed" else None,
                         held=next((i["held"] for i in items if i["held"]), None)))
    return rows, tally


# ---------------------------------------------------------------- one computation at a time

OLDEST = 60
"""Seconds after which a kept preview is computed again. Some stops of a pass change none of the files below: a model
or an inspection file damaged on disk, settings that cannot be read."""
SHARED = 8
"""Recent preview questions held for repeat reads. The frozen rows live in anonymous files."""
TICK = .05
"""Seconds within which a file could be written twice without showing it."""
_guard = threading.Lock()
_previews = OrderedDict()
_shared = OrderedDict()


class _Stamp(NamedTuple):
    zone: str
    day: date
    ledger: tuple | None
    catalogue: tuple
    pixels: tuple
    state: tuple
    project: tuple
    restore: tuple


def _ledger_stamp(directory, quick):
    path = directory / decision_records.FILE

    def read(db):
        file = path.stat()
        # Installing the first preview's triggers is not a change of evidence.
        return file.st_dev, file.st_ino, sheet_revision(db)

    if quick:
        # A writer may hold the database, or the first opening may require a
        # schema upgrade. Neither belongs in the request's short wait.
        try:
            with closing(sqlite3.connect(":memory:", uri=True, timeout=.02)) as db:
                db.execute("attach database ? as mes", (path.resolve().as_uri() + "?mode=ro",))
                return read(db)
        except (sqlite3.OperationalError, FileNotFoundError):
            return None
    with decision_records.connection(directory) as db:
        return read(db)


def _file_stamp(path):
    def read(file):
        try:
            at = file.stat()
        except OSError:
            return None
        if at.st_size or not file.name.endswith("-wal"):  # a read alone can leave an empty log
            return at.st_ino, at.st_size, at.st_mtime_ns, at.st_ctime_ns

    return read(path), read(path.with_name(path.name + "-wal"))


def _stamp(project, *, quick=False):
    """What the figures are computed from, as the files say it: the ledger, the settings, the stored pixels, the receipt
    of a restore, and the day. Also whether all of it is older than one tick of the file system."""
    from backend.team_restore import RESTORE_STATUS
    from .evaluation_newness import FILE as PIXELS
    from .operation_time import server_zone
    directory = store.v2_dir(project)
    ledger = _ledger_stamp(directory, quick)
    files = [directory / "catalog.sqlite", directory / PIXELS,
             store.state_file(project), directory.parent / "project.json",
             directory.resolve().parents[2] / "backups" / RESTORE_STATUS]
    files = tuple(map(_file_stamp, files))
    newest = max((mark[2] for pair in files for mark in pair if mark), default=0) / 1e9
    zone = server_zone()
    return _Stamp(str(zone), datetime.now(zone).date(), ledger, *files), newest + TICK < time.time()


_now = time.monotonic
LIFETIME = 3600
DISK_LIMIT = 2_000_000_000


class _Preview:
    def __init__(self, key, result, output, snapshot):
        self.key, self.result, self.output, self.snapshot = key, result, output, snapshot
        self.users, self.guard = 0, threading.RLock()
        self.size = os.fstat(output.fileno()).st_size + snapshot.disk_bytes()
        self.expires = _now() + LIFETIME
        self.timer = threading.Timer(LIFETIME, _expire)
        self.timer.daemon = True
        self.timer.start()

    def close(self):
        self.timer.cancel()
        self.output.close()
        self.snapshot.index.close()


def _trim(reserve=0, extra=0):
    size = sum(entry.size for entry in _previews.values()) + extra
    for identifier, entry in list(_previews.items()):
        count = len(_previews) + reserve
        over = count > SHARED or (count > 1 and size > DISK_LIMIT)
        if not entry.users and (_now() >= entry.expires or over):
            del _previews[identifier]
            size -= entry.size
            entry.close()


def _expire():
    with _guard:
        _trim()


@contextmanager
def _saving(identifier, key):
    with _guard:
        _trim()
        entry = _previews.get(identifier)
        if not entry or entry.key != key or _now() >= entry.expires:
            sheet_changes.changed("이 미리 보기는 더 이상 저장할 수 없습니다.")
        entry.users += 1
    try:
        with entry.guard:
            yield entry
    finally:
        with _guard:
            entry.users -= 1
            _trim()


def computed(project, first=None, last=None, *, wait=None):
    key = str(store.v2_dir(project)), first, last
    began = time.monotonic()
    stamp, _ = _stamp(project, quick=wait is not None)

    def recent():
        with _guard:
            kept = _shared.get(key)
            if (kept and kept[0] == stamp and kept[2].inputs.previewId in _previews
                    and time.monotonic() - kept[1] < OLDEST):
                return kept[2]

    def make(identifier, progress):
        if found := recent():
            return found.model_dump(mode="json")
        state = store.snapshot_state(project)
        model, criterion = current_basis(project, state)
        snapshot = sheet_changes.Snapshot(project, state, model, criterion)
        snapshot.fixed = datetime.now(timezone.utc), "unknown"
        snapshot.expected = inputs_of(project, state, model, criterion, *snapshot.fixed)
        output = tempfile.TemporaryFile()
        try:
            result, _, _ = figures(project, state, first, last, progress=progress, output=output, snapshot=snapshot)
            after = _stamp(project, quick=True)[0]
            result.inputs.previewId = identifier
            revision = store.metadata(project)[0].get("stateRevision")
            entry = _Preview(key, result, output, snapshot)
            with _guard:
                _trim(reserve=1, extra=entry.size)
                if len(_previews) >= SHARED:
                    entry.timer.cancel()
                    sheet_changes.changed("다른 평가표를 저장하고 있습니다.")
                _previews[identifier] = entry
                if (after.ledger and after.ledger[-1] == snapshot.seq and not any(hold.code == "comparing" for hold in result.holds)
                        and state.get("stateRevision") == revision):
                    _shared[key] = after, time.monotonic(), result
                    _shared.move_to_end(key)
                while len(_shared) > SHARED:
                    _shared.popitem(last=False)
            return result.model_dump(mode="json")
        except BaseException:
            output.close()
            snapshot.index.close()
            raise

    if found := recent():
        return found
    if wait is not None:
        wait = max(0., wait - (time.monotonic() - began))
    answer = evaluation_jobs.sheet(project, (key, stamp), make, wait)
    return SheetFigures.model_validate(answer) if isinstance(answer, dict) else answer


# ---------------------------------------------------------------- the record

def number(identifier):
    return "EVS-" + identifier[:10].upper()


def _path(project, identifier):
    if not re.fullmatch("[a-f0-9]{32}", identifier):
        raise not_found("평가표")
    root = store.v2_dir(project) / FOLDER
    path = root / f"{identifier}.json"
    if root.is_symlink() or path.is_symlink():
        raise ApiV2Error(409, "evaluation_sheet_damaged", DAMAGED)
    return path


DAMAGED = "저장한 평가표가 처음 만든 내용과 다릅니다. 이 평가표를 근거로 쓰지 말고 관리자에게 백업 확인을 요청하십시오."


def outdated(entry, restore):
    """Why the sheet is not offered as a conclusion about today. ``restore`` is the last one (restored_state.last)."""
    if entry.get("rules") != RULES:
        return "rules"
    return None if restored_state.standing(entry, restore) else "restore"


def load(project, state, identifier):
    """The stored sheet, its photo rows and the rows outside its counts, only while the file is the one that was
    written."""
    path = _path(project, identifier)
    entry = next((e for e in state.get(INDEX) or [] if e["id"] == identifier), None)
    if entry is None:
        raise not_found("평가표")
    try:
        payload = path.read_bytes()
    except OSError as exc:
        raise ApiV2Error(409, "evaluation_sheet_damaged", DAMAGED) from exc
    if hashlib.sha256(payload).hexdigest() != entry["sha256"]:
        raise ApiV2Error(409, "evaluation_sheet_damaged", DAMAGED)
    saved = json.loads(payload)
    sheet = EvaluationSheet(**saved["sheet"])
    sheet.outdated = outdated(entry, restored_state.last(project, state))
    return sheet, saved["rows"], saved.get("outside", [])


def _write(path, payload, output, guard):
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = path.with_name("." + path.name)
    digest = hashlib.sha256(payload)
    try:
        with stage.open("xb") as stream, guard:
            stream.write(payload)
            output.seek(0)
            while chunk := output.read(256 * 1024):
                stream.write(chunk)
                digest.update(chunk)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(stage, path)
    finally:
        stage.unlink(missing_ok=True)
    folder = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)
    return digest.hexdigest()


def _entry(sheet):
    return dict(id=sheet.id, number=sheet.number, createdAt=sheet.createdAt, createdBy=sheet.createdBy,
                modelId=sheet.basis.modelId, modelName=sheet.basis.modelName,
                criterionVersion=sheet.basis.criterion.version, start=sheet.selection.start, end=sheet.selection.end,
                missedParts=sheet.misses.missedParts, defectiveParts=sheet.misses.defectiveParts,
                conclusion=sheet.conclusion)


# ---------------------------------------------------------------- routes

def _open(project_id, request):
    """The figures are the same for every reader, also while a first opinion waits for its second person. Only the
    document of a sheet follows the rule of the other reports (``access.enforce``)."""
    project = routes._project(request)
    return project, store.read_state(project)


@router.get("/evaluation-sheets", openapi_extra=policy("read"))
def list_evaluation_sheets(project_id: str, request: Request) -> EvaluationSheetList:
    """Every sheet made for this item, newest first, and the re-check limit in force."""
    project, state = _open(project_id, request)
    role = access.role(state, getattr(request.state, "team_actor", None))
    restore = restored_state.last(project, state)
    return EvaluationSheetList(
        items=[EvaluationSheetEntry(**dict(e, outdated=outdated(e, restore))) for e in reversed(state.get(INDEX) or [])],
        capacity=ReviewCapacity(**(state.get(CAPACITY) or {})), unnumberedParts=unnumbered_parts.setting(project, state),
        canManage="manage" in access.allowed_actions(role), restore=restore, unavailable=unavailable(project, state))


@router.get("/evaluation-sheet-preview", responses={202: {"model": evaluation_jobs.EvaluationPending}},
            openapi_extra=policy("read"))
def preview_evaluation_sheet(project_id: str, request: Request, firstDay: date | None = Query(None),
                             lastDay: date | None = Query(None)) -> SheetFigures:
    """What a sheet made now would say, or its numbered job. No sheet is published."""
    deadline = time.monotonic() + 1.6
    project = routes._project(request)
    return computed(project, firstDay, lastDay, wait=max(0., deadline - time.monotonic()))


CHANGED = (
    (("statementAt",), "unnumbered_parts_changed",
     "확인하는 동안 번호 없이 찍은 사진의 확인이 바뀌었습니다. 새 결론을 확인한 뒤 다시 만드십시오."),
    (("capacity", "capacityAt"), "review_capacity_changed",
     "확인하는 동안 교대당 재검 한도가 바뀌었습니다. 새 결론을 확인한 뒤 다시 만드십시오."),
    (("restoreId", "restoreConfirmedAt"), "restore_changed",
     "확인하는 동안 백업 복원의 확인 상태가 바뀌었습니다. 새 결론을 확인한 뒤 다시 만드십시오."),
)


def require_unchanged(current, expected):
    """Refuse a save whose preview was computed from something else, naming what changed."""
    differs = {name for name in SheetInputs.model_fields
               if name != "previewId" and getattr(current, name) != getattr(expected, name)}
    if not differs:
        return
    if not differs & {"modelId", "criterion", "fixedAt", "fixedBy", "target", "targetAt", "safetyStop"}:
        for names, code, message in CHANGED:
            if differs & set(names):
                raise ApiV2Error(409, code, message)
    raise ApiV2Error(409, "evaluation_basis_changed",
                     "확인하는 동안 운영 모델이나 판정 기준이 바뀌었습니다. 평가표를 다시 확인하십시오.")


@router.post("/evaluation-sheets", status_code=201, openapi_extra=policy("write", SheetRequest))
def create_evaluation_sheet(project_id: str, request: Request, body: SheetRequest) -> EvaluationSheet:
    """Freeze the preview unless a later answer or setting speaks against it."""
    from . import one_press
    fields = one_press.stamp(request, "sheet", body.model_dump(mode="json"))
    with one_press.admission(fields.get("requestDigest")):
        project, state = _open(project_id, request)
        if fields:
            for entry in state.get(INDEX) or ():
                if entry.get("requestDigest") == fields["requestDigest"]:
                    one_press.check(entry["inputDigest"], fields["inputDigest"])
                    return load(project, state, entry["id"])[0].model_copy(update={"idempotentReplay": True})
        return _new_sheet(project, request, body, state, fields)


def _new_sheet(project, request, body, state, fields):
    from . import lifecycle
    lifecycle.check_space(project["project_dir"])
    model, criterion = current_basis(project, state)
    if (model, version_of(criterion)) != (body.expected.modelId, body.expected.criterion):
        require_unchanged(body.expected.model_copy(update=dict(modelId=model, criterion=version_of(criterion))),
                          body.expected)
    key = str(store.v2_dir(project)), body.firstDay, body.lastDay
    with _saving(body.expected.previewId, key) as preview:
        return _save_preview(project, request, state, body, model, criterion, preview, **fields)


def _save_preview(project, request, state, body, model, criterion, preview, **fields):
    from . import inspection
    result, output, guard = preview.result, preview.output, preview.guard

    checkpoint = None

    def check(current, basis):
        nonlocal checkpoint
        events = max(criterion_events(current, model), default=None)
        fixed = instant(result.basis.fixedAt), result.basis.fixedBy
        if events and events[0] > fixed[0]:
            fixed = events
        require_unchanged(inputs_of(project, current, *basis, *fixed), body.expected)
        require_unchanged(result.inputs, body.expected)
        checkpoint = preview.snapshot.check_save(current, checkpoint)

    check(state, (model, criterion))
    identifier, actor = uuid.uuid4().hex, inspection.actor(request)
    made = datetime.now(timezone.utc).isoformat()
    sheet = EvaluationSheet(**result.model_dump(), id=identifier, number=number(identifier), createdAt=made,
                            createdBy=actor)
    header = dict(version=RULES, sheet=sheet.model_dump(mode="json", exclude={"outdated"}))
    payload = json.dumps(header, ensure_ascii=False, allow_nan=False).encode()[:-1]
    path = _path(project, identifier)
    digest = _write(path, payload, output, guard)
    try:
        with store.transaction(project) as current:
            check(current, current_basis(project, current))
            current.setdefault(INDEX, []).append(dict(_entry(sheet), sha256=digest, rules=RULES,
                                                      restore=result.inputs.restoreId, **fields))
            access.audit(current, request, "evaluation_sheet_created", sheetId=identifier, sha256=digest,
                         modelId=sheet.basis.modelId, conclusion=sheet.conclusion,
                         unnumberedParts=result.statement.model_dump() if result.statement else None)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return sheet


@router.get("/evaluation-sheets/{sheet_id}", openapi_extra=policy("read"))
def read_evaluation_sheet(project_id: str, sheet_id: str, request: Request) -> EvaluationSheet:
    """A stored sheet exactly as it was made. Later verdicts do not change it."""
    project, state = _open(project_id, request)
    return load(project, state, sheet_id)[0]


@router.put("/evaluation-sheet-capacity", openapi_extra=policy("write", ReviewCapacityChange))
def set_review_capacity(project_id: str, request: Request, body: ReviewCapacityChange) -> ReviewCapacity:
    """How many re-checks one shift can absorb. Sheets already made keep the limit they were made with."""
    with store.transaction(routes._project(request)) as state:
        current = ReviewCapacity(**(state.get(CAPACITY) or {}))
        if body.expected != current:
            raise ApiV2Error(409, "review_capacity_changed",
                             "다른 담당자가 재검 한도를 바꿨습니다. 새 값을 확인한 뒤 다시 입력하십시오.")
        value = ReviewCapacity(shiftHours=body.shiftHours, reviewsPerShift=body.reviewsPerShift)
        if value != current:
            access.audit(state, request, "review_capacity", previous=current.model_dump(), current=value.model_dump())
            state[CAPACITY] = value.model_dump()
            state[CAPACITY_AT] = datetime.now(timezone.utc).isoformat()
        return value


@router.put("/unnumbered-parts", openapi_extra=policy("write", unnumbered_parts.UnnumberedPartsChange))
def set_unnumbered_parts(project_id: str, request: Request,
                         body: unnumbered_parts.UnnumberedPartsChange) -> unnumbered_parts.UnnumberedParts:
    """State, or withdraw, that photos taken without a part number are one photo per part. Sheets already made keep
    what stood when they were made."""
    from . import inspection
    project = routes._project(request)
    with store.transaction(project) as state:
        return unnumbered_parts.change(project, state, request, body, inspection.actor(request))


@router.put("/restored-state", openapi_extra=policy("write", restored_state.RestoreConfirmation))
def confirm_restored_state(project_id: str, request: Request,
                           body: restored_state.RestoreConfirmation) -> restored_state.Restore:
    """Confirm the state this project was left in by the last restore from a backup. Until then every sheet holds."""
    from . import inspection
    project = routes._project(request)
    with store.transaction(project) as state:
        return restored_state.confirm(project, state, request, body, inspection.actor(request))


@router.post("/evaluation-sheets/{sheet_id}/reports", status_code=202, openapi_extra=policy("compute"))
def create_evaluation_sheet_report(project_id: str, sheet_id: str, request: Request) -> ReportStatus:
    """The stored sheet as a signed-page HTML document and a spreadsheet with every photo."""
    project, state = _open(project_id, request)
    load(project, state, sheet_id)
    return submit_report(request, project, "evaluation", sheet_id)
