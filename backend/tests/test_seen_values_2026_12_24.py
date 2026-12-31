"""What was on the screen when a photo was confirmed: stored with the action, read in the record, and without effect."""
from __future__ import annotations

import json

from fastapi import HTTPException
import pytest

from backend.api.v2 import decision_records, seen_values, store
from backend.assistant.runtime import approval_target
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


WRONG = [
    dict(unknown=1), dict(scale=0), dict(scale=-1), dict(scale=1e9), dict(neededScale=120_000), dict(scale="big"),
    dict(shareSeenAtNeededScale=1.2), dict(originalNotSeen="other"), dict(reasons=["part"] * 9), dict(reasons=["<b>"]),
    dict(reasons=["x" * 41]), dict(betweenPressesMs=-1), dict(betweenPressesMs=86_400_001), dict(windowWidth=10**6),
    dict(devicePixelRatio=0), [], "text"]


def misfit(wrong):
    return dict(SEEN, **wrong) if isinstance(wrong, dict) else wrong


@pytest.mark.parametrize("wrong", WRONG)
def test_values_that_do_not_fit_are_dropped_and_the_decision_is_stored(reviewers, caplog, wrong):  # noqa: F811
    api, _, base, _ = reviewers
    run = upload(api, base, ["a.png", "b.png"])
    for pid, verdict in ((1, "NG"), (2, "OK")):
        terminal(api, run)
        caplog.clear()
        press(api, run, verdict, misfit(wrong), pid).raise_for_status()
        entry, = history(api, base, run, pid)
        assert (entry["decision"], entry["visibleMs"]) == (verdict, 700) and "seen" not in entry
        # The log says that it happened, once, and nothing of what was sent.
        line, = [row for row in caplog.records if row.name == seen_values.__name__]
        assert line.getMessage() == "The values of the screen did not fit; the decision is taken without them"
        assert not line.args and not line.exc_info


@pytest.mark.parametrize("word", ["OK", "NG"])
def test_a_second_check_is_stored_without_values_that_do_not_fit(waiting, word):  # noqa: F811
    # An agreement keeps null for whatever was not sent; the record of a reject has no such key.
    waiting.make("manager")
    look(waiting.other, waiting.run, LIST)
    for step in (dict(action="claim"),
                 dict(action="decide", verdict=word, visibleMs=600, seen=misfit(dict(neededScale=120_000)))):
        waiting.act(waiting.other, waiting.key(LIST), **step).raise_for_status()
    row = photo(waiting.api, waiting.run, LIST)
    if word == "OK":
        kept = store.metadata(waiting.project)[0]["reviewResults"][waiting.key(LIST)]
        assert row["secondCheck"] == "agreed" and kept["visibleMs"] == 600 and kept["seen"] is None
    else:
        entry = history(waiting.api, waiting.base, waiting.run, LIST)[-1]
        assert row["verdict"] == "REVIEW" and entry["visibleMs"] == 600 and "seen" not in entry


@pytest.mark.parametrize("word", ["OK", "NG"])
def test_a_second_check_in_the_review_is_stored_without_values_that_do_not_fit(waiting, word):  # noqa: F811
    press(waiting.other, waiting.run, word, misfit(dict(betweenPressesMs=86_400_001)), REVIEW,
          photo(waiting.other, waiting.run, REVIEW)["decisionRevision"]).raise_for_status()
    if word == "OK":
        kept = store.metadata(waiting.project)[0]["reviewResults"][waiting.key(REVIEW)]
        assert kept["visibleMs"] == 700 and kept["seen"] is None
    else:
        entry = history(waiting.api, waiting.base, waiting.run, REVIEW)[-1]
        assert entry["visibleMs"] == 700 and "seen" not in entry


@pytest.mark.parametrize("seen", [SEEN, dict(neededScale=120_000), None])
@pytest.mark.parametrize("verdict", ["OK", "NG"])
def test_a_request_of_the_assistant_that_names_the_values_is_refused(verdict, seen):
    with pytest.raises(HTTPException) as refused:
        approval_target("review_inspection", dict(
            project_id="p", jid="b" * 32, pid=1, body=dict(decision=verdict, seen=seen)))
    assert refused.value.status_code == 422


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


@pytest.mark.parametrize("decision", ["OK", "NG"])
@pytest.mark.parametrize("sent,kept", [(SEEN, SEEN), (dict(SEEN, neededScale=120_000), None)])
def test_a_settlement_of_a_manager_keeps_the_values_that_fit(waiting, decision, sent, kept):  # noqa: F811
    waiting.in_the_review("NG").raise_for_status()
    summary = terminal(waiting.api, waiting.run)
    row = photo(waiting.api, waiting.run, REVIEW)
    look(waiting.api, waiting.run, REVIEW)
    answer = waiting.api.post(f"{waiting.run}/photos/{REVIEW}/settlement", json=dict(
        decision=decision, reason="두 의견을 비교했습니다.", revision=row["decisionRevision"],
        policyRevision=summary["policyRevision"], visibleMs=900, seen=sent))
    assert answer.status_code == 200, answer.text
    entry = history(waiting.api, waiting.base, waiting.run, REVIEW)[-1]
    assert entry["visibleMs"] == 900 and entry.get("seen") == kept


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


def test_what_an_update_left_on_the_server_is_told_to_its_managers(reviewers, monkeypatch):  # noqa: F811
    """As on the page. An inspector reads that the disk is nearly full, and nothing of the folders on the server."""
    from backend.api.v2 import operations_status, upgrade_space

    api, other, base, _ = reviewers
    left = "되돌린 업데이트가 남긴 폴더 2개"
    monkeypatch.setattr(operations_status, "storage_issues", lambda *_, **__: ["low_disk_space"])
    monkeypatch.setattr(upgrade_space, "notice", lambda *_: left)
    told = [client.get(base + "/operations-status").raise_for_status().json() for client in (api, other)]
    assert [one["storageIssues"] for one in told] == [["low_disk_space"]] * 2
    assert [one.get("afterUpgrade") for one in told] == [left, None]


def test_original_still_arriving():
    data = dict(SEEN, originalNotSeen="loading", reasons=["original"])
    assert seen_values.Seen.model_validate(data).model_dump() == data


def test_daily_and_report_count_only_the_current_pass_of_each_photo(reviewers):  # noqa: F811
    from backend.tests.test_api_v2_reports import files

    api, _, base, _ = reviewers
    run = upload(api, base, ["a.png", "b.png", "c.png", "d.png", "e.png"])
    small = dict(SEEN, passWithoutEnlargement=True, shareSeenAtNeededScale=0, scale=.19, largestScale=.19)
    for pid, seen in enumerate((small, dict(neededScale=None), None, SEEN, small), 1):
        press(api, run, "OK", seen, pid).raise_for_status()
    press(api, run, "NG", small, 5, photo(api, run, 5)["decisionRevision"]).raise_for_status()
    seen = [history(api, base, run, pid)[-1].get("seen") or {} for pid in range(1, 6)
            if photo(api, run, pid)["decision"] == "OK"]
    assert len(seen) == 4
    assert sum(item.get("passWithoutEnlargement") is True for item in seen) == 1
    assert sum(item.get("neededScale") is None for item in seen) == 2
    day = api.get(base + "/operation-day").json()
    summary = api.get(base + "/decision-summary", params={k: day[k] for k in ("start", "end")}).raise_for_status().json()
    assert summary["humanPasses"] == dict(withoutEnlargement=1, unknownScale=2)
    html, _, sheets = files(api, api.post(run + "/reports"))
    for text in (html, sheets):
        assert text.count("사람이 준 합격") == 1
        assert "확대 없이 합격 1장 · 필요한 배율을 알 수 없음 2장" in text
    assert seen_values.PassViews().lines() == []
    assert seen_values.PassViews(unknownScale=1).lines() == ["필요한 배율을 알 수 없음 1장"]
