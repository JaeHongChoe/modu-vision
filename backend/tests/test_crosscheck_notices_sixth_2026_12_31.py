"""Sixth reading of the notices: what the repairs of W22 to W27 let through, and the counts of a removal at every place.
From part 6 on the seventh reading: what the repairs of W28 to W33 let through. From part 9 on the eighth: W37 to W46.
Report: docs/rebuild/crosscheck-notices-2026-12-30.md, "Sixth reading", "Seventh reading" and "Eighth reading"."""
from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import carried, decision_records, operation_trends, project_removal, store
from backend.tests import test_crosscheck_notices_2026_12_30 as reading
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.assistant_every_tool import BASE
from backend.tests.test_crosscheck_notices_2026_12_30 import Finding, at_rest, session, team  # noqa: F401  (fixtures)
from backend.tests.test_crosscheck_verdict import decide, png, stored_evaluation_pass, terminal, upload  # noqa: F401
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
    pytest.param(owed, table)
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


@pytest.mark.parametrize("table", ["drift_fill", "outbox", "delivery_attempts", "alert_first_failure"])
def test_six_named_corrections_need_no_switch_off(at_rest, reviewers, monkeypatch, table):  # noqa: F811
    """The case above also ends when the notice is switched off, which works since the repair of W31. This one asks only
    whether the failed send is compared with every decision of the dialog."""
    case = _told(exits.Case(reviewers, monkeypatch), 6)
    owed = _rejected(case, range(1, 7), "on")
    reading._page(case, table)
    assert reading.seen_before(case)["allCorrectionIds"] == owed
    said = reading._steps(case)
    assert not case.root.exists(), said


@pytest.mark.parametrize("table", ["outbox", "hook", None])
def test_the_dialog_says_that_it_does_not_name_every_correction(at_rest, reviewers, monkeypatch, table, request):  # noqa: F811
    """No receiver is set and all seven decisions can be read. ``None`` is the control: the healthy ledger says 외 2건."""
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


@pytest.mark.parametrize("first, later, code", [
    ((1, 2), (1, 3), 409), ((1, 2), (3,), 409), ((1, 2), (2,), 409), (SEVEN, (1, 2, 3, 4, 5, 8), 409),
    pytest.param(SEVEN, (1, 2, 3, 4, 5, 6, 8), 409)])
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
    pytest.param(name)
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


# ------------------------------------------------------------------ 6. seventh reading: one leaf of the decisions is unreadable

def _finding(number):
    return pytest.mark.xfail(raises=Finding, strict=True, reason=number)


def _leaf(case):
    """The first leaf page of the stored decisions as a failed disk leaves it. The page above it and every other leaf can
    be read, so the project goes on inspecting."""
    file = case.receiver.directory / decision_records.FILE
    with contextlib.closing(sqlite3.connect(file)) as db:
        db.execute("pragma wal_checkpoint(truncate)")
        size, = db.execute("pragma page_size").fetchone()
        root, = db.execute("select rootpage from sqlite_master where type='table' and name='decisions'").fetchone()
    data = file.read_bytes()
    page = data[(root - 1) * size:root * size]
    assert page[0] == 5, "the decisions fit on one page"
    cell = int.from_bytes(page[12:14], "big")
    child = int.from_bytes(page[cell:cell + 4], "big")
    for end in ("-wal", "-shm"):
        file.with_name(file.name + end).unlink(missing_ok=True)
    with open(file, "r+b") as stream:
        stream.seek((child - 1) * size)
        stream.write(b"\xee" * size)
    decision_records.forget(case.receiver.directory)


def _more_photos(case, count):
    """Another inspection of the same project. Returns what tells the receiver one more pass."""
    files = [("files", (f"next-{n}.png", png(dot=60 + n), "image/png")) for n in range(count)]
    sent = case.api.post(case.base + "/models/model/inspections/upload", files=files).raise_for_status().json()
    run = case.base + "/inspections/" + sent["id"]
    summary = terminal(case.api, run)

    def told(photo):
        decide(case.api, run, summary, photo, "OK", 0, visibleMs=600).raise_for_status()
        for _ in range(count + 1):   # the re-checks of the other photos leave as well
            case.receiver.deliver(due=True)
        assert (f"{sent['id']}-{photo}", exits.PASS) in [(n["decisionId"], n["verdict"]) for n in case.receiver.sent]
    return told


@pytest.mark.parametrize("damaged", [False, pytest.param(True)])
def test_a_project_that_goes_on_inspecting_can_be_deleted(at_rest, reviewers, monkeypatch, damaged):  # noqa: F811
    """One more pass is told between each dialog and its approval, as on a running line. No correction is owed."""
    case = _told(exits.Case(reviewers, monkeypatch), 9)
    tell = _more_photos(case, 4)
    if damaged:
        _leaf(case)
    said = []
    for photo in range(1, 5):
        shown = reading.seen_before(case)
        tell(photo)
        answer = reading._confirmed(case, shown)
        if answer.status_code == 200:
            return
        said.append((answer.json()["code"], answer.json()["message"]))
    assert reading._steps(case, 1) == [] and not case.root.exists()   # the way out: nothing is told in between
    raise Finding(said)


@pytest.mark.parametrize("damaged", [False, pytest.param(True)])
def test_a_pass_that_stands_is_not_named_as_a_correction(at_rest, reviewers, monkeypatch, damaged):  # noqa: F811
    """The receiver has nine passes and all nine stand. The list is titled 확인된 정정 통보의 판정 번호 전체."""
    case = _told(exits.Case(reviewers, monkeypatch), 9)
    if damaged:
        _leaf(case)
    shown = reading.seen_before(case)
    named = shown.get("allCorrectionIds") or shown["correctionIds"]
    standing = []
    with decision_records.preview_connection(case.receiver.directory, as_is=True) as db:
        for key in named:
            with contextlib.suppress(sqlite3.DatabaseError):
                body, = db.execute("select body from mes.decisions where id=?", (key,)).fetchone()
                if json.loads(body)["verdict"] == exits.PASS:
                    standing.append(key)
    if standing:
        raise Finding(len(standing), len(named), shown["correctionMessage"])


# ------------------------------------------------------------------ 7. the second way to disconnect

def _settings(case, **body):
    """The notice settings as the browser asks for them and changes them."""
    with contextlib.closing(TestClient(case.api.app, base_url=ORIGIN, raise_server_exceptions=False)) as browser:
        browser.headers.update(case.api.headers)
        browser.cookies.update(case.api.cookies)
        path = case.base + "/decision-webhook"
        state = browser.get(path)
        if not body:
            return state
        revisions = {name: state.headers[name] for name in (decision_records.HOOK_REVISION, decision_records.QUEUE_REVISION)}
        return browser.put(path, json=body, headers=revisions)


@pytest.mark.parametrize("table", [None, *(pytest.param(name)
                                           for name in ("hook_actor", "alert_first_failure", "input_stopped"))])
def test_nothing_waits_for_a_receiver_that_was_switched_off(at_rest, reviewers, monkeypatch, table):  # noqa: F811
    """The settings then say of each waiting notice that it is an operating alert and goes to the next address."""
    case = reading._owed_with_receiver(exits.Case(reviewers, monkeypatch))
    if table:
        reading._page(case, table)
    assert _settings(case, url=None).status_code == 200
    state = _settings(case).raise_for_status().json()
    assert not state["enabled"]
    before = len(case.receiver.sent)
    again = _settings(case, url="https://example.com/next").status_code
    with contextlib.suppress(sqlite3.DatabaseError):
        case.receiver.deliver(due=True)
    late = case.receiver.sent[before:]
    assert again == (503 if table else 200) and (late == [] if table else [n["verdict"] for n in late] in ([], [exits.REJECT]))
    if state["pendingCount"]:
        raise Finding(table, state["pendingCount"])


@pytest.mark.parametrize("table", ["hook_actor", "input_stopped"])
def test_a_restore_that_waits_is_not_called_unreadable(at_rest, reviewers, monkeypatch, table):  # noqa: F811
    """The settings can be read and say that the address has to be entered again. What cannot be read is another page."""
    case = reading._owed_with_receiver(exits.Case(reviewers, monkeypatch))
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("update mes.hook set url=null,secret=null")   # as ``team_restore`` leaves it
    reading._page(case, table)
    state = _settings(case).raise_for_status().json()
    assert state["reentryRequired"]
    answer = _settings(case, url=None)
    assert answer.status_code == 409 and answer.json()["code"] == "webhook_unreadable"
    reading._confirmed(case, reading.seen_before(case)).raise_for_status()   # the first step of the sentence leads on
    if "통보 설정을 읽을 수 없어" in answer.json()["message"]:
        raise Finding(answer.json()["message"])


@pytest.mark.parametrize("table", [None, pytest.param("failed_alerts")])
def test_the_settings_page_can_switch_off_a_receiver_that_is_gone(at_rest, reviewers, monkeypatch, table):  # noqa: F811
    """The refusal names the settings. The page offers the switch only after it has read them; a bare request works."""
    case = reading._owed_with_receiver(exits.Case(reviewers, monkeypatch))
    case.receiver.status = 503
    if table:
        reading._page(case, table)
    assert {code for _, code in reading._steps(case)} == {"corrections_pending"}
    state = _settings(case)
    if state.status_code == 200:
        assert _settings(case, url=None).status_code == 200
    else:
        assert _off(case) == 200
    assert reading._steps(case, 1) == [] and not case.root.exists()
    if state.status_code != 200:
        raise Finding(table, state.status_code, state.json()["message"])


@pytest.mark.parametrize("tables", [("decision_revisions",), pytest.param(("decision_revisions", "hook_revision"))])
def test_the_two_refusals_do_not_send_the_person_in_a_circle(at_rest, reviewers, monkeypatch, tables):  # noqa: F811
    """The receiver answers and the dialog names the correction. The deletion names the settings, the settings the deletion."""
    case = reading._owed_with_receiver(exits.Case(reviewers, monkeypatch))
    for table in tables:
        reading._page(case, table)
    assert case.id in reading.seen_before(case)["correctionIds"]
    said = _every_step(case)
    if case.root.exists():
        raise Finding(said)


# ------------------------------------------------------------------ 8. what another person meets during a deletion

def test_a_save_during_a_deletion_learns_of_the_deletion(at_rest, reviewers, monkeypatch):  # noqa: F811
    """The save waits for the project as it does during both scans of a large ledger, and nothing of it is stored."""
    case = _told(exits.Case(reviewers, monkeypatch), 2)
    shown = reading.seen_before(case)
    answers, inside, settle = [], threading.Event(), decision_records.settle_removal

    def save():
        with contextlib.closing(TestClient(case.api.app, base_url=ORIGIN, raise_server_exceptions=False)) as browser:
            browser.headers.update(case.api.headers)
            browser.cookies.update(case.api.cookies)
            inside.set()
            answers.append(decide(browser, case.run, case.summary, 2, "NG", 1, override=True))
    waiting = threading.Thread(target=save)

    def during(*given, **named):
        waiting.start()
        assert inside.wait(30)
        waiting.join(2)
        assert waiting.is_alive(), "the save did not wait"
        return settle(*given, **named)
    monkeypatch.setattr(decision_records, "settle_removal", during)
    assert reading._confirmed(case, shown).status_code == 200
    waiting.join(60)
    answer, = answers
    assert answer.status_code >= 400
    if answer.status_code != 404:
        raise Finding(answer.status_code, answer.json()["message"])


def test_only_a_request_without_any_number_needs_no_set(at_rest, reviewers, monkeypatch):  # noqa: F811
    """Seven corrections are owed. Whoever sends a number of the dialog sends the set too. A client that sends nothing has
    seen nothing; its answer and the record name all seven."""
    from backend.tests.test_removal_correction_set import _many

    case = exits.Case(reviewers, monkeypatch)
    names = _many(case, 7)
    seen = reading.seen_before(case)
    holds = {key: value for key, value in seen["holds"].items() if key != "correctionSet"}
    count, ids = json.dumps(7), json.dumps(seen["correctionIds"])
    page = dict(expectedName=seen["name"], expectedPhotos=seen["photos"], expectedExcluded=seen["excluded"], expectedModels=seen["models"])
    both = dict(expectedUndeliveredCorrections=count, expectedCorrectionIds=ids)
    for request in (page, dict(page, **both), dict(page, **both, expectedHolds=json.dumps(holds)),
                    dict(page, **both, expectedHolds=json.dumps(dict(holds, correctionSet=None))),
                    dict(expectedUndeliveredCorrections=count), dict(expectedCorrectionIds=ids),
                    dict(expectedHolds=json.dumps(seen["holds"])), dict(both, expectedHolds="{")):
        assert reading.approved(case, **request).status_code == 409, request
    assert reading.approved(case).raise_for_status().json()["removed"]["correctionIds"] == names
    assert reading.recorded(case)["correctionIds"] == names


# ------------------------------------------------------------------ 9. eighth reading: the decisions that cannot be verified

def _index(case, name):
    """The root page of one index as a failed disk leaves it. Its table and every other page can be read."""
    file = case.receiver.directory / decision_records.FILE
    with contextlib.closing(sqlite3.connect(file)) as db:
        db.execute("pragma wal_checkpoint(truncate)")
        size, = db.execute("pragma page_size").fetchone()
        page, = db.execute("select rootpage from sqlite_master where type='index' and name=?", (name,)).fetchone()
    for end in ("-wal", "-shm"):
        file.with_name(file.name + end).unlink(missing_ok=True)
    with open(file, "r+b") as stream:
        stream.seek((page - 1) * size)
        stream.write(b"\xee" * size)
    decision_records.forget(case.receiver.directory)


def _rebuilt(case):
    """One byte of the stored decision was damaged. The comparison kept its text and wrote the row again."""
    spoil(case.project, case.id)
    operation_trends._fill_step(case.receiver.directory.parent, threading.Event(), {})
    carried.require_ready(case.project)
    with decision_records.connection(case.receiver.directory) as db:
        assert db.execute("select id from mes.damaged_decisions where restored is not null").fetchall() == [(case.id,)]


@pytest.mark.parametrize("receiver", ["off", "on"])
@pytest.mark.parametrize("damaged", [False, pytest.param(True, marks=_finding("W47"))])
def test_a_told_pass_that_cannot_be_verified_keeps_its_number(at_rest, reviewers, monkeypatch, damaged, receiver):  # noqa: F811
    """The receiver has a pass, and the decision was written again after a damage: the dialog names it as one that could
    not be verified. ``damaged``: the index that says so cannot be read. The number is still known and is left out."""
    case = exits.Case(reviewers, monkeypatch).by_person()
    assert exits.notice(case) == exits.PASS
    if receiver == "off":
        assert _off(case) == 200
    _rebuilt(case)
    assert case.id in reading.seen_before(case)["correctionMessage"]
    if damaged:
        _index(case, "sqlite_autoindex_damaged_decisions_1")
    shown = reading.seen_before(case)
    assert reading._confirmed(case, shown).status_code == 200 and not case.root.exists()
    kept = reading.recorded(case)
    for said in (shown, kept):
        assert said["undeliveredCorrections"] is None
        if case.id not in said["correctionIds"] + said.get("unverifiedDecisionIds", []):
            raise Finding(shown["correctionMessage"], kept)


@pytest.mark.parametrize("rebuilt", [False, pytest.param(True, marks=_finding("W48"))])
def test_a_reject_that_can_be_read_is_handed_over_as_a_correction(at_rest, reviewers, monkeypatch, rebuilt):  # noqa: F811
    """The receiver has a pass and a person rejected the photo. The row was damaged once and is whole again: every list
    says 불합격, and the dialog says that the record cannot be read and that nobody knows whether the pass is wrong."""
    case = reading.owed_without_receiver(exits.Case(reviewers, monkeypatch))
    if rebuilt:
        _rebuilt(case)
    with decision_records.connection(case.receiver.directory) as db:
        assert json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])["verdict"] == exits.REJECT
    shown = reading.seen_before(case)
    assert case.id in shown["correctionMessage"]
    if "변경된 판정을 수신처에 직접 알려 주십시오." not in shown["correctionMessage"]:
        raise Finding(shown["correctionIds"], shown["correctionMessage"])


# ------------------------------------------------------------------ 10. the preview without the project's lock

def _during(case, monkeypatch, where, name, act):
    """The answer of the dialog when ``act`` happens in the middle of its reading, which stops where ``name`` begins."""
    opened, go, real, met = threading.Event(), threading.Event(), getattr(where, name), []

    def held(*given, **named):
        met.append(threading.current_thread())
        if len(met) == 1:
            opened.set()
            assert go.wait(60)
        return real(*given, **named)
    monkeypatch.setattr(where, name, held)
    answers = []

    def look():
        with contextlib.closing(TestClient(case.api.app, base_url=ORIGIN, raise_server_exceptions=False)) as browser:
            browser.headers.update(case.api.headers)
            browser.cookies.update(case.api.cookies)
            answers.append(browser.get(case.base + "/removal-holds?includeProject=true"))
    looking = threading.Thread(target=look)
    looking.start()
    try:
        assert opened.wait(30)
        act()
    finally:
        go.set()
        looking.join(60)
    return answers[0]


@pytest.mark.parametrize("receiver, words, code", [
    ("off", ("NG",), 409),        # a correction that the dialog did not name
    ("off", ("NG", "OK"), 200),   # the pass of the receiver stands again
    ("on", ("NG",), 200),         # the deletion itself sends the reject
])
def test_a_decision_during_the_preview(at_rest, reviewers, monkeypatch, receiver, words, code):  # noqa: F811
    """The rows are read, the work is not counted yet, and a person decides."""
    case = _told(exits.Case(reviewers, monkeypatch), 2)
    if receiver == "off":
        assert _off(case) == 200
    seen = _during(case, monkeypatch, project_removal, "_open_work", lambda: [case.say(1, word) for word in words]).raise_for_status().json()
    assert seen["undeliveredCorrections"] == 0 and seen["correctionIds"] == []
    answer = reading._confirmed(case, seen)
    assert answer.status_code == code
    if code == 409:
        assert "1건 추가" in answer.json()["message"] and "다시 여십시오" in answer.json()["message"]
        assert reading.seen_before(case)["correctionIds"] == [f"{case.root.name}-1"]
        assert reading._steps(case, 1) == []
    assert not case.root.exists()
    assert [n["verdict"] for n in case.receiver.sent][2:] == ([exits.REJECT] if receiver == "on" else [])


@_finding("W53")
def test_a_preview_that_outlives_its_project_counts_nothing(at_rest, reviewers, monkeypatch):  # noqa: F811
    """One correction is owed. Another administrator deletes the project while the dialog is being read."""
    case = reading.owed_without_receiver(exits.Case(reviewers, monkeypatch))
    shown = reading.seen_before(case)
    assert shown["undeliveredCorrections"] == 1
    answer = _during(case, monkeypatch, decision_records, "corrections_on_removal",
                     lambda: reading._confirmed(case, shown).raise_for_status())
    assert reading.approved(case).status_code == 404 and not case.root.exists()
    if answer.status_code == 200:
        raise Finding(answer.json()["undeliveredCorrections"], answer.json()["name"])


# ------------------------------------------------------------------ 11. a folder out of reach, a count that is unknown

@pytest.mark.parametrize("fault", ["deleted", "no answer", pytest.param("share away", marks=_finding("W49"))])
def test_only_a_deleted_project_is_not_found(at_rest, reviewers, monkeypatch, fault):  # noqa: F811
    """A save waits for the project. ``share away``: the folder of all projects is not mounted for a moment."""
    import errno

    case = _told(exits.Case(reviewers, monkeypatch), 1)
    folder = Path(case.project["project_dir"])
    moved, stat, answers = folder.parent if fault == "share away" else folder, Path.stat, []
    away = moved.with_name(moved.name + "-away")

    def save():
        with contextlib.closing(TestClient(case.api.app, base_url=ORIGIN, raise_server_exceptions=False)) as browser:
            browser.headers.update(case.api.headers)
            browser.cookies.update(case.api.cookies)
            answers.append(browser.put(case.base + "/retention", json=dict(keepRecentModels=3)))
    waiting = threading.Thread(target=save)
    with store.project_lock(case.project):
        waiting.start()
        waiting.join(2)
        assert waiting.is_alive(), "the save did not wait"
        moved.rename(away)

        def silent(self, *given, **named):
            if self == folder:
                raise OSError(errno.ESTALE, "stale")
            return stat(self, *given, **named)
        if fault == "no answer":
            monkeypatch.setattr(Path, "stat", silent)
    waiting.join(60)
    monkeypatch.setattr(Path, "stat", stat)
    away.rename(moved)
    answer, = answers
    if fault == "deleted":
        assert answer.status_code == 404
    elif answer.status_code != 503:
        assert reading.seen_before(case)["name"]   # nothing was deleted
        raise Finding(fault, answer.status_code, answer.json()["message"])


@pytest.mark.parametrize("damaged", [False, pytest.param(True, marks=_finding("W51"))])
def test_the_assistant_says_why_it_does_not_switch_off(at_rest, session, monkeypatch, damaged):  # noqa: F811
    """The failed alerts cannot be read, so their number is null. Nothing was changed by anybody."""
    from backend.tests.test_assistant_decision_preview import start_journey
    from backend.tests.test_team_assistant import wait

    app, api = session
    monkeypatch.setattr(decision_records.webhook_transport, "destination", lambda url: None)
    pid = api.post("/api/v2/projects", json={"name": "통보 대상"}).raise_for_status().json()["id"]
    path = f"/api/v2/projects/{pid}/decision-webhook"
    api.put(path, json={"url": "https://old.example/api"}).raise_for_status()
    folder = next(Path(app.state.core.state.project_dir).glob(f"*-{pid}")) / "v2"
    if damaged:
        reading._page(SimpleNamespace(receiver=SimpleNamespace(directory=folder)), "failed_alerts")
        assert api.get(path).raise_for_status().json()["failedCount"] is None
    rid, _ = start_journey(session, "통보를 끄십시오.", [("configure", {"project_id": pid, "body": {"url": None}}), ("final", {"text": "끝"})],
                           project=pid)
    end = wait(api, rid, "approval", "failed")["events"][-1]
    if end["type"] != "approval":
        assert damaged and "바뀌었습니다" in end["text"], end
        raise Finding(end["status"], end["text"])


# ------------------------------------------------------------------ 12. a deletion that is cut off behind the rename

@_finding("W54")
def test_a_deletion_that_failed_behind_the_rename_is_not_unknown(at_rest, reviewers, monkeypatch):  # noqa: F811
    """The folder is put aside and a later step fails. The page keeps the numbers of its dialog on screen after a 5xx or a
    lost answer. After a 404 it shows one short notice, although this very request took the project."""
    case = reading.owed_without_receiver(exits.Case(reviewers, monkeypatch))
    shown = reading.seen_before(case)
    assert shown["correctionIds"] == [case.id]

    def fails(*given, **named):
        raise OSError(5, "input/output error")
    monkeypatch.setattr(project_removal, "write_record", fails)
    answer = reading._confirmed(case, shown)
    assert not case.root.exists()
    if answer.status_code < 500:
        raise Finding(answer.status_code, answer.json()["message"])


def test_a_server_that_stops_behind_the_rename_starts_without_the_project(opened_release, team, tmp_path, monkeypatch):  # noqa: F811
    """The folder is put aside and the server stops before the deletion is written down."""
    from backend.team_server import make_app
    from backend.tests.test_team_server import login

    class Stopped(BaseException):
        pass

    def stops(*given, **named):
        raise Stopped
    app, client = team
    headers = login(client, "admin")
    body = dict(json={"name": "중단", "task": "classification"}, headers={**headers, "Idempotency-Key": "a1" * 16})
    pid = client.post("/api/v2/projects", **body).raise_for_status().json()["id"]
    base = f"/api/v2/projects/{pid}"
    key = client.post(base + "/inference-keys", headers=headers, json={"name": "입고 라인"}).raise_for_status().json()["key"]

    def photo(browser):
        return browser.post(base + "/models/operating/infer?partId=1", headers={"Authorization": "Bearer " + key},
                            files={"file": ("x.png", png(dot=9), "image/png")})
    root = Path(app.state.core.state.project_dir)
    with monkeypatch.context() as patch:
        patch.setattr(project_removal, "write_record", stops)
        with pytest.raises(BaseException) as end:
            client.delete(base, headers=headers)
        assert end.group_contains(Stopped) if isinstance(end.value, BaseExceptionGroup) else end.type is Stopped
    assert list(root.glob(f".deleted-{pid}-*")) and not list(root.glob(f"*-{pid}"))
    for _ in range(2):   # and after one more start
        with TestClient(make_app(tmp_path, tmp_path / "dist", ORIGIN), base_url=ORIGIN) as browser:
            headers = login(browser, "admin")
            assert browser.get(base).status_code == 404
            assert pid not in browser.get("/api/v2/projects").raise_for_status().text
            again = browser.post("/api/v2/projects", json=body["json"], headers={**headers, "Idempotency-Key": "a1" * 16})
            assert (again.status_code, again.json()["code"]) == (410, "request_item_deleted")
            browser.cookies.clear()
            answer = photo(browser)
            assert answer.status_code in (401, 404) and "verdict" not in answer.json()
    print("AFTER THE STOP", answer.status_code, answer.json(), sorted(path.name for path in root.iterdir()))
