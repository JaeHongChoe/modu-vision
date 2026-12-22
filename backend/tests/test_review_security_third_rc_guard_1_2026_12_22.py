"""Third security review, branch rc-guard-1: what a second person learns before they decide.

A strict xfail is an open finding; its last assertion states the safe behaviour. Without the branch's code the file is
skipped. The report is docs/rebuild/review-security-third-open-branches-2026-12-22.md.
"""
import pytest

pytest.importorskip("backend.api.v2.line_revision")

from backend.tests.photo_shown import number  # noqa: E402
from backend.tests.test_review_claude_guard_2026_12_22 import (  # noqa: E402,F401  (fixtures)
    camera, line_records, selected_run)
from backend.tests.test_crosscheck_verdict import decide  # noqa: E402
from backend.tests.test_team_server import login, team  # noqa: E402,F401  (fixture)

STATEMENT = dict(verdict="OK", partChecked=True, note="부품을 직접 확인했습니다.")


def test_taking_back_a_hidden_decision_does_not_tell_what_it_was(team, monkeypatch):  # noqa: F811
    app, api = team
    told = {}
    for first in ("OK", "NG"):
        api.headers.update(login(api, "admin"))
        base, run, summary = selected_run(app, api, monkeypatch, "같은 이름")
        decide(api, run, summary, 1, first, 0).raise_for_status()
        api.headers.update(login(api, "member"))
        row = api.get(run + "/photos").json()["items"][0]
        assert row["decision"] is None and row["decisionRevision"] == 0, row  # hidden, with its number (G7, G9.1)
        undone = api.delete(run + "/photos/1/decision",
                            params=dict(revision=1, policyRevision=summary["policyRevision"]))
        after = api.get(run + "/photos").json()["items"][0]
        records = api.get(base + "/decisions").json()["items"][0]
        history = [(e.get("event"), e.get("decision"), e.get("previous")) for e in records.get("overrideHistory") or []]
        told[first] = (undone.status_code, undone.json().get("code"), after["decision"], after.get("previousDecision"),
                       after.get("reasonCode"), history)
    assert told["OK"] == told["NG"], told


@pytest.mark.parametrize("kept", [True, False], ids=["photo", "part"])
@pytest.mark.xfail(strict=True, reason="SB-rc-guard-1-2 = X10 (G6): closes with the trunk's switch of the part statement")
def test_the_part_statement_is_answered_alike_whether_or_not_a_pass_waits(line_records, kept):  # noqa: F811
    _, _, by, put, first_pass, confirm = line_records
    answers = {}
    for passed in (False, True):
        base, decision = put(kept)
        if passed:
            by("admin")
            first_pass(base, decision, kept)
        by("member")
        reply = confirm(base, decision, revision=number(decision, int(passed)), **STATEMENT)
        answers[passed] = reply.status_code, reply.json().get("code")
    assert answers[True] == answers[False], answers
