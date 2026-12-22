"""Show the recorded evaluation of a model on its designation card, as the designation dialog does."""

import asyncio

from fastapi import HTTPException

from backend.api.v2.designation import EVIDENCE_HEADER, UNRECORDED_HEADER, DesignationPreview, held_out_sentence
from backend.api.v2.display_names import model_number

from .approval_values import UNAVAILABLE

REASON = "놓친 불량이 있거나 비교할 평가 결과가 부족한 모델입니다. 지정 사유를 적어 다시 요청하십시오."
CHANGED = "확인한 뒤 지정할 모델의 평가 결과나 모델 파일이 바뀌어 지정하지 않았습니다. 평가 결과를 다시 확인하십시오."
KEEPS = "아직 보관하지 않은 평가입니다. 지정하면 위의 평가 결과를 모델 기록에 고정합니다."
# The set that a result was measured on, in the words of the results screen. An older record may not say.
SPLITS = {"val": "검증 결과", "test": "시험 결과"}


def _name(name, model_id, among):
    """Two models can carry the same name. The number tells them apart."""
    number = model_number(model_id, among)
    if not number:
        return "없음"
    return f"{name} (모델 번호 {number})" if name and name != model_id else f"모델 번호 {number}"


def _counts(facts):
    parts = [SPLITS.get(facts.split, "저장된 평가")]
    if facts.total is not None:
        parts.append(f"사진 {facts.total:,}장")
    parts += [f"불량 {facts.defects:,}장", f"놓친 불량 {facts.missed:,}장"]
    for value, text in ((facts.misclassifiedDefects, "불량을 양품으로 오분류"),
                        (facts.missedLocations, "위치를 찾지 못한 불량 사진"),
                        (facts.overcalls, "과검출")):
        if value is not None:
            parts.append(f"{text} {value:,}장")
    return " · ".join(parts)


def lines(view, models=()):
    """``models``: the project's models, for numbers that name one of them only."""
    among = {view.currentModelId, view.modelId, *models}
    result = [f"지금 운영 모델 · {_name(view.currentModelDisplayName, view.currentModelId, among)}",
              f"바뀐 뒤 운영 모델 · {_name(view.modelDisplayName, view.modelId, among)}"]
    if view.candidate:
        result.append(_counts(view.candidate))
    else:
        result.append("이 모델의 저장된 평가 결과가 없습니다.")
    if view.candidateTest and view.candidateTest != view.candidate:
        result.append(_counts(view.candidateTest))
    if training := view.candidateTraining:
        if training.evaluation and training.evaluation != view.candidate:
            result.append("학습 때 기록한 " + _counts(training.evaluation))
        if training.validationMissed:
            result.append(f"학습 때 기록한 검증 · 놓친 불량 {training.validationMissed:,}장")
        if training.validationMisclassifiedDefects:
            result.append(f"학습 때 기록한 검증 · 불량을 양품으로 오분류 {training.validationMisclassifiedDefects:,}장")
    if (field := view.candidateField) and field.missed is not None:
        result.append(f"현장 고정 평가 · 불량 {field.defects:,}장 · 놓친 불량 {field.missed:,}장")
    if view.candidateHeldOut:
        result.append(held_out_sentence(view.candidateHeldOut.model_dump()))
    if view.warning == "no_defect_comparison":
        result.append("평가한 불량 사진이 없는 모델입니다.")
    if view.holdReason:
        result.append("지정한 뒤에도 합격 후보를 모두 재검으로 보냅니다.")
    return result


async def preview(run, base, name, args):
    """Read as a card. Nothing is kept, the model's first held-out evaluation included: the card states that the
    designation will keep it, and the designation compares it with what it measures inside its own transaction."""
    response = await run["client"].get(f"{base}/models/{args['model_id']}/designation-preview")
    if not response.is_success:
        raise HTTPException(response.status_code if response.status_code in (403, 404, 409, 507) else 422, UNAVAILABLE)
    # The approval sends this back, and the designation compares it with the evaluation it saves.
    evidence = response.headers[EVIDENCE_HEADER]
    if run.setdefault("reviewed_evidence", evidence) != evidence:
        raise HTTPException(412, CHANGED)
    view = DesignationPreview.model_validate_json(response.content)
    if view.reasonRequired and not ((args.get("body") or {}).get("reason") or "").strip():
        raise HTTPException(422, REASON)
    models = await asyncio.to_thread(run["model_ids"], run["project"]) if "model_ids" in run else ()
    shown = lines(view, models)
    if UNRECORDED_HEADER in response.headers:
        shown.append(KEEPS)
    return {"writeChange": {"lines": shown}}
