"""A release that opens no automatic pass makes every pass of the model work for a person. The pages that count them (R690) and the
work list that names them (R689) take what they show, not every record.

Counted are the steps SQLite takes, never the seconds."""
import json
import random
import sqlite3

import pytest

from backend import release_gate
from backend.api.v2 import carried, decision_records as ledger, held_now, inspection, operation_trends as trends, store, waiting_records
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_drift_hold_paths import hold
from backend.tests.test_one_verdict_at_every_exit import Case, rejected_elsewhere, unlinked_reject
from backend.tests.test_queue_scale_2026_12_29 import NOW, RUN, files, photo, plant, said, steps, write  # noqa: F401  (fixtures)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)


def photos(root, first, last):
    """More photos in the file of an inspection, each like its first one."""
    with inspection.connection(root) as db:
        names = ",".join(row[1] for row in db.execute("pragma table_info(photos)") if row[1] != "id")
        db.executemany(f"insert into photos(id,{names}) select ?,{names} from photos where id=1", ((pid,) for pid in range(first, last)))
        db.executemany("insert into evidence(pid,details) select ?,details from evidence where pid=1", ((pid,) for pid in range(first, last)))
        db.commit()
    for pid in range(first, last):
        (root / str(pid)).touch()


def grow(case, first, last):
    """The same in the ledger: a picture of its own for each."""
    photos(case.root, first, last)
    with ledger.connection(store.v2_dir(case.project)) as db:
        body = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
        for pid in range(first, last):
            item = dict(body, decisionId=f"{run_id(case.run)}-{pid}", rowId=pid, pixels=f"{pid:064x}"[::-1])
            db.execute("insert into mes.decisions(id,at,body) values(?,?,?)", (item["decisionId"], item.get("time"), json.dumps(item)))
            trends.record(db, item)


@pytest.fixture
def case(reviewers, monkeypatch, opened_release):  # noqa: F811
    found = Case(reviewers, monkeypatch).automatic()
    with ledger.connection(store.v2_dir(found.project)) as db:
        while trends.prepare(db, directory=store.v2_dir(found.project)) is not None or not trends._fill_lookup(db):
            pass
    assert carried.idle(30)
    # Both files are changed here at once: no comparison may find that.
    monkeypatch.setattr(carried, "follows", lambda *_, **__: None)
    monkeypatch.setattr(carried, "ready", lambda *_, **__: True)
    return found


def closed(case):
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)


STATES = {"this release": closed, "a hold of the change watch": lambda case: hold(case.project), "a reject nobody can link": unlinked_reject}


@pytest.mark.parametrize("path", ["{base}/inspections", "/api/v2/home"])
@pytest.mark.parametrize("state", STATES)
def test_a_page_that_sums_reads_no_pass_of_an_inspection(case, steps, state, path):  # noqa: F811
    STATES[state](case)
    ask = lambda: case.api.get(path.format(base=case.base)).raise_for_status().json()  # noqa: E731
    number = lambda: case.api.get(case.run).raise_for_status().json()["reviewCount"]  # noqa: E731
    grow(case, 2, 101)
    assert number() == 100
    ask()
    few, _ = steps(ask)
    grow(case, 101, 3001)
    assert number() == 3000
    many, _ = steps(ask)
    assert many < few * 1.5 + 20, (few, many)


def both(case, monkeypatch):
    """The counts of the inspection by the kept numbers and photo by photo. Also: was the second way needed at once?"""
    asked, inside = [], held_now.Held.inside   # the one other way: it asks the photos of the inspection
    fields = lambda: {key: value for key, value in case.api.get(case.run).raise_for_status().json().items()  # noqa: E731
                      if key in ("counts", "reviewCount", "othersRejectCount", "unconfirmedPassCount")}
    with monkeypatch.context() as watched:
        watched.setattr(held_now.Held, "inside", lambda self, *a, **k: asked.append(1) or inside(self, *a, **k))
        kept = fields()
    with monkeypatch.context() as slow:
        slow.setattr(held_now.Held, "counted", lambda *_: None)
        return kept, fields(), bool(asked)


@pytest.mark.parametrize("state", STATES)
def test_the_kept_number_is_the_number_of_the_photos(case, monkeypatch, state):
    grow(case, 2, 41)
    STATES[state](case)
    kept, each, slow = both(case, monkeypatch)
    assert kept == each and kept["reviewCount"] == 40 and not slow


@pytest.mark.parametrize("state", STATES)
def test_a_picture_rejected_elsewhere_counts_once(case, monkeypatch, state):
    rejected_elsewhere(case)
    grow(case, 2, 41)
    STATES[state](case)
    kept, each, _ = both(case, monkeypatch)
    assert kept == each and kept["reviewCount"] == 40


def test_where_the_two_files_differ_each_photo_is_asked(case, monkeypatch):
    grow(case, 2, 41)
    closed(case)
    photos(case.root, 41, 51)   # ten passes that the ledger does not know
    kept, each, slow = both(case, monkeypatch)
    assert kept == each and slow


def test_a_record_written_past_the_index_is_asked(case, monkeypatch):
    grow(case, 2, 41)
    hold(case.project)
    with ledger.connection(store.v2_dir(case.project)) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.verdict','재검') where id=?", (f"{run_id(case.run)}-7",))
    kept, each, slow = both(case, monkeypatch)
    assert kept == each and slow


def test_settings_read_again_still_know_their_project(case):
    """H8. Settings that were saved while an inspection was read are read again. Without the folder of their project the change watch
    had confirmed no input for them, and every pass of the model was counted as a re-check in that answer."""
    counted = lambda state: inspection.status(case.root, project=case.project, check_state=state)["reviewCount"]  # noqa: E731
    earlier = store.metadata(case.project)[0]
    assert counted(earlier) == 0
    with store.transaction(case.project) as state:
        state["secondCheckBlind"] = False
    again = held_now.review_claims.read_after(case.project, earlier)
    assert again is not earlier and again["secondCheckBlind"] is False
    assert counted(earlier) == counted(store.metadata(case.project)[0]) == 0


# ------------------------------------------------------------------ the numbers that are kept

COUNTED = f"""select substr(rtrim(id,'0123456789'),1,length(rtrim(id,'0123456789'))-1),coalesce(basis,''),count(*)
              from mes.trend_waiting where kind={waiting_records.PASSED} group by 1,2 order by 1,2"""


def kept(db):
    return [tuple(row) for row in db.execute("select run,basis,n from mes.trend_run_passes order by 1,2")]


def test_the_numbers_follow_every_change_of_a_record(plant):  # noqa: F811
    pick, runs = random.Random(690), [RUN, "b" * 32, "c" * 32]
    with ledger.connection(plant.directory) as db:
        for step in range(400):
            run, n = pick.choice(runs), pick.randrange(1, 30)
            identifier, way = f"{run}-{n}", pick.randrange(4)
            if way == 0:
                db.execute("delete from mes.decisions where id=?", (identifier,))
            elif way == 1:
                db.execute("update or ignore mes.decisions set id=? where id=?", (f"{run}-{n + 100}", identifier))
            else:
                item = photo(n, pick.choice(["합격", "합격", "재검", "불합격"]), [said(n, "OK")] if pick.random() < .2 else [],
                             decisionId=identifier, runId=run,
                             intake=dict(modelId="active", input=pick.choice("xyz"), driftSeen=dict(held=None, holds=0)))
                db.execute("insert or replace into mes.decisions values(?,?,?)", (identifier, NOW, json.dumps(item)))
                trends.record(db, item)
            if step % 20 == 0:
                assert kept(db) == [tuple(row) for row in db.execute(COUNTED)]
        assert len(kept(db)) > 3 and kept(db) == [tuple(row) for row in db.execute(COUNTED)]


def test_a_ledger_of_an_earlier_release_gets_the_numbers(plant):  # noqa: F811
    write(plant, (photo(n, "합격") for n in range(1, 30)))
    with ledger.connection(plant.directory) as db:
        for name in ("more", "less"):
            db.execute(f"drop trigger mes.trend_run_passes_{name}")
        db.execute("drop table mes.trend_run_passes")
        db.commit()
    state = store.metadata(plant.project)[0]
    with sqlite3.connect(":memory:") as db:
        db.execute("attach ? as mes", (str(plant.directory / ledger.FILE),))
        assert held_now.Held(plant.project, state, db).counted(RUN) is None   # until then every photo is asked
        waiting_records.schema(db)
        assert [n for *_, n in kept(db)] == [29]


# ------------------------------------------------------------------ the work list

def page(plant, offset, limit=20):  # noqa: F811
    return plant.api.get(plant.base + "/review", params=dict(offset=offset, limit=limit)).raise_for_status().json()["items"]


@pytest.mark.parametrize("offset", [0, 150])
def test_a_page_of_the_work_list_does_not_sort_every_pass(plant, steps, offset):  # noqa: F811
    files(plant, *range(1, 6001))
    write(plant, (photo(n, "합격") for n in range(1, 301)))
    page(plant, offset)
    few, first = steps(lambda: page(plant, offset))
    write(plant, (photo(n, "합격", time="2026-12-02T00:00:00+00:00") for n in range(301, 6001)))
    many, after = steps(lambda: page(plant, offset))
    assert [item["id"] for item in first] == [item["id"] for item in after] and len(first) == 20
    assert many < few * 1.5 + 20, (few, many)


def test_a_page_far_down_costs_its_way_there_once(plant, steps):  # noqa: F811
    files(plant, *range(1, 6001))
    write(plant, (photo(n, "합격") for n in range(1, 6001)))
    page(plant, 0)
    made, real = [], held_now.opened
    with pytest.MonkeyPatch.context() as counted:
        counted.setattr(held_now, "opened", lambda *a, **k: made.append(1) or real(*a, **k))
        taken, rows = steps(lambda: page(plant, 5900))
    assert len(rows) == 20 and len(made) < 3   # they are read at one moment
    assert taken * 100 / 5900 < 60, taken


def test_the_pages_of_the_work_list_are_its_parts(plant):  # noqa: F811
    """Whatever is claimed, has no file or was sent back by a person: a page begins where the one before it ended."""
    files(plant, *(n for n in range(1, 501) if n % 7))
    write(plant, [*(photo(n, "합격", time=f"2026-12-{n % 5 + 1:02d}T00:00:00+00:00") for n in range(1, 480)),
                  *(photo(n, "재검") for n in range(480, 501))])
    with store.transaction(plant.project) as state:
        now = held_now.review_claims.utc_now().isoformat()
        state["reviewClaims"] = {f"inspection/{RUN}-{n}": dict(owner=owner, at=now) for n, owner in ((9, "somebody"), (30, "somebody"))}
    whole = [item["id"] for item in page(plant, 0, 500)]
    assert len(whole) > 400 and len(set(whole)) == len(whole)
    for size in (17, 200):
        parts = [item for offset in range(0, len(whole) + size, size) for item in page(plant, offset, size)]
        assert [item["id"] for item in parts] == whole
        assert all(item["photoName"] == item["photoId"] + ".png" for item in parts)


@pytest.mark.parametrize("lost", [True, False])
def test_refill_reconciles_the_counts(plant, lost, caplog):  # noqa: F811
    write(plant, [photo(1, "OK"), photo(2, "합격")])
    with ledger.connection(plant.directory) as db:
        if lost:
            db.execute("drop table mes.trend_waiting")
            trends.schema(db)
            assert not kept(db)
        else:
            db.execute("update mes.trend_run_passes set n=n+1")
            db.execute("update mes.trend_lookup_fill set last=0,done=0")
        db.commit()
        assert trends._fill_lookup(db)
        assert kept(db) == [tuple(row) for row in db.execute(COUNTED)]
        assert sum(n for *_, n in kept(db)) == 2
    if not lost:
        assert "Rebuilt trend_run_passes" in caplog.text
