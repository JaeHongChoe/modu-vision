"""Small independent review-list oracles. Only synthetic files in this test's own project."""
import json
import sqlite3
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records as ledger, held_now, inspection, operation_trends as trends
from backend.api.v2 import review_queue as queue, store, waiting_records as index

RUN = "a" * 32
OTHER = "b" * 32
NOW = "2026-12-01T00:00:00+00:00"


@pytest.fixture
def project(tmp_path):
    p = dict(id="p", project_dir=str(tmp_path), task="classification", name="검사")
    store.init_project(p)
    with store.transaction(p) as state:
        store.add_job(state, "active", "training", last_state="done")
        state["activeModelId"] = "active"
    return p


def read(p, **options):
    return queue._read_queue(p, SimpleNamespace(state=SimpleNamespace()), **options)


def photo(n, verdict="재검", run=RUN, **fields):
    item = dict(source="run", decisionId=f"{run}-{n}", runId=run, rowId=n, time=NOW, name=f"{n}.png",
                project="p", modelId="active", verdict=verdict, modelVerdict="OK", humanVerdict=None,
                defectScore=.5, reasons=[], regions=[], overrideHistory=[], passBasis=dict(receivedAt=1.),
                intake=dict(modelId="active", input="run", driftSeen=dict(held=None, holds=0)))
    return dict(item, **fields)


def put(p, *items):
    with ledger.connection(store.v2_dir(p)) as db:
        if trends.prepare(db, budget=60) is not None or not trends._fill_lookup(db):
            raise RuntimeError("Test ledger not ready")
        for item in items:
            folder = inspection.home(p) / item["runId"]
            folder.mkdir(exist_ok=True, parents=True)
            (folder / str(item["rowId"])).touch()
            db.execute("insert or replace into mes.decisions values(?,?,?)",
                       (item["decisionId"], item["time"], json.dumps(item)))
            trends.record(db, item)


def test_cut_claims_ties_and_dirty_records(project, monkeypatch):
    p = project
    monkeypatch.setattr(queue, "SPARE", 0)
    put(p, photo(1, defectScore=None), photo(2, fieldAssignment=dict(stream="audit", percent=5)),
        photo(3, defectScore=.99), photo(4, reasons=["changed_evidence", "low_confidence"]),
        photo(5, trial=True), photo(6, run=OTHER), photo(7), photo(8), photo(9), photo(10, "합격"),
        photo(11), photo(12), photo(13))
    (inspection.home(p) / RUN / "3").unlink()
    with store.transaction(p) as state:
        state["reviewClaims"] = {f"inspection/{RUN}-2": dict(owner="other", at=queue.review_claims.utc_now().isoformat())}
    with ledger.connection(store.v2_dir(p)) as db:
        db.execute("delete from mes.decisions where id=?", (f"{RUN}-7",))
        db.execute("update mes.decisions set body=json_set(body,'$.verdict','불합격') where id=?", (f"{RUN}-8",))
        db.execute("update mes.decisions set body=json_set(body,'$.defectScore',.95) where id=?", (f"{RUN}-9",))
        db.execute("update mes.decisions set id=? where id=?", (f"{RUN}-14", f"{RUN}-11"))
        db.execute("update mes.decisions set body=json_set(body,'$.verdict','분류 · A','$.sorting',1) where id=?", (f"{RUN}-12",))
        db.execute("update mes.decisions set body=json_set(body,'$.overrideHistory',json('[{\"event\":\"undo\"}]')) where id=?",
                   (f"{RUN}-13",))
    def pages():
        return [i for offset in range(9) for i in read(p, offset=offset, limit=1)["items"]]

    # A numeric 1 is a damaged flag. The same row with a JSON boolean is valid sorting.
    broken = pages()
    assert [i["photoId"] for i in broken] == ["1", "9", "4", "5", "12", "13", "6", "10"]
    assert broken[4]["reason"] == "stored_unreadable"
    with ledger.connection(store.v2_dir(p)) as db:
        db.execute("update mes.decisions set body=json_set(body,'$.sorting',json('true')) where id=?", (f"{RUN}-12",))
    rows = pages()
    assert [i["photoId"] for i in rows] == ["1", "9", "4", "5", "13", "6", "10"]
    assert rows[2]["reason"] == "low_confidence" and rows[3]["trial"] and rows[-1]["earlierPass"]
    assert read(p, summary=True)["counts"] == {"inspection": 6, "blocked": 1}
    assert read(p, claimedOnly=True)["items"][0]["defectScore"] is None
    omitted = frozenset({f"inspection/{RUN}-1", f"inspection/{RUN}-10", f"blocked/{RUN}-4"})
    assert read(p, summary=True, without=omitted)["counts"] == {"inspection": 4}
    assert [r["photoId"] for r in read(p, without=omitted)["items"]] == ["9", "5", "13", "6"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Y1 model pass vanishes during lookup refill")
def test_refill_keeps_model_pass(project):
    put(project, photo(1, "합격"), photo(2))
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("update mes.trend_lookup_fill set id=?", (trends.LOOKUP_REVISION - 1,))
        trends.schema(db)
    during = read(project, summary=True)["counts"]
    with ledger.connection(store.v2_dir(project)) as db:
        trends._fill_lookup(db)
    assert (during, read(project, summary=True)["counts"]) == ({"inspection": 2},) * 2


@pytest.mark.parametrize("before", [True, False])
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Y2 grouped count straddles reclassification")
def test_one_waiting_photo_at_both_instants(project, monkeypatch, before):
    a, b = photo(1), photo(1, reasons=["changed_evidence", "low_confidence"])
    put(project, a if before else b)
    original = index.open_runs

    def between(*args):
        put(project, b if before else a)
        return original(*args)

    monkeypatch.setattr(index, "open_runs", between)
    counts = read(project, summary=True)["counts"]
    assert sum(counts.values()) == 1, counts


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Y3 directory counts as an openable photo")
def test_only_files_count(project):
    put(project, photo(1), photo(2))
    path = inspection.home(project) / RUN / "1"
    path.unlink()
    path.mkdir()
    summary = read(project, summary=True)
    visible = [item["photoId"] for item in read(project)["items"]]
    assert (summary["counts"], summary["items"][0]["photoId"], visible) == ({"inspection": 1}, "2", ["2"])


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Y4 name from a later version of the photo")
def test_name_and_score_coexist(project, monkeypatch):
    put(project, photo(1))
    original = queue._photo_names

    def between(*args):
        put(project, photo(1, name="new.png", defectScore=.1))
        return original(*args)

    monkeypatch.setattr(queue, "_photo_names", between)
    item, = read(project)["items"]
    assert (item["photoName"], item["defectScore"]) in {("1.png", .5), ("new.png", .1)}


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Y5 dirty pass beyond the first batch is missing")
def test_dirty_tail(project):
    put(project, photo(1, "합격"), photo(2, "합격"))
    with ledger.connection(store.v2_dir(project)) as db:
        db.executemany("insert into mes.decisions values(?,?,?)",
                       ((f"0-{n}", NOW, json.dumps(photo(n, "불합격", run="0"))) for n in range(held_now.UNINDEXED)))
        db.execute("update mes.decisions set at=at where id=?", (f"{RUN}-2",))
    assert [i["photoId"] for i in read(project)["items"]] == ["1", "2"]


@pytest.mark.parametrize("word", ["OK", "REVIEW"])
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Y6 supported stored verdict absent from review list")
def test_stored_word(project, word):
    put(project, photo(1, word))
    held = held_now.read(project, store.metadata(project)[0], sums=True)
    assert (read(project, summary=True)["counts"], len(held.of(RUN))) == ({"inspection": 1}, int(word == "OK"))


def numbers(db):
    return [tuple(row) for row in db.execute("select run,basis,n from mes.trend_run_passes order by 1,2")]


def check_numbers(db):
    rows = db.execute("select id,basis from mes.trend_waiting where kind=?", (index.PASSED,))
    actual = {}
    for name, basis in rows:
        key = name.rpartition("-")[0], basis or ""
        actual[key] = actual.get(key, 0) + 1
    assert numbers(db) == sorted((*k, v) for k, v in actual.items())


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Y7 existing counter survives loss and refill of its source")
def test_rebuild_missing_table(project):
    put(project, photo(1, "합격"))
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("drop table mes.trend_waiting")
        trends.schema(db)
        db.commit()
        trends._fill_lookup(db)
        check_numbers(db)


def test_rewrite_rename_delete_legacy_and_refill(project):
    put(project, photo(1, "합격"), photo(2, "합격"), photo(3, "합격", trial=True),
        photo(4, "합격", carriedDecision={"run": OTHER}), photo(5, "합격", run=OTHER))
    put(project, photo(1, "합격", intake=None))
    with ledger.connection(store.v2_dir(project)) as db:
        check_numbers(db)
        assert sum(n for *_, n in numbers(db)) == 3
        db.execute("delete from mes.decisions where id=?", (f"{RUN}-2",))
        db.execute("update mes.decisions set id=? where id=?", (f"{OTHER}-6", f"{OTHER}-5"))
        check_numbers(db)
        for trigger in ("more", "less"):
            db.execute(f"drop trigger mes.trend_run_passes_{trigger}")
        db.execute("drop table mes.trend_run_passes")
        db.execute("update mes.trend_lookup_fill set id=?", (trends.LOOKUP_REVISION - 1,))
        trends.schema(db)
        check_numbers(db)
        db.commit()
        assert trends._fill_lookup(db)
        check_numbers(db)


def test_second_check_and_mismatched_counter(project):
    put(project, photo(1, "합격"), photo(2, "합격", humanVerdict="OK", overrideHistory=[
        dict(event="decision", actor="first", decision="OK", revision=1, pid=2, at=NOW, previous=None)]))
    state = store.metadata(project)[0]
    state["secondCheckPercent"] = 100
    with sqlite3.connect(":memory:") as db:
        db.execute("create table photos(id integer primary key,decision text)")
        db.execute("create table status_items(id integer primary key,processed,pending,bucket)")
        db.execute("insert into photos values(1,null),(2,'OK')")
        db.execute("""insert into status_items values(1,1,0,'"OK"'),(2,1,0,'"OK"')""")

        def count(copies=()):
            held = held_now.read(project, state, sums=True)
            n, named = inspection._held_together(db, RUN, {}, held, 2, copies)
            return n, sorted(named)

        assert count() == (1, [])
        assert count([2]) == (0, [1])
        with ledger.connection(store.v2_dir(project)) as log:
            log.execute("update mes.trend_run_passes set n=n+1")
        assert count() == (0, [1])
    held = held_now.read(project, state)
    old = dict(summary=dict(counts={"OK": 2}, reviewCount=0))
    assert held.deleted_run(RUN, old)["counts"] == {"OK": 1, "REVIEW": 1}


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Y8 newly dirty pass jumps ahead of an older one")
def test_dirty_order(project):
    put(project, photo(1, "합격"), photo(2, "합격", time="2026-12-02T00:00:00+00:00"))
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set at=at where id=?", (f"{RUN}-2",))
    assert [i["photoId"] for i in read(project)["items"]] == ["1", "2"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Y1 fallback has no model holds during refill")
def test_refill_hold_input_to_overview(project):
    put(project, photo(1, "합격"))
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("update mes.trend_lookup_fill set done=0,last=0")
    held = held_now.read(project, store.metadata(project)[0], sums=True)
    with sqlite3.connect(":memory:") as db:
        db.execute("create table photos(id integer primary key,decision text)")
        db.execute("create table status_items(id integer primary key,processed,pending,bucket)")
        db.execute("insert into photos values(1,null)")
        db.execute("""insert into status_items values(1,1,0,'"OK"')""")
        n, named = inspection._held_together(db, RUN, {}, held, 1, ())
    assert n + len(named) == 1


def test_restore_marks_preserve_numbers(project):
    from backend import restore_notices

    put(project, photo(1, "합격"), photo(2))
    directory = store.v2_dir(project)
    with sqlite3.connect(directory / ledger.FILE) as db:
        restore_notices.mark(db, [])
    with ledger.connection(directory) as db:
        check_numbers(db)
        assert sum(n for *_, n in numbers(db)) == 1


def test_settings_follow_next_read(project, monkeypatch):
    from backend.api.v2 import access, unstarted

    actor = dict(id="7", administrator=False, username="reader")
    with store.transaction(project) as state:
        state.update(accessMode="assigned", projectRoles={"7": "inspector"})
    with sqlite3.connect(store.v2_dir(project) / "catalog.sqlite") as db:
        assert db.execute("pragma journal_mode").fetchone()[0] == "delete"
    with monkeypatch.context() as past:
        past.setattr(unstarted, "SETTLED", -1)
        unstarted.settings(project)
        assert access.role(unstarted.roles(project), actor) == "inspector"
    for new in ("viewer", None, "labeller"):
        with store.transaction(project) as state:
            state["projectRoles"] = {"7": new} if new else {}
        assert access.visible(project, actor) == bool(new)
        assert access.role(unstarted.roles(project), actor) == new


def test_silence_requires_no_pending_state(project):
    quiet = queue._says_nothing
    assert quiet(project, {}, "admin", [])
    assert not quiet(project, {}, "manager", [])
    assert not quiet(project, {}, "admin", [{"kind": "proposal"}])
    correction = dict(id="c", photoId="1", photoName="1.png", revision=1, original={}, proposal=dict(kind="revise"),
                      reason="확인", missed=False, requestedBy="first", requestedAt=NOW, state="open")
    for state in (dict(reviewClaims={"photo/1": dict(owner="other", at=NOW)}), dict(secondCheckPercent=100),
                  dict(expertFlags={"1": dict(reason="확인")}), dict(labelRequests={"c": correction})):
        assert not quiet(project, state, "admin", []), state


def test_new_ledger_breaks_silence(project, monkeypatch):
    from backend.api.v2 import unstarted

    monkeypatch.setattr(unstarted, "SETTLED", -1)
    monkeypatch.setattr(queue.carried, "require_ready", lambda _: None)
    monkeypatch.setattr(queue, "visible_projects", lambda _: ())
    request = SimpleNamespace(state=SimpleNamespace())
    assert queue._today(project, request)["counts"] == {}
    assert queue._silent[str(store.v2_dir(project))] == unstarted.catalogue_state(project)
    assert queue._today(project, request)["counts"] == {}
    item = dict(decisionId="line1", source="api", project="p", modelId="active", time=NOW, name="1.png",
                verdict="재검", modelVerdict="OK", humanVerdict=None, reasons=[], regions=[], overrideHistory=[],
                answerState="unconfirmed")
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.decisions values(?,?,?)", (item["decisionId"], NOW, json.dumps(item)))
        trends.record(db, item)
    assert queue._today(project, request)["counts"] == {"lineWithoutPhoto": 1}


def test_growth_budget_catches_full_projection(project, monkeypatch):
    """Compare the real unindexed projection to a cheap linear enumeration. No timing."""
    monkeypatch.setattr(index, "ready", lambda db: False)
    with ledger.connection(store.v2_dir(project)) as db:
        def work():
            ticks = 0

            def step():
                nonlocal ticks
                ticks += 1
                return 0

            db.set_progress_handler(step, 100)
            try:
                list(db.execute("select id from mes.decisions"))
                simple = ticks
                queue._inspection_snapshot(db, {})
                return simple, ticks - simple
            finally:
                db.set_progress_handler(None, 0)
                db.execute("drop table review_items")

        def append(first, end):
            for n in range(first, end):
                item = photo(n, "불합격", humanVerdict="NG", source="run" if n % 2 else "api")
                db.execute("insert into mes.decisions values(?,?,?)", (item["decisionId"], NOW, json.dumps(item)))

        append(1, 201)
        small, before = work()
        append(201, 3001)
        large, after = work()
        assert large - small < 300 <= after - before


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Y10 every skipped model pass needs a separate path check")
def test_skip_avoids_per_photo_lookups(project, monkeypatch):
    put(project, *(photo(n, "합격") for n in range(1, 25)))
    original = store.file_there
    touched = []

    def count(path):
        if path.name.isdecimal():
            touched.append(path.name)
        return original(path)

    monkeypatch.setattr(store, "file_there", count)
    read(project, offset=24, limit=1)
    assert len(set(touched)) < 24


def test_open_photo_boundary(project):
    def basis(**values):
        item = photo(1, **values)
        return index._open_photo(item["decisionId"], json.dumps(item).encode())

    assert basis() == index.OPEN
    assert basis(trial=True) == index.TRIAL
    assert basis(fieldAssignment=dict(stream="audit", percent=5)) == index.OPEN
    for reason in ("changed_evidence", "drift_recheck", "source_decision_waiting"):
        assert basis(reasons=[reason]) is None
    assert basis(sorting=True) is None
    assert basis(regions="broken") is None
    assert basis(modelVerdict=None, reasons=["no_verdict"], prediction="A") is None
    put(project, photo(1), photo(2), photo(3, regions="broken"))
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set at=at where id=?", (f"{RUN}-2",))
    # Ordinary writes must satisfy JSON expression indexes. Simulate storage damage
    # only in the closed test ledger, leaving the existing dirty marker in place.
    file = store.v2_dir(project) / ledger.FILE
    original = json.dumps(photo(2)).encode()
    content = file.read_bytes()
    assert original in content
    file.write_bytes(content.replace(original, b"{" + b" " * (len(original) - 1)))
    rows = read(project)["items"]
    assert [item["photoId"] for item in rows] == ["1", "3"]
    assert rows[1]["reason"] == "stored_unreadable"
