"""Fourth reading of the long waits, first part: what the table of delivery receipts is filled with at the first opening of a
ledger of an earlier version (R799; docs/rebuild/crosscheck-longlocks-2026-12-30.md)."""
from contextlib import closing
import json
import shutil
import sqlite3
import time

import pytest

from backend import restore_notices, upgrade_return
from backend.api.v2 import decision_records, notice_follow
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401
    PASS, REJECT, REVIEW, floor, stored_evaluation_pass, team,
)
from backend.tests.test_crosscheck_longlocks_second_2026_12_30 import Told
from backend.tests.test_upgrade_changes_2026_12_23 import LEDGER, site  # noqa: F401
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

AT = "2026-12-10T00:00:00+00:00"
KEY = "run-1"


def said(*words):
    """The history of an inspection as both published versions write it: one row for each action."""
    return [dict(pid=1, revision=n + 2, event="decision" if word else "undo", previous=before, decision=word, actor="a", at=AT)
            for n, (before, word) in enumerate(zip((None, *words), words))]


def record(verdict, *words, model="REVIEW", first_release=False, **more):
    """A run record of the published version of 2026-12-17. The first one of 2026-12-04 kept no initialVerdict and no
    modelWouldPass."""
    body = dict(decisionId=KEY, runId="run", rowId=1, source="run", time=AT, modelId="m", modelVerdict=model,
                humanVerdict=words[-1] if words else None, verdict=verdict, overrideHistory=said(*words),
                decisionSourceRun=None, carriedDecision=None, reasons=[])
    if not first_release:
        body.update(initialVerdict={"OK": PASS, "NG": REJECT}.get(model, REVIEW), modelWouldPass=model == "OK")
    return {**body, **more}


def published(where, body, *, hook=True, actor=True, revision=False, first_release=False, waiting=(), attempts=()):
    """The ledger of a published version, with the tables it made."""
    with closing(sqlite3.connect(where / decision_records.FILE)) as db, db:
        db.execute("create table decisions(id text primary key, at text, body text)")
        db.execute("create table hook_actor(id integer primary key, actor text)")
        db.execute("create table hook(id integer primary key, url text, secret text)")
        db.execute("""create table outbox(id integer primary key autoincrement, body text, attempts integer default 0,
                                         due real default 0)""")
        db.execute("""create table delivery_attempts(id integer primary key, outbox_id integer, at text, attempt integer,
                                                    http_status integer, error text)""")
        if not first_release:
            db.execute("create table hook_revision(id integer primary key, revision text not null)")
        if body is not None:
            db.execute("insert into decisions values(?,?,?)", (KEY, AT, json.dumps(body, ensure_ascii=False)))
        if hook:
            db.execute("insert into hook values(1,'','')")
        if actor:
            db.execute("insert into hook_actor values(1,'admin')")
        if revision:
            db.execute("insert into hook_revision values(1,'r')")
        db.executemany("insert into outbox(body,attempts,due) values(?,?,?)", (
            (json.dumps(notice, ensure_ascii=False), tries, due) for notice, tries, due in waiting))
        db.executemany("insert into delivery_attempts(outbox_id,at,attempt,http_status) values(?,?,1,?)",
                       ((oid, AT, status) for oid, status in attempts))


def warned(where):
    decision_records.forget(where)
    with decision_records.connection(where) as db:
        return db.execute("select 1 from mes.notice_corrections where id=?", (KEY,)).fetchone() is not None


def withdrawn_by_the_published_version(tmp_path, body, decision, details):
    """``withdraw_prediction`` as it is: the published version has the same lines. It says itself that it notifies no line."""
    aside = tmp_path / "aside"
    aside.mkdir()
    with decision_records.connection(aside) as db:
        db.execute("create table main.withdrawn_records(pid integer primary key, body text not null)")
        db.execute("insert into mes.decisions values(?,?,?)", (KEY, AT, json.dumps(body, ensure_ascii=False)))
        decision_records.withdraw_prediction(db, "run", 1, decision, details)
        return json.loads(db.execute("select body from mes.decisions where id=?", (KEY,)).fetchone()[0])


# ---------------------------------------------------------------- 1. a pass that left, and the mark that shows it

@pytest.mark.parametrize("body", [
    pytest.param(record(REVIEW, "OK", None), id="a person's pass undone"),
    pytest.param(record(REJECT, "OK", "NG"), id="a person's pass rejected"),
    pytest.param(record(REVIEW, "NG", "OK", "NG", None), id="a pass at an earlier revision"),
    pytest.param(record(REJECT, "NG", model="OK"), id="the model's pass rejected"),
    pytest.param(record(REVIEW, "NG", None, model="OK", reasons=["changed_evidence"]), id="the model's pass rejected and undone"),
    pytest.param(record(REJECT, "OK", "NG", first_release=True), id="first release, a person's pass rejected"),
    pytest.param(record(REJECT, "NG", source="api", initialVerdict=PASS), id="a line answer of pass rejected"),
    pytest.param(record(REVIEW, humanVerdict="OK", reasons=["changed_evidence"], carriedDecision=dict(decision="OK")),
                 id="a repeated pass that is held"),
])
def test_a_pass_that_left_is_warned_of(tmp_path, body):
    published(tmp_path, body)
    assert warned(tmp_path)


@pytest.mark.parametrize("decision, details", [(None, dict(needsReview=True, inputIssue="multiple_frames")),
                                               (None, dict(needsReview=True, modelInputIssue=True)),
                                               ("NG", dict(needsReview=False, modelInputIssue=True))],
                         ids=["unreadable photo", "model of old inputs", "model of old inputs, rejected"])
@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "LL19: the published version withdrew the model's pass without a notice and took every mark of the condition away"))
def test_a_pass_that_the_published_version_withdrew_by_itself(tmp_path, decision, details):
    before = record(REJECT if decision else PASS, *([decision] if decision else []), model="OK")
    body = withdrawn_by_the_published_version(tmp_path, before, decision, details)
    assert body["verdict"] == (REJECT if decision else REVIEW) and body["initialVerdict"] == REVIEW
    published(tmp_path, body, attempts=[(1, 204)])
    assert warned(tmp_path)


@pytest.mark.parametrize("body", [
    pytest.param(record(REJECT, "NG", model="OK", first_release=True), id="rejected"),
    pytest.param(record(REVIEW, "NG", None, model="OK", first_release=True, reasons=["changed_evidence"]), id="and undone"),
])
@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "LL20: a record of the first release has no initialVerdict; only modelVerdict says that the model had passed the photo"))
def test_a_model_pass_of_the_first_release(tmp_path, body):
    published(tmp_path, body, first_release=True, waiting=[(body, 3, time.time() + 60)], attempts=[(1, 204), (2, 503)])
    assert warned(tmp_path)


@pytest.mark.parametrize("sorting", [False, True])
def test_a_notice_of_a_pass_whose_record_is_gone(tmp_path, sorting):
    notice = record("분류 · " + PASS if sorting else PASS, "OK", **(dict(sorting=True) if sorting else {}))
    published(tmp_path, None, waiting=[(notice, 1, time.time() + 60)])
    assert warned(tmp_path) is not sorting


# ---------------------------------------------------------------- 2. did a receiver ever exist

def test_a_receiver_that_the_published_version_removed(tmp_path):
    published(tmp_path, record(REJECT, "OK", "NG"), hook=False, revision=True)
    assert warned(tmp_path)


def test_a_restored_backup_whose_address_was_taken_out(tmp_path):
    """The restore deletes the address and who entered it. The attempts stay."""
    published(tmp_path, record(REJECT, "OK", "NG"), hook=False, actor=False, attempts=[(2, 204)])
    assert warned(tmp_path)


def test_a_pass_that_stands_at_the_update_after_the_receiver_was_removed(tmp_path):
    published(tmp_path, record(PASS, "OK"), hook=False, revision=True)
    assert not warned(tmp_path)
    with decision_records.connection(tmp_path) as db:
        assert decision_records.correction_due(db, KEY) == decision_records.CORRECTION_WARNING


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "LL21: the first release removed a receiver with its queue and attempts and kept only hook_actor, which is not asked"))
def test_a_receiver_that_the_first_release_removed(tmp_path):
    published(tmp_path, record(REJECT, "OK", "NG", first_release=True), hook=False, first_release=True)
    assert warned(tmp_path)


# ---------------------------------------------------------------- 3. the end of the warning

def test_the_warning_until_the_receiver_confirms(floor, monkeypatch):  # noqa: F811
    told = Told(floor, monkeypatch)
    floor.say(told.part, None)
    with decision_records.connection(told.directory) as db:   # as the published version left it
        db.execute("update mes.outbox set revision=null,sent=''")
        db.execute("delete from mes.decision_revisions")
        for kind in ("trigger", "table"):
            for name, in db.execute("select name from mes.sqlite_master where type=? and name glob 'notice_*'", (kind,)).fetchall():
                db.execute(f'drop {kind} mes."{name}"')
        db.execute("drop trigger if exists mes.queued_pass")

    def restarted():
        notice_follow._seen.pop(str(told.directory), None)
        told.first_opening()
        return told.warned()

    assert restarted() == [True] * 3
    told.receiver.status = 503
    before = len(told.receiver.verdicts(told.part.run))
    told.send(REVIEW)
    assert len(told.receiver.verdicts(told.part.run)) > before
    assert restarted() == [True] * 3
    told.reopened()   # a second update that makes the list again
    assert restarted() == [True] * 3
    restore_notices._tell_again(told.directory.parents[2])
    assert restarted() == [True] * 3
    told.receiver.status = 204
    for _ in range(30):
        told.send()
        if told.told() == (REVIEW, 1):
            break
    assert told.told() == (REVIEW, 1)
    assert restarted() == [False] * 3
    told.reopened()
    assert restarted() == [False] * 3


def test_the_same_warnings_after_a_return_and_another_update(tmp_path):
    published(tmp_path, record(REJECT, "OK", "NG"))
    shutil.copy(tmp_path / decision_records.FILE, tmp_path / "kept")
    assert warned(tmp_path)
    for name in ("", "-wal", "-shm"):
        (tmp_path / (decision_records.FILE + name)).unlink(missing_ok=True)
    shutil.copy(tmp_path / "kept", tmp_path / decision_records.FILE)
    assert warned(tmp_path)


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "LL23: a correction that the receiver confirmed before the update is warned of, and only a new verdict ends it"))
def test_a_correction_that_was_confirmed_before_the_update(tmp_path):
    """The published version deletes a notice of a decision only when the receiver took it, or with a change of the address.
    This address was never changed, and nothing waits: the receiver has the reject."""
    published(tmp_path, record(REJECT, "OK", "NG"), attempts=[(1, 204), (2, 204)])
    assert not warned(tmp_path)


# ---------------------------------------------------------------- 4. a decision that never was a pass

@pytest.mark.parametrize("body", [
    pytest.param(record(REJECT, model="NG"), id="reject at revision 1"),
    pytest.param(record(REJECT, "NG"), id="a person's reject"),
    pytest.param(record(REVIEW, "NG", None), id="re-check at revision 2"),
    pytest.param(record(REVIEW, model="NG", reasons=["reject_suspended"]), id="a held reject"),
    pytest.param(record(REVIEW, modelWouldPass=True), id="a held candidate"),
    pytest.param(record(REVIEW, first_release=True), id="first release, re-check"),
    pytest.param(record(REJECT, "NG", first_release=True), id="first release, a person's reject"),
    pytest.param(record(REJECT, humanVerdict="NG", carriedDecision=dict(sourceRun="r", decision="NG")), id="a repeated reject"),
    pytest.param(record("분류 · A", sorting=True, humanVerdict="A"), id="sorting"),
    pytest.param(record(REJECT, humanVerdict="NG", model="OK", carriedDecision=dict(sourceRun="r", decision="NG")),
                 marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
                     "LL22: the initialVerdict of a run is the model's; the photo was a reject from its first notice on")),
                 id="a repeated reject of a photo the model would pass"),
])
def test_what_never_was_a_pass_gets_no_warning(tmp_path, body):
    published(tmp_path, body, waiting=[(body, 1, time.time() + 60)], attempts=[(1, 503)])
    assert not warned(tmp_path)


# ---------------------------------------------------------------- 5. the return after a first start

@pytest.mark.parametrize("worked", [False, True])
def test_a_return_after_the_first_opening(opened_release, site, worked):  # noqa: F811
    data, checkout = site
    with decision_records.connection((data / LEDGER).parent) as db:
        first = db.execute("select count(*) from mes.trend_waiting_changes").fetchone()[0]
        if worked:
            body = record(REJECT, "NG", time="2027-01-01T00:00:00+00:00")
            db.execute("insert into mes.decisions values(?,?,?)", (KEY, body["time"], json.dumps(body, ensure_ascii=False)))
            from backend.api.v2 import operation_trends
            operation_trends.record(db, body)
            print("CHANGES", first, db.execute("select id from mes.trend_waiting_changes").fetchall())
    upgrade_return.mark(data, checkout, phase="starting")
    if worked:
        with pytest.raises(upgrade_return.LossNotAccepted):
            upgrade_return.put_back(data, checkout)
        assert (data / LEDGER).is_file()
    else:
        upgrade_return.put_back(data, checkout)


# ---------------------------------------------------------------- LL19 and LL20 with a receiver and the pages

@pytest.mark.parametrize("how", ["withdrawn by the published version", "rejected in the first release"])
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="LL19, LL20: the receiver holds the pass and no page says it")
def test_a_person_hears_of_a_pass_that_the_receiver_still_holds(opened_release, floor, monkeypatch, how):  # noqa: F811
    from backend.tests.test_crosscheck_paths import allow_exception
    from backend.tests.test_crosscheck_verdict import model_pass, stand_in

    deliver = decision_records.deliver
    monkeypatch.setattr(decision_records, "deliver", lambda directory: False)
    stand_in(monkeypatch, model_pass)
    if allow_exception(floor.api, floor.base).status_code != 200:
        pytest.fail("no automatic pass")
    receiver = Receiver(monkeypatch, floor.project)
    part = floor.copied("sorted")
    key = f"{part.id}-{part.pid}"
    floor.check(part, PASS)
    for _ in range(30):
        with decision_records.connection(receiver.directory) as db:
            db.execute("update mes.outbox set due=case when json_extract(body,'$.decisionId')=? then 0 else ? end",
                       (key, time.time() + 600))
        deliver(receiver.directory)
        if receiver.verdicts(part.run):
            break
        time.sleep(.1)
    if receiver.verdicts(part.run) != [PASS]:
        pytest.fail(f"set-up: {receiver.verdicts(part.run)}")
    if how.startswith("rejected"):
        receiver.status = 503
        floor.say(part, "NG", override=True)
    root = receiver.directory / "inspections" / part.id
    with closing(sqlite3.connect(root / "run.sqlite", timeout=30)) as db, db:
        decision_records.begin_run_write(db, root)
        if how.startswith("withdrawn"):
            db.execute("create table if not exists main.withdrawn_records(pid integer primary key, body text not null)")
            details = dict(json.loads(db.execute("select details from evidence where pid=?", (part.pid,)).fetchone()[0]),
                           needsReview=True, modelInputIssue=True)
            db.execute("update evidence set details=? where pid=?", (json.dumps(details), part.pid))
            decision_records.withdraw_prediction(db, part.id, part.pid, None, details)
        else:
            db.execute("update mes.decisions set body=json_remove(body,'$.initialVerdict','$.modelWouldPass') where id=?", (key,))
        for kind in ("trigger", "table"):
            for name, in db.execute("select name from mes.sqlite_master where type=? and name glob 'notice_*'", (kind,)).fetchall():
                db.execute(f'drop {kind} mes."{name}"')
        db.execute("drop trigger if exists mes.queued_pass")
    decision_records.forget(receiver.directory)
    photo, = [row for row in floor.api.get(part.run + "/photos").json()["items"] if row["id"] == part.pid]
    answers = photo, floor.api.get(part.run).json(), floor.api.get(floor.base + "/operations-status").json()
    print("HELD", how, "receiver", receiver.verdicts(part.run), "now", photo.get("verdict"), photo.get("decision"),
          [bool(answer.get("correctionWarning")) for answer in answers])
    assert [bool(answer.get("correctionWarning")) for answer in answers] == [True] * 3
