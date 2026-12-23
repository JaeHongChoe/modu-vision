"""What was on the screen when a photo was confirmed: stored with the action, read in the record, and without effect."""
from __future__ import annotations

import json

import pytest

from backend.api.v2 import decision_records, store
from backend.tests.photo_shown import look
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_crosscheck_verdict import decide, stored_evaluation_pass, terminal, upload  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_record_recovery_2026_12_23 import _restart, receipt
from backend.tests.test_second_opinion_in_review_2026_12_23 import LIST, REVIEW, waiting  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_verdict_enumeration import _copy, _put_back

SEEN = dict(fittedScale=0.19, scale=4.02, largestScale=4.02, neededScale=4, shareSeenAtNeededScale=0.03,
            shareSeenAtScale=0.03, passWithoutEnlargement=False, originalNotSeen=None, overlayOn=True, adjusted=False,
            reasons=["part"], betweenPressesMs=1830, windowWidth=1366, windowHeight=768, devicePixelRatio=1.25)


def press(api, run, verdict, seen, pid=1, revision=0):
    """As ``decide``, which has a word of its own named ``seen``."""
    policy = terminal(api, run)["policyRevision"]   # the photos exist once the inspection has ended
    look(api, run, pid)
    return api.post(f"{run}/photos/{pid}/decision", json=dict(
        decision=verdict, revision=revision, policyRevision=policy, visibleMs=700,
        override=revision > 0, seen=seen))


def history(api, base, run, pid=1):
    return ledger(api, base)[f"{run_id(run)}-{pid}"]["overrideHistory"]


@pytest.mark.parametrize("verdict", ["OK", "NG"])
def test_the_record_holds_exactly_what_was_sent(reviewers, verdict):  # noqa: F811
    api, _, base, _ = reviewers
    run = upload(api, base, ["part.png"])
    press(api, run, verdict, SEEN).raise_for_status()
    entry, = history(api, base, run)
    assert entry["seen"] == SEEN and entry["visibleMs"] == 700
    # A key that was not sent is not added; a decision without the values has none.
    press(api, run, "NG", dict(scale=1.5), revision=photo(api, run)["decisionRevision"]).raise_for_status()
    assert history(api, base, run)[-1]["seen"] == dict(scale=1.5)
    decide(api, run, terminal(api, run), 1, "NG", photo(api, run)["decisionRevision"], override=True).raise_for_status()
    assert "seen" not in history(api, base, run)[-1]


def test_no_value_changes_a_verdict(reviewers):  # noqa: F811
    api, _, base, _ = reviewers
    run = upload(api, base, ["a.png", "b.png", "c.png"])
    worst = dict(SEEN, passWithoutEnlargement=True, shareSeenAtNeededScale=0, originalNotSeen="not-loaded", reasons=[])
    for pid, seen in ((1, SEEN), (2, worst), (3, None)):
        press(api, run, "OK", seen, pid).raise_for_status()
    rows = [photo(api, run, pid) for pid in (1, 2, 3)]
    assert len({(row["decision"], row["verdict"], row.get("reasonCode")) for row in rows}) == 1, rows
    assert "seen" not in rows[0]   # it is read in the record, not in the list of photos


@pytest.mark.parametrize("wrong", [
    dict(unknown=1), dict(scale=0), dict(scale=-1), dict(scale=1e9), dict(scale="big"), dict(shareSeenAtNeededScale=1.2),
    dict(originalNotSeen="other"), dict(reasons=["part"] * 9), dict(reasons=["<b>"]), dict(reasons=["x" * 41]),
    dict(betweenPressesMs=-1), dict(windowWidth=10**6), dict(devicePixelRatio=0), [], "text"])
def test_anything_else_is_refused_and_nothing_is_recorded(reviewers, wrong):  # noqa: F811
    api, _, base, _ = reviewers
    run = upload(api, base, ["part.png"])
    refused = press(api, run, "OK", dict(SEEN, **wrong) if isinstance(wrong, dict) else wrong)
    assert refused.status_code == 422, refused.text
    assert photo(api, run)["decision"] is None


def test_the_second_persons_values_are_kept_and_the_first_persons_are_not_told(waiting):  # noqa: F811
    second = dict(SEEN, scale=1, reasons=[])
    waiting.make("manager")   # who is told in the list that a pass waits
    for pid, word in ((LIST, "OK"), (REVIEW, "NG")):
        look(waiting.other, waiting.run, pid)
        if pid == LIST:
            for step in (dict(action="claim"), dict(action="decide", verdict=word, visibleMs=600, seen=second)):
                waiting.act(waiting.other, waiting.key(pid), **step).raise_for_status()
        else:
            press(waiting.other, waiting.run, word, second, pid, 1).raise_for_status()
    kept = store.metadata(waiting.project)[0]["reviewResults"]
    assert kept[waiting.key(LIST)]["seen"] == second and kept[waiting.key(LIST)]["visibleMs"] == 600
    # A reject in the review is a verdict of its own, in the record of the photo.
    assert history(waiting.api, waiting.base, waiting.run, REVIEW)[-1]["seen"] == second


def test_a_record_that_is_read_blind_has_no_values(waiting):  # noqa: F811
    first = upload(waiting.api, waiting.base, ["first.png"])
    press(waiting.api, first, "OK", SEEN).raise_for_status()
    told = json.dumps(waiting.other.get(waiting.base + "/decisions").raise_for_status().json())
    assert "betweenPressesMs" not in told and "visibleMs" not in told
    assert history(waiting.api, waiting.base, first)[0]["seen"] == SEEN


def test_a_settlement_of_a_manager_keeps_its_values(waiting):  # noqa: F811
    waiting.in_the_review("NG").raise_for_status()
    summary = terminal(waiting.api, waiting.run)
    row = photo(waiting.api, waiting.run, REVIEW)
    look(waiting.api, waiting.run, REVIEW)
    answer = waiting.api.post(f"{waiting.run}/photos/{REVIEW}/settlement", json=dict(
        decision="NG", reason="두 의견을 비교했습니다.", revision=row["decisionRevision"],
        policyRevision=summary["policyRevision"], visibleMs=900, seen=SEEN))
    assert answer.status_code == 200, answer.text
    assert history(waiting.api, waiting.base, waiting.run, REVIEW)[-1]["seen"] == SEEN


def test_a_recovered_record_keeps_the_values(reviewers):  # noqa: F811
    api, _, base, project = reviewers
    run = upload(api, base, ["part.png"])
    terminal(api, run)
    older = _copy(receipt(project, run))
    press(api, run, "OK", SEEN).raise_for_status()
    _put_back(older, receipt(project, run))
    _restart(project)
    photo(api, run)
    entries = [entry for entry in history(api, base, run) if entry.get("seen")]
    assert entries and entries[0]["seen"] == SEEN
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("select count(*) from mes.decisions").fetchone()[0] == 1
