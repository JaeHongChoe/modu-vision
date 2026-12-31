"""Sixth reading of the notices: what the repairs of W22 to W27 let through, and the counts of a removal at every place.
Report: docs/rebuild/crosscheck-notices-2026-12-30.md, "Sixth reading"."""
from __future__ import annotations

import contextlib
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import carried, decision_records, project_removal
from backend.tests import test_crosscheck_notices_2026_12_30 as reading
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.assistant_every_tool import BASE
from backend.tests.test_crosscheck_notices_2026_12_30 import Finding, at_rest, session, team  # noqa: F401  (fixtures)
from backend.tests.test_crosscheck_verdict import decide, stored_evaluation_pass, terminal, upload  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_record_recovery_2026_12_23 import spoil
from backend.tests.test_team_server import ORIGIN

COUNTS = "undeliveredCorrections", "secondChecks", "undecided"


def _told(case, photos):
    """The receiver has a pass for every photo of one inspection. ``case.say`` is the next word of the person."""
    case.run = upload(case.api, case.base, [f"part-{n}.png" for n in range(photos)])
    case.summary = terminal(case.api, case.run)
    revisions = dict.fromkeys(range(1, photos + 1), 0)

    def say(photo, word):
        revision = revisions[photo]
        decide(case.api, case.run, case.summary, photo, word, revision, override=revision > 0, visibleMs=600).raise_for_status()
        revisions[photo] += 1
    case.say = say
    for photo in revisions:
        say(photo, "OK")
    for _ in revisions:
        case.receiver.deliver(due=True)
    assert [n["verdict"] for n in case.receiver.sent] == [exits.PASS] * photos
    return case


def _off(case):
    with contextlib.closing(TestClient(case.api.app, base_url=ORIGIN, raise_server_exceptions=False)) as browser:
        browser.headers.update(case.api.headers)
        browser.cookies.update(case.api.cookies)
        return browser.put(case.base + "/decision-webhook", json=dict(url=None)).status_code


def _rejected(case, photos, receiver):
    """These passes are rejects now. ``on``: the receiver did not answer then and answers again."""
    if receiver == "off":
        assert _off(case) == 200
    case.receiver.status = 503
    for photo in photos:
        case.say(photo, "NG")
    assert carried.idle(30)
    case.receiver.status = 204
    return [f"{case.root.name}-{photo}" for photo in photos]


def _every_step(case):
    """Three approvals of what is shown, the step that the refusal names, then two more."""
    said = reading._steps(case)
    if case.root.exists():
        said.append(("notice off", _off(case)))
        said += reading._steps(case, 2)
    return said


# ------------------------------------------------------------------ 1. more corrections than the dialog names

@pytest.mark.parametrize("owed, table", [
    pytest.param(owed, table, marks=[pytest.mark.xfail(raises=Finding, strict=True, reason="W28")] if owed == 6 else [])
    for owed, tables in ((6, ("drift_fill", "outbox", "delivery_attempts", "alert_first_failure")), (5, ("drift_fill", "outbox")))
    for table in tables])
def test_one_damaged_page_with_many_corrections_leaves_a_way_out(at_rest, reviewers, monkeypatch, owed, table):  # noqa: F811
    """The dialog names five decisions at most, and a send that failed is waived only for decisions that it named.
    ``5`` is the control: the same damage with one correction less."""
    case = _told(exits.Case(reviewers, monkeypatch), owed)
    _rejected(case, range(1, owed + 1), "on")
    reading._page(case, table)
    said = _every_step(case)
    if case.root.exists():
        raise Finding(table, said)


@pytest.mark.parametrize("table", ["outbox", "hook", None])
def test_the_dialog_says_that_it_does_not_name_every_correction(at_rest, reviewers, monkeypatch, table, request):  # noqa: F811
    """No receiver is set and all seven decisions can be read. ``None`` is the control: the healthy ledger says 외 2건."""
    if table:
        request.applymarker(pytest.mark.xfail(raises=Finding, strict=True, reason="W29"))
    case = _told(exits.Case(reviewers, monkeypatch), 7)
    owed = _rejected(case, range(1, 8), "off")
    if table:
        reading._page(case, table)
    shown = reading.seen_before(case)
    answer = reading._confirmed(case, shown)
    assert answer.status_code == 200 and not case.root.exists()
    hidden = [key for key in owed if key not in shown["correctionMessage"]]
    if hidden and "외 " not in shown["correctionMessage"]:
        kept = reading.recorded(case)
        assert not set(hidden) & set(kept["correctionIds"]) and kept["undeliveredCorrections"] is None
        raise Finding(table, len(hidden), shown["correctionMessage"])


# ------------------------------------------------------------------ 2. the same or a smaller number, another decision

def _changed_between(case, first, later, look, approve):
    """Every step uses the routes of the product. Returns what ``look`` showed and the status of the approval."""
    _told(case, max(*first, *later))
    names = _rejected(case, first, "off")
    seen, shown = look()
    assert shown["undeliveredCorrections"] == len(first) and shown["correctionIds"] == names[:5]
    for photo in sorted(set(first) - set(later)):
        case.say(photo, "OK")
    for photo in sorted(set(later) - set(first)):
        case.say(photo, "NG")
    assert carried.idle(30)
    assert reading.seen_before(case)["undeliveredCorrections"] == len(later)
    return shown, approve(seen)


SEVEN = (1, 2, 3, 4, 5, 6, 7)
W30 = pytest.mark.xfail(raises=Finding, strict=True, reason="W30")


@pytest.mark.parametrize("first, later, code", [
    ((1, 2), (1, 3), 409), ((1, 2), (3,), 409), ((1, 2), (2,), 409), (SEVEN, (1, 2, 3, 4, 5, 8), 409),
    pytest.param(SEVEN, (1, 2, 3, 4, 5, 6, 8), 409, marks=W30)])
def test_an_approval_of_the_page_covers_the_decisions_of_the_dialog(at_rest, reviewers, monkeypatch, first, later, code):  # noqa: F811
    """A smaller number is refused by another count of the dialog: fewer pictures are held by a reject."""
    case = exits.Case(reviewers, monkeypatch)
    shown, answer = _changed_between(case, first, later, lambda: (reading.seen_before(case),) * 2,
                                     lambda seen: reading._confirmed(case, seen).status_code)
    if answer == 200 and code != 200:
        raise Finding(first, later, shown["correctionMessage"], reading.recorded(case)["correctionMessage"])
    assert answer == code and case.root.exists() == (code != 200)


@pytest.mark.parametrize("later", [(1, 2, 3, 4, 5, 6, 8), (1, 2, 3, 4, 5, 8)])
def test_the_assistant_asks_again_after_any_other_decision(at_rest, session, reviewers, monkeypatch, later):  # noqa: F811
    """The card is bound to the whole ledger and not only to the names."""
    case = exits.Case(reviewers, monkeypatch)

    def look():
        rid, card = reading._card(session, case)
        return (rid, card), card["target"]["removal"]
    _, answer = _changed_between(case, SEVEN, later, look, lambda seen: reading._approve(session, *seen).get("status"))
    assert answer == 412 and case.root.exists()


# ------------------------------------------------------------------ 3. the receiver does not answer and a page is damaged

@pytest.mark.parametrize("table", [
    pytest.param(name, marks=pytest.mark.xfail(raises=Finding, strict=True, reason="W31"))
    for name in ("hook_actor", "alert_first_failure", "input_stopped")])
def test_a_receiver_that_is_gone_can_be_switched_off(at_rest, reviewers, monkeypatch, table):  # noqa: F811
    case = reading._owed_with_receiver(exits.Case(reviewers, monkeypatch))
    case.receiver.status = 503
    reading._page(case, table)
    said = _every_step(case)
    if case.root.exists():
        case.receiver.status = 204   # the control: an answer of the receiver to the next retry is a way out
        with contextlib.suppress(sqlite3.DatabaseError):   # the retry leaves; its receipt can meet the damaged page
            case.receiver.deliver(due=True)
        reading._steps(case)
        assert not case.root.exists()
        raise Finding(table, said)


@pytest.mark.xfail(raises=Finding, strict=True, reason="W32")
def test_the_assistant_names_the_way_out_of_a_failed_send(at_rest, session, reviewers, monkeypatch):  # noqa: F811
    """The page says that the correction could not be sent and that the notice can be switched off, which works here."""
    case = _told(exits.Case(reviewers, monkeypatch), 6)
    _rejected(case, range(1, 7), "on")
    reading._page(case, "decision_revisions")
    rid, card = reading._card(session, case)
    end = reading._approve(session, rid, card)
    page = reading._confirmed(case, reading.seen_before(case))
    assert page.status_code == 409 and "해제" in page.json()["message"] and case.root.exists()
    assert _off(case) == 200
    reading._confirmed(case, reading.seen_before(case)).raise_for_status()
    if "통보를 해제" not in end["text"]:
        raise Finding(end["status"], end["text"])


# ------------------------------------------------------------------ 4. three counts at every place of a removal

@pytest.mark.parametrize("known", [True, False])
def test_the_assistant_tells_the_three_counts_of_the_page(at_rest, session, reviewers, monkeypatch, known):  # noqa: F811
    case = reading.owed_without_receiver(exits.Case(reviewers, monkeypatch))
    reading._one_undecided(case)
    with decision_records.connection(case.receiver.directory) as db:
        at, body = db.execute("select at, body from mes.decisions where id=?", (case.id,)).fetchone()
        row = dict(json.loads(body), decisionId="line-1", source="api", rowId=None, runId=None, verdict=exits.REVIEW,
                   humanVerdict=None, lineSecondCheck=dict(state="pending"))
        db.execute("insert into mes.decisions values(?,?,?)", ("line-1", at, json.dumps(row, ensure_ascii=False)))
    if not known:
        spoil(case.project, case.id)
    page = reading.seen_before(case)
    counts = {key: page[key] for key in COUNTS}
    assert counts == dict.fromkeys(COUNTS, 1 if known else None)
    names = (*COUNTS, "correctionIds", "correctionMessage")
    rid, card = reading._card(session, case)
    assert {key: card["target"]["removal"][key] for key in names} == {key: page[key] for key in names}
    end = reading._approve(session, rid, card)
    assert end["type"] == "final" and not case.root.exists(), end
    assert project_removal.statement_text(page) in end["text"] and page["correctionMessage"] in end["text"]
    events = session[1].get(f"{BASE}/runs/{rid}/events").raise_for_status().json()["events"]
    stored = [e["result"] for e in events if isinstance(e.get("result"), dict) and e["result"].get("deleted") == case.project["id"]]
    assert len(stored) == 1, events
    assert {key: stored[0][key] for key in names} == {key: page[key] for key in names}
    assert {key: reading.recorded(case)[key] for key in names} == {key: page[key] for key in names}


# ------------------------------------------------------------------ 5. the receipt is unreadable, a second table names the decision

@pytest.mark.xfail(raises=Finding, strict=True, reason="W33")
def test_a_correction_that_a_second_table_names_is_named(at_rest, reviewers, monkeypatch):  # noqa: F811
    """``notice_corrections`` keeps the decisions whose told pass no longer stands. The removal reads only ``notice_pass_due``."""
    case = reading.owed_without_receiver(exits.Case(reviewers, monkeypatch))
    reading._page(case, "notice_pass_due")
    with decision_records.preview_connection(case.receiver.directory, as_is=True) as db:
        assert db.execute("select id from mes.notice_corrections").fetchall() == [(case.id,)]
    shown = reading.seen_before(case)
    assert shown["undeliveredCorrections"] is None
    if case.id not in shown["correctionMessage"]:
        raise Finding(shown["correctionMessage"])
