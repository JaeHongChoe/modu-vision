"""A transaction that keeps every other writer from the decision ledger for more than two seconds leaves one line in the
log of the server: which function began it, and how long it lasted, and no text of a record (R184)."""
import logging

import pytest

from backend.api.v2 import decision_records, inspection, record_wait
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

PRIVATE = "a text of the record"


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    with decision_records.connection(tmp_path):
        pass   # made
    clock = [100.0]
    monkeypatch.setattr(record_wait, "monotonic", lambda: clock[0])

    def later(seconds):
        clock[0] += seconds

    return tmp_path, later


def held(caplog):
    return [entry.getMessage() for entry in caplog.records if entry.name == record_wait.__name__]


def a_long_write(directory, later, *, begin, leave="commit", seconds=2.5):
    with decision_records.connection(directory) as db:
        if begin:
            db.execute(begin)
        db.execute("insert into mes.decisions(id,at,body) values('one','2026-12-29',?)", (f'{{"decisionId":"{PRIVATE}"}}',))
        later(seconds)
        if leave == "break":
            raise KeyError("one")
        if leave != "return":
            getattr(db, leave)()


@pytest.mark.parametrize("begin", ["begin immediate", "begin", None])
@pytest.mark.parametrize("leave", ["commit", "rollback", "return", "close", "break"])
def test_a_long_write_is_named_once(ledger, caplog, begin, leave):
    try:
        a_long_write(*ledger, begin=begin, leave=leave)
    except KeyError:
        assert leave == "break"
    except Exception:
        assert leave == "close"   # (the block that opened it closes it once more)
    line, = held(caplog)
    assert "for 2.5 s" in line and "test_ledger_held_2026_12_29.a_long_write" in line
    assert PRIVATE not in line and "insert" not in line and "one" not in line.split()


def test_a_short_write_and_a_long_reading_are_not(ledger, caplog):
    directory, later = ledger
    a_long_write(directory, later, begin="begin immediate", seconds=1.9)
    with decision_records.connection(directory) as db:
        db.execute("begin")
        assert db.execute("select count(*) from mes.decisions").fetchone() == (1,)
        later(30)
        db.commit()
        later(30)
        db.execute("begin immediate")   # what went before is not counted
    assert held(caplog) == []


def test_the_wait_for_another_writer_is_no_holding(ledger, caplog, monkeypatch):
    directory, later = ledger
    began = record_wait.Ledger._run

    def waits(db, call, sql, *given):
        return began(db, lambda *each: (call(*each), later(9) if "immediate" in sql or "insert" in sql else None)[0], sql, *given)

    monkeypatch.setattr(record_wait.Ledger, "_run", waits)
    with decision_records.connection(directory) as db:
        db.execute("begin immediate")
    assert held(caplog) == []
    with decision_records.connection(directory) as db:   # here the two cannot be told apart, and the line says it
        db.execute("insert into mes.decisions(id,at,body) values('two','2026-12-29','{}')")
    line, = held(caplog)
    assert "its first change took 9.0 s, the wait for another writer included" in line


def test_an_inspection_written_together_with_the_ledger_is_named_and_its_file_alone_is_not(tmp_path, caplog, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(record_wait, "monotonic", lambda: clock[0])
    root = tmp_path / "v2" / "inspections" / "run"
    root.mkdir(parents=True)
    for attached in (False, True):
        with inspection.connection(root) as db:
            if attached:
                decision_records.attach(db, tmp_path / "v2")
            db.execute("begin immediate")
            clock[0] += 3
        assert len(held(caplog)) == attached


def test_a_decision_leaves_the_line_with_its_own_function(reviewers, caplog, monkeypatch):  # noqa: F811
    from backend.tests.test_crosscheck_verdict_second_2026_12_19 import decide, terminal, upload
    api, _, base, project = reviewers
    monkeypatch.setattr(record_wait, "HELD_SECONDS", -1)
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    caplog.clear()
    caplog.set_level(logging.WARNING)
    assert decide(api, run, summary, 1, "NG", 0).status_code == 200
    assert any("inspection" in line or "decision_records" in line for line in held(caplog))
