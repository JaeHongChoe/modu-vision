"""Password quality rules for passwords that people choose or that administrators assign.

The rules apply when a password is set (account creation, administrator reset, self-service
change, first administrator at install). The team server also checks the supplied password
at successful sign-in and requires a change if it no longer meets these rules.
"""
from functools import lru_cache
from pathlib import Path

from backend.engine.shared_accounts import AccountError

MIN_LENGTH = 12
MAX_LENGTH = 1024

# Each row is cycled forwards and backwards; a password that lies wholly inside one is refused.
_SEQUENCES = (
    "abcdefghijklmnopqrstuvwxyz",
    "0123456789",
    "qwertyuiop",
    "asdfghjkl",
    "zxcvbnm",
    "qwertyuiopasdfghjklzxcvbnm",
    "1qaz2wsx3edc4rfv5tgb6yhn7ujm8ik9ol0p",
    "1q2w3e4r5t6y7u8i9o0p",
    "q1w2e3r4t5y6u7i8o9p0",
    "a1b2c3d4e5f6g7h8i9j0",
)

MESSAGES = {
    "too_short": f"비밀번호는 {MIN_LENGTH}자 이상이어야 합니다. 글자를 더 넣으십시오.",
    "too_long": f"비밀번호는 {MAX_LENGTH}자 이하로 정하십시오.",
    "repeated": "같은 글자나 짧은 묶음을 되풀이한 비밀번호는 쓸 수 없습니다. 서로 다른 글자를 섞으십시오.",
    "sequential": "1234·abcd·qwerty처럼 차례대로 이어지거나 자판 순서를 따른 비밀번호는 쓸 수 없습니다.",
    "contains_username": "로그인 아이디가 들어간 비밀번호는 쓸 수 없습니다. 아이디와 관계없는 비밀번호를 정하십시오.",
    "common": "흔히 쓰이는 비밀번호이거나 흔한 단어에 숫자·기호만 덧붙인 비밀번호입니다. 추측하기 어려운 단어를 조합하십시오.",
}


@lru_cache(maxsize=1)
def common_passwords() -> frozenset[str]:
    text = (Path(__file__).with_name("common_passwords.txt")).read_text(encoding="utf-8")
    return frozenset(line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#"))


def _repeated(value: str) -> bool:
    if len(set(value)) < 4:
        return True
    for size in range(1, len(value) // 2 + 1):
        if len(value) % size == 0 and value[:size] * (len(value) // size) == value:
            return True
    return False


def _sequential(value: str) -> bool:
    for row in _SEQUENCES:
        for ordered in (row, row[::-1]):
            if value in ordered * (len(value) // len(ordered) + 2):
                return True
    return False


def _core(value: str) -> str:
    """The word left after removing leading and trailing digits and symbols (Password123! -> password)."""
    start, end = 0, len(value)
    while start < end and not value[start].isalpha():
        start += 1
    while end > start and not value[end - 1].isalpha():
        end -= 1
    return value[start:end]


def problem(password: str, username: str | None = None) -> str | None:
    """The first rule the password breaks, or None."""
    if not isinstance(password, str) or len(password) < MIN_LENGTH:
        return "too_short"
    if len(password) > MAX_LENGTH:
        return "too_long"
    lowered = password.lower()
    if _repeated(lowered):
        return "repeated"
    if _sequential(lowered):
        return "sequential"
    if username and len(username) >= 3 and username.lower() in lowered:
        return "contains_username"
    words = common_passwords()
    core = _core(lowered)
    if lowered in words or core in words or (len(core) >= 4 and _sequential(core)):
        return "common"
    return None


def require_strong(password: str, username: str | None = None, field: str = "password") -> None:
    reason = problem(password, username)
    if reason is not None:
        raise AccountError("weak_password", MESSAGES[reason], field=field, reason=reason,
                           minLength=MIN_LENGTH)
