"""What the product must do once ``drift_terms`` is connected (steps 2 to 5 of the smallest drift watch,
docs/rebuild/design-drift-smallest-2026-12-22.md). Each strict xfail names the step that has to make it pass, runs
the product's own paths and catches only the unsafe observation, never a setup error. Where another change could hide the
observation (nothing passes any more), the test also asks for the trace of the drift terms themselves.

``stored_allowance`` stands for everything else that has to allow a pass. From step 3 on, the tests of step 5 also need a
window of 200 confirmed photos before their first pass."""
import json
import os
import signal
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.api.v2 import decision_records as ledger, drift_terms as gate, inspection, line_inference, store
from backend.tests.test_crosscheck_drift_2026_12_20 import Unsafe, require
from backend.tests.test_crosscheck_drift_round2_2026_12_22 import place, release
from backend.tests.test_crosscheck_drift_round3_2026_12_22 import line
from backend.tests.test_crosscheck_paths import until, watching  # noqa: F401
from backend.tests.test_drift_terms import Project, dark, normal
from backend.tests.test_drift_hold_paths import stored_allowance
from backend.tests.test_review_claude_drift_2026_12_22 import in_pass_folder
from backend.tests.test_team_server import team  # noqa: F401


def later(step, reason):
    return pytest.mark.xfail(raises=Unsafe, strict=True, reason=f"step {step}: {reason}")


@pytest.fixture
def ended():
    """Ends the last term of a project in its ledger, the way a disturbed input does, whatever its model and reference."""
    def end(project):
        terms = Project(store.v2_dir(project))
        terms.now = datetime.now(timezone.utc).timestamp() - 1000
        term = terms.term()
        if term is None:
            terms.begin()       # what matters here is that the last term has ended
        else:
            terms.model, terms.basis = term.model, term.basis
            with terms.open() as db:
                terms.known = gate.anchor(db)
        terms.feed([None] * 100, camera="folder:other")
        assert terms.term().endedCause == gate.DRIFT
    return end


def judged(project, name):
    """What the drift terms hold of the photo of that name: (its decision number, allowed), or None."""
    with ledger.connection(store.v2_dir(project)) as db:
        if not gate._stored(db):
            return None
        return db.execute("""select p.id,p.allowed from mes.watch_photo p join mes.decisions d on d.id=p.id
                             where json_extract(d.body,'$.name')=?""", (name,)).fetchone()


@later(2, "the release of a hold begins a term")
def test_6_a_release_begins_a_term(watching):  # noqa: F811
    api, base, project, *_ = watching
    place(project)
    release(api, base)
    with ledger.connection(store.v2_dir(project)) as db:
        term = gate.current(db)
    require(term is not None and term.cause == gate.RELEASED, term)


@later(3, "the inspection asks the gate where it stores the verdict")
def test_1_a_live_photo_does_not_pass_after_the_term_ended(watching, monkeypatch, ended):  # noqa: F811
    api, _, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    start()
    ended(project)
    drop("candidate.png", 147)
    until(copies)
    require("합격" not in copies(), copies())
    row = judged(project, "candidate.png")
    require(row is not None and row[1] == 0, row)       # it was asked, and it is no other rule that kept the photo back


@later(3, "the line asks the gate where it stores the answer")
def test_1_a_line_photo_does_not_pass_after_the_term_ended(team, monkeypatch, ended):  # noqa: F811
    _, _, project, _, send = line(team, monkeypatch)
    ended(project)
    reply = send()
    reply.raise_for_status()
    require(reply.json()["verdict"] != "합격", reply.json()["verdict"])
    with ledger.connection(store.v2_dir(project)) as db:
        row = db.execute("select allowed from mes.watch_photo where id=?", (reply.json()["decisionId"],)).fetchone()
    require(row == (0,), row)


class Stopped(BaseException):
    """What a process that ends does to a request: no handler of the product runs its course."""


@later(3, "a line request is on record with its term from its receipt on, also when it is never finished")
def test_4_an_interrupted_line_request_is_on_record_with_its_term(team, monkeypatch):  # noqa: F811
    _, _, project, _, send = line(team, monkeypatch)

    def stop(*_, **__):
        raise Stopped
    monkeypatch.setattr(line_inference, "record_line", stop)      # scored, and not stored
    with pytest.raises(BaseException) as raised:
        send(name="interrupted")
    assert raised.group_contains(Stopped) if isinstance(raised.value, BaseExceptionGroup) else raised.type is Stopped
    with ledger.connection(store.v2_dir(project)) as db:
        assert db.execute("select decision from mes.line_requests where key='interrupted'").fetchall() == [(None,)]
        rows = db.execute("""select i.term=(select max(id) from mes.watch_term),p.seq from mes.watch_intake i
                             left join mes.watch_photo p on p.intake=i.id where i.request='interrupted'
                             """).fetchall() if gate._stored(db) else []
    require(rows == [(1, None)], rows)


@later(4, "the passes of the window that ended a term read as re-check in the same transaction")
def test_12_the_passes_of_the_closing_window_become_rechecks(tmp_path):
    project = Project(tmp_path / "v2")
    project.begin()
    photo = project.feed(normal(200))[0][-1]
    with project.open() as db:
        db.execute("insert into mes.decisions values(?,?,?)", (photo.id, "2026-12-22", json.dumps(dict(
            decisionId=photo.id, verdict="합격", initialVerdict="합격", reasons=["OK"], humanVerdict=None))))
    for found in normal(80, seed=95):
        last = project.photo(dark(found))
        with project.write() as write:
            ended = gate.gate(write, last, basis=project.basis, known=project.known, now=project.now + 1).ended
            # Before the commit: a correction that follows it would leave a pass behind a stop.
            verdict = json.loads(write.execute("select body from mes.decisions").fetchone()[0])["verdict"]
        if ended:
            break
    assert project.term().endedCause == gate.DRIFT
    require(verdict == "재검", verdict)


@later(5, "the finished copy asks before it gets its final name")
def test_5_a_finished_copy_after_the_term_ended_holds_no_pass(watching, monkeypatch, ended):  # noqa: F811
    api, base, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    run = start()
    drop("candidate.png", 147)
    until(lambda: copies().get("합격"))
    api.post(run + "/cancel").raise_for_status()
    until(lambda: not inspection._workers, 30)
    copy = inspection.copy_file

    def during(*args):
        copy(*args)
        ended(project)

    monkeypatch.setattr(inspection, "copy_file", during)
    reply = api.post(run + "/copy", json={"folder": "sorted"})
    assert reply.status_code in (200, 409), reply.text
    require(not in_pass_folder(copies.folder), in_pass_folder(copies.folder))


@later(5, "the live copy asks before the photo reaches the pass folder")
def test_5_a_live_copy_after_the_term_ended_is_no_pass(watching, monkeypatch, ended):  # noqa: F811
    api, _, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    start()
    copy, seen = inspection.copy_file, []

    def during(*args):
        copy(*args)
        if not seen:
            seen.append(ended(project))

    monkeypatch.setattr(inspection, "copy_file", during)
    drop("candidate.png", 147)
    until(lambda: copies())
    require("합격" not in copies(), copies())


@later(5, "the line asks again when it answers a resend")
def test_5_a_line_resend_after_the_term_ended_is_refused(team, monkeypatch, ended):  # noqa: F811
    _, _, project, _, send = line(team, monkeypatch)
    assert send().json()["verdict"] == "합격"
    ended(project)
    reply = send()
    require(reply.status_code == 409 or reply.json()["verdict"] != "합격", reply.status_code)


CHILD = """
import os, signal
import pytest
from backend.api.v2 import live_copies
from backend.tests.test_crosscheck_paths import until, watching  # noqa: F401
from backend.tests.test_drift_hold_paths import stored_allowance


def test_stop(watching, monkeypatch):  # noqa: F811
    _, _, _, start, drop, copies = watching
    stored_allowance(monkeypatch)
    start()

    def stop(*_):
        os.kill(os.getpid(), signal.SIGKILL)       # the file has its name; nothing after it is done
    monkeypatch.setattr(live_copies, "copied", stop)
    drop("candidate.png", 147)
    until(lambda: False, 60)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="SIGKILL")
@later(5, "where a live copy goes is on record before the file gets its name")
def test_4_a_stop_right_after_a_copy_got_its_name_leaves_a_record_of_it(tmp_path):
    """A process of its own is ended there; what is on record is read from its files, wherever it is kept."""
    child, base = tmp_path / "test_child.py", tmp_path / "child"
    child.write_text(CHILD, encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "MODU_TEST_DATA_DIR"}
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "backend.conftest", "-c", os.devnull, "--rootdir",
                           str(tmp_path), "--basetemp", str(base), str(child)], capture_output=True, text=True, timeout=180,
                          cwd=Path(__file__).resolve().parents[2], env=env)
    assert done.returncode == -signal.SIGKILL, done.stdout + done.stderr
    copied, = [path.name for path in base.glob("**/out/합격/*") if not path.name.startswith(".")]
    files = [path for path in base.glob("**/v2/**/*.sqlite")]
    assert any(path.name == ledger.FILE for path in files) and len(files) > 1
    recorded = []
    for path in files:
        with closing(sqlite3.connect(path)) as db:
            tables = [name for name, in db.execute("select name from sqlite_master where type='table'")]
            recorded += [(path.name, table) for table in tables
                         if any(copied in str(value) for row in db.execute(f'select * from "{table}"') for value in row)]
    require(recorded, "no record")
