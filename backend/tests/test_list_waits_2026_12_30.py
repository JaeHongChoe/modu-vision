"""A bounded wait for one complete answer. No wall-clock scheduling in these tests."""
from types import SimpleNamespace
import threading

import pytest

from backend.api.v2 import decision_records as ledger, drift_watch, held_now, operation_trends as trends, review_queue, store
# Each case needs its own set of projects, including those under repair.
from backend.tests.test_drift_join_2026_12_23 import server  # noqa: F401
from backend.tests.test_queue_scale_2026_12_29 import RUN, files, photo, plant, write  # noqa: F401
from backend.tests.test_v2_operation_trends import at


@pytest.fixture(params=["shipped", "open"])
def inspection(request, plant):  # noqa: F811
    if request.param == "open":
        request.getfixturevalue("opened_release")
        with store.transaction(plant.project) as state:
            drift_watch.place(state, "active")
    files(plant, 1, 2)
    return plant


def answers(case):
    for path, params in [("/review", {}), ("/review", dict(summary=True, includeOtherProjects=True)),
                         ("/operation-trends", dict(days=30)), ("/decision-search", dict(verdict="재검"))]:
        yield case.api.get(case.base + path, params=params)


def stalled(monkeypatch, end=lambda: None):
    clock = [0]

    def pause(seconds):
        clock[0] += seconds
        end()

    monkeypatch.setattr(trends, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=pause))
    monkeypatch.setattr(review_queue, "time", trends.time)
    monkeypatch.setattr(trends, "_help_lookup", lambda _: None)
    return clock


@pytest.mark.parametrize("tail", [False, True])
def test_no_answer_while_incomplete(inspection, monkeypatch, tail):
    case = inspection
    write(case, [photo(1, "합격"), photo(2, "재검")])
    with ledger.connection(case.directory) as db:
        if tail:
            monkeypatch.setattr(held_now, "UNINDEXED", 1)
            db.execute("update mes.decisions set at=at")
        else:
            db.execute("update mes.trend_lookup_fill set last=0,done=0")
    clock = stalled(monkeypatch)
    for n, answer in enumerate(answers(case), 1):
        if n == 2:  # Today aggregates projects, including a primary project that cannot be counted.
            body = answer.raise_for_status().json()
            assert body["unavailable"] == {case.project["id"]: "records_preparing"}
            assert not body["items"] and body["counts"] == {}
        else:
            assert (answer.status_code, answer.json().get("code")) == (503, "records_preparing"), answer.text
        assert clock[0] == pytest.approx(n * trends.FILL_SECONDS)


def test_background_finishes_while_reader_waits(inspection, monkeypatch):
    case = inspection
    write(case, [photo(1, "합격"), photo(2, "재검")])
    with ledger.connection(case.directory) as db:
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
        db.execute("delete from mes.trend_waiting")

    def finish():
        with ledger.connection(case.directory) as db:
            assert trends._fill_lookup(db)

    clock = stalled(monkeypatch, finish)
    answer = case.api.get(case.base + "/review", params=dict(summary=True)).raise_for_status().json()
    assert clock[0] == trends.FILL_PAUSE
    assert answer["counts"] == {"inspection": 2}


@pytest.mark.parametrize("word", ["합격", "OK", "재검", "REVIEW"])
def test_both_words_wait(inspection, word):
    case = inspection
    write(case, [photo(1, word, time=at())])
    page, today, days, search = (r.raise_for_status().json() for r in answers(case))
    assert page["counts"] == today["counts"] == {"inspection": 1}
    assert page["items"][0]["photoId"] == today["items"][0]["photoId"] == "1"
    assert days["totals"]["pending"] == 1 and days["totals"]["passed"] == 0
    assert len(search["items"]) == 1
    with ledger.connection(case.directory) as db:
        count, = db.execute("select coalesce(sum(n),0) from mes.trend_run_passes where run=?", (RUN,)).fetchone()
        assert count == int(word in ("합격", "OK"))
    held = held_now.at_one_moment(case.project, store.metadata(case.project)[0], lambda moment: moment.held)
    assert len(held.of(RUN)) == count


def test_another_write_invalidates_finished(inspection, monkeypatch):
    case = inspection
    write(case, [photo(1, "재검")])
    folder, done, stop = case.directory.parent, {}, threading.Event()
    monkeypatch.setattr(review_queue.carried, "checking", lambda _: None)
    monkeypatch.setattr(review_queue.pass_stops, "starting", lambda _: False)
    while trends._fill_step(folder, stop, done) is False:
        pass
    assert folder in done
    stamp = done[folder]
    with ledger.connection(case.directory) as db:
        db.execute("update mes.decisions set at=at")
    assert stamp != trends._ledger_stamp(case.directory / ledger.FILE)
    trends._fill_step(folder, stop, done)
    with ledger.connection(case.directory) as db:
        assert not trends._dirty_lookup(db)


def test_stop_notice_uses_the_current_role(plant):  # noqa: F811
    from backend.api.v2 import unstarted

    actor = dict(id="7", administrator=False, username="reader")
    with store.transaction(plant.project) as state:
        state.update(accessMode="assigned", projectRoles={"7": "inspector"})
    unstarted.settings(plant.project)
    with store.transaction(plant.project) as state:
        state["projectRoles"] = {}
    assert unstarted.notice(plant.project, unstarted.INSPECTIONS, actor) is None
    with store.transaction(plant.project) as state:
        state["projectRoles"] = {"7": "viewer"}
    assert unstarted.notice(plant.project, unstarted.INSPECTIONS, actor).projectId == plant.project["id"]


def test_fact_progress_cannot_mask_a_lookup_refill(inspection, monkeypatch):
    case = inspection
    write(case, [photo(1, "OK"), photo(2, "REVIEW")])
    with ledger.connection(case.directory) as db:
        db.execute("delete from mes.trend_ready")
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
    monkeypatch.setattr(trends, "FILL_SECONDS", 0)
    monkeypatch.setattr(trends, "FILL_CHUNK", 1)
    answer = case.api.get(case.base + "/operation-trends")
    assert answer.status_code == 503 and answer.json()["code"] == "records_preparing", answer.text


def test_a_request_cannot_complete_the_lookup_before_the_facts(plant, monkeypatch):  # noqa: F811
    write(plant, [photo(1, "합격")])
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
        db.execute("delete from mes.trend_ready")
    order = []
    monkeypatch.setattr(trends, "prepare", lambda *_, **__: order.append("facts") or (0, 1))
    monkeypatch.setattr(trends, "_fill_lookup", lambda db: order.append("lookup"))
    monkeypatch.setattr(trends.line_flights, "any_request", lambda: False)
    trends._help_lookup(plant.project)
    assert order == ["facts"]
    with ledger.connection(plant.directory) as db:
        assert not trends.lookup_ready(db)


@pytest.mark.parametrize("times", [1, 10 ** 6], ids=["once", "to the end"])
def test_a_ledger_that_does_not_open_for_the_help_ends_no_page(inspection, monkeypatch, times):
    """R801: the page has the ledger open. That a second opening fails once (no file number left, for one) says nothing
    about the records, and nobody is told to put a backup back."""
    import sqlite3

    case, met = inspection, []
    write(case, [photo(1, "합격"), photo(2, "재검")])
    with ledger.connection(case.directory) as db:
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
    connect = sqlite3.connect
    full = f"file:{case.directory / 'no-folder' / 'ledger'}?mode=rw"   # SQLite's own error for a file it cannot open

    class Short(ledger.record_wait.Ledger):
        def execute(self, sql, *given):
            if "mode=rw" in str(given) and len(met) < times:
                met.append(sql)
                given = ((full,),)
            return super().execute(sql, *given)

    monkeypatch.setattr(trends, "record_wait", SimpleNamespace(**{**vars(ledger.record_wait), "Ledger": Short}))
    monkeypatch.setattr(trends, "FILL_SECONDS", 1)
    monkeypatch.setattr(trends.line_flights, "any_request", lambda: False)
    answer = case.api.get(case.base + "/operation-trends", params=dict(days=30))
    assert met
    if times == 1:
        assert answer.status_code == 200 and answer.json()["preparing"] is None, answer.text
    else:   # it never opened: the cause is told, not that something is being prepared
        assert (answer.status_code, answer.json()["code"]) == (503, "record_file_unreadable"), answer.text


def test_two_refills_share_the_wait_and_leave_a_third_project_visible(server, monkeypatch):  # noqa: F811
    from backend.tests.test_v2_operation_trends import seed

    _, api = server
    projects, directories = [], []
    for _ in range(3):
        key, project, directory, _ = seed(*server)
        projects.append(key)
        directories.append(directory)
        case = SimpleNamespace(project=project, directory=directory)
        files(case, 1)
        with ledger.connection(directory) as db:
            assert trends.prepare(db, budget=60) is None and trends._fill_lookup(db)
        write(case, [photo(1, "재검")])
    clock = stalled(monkeypatch)
    for directory in directories[1:]:
        with ledger.connection(directory) as db:
            db.execute("update mes.trend_lookup_fill set last=0,done=0")
    home = api.get("/api/v2/home").raise_for_status().json()
    assert {row["projectId"] for row in home["uncounted"]} == set(projects[1:])
    assert [row["projectId"] for row in home["items"]] == projects[:1]
    assert clock[0] == pytest.approx(trends.FILL_SECONDS)
    answer = api.get(f"/api/v2/projects/{projects[1]}/review", params=dict(summary=True, includeOtherProjects=True))
    body = answer.raise_for_status().json()
    assert set(body["unavailable"]) == set(projects[1:])
    assert body["items"] == [] and body["counts"] == {}
    assert list(body["otherProjects"]) == projects[:1]
    assert body["otherProjects"][projects[0]][0]["group"]["total"] == 1
    assert clock[0] == pytest.approx(2 * trends.FILL_SECONDS)


@pytest.mark.parametrize("word, total", [("재검", 1), ("REVIEW", 1), ("불합격", 0), ("NG", 0), ("합격", 1), ("OK", 1)])
def test_removal_counts_both_line_spellings(plant, word, total):  # noqa: F811
    from backend.api.v2 import project_removal
    from backend.tests.test_v2_operation_trends import line

    write(plant, [line("one", word, model_verdict="NG" if not total else "OK")])
    assert project_removal.open_work(plant.project) == (0, total)


def test_read_ahead_without_time_is_no_index_preparation(monkeypatch):
    records = review_queue.waiting_records
    monkeypatch.setattr(records, "ready", lambda db: True)
    monkeypatch.setattr(records, "photo_candidates", lambda *args: None)
    monkeypatch.setattr(review_queue.waiting_order, "last", lambda db: (0, 0))
    rows = [(i,) for i in range(review_queue.AHEAD + 1)]
    db = SimpleNamespace(execute=lambda sql: SimpleNamespace(fetchall=lambda: rows))
    with pytest.raises(review_queue.ApiV2Error) as failure:
        review_queue._read_ahead(db, {}, set(), 0)
    assert (failure.value.status, failure.value.code) == (503, "page_not_in_time")


def test_a_snapshot_held_too_long_does_not_claim_to_be_building_an_index(plant, monkeypatch):  # noqa: F811
    files(plant, 1)
    write(plant, [photo(1, "REVIEW")])
    path = plant.base + "/review"
    assert plant.api.get(path).raise_for_status().json()["items"]
    monkeypatch.setattr(review_queue, "HOLD_SECONDS", -1)
    response = plant.api.get(path)
    assert (response.status_code, response.json().get("code")) == (503, "page_not_in_time")
