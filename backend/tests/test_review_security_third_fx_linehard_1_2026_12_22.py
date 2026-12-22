"""Third security review, branch fx-linehard-1: what a line computer learns from a resend, and what stays of its reports.

Run in a copy of the branch; without its code the file is skipped. Each test states the safe behaviour last."""
import json

import pytest

pytest.importorskip("backend.api.v2.line_answers", reason="only on the reviewed branch")
from backend.tests.test_api_v2 import server  # noqa: E402,F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: E402,F401  (fixtures)
from backend.tests.test_line_answers_2026_12_22 import STATED, sender  # noqa: E402,F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import line_key, must, own_pass, recorded  # noqa: E402,F401
from backend.tests.test_team_server import team  # noqa: E402,F401  (fixture)


def confirmation(api, base, answer, revision, verdict, **fields):
    return api.put(f"{base}/line-decisions/{answer['decisionId']}/confirmation",
                   json=dict(revision=revision, verdict=verdict, **fields))


def confirm(*args, **fields):
    return confirmation(*args, **fields).raise_for_status().json()


def confirm_unless_refused(*args, **fields):
    """A person's pass on an unproven photo may be recorded or refused: the line must get no pass either way."""
    answer = confirmation(*args, **fields)
    must(answer.status_code in (200, 422), answer.text)
    print("confirmation", answer.status_code, answer.json().get("code"))


def test_a_resend_tells_the_line_nothing_about_the_people_who_decided(sender):  # noqa: F811
    api, base, _, infer, undelivered = sender
    answer = infer("part").raise_for_status().json()
    must(answer["verdict"] == "합격", answer["reasons"])
    undelivered("part", answer["decisionId"]).raise_for_status()
    must(len(confirm(api, base, answer, 0, "OK", **STATED)["overrideHistory"]) == 1, "nobody decided")
    again = infer("part").raise_for_status().json()
    text = json.dumps(again, ensure_ascii=False)
    told = [name for name, value in dict(account='"admin"', note=STATED["note"], viewingTime="visibleMs").items() if value in text]
    assert not told, told


def test_a_photo_the_line_called_unproven_is_no_pass_for_the_line_later(sender):  # noqa: F811
    """``automatic_pass_stop``: "also when a person passed the record: still no pass for the line"."""
    api, base, project, infer, undelivered = sender
    marked = infer("told-with-the-request", capture="unproven").raise_for_status().json()
    confirm_unless_refused(api, base, marked, 0, "OK", **STATED)
    must(infer("told-with-the-request").raise_for_status().json()["verdict"] == "재검", "the control passes")
    answer = infer("told-afterwards").raise_for_status().json()
    must(answer["verdict"] == "합격", answer["reasons"])
    said = undelivered("told-afterwards", answer["decisionId"], "capture_unproven").raise_for_status().json()
    must(said["verdict"] == "재검", said)
    confirm_unless_refused(api, base, answer, len(recorded(project, answer)["overrideHistory"]), "OK", **STATED)
    again = infer("told-afterwards").raise_for_status().json()
    assert again["verdict"] == "재검", again["reasons"]


@pytest.mark.xfail(strict=True, reason="SB-fx-linehard-1-3: line pass, next release")
def test_a_pass_that_did_not_arrive_can_be_reported_after_the_key_was_replaced(sender):  # noqa: F811
    api, base, project, infer, undelivered = sender
    answer = infer("part").raise_for_status().json()
    must(answer["verdict"] == "합격", answer["reasons"])
    key, = [row for row in api.get(base + "/inference-keys").raise_for_status().json()["items"] if row["name"] == "라인"]
    api.delete(base + "/inference-keys/" + key["id"]).raise_for_status()
    must(undelivered("part", answer["decisionId"]).status_code == 401, "a revoked key still acts")
    new = line_key(api, base, "라인")
    said = undelivered("part", answer["decisionId"], headers={"Authorization": "Bearer " + new["key"]})
    assert recorded(project, answer)["verdict"] == "재검", said.text
