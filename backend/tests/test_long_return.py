"""A long results download must not reserve the project for a repeat's whole retry interval."""
from contextlib import closing
import sqlite3

from backend.api.v2 import carried, inspection
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_carried_decisions import earlier_runs, run_id
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, stand_in, stored_evaluation_pass  # noqa: F401


def test_repeat_waits_in_the_queue_while_a_reader_holds_the_inspection(
        server, monkeypatch, opened_release, line_passes):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "반복 판정 반영")
    stand_in(monkeypatch, held_pass)
    first, summary, copies = earlier_runs(api, base, monkeypatch)
    root = inspection.home(project) / run_id(copies[0])
    sync = carried.sync
    waits = []

    def before_commit(db, folder, **options):
        sync(db, folder, **options)
        if folder == root:
            waits.append(db.execute("pragma busy_timeout").fetchone()[0])

    monkeypatch.setattr(carried, "sync", before_commit)
    with closing(sqlite3.connect(root / "run.sqlite")) as reader:
        reader.execute("begin")
        reader.execute("select count(*) from photos").fetchone()
        assert decide(api, first, summary, 1, "NG", 1, override=True).status_code == 200
        assert carried.idle(30)
        assert waits and max(waits) <= 100
        assert carried.pending_in(root) == [1]
        response = api.get(base + "/inspections").raise_for_status()
        listed = {item["id"]: item for item in response.json()["items"]}
        assert listed[root.name]["counts"].get("OK", 0) == 0
    carried.flush(project, force=True)
    assert not carried.pending_in(root)
    assert api.get(copies[0]).raise_for_status().json()["counts"].get("OK", 0) == 0
