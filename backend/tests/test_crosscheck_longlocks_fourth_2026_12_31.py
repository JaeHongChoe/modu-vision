"""Fourth reading of the long waits, first part: what the table of delivery receipts is filled with at the first opening of a
ledger of an earlier version (R799; docs/rebuild/crosscheck-longlocks-2026-12-30.md)."""
import ast
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest

from backend import restore_notices, upgrade_return
from backend.api.v2 import carried, decision_records, legacy_notices, notice_follow, unstarted
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401
    PASS, REJECT, REVIEW, floor, percent, stored_evaluation_pass, team,
)
from backend.tests.test_crosscheck_longlocks_second_2026_12_30 import Told
from backend.tests.test_crosscheck_longlocks_third_2026_12_31 import released, said_where, watching, withdrawn  # noqa: F401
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


def test_a_correction_that_was_confirmed_before_the_update(tmp_path, monkeypatch):
    """A restore can put even a complete sequence of confirmations back. Only the new offer ends the warning."""
    from backend.tests.test_upgrade_receipt_history import confirm_offer

    published(tmp_path, record(REJECT, "OK", "NG"), attempts=[(1, 204), (2, 204)])
    assert warned(tmp_path)
    confirm_offer(tmp_path, monkeypatch, REJECT)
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


# ================================================================ part 1b: the second attempt (legacy_notices)

FIRST = "1eb724fa74f1403d8def1695837ec59bdf05b1fe"


def of_the_first_release(path, names=None):
    """The published functions themselves, as ``test_published_receipts`` reads them."""
    source = subprocess.run(["git", "show", f"{FIRST}:{path}"], cwd=Path(__file__).resolve().parents[2], capture_output=True)
    if source.returncode:
        if os.environ.get("RECEIPT_FETCH_FAILED") == "1" and subprocess.run(
                ["git", "cat-file", "-e", FIRST + "^{commit}"], cwd=Path(__file__).resolve().parents[2],
                capture_output=True).returncode:
            pytest.skip("Could not fetch the published notice writers from the public repository")
        source.check_returncode()
    tree = ast.parse(source.stdout)
    values = dict(vars(decision_records), __package__="backend.api.v2") if names else dict(__name__="of_the_first_release")
    if names:
        tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    exec(compile(tree, path, "exec"), values)
    return SimpleNamespace(**values)


class FirstRelease:
    """A project of the first release: its ledger, its sender and its backup. ``heard``: what the receiver was sent, in order."""

    def __init__(self, where, monkeypatch):
        self.data, self.heard = where / "data", []
        self.directory = self.data / "projects" / "p" / "v2"
        self.directory.mkdir(parents=True)
        self.old = of_the_first_release("backend/api/v2/decision_records.py", {"attach", "connection", "save", "deliver"})
        self.tool = of_the_first_release("backend/team_restore.py")
        self.archive = where / "backup.tar.gz"
        monkeypatch.setattr(decision_records.webhook_transport, "post",
                            lambda url, payload, headers: self.heard.append(json.loads(payload)) or 204)

    def address(self):   # the statements of ``configure``
        with self.old.connection(self.directory) as db:
            db.execute("insert or replace into mes.hook_actor values(1,'admin')")
            for table in ("hook", "outbox", "delivery_attempts"):
                db.execute(f"delete from mes.{table}")
            db.execute("insert into mes.hook values(1,'https://mes.invalid/','s')")

    def say(self, verdict, *words, key=KEY):
        with self.old.connection(self.directory) as db:
            self.old.save(db, record(verdict, *words, first_release=True, decisionId=key, modelId=None))
        self.old.deliver(self.directory)

    def restored(self):
        shutil.rmtree(self.data)
        self.tool.restore(self.data, self.archive)

    def holds(self):
        return [notice["verdict"] for notice in self.heard if notice["decisionId"] == KEY][-1]


@pytest.mark.parametrize("address", ["in the backup", "entered after the backup"])
def test_a_pass_that_was_told_after_the_backup_that_was_restored(tmp_path, monkeypatch, address):
    """The backup of the first release keeps the address, who entered it and the attempts, and its restore marks nothing."""
    old = FirstRelease(tmp_path, monkeypatch)
    if address == "in the backup":
        old.address()
    old.say(PASS, "OK")
    old.say(REJECT, "OK", "NG")
    old.tool.backup(old.data, old.archive)
    if address != "in the backup":
        old.address()
    old.say(PASS, "OK", "NG", "OK")
    if old.holds() != PASS:
        pytest.fail(f"set-up: {old.heard}")
    old.restored()
    if address != "in the backup":
        old.address()
        for n in (2, 3):
            old.say(REJECT, "NG", key=f"run-{n}")
    decision_records.forget(old.directory)
    with decision_records.connection(old.directory) as db:
        told = db.execute("select verdict,sure from mes.notice_told where id=?", (KEY,)).fetchone()
        now = json.loads(db.execute("select body from mes.decisions where id=?", (KEY,)).fetchone()[0])["verdict"]
    print("RESTORED", address, "receiver holds", old.holds(), "ledger says", now, "entry", told, "warned", warned(old.directory))
    assert now == REJECT and warned(old.directory)


def offers(where, body):
    """Would a round send this record's present verdict? The settings are left out: no such record says pass."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(notice_follow, "_lost", lambda directory: True)
        with decision_records.connection(where) as db:
            return bool(notice_follow._differing(where, db, [(KEY, "", 0, None, json.dumps(body, ensure_ascii=False))])[0])


def run_file(where, mode="inspection"):
    path = where / "inspections" / "run" / "run.sqlite"
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(mode=mode)),))
        db.execute("create table withdrawn_records(pid integer primary key, body text not null)")
    return path


@pytest.mark.parametrize("words", [(), ("A",)], ids=["nobody decided", "a person named the class"])
@pytest.mark.parametrize("mode", ["inspection", "sorting"])
def test_every_entry_is_offered(tmp_path, mode, words):
    """Ruling D. The first release wrote 재검 for every class and no ``sorting``."""
    body = record(REVIEW, *words, model=None, first_release=True, prediction="A", reasons=["no_verdict"])
    published(tmp_path, body, first_release=True)
    run_file(tmp_path, mode)
    entered, offered = warned(tmp_path), offers(tmp_path, body)
    print("OFFER", mode, words, "entered", entered, "offered", offered)
    assert offered or not entered


# ---------------------------------------------------------------- the text from before a withdrawal

WITHDRAWN = dict(modelWouldPass=None, reasons=["legacy_model_inputs"], initialVerdict=REVIEW, modelVerdict="REVIEW")


@pytest.mark.parametrize("form", ["whole", "locked", "no table", "no row", "no file", "a link", "its folder is a link",
                                  "of another run", "of another decision", "damaged text", "damaged file", "no run number",
                                  "it said pass", "a person passed it since"])
def test_the_text_from_before_a_withdrawal(tmp_path, monkeypatch, form):
    before = record(REVIEW, "NG", None)
    now = record(REVIEW, "NG", None, **WITHDRAWN)
    if form == "it said pass":
        before = record(PASS, model="OK")
        now = record(REVIEW, **WITHDRAWN)
    elif form == "a person passed it since":
        now = record(REVIEW, "NG", None, "OK", None, **WITHDRAWN)
    elif form == "no run number":
        now.pop("rowId")
    path = run_file(tmp_path)
    with closing(sqlite3.connect(path)) as db, db:
        if form != "no row":
            text = json.dumps({**before, **(dict(decisionId="run-2") if form == "of another decision" else
                                            dict(decisionId="other-1", runId="other") if form == "of another run" else {})})
            db.execute("insert into withdrawn_records values(1,?)", ("{" if form == "damaged text" else text,))
        if form == "no table":
            db.execute("drop table withdrawn_records")
    if form == "no file":
        path.unlink()
    elif form == "damaged file":
        path.write_bytes(b"x" * 8192)
    elif form == "a link":
        path.rename(tmp_path / "elsewhere")
        path.symlink_to(tmp_path / "elsewhere")
    elif form == "its folder is a link":
        path.parent.rename(tmp_path / "folder")
        path.parent.symlink_to(tmp_path / "folder")
    published(tmp_path, now)
    held = sqlite3.connect(path) if form == "locked" else None
    if held:
        held.execute("begin exclusive")
    listed = sorted((str(file.relative_to(tmp_path)), file.stat().st_mtime_ns) for file in tmp_path.rglob("*")
                    if "inspections" in file.parts and not file.is_dir())
    took, read = [], legacy_notices._original

    def timed(*given):
        began = time.monotonic()
        try:
            return read(*given)
        finally:
            took.append(time.monotonic() - began)

    monkeypatch.setattr(legacy_notices, "_original", timed)
    found = warned(tmp_path)
    if held:
        held.close()
    assert sorted((str(file.relative_to(tmp_path)), file.stat().st_mtime_ns) for file in tmp_path.rglob("*")
                  if "inspections" in file.parts and not file.is_dir()) == listed
    assert found is (form != "whole") and len(took) == 1 and took[0] < 2


def test_a_return_after_a_first_opening_that_read_such_a_text(opened_release, site):  # noqa: F811
    data, checkout = site
    directory = (data / LEDGER).parent
    path = run_file(directory)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("insert into withdrawn_records values(1,?)", (json.dumps(record(PASS, model="OK")),))
    with closing(sqlite3.connect(data / LEDGER)) as db, db:
        db.execute("create table decisions(id text primary key, at text, body text)")
        db.execute("insert into decisions values(?,?,?)", (KEY, AT, json.dumps(record(REVIEW, **WITHDRAWN))))
    shutil.rmtree(data / ".before-upgrade")   # the copy of a moment ago, made again with this record
    head = subprocess.run(["git", "-C", checkout, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    upgrade_return.keep(data, checkout, head, "next", data / "backups" / "a.tar.gz", tools=checkout.parent / "tools")
    assert warned(directory)
    assert sorted(file.name for file in path.parent.iterdir()) == ["run.sqlite"]
    upgrade_return.mark(data, checkout, phase="starting")
    upgrade_return.put_back(data, checkout)
    assert (data / LEDGER).is_file()


# ---------------------------------------------------------------- what people do while the upgrade still compares

@pytest.mark.parametrize("act", ["the photo is rejected", "the agreement is taken back",
                                 "the picture is rejected elsewhere", "the second check is switched on"])
def test_a_pass_that_a_person_ends_while_the_upgrade_compares(floor, monkeypatch, act):  # noqa: F811
    from backend.tests.test_carried_decisions import run_id

    second = act == "the agreement is taken back"
    if second:
        percent(floor.api, floor.base, 100)
    deliver = decision_records.deliver
    monkeypatch.setattr(decision_records, "deliver", lambda directory: False)
    time.sleep(.5)
    receiver = Receiver(monkeypatch, floor.project)
    part = floor.copied("sorted")
    key = f"{part.id}-{part.pid}"
    floor.say(part, "OK")
    if second:
        floor.second(part, "OK")
    floor.check(part, PASS)

    def rounds(number=25):
        for _ in range(number):
            with decision_records.connection(receiver.directory) as db:
                db.execute("update mes.outbox set due=0")
            deliver(receiver.directory)

    def row(statement, *values):
        with decision_records.connection(receiver.directory) as db:
            return db.execute(statement, values).fetchone()

    rounds()
    if receiver.verdicts(part.run)[-1:] != [PASS]:
        pytest.fail(f"set-up: {receiver.verdicts(part.run)}")
    change = "compare-the-standing-pass"
    monkeypatch.setattr(notice_follow, "CHANGES", (*notice_follow.CHANGES, change))
    with monkeypatch.context() as hold:
        hold.setattr(notice_follow, "first_start", lambda directory, change: False)
        with decision_records.connection(receiver.directory) as db:
            db.execute("begin immediate")
            notice_follow._open(db, change)
            db.commit()
        if act == "the photo is rejected":
            floor.say(part, "NG")
        elif second:
            floor.say(part, None, floor.other)
        elif act == "the picture is rejected elsewhere":
            run, summary = floor.inspected("again.png")
            floor.say(SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1), "NG", floor.other)
        else:
            percent(floor.api, floor.base, 100)
        now = floor.said(part)
        pending = row("select count(*) from mes.notice_change_items where change=? and id=?", change, key)[0]
    receiver.status = 503
    for _ in range(50):
        if notice_follow.first_start(receiver.directory, change):
            break
        time.sleep(.1)
    rounds()
    refused = row("select verdict,sure,counted from mes.notice_told where id=?", key)
    warning = row("select 1 from mes.notice_corrections where id=?", key) is not None
    receiver.status = 204
    rounds()
    counted = row("select ended,standing from mes.notice_changes where change=?", change)
    after = row("select 1 from mes.notice_corrections where id=?", key) is not None
    print("ACT", act, "now", now, "still in the comparison", pending, "| refused: entry", refused, "warned", warning,
          "| confirmed:", receiver.verdicts(part.run), "entry", row("select verdict,sure,counted from mes.notice_told where id=?", key),
          "warned", after, "| number of the upgrade", counted,
          "| other notices", [(n.get("type"), n.get("cause"), n.get("ended")) for n in receiver.sent if n.get("type")])
    assert now != PASS and warning and not after
    assert receiver.verdicts(part.run)[-1] == now and counted == (0, 0)


# ---------------------------------------------------------------- R821: the first creation meets a lock

@pytest.mark.parametrize("missing", ["every table of the notices", "the receipts alone"])
def test_a_first_creation_that_ends_with_a_lock(floor, monkeypatch, missing):  # noqa: F811
    """The loop of the service makes the tables while another writer has the ledger for longer than it waits. A correction is
    owed, nothing is queued and nobody touches the record again: the next rounds have to find it by themselves."""
    receiver = Receiver(monkeypatch, floor.project)
    directory = receiver.directory
    part = floor.copied("sorted")
    key = f"{part.id}-{part.pid}"

    def until(true, seconds):
        ends = time.monotonic() + seconds
        while not true() and time.monotonic() < ends:
            time.sleep(.1)
        return true()

    carried.follow_up(floor.api.app.state.core)   # as main.py does: a comparison that is owed again is made without a request
    floor.say(part, "OK")
    if not until(lambda: receiver.verdicts(part.run)[-1:] == [PASS], 60):
        pytest.fail(f"set-up: {receiver.verdicts(part.run)}")
    held, tried, create = {}, [], notice_follow._create

    def meets_a_writer(db):
        if "db" not in held:
            held["db"] = sqlite3.connect(directory / decision_records.FILE, check_same_thread=False, timeout=30)
            held["db"].execute("begin immediate")
            if missing.startswith("every"):   # an upgrade is another process, which has compared nothing yet
                notice_follow._seen.pop(str(directory), None)
        began = time.monotonic()
        try:
            create(db)
        except sqlite3.OperationalError as exc:
            tried.append((str(exc), round(time.monotonic() - began, 1), threading.current_thread().name))
            raise

    receiver.status = 503
    floor.say(part, None)
    monkeypatch.setattr(notice_follow, "_create", meets_a_writer)
    with closing(sqlite3.connect(directory / decision_records.FILE, timeout=30)) as db, db:   # as an address change left it
        db.execute("begin immediate")
        for table in ("outbox", "delivery_attempts"):
            db.execute(f"delete from {table}")
        for kind in ("trigger", "table"):
            for name, sql in db.execute("select name,sql from sqlite_master where type=?", (kind,)).fetchall():
                if name.startswith("notice_") if missing.startswith("every") else (
                        name in ("notice_told", "notice_corrections", "notice_pass_due")
                        or kind == "trigger" and ("notice_told" in sql or "notice_pass_due" in sql)):
                    db.execute(f'drop {kind} "{name}"')
    said = len(receiver.sent)
    receiver.status = 204
    assert until(lambda: any(name == "InspectionWebhook" for *_, name in tried), 90), (held, tried)
    began = time.monotonic()
    page = floor.api.get(floor.base + "/operations-status")
    answered = page.status_code, page.json().get("code") or page.json().get("detail"), round(time.monotonic() - began, 1)
    held["db"].rollback()
    held["db"].close()
    freed = time.monotonic()
    heard = until(lambda: receiver.verdicts(part.run)[-1:] == [REVIEW] and len(receiver.sent) > said, 90)
    after = round(time.monotonic() - freed, 1)
    ended = until(lambda: not floor.api.get(floor.base + "/operations-status").json().get("correctionWarning"), 30)
    with decision_records.connection(directory) as db:
        entry = db.execute("select verdict,sure from mes.notice_told where id=?", (key,)).fetchone()
        print("STATE", [db.execute(f"select * from mes.{table}").fetchall() for table in (
            "notice_told", "notice_changes", "notice_change_items", "notice_place", "notice_look")],
            db.execute("select id,attempts,due-unixepoch('subsec'),revision,follow,held,substr(body,1,60) from mes.outbox").fetchall(),
            db.execute("select url is null from mes.hook").fetchall(), carried.ready(floor.project), carried.known(directory),
            unstarted.failing(directory), {k: v[0] for k, v in unstarted._failing.items()}, notice_follow._seen.get(str(directory)))
    print("LOCKED", missing, "tries", tried, "page meanwhile", answered, "heard", receiver.verdicts(part.run), "after", after, entry)
    assert heard and ended and entry == (REVIEW, 1)
    assert page.status_code != 200 or page.json().get("correctionWarning")


def test_a_correction_while_the_comparison_of_the_start_is_owed(floor, monkeypatch):  # noqa: F811
    """A ledger that was exchanged owes a comparison. No round offers anything until it is made, however many follow each
    other. The loop that ``main.py`` starts makes the comparison without a request, and the correction leaves."""
    told = Told(floor, monkeypatch)
    floor.say(told.part, None)
    with decision_records.connection(told.directory) as db:   # as the loss of its queue leaves it
        db.execute("delete from mes.outbox")

    def rounds(number=20):
        for _ in range(number):
            notice_follow._seen.pop(str(told.directory), None)
            with decision_records.connection(told.directory) as db:
                db.execute("update mes.outbox set due=0")
            told.deliver(told.directory)

    before = told.receiver.verdicts(told.part.run)
    carried.ask_again(told.directory, "ledger")
    rounds()
    silent = told.receiver.verdicts(told.part.run), told.listed(), carried.ready(floor.project)
    carried.follow_up(floor.api.app.state.core)
    began = time.monotonic()
    while told.listed() and time.monotonic() - began < 60:
        rounds(1)
        time.sleep(.1)
    print("OWED", before, silent, round(time.monotonic() - began, 1), told.receiver.verdicts(told.part.run), told.told())
    assert silent == (before, [told.key], False)
    assert told.told() == (REVIEW, 1) and told.warned() == [False] * 3


# ================================================================ fifth reading: the third attempt

def sorted_by_the_releases(where, monkeypatch, *steps):
    """A photo of a sorting inspection as the published writers record it: (release, class a person named). Returns what each
    step queued."""
    from backend.api.v2 import inspection, operation_trends
    from backend.tests.test_published_receipts import writers

    root, queued, before = where / "inspections" / "run", [], None
    root.mkdir(parents=True)
    spec = dict(modelId="m", mode="sorting")
    with monkeypatch.context() as writing, closing(sqlite3.connect(root / "run.sqlite")) as db, db:
        writing.setattr(operation_trends, "schema", lambda *args: None)
        writing.setattr(operation_trends, "record", lambda *args: None)
        writing.setattr(inspection.carry, "read", lambda *a: {})
        db.row_factory = sqlite3.Row
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(spec),))
        db.execute("create table main.decisions(pid,revision,event,previous,decision,actor,at)")
        for n, (release, word) in enumerate(steps, 1):
            old = writers(release, where)
            old.attach(db, where)
            db.execute("insert or ignore into mes.hook values(1,'','')")
            db.execute("insert or ignore into mes.hook_actor values(1,'admin')")
            db.execute("insert into main.decisions values(1,?,'decision',?,?,'a',?)", (n, before, word, AT))
            writing.setattr(inspection, "photo", lambda *a, word=word: dict(id=1, name="a.png", verdict=None, decision=word,
                                                                            prediction=word))
            old.run_record(db, root, "p", spec, 1)
            queued.append(json.loads(db.execute("select body from mes.outbox order by id desc limit 1").fetchone()[0])["verdict"])
            db.commit()
            db.execute("detach mes")
            before = word
    return queued


def heard_after(where, monkeypatch, rounds=30):
    """What the receiver hears from this version on, with every answer 204."""
    from backend.api.v2 import pass_stops

    heard = []
    with monkeypatch.context() as patch:
        patch.setattr(pass_stops, "settings_lost", lambda project: True)   # no catalogue; no record here is a pass now
        patch.setattr(decision_records.webhook_transport, "post", lambda url, payload, headers: heard.append(json.loads(payload)) or 204)
        for _ in range(rounds):
            with decision_records.connection(where) as db:
                db.execute("update mes.outbox set due=0")
            decision_records.deliver(where)
    return heard


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "LL31: a class OK that the first release told as 합격 is counted as a pass that the upgrade ended, and the class is never sent"))
def test_a_class_named_like_a_pass_is_not_counted_as_a_recheck(tmp_path, floor, monkeypatch):  # noqa: F811
    """The first release told the class OK as 합격. The listing calls it 분류 · OK now: no verdict of a part ended here."""
    from backend.tests.test_published_receipts import FIRST as DECEMBER_4

    aside = tmp_path / "aside"
    assert sorted_by_the_releases(aside, monkeypatch, (DECEMBER_4, "OK")) == [PASS]
    told = Told(floor, monkeypatch)   # a project with its settings; its own pass stands and is told already
    shutil.copytree(aside / "inspections" / "run", told.directory / "inspections" / "run")
    with closing(sqlite3.connect(aside / decision_records.FILE)) as db:
        row = db.execute("select id,at,body from decisions").fetchone()
    with decision_records.connection(told.directory) as db:
        for kind in ("trigger", "table"):
            for name, in db.execute("select name from mes.sqlite_master where type=? and name glob 'notice_*'", (kind,)).fetchall():
                db.execute(f'drop {kind} mes."{name}"')
        db.execute("drop trigger if exists mes.queued_pass")
        db.execute("delete from mes.outbox")
        db.execute("insert into mes.decisions values(?,?,?)", row)
    told.first_opening()
    said = len(told.receiver.sent)
    for _ in range(30):
        with decision_records.connection(told.directory) as db:
            db.execute("update mes.outbox set due=0")
        told.deliver(told.directory)
    heard = [(n.get("decisionId"), n.get("verdict"), n.get("cause"), n.get("ended")) for n in told.receiver.sent[said:]]
    with decision_records.connection(told.directory) as db:
        entry = db.execute("select verdict,sure,counted from mes.notice_told where id=?", (row[0],)).fetchone()
        counts = db.execute("select change,kind,ended,standing from mes.notice_changes where ended or standing").fetchall()
    print("CLASS OK", "heard", heard, "entry", entry, "counts", counts)
    assert "분류 · OK" in [n[1] for n in heard] and not counts


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "LL29: a sorting record of the second release is taken for one that never was told as a pass; the first one told its class OK so"))
@pytest.mark.parametrize("queue", ["the correction is refused", "the address was changed"])
def test_a_class_named_like_a_pass_that_the_second_release_changed(tmp_path, monkeypatch, queue):
    """Told as 합격 by the first release; under the second one a person named the class NG."""
    from backend.tests.test_published_receipts import FIRST as DECEMBER_4, SECOND as DECEMBER_17

    said = sorted_by_the_releases(tmp_path, monkeypatch, (DECEMBER_4, "OK"), (DECEMBER_17, "NG"))
    assert said == [PASS, "분류 · NG"]
    with closing(sqlite3.connect(tmp_path / decision_records.FILE)) as db, db:
        if queue == "the address was changed":   # the statements of ``configure``
            db.execute("delete from outbox")
            db.execute("insert or replace into hook_revision values(1,'r')")
        else:
            db.execute("delete from outbox where id<(select max(id) from outbox)")
            db.execute("update outbox set attempts=3,due=?", (time.time() + 600,))
    warning = warned(tmp_path)
    heard = [n.get("verdict") for n in heard_after(tmp_path, monkeypatch)]
    print("CLASS CHANGED", queue, "warned", warning, "heard", heard, "warned after", warned(tmp_path))
    assert warning and "분류 · NG" in heard


@pytest.mark.parametrize("gate", ["open", "closed"])
@pytest.mark.parametrize("when", ["never", *(pytest.param(when, marks=pytest.mark.xfail(
    strict=True, raises=AssertionError, reason=(
        "LL30: a catalogue that is busy for a moment turns what the upgrade changed into single notices, and the people hear nothing")))
    for when in ("at the opening", "at the count", "both"))])
def test_what_the_upgrade_ends_is_its_number_also_while_the_catalogue_is_busy(request, floor, monkeypatch, gate, when):  # noqa: F811
    """Two passes of the model that the new version stops. Nobody acts and no setting changes."""
    from backend.api.v2 import pass_stops
    from backend.tests.test_crosscheck_verdict import allow_exception, model_pass, stand_in

    if gate == "open":
        request.getfixturevalue("opened_release")
    deliver = decision_records.deliver
    monkeypatch.setattr(decision_records, "deliver", lambda directory: False)
    time.sleep(.5)
    if gate == "open":
        stand_in(monkeypatch, model_pass)
        allow_exception(floor.api, floor.base).raise_for_status()
    receiver = Receiver(monkeypatch, floor.project)
    part = floor.copied("sorted")
    if gate == "closed":
        floor.say(part, "OK")

    def rounds(number=30):
        for _ in range(number):
            with decision_records.connection(receiver.directory) as db:
                db.execute("update mes.outbox set due=0")
            deliver(receiver.directory)

    rounds()
    if receiver.verdicts(part.run)[-1:] != [PASS]:
        pytest.fail(f"set-up: {receiver.verdicts(part.run)}")
    change = "a-rule-of-the-new-version"
    monkeypatch.setattr(notice_follow, "CHANGES", (*notice_follow.CHANGES, change))
    mark, busy = notice_follow.settings_mark, []

    def reads(directory, db, *, timeout=5):
        if timeout == 0 and busy:
            raise sqlite3.OperationalError("database is locked")
        return mark(directory, db, timeout=timeout)

    monkeypatch.setattr(notice_follow, "settings_mark", reads)
    busy[:] = [1] if when in ("at the opening", "both") else []
    with decision_records.connection(receiver.directory) as db:
        db.execute("begin immediate")
        notice_follow._open(db, change)
        db.commit()
        opening, = db.execute("select opening from mes.notice_changes where change=?", (change,)).fetchone()
    busy[:] = [1] if when in ("at the count", "both") else []
    monkeypatch.setattr(pass_stops.Stops, "reason", lambda self, item, *a, **k: pass_stops.MODEL_FILES)
    said = len(receiver.sent)
    for _ in range(3):
        rounds(5)
        busy.clear()
        notice_follow._seen.pop(str(receiver.directory), None)
    with decision_records.connection(receiver.directory) as db:
        counted = db.execute("select change,kind,ended,standing from mes.notice_changes where ended or standing").fetchall()
    warnings_left = floor.api.get(floor.base + "/operations-status").json()
    print("BUSY", gate, when, "opening", opening is not None, "counted", counted, "heard",
          [(n.get("verdict"), n.get("cause"), n.get("ended")) for n in receiver.sent[said:]],
          "people", warnings_left.get("passesChanged"), "warned", bool(warnings_left.get("correctionWarning")))
    assert [(row[0], row[2]) for row in counted] == [(change, 1)]


def test_the_first_opening_of_a_published_ledger_reads_the_settings(floor, monkeypatch):  # noqa: F811
    """The mark is asked in the middle of the first creation. It has to be there where nothing is busy."""
    told = Told(floor, monkeypatch)
    with decision_records.connection(told.directory) as db:
        for kind in ("trigger", "table"):
            for name, in db.execute("select name from mes.sqlite_master where type=? and name glob 'notice_*'", (kind,)).fetchall():
                db.execute(f'drop {kind} mes."{name}"')
    told.first_opening()
    with decision_records.connection(told.directory) as db:
        rows = db.execute("select change,done,opening from mes.notice_changes order by done").fetchall()
    print("OPENING", rows)
    assert rows[0][1] == 0 and rows[0][2]


# ---------------------------------------------------------------- the copy of a withdrawn pass (rulings on LL18)

@pytest.mark.parametrize("withdrawn", ["released", "no record watch", "folder changed watch", pytest.param(
    "label unknown", marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "LL32: the copy whose folder was never noted warns on the pages, and no alert goes to the receiver")))], indirect=True)
def test_the_copy_of_a_withdrawn_pass_warns_everywhere(withdrawn):  # noqa: F811
    """The photo, its inspection, the operation page, and the alert, in each of the four states."""
    state, *where = withdrawn
    said = said_where(*where)
    print("COPY", state, said)
    assert said["warnings"] == [True] * 3 and said["alerts"]
