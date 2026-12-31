"""T6 of docs/rebuild/design-release-locks-2026-12-23.md: this release opens no data folder that holds line records or data of
a newer release, and refuses before anything of the folder is changed (section 2). What nobody can answer refuses an update
and stops no start."""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

import pytest

from backend import line_records, release_gate, team_upgrade_precheck as precheck
from backend.api.v2 import carried, decision_records, field_reviews, line_answers, line_originals, notice_follow, record_recovery, store
from backend.tests import test_acceptance_rollback_2026_12_22 as rollback

LINE = "0123456789abcdef0123456789abcdef"
OTHER = "f" * 32
PHOTO = LINE + "-7"
AT = "2026-12-01T00:00:00+00:00"
SOURCE = Path(precheck.__file__)


@pytest.fixture(autouse=True)
def as_shipped(monkeypatch):
    monkeypatch.setattr(release_gate, "LINE", False)


@pytest.fixture
def data(tmp_path):
    """An installation with one project whose ledger has every table of this release, all empty."""
    root = tmp_path / "data"
    home = root / "projects" / "part-12345678" / "v2"
    home.mkdir(parents=True)
    (home.parent / "project.json").write_text(json.dumps(dict(
        id="12345678", name="검사", task="classification", project_dir=str(home.parent))), encoding="utf-8")
    with decision_records.connection(home) as db:
        line_answers._request_table(db)
        field_reviews.schema(db)
        carried_held(db)
        record_recovery.schema(db)
        notice_follow.schema(db)
    return root


def carried_held(db):
    db.execute("create table if not exists mes.legacy_held(id text primary key, kind text not null, at text not null)")


def ledger(root):
    return next((root / "projects").glob("*/v2")) / "line-decisions.sqlite"


def write(root, statement, *values):
    with closing(sqlite3.connect(ledger(root), timeout=60)) as db, db:
        db.execute(statement, values)


def row(table, **fields):
    """One row of a table: the fields named, and something for each other column that must have a value. A trigger or an
    index of the ledger that reads JSON goes first: text that is none can stand only where a disk or an earlier version
    left it."""
    def put(root):
        with closing(sqlite3.connect(ledger(root), timeout=60)) as db, db:
            columns = db.execute(f"pragma table_info({table})").fetchall()
            assert columns, table
            given = dict(fields)
            for _, name, kind, needed, default, _ in columns:
                if needed and default is None and name not in given and kind.lower() != "integer primary key":
                    given[name] = 1 if kind.lower() in ("integer", "real") else "x"
            text = f"insert into {table}({','.join(given)}) values({','.join('?' * len(given))})"
            try:
                db.execute(text, tuple(given.values()))
            except sqlite3.OperationalError as error:
                assert "JSON" in str(error)
                for kind, name in db.execute("select type,name from sqlite_master where type in ('trigger','index') "
                                             "and tbl_name=? and sql is not null", (table,)).fetchall():
                    db.execute(f"drop {kind} {name}")
                db.execute(text, tuple(given.values()))
    put.table = table
    return put


def decision(identifier=LINE, **body):
    return row("decisions", id=identifier, at=AT, body=json.dumps(body))


def queued(table, **body):
    return row(table, id=1, body=json.dumps(body))


def original(table, **fields):
    def put(root):
        home = ledger(root).parent
        with line_originals._index(home, create=True) as db:
            db.execute(f"insert into {table}({','.join(fields)}) values({','.join('?' * len(fields))})", tuple(fields.values()))
    put.table = "line-originals " + table
    return put


def raw(statement, *values):
    return lambda root: write(root, statement, *values)


def found(root):
    return [why for _, why in precheck.refusals(root)]


# ---------------------------------------------------------------- the rule

def without_project_file(root):
    next(root.glob("projects/*/project.json")).unlink()


def damaged_project_file(root):
    next(root.glob("projects/*/project.json")).write_text("{", encoding="utf-8")


def linked(place):
    def put(root):
        path = place(root)
        path.rename(root.parent / "elsewhere")
        path.symlink_to(root.parent / "elsewhere")
    return put


def cut(root):
    path = ledger(root)
    path.write_bytes(b"no database at all " * 400)


def damaged_schema(root):
    with closing(sqlite3.connect(ledger(root), timeout=60)) as db, db:
        db.execute("pragma writable_schema=1")
        db.execute("update sqlite_master set sql='create table decisions(' where name='decisions'")


def both(*changes):
    def put(root):
        for change in changes:
            change(root)
    return put


LINKS = {
    "the folder of the projects": lambda root: root / "projects",
    "a project": lambda root: ledger(root).parents[1],
    "its store folder": lambda root: ledger(root).parent,
    "the ledger": ledger,
}
BROKEN = {"that is no JSON": "{", "that is a list": "[]", "that is missing": None}


def body(identifier, text):
    return row("decisions", id=identifier, at=AT, body=text)


COUNTED = {
    "a decision of the line": decision(source="api"),
    "a decision without a source": decision(verdict="합격"),
    "a decision whose source is null": decision(source=None),
    "a source nobody knows": decision(source="other"),
    "a source that is no text": decision(source=3),
    "a request that never ended": row("line_requests", key="k"),
    "a request with its decision": row("line_requests", key="k", decision_id=LINE),
    "only a finding": row("line_findings", decision=LINE),
    "a copy": row("line_copies", id=LINE),
    "a word about a picture": row("line_words", id=LINE),
    "a pass by one person": row("line_single_passes", id=LINE),
    "what an upgrade moved": row("carry_lines", id=1),
    "held from an earlier version": row("legacy_held", id=LINE, kind="line"),
    "a review of the line": row("trend_line_reviews", id=LINE, unreadable=0),
    "a fact of the trend": row("trend_facts", id=LINE),
    "a revision": row("decision_revisions", id=LINE),
    "a check in the field": row("field_checks", check_id=LINE),
    "a damaged record kept aside": row("damaged_decisions", id=LINE),
    "what a receiver was told": row("notice_told", id=LINE),
    "an item of a notice of changes": row("notice_change_items", id=LINE),
    "a record told after a restore": row("restored_records", id=LINE),
    **{f"a waiting notice in {table}": queued(table, source="api", decisionId=LINE) for table in precheck.NOTICE_TABLES},
    **{f"a correction in {table}": queued(table, type="line_pass_withdrawn") for table in precheck.NOTICE_TABLES},
    **{f"a body {name}, under the number of a line's record": body(LINE, text) for name, text in BROKEN.items()},
    "no project file": both(without_project_file, decision(source="api")),
    "a damaged project file": both(decision(source="api"), damaged_project_file),
    **{f"{name} is a link": both(decision(source="api"), linked(place)) for name, place in LINKS.items()},
    "beside a body that nobody can place": both(decision(source="api"), body("x", "{")),
    "a photo of the line": original("uses", id=LINE, digest="d", at=1.0, **{"class": "reject"}),
    "a photo named by a record": original("named", id=LINE, digest="d"),
}
NEWER = {
    "a newer form": raw("insert or replace into carry_index(id,version,next) values(1,?,0)", carried.VERSION + 1),
    "a form that is no number": raw("insert or replace into carry_index(id,version,next) values(1,'later',0)"),
    "a record of the line contract": decision(PHOTO, source="run", recordFormat=1),
    **{f"rows in {table}": (lambda table: lambda root: (write(root, f"create table {table}(id text)"),
                                                        write(root, f"insert into {table} values('x')")))(table)
       for table in precheck.NEWER_TABLES},
}


UNKNOWN = {
    "no database": cut,
    "a damaged schema": damaged_schema,
    **{f"a body {name}, under a number of neither form": body("x", text) for name, text in BROKEN.items()},
    "a link that leads nowhere": both(linked(ledger), lambda root: (root.parent / "elsewhere").unlink()),
    "photos of a line without their index": lambda root: (
        (ledger(root).parent / "line-originals").mkdir(), (ledger(root).parent / "line-originals" / "a.png").write_bytes(b"x")),
}
OPENS = {
    "every table empty": lambda root: None,
    "a folder inspection": decision(PHOTO, source="run"),
    "a live inspection": decision(PHOTO, source="watch"),
    **{f"a body {name}, under the number of a photo": body(PHOTO, text) for name, text in BROKEN.items()},
    **{f"a damaged notice in {table}": row(table, id=1, body="{") for table in precheck.NOTICE_TABLES},
    "no project file": without_project_file,
    "a damaged project file": damaged_project_file,
    **{f"{name} is a link": both(decision(PHOTO, source="run"), linked(place)) for name, place in LINKS.items()},
    "a photo's facts": lambda root: [row(table, **{column: PHOTO})(root) for table, column in precheck.MIXED_TABLES],
    "a photo held": row("legacy_held", id=PHOTO, kind="run"),
    "a review that could not be read": row("trend_line_reviews", id=PHOTO, unreadable=1),
    "a notice about a folder": queued("outbox", source="run", decisionId=PHOTO),
    "a notice about the input of a line": queued("outbox", type="input_stopped", inputType="line"),
    "a commissioning only": lambda root: (row("commissioning_window", id=1)(root), row("commissioning_decisions", id=LINE, at=AT)(root)),
    "the mark of a look at line passes": row("line_single_checked", id=1),
    "the form of this release": raw("insert or replace into carry_index(id,version,next) values(1,?,0)", carried.VERSION),
    "an earlier form": raw("insert or replace into carry_index(id,version,next) values(1,3,0)"),
    "an empty folder of line photos": lambda root: (ledger(root).parent / "line-originals").mkdir(),
    "no ledger": lambda root: ledger(root).unlink(),
    "an earlier ledger without these tables": lambda root: (ledger(root).unlink(), write(
        root, "create table decisions(id text primary key, at text, body text)")),
    "an empty file": lambda root: ledger(root).write_bytes(b""),
    "a project without a store": lambda root: (root / "projects" / "empty").mkdir(),
    "a file beside the projects": lambda root: (root / "projects" / "note.txt").write_text("x"),
}


def files(root):
    return {path.relative_to(root).as_posix(): (path.stat().st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest())
            for path in root.rglob("*") if path.is_file()}


@pytest.mark.parametrize("case", COUNTED)
def test_a_line_record_is_counted_and_nothing_is_written(data, case):
    COUNTED[case](data)
    before = files(data)
    assert found(data) == [1]
    with pytest.raises(line_records.CannotOpen, match="라인 기록 1건"):
        line_records.refuse(data)
    assert files(data) == before


@pytest.mark.parametrize("case", NEWER)
def test_a_form_this_release_does_not_know(data, case):
    NEWER[case](data)
    assert found(data) == [precheck.NEWER]
    with pytest.raises(line_records.CannotOpen, match="더 새로운 버전"):
        line_records.refuse(data)


@pytest.mark.parametrize("case", UNKNOWN)
def test_what_nobody_can_answer_refuses_an_update_and_stops_no_start(data, case):
    UNKNOWN[case](data)
    before = files(data)
    assert found(data) == [precheck.UNKNOWN]
    done = checked(data)
    assert done.returncode == 3 and "| part-12345678 | 판정 기록을 읽을 수 없어" in done.stderr
    line_records.refuse(data)
    line_records.remember(data / "projects")
    assert files(data) == before   # and no mark says that it was answered


def test_a_table_that_cannot_be_read_hides_no_line_record_of_another(data):
    decision(source="api")(data)
    write(data, "drop table line_findings")
    write(data, "create table line_findings(decision text)")
    with closing(sqlite3.connect(ledger(data))) as db, db:
        page, = db.execute("select rootpage from sqlite_master where name='line_findings'").fetchone()
        size, = db.execute("pragma page_size").fetchone()
    with ledger(data).open("r+b") as stream:
        stream.seek((page - 1) * size)
        stream.write(b"\xff" * size)
    assert found(data) == [1]


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="this account may read every folder")
@pytest.mark.parametrize("place", ["projects", "project", "store"])
def test_a_folder_that_cannot_be_listed(data, place):
    folder = dict(projects=data / "projects", project=ledger(data).parents[1], store=ledger(data).parent)[place]
    folder.chmod(0)
    try:
        assert found(data) == [precheck.UNKNOWN]
        line_records.refuse(data)
        line_records.remember(data / "projects")
    finally:
        folder.chmod(0o700)


@pytest.mark.parametrize("case", OPENS)
def test_what_is_no_line_record_opens(data, case):
    OPENS[case](data)
    assert found(data) == []
    line_records.refuse(data)


def test_no_data_folder_is_nothing(tmp_path):
    assert found(tmp_path / "none") == [] and not (tmp_path / "none").exists()


def test_every_table_of_the_rule_is_tried():
    tried = {put.table for put in COUNTED.values() if hasattr(put, "table")}
    asked = {table for table, _ in (*precheck.LINE_TABLES, *precheck.MIXED_TABLES)} | {*precheck.NOTICE_TABLES}
    assert asked | {"decisions", "legacy_held", "trend_line_reviews", "line-originals uses", "line-originals named"} == tried


@pytest.mark.parametrize("table,column", precheck.MIXED_TABLES)
def test_a_line_number_among_those_of_photos_is_found_wherever_it_stands(data, table, column):
    lines = ["0" * 32, "4" * 32, "5" * 32, "f" * 32]
    for number in ("0" * 32, "3" * 32, "5" * 32):   # inspections whose number a line's record has too, comes before or follows
        for photo in (1, 2, 10):
            row(table, **{column: f"{number}-{photo}"})(data)
    for odd in ("", "4", "4" * 31, "4" * 32 + "!", "4" * 33, "G" * 32, "x"):
        row(table, **{column: odd})(data)
    assert found(data) == []
    for count, number in enumerate(lines, 1):
        row(table, **{column: number})(data)
        assert found(data) == [count]


def test_one_decision_in_many_tables_is_one_record(data):
    for case in ("a decision of the line", "a request with its decision", "only a finding", "a copy", "a revision",
                 "a waiting notice in outbox", "a photo of the line"):
        COUNTED[case](data)
    assert found(data) == [1]
    decision(OTHER, source="api")(data)
    assert found(data) == [2]


def test_a_row_that_only_the_log_holds_is_seen(data):
    held = sqlite3.connect(ledger(data))
    try:
        held.execute("pragma journal_mode=wal")
        held.execute("pragma wal_autocheckpoint=0")
        held.execute("insert into decisions values(?,?,?)", (LINE, AT, json.dumps(dict(source="api"))))
        held.commit()
        # As a server that was cut off leaves it: the file and the log, and nobody who has them open.
        copy = data.parent / "cut off"
        home = copy / ledger(data).parent.relative_to(data)
        home.mkdir(parents=True)
        (home.parent / "project.json").write_text("{}", encoding="utf-8")
        for end in ("", "-wal"):
            (home / ("line-decisions.sqlite" + end)).write_bytes(ledger(data).with_name("line-decisions.sqlite" + end).read_bytes())
        assert found(data) == [1] == found(copy)
    finally:
        held.close()


# ---------------------------------------------------------------- the bodies are read once

def photos_of(root, count=3):
    for number in range(1, count + 1):
        decision(f"{LINE}-{number}", source="run", verdict="합격")(root)


def marked(root):
    with closing(sqlite3.connect(ledger(root))) as db:
        return precheck.asked_before(db)


def without_the_mark(root):
    """The ledger as an earlier version left it: it has neither the table nor the triggers."""
    with closing(sqlite3.connect(ledger(root))) as db, db:
        for name in precheck.QUESTION_TRIGGERS:
            db.execute(f"drop trigger if exists {name}")
        db.execute(f"drop table if exists {precheck.QUESTION_TABLE}")


@pytest.fixture
def bodies(monkeypatch):
    """How often the bodies of a ledger were read."""
    read, connect = [], sqlite3.connect

    def connected(*args, **kwargs):
        db = connect(*args, **kwargs)
        db.set_trace_callback(lambda text: read.append(1) if "json is not null" in text else None)
        return db
    monkeypatch.setattr(precheck.sqlite3, "connect", connected)
    return read


def long_ago(root):
    for path in root.rglob("*"):
        os.utime(path, (1_700_000_000, 1_700_000_000))
    time.sleep(.2)   # ``ctime`` cannot be set


def start(root):
    line_records.refuse(root)
    line_records.refuse(None, projects=root / "projects")
    line_records.refuse(None, projects=root / "projects")
    line_records.remember(root / "projects")


def test_a_new_ledger_is_marked_when_it_is_made(data, bodies):
    photos_of(data)
    assert marked(data)
    start(data)
    assert bodies == []


def test_the_first_start_reads_the_bodies_once_and_the_next_does_not(data, bodies):
    photos_of(data)
    without_the_mark(data)
    long_ago(data)
    start(data)
    assert len(bodies) == 1 and marked(data)
    line_records._none_found.clear()   # another process
    start(data)
    assert len(bodies) == 1


def test_one_process_reads_again_what_was_written_since(data, bodies):
    photos_of(data)
    without_the_mark(data)
    long_ago(data)
    line_records.refuse(data)
    line_records.refuse(data)
    assert len(bodies) == 1
    decision(PHOTO, source="watch")(data)
    line_records.refuse(data)
    assert len(bodies) == 2
    decision(source="api")(data)
    with pytest.raises(line_records.CannotOpen, match="라인 기록 1건"):
        line_records.refuse(data)


def test_a_change_beside_the_ledger_is_read_too(data):
    long_ago(data)
    line_records.refuse(data)
    row("line_copies", id=LINE)(data)
    with pytest.raises(line_records.CannotOpen):
        line_records.refuse(data)


@pytest.mark.parametrize("body", (
    json.dumps(dict(source="api")), json.dumps(dict(verdict="합격")), json.dumps(dict(source="run", recordFormat=2)),
    "[1]", "{", "", None))
@pytest.mark.parametrize("way", ("a new record", "a record in the place of another", "a body changed in place"))
def test_a_connection_that_knows_nothing_of_this_version_takes_the_mark_away(data, way, body):
    photos_of(data)
    assert marked(data)
    with closing(sqlite3.connect(ledger(data))) as db, db:
        for kind, name in db.execute("select type,name from sqlite_master where type='index' and tbl_name='decisions' "
                                     "and sql is not null").fetchall():
            db.execute(f"drop {kind} {name}")   # an index over JSON would refuse the text before the trigger sees it
        for name, in db.execute("select name from sqlite_master where type='trigger' and tbl_name='decisions'").fetchall():
            if name not in precheck.QUESTION_TRIGGERS:
                db.execute(f"drop trigger {name}")
        if way == "a new record":
            db.execute("insert into decisions values(?,?,?)", (LINE, AT, body))
        elif way == "a record in the place of another":
            db.execute("insert or replace into decisions values(?,?,?)", (f"{LINE}-1", AT, body))
        else:
            db.execute("update decisions set body=? where id=?", (body, f"{LINE}-1"))
    assert not marked(data)
    assert found(data) != [] or body in ("", "{", "[1]", None) and way != "a new record"   # the number says that it is a photo's


@pytest.mark.parametrize("name", precheck.QUESTION_TRIGGERS)
@pytest.mark.parametrize("change", ("dropped", "another one of that name"))
def test_without_a_trigger_as_it_was_made_everything_is_read(data, name, change):
    photos_of(data)
    with closing(sqlite3.connect(ledger(data))) as db, db:
        db.execute(f"drop trigger {name}")
        if change != "dropped":
            db.execute(f"create trigger {name} after insert on decisions begin select 1; end")
    decision(source="api")(data)
    if name.endswith("update"):   # the other trigger saw the record
        assert not marked(data)
    assert found(data) == [1]


def test_a_mark_of_another_question_does_not_count(data, monkeypatch):
    photos_of(data)
    monkeypatch.setattr(precheck, "QUESTION", precheck.QUESTION + 1)
    assert not marked(data)


def test_a_stop_between_the_read_and_the_mark_leaves_none(data, bodies, monkeypatch):
    photos_of(data)
    without_the_mark(data)
    long_ago(data)
    line_records.refuse(data)
    before = files(data)

    class Stopped(BaseException):
        pass

    def stopped(db, schema="main"):
        mark(db, schema)
        raise Stopped
    mark = line_records.mark
    with monkeypatch.context() as patch:
        patch.setattr(line_records, "mark", stopped)
        with pytest.raises(Stopped):
            line_records.remember(data / "projects")
    assert not marked(data) and files(data) == before
    line_records._none_found.clear()
    start(data)
    assert len(bodies) == 2 and marked(data)


def test_a_line_record_that_came_after_the_question_gets_no_mark(data):
    photos_of(data)
    without_the_mark(data)
    line_records.refuse(data)
    decision(source="api")(data)
    line_records.remember(data / "projects")
    assert not marked(data) and found(data) == [1]


def test_a_ledger_that_is_being_written_keeps_no_start_waiting(data, caplog):
    photos_of(data)
    without_the_mark(data)
    with closing(sqlite3.connect(ledger(data), isolation_level=None)) as other:
        other.execute("begin immediate")
        line_records.remember(data / "projects")
        other.execute("rollback")
    assert not marked(data) and "reads every record" in caplog.text


def test_behind_a_link_another_file_can_change(data):
    photos_of(data)
    linked(ledger)(data)
    long_ago(data.parent)
    line_records.refuse(data)
    decision(source="api")(data)
    with pytest.raises(line_records.CannotOpen):
        line_records.refuse(data)


def test_the_newest_form_is_the_one_of_the_ledger():
    assert precheck.LEDGER_VERSION == carried.VERSION


def test_the_sentences(data):
    decision(source="api")(data)
    name = "part-12345678"
    with pytest.raises(line_records.CannotOpen) as refused:
        line_records.refuse(data)
    assert str(refused.value).splitlines() == [
        f"이 버전으로 올릴 수 없는 프로젝트 | {name} | 라인 기록 1건",
        "서버를 시작하지 않았습니다. 이 데이터 폴더를 만든 버전으로 여십시오."]
    assert list(precheck.refusal_lines([("a\nb", precheck.UNKNOWN), (name, precheck.NEWER), (name, 12345)])) == [
        "이 버전으로 올릴 수 없는 프로젝트 | a�b | 판정 기록을 읽을 수 없어 라인 기록이 있는지 확인하지 못했습니다.",
        f"이 버전으로 올릴 수 없는 프로젝트 | {name} | 더 새로운 버전이 저장한 자료입니다.",
        f"이 버전으로 올릴 수 없는 프로젝트 | {name} | 라인 기록 12,345건"]


# ---------------------------------------------------------------- the places

def checked(root):
    return subprocess.run([sys.executable, "-", str(root)], input=SOURCE.read_text(encoding="utf-8"), capture_output=True,
                          text=True, timeout=120, cwd=root.parent)


def test_the_check_before_an_upgrade_ends_with_three_and_says_it_last(data):
    assert checked(data).returncode == 0
    decision(source="api")(data)
    before = files(data)
    done = checked(data)
    assert done.returncode == 3 and files(data) == before
    assert done.stderr.splitlines() == [
        "이 버전으로 올릴 수 없는 프로젝트 | part-12345678 | 라인 기록 1건",
        "라인 기록 때문에 업그레이드를 멈췄습니다. 이번 버전은 라인 연동을 제공하지 않으며, 라인 기록이 있는 설치를 열지 않습니다. "
        "대상 버전으로 전환하거나 자료를 변환하지 않았습니다. 지금 버전을 계속 사용하거나, 새 데이터 폴더에 이 버전을 따로 설치하십시오."]


def test_no_application_is_made_over_line_records(data, tmp_path, monkeypatch):
    from backend import main, team_server
    decision(source="api")(data)
    before, made = files(data), []
    monkeypatch.setattr(main, "_admitted_create_app", lambda *_: made.append(1))
    with pytest.raises(line_records.CannotOpen):
        main.create_app(project_dir=str(data / "projects"))
    with pytest.raises(line_records.CannotOpen):
        team_server.make_app(data, tmp_path / "dist", "https://localhost")
    assert made == [] and files(data) == before


def test_what_came_in_after_the_application_was_made_stops_its_start(data, monkeypatch):
    from fastapi.testclient import TestClient

    from backend import main
    app = main.create_app(project_dir=str(data / "projects"))
    decision(source="api")(data)
    began = []
    monkeypatch.setattr(main, "_admitted_lifespan", lambda app: began.append(1))
    with pytest.raises(line_records.CannotOpen), TestClient(app):
        pass
    assert began == []


@pytest.mark.parametrize("module,arguments,said", [
    ("backend.team_server", ["serve", "--data", "{data}", "--port", "9", "--origin", "https://localhost:9"], line_records.START),
    ("backend.team_restore", ["migrate", "{data}"], line_records.MOVE)])
def test_a_command_over_line_records_ends_with_one_and_moves_nothing(data, tmp_path, module, arguments, said):
    decision(source="api")(data)
    from backend.tests.prepared_installation import prepare
    prepare(data)
    (data / ".team-data-root.json").write_text(json.dumps({"root": "/earlier/place"}), encoding="utf-8")
    before = files(data)
    done = subprocess.run([sys.executable, "-m", module, *(text.format(data=data) for text in arguments)], capture_output=True,
                          text=True, timeout=240, env={**os.environ, "HOME": str(tmp_path / "home"),
                                                       "VISION_AI_STUDIO_USER_DATA_DIR": str(tmp_path / "state")})
    assert done.returncode == 1, (done.stdout, done.stderr)
    assert done.stderr.strip().splitlines()[-1] == said and "라인 기록 1건" in done.stderr
    after = files(data)
    assert {name: after.get(name) for name in before} == before


def test_a_restore_ends_before_the_first_move_and_a_return_goes_on(data, monkeypatch):
    from backend import team_restore
    decision(source="api")(data)
    moved = []

    def move(*_, **__):
        moved.append(1)
        raise RuntimeError("moved")
    monkeypatch.setattr(team_restore, "migrate", move)
    before = files(data)
    with pytest.raises(line_records.CannotOpen) as refused:
        team_restore.restore_legacy(data, "0" * 64)
    assert str(refused.value).splitlines()[-1] == line_records.RESTORE and moved == [] and files(data) == before
    with pytest.raises(RuntimeError):   # the version that made the data gets it back
        team_restore.restore_legacy(data, "0" * 64, for_return=True)
    assert moved == [1]


def test_a_backup_with_line_records_is_not_restored_and_stays(data, tmp_path):
    from backend import team_restore
    from backend.engine.shared_accounts import AccountStore
    AccountStore(data / "accounts" / "accounts.sqlite").bootstrap("admin", "Release-lock-2026-line")
    (data / ".team-data-root.json").write_text(json.dumps({"root": str(data)}), encoding="utf-8")
    archive, target = tmp_path / "kept.tar.gz", tmp_path / "restored"
    decision(source="api")(data)
    team_restore.backup(data, archive)
    kept = hashlib.sha256(archive.read_bytes()).hexdigest()
    with pytest.raises(line_records.CannotOpen) as refused:
        team_restore.restore(target, archive)
    assert str(refused.value).splitlines()[-1] == line_records.RESTORE
    assert not target.exists()   # what was unpacked is put away again: no server can start on it
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == kept


def zipped(tmp_path, *members):
    from zipfile import ZipFile
    path = tmp_path / "project.zip"
    with ZipFile(path, "w") as out:
        for name, content in members:
            out.writestr(name, content)
    return path


@pytest.mark.parametrize("held", [True, False])
def test_the_backup_of_one_project_is_asked_before_it_is_unpacked(data, tmp_path, held):
    from zipfile import ZipFile

    if held:
        decision(source="api")(data)
    archive = zipped(tmp_path, ("project/project.json", "{}"), ("project/v2/line-decisions.sqlite", ledger(data).read_bytes()))
    before = files(tmp_path)
    with ZipFile(archive) as source:
        if held:
            with pytest.raises(line_records.CannotOpen, match="라인 기록 1건"):
                line_records.refuse_archive(source, archive.name)
        else:
            line_records.refuse_archive(source, archive.name)
    assert files(tmp_path) == before


@pytest.mark.parametrize("member", [("project/v2/line-originals/photos/a.png", b"x"),
                                    ("project/v2/line-decisions.sqlite", b"no database at all " * 400)], ids=["photos", "ledger"])
def test_a_backup_of_one_project_that_nobody_can_answer_for_is_restored(tmp_path, member):
    from zipfile import ZipFile
    archive = zipped(tmp_path, ("project/project.json", "{}"), member)
    with ZipFile(archive) as source:
        line_records.refuse_archive(source, archive.name)


def test_a_refused_restore_of_one_project_leaves_no_folder(data, tmp_path):
    from backend.engine import project_archive
    folder = ledger(data).parents[1]
    archive = project_archive.create_archive(dict(id="12345678", name="검사", task="classification", project_dir=str(folder)),
                                             tmp_path / "archives")
    path = Path(archive["archive_path"])
    target = tmp_path / "copy"
    decision(source="api")(data)
    second = project_archive.create_archive(dict(id="12345678", name="검사", task="classification", project_dir=str(folder)),
                                            tmp_path / "archives" / "second")
    other = Path(second["archive_path"])
    with pytest.raises(project_archive.ArchiveError, match="라인 기록 1건"):
        project_archive.restore_archive(other, target)
    assert not target.exists() and not list(tmp_path.glob(".copy*"))
    project_archive.restore_archive(path, target)
    assert (target / "project.json").is_file()


# ---------------------------------------------------------------- the upgrade itself

@pytest.fixture
def installed(tmp_path):
    """An earlier version that offers the line runs; the next release is this one."""
    made = rollback.Site(tmp_path)
    gate = made.checkout / "backend" / "release_gate.py"
    shipped = gate.read_text(encoding="utf-8")
    assert shipped.count("\nLINE = False") == 1
    gate.write_text(shipped.replace("\nLINE = False", "\nLINE = True"), encoding="utf-8")
    made.previous = made.commit()
    made.next = made.release("backend/release_gate.py", shipped)
    home = made.data / "projects" / "part-12345678" / "v2"
    store.init_project(dict(project_dir=str(home.parent)))
    (home.parent / "project.json").write_text(json.dumps(dict(id="12345678", name="검사", task="classification")), encoding="utf-8")
    write_new = "create table decisions(id text primary key, at text, body text)"
    with closing(sqlite3.connect(home / "line-decisions.sqlite")) as db, db:
        db.execute(write_new)
    try:
        yield made
    finally:
        made.run("deploy/teamctl", "stop", check=False)


@pytest.mark.skipif(sys.platform != "linux", reason="the upgrade tool runs on the server's system")
@pytest.mark.parametrize("when", ["before the stop", "between the two checks"])
def test_an_upgrade_over_line_records_keeps_the_version_that_made_them(installed, tmp_path, when):
    site = installed
    site.run("deploy/teamctl", "start")
    assert site.health() == 200, site.log.with_name("service.log.server").read_text()[-3000:]
    controller = site.checkout / "deploy" / "teamctl"
    if when == "before the stop":
        decision(source="api")(site.data)
    else:
        controller, act = tmp_path / "controller", tmp_path / "act.py"
        act.write_text("import sqlite3, sys\ndb = sqlite3.connect(sys.argv[1], timeout=30)\nwith db:\n"
                       f"    db.execute('insert or ignore into decisions(id,at,body) values(?,?,?)', ({LINE!r}, {AT!r}, '{{\"source\":\"api\"}}'))\n")
        rollback.script(controller, f"""#!/usr/bin/env bash
if [[ $1 == stop ]]; then '{sys.executable}' '{act}' '{ledger(site.data)}'; fi
exec '{site.checkout}/deploy/teamctl' "$@"
""")
    calls = len(site.calls())
    done = site.run(rollback.REPO / "deploy" / "upgrade", site.checkout, controller, site.next, check=False)
    assert done.returncode == 3, (done.stdout, done.stderr)
    assert "라인 기록 1건" in done.stderr and "라인 기록 때문에 업그레이드를 멈췄습니다." in done.stderr
    assert site.calls()[calls:].count("stop") == (when != "before the stop")
    # The code was not changed, the data not converted, and the earlier version answers.
    assert site.head() == site.previous and not list((site.data / "backups").glob("*.tar.gz"))
    assert site.health() == 200
    with closing(sqlite3.connect(ledger(site.data))) as db:
        assert db.execute("select body from decisions").fetchall() == [('{"source": "api"}' if when == "before the stop" else '{"source":"api"}',)]
