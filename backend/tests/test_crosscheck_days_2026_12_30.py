"""Second reading of the daily facts (fx-driftdays-1) and of the one reading of what is held (fx-lockorder-1).

The comparison makes the states that ``test_drift_days.test_sequence`` never makes. The cases below cover the findings
of docs/rebuild/crosscheck-days-2026-12-30.md."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
import random
import sqlite3
from zoneinfo import ZoneInfo

import pytest

from backend import release_gate, team_restore
from backend.api.v2 import (
    decision_records as ledger, drift, drift_days, drift_watch, held_now, operation_trends, record_recovery, record_wait,
    waiting_records,
)
from backend.tests import former_drift as old
from backend.tests.test_drift_days import BASE, NOW, Project, photo
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, project_of, stand_in, terminal, upload
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)
from backend.tests.test_v2_operation_trends import decided, line

pytestmark = pytest.mark.usefixtures("opened_release")

SEEDS = range(int(os.getenv("MV_DAYS_SEEDS", "6")))
ZONES = [ZoneInfo(name) for name in ("UTC", "Asia/Seoul", "America/New_York", "Asia/Kathmandu", "Pacific/Kiritimati")]
RUNS = ["a" * 32, "b" * 32, "c" * 32]   # b is a sorting inspection of an earlier version, c has no file


class Finding(Exception):
    """The right behaviour is missing."""


@pytest.fixture
def project(tmp_path, monkeypatch):
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("attach database ':memory:' as mes")
        record_recovery.as_text(db, tmp_path)
        ledger._schema(db)
        record_recovery.schema(db)
        yield Project(db, tmp_path, monkeypatch)


def outcome(call):
    try:
        return call()
    except (ArithmeticError, ValueError, TypeError) as exc:
        return type(exc).__name__


def compare(project, days):
    """The page's days and the queue's UTC partition, by the facts and by the records."""
    project.db.commit()
    today = NOW.astimezone(project.zone).date()
    limits = drift.Thresholds(**project.state.get("driftThresholds", {}))
    model = drift.routes.active_model(project.project, project.state)
    baseline = project.state["jobs"].get(model, {}).get("driftBaseline")
    held = held_now.read(project.project, project.state, ledger=project.db)
    new = drift_days.Days(project.db, project.directory, model, project.state, held, project.zone, baseline, limits)
    modes, used = {}, bool(new.ready)
    for n in range(days):
        day = today - timedelta(days=n)
        unread, before = [], []
        rows = old._dated(old.day_rows(project.db, day, model, project.directory, modes, project.zone, project.state, held, before))
        expected = outcome(lambda: old.summarize(rows, baseline, limits))
        actual = outcome(lambda: new.read(day, unread=unread))
        assert actual == expected, (day, new.ready)
        assert unread == before
        if isinstance(expected, dict):
            assert list(actual["verdictMix"]) == list(expected["verdictMix"])
        for utc in {(day + timedelta(days=k)).isoformat() for k in (-1, 0, 1)}:
            there = any(row["time"].startswith(utc) for row in rows)
            assert outcome(lambda: new.read(day, utc)) == (expected if there else None)
    return used


ODD = (None, 0, 1, -1, 1.5, True, False, "", " ", "OK", "NG", "REVIEW", "합격", "불합격", "재검", "건너뜀", [], {}, ["x"],
       {"a": 1}, 2**63, 2**70, -2**63, "x" * 5000, "분류 · OK", "HUGE")
FIELDS = """time modelId trial sorting verdict modelVerdict humanVerdict score inputStats policy photoHash project source
    prediction rejectSample initialVerdict passBasis intake fieldAssignment overrideHistory reasons runId rowId capture
    carriedDecision decisionSourceRun modelWouldPass decisionId pixels lineSecondCheck handled""".split()
ACTIONS = """decision second_answer undo settlement closure carried line line_person trial odd odd odd odd_stats nomodel no_time
    midnight midnight no_cutoff elsewhere dispute line_word deleted_word unlinked delete_run restore_run watch release model
    zone gates limits baseline outside broken repaired rename swap many erase rolled_back lookup_fill partial_fill fill
    sorting old_sorting check raw_replace""".split()


def text(row):
    return json.dumps(row, ensure_ascii=False).replace('"HUGE"', "1e999")


@pytest.mark.parametrize("seed", SEEDS)
def test_the_facts_answer_as_the_records_do_in_every_state(project, seed, monkeypatch):
    rng = random.Random(seed)
    state, db = project.state, project.db
    folder = project.directory / "inspections" / RUNS[1]
    folder.mkdir(parents=True)
    with closing(sqlite3.connect(folder / "run.sqlite")) as run, run:
        run.execute("create table run(spec text)")
        run.execute("insert into run values(?)", (json.dumps(dict(mode="sorting")),))
    monkeypatch.setattr(operation_trends, "FILL_CHUNK", 7)
    used = 0

    def store(row, outside=False):
        body = text(row)
        db.execute("insert or replace into mes.decisions values(?,?,?)", (key(row), at(row), body))
        if not outside:
            operation_trends.record(db, json.loads(body))

    def key(row):   # what ``held_now`` takes apart; the body alone can say something else
        name = row.get("decisionId")
        return name if isinstance(name, str) and (name.rpartition("-")[2].isdecimal() or name.startswith("line-")) else "r-99"

    def at(row):
        return row["time"] if isinstance(row.get("time"), str) else None

    def base():
        run, pid = rng.choice(RUNS), rng.randint(1, 4)
        moment = NOW - timedelta(minutes=rng.choice([0, 30, 60 * 26, 60 * 49, 60 * 24 * 4]))
        if rng.random() < .4:   # around midnight of some zone, the change of the clocks included
            zone = rng.choice(ZONES)
            start = datetime(2026, 11, rng.choice([1, 2, 3]), tzinfo=zone).astimezone(timezone.utc)
            moment = start + timedelta(seconds=rng.choice([-3600, -1, 0, 1, 3600, 7200]))
        row = photo(pid, model=rng.choice(["active", "active", "other"]))
        row.update(decisionId=f"{run}-{pid}", runId=run, time=moment.isoformat(), score=rng.random(), photoHash=f"h{rng.randrange(9)}",
                   pixels=f"{rng.randrange(3):032x}", source=rng.choice(["run", "run", "watch"]),
                   modelVerdict=rng.choice(["OK", "OK", "NG", "REVIEW"]), inputStats=dict(BASE, brightness=rng.random() * 90))
        row["verdict"] = {"OK": "합격", "NG": "불합격", "REVIEW": "재검"}[row["modelVerdict"]]
        row["intake"] = dict(modelId=row["modelId"], input=rng.choice(["run", "folder:x"]),
                             driftSeen=dict(held=None, holds=rng.randrange(2)))
        return row

    def persons(row, word=None):
        word = word or rng.choice(["OK", "NG"])
        row = decided(dict(row, humanVerdict=word, verdict="합격" if word == "OK" else "불합격"))
        run, _, pid = row["decisionId"].rpartition("-")
        db.execute("""insert or replace into mes.photo_decisions(run,pid,pixels,decision,seq,trial,sorting) values(?,?,?,?,1,0,0)""",
                   (run, int(pid), row["pixels"], word))
        return row

    actions = ACTIONS * 3
    rng.shuffle(actions)
    for step, action in enumerate(actions):
        row = base()
        if action == "decision":
            store(persons(row))
        elif action == "check":
            state["secondCheckPercent"] = rng.choice([0, 100])
        elif action == "second_answer":
            row = persons(row)
            store(row)
            run, _, pid = row["decisionId"].rpartition("-")
            name = f"second/inspection/{run}-{pid}/1"
            state.setdefault("reviewResults", {})[name] = dict(
                kind="second", action=rng.choice(["agree", "disagree", "unclear", 5]), source="inspection", id=name, item=name, run=run,
                photoId=pid, who=rng.choice(["another", "reviewer", None]), firstReviewer="reviewer", decision=row["humanVerdict"],
                verdict=rng.choice(["OK", "NG"]), at=NOW.isoformat())
            if rng.random() < .3:
                state["reviewResults"].pop(rng.choice(sorted(state["reviewResults"])))
        elif action in ("undo", "settlement", "closure"):
            row = persons(row)
            event = dict(row["overrideHistory"][0], revision=2, actor="manager")
            if action == "undo":
                event.update(event="undo", decision=None, stands=False)
                row.update(humanVerdict=None, verdict="재검")
            elif action == "settlement":
                event.update(event="settlement")
            else:
                event.update(closureReason="lost")
            row["overrideHistory"].append(event)
            store(row)
        elif action == "carried":
            store(dict(persons(row), **{rng.choice(["carriedDecision", "decisionSourceRun"]): rng.choice([RUNS[0], dict(run=RUNS[0], pid=1)])}))
        elif action in ("line", "line_person"):
            word = rng.choice(["OK", "NG"]) if action == "line_person" else None
            verdict = rng.choice(["합격", "합격", "OK", "불합격", "재검"])
            made = line(f"line-{rng.randrange(4)}", {"OK": "합격", "NG": "불합격"}.get(word, verdict), human=word, when=row["time"],
                        model=row["modelId"], model_verdict=row["modelVerdict"], stream=rng.choice([None, "audit", "held"]))
            made.update(score=row["score"], inputStats=row["inputStats"], pixels=row["pixels"])
            if rng.random() < .2:
                made["capture"] = "unproven"
            if rng.random() < .2:
                made["lineSecondCheck"] = dict(state=rng.choice(["pending", "agreed"]), first="reviewer")
            store(decided(made) if word and rng.random() < .8 else made)
        elif action == "trial":
            store(dict(row, trial=rng.choice([True, 1, "yes", 0, False, None, [], 0.0])))
        elif action == "odd":
            row = persons(row) if rng.randrange(2) else row
            for name in rng.sample(FIELDS, rng.choice([1, 1, 2])):
                if rng.random() < .2:
                    row.pop(name, None)
                else:
                    row[name] = rng.choice(ODD)
                    if name == "pixels" and isinstance(row[name], int):   # ``held_now`` hands a huge one to SQLite (older)
                        row[name] = 7
            outside = row.get("decisionId") != key(row) or not isinstance(row.get("time"), str)
            store(row, outside)
        elif action == "odd_stats":
            store(dict(row, inputStats=dict(BASE, brightness=rng.choice(ODD), pixels=rng.choice(ODD)), score=rng.choice(ODD)))
        elif action == "nomodel":
            store(dict(row, modelId=rng.choice([None, "", 5, 1.0, [], "x" * 4097])))
        elif action == "no_time":
            body = dict(row, time=rng.choice(["", " ", None, "2026-11-02", "2026-11-02T09:00:00"]))
            db.execute("insert or replace into mes.decisions values(?,?,?)", (row["decisionId"], row["time"], text(body)))
        elif action == "midnight":
            store(row)
        elif action == "no_cutoff":
            for pid in range(1, rng.randint(2, 5)):
                store(dict(row, decisionId=f"{RUNS[0]}-{pid}", rowId=pid, runId=RUNS[0], verdict="재검", modelVerdict="REVIEW",
                           policy=dict(noCutoffReason=rng.choice([*sorted(old.NO_CUTOFF_FAMILY), "other", 5]))))
        elif action == "elsewhere":
            db.execute("insert or replace into mes.photo_decisions(run,pid,pixels,decision,seq,trial,sorting) values(?,?,?,?,1,0,0)",
                       ("d" * 32, rng.randint(1, 3), row["pixels"], rng.choice(["NG", "NG", "OK"])))
        elif action == "dispute":
            db.execute("insert or replace into mes.photo_decisions(run,pid,pixels,decision,seq,trial,sorting) values(?,4,?,'OK',1,0,0)",
                       ("d" * 32, row["pixels"]))
            db.execute(rng.choice(["insert or replace into mes.photo_disputes values(?,4)", "delete from mes.photo_disputes where run=?"]),
                       ("d" * 32,))
        elif action == "line_word":
            db.execute("delete from mes.line_words")
            if rng.randrange(2):
                db.execute("insert into mes.line_words values('line-9',?,'reject',1)", (row["pixels"],))
        elif action == "deleted_word":
            db.execute("delete from mes.deleted_words")
            if rng.randrange(2):
                db.execute("insert into mes.deleted_words values(?,1,?,'reviewer','NG',?)", ("e" * 32, row["pixels"], NOW.isoformat()))
        elif action == "unlinked":
            db.execute("delete from mes.unlinked_words")
            if rng.randrange(2):
                db.execute("insert into mes.unlinked_words values(?,?,1,'','picture',?)", (f"{RUNS[0]}-1", RUNS[0], NOW.isoformat()))
        elif action == "delete_run":
            run = rng.choice(RUNS)
            state["archivedInspections"] = {run: dict(deletedAt=NOW.isoformat())}
            if rng.randrange(2):
                db.execute("delete from mes.decisions where id>=? and id<?", record_recovery.keys(run))
        elif action == "restore_run":
            state.pop("archivedInspections", None)
        elif action == "watch":
            state[drift_watch.HOLD] = dict(modelId="active")
            state[drift_watch.HOLDS] = 1
        elif action == "release":
            state.pop(drift_watch.HOLD, None)
            state[drift_watch.HOLDS] = rng.choice([0, 1, None, "x"])
        elif action == "model":
            state["activeModelId"] = rng.choice(["active", "active", "other", None])
        elif action == "zone":
            project.zone = rng.choice(ZONES)
        elif action == "gates":
            monkeypatch.setattr(release_gate, "LINE", bool(rng.randrange(2)))
            monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", bool(rng.randrange(2)))
        elif action == "limits":
            state["driftThresholds"] = dict(reviewRate=rng.random(), passToFailRate=rng.random(), inputRelativeChange=rng.random())
        elif action == "baseline":
            state["jobs"]["active"]["driftBaseline"] = rng.choice([BASE, None, dict(BASE, pixels=0), dict(brightness=1)])
        elif action == "outside":
            store(row, True)
        elif action == "broken":
            # ``carried.unconfirmed`` stops at a body that is no JSON while its photo has a decision (older than both branches).
            db.execute("delete from mes.photo_decisions where run||'-'||pid=?", (row["decisionId"],))
            try:
                db.execute("insert or replace into mes.decisions values(?,?,?)",
                           (row["decisionId"], row["time"], rng.choice(["", "[]", "5", "{", None, '{"score":NaN}', b"\xff\xfe"])))
            except sqlite3.OperationalError as exc:
                assert "malformed JSON" in str(exc)   # an older index of the ledger refuses this text
        elif action == "repaired":
            for identifier, in db.execute(f"select id from mes.decisions where {record_recovery.UNREADABLE}").fetchall():
                store(dict(row, decisionId=identifier), bool(rng.randrange(2)))
        elif action == "rename":
            db.execute("update or ignore mes.decisions set id=id||'9' where id in (select id from mes.decisions where length(id) between 33 and 37 limit 2)")
        elif action == "swap":
            db.execute("update mes.decisions set at=?,body=json_set(body,'$.time',?) where id like ? and json_valid(body)",
                       (row["time"], row["time"], RUNS[0] + "%"))
        elif action == "many":
            db.execute("""insert or replace into mes.decisions select substr(id,1,33)||(5+abs(random())%3),at,body from mes.decisions
                          where id like ?""", (RUNS[0] + "-%",))
        elif action == "raw_replace":
            db.execute("replace into mes.decisions select id,at,json_set(body,'$.verdict','재검') from mes.decisions where json_valid(body)")
        elif action == "erase":
            db.execute("delete from mes.decisions where id=?", (row["decisionId"],))
        elif action == "rolled_back":
            db.commit()
            db.execute("begin")
            store(persons(row))
            db.execute("delete from mes.decisions where id like ?", (RUNS[1] + "%",))
            db.rollback()
        elif action == "lookup_fill":
            db.commit()
            operation_trends._fill_lookup(db)
        elif action == "partial_fill":
            db.commit()
            db.execute("update mes.drift_fill set last=null,done=0")
            db.execute("delete from mes.drift_facts")
            db.commit()
            drift_days.fill(db)
        elif action == "fill":
            db.commit()
            while not drift_days.fill(db):
                pass
        elif action == "sorting":
            store(dict(row, sorting=True, modelVerdict=None, prediction=rng.choice(["OK", None]),
                       humanVerdict=rng.choice(["scratch", None]), verdict=rng.choice(["분류 · OK", "분류 · scratch", "재검"])))
        else:
            assert action == "old_sorting"
            store(dict(row, decisionId=f"{RUNS[1]}-1", runId=RUNS[1], rowId=1, modelVerdict=None, prediction="OK", verdict="재검",
                       humanVerdict=rng.choice(["scratch", None]), reasons=["no_verdict"]))
        used += compare(project, 6)
    assert used > 15   # the facts answered, not only the records


# ---------------------------------------------------------------- findings

def _ledger_with_alarm(project, monkeypatch, photos=1):
    directory = project.directory
    directory.mkdir(exist_ok=True)
    (directory.parent / "project.json").write_text(json.dumps(project.project))
    monkeypatch.setattr(drift_watch, "tick", lambda *_: None)
    with ledger.connection(directory) as db:
        db.execute("insert into mes.mail_route(id,recipients) values(1,'[]')")
    for n in range(photos):
        _verdict(directory, n + 1)
    return directory


def _verdict(directory, n, **changes):
    with ledger.connection(directory) as db:
        db.execute("begin immediate")
        ledger.save(db, dict(photo(n), verdict="재검", modelVerdict="REVIEW", **changes))


@pytest.fixture
def stored(tmp_path, monkeypatch):
    """A project whose ledger is a file, with one day that is over the allowance of re-checks and mail set up."""
    made = Project.__new__(Project)
    made.project = dict(id="p", task="classification", project_dir=str(tmp_path))
    made.directory = drift.store.v2_dir(made.project)
    made.zone = ZONES[0]
    made.state = drift.store.State(activeModelId="active", designationHistory=[],
                                   jobs=dict(active=dict(kind="training", last_state="done", driftBaseline=BASE)),
                                   **{drift_watch.SETTINGS: dict(holdAt="off")})
    monkeypatch.setattr(drift, "model_state", lambda project: made.state)
    monkeypatch.setattr(drift, "server_zone", lambda: made.zone)
    _ledger_with_alarm(made, monkeypatch)
    return made


def _sent(directory):
    with ledger.connection(directory) as db:
        return db.execute("select count(*) from mes.drift_sent").fetchone()[0]


def test_the_alarm_of_a_quiet_ledger_goes_out_in_the_first_round(stored):
    drift.queue_alerts(stored.directory)
    assert _sent(stored.directory) == 1


def test_d1_the_alarm_comes_while_verdicts_keep_arriving(stored, monkeypatch):
    read, count = drift_days.Days.read, iter(range(2, 1000))

    def meanwhile(self, *args, **kwargs):
        result = read(self, *args, **kwargs)
        _verdict(stored.directory, next(count))
        return result

    monkeypatch.setattr(drift_days.Days, "read", meanwhile)
    for _ in range(40):
        drift.queue_alerts(stored.directory)
    if not _sent(stored.directory):
        raise Finding("40 rounds over a day that is over its allowance, and no alarm")


def _queue(directory):
    """``(marks of days to read again, alarms noted, mails)``"""
    with ledger.connection(directory) as db:
        return tuple(db.execute(f"select count(*) from mes.{name}").fetchone()[0] for name in ("drift_dirty", "drift_sent", "mail_outbox"))


def test_d1_a_verdict_during_the_reading_is_stored_at_once_and_read_in_the_next_round(stored, monkeypatch):
    """The reading holds nobody up, one round reads each day once, and what came meanwhile keeps its mark."""
    with ledger.connection(stored.directory) as db:   # this one is no reason for an alarm: the verdict below is
        db.execute("delete from mes.decisions")
    with ledger.connection(stored.directory) as db:
        db.execute("begin immediate")
        ledger.save(db, photo(1))
    read, volumes = drift_days.Days.read, []

    def meanwhile(self, *args, **kwargs):
        assert not self.db.in_transaction
        result = read(self, *args, **kwargs)
        volumes.append(result["volume"])
        if len(volumes) == 1:
            with ledger.connection(stored.directory) as db:
                db.execute("pragma busy_timeout=0")   # it would be refused if the reading held the ledger
                db.execute("begin immediate")
                ledger.save(db, dict(photo(2), verdict="재검", modelVerdict="REVIEW"))
        return result

    monkeypatch.setattr(drift_days.Days, "read", meanwhile)
    drift.queue_alerts(stored.directory)
    assert volumes == [1] and _queue(stored.directory) == (1, 0, 0)
    drift.queue_alerts(stored.directory)
    assert volumes == [1, 2] and _queue(stored.directory) == (0, 1, 1)
    drift.queue_alerts(stored.directory)
    assert volumes == [1, 2] and _queue(stored.directory) == (0, 1, 1)


def test_d1_two_rounds_at_once_send_one_alarm(stored, monkeypatch):
    """Two services on one folder: the second one publishes while the first one has read and not yet written."""
    read, inside = drift_days.Days.read, []

    def meanwhile(self, *args, **kwargs):
        result = read(self, *args, **kwargs)
        if not inside:
            inside.append(True)
            drift.queue_alerts(stored.directory)
            _verdict(stored.directory, 2)
        return result

    monkeypatch.setattr(drift_days.Days, "read", meanwhile)
    drift.queue_alerts(stored.directory)
    assert _queue(stored.directory) == (1, 1, 1)   # the verdict after the other round keeps its mark
    drift.queue_alerts(stored.directory)
    assert _queue(stored.directory) == (0, 1, 1)


def test_d1_a_round_that_fails_while_it_publishes_keeps_its_day(stored, monkeypatch):
    def fails(*_):
        raise OSError("no space")

    with monkeypatch.context() as patch:
        patch.setattr(drift.alert_mail, "enqueue", fails)
        with pytest.raises(OSError, match="no space"):
            drift.queue_alerts(stored.directory)
    assert _queue(stored.directory) == (1, 0, 0)
    drift.queue_alerts(stored.directory)
    assert _queue(stored.directory) == (0, 1, 1)


def _uses_facts(directory):
    with ledger.connection(directory) as db:
        assert db.execute("select done from mes.drift_fill").fetchone() == (1,)
        return record_wait.ledger_intact(db)


def test_d2_a_reader_between_a_commit_and_its_stamp_keeps_the_facts(stored, monkeypatch):
    assert _uses_facts(stored.directory)
    ended, looked = record_wait.Ledger._ended, []

    def between(self):
        if self.began and not self.in_transaction and not looked:
            looked.append(True)   # the commit is on the disk, its stamp is not noted yet: another thread opens the page
            with ledger.preview_connection(stored.directory) as page:
                record_wait.ledger_intact(page)
        return ended(self)

    monkeypatch.setattr(record_wait.Ledger, "_ended", between)
    _verdict(stored.directory, 2)
    monkeypatch.setattr(record_wait.Ledger, "_ended", ended)
    assert looked
    _verdict(stored.directory, 3)
    if not _uses_facts(stored.directory):
        raise Finding("every page reads all bodies until the service starts again")


def test_d2_a_table_of_our_own_keeps_the_facts(stored):
    assert _uses_facts(stored.directory)
    with ledger.connection(stored.directory) as db:
        db.execute("create table if not exists mes.made_later(id integer)")
    if not _uses_facts(stored.directory):
        raise Finding("every page reads all bodies until the service starts again")


def test_d2_schema_only_transaction_keeps_the_facts(stored):
    assert _uses_facts(stored.directory)
    with ledger.connection(stored.directory) as db:
        db.execute("begin immediate")
        db.execute("create table mes.made_later(id integer)")
        db.execute("create trigger mes.note after insert on made_later begin select 1; end")
    assert _uses_facts(stored.directory)


def test_d2_an_external_change_still_disables_facts_and_warns_once(stored, caplog):
    assert _uses_facts(stored.directory)
    path = stored.directory / ledger.FILE
    stamp = path.stat()
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns - 10**9))
    assert not _uses_facts(stored.directory)
    _verdict(stored.directory, 2)
    assert not _uses_facts(stored.directory)
    assert sum("Daily reports will read records" in record.message for record in caplog.records) == 1


def test_a_backup_taken_during_the_filling_loses_no_record(stored, monkeypatch, tmp_path):
    monkeypatch.setattr(operation_trends, "FILL_CHUNK", 5)
    for n in range(2, 13):
        _verdict(stored.directory, n)
    for n in range(1, 7):   # a second word on a photo gives its record a new row number
        _verdict(stored.directory, n)
    path = stored.directory / ledger.FILE
    with closing(sqlite3.connect(path)) as db, db:   # the first start after the update
        db.execute("delete from drift_facts")
        db.execute("update drift_fill set last=null,done=0")
    with ledger.connection(stored.directory) as db:
        assert not drift_days.fill(db)
    with team_restore._scrubbed_copy(path, team_restore.SECRET_STORES[ledger.FILE], tmp_path, "copy-") as (copy, _):
        path.write_bytes(copy.read_bytes())
    ledger.forget(stored.directory)
    record_wait._ledger_files.clear()
    with ledger.connection(stored.directory) as db:
        while not drift_days.fill(db):
            pass
        held = held_now.read(stored.project, stored.state, ledger=db)
        days = drift_days.Days(db, stored.directory, "active", stored.state, held, stored.zone, BASE, drift.Thresholds())
        assert days.ready
        volume, records = days.read(NOW.date())["volume"], db.execute("select count(*) from mes.decisions").fetchone()[0]
    assert records == 12
    assert volume == records   # VACUUM INTO keeps the row numbers, on which the filling goes on


def test_d3_no_second_connection_to_the_ledger_while_the_day_is_read(stored, monkeypatch):
    """Such a connection waits for a writer who waits for this very reading. Asked with the state of a later version that
    fills the lookup again (LOOKUP_REVISION) and keeps the facts."""
    stored.state["jobs"]["active"]["kind"] = "training"
    stored.state[drift_watch.REFERENCE] = dict(modelId="active", builtAt="x", score=dict(m=10**6), inputs={})
    stored.state.directory = stored.directory
    with ledger.connection(stored.directory) as db:
        db.execute("begin immediate")
        ledger.save(db, photo(20))
        for n in range(21, 30):   # rows behind it, so the query is still open
            ledger.save(db, dict(photo(n), intake=dict(modelId="active", input=f"folder:{n}", driftSeen=dict(held=None, holds=0))))
        db.execute("update mes.trend_lookup_fill set done=0")
        db.commit()
        held = held_now.read(stored.project, stored.state, ledger=db)
        days = drift_days.Days(db, stored.directory, "active", stored.state, held, stored.zone, BASE, drift.Thresholds())
        assert days.ready and not held.ready
        blocked, unwatched = [], drift_watch.unwatched

        def asked(*args, **kwargs):
            with closing(sqlite3.connect(stored.directory / ledger.FILE, timeout=0)) as writer:
                writer.execute("begin immediate")
                writer.execute("update drift_fill set done=1")
                try:
                    writer.commit()   # a verdict of somebody else at this moment
                except sqlite3.OperationalError:
                    blocked.append(kwargs.get("ledger"))
                    writer.rollback()
            return unwatched(*args, **kwargs)

        monkeypatch.setattr(drift_watch, "unwatched", asked)
        days.read(NOW.date())
    if None in blocked:
        raise Finding("the ledger is held by this reading, and the watch opens it once more")


def test_a_verdict_is_stored_after_the_facts_were_taken_away(stored):
    """Not by the product: the table alone is gone, its triggers are there. The next connection makes it again."""
    with closing(sqlite3.connect(stored.directory / ledger.FILE)) as db, db:
        db.execute("drop table drift_facts")
    _verdict(stored.directory, 2)
    with ledger.connection(stored.directory) as db:
        assert db.execute("select done from mes.drift_fill").fetchone() == (0,)
        while not drift_days.fill(db):
            pass
        assert db.execute("select count(*) from mes.drift_facts where flags is not null").fetchone() == (2,)


def test_an_older_program_that_writes_leaves_a_mark(stored):
    with closing(sqlite3.connect(stored.directory / ledger.FILE)) as db, db:   # knows nothing of the facts
        db.executemany("insert or replace into decisions values(?,?,?)",
                       [(f"r-{n}", NOW.isoformat(), json.dumps(photo(n))) for n in range(1, 4)])
        assert db.execute("select count(*) from drift_facts where flags is null").fetchone() == (3,)


def test_an_interrupted_filling_answers_from_the_records_and_alarms_once(stored, monkeypatch):
    monkeypatch.setattr(operation_trends, "FILL_CHUNK", 3)
    for n in range(2, 9):
        _verdict(stored.directory, n)
    with ledger.connection(stored.directory) as db:
        db.execute("delete from mes.drift_facts")
        db.execute("update mes.drift_fill set last=null,done=0")
        db.commit()
        assert not drift_days.fill(db)
    ledger.forget(stored.directory)   # the service starts again
    read, volumes = drift_days.Days.read, []

    def noted(self, *args, **kwargs):
        result = read(self, *args, **kwargs)
        volumes.append((self.ready and True or False, result and result["volume"]))
        return result

    monkeypatch.setattr(drift_days.Days, "read", noted)
    drift.queue_alerts(stored.directory)
    assert volumes == [(False, 8)] and _sent(stored.directory) == 1
    with ledger.connection(stored.directory) as db:
        while not drift_days.fill(db):
            pass
    _verdict(stored.directory, 9)
    drift.queue_alerts(stored.directory)
    assert volumes[-1] == (True, 9) and _sent(stored.directory) == 1


def test_the_report_of_an_inspection_goes_on_reading_after_what_is_held_was_read(stored):
    """``report_access._any_open`` begins a query, then asks ``held_now.read``, whose snapshot ends in a rollback."""
    from backend.api.v2 import report_access
    run = RUNS[0]
    with ledger.connection(stored.directory) as db:
        db.execute("begin immediate")
        for pid in range(1, 301):
            waits = pid == 300
            row = dict(photo(pid, person=not waits), decisionId=f"{run}-{pid}", runId=run)
            ledger.save(db, dict(row, verdict="재검", modelVerdict="REVIEW") if waits else row)
    with ledger.connection(stored.directory) as db:
        assert report_access._any_open(db, stored.project, stored.state, "someone", "inspection", run, None, None)
        assert not db.in_transaction


def test_a_stop_written_beside_the_snapshot_is_seen_by_the_next_reading(stored, monkeypatch):
    """While what is held is read nobody can store a record; the reject that waited is in the next answer."""
    pixels, refused = "7" * 32, []
    with ledger.connection(stored.directory) as db:
        db.execute("begin immediate")
        ledger.save(db, dict(photo(5), pixels=pixels))
    by_picture = held_now.Held._by_picture

    def reject(timeout):
        with closing(sqlite3.connect(stored.directory / ledger.FILE, timeout=timeout)) as writer:
            writer.execute("insert into photo_decisions(run,pid,pixels,decision,seq,trial,sorting) values(?,1,?,'NG',1,0,0)", ("d" * 32, pixels))
            writer.commit()

    def during(self, db, state):
        if not refused:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                reject(0)
            refused.append(True)
        return by_picture(self, db, state)

    monkeypatch.setattr(held_now.Held, "_by_picture", during)
    before = held_now.read(stored.project, stored.state)
    assert refused and "r-5" not in before.rejected
    reject(5)
    assert "r-5" in held_now.read(stored.project, stored.state).rejected


def _both(project):
    """The day by the facts and by the records."""
    held = held_now.read(project.project, project.state, ledger=project.db)
    days = drift_days.Days(project.db, project.directory, "active", project.state, held, project.zone, BASE, drift.Thresholds())
    assert days.ready
    rows = old._dated(old.day_rows(project.db, NOW.date(), "active", project.directory, {}, project.zone, project.state, held))
    return days.read(NOW.date()), old.summarize(rows, BASE, drift.Thresholds())


def test_d4_a_line_pass_of_the_other_word_follows_the_release(project, monkeypatch):
    project.write(dict(line("line-1", "OK", when=NOW.isoformat()), capture="unproven", score=.5, inputStats=BASE))
    project.db.commit()
    facts, records = _both(project)
    assert facts == records and facts["volume"] == 1
    monkeypatch.setattr(release_gate, "LINE", False)
    facts, records = _both(project)
    assert records["verdictMix"] == {"REVIEW": 1}
    if facts != records:
        raise Finding(f"{facts['verdictMix']} by the facts")


def test_d5_a_damaged_record_of_an_earlier_sorting_inspection_counts_as_sorting(project):
    folder = project.directory / "inspections" / RUNS[1]
    folder.mkdir(parents=True)
    with closing(sqlite3.connect(folder / "run.sqlite")) as run, run:
        run.execute("create table run(spec text)")
        run.execute("insert into run values(?)", (json.dumps(dict(mode="sorting")),))
    row = dict(photo(1), decisionId=f"{RUNS[1]}-1", runId=RUNS[1], policy=5)
    del row["modelVerdict"]
    project.write(row)
    project.db.commit()
    facts, records = _both(project)
    assert records["sortingCount"] == records["volume"] == 1
    if facts != records:
        raise Finding(f"sorting {facts['sortingCount']} by the facts")


def test_d2_the_facts_stay_in_use_while_people_work_through_the_pages(team, monkeypatch):  # noqa: F811
    """An inspection's own file is the first one of these connections, and the ledger is attached to it."""
    app, api = team
    with api:   # with the loops of the service
        api.headers.update(login(api, "admin"))
        stand_in(monkeypatch, held_pass)
        _, base, _ = goodbad(app.state.core, api, "하루")
        path = str((drift.store.v2_dir(project_of(app.state.core, base.rsplit("/", 1)[1])) / ledger.FILE).resolve())
        # One inspection of different pictures: a picture that comes again takes its decision over.
        run, writes = upload(api, base, [f"p{n}.png" for n in range(9)]), 0
        summary = terminal(api, run)
        for turn in range(3):
            assert api.get(base + "/drift?days=7").raise_for_status().json()["days"]
            assert record_wait._ledger_files.get(path), f"the facts are off in turn {turn}"
            before = record_wait._ledger_files[path]
            for pid, word in ((1, "OK"), (2, "NG"), (3, "NG")):
                answer = decide(api, run, summary, turn * 3 + pid, word, 0)
                assert answer.status_code == 200, (turn, pid, answer.text)
                api.get(base + "/drift?days=7").raise_for_status()
            api.put(base + "/review/settings", json=dict(secondCheckPercent=100 if turn % 2 else 0)).raise_for_status()
            for page in ("/decisions/trends", "/operation-trends?days=7", "/review", "/drift/watch"):
                api.get(base + page)
            writes += record_wait._ledger_files.get(path) != before
        assert writes == 3   # the ledger was written, and each time the stamp went with it
        assert record_wait._ledger_files.get(path), "the facts are off"
