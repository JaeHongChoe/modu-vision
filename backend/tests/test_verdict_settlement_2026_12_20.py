"""A manager's settlement of a disagreement (이견 정리), ``verdicts`` rule 2.

A reject that stands keeps the item out of pass until its own author undoes or changes it, or until a manager
settles it with a written reason. Someone else's pass is recorded as a disagreement: the item waits in review with
both decisions shown, on the photo and on the line record alike. A settlement as good is the manager's good opinion:
the item is a pass only when no defect opinion counts any more, and says until then what is missing.
"""
from __future__ import annotations

import pytest

from backend.api.v2.decision_reasons import MESSAGES
from backend.tests.photo_shown import look, settled_line
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_verdict import decide, held_pass, passed, stand_in, terminal, upload
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers, surfaces, undo  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_verdict_enumeration import STATED, _restart

# The stops of a model's own pass are the subject: with the value closed they would hold for the lock alone.
pytestmark = pytest.mark.usefixtures("opened_release")

REASON = "부품을 다시 확인하였으며 표면 얼룩으로 판단합니다."


def settle(api, run, summary, decision, revision, reason=REASON, pid=1, seen=True):
    """The settlement as the screen sends it: who settles as good has opened the photo (``seen=False``: has not)."""
    if seen and decision == "OK":
        look(api, run, pid)
    return api.post(f"{run}/photos/{pid}/settlement", json=dict(
        decision=decision, reason=reason, revision=revision, policyRevision=summary["policyRevision"]))


def test_a_photo_disagreement_waits_until_a_manager_settles_it_with_a_reason(reviewers):  # noqa: F811
    api, other, base, project = reviewers
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(other, run, summary, 1, "NG", 0).raise_for_status()
    unseen = settle(api, run, summary, "OK", 1, seen=False)   # good is a pass: the manager opens the photo first
    assert (unseen.status_code, unseen.json()["code"]) == (422, "photo_not_shown"), unseen.text
    look(api, run, 1)
    early = settle(api, run, summary, "OK", 1)
    assert (early.status_code, early.json()["code"]) == (409, "nothing_to_settle"), early.text

    disputed = decide(api, run, summary, 1, "OK", 1, override=True)
    assert disputed.status_code == 200, disputed.text
    row = disputed.json()
    # Recorded as a disagreement: the reject keeps its weight and both decisions are shown.
    assert row["needsReview"] and (row["disputedDecision"], row["disputedOpinion"]) == ("NG", "OK"), row
    shown = surfaces(api, base, run)
    assert shown[2] == 0 and shown[4] != "합격", shown
    # Whoever made the difference is not asked for a word again (S87): it stands in the list of what people differ about.
    assert not shown[5] and [str(item["photoId"]) for item in api.get(base + "/review/disagreements").json()["items"]] == ["1"]

    refused = settle(other, run, summary, "OK", 2)   # an inspector does not settle
    assert refused.status_code == 403, refused.text
    blank = settle(api, run, summary, "OK", 2, reason="   ")   # a settlement says why
    assert blank.status_code == 422, blank.text
    stale = settle(api, run, summary, "OK", 1)
    assert stale.status_code == 409, stale.text

    # The manager gave the pass themselves: one person says good, and the reject still counts.
    settled = settle(api, run, summary, "OK", 2)
    assert settled.status_code == 200, settled.text
    row = settled.json()
    assert (row["decision"], row["needsReview"], row["returnedFor"]) == (None, True, "settlement_open"), row
    assert row["reasonMessage"] == MESSAGES["settlement_open"]
    assert (row["disputedDecision"], row["disputedOpinion"]) == ("NG", "OK"), row
    _restart(project)
    shown = surfaces(api, base, run)
    assert shown[2] == 0 and shown[4] != "합격" and shown[5], shown
    history = ledger(api, base)[run_id(run) + "-1"]["overrideHistory"]
    assert (history[-1]["event"], history[-1]["decision"], history[-1]["reason"]) == ("settlement", None, REASON)

    # The reject's author takes it back. No undo brings a pass back (rule 6), the settled one included: the photo waits
    # until a person states a pass again, without a second settlement.
    back = other.delete(f"{run}/photos/1/decision", params=dict(revision=3, policyRevision=summary["policyRevision"]))
    assert back.status_code == 200, back.text
    assert (back.json()["decision"], back.json()["needsReview"], back.json()["returnedFor"]) == (
        None, True, "decision_undone"), back.json()
    _restart(project)
    shown = surfaces(api, base, run)
    assert shown[2] == 0 and shown[4] != "합격" and shown[5], shown
    decide(api, run, summary, 1, "OK", 4).raise_for_status()
    _restart(project)
    shown = surfaces(api, base, run)
    assert (shown[0], shown[1], shown[2], shown[4], shown[5]) == ("OK", False, 1, "합격", False), shown
    again = settle(api, run, summary, "NG", 5)
    assert (again.status_code, again.json()["code"]) == (409, "nothing_to_settle"), again.text


def test_a_settlement_can_keep_the_reject_and_the_author_may_still_change_their_own_reject(reviewers):  # noqa: F811
    api, other, base, project = reviewers
    run = upload(api, base, ["part.png", "other.png"])   # two different pictures
    summary = terminal(api, run)
    decide(other, run, summary, 1, "NG", 0).raise_for_status()
    decide(api, run, summary, 1, "OK", 1, override=True).raise_for_status()
    kept = settle(api, run, summary, "NG", 2).raise_for_status().json()
    assert kept["decision"] == "NG" and not kept["needsReview"], kept
    assert photo(api, run)["decision"] == "NG"

    decide(other, run, summary, 2, "NG", 0).raise_for_status()
    own = decide(other, run, summary, 2, "OK", 1, override=True)   # the reject's own author changes it
    assert own.status_code == 200 and own.json()["decision"] == "OK" and not own.json()["needsReview"], own.text
    nothing = settle(api, run, summary, "NG", 2, pid=2)
    assert (nothing.status_code, nothing.json()["code"]) == (409, "nothing_to_settle"), nothing.text


def test_a_line_disagreement_waits_in_review_until_a_manager_settles_it(reviewers, line):  # noqa: F811
    api, other, base, project = reviewers
    url, send = line
    settlement = url.rsplit("/", 1)[0] + "/settlement"
    other.put(url, json=dict(revision=0, verdict="NG")).raise_for_status()
    early = api.put(settlement, json=dict(revision=1, verdict="OK", reason=REASON))
    assert (early.status_code, early.json()["code"]) == (409, "nothing_to_settle"), early.text

    disputed = api.put(url, json=dict(revision=1, verdict="OK", **STATED))
    assert disputed.status_code == 200, disputed.text
    assert disputed.json()["verdict"] == "재검", disputed.json()
    assert disputed.json()["overrideHistory"][-1]["event"] == "disagreement"
    queued = [item for item in api.get(base + "/review", params=dict(kind="line")).raise_for_status().json()["items"]
              if item["id"] == "line/line-pass"]
    assert [item["disagreement"] for item in queued] == [dict(
        decision="NG", opinion="OK", settlement=dict(canSettle=True, toSettle=True, rejects=1, last=None))], queued
    assert send().raise_for_status().json()["verdict"] != "합격"

    refused = other.put(settlement, json=dict(revision=2, verdict="OK", reason=REASON))
    assert refused.status_code == 403, refused.text
    blank = api.put(settlement, json=dict(revision=2, verdict="OK", reason=" "))
    assert blank.status_code == 422, blank.text
    settled = settled_line(api, url, 2, reason=REASON)
    assert settled.status_code == 200, settled.text
    last = settled.json()["overrideHistory"][-1]
    assert (settled.json()["verdict"], settled.json()["reasons"], last["event"], last["decision"], last["reason"]) == (
        "재검", ["settlement_open"], "settlement", "OK", REASON), settled.json()
    assert settled.json()["reasonDetails"][0]["message"] == MESSAGES["settlement_open"]
    queued = [item for item in api.get(base + "/review", params=dict(kind="line")).raise_for_status().json()["items"]
              if item["id"] == "line/line-pass"]
    said = queued[0]["disagreement"]
    assert len(queued) == 1 and (said["decision"], said["opinion"]) == ("NG", "OK"), queued
    assert (said["settlement"]["canSettle"], said["settlement"]["toSettle"]) == (True, False), said   # shown, not asked again
    assert (said["settlement"]["last"]["decision"], said["settlement"]["last"]["reason"]) == ("OK", REASON), said
    assert send().raise_for_status().json()["verdict"] != "합격"
    back = other.put(url, json=dict(revision=3, verdict=None))   # the reject's author takes it back
    assert back.status_code == 200 and back.json()["verdict"] == "재검", back.text   # rule 6: a pass is stated again
    _restart(project)
    assert send().raise_for_status().json()["verdict"] == "재검"
    stated = api.put(url, json=dict(revision=4, verdict="OK", **STATED))
    assert stated.status_code == 200 and stated.json()["verdict"] == "합격", stated.text
    _restart(project)
    record = ledger(api, base)["line-pass"]
    assert (record["verdict"], record["humanVerdict"]) == ("합격", "OK")


@pytest.mark.parametrize("taken_back", ("here", "on the original", "nowhere", "the original is deleted"))
def test_a_repeated_reject_is_the_word_of_its_author_until_they_take_it_back(taken_back, reviewers, monkeypatch):
    """``verdicts`` rule 11, on the real routes: another person's OK on a photo that repeats a reject disputes it."""
    author, second, base, _ = reviewers
    stand_in(monkeypatch, held_pass)
    first = upload(author, base, ["part.png"])
    assert decide(author, first, terminal(author, first), 1, "NG", 0).status_code == 200
    run = upload(author, base, ["part.png"])
    terminal(author, run)
    assert photo(author, run)["decision"] == "NG"
    answer = decide(second, run, author.get(run).json(), 1, "OK", 1, visibleMs=600)
    assert answer.status_code == 200, answer.text
    row = photo(author, run)
    assert row["decision"] is None and row["needsReview"] and passed(author, run) == 0
    assert (row["disputedDecision"], row["disputedOpinion"]) == ("NG", "OK")   # as on the original photo
    revision = row["decisionRevision"]
    if taken_back == "here":
        assert undo(author, run, author.get(run).json(), revision).status_code == 200
    elif taken_back == "on the original":
        assert undo(author, first, author.get(first).json(), 1).status_code == 200
    elif taken_back == "the original is deleted":
        author.post(first + "/archive").raise_for_status()
        author.delete(first).raise_for_status()
    row = photo(author, run)
    assert row["decision"] is None and passed(author, run) == 0   # taking a reject back passes nothing by itself
    answer = decide(second, run, author.get(run).json(), 1, "OK", row["decisionRevision"], visibleMs=600)
    assert answer.status_code == 200, answer.text
    row = photo(author, run)
    # Taken back only here, the original still rejects the same picture: the pass is a re-check at every exit.
    assert (row["decision"], row.get("recordedVerdict"), row["reasonCode"] == "conflicting_decisions") == {
        "here": ("REVIEW", "OK", True), "on the original": ("OK", None, False)}.get(
            taken_back, (None, None, row["reasonCode"] == "conflicting_decisions")), row
    assert passed(author, run) == int(taken_back == "on the original")   # the total says what the photo says
