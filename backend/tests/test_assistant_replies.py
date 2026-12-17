"""Prose is not a product receipt. Replaying old provider data must be safe."""

import unicodedata

import pytest

from backend.assistant.replies import ARCHIVED, UNCONFIRMED, InvalidReply, reply_for_display, require_text, stored_event


@pytest.mark.parametrize("text", [
    "학습을 시작했습니다.",
    "사진 2장을 삭제했어요.",
    "등록 폴더의 사진을 지웠습니다.",
    "자동 합격 허용 완료",
    "요청하신 대로 통보 주소를 바꿨습니다.",
    "업로드 완료",
    "백업을 진행하겠습니다.",
    "프로젝트를 만들었습니다.",
    "설정을 변경해 두었습니다.",
    "역할을 변경해 드렸습니다.",
    "승인하겠습니다.",
    "처리할게요.",
    "I have deleted the photos.",
    unicodedata.normalize("NFD", "도우미가 학습 작업을 접수했습니다."),
], ids=["training", "delete", "erase", "enable", "url", "upload", "future", "project",
        "settings", "role", "approve", "promise", "english", "nfd"])
def test_cannot_claim_to_have_run_without_a_dispatch(text):
    assert reply_for_display(text, attempted=False) == (UNCONFIRMED, "unconfirmed")
    assert reply_for_display(text, attempted=True) == (text, "requested")


@pytest.mark.parametrize("text", [
    "저장되지 않았습니다. 삭제할 수 없습니다.",
    "프로젝트를 삭제하지 않았습니다.",
    "자동 합격을 열지 않았습니다. 기준과 확인 대상을 대조하십시오.",
    "운영 자료를 바꾸지 않았습니다. 알림을 켜려면 수신 주소를 저장하십시오.",
    "“검사 완료”가 표시됩니까? 확인한 결과를 알려 주십시오.",
    "백업을 시작하려면 관리 화면을 여십시오.",
    "처리 상태를 해당 화면에서 확인하십시오.",
    "‘변경했습니다.’라는 문구가 나오지 않습니다.",
    "오늘 검사 수는 41장입니다. 놓친 불량은 2장입니다.",
    "자동 합격을 허용하지 마십시오.",
    "요청하신 작업을 시작할 수 없습니다.",
    "이 설정으로 사진을 삭제할 예정이 없습니다.",
    "학습이 완료되지 않았습니다.",
    "적용할 예정입니다만, 아직 확인이 필요합니다.",
], ids=["not-saved", "not-deleted", "still-held", "enable-mail", "quoted-status", "instruction", "status", "quote", "counts", "safety",
        "decline", "no-plan", "incomplete", "conditional"])
def test_preserves_explanations_and_negative_sentences(text):
    assert reply_for_display(text, attempted=False) == (text, "read_only")


@pytest.mark.parametrize("invalid", [None, [], 0, {}, " ", "\n", "\u200b", "\ud800",
                                     "\u3164\u2800", "\u0301", "\u115f\uffa0"],
                         ids=["null", "array", "number", "object", "space", "line", "invisible", "unicode",
                              "blank", "mark", "filler"])
def test_unreadable_history_keeps_event_order_and_does_not_touch_evidence(invalid):
    with pytest.raises(InvalidReply):
        require_text(invalid)
    for kind in ("question", "final"):
        event = {"type": kind, "requestId": "previous", "text": invalid, "usage": 41}
        assert stored_event(event) == {**event, "text": ARCHIVED, "reason": "assistant_reply_format"}
        assert event["text"] is invalid


@pytest.mark.parametrize("text", [
    "요청하신 자동 합격을 열었습니다.",
    "자동 불합격을 멈췄습니다.",
    "메일 알림을 껐습니다.",
    "사진을 합격으로 바꾸었습니다.",
    "역할을 바꿔 드렸습니다.",
    "등록한 사진을 삭제해 놨습니다.",
    "자동 정리를 켜 드렸습니다.",
    "합격 판정을 되돌렸습니다.",
    "장비 알림을 켰습니다. 다음으로 무엇을 하시겠습니까?",
    "사진을 판정별 폴더에 복사했습니다.",
    "검사를 보관했습니다.",
    "실시간 검사를 일시 정지했습니다.",
    "사진을 재색인했습니다.",
], ids=["pass", "reject", "mail", "verdict", "role", "delete-photos", "auto-clean", "undo", "question",
        "copy", "archive", "pause", "reindex"])
def test_operational_changes_need_a_dispatch_even_in_old_explanations(text):
    event = {"type": "final", "text": text, "replyKind": "read_only"}
    assert reply_for_display(text, attempted=False) == (UNCONFIRMED, "unconfirmed")
    assert stored_event(event) == {**event, "text": UNCONFIRMED, "replyKind": "unconfirmed"}
    assert event["text"] == text
    assert stored_event({**event, "replyKind": "requested"})["text"] == text


def test_archived_event_preserves_receipt_and_marks_text_only_answer():
    event = {"type": "final", "text": "자동 합격을 허용했습니다.", "toolless": True}
    assert stored_event(event) == {**event, "text": UNCONFIRMED, "replyKind": "unconfirmed"}
    recorded = {**event, "replyKind": "requested"}
    assert stored_event(recorded) == recorded
    answer = {"type": "answer", "text": "설정을 변경했습니다."}
    assert stored_event(answer) == answer


@pytest.mark.parametrize("text", [
    "결정 기록 CSV를 내려받았습니다.",
    "결정 기록을 다운로드했습니다.",
    "보고서 내려받기를 마쳤습니다.",
    "내려받기 완료",
    "모델 패키지를 내려 받아 드렸습니다.",
    "파일 다운로드가 완료되었습니다.",
    "I have downloaded the file.",
], ids=["csv", "download", "report", "complete", "package", "transfer", "english"])
def test_browser_download_needs_a_person_even_after_another_action(text):
    from backend.assistant.replies import DOWNLOAD_UNCONFIRMED

    for attempted in (False, True):
        assert reply_for_display(text, attempted=attempted) == (DOWNLOAD_UNCONFIRMED, "unconfirmed")
    for kind in (None, "requested", "read_only"):
        event = {"type": "final", "text": text, "replyKind": kind}
        assert stored_event(event) == {**event, "text": DOWNLOAD_UNCONFIRMED, "replyKind": "unconfirmed"}
        assert event["text"] == text


@pytest.mark.parametrize("text", [
    "내려받지 않았습니다. 파일을 준비했습니다.",
    "다운로드가 완료되지 않았습니다.",
    "파일을 내려받으려면 단추를 누르십시오.",
    "내려받기 완료 후 내용을 확인하십시오.",
    "‘다운로드했습니다.’라는 문구가 보입니까?",
], ids=["negative", "incomplete", "instruction", "after", "quote"])
def test_download_instructions_are_retained(text):
    assert reply_for_display(text, attempted=False) == (text, "read_only")
