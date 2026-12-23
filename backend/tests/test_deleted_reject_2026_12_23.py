"""A person's reject of a picture goes on stopping a pass of the same picture after its inspection was deleted, until that
person says something else of the picture in a later inspection. No verdict of a deleted inspection is repeated."""
import json
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import carried, decision_records, line_inference, live_copies, notice_follow, store, verdicts
from backend.api.v2.errors import ApiV2Error
from backend.api.v2.inspection_evidence import pixel_identity
from backend.tests.test_carried_decisions import ledger, photo, run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REJECT, REVIEW, floor  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_paths import line_pass
from backend.tests.test_crosscheck_verdict import png, stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, infer, later
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_notice_follow_2026_12_23 import drain
from backend.tests.test_record_recovery_2026_12_23 import answer, is_pass, is_recheck, key, pair
from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401
from backend.tests.test_verdict_enumeration import _copy, _put_back
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

CODE = verdicts.DELETED_REJECT
REASON = decision_records.reason_details([CODE])[0]["message"]


def deleted(api, run):
    api.post(run + "/archive", json={}).raise_for_status()
    api.delete(run).raise_for_status()


def rejected_and_deleted(floor):
    run, summary = floor.inspected("first.png")
    floor.say(SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1), "NG", floor.other)
    deleted(floor.api, run)
    return run


def held(floor, part):
    row = photo(floor.api, part.run, part.pid)
    assert (row["decision"], row["reasonCode"], row["reasonMessage"]) == ("REVIEW", CODE, REASON), row
    assert not row.get("previousDecision") and not row.get("sourceRun"), row
    record = ledger(floor.api, floor.base)[f"{part.id}-{part.pid}"]
    assert record["verdict"] == REVIEW and record["reasons"][-1] == CODE, record
    floor.check(part, REVIEW)


def test_it_holds_until_its_author_decides_the_picture_again(floor):
    rejected_and_deleted(floor)
    part, third = floor.copied("watch", "second.png"), floor.copied("watch", "third.png")
    for one in (part, third):
        floor.say(one, "OK")   # somebody else's pass does not end it
        held(floor, one)
    _restart(floor.project)
    live_copies.settle(floor.project, wait=None, join=True)
    held(floor, part)
    assert "그 불합격을 판정한 사람이" in REASON and "삭제한 검사" in REASON
    floor.say(part, "OK", floor.other)
    floor.check(part, PASS)
    floor.check(third, PASS)   # their newer word replaces their reject wherever the picture was inspected
    floor.say(part, None, floor.other)
    floor.check(part, REVIEW)
    floor.check(third, REVIEW)   # taken back: an undo weighs on the same picture, and their reject stands again
    floor.say(third, "OK")
    floor.check(third, REVIEW)


def test_a_newer_reject_of_the_author_follows_the_ordinary_rules(floor):
    rejected_and_deleted(floor)
    part, third = floor.copied("watch", "second.png"), floor.copied("watch", "third.png")
    floor.say(part, "NG", floor.other)
    floor.check(part, REJECT)
    floor.say(third, "OK")
    assert photo(floor.api, third.run)["reasonCode"] == verdicts.CONFLICT
    floor.check(third, REVIEW)


def test_the_newer_word_waits_for_its_second_person(floor):
    rejected_and_deleted(floor)
    percent(floor.api, floor.base, 100)
    part = floor.copied("watch", "second.png")
    floor.say(part, "OK", floor.other)
    row = photo(floor.api, part.run)
    assert (row["decision"], row["reasonCode"]) == ("REVIEW", "second_check_pending"), row
    floor.check(part, REVIEW)


def test_the_author_agrees_as_the_second_person(floor):
    rejected_and_deleted(floor)
    percent(floor.api, floor.base, 100)
    part = floor.copied("watch", "second.png")
    floor.say(part, "OK")
    floor.check(part, REVIEW)
    floor.second(part, "OK")
    floor.check(part, PASS)


def test_a_reject_its_author_took_back_before_the_deletion_holds_nothing(floor):
    run, summary = floor.inspected("first.png")
    first = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1)
    floor.say(first, "NG", floor.other)
    floor.say(first, "OK", floor.other)
    deleted(floor.api, run)
    part = floor.copied("watch", "second.png")
    floor.say(part, "OK")
    floor.check(part, PASS)


def test_another_picture_is_not_held(floor):
    rejected_and_deleted(floor)
    part = floor.copied("sorted", "other.png", 90)
    floor.say(part, "OK")
    floor.check(part, PASS)


def test_the_newer_word_counts_also_when_its_inspection_is_deleted_as_well(floor):
    rejected_and_deleted(floor)
    run, summary = floor.inspected("second.png")
    floor.say(SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1), "OK", floor.other)
    part = floor.copied("watch", "third.png")
    floor.say(part, "OK")
    floor.check(part, PASS)
    deleted(floor.api, run)
    _restart(floor.project)
    live_copies.settle(floor.project, wait=None, join=True)
    floor.check(part, PASS)


@pytest.mark.parametrize("word", ("OK", "NG"))
def test_no_verdict_of_a_deleted_inspection_is_repeated(reviewers, word):
    api, other, base, project = reviewers
    first = later(api, base, "first.png")
    answer(other, first, word).raise_for_status()
    deleted(api, first)
    for restart in (False, True):
        if restart:
            _restart(project)
        run = later(api, base)
        row, record = photo(api, run), ledger(api, base)[key(run)]
        assert row["verdict"] == "REVIEW" and row["decision"] is None and not row.get("sourceRun"), row
        assert not row.get("previousDecision") and row.get("returnedFor") == (CODE if word == "NG" else None), row
        assert (record["verdict"], record["humanVerdict"], record["decisionSourceRun"], record["carriedDecision"]) == (
            REVIEW, None, None, None), record


def test_the_first_start_of_this_version_takes_back_a_pass_given_after_the_deletion(floor, monkeypatch):
    """An earlier version forgot the reject with its inspection: the pass was given, told and copied."""
    case = SimpleNamespace(receiver=Receiver(monkeypatch, floor.project))
    rejected_and_deleted(floor)
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        for table in ("deleted_words", "deleted_read"):
            assert db.execute(f"delete from mes.{table}").rowcount
    part = floor.copied("watch", "second.png")
    floor.say(part, "OK")
    floor.check(part, PASS)
    for _ in range(20):   # on a busy machine a notice waits a few seconds for the project's lock
        drain(case)
        before = case.receiver.verdicts(part.run)
        if before[-1:] == [PASS]:
            break
        time.sleep(1)
    assert before[-1] == PASS
    _restart(floor.project, upgrade=True)
    live_copies.settle(floor.project, wait=None, join=True)
    for _ in range(2):
        drain(case)
    held(floor, part)
    assert case.receiver.verdicts(part.run)[len(before):] == [REVIEW]


def asked_with_its_picture(monkeypatch, before=lambda: None):
    """``line_pass`` stores what the model answered; a real request says which picture it was as well."""
    record = line_inference.record_line

    def recorded(project, item, *args, **kwargs):
        before()
        return record(project, item | dict(linePixels=pixel_identity(png(dot=0))), *args, **kwargs)

    monkeypatch.setattr(line_inference, "record_line", recorded)


@pytest.mark.parametrize("rejected", (True, False))
def test_a_new_line_pass_of_the_same_picture_is_held(reviewers, monkeypatch, rejected):
    api, other, base, project = reviewers
    first = later(api, base, "first.png")
    if rejected:
        answer(other, first, "NG").raise_for_status()
    deleted(api, first)
    asked_with_its_picture(monkeypatch)
    line_pass(project, monkeypatch, png(dot=0), "one")
    assert ledger(api, base)["line-pass"]["verdict"] == (REVIEW if rejected else PASS)


def test_a_line_pass_sent_again_is_held(reviewers, monkeypatch):
    api, _, base, project = reviewers
    asked_with_its_picture(monkeypatch)
    line_pass(project, monkeypatch, png(dot=0), "one")
    send = infer(api, base)
    assert send("one", name="part.png")["verdict"] == PASS
    first, _ = pair(reviewers)
    deleted(api, first)
    assert send("one", name="part.png")["verdict"] == REVIEW
    _restart(project)
    assert send("one", name="part.png")["verdict"] == REVIEW


def test_a_line_pass_is_not_stored_in_a_ledger_that_was_just_exchanged(reviewers, monkeypatch):
    """J2-11 on the line: the other ledger does not know the reject that an inspection holds."""
    api, other, base, project = reviewers
    first = later(api, base, "first.png")
    path = store.v2_dir(project) / decision_records.FILE

    def exchanged():
        older, previous = _copy(path), path.with_suffix(".previous")
        _put_back(older, previous)
        older.close()
        answer(other, first, "NG").raise_for_status()
        assert carried.idle(30)
        previous.replace(path)

    asked_with_its_picture(monkeypatch, exchanged)
    with pytest.raises(ApiV2Error) as refused:
        line_pass(project, monkeypatch, png(dot=0), "one")
    assert (refused.value.status, refused.value.code) == (503, "upgrade_check_running")
    _restart(project)
    records = ledger(api, base)
    assert "line-pass" not in records and records[key(first)]["verdict"] == REJECT


@pytest.mark.parametrize("history", (7, []), ids=("cannot be read", "an earlier version kept none"))
def test_a_reject_that_names_nobody_holds_too(reviewers, history):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.overrideHistory',json(?)) where id=?",
                   (json.dumps(history), key(first)))
    deleted(api, first)
    answer(api, second, "OK").raise_for_status()
    is_recheck(api, base, second, CODE)
    _restart(project)
    is_recheck(api, base, second, CODE)


def test_a_restart_compares_a_ledger_that_was_written_back_in_place(floor, monkeypatch):
    """The known limit J2-5 and what the manual says to do then: the next start reads the inspections again that the older
    ledger does not follow."""
    path = store.v2_dir(floor.project) / decision_records.FILE
    run, summary = floor.inspected("first.png")
    assert carried.idle(30)
    saved = path.read_bytes()
    floor.say(SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1), "NG", floor.other)
    assert carried.idle(30)
    with store.project_lock(floor.project):
        path.write_bytes(saved)
    part = floor.copied("watch", "second.png")
    floor.say(part, "OK")
    _restart(floor.project)
    live_copies.settle(floor.project, wait=None, join=True)
    assert ledger(floor.api, floor.base)[key(run)]["verdict"] == REJECT
    floor.check(part, REVIEW)


def history_is(project, run, change):
    """``change``: what a damaged history of the record of this photo is made of (the function gets the one it has)."""
    with decision_records.connection(store.v2_dir(project)) as db:
        body, = db.execute("select body from mes.decisions where id=?", (key(run),)).fetchone()
        history = change(json.loads(body)["overrideHistory"])
        db.execute("update mes.decisions set body=json_set(body,'$.overrideHistory',json(?)) where id=?",
                   (json.dumps(history), key(run)))


ENTRIES = {"a number": 7, "a text": "NG", "null": None, "a list": [1], "an empty object": {}, "true": True,
           "a verdict that is a number": dict(event="decision", decision=7, actor="admin", at="2026-12-23T00:00:00+00:00", revision=1),
           "an action that is a text": dict(event="decision", decision="NG", act="decide"),
           "named unreadable": dict(event="unreadable")}


@pytest.mark.parametrize("entry", ENTRIES.values(), ids=ENTRIES)
@pytest.mark.parametrize("words", ("kept", "lost"))
def test_an_entry_nobody_can_read_leaves_the_reject_standing_as_nobodys(reviewers, entry, words):
    """The last entry of the history was the reject. Also when what was kept at the deletion is lost, and after the index
    has forgotten the inspection (each start forgets the deleted ones)."""
    api, other, base, project = reviewers
    first, second = pair(reviewers)
    history_is(project, first, lambda history: [*history[:-1], entry])
    deleted(api, first)
    _restart(project)
    if words == "lost":
        lose_words(project)
        _restart(project)
    assert kept_words(project) == [(None, "NG")]
    for client in (api, other):   # it is nobody's, so nobody's good ends it
        answer(client, second, "OK").raise_for_status()
        is_recheck(api, base, second, CODE)
        _restart(project)
        is_recheck(api, base, second, CODE)


@pytest.mark.parametrize("history", (7, "NG", {"0": "NG"}, True), ids=("a number", "a text", "an object", "true"))
def test_a_history_that_is_no_list_leaves_the_reject_standing_too(reviewers, history):
    api, _, base, project = reviewers
    first, second = pair(reviewers)
    history_is(project, first, lambda _: history)
    deleted(api, first)
    answer(api, second, "OK").raise_for_status()
    is_recheck(api, base, second, CODE)
    _restart(project)
    is_recheck(api, base, second, CODE)


def kept_words(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        return db.execute("select person,opinion from mes.deleted_words order by 1,2").fetchall()


def lose_words(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("delete from mes.deleted_words").rowcount


def test_one_unreadable_entry_beside_a_reject_keeps_both(reviewers):
    """The author of the entry that can be read decides again: the other one could have been a reject of somebody else."""
    api, other, base, project = reviewers
    first, second = pair(reviewers)
    history_is(project, first, lambda history: [*history, 7])
    deleted(api, first)
    said = kept_words(project)
    assert len(said) == 2 and said[0] == (None, "NG") and said[1][1] == "NG", said
    answer(other, second, "OK").raise_for_status()
    is_recheck(api, base, second, CODE)


def test_a_later_record_with_an_unreadable_entry_ends_no_reject(floor):
    """What cannot be read there could have been a newer reject of the same person."""
    rejected_and_deleted(floor)
    part, third = floor.copied("watch", "second.png"), floor.copied("watch", "third.png")
    floor.say(part, "OK", floor.other)
    floor.say(third, "OK")
    floor.check(third, PASS)
    history_is(floor.project, part.run, lambda history: [*history, 7])
    assert photo(floor.api, third.run)["reasonCode"] == CODE


def test_a_kept_word_that_is_lost_comes_back_at_the_next_start(floor, monkeypatch):
    """``deleted_words`` is a copy of the ledger. The pass that was given and told while a row was gone is corrected."""
    case = SimpleNamespace(receiver=Receiver(monkeypatch, floor.project))
    rejected_and_deleted(floor)
    said = kept_words(floor.project)
    _restart(floor.project)
    lose_words(floor.project)
    part = floor.copied("watch", "second.png")
    floor.say(part, "OK")
    floor.check(part, PASS)
    for _ in range(20):   # on a busy machine a notice waits a few seconds for the project's lock
        drain(case)
        before = case.receiver.verdicts(part.run)
        if before[-1:] == [PASS]:
            break
        time.sleep(1)
    assert before[-1] == PASS
    for _ in range(2):
        _restart(floor.project)
        live_copies.settle(floor.project, wait=None, join=True, retry=True, start=True)
        notice_follow._seen.pop(str(store.v2_dir(floor.project)), None)   # a process that starts has compared nothing yet
        for _ in range(3):
            drain(case)
        assert kept_words(floor.project) == said
        held(floor, part)
        assert case.receiver.verdicts(part.run)[len(before):] == [REVIEW]


@pytest.mark.parametrize("gone", ("all rows", "one row", "a word is another one", "the note of the inspection"))
def test_whatever_is_lost_of_the_kept_words_is_read_from_the_ledger_again(reviewers, gone):
    api, other, base, project = reviewers
    first, second = pair(reviewers)
    answer(api, first, "OK")   # a second word on the same photo: a dispute, and the reject stays
    deleted(api, first)
    _restart(project)
    said = kept_words(project)
    assert {word for _, word in said} >= {"NG"}
    with decision_records.connection(store.v2_dir(project)) as db:
        if gone == "the note of the inspection":
            db.execute("delete from mes.deleted_words")
            db.execute("delete from mes.deleted_read")
        elif gone == "a word is another one":
            db.execute("update mes.deleted_words set opinion='OK'")
        else:
            db.execute("delete from mes.deleted_words" + (" where opinion='NG'" if gone == "one row" else ""))
    _restart(project)
    assert kept_words(project) == said
    answer(api, second, "OK").raise_for_status()
    is_recheck(api, base, second, CODE)


@pytest.mark.parametrize("lost", (False, True), ids=("kept", "lost"))
@pytest.mark.parametrize("end", ("taken back", "answered by two"))
def test_a_reject_that_ended_before_the_deletion_holds_nothing_after_any_start(floor, team, end, lost):  # noqa: F811
    run, summary = floor.inspected("first.png")
    first = SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1)
    floor.say(first, "NG", floor.other)
    if end == "taken back":
        floor.say(first, "OK", floor.other)
    else:
        user = team[0].state.accounts.create_user("third", PASSWORD)
        floor.api.put(floor.base + "/access/assignment", json=dict(userId=user["id"], role="inspector")).raise_for_status()
        third = TestClient(team[0], base_url=ORIGIN)   # (not entered: that would start the service a second time)
        third.headers.update(login(third, "third"))
        for client in (floor.api, third):
            floor.say(first, "OK", client)
        third.close()
    deleted(floor.api, run)
    for _ in range(2):
        _restart(floor.project)
        if lost:
            with decision_records.connection(store.v2_dir(floor.project)) as db:
                db.execute("delete from mes.deleted_words")
    assert (None, "NG") not in kept_words(floor.project)
    part = floor.copied("watch", "second.png")
    floor.say(part, "OK")
    floor.check(part, PASS)


def test_a_pass_of_a_trial_that_was_deleted_ends_no_reject(floor):
    rejected_and_deleted(floor)
    part = floor.copied("watch", "second.png")
    floor.say(part, "OK", floor.other)
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        body, = db.execute("select body from mes.decisions where id=?", (key(part.run),)).fetchone()
        record = json.loads(body)
        good, bad = dict(record, trial=True), dict(record)
        state = store.metadata(floor.project)[0]
        for body, words in ((good, []), (bad, ["OK"])):
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(body), key(part.run)))
            assert [row[4] for row in carried.words_of(db, part.id, state, "2026-12-23T00:00:00+00:00")] == words
