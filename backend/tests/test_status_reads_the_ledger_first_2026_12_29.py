"""The page of an inspection and the worker that saves to it never wait for each other.

A worker saves to the file of the inspection and to the ledger in one commit: it keeps the ledger while it waits for the
readers of the first file. A page that opens the ledger while it reads that file, and has something to write into the
ledger, waits for the worker, and both stand still until the page gives up (503 after five seconds)."""
import sqlite3
from contextlib import closing, contextmanager

from backend.api.v2 import decision_records, store
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, project_of, stand_in, terminal, upload


def inspected(server, monkeypatch, name):  # noqa: F811
    app, api = server
    stand_in(monkeypatch, held_pass)
    pid, base, _ = goodbad(app, api, name)
    run = upload(api, base, ["a.png"])
    terminal(api, run)
    return api, run, store.v2_dir(project_of(app, pid))


def test_the_ledger_is_read_before_the_file_of_the_inspection_is_held(server, monkeypatch):  # noqa: F811
    api, run, directory = inspected(server, monkeypatch, "원장 먼저 읽기")
    file = directory / "inspections" / run.rsplit("/", 1)[1] / "run.sqlite"
    reading, opened = decision_records.reading, []

    @contextmanager
    def looked(where):
        with closing(sqlite3.connect(file, timeout=2)) as other:
            other.execute("begin exclusive")   # refused while the page itself reads the file
            other.rollback()
        opened.append(where)
        with reading(where) as db:
            yield db

    monkeypatch.setattr(decision_records, "reading", looked)
    answer = api.get(run)
    assert answer.status_code == 200, answer.text
    assert answer.json()["quickDecisionCount"] == 0 and opened == [directory]


def test_the_first_opening_of_a_complete_ledger_writes_nothing(server, monkeypatch):  # noqa: F811
    api, run, directory = inspected(server, monkeypatch, "다시 시작한 뒤 첫 화면")
    with closing(sqlite3.connect(directory / decision_records.FILE, timeout=15)) as worker:
        worker.execute("begin immediate")   # it is about to save
        decision_records.forget(directory)   # what a start of the server does
        answer = api.get(run)
        worker.rollback()
    assert answer.status_code == 200, answer.text
