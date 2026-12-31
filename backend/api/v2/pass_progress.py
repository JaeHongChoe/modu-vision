"""How far a model is from automatic pass, and what automatic pass would leave for people. Display only.

Nothing here decides a verdict or feeds one. The conditions are the ones the inspection enforces, read from the gates
that enforce them (designation.pass_criterion, field_evidence.permission, localization_gate, inspection_region and
drift_watch); this module only lists each with what is required, what the project has and what is left. While the
model is held at least one listed condition is unmet, whatever the reason: a hold this list cannot name is shown as
``other`` instead of an all-met list.

Two figures are estimates and say so. ``pace`` extends the recent rate of confirmed defective parts, and refuses when
there are too few of them or when more parts cannot open the gate. ``opened`` routes the stored evaluation photos by
the current criteria as if the hold were gone; it is withheld for a model whose evaluation passes a defect, so no
saving is ever shown next to a known miss.
"""
from __future__ import annotations

import time
from typing import Literal

from pydantic import BaseModel

from backend import release_gate

from . import designation, drift_watch, field_evidence, field_tally, inspection_region, pass_stops, release_answers, store, stored_values
from .review_counts import routed_counts
from .sequential_gate import needed

WINDOW_DAYS = 14
MIN_PARTS = 5
"""Below five confirmed defective parts the 95% range of a rate spans more than a factor of seven."""
MIN_DAYS = 3
FAR_DAYS = 365

UNFILLABLE = ("patch_model", "learned_enhancement", "pretrained_required", "no_field_gate")


class PassCondition(BaseModel):
    key: Literal["designated", "normal_label", "training_basis", "stored_defects", "stored_missed",
                 "stored_misclassified", "stored_locations", "region", "field_defects", "field_stop",
                 "reentry_defects", "reentry_missed", "reentry_good", "drift", "other"]
    state: Literal["met", "unmet", "blocked", "waiting", "unmeasured"]
    """``blocked``: more photos or parts of this model cannot meet it. ``waiting``: an earlier photo is unconfirmed,
    so later confirmations are not counted yet. ``unmeasured``: there is nothing to compare; never shown as zero."""
    unit: Literal["photo", "part"] | None = None
    required: int | None = None
    has: int | None = None
    remaining: int | None = None
    reason: str | None = None


class PassPace(BaseModel):
    status: Literal["estimate", "not_enough", "other_conditions", "waiting", "met"]
    windowDays: int
    """Days the rate covers: the last fourteen, or since the first photo under the current criteria."""
    hasRecords: bool = True
    """False only when no photo was inspected under the current criteria. On the first day ``windowDays`` is 0 too."""
    parts: int
    remaining: int | None = None
    days: int | None = None
    daysLow: int | None = None
    daysHigh: int | None = None
    """95% range from the number of parts seen. None: longer than a year or without a bound."""
    minimumParts: int = MIN_PARTS
    minimumDays: int = MIN_DAYS


class OpenedLoad(BaseModel):
    split: str | None = None
    photos: int
    passed: int
    rejected: int
    review: int
    sample: float
    personShare: float
    personShareLow: float | None = None
    personShareHigh: float | None = None


class PassProgress(BaseModel):
    conditions: list[PassCondition]
    target: float
    fieldBase: int | None = None
    """Defective parts the target needs when none is missed."""
    fieldMissed: int
    pace: PassPace | None = None
    opened: OpenedLoad | None = None
    openedUnavailable: Literal["already_open", "cannot_open", "evaluation_missed", "no_scores", "missing_good",
                               "missing_defect"] | None = None
    notShown: release_answers.NotShown | None = None
    """Set while this release opens no automatic pass: ``conditions`` is empty and there is no other number than the target
    and the missed defects."""


def count(key, required, has, unit, *, reason=None, limit=False):
    """One counted condition. ``limit``: ``required`` is the most that is allowed (misses), not a minimum."""
    if has is None:
        return dict(key=key, state="unmeasured", unit=unit, required=required, reason=reason)
    if limit:
        return dict(key=key, state="met" if has <= required else "blocked", unit=unit, required=required, has=has,
                    reason=reason)
    left = max(0, required - has)
    return dict(key=key, state="unmet" if left else "met", unit=unit, required=required, has=has, remaining=left,
                reason=reason)


def fact(key, reason, *, blocked=False):
    return dict(key=key, state="blocked" if reason and blocked else "unmet" if reason else "met", reason=reason)


def training_basis(project, model_id, applied, gate):
    """Why this model itself cannot pass, whatever people confirm. None when its training supports a gate."""
    config = gate.get("fieldConfig")
    if applied.get("patch"):
        return "patch_model"
    spec = applied.get("enhancement")
    if spec:
        from backend.engine.enhancement_runtime import LEARNED
        if spec.get("method") in LEARNED:
            return "learned_enhancement"
    reason = config["baseReason"] if config else gate.get("reason")
    if reason not in (None, "miss_bound_exceeded", "independent_defect_missed", "normal_label_changed",
                      *field_evidence.MODEL_STOPS, field_evidence.REENTRY_REASON, field_evidence.DRIFT_HOLD,
                      field_evidence.CHECK_RUNNING, "stored_evaluation_required", "model_not_designated"):
        return reason
    if config and config.get("inputsKnown") is False:
        return "unverifiable_inputs"
    if applied.get("trainingNotice"):
        return "pretrained_required"
    # A filter in front of the model drops the field policy from its inspections (inspection.policy_view).
    if not config or spec:
        return None if reason == "normal_label_changed" else "no_field_gate"
    return None


def missed_so_far(gate):
    return int(gate.get("independentMisses") or 0) if gate.get("fieldConfig") else 0


UNREAD = object()


def conditions(project, model_id, state, applied, gate, held, facts=UNREAD):
    """``facts``: the stored evaluation as the same answer already read it (designation.stored_pass_facts)."""
    active = state.get("activeModelId") == model_id
    rows = [fact("designated", None if active else "model_not_designated")]
    if project["task"] == "classification":
        role = ("normal_label_required" if state.get("normalLabelRequired") else
                "normal_label_changed" if gate.get("reason") == "normal_label_changed" else None)
        rows.append(fact("normal_label", role))
    rows.append(fact("training_basis", training_basis(project, model_id, applied, gate), blocked=True))
    if unchecked := pass_stops.learning_unchecked(project, model_id):
        rows.append(fact("other", unchecked, blocked=True))

    if facts is UNREAD:
        facts = designation.stored_pass_facts(project, state, model_id)
    if getattr(getattr(facts, "files", None), "origin", None) == "upgrade":
        facts = None   # an upgrade noted the files; nobody measured them (``designation.model_criterion``)
    if facts is not None:
        facts = stored_values.evaluation(facts)
        if stored_values.marks(facts):
            facts = None   # no favourable count rests on an unreadable comparison
    certified = designation.certification(facts, designation.minimum_defects(state))
    if certified.get("reason") in ("validation_only", "other_criterion", "no_evaluation"):
        facts = None
    compared = (facts or {}).get("defects") or 0
    units = (facts or {}).get("units")
    rows.append(count("stored_defects", designation.minimum_defects(state), facts["defects"] if facts else None, "photo")
                if units is None else count("stored_defects", designation.minimum_defects(state), units, "part"))
    # No defect photo was compared: zero misses would be a claim nobody measured.
    rows.append(count("stored_missed", 0, facts.get("missed") if compared else None, "photo", limit=True))
    for key, name in (("stored_misclassified", "misclassifiedDefects"), ("stored_locations", "missedLocations")):
        if facts and facts.get(name) is not None:
            rows.append(count(key, 0, facts[name] if compared else None, "photo", limit=True))
    if facts and facts.get("selectionMissed"):
        rows.append(fact("other", certified["notice"], blocked=True))
    region = applied.get("regionHold")
    if region or state.get(inspection_region.KEY):
        rows.append(fact("region", region))

    target = gate.get("missRateTarget", store.miss_rate_target(state))
    missed = missed_so_far(gate)
    evidence = gate.get("fieldEvidence") or {}
    if gate.get("fieldConfig"):
        has = int(gate.get("independentDefects") or 0)
        row = count("field_defects", has + needed(missed, has, target), has, "part")
        if evidence.get("deletedReview"):
            row.update(state="blocked", reason="deleted_review")
        elif row["remaining"] and evidence.get("waitingForReview"):
            row.update(state="waiting", reason="earlier_review")
        rows.append(row)
        reason = gate.get("reason")
        rows.append(fact("field_stop", reason if reason in (*field_evidence.MODEL_STOPS, field_evidence.CHECK_RUNNING) else None,
                         blocked=reason == "unmeasured_pass_miss"))
        fresh = gate.get("reentryEvidence")
        if fresh:
            have = fresh["caught"] + fresh["missed"]
            rows.append(count("reentry_defects", have + fresh["additionalZeroMissDefectsNeeded"], have, "part"))
            rows.append(count("reentry_missed", 0, fresh["missed"] if have else None, "part", limit=True))
            rows.append(count("reentry_good", 1, fresh["confirmedGood"], "part"))
    if not active and designation.would_reenter(state, model_id):
        rows.append(count("reentry_defects", needed(0, 0, target), 0, "part", reason=field_evidence.REENTRY_REASON))
    if active:
        rows.append(fact("drift", field_evidence.DRIFT_HOLD if drift_watch.held(state, model_id) else
                         drift_watch.unwatched(state, model_id, drift_watch.ANY_INPUT)))
    if held and all(row["state"] == "met" for row in rows):
        rows.append(fact("other", applied.get("fieldReason") or gate.get("reason") or "unknown"))
    return rows, target, missed


def confirmed_parts(db, key, since, received=None):
    """Defective parts confirmed since ``since`` that the gate counts, and when the first photo of this key arrived.

    The same exclusions as field_evidence.summarize: no carried decision, no training input, no drift hold, no
    outstanding second check, no unsampled pass and no miss. Photos of one part count once, at the first of them."""
    # A rebuild can replace a rule between the lookup and the count. Read one snapshot,
    # releasing it before any slower replay of the records.
    received = since if received is None else received
    db.execute("savepoint progress_count")
    try:
        kept = field_tally.confirmed_parts(db, key, since, received)
    finally:
        db.execute("release progress_count")
    if kept is not None:
        return kept
    return _confirmed_from_records(db, key, since, received)


def _confirmed_from_records(db, key, since, received=0):
    # Keep the gate's conservative links and holds even if an assignment is incomplete.
    rows = list(field_evidence._records(db, key))
    # A damaged assignment can bar a linked part but cannot establish the start of the window.
    first = min((a["assignedAt"] for row in rows if not row.get("assignmentUnread")
                 and "assignedAt" in (a := row["fieldAssignment"])), default=None)
    rows = field_evidence.received_since(rows, received)
    counted = []
    field_evidence.summarize(rows, counted=counted)
    linked, counted, parts = field_evidence.unified_bundles(rows), set(counted), {}
    for row in rows:
        part = linked[row["fieldAssignment"]["bundle"]]
        if part not in counted:
            continue
        word = field_evidence.word(row)
        if word["truth"] != "NG" or not word["counts"]:
            continue
        at = field_tally.confirmation_time(word["changed"])
        if at is not None:
            parts[part] = min(at, parts.get(part, at))
    return sum(at >= since for at in parts.values()), first


def pace(parts, span, remaining, ready, waiting):
    """Days until the remaining defective parts are confirmed if the recent rate holds and none is missed.

    ``span``: days on record, None when no photo was inspected under the current criteria."""
    out = dict(windowDays=max(0, int(span or 0)), hasRecords=span is not None, parts=parts, remaining=remaining)
    if not remaining:
        return dict(out, status="met")
    if not ready:
        return dict(out, status="other_conditions")
    if waiting:
        return dict(out, status="waiting")
    if parts < MIN_PARTS or span is None or span < MIN_DAYS:
        return dict(out, status="not_enough")
    from math import ceil

    from scipy.stats import chi2
    # Exact Poisson limits of the number seen, so a short record gives a wide range and not a false date.
    slow, fast = chi2.ppf(.025, 2 * parts) / 2, chi2.ppf(.975, 2 * parts + 2) / 2
    days = ceil(remaining * span / parts)
    late = ceil(remaining * span / slow)
    return dict(out, status="estimate", days=days, daysLow=ceil(remaining * span / fast),
                daysHigh=late if late <= FAR_DAYS else None)


def opened_verdict(project, applied, row, reject_held):
    if project["task"] == "anomaly" and "defectThreshold" in applied:
        from . import anomaly
        decision = anomaly.score_decision(row.get("score"), applied["reviewThreshold"], applied["defectThreshold"],
                                          suspended=False)
    else:
        decision = row.get("verdictAtThreshold")
    return "REVIEW" if decision == "NG" and reject_held else decision


def opened(project, applied, rows, known, reject_held, percent, items, split=None):
    """The stored evaluation photos routed as if only the hold were gone, or why that cannot be said."""
    states = {row["key"]: row for row in items}
    if states["training_basis"]["reason"] in UNFILLABLE:
        return None, "cannot_open"
    if any(states.get(key, {}).get("state") == "blocked"
           for key in ("stored_missed", "stored_misclassified", "stored_locations")):
        return None, "evaluation_missed"
    if not known or not rows:
        return None, "no_scores"
    routed = [dict(row, verdict=opened_verdict(project, applied, row, reject_held)) for row in rows]
    if any(row["verdict"] not in ("OK", "NG", "REVIEW") for row in routed):
        return None, "no_scores"
    if any(row.get("defective") is True and row["verdict"] == "OK" for row in routed):
        return None, "evaluation_missed"
    if not any(row.get("defective") is False for row in routed):
        return None, "missing_good"
    if not any(row.get("defective") is True for row in routed):
        return None, "missing_defect"
    counts = routed_counts(routed, False, percent, split or routed[0].get("split"))
    return dict(counts, sample=counts["rejectSample"]), None


def build(project, model_id, seen, held, now=None):
    """``seen``: what the forecast already read for this answer, so both describe the same moment."""
    state, applied, gate = seen["state"], seen["applied"], seen["gate"]
    if applied.get("mode") == "sorting" or project["task"] in ("text_reading", "image_enhancement"):
        return None
    now = time.time() if now is None else now
    if release_answers.closed():
        # What is left, the days until it is there and what an open pass would leave to people: none of it is computed for
        # an answer. The target is a setting, and a missed defect is a fact.
        return dict(conditions=[], target=gate.get("missRateTarget", store.miss_rate_target(state)),
                    fieldMissed=missed_so_far(gate), notShown=release_gate.AUTOMATIC_PASS_CODE)
    items, target, missed = conditions(project, model_id, state, applied, gate, held,
                                       seen.get("facts", UNREAD))
    out = dict(conditions=items, target=target, fieldBase=needed(0, 0, target), fieldMissed=missed)
    states = {row["key"]: row for row in items}
    config = gate.get("fieldConfig")
    if held and config and project.get("project_dir"):
        from . import decision_records
        reentry = config.get("reentryAt") or 0
        since = max(now - WINDOW_DAYS * 86400, reentry)
        with decision_records.connection(store.v2_dir(project)) as db:
            parts, first = confirmed_parts(db, config["key"], since, received=reentry)
        span = (now - max(since, first)) / 86400 if first is not None else None
        left = max(states[key].get("remaining") or 0 for key in ("field_defects", "reentry_defects") if key in states)
        ready = all(row["state"] == "met" or row["key"] in ("field_defects", "reentry_defects", "reentry_good")
                    for row in items) and states["field_defects"]["state"] != "blocked"
        out["pace"] = pace(parts, span, left, ready, states["field_defects"]["state"] == "waiting")
    if not held:
        out["openedUnavailable"] = "already_open"
        return out
    load, why = opened(project, applied, seen["rows"], seen["known"], seen["rejectHeld"], seen["percent"], items,
                       seen.get("split"))
    out.update(opened=load, openedUnavailable=why)
    return out
