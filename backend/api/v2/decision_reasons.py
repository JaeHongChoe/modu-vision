"""Korean reason text shared by inspection results and decision records."""
from pydantic import BaseModel

from backend import release_gate

from . import model_binding, stored_values
from .original_input import INPUT_GUIDANCE


class DecisionReason(BaseModel):
    code: str
    message: str


MESSAGES = {
    **INPUT_GUIDANCE,
    "evidence_check_running": "표본 집계를 판정 기록과 대조하고 있습니다. 합격 후보는 재검으로 보냅니다.",
    "confirmed_pass_miss": "합격 후보에서 불량을 확인했습니다. 해당 검사 조건의 놓침 상한이 목표를 넘어 자동 합격을 보류합니다.",
    "unmeasured_pass_miss": "현장 근거로 셀 수 없는 합격 후보에서 불량을 확인했습니다. 해당 판정을 확인하고 놓침이 맞으면 다른 모델을 지정하십시오.",
    "overdue_audit": "확인 기한을 넘긴 표본이 있어 자동 합격을 보류합니다. 해당 표본을 확인하십시오.",
    "drift_hold": "변화 감지로 자동 합격을 보류했습니다. 관리 담당자가 원인을 확인해야 합니다. 합격 후보는 사람이 확인합니다.",
    "drift_recheck": "변화 감지로 자동 합격을 보류하기 전에 자동으로 합격한 사진입니다. 변화가 시작된 뒤의 합격일 수 있어 사람이 다시 확인합니다.",
    "drift_no_reference": "운영 모델에 비교 기준이 없어 최근 사진이 달라졌는지 알 수 없으므로 자동 합격을 보류합니다. 관리 담당자가 운영 현황의 변화 감지에서 비교 기준을 만드십시오.",
    "drift_calculation_failed": "변화 감지가 지금 최근 사진을 확인하지 못해 자동 합격을 보류합니다. 자동으로 다시 확인합니다. 계속되면 서버 관리자에게 알리십시오.",
    "drift_collecting": "변화 감지가 이 입력의 사진 200장이 평가 사진과 같은 범위에 있는지 확인하는 중이어서 자동 합격을 보류합니다. 합격 후보는 사람이 확인합니다.",
    "unverifiable_inputs": "학습과 기준 설정에 사용한 사진을 확인할 수 없어 자동 합격을 보류합니다.",
    "redesignation_confirmation_required": "운영 모델을 다시 지정한 뒤 확인한 새 부품만으로는 불량을 놓칠 위험이 목표 이내라고 확인할 수 없어 자동 합격을 보류합니다.",
    "field_confirmation": "현장 검증을 위해 사람이 판정을 확인합니다.",
    "pass_candidate_held": "모델은 합격으로 보았으나 합격 후보는 사람이 확정합니다.",
    release_gate.AUTOMATIC_PASS_CODE: release_gate.AUTOMATIC_PASS_MESSAGE,
    release_gate.LINE_CODE: release_gate.LINE_MESSAGE,
    "inherited_review": "같은 사진이 이전 검사에서 확인 대상으로 정해져 사람이 확인합니다.",
    "reject_suspended": "모델은 불합격으로 보았지만 자동 불합격이 중지되어 사람이 판정을 확인합니다.",
    "reject_sample": "자동 불합격 중 무작위로 고른 확인 표본이어서 사람이 판정을 확인합니다.",
    "audit_sample": "무작위로 고른 확인 표본이어서 사람이 판정을 확인합니다.",
    "trial_run": "비운영 검사입니다. 운영 모델로 지정하지 않은 모델을 사용해 사람이 판정을 확인합니다.",
    "normal_label_required": "양품 이름표가 정해지지 않아 사람이 판정을 확인합니다.",
    "label_added_after_training": "학습에 없던 불량 이름표가 붙은 사진이 있어 자동 합격을 보류합니다. 새 불량 사진을 포함해 다시 학습하십시오.",
    "normal_label_changed": "양품 이름표가 모델을 학습할 때와 달라 사람이 판정을 확인합니다.",
    "pass_rule_changed": "검사 중 판정 기준이나 자동 합격 목표가 바뀌어 사람이 판정을 확인합니다.",
    "model_not_designated": "현재 운영 모델과 다른 모델이어서 판정하지 않았습니다.",
    "model_not_ready": "학습이 끝나지 않았거나 학습 결과 파일이 없는 모델이어서 판정하지 않았습니다.",
    "model_files_changed": model_binding.NOTICE,
    "learning_check_failed": "이 모델은 학습 성과를 자동으로 확인하지 못했습니다. 다시 학습하여 확인될 때까지 합격 후보는 사람이 확인합니다.",
    "model_files_unconfirmed": "운영 모델의 파일이 이 사진을 판정한 파일과 같은지 확인되지 않아 사람이 판정을 확인합니다.",
    # Failures and review reasons recorded while judging an individual photo.
    "model_deleted": "모델의 저장 파일이 삭제되어 판정하지 못했습니다. 학습을 마친 다른 모델을 선택하십시오.",
    "not_found": "검사에 사용할 모델을 찾지 못했습니다. 모델 목록에서 사용할 모델을 다시 선택하십시오.",
    "line_model_mode": "현재 설정으로는 라인에서 양품과 불량을 구분할 수 없습니다. 양품 이름표와 운영 모델을 확인하십시오.",
    "enhancement_mismatch": "학습 기록과 모델 파일의 화질 개선 설정이 다릅니다. 모델 담당자가 다시 학습해야 합니다.",
    "unsupported_model": "선택한 모델은 이 검사에 사용할 수 없습니다. 검사에 맞는 종류의 모델을 선택하십시오.",
    "learned_enhancement_requires_review": "학습한 모델로 화질을 개선한 사진이어서 재검으로 보냈습니다. 원본 사진을 보고 직접 판정하십시오.",
    "calibration_processing_failed": "일부 검증 사진의 이상 점수를 계산하지 못했습니다. 검증 사진을 확인한 뒤 다시 평가하십시오.",
    "insufficient_good_score_variation": "양품의 이상 점수가 구분되지 않습니다. 다양한 양품 사진을 추가해 다시 학습하십시오.",

    "anomaly_review_band": "이상 점수가 합격 후보 기준과 불합격 기준 사이에 있어 사람이 판정합니다.",
    "anomaly_no_reject": "합격 후보가 아니며 자동 불합격 기준이 없어 사람이 판정합니다.",
    "suspected_capture_fault": "촬영 이상이 의심됩니다. 빈 화면, 잡음 또는 학습한 부품과 전혀 다른 사진일 수 있어 불량으로 단정하지 않고 사람이 확인하며 합격시키지 않습니다.",
    "miss_bound_exceeded": "불량을 놓칠 위험이 목표 이내라고 확인할 수 없어 자동 합격을 보류합니다.",
    "low_confidence": "모델의 확신도가 판정 기준에 못 미쳐 사람이 판정합니다.",
    "too_large": "사진이 너무 커서 판정하지 못했습니다.",
    "processing_failed": "모델이 이 사진을 처리하지 못했습니다.",
    "unreadable": "사진을 열 수 없습니다.",
    "replaced_before_inspection": "검사하기 전에 같은 이름의 새 사진으로 바뀌어 이 사진을 검사하지 못했습니다.",
    "removed_before_inspection": "검사하기 전에 파일이 폴더에서 없어져 이 사진을 검사하지 못했습니다.",
    "stopped_before_inspection": "검사 전에 중지되었습니다. 모델이 판정하지 않은 사진이므로 사람이 판정합니다.",
    "stopped_without_copy": "검사 전에 중지되었습니다. 보관한 사진이 없어 이 사진을 검사하지 못했습니다.",
    "kept_photo_unused": "보관한 사진을 검사에 쓰지 못해 이 사진을 검사하지 못했습니다. 보관한 파일은 삭제하지 않았습니다.",
    "secured_copy_changed": "사본을 확보한 뒤 파일 내용이 바뀌거나 파일이 없어져 이 사진을 검사하지 못했습니다.",
    "no_completion_signal": "사진이 들어오는 방식이 ‘기본’이어서 저장이 끝난 파일인지 확인할 수 없습니다. 합격 후보는 사람이 확인합니다.",
    "line_pass_not_released": "이번 버전의 라인 연동은 합격을 내보내지 않습니다. 합격 후보는 사람이 확인합니다.",
    "capture_unproven": "촬영한 사진이 해당 부품의 것임을 장비가 증명할 수 없어 합격으로 답하지 않았습니다. 해당 부품을 확인하십시오.",
    "not_delivered": "합격을 장비에 전달했는지 확인되지 않았거나, 답하기 전에 판정 기록을 다시 확인하지 못했습니다. 해당 부품을 확인하십시오.",
    "no_photo": "요청에 사진이 없거나 빈 파일이어서 판정하지 못했습니다. 장비가 보낸 사진과 요청 형식을 확인하십시오.",
    "photo_incomplete": "사진이 끝까지 도착하지 않아 판정하지 못했습니다. 장비와 서버 사이의 연결을 확인하십시오.",
    "unsupported_format": "지원하지 않는 사진 형식이어서 판정하지 못했습니다. PNG, JPEG, BMP, TIFF, WebP 사진을 사용하십시오.",
    "derived_image": "화질 개선으로 만든 사진이어서 판정하지 않았습니다. 원본 사진을 사용하십시오.",
    "synthetic": "합성 사진이어서 판정하지 않았습니다. 촬영한 원본 사진을 사용하십시오.",
    "invalid_request_key": "요청 키의 형식이 올바르지 않아 판정하지 않았습니다. 장비의 요청 키 설정을 확인하십시오.",
    "automatic_pass_suspended": "실험용 모델은 자동 합격을 보류하므로 불합격 후보가 없는 사진을 재검으로 보냈습니다.",
    "automatic_pass_override_revoked": "자동 합격 예외가 해제되어 재검으로 보냈습니다.",
    "unverified_empty_detection": "불량이 없다고 확인할 근거가 부족해 재검으로 보냈습니다.",
    "box_limit": "찾은 상자가 너무 많아 재검으로 보냈습니다.",
    "outside_inspection_region": "검사 영역 밖에서만 불량 후보를 찾아 재검으로 보냈습니다.",
    "inspection_region_hidden": "가린 곳이 있는 프로젝트라 합격 후보를 재검으로 보냈습니다. 가린 곳의 불량은 모델이 볼 수 없습니다.",
    "inspection_region_unreadable": "검사 영역 설정을 읽지 못해 재검으로 보냈습니다.",
    "inspection_region_changed": "검사 영역이 바뀐 뒤 운영 모델을 다시 평가하지 않아 자동 합격을 보류했습니다.",
    "independent_defect_missed": "독립 시험의 불량을 합격으로 판정해 자동 합격을 보류합니다.",
    "no_independent_defect_check": "독립 시험의 불량 점수가 없어 자동 합격을 보류합니다.",
    "calibration_defect_missed": "기준 설정 사진의 불량을 놓쳐 자동 합격을 보류합니다.",
    "model_evidence_unavailable": "모델의 판정 근거를 읽지 못했습니다.",
    "legacy_model_inputs": "학습 또는 평가 사진을 온전히 읽지 못한 모델입니다. 모델 판정을 사용하지 않고 원본을 직접 확인해야 합니다.",
    "legacy_model_reviewed": "모델 판정은 사용하지 않습니다. 작업자가 확정한 판정을 적용했습니다.",
    "engine_error": "모델이 이 사진을 판정하지 못했습니다.",
    "training_history_unavailable": "모델의 학습 완료 기록을 확인할 수 없어 판정하지 않았습니다. 관리자에게 복구를 요청하십시오.",
    "stop_unconfirmed": "자동 합격 보류나 사람의 불합격을 저장하는 중이거나, 지금도 합격으로 답할 수 있는지 확인하지 못해 합격으로 답하지 않았습니다. 사람이 판정을 확인합니다.",
    "changed_evidence": "판정 근거가 달라져 재검토가 필요합니다.",
    "pass_basis_unknown": "판정할 때의 기준이 기록에 없어 합격으로 다시 내보낼 수 없습니다. 사진을 보고 직접 판정하거나 새로 검사하십시오.",
    "pass_unconfirmed": "지금의 설정이나 기록을 읽지 못해 합격으로 내보내도 되는지 확인하지 못했습니다.",
    "answer_unconfirmed": "판정을 기록한 뒤 응답 전에 결정 기록과 같은 사진의 다른 판정을 다시 대조하지 못해 사람이 확인합니다.",
    "same_photo_other_part": "사람이 판정한 사진과 같은 사진이 다른 부품 번호로 들어와 사람이 확인합니다. 카메라가 멈추었거나 같은 사진을 다시 보내고 있는지 확인하십시오.",
    "source_decision_changed": "이어받은 판정을 내린 원래 검사에서 그 판정이 바뀌었거나 취소되어 다시 확인해야 합니다.",
    "conflicting_decisions": "같은 사진에 사람이 내린 판정이 서로 달라 다시 확인해야 합니다.",
    "opinions_differ": "이 사진에 사람들의 의견이 갈려 다시 확인해야 합니다.",
    "deleted_inspection_reject": "기록이 바뀐 검사나 삭제한 검사에서 사람이 같은 사진을 불합격으로 판정했습니다. 그 불합격을 판정한 사람이 이 사진을 다시 합격으로 판정해야 합격이 됩니다.",
    "carried_pass_ended": "다른 기록의 합격을 이어받았던 사진입니다. 이 버전부터 합격은 이어받지 않으므로 사람이 다시 판정해야 합니다.",
    "settlement_open": "이견 정리(양품)를 저장했습니다. 불량 의견이 남아 있어 아직 합격이 아닙니다. 불량 의견을 낸 사람이 철회한 뒤 다시 합격으로 판정하거나, 다른 한 사람이 양품으로 확인하면 합격이 됩니다.",
    "region_defect": "사람이 이 사진의 영역을 불량으로 확인했습니다. 확인한 사람이 그 영역을 해제한 뒤 다시 합격으로 판정하거나, 다른 사람이 양품으로 판정한 뒤 담당자가 이견을 양품으로 정리할 때까지 합격이 아닙니다.",
    "source_decision_waiting": "앞선 검사에서 같은 사진에 내린 판정이 아직 두 사람 확인을 기다리고 있어 이어받지 않았습니다. 사람이 판정해야 합니다.",
    "decision_undone": "사람이 내린 판정을 되돌렸습니다. 모델의 자동 판정으로 돌아가지 않으므로 사람이 다시 판정해야 합니다.",
    "first_answer_unknown": "이전 버전의 기록에서 라인에 처음 답한 판정을 확인할 수 없어 합격으로 두지 않습니다. 해당 부품을 새 요청으로 다시 검사하십시오.",
    "legacy_history": "이전 버전의 판정 기록으로는 되돌린 판정을 알 수 없어 합격으로 두지 않습니다. 사람이 다시 판정해야 합니다.",
    "record_behind": "검사 파일이 결정 기록보다 오래되었거나 두 기록이 서로 달라 합격으로 두지 않습니다. 판정 이력을 확인한 뒤 사람이 다시 판정해야 합니다.",
    "record_unmatched": "판정 기록을 확인할 수 없어 합격으로 두지 않습니다. 해석할 수 없는 항목이 있거나, 검사 이력과 내용이 다르거나, 두 사람 확인을 대조할 수 없는 경우입니다. 사람이 다시 판정해야 합니다. 앞의 두 경우에는 불합격만 저장할 수 있습니다.",
    "stored_unreadable": stored_values.MESSAGE,
    "record_damaged": "결정 기록이 손상되어 당시 판정을 확인할 수 없습니다. 부품을 새로 검사하거나 서버 관리자에게 백업 복원을 요청하십시오.",
    "inspection_unavailable": "이 사진의 검사 파일이 없거나 읽을 수 없어 합격으로 두지 않습니다. 부품을 새로 검사하거나 서버 관리자에게 백업 복원을 요청하십시오.",
    "unlinked_reject": "어느 사진의 것인지 확인할 수 없는 불합격 기록이 있어 합격으로 내보내지 않습니다. 운영 현황에서 해당 기록과 해결 방법을 확인하십시오.",
    "unverified_source": "이전 버전에서 이어받은 판정의 원래 판정을 확인할 수 없어 다시 확인해야 합니다.",
    "restored_pass_held": "복원 전의 사진이거나 복원 뒤 첫 검사 때 입력 폴더에 있던 사진입니다. 사람이 다시 판정할 때까지 합격 통보와 합격 폴더의 사본을 보류합니다.",
    "operator_decision": "작업자가 확인한 판정을 적용했습니다.",
    "inference_busy": "다른 사진을 검사 중이어서 재검으로 보냈습니다.",
    "commissioning_closed": "시운전 기간이 열려 있지 않아 재검으로 보냈습니다. 게이트웨이를 다시 시작해 운영 모드로 돌려놓으십시오.",
    "timeout": "제한 시간 안에 검사하지 못해 재검으로 보냈습니다.",
    "sorted_by_model": "모델이 사진을 이름표별로 분류했습니다.",
    "no_verdict": "검사 판정을 내리지 못해 재검으로 보냈습니다.",
    "second_check_pending": "한 사람이 합격으로 판정했습니다. 두 사람 확인 대상이어서 다른 사람이 확인할 때까지 재검으로 둡니다.",
    "duplicate_content": "먼저 들어온 사진과 내용이 같아 건너뛰었습니다. 이 파일은 판정하지 않았습니다.",
    "OK": "모델이 합격으로 판정했습니다.",
    "NG": "모델이 불합격으로 판정했습니다.",
    "REVIEW": "확인이 필요해 재검으로 보냈습니다.",
}

# ``record_unmatched`` in the list of what to confirm, where the cause is known to be the sample assignment (J3-12).
SAMPLE_UNREADABLE = ("판정 기록에서 이 사진의 현장 확인 대상 구분을 해석할 수 없어 합격으로 두지 않습니다. "
                     "다른 사람의 확인으로는 풀리지 않으므로 사진을 다시 판정해야 합니다.")
# The same on a line record that waits for a person, and after a person's good on a part whose photo was not kept: that good
# is stored and never becomes a pass (R88, ``waiting_records.GOOD_WITHOUT_SAMPLE``).
LINE_SAMPLE_UNREADABLE = ("라인에 합격으로 답했지만 판정 기록의 일부를 읽을 수 없어 재검으로 둡니다. "
                          "사진이나 부품을 확인하고 다시 판정하십시오.")
GOOD_WITHOUT_SAMPLE = "부품을 확인한 의견(양품)을 저장했습니다. 판정 기록의 일부를 읽을 수 없어 합격으로 내보내지 않습니다."


# A photo the model called good, by a model without a pass cutoff (verdict.NO_CUTOFF_FAMILY and the next one). The code of the
# record stays: every rule about held passes reads it. Only the sentence must not promise a pass that never comes, nor
# blame the confidence: such a model has no cutoff, so its threshold is 100% and only a rounded 1.0 reaches it.
NEVER_OPENS = {
    "trained_from_nothing": "사전 학습 파일 없이 만든 모델은 합격 기준을 정하지 못하므로 재검으로 보냈습니다.",
    "model_without_pass_cutoff": "합격 기준을 정하지 않는 종류의 모델이므로 재검으로 보냈습니다.",
    "more_than_two_labels": "이전 버전에서 이름표 3개 이상으로 학습한 모델에는 합격 기준이 없으므로 재검으로 보냈습니다.",
    "no_training_pass_cutoff": "학습 사진으로 합격 기준을 정하지 못한 모델이므로 재검으로 보냈습니다.",
}

# The sentence a decision record of an earlier version holds for the same reason. Records keep what was said.
NEVER_OPENS_BEFORE = {
    "이름표가 3개 이상인 모델에는 합격 기준을 정하지 않으므로 재검으로 보냈습니다.": "more_than_two_labels",
}


def never_opens(code, judged):
    """The reason of the model behind a photo it called good, or None. ``judged`` has the ``policy`` the photo was judged
    under and the ``prediction``. A stored value of another form is no reason: one record takes no list from the others."""
    policy = (judged or {}).get("policy")
    if not isinstance(policy, dict):
        return None
    good = policy.get("normalLabel")
    if code != "pass_candidate_held" and not (code == "low_confidence" and good and judged.get("prediction") == good):
        return None
    reason = policy.get("noCutoffReason")
    return reason if isinstance(reason, str) and reason in NEVER_OPENS else None


def reason_message(code, assignment=None, judged=None):
    if reason := never_opens(code, judged):
        return NEVER_OPENS[reason]
    # Use the draw recorded for this photo, even if today's settings differ.
    if code == "reject_sample" and assignment is None:
        assignment = (judged or {}).get("rejectSample")
    if isinstance(assignment, dict) and assignment.get("percent") == 100:
        if code == "reject_sample":
            return "확인 비율이 100%여서 모델이 불합격으로 본 사진을 모두 사람이 확인합니다."
        if code == "audit_sample":
            return "이 사진에 적용한 표본 확인 비율은 100%입니다. 모델의 판정과 관계없이 사람이 확인합니다."
    if code == "pass_candidate_held" and not release_gate.automatic_pass():
        # "Until the evidence is there" would promise what this release does not open. What a person can act on
        # (the miss rate that is not shown) stands before the sentence of the lock.
        own = (assignment or {}).get("reason")
        return " ".join([*([MESSAGES[own]] if own == "miss_bound_exceeded" else []), release_gate.AUTOMATIC_PASS_MESSAGE])
    return MESSAGES.get(code, "서버가 알려 준 이유 코드입니다.")


SOURCE_WAITING = "source_decision_waiting"   # the decision to repeat still waits for its second person


def before_the_source(verdict, reason):
    """THE ONE SOURCE of what is said instead of ``SOURCE_WAITING`` wherever somebody may read it who is not told that a first
    opinion waits (R308): what the photo says when nobody decided the earlier one. ``verdict`` and ``reason``: what the
    model's side gave. None: a re-check of the model without a reason of its own. The photo is a re-check for everybody, so
    a pass or a reject of the model says that it was one before."""
    return reason or (None if verdict == "REVIEW" else "inherited_review")


def neutral_rows(items):
    """The photos of an inspection (``current_verdicts``) for such a reader."""
    for item in items:
        if not item.get("needsReview") or item.get("returnedFor") != SOURCE_WAITING:
            continue
        code = before_the_source(item.pop("recordedVerdict", None) or item.get("verdict"),
                                 item.get("reason") or item.get("processingError"))
        kept = item.get("passHoldReason")
        item.update(needsReview=False, returnedFor=None, verdict="REVIEW", previousDecision=None, reasonCode=code,
                    reasonMessage=NEVER_OPENS.get(kept) or reason_message(code, item.get("fieldAssignment"), item) if code else None)


def neutral_record(row):
    """A record of the ledger for such a reader. ``reasonBefore`` is what ``decision_records.derive`` kept."""
    for key in ("reasons", "initialReasons"):
        codes = stored_values.reason_codes(row.get(key))
        if SOURCE_WAITING in codes:
            verdict = row.get("modelVerdict")
            row[key] = [before_the_source(verdict, row.get("reasonBefore")) or "REVIEW"]
            row.pop("saidPass", None)


def reason_details(codes, assignment=None, judged=None):
    """``changed_evidence`` says that the record waits again; the code beside it says why, and is the one shown."""
    codes = stored_values.reason_codes(codes)
    codes = [code for code in codes if code != "changed_evidence"] or codes
    return [dict(code=code, message=reason_message(code, assignment, judged)) for code in codes]
