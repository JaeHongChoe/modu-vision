"""Normal-reference data partitions and threshold calibration."""

import math
from collections import defaultdict

from . import splits, store
from .splits import part_groups


def partitions(photos, kept=None, *, state=None):
    """Defects are only measured (half validation, half test); good photos are learned, calibrated on and tested."""
    custom = splits.chosen("anomaly", state) if state else None
    return splits.assign("anomaly", photos, kept or {}, state=state, **(custom or {}))


def _sides(photos, state):
    """``({photo: another side}, {(label, side): photos})`` of the photos of a save (``photo_rows.Photos``)."""
    return photos.drawn(state, **(splits.chosen("anomaly", state) or {}))


def divide(state):
    """Write the side of every photo."""
    photos = state["photos"]
    if hasattr(photos, "drawn"):
        moved = _sides(photos, state)[0]
        if moved is None:   # the draw is known, but not whether every photo has it
            moved = splits.drawn("anomaly", state, **(splits.chosen("anomaly", state) or {}))[0]
        photos.load(moved)
        for pid, side in moved.items():
            photos[pid]["split"] = side
        return
    assigned = partitions(photos, splits.record(state), state=state)
    for pid, photo in photos.items():
        photo["split"] = assigned.get(pid)


def valid_score(value):
    return isinstance(value, (float, int)) and math.isfinite(value) and 0 <= value <= 1


def verdict(score, threshold):
    if not valid_score(score):
        return "REVIEW"
    return "NG" if score >= threshold else "OK"


def counts(rows, threshold):
    good = [r for r in rows if r["label"] == "good"]
    defects = [r for r in rows if r["label"] == "defect"]
    return {
        "good": len(good),
        "defects": len(defects),
        "flaggedGood": sum(verdict(r["score"], threshold) != "OK" for r in good),
        "missedDefects": sum(verdict(r["score"], threshold) == "OK" for r in defects),
        "processingFailures": sum(not valid_score(r["score"]) for r in rows),
    }


def calibrate(rows):
    scores = [
        r["score"] for r in rows if r["label"] == "defect" and valid_score(r["score"])
    ]
    good = sorted(
        r["score"] for r in rows if r["label"] == "good" and valid_score(r["score"])
    )
    if scores:
        threshold = min(scores)
    elif good:
        threshold = good[math.floor(0.90 * (len(good) - 1))]
    else:
        threshold = 0.0
    return {
        "threshold": threshold,
        **counts(rows, threshold),
        "scoredDefects": len(scores),
        "warning": None if scores else "검증 사진에 사용할 수 있는 불량 점수가 없습니다.",
        "warningCode": None if scores else "no_valid_defect_scores",
    }


def readiness(photos, kept=None, *, state=None):
    if hasattr(photos, "drawn") and photos is state["photos"]:
        sides = _sides(photos, state)[1]
        train = sum(n for (_, side), n in sides.items() if side == "train")
        return readiness_counts(len(photos), train, sides.get(("good", "val"), 0),
                                sum(n for (label, _), n in sides.items() if label == "defect"))
    assignments = partitions(photos, kept, state=state)
    train = sum(s == "train" for s in assignments.values())
    held_good = sum(
        s == "val" and photos[p]["label"] == "good" for p, s in assignments.items()
    )
    defects = sum(p["label"] == "defect" for p in photos.values())
    return readiness_counts(len(photos),train,held_good,defects)


def readiness_counts(total,train,held_good,defects):
    ready = bool(train and held_good)
    return {
        "total": total,
        "train": train,
        "calibrationGood": held_good,
        "defects": defects,
        "warningCodes": [] if defects else ["no_defect_validation"],
        "ready": ready,
        "code": None if ready else "not_enough_good_groups",
        "reason": None if ready else "학습과 기준 설정에 서로 다른 양품 묶음이 필요합니다.",
        "warnings": [] if defects else ["검증 사진에 실제 불량이 없습니다."],
    }


def release_parts(val, held_parts, pass_cut):
    from .classification_gate import upper95

    calibration_groups = {r.get("partId") or r.get("groupKey") or r["photoId"] for r in val}
    disjoint = [members for group, members in held_parts.items() if group not in calibration_groups]
    scored = [members for members in disjoint if all(valid_score(r["score"]) for r in members)]
    eligible = [members for members in scored if any(r["label"] == "defect" for r in members)]
    normal_groups = [members for members in scored if all(r["label"] == "good" for r in members)]
    n = len(eligible)
    k = sum(any(r["label"] == "defect" and r["score"] < pass_cut for r in members)
            for members in eligible)
    bound = upper95(k, n)
    flagged = sum(any(r["score"] >= pass_cut for r in group) for group in normal_groups)
    return dict(good=len(normal_groups), flaggedGood=flagged, defects=n, missedDefects=k,
                missRateUpper95=bound, processingFailures=len(disjoint)-len(scored))


def assessment(rows, state, model_id, review_share=None, *, require_release=False, field_gate=False):
    val = [r for r in rows if r["split"] == "val"]
    test = [r for r in rows if r["split"] == "test"]
    policy = calibrate(val)
    fixed_cutoff = require_release and any(r["label"] == "defect" for r in rows)
    threshold = None if fixed_cutoff else state.get("review_threshold")
    if threshold is None:
        threshold = policy["threshold"]
    independent = counts(test, threshold)
    # Interval uses independent parts. Calibration counts were used to select the cutoff.
    held_parts = defaultdict(list)
    for row in test:
        held_parts[row.get("partId") or row.get("groupKey") or row["photoId"]].append(
            row
        )
    part_rows = []
    for members in held_parts.values():
        role = "defect" if any(r["label"] == "defect" for r in members) else "good"
        score = (
            None
            if any(not valid_score(r["score"]) for r in members)
            else max(r["score"] for r in members)
        )
        part_rows.append({"label": role, "score": score})
    independent_parts = counts(part_rows, threshold)
    from scipy.stats import beta

    n, k = independent_parts["defects"], independent_parts["missedDefects"]
    upper = None if not n else 1.0 if k == n else float(beta.ppf(0.95, k + 1, n - k))
    independent_parts["missRateUpper95"] = upper
    reason = None
    if independent["missedDefects"]:
        reason = "independent_defect_missed"
    elif not any(r["label"] == "defect" and valid_score(r["score"]) for r in test):
        reason = "no_independent_defect_check"
    elif counts(val, threshold)["missedDefects"]:
        reason = "calibration_defect_missed"
    from . import inspection_region
    override = inspection_region.approval(state, "autoOkOverride")
    if not override or (
        override["modelId"],
        override["reason"],
        override["threshold"],
    ) != (model_id, reason, threshold):
        override = None
    facts = dict(
        threshold=threshold,
        calibration=policy,
        calibrationAtThreshold=counts(val, threshold),
        independent=independent,
        independentParts=independent_parts,
        reason=reason,
        autoOkOverride=override,
    )

    if review_share is None:
        if field_gate:
            eligibility = release_parts(val, held_parts, threshold)
            only_good = all(r["label"] != "defect" for r in rows)
            facts.update(independentParts=eligibility, independentDefects=eligibility["defects"],
                         independentMisses=eligibility["missedDefects"], missRateUpper95=eligibility["missRateUpper95"],
                         onlyGoodCalibration=only_good)
            if reason == "no_independent_defect_check" and any(valid_score(r["score"]) for r in val):
                facts["reason"] = "miss_bound_exceeded"
        return facts
    good = sorted(r["score"] for r in val if r["label"] == "good" and valid_score(r["score"]))
    defect = [r["score"] for r in val if r["label"] == "defect" and valid_score(r["score"])]
    # Lower tail of normality passes. Reserve at least the requested upper
    # tail of held-out good photos for inspection. Boundary ties go to review.
    good_cut = good[min(len(good)-1, math.floor((1-review_share)*len(good)))] if good else 0.
    pass_cut = min(good_cut, threshold) if defect else good_cut
    if not fixed_cutoff and state.get("review_threshold") is not None:
        pass_cut = threshold
    fail_cut = max(threshold, good[-1]) if good and defect else None
    only_good = not any(r["label"] == "defect" for r in rows)
    facts["independent"] = counts(test, pass_cut)
    facts["calibrationAtThreshold"] = counts(val, pass_cut)
    part_counts = counts(part_rows, pass_cut)
    n, k = part_counts["defects"], part_counts["missedDefects"]
    part_counts["missRateUpper95"] = None if not n else 1.0 if k == n else float(beta.ppf(.95, k+1, n-k))
    facts["independentParts"] = part_counts
    reason = None
    if not good or len(set(good)) < 2:
        reason = "no_independent_defect_check" if only_good else "insufficient_good_score_variation"
    elif any(not valid_score(r["score"]) for r in val):
        reason = "calibration_processing_failed"
    elif not only_good and (not defect or not any(r["label"] == "defect" and valid_score(r["score"]) for r in test)):
        reason = "no_independent_defect_check"
    elif facts["independent"]["missedDefects"]:
        reason = "independent_defect_missed"
    elif facts["calibrationAtThreshold"]["missedDefects"]:
        reason = "calibration_defect_missed"
    from . import inspection_region
    override = inspection_region.approval(state, "autoOkOverride")
    if not override or (override["modelId"], override["reason"], override["threshold"]) != (model_id, reason, pass_cut):
        override = None
    facts.update(passThreshold=pass_cut, failThreshold=fail_cut, threshold=pass_cut,
                 targetReviewShare=review_share, policyVersion=2, reason=reason, autoOkOverride=override,
                 defectsVerified=bool(defect), onlyGoodCalibration=only_good)
    if (require_release or field_gate) and not only_good:
        from .classification_gate import needed, ranked_capture

        part_counts.update(release_parts(val, held_parts, pass_cut))
        n, k = part_counts["defects"], part_counts["missedDefects"]
        bound = part_counts["missRateUpper95"]
        target = store.miss_rate_target(state)
        if reason in (None, "independent_defect_missed", "no_independent_defect_check") and good and (defect or field_gate):
            reason = "miss_bound_exceeded" if bound is None or bound > target else None
        # No release clears miss_bound_exceeded; only a new evaluation that meets the bound does.
        override = None
        facts.update(policyVersion=3, reason=reason, autoOkOverride=override,
                     missRateTarget=target, independentDefects=n, independentMisses=k,
                     missRateUpper95=bound, additionalZeroMissDefectsNeeded=needed(k,n,target),
                     validationRanking=ranked_capture([(r["score"],r["label"]=="defect")
                                                       for r in val if valid_score(r["score"])]))
    def observed(group):
        decisions = [(r["label"], decision(r["score"], facts)) for r in group]
        return dict(total=len(group), good=sum(label=="good" for label, _ in decisions),
                    defects=sum(label=="defect" for label, _ in decisions),
                    missed=sum(label=="defect" and action=="OK" for label,action in decisions),
                    rejected=sum(label=="good" and action=="NG" for label,action in decisions),
                    reviewed=sum(action=="REVIEW" for _,action in decisions))
    facts.update(validationOperatingCounts=observed(val), independentOperatingCounts=observed(test))
    ngood = part_counts["good"]
    flagged = part_counts["flaggedGood"]
    facts["independentGoodNonPassRateUpper95"] = (
        None if not ngood else 1.0 if flagged == ngood else float(beta.ppf(.95, flagged+1, ngood-flagged))
    ) if not reason else None
    if (require_release or field_gate) and not only_good:
        facts["validationReviewRanking"] = ranked_capture([(r["score"],r["label"]=="defect") for r in val
                                                          if valid_score(r["score"]) and decision(r["score"], facts) == "REVIEW"])
    if only_good:
        facts["limitation"] = "양품 분포로 기준을 정했습니다. 독립 불량 사진이 없어 불량 미검률은 확인되지 않았습니다."
    return facts


# An anomaly score is raw/(1+raw). A score whose raw value is this many times that of the model's own reject edge is
# not a defect measurement: it is a blank frame, noise or a scene the model never saw (capture fault).
CAPTURE_FAULT_RATIO = 10.0
FLAT_STD = 2.0
CAPTURE_FAULT = "suspected_capture_fault"


def _raw(score):
    return score / (1 - score) if score < 1 else float("inf")


def capture_fault(score, facts, data):
    """Why a photo looks like a capture fault rather than a defect, or None. Never makes a pass."""
    import io

    import numpy as np
    from PIL import Image

    edge = facts.get("failThreshold") if facts.get("failThreshold") is not None else facts.get("threshold")
    if valid_score(score) and valid_score(edge) and 0 < edge < 1 and _raw(score) >= CAPTURE_FAULT_RATIO * _raw(edge):
        return "score_out_of_range"
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.draft("L", (256, 256))
            gray = np.asarray(image.convert("L").resize((128, 128)), dtype=np.float32)
    except Exception:
        return None
    return "flat_image" if float(gray.std()) < FLAT_STD else None


def score_decision(score, pass_cut, fail_cut, *, suspended):
    """Use the inspection rule for both a live score and replaying a saved score."""
    if not valid_score(score):
        return "REVIEW"
    if fail_cut is not None and score >= fail_cut:
        return "NG"
    if score < pass_cut and not suspended:
        return "OK"
    return "REVIEW"


def decision(score, facts):
    suspended = bool(facts["reason"] and not facts["autoOkOverride"])
    if facts.get("policyVersion") in (2, 3):
        return score_decision(score, facts["passThreshold"], facts["failThreshold"], suspended=suspended)
    return score_decision(score, facts["threshold"], facts["threshold"], suspended=suspended)


def review_reason(item):
    """Explain a photo in the review band without mislabelling it a held pass.

    Old inspections sometimes stored the model-wide hold reason on every photo.
    Preserve any specific sampling, processing or authorization reason.
    """
    reason = item.get("reason")
    if (item.get("verdict") != "REVIEW" or "failThreshold" not in item or item.get("processingError")
            or item.get("sampleOf") or item.get("heldModelGood") or reason not in {
                None, "low_confidence", "miss_bound_exceeded", "no_independent_defect_check",
                "independent_defect_missed", "calibration_defect_missed",
                "insufficient_good_score_variation", "calibration_processing_failed",
            }):
        return reason
    score, lower, upper = item.get("score"), item.get("passThreshold"), item["failThreshold"]
    if not valid_score(score) or not valid_score(lower) or score < lower:
        return reason
    if upper is None:
        return "anomaly_no_reject"
    return "anomaly_review_band" if valid_score(upper) and score < upper else reason


def snapshot(project, state, assigned=None):
    import hashlib
    import json
    import os
    import shutil
    import tempfile
    from pathlib import Path
    from backend.api.v2 import store

    from .model_manifests import preserve

    photos = state["photos"]
    rows = []
    sources = []
    part_ids = {pid: min(ids) for ids in part_groups(photos, state) for pid in ids}
    assigned = assigned or partitions(photos, splits.record(state), state=state)
    # What the photos hold orders the input, not their ids: those are new with every upload (R795).
    for pid in store.draw_order(photos, assigned):
        photo, split = photos[pid], assigned[pid]
        photo["split"] = split
        source = preserve(project, photo)
        relative = f"{split}/{photo['label']}/{pid}{Path(photo['file']).suffix}"
        sources.append((source, relative))
        rows.append(
            dict(
                photoId=pid,
                name=photo["name"],
                label=photo["label"],
                split=split,
                file=relative,
                partId=part_ids[pid],
                groupKey=photo.get("groupKey"),
                sha256=photo["sha256"],
                shapes=photo.get("labelmeShapes", []),
            )
        )
    payload = json.dumps(rows, sort_keys=True)
    inputs = store.v2_dir(project) / "family-inputs"
    inputs.mkdir(exist_ok=True)
    root = inputs / (
        "anomaly-v2-" + hashlib.sha256(payload.encode()).hexdigest()
    )
    if not root.is_dir():
        with tempfile.TemporaryDirectory(dir=root.parent) as temp:
            fresh = Path(temp) / "data"
            for source, relative in sources:
                target = fresh / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.link(source, target)
                except OSError:
                    shutil.copy2(source, target)
            (fresh / "photos.json").write_text(payload, encoding="utf-8")
            fresh.rename(root)
    return root
