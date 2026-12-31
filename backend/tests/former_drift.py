"""Frozen daily reference from before the ledger acquired daily facts."""
from collections import Counter
from datetime import timedelta
import json
from statistics import fmean, median

from backend.api.v2 import field_evidence
from backend.api.v2.verdict import NO_CUTOFF_FAMILY
from datetime import datetime
from backend.api.v2.drift import (
    FEATURES, decision_records, evidence, logger, midnight_utc, record_recovery,
    stored_values, verdicts,
)


def _measured(row, key):
    """One measurement of a photo. What is no number was not measured: the day's comparison is unknown then."""
    stats = row.get("inputStats")
    value = stats.get(key) if isinstance(stats, dict) else None
    return value if isinstance(value, (int, float)) else None


def _passes_closed(rows):
    """Did automatic pass stay closed for all these photos: the model passed none by itself, and at least one that it saw
    as good was held for a person? Where the model held them all by its own judgement, nothing was closed. A model that never
    derives a pass cutoff (``verdict.NO_CUTOFF_FAMILY``) has no candidate either: for it automatic pass is always closed."""
    held = False
    for row in rows:
        if field_evidence.passed_automatically(row) or row.get("verdict") == "합격" and not row.get("humanVerdict"):
            return False
        rule = row.get("policy")
        never = rule.get("noCutoffReason") if isinstance(rule, dict) else None
        held = held or row.get("modelVerdict") == "REVIEW" and (
            isinstance(never, str) and never in NO_CUTOFF_FAMILY
            or field_evidence.model_passed(row) is True and field_evidence.assigned(row).get("stream") != "audit")
    return held


def summarize(rows, baseline, limits):
    # Earlier inspections recorded the draw as the model's verdict.
    rows = [dict(r, modelVerdict="NG") if r.get("rejectSample") and r.get("modelVerdict") == "REVIEW" else r
            for r in rows]
    mix = Counter(r["verdict"] for r in rows)
    # A class called OK or NG is not a pass or reject. Evidence holds and
    # rejected unreadable photos are not confirmed categories either.
    sorting = [r for r in rows if r.get("sorting")]
    sorted_by_person = sum(bool(r.get("humanVerdict")) and r["verdict"].startswith("분류 · ") for r in sorting)
    reviewed = [r for r in rows if not r.get("sorting") and r.get("humanVerdict") in ("OK", "NG")
                and not verdicts.passed_unproven(r) and r.get("modelVerdict") in ("OK", "NG", "REVIEW")]
    passes = [r for r in reviewed if r["modelVerdict"] == "OK"]
    pass_fail = [r for r in passes if r["humanVerdict"] == "NG"]
    fail_pass = [r for r in reviewed if r["modelVerdict"] == "NG" and r["humanVerdict"] == "OK"]
    reviews = [r for r in rows if r.get("modelVerdict") == "REVIEW"]
    # A confident category prediction has a name and an explicit null verdict.
    # Missing predictions and missing fields must still make the rate unknown.
    model_known = all(r.get("modelVerdict") in ("OK", "NG", "REVIEW")
                      or (r.get("sorting") and "modelVerdict" in r and r["modelVerdict"] is None
                          and r.get("prediction") and r["verdict"].startswith("분류 · ")) for r in rows)
    review_rate = len(reviews)/len(rows) if rows and model_known else None
    pass_fail_rate = len(pass_fail)/len(passes) if passes else None
    scores = [r["score"] for r in rows if isinstance(r.get("score"), (int,float))]
    alerts = []
    def check(metric, value, threshold, witnesses):
        if value is not None and value > threshold:
            alerts.append(dict(metric=metric, value=value, threshold=threshold, evidence=[evidence(r) for r in witnesses]))
    judged = not _passes_closed(rows)
    if judged:
        check("reviewRate", review_rate, limits.reviewRate, reviews)
    check("passToFailRate", pass_fail_rate, limits.passToFailRate, pass_fail)
    inputs = {}
    for key in FEATURES:
        values = [_measured(r, key) for r in rows]
        avg = fmean(values) if values and None not in values else None
        ref = (baseline or {}).get(key)
        relative = abs(avg-ref)/max(abs(ref), 1) if ref is not None and avg is not None else None
        inputs[key] = dict(mean=avg, trainingMean=ref, relativeChange=relative)
        check(key, relative, limits.inputRelativeChange, rows)
    status = ("alert" if alerts else "unknown" if review_rate is None or not judged or pass_fail_rate is None
              or len(scores) != len(rows) or any(v["relativeChange"] is None for v in inputs.values()) else "within_thresholds")
    return dict(status=status, volume=len(rows), verdictMix=dict(mix), reviewRate=review_rate, reviewJudged=judged, reviewed=len(reviewed),
                sortingCount=len(sorting), sortedByPerson=sorted_by_person,
                overrideRate=sum(r["humanVerdict"] != r["modelVerdict"] for r in reviewed)/len(reviewed) if reviewed else None,
                passToFailRate=pass_fail_rate, passReviewed=len(passes), passToFail=len(pass_fail), failToPass=len(fail_pass),
                scores=dict(count=len(scores), min=min(scores), median=median(scores), max=max(scores)) if scores else None,
                inputs=inputs, alerts=alerts)


def day_rows(db, day, model, directory, modes, zone, checks=None, held=None, unread=None):
    """The day's records as they are shown (``decision_records.show_verdict``). ``checks``: catalogue state. A
    pass that waits for its second person counts as a review, and as reviewed by nobody yet. A record that cannot be
    interpreted is named and left out (its pass is held at every exit), and the others are shown. ``held``: the passes that
    are a re-check now because of something outside their inspection (``held_now.read``); what the model said of them stays."""
    checks = held.settings(checks or {}) if held else checks
    lower = decision_records._ledger_bound(midnight_utc(day, zone))
    upper = decision_records._ledger_bound(midnight_utc(day + timedelta(days=1), zone))
    # A row that is no record keeps the others from nobody. It is named once, and ``unread`` (a list) takes its identifier.
    rows = []
    for identifier, body in db.execute(
        f"select id,case when not {record_recovery.UNREADABLE} then body end from mes.decisions where at>=? and at<? "
        f"and case when {record_recovery.UNREADABLE} then 1 else "
        f"(json_extract(body,'$.modelId')=? or {stored_values.NO_MODEL}) and coalesce(json_extract(body,'$.trial'),0)=0 "
        "and json_extract(body,'$.verdict') is not '건너뜀' end order by at,id",
        (lower, upper, model)):
        if body is None:
            decision_records.unreadable_record(identifier)
            if unread is not None:
                unread.append(identifier)
        else:
            rows.append(stored_values.record(json.loads(body)))
    shown = []
    for row in rows:
        if not stored_values.named(row) or stored_values.marks(row):
            # A photo of uncertain origin cannot prove a normal day for any model.
            row.update(modelVerdict=None, score=None, humanVerdict=None)
            if row.get("verdict") in ("OK", "합격"):
                row.update(verdict="재검", reasons=[stored_values.UNREADABLE])
        try:
            decision_records.restore_sorting(row, directory, modes)
            if decision_records.pass_held(row, checks or {}) is not None or verdicts.capture_unproven(row):
                decision_records.show_verdict(row, checks or {})
                row["humanVerdict"] = row.get("humanVerdict") if row["verdict"] == "불합격" else None
            elif held and row.get("verdict") in ("합격", "OK") and (reason := held.record(row)):
                row.update(verdict="재검", reasons=[reason])
            readable = isinstance(row["verdict"], str) and isinstance(row["decisionId"], str)
        except decision_records.ODD:
            readable = False
        if readable:
            shown.append(row)
        else:
            decision_records.uninterpreted(row)
    return shown


def _dated(rows):
    """An incomplete historical record cannot be assigned to an inspection day."""
    timed = [row for row in rows if isinstance(row.get("time"), str) and row["time"].strip()]
    if len(timed) != len(rows):
        logger.warning("Drift excluded %d decision records without a time", len(rows) - len(timed))
    return timed


def _since(state, model, zone):
    from backend.api.v2.designation import history
    for entry in history(state):
        if model and entry.get("modelId") == model:
            try:
                return datetime.fromisoformat(entry["at"]).astimezone(zone).date()
            except (KeyError, TypeError, ValueError):
                return None
    return None


def _other_models(db, first, last, model, zone):
    """``{day: photos}`` that other models judged, from the totals of the operation trends, so both pages add up."""
    from backend.api.v2 import operation_trends as trends
    ready = db.execute("select done from mes.trend_ready where id=?", (trends.FILL_REVISION,)).fetchone()
    if not ready or not ready[0]:
        return None
    found, cache = Counter(), {}
    for quarter, number in db.execute(
            "select q,sum(total) from mes.trend_totals where q>=? and q<? and model not in ('',?) group by q",
            (trends.utc_bound(first, zone), trends.utc_bound(last + timedelta(days=1), zone), model or "")):
        found[trends.local_day(quarter, zone, cache)] += number
    return found
