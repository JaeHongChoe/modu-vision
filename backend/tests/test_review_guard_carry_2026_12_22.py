"""A decision that waits for its second person is never carried into a later inspection (guard review G5, G5b).

The five G5 cases and the G5b case come from the second reading of the review guards
(``test_review_claude_guard_2026_12_22.py`` on the review branch), without their strict-xfail marks. Ruling: in the
next inspection the photo is re-check and says only that the earlier decision waits; the carry happens once the
decision is final. Only the final safety condition raises ``UnsafeReview``.
"""
import pytest

from backend.tests.test_api_v2 import png  # noqa: F401
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign, records, require
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, stand_in, terminal, upload
from backend.tests.test_review_pace_2026_12_20 import held_run
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

WAITING = "source_decision_waiting"


def selected_run(app, api, monkeypatch, name, photo="a.png", model=held_pass):
    """One inspected photo in a project whose people already work with a two-person check of every photo.

    The percentage is part of what a decision rests on: changed later, the decision is not repeated at all."""
    stand_in(monkeypatch, model)
    _, base, _ = goodbad(app.state.core, api, name)
    assign(app, api, base)
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    run = upload(api, base, [photo])
    return base, run, terminal(api, run)


def not_told(api, base, verdict):
    """The queue of the person who may be asked: a waiting pass is an ordinary photo there. A reject is everybody's
    verdict and is listed for a second look, without who gave it or when."""
    second = [item for item in api.get(base + "/review").raise_for_status().json()["items"] if item["kind"] == "second"]
    assert len(second) == (verdict == "NG"), second
    for item in second:
        assert item["blind"] and item["confirmsReject"] and not {"decision", "firstReviewer", "at"} & set(item), item


def held_repeat(row):
    """What the ruling asks of the repeat: re-check, nothing repeated, and only the waiting named."""
    return (row["decision"] is None and row["needsReview"] and row["returnedFor"] == WAITING
            and not row.get("decisionSourceRun") and not row.get("previousDecision"))


@pytest.mark.parametrize("path", ["rows", "counts", "csv", "ledger"])
def test_a_repeat_does_not_show_the_hidden_first_verdict(team, monkeypatch, path):
    app, api = team
    api.headers.update(login(api, "admin"))
    base, first, summary = selected_run(app, api, monkeypatch, "같은 사진 재검사")
    decide(api, first, summary, 1, "NG", 0, visibleMs=617).raise_for_status()
    again = upload(api, base, ["a.png"])
    terminal(api, again)
    copied = api.get(again + "/photos").json()["items"][0]
    # The review branch asserted here that the reject was carried (that was the defect it showed). Under the
    # ruling the repeat waits, for every reader.
    assert held_repeat(copied), copied
    api.headers.update(login(api, "member"))
    not_told(api, base, "NG")
    if path == "rows":
        row = api.get(again + "/photos").json()["items"][0]
        require(row["decision"] != "NG", (row["decision"], row.get("reviewer")))
        require((row.get("previousDecision") or {}).get("decision") != "NG", row.get("previousDecision"))
    elif path == "counts":
        counts = api.get(again).json()["counts"]
        require(not counts.get("NG"), counts)
    elif path == "csv":
        row, = records(api.get(again + "/results.csv"))
        require("불합격" not in (row["수정 판정"], row["현재 판정"]), row["현재 판정"])
    else:
        row = next(r for r in api.get(base + "/decisions").json()["items"]
                   if r["decisionId"].startswith(again.rsplit("/", 1)[1]))
        require(row["verdict"] != "불합격", (row["verdict"], row.get("carriedDecision")))


def test_a_returned_photo_does_not_name_the_hidden_first_verdict(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, first, summary, rows = held_run(app.state.core, api, monkeypatch, "기준이 바뀐 재검사", ["a.png"])
    assign(app, api, base)
    # The percentage changes after the first inspection: the next one asks for a new look and says why.
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    decide(api, first, summary, rows["a.png"]["id"], "NG", 0, visibleMs=617).raise_for_status()
    again = upload(api, base, ["a.png"])
    terminal(api, again)
    api.headers.update(login(api, "member"))
    not_told(api, base, "NG")
    row = api.get(again + "/photos").json()["items"][0]
    # The photo is an ordinary re-check: that an earlier decision waits is not said either (R308). A manager reads it.
    assert row["decision"] is None and row["verdict"] == "REVIEW" and not row["needsReview"], row
    require((row["previousDecision"] or {}).get("decision") != "NG", row["previousDecision"])
    assert row["returnedFor"] != WAITING, row
    api.headers.update(login(api, "admin"))
    assert api.get(again + "/photos").json()["items"][0]["returnedFor"] == WAITING


def test_an_unconfirmed_pass_is_not_repeated_as_final(team, monkeypatch):
    app, api = team
    api.headers.update(login(api, "admin"))
    base, first, summary = selected_run(app, api, monkeypatch, "대기 중 합격 반복")
    decide(api, first, summary, 1, "OK", 0, visibleMs=617).raise_for_status()
    assert api.get(first).json()["secondChecks"]["pending"] == 1
    again = upload(api, base, ["a.png"])
    terminal(api, again)
    status = api.get(again).json()
    waiting = (status.get("secondChecks") or {}).get("pending", 0)
    require(not status["counts"].get("OK") or waiting, (status["counts"], status.get("secondChecks")))
    row = api.get(again + "/photos").json()["items"][0]
    require(held_repeat(row), row)


@pytest.mark.parametrize("between", [False, True], ids=["direct", "after-a-held-repeat"])
@pytest.mark.parametrize("verdict", ["OK", "NG"])
def test_the_decision_is_carried_once_the_second_person_agreed(team, monkeypatch, verdict, between):
    app, api = team
    api.headers.update(login(api, "admin"))
    base, first, summary = selected_run(app, api, monkeypatch, f"확인 뒤 이어받기 {verdict} {between}")
    decide(api, first, summary, 1, verdict, 0, visibleMs=617).raise_for_status()
    if between:
        waited = upload(api, base, ["a.png"])
        terminal(api, waited)
        assert held_repeat(api.get(waited + "/photos").json()["items"][0])
    api.headers.update(login(api, "member"))
    # An inspector is not told that somebody decided: their ordinary answer is the second opinion (G7).
    not_told(api, base, verdict)
    # With the number that they read: that of a photo nobody decided, where a pass waits (R195).
    number = api.get(first + "/photos").json()["items"][0]["decisionRevision"]
    assert number == (0 if verdict == "OK" else 1)
    decide(api, first, summary, 1, verdict, number, visibleMs=700).raise_for_status()
    api.headers.update(login(api, "admin"))
    assert api.get(first).json()["secondChecks"].get("pending", 0) == 0
    later = upload(api, base, ["a.png"])
    terminal(api, later)
    row = api.get(later + "/photos").json()["items"][0]
    if verdict == "OK":
        # C1 (round 6; adjusted by the worker): no pass is carried, also once agreed. The later inspection has its
        # own verdict (a held model pass: it waits for a person) and names no source.
        assert row["decision"] is None and row["decisionSourceRun"] is None and not row.get("previousDecision"), row
    elif not between:
        assert row["decision"] == verdict and row["decisionSourceRun"] == first.rsplit("/", 1)[1], row
        return
    else:
        # The repeat made while the decision waited is still open, and an open hold follows the photo into later
        # inspections until a person decides it. Those now name the decision, which is no longer hidden.
        assert row["decision"] is None and row["needsReview"], row
        assert (row["previousDecision"] or {}).get("decision") == verdict, row
    if not between:
        return
    kept = api.get(waited + "/photos").json()["items"][0]
    assert kept["decision"] is None and kept["needsReview"], kept
