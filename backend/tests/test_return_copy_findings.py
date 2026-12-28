"""A return must also reach copies left in the pass folder at an interrupted publication or withdrawal."""
from contextlib import closing
import json
import sqlite3

from backend import upgrade_return as undo
from backend.api.v2 import live_copies as live


def test_entering_and_unsettled_findings_are_each_checked_once(tmp_path):
    path = tmp_path / "ledger"
    assert undo._kept_folders(path, "run") == {}
    with closing(sqlite3.connect(":memory:")) as db, db:
        db.execute("attach database ? as mes", (str(path),))
        live.schema(db)
        db.execute("""insert into mes.copy_files(run,pid,snapshot,folder,name,label,published,entering,at)
                      values('run',1,'','out','one',?,1,1,'')""", (live.REVIEW,))
        db.execute("""insert into mes.live_copy_returns(run,pid,publication,name,folder,state,at,target)
                      values('run',1,'','one','out','pending','',?)""", (live.PASS,))
        db.executemany("""insert into mes.copy_findings(run,pid,publication,folder,name,kind,foundAt,went,settledAt)
                          values('run',?,'','out',?,?,'',?,?)""", [
            (1, 'one', live.FOUND, None, None), (2, 'two', live.FOUND, live.PASS, None),
            (3, 'three', live.FOUND, live.REVIEW, None), (4, 'four', live.FOREIGN, live.PASS, None),
            (5, 'five', live.FOUND, live.PASS, 'done')])
    assert [(row["pid"], row["sure"]) for row in undo._listed_passes(path)] == [(1, False), (2, False)]
    assert undo._kept_folders(path, "run") == {(1, ""): live.REVIEW, (2, ""): live.REVIEW}
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("delete from live_copy_returns")
        db.execute("delete from copy_findings")
    assert [row["pid"] for row in undo._listed_passes(path)] == [1]


def test_the_writer_carries_the_private_name_only_for_the_move_that_claimed_it(tmp_path):
    from backend.api.v2 import copy_records
    from backend.tests.test_copy_retention_2026_12_22 import opened

    data, output = tmp_path / "data", tmp_path / "out"
    output.mkdir()
    (data / "projects" / "project").mkdir(parents=True)
    with opened(output) as fd, copy_records.connection(data) as db:
        import os

        with db:
            db.execute("""insert into copies(registration,output,path,size,mtime_ns,ino,sha256,root_ino,written_at,aside)
                          values('out',?,'a/x',1,1,1,'digest',?,1,'private')""", (str(output), os.fstat(fd).st_ino))
        project = dict(project_dir=data / "projects" / "project")
        for token, expected in (("other", ("a/x", "private")), ("private", ("b/x", None))):
            changes = copy_records.changes_for(fd)
            with copy_records.moving(project, (output, fd)):
                copy_records.renamed("a", "x", "b", "x", aside=token)
            with changes.checking(lambda: False):
                assert tuple(db.execute("select path,aside from copies").fetchone()) == expected


def test_an_interrupted_file_operation_is_not_reported_as_out(tmp_path, monkeypatch):
    from backend.api.v2 import return_copies

    monkeypatch.setattr(live, "_bounded", lambda *args: (live.PENDING, None, None))
    row = dict(project="test", run="r", pid=1, snapshot="", output="out", file="x", target=live.REVIEW)
    assert return_copies.leave(tmp_path, {}, row, False) == dict(state="stays", why="timeout", other=None)


def test_a_cancelled_watch_never_unlinks_somebody_elses_file(tmp_path):
    from backend.tests.test_copy_retention_2026_12_22 import opened

    stage = "." + "a" * 32
    root = tmp_path / "inspection"
    root.mkdir()
    (root / "1").write_bytes(b"photo")
    (tmp_path / stage).write_bytes(b"personal")
    (tmp_path / (stage + live._OFF)).write_bytes(b"photo")
    with opened(tmp_path) as fd:
        live.discard(fd, stage, root, 1)
    assert (tmp_path / stage).read_bytes() == b"personal"
    assert not (tmp_path / (stage + live._OFF)).exists()


def test_receipts_alone_can_identify_a_model_pass_but_an_unreadable_inspection_cannot(tmp_path):
    from backend.api.v2.return_opinions import stands

    path = tmp_path / "run.sqlite"
    body = {"decisionId": "run-1", "verdict": "합격"}
    with closing(sqlite3.connect(path)) as db:
        db.execute("create table snapshots(pid integer, copied integer, copiedLabel text, copiedName text)")
        assert stands(body, {}, (path, "run", 1)) is False
        db.execute("create table photos(pid integer)")
        assert stands(body, {}, (path, "run", 1)) is None


def test_a_model_pass_from_the_copy_list_uses_its_exact_ledger_key_and_its_own_answers(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger"
    bodies = [
        dict(verdict=live.PASS, decisionId="run-1"),
        dict(verdict=live.PASS),
        dict(verdict=live.PASS, decisionId="other-3"),
        dict(verdict=live.PASS, regionHistory=[{"decision": "confirm"}]),
    ]
    with closing(sqlite3.connect(ledger)) as db, db:
        db.execute("create table decisions(id text primary key, body text)")
        db.executemany("insert into decisions values(?,?)", [(f"run-{pid}", json.dumps(body))
                                                             for pid, body in enumerate(bodies, 1)])
    state = {"reviewResults": {"second/inspection/run-2/1": {"action": "agree"}}}
    passes = {}
    undo._kept_verdicts(ledger, "run", state, passes)
    assert len(passes) == 4
    assert undo._disputed(passes, state) == {("run", i): "unclear" for i in (2, 3, 4)}
    monkeypatch.setattr(undo, "ASK_OPINIONS", "raise SystemExit(1)")
    assert undo._disputed(passes, state) == {("run", i): "unclear" for i in (2, 3, 4)}


def test_a_late_cancellation_never_overwrites_an_occupied_private_name(tmp_path):
    import pytest

    from backend.tests.test_copy_retention_2026_12_22 import opened

    stage = "." + "b" * 32
    original, occupied = tmp_path / stage, tmp_path / (stage + live._OFF)
    original.write_bytes(b"photo")
    occupied.write_bytes(b"somebody else")
    with opened(tmp_path) as fd:
        with pytest.raises(FileExistsError):
            live.call_off(fd, stage)
        assert original.read_bytes() == b"photo" and occupied.read_bytes() == b"somebody else"
        occupied.unlink()
        assert live.call_off(fd, stage) and live.call_off(fd, stage)
        assert occupied.read_bytes() == b"photo" and not original.exists()
