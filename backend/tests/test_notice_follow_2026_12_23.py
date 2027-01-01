"""The last notice a receiver holds says the current verdict (``notice_follow``; ruling of 2026-12-23).

The table: for every condition of ``pass_stops.CONDITIONS``, what can arise after the pass notice of a record was sent.
One correction follows, in order, also when the sender was stopped in between. A new condition needs a row here."""
from __future__ import annotations

import json
import time
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace

import pytest

from backend import release_gate
from backend.engine.runtime_process_control import runtime_state_lock
from backend.api.v2 import decision_records, designation, drift_watch, inspection, notice_follow, pass_stops, store
from backend.tests import test_crosscheck_verdict as stand
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_verdict import held_pass, stand_in, stored_evaluation_pass, terminal, upload  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import enable_scoring, reviewers  # noqa: F401
from backend.tests.test_one_verdict_at_every_exit import (
    LATER, PASS, REJECT, REVIEW, Case, another_model, compared_again, hold, inspection_region, not_evaluated,
    other_model_files, passed_again, percent, region_confirmed, rejected_elsewhere, second_person, undone,
    unlinked_reject, waiting, without_basis,
)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver, line  # noqa: F401  (fixture)
from backend.tests.whole_records import drawn

# What a receiver was told of the model's own pass and of a line answer: the version that gives them.
pytestmark = pytest.mark.usefixtures("opened_release")


@contextmanager
def damaged_settings(project):
    kept = {path: path.read_bytes() for path in store.v2_dir(project).glob("catalog.sqlite*")}
    for path in kept:
        path.write_bytes(b"damaged" * 1000)
    try:
        yield
    finally:
        for path, body in kept.items():
            path.write_bytes(body)


@contextmanager
def the_only_sender(case):
    """The server's own loop makes no round meanwhile, and the one that was on has ended. A round that began with the
    ledger of before would go on in the one a test makes of it, which no upgrade allows: that is another process, and the
    file of this lock keeps the two apart. ``deliver`` of this thread goes on (the lock is the thread's own)."""
    until = time.monotonic() + 60
    while True:
        lock = runtime_state_lock(case.receiver.directory, filename="alert-delivery.lock")
        try:
            lock.__enter__()
            break
        except ValueError:   # a round is on
            assert time.monotonic() < until, "a round of the server's loop does not end"
            time.sleep(.01)
    try:
        yield
    finally:
        lock.__exit__(None, None, None)


def drain(case):
    """The sender works until there is nothing left for it to do. (Beside a round of the server's loop ``deliver`` says
    that there is nothing.)"""
    quiet = 0
    with the_only_sender(case):
        for _ in range(60):
            quiet = 0 if decision_records.deliver(case.receiver.directory) else quiet + 1
            if quiet == 3:
                return
    pytest.fail("the sender does not come to an end")


def told(case, start=0):
    """The verdicts the receiver got of this record, checked to be in order."""
    sent = [n for n in case.receiver.sent if n.get("decisionId") == case.record_id]
    revisions = [n["noticeRevision"] for n in sent]
    assert revisions == sorted(revisions) and len(set(revisions)) == len(revisions)
    return [n["verdict"] for n in sent][start:]


def announced(case):
    drain(case)
    assert told(case)[-1:] == [PASS], case.receiver.sent
    return len(told(case))


def without_the_line_record(project):
    """The fixture of the line leaves a pass of the model in the project. It changes with the settings as well
    (``test_the_setting_reaches_the_models_pass_of_a_line``); a test about photos counts them alone."""
    with decision_records.connection(store.v2_dir(project)) as db:
        for table in ("decisions", "line_words", "trend_facts"):
            db.execute(f"delete from mes.{table} where id='line-pass'")


def photo(make):
    def made(reviewers, line, monkeypatch):  # noqa: F811
        without_the_line_record(reviewers[3])
        case = make(Case(reviewers, monkeypatch))
        case.record_id = case.id
        return case
    return made


def line_pass(reviewers, line, monkeypatch):  # noqa: F811
    api, other, base, project = reviewers
    enable_scoring(monkeypatch, project)
    case = SimpleNamespace(api=api, other=other, base=base, project=project, monkeypatch=monkeypatch,
                           receiver=Receiver(monkeypatch, project), record_id="line-pass", send=line[1])
    decision_records.announce(case.receiver.directory, "line-pass")
    return case


def published_catches(db, *, book="mes"):
    """line_pass seeds 97 catches with field evidence alone. Give those
    synthetic rejects the source and verdict the published writer stored.
    Otherwise the first opening must ask about 97 uncertain records.
    """
    return db.execute(f"""update {book}.decisions set body=json_set(body,'$.source','run',
                         '$.modelVerdict','NG','$.verdict','불합격')
                         where id glob '![0-9][0-9][0-9]' and json_extract(body,'$.runId')='run'
                         and json_extract(body,'$.humanVerdict')='NG' and json_type(body,'$.source') is null""").rowcount


def forget(case, sent=PASS):
    """The ledger as an earlier version left it: it kept no note of what it told, and the receiver has its pass. A test
    that also changes what this version ships holds ``the_only_sender`` from here until it has read the numbers."""
    with the_only_sender(case):
        with decision_records.connection(case.receiver.directory) as db:
            published_catches(db)
            db.execute("delete from mes.outbox")
            for name, in db.execute("select name from mes.sqlite_master where type='trigger' and name like 'notice_%'").fetchall():
                db.execute(f"drop trigger mes.{name}")
            for name, in db.execute("select name from mes.sqlite_master where type='table' and name like 'notice_%'").fetchall():
                db.execute(f"drop table mes.{name}")
        decision_records.forget(case.receiver.directory)   # an upgrade is another process: it has not opened this ledger yet
        notice_follow._seen.clear()
        case.receiver.sent[:] = [dict(decisionId=case.record_id, verdict=sent, noticeRevision=1)]


def many(case, count):
    """``count`` records like the one of the case, each with a picture of its own, all told as a pass."""
    ids = [f"{run_id(case.run)}-{index}" for index in range(1, count + 1)]
    with inspection.connection(inspection.home(case.project) / run_id(case.run)) as run:   # a pass has its photo in its inspection
        kept = ",".join(column for _, column, *_ in run.execute("pragma table_info(photos)") if column not in ("id", "name"))
        run.executemany(f"insert into photos(id,name,{kept}) select ?,?,{kept} from photos where id=1",
                        ((index, f"part-{index}.png") for index in range(2, count + 1)))
    with decision_records.connection(case.receiver.directory) as db:
        at, body = db.execute("select at,body from mes.decisions where id=?", (case.record_id,)).fetchone()
        for index, identifier in enumerate(ids[1:], 2):
            row = dict(json.loads(body), decisionId=identifier, rowId=index, name=f"part-{index}.png", pixels=f"picture-{index}")
            for entry in row["overrideHistory"]:
                if "pid" in entry:   # the entries are those of its own photo
                    entry["pid"] = index
            db.execute("insert or replace into mes.decisions(id,at,body) values(?,?,?)", (identifier, at, json.dumps(row, ensure_ascii=False)))
            db.execute("insert into mes.notice_told(id,verdict,sure,pixels) values(?,'합격',1,?)", (identifier, row["pixels"]))
    return ids


def numbers(case):
    return [n for n in case.receiver.sent if n.get("type") == "passes_changed"]


def mails(case):
    with decision_records.connection(case.receiver.directory) as db:
        return [json.loads(body) for body, in db.execute("select body from mes.mail_outbox order by id")]


def with_mail(case):
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("insert into mes.mail_route values(1,'[\"quality@plant.test\"]','admin','2026-01-01T00:00:00+00:00')")


def objects(name):
    """The named entry begins to object: for the conditions whose facts are the subject of tests of their own."""
    def happen(case):
        case.monkeypatch.setattr(pass_stops, "CONDITIONS", tuple(
            replace(one, ask=lambda stops, given: LATER) if one.name == name else one for one in pass_stops.CONDITIONS))
    return happen


def an_action_nobody_can_read(case):
    """Damage of the file, which moves no mark."""
    from backend.tests.test_secondcheck_undo_2026_12_24 import set_action

    set_action(case.project, case.run, 1, 1, "{")


def a_defect_was_missed(case):
    """``line`` lets the stored evaluation allow every pass; now it says that the model missed a defect."""
    case.monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: dict(defects=30, missed=1))
    not_evaluated(case)


def the_line_was_refused(case):
    """The model was held, the line asked for its pass again and heard a re-check; then the hold ended."""
    hold(case.project)
    assert case.send().raise_for_status().json()["verdict"] == REVIEW
    with store.transaction(case.project) as state:
        state.pop(drift_watch.HOLD)


def another_rule(case):
    with store.transaction(case.project) as state:
        state["passRuleRevision"] = state.get("passRuleRevision", 0) + 1


def closed(name):
    """A version that ships this value of ``release_gate`` closed. What its first start tells is
    ``test_release_lock_copies.py``; here the record is found by the slow round."""
    return lambda case: case.monkeypatch.setattr(release_gate, name, False)


def settings(**changes):
    return lambda case: case.settings(**changes)


OWN, PERSON = photo(Case.automatic), photo(Case.by_person)
REGION = {inspection_region.KEY: dict(revision=1, include=[dict(kind="rect", points=[[0, 0], [.5, .5]])], exclude=[])}
# condition -> [(what, the record with a pass, what arises, is it seen at once)]. What no setting and no word on the
# picture shows (a file, time) is found by the slow round over all records.
TABLE = {
    "not_repeated": [],   # only an upgrade meets it: ``test_what_an_upgrade_changes_is_told_with_one_number``
    "second_person": [("the check is switched on", PERSON, waiting, True)],
    "inspection_there": [(
        "the inspection is gone", OWN, lambda case: (case.root / "run.sqlite").rename(case.root / "saved.sqlite"), False)],
    # A notice is made from the record of the ledger, which agrees with itself: the facts are the subject of
    # ``test_record_recovery_2026_12_23``.
    "ledger_agrees": [("the ledger says something else", OWN, objects("ledger_agrees"), False)],
    "actions_read": [("an action in its history that nobody can read", PERSON, an_action_nobody_can_read, False)],
    "unlinked_reject": [
        ("a reject nobody can link to its photo", OWN, unlinked_reject, False),
        ("a reject nobody can link to its photo, a line answer", line_pass, unlinked_reject, False)],
    # What the device says of its photo is the subject of ``test_line_capture_2026_12_22``.
    "capture": [("the photo is not proven to show the part", line_pass, objects("capture"), False)],
    "refused": [("the line was refused it, and the stop ended", line_pass, the_line_was_refused, True)],
    "line_basis": [("another pass criterion, a line answer", line_pass, another_rule, True)],
    "being_written": [("a stop on its way to the store", line_pass, objects("being_written"), False)],
    "basis": [("the record lost what it was judged by", OWN, without_basis, False)],
    "settings": [
        ("another operating model", OWN, another_model, True),
        ("another pass criterion", OWN, settings(passRuleRevision=7), True),
        ("another good label", OWN, settings(normalRevision=99), True),
        ("no good label", OWN, settings(normalLabelRequired=True), True)],
    "inspection_region": [("another region", OWN, settings(**REGION), True)],
    # The files are asked once for a photo's record: nothing at a record shows that a file was written.
    "model_files": [("other files of the same model", OWN, other_model_files, False)],
    "change_watch": [("held by the watch", OWN, lambda case: hold(case.project), True)],
    "line": [("the line no longer passes it", line_pass, objects("line"), False)],
    "stored_evaluation": [("the evaluation no longer allows it", OWN, a_defect_was_missed, False)],
    "region_evaluated": [("the region was not evaluated", OWN, objects("region_evaluated"), False)],
    "field_evidence": [("a stop from the field", OWN, objects("field_evidence"), False)],
    "rejected_elsewhere": [
        ("the same picture rejected", OWN, rejected_elsewhere, True),
        ("the same picture rejected, a person's pass", PERSON, rejected_elsewhere, True)],
    "release": [("no pass of the model alone any more", OWN, closed("AUTOMATIC_PASS"), False)],
    "completion_signal": [],   # how the photo came in is in its record from the first moment: it never was a pass
    "line_offered": [("no answer to a line any more", line_pass, closed("LINE"), False)],
}
ROWS = [pytest.param(*row[1:], id=f"{name}: {row[0]}") for name, rows in TABLE.items() for row in rows]


def test_every_condition_has_a_row():
    assert set(TABLE) == {condition.name for condition in pass_stops.CONDITIONS}


@pytest.mark.parametrize("stopped", ("never", "before it looked", "after it was queued", "during the transport", "after it was sent"))
@pytest.mark.parametrize("make,happen,at_once", ROWS)
def test_a_pass_that_was_told_and_is_none_any_more_is_corrected_once(
        make, happen, at_once, stopped, reviewers, line, monkeypatch):  # noqa: F811
    case = make(reviewers, line, monkeypatch)
    before = announced(case)
    if not at_once:
        monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)
    happen(case)
    if stopped == "before it looked":
        notice_follow._seen.clear()
    elif stopped == "after it was queued":
        notice_follow.follow(case.receiver.directory)
        notice_follow._seen.clear()
    elif stopped == "during the transport":
        with monkeypatch.context() as patch:
            def cut(url, payload, headers):
                case.receiver.sent.append(json.loads(payload))   # it may have arrived: nobody knows
                raise KeyboardInterrupt
            patch.setattr(decision_records.webhook_transport, "post", cut)
            with pytest.raises(KeyboardInterrupt):
                for _ in range(20):
                    decision_records.deliver(case.receiver.directory)
        notice_follow._seen.clear()
        arrived = [n for n in case.receiver.sent if n.get("decisionId") == case.record_id][before:]
        with decision_records.connection(case.receiver.directory) as db:
            db.execute("update mes.outbox set due=0")
        # The same notice again, under the same number: a receiver knows it has it.
        kept, case.receiver.sent[:] = list(case.receiver.sent), []
        drain(case)
        again = [n for n in case.receiver.sent if n.get("decisionId") == case.record_id]
        if arrived:
            assert [(n["verdict"], n["noticeRevision"]) for n in again] == [(n["verdict"], n["noticeRevision"]) for n in arrived]
        case.receiver.sent[:] = kept if arrived else kept + again
    drain(case)
    if stopped == "after it was sent":
        notice_follow._seen.clear()
        drain(case)
    assert told(case, before) == [REVIEW]
    listed, = [row for row in case.api.get(case.base + "/decisions?newestFirst=true").raise_for_status().json()["items"]
               if row["decisionId"] == case.record_id]
    assert listed["verdict"] == REVIEW


@pytest.mark.parametrize("since,then", (
    (lambda case: percent(case.api, case.base, 0), [PASS]),
    (lambda case: second_person(case.other, case.base, case.run), [PASS]),
    (lambda case: second_person(case.other, case.base, case.run, "NG"), []),
), ids=("the check is switched off", "the second person says good", "the second person says defect"))
def test_a_pass_that_begins_to_stand_is_told_once(since, then, reviewers, line, monkeypatch):  # noqa: F811
    case = PERSON(reviewers, line, monkeypatch)
    before = announced(case)
    waiting(case)
    drain(case)
    assert told(case, before) == [REVIEW]
    since(case)
    drain(case)
    notice_follow._seen.clear()
    drain(case)
    said = told(case, before + 1)
    assert [verdict for verdict in said if verdict == PASS] == then and len(said) == 1


def test_a_change_that_was_taken_back_before_it_was_told_is_no_notice(reviewers, line, monkeypatch):  # noqa: F811
    case = PERSON(reviewers, line, monkeypatch)
    before = announced(case)
    waiting(case)
    percent(case.api, case.base, 0)
    drain(case)
    assert told(case, before) == []
    waiting(case)
    notice_follow.follow(case.receiver.directory)   # queued, and not sent yet
    percent(case.api, case.base, 0)
    drain(case)
    assert told(case, before) == []


def test_a_change_of_the_record_itself_is_told_once(reviewers, line, monkeypatch):  # noqa: F811
    """What a person does queues its own notice: the comparison adds none."""
    case = PERSON(reviewers, line, monkeypatch)
    before = announced(case)
    stand.decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    drain(case)
    assert told(case, before) == [REJECT]
    notice_follow._seen.clear()
    drain(case)
    assert told(case, before) == [REJECT]


@pytest.mark.parametrize("happen,after", ((undone, REVIEW), (region_confirmed, REVIEW), (passed_again, REVIEW)),
                         ids=("an undo", "a region confirmed as a defect", "passed again after a reject elsewhere"))
def test_the_last_notice_says_what_the_list_says(happen, after, reviewers, line, monkeypatch):  # noqa: F811
    case = photo(Case.by_person_with_region)(reviewers, line, monkeypatch) if happen is region_confirmed else PERSON(
        reviewers, line, monkeypatch)
    before = announced(case)
    happen(case)
    drain(case)
    assert told(case, before)[-1:] == [after]


@pytest.mark.parametrize("on", (True, False))
def test_the_warning_before_the_setting_is_changed_names_the_notices(on, reviewers, line, monkeypatch):  # noqa: F811
    without_the_line_record(reviewers[3])
    case = Case(reviewers, monkeypatch)
    stand_in(monkeypatch, held_pass)
    case.run = upload(case.api, case.base, [f"part-{index}.png" for index in range(4)])
    summary = terminal(case.api, case.run)
    for pid, verdict in ((1, "OK"), (2, "OK"), (3, "NG")):
        stand.decide(case.api, case.run, summary, pid, verdict, 0, visibleMs=600).raise_for_status()
    ask = lambda value: case.api.get(  # noqa: E731
        case.base + "/review/settings/raise", params=dict(percent=value)).raise_for_status().json()
    assert ask(100)["notices"] == 0   # nothing was told yet
    drain(case)
    if not on:
        percent(case.api, case.base, 100)
        drain(case)
    said, count = ask(100 if on else 0), len(case.receiver.sent)
    assert {key: said[key] for key in ("notices", "waiting", "fallen", "ended", "standing")} == dict(
        notices=2, waiting=2 if on else 0, fallen=0, ended=2 if on else 0, standing=0 if on else 2)
    percent(case.api, case.base, 100 if on else 0)
    drain(case)
    assert [n["verdict"] for n in case.receiver.sent[count:]] == [REVIEW if on else PASS] * 2


def caught_by_one_person(case):
    """The gate of the model stands open on catches one person each confirmed; the pass of the case was given under it."""
    from backend.api.v2 import field_evidence
    from backend.tests.test_field_evidence import config, inspect

    rule, at = config("model"), "2026-12-01T00:00:00+00:00"
    with decision_records.connection(case.receiver.directory) as db:
        for index in range(1, field_evidence.needed(0, 0, rule["target"]) + 1):
            item = inspect(db, rule, f"{'c' * 32}-{index}", group=f"caught-{index}", score=.9)
            item.update(source="run", runId="c" * 32, rowId=index, humanVerdict="NG", verdict="불합격", modelId="model")
            item["overrideHistory"] = [dict(revision=1, pid=index, event="decision", decision="NG", previous=None, actor="member",
                                            at=at, act=dict(kind="decide", verdict="NG"))]
            decision_records.save(db, item)
        assert not field_evidence.permission(rule, field_evidence.read(db, rule["key"]))["reviewAllNormal"]
        db.execute("delete from mes.outbox")
        db.execute("update mes.decisions set body=json_set(body,'$.fieldAssignment',json(?)) where id=?",
                   (json.dumps(drawn(key=rule["key"], config=rule, wouldPass=True, automaticPass=True)), case.record_id))


def test_the_warning_counts_the_passes_of_the_model_that_rested_on_one_persons_catches(reviewers, line, monkeypatch):  # noqa: F811
    """Those catches are no evidence while they wait for their second person: the automatic pass closes, and what the
    model passed under it is a re-check. Switched off again, the catches count and the pass is one again."""
    case = OWN(reviewers, line, monkeypatch)
    before = announced(case)
    caught_by_one_person(case)

    def ask(value):
        with decision_records.connection(case.receiver.directory) as db:
            kept = [db.execute(f"select * from mes.{table}").fetchall() for table in (
                "field_summary", "field_policy", "field_checks", "field_review_state", "outbox")]
            said = case.api.get(case.base + "/review/settings/raise", params=dict(percent=value)).raise_for_status().json()
            assert kept == [db.execute(f"select * from mes.{table}").fetchall() for table in (
                "field_summary", "field_policy", "field_checks", "field_review_state", "outbox")]   # it was only asked
        return tuple(said[key] for key in ("waiting", "fallen", "ended", "standing", "notices"))

    assert ask(100) == (0, 1, 1, 0, 1)
    percent(case.api, case.base, 100)
    drain(case)
    assert told(case, before) == [REVIEW]
    row, = [row for row in case.api.get(case.base + "/decisions?newestFirst=true").raise_for_status().json()["items"]
            if row["decisionId"] == case.record_id]   # the model's own part of this pass is written in the ledger only
    assert (row["verdict"], row["recordedVerdict"]) == (REVIEW, PASS)
    assert ask(0) == (0, 0, 0, 1, 1)
    percent(case.api, case.base, 0)
    drain(case)
    assert told(case, before) == [REVIEW, PASS]


def test_the_setting_reaches_the_models_pass_of_a_line(reviewers, line, monkeypatch):  # noqa: F811
    """The catches of the line's model were confirmed by one person each. While they wait for their second person a new
    request would not pass, so what the line was answered is a re-check at every exit; the dialog says so before."""
    case = line_pass(reviewers, line, monkeypatch)
    before = announced(case)

    def ask(value):
        said = case.api.get(case.base + "/review/settings/raise", params=dict(percent=value)).raise_for_status().json()
        return tuple(said[key] for key in ("waiting", "fallen", "ended", "standing", "notices"))

    def listed():
        row, = [row for row in case.api.get(case.base + "/decisions?newestFirst=true").raise_for_status().json()["items"]
                if row.get("decisionId") == case.record_id]
        return row["verdict"], row["reasons"]

    assert ask(100) == (0, 1, 1, 0, 1)
    percent(case.api, case.base, 100)
    drain(case)
    assert told(case, before) == [REVIEW] and listed() == (REVIEW, ["pass_candidate_held"])
    assert ask(0) == (0, 0, 0, 1, 1)
    percent(case.api, case.base, 0)
    drain(case)
    assert told(case, before) == [REVIEW, PASS] and listed()[0] == PASS


def test_the_setting_is_followed_only_when_the_evidence_is_counted_with_it(reviewers, line, monkeypatch):  # noqa: F811
    """The settings and the evidence are stored one after the other. A sender that looks in between would compare the
    passes of the model with the evidence of before."""
    from backend.api.v2 import field_reviews

    case = OWN(reviewers, line, monkeypatch)
    before = announced(case)
    caught_by_one_person(case)
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 1e9)   # the slow round finds nothing for it
    with store.transaction(case.project) as state:
        state["secondCheckPercent"] = 100   # the server stops here: the evidence is not counted again
    with decision_records.connection(case.receiver.directory) as db:
        assert not field_reviews.is_current(db, store.metadata(case.project)[0])
    drain(case)
    assert told(case, before) == [REVIEW]


def move(case, *places, monkeypatch):
    """The manager changes the notice address on the screen."""
    monkeypatch.setattr(decision_records.webhook_transport, "destination", lambda url: None)   # nothing is looked up here
    for place in places:
        case.api.put(case.base + "/decision-webhook", json={"url": place}).raise_for_status()


FIRST, SECOND = "https://first.test/notices", "https://second.test/notices"


def test_another_address_is_told_what_became_of_the_passes(reviewers, line, monkeypatch):  # noqa: F811
    """Ruling N1: the address is not the identity of the receiver; usually the same system moved."""
    case = PERSON(reviewers, line, monkeypatch)
    before, asked, post = announced(case), [], case.receiver.post
    monkeypatch.setattr(decision_records.webhook_transport, "post", lambda url, *rest: asked.append(url) or post(url, *rest))
    move(case, FIRST, SECOND, monkeypatch=monkeypatch)
    drain(case)
    assert told(case, before) == []   # the address alone changes nothing about the passes
    waiting(case)
    drain(case)
    assert told(case, before) == [REVIEW] and set(asked) == {SECOND}


@pytest.mark.parametrize("sent", (False, True), ids=("not sent yet", "sent and not answered"))
def test_a_correction_that_waits_when_the_address_changes_arrives_there_once(sent, reviewers, line, monkeypatch):  # noqa: F811
    case = PERSON(reviewers, line, monkeypatch)
    before = announced(case)
    waiting(case)
    if sent:
        case.receiver.status = 503
        while len(told(case)) == before:
            decision_records.deliver(case.receiver.directory)
        case.receiver.status, before = 204, len(told(case))
    else:
        while not case.receiver.queued():
            notice_follow.follow(case.receiver.directory)
    move(case, SECOND, monkeypatch=monkeypatch)
    assert case.receiver.queued() == []
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)
    drain(case)
    assert told(case, before) == [REVIEW]


def test_a_round_trip_of_the_address_changes_neither_the_warning_nor_the_notices(reviewers, line, monkeypatch):  # noqa: F811
    case = PERSON(reviewers, line, monkeypatch)
    before = announced(case)
    ask = lambda: case.api.get(  # noqa: E731
        case.base + "/review/settings/raise", params=dict(percent=100)).raise_for_status().json()["notices"]
    assert ask() == 1
    move(case, FIRST, SECOND, FIRST, monkeypatch=monkeypatch)
    drain(case)
    assert ask() == 1 and told(case, before) == []
    waiting(case)
    drain(case)
    assert told(case, before) == [REVIEW]


def test_notices_that_are_refused_do_not_keep_the_others_waiting(reviewers, line, monkeypatch):  # noqa: F811
    """A receiver answers 404 for the records it does not know: each other correction still arrives in its turn, before
    any refused one is tried again."""
    case = PERSON(reviewers, line, monkeypatch)
    announced(case)
    ids, sent = many(case, 12), []
    known = ids[-1]

    def post(url, payload, headers):
        notice = json.loads(payload)
        sent.append(notice["decisionId"])
        return 204 if notice["decisionId"] == known else 404

    monkeypatch.setattr(decision_records.webhook_transport, "post", post)
    waiting(case)
    monkeypatch.setattr(decision_records, "retry_delay", lambda attempt: 0)   # every refused one is due again at once
    while len(sent) < 12:
        decision_records.deliver(case.receiver.directory)
    assert sorted(sent) == sorted(ids)
    with decision_records.connection(case.receiver.directory) as db:
        assert db.execute("select count(*) from mes.outbox").fetchone()[0] == 11   # tried again later, never given up


@pytest.mark.parametrize("happen,meanwhile", [(waiting, []), (rejected_elsewhere, [REVIEW])],
                         ids=["a setting", "a word that changes the record"])
def test_a_correction_waits_while_the_project_cannot_be_read_and_is_not_lost(happen, meanwhile, reviewers, line, monkeypatch):  # noqa: F811
    """The pass was told, then it stops being one, and the project file is broken before the sender looks. What only
    the project can say waits; a record that itself says re-check now needs no project, and its notice leaves."""
    case = PERSON(reviewers, line, monkeypatch)
    before = announced(case)
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)
    happen(case)
    manifest = case.receiver.directory.parent / "project.json"
    kept = manifest.read_bytes()
    manifest.write_text("{", encoding="utf-8")
    for _ in range(10):
        decision_records.deliver(case.receiver.directory)
    assert told(case, before) == meanwhile
    manifest.write_bytes(kept)
    drain(case)
    assert told(case, before) == [REVIEW]


def test_a_receiver_that_does_not_answer_gets_what_stands_when_it_does(reviewers, line, monkeypatch):  # noqa: F811
    """The pass may have arrived although nobody confirmed it: the correction follows all the same."""
    case = PERSON(reviewers, line, monkeypatch)
    case.receiver.status = 503
    drain(case)
    assert told(case)[-1:] == [PASS]
    before = len(told(case))
    waiting(case)
    case.receiver.status = 204
    with decision_records.connection(case.receiver.directory) as db:
        db.execute("update mes.outbox set due=0")
    drain(case)
    assert told(case, before) == [REVIEW]


@pytest.mark.parametrize("stopped", (False, True))
@pytest.mark.parametrize("on", (True, False))
def test_a_change_of_the_setting_for_more_records_than_one_step(on, stopped, reviewers, line, monkeypatch):  # noqa: F811
    """The receiver gets one notice for each record, the people one message for all, also when the sender is stopped
    after every step. The setting itself waits for none of it."""
    case = PERSON(reviewers, line, monkeypatch)
    announced(case)
    ids = many(case, 8)
    with_mail(case)
    monkeypatch.setattr(notice_follow, "STEP", 3)
    if not on:
        percent(case.api, case.base, 100)
        drain(case)
    start, sent = len(mails(case)), len(case.receiver.sent)
    percent(case.api, case.base, 100 if on else 0)
    assert len(case.receiver.sent) == sent   # nothing is sent inside the change
    for _ in range(60):
        if stopped:
            notice_follow._seen.clear()
        decision_records.deliver(case.receiver.directory)
    word = REVIEW if on else PASS
    assert sorted((n["decisionId"], n["verdict"]) for n in case.receiver.sent[sent:]) == [(i, word) for i in sorted(ids)]
    message, = mails(case)[start:]
    assert (message["type"], message["cause"], message["ended"], message["standing"]) == (
        "passes_changed", "setting", 8 * on, 8 * (not on))
    assert {item["decisionId"] for item in message["items"]} == set(ids)
    listed = case.api.get(message["list"]).raise_for_status().json()["items"]
    assert {row["decisionId"]: row["verdict"] for row in listed} == dict.fromkeys(ids, word)
    newest = case.api.get(case.base + "/operations-status").raise_for_status().json()["passesChanged"][0]
    assert (newest["kind"], newest["ended"], newest["standing"], len(newest["items"])) == ("setting", 8 * on, 8 * (not on), 8)


def test_one_change_has_one_number(reviewers, line, monkeypatch):  # noqa: F811
    """The dialog, the overview, the message and its list count every record that changed. How many of them the receiver
    is told of stands beside it as a part."""
    case = PERSON(reviewers, line, monkeypatch)
    announced(case)
    case.run = upload(case.api, case.base, ["second.png", "third.png"])
    summary = terminal(case.api, case.run)
    for pid in (1, 2):
        stand.decide(case.api, case.run, summary, pid, "OK", 0, visibleMs=600).raise_for_status()
    drain(case)
    with decision_records.connection(case.receiver.directory) as db:
        # Two of the three passes are from a time when nobody was told of a pass.
        db.execute("delete from mes.notice_told where id<>?", (case.record_id,))
    with_mail(case)
    for on in (True, False):
        dialog = case.api.get(case.base + "/review/settings/raise", params=dict(percent=100 * on)).raise_for_status().json()
        assert (dialog["ended"], dialog["standing"], dialog["notices"]) == (3 * on, 3 * (not on), 1)
        start = len(case.receiver.sent)
        percent(case.api, case.base, 100 * on)
        drain(case)
        assert len(case.receiver.sent) == start + 1
        shown = case.api.get(case.base + "/operations-status").raise_for_status().json()["passesChanged"][0]
        message = mails(case)[-1]
        for said in (shown, message):
            assert (said["ended"], said["standing"], said["notices"]) == (3 * on, 3 * (not on), 1)
        assert ("합격이던 기록 3건이" if on else "재검이던 기록 3건이") in message["message"] and "1건은 통보 주소에" in message["message"]
        listed = case.api.get(message["list"]).raise_for_status().json()["items"]
        assert [row["verdict"] for row in listed] == [REVIEW if on else PASS] * 3


def test_a_change_of_another_setting_counts_what_was_told_and_says_so(reviewers, line, monkeypatch):  # noqa: F811
    case = OWN(reviewers, line, monkeypatch)
    announced(case)
    with_mail(case)
    settings(passRuleRevision=7)(case)
    drain(case)
    message = mails(case)[-1]
    assert message["ended"] == 1 and "notices" not in message and "합격으로 통보한 기록 1건이 재검으로" in message["message"]


@pytest.mark.parametrize("make,count", [(PERSON, 3), (line_pass, 1)], ids=["photos", "a line answer"])
def test_lost_settings_end_what_was_told_with_one_number_until_they_are_read_again(
        make, count, reviewers, line, monkeypatch):  # noqa: F811
    """No pass can be confirmed without the settings. One failed reading is a busy moment and corrects nothing."""
    case = make(reviewers, line, monkeypatch)
    start = announced(case)
    if count > 1:
        many(case, count)
    with_mail(case)
    drain(case)

    def said():
        return [(mail["ended"], mail["standing"], mail["message"]) for mail in mails(case) if mail["type"] == "passes_changed"]
    with monkeypatch.context() as patch:
        patch.setattr(pass_stops, "settings_read", lambda project: False)
        pass_stops.settings_round(case.project)
        drain(case)
        assert told(case, start) == [] and said() == []
        for _ in range(2):   # and the round after that says nothing more
            pass_stops.settings_round(case.project)
            drain(case)
            assert told(case, start) == [REVIEW]
            assert said() == [(count, 0, f"프로젝트 설정을 읽을 수 없습니다. 합격으로 통보한 기록 {count}건이 재검으로 바뀌었습니다.")]
        assert not decision_records._published(case.receiver.directory, dict(decisionId=case.record_id))["verdict"] == PASS
    pass_stops.settings_round(case.project)
    drain(case)
    assert told(case, start) == [REVIEW, PASS]
    assert said()[1:] == [(0, count, f"프로젝트 설정을 다시 읽었습니다. 재검으로 통보한 기록 {count}건이 합격으로 확정되었습니다.")]


@pytest.mark.parametrize("begin", ["while the server runs", "at a start"])
def test_a_damaged_settings_file_ends_what_was_told_like_a_missing_one(reviewers, line, monkeypatch, begin):  # noqa: F811
    """The bytes of the file are damaged: every reading of it is an error of SQLite, not an answer."""
    from backend.api.v2 import carried
    from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart

    case = PERSON(reviewers, line, monkeypatch)
    start = announced(case)
    with damaged_settings(case.project):
        if begin == "at a start":
            _restart(case.project)
            assert carried.ready(case.project)
        else:
            for _ in range(2):
                pass_stops.settings_round(case.project)
        drain(case)
        assert told(case, start) == [REVIEW]
    pass_stops.settings_round(case.project)
    carried.settings_back(case.project)
    assert carried.ready(case.project)
    drain(case)
    assert told(case, start) == [REVIEW, PASS]


def test_a_new_verdict_does_not_wait_behind_many_corrections(reviewers, line, monkeypatch):  # noqa: F811
    case = PERSON(reviewers, line, monkeypatch)
    announced(case)
    many(case, 30)
    percent(case.api, case.base, 100)
    for _ in range(3):
        decision_records.deliver(case.receiver.directory)
    start = len(case.receiver.sent)
    run = upload(case.api, case.base, ["later.png"])
    terminal(case.api, run)
    for _ in range(4):
        decision_records.deliver(case.receiver.directory)
    sent = [notice["decisionId"] for notice in case.receiver.sent[start:]]
    assert f"{run_id(run)}-1" in sent and any(one.startswith(run_id(case.run)) for one in sent)
    drain(case)
    assert sum(notice["verdict"] == REVIEW and notice["decisionId"].startswith(run_id(case.run))
               for notice in case.receiver.sent) == 30


def test_the_message_to_people_has_the_number_and_the_list(reviewers, line, monkeypatch):  # noqa: F811
    from email import message_from_bytes, policy

    from backend.api.v2 import alert_mail

    case = PERSON(reviewers, line, monkeypatch)
    announced(case)
    many(case, 25)
    with_mail(case)
    waiting(case)
    drain(case)
    body, = mails(case)
    monkeypatch.setattr(alert_mail.mail_transport, "settings", lambda: dict(sender="vision@plant.test"))
    raw = alert_mail.compose(case.receiver.directory, body, 7, ["quality@plant.test"], "https://vision.plant.test")
    text = message_from_bytes(raw, policy=policy.default).get_content()
    assert "합격이던 기록 25건이 재검으로 바뀌었습니다." in text and "목록 (최근 20건 / 전체 25건)" in text
    assert text.count("지금 재검") == 20 and "part-" in text and "/operate" in text


@pytest.mark.parametrize("stopped", (False, True))
@pytest.mark.parametrize("compared", (False, True), ids=("as it was left", "with every record compared again"))
def test_what_an_upgrade_changes_is_told_with_one_number(compared, stopped, reviewers, line, monkeypatch):  # noqa: F811
    """The passes an earlier version took over end with the first start of this one (C1)."""
    case = photo(Case.repeated)(reviewers, line, monkeypatch)
    many(case, 8)
    with_mail(case)
    forget(case)
    monkeypatch.setattr(notice_follow, "STEP", 3)
    if compared:
        compared_again(case)
    for _ in range(60):
        if stopped:
            notice_follow._seen.clear()
        decision_records.deliver(case.receiver.directory)
    number, = numbers(case)
    message, = [mail for mail in mails(case) if mail["type"] == "passes_changed"]
    assert number["cause"] == message["cause"] == "upgrade" and number["ended"] == message["ended"] == 8
    assert number["standing"] == 0 and "items" not in number   # no name of a photo leaves the server
    assert [n for n in case.receiver.sent[1:] if "decisionId" in n] == []   # no notice for each record
    listed = case.api.get(number["list"]).raise_for_status().json()["items"]
    assert len(listed) == 8 and {row["verdict"] for row in listed} == {REVIEW}
    shown, = case.api.get(case.base + "/operations-status").raise_for_status().json()["passesChanged"]
    assert (shown["kind"], shown["ended"], len(shown["items"])) == ("upgrade", 8, 8)


def test_a_number_counts_each_record_that_it_covers_once(reviewers, line, monkeypatch):  # noqa: F811
    """The records that the one notice stands for are the ones in its two numbers: none beside them, and none in both."""
    case = photo(Case.repeated)(reviewers, line, monkeypatch)
    many(case, 4)
    forget(case)
    compared_again(case)
    drain(case)
    number, = numbers(case)
    with decision_records.connection(case.receiver.directory) as db:
        covered = db.execute("""select i.id,i.verdict from mes.notice_change_items i join mes.notice_told t using(id)
                                where i.change=? and t.counted=i.change""", (number["change"],)).fetchall()
    said = [verdict for _, verdict in covered]
    assert len({identifier for identifier, _ in covered}) == len(covered) == number["ended"] + number["standing"] > 1
    assert (said.count(REVIEW), said.count(PASS)) == (number["ended"], number["standing"])


def test_after_the_number_each_record_is_told_again(reviewers, line, monkeypatch):  # noqa: F811
    case = photo(Case.repeated)(reviewers, line, monkeypatch)
    forget(case)
    compared_again(case)
    drain(case)
    assert numbers(case)[0]["ended"] == 1 and told(case) == [PASS]
    row, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    stand.decide(case.api, case.run, case.api.get(case.run).json(), 1, "OK", row["decisionRevision"], override=True,
                 visibleMs=600).raise_for_status()
    drain(case)
    assert told(case, 1) == [PASS]
    waiting(case)
    drain(case)
    assert told(case, 1) == [PASS, REVIEW] and len(numbers(case)) == 1


def test_a_reject_does_not_wait_for_the_number_of_an_upgrade(reviewers, line, monkeypatch):  # noqa: F811
    case = PERSON(reviewers, line, monkeypatch)
    forget(case)
    monkeypatch.setattr(notice_follow, "first_start", lambda directory, change: False)   # it is not done yet
    stand.decide(case.api, case.run, case.summary, 1, "NG", 1, override=True).raise_for_status()
    decision_records.deliver(case.receiver.directory)
    assert told(case, 1) == [REJECT]


@pytest.mark.parametrize("make", (OWN, line_pass), ids=("a photo", "a line answer"))
def test_a_lock_that_a_new_version_ships_shut_and_a_later_one_opens(make, reviewers, line, monkeypatch):  # noqa: F811
    """A version with a new condition adds one name to ``CHANGES``. Shut: the passes it stops are one number. Opened by
    a later version: the passes that stand again are one number."""
    case = make(reviewers, line, monkeypatch)
    before, conditions = announced(case), pass_stops.CONDITIONS
    objects("line" if make is line_pass else "field_evidence")(case)
    monkeypatch.setattr(notice_follow, "CHANGES", (*notice_follow.CHANGES, "lock-shut"))
    drain(case)
    monkeypatch.setattr(pass_stops, "CONDITIONS", conditions)
    monkeypatch.setattr(notice_follow, "CHANGES", (*notice_follow.CHANGES, "lock-open"))
    drain(case)
    assert [(n["change"], n["ended"], n["standing"], n["lines"]) for n in numbers(case)] == [
        ("lock-shut", 1, 0, int(make is line_pass)), ("lock-open", 0, 1, int(make is line_pass))]
    assert told(case, before) == []


def test_a_project_without_an_earlier_pass_is_told_nothing_of_an_upgrade(reviewers, line, monkeypatch):  # noqa: F811
    case = PERSON(reviewers, line, monkeypatch)
    drain(case)
    assert not numbers(case) and case.api.get(case.base + "/operations-status").raise_for_status().json()["passesChanged"] == []


def test_who_works_on_what_compares_nothing_again(reviewers, line, monkeypatch):  # noqa: F811
    case = PERSON(reviewers, line, monkeypatch)
    announced(case)
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 3600)
    drain(case)
    with store.transaction(case.project) as state:
        state["reviewClaims"] = {}
        state["accessHistory"] = [dict(at="2026-01-01T00:00:00+00:00", event="opened")]
    monkeypatch.setattr(notice_follow, "_differing", lambda directory, db, rows: pytest.fail("compared") if rows else ({}, set()))
    notice_follow.follow(case.receiver.directory)
    assert run_id(case.run) in case.record_id




@contextmanager
def orientation_check(case, monkeypatch):
    """The check of photo orientations runs, and no evaluation of the operating model says anything until it has ended."""
    from threading import Event

    from backend.api.v2 import evaluation_orientation as orientation

    free, entered, given = Event(), Event(), designation.pass_criterion

    def pause(*_):
        entered.set()
        assert free.wait(60)

    def criterion(*args, **known):
        found = given(*args, **known)
        return found if orientation.supposing() else dict(found, rule="held")

    assert orientation.idle(60)
    with monkeypatch.context() as patch:
        patch.setattr(orientation, "check_project", pause)
        orientation.schedule(case.project)
        try:
            assert entered.wait(20)
            patch.setattr(designation, "pass_criterion", criterion)
            yield
        finally:
            patch.setattr(designation, "pass_criterion", given)
            free.set()
            assert orientation.idle(60)


def three_files(case, target):
    from backend.api.v2 import live_copies

    passed = target / PASS
    passed.mkdir(parents=True)
    copies = [(n, f"{n}-part.png", f"part-{n}.png", PASS) for n in range(1, 4)]
    with decision_records.connection(case.receiver.directory) as db:
        for _, name, *_ in copies:
            (passed / name).write_bytes(b"photo")
        place = target.stat()
        live_copies.plan(db, run_id(case.run), str(target), copies, snapshot="",
                          output=f"{place.st_dev}:{place.st_ino}")
        live_copies.published(db, run_id(case.run), "")
    return passed


def test_three_model_passes_wait_for_orientation_at_upgrade(reviewers, line, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import live_copies

    case = photo(Case.automatic)(reviewers, line, monkeypatch)
    announced(case)
    many(case, 3)
    forget(case)
    directory, passed = case.receiver.directory, three_files(case, tmp_path / "copies")
    with orientation_check(case, monkeypatch):
        live_copies.starting(case.project)
        for _ in range(3):
            notice_follow.follow(directory)
            assert live_copies._compare_due(case.project) == 0
        assert str(directory) in live_copies._starting
        assert len(list(passed.iterdir())) == 3
        assert not case.receiver.queued() and not numbers(case)
    drain(case)
    live_copies._compare_due(case.project)
    assert str(directory) not in live_copies._starting
    assert not numbers(case) and told(case) == [PASS]
    assert len(list(passed.iterdir())) == 3


@pytest.mark.parametrize("another_reason", (False, True), ids=("only the check is open", "held by the watch as well"))
def test_a_pass_that_ended_leaves_while_the_orientation_check_runs(another_reason, reviewers, line, monkeypatch, tmp_path):  # noqa: F811
    """R460. What ended for another reason leaves with its notice at once. What only waits for the check stays, and no file
    is moved because of the check and moved back after it."""
    from backend.api.v2 import live_copies

    case = photo(Case.automatic)(reviewers, line, monkeypatch)
    before = announced(case)
    many(case, 3)
    three_files(case, tmp_path / "copies")
    live_copies._compare_due(case.project)
    moves, queue = [], live_copies._queue

    def counted(db, copy, now, *args, **known):
        done = queue(db, copy, now, *args, **known)
        if done:
            moves.append((copy["pid"], now.label))
        return done

    monkeypatch.setattr(live_copies, "_queue", counted)
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)
    out = [(1, REVIEW), (2, REVIEW), (3, REVIEW)] if another_reason else []
    with orientation_check(case, monkeypatch):
        drain(case)
        live_copies._compare_due(case.project)
        assert moves == [] and told(case, before) == []
        if another_reason:
            hold(case.project)
        for _ in range(3):
            live_copies._compare_due(case.project)
        drain(case)
        assert sorted(moves) == out and told(case, before) == [REVIEW] * another_reason
    for _ in range(3):
        live_copies._compare_due(case.project)
    drain(case)
    assert sorted(moves) == out and told(case, before) == [REVIEW] * another_reason


def test_what_the_check_finds_ends_the_passes_after_it(reviewers, line, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import live_copies

    case = photo(Case.automatic)(reviewers, line, monkeypatch)
    before = announced(case)
    many(case, 3)
    three_files(case, tmp_path / "copies")
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)
    with orientation_check(case, monkeypatch):
        assert live_copies._compare_due(case.project) == 0
        drain(case)
    given = designation.pass_criterion   # it found turned photos: the evaluation allows no pass
    monkeypatch.setattr(designation, "pass_criterion", lambda *args, **known: dict(given(*args, **known), rule="held"))
    assert live_copies._compare_due(case.project) == 3
    drain(case)
    assert told(case, before) == [REVIEW]
