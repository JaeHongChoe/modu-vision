"""Korean particles for display names, matching the web rule."""

_FORMS = {
    "을/를": ("을", "를", "을(를)"),
    "은/는": ("은", "는", "은(는)"),
    "이/가": ("이", "가", "이(가)"),
    "와/과": ("과", "와", "와(과)"),
    "으로/로": ("으로", "로", "(으)로"),
    "이라고/라고": ("이라고", "라고", "(이)라고"),
}


def particle(value: object, pair: str) -> str:
    word = str(value)
    while word and (word[-1].isspace() or word[-1] in "'\"’”)]"):
        word = word[:-1]
    closed, opened, unknown = _FORMS[pair]
    if not word:
        return unknown
    last = word[-1]
    if "0" <= last <= "9":
        has_final = last in "013678"
        rieul = last in "178"
    elif "가" <= last <= "힣":
        final = (ord(last) - 0xAC00) % 28
        has_final = final != 0
        rieul = final == 8
    else:
        return unknown
    return closed if has_final and not (pair == "으로/로" and rieul) else opened


def josa(word: str, pair: str) -> str:
    return word + particle(word, pair)
