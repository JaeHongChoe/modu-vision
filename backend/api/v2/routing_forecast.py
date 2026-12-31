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

from backend import release_gate
from backend.assistant.catalogue import policy
from . import designation, evaluation_orientation, field_evidence, inspection_region, missed_evidence, pass_progress, release_answers, response_models as output, review_claims, review_counts, routes, store
from .review_counts import routed_counts
from .model_use import ModelUse
from .classification_gate import cutoff_remedy
from .verdict import NO_CUTOFF_FAMILY, routed
from .designation import Certification

router = APIRouter(prefix="/projects/{project_id}")

EXAMPLE_DAILY_PHOTOS = 1000
RECENT_DAYS = 14


class RoutedCounts(BaseModel):
    split: str | None = None
    photos: int
    passed: int
    rejected: int
    review: int
    """Every evaluation photo that goes to a person before the random sample, a held pass among them. It is no 재검."""
    modelReview: int | None = None
    heldPasses: int | None = None
    """Its two parts, where the record tells them: the model was not sure, or its pass is held."""
    reviewDefects: int
    reviewGood: int
    reviewUnknown: int = 0
    """Re-checked evaluation photos whose true answer is not on record: neither good nor defective."""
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
    missed: int | None = None
    """None: no defective photo was compared, so whether one is missed was not measured. Never shown as zero."""
    misclassifiedDefects: int | None = None
    missedLocations: int | None = None
    """Detection and segmentation: defective photos whose marked location was not found (separate from missed)."""
    units: int | None = None
    """The independent defects, each part once, where that is another number than ``defects`` (``evidence_units``)."""
    leftOut: int | None = None
    """Defective test photos that belong to a photo the model learned from or was selected with."""
    minimum: int | None = None
    needed: int | None = None
    """How many the pass condition asks for, and how many of them are missing. None with ``notShown``."""
    met: bool
    certification: Certification | None = None


class FieldEvidence(BaseModel):
    confirmed: int
    missed: int
    needed: int | None = None
    target: float
    waiting: bool
    deletedReview: bool = False
    met: bool


class RoutingForecast(BaseModel):
    modelUse: ModelUse | None = None
    modelId: str
    held: bool
    holdReason: Literal["evidence_check_running", "confirmed_pass_miss", "unmeasured_pass_miss", "overdue_audit", "unverifiable_inputs",
                        "normal_label_required", "normal_label_changed", "redesignation_confirmation_required", "trained_from_nothing",
                        "model_without_pass_cutoff", "more_than_two_labels", "rotated_pass_not_offered", "label_added_after_training"] | None = None
    """A stop or prerequisite that a successful stored comparison cannot clear."""
    remedy: Literal["fast_classifier"] | None = None
    """What would open the pass of a model that never derives a cutoff; null where no other training would."""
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
    progress: pass_progress.PassProgress | None = None
    """Each condition of automatic pass with what is left, and two labelled estimates (pass_progress.py)."""
    notShown: release_answers.NotShown | None = None
    """Set while this release opens no automatic pass: what it still needs, the ways there and what would follow are in no
    field of this answer."""
    settingsRevision: str | None = None
    """The settings this answer was computed from: the same value as the ETag of the project."""
    evaluationId: str | None = None
    """The newest evaluation in the model's history when this was computed; null when it was never evaluated again. A page
    that knows of other settings or of another evaluation asks again instead of showing this answer as the present one."""


def reject_draw(applied, model_state, percent, model_id=None):
    """Use the same key as the inspection, or the expected share where a photo is unknown."""
    from . import reject_samples
    key = (applied.get("fieldConfig") or {}).get("key")
    photos = (model_state or {}).get("photos") or {}

    def sampled(row):
        digest = (photos.get(row.get("photoId")) or {}).get("sha256")
        if not digest:
            return None
        if key:
            return field_evidence.reject_sampled(key, digest, percent)
        return reject_samples.sampled(model_id, digest, percent) if model_id else None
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
    with trends.prepared(directory) as (db, progress):
        # Never substitute the example volume or a partial average during a historical backfill.
        if progress:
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
    from . import photo_pages, verdict
    if not store.normal_names(state):
        return None
    with photo_pages.connection(project) as db:
        rows = db.execute("select label, count(*) from photos where label is not null group by label").fetchall()
    normal = verdict.project_normal_classes([name for name, _ in rows], state)
    evidence = missed_evidence.load(project, state)
    return sum(n for label, n in rows if label not in normal) + sum(
        not missed_evidence.good_example(photo, True, evidence.of(pid, photo))
        for pid, photo in state["photos"].items() if photo.get("label") in normal)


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


def forecast(request, project, model_id, seen=None):
    """``seen`` collects what this answer was computed from, for the progress shown beside it (pass_progress.py)."""
    from . import calibration
    from .report_cover import photo_work
    from .report_tables import model_rows
    state = store.read_state(project)  # the label helpers read the photo table
    percent = max(state.get("fieldAuditPercent", field_evidence.DEFAULT_AUDIT_PERCENT), review_claims.percent(state))
    result, model_state, entry, applied, rows, known = model_rows(request, project, model_id)
    held = applied.get("automaticPassSuspended") is not False
    split = result.get("split") or (rows[0].get("split") if rows else None)
    out = dict(modelId=model_id, held=held, auditPercent=percent, fastest=[])
    gate = missed_evidence.or_unknown(project, model_id, lambda: field_gate(project, model_id, state)) or {}
    facts = designation.stored_pass_facts(project, state, model_id)
    if seen is not None:
        seen.update(state=state, applied=applied, gate=gate, percent=percent, split=split, facts=facts, rejectHeld=False,
                    known=False, rows=[])
    reasons = (applied.get("fieldReason"), gate.get("reason"))
    # A previous model starts a fresh confirmation period when designated again.
    # The stored scores can describe its workload, but cannot authorize an immediate pass.
    hold_reason = next((reason for reason in (*field_evidence.MODEL_STOPS, field_evidence.CHECK_RUNNING, "normal_label_changed",
                                             "rotated_pass_not_offered", "label_added_after_training", "unverifiable_inputs", *sorted(NO_CUTOFF_FAMILY),
                                             field_evidence.REENTRY_REASON)
                        if reason in reasons), None)
    if not hold_reason and designation.would_reenter(state, model_id) and applied.get("mode") != "sorting":
        hold_reason = field_evidence.REENTRY_REASON
    if hold_reason == "normal_label_changed" and state.get("normalLabelRequired"):
        hold_reason = "normal_label_required"
    if result.get("modelUse") and hold_reason not in ("normal_label_required", "normal_label_changed", "label_added_after_training"):
        out["modelUse"] = result["modelUse"]
    if hold_reason:
        held = True
        out.update(held=True, holdReason=hold_reason, remedy=cutoff_remedy(hold_reason, state))
        if "normal_label_changed" in reasons or gate.get("normalLabelChanged"):
            # A new normal role invalidates the old cutoff and the cohort counts used to justify it.
            return out
        rows = [dict(row, verdict="REVIEW") if row["verdict"] == "OK" else row for row in rows]
        gate = dict(gate, reviewAllNormal=True)
    passes_held = held   # by the rule in force, before what follows says that a new training is needed
    latest = result.get("currentEvaluation")
    again = result.get("evaluationRequired")
    if latest:
        # Only the measured workload at this criterion. The model still needs training for automatic pass.
        item = next((item for item in entry.get("evaluations", ()) if item["id"] == latest["id"]), {})
        rows = inspection_region.answered_calls(project, item)
        known = bool(rows and len(rows) == latest["evaluated"]
                     and all(row.get("verdict") in ("OK", "NG", "REVIEW") for row in rows))
        split, held = "test", True
        out["held"] = True
        if seen is not None:
            seen["split"] = split
    elif project["task"] == "detection":
        from .localization_gate import incomplete
        if incomplete(result) or any(row.get("truncated") for row in rows):
            return dict(out, held=True)
    if not latest:
        again = again or evaluation_orientation.required(project, model_id, state=state)
        # Corrections alone cannot change a routing decision. Do not reuse the old truth breakdown.
        if (again and again.get("change") == "labels"
                and (result.get("evaluationFiles") or {}).get("status") in (None, "noted")
                and not evaluation_orientation.direction_required(project, model_id, entry)):
            rows = [dict(row, defective=None) for row in rows]
            held = out["held"] = True
        elif again:
            out.update(held=True, evaluationOrientation=again)
            known = False
    if learned := evaluation_orientation.training(project, model_id):
        out.update(held=True, trainingOrientation=learned)
        held = passes_held = True
    if latest and passes_held:
        # These rows keep the verdict of the day they were scored. A pass goes to a person now, as in every inspection.
        rows = [dict(row, verdict=routed(row["verdict"], True)) for row in rows] if known else rows
    mismatch = applied.get("regionMismatch")
    if mismatch or applied.get("regionHold"):
        out.update(regionMismatch=mismatch, regionEvaluation=applied.get("regionEvaluation"),
                   regionHold=applied.get("regionHold"))
        if not latest:
            known = False
    reject_held = bool(calibration.project_reject_hold(project, state, model_id))
    if seen is not None:
        seen.update(rows=rows, known=known, rejectHeld=reject_held)
    if reject_held and rows:
        # automatic rejection is stopped for this model: its rejects go to a person, as in inspection
        rows = [dict(row, verdict="REVIEW") if row["verdict"] == "NG" else row for row in rows]
    if known and rows:
        counts = routed_counts(rows, held, percent, split, reject_draw(applied, model_state, percent, model_id))
        if latest:
            work = review_counts.evaluation_work(item.get("metrics") or {}, passes_held)
        else:
            work = photo_work(project["task"], rows, dict(applied, automaticPassSuspended=held, automaticRejectHeld=reject_held))
        if None not in (work["own"], work["held"]) and work["own"] + work["held"] == counts["review"]:
            counts.update(modelReview=work["own"], heldPasses=work["held"])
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
    minimum = designation.minimum_defects(state)
    certified = designation.certification(facts, minimum, reevaluated=not facts and designation.reevaluated(project, model_id))
    defects = facts["defects"] if facts else 0
    independent = (facts.get("units", defects) if facts and facts.get("split") == "test" else 0)
    missed = facts["missed"] if defects else None
    located = (facts.get("missedLocations") if facts else None) or 0
    class_errors = (facts or {}).get("misclassifiedDefects")
    if not learned:   # Otherwise an evaluation that stands would read as missing, or as short of defects.
        out["stored"] = dict(split=facts.get("split") if facts else None, defects=defects, missed=missed,
                             **({"misclassifiedDefects": class_errors} if class_errors is not None else {}),
                             **({"missedLocations": facts["missedLocations"]} if facts and facts.get("missedLocations") is not None else {}),
                             **{key: facts[key] for key in ("units", "leftOut") if facts and facts.get(key) is not None},
                             minimum=minimum, needed=max(0, minimum - independent),
                             met=certified["met"], certification=certified)
    # Only a gate that counts defect bundles a person confirmed has field evidence to report. A detection or
    # segmentation model opens by its stored evaluation alone, so confirming rejects is not offered as a way there.
    # A model without a pass line has neither: its defects are those of the validation photos, and no miss was measured.
    if "additionalZeroMissDefectsNeeded" in gate and gate.get("independentMisses", 0) is not None:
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
            if labelled and independent:
                # The evaluation keeps the same share of labelled defects when the model is trained again.
                out["defectPhotosToAdd"] = max(0, math.ceil(minimum * labelled / independent) - labelled)
    field = out.get("field")
    if field and not field["deletedReview"] and not field["met"] and held:
        if field["waiting"]:
            out["fastest"].append("finish_pass_candidates")
        out["fastest"].append("confirm_defects")
    return out


def told(out):
    """The forecast as it leaves the server. While this release opens no automatic pass it keeps the photos that a person has
    to confirm and what was measured; what is missing, the ways to it and what they would open are left out."""
    if not release_answers.closed():
        return out
    out = dict(out, remedy=None, defectPhotosToAdd=None, fastest=[], notShown=release_gate.AUTOMATIC_PASS_CODE)
    if out.get("stored"):
        out["stored"] = release_answers.public(dict(out["stored"], minimum=None, needed=None))
    if out.get("field"):
        out["field"] = dict(out["field"], needed=None)
    return out


@router.get("/models/{model_id}/routing-forecast", response_model=RoutingForecast,
            responses=output.json_response(output.EvaluationPending, 202), openapi_extra=policy("read"))
def routing_forecast(project_id: str, model_id: str, request: Request):
    """With the current setting, how many photos per day go to a person, and what automatic pass still needs. A release that
    opens no automatic pass says only the first (``notShown``)."""
    project = routes._project(request)
    routes._model(request, project, model_id)
    return review_counts.model_outlook(request, project, model_id)
