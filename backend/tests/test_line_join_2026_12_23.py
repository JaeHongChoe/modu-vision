"""Where the line path and the joined verdict branch meet: the order of the reasons; the stops on their way that the joined
branch added (``line_stops``): a second person's word in the ordinary review, and a reject that the comparison with the
inspections writes back; what a hidden line record says of an earlier version; one kept reject that cannot be read. The
correction notices of a line record are rows of the table in ``test_notice_follow_2026_12_23``."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import logging
import sqlite3
from threading import Event

import pytest

from backend.api.v2 import carried, decision_records, line_answers, line_inference, pass_stops, review_queue, store
from backend.tests.test_api_v2 import png
from backend.tests.test_crosscheck_verdict import decide
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_line_answers_2026_12_22 import sender  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import announced, eventually, own_pass, recorded, summary_of  # noqa: F401
from backend.tests.test_record_recovery_2026_12_23 import key as photo_record, lose, stored
from backend.tests.test_second_opinion_in_review_2026_12_23 import REVIEW, Waiting
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_verdict_enumeration import STATED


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


def test_one_kept_reject_that_cannot_be_read_holds_only_itself(sender, monkeypatch, caplog):  # noqa: F811
    """The round of the loop: the others become records, the damaged one is named once and its request gets no pass."""
    _, _, project, infer, _ = sender
    evaluate = line_inference.evaluate

    def interrupted(*_, **__):
        raise OSError("storage interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(line_inference, "evaluate", lambda *args: dict(evaluate(*args), verdict="불합격", modelVerdict="NG",
                                                                     reasons=["NG"]))
        patch.setattr(line_inference, "record_line", interrupted)
        for number, request in enumerate(("damaged", "whole")):
            assert infer(request, data=png(dot=number + 1)).status_code == 503
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("update mes.line_findings set body=substr(body,1,20) where key='damaged'").rowcount == 1
        name, = db.execute("select decision from mes.line_findings where key='damaged'").fetchone()
    monkeypatch.setattr(line_answers, "_INSTANCE", "after-restart")
    with caplog.at_level(logging.ERROR):
        assert [line_answers.recover(project) for _ in range(3)] == [1, 0, 0]
    assert sum(name in record.getMessage() for record in caplog.records) == 1
    whole = infer("whole", data=png(dot=2)).raise_for_status().json()
    assert whole["reasons"] == ["not_delivered"] and recorded(project, whole)["modelVerdict"] == "NG"
    answer = infer("damaged", data=png(dot=1))
    assert answer.status_code != 200 or answer.json()["verdict"] != "합격", answer.text
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("select count(*) from mes.line_findings").fetchone() == (1,)
