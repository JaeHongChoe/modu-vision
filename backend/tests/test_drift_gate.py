"""The durable "this input may pass by itself" of the drift watch (drift_gate).

The round-3 cross-check file reproduces the reported faults. Here: what closes an input when a stored fact is missing,
damaged, old or somebody else's; what a photo becomes when its input closes between judgement and commit; and the
audit row of every bulk recall.
"""
import sqlite3
import time

import pytest

from backend.api.v2 import decision_records as ledger, drift_gate, drift_watch as watch
from backend.api.v2 import store
from backend.tests import drift_seed
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_verdict import goodbad, model_pass, passed, stand_in, terminal, upload
from backend.tests.test_drift_hold_paths import stored_allowance
from backend.tests.test_drift_watch import _operating_project, _rows, _save
from backend.tests.test_review_claude_drift_2026_12_22 import by_name, earn, reference

pytestmark = pytest.mark.usefixtures("real_watch")


def watched(app, api, seed=21):
    """A project whose uploaded photos the shipped watch has confirmed over a real window."""
    _, project, directory = _operating_project(app, api)
    _save(directory, _rows(seed, "none", 200))
    watch.tick(directory, force=True)
    assert reason(project) is None
    return project, directory


def reason(project, model="active", stream="run"):
    return watch.unwatched(store.metadata(project)[0], model, stream)


# ---------------------------------------------------------------- closed is the default

def test_after_a_restart_every_input_is_closed_until_its_project_was_looked_at(server, monkeypatch):  # noqa: F811
    project, directory = watched(*server)
    drift_seed.restart(monkeypatch)
    assert reason(project) == "drift_calculation_failed"
    watch.tick(directory)
    assert reason(project) is None      # nothing has to be earned again: the look only has to be of this run


@pytest.mark.parametrize("damage", ["missing", "unreadable", "other-model", "failed", "old"])
def test_a_fact_that_cannot_be_trusted_closes_the_input(server, damage):  # noqa: F811
    project, directory = watched(*server)
    path = directory / drift_gate.FILE
    if damage == "missing":
        path.unlink()
    elif damage == "unreadable":
        path.write_bytes(b"not a database" * 100)
    else:
        with sqlite3.connect(path) as db:
            db.execute({"other-model": "update look set model='another'", "failed": "update look set failed=1",
                        "old": f"update look set at=at-{drift_gate.STALL + 1}"}[damage])
    assert reason(project) in watch.UNWATCHED
    assert reason(project, stream="line:another") in watch.UNWATCHED


def test_a_ledger_that_lost_records_puts_every_input_back(server):  # noqa: F811
    project, directory = watched(*server)
    with sqlite3.connect(directory / ledger.FILE) as db:
        db.execute("delete from drift_order where seq>(select max(seq)-50 from drift_order)")
    assert reason(project) == watch.COLLECTING
    watch.tick(directory, force=True)
    state = store.metadata(project)[0]
    assert reason(project) == watch.COLLECTING
    assert [(e["event"], e["cause"]) for e in watch.history(state)][-1] == ("restarted", "ledger")


def test_an_older_look_that_finishes_later_changes_nothing(tmp_path):
    first, second = drift_gate.number(tmp_path), drift_gate.number(tmp_path)
    drift_gate.fail(tmp_path, second, "m")
    drift_gate.finish(tmp_path, first, "m", time.monotonic(), ledger=("a", 1), basis="b", confirmed=["run"], at="now")
    facts = drift_gate.read(tmp_path)
    assert facts["look"]["failed"] and facts["look"]["number"] == second and not facts["confirmed"]


@pytest.mark.usefixtures("opened_release")
def test_a_photo_judged_while_open_is_not_passed_when_its_input_closes_before_the_commit(server, monkeypatch):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, model_pass)
    _, base, project = goodbad(app, api, "판정과 저장 사이")
    stored_allowance(monkeypatch)
    reference(project)
    earn(project, "run")
    shut, closed = drift_gate.Commit.shut, []

    def closes_first(self, question):
        if self.db is None and not closed:
            closed.append(1)
            drift_seed.found(project)
        return shut(self, question)

    monkeypatch.setattr(drift_gate.Commit, "shut", closes_first)
    run = upload(api, base, ["a.png", "ng.png"])
    terminal(api, run)
    photos = by_name(api, run)
    assert closed and passed(api, run) == 0
    assert photos["a.png"]["verdict"] == "REVIEW" and photos["a.png"]["reasonCode"] == "stop_unconfirmed"
    assert photos["ng.png"]["verdict"] == "NG"


# ---------------------------------------------------------------- the audit row of a bulk recall

def _recall(directory, **row):
    with ledger.connection(directory) as db:
        row = dict(dict(id="one", process="gone", hold="h", model="active", actor="kim", at="2026-12-01T00:00:00+00:00",
                        sent=3, unsent=1, state=None), **row)
        db.execute(f"insert into mes.drift_recalls({','.join(row)}) values({','.join('?' * len(row))})", tuple(row.values()))


def test_a_recall_whose_process_ended_is_entered_as_interrupted_once(server):  # noqa: F811
    project, directory = watched(*server)
    _recall(directory)
    _recall(directory, id="two", process=drift_gate.RUN)         # still running: not entered yet
    for _ in range(2):
        watch.tick(directory, force=True)
    state = store.metadata(project)[0]
    entered = [e for e in state["accessHistory"] if e["event"] == "drift_recheck"]
    assert [(e["actor"], e["at"], e["photos"], e["unsent"], e["interrupted"], e["holdId"]) for e in entered] == [
        ("kim", "2026-12-01T00:00:00+00:00", 3, 1, True, "h")]
    assert [e["photos"] for e in watch.history(state) if e["event"] == "rechecked"] == [3]


def test_opening_the_ledger_of_an_earlier_version_leaves_no_transaction_open(tmp_path):
    """The ledger gets its identity with the first opening; whoever opened it begins a transaction of its own next."""
    from contextlib import closing

    with ledger.connection(tmp_path) as db:
        db.execute("drop table mes.ledger_identity")
    with closing(sqlite3.connect(tmp_path / "other.sqlite")) as db:
        ledger.attach(db, tmp_path)
        assert not db.in_transaction
        db.execute("begin immediate")
        identity, = db.execute("select id from mes.ledger_identity").fetchone()
        db.rollback()
    with closing(sqlite3.connect(tmp_path / "other.sqlite")) as db:   # and the identity was kept
        ledger.attach(db, tmp_path)
        assert db.execute("select id from mes.ledger_identity").fetchone() == (identity,)
