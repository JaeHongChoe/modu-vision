"""How much work the current setting sends to a person, and what evidence automatic pass still needs.

The forecast routes the model report's own evaluation photos with the operating rule (report_tables.model_rows,
verdict.routed): while automatic pass is held, pass candidates and uncertain photos go to a person, confident
rejects stand and ``fieldAuditPercent`` of them are still sampled for a person. The daily figure scales that share
to the project's recent daily volume (non-trial inspections of the last fourteen days), or to a stated example
volume when there is no history yet. Nothing here changes a verdict.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from backend.assistant.catalogue import policy
from . import designation, evaluation_orientation, field_evidence, inspection_region, review_claims, routes, store

router = APIRouter(prefix="/projects/{project_id}")

EXAMPLE_DAILY_PHOTOS = 1000
RECENT_DAYS = 14


class RoutedCounts(BaseModel):
    split: str | None = None
    photos: int
    passed: int
    rejected: int
    review: int
    reviewDefects: int
    reviewGood: int
    rejectSample: float
    toPerson: float
    personShare: float
    personShareLow: float | None = None
    """Exact 95% interval of the share sent to a person, from the number of photos counted (sampling only)."""
    personShareHigh: float | None = None
    good: int | None = None
    goodRejected: int | None = None
    """Good photos rejected without a person in these photos."""
    goodRejectUpper95: float | None = None
    """One-sided 95% upper bound of the share of good photos rejected without a person."""


class FieldBatch(BaseModel):
    """The same forecast from line photos people confirmed with this model (calibration.py)."""
    photos: int
    good: int
    defects: int
    review: int
    rejected: int
    personShare: float
    personShareLow: float | None = None
    personShareHigh: float | None = None
    goodRejected: int
    goodRejectShare: float | None = None


class DailyLoad(BaseModel):
    photos: int
    toPerson: int
    toPersonLow: int | None = None
    toPersonHigh: int | None = None
    source: Literal["recent", "example"]
    days: int


class StoredEvidence(BaseModel):
    split: str | None = None
    defects: int
    missed: int
    misclassifiedDefects: int | None = None
    missedLocations: int | None = None
    """Detection and segmentation: defective photos whose marked location was not found (separate from missed)."""
    minimum: int
    needed: int
    met: bool


class FieldEvidence(BaseModel):
    confirmed: int
    missed: int
    needed: int | None = None
    target: float
    waiting: bool
    deletedReview: bool = False
    met: bool


class RoutingForecast(BaseModel):
    modelId: str
    held: bool
    holdReason: Literal["confirmed_pass_miss", "unmeasured_pass_miss", "overdue_audit", "unverifiable_inputs",
                        "normal_label_changed", "redesignation_confirmation_required",
                        "rotated_pass_not_offered"] | None = None
    """A stop or prerequisite that a successful stored comparison cannot clear."""
    auditPercent: int
    basis: Literal["random_within_training"] = "random_within_training"
    """How far the evaluation photos stand for later production: they were drawn at random from the photos the
    project had when the model was trained, so they share its period, lots and conditions. Later production can
    differ; the field batch, once people confirm line photos, is the better estimate."""
    regionMismatch: Literal["held", "evaluated"] | None = None
    regionEvaluation: inspection_region.RegionEvaluation | None = None
    regionHold: inspection_region.RegionHold | None = None
    """The saved scores refer to another inspection region. A later aggregate re-evaluation
    can clear the region hold, but does not replace the saved per-photo scores."""
    evaluationOrientation: evaluation_orientation.EvaluationRequired | None = None
    """The stored evaluation did not measure what inspection judges, so nothing is forecast from it."""
    trainingOrientation: evaluation_orientation.TrainingOrientation | None = None
    """The model learned from turned photos as stored, or that is not known. Only a new training opens its passes."""
    evaluation: RoutedCounts | None = None
    fieldBatch: FieldBatch | None = None
    daily: DailyLoad | None = None
    stored: StoredEvidence | None = None
    field: FieldEvidence | None = None
    labelledDefects: int | None = None
    defectPhotosToAdd: int | None = None
    fastest: list[Literal["add_defects_and_retrain", "retrain_without_misses", "confirm_defects",
                          "finish_pass_candidates"]] = []


def routed_counts(rows, held, percent, split=None, sampled=None):
    """Counts of the evaluation photos by operating verdict and the share that reaches a person.

    Held: rejects are sampled by the inspection's own draw (field_evidence.reject_sampled). ``sampled(row)`` answers
    it for one reject row (True/False), or None when the photo's content is unknown, which counts the expected share.
    Without ``sampled`` every reject counts the expected share. Open: the random audit is drawn per bundle at
    inspection time, so the forecast counts its expected share of every scored photo."""
    passed = sum(row["verdict"] == "OK" for row in rows)
    rejected = sum(row["verdict"] == "NG" for row in rows)
    review = sum(row["verdict"] == "REVIEW" for row in rows)
    defects = sum(row["verdict"] == "REVIEW" and row.get("defective") is True for row in rows)
    draws = []
    if held:
        draws = [sampled(row) if sampled else None for row in rows if row["verdict"] == "NG"]
        sample = sum(1 for d in draws if d is True) + sum(d is None for d in draws) * percent / 100
    else:
        sample = (passed + rejected) * percent / 100
    total = len(rows)
    to_person = review + sample
    from .calibration import interval95, person_interval95, upper95
    selected = sum(d is True for d in draws)
    unknown = sum(d is None for d in draws)
    if unknown == len(draws) or (percent == 100 and selected + unknown == rejected):
        low, high = person_interval95(review, total, percent)
    else:
        # With recorded draws the outcome is observed. If only some photo hashes
        # are missing, span the possible outcomes instead of rounding an expectation.
        low = interval95(review + selected, total)[0]
        high = interval95(review + selected + (unknown if percent else 0), total)[1]
    good = sum(row.get("defective") is False for row in rows)
    good_rejected = sum(row.get("defective") is False and row["verdict"] == "NG" for row in rows)
    return dict(split=split, photos=total, passed=passed, rejected=rejected, review=review, reviewDefects=defects,
                reviewGood=review - defects, rejectSample=round(sample, 1), toPerson=round(to_person, 1),
                personShare=to_person / total if total else 0.,
                personShareLow=low, personShareHigh=high,
                good=good, goodRejected=good_rejected, goodRejectUpper95=upper95(good_rejected, good))


def reject_draw(applied, model_state, percent):
    """The inspection's reject-sample draw for one evaluation row. Inspection samples held rejects only under a field
    evidence policy (inspection.run_policy ``fieldConfig``); without one no reject goes to a person."""
    key = (applied.get("fieldConfig") or {}).get("key")
    photos = (model_state or {}).get("photos") or {}

    def sampled(row):
        if key is None:
            return False
        digest = (photos.get(row.get("photoId")) or {}).get("sha256")
        return field_evidence.reject_sampled(key, digest, percent) if digest else None
    return sampled


def daily_volume(project, now=None):
    """Mean photos per active inspection day over the same local dates as operation trends."""
    from . import decision_records, operation_trends as trends
    from .errors import ApiV2Error

    directory = store.v2_dir(project)
    if not (directory / decision_records.FILE).is_file():
        return None
    from .operation_time import server_zone
    current = now or datetime.now(server_zone())
    zone = current.tzinfo or timezone.utc
    first = current.date() - timedelta(days=RECENT_DAYS - 1)
    after = current.date() + timedelta(days=1)
    with decision_records.connection(directory) as db:
        # Never substitute the example volume or a partial average during a historical backfill.
        if trends.prepare(db, directory=directory):
            raise ApiV2Error(503, "records_preparing", "이전 결정 기록을 정리하는 중입니다. 잠시 후 다시 시도하십시오.")
        rows = db.execute("""select q, sum(total) from mes.trend_totals
                             where q>=? and q<? group by q having sum(total)>0""",
                          (trends.utc_bound(first, zone), trends.utc_bound(after, zone))).fetchall()
    if not rows:
        return None
    cache = {}
    days = {trends.local_day(key, zone, cache) for key, _ in rows}
    return round(sum(count for _, count in rows) / len(days)), len(days)


def field_gate(project, model_id, state):
    """The prospective evidence gate of this model, as the project block reports it (routes._roles)."""
    task = project["task"]
    if task == "classification":
        from backend.engine.getitune_runtime import classifier
        return routes._field_policy(project, model_id, classifier(model_id, Path(project["models_dir"])), state)
    if task == "anomaly":
        return routes._anomaly_data(project, model_id)[2]
    if task in ("detection", "segmentation"):
        from .localization_gate import current
        return current(project, model_id, state)
    return None


def labelled_defects(project, state):
    from . import photo_pages
    normal = {name.casefold() for name in (store.normal_names(state) or [])}
    with photo_pages.connection(project) as db:
        rows = db.execute("select label, count(*) from photos where label is not null group by label").fetchall()
    return sum(n for label, n in rows if str(label).casefold() not in normal) if normal else None


def field_batch(project, model_id, state, gate, percent):
    """Route the line photos people confirmed with this model by the cut-offs in force; None below the minimum."""
    from . import calibration, decision_records
    directory = store.v2_dir(project)
    normal = {gate.get("normalLabel")} - {None}
    if not normal or not (directory / decision_records.FILE).is_file():
        return None
    conflicts = set()
    with decision_records.connection(directory) as db:
        rows, _ = calibration.confirmed_rows(db, model_id, normal, state, conflicts=conflicts)
        reject_held = bool(calibration.reject_hold(db, state, model_id))
    if conflicts or len(rows) < calibration.MIN_CONFIRMED:
        return None
    routed = calibration.route(rows, pass_cutoff=float(gate["effectiveThreshold"]),
                               reject_cutoff=float(gate.get("effectiveDefectThreshold", calibration.DEFAULT_REJECT)),
                               held=bool(gate.get("reviewAllNormal", True)),
                               reject_held=reject_held, percent=percent)
    return {k: routed[k] for k in FieldBatch.model_fields}


def forecast(request, project, model_id):
    from . import calibration
    from .report_tables import model_rows
    state = store.read_state(project)  # the label helpers read the photo table
    percent = max(state.get("fieldAuditPercent", field_evidence.DEFAULT_AUDIT_PERCENT), review_claims.percent(state))
    result, model_state, _, applied, rows, known = model_rows(request, project, model_id)
    held = applied.get("automaticPassSuspended") is not False
    split = result.get("split") or (rows[0].get("split") if rows else None)
    out = dict(modelId=model_id, held=held, auditPercent=percent, fastest=[])
    gate = field_gate(project, model_id, state) or {}
    reasons = (applied.get("fieldReason"), gate.get("reason"))
    # A previous model starts a fresh confirmation period when designated again.
    # The stored scores can describe its workload, but cannot authorize an immediate pass.
    hold_reason = next((reason for reason in (*field_evidence.MODEL_STOPS, "normal_label_changed",
                                             "unverifiable_inputs", "rotated_pass_not_offered", field_evidence.REENTRY_REASON)
                        if reason in reasons), None)
    if not hold_reason and designation.would_reenter(state, model_id) and applied.get("mode") != "sorting":
        hold_reason = field_evidence.REENTRY_REASON
    if hold_reason:
        held = True
        out.update(held=True, holdReason=hold_reason)
        if "normal_label_changed" in reasons:
            # A new normal role invalidates the old cutoff and the cohort counts used to justify it.
            return out
        rows = [dict(row, verdict="REVIEW") if row["verdict"] == "OK" else row for row in rows]
        gate = dict(gate, reviewAllNormal=True)
    if project["task"] == "detection":
        from .localization_gate import incomplete
        if incomplete(result) or any(row.get("truncated") for row in rows):
            return dict(out, held=True)
    if again := evaluation_orientation.required(project, model_id):
        out.update(held=True, evaluationOrientation=again)
        known = False
    if learned := evaluation_orientation.training(project, model_id):
        out.update(held=True, trainingOrientation=learned)
        held = True
    mismatch = applied.get("regionMismatch")
    if mismatch or applied.get("regionHold"):
        out.update(regionMismatch=mismatch, regionEvaluation=applied.get("regionEvaluation"),
                   regionHold=applied.get("regionHold"))
        known = False
    if known and rows and calibration.project_reject_hold(project, state, model_id):
        # automatic rejection is stopped for this model: its rejects go to a person, as in inspection
        rows = [dict(row, verdict="REVIEW") if row["verdict"] == "NG" else row for row in rows]
    if known and rows:
        draw_percent = 0 if held and not (applied.get("fieldConfig") or {}).get("key") else percent
        counts = routed_counts(rows, held, draw_percent, split, reject_draw(applied, model_state, percent))
        if (project["task"] == "anomaly" and held and "defectThreshold" in applied
                and applied["defectThreshold"] is None and counts["review"] == len(rows)):
            # No score can bypass review. This is a policy guarantee, not an estimate from a small sample.
            counts.update(personShareLow=1., personShareHigh=1.)
        out["evaluation"] = counts
        recent = daily_volume(project)
        photos, days = recent if recent else (EXAMPLE_DAILY_PHOTOS, 0)
        out["daily"] = dict(photos=photos, toPerson=round(photos * counts["personShare"]),
                            toPersonLow=round(photos * counts["personShareLow"]) if counts["personShareLow"] is not None else None,
                            toPersonHigh=round(photos * counts["personShareHigh"]) if counts["personShareHigh"] is not None else None,
                            source="recent" if recent else "example", days=days)
    facts = designation.stored_pass_facts(project, state, model_id)
    minimum = designation.minimum_defects(state)
    defects = facts["defects"] if facts else 0
    missed = facts["missed"] if facts else 0
    located = (facts.get("missedLocations") if facts else None) or 0
    class_errors = (facts or {}).get("misclassifiedDefects")
    if not learned:   # Otherwise an evaluation that stands would read as missing, or as short of defects.
        out["stored"] = dict(split=facts.get("split") if facts else None, defects=defects, missed=missed,
                             **({"misclassifiedDefects": class_errors} if class_errors is not None else {}),
                             **({"missedLocations": facts["missedLocations"]} if facts and facts.get("missedLocations") is not None else {}),
                             minimum=minimum, needed=max(0, minimum - defects),
                             met=bool(facts) and not designation.has_misses(facts) and defects >= minimum)
    # Only a gate that counts defect bundles a person confirmed has field evidence to report. A detection or
    # segmentation model opens by its stored evaluation alone, so confirming rejects is not offered as a way there.
    if "additionalZeroMissDefectsNeeded" in gate:
        needed = gate.get("additionalZeroMissDefectsNeeded")
        out["field"] = dict(confirmed=int(gate.get("independentDefects") or 0), missed=int(gate.get("independentMisses") or 0),
                            needed=needed, target=float(gate.get("missRateTarget", store.miss_rate_target(state))),
                            waiting=bool((gate.get("fieldEvidence") or {}).get("waitingForReview")),
                            deletedReview=bool((gate.get("fieldEvidence") or {}).get("deletedReview")),
                            met=bool(gate.get("verified")))
    if (not mismatch and not applied.get("regionHold") and project["task"] == "classification"
            and gate.get("effectiveThreshold") is not None):
        out["fieldBatch"] = field_batch(project, model_id, state, gate, percent)
    labelled = labelled_defects(project, state) if project["task"] in ("classification", "anomaly") else None
    out["labelledDefects"] = labelled
    if applied.get("regionHold") or hold_reason or learned:
        # Current-rule counts alone cannot clear these holds, and neither more defects nor confirmations undo a training.
        return out
    if not out["stored"]["met"] and not again:
        if missed or located or class_errors:
            out["fastest"].append("retrain_without_misses")
        if out["stored"]["needed"]:
            out["fastest"].append("add_defects_and_retrain")
            if labelled and defects:
                # The evaluation keeps the same share of labelled defects when the model is trained again.
                out["defectPhotosToAdd"] = max(0, math.ceil(minimum * labelled / defects) - labelled)
    field = out.get("field")
    if field and not field["deletedReview"] and not field["met"] and held:
        if field["waiting"]:
            out["fastest"].append("finish_pass_candidates")
        out["fastest"].append("confirm_defects")
    return out


@router.get("/models/{model_id}/routing-forecast", response_model=RoutingForecast, openapi_extra=policy("read"))
def routing_forecast(project_id: str, model_id: str, request: Request):
    """With the current setting, how many photos per day go to a person, and what automatic pass still needs."""
    project = routes._project(request)
    routes._model(request, project, model_id)
    return forecast(request, project, model_id)
