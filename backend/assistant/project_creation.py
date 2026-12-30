"""Resolve project options from the operator's own request before building or dispatching a card."""

from decimal import Decimal
import re
import unicodedata

from fastapi import HTTPException
from pydantic import ValidationError

from backend.contracts.josa import josa


ROLES = {
    "viewer": ("보기 전용", "사진과 결과를 확인하고 결정 기록과 보고서를 내려받습니다."),
    "team": ("팀원", "사진을 추가하고 이름표 지정, 학습, 검사 판정을 합니다."),
    "labeller": ("라벨러", "사진에 이름표를 붙이고 확인 요청을 처리합니다."),
    "inspector": ("검사자", "검사 결과를 확인하고 판정을 확정합니다."),
}
TASKS = {
    "classification": ("분류", r"분류|classification"),
    "detection": ("검출", r"검출|박스|물체\s*찾기|\bdetection\b"),
    "segmentation": ("영역 분할", r"분할|마스크|\bsegmentation\b"),
    "anomaly": ("이상 탐지", r"이상\s*(?:탐지|영역|검출|찾기)|\banomaly\b"),
    "text_reading": ("문자 읽기", r"문자\s*(?:읽기|판독|인식)|\b(?:ocr|text reading)\b"),
    "image_enhancement": ("화질 개선", r"화질\s*(?:개선|향상)|\bimage enhancement\b"),
}
VARIANTS = {"goodbad": ("양품/불량 분류", r"양품\s*(?:과|및|/|·)?\s*불량|양불"),
            "kinds": ("종류 분류", r"종류\s*(?:분류|구분)")}
RATIOS = {
    "missRateTarget": ("놓친 불량 비율 목표", r"(?:목표\s*)?(?:미검률|놓침률)|놓친\s*불량\s*비율(?:\s*목표)?|miss rate(?: target)?"),
    "targetReviewShare": ("확인으로 보낼 양품 비율", r"(?:확인으로\s*보낼\s*양품|(?:목표\s*)?재검)\s*비율|review share"),
    "reviewThreshold": ("재검 기준값", r"재검\s*(?:기준값?|임계값)|review threshold"),
}
_VALUE = r"\s*(?:은|는|을|를|이|가|:|=|to|is|as|of)?\s*"
_UNCERTAIN = re.compile(r"아니|아닌|말고|대신|제외|금지|않|지\s*(?:마|말)|끄|꺼|예시|예를\s*들|"
                        r"여부|조건|경우|하면|한다면|가능|안\s*(?:켜|켭|쓰|함|하|해|되|됩)|[?？]|"
                        r"\b(?:no|not|never|without|off|disable|avoid|instead|if|whether|example)\b", re.I)
_ROLE = r"(?:팀\s*(?:전체\s*)?)?기본\s*(?:역할|권한)|default\s+(?:team\s+)?role"
_DIRECTION = r"방향\s*표시|\bdirection(?:\s+display)?\b"
_DO = r"(?:해(?:\s*주|$)|하(?:고|세요|십시오|기\b)|할게요|하여)"
NOT_REQUESTED = "요청에 없는 설정은 변경하지 않았습니다. 바꿀 대상과 설정값을 직접 지정하십시오."


def plain(text):
    """The words as they are matched. A run of blanks becomes one, or one line break: the patterns allow blanks in
    several places next to each other, and over a long run they would try every way to share it out, on the event
    loop that also answers the line."""
    return re.sub(r"\s+", lambda run: "\n" if "\n" in run[0] else " ", unicodedata.normalize("NFKC", text))


def _without_quoted_options(text):
    # Behind the last closing mark no quotation can end, so none is looked for there from every opening one.
    end = max(map(text.rfind, "’”\"'")) + 1
    return re.sub(r"""[‘“"']([^’”"']+)[’”"']""",
                  lambda m: " " if re.search(_ROLE + "|" + _DIRECTION, m[1], re.I) else m[0], text[:end]) + text[end:]


def _clauses(words, name):
    """A name, a negative example or a provider's question is not an instruction to change an option."""
    for message in words:
        # A quoted instruction may itself be the requested new name, including in a request
        # that the provider chose to interpret as a role change instead of a rename.
        text = _without_quoted_options(plain(message))
        if name:
            title = plain(name)
            literal = re.escape(title)
            if re.search(_DIRECTION + "|" + _ROLE, title, re.I):
                text = re.sub(literal, " ", text, flags=re.I)
            else:
                text = re.sub(rf"""[‘“"']{literal}[’”"']|{literal}(?=(?:이?라는|이?란)\s*이름)""", " ", text)
        for clause in re.split(r"[,;\n。!]|(?<!\d)\.|\.(?!\d)|(?<=만들고)\s+|(?<=생성하고)\s+", text):
            if clause.strip():
                yield clause.strip()


def _asked(clauses, pattern):
    return any(re.search(pattern, part, re.I) for part in clauses)


def _options(words, name):
    parts = list(_clauses(words, name))
    refused = [part for part in parts if _UNCERTAIN.search(part)]
    return [part for part in parts if part not in refused], refused


def _default_requested(clauses, refused, role):
    choices = {k for k, (label, _) in ROLES.items() if _asked(
        clauses, rf"""(?:{_ROLE}){_VALUE}[‘“"']?(?:{label}|{k}\b)[’”"']?"""
                 rf"(?=$|\s*(?:으로|로)\s*(?:(?:지정|설정|변경|정)?{_DO}|바꿔|바꾸(?:십시오|세요|고|어)|두고|만들|$)|\s+and\b)")}
    return choices == {role} and not _asked(refused, _ROLE)


def _direction_requested(clauses, refused):
    return not _asked(refused, _DIRECTION) and _asked(
        clauses, r"방향\s*표시\s*(?:도|를|는|:)?\s*(?:켜(?:\s*주|고|기\b|$)|켬\b|"
                 rf"(?:활성화|사용|포함|적용)\s*(?:{_DO}|$))|"
                 r"\b(?:enable|turn on|show)\s+(?:the\s+)?direction(?:\s+display)?\b"
    )


def prepare_edit(body, words):
    """Omission in a partial update preserves the existing value, including an existing opt-in."""
    if not isinstance(body, dict) or body.get("directionEnabled") is not True:
        return body
    name = body.get("name")
    if _direction_requested(*_options(words, name if isinstance(name, str) else None)):
        return body
    result = {key: value for key, value in body.items() if key != "directionEnabled"}
    if not result:
        raise HTTPException(422, NOT_REQUESTED)
    return result


def require_access_request(tool, target, words):
    """Require a named change before offering a role or widening the sharing scope."""
    clauses, refused = _options(words, target.get("projectName"))
    if tool == "assign_role":
        username = re.escape(plain(target["username"]))
        person = rf"(?<![\w.@-]){username}(?=의|에게|한테|을|를|님|[’”']|\s|$)"
        if _asked(refused, person):
            raise HTTPException(422, NOT_REQUESTED)
        named = [part for part in clauses if _asked([part], person)]
        if target["role"] is None:
            requested = _asked(named, r"(?:개별\s*)?(?:역할|권한|지정)\s*(?:을|를)?\s*(?:해제|취소)|\bclear\s+(?:the\s+)?role\b")
        else:
            labels = {"manager": "담당자", "viewer": r"보기\s*(?:전용|권한)", "inspector": "검사자", "labeller": "라벨러"}
            choices = {k for k, label in labels.items() if _asked(
                named, rf"(?:{label}|{k}\b)(?=\s*(?:으로|로|권한|역할|을|를)|$)")}
            requested = choices == {target["role"]}
        if not requested:
            raise HTTPException(422, NOT_REQUESTED)
        return
    sharing = target["mode"] != target["previousMode"]
    if sharing:
        scope = (r"팀\s*(?:전체|모두)\s*(?:와|에|에게|로)?\s*(?:공유|공개|허용|변경)|\bshare with (?:the )?(?:whole )?team\b"
                 if target["mode"] == "team" else
                 r"(?:지정한|선택한)\s*(?:사용자|사람|구성원)만|팀\s*공유를?\s*(?:끝내|중단|해제)|\bassigned only\b")
        if not _asked(clauses, scope) or _asked(refused, scope):
            raise HTTPException(422, NOT_REQUESTED)
    # An existing team-wide default can grant rights to newly added people even when the
    # provider omitted defaultRole. Do not reset or silently inherit a wider role.
    role = target["defaultRole"]
    if sharing and target["mode"] == "team" and target["nextDefaultRole"] != "viewer":
        role = target["nextDefaultRole"]
    if (role and not _default_requested(clauses, refused, role)) or (not role and not sharing):
        raise HTTPException(422, NOT_REQUESTED)


# Words that a record keeps as the person's own. Where the page requires them the act has no card (``own_page``, AD-15).
# Elsewhere they are left out of the call: the model has no words of its own for the person to have said.
# A page asks the reason of a changed setting only of whoever makes a pass easier, which has no card (AD-14).
OWN_WORDS = {"patch_photo": "reason", "bulk_move": "reason", "review_action": "note", "field_settings": "reason",
             "patch_project": "fieldSettings.reason"}


def without_words(tool, body):
    if not isinstance(body, dict):
        return body
    part, _, key = OWN_WORDS.get(tool, "").rpartition(".")
    if part:
        inner = body.get(part)
        return dict(body, **{part: {k: v for k, v in inner.items() if k != key}}) if isinstance(inner, dict) else body
    return {k: v for k, v in body.items() if k != key}


def _named_ratio(clauses, key, value):
    pattern = r"(?:" + RATIOS[key][1] + ")" + _VALUE + r"(\d+(?:\.\d+)?|\.\d+)\s*(%|퍼센트)?(?![.\d])"
    numbers = {Decimal(m[1]) / (100 if m[2] else 1)
               for part in clauses for m in re.finditer(pattern, part, re.I)}
    return numbers == {Decimal(str(value))}


def prepare(body, words):
    """Only retain a non-default setting when its value was specified. Missing and explicit null are distinct."""
    from backend.api.v2.routes import CreateProjectBody

    try:
        proposal = CreateProjectBody.model_validate(body, strict=True)
        base = CreateProjectBody(name=proposal.name.strip())
    except ValidationError:
        raise HTTPException(422, "프로젝트 이름과 설정을 다시 확인하십시오.") from None
    clauses, refused = _options(words, base.name)
    values = base.model_dump(include={"name", "task", "teamDefaultRole", "directionEnabled"})
    if _asked(clauses, TASKS[proposal.task][1]):
        values["task"] = proposal.task
    role = proposal.teamDefaultRole
    if _default_requested(clauses, refused, role):
        values["teamDefaultRole"] = role
    if proposal.directionEnabled and _direction_requested(clauses, refused):
        values["directionEnabled"] = True
    if proposal.variant in VARIANTS and _asked(clauses, VARIANTS[proposal.variant][1]):
        values["variant"] = proposal.variant
    if proposal.normalLabel and proposal.normalLabel.strip():
        label = proposal.normalLabel.strip()
        name = re.escape(plain(label))
        if _asked(clauses, rf"""(?:양품\s*이름표|normal label){_VALUE}[‘“"']?{name}[’”"']?(?=으로|로|입니다|$|\s)"""):
            values["normalLabel"] = label
    for key in RATIOS:
        value = getattr(proposal, key)
        if value is not None and _named_ratio(clauses, key, value):
            values[key] = value
    return values


def _ratio(key, value):
    if key == "reviewThreshold":
        return str(value)
    return format((Decimal(str(value)) * 100).normalize(), "f") + "%"


def lines(project):
    from backend.api.v2.verdict import DEFAULT_REVIEW_THRESHOLD

    def setting(title, value, changed):
        return f"{title} · {value} " + ("(기본값과 다름)" if changed else "(기본값)")

    defaults = type(project)(name=project.name)
    role, effect = ROLES[project.teamDefaultRole]
    result = [
        f"새 프로젝트 {josa('‘' + project.name + '’', '을/를')} 만듭니다.",
        setting("작업 종류", TASKS[project.task][0], project.task != defaults.task),
        setting("팀 전체 기본 역할", role, project.teamDefaultRole != defaults.teamDefaultRole),
        "개별 역할이 없는 사람은 " + effect,
        setting("방향 표시", "사용" if project.directionEnabled else "사용 안 함", project.directionEnabled),
    ]
    if project.variant is not None:
        result.append(setting("검사 구분", VARIANTS.get(project.variant, (project.variant,))[0], True))
    if project.normalLabel is not None:
        result.append(setting("양품 이름표", "‘" + project.normalLabel + "’", True))
    base = {}
    if project.task not in {"text_reading", "image_enhancement"}:
        base["missRateTarget"] = .05
        if project.task in {"classification", "anomaly"}:
            base["targetReviewShare"] = .1
        if project.task != "anomaly":
            base["reviewThreshold"] = DEFAULT_REVIEW_THRESHOLD
    for key, (title, _) in RATIOS.items():
        value = getattr(project, key)
        if value is None:
            value = base.get(key)
        if value is not None:
            result.append(setting(title, _ratio(key, value), value != base.get(key)))
    return result
