"""Korean reason text shared by inspection results and decision records."""
from pydantic import BaseModel


class DecisionReason(BaseModel):
    code: str
    message: str


MESSAGES = {
    "field_confirmation": "현장 검증을 위해 사람이 판정을 확인합니다.",
    "low_confidence": "확신이 낮아 재검으로 보냈습니다.",
    "too_large": "사진이 너무 커서 판정하지 못했습니다.",
    "processing_failed": "모델이 이 사진을 처리하지 못했습니다.",
    "unreadable": "사진을 열 수 없습니다.",
    "automatic_pass_suspended": "실험용 모델은 자동 합격을 보류하므로 불합격 후보가 없는 사진을 재검으로 보냈습니다.",
    "automatic_pass_override_revoked": "자동 합격 예외가 해제되어 재검으로 보냈습니다.",
    "unverified_empty_detection": "불량이 없다고 확인할 근거가 부족해 재검으로 보냈습니다.",
    "box_limit": "찾은 상자가 너무 많아 재검으로 보냈습니다.",
    "independent_defect_missed": "독립 시험의 불량을 합격으로 판정해 자동 합격을 보류합니다.",
    "no_independent_defect_check": "독립 시험의 불량 점수가 없어 자동 합격을 보류합니다.",
    "calibration_defect_missed": "기준 설정 사진의 불량을 놓쳐 자동 합격을 보류합니다.",
    "model_evidence_unavailable": "모델의 판정 근거를 읽지 못했습니다.",
    "engine_error": "모델이 이 사진을 판정하지 못했습니다.",
    "changed_evidence": "판정 근거가 달라져 재검토가 필요합니다.",
    "operator_decision": "작업자가 확인한 판정을 적용했습니다.",
    "inference_busy": "다른 사진을 검사 중이어서 재검으로 보냈습니다.",
    "timeout": "제한 시간 안에 검사하지 못해 재검으로 보냈습니다.",
    "no_verdict": "검사 판정을 내리지 못해 재검으로 보냈습니다.",
    "OK": "모델이 합격으로 판정했습니다.",
    "NG": "모델이 불합격으로 판정했습니다.",
    "REVIEW": "확인이 필요해 재검으로 보냈습니다.",
}


def reason_message(code):
    return MESSAGES.get(code, "서버가 알려 준 이유 코드입니다.")


def reason_details(codes):
    return [dict(code=code, message=reason_message(code)) for code in codes]
