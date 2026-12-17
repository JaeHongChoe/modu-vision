"""Keep provider prose separate from server receipts. Never derive permissions or a verdict from text."""

import re
from unicodedata import normalize

from backend.team_upgrade_precheck import readable_review


class InvalidReply(ValueError):
    pass


class UnconfirmedAction(InvalidReply):
    pass


INVALID = "모델의 질문이나 답변을 읽을 수 없어 중단했습니다. 작업 기록을 확인한 뒤 다시 요청하십시오."
ARCHIVED = "이전 기록에서 이 문장을 읽을 수 없습니다. 해당 작업의 화면에서 처리 상태를 확인하십시오."
UNCONFIRMED = "요청한 작업은 실행하지 않았습니다. 실행 기록과 맞지 않는 완료 안내를 받았습니다. 해당 화면에서 처리 상태를 확인하십시오."


# A JSON string can still contain a lone surrogate that fails UTF-8 serialization.
_UNREADABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]")


def require_text(text):
    if not isinstance(text, str) or _UNREADABLE.search(text):
        raise InvalidReply()
    if not readable_review(text):
        raise InvalidReply()
    return text


# A second line of defence for common false success statements. Every explanation without a
# product operation is marked read-only independently of the wording or language of the reply.
_SUCCESS = re.compile(
    r"(?:삭제|처리|실행|완료|수행|시작|신청|접수|중지|중단|취소|재개|발급|생성|등록|추가|제거|"
    r"변경|수정|저장|적용|설정|초기화|갱신|승인|허용|활성화|해제|확정|반영|지정|전송|발송|"
    r"가져오기|내보내기|학습|검사|판정|배포|복구|복원|백업|업로드|진행|복사|보관|일시\s*정지|재색인)"
    r"(?:[을를이가]?\s*(?:했|하였|되었|됐|해\s*(?:드렸|두었|뒀|놓았|놨)|하겠|할게|할\s*예정입니다)"
    r"(?=습니다|어요|어|다|고|으며|으니|요|[.!\s]|$)|"
    r"\s*(?:완료|성공|함|됨)(?=[.!\s]|입니다|$))|"
    r"(?:지웠|지워\s*드렸|만들었|바꿨|바꾸었|바꿔\s*드렸|보냈|고쳤|멈췄|멈추었|되돌렸|"
    r"(?:자동\s*(?:합격|불합격|정리)|알림|통보|검사|감시|백업|웹훅)(?:을|를|이|가)?\s*"
    r"(?:열었|닫았|켰|껐|켜\s*드렸|꺼\s*드렸))(?=습니다|어요|어|다|고|으며|으니|요|[.!\s]|$)|"
    r"\b(?:I|we)\s+(?:have\s+)?(?:deleted|removed|changed|saved|enabled|disabled|started|submitted|executed)\b",
    re.IGNORECASE,
)
# Quoted labels and examples inside a sentence are data, not progress statements.
_QUOTE = re.compile(r"""‘[^’\n]*’|“[^”\n]*”|"[^"\n]*"|'[^'\n]*'|\x60[^\x60\n]*\x60""")


# The assistant can prepare a link. It cannot observe the browser's save dialog.
DOWNLOAD_UNCONFIRMED = (
    "도우미는 브라우저에서 파일을 받았는지 확인할 수 없습니다. "
    "파일이 필요하면 작업 기록의 내려받기 단추를 누르십시오. 단추가 없으면 해당 화면에서 직접 내려받으십시오."
)
_DOWNLOADED = re.compile(
    r"(?:내려\s*받(?:았|아\s*(?:드렸|두었|뒀|놨))|"
    r"(?:다운로드|내려\s*받기)(?:를|가|이)?\s*(?:했|하였|되었|됐|끝냈|마쳤|해\s*드렸|완료했|완료됐|완료되었))"
    r"(?=습니다|어요|어|다|고|으며|으니|요|[.!\s]|$)|"
    r"(?:다운로드|내려\s*받기)\s*(?:완료|성공)(?=입니다|[.!]|$)|"
    r"\b(?:I|we)\s+(?:have\s+)?downloaded\b", re.IGNORECASE,
)


def prose(text):
    plain = normalize("NFC", text)
    return _QUOTE.sub("", plain).strip() or plain


def reply_for_display(text, *, attempted):
    """Record actions separately. A request sent to a product endpoint need not have completed."""
    text = require_text(text)
    plain = prose(text)
    if _DOWNLOADED.search(plain):
        return DOWNLOAD_UNCONFIRMED, "unconfirmed"
    if attempted:
        return text, "requested"
    if _SUCCESS.search(plain):
        return UNCONFIRMED, "unconfirmed"
    return text, "read_only"


def stored_event(event):
    """Older listeners persisted non-string provider answers. Preserve the event and its order."""
    value = event.get("text")
    try:
        if event.get("type") in {"question", "final"}:
            require_text(value)
        elif not isinstance(value, str) or _UNREADABLE.search(value):
            raise InvalidReply()
    except InvalidReply:
        return {**event, "text": ARCHIVED, "reason": "assistant_reply_format"}
    if event.get("type") == "final" and _DOWNLOADED.search(prose(value)):
        return {**event, "text": DOWNLOAD_UNCONFIRMED, "replyKind": "unconfirmed"}
    if event.get("type") == "final" and (
        event.get("replyKind") == "read_only" or (event.get("toolless") and "replyKind" not in event)
    ):
        text, kind = reply_for_display(value, attempted=False)
        return {**event, "text": text, "replyKind": kind}
    return event
