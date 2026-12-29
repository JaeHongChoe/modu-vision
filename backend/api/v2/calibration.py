"""Day-one calibration: fit the reject and pass cut-offs of a good/defect classifier to photos people confirmed.

The model report's numbers come from test photos picked at random inside the training period. The first photos
from the line are later production (another lot, another day) and often score differently. After people confirm
a first batch of line photos (a few hundred), this module proposes cut-offs fitted to that batch and shows what
they change on the same photos:

* Reject side. A photo the model calls a defect with confidence at or above the reject cut-off is rejected without
  a person. The proposal is the lowest cut-off (from 0.5 up) at which at most ``OVERTURN_LIMIT`` of the confirmed
  photos it would reject are good photos. When no cut-off reaches that, automatic rejection is held: every
  reject goes to a person. A reject is never a pass, so this side can move in both directions.
* Pass side. The pass cut-off is only ever raised. When a confirmed defect would be a pass candidate at the cut-off
  in force, the proposal moves the cut-off just above it. It is never lowered below the cut-off in force or the
  training cut-off, and nothing here opens automatic pass: the existing evidence gate (field_evidence) still
  decides, and a new pass cut-off starts its evidence afresh.

A quality manager (whoever may designate the operating model) applies a proposal with a written reason. Each apply
and rollback is appended to ``calibrationHistory`` and reported with the designation history.

Reject safety. A random share of rejects still goes to a person (``reject_sample`` while automatic pass is held,
the audit draw once it is open). When those sampled rejects show that good photos are being rejected, automatic
rejection of that model is suspended: every reject goes to a person until the model is calibrated again. The
statistic is the exact (Clopper-Pearson) one-sided 95% lower confidence bound of the overturn rate (sampled rejects
a person changed to good / sampled rejects a person confirmed) since the model's latest calibration; suspension
starts when that bound exceeds ``OVERTURN_LIMIT``, that is, when the sample shows with 95% confidence that more
than 5% of the unreviewed rejects are good photos. A bound and not the plain rate, so that one overturned photo
out of two does not suspend a line; the same limit as the fit, so that a fresh calibration does not trip it.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from backend import release_gate
from backend.assistant.catalogue import policy
from . import field_reviews, release_answers, review_claims, store, stored_values, verdicts
from .errors import ApiV2Error
from .history_entries import UNSUPPORTED_GOOD, supports_good

router = APIRouter(prefix="/projects/{project_id}")

HISTORY = "calibrationHistory"
STATE = "calibrations"
MAX_CONFLICT_DETAILS = 20
MIN_CONFIRMED = 100
"""Confirmed line photos needed before a proposal is offered (the protocol asks for a few hundred)."""
MIN_REJECT_CANDIDATES = 10
"""Confirmed photos the model called a defect, needed before the reject cut-off is moved."""
OVERTURN_LIMIT = .05
"""Stated rate: share of unreviewed rejects that may be good photos, for the fit and for reject safety."""
REVIEW_SHARE_LIMIT = .30
"""Suggest retraining above this share that still needs review before random sampling, with pass open."""
REJECT_FLOOR = .5
DEFAULT_REJECT = .60
REJECT_SAFETY_TYPE = "reject_suspended"
# Older receipts may retain only one of the two markers of a prior confirmation.
_DIRECT = """json_extract(body,'$.decisionSourceRun') is null
             and json_extract(body,'$.carriedDecision') is null"""


# ---------------------------------------------------------------- statistics

def interval95(k, n):
    """Exact two-sided 95% interval of a binomial share; (None, None) without photos."""
    if not n:
        return None, None
    from scipy.stats import beta
    low = 0. if k == 0 else float(beta.ppf(.025, k, n - k + 1))
    high = 1. if k == n else float(beta.ppf(.975, k + 1, n - k))
    return low, high


def person_interval95(review, total, percent):
    """Interval for the expected share reviewed, conditional on the configured sampling rate.

    If the uncertain share that always needs review is r, only 1-r remains to be sampled.
    Project both ends of the binomial interval through the same increasing function as the mean.
    """
    low, high = interval95(review, total)
    if low is None:
        return None, None
    rate = percent / 100
    return rate + (1 - rate) * low, rate + (1 - rate) * high


def upper95(k, n):
    """Exact one-sided 95% upper bound of a binomial share."""
    if not n:
        return None
    if k == n:
        return 1.
    from scipy.stats import beta
    return float(beta.ppf(.95, k + 1, n - k))


def lower95(k, n):
    """Exact one-sided 95% lower bound of a binomial share."""
    if not n or not k:
        return 0. if n else None
    from scipy.stats import beta
    return float(beta.ppf(.05, k, n - k + 1))


# ---------------------------------------------------------------- confirmed line photos

def _same_region(item, assignment, digest, edited):
    """Require the prediction's region, including for projects returned to whole-photo inspection."""
    from . import inspection_region
    policy = item.get("policy") or {}
    receipt = (policy.get("inspectionRegion") or {}) if isinstance(policy, dict) else None
    if not isinstance(receipt, dict):
        return False   # a record nobody can interpret is no evidence, and keeps the others from nothing
    recorded = inspection_region.recorded_digest(item)
    key = assignment.get("key")
    if key:
        try:
            unit = json.loads(key)
        except (ValueError, TypeError):
            return False
        if not isinstance(unit, list):
            return False
        # The field unit acquired a region digest after region receipts were introduced.
        if len(unit) >= 5:
            if unit[4] != digest:
                return False
            return not receipt or recorded == digest
    return recorded == digest if receipt or recorded else not edited


def _region_unreadable(item):
    """Is what the record keeps of its inspection rule, region or field unit damaged? A record that keeps nothing of it is
    not: that is an older one, which ``_same_region`` answers."""
    from . import decision_records, inspection_region
    # ``assigned`` answers for a damaged assignment as for none: here the two are told apart.
    if decision_records.sample_unreadable(item):
        return True
    policy = item.get("policy")
    return inspection_region.KEY in (policy or {}) and not isinstance(inspection_region.recorded_digest(item), str)


def _confirmation_time(event):
    """Only zoned timestamps can order confirmations from different inspections."""
    stamp = event.get("at")
    if isinstance(stamp, str):
        try:
            value = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if value.tzinfo is not None:
                return value.astimezone(timezone.utc)
        except (ValueError, OverflowError):
            pass
    return None


def confirmed_rows(db, model_id, normal, state, *, revision=None, conflicts=None, samples=None, unverified=None):
    """Line photos of ``model_id`` a person confirmed, newest decision per photo.

    Only real decisions count: not trial runs, not a decision carried from an earlier run, not a photo the model
    was trained or evaluated on (``fieldAssignment.excluded``). Of the line photos that may show another part
    (``verdicts.capture_unproven``) only a defect the model saw as good counts: it can raise the pass cut-off,
    never lower one. A good part found on such a photo changes nothing that was decided about the same photo before.

    A photo whose newest decision stands on a record of an unreadable region is a conflict and not merely left out: it
    may be the defect the pass cut-off has to be raised for. A later decision on a sound record of the photo settles it."""
    from . import field_evidence
    from . import decision_records, inspection_region, verdicts
    region = state.get(inspection_region.KEY)
    digest = inspection_region.digest_of(region)
    candidates, excluded = {}, set()
    if conflicts is None:
        conflicts = set()
    for did, at, body in db.execute(f"""select id,at,body from mes.decisions
            where (json_extract(body,'$.modelId')=? or {stored_values.NO_MODEL}) and json_extract(body,'$.humanVerdict') in ('OK','NG')
            and {_DIRECT} and coalesce(json_extract(body,'$.trial'),0)=0
            and json_array_length(coalesce(json_extract(body,'$.overrideHistory'),'[]'))>0
            order by at,id""", (model_id,)):
        item = json.loads(body)
        read = stored_values.record(item)
        key = read.get("photoHash") or did
        # Keep the actual event and its time for supersession and second-person
        # masking. Even an unreadable confirmation is about this picture.
        unreadable = bool(at is None or not stored_values.named(read) or stored_values.marks(read))
        assignment = field_evidence.assigned(item)
        prediction, score = read.get("prediction"), read.get("score")
        if unreadable and (not prediction or score is None or not 0 <= score <= 1):
            conflicts.add(key)
            continue
        if verdicts.passed_unproven(item):
            continue  # nothing proves that the photo shows the part the person passed
        if decision_records.good_without_sample(item):
            continue  # no further decision could end the conflict, and a good left out loosens no cut-off
        if item.get("sorting") or assignment.get("excluded") or not isinstance(prediction, str) or type(score) not in (int, float):
            continue
        if not 0 <= score <= 1:
            continue
        unreadable = unreadable or _region_unreadable(read)
        if not unreadable and not _same_region(item, assignment, digest, inspection_region.ever_set(state)):
            excluded.add(key)
            continue
        history = item["overrideHistory"]
        event = history[-1]
        # A good that its own record does not support is no confirmation: the record waits for a person, on a line too.
        unsupported = item["humanVerdict"] == "OK" and not supports_good(item)
        pending = decision_records.needs_second_check(item, state) or unsupported
        if decision_records.sample_unreadable(item):
            # It is left out in any case (``_region_unreadable``). Nobody's second word ends that, so the photo that stops
            # the proposal is named, unless that word is missing as well.
            pending = decision_records.awaits_second(item, state) or unsupported
        if not isinstance(event, dict) or event.get("decision") != item["humanVerdict"]:
            conflicts.add(key)
            if not pending and samples is not None and len(samples) < MAX_CONFLICT_DETAILS:
                samples.setdefault(key, [item["decisionId"]])
            continue
        row = None if unreadable else dict(
            truth=item["humanVerdict"], normal=prediction in normal, score=float(score),
            modelVerdict=item.get("modelVerdict"), time=item.get("time"), unproven=verdicts.capture_unproven(item))
        identity = (item["decisionId"], event.get("revision", len(history)), event.get("at"), prediction)
        candidates.setdefault(key, []).append((_confirmation_time(event), row, identity, pending))

    rows = []
    for key, entries in candidates.items():
        # Intake order is unrelated to confirmation order. Revisions order one record only.
        # A missing time could be newer than every dated event. Never break a conflicting tie by ID.
        latest = max((at for at, *_ in entries if at is not None), default=None)
        possible = [(row, ident, pending) for at, row, ident, pending in entries if at is None or at == latest]
        # Select the latest first. A pending revision must not revive a superseded label.
        # Do not expose a blind prediction, even in a tied conflict sample.
        unreadable = [ident[0] for row, ident, _ in possible if row is None]
        if any(pending for _, _, pending in possible):
            if unverified is not None:
                unverified.add(key)
            if len(possible) > 1 or unreadable:
                conflicts.add(key)
            continue
        if unreadable:
            conflicts.add(key)
            if samples is not None and len(samples) < MAX_CONFLICT_DETAILS:
                samples.setdefault(key, unreadable[:1])
            continue
        # Retain just one pair that demonstrates a tie, even for a frequently repeated photo.
        distinct = {}
        for row, ident, _ in possible:
            distinct.setdefault((row["truth"], row["normal"], row["score"]), ident[0])
            if len(distinct) > 1:
                conflicts.add(key)
                if samples is not None and len(samples) < MAX_CONFLICT_DETAILS:
                    samples.setdefault(key, list(distinct.values()))
                break
        if key in conflicts:
            continue
        row, identity, _ = possible[-1]
        if row.pop("unproven") and not row["normal"]:
            continue  # a defect the model saw as well: favourable, so not from a photo of an unknown part
        rows.append(row)
        if revision is not None:
            # A replacement confirmation can leave every total and proposed cut-off unchanged.
            revision.update(json.dumps([key, identity, row["truth"], row["normal"], row["score"]]).encode())
    return rows, len(excluded.difference(candidates, conflicts))


def _conflict_details(db, directory, state, samples):
    """Resolve only the bounded sample, without sending hashes, operator notes or file paths."""
    groups = []
    for ids in samples.values():
        records = []
        for identifier in ids:
            body = db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()
            if body is None:
                continue
            item = json.loads(body[0])
            event = item["overrideHistory"][-1]
            confirmed = (_confirmation_time(event)
                         if isinstance(event, dict) and event.get("decision") == item["humanVerdict"] else None)
            run, row = item.get("runId"), str(item.get("rowId"))
            link = False
            if (isinstance(run, str) and re.fullmatch("[a-f0-9]{32}", run) and re.fullmatch("[0-9]+", row)
                    and not (state.get("archivedInspections", {}).get(run) or {}).get("deletedAt")):
                root = directory / "inspections" / run
                path = root / "run.sqlite"
                link = (not root.parent.is_symlink() and not root.is_symlink()
                        and not os.path.islink(path) and store.file_there(path))
            name = item.get("name")
            records.append(dict(name=re.split(r"[/\\]", name)[-1] if isinstance(name, str) else None,
                                verdict=item["humanVerdict"], prediction=item["prediction"], score=item["score"],
                                confirmedAt=confirmed.isoformat() if confirmed else None,
                                runId=run if link else None, rowId=row if link else None))
        if records:
            groups.append(records)
    return groups


def route(rows, *, pass_cutoff, reject_cutoff, held, reject_held, percent):
    """Where each confirmed photo goes under one setting, with the expected share that reaches a person."""
    passed = rejected = review = good_rejected = defect_passed = defect_candidates = 0
    goods = sum(r["truth"] == "OK" for r in rows)
    for r in rows:
        candidate = r["normal"] and r["score"] >= pass_cutoff
        reject = not r["normal"] and r["score"] >= reject_cutoff
        defect_candidates += candidate and r["truth"] == "NG"
        if candidate and not held:
            passed += 1
            defect_passed += r["truth"] == "NG"
        elif reject and not reject_held:
            rejected += 1
            good_rejected += r["truth"] == "OK"
        else:
            review += 1
    total = len(rows)
    sample = (rejected if held else passed + rejected) * percent / 100
    to_person = review + sample
    # With neither automatic action available the routing is fixed, not a sample estimate.
    low, high = (1., 1.) if total and held and reject_held else person_interval95(review, total, percent)
    return dict(photos=total, good=goods, defects=total - goods, passed=passed, rejected=rejected, review=review,
                sample=round(sample, 1), personShare=to_person / total if total else 0.,
                personShareLow=low, personShareHigh=high,
                goodRejected=good_rejected,
                goodRejectedUnreviewed=round(good_rejected * (1 - percent / 100), 1),
                goodRejectShare=good_rejected / goods if goods else None,
                defectPassed=defect_passed, defectPassCandidates=defect_candidates)


def fit_reject(rows, current, automatic):
    """Lowest reject cut-off whose would-be rejects are at most OVERTURN_LIMIT good photos (see module text)."""
    flagged = sorted((r for r in rows if not r["normal"] and r["score"] >= REJECT_FLOOR), key=lambda r: r["score"])
    if len(flagged) < MIN_REJECT_CANDIDATES:
        return dict(cutoff=current, automatic=automatic, changed=False, reason="too_few_reject_candidates")
    goods = [r["score"] for r in flagged if r["truth"] == "OK"]
    candidates = sorted({REJECT_FLOOR, *(round(r["score"], 4) for r in flagged)})
    for cutoff in candidates:
        taken = [r for r in flagged if r["score"] >= cutoff]
        if taken and sum(r["truth"] == "OK" for r in taken) <= OVERTURN_LIMIT * len(taken):
            return dict(cutoff=cutoff, automatic=True, changed=cutoff != current or not automatic,
                        reason="fitted")
    above = round(max(goods) + .0001, 4) if goods else None
    if above is not None and above <= 1 and any(r["score"] >= above for r in flagged):
        return dict(cutoff=above, automatic=True, changed=above != current or not automatic, reason="above_good")
    return dict(cutoff=current, automatic=False, changed=automatic, reason="no_safe_cutoff")


def fit_pass(rows, current):
    """Raise the pass cut-off just above every confirmed defect that would be a pass candidate; never lower it."""
    escaped = [r["score"] for r in rows if r["truth"] == "NG" and r["normal"] and r["score"] >= current]
    if not escaped:
        return dict(cutoff=current, changed=False, blocked=False, reason="no_defect_passes")
    maximum = max(escaped)
    # Inspect the actual score before snapping to four decimals. Even the largest
    # floating point score below one is excluded by a cutoff of exactly one.
    if maximum >= 1:
        return dict(cutoff=current, changed=False, blocked=True, reason="defect_at_full_confidence")
    cutoff = min(1., round(maximum + .0001, 4))
    return dict(cutoff=cutoff, changed=True, blocked=False, reason="raised_above_defect")


# ---------------------------------------------------------------- reject safety (decision store)

def schema(db):
    db.execute("create table if not exists mes.reject_safety(model text primary key, body text not null)")


def safety_row(db, model_id):
    made = db.execute("select 1 from mes.sqlite_master where name='reject_safety'").fetchone()
    row = db.execute("select body from mes.reject_safety where model=?", (model_id,)).fetchone() if made else None
    return json.loads(row[0]) if row else dict(since=0., suspended=False)


def _reject_counts(db, model_id, since):
    """Completed and provisional random draws, each as (count, overturned to good). A line photo that may show another
    part is neither: what a person found on it says nothing certain about the reject (``capture_unproven``)."""
    from . import reject_samples, verdicts
    n = k = pending = provisional = 0
    checked = f"""select json_extract(body,'$.humanVerdict'),
            c.check_id is not null and c.agreed_at is null or {UNSUPPORTED_GOOD},
            json_object('humanVerdict',json_extract(body,'$.humanVerdict'),{verdicts.CAPTURE_FIELDS})
            from mes.decisions left join mes.field_checks c on c.check_id=id
            where json_extract(body,'$.modelId')=? and {_DIRECT}
            and json_array_length(coalesce(json_extract(body,'$.overrideHistory'),'[]'))>0"""
    for verdict, waiting, read in db.execute(f"""{checked}
            and json_extract(body,'$.fieldAssignment.rejected')=1
            and json_extract(body,'$.fieldAssignment.withdrawn') IS NOT 1
            and (json_extract(body,'$.fieldAssignment.sampled')=1 or json_extract(body,'$.fieldAssignment.stream')='audit')
            and json_extract(body,'$.humanVerdict') in ('OK','NG')
            and coalesce(json_extract(body,'$.fieldAssignment.receivedAt'),json_extract(body,'$.fieldAssignment.assignedAt'),0)>=?
            union all {checked} and {reject_samples.CHECKED} and json_extract(body,'$.rejectSample.receivedAt')>=?""", (model_id, since, model_id, since)):
        if verdicts.capture_unproven(json.loads(read)):
            continue
        if waiting:
            pending += 1
            provisional += verdict == "OK"
        else:
            n += 1
            k += verdict == "OK"
    return (n, k), (pending, provisional)


def sampled_rejects(db, model_id, since):
    return _reject_counts(db, model_id, since)[0]


def safety_view(row, n, k):
    bound = lower95(k, n)
    view = dict(since=row.get("since") or 0., samples=n, overturned=k, overturnLower95=bound,
                limit=OVERTURN_LIMIT, suspended=bool(row.get("suspended")), suspendedAt=row.get("suspendedAt"))
    if row.get("suspended") and row.get("samples") and row.get("overturned") is not None:
        view.update(samplesAtStop=row["samples"], overturnedAtStop=row["overturned"],
                    pendingAtStop=row.get("pendingAtStop", 0))
    return view


def refresh_safety(db, item):
    """Re-evaluate reject safety after a decision on a sampled reject; suspend once and raise an alert."""
    from . import field_evidence, reject_samples

    assignment = field_evidence.assigned(item)
    model_id = item.get("modelId")
    if not model_id or not (reject_samples.drawn(item) or (assignment.get("rejected") and not assignment.get("withdrawn")
            and (assignment.get("sampled") or assignment.get("stream") == "audit"))):
        return None
    return refresh_model_safety(db, model_id, item)


def refresh_model_safety(db, model_id, item):
    row = safety_row(db, model_id)
    completed, (pending, provisional) = _reject_counts(db, model_id, row.get("since") or 0.)
    if row.get("suspended"):
        return safety_view(row, *completed)
    # Never let provisional rejects dilute a stop. Keep the previous early
    # warning on all first decisions, even before the second reviews arrive.
    n, k = completed
    bound = lower95(k, n)
    if pending and (bound is None or bound <= OVERTURN_LIMIT):
        n += pending
        k += provisional
        bound = lower95(k, n)
    else:
        pending = 0
    if bound is None or bound <= OVERTURN_LIMIT:
        return safety_view(row, *completed)
    at = datetime.now(timezone.utc).isoformat()
    row = dict(row, suspended=True, suspendedAt=at, samples=n, overturned=k,
               pendingAtStop=pending, overturnLower95=bound)
    schema(db)
    db.execute("insert or replace into mes.reject_safety values(?,?)", (model_id, json.dumps(row)))
    sample = (f"두 사람 확인을 마치지 않은 {pending}장을 포함한 불합격 표본 {n}장 중 {k}장에 양품 판정이 있습니다."
              if pending else f"확인한 불합격 표본 {n}장 중 {k}장이 양품이었습니다.")
    body = dict(type=REJECT_SAFETY_TYPE, time=at, project=item.get("project"), modelId=model_id,
                decisionId=item.get("decisionId"), samples=n, overturned=k, overturnLower95=bound,
                pendingAtStop=pending, limit=OVERTURN_LIMIT,
                message=f"{sample} 이 모델의 자동 불합격을 멈추고 불합격 판정을 모두 재검으로 보냅니다.")
    db.execute("insert into mes.outbox(body) select ? where exists(select 1 from mes.hook)",
               (json.dumps(body, ensure_ascii=False),))
    from . import alert_mail
    alert_mail.schema(db)
    alert_mail.enqueue(db, body)
    return safety_view(row, *completed)


def reset_safety(project, model_id, at, *, rollback=False, restore=None, checked=None):
    """Start a new sampling window, or restore the suspension that belonged to the old setting.

    A fresh reject fit may clear only the stop seen by that fit. An audit decision that suspended the
    model after the proposal was computed wins even when the two writes overlap.
    """
    from . import decision_records
    row = restore or dict(since=at, suspended=False)
    with decision_records.connection(store.v2_dir(project)) as db:
        schema(db)
        db.execute("""insert into mes.reject_safety values(:model,:row)
                   on conflict(model) do update set body=excluded.body
                   where coalesce(json_extract(body,'$.suspended'),0)=0
                      or :unconditional
                      or (:release and json_extract(body,'$.suspendedAt') is :checked_at)""",
                   dict(model=model_id, row=json.dumps(row), unconditional=not rollback and checked is None,
                        release=not rollback and bool(checked and checked.get("suspended")),
                        checked_at=(checked or {}).get("suspendedAt")))


def reject_hold(db, state, model_id):
    """Why automatic rejection of this model is held now, or None. ``db`` has the decision store attached."""
    saved = (state.get(STATE) or {}).get(model_id) or {}
    if saved.get("automaticReject") is False:
        return "calibration"
    return "reject_safety" if safety_row(db, model_id).get("suspended") else None


def project_reject_hold(project, state, model_id):
    """reject_hold for callers without an open decision store (the routing forecast)."""
    from . import decision_records
    if (saved_setting(state, model_id) or {}).get("automaticReject") is False:
        return "calibration"
    if not project.get("project_dir") or not (store.v2_dir(project) / decision_records.FILE).is_file():
        return None
    with decision_records.connection(store.v2_dir(project)) as db:
        field_reviews.ensure_current(db, project, state)
        return reject_hold(db, state, model_id)


def hold_reject(result, db, state, model_id):
    """Send a model reject to a person while automatic rejection is held. Returns True when it changed."""
    if result.get("verdict") != "NG" or not reject_hold(db, state, model_id):
        return False
    result.update(verdict="REVIEW", reason="reject_suspended", sampleOf="NG", heldModelGood=False)
    return True


# ---------------------------------------------------------------- response models

class CalibrationSetting(BaseModel):
    passCutoff: float
    rejectCutoff: float
    automaticReject: bool


class CalibrationRouted(BaseModel):
    photos: int
    good: int
    defects: int
    passed: int
    rejected: int
    review: int
    sample: float
    personShare: float
    personShareLow: float | None = None
    personShareHigh: float | None = None
    goodRejected: int
    goodRejectedUnreviewed: float
    goodRejectShare: float | None = None
    defectPassed: int
    defectPassCandidates: int


class CalibrationOutcome(BaseModel):
    held: CalibrationRouted
    opened: CalibrationRouted | None = None
    """The same photos with automatic pass open. None while this release does not open it (``Calibration.notShown``)."""


class RejectSafety(BaseModel):
    modelId: str
    since: float
    samples: int
    overturned: int
    overturnLower95: float | None = None
    limit: float
    suspended: bool
    suspendedAt: str | None = None
    samplesAtStop: int | None = None
    overturnedAtStop: int | None = None
    pendingAtStop: int = 0
    calibrationHold: bool = False


class CalibrationEntry(BaseModel):
    rejectSafetyAction: Literal["refit", "retain", "restore"] | None = None
    regionRevision: int | None = None
    id: str
    at: str
    actor: str
    action: Literal["apply", "rollback"]
    modelId: str
    modelDisplayName: str | None = None
    reason: str
    before: CalibrationSetting | None = None
    after: CalibrationSetting | None = None
    photos: int | None = None
    personShareBefore: float | None = None
    personShareAfter: float | None = None
    goodRejectedBefore: int | None = None
    goodRejectedAfter: int | None = None


class CalibrationConflictRecord(BaseModel):
    name: str | None = None
    verdict: Literal["OK", "NG"]
    prediction: str
    score: float
    confirmedAt: str | None = None
    runId: str | None = None
    rowId: str | None = None


class Calibration(BaseModel):
    conflictPhotos: int = 0
    conflictDetails: list[list[CalibrationConflictRecord]] = Field(default_factory=list)
    previewRevision: str | None = None
    rollbackTargetId: str | None = None
    rollbackRestoresStop: bool = False
    regionRevision: int = 0
    excludedByRegion: int = 0
    excludedByReview: int = 0
    modelId: str
    available: bool
    unavailableReason: Literal["unsupported_task", "no_pass_gate", "not_designated"] | None = None
    held: bool
    auditPercent: int
    minimumPhotos: int
    minimumRejectCandidates: int
    overturnLimit: float
    reviewShareLimit: float
    trainingPassCutoff: float | None = None
    confirmed: int
    confirmedGood: int
    confirmedDefects: int
    confirmedRejectCandidates: int
    ready: bool
    current: CalibrationSetting | None = None
    proposed: CalibrationSetting | None = None
    changed: bool
    rejectReason: str | None = None
    passReason: str | None = None
    before: CalibrationOutcome | None = None
    after: CalibrationOutcome | None = None
    suggestRetrain: bool
    retrainReason: Literal["review_share", "defect_pass_blocked"] | None = None
    canApply: bool
    canRollback: bool
    rejectSafety: RejectSafety | None = None
    history: list[CalibrationEntry]
    notShown: release_answers.NotShown | None = None


class CalibrationApply(BaseModel):
    expectedPreviewRevision: str | None = Field(default=None, max_length=64)
    expectedRegionRevision: int = Field(default=0, ge=0, strict=True)
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=500)
    expected: CalibrationSetting


class CalibrationRollback(BaseModel):
    expectedApplyId: str | None = Field(default=None, max_length=128)
    expectedRegionRevision: int = Field(default=0, ge=0, strict=True)
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=500)


class RejectSafetyList(BaseModel):
    items: list[RejectSafety]


# ---------------------------------------------------------------- proposal

def saved_setting(state, model_id):
    return (state.get(STATE) or {}).get(model_id)


def history(state, model_id=None):
    items = list(state.get(HISTORY) or [])
    return [item for item in items if model_id is None or item["modelId"] == model_id]


def _history_and_targets(state, model_id=None):
    """Match each rollback to the application it undid, including nested changes on different models."""
    targets = {}
    visible = []
    for item in history(state, model_id):
        applied = targets.setdefault(item["modelId"], [])
        row = {k: v for k, v in item.items() if k not in ("previous", "previousSuspension", "refitRejects")}
        if item["action"] == "apply":
            applied.append(item)
            if item.get("previousSuspension"):
                row["rejectSafetyAction"] = "refit" if item.get("refitRejects", True) else "retain"
        elif applied:
            target = applied.pop()
            if target.get("previousSuspension"):
                row["rejectSafetyAction"] = "restore" if target.get("refitRejects", True) else "retain"
        visible.append(row)
    return visible[::-1], {key: stack[-1] for key, stack in targets.items() if stack}


def public_history(state):
    return _history_and_targets(state)[0]


def _rollback_target_id(applied, saved):
    if applied:
        return applied["id"]
    # An early installation may have saved a calibration without an application record.
    return hashlib.sha256(json.dumps(saved, sort_keys=True).encode()).hexdigest()


def _gate(project, model_id, state):
    from backend.engine.getitune_runtime import classifier
    from . import routes
    model = classifier(model_id, Path(project["models_dir"]))
    if model is None or "passGate" not in model.metadata:
        return None, None
    facts = routes._field_policy(project, model_id, model, state)
    return model, facts


def _safety(project, model_id, state):
    from . import decision_records
    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return dict(modelId=model_id, **safety_view(dict(since=0.), 0, 0),
                    calibrationHold=(saved_setting(state, model_id) or {}).get("automaticReject") is False)
    with decision_records.connection(directory) as db:
        field_reviews.ensure_current(db, project, state)
        row = safety_row(db, model_id)
        n, k = sampled_rejects(db, model_id, row.get("since") or 0.)
    return dict(modelId=model_id, **safety_view(row, n, k),
                calibrationHold=(saved_setting(state, model_id) or {}).get("automaticReject") is False)


def _setting(facts, saved):
    return dict(passCutoff=float(facts["effectiveThreshold"]),
                rejectCutoff=float(facts.get("effectiveDefectThreshold", DEFAULT_REJECT)),
                automaticReject=(saved or {}).get("automaticReject", True) is not False)


def proposal(project, model_id, state, *, actor=None):
    from . import decision_records, designation, inspection_region
    visible, targets = _history_and_targets(state, model_id)
    out = dict(regionRevision=inspection_region.revision(state), excludedByRegion=0,
               modelId=model_id, available=False, history=visible, held=True,
               auditPercent=0, minimumPhotos=MIN_CONFIRMED, minimumRejectCandidates=MIN_REJECT_CANDIDATES,
               overturnLimit=OVERTURN_LIMIT, reviewShareLimit=REVIEW_SHARE_LIMIT, confirmed=0, confirmedGood=0,
               confirmedDefects=0, confirmedRejectCandidates=0, ready=False, changed=False, suggestRetrain=False,
               canApply=False, canRollback=False)
    if project["task"] != "classification":
        return dict(out, unavailableReason="unsupported_task")
    model, facts = _gate(project, model_id, state)
    from .verdict import NO_VALID_CUTOFF, project_normal_classes
    if not facts or "effectiveThreshold" not in facts or facts.get("reason") in NO_VALID_CUTOFF:
        return dict(out, unavailableReason="no_pass_gate")
    normal = project_normal_classes(model.metadata["classes"], state)
    percent = max(state.get("fieldAuditPercent", 5), review_claims.percent(state))
    saved = saved_setting(state, model_id) or {}
    current = _setting(facts, saved)
    # Nothing passes under a hidden area, whatever the cut-off: no preview may promise a pass there.
    region_hidden = inspection_region.hidden(state)
    held = region_hidden or bool(facts.get("reviewAllNormal", True))
    rows, conflicts, samples, unverified = [], set(), {}, set()
    revision = hashlib.sha256()
    directory = store.v2_dir(project)
    if (directory / decision_records.FILE).is_file():
        with decision_records.connection(directory) as db:
            rows, out["excludedByRegion"] = confirmed_rows(
                db, model_id, normal, state, revision=revision, conflicts=conflicts, samples=samples,
                unverified=unverified,
            )
            out["excludedByReview"] = len(unverified)
            if conflicts:
                out.update(conflictPhotos=len(conflicts), conflictDetails=_conflict_details(db, directory, state, samples))
    goods = sum(r["truth"] == "OK" for r in rows)
    flagged = sum(not r["normal"] and r["score"] >= REJECT_FLOOR for r in rows)
    out.update(available=True, held=held, auditPercent=percent,
               trainingPassCutoff=float(facts.get("selectedThreshold", current["passCutoff"])),
               confirmed=len(rows), confirmedGood=goods, confirmedDefects=len(rows) - goods,
               confirmedRejectCandidates=flagged, current=current, ready=len(rows) >= MIN_CONFIRMED,
               rejectSafety=_safety(project, model_id, state))
    if state.get("activeModelId") != model_id:
        return dict(out, unavailableReason="not_designated", ready=False)
    applied = targets.get(model_id)
    out["canRollback"] = bool(saved) and designation.can_designate(state, actor)
    if saved:
        out["rollbackTargetId"] = _rollback_target_id(applied, saved)
        out["rollbackRestoresStop"] = bool(applied and applied.get("previousSuspension")
                                           and applied.get("refitRejects", True))

    if conflicts:
        return dict(out, ready=False, passReason="conflicting_confirmations")

    def outcome(setting, *, suspended=False):
        args = dict(pass_cutoff=setting["passCutoff"], reject_cutoff=setting["rejectCutoff"],
                    reject_held=suspended or not setting["automaticReject"], percent=percent)
        return dict(held=route(rows, held=True, **args), opened=route(rows, held=region_hidden, **args))

    # A suspension overrides the saved setting in production. Only a fresh fit can lift it.
    suspended = out["rejectSafety"]["suspended"]
    out["before"] = outcome(current, suspended=suspended) if rows else None
    if not out["ready"]:
        return out
    effective = dict(current, automaticReject=current["automaticReject"] and not suspended)
    reject = fit_reject(rows, current["rejectCutoff"], effective["automaticReject"])
    passing = fit_pass(rows, current["passCutoff"])
    proposed = dict(passCutoff=passing["cutoff"], rejectCutoff=reject["cutoff"], automaticReject=reject["automatic"])
    # The cut-offs were fitted on these very photos, so a 95% range would claim more than was measured.
    after = {gate: dict(routed, personShareLow=None, personShareHigh=None) for gate, routed in outcome(proposed).items()}
    out.update(proposed=proposed, after=after, rejectReason=reject["reason"], passReason=passing["reason"],
               changed=proposed != effective)
    # Audit draws are a policy choice. More training cannot remove them.
    share = after["opened"]["review"] / after["opened"]["photos"]
    if passing["blocked"]:
        out.update(suggestRetrain=True, retrainReason="defect_pass_blocked")
    elif share > REVIEW_SHARE_LIMIT and not region_hidden:
        out.update(suggestRetrain=True, retrainReason="review_share")
    # Equal cut-offs do not imply equal evidence or the same suspension.
    revision.update(json.dumps([
        model_id, out["regionRevision"], out["history"][0]["id"] if out["history"] else None,
        current, proposed, out["rejectSafety"], held, percent, out["trainingPassCutoff"], len(unverified),
        state.get("passRuleRevision", 0), len(state.get("passCriterionHistory", [])),
    ], sort_keys=True).encode())
    out["previewRevision"] = revision.hexdigest()
    out["canApply"] = out["changed"] and designation.can_designate(state, actor)
    return out


def told(out):
    """The proposal as it leaves the server. While this release opens no automatic pass, nothing says where the photos would go
    with it open: not the counts, nor the advice to train again that rests on them (``review_share``)."""
    if not release_answers.closed():
        return out
    out = dict(out, notShown=release_gate.AUTOMATIC_PASS_CODE,
               **{key: dict(out[key], opened=None) for key in ("before", "after") if out.get(key)})
    if out.get("retrainReason") == "review_share":
        out.update(suggestRetrain=False, retrainReason=None)
    return out


def _check_region(state, expected):
    from . import inspection_region
    if inspection_region.revision(state) != expected:
        raise ApiV2Error(409, "region_changed",
                         "검사 영역이 바뀌었습니다. 현재 영역에서 확인한 사진과 기준을 다시 확인하십시오.")


def _actor(request):
    return getattr(request.state, "team_actor", None)


@router.get("/models/{model_id}/calibration", response_model=Calibration, openapi_extra=policy("read"))
def calibration_preview(project_id: str, model_id: str, request: Request):
    """Cut-offs fitted to the photos people confirmed on the line, and what they change on those photos."""
    from . import routes
    project = routes._project(request)
    routes._model(request, project, model_id)
    return told(proposal(project, model_id, store.read_state(project), actor=_actor(request)))


def _entry(request, project, model_id, action, reason, before, after, facts=None):
    from . import designation
    facts = facts or {}
    return dict(id=uuid.uuid4().hex, at=datetime.now(timezone.utc).isoformat(), actor=designation._actor(request),
                action=action, modelId=model_id, modelDisplayName=designation._name(project, model_id),
                reason=reason, before=before, after=after, **facts)


def _proposal_for_write(db, project, model_id, request, body):
    """Validate on a stable catalog and decision ledger, returning with both reserved for writing.

    A folder review can commit into mes without the project lock. Do the expensive fit before
    reserving the writer, then compare both data versions on this same connection. A concurrent
    unrelated intake may leave the proposal intact, so allow one fresh read before refusing.
    """
    from . import decision_records, designation

    decision_records.attach(db, store.v2_dir(project))
    schema(db)

    def versions():
        return db.execute("pragma main.data_version").fetchone(), db.execute("pragma mes.data_version").fetchone()

    for _ in range(2):
        before = versions()
        state = store.snapshot_state(project)
        designation.require_designation_owner(request, state)
        if state.get("activeModelId") != model_id:
            raise ApiV2Error(409, "designation_changed", "현재 운영 모델을 다시 확인하십시오.")
        _check_region(state, body.expectedRegionRevision)
        shown = proposal(project, model_id, state, actor=_actor(request))
        db.execute("begin immediate")
        if versions() == before:
            return state, shown
        db.rollback()
    raise ApiV2Error(409, "calibration_changed", "확인하는 동안 검사 기록이 바뀌었습니다. 적용 근거를 다시 확인하십시오.")


@router.post("/models/{model_id}/calibration", response_model=Calibration, openapi_extra=policy("direct", CalibrationApply))
def apply_calibration(project_id: str, model_id: str, request: Request, body: CalibrationApply):
    """Apply the proposed cut-offs with a reason. Refused when the proposal changed since it was shown."""
    from . import designation, photo_pages, routes
    project = routes._project(request)
    routes._model(request, project, model_id)
    reason = body.reason.strip()
    if not reason:
        raise ApiV2Error(422, "reason_required", "기준을 맞추는 사유를 입력하십시오.")
    # Keep settings and the new sampling window in order with a concurrent rollback.
    with store.project_lock(project):
        with photo_pages.connection(project) as db:
            state, shown = _proposal_for_write(db, project, model_id, request, body)
            if shown.get("passReason") == "conflicting_confirmations":
                raise ApiV2Error(409, "calibration_changed",
                                 "마지막 판정이나 검사 영역 기록을 확인할 수 없는 사진이 있습니다. "
                                 "기준 맞춤 화면에서 해당 사진을 확인하십시오.")
            if not shown.get("ready") or not shown.get("proposed"):
                raise ApiV2Error(409, "calibration_not_ready", "확인한 현장 사진이 부족해 기준을 맞출 수 없습니다.")
            if shown["proposed"] != body.expected.model_dump():
                raise ApiV2Error(409, "calibration_changed", "확인하는 동안 제안 기준이 바뀌었습니다. 내용을 다시 확인하십시오.")
            if not shown["changed"]:
                raise ApiV2Error(409, "calibration_unchanged", "지금 기준과 같습니다.")
            if body.expectedPreviewRevision != shown["previewRevision"]:
                raise ApiV2Error(409, "calibration_changed",
                                 "확인한 사진이나 판정 기준이 바뀌었습니다. 자동 불합격 상태와 적용 근거를 다시 확인하십시오.")
            at = time.time()
            before = saved_setting(state, model_id)
            safety = shown["rejectSafety"]
            pause = {k: safety[k] for k in ("since", "suspended", "suspendedAt")} if safety["suspended"] else None
            fresh_fit = shown["rejectReason"] in ("fitted", "above_good") and shown["proposed"]["automaticReject"]
            state.setdefault(STATE, {})[model_id] = dict(shown["proposed"], at=at)
            state[HISTORY] = [*history(state), _entry(
                request, project, model_id, "apply", reason, shown["current"], shown["proposed"],
                dict(regionRevision=shown["regionRevision"], photos=shown["confirmed"],
                     personShareBefore=shown["before"]["held"]["personShare"],
                     personShareAfter=shown["after"]["held"]["personShare"],
                     goodRejectedBefore=shown["before"]["held"]["goodRejected"],
                     goodRejectedAfter=shown["after"]["held"]["goodRejected"], previous=before,
                     previousSuspension=pause, refitRejects=fresh_fit))]
            # Change the rule and expire exceptions under the same reservation. Never copy the
            # snapshot's photo or job records into catalog metadata.
            meta, _ = photo_pages.metadata(db)
            meta[STATE], meta[HISTORY] = state[STATE], state[HISTORY]
            store.invalidate_pass_exceptions(
                meta, designation._actor(request), "첫날 기준 맞춤을 적용해 자동 합격 예외를 해제했습니다.")
            db.execute("update meta set body=? where id=1", (json.dumps(meta),))
        if fresh_fit:
            reset_safety(project, model_id, at, checked=safety)
    return told(proposal(project, model_id, store.read_state(project), actor=_actor(request)))


@router.post("/models/{model_id}/calibration/rollback", response_model=Calibration,
             openapi_extra=policy("direct", CalibrationRollback))
def rollback_calibration(project_id: str, model_id: str, request: Request, body: CalibrationRollback):
    """Return to the cut-offs in force before the latest calibration of this model, with a reason."""
    from . import designation, routes
    project = routes._project(request)
    routes._model(request, project, model_id)
    reason = body.reason.strip()
    if not reason:
        raise ApiV2Error(422, "reason_required", "되돌리는 사유를 입력하십시오.")
    at = time.time()
    with store.transaction(project) as state:
        designation.require_designation_owner(request, state)
        _check_region(state, body.expectedRegionRevision)
        if state.get("activeModelId") != model_id:
            raise ApiV2Error(409, "designation_changed", "현재 운영 모델을 다시 확인하십시오.")
        saved = saved_setting(state, model_id)
        if not saved:
            raise ApiV2Error(409, "nothing_to_roll_back", "되돌릴 기준 맞춤이 없습니다.")
        applied = _history_and_targets(state, model_id)[1].get(model_id)
        if body.expectedApplyId != _rollback_target_id(applied, saved):
            raise ApiV2Error(409, "calibration_changed",
                             "되돌릴 기준이 바뀌어 취소하지 않았습니다. 기준 맞춤 이력을 다시 확인하십시오.")
        previous = applied.get("previous") if applied else None
        current = {k: saved[k] for k in ("passCutoff", "rejectCutoff", "automaticReject")}
        if previous:
            state[STATE][model_id] = dict(previous, at=at)
        else:
            state[STATE].pop(model_id, None)
        store.invalidate_pass_exceptions(
            state, designation._actor(request), "첫날 기준 맞춤을 되돌려 자동 합격 예외를 해제했습니다.")
        # Removing the last calibration restores the training / stricter project settings.
        # Record the values in force now, without inferring them later from a changed project.
        _, facts = _gate(project, model_id, state)
        restored = _setting(facts, previous) if facts and "effectiveThreshold" in facts else (
            {k: previous[k] for k in current} if previous else None)
        state[HISTORY] = [*history(state), _entry(
            request, project, model_id, "rollback", reason, current, restored,
            dict(regionRevision=body.expectedRegionRevision))]
        # Reinstate an earlier stop before restoring its thresholds. Never clear an outstanding one.
        if applied and applied.get("refitRejects", True):
            reset_safety(project, model_id, at, rollback=True, restore=applied.get("previousSuspension"))
    return told(proposal(project, model_id, store.read_state(project), actor=_actor(request)))


@router.get("/reject-safety", response_model=RejectSafetyList, openapi_extra=policy("read"))
def reject_safety(project_id: str, request: Request):
    """Models whose automatic rejection is held now (sampled rejects overturned, or held by calibration)."""
    from . import decision_records, routes
    project = routes._project(request)
    state = store.metadata(project)[0]
    items = []
    held_by_calibration = {m for m, s in (state.get(STATE) or {}).items() if s.get("automaticReject") is False}
    directory = store.v2_dir(project)
    suspended = {}
    if (directory / decision_records.FILE).is_file():
        with decision_records.connection(directory) as db:
            field_reviews.ensure_current(db, project, state)
            schema(db)
            for model, body in db.execute("select model,body from mes.reject_safety"):
                row = json.loads(body)
                if row.get("suspended"):
                    suspended[model] = safety_view(row, *sampled_rejects(db, model, row.get("since") or 0.))
    for model in sorted(held_by_calibration | set(suspended)):
        view = suspended.get(model) or safety_view(dict(since=0.), 0, 0)
        items.append(dict(modelId=model, **view, calibrationHold=model in held_by_calibration))
    return dict(items=items)

