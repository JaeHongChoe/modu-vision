"""Display only. A model's own calls on one evaluation, before either operating hold."""
from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel
from . import release_answers

# With four observations and zero errors the one-sided 95% upper bound still exceeds half.
MIN_COMPARED = 5


class UseCells(BaseModel):
    """Every compared photo once: what the model said about the defects and about the good photos."""
    defectPassed: int
    defectReview: int
    defectRejected: int
    goodPassed: int
    goodReview: int
    goodRejected: int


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
    # This model has no pass line: a person confirms every photo it calls good, and ``missed`` counts every defect it
    # called good. Absent in stored answers, which reads as False.
    noPassLine: bool = False
    # None as soon as one part is unknown or the parts do not add up to the photos of the evaluation.
    cells: UseCells | None = None
    # Percent, rounded up: the one-sided 95% bound behind ``bound``. Also known with missed photos.
    missUpper95: float | None = None
    # What ``missUpper95`` was counted on: the defect photos, or the independent parts when those are fewer.
    # Known exactly when the bound is, so the page never shows the percentage alone.
    missUnits: int | None = None
    # The photos that ``cells`` holds: which part of the evaluation this answer was taken from, and how many.
    # A clean test may give way to the validation, so a caller cannot tell it from the evaluation it asked about.
    split: Literal["test", "val"] | None = None
    total: int | None = None
    # The classes with too few compared photos, and the label ``action`` names when it names one.
    short: list[Literal["defect", "good"]] = []
    shortLabel: str | None = None
    # Where a person does what ``action`` says. Chosen with the sentence, never read out of it.
    step: Literal["photos", "settings", "advanced", "install", "misses", "inspect", "records", "evaluate"] | None = None


def count(value):
    return value if type(value) is int and value >= 0 else None


def miss_upper(defects, missed, units=None):
    """``(percent rounded up, what was counted)`` of the share of defects this model may let through.
    A missed photo is not assigned to a part, so with misses other parts than photos give no figure
    (``report_cover.stored_bar``)."""
    from .calibration import upper95

    if not defects or missed is None or (missed and units not in (None, defects)):
        return None, None
    counted = defects if units is None else min(units, defects)
    if not counted:
        return None, counted
    return math.ceil(upper95(missed, counted) * 1000) / 10, counted


def cells(good, passed, rejected, deferred, defects, missed, review, total):
    """The table of ``ModelUse.cells``, or None when a part is unknown or the parts do not add up."""
    lost = 0 if defects == 0 else missed
    if None in (good, passed, rejected, deferred, defects, lost, review, total):
        return None
    held = review - deferred
    if held < 0 or lost + held > defects or good + defects != total:
        return None
    return UseCells(defectPassed=lost, defectReview=held, defectRejected=defects - lost - held,
                    goodPassed=passed, goodReview=deferred, goodRejected=rejected)


def answer(counts, *, sample=False, confusion=None, pretrained=False, blocked=False, units=None, no_line=False,
           helps=None, split=None):
    """Take validation_counts, never heldCounts. An absent denominator is distinct from an empty class.
    ``units``: the independent parts behind the defects, when that is another number (``evidence_units``).
    ``split``: the part of the evaluation behind ``counts``.
    ``no_line``: the model has no pass line and ``counts`` are ``verdict.called_good_counts``.
    ``helps``: the step that changes something for a classification model (``pass_line.helps``), before every other."""
    from .pass_line import CONFIRMED, Help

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
        for i, (label, row) in enumerate(zip(confusion["labels"], confusion["cells"])):
            if i < len(row) and row[i] == 0 and sum(row) >= MIN_COMPARED:
                wrong.append(label)
    bound = None
    upper, counted = miss_upper(defects, missed, units)
    if defects and missed == 0:
        bound = f"불량 {defects:,}장 중 {'양품' if no_line else '합격'}으로 본 사진은 없습니다."
        if upper is not None:
            basis = "" if counted == defects else f"독립 불량 {counted:,}건으로 계산하면 "
            bound += f" {basis}놓치는 비율은 최대 {upper:g}%일 수 있습니다(95% 신뢰)."

    short = [key for key, n in (("defect", defects), ("good", good)) if n is not None and n < MIN_COMPARED]

    def show(code, name, sentence, advice):
        return ModelUse(code=code, name=name, sentence=sentence, action=advice.action, good=good, goodPassed=passed,
                        defects=defects, missed=missed, review=review, noGoodPass=no_pass,
                        rangeOnly=good is None or good < MIN_COMPARED, bound=bound, wrongClasses=wrong,
                        noPassLine=no_line, cells=cells(good, passed, rejected, deferred, defects, missed, review, total),
                        missUpper95=upper, missUnits=None if upper is None else counted,
                        split=split if split in ("test", "val") else None, total=total,
                        short=short, shortLabel=advice.label, step=advice.step).model_dump()

    retrain = helps or Help("고급 학습에서 다시 학습하십시오.", "advanced")
    confirmed = f" {CONFIRMED}" if no_line else ""
    lost = "양품으로 보았습니다" if no_line else "놓쳤습니다"
    if pretrained:
        return show("not_usable", "운영 검사 불가", "승인된 사전 학습 파일을 확인할 수 없습니다.",
                    Help("승인된 사전 학습 파일로 다시 학습하십시오.", "advanced"))
    reasons = []
    if blocked:
        reasons.append("불량 위치를 충분히 찾지 못했습니다.")
    if all_review:
        reasons.append(f"사진 {total:,}장을 모두 재검으로 보냈습니다.")
    elif no_pass:
        reasons.append(f"양품 {good:,}장 중 {'양품으로 알아본' if no_line else '합격으로 본'} 사진이 없습니다.")
    if missed and defects and 2 * missed >= defects:
        reasons.append(f"불량 {defects:,}장 중 {missed:,}장을 {lost}.")
    if reasons:
        return show("not_usable", "검사 부적합", "이 모델로 검사하지 마십시오. " + " ".join(reasons), retrain)
    if missed:
        return show("misses", "불량 놓침", f"불량 {missed:,}장을 {lost}.{confirmed}",
                    helps or (retrain if wrong else Help("놓친 불량 사진을 확인하십시오.", "misses")))
    missing = [f"불량 {defects:,}장" if key == "defect" else f"양품 {good:,}장" for key in short]
    if missing:
        action = Help("샘플은 검사 절차를 익히기 위한 예시입니다.", "inspect") if sample else Help(
            "·".join(item.split()[0] for item in missing) + " 사진을 추가하십시오.", "photos")
        return show("too_few", "사진 부족", f"판단할 수 없습니다. 비교한 {', '.join(missing)}으로는 부족합니다.{confirmed}",
                    retrain if wrong else action)
    if (None in (passed, defects, good, missed, review, deferred, total) or total != good + defects
            or not deferred <= review <= deferred + defects - missed):
        return show("too_few", "평가 미측정", "판단할 수 없습니다. 현재 기준의 평가 수를 확인할 수 없습니다." + confirmed,
                    Help("평가 기록을 확인하십시오.", "records"))
    if no_line:
        return show("usable", "평가 통과", f"평가에서 불량을 양품으로 본 사진이 없습니다.{confirmed}",
                    helps or (retrain if wrong else Help("검사에서 재검 사진을 확인하십시오.", "inspect")))
    return show("usable", "평가 통과", "현재 기준으로 평가에서 놓친 불량이 없습니다.",
                retrain if wrong else Help(release_answers.said("자동 합격 조건을 확인하십시오.", "검사에서 합격 후보를 확인하십시오."), "inspect"))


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
    no_line = bool(validation.get("noPassLine"))
    # Only detection and segmentation need the file to be the operating model (``designation.needs_pretrained_file``).
    # A classifier without one may be it: it has no pass line and its figures say what it is worth, whichever record
    # tells that no file was used.
    pretrained = task != "classification" and bool(
        any(reason in ("trained_from_nothing", "scratch_initialization")
            for reason in (policy.get("fieldReason"), validation.get("reason"), evidence.get("reason")))
        or result.get("pretrainedRequired") or policy.get("trainingNotice")
        or (result.get("pretrainedWeights") or {}).get("used") is False)
    if result.get("unreadResults") or result.get("countsComplete") is False:
        return answer({}, pretrained=pretrained, no_line=no_line)
    facts = result.get("evaluationFacts") or {}
    counts = {}
    selection = None
    split = result.get("split")
    if task == "classification":
        counts = (validation.get({"test": "testCounts", "val": "counts"}.get(split)) or {})
        if not counts or (result.get("total") is not None and counts.get("total") != result["total"]):
            # An old confusion table is not a replay at today's criteria.
            counts = dict(defects=facts.get("defects"), missed=facts.get("missed"))
        elif (count(facts.get("missed")) or 0) > (count(counts.get("missed")) or 0):
            counts = dict(defects=facts.get("defects"), missed=facts["missed"])
    else:
        # Read the same frozen cohort as the evaluation, including segmentation test photos.
        photos = result.get("photos") or []
        if photos and task in ("segmentation", "anomaly") and policy.get("reviewThreshold") is not None:
            split = "test" if any(p.get("split") == "test" for p in photos) else "val"
            from .report_tables import rows_for_model
            if not rows or rows[0].get("split") != split:
                rows, known = rows_for_model(project, None, dict(result, split=split), {}, {}, policy)
            if split == "test":
                selection, measured = rows_for_model(project, None, dict(result, split="val"), {}, {}, policy)
                if not measured:
                    selection = None
        threshold = policy.get("reviewThreshold")

        def own(row):
            if task == "anomaly" and threshold is not None and "defectThreshold" in policy:
                if row.get("score") is None:
                    return None
                return anomaly.score_decision(row.get("score"), threshold, policy["defectThreshold"], suspended=False)
            return row.get("verdictAtThreshold")

        def measured_counts(part):
            calls = [(row.get("defective"), own(row)) for row in part]
            if not calls or not all(type(d) is bool and v in ("OK", "NG", "REVIEW") for d, v in calls):
                return {}
            return dict(total=len(calls), good=sum(not d for d, _ in calls), defects=sum(d for d, _ in calls),
                        missed=calls.count((True, "OK")), rejected=calls.count((False, "NG")),
                        reviewGood=calls.count((False, "REVIEW")), review=sum(v == "REVIEW" for _, v in calls))

        counts = measured_counts(rows) if known else {}
        split = (rows[0].get("split") if counts else None) or facts.get("split") or split
        if not counts and facts.get("missed"):
            counts = dict(defects=facts.get("defects"), missed=facts["missed"])
        if selection:
            selection = measured_counts(selection)
    use = answer(counts, sample=sample, confusion=result.get("confusion") if task == "classification" else None,
                 pretrained=pretrained, blocked=blocked, no_line=no_line,
                 helps=_helps(project, validation) if task == "classification" else None,
                 split=split,
                 units=facts.get("units") if count(counts.get("defects")) == facts.get("defects") else None)
    # A clean test cannot erase validation misses. Name the cohort and never pool its counts with the test.
    if selection and selection.get("missed") and use["code"] != "not_usable":
        other = answer(selection, sample=sample, split="val")
        if other["code"] == "not_usable" or not use["missed"]:
            return dict(other, sentence="검증 사진에서 확인한 결과입니다. " + other["sentence"])
    return use


def _helps(project, validation):
    from . import pass_line, store
    # A caller may ask about figures alone, without a project behind them.
    labels = store.metadata(project)[1].get("labels") if project.get("project_dir") else None
    return pass_line.helps(labels, validation)


def other_files(project, model_id, entry=None):
    """An evaluation of different files says nothing about this model, even when a list has cached its answer."""
    from . import model_binding, model_manifests, store
    if not model_binding.other_files(project, model_id, entry):
        return None
    redo = model_manifests.can_reevaluate(project, entry if entry is not None else store.job_entry(project, model_id))
    return dict(answer({}), sentence="저장된 평가는 현재 모델과 다른 파일로 진행했습니다.",
                action="다시 평가하십시오." if redo else "다시 학습하십시오.", step="evaluate" if redo else "advanced")


def retested(project, state, model_id, latest):
    """Use the same decision and denominators as the original model card."""
    from .review_counts import own_review
    scores = latest["metrics"]
    flagged, rejected = count(scores.get("flaggedGood")), count(scores.get("falseRejects"))
    if scores.get("goods") is None and scores.get("defects") is None:
        return None  # a sorting task
    review_good = flagged - rejected if None not in (flagged, rejected) and flagged >= rejected else None
    validation = {}
    if project["task"] == "classification":
        from . import store
        from pathlib import Path
        from backend.engine.getitune_runtime import classifier
        from .routes import _validation_policy
        if "photos" not in state:   # the report reads the settings alone
            state = store.without_photos(state, store.metadata(project)[1])
        validation = _validation_policy(classifier(model_id, Path(project["models_dir"])), state) or {}
    no_line = bool(validation.get("noPassLine"))
    if no_line and scores.get("modelReview") is None:
        # An evaluation from before counted every good photo as sent to a person: which of them the model recognised
        # is not in the record. What it called good among the defects is.
        flagged = rejected = review_good = None
    return answer(dict(total=scores.get("total"), good=scores.get("goods"), defects=scores.get("defects"),
                       missed=scores.get("missed"), rejected=rejected, reviewGood=review_good,
                       # What the model itself was not sure of, without the passes that this release holds.
                       # An evaluation that does not tell them has no such number: its total is no 재검.
                       review=own_review(scores)),
                  no_line=no_line, split="test",
                  helps=_helps(project, validation) if project["task"] == "classification" else None)


def display(project, state, model_id, result, policy, rows, known):
    from . import model_binding, store
    from .sample_project import sample_owner

    # A complete test of the new files has already answered the request to evaluate again.
    # The training figures cannot tell whether the model should be used now.
    if latest := result.get("currentEvaluation"):
        return retested(project, state, model_id, latest)
    if use := other_files(project, model_id):
        return use
    from . import evaluation_orientation, model_manifests
    if result.get("evaluationRequired") or ("evaluationInputs" in state and
            model_manifests.inputs_changed(state, store.job_entry(project, model_id))):
        return None
    if model_binding.stopped(project, model_id, state) or not evaluation_orientation.stands(project, model_id):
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
    from . import model_manifests
    if model_manifests.inputs_changed(state, entry):
        return None
    if use := other_files(project, model, entry):
        return use
    try:
        if project["task"] == "classification":
            from . import evaluation_orientation
            if (not evaluation_orientation.stands(project, model, entry) or state.get("normalLabelRequired") or store.normal_names(state) != store.normal_names(recorded)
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
    passMinimum: int | None = None
    """Test defects that the pass condition asks for. None while this release opens no automatic pass."""


def evaluation_sample(project, state):
    return evaluation_plan(project, state)["evaluationSample"]


def evaluation_plan(project, state):
    """Training and the photo page count the same eligible photos, including unsettled misses."""
    from . import designation, missed_evidence, splits
    from .errors import ApiV2Error

    task = project["task"]
    empty = dict(evaluationSample=None, heldOutOutlook=None)
    if task not in ("classification", "anomaly", "detection", "segmentation"):
        return empty
    try:
        state = missed_evidence.trainable(project, missed_evidence.overlay(project, state))
    except ApiV2Error:
        return empty
    if any(p.get("inputIssue") for p in state["photos"].values()):
        return empty
    sample = {}
    outlook = splits.held_out_outlook(task, state, sample=sample)
    return dict(evaluationSample=dict(sample, minimum=MIN_COMPARED, passMinimum=None if release_answers.closed() else designation.minimum_defects(state)) if sample else None, heldOutOutlook=outlook)
