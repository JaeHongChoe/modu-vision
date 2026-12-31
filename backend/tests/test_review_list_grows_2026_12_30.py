"""R695. The review list of 오늘 grew with every re-check of the day and opened each project twice. An ordinary re-check, about which there
is nothing more to say than that it waits, is counted and shown from the index (``waiting_records.open_groups``, ``open_rows``); every
other record is read as before, and the two ways give one list."""
import random
import sqlite3
from collections import Counter
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records as ledger, drift_watch, held_now, inspection, operation_trends as trends, report_access
from backend.api.v2 import review_queue, shared_cards, store, unstarted, waiting_records
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_queue_scale_2026_12_29 import RUN, files, photo, plant, said, steps, write  # noqa: F401  (fixtures)

RUNS = [f"{n:032x}" for n in range(1, 6)]


def recheck(run, n, **more):
    return photo(n, "재검", decisionId=f"{run}-{n}", runId=run, **{"reasons": ["pass_candidate_held"], "defectScore": n % 7 / 7, **more})


def there(plant, items):  # noqa: F811
    for item in items:
        root = inspection.home(plant.project) / item["runId"]
        root.mkdir(parents=True, exist_ok=True)
        (root / str(item["rowId"])).touch()


def today(plant, others=False, **more):  # noqa: F811
    params = dict(summary=True, **({"includeOtherProjects": True} if others else {}), **more)
    return plant.api.get(plant.base + "/review", params=params).raise_for_status().json()


def page(plant, offset=0, limit=500, **more):  # noqa: F811
    return plant.api.get(plant.base + "/review", params=dict(offset=offset, limit=limit, **more)).raise_for_status().json()["items"]


@pytest.fixture
def each_read(monkeypatch):
    """The list as every record says it: the index is asked for no row."""
    real = review_queue._inspection_snapshot

    def ask(call):
        with monkeypatch.context() as slow:
            slow.setattr(review_queue, "_inspection_snapshot", lambda *a, whole=None, **k: real(*a, **k) and False)
            return call()
    return ask


def mixed(seed):
    """Re-checks of every kind the list knows, and what is none."""
    pick = random.Random(seed)
    kinds = [dict(), dict(), dict(), dict(trial=True), dict(defectScore=None), dict(fieldAssignment=dict(stream="audit", percent=5)),
             dict(reasons=["drift_recheck", "low_confidence"]), dict(reasons=["changed_evidence"]), dict(reasons=["source_decision_waiting"]),
             dict(reasons="low_confidence"), dict(reasons=[]), dict(reasons=["no_verdict"], modelVerdict=None, prediction="a"),
             dict(sorting=True), dict(regions="no list"), dict(name=7), dict(name=None), dict(defectScore=1), dict(defectScore=0),
             dict(rowId=None), dict(humanVerdict="OK"), dict(policy=5)]
    for n in range(1, 241):
        run, more = pick.choice(RUNS), dict(pick.choice(kinds))
        item = recheck(run, n, **{"defectScore": pick.choice([None, .1, .5, .5, .9]), **more})
        if pick.random() < .1:
            item = dict(item, verdict="합격", humanVerdict="OK", overrideHistory=[said(n, "OK")])
        elif pick.random() < .1:
            item = dict(item, overrideHistory=[said(n, "OK"), dict(said(n, None, revision=2), event="undo")])
        yield item


@pytest.mark.parametrize("percent", [0, 100])
@pytest.mark.parametrize("seed", range(6))
def test_the_index_and_the_records_give_one_list(plant, each_read, monkeypatch, seed, percent):  # noqa: F811
    pick, items = random.Random(seed), list(mixed(seed))
    there(plant, (item for item in items if item["rowId"] and pick.random() < .9))
    write(plant, items)
    names = [item["decisionId"] for item in items]
    with store.transaction(plant.project) as state:
        now = review_queue.review_claims.utc_now().isoformat()
        state["secondCheckPercent"] = percent
        state["reviewClaims"] = {f"inspection/{did}": dict(owner="somebody", at=now) for did in pick.sample(names, 6)}
    with ledger.connection(plant.directory) as db:   # written past the index: read by itself until it is indexed again
        for did in pick.sample(names, 5):
            db.execute("update mes.decisions set body=json_set(body,'$.verdict','불합격') where id=?", (did,))
    omitted = [row["id"] for row in page(plant)[:15]]
    assert len(omitted) == 15 and all("/" in item for item in omitted)
    assert not set(omitted).intersection(row["id"] for row in page(plant, without=omitted))
    assert sum(today(plant, without=omitted)["counts"].values()) == sum(today(plant)["counts"].values()) - len(omitted)
    asked = [lambda: page(plant), lambda: page(plant, 37, 41), lambda: page(plant, kind="inspection"), lambda: page(plant, claimedOnly=True),
             lambda: page(plant, includeClaimed=True), lambda: page(plant, without=omitted), lambda: today(plant),
             lambda: today(plant, without=omitted), lambda: today(plant, focus=f"inspection/{names[40]}")]
    for number, ask in enumerate(asked):
        assert ask() == each_read(ask), number
    assert len(page(plant)) > 100
    monkeypatch.setattr(review_queue, "SPARE", 0, raising=False)   # claimed ones and photos without a file leave a page short: more are read then
    parts = [item["id"] for offset in range(0, 260, 23) for item in page(plant, offset, 23)]
    assert parts == [item["id"] for item in page(plant)]


def test_most_rechecks_of_a_day_need_no_reading(plant, monkeypatch):  # noqa: F811
    """Otherwise the case above compares the slow way with itself."""
    items = [recheck(RUNS[n % 5], n) for n in range(1, 101)]
    there(plant, items)
    write(plant, items)
    read, real = [], waiting_records.stored_values.record
    monkeypatch.setattr(waiting_records.stored_values, "record", lambda raw: read.append(1) or real(raw))
    assert today(plant)["counts"] == {"inspection": 100} and len(page(plant)) == 100 and not read


@pytest.mark.parametrize("ask", [today, lambda plant: page(plant, 0, 20), lambda plant: page(plant, 100, 20)], ids=["today", "page", "further page"])
def test_the_list_does_not_read_every_recheck(plant, steps, ask):  # noqa: F811
    # The photos of an inspection are numbered from 1 without a gap.
    first, more = ([recheck(RUNS[n % 5], n // 5 + 1) for n in part] for part in (range(200), range(200, 3000)))
    there(plant, [*first, *more])
    write(plant, first)
    ask(plant)
    few, before = steps(lambda: ask(plant))
    write(plant, more)
    many, after = steps(lambda: ask(plant))
    if ask is today:
        assert (before["counts"], after["counts"]) == ({"inspection": 200}, {"inspection": 3000})
    # The body of a record takes more than 100 steps. To count a row of the index takes a few.
    assert (many - few) * 100 / 2800 < 40, (few, many)


# ------------------------------------------------------------------ one answer shows one moment (H5, H6, H7)

@pytest.mark.parametrize("held", ["this release", "the change watch"])
@pytest.mark.parametrize("first", [1, 3])
def test_what_people_do_while_the_list_is_read_moves_no_photo(plant, monkeypatch, request, held, first):  # noqa: F811
    """A pass that somebody confirms, takes back or deletes meanwhile was in no part of the list or ended it with an error, and one that
    the index named again, or whose confirmation was undone, was in it twice."""
    monkeypatch.setattr(held_now, "TAIL", 2, raising=False)   # the list was read in parts of 200
    if held == "the change watch":
        request.getfixturevalue("opened_release")
    with store.transaction(plant.project) as state:
        state["secondCheckPercent"] = 100
        drift_watch.place(state, "active")
    files(plant, *range(1, 13))
    write(plant, [*(photo(n, "합격") for n in range(2, 10)), photo(12, "합격", [said(12, "OK")])])
    with ledger.connection(plant.directory) as db:   # written past the index
        db.execute("update mes.decisions set at=at where id=?", (f"{RUN}-7",))
    request_of = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()), state=SimpleNamespace())
    state = store.copied(store.metadata(plant.project)[0], photos={})
    whole = [item["id"] for item in review_queue.entries(plant.project, state, request_of)]
    assert len(whole) == len(set(whole)) == 9
    stream = review_queue.entries(plant.project, state, request_of)
    found = [next(stream)["id"] for _ in range(first)]
    write(plant, [photo(11, "합격"), photo(4, "합격", [said(4, "OK")]), photo(5, "재검"), photo(12, "합격")])
    with ledger.connection(plant.directory) as db:
        db.execute("delete from mes.decisions where id=?", (f"{RUN}-3",))
        db.commit()
        assert trends._fill_lookup(db)
    assert [*found, *(item["id"] for item in stream)] == whole


def test_neither_the_list_nor_a_report_sorts_every_pass(plant, monkeypatch):  # noqa: F811
    write(plant, [photo(1, "합격")])
    asked, real = [], held_now.Held.model
    monkeypatch.setattr(held_now.Held, "model", lambda self, *a, **k: asked.append(real(self, *a, **k)) or asked[-1])
    state = store.metadata(plant.project)[0]
    with ledger.connection(plant.directory) as db:
        plans = lambda: [" ".join(row[3] for row in db.execute("explain query plan " + sql, args)) for sql, args in asked]  # noqa: E731
        held_now.waiting_rows(held_now.read(plant.project, state, ledger=db), db, 20)
        assert "trend_waiting_oldest" in plans()[1]
        asked.clear()
        assert report_access._any_open(db, plant.project, state, None, "model", "active", "active", None)
        assert plans() and all("trend_waiting_model" in plan for plan in plans())


# ------------------------------------------------------------------ the other projects

@pytest.fixture
def counted(monkeypatch):
    connect, made = sqlite3.connect, Counter()

    def watched(*args, **kwargs):
        db = connect(*args, **kwargs)
        made["connections"] += 1
        db.set_trace_callback(lambda _: made.update(statements=1))
        return db

    def ask(call):
        with monkeypatch.context() as patched:
            patched.setattr(sqlite3, "connect", watched)
            made.clear()
            return call(), dict(made)
    return ask


def another(plant):  # noqa: F811
    return plant.api.post("/api/v2/projects", json=dict(name="other", task="classification")).raise_for_status().json()["id"]


def test_a_project_in_which_nothing_waits_is_not_opened(plant, counted, monkeypatch):  # noqa: F811
    monkeypatch.setattr(unstarted, "SETTLED", -1)   # the files of this case are seconds old

    def ask():
        shared_cards.forget()   # what is counted is the reading, not an answer that was kept meanwhile
        return today(plant, others=True)
    another(plant)
    ask()
    _, few = counted(ask)
    made = [another(plant) for _ in range(12)]
    ask()
    answer, many = counted(ask)
    assert many == few and all(answer["otherProjects"][pid] == [] for pid in made)
    # What is written there is seen at once.
    sent = plant.api.post(f"/api/v2/projects/{made[3]}/imports", files=[("files", ("one.png", png(), "image/png"))])
    assert sent.is_success, sent.text
    assert [item["kind"] for item in today(plant, others=True)["otherProjects"][made[3]]] == ["photo"]


def test_a_catalogue_that_changed_just_now_is_read(plant, monkeypatch):  # noqa: F811
    """Two writes within one tick of the file system's clock leave one state."""
    assert unstarted.catalogue_state(plant.project) is None
    monkeypatch.setattr(unstarted, "SETTLED", -1)
    assert unstarted.catalogue_state(plant.project)


def test_a_role_that_was_taken_away_is_not_remembered(plant, monkeypatch):  # noqa: F811
    monkeypatch.setattr(unstarted, "SETTLED", -1)
    person = dict(id="7", username="somebody", administrator=False)
    with store.transaction(plant.project) as state:
        state["projectRoles"] = {"7": "inspector"}
    unstarted.settings(plant.project)
    opened = []
    real = unstarted.settings
    monkeypatch.setattr(unstarted, "settings", lambda project: opened.append(1) or real(project))
    assert review_queue.access.visible(plant.project, person) and not opened
    with store.transaction(plant.project) as state:
        state.update(projectRoles={}, accessMode="private")
    assert not review_queue.access.visible(plant.project, person) and opened
