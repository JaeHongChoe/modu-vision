"""Classify a request as read-only before any tool runs (owner decision, security cross-check XS-4).

The classification only ever removes abilities: a read-only run has no tool that changes product data at all. It never
grants anything. Whether a write may happen is decided at the tool layer: every tool that changes stored project data
waits for a human approval card (route_policy.APPROVAL_FIELDS, security review RV-8), whatever the request says.
A request is read-only when it asks for information (요약, 현황, 알려, 보여, ?, ...) and asks for no change. Words that
only name a product area (학습, 설정, 태그, 비교, ...) and refused changes (바꾸지 마십시오, do not change) are not change
requests (security review RV-10). An answer to the assistant's question never changes the run's classification.
"""

import re
from unicodedata import normalize

READ_ONLY = "read_only"
CHANGE = "change"

REFUSED = "조회 요청에서는 사진, 이름표, 설정을 바꾸지 않습니다. 바꿀 내용이 있으면 무엇을 어떻게 바꿀지 새 요청으로 직접 요청하십시오."

_READ = re.compile(
    r"요약|현황|알려|보여|설명|조회|확인해|확인하여|확인\s*부탁|살펴|몇|무엇|뭐|무슨|어떤|어떻게|어느|왜|언제|얼마|"
    r"누가|누구|있습니까|있나요|있는지|인가요|입니까|나요|까요|목록|상태|통계|비율|분포|추이|\?|？|"
    r"\b(?:what|how|why|which|when|who|show|list|summari[sz]e|summary|explain|tell\s+me|status)\b",
    re.IGNORECASE,
)

# A refused change: the verb with -지 마/말/않 (바꾸지 마십시오, 삭제하지 말고, 옮기지 않고), or English "do not ...".
_NEGATED = re.compile(
    r"[가-힣]+지\s*(?:마|말|않)[가-힣]*|\b(?:do\s+not|don'?t|never|without)\s+(?:\w+\s+){0,1}\w+",
    re.IGNORECASE,
)

# Any of these makes the request a change request (or at least not clearly a question). Verbs, not the names of
# product areas: "학습에 쓰는 사진 현황" asks about training, "학습을 시작하십시오" asks for it.
_CHANGE = re.compile(
    r"바꾸|바꿔|바꿀|바꾼|바뀌게|변경|수정|고치|고쳐|고칠|옮기|옮겨|옮길|이동|삭제|지우|지워|지울|제거|저장|적용|반영|"
    r"학습\s*(?:을|를)?\s*(?:시켜|시키|해|하|돌|시작|진행)|훈련\s*(?:을|를)?\s*(?:시켜|시키|해|하|시작)|"
    r"시작|실행|돌려|돌리|만들|만드|생성|추가|넣|올려|올리|업로드|가져오|가져와|불러오|불러와|등록|설정해|설정하|설정\s*(?:을|를)\s*바|"
    r"지정|정해|정하|켜|끄|꺼\s*(?:줘|주|두)|취소|중지|중단|멈추|멈춰|재개|정리|색인|검사해|검사하|검사\s*(?:를|을)?\s*(?:시작|실행|돌|해)|"
    r"판정해|판정하|분류해|분류하|라벨링|라벨\s*(?:을|를)?\s*(?:달|붙)|이름표\s*(?:을|를)?\s*(?:달|붙)|붙여|붙이|달아|"
    r"묶어|묶|제외|빼|포함시|복원|되돌|복사|보관|발급|회수|승인|거절|확정|보내|전송|연결|해제|허용|배정|할당|맡겨|맡기|"
    r"내려받|다운로드|내보내|보고서\s*(?:를|을)?\s*(?:만들|작성|뽑)|초기화|갱신|교체|비교해|비교하|평가해|평가하|"
    r"낮추|낮춰|높이|높여|늘리|늘려|줄이|줄여|"
    r"예측해|예측하|측정해|측정하|진행해|진행하|처리해|처리하|맞춰|맞추|"
    r"\b(?:change|move|delete|remove|rename|relabel|label|save|apply|train|start|run|create|add|import|upload|set|"
    r"assign|cancel|stop|pause|resume|fix|reindex|inspect|download|export|approve|reject|enable|disable|copy|"
    r"archive|restore|compare|evaluate|predict|exclude)\b",
    re.IGNORECASE,
)


def classify(message):
    text = normalize("NFC", message or "")
    return READ_ONLY if _READ.search(text) and not _CHANGE.search(_NEGATED.sub(" ", text)) else CHANGE


def after_answer(intent, answer):
    """An answer to the assistant's question never changes what the run may do: a read-only run stays read-only (a
    change is a new request) and a change run still needs an approval card for every write."""
    return intent


def writes(name, op, body=None):
    """Whether a call changes stored product data: every non-GET tool except the few that only return a result
    (route_policy.NO_STORED_CHANGE) and label-import previews."""
    from .route_policy import NO_STORED_CHANGE

    preview = name in {"import_staged_labels", "import_labels_folder"} and not (
        isinstance(body, dict) and body.get("previewToken"))
    return op["method"] not in {"GET", "HEAD"} and name not in NO_STORED_CHANGE and not preview
