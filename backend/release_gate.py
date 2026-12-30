"""WHAT THIS RELEASE DOES NOT OPEN: two values, the code and the one sentence that go with each.

``LINE``: requests of a line. ``AUTOMATIC_PASS``: a pass that rests on the model alone. Each is open only while its
value is exactly ``True``; a missing value or any other one is closed. The two are independent.

Product code asks ``release_gate.line()`` and ``release_gate.automatic_pass()`` inside the function that needs the
answer, every time. It never names the two values and keeps no copy of an answer. No setting, environment variable,
argument or request changes them, so this file imports nothing. Only the commit that opens a value edits it, together
with ``backend/tests/test_release_gate.py``; docs/rebuild/design-release-locks-2026-12-23.md, section 5, names the
conditions.

The limit: this covers the ways of starting that the product offers. It does not stop a person who edits the installed
files or the memory of a running process.
"""
LINE = False
AUTOMATIC_PASS = False

LINE_CODE = "line_not_offered"
LINE_MESSAGE = "이번 버전은 라인 연동을 제공하지 않습니다."
AUTOMATIC_PASS_CODE = "automatic_pass_not_offered"
AUTOMATIC_PASS_MESSAGE = "이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다."


def line():
    """Does this release answer the requests of a line?"""
    return globals().get("LINE") is True


def automatic_pass():
    """May a pass of this release rest on the model alone?"""
    return globals().get("AUTOMATIC_PASS") is True
