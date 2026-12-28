"""Display only. A model's own calls on one evaluation, before either operating hold."""
from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel

# With four observations and zero errors the one-sided 95% upper bound still exceeds half.
MIN_COMPARED = 5


class ModelUse(BaseModel):
    code: Literal["not_usable", "misses", "too_few", "usable"]
    name: str
    sentence: str
    action: str
    good: int | None
    goodPassed: int | None
    defects: int | None
    missed: int | None
    review: int | None
    noGoodPass: bool
    rangeOnly: bool
    bound: str | None
    wrongClasses: list[str]


def count(value):
    return value if type(value) is int and value >= 0 else None


def answer(counts, *, sample=False, confusion=None, pretrained=False, blocked=False):
    """Take validation_counts, never heldCounts. An absent denominator is distinct from an empty class."""
    from .calibration import upper95

    good, defects, missed, review, rejected, deferred, total = (
        count(counts.get(key)) for key in ("good", "defects", "missed", "review", "rejected", "reviewGood", "total"))
    passed = None
    if None not in (good, rejected, deferred) and rejected + deferred <= good:
        passed = good - rejected - deferred
    if defects == 0 or (defects is not None and missed is not None and missed > defects):
        missed = None
    no_pass = bool(good and passed == 0)
    all_review = bool(total and review == total)
    wrong = []
    if confusion:
        for i, (label, cells) in enumerate(zip(confusion["labels"], confusion["cells"])):
            if i < len(cells) and cells[i] == 0 and sum(cells) >= MIN_COMPARED:
                wrong.append(label)
    bound = None
    if defects and missed == 0:
        pct = math.ceil(upper95(0, defects) * 1000) / 10
        bound = f"불량 {defects:,}장 중 합격으로 본 사진은 없습니다. 놓치는 비율은 최대 {pct:g}%일 수 있습니다(95% 신뢰)."

    def show(code, name, sentence, action):
        return ModelUse(code=code, name=name, sentence=sentence, action=action, good=good, goodPassed=passed,
                        defects=defects, missed=missed, review=review, noGoodPass=no_pass,
                        rangeOnly=good is None or good < MIN_COMPARED, bound=bound, wrongClasses=wrong).model_dump()

    retrain = "고급 학습에서 다시 학습하십시오."
    if pretrained:
        return show("not_usable", "운영 검사 불가", "승인된 사전 학습 파일을 확인할 수 없습니다.",
                    "승인된 사전 학습 파일로 다시 학습하십시오.")
    reasons = []
    if blocked:
        reasons.append("불량 위치를 충분히 찾지 못했습니다.")
    if all_review:
        reasons.append(f"사진 {total:,}장을 모두 재검으로 보냈습니다.")
    elif no_pass:
        reasons.append(f"양품 {good:,}장 중 합격으로 본 사진이 없습니다.")
    if missed and defects and 2 * missed >= defects:
        reasons.append(f"불량 {defects:,}장 중 {missed:,}장을 놓쳤습니다.")
    if reasons:
        return show("not_usable", "검사 부적합", "이 모델로 검사하지 마십시오. " + " ".join(reasons), retrain)
    if missed:
        return show("misses", "불량 놓침", f"불량 {missed:,}장을 놓쳤습니다.",
                    retrain if wrong else "놓친 불량 사진을 확인하십시오.")
    missing = [f"{label} {n:,}장" for label, n in (("불량", defects), ("양품", good))
               if n is not None and n < MIN_COMPARED]
    if missing:
        action = "샘플은 검사 절차를 익히기 위한 예시입니다." if sample else (
            "·".join(item.split()[0] for item in missing) + " 사진을 추가하십시오.")
        return show("too_few", "사진 부족", f"판단할 수 없습니다. 비교한 {', '.join(missing)}으로는 부족합니다.",
                    retrain if wrong else action)
    if (None in (passed, defects, good, missed, review, deferred, total) or total != good + defects
            or not deferred <= review <= deferred + defects - missed):
        return show("too_few", "평가 미측정", "판단할 수 없습니다. 현재 기준의 평가 수를 확인할 수 없습니다.",
                    "평가 기록을 확인하십시오.")
    return show("usable", "평가 통과", "현재 기준으로 평가에서 놓친 불량이 없습니다.",
                retrain if wrong else "자동 합격 조건을 확인하십시오.")


def from_evaluation(project, result, policy, rows, known, *, sample=False):
    """Adapt the report's current thresholds and original rows. Never infer a pass by reversing a hold."""
    from . import anomaly

    task = project.get("task")
    if (task not in ("classification", "detection", "segmentation", "anomaly") or policy.get("mode") == "sorting"
            or policy.get("regionMismatch") or policy.get("regionHold") or policy.get("everyPhotoAsked")
            or policy.get("fieldReason") in ("normal_label_changed", "label_added_after_training")
            or result.get("inputFormatBlocked") or result.get("family") == "patch"):
        return None
    evidence = result.get("operatingEvidence") or {}
    recall = result.get("validationRecall") or {}
    photo, obj = recall.get("photo") or {}, recall.get("object") or {}
    blocked = (evidence.get("reason") == "insufficient_localization"
               or bool(obj.get("total") and obj.get("hit") == 0)
               or bool(photo.get("total") and (photo.get("rate") if photo.get("rate") is not None else
                                              photo.get("hit", 0) / photo["total"]) < .7))
    validation = result.get("validationPolicy") or {}
    pretrained = (any(reason in ("trained_from_nothing", "scratch_initialization")
                      for reason in (policy.get("fieldReason"), validation.get("reason"), evidence.get("reason")))
                  or result.get("pretrainedRequired") or policy.get("trainingNotice")
                  or (result.get("pretrainedWeights") or {}).get("used") is False)
    if result.get("unreadResults") or result.get("countsComplete") is False:
        return answer({}, pretrained=pretrained)
    facts = result.get("evaluationFacts") or {}
    counts = {}
    if task == "classification":
        split = result.get("split")
        counts = (validation.get({"test": "testCounts", "val": "counts"}.get(split)) or {})
        if not counts or (result.get("total") is not None and counts.get("total") != result["total"]):
            # An old confusion table is not a replay at today's criteria.
            counts = dict(defects=facts.get("defects"), missed=facts.get("missed"))
        elif (count(facts.get("missed")) or 0) > (count(counts.get("missed")) or 0):
            counts = dict(defects=facts.get("defects"), missed=facts["missed"])
    else:
        # Reports can list the test run while the displayed segmentation evaluation uses validation.
        photos = result.get("photos") or []
        if photos and task in ("segmentation", "anomaly") and policy.get("reviewThreshold") is not None:
            split = "test" if task == "anomaly" and any(p.get("split") == "test" for p in photos) else "val"
            if not rows or rows[0].get("split") != split:
                from .report_tables import rows_for_model
                rows, known = rows_for_model(project, None, dict(result, split=split), {}, {}, policy)
        threshold = policy.get("reviewThreshold")

        def own(row):
            if task == "anomaly" and threshold is not None and "defectThreshold" in policy:
                if row.get("score") is None:
                    return None
                return anomaly.score_decision(row.get("score"), threshold, policy["defectThreshold"], suspended=False)
            return row.get("verdictAtThreshold")

        calls = [(row.get("defective"), own(row)) for row in rows] if known else []
        if calls and all(type(d) is bool and v in ("OK", "NG", "REVIEW") for d, v in calls):
            counts = dict(total=len(calls), good=sum(not d for d, _ in calls), defects=sum(d for d, _ in calls),
                          missed=calls.count((True, "OK")), rejected=calls.count((False, "NG")),
                          reviewGood=calls.count((False, "REVIEW")), review=sum(v == "REVIEW" for _, v in calls))
        elif facts.get("missed"):
            counts = dict(defects=facts.get("defects"), missed=facts["missed"])
    return answer(counts, sample=sample, confusion=result.get("confusion") if task == "classification" else None,
                  pretrained=pretrained, blocked=blocked)


def other_files(project, model_id, entry=None):
    """An evaluation of different files says nothing about this model, even when a list has cached its answer."""
    from . import model_binding, model_manifests, store
    if not model_binding.other_files(project, model_id, entry):
        return None
    redo = model_manifests.can_reevaluate(project, entry if entry is not None else store.job_entry(project, model_id))
    return dict(answer({}), sentence="저장된 평가는 현재 모델과 다른 파일로 진행했습니다.",
                action="다시 평가하십시오." if redo else "다시 학습하십시오.")


def display(project, state, model_id, result, policy, rows, known):
    from . import model_binding
    from .sample_project import sample_owner

    if use := other_files(project, model_id):
        return use
    if model_binding.stopped(project, model_id, state):
        return None
    return from_evaluation(project, result, policy, rows, known,
                           sample=bool(project.get("project_dir") and sample_owner(project)))


def listed(project, state, folder, entry, assessment, recorded, mode, evaluations):
    """Never start a job, score a new test set or open a sealed cohort to populate a list."""
    from . import inspection_region, store
    from .errors import ApiV2Error

    if entry.damaged or entry.get("inputFormatBlocked") or entry.get("validationOnly") or mode == "sorting":
        return None
    model = folder.name
    if use := other_files(project, model, entry):
        return use
    try:
        if project["task"] == "classification":
            if (state.get("normalLabelRequired") or store.normal_names(state) != store.normal_names(recorded)
                    or inspection_region.digest_of(state.get(inspection_region.KEY)) !=
                    inspection_region.digest_of(recorded.get(inspection_region.APPLIED))):
                return None
            saved = entry.get("frozenResults") or entry.get("evaluation") or {}
            if not saved:
                return None
            # The list already retained unresolved misses in these facts. Never read raw scores over them.
            result = dict(saved, validationPolicy=assessment.policy if assessment else None,
                          evaluationFacts=evaluations.get(saved.get("split")))
            from . import listed_use
            return listed_use.read(project, folder, entry, False,
                                   lambda: display(project, state, model, result, {}, [], False))
    except (ApiV2Error, OSError, KeyError, TypeError, ValueError):
        return None
    return None


class EvaluationSample(BaseModel):
    split: Literal["val", "test"]
    good: int
    defects: int
    minimum: int
    passMinimum: int


def evaluation_sample(project, state):
    """Preview the regular training split on copies. A box or mask is evidence for one photo."""
    from . import anomaly, designation, detection, missed_evidence, routes, store, verdict
    from .errors import ApiV2Error

    task = project["task"]
    if task not in ("classification", "anomaly", "detection", "segmentation"):
        return None
    # Training retains unresolved misses and the labels from before a pending correction.
    try:
        state = missed_evidence.trainable(project, missed_evidence.overlay(project, state))
    except ApiV2Error:
        return None
    photos = state["photos"]
    if not photos or any(p.get("inputIssue") for p in photos.values()):
        return None
    # Classification keeps the split from each label save. Only a fresh draw needs mutable rows.
    draw = task != "classification" or state.get("customSplit") or any(
        p.get("label") and p.get("split") not in ("train", "val", "test") for p in photos.values())
    preview = state
    if draw:
        photos = {pid: dict(p) for pid, p in photos.items()}
        preview = dict(state, photos=photos)
        try:
            assigned = routes._prepare_split(project, preview, None)
        except ApiV2Error:
            return None  # A custom split with too few independent groups has no denominator yet.
    if task in ("detection", "segmentation"):
        checked = sorted((pid, p) for pid, p in photos.items() if p.get("reviewed"))
        masks = task == "segmentation"
        detection.assign_splits(checked, assigned, masks=masks)
        split = "val"
        rows = [bool(p["defectPixels" if masks else "boxes"]) for _, p in checked if p["split"] == split]
    else:
        if task == "classification":
            good = verdict.project_normal_classes(store.all_labels(preview), preview)
            if not good or state.get("normalLabelRequired"):
                return None
            if draw:
                store.assign_splits(preview)
        else:
            good = {"good"}
            for pid, split in (assigned or anomaly.partitions(photos)).items():
                photos[pid]["split"] = split
        labeled = [p for p in photos.values() if p.get("label")]
        split = "test" if any(p.get("split") == "test" for p in labeled) else "val"
        rows = [p["label"] not in good for p in labeled if p.get("split") == split]
    defects = sum(rows)
    return dict(split=split, defects=defects, good=len(rows) - defects, minimum=MIN_COMPARED,
                passMinimum=designation.minimum_defects(state))
