"""Where the line path and the joined verdict branch meet: the order of the reasons; the stops on their way that the joined
branch added (``line_stops``): a second person's word in the ordinary review, and a reject that the comparison with the
inspections writes back; what a hidden line record says of an earlier version; one kept reject that cannot be read. The
correction notices of a line record are rows of the table in ``test_notice_follow_2026_12_23``."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import logging
from pathlib import Path
import sqlite3
from threading import Event
import time
from types import SimpleNamespace

import pytest

from backend.api.v2 import (carried, decision_records, inspection, line_answers, line_inference, line_keys, notice_follow, pass_stops,
                            review_queue, store, verdicts)
from backend.api.v2.inspection_evidence import pixel_identity
from backend.tests.test_api_v2 import png
from backend.tests.test_copy_folders_follow_2026_12_23 import a_round_of_the_loop, floor, shade  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_line_answers_2026_12_22 import notices, outputs, receiver, sender, vote  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import (  # noqa: F401
    announced, evidence_project, eventually, own_pass, recorded, summary_of)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart, later, vote as second_answer
from backend.tests.test_deleted_reject_2026_12_23 import deleted, rejected_and_deleted
from backend.tests.test_line_pass_stop_2026_12_22 import listed
from backend.tests.test_notice_follow_2026_12_23 import drain, told
from backend.tests.test_record_recovery_2026_12_23 import (
    answer as decide_photo, is_pass, is_recheck, key as photo_record, lose, spoil, stored)
from backend.tests.test_second_opinion_in_review_2026_12_23 import REVIEW, Waiting
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_verdict_enumeration import STATED
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver


def test_the_more_specific_reason_is_named_first():
    names = [condition.name for condition in pass_stops.CONDITIONS]
    assert names.index("inspection_region") < names.index("line_basis") < names.index("line")


@pytest.mark.parametrize("word,count", [("NG", 1), ("OK", 0)])
def test_a_second_persons_word_in_the_review_is_announced_before_it_waits(word, count, reviewers, monkeypatch):  # noqa: F811
    """It waits for the project's lock before it reaches the function that stores it. Until then the line must know."""
    case = Waiting(reviewers, monkeypatch)
    entered, real = [], review_queue.waiting_for

    def seen(*args):   # asked without the lock, right before it is taken
        entered.append(announced(case.project))
        return real(*args)

    monkeypatch.setattr(review_queue, "waiting_for", seen)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with store.project_lock(case.project):
            answer = pool.submit(case.in_the_review, word)
            assert eventually(lambda: entered), "the second opinion was not asked for"
            assert entered[0] == count and announced(case.project) == count
        assert answer.result(60).status_code == 200, answer.result().text
    assert announced(case.project) == 0


def test_a_reject_that_the_comparison_writes_back_is_announced_before_it_waits(own_pass, monkeypatch):  # noqa: F811
    """The ledger lost a person's reject of this picture, and a line record with a pass in hand has the project's lock. The
    comparison that will write the reject back waits behind it: the line gets a re-check, and the reject stands after."""
    other, run, summary, project, send = own_pass
    decide(other, run, summary, 1, "NG", 0).raise_for_status()
    lose(project, photo_record(run), index=True, facts=True)
    real, scored = line_inference.record_line, Event()
    ledger = sqlite3.connect(store.v2_dir(project) / decision_records.FILE, isolation_level=None, check_same_thread=False)

    def held_up(project, item, *args, **kwargs):
        if not scored.is_set():
            assert item["verdict"] == "합격", summary_of(item)
            ledger.execute("begin immediate")
            scored.set()
        return real(project, item, *args, **kwargs)

    def record_waits():
        if store.project_lock(project).acquire(blocking=False):
            store.project_lock(project).release()
            return False
        return True

    monkeypatch.setattr(line_inference, "record_line", held_up)
    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            answer = pool.submit(send, "under-way")
            assert scored.wait(30) and eventually(record_waits), "the record does not wait for the ledger"
            carried.ask_again(store.v2_dir(project), "ledger")
            compared = pool.submit(carried.ensure, project)
            assert eventually(lambda: announced(project) == 1), "the comparison waits unseen"
        finally:
            ledger.execute("rollback")
            ledger.close()
        said = answer.result(60).raise_for_status().json()
        compared.result(60)
    assert announced(project) == 0
    assert (said["verdict"], said["reasons"]) == ("재검", [line_inference.STOP_UNCONFIRMED]), summary_of(said)
    assert stored(project, photo_record(run))["humanVerdict"] == "NG", "the reject was not written back"
    assert send("next").raise_for_status().json()["verdict"] == "재검"


def test_a_comparison_that_fails_ends_its_announcement(reviewers, monkeypatch):  # noqa: F811
    project = reviewers[3]

    def broken(*_, **__):
        assert announced(project) == 1
        raise OSError("the disk failed")

    monkeypatch.setattr(carried, "rebuild", broken)
    carried.ask_again(store.v2_dir(project), "ledger")
    with pytest.raises(OSError):
        carried.ensure(project)
    assert announced(project) == 0


def test_a_hidden_line_record_keeps_what_an_earlier_version_stored_to_itself(reviewers, line):  # noqa: F811
    """The file of the ledger's rows is not cut to a form. ``legacyState`` holds what an earlier version had stored, a
    person's word too: it is left out for whoever may be the second person, like the first opinion itself."""
    api, other, base, project = reviewers
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    with decision_records.connection(store.v2_dir(project)) as db:
        body = stored(project, "line-pass")
        body["overrideHistory"] = [
            dict(actor="alice", at="2026-12-10T00:01:00+00:00", revision=1, decision="NG", previous=None),
            dict(actor="alice", at="2026-12-10T00:02:00+00:00", revision=2, decision=None, previous="NG")]
        body.update(verdict="재검", reasons=["disputed_reject"], humanVerdict=None, initialVerdict="합격", initialReasons=["OK"],
                    lineSecondCheck=dict(state="disagreed", first="alice"))
        db.execute("update mes.decisions set body=? where id='line-pass'", (json.dumps(body),))
    api.put(line[0], json=dict(revision=2, verdict="OK", **STATED)).raise_for_status()

    def downloaded(client):
        rows = map(json.loads, client.get(base + "/decisions?format=jsonl").raise_for_status().text.splitlines())
        return next(row for row in rows if row["decisionId"] == "line-pass")

    mine, theirs = downloaded(api), downloaded(other)
    assert mine["legacyState"]["state"]["lineSecondCheck"]["first"] == "alice" and mine["lineSecondCheck"]["state"] == "pending", mine
    assert "legacyState" not in theirs and theirs["humanVerdict"] is None and theirs["verdict"] == mine["verdict"] == "재검", theirs


DAMAGES = dict(
    cut=lambda body: body[:20],
    byte=lambda body: body[:20] + b"\xff" + body[21:],                          # one byte that is not UTF-8
    form=lambda body: b"[" + body + b"]",                                      # valid JSON, and no record
    value=lambda body: json.dumps(dict(json.loads(body), linePixels={"a": 1})).encode(),   # nothing the database can take
)


@pytest.mark.parametrize("damage", DAMAGES)
def test_one_kept_reject_that_cannot_be_read_holds_only_itself(damage, sender, monkeypatch, caplog):  # noqa: F811
    """A real round of the loop: the two after it become records and the project's alerts are queued. The damaged one is
    named once, it stays, and its request gets no pass and no other answer in place of the reject."""
    _, _, project, infer, _ = sender
    evaluate, folder = line_inference.evaluate, Path(project["project_dir"]).parent

    def interrupted(*_, **__):
        raise OSError("storage interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "evaluate", lambda *args: dict(evaluate(*args), verdict="불합격", modelVerdict="NG",
                                                                     reasons=["NG"]))
        patch.setattr(line_inference, "record_line", interrupted)
        for number, request in enumerate(("damaged", "second", "third")):
            assert infer(request, data=png(dot=number + 1)).status_code == 503
    receiver(project)
    with decision_records.connection(store.v2_dir(project)) as db:
        name, body = db.execute("select decision,cast(body as blob) from mes.line_findings where key='damaged'").fetchone()
        db.execute("update mes.line_findings set body=cast(? as text) where key='damaged'", (DAMAGES[damage](body),))
        sound = [row[0] for row in db.execute("select decision from mes.line_findings where key<>'damaged' order by key")]
    assert len(sound) == 2
    line_keys.set_error(folder, line_keys.input_sources(folder, project["id"])[0][0], time.time(), "모델 오류")

    def alerts():
        with decision_records.connection(store.v2_dir(project)) as db:
            return [json.loads(row[0]).get("type") for row in db.execute("select body from mes.outbox")].count("input_stopped")

    def round_of_the_loop():
        app = SimpleNamespace(state=SimpleNamespace(project_dir=str(folder), inspection_shutdown=Event()))
        decision_records.dispatch(app)
        try:
            return eventually(alerts)
        finally:
            app.state.inspection_shutdown.set()
            for thread in app.state.inspection_threads:
                thread.join(30)

    monkeypatch.setattr(line_answers, "_INSTANCE", "after-restart")
    monkeypatch.setattr(decision_records, "deliver", lambda *_, **__: False)   # nothing is sent
    before = alerts()
    with caplog.at_level(logging.ERROR):
        assert round_of_the_loop(), "the alerts of the project were not queued"
        assert [line_answers.recover(project) for _ in range(2)] == [0, 0]
    assert before == 0 and alerts() == 1
    assert sum(name in record.getMessage() for record in caplog.records) == 1
    for number, (request, decision) in enumerate(zip(("second", "third"), sound)):
        assert len(notices(project, decision)) == 1
        answer = infer(request, data=png(dot=number + 2)).raise_for_status().json()
        assert (answer["decisionId"], answer["reasons"]) == (decision, ["not_delivered"])
        assert recorded(project, answer)["modelVerdict"] == "NG"
    for _ in range(2):
        assert infer("damaged", data=png(dot=1)).status_code == 503
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("select decision from mes.line_findings").fetchall() == [(name,)]
        assert not db.execute("select 1 from mes.decisions where id=?", (name,)).fetchone()


def test_a_rule_whose_key_cannot_be_read_stops_no_other_rule(reviewers, monkeypatch):  # noqa: F811
    """The rules of a project are counted whenever a policy is read, for a photo or a screen. One damaged key among them
    is counted like any other and changes nothing else."""
    api = reviewers[0]
    _, project = evidence_project(api.app, api, monkeypatch, "규칙 손상", {"now": True})
    state = store.metadata(project)[0]
    before = inspection.run_policy(project, "model", state)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.field_units values(cast(? as text),0)", (b"a rule \xff",))
    after = inspection.run_policy(project, "model", state)
    assert before["verified"] and after["verified"] and after["reviewAllNormal"] == before["reviewAllNormal"]
    assert (before["registeredUnits"], before["verifiedOpenedUnits"]) == (1, 1)
    assert (after["registeredUnits"], after["verifiedOpenedUnits"]) == (2, 1)


def rejected_then_deleted(api, other, base):
    """The picture that ``sender`` sends, rejected by the second person in an inspection that was deleted since."""
    run = later(api, base, "deleted.png")
    decide_photo(other, run, "NG").raise_for_status()
    deleted(api, run)


def test_a_reject_of_a_deleted_inspection_holds_a_persons_pass_of_a_line_record(sender, reviewers):  # noqa: F811
    """Every exit names the reason, and the line keeps the re-check it was given for it."""
    api, base, project, infer, _ = sender
    rejected_then_deleted(api, reviewers[1], base)
    first = infer("part").raise_for_status().json()
    assert first["verdict"] == "재검", summary_of(first)
    vote(api, base, first, "OK").raise_for_status()
    row = listed(api, base, first)
    assert (row["verdict"], row["handoutStop"]["code"]) == ("재검", verdicts.DELETED_REJECT), row["handoutStop"]
    assert outputs(api, base, first["decisionId"]) == ("재검", "재검")
    again = infer("part").raise_for_status().json()
    assert (again["verdict"], again["reasons"]) == ("재검", [verdicts.DELETED_REJECT])
    record = recorded(project, first)
    assert record["humanVerdict"] == "OK" and record["passStopped"]["reason"] == verdicts.DELETED_REJECT


def test_a_reject_of_a_deleted_inspection_ends_for_a_line_record_when_its_author_agrees_as_the_second_person(sender, reviewers):  # noqa: F811
    """The agreement stands in the project's settings, not in the record: the question of a line record has to read them."""
    api, base, project, infer, _ = sender
    other = reviewers[1]
    rejected_then_deleted(api, other, base)
    percent(api, base, 100)
    run = later(api, base, "again.png")
    decide_photo(api, run, "OK").raise_for_status()
    second_answer(other, base, run, "OK")
    percent(api, base, 0)
    first = infer("part").raise_for_status().json()
    vote(api, base, first, "OK").raise_for_status()
    assert outputs(api, base, first["decisionId"]) == ("합격", "합격"), listed(api, base, first)["handoutStop"]
    again = infer("part").raise_for_status().json()
    assert again["verdict"] == "합격", summary_of(again)


def test_a_reject_of_a_deleted_inspection_ends_when_its_author_passes_the_line_record(sender, reviewers):  # noqa: F811
    api, base, project, infer, _ = sender
    rejected_then_deleted(api, reviewers[1], base)
    first = infer("part").raise_for_status().json()
    assert first["verdict"] == "재검", summary_of(first)
    vote(reviewers[1], base, first, "OK").raise_for_status()
    assert outputs(api, base, first["decisionId"]) == ("합격", "합격"), listed(api, base, first)["handoutStop"]
    again = infer("part").raise_for_status().json()
    assert (again["verdict"], again["reasons"]) == ("합격", ["operator_decision"]), summary_of(again)


def test_its_authors_pass_of_a_line_record_is_the_first_word_while_two_people_are_asked(sender, reviewers):  # noqa: F811
    api, base, project, infer, _ = sender
    rejected_then_deleted(api, reviewers[1], base)
    percent(api, base, 100)
    first = infer("part").raise_for_status().json()
    vote(reviewers[1], base, first, "OK").raise_for_status()
    assert outputs(api, base, first["decisionId"]) == ("재검", "재검")
    waits = infer("part").raise_for_status().json()
    assert (waits["verdict"], waits["reasons"]) == ("재검", ["second_check_pending"]), summary_of(waits)
    vote(api, base, first, "OK", 1).raise_for_status()
    assert outputs(api, base, first["decisionId"]) == ("합격", "합격"), listed(api, base, first)["handoutStop"]
    assert infer("part").raise_for_status().json()["verdict"] == "합격"


def test_its_authors_reject_of_a_line_record_is_asked_instead(sender, reviewers):  # noqa: F811
    api, base, project, infer, _ = sender
    rejected_then_deleted(api, reviewers[1], base)
    first = infer("part").raise_for_status().json()
    vote(reviewers[1], base, first, "NG").raise_for_status()
    assert outputs(api, base, first["decisionId"]) == ("불합격", "불합격")
    run = later(api, base, "again.png")
    decide_photo(api, run, "OK").raise_for_status()
    held = listed(api, base, dict(decisionId=photo_record(run)))
    assert (held["verdict"], held["handoutStop"]["code"]) == ("재검", verdicts.CONFLICT), held["handoutStop"]
    vote(reviewers[1], base, first, "OK", 1).raise_for_status()
    is_pass(api, base, run)   # the reject that was kept does not come back


def test_its_authors_older_pass_of_a_line_record_ends_nothing(sender, reviewers):  # noqa: F811
    api, base, project, infer, _ = sender
    first = infer("part").raise_for_status().json()
    vote(reviewers[1], base, first, "OK").raise_for_status()
    assert outputs(api, base, first["decisionId"]) == ("합격", "합격")
    rejected_then_deleted(api, reviewers[1], base)
    assert listed(api, base, first)["handoutStop"]["code"] == verdicts.DELETED_REJECT
    assert outputs(api, base, first["decisionId"]) == ("재검", "재검")
    assert infer("part").raise_for_status().json()["verdict"] == "재검"


@pytest.mark.parametrize("change, ends", [
    (None, True), ("'$.overrideHistory[0].at',null", False), ("'$.trial',json('true')", False),
    ("'$.capture','unproven'", False), ("no text", False)], ids=("as it was", "no time", "a trial", "unproven", "cannot be read"))
def test_what_its_author_said_on_a_line_record_has_to_be_a_word_on_the_picture(change, ends, sender, reviewers):  # noqa: F811
    """Another person's pass of another record of the picture shows whether the kept reject still stands."""
    api, base, project, infer, _ = sender
    rejected_then_deleted(api, reviewers[1], base)
    said, asked = (infer(name).raise_for_status().json() for name in ("said", "asked"))
    vote(reviewers[1], base, said, "OK").raise_for_status()
    vote(api, base, asked, "OK").raise_for_status()
    if change == "no text":
        spoil(project, said["decisionId"])
    elif change:
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute(f"update mes.decisions set body=json_set(body,{change}) where id=?", (said["decisionId"],))
    for _ in range(2):   # the first question can find the damage and have the project compared again
        row = listed(api, base, asked)
        assert row["verdict"] == ("합격" if ends else "재검"), row
        assert (row.get("handoutStop") or {}).get("code") == (None if ends else verdicts.DELETED_REJECT)


def line_triggers(db):
    return {name for name, in db.execute(
        "select name from mes.sqlite_master where type='trigger' and name like 'notice_line_record_%'")}


@pytest.mark.parametrize("earlier", (False, True), ids=("this version's ledger", "a ledger of before"))
def test_the_receiver_hears_what_a_word_on_a_line_record_changes_for_the_same_picture(earlier, sender, reviewers, monkeypatch):  # noqa: F811
    """In both directions, from what is noted with the change: the slow round over all records does not run."""
    api, base, project, infer, _ = sender
    monkeypatch.setattr(notice_follow, "ROLL", 0)
    if earlier:
        with decision_records.connection(store.v2_dir(project)) as db:
            names = line_triggers(db)
            for name in names:
                db.execute(f"drop trigger mes.{name}")
        _restart(project)
        decision_records.forget(store.v2_dir(project))
        with decision_records.connection(store.v2_dir(project)) as db:
            assert len(names) == 2 and line_triggers(db) == names
    case = SimpleNamespace(receiver=Receiver(monkeypatch, project))
    run = later(api, base, "photo.png")
    case.record_id = photo_record(run)
    decide_photo(api, run, "OK").raise_for_status()
    drain(case)
    assert told(case)[-1] == "합격"
    rejected_then_deleted(api, reviewers[1], base)
    decide_photo(api, run, "OK").raise_for_status()
    drain(case)
    is_recheck(api, base, run, verdicts.DELETED_REJECT)
    assert told(case)[-1] == "재검"
    first = infer("part").raise_for_status().json()
    drain(case)   # the new record has the picture looked at as well: only the word is asked about here
    vote(reviewers[1], base, first, "OK").raise_for_status()
    drain(case)
    is_pass(api, base, run)
    assert told(case)[-1] == "합격"
    infer("part", capture="unproven").raise_for_status()   # nothing proves any more that the photo is this part's
    drain(case)
    is_recheck(api, base, run, verdicts.DELETED_REJECT)
    assert told(case)[-1] == "재검"
    with decision_records.connection(store.v2_dir(project)) as db:   # a mark on a record that is no pass is written in place
        db.execute("update mes.decisions set body=body where id=?", (first["decisionId"],))
        assert db.execute("select count(*) from mes.notice_look").fetchone() == (1,)


def test_a_copy_follows_what_a_word_on_a_line_record_changes_for_the_same_picture(floor):  # noqa: F811
    """No action on the photo itself announces it: the round of the loop compares every file of a pass."""
    rejected_and_deleted(floor)
    part = floor.copied("watch", "second.png")
    floor.say(part, "OK")
    floor.check(part, "재검")
    data = shade(200)
    line_inference.record_line(floor.project, dict(
        decisionId="line-1", source="api", project=floor.project["id"], time="2026-12-23T00:00:00+00:00", modelId="model",
        modelVersion=None, policyVersion=None, name="line.png", photoHash=hashlib.sha256(data).hexdigest(),
        linePixels=pixel_identity(data), overrideHistory=[], policy={}, regions=[], reasons=["low_confidence"], verdict="재검",
        fieldScoreValid=True, modelVerdict="REVIEW"), data=data, region_revision=None, wait_limit=None, deadline=None, answering=False)
    vote(floor.other, floor.base, dict(decisionId="line-1"), "OK").raise_for_status()
    a_round_of_the_loop(floor.project)
    assert floor.files(part.run) == [(part.pid, "합격")]
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        line_answers._request_table(db)   # as the request of a line leaves it
    line_answers.mark_unproven(floor.project, "none", "line-1")
    a_round_of_the_loop(floor.project)
    assert floor.files(part.run) == [(part.pid, "재검")]


def test_a_line_that_was_refused_for_a_deleted_reject_leaves_a_record_that_is_no_pass(sender):  # noqa: F811
    """The reject is a fact about the part (``ABOUT_THE_PART``): the model's own record becomes a re-check, not only its answer."""
    _, _, project, infer, _ = sender
    first = infer("part").raise_for_status().json()
    assert first["verdict"] == recorded(project, first)["verdict"] == "합격", summary_of(first)
    line_answers.keep_refusal(project, first["decisionId"], verdicts.DELETED_REJECT, data=png(dot=0))
    record = recorded(project, first)
    assert (record["verdict"], record["reasons"][-1]) == ("재검", verdicts.DELETED_REJECT), summary_of(record)


def line_records(api, base):
    rows = api.get(base + "/decisions?limit=1000").raise_for_status().json()["items"]
    return {row["decisionId"] for row in rows if row.get("source") == "api"}


def test_a_released_pass_is_not_given_while_the_ledger_is_not_compared(sender, monkeypatch):  # noqa: F811
    """The record of a pass is stored as a re-check until the line has its answer. The question whether the ledger was
    compared is asked about the answer: the request is refused, nothing of it stays, and it can be sent again."""
    api, base, project, infer, _ = sender
    record = line_inference.record_line
    before = line_records(api, base)

    def exchanged(*args, **kwargs):
        with carried._guard:
            carried._built.discard(carried._key(project))
        return record(*args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(line_inference, "record_line", exchanged)
        refused = infer("part")
    assert (refused.status_code, refused.json()["code"]) == (503, carried.CHECK_RUNNING), refused.text
    assert not line_answers._open
    assert line_records(api, base) == before
    again = infer("part").raise_for_status().json()
    assert again["verdict"] == recorded(project, again)["verdict"] == "합격", summary_of(again)
