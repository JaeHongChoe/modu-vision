"""One row of the ledger that is no record, written while the server runs, stops no page for the others (R28).

Whoever reads it names it once in the log, it is no pass and no reject, and the page of the day says how many could not be read. A start sets
such a row aside (``record_recovery.set_aside``); here it comes after the start."""
import logging
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from backend.api.v2 import carried, decision_records as ledger, drift_watch, operation_trends as trends
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_queue_scale_2026_12_29 import NOW, RUN, files, photo, plant, put, waits, write  # noqa: F401
from backend.tests.test_v2_operation_trends import line

DAMAGED = {"no JSON": "{", "cut off": '{"decisionId":"broken","verdict":"합격"', "empty": "", "a list": "[1]", "null": "null"}


def damage(directory, body, *, name="broken", at=NOW, indexed=True):
    """A fault of the disk: the bytes of a sound record are others in the file. The schema, the indexes and everything that was
    kept of the record stay as they were, and nobody was told. (The one that is not there yet is a pass of a line.)"""
    with ledger.connection(directory) as db:
        if not db.execute("select 1 from mes.decisions where id=?", (name,)).fetchone():
            put(db, dict(line(name, "합격", when=at), modelId="active"))
    with ledger.connection(directory) as db:
        sound = db.execute("select body from mes.decisions where id=?", (name,)).fetchone()[0].encode()
        while indexed and not trends._fill_lookup(db):
            pass
    file = directory / ledger.FILE
    content = file.read_bytes()
    assert sound in content and len(body.encode()) <= len(sound)
    file.write_bytes(content.replace(sound, body.encode().ljust(len(sound))))


@pytest.fixture
def named(caplog, monkeypatch):
    monkeypatch.setattr(ledger, "_uninterpreted", set())
    monkeypatch.setattr(drift_watch, "_named", set())
    caplog.set_level(logging.WARNING)
    return lambda: [entry.getMessage() for entry in caplog.records if "broken" in entry.getMessage()]


@pytest.mark.parametrize("indexed", [True, False], ids=["indexed", "not indexed yet"])
@pytest.mark.parametrize("body", DAMAGED.values(), ids=DAMAGED)
def test_the_review_list_goes_on(plant, named, body, indexed):  # noqa: F811
    files(plant, 1)
    write(plant, [waits(1), photo(1, "재검")])
    assert plant.api.get(plant.base + "/decisions").status_code == 200   # the comparison of the start is done
    asked = ["/review", "/review?kind=line", "/review?summary=true", "/review?limit=1", "/review/disagreements"]
    before = [plant.api.get(plant.base + path).raise_for_status().json() for path in asked]
    assert {item["id"] for item in before[0]["items"]} >= {"line/w00001", f"inspection/{RUN}-1"}
    damage(plant.directory, body, indexed=indexed)
    assert [plant.api.get(plant.base + path).raise_for_status().json() for path in asked] == before
    today = plant.api.get(plant.base + "/review", params=dict(summary="true", includeOtherProjects="true")).json()
    assert plant.project["id"] not in (today.get("unavailable") or {})
    # The list does not read a pass of the line, so it may not have met this one. The page of the day names it (below).
    assert len(named()) <= 1
    assert all("no pass and no reject" in line for line in named())


def test_a_damaged_photo_that_waited_keeps_the_others_in_the_list(plant, named):  # noqa: F811
    files(plant, 1, 2)
    write(plant, [waits(1), photo(1, "재검"), photo(2, "재검")])
    plant.api.get(plant.base + "/decisions").raise_for_status()
    damage(plant.directory, "{", name=f"{RUN}-1", indexed=False)
    found = plant.api.get(plant.base + "/review").raise_for_status().json()["items"]
    # Its row of the index says that it waits, and it does until the comparison has put the record aside and repaired it.
    assert {item["id"] for item in found} == {"line/w00001", f"inspection/{RUN}-1", f"inspection/{RUN}-2"}


@pytest.mark.parametrize("door", ["/decisions", "/review", "/operations-status", "/drift?days=1"])
def test_a_ledger_without_the_indexes_of_this_version_opens_with_a_damaged_record(plant, door):  # noqa: F811
    """After an update. Many of these indexes read each record and refuse one that is no JSON, so the start of the project
    puts it aside before they are made, whichever page is asked for first."""
    files(plant, 1, 2)
    write(plant, [photo(1, "재검"), photo(2, "재검")])
    plant.api.get(plant.base + "/decisions").raise_for_status()
    damage(plant.directory, "{", name=f"{RUN}-1")
    with closing(sqlite3.connect(plant.directory / ledger.FILE)) as db:
        gone = [name for name, in db.execute("""select name from sqlite_master where type='index' and tbl_name='decisions'
                                                and sql is not null""")]
        for name in gone:
            db.execute(f'drop index "{name}"')
        db.execute("update carry_index set version=4")   # the last comparison was that of an earlier version
        db.commit()
        with pytest.raises(sqlite3.OperationalError, match="malformed JSON"):
            db.execute("create index refused on decisions(json_extract(body,'$.modelId'))")
    carried._built.clear()   # a process that starts
    ledger.forget(plant.directory)
    first = plant.api.get(plant.base + door).status_code
    assert first in (200, 503) and carried.idle(30), first   # 503: the records are being compared
    assert plant.api.get(plant.base + door).status_code == 200
    with ledger.connection(plant.directory) as db:
        assert {name for name, in db.execute("select name from mes.sqlite_master where type='index'")} >= set(gone)
        assert db.execute("select id,json_extract(body,'$.verdict') from mes.decisions order by id").fetchall() == [
            (f"{RUN}-1", "재검"), (f"{RUN}-2", "재검")]


@pytest.mark.parametrize("body", DAMAGED.values(), ids=DAMAGED)
def test_the_day_goes_on_and_says_how_many(plant, named, body):  # noqa: F811
    at = datetime.now(timezone.utc).isoformat()
    write(plant, [photo(n, verdict, time=at) for n, verdict in ((1, "합격"), (2, "불합격"), (3, "재검"))])

    def day():
        return plant.api.get(plant.base + "/drift?days=1").raise_for_status().json()["days"][0]

    before = day()
    assert before["unreadableRecords"] == 0
    damage(plant.directory, body, at=at)
    after = day()
    assert after == dict(before, unreadableRecords=1), (after, before)
    assert day() == after
    said, = named()
    assert "no pass and no reject" in said


def test_an_unreadable_record_is_a_photo_without_a_judgement_to_the_watch(plant, named):  # noqa: F811
    """A few change nothing, and as many as could change the answer close the input, like photos the model did not judge."""
    items = [photo(n, "합격", defectScore=.1, score=.9) for n in range(1, 41)]
    write(plant, items)
    rows, skipped, _ = drift_watch._window(plant.directory, "active", None)
    damage(plant.directory, "{", name=f"{RUN}-7")
    with ledger.connection(plant.directory) as db:
        assert db.execute("select 1 from mes.drift_order where id=?", (f"{RUN}-7",)).fetchone()
    after, more, _ = drift_watch._window(plant.directory, "active", None)
    assert len(rows) == 40 and len(after) == 39 and more == skipped + 1


def test_the_recall_sends_the_others_back(plant, named, monkeypatch):  # noqa: F811
    """A line record that is damaged between the list of the earlier passes and its own turn."""
    from backend.api.v2 import carried, live_copies, store
    ids = ["line-1", "broken", "line-3"]
    write(plant, [dict(waits(0), decisionId=name, verdict="합격", modelVerdict="OK") for name in ids])
    withdrawn = []
    monkeypatch.setattr(drift_watch, "earlier_passes", lambda *_: [(dict(decisionId=name, source="api"), True) for name in ids])
    monkeypatch.setattr(drift_watch, "held", lambda *_: True)
    monkeypatch.setattr(drift_watch, "hold_id", lambda _: "hold")
    monkeypatch.setattr(carried, "withdraw", lambda db, project, item, *_, **__: withdrawn.append(item["decisionId"]))
    monkeypatch.setattr(live_copies, "settle", lambda *_: None)
    monkeypatch.setattr(drift_watch, "note_recalls", lambda _: None)
    with store.transaction(plant.project) as state:
        state[drift_watch.HOLD] = {}
    damage(plant.directory, "{")
    assert drift_watch.recheck(plant.project, SimpleNamespace(state=SimpleNamespace()), "hold") == 2
    assert withdrawn == ["line-1", "line-3"] and len(named()) == 1
    with ledger.connection(plant.directory) as db:
        assert db.execute("select sent,unsent,state from mes.drift_recalls").fetchall() == [(2, 1, "done")]
