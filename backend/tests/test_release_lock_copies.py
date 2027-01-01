"""The copies of the passes that an earlier version gave by the model alone (ruling on D7 of
docs/rebuild/design-release-locks-2026-12-23.md): they leave the pass folder with the first start of this release, nothing
goes into one, and everybody is told one number instead of a message for each file.

The earlier version is the time in which the value was open. Real folders and real files, as in
``test_copy_folders_follow_2026_12_23``."""
from __future__ import annotations

import contextlib
from functools import partial
import io
import sqlite3
import threading
import time
from types import SimpleNamespace

from PIL import Image
import pytest

from backend import release_gate
from backend.engine.file_replace import replace_file
from backend.api.v2 import carried, copy_records, decision_records, live_copies, notice_follow, store
from backend.tests import test_notice_follow_2026_12_23 as notices
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401  (fixtures)
    KINDS, PASS, REVIEW, a_round_of_the_loop, floor, folders, forgotten, stored_evaluation_pass, team,
)
from backend.tests.test_crosscheck_paths import allow_exception
from backend.tests.test_crosscheck_verdict import model_pass, stand_in, terminal
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_one_verdict_at_every_exit import Case, other_model_files
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver, line  # noqa: F401  (fixture)

LOCK = notice_follow.CHANGES[-1]


@pytest.fixture(autouse=True)
def earlier(monkeypatch):
    """Both values are open, as in the version before. ``earlier()`` ends that time."""
    def values(opened):
        monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", opened)
        monkeypatch.setattr(release_gate, "LINE", opened)

    values(True)
    return lambda: values(False)


def first_start(floor, listed):  # noqa: F811
    """``listed``: the earlier version kept a list of its copies already. Otherwise only the receipts know them."""
    if listed:
        _restart(floor.project, upgrade=True)
        live_copies.starting(floor.project)
        live_copies.settle(floor.project, retry=True, wait=None, start=True)
    else:
        forgotten(floor, "an upgrade")
    live_copies.settle(floor.project, wait=None, join=True)


def of_the_model(floor, monkeypatch, kind, *args):  # noqa: F811
    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    part = floor.copied(kind, *args)
    assert folders(floor) == [PASS]
    return part


@pytest.mark.parametrize("listed", (True, False), ids=("with a list", "without a list"))
@pytest.mark.parametrize("kind", KINDS)
def test_the_first_start_takes_the_copy_out_and_nothing_brings_it_back(floor, monkeypatch, earlier, kind, listed):  # noqa: F811
    part = of_the_model(floor, monkeypatch, kind)
    earlier()
    first_start(floor, listed)
    assert folders(floor) == [REVIEW] and floor.said(part) == REVIEW and floor.issues() is None
    for _ in range(2):
        a_round_of_the_loop(floor.project)
        first_start(floor, True)
        assert folders(floor) == [REVIEW]
    floor.say(part, "OK")   # a person's word is a pass
    live_copies.settle(floor.project, wait=None, join=True)
    assert folders(floor) == [PASS]


@pytest.mark.parametrize("kind", KINDS)
def test_a_persons_pass_stays_and_a_copy_in_another_folder_stays(floor, monkeypatch, earlier, kind):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    other = floor.copied(kind, "b.png", 120)
    earlier()
    first_start(floor, True)
    assert floor.files(part.run) == [(part.pid, PASS)] and floor.files(other.run) == [(other.pid, REVIEW)]


def test_a_stop_before_the_moves_goes_on_at_the_next_start(floor, monkeypatch, earlier):  # noqa: F811
    of_the_model(floor, monkeypatch, "watch")
    earlier()
    with monkeypatch.context() as stopped:   # what the start queued is on record, and no file was moved for it yet
        stopped.setattr(live_copies, "_carry_out", lambda *_: None)
        _restart(floor.project, upgrade=True)
        live_copies.starting(floor.project)
        live_copies.settle(floor.project, retry=True, wait=0, start=True)
        time.sleep(.2)
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        db.execute("delete from mes.outbox")
    assert folders(floor) == [PASS]
    first_start(floor, True)
    assert folders(floor) == [REVIEW]


MANY = 300


def photos(count):
    for number in range(count):
        out = io.BytesIO()
        Image.new("RGB", (8, 8), (number % 256, number // 256, 77)).save(out, "PNG")
        yield "files", (f"{number:04}.png", out.getvalue(), "image/png")


def settled(case):
    """The server's loop compares every record for a change of the settings, and the people get a message of its own for
    one. What it began for the settings of the fixture ends before the ledger is made the one of an earlier version."""
    end = time.monotonic() + 300
    while time.monotonic() < end:
        decision_records.deliver(case.receiver.directory)
        with decision_records.connection(case.receiver.directory) as db:
            place = db.execute("select change from mes.notice_place").fetchone()
            if place == (None,) and not db.execute("select 1 from mes.outbox").fetchone():
                return
    pytest.fail("the change of the settings is not compared to its end")


@pytest.mark.parametrize("listed", (True, False), ids=("with a list", "without a list"))
def test_files_that_were_taken_long_ago_are_one_number_and_no_message_each(floor, monkeypatch, earlier, listed):  # noqa: F811
    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    receiver = Receiver(monkeypatch, floor.project)
    sent = floor.api.post(floor.base + "/models/model/inspections/upload", files=list(photos(MANY))).raise_for_status()
    run = floor.base + "/inspections/" + sent.json()["id"]
    assert terminal(floor.api, run)["counts"]["OK"] == MANY
    floor.api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
    files = sorted(floor.out.rglob("*.png"))
    assert len(files) == MANY and {file.parent.name for file in files} == {PASS}
    for file in files[::2]:
        file.unlink()
    case = SimpleNamespace(receiver=receiver, project=floor.project, record_id=f"{run_id(run)}-1", api=floor.api, base=floor.base)
    settled(case)
    with notices.the_only_sender(case):   # from the ledger of the earlier version to the numbers of this one
        notices.forget(case)
        notices.with_mail(case)
        earlier()
        first_start(floor, listed)
        left = sorted(floor.out.rglob("*.png"))
        assert len(left) == MANY // 2 and {file.parent.name for file in left} == {REVIEW}
        notices.drain(case)
    number, = notices.numbers(case)
    assert (number["cause"], number["ended"], number["standing"]) == ("upgrade", MANY, 0)
    assert [n for n in receiver.sent[1:] if n.get("type") != "passes_changed"] == []   # [0]: what the earlier version sent
    assert [(mail["type"], mail.get("change"), mail.get("cause"), mail.get("ended")) for mail in notices.mails(case)] == [
        ("passes_changed", number["change"], "upgrade", MANY)]
    with decision_records.connection(store.v2_dir(floor.project)) as db:
        assert db.execute("select count(*) from mes.copy_findings where settledAt is null").fetchone() == (0,)
        assert db.execute("select state,upgrade,count(*) from mes.live_copy_returns group by 1,2 order by 1").fetchall() == [
            ("gone", live_copies.LISTED, MANY // 2), ("moved", live_copies.LISTED, MANY // 2)]
    assert floor.issues() is None   # nobody said anything against these parts: nobody has to look for their files


def test_three_changes_of_one_update_are_one_notice_for_each_receiver(reviewers, line, monkeypatch, earlier):  # noqa: F811
    """A pass that an earlier version took over, and one of the model alone, whose files are others now as well."""
    notices.without_the_line_record(reviewers[3])
    case = Case(reviewers, monkeypatch)
    told = {case.repeated().id, case.automatic().id}
    other_model_files(case)
    case.record_id = case.id
    with notices.the_only_sender(case):
        notices.forget(case)
        with decision_records.connection(case.receiver.directory) as db:
            passes, = db.execute("select count(*) from mes.decisions where json_extract(body,'$.verdict')='합격'").fetchone()
        notices.with_mail(case)
        earlier()
        notices.drain(case)
    number, = notices.numbers(case)
    message, = [mail for mail in notices.mails(case) if mail["type"] == "passes_changed"]
    assert number["change"] == message["change"] == notice_follow.CHANGES[0]
    assert number["ended"] == message["ended"] == passes - 1   # the pass that a person gave stands
    listed = {row["decisionId"] for row in case.api.get(number["list"]).raise_for_status().json()["items"]}
    assert told <= listed and len(listed) == number["ended"]
    assert [n for n in case.receiver.sent[1:] if "decisionId" in n] == []


def test_a_ledger_that_counted_the_other_two_already_counts_the_lock_once(reviewers, line, monkeypatch, earlier):  # noqa: F811
    case = notices.OWN(reviewers, line, monkeypatch)
    notices.announced(case)
    with notices.the_only_sender(case):
        with decision_records.connection(case.receiver.directory) as db:   # as a version left it that did not have the lock
            db.execute("delete from mes.notice_changes where change=?", (LOCK,))
            db.execute("delete from mes.notice_change_items where change=?", (LOCK,))
        notice_follow._seen.clear()
        earlier()
        notices.drain(case)
    assert [(n["change"], n["ended"]) for n in notices.numbers(case)] == [(LOCK, 1)]
    assert notices.told(case, 1) == []


def _replace_ledger(case, *, uncertain=False):
    """Give the replacement ledger the decisions and tables of the published writer."""
    path = store.v2_dir(case.project) / decision_records.FILE
    older = path.with_name("older.sqlite")
    with contextlib.closing(sqlite3.connect(path)) as db:
        db.execute("vacuum into ?", (str(older),))
    with contextlib.closing(sqlite3.connect(older)) as db, db:
        for kind in ("trigger", "table"):
            for name, in db.execute("select name from sqlite_master where type=? and name like 'notice_%'", (kind,)).fetchall():
                db.execute(f"drop {kind} {name}")
        assert notices.published_catches(db, book="main") == 97
        if uncertain:   # One model pass was later rejected. The receipt of that correction is unknown.
            db.execute("""update decisions set body=json_set(body,'$.modelVerdict','OK') where id='!000'""")
    replace_file(older, path)


def test_what_a_running_server_knew_of_a_ledger_is_not_said_of_another_one_in_its_place(reviewers, line, monkeypatch, earlier):  # noqa: F811
    """A ledger that an earlier version left is put in the place of the file of the running server. Its passes that ended
    with this version are counted once, like after a start, and are no change of a setting that nobody made."""
    case = notices.OWN(reviewers, line, monkeypatch)
    notices.with_mail(case)
    notices.announced(case)
    with notices.the_only_sender(case):
        _replace_ledger(case)
        earlier()
        before = len(case.receiver.sent)
        for _ in range(2):
            carried.ensure(case.project)
            notices.drain(case)
    number, = notices.numbers(case)
    assert (number["cause"], number["ended"]) == ("upgrade", 1) and case.receiver.sent[before:] == [number]
    assert [(mail["change"], mail["cause"]) for mail in notices.mails(case) if mail["type"] == "passes_changed"] == [
        (number["change"], "upgrade")]


def test_a_replaced_ledger_still_offers_an_uncertain_correction(reviewers, line, monkeypatch, earlier):  # noqa: F811
    case = notices.OWN(reviewers, line, monkeypatch)
    notices.announced(case)
    with notices.the_only_sender(case):
        _replace_ledger(case, uncertain=True)
        earlier()
        before = len(case.receiver.sent)
        for _ in range(2):
            carried.ensure(case.project)
            notices.drain(case)
    number, = notices.numbers(case)
    assert (number["cause"], number["ended"]) == ("upgrade", 1)
    assert [(n["decisionId"], n["verdict"]) for n in case.receiver.sent[before:] if "decisionId" in n] == [
        ("!000", "불합격")]
    with decision_records.connection(case.receiver.directory) as db:
        assert db.execute("select id, sure from mes.notice_told where id like '!%'").fetchall() == [("!000", 1)]
        assert not db.execute("select 1 from mes.notice_corrections where id='!000'").fetchone()


def _renamed_at_once(tmp_path, monkeypatch, count):
    """The records of ``count`` copies that left a pass folder in a moment, while the writer was busy. Returns the store, the
    changes of the output and how many times the store was opened for writing."""
    output, places = str(tmp_path / "out"), [(f"set/합격/{n}.png", f"set/재검/{n}.png") for n in range(count)]
    with copy_records.connection(tmp_path) as db, db:
        db.executemany("insert into copies values('folder',?,?,1,1,?,'',7,0,null,1)",
                       [(output, before, n) for n, (before, _) in enumerate(places)])
    opened, connection, free = [], copy_records.connection, threading.Event()
    monkeypatch.setattr(copy_records, "connection", lambda data: opened.append(1) or connection(data))
    copy_records._writer.submit(free.wait, 30)
    changes = copy_records._Changes()
    # The third is no copy of the server, and the last moves once more: the order counts.
    for before, after in (*places[:2], ("set/합격/other.png", "set/재검/other.png"), *places[2:], (places[-1][1], places[-1][0])):
        changes.append(copy_records._Entry(partial(copy_records.moved, tmp_path, output, before, after, "folder", 7), move=True))
    return changes, opened, free, lambda: [row[0] for row in _read(connection, tmp_path)]


def _read(connection, data):
    with connection(data) as db:
        return db.execute("select path from copies order by ino").fetchall()


def test_the_records_of_a_whole_folder_are_written_in_a_few_steps(tmp_path, monkeypatch):
    """With a transaction for each file the store stayed locked for minutes after the first start: the status page answered
    with an error, and the next folder waited to leave."""
    changes, opened, free, paths = _renamed_at_once(tmp_path, monkeypatch, 1200)
    free.set()
    copy_records._writer.submit(lambda: None).result(30)
    assert len(opened) == 3
    assert paths() == [f"set/재검/{n}.png" for n in range(1199)] + ["set/합격/1199.png"]
    assert not changes.queue and changes.pending_moves == 0
    assert changes.revision == 1201   # not the one that has no record


def test_records_that_cannot_be_written_together_are_written_one_by_one(tmp_path, monkeypatch):
    changes, opened, free, paths = _renamed_at_once(tmp_path, monkeypatch, 5)
    move, asked = copy_records._move, []

    def broken_once(db, output, before, *args, **kwargs):
        asked.append(before)
        if len(asked) == 4:
            raise sqlite3.OperationalError("disk full")
        return move(db, output, before, *args, **kwargs)

    monkeypatch.setattr(copy_records, "_move", broken_once)
    free.set()
    copy_records._writer.submit(lambda: None).result(30)
    assert len(opened) == 1 + 7 and len(asked) == 4 + 7   # nothing of the first step stayed
    assert paths() == [f"set/재검/{n}.png" for n in range(4)] + ["set/합격/4.png"]
    assert not changes.queue and changes.pending_moves == 0 and changes.revision == 6
