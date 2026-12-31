"""The work list of a large ledger (``waiting_order``) says what the ledger says, holds it briefly and never leaves a photo out.

The large list is compared with the walk through the ledger that a small one takes. Counted are the steps SQLite takes, the photos and
the folders asked for, never the seconds."""
import csv
import io
import json
import os
import random
import sqlite3
import threading
from collections import Counter
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.api.v2 import carried, decision_records as ledger, held_now, inspection, operation_trends as trends, pass_stops
from backend.api.v2 import review_queue as queue, store, stored_values, unstarted, waiting_order, waiting_records
from backend.api.v2.errors import ApiV2Error
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_copy_folders_follow_2026_12_23 import floor  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_listread_2026_12_30 import NOW, photo, project, read  # noqa: F401  (fixture)
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_paths import today, until
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (stored_evaluation_pass: autouse fixture)
    decide, goodbad, held_pass, stand_in, stored_evaluation_pass, terminal, upload,
)
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

RUNS = [letter * 32 for letter in "abc"]


def fill(p, items, files=True):
    with ledger.connection(store.v2_dir(p)) as db:
        assert trends.prepare(db, budget=60) is None and trends._fill_lookup(db)
        for item in items:
            folder = inspection.home(p) / item["runId"]
            folder.mkdir(exist_ok=True, parents=True)
            if files:
                (folder / str(item["rowId"])).touch()
            db.execute("insert or replace into mes.decisions values(?,?,?)", (item["decisionId"], item["time"], json.dumps(item)))
            trends.record(db, item)


def answers(p, **more):
    """Every page of the list and both sums."""
    whole, offset = [], 0
    while page := read(p, limit=7, offset=offset, **more)["items"]:
        whole += page
        offset += 7
    deep = read(p, limit=5, offset=max(0, len(whole) - 3), **more)["items"]
    assert deep == whole[-3:]
    return whole, read(p, summary=True, limit=1000), read(p, summary=True, today=True)


def both(p, monkeypatch, **more):
    """The answers of the walk through the ledger and those of the order in memory."""
    walked = answers(p, **more)
    asked = []
    original = waiting_order.now
    with monkeypatch.context() as patch:
        patch.setattr(waiting_order, "FEW", 0)
        patch.setattr(waiting_order, "now", lambda *args: asked.append(1) or original(*args))
        kept = answers(p, **more)
    assert asked, "the order in memory was not used"
    return walked, kept


def mixed(chance, number=150):
    for n in range(1, number + 1):
        run, at = chance.choice(RUNS), f"2026-12-{chance.randint(1, 28):02d}T00:00:00+00:00"
        kind = chance.random()
        if kind < .45:
            item = photo(n, "합격", run=run, time=at)
        elif kind < .9:
            item = photo(n, "재검", run=run, defectScore=chance.choice([None, 0., .25, .5, .5, .75, 1.]))
            if chance.random() < .1:
                item["fieldAssignment"] = dict(stream="audit")
        else:
            item = photo(n, "불합격", run=run, humanVerdict="NG")
        yield item


@pytest.mark.parametrize("number", range(4))
def test_the_order_in_memory_says_what_the_ledger_says(project, monkeypatch, number):  # noqa: F811
    chance = random.Random(number)
    items = list(mixed(chance))
    fill(project, items)
    home, file = inspection.home(project), store.v2_dir(project) / ledger.FILE
    for item in chance.sample(items, 12):
        (home / item["runId"] / str(item["rowId"])).unlink()
    with store.transaction(project) as state:
        for item in chance.sample(items, 6):
            name = f"inspection/{item['decisionId']}"
            state.setdefault("reviewClaims", {})[name] = dict(actor=chance.choice(["local", "other"]), until="2099-01-01T00:00:00+00:00")
    for step in range(4):
        walked, kept = both(project, monkeypatch)
        assert kept == walked and len(walked[0]) > 50
        assert len({item["id"] for item in walked[0]}) == len(walked[0])
        # Decisions, a photo that comes in, records past the index and a record that is gone.
        some = chance.sample(items, 5)
        fill(project, [dict(some[0], verdict="불합격", humanVerdict="NG"), dict(some[1], verdict="합격"), dict(some[2], verdict="재검"),
                       photo(1000 + step, chance.choice(["재검", "합격"]), run=RUNS[0])])
        with sqlite3.connect(file) as db:
            db.execute("update decisions set body=json_set(body,'$.verdict','재검') where id=?", (some[3]["decisionId"],))
            db.execute("delete from decisions where id=?", (some[4]["decisionId"],))


def test_another_ledger_in_the_same_place_is_read_again(project, monkeypatch):  # noqa: F811
    """A restored ledger can have the same number of changes: they are told apart by more than that."""
    monkeypatch.setattr(waiting_order, "FEW", 0)
    fill(project, [photo(n) for n in range(1, 6)])
    file = store.v2_dir(project) / ledger.FILE
    assert len(read(project)["items"]) == 5
    file.unlink()
    fill(project, [photo(n) for n in range(6, 11)])
    assert [item["photoId"] for item in read(project)["items"]] == [str(n) for n in range(6, 11)]


def test_changes_that_are_not_named_any_more_are_no_reason_to_answer_from_before(project, monkeypatch):  # noqa: F811
    monkeypatch.setattr(waiting_order, "FEW", 0)
    fill(project, [photo(n) for n in range(1, 6)])
    assert len(read(project)["items"]) == 5
    fill(project, [photo(1, "불합격", humanVerdict="NG"), photo(6)])
    with sqlite3.connect(store.v2_dir(project) / ledger.FILE) as db:
        db.execute("delete from trend_waiting_changes where seq<(select max(seq) from trend_waiting_changes)")
    assert [item["photoId"] for item in read(project)["items"]] == ["2", "3", "4", "5", "6"]


# --------------------------------------------------------------------------- what a page costs and what it holds


class Watched:
    """Of every connection to the ledger that the list opens: how many steps SQLite took while it was held without a break."""

    def __init__(self, monkeypatch):
        self.longest = self.steps = 0
        self.looked, self.listed = Counter(), 0
        original, there, folder = queue._ledger, held_now.photo_there, held_now.photos_there

        def opened(p):
            context = original(p)
            outer = self

            class Around:
                def __enter__(self):
                    db = context.__enter__()
                    if db is not None:
                        held = [0]

                        def tick():
                            held[0] += 1
                            outer.steps += 1
                            outer.longest = max(outer.longest, held[0])

                        def said(_):
                            # A statement outside a transaction is one of its own.
                            if not db.in_transaction:
                                held[0] = 0
                        db.set_progress_handler(tick, 100)
                        db.set_trace_callback(said)
                    return db

                def __exit__(self, *error):
                    return context.__exit__(*error)
            return Around()

        def one(entry):
            self.looked["photo"] += 1
            return there(entry)

        def many(*args):
            self.listed += 1
            return folder(*args)
        monkeypatch.setattr(queue, "_ledger", opened)
        monkeypatch.setattr(held_now, "photo_there", one)
        monkeypatch.setattr(held_now, "photos_there", many)

    def of(self, ask):
        self.longest = self.steps = self.listed = 0
        self.looked.clear()
        ask()
        return SimpleNamespace(longest=self.longest, steps=self.steps, looked=self.looked["photo"], listed=self.listed)


def test_a_page_costs_the_same_wherever_it_lies(project, monkeypatch):  # noqa: F811
    monkeypatch.setattr(waiting_order, "FEW", 20)
    monkeypatch.setattr(waiting_order, "STEP", 100)
    monkeypatch.setattr(queue, "SPARE", 5)
    found = {}
    last = 0
    for number in (400, 3200):
        fill(project, [photo(n, "합격" if n % 2 else "재검", run=RUNS[n % 3]) for n in range(last + 1, number + 1)])
        last = number
        gone = range(5, number, 50)
        for n in gone:
            (inspection.home(project) / RUNS[n % 3] / str(n)).unlink(missing_ok=True)
        total = number - len(gone)
        for run in RUNS:   # a folder that nobody wrote to just now is listed once
            os.utime(inspection.home(project) / run, (1_700_000_000, 1_700_000_000))
        read(project, limit=10, offset=total - 10)   # the first one reads the order
        with monkeypatch.context() as patch:
            watched = Watched(patch)
            for name, offset in (("first", 0), ("middle", total // 2), ("last", total - 10)):
                found[number, name] = watched.of(lambda offset=offset: found.setdefault("page", []).append(
                    len(read(project, limit=10, offset=offset)["items"])))
    assert set(found.pop("page")) == {10}
    small, large = found[400, "last"], found[3200, "last"]
    # Eight times the ledger: neither the photos asked for nor what SQLite does while a decision would have to wait grow with it.
    assert large.looked <= small.looked + 5 and large.looked < 60, found
    assert large.longest <= 1.5 * small.longest + 20, found
    assert large.longest <= 2 * found[3200, "first"].longest + 40, found
    assert abs(large.looked - found[3200, "middle"].looked) <= 40, found


def test_the_first_reading_of_the_order_holds_the_ledger_for_one_part_only(project, monkeypatch):  # noqa: F811
    monkeypatch.setattr(waiting_order, "FEW", 20)
    monkeypatch.setattr(waiting_order, "STEP", 100)
    found, last = [], 0
    for number in (400, 3200):
        fill(project, [photo(n, "합격") for n in range(last + 1, number + 1)])
        last = number
        waiting_order._orders.clear()
        with monkeypatch.context() as patch:
            watched = Watched(patch)
            found.append(watched.of(lambda: read(project, limit=10, offset=number - 10)))
    assert found[1].steps > 2 * found[0].steps, found   # it is read as a whole
    assert found[1].longest <= 1.5 * found[0].longest + 20, found


def test_a_decision_is_saved_between_all_that_a_list_reads(project, monkeypatch):  # noqa: F811
    """While folders are listed, inspections are opened, rows are made and the parts of a first reading follow one another, somebody
    else writes to the ledger at once: with no time to wait at all."""
    monkeypatch.setattr(waiting_order, "FEW", 5)
    monkeypatch.setattr(waiting_order, "STEP", 10)
    monkeypatch.setattr(queue, "AHEAD", 5)
    monkeypatch.setattr(queue, "PART", 5)
    said = dict(event="decision", actor="first", decision="OK", revision=1, at=NOW, previous=None)
    fill(project, [photo(n, "합격" if n % 2 else "재검", run=RUNS[n % 3]) for n in range(1, 61)])
    fill(project, [photo(n, "재검", reasons=["drift_recheck"], overrideHistory=[dict(said, pid=n, decision=None)]) for n in range(61, 81)])
    writer = sqlite3.connect(store.v2_dir(project) / ledger.FILE, timeout=0, isolation_level=None)
    writer.execute("create table somebody(n)")
    written = Counter()

    def between(owner, name):
        original = getattr(owner, name)

        def called(*args, **kwargs):
            writer.execute("begin immediate")
            writer.execute("insert into somebody values(1)")
            writer.execute("commit")   # a reader that holds the ledger now would refuse it
            written[name] += 1
            return original(*args, **kwargs)
        monkeypatch.setattr(owner, name, called)

    between(held_now, "photos_there")
    between(queue, "_spec")
    between(queue.pass_stops, "shown")
    between(waiting_order.Order, "_part")
    for run in RUNS:
        with sqlite3.connect(inspection.home(project) / run / "run.sqlite") as db:
            db.execute("create table run(spec text)")
            db.execute("insert into run values('{}')")
    try:
        for offset in (0, 30, 70):
            assert read(project, limit=10, offset=offset)["items"]
        read(project, summary=True, today=True)
    finally:
        writer.close()
    assert all(written[name] for name in ("photos_there", "_spec", "shown", "_part")), written


def test_an_answer_that_holds_the_ledger_for_too_long_is_refused_and_lets_go(project, monkeypatch):  # noqa: F811
    fill(project, [photo(n, "합격" if n % 2 else "재검") for n in range(1, 9)])
    moments = []
    original = queue._line_read
    monkeypatch.setattr(queue, "HOLD_SECONDS", -1)
    monkeypatch.setattr(queue, "_line_read", lambda *args: moments.append(1) or original(*args))
    for more in ({}, dict(summary=True)):
        moments.clear()
        with pytest.raises(ApiV2Error) as refused:
            read(project, **more)
        assert refused.value.code == "records_preparing" and len(moments) == queue.MOMENTS
        with sqlite3.connect(store.v2_dir(project) / ledger.FILE, timeout=0) as db:
            db.execute("create table if not exists somebody(n)")


def test_an_order_that_is_not_read_to_its_end_is_no_empty_list(project, monkeypatch):  # noqa: F811
    monkeypatch.setattr(waiting_order, "FEW", 5)
    monkeypatch.setattr(waiting_order, "STEP", 10)
    fill(project, [photo(n, "합격") for n in range(1, 41)])
    clock = [0.]
    monkeypatch.setattr(waiting_order, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    original = waiting_order._Reading.go

    def go(self, db, deadline):
        return original(self, db, -1.)   # one part, and its time is over
    monkeypatch.setattr(waiting_order._Reading, "go", go)
    refused = 0
    for _ in range(10):
        try:
            found = read(project, summary=True)
            break
        except ApiV2Error as error:
            assert error.code == "records_preparing"
            refused += 1
    # Each request went on where the one before had stopped.
    assert 3 <= refused <= 5 and sum(found["counts"].values()) == 40


def test_the_background_reads_the_order_before_anybody_asks(project, monkeypatch):  # noqa: F811
    monkeypatch.setattr(waiting_order, "FEW", 5)
    monkeypatch.setattr(waiting_order, "STEP", 10)
    fill(project, [photo(n, "합격") for n in range(1, 41)])
    file = store.v2_dir(project) / ledger.FILE
    turns = 0
    with ledger.connection(store.v2_dir(project)) as db:
        while not waiting_order.prepared(db, file, -1.):   # one part in a turn, and the ledger is let go of
            assert not db.in_transaction
            turns += 1
    assert turns == 4
    monkeypatch.setattr(waiting_order._Reading, "go", lambda *_: pytest.fail("the order is read already"))
    assert read(project, limit=10, offset=30)["items"][-1]["photoId"] == "9"


def test_records_that_say_more_are_read_ahead_and_again_when_they_change(project, monkeypatch):  # noqa: F811
    monkeypatch.setattr(queue, "AHEAD", 5)
    monkeypatch.setattr(queue, "PART", 4)
    items = [photo(n, "재검", reasons=["drift_recheck"], defectScore=n / 100) for n in range(1, 31)]
    fill(project, items)
    plain = read(project, limit=100)["items"]
    assert len(plain) == 30
    original, changed = queue._read_ahead, []

    def ahead(*args):
        original(*args)
        if not changed:
            changed.append(True)
            fill(project, [photo(3, "불합격", humanVerdict="NG"), dict(items[4], defectScore=.99), photo(31, reasons=["drift_recheck"], defectScore=.001)])
    monkeypatch.setattr(queue, "_read_ahead", ahead)
    during = read(project, limit=100)["items"]
    assert changed and during == read(project, limit=100)["items"]
    assert [item["photoId"] for item in during][:1] == ["5"] and "3" not in {item["photoId"] for item in during} and len(during) == 30


# --------------------------------------------------------------------------- records that cannot be read


@pytest.mark.parametrize("body", ["[]", "3", "null", '"text"', "{}"])
@pytest.mark.parametrize("filled", [True, False])
@pytest.mark.parametrize("few", [0, 2000])
def test_a_record_that_is_none_leaves_its_photo_waiting_once(project, monkeypatch, body, filled, few):  # noqa: F811
    monkeypatch.setattr(waiting_order, "FEW", few)
    fill(project, [photo(n, "합격" if n < 3 else "재검") for n in range(1, 5)])
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("update mes.decisions set body=? where id=?", (body, f"{RUNS[0]}-1"))
        db.commit()
        if filled:
            assert trends._fill_lookup(db)
    listed = read(project)["items"]
    assert Counter(item["photoId"] for item in listed) == {"1": 1, "2": 1, "3": 1, "4": 1}
    damaged = next(item for item in listed if item["photoId"] == "1")
    assert damaged["reasonText"] and not damaged.get("earlierPass")
    found = read(project, summary=True)
    assert found["counts"] == {"inspection": 4} and not found.get("leftOut")


@pytest.mark.parametrize("known", ["past the index", "indexed", "not noticed"])
@pytest.mark.parametrize("few", [0, 2000])
@pytest.mark.parametrize("verdict", ["합격", "재검", "불합격"])
def test_a_body_that_is_no_json_leaves_its_photo_waiting_once(project, monkeypatch, known, few, verdict):  # noqa: F811
    """Damage of the storage: the statements of the ledger's own indexes would refuse to write such a body."""
    monkeypatch.setattr(waiting_order, "FEW", few)
    damaged = photo(1, verdict, **(dict(humanVerdict="NG") if verdict == "불합격" else {}))
    fill(project, [damaged, *(photo(n, "합격" if n < 3 else "재검") for n in range(2, 5))])
    file, body = store.v2_dir(project) / ledger.FILE, json.dumps(damaged).encode()
    if known != "not noticed":
        with sqlite3.connect(file) as db:
            db.execute("update decisions set at=at where id=?", (damaged["decisionId"],))
        db.close()
    content = file.read_bytes()
    assert content.count(body) == 1
    file.write_bytes(content.replace(body, b"{" + b" " * (len(body) - 1)))
    if known == "indexed":
        with ledger.connection(store.v2_dir(project)) as db:
            assert trends._fill_lookup(db)
    listed, found = read(project)["items"], read(project, summary=True)
    # A reject whose damage nobody noticed is still a reject by its index.
    waits = 3 if (known, verdict) == ("not noticed", "불합격") else 4
    assert Counter(item["photoId"] for item in listed) == {str(n): 1 for n in range(5 - waits, 5)}
    assert found["counts"] == {"inspection": waits} and not found.get("leftOut")
    if known != "not noticed":
        assert next(item for item in listed if item["photoId"] == "1")["reason"] == "stored_unreadable"


# --------------------------------------------------------------------------- the assistant


def test_the_assistant_is_told_which_numbers_are_not_known():
    from backend.assistant import collection_pages
    from backend.assistant.runtime import NOT_KNOWN, Runtime

    runtime = object.__new__(Runtime)
    raw = dict(items=[dict(projectId="a", reviewCount=0)], places=4, uncounted=[dict(projectId="b", name="이름")],
               stoppedProjects=[dict(projectId="c", name="이름", reason="project_not_started"), dict(projectId=None, name=None, reason="project_not_started"),
                                dict(projectId="a", name="이름", reason="inspections_unreadable")])
    told = runtime.compact({}, raw)
    collection_pages.check("home_summary", {}, raw, told, None)
    assert told["uncounted"] == [dict(projectId="b", numbers=NOT_KNOWN)]
    assert told["stoppedProjects"] == [dict(projectId="c", numbers=NOT_KNOWN), dict(numbers=NOT_KNOWN), dict(projectId="a", numbers="not_complete")]
    assert told["placesWithoutNumbers"] == 3 and "nextOffset" not in told and "이름" not in json.dumps(told, ensure_ascii=False)
    queue_ = runtime.compact({}, dict(unavailable={"p": "records_preparing"}, leftOut={"q": dict(inspections=1, photos=3)}))
    assert queue_ == dict(unavailable=[dict(projectId="p", numbers=NOT_KNOWN)], leftOut=[dict(projectId="q", inspections=1, photos=3)])


# --------------------------------------------------------------------------- one photo, one verdict (R796)


def _statements(api, base, run, key):
    """What each page says of the photo: the verdict of a list, the row of the queue, the numbers of a sum."""
    get = lambda path, **params: api.get(path, params=params).raise_for_status()  # noqa: E731

    def listed():
        row, = (row for row in get(base + "/decisions", limit=1000).json()["items"] if row["decisionId"] == key)
        return row["verdict"], row["reasons"]

    def exported():
        text = get(base + "/decisions", format="csv").content.decode("utf-8-sig")
        row, = (row for row in csv.DictReader(io.StringIO(text)) if row["판정 번호"] == key)
        return row["판정"], row["사유"]

    def home():
        row, = (row for row in get("/api/v2/home").json()["items"] if base.endswith(row["projectId"]))
        return {name: row[name] for name in ("awaitingReviewCount", "trialReviewCount")}

    def status():
        found = get(run).json()
        return found["reviewCount"], found["counts"]

    return dict(list=listed, csv=exported, home=home, inspection=status, day=lambda: today(api, base),
                queue=lambda: [(item["id"], item.get("reason")) for item in get(base + "/review").json()["items"]],
                sums=lambda: get(base + "/review", summary=True).json()["counts"])


DOUBT = ["changed_evidence", "stored_unreadable"]


class AskedFirst(AssertionError):
    """A sum that is asked before the change was compared: it still says what the ledger says."""


LIMIT = pytest.mark.xfail(strict=True, raises=AskedFirst, reason=(
    "R796, 2026-12-31: a sum opens no inspection; closed by the comparison (the twins 'after a round', 'after the list', "
    "'after a restart')"))


def change_outside(file, change="json_set(result,'$.score','bad')", photo=1):
    with closing(sqlite3.connect(file)) as db, db:
        db.execute(f"update photos set result={change} where id=?", (photo,))


def compared(project_):
    if not carried.ready(project_):
        carried.compare(project_)
        until(lambda: carried.ready(project_), 60)
    assert carried.idle(30)


def a_round(project_):
    """What one round of the loop that follows decisions does about it (``carried.follow_up``). Nobody opens a page."""
    looked = carried.look_at_inspections(project_)
    compared(project_)
    return looked


@pytest.fixture
def damaged(request, monkeypatch):
    """A photo that a person passed and whose stored result was changed from outside since."""
    if request.param == "trial":
        app, api = request.getfixturevalue("server")
        _, base, project_ = goodbad(app, api, "시험 검사", designated=False)
        stand_in(monkeypatch, held_pass)
    else:
        api, _, base, project_ = request.getfixturevalue("reviewers")
    run = upload(api, base, ["part.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 1, "OK", 0, visibleMs=700).raise_for_status()
    key = run.rpartition("/")[2] + "-1"
    asks = _statements(api, base, run, key)
    assert asks["list"]()[0] == "합격" and asks["queue"]() == [] and asks["inspection"]() == (0, {"OK": 1})
    file = store.v2_dir(project_) / "inspections" / run.rpartition("/")[2] / "run.sqlite"
    change_outside(file)
    trial = request.param == "trial"
    says = dict(list=("재검", DOUBT), csv=("재검", stored_values.MESSAGE), inspection=(1, {"REVIEW": 1}), sums={"blocked": 1},
                queue=[("blocked/" + key, "stored_unreadable")], home=dict(awaitingReviewCount=1, trialReviewCount=int(trial)),
                day=dict(inspected=0, passed=0, failed=0, waiting=0) if trial else dict(inspected=1, passed=0, failed=0, waiting=1))
    return SimpleNamespace(asks=asks, says=says, trial=trial, project=project_, file=file, api=api, base=base, run=run, key=key,
                           summary=summary)


STATEMENTS = ["list", "csv", "queue", "sums", "day", "home", "inspection"]
KINDS = pytest.mark.parametrize("damaged", ["operating", "trial"], indirect=True)


# The day counts no photo of a trial inspection, so it says the same before and after.
@pytest.mark.parametrize("damaged,statement", [
    pytest.param(kind, name, marks=() if name in ("list", "csv") or (kind, name) == ("trial", "day") else LIMIT)
    for kind in ("operating", "trial") for name in STATEMENTS], indirect=["damaged"])
def test_what_is_asked_before_any_comparison(damaged, statement):
    """The list opens the inspection of each row it shows, and says re-check at once."""
    said = damaged.asks[statement]()
    if statement in ("list", "csv"):
        first = "stored_unreadable" if damaged.trial else "record_behind"
        assert said == ("재검", [first] if statement == "list" else pass_stops.shown(first)["message"])
    elif said != damaged.says[statement]:
        raise AskedFirst(said)


@KINDS
@pytest.mark.parametrize("met", ["after a round", "after the list", "after a restart"])
@pytest.mark.parametrize("statement", STATEMENTS)
def test_a_photo_whose_stored_result_was_damaged_is_in_doubt_everywhere(damaged, met, statement):
    if met == "after a round":
        assert a_round(damaged.project) == [damaged.file.parent.name]
    elif met == "after the list":
        damaged.asks["list"]()
        compared(damaged.project)
    else:
        _restart(damaged.project, service=True)
    assert damaged.asks[statement]() == damaged.says[statement]


@KINDS
def test_only_a_reject_is_taken_of_a_photo_in_doubt_and_a_repaired_result_gives_the_pass_back(damaged):
    a_round(damaged.project)
    row, = damaged.api.get(damaged.run + "/photos").raise_for_status().json()["items"]
    assert (row["decision"], row["verdict"], row["reasonCode"], row["needsReview"]) == (None, "REVIEW", "stored_unreadable", True)
    refused = decide(damaged.api, damaged.run, damaged.summary, 1, "OK", row["decisionRevision"], visibleMs=700)
    assert refused.status_code == 409 and refused.json()["code"] == "stored_unreadable", refused.text
    change_outside(damaged.file, "json_remove(result,'$.score')")
    a_round(damaged.project)
    assert damaged.asks["list"]()[0] == "합격" and damaged.asks["queue"]() == []
    change_outside(damaged.file)
    a_round(damaged.project)
    decide(damaged.api, damaged.run, damaged.summary, 1, "NG", row["decisionRevision"]).raise_for_status()
    a_round(damaged.project)
    assert damaged.asks["list"]()[0] == "불합격" and damaged.asks["queue"]() == []


@pytest.mark.parametrize("damaged", ["operating"], indirect=True)
def test_a_round_opens_only_what_changed_and_no_decision_of_the_product_is_a_difference(damaged, monkeypatch):
    monkeypatch.setattr(carried, "SETTLED_NS", 0)
    a_round(damaged.project)
    run = damaged.file.parent.name
    a_round(damaged.project)   # what the comparison itself has written
    assert carried.look_at_inspections(damaged.project) == []
    undecided = upload(damaged.api, damaged.base, ["second.png"])
    decide(damaged.api, undecided, terminal(damaged.api, undecided), 1, "NG", 0).raise_for_status()
    compared = []
    monkeypatch.setattr(carried, "_reread", lambda *given: compared.append(given))
    assert carried.look_at_inspections(damaged.project) == [undecided.rpartition("/")[2]]
    assert carried.ready(damaged.project) and compared == [] and carried.look_at_inspections(damaged.project) == []
    os.utime(damaged.file)   # the state of the file alone is no difference either
    assert carried.look_at_inspections(damaged.project) == [run] and carried.ready(damaged.project)


@KINDS
@pytest.mark.parametrize("met", ["after a round", "after the list"])
def test_damaged_settings_of_an_inspection_are_the_same_doubt(damaged, met):
    """The settings move no mark: the round reads them of a file that changed, and a reader names the photo."""
    change_outside(damaged.file, "json_remove(result,'$.score')")
    a_round(damaged.project)
    assert damaged.asks["list"]()[0] == "합격" and damaged.asks["queue"]() == []
    with closing(sqlite3.connect(damaged.file)) as db, db:
        spec, = db.execute("select spec from run").fetchone()
        db.execute("update run set spec=json_set(spec,'$.policyState.labels',7)")
    if met == "after a round":
        a_round(damaged.project)
    else:
        assert damaged.asks["list"]() == ("재검", ["stored_unreadable"])
        compared(damaged.project)
    assert {name: ask() for name, ask in damaged.asks.items()} == damaged.says
    a_round(damaged.project)
    with closing(sqlite3.connect(damaged.file)) as db, db:
        db.execute("update run set spec=?", (spec,))
    a_round(damaged.project)
    assert damaged.asks["list"]()[0] == "합격" and damaged.asks["queue"]() == []


@pytest.mark.parametrize("damaged", ["operating"], indirect=True)
def test_a_file_that_changed_just_now_is_looked_at_again(damaged, monkeypatch):
    a_round(damaged.project)
    monkeypatch.setattr(carried, "SETTLED_NS", 10 ** 18)
    run = [damaged.file.parent.name]
    assert [carried.look_at_inspections(damaged.project) for _ in range(2)] == [run, run]


def test_a_pass_of_the_model_follows_as_well(opened_release, reviewers, monkeypatch):
    case = exits.Case(reviewers, monkeypatch).automatic()
    asks = _statements(case.api, case.base, case.run, case.id)
    assert asks["list"]()[0] == "합격"
    change_outside(case.root / "run.sqlite")
    a_round(case.project)
    assert asks["list"]()[0] == "재검" and asks["inspection"]() == (1, {"REVIEW": 1}) and asks["sums"]() == {"blocked": 1}
    assert today(case.api, case.base) == dict(inspected=1, passed=0, failed=0, waiting=1)


@pytest.mark.parametrize("kind", ["watch", "sorted"])
def test_the_loop_corrects_the_receiver_and_takes_the_copy_out_of_the_pass_folder(floor, monkeypatch, kind):
    """The service itself runs, and nobody opens a page after the change. The correction and the move come with the rounds that
    ask every told pass and every copy again; the record and the queue follow with the comparison."""
    receiver = Receiver(monkeypatch, floor.project)
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, "합격")

    def told():
        receiver.deliver()
        return receiver.verdicts(part.run)

    until(lambda: told()[-1:] == ["합격"], 30)
    asked = []
    monkeypatch.setattr(carried, "unreadable_action", lambda db, pids: asked.append(pids))   # no reader names it
    change_outside(inspection.home(floor.project) / part.id / "run.sqlite", photo=part.pid)
    until(lambda: told()[-1:] == ["재검"], 60)
    assert told() == ["재검", "합격", "재검"]   # as inspected, as passed, as corrected: each once
    until(lambda: floor.files(part.run) == [(part.pid, "재검")], 30)

    def stored():
        with ledger.connection(store.v2_dir(floor.project)) as db:
            row = db.execute("select body from mes.decisions where id=?", (f"{part.id}-{part.pid}",)).fetchone()
        return json.loads(row[0])["verdict"], json.loads(row[0])["reasons"]

    until(lambda: stored() == ("재검", DOUBT), 60)
    assert [item["reason"] for item in floor.api.get(floor.base + "/review").json()["items"]] == ["stored_unreadable"]
    floor.check(part, "재검")


def one_round(project_):
    """One round of ``carried.follow_up`` itself, with its threads and what holds a fault of one project."""
    class Once:
        def __init__(self):
            self.had = set()

        def wait(self, interval=None):
            first = threading.get_ident() not in self.had
            self.had.add(threading.get_ident())
            return not first

        def is_set(self):
            return False

    app = SimpleNamespace(state=SimpleNamespace(project_dir=Path(project_["project_dir"]).parent, inspection_shutdown=Once()))
    loop = carried.follow_up(app)
    for thread in {loop, *getattr(app.state, "inspection_threads", ())}:
        thread.join(60)
        assert not thread.is_alive()
    compared(project_)


@pytest.fixture
def three(reviewers, monkeypatch):  # noqa: F811
    """Three inspections with a passed photo each, in the order in which the round comes to them."""
    api, _, base, project_ = reviewers
    for name in ("a.png", "b.png", "c.png"):
        run = upload(api, base, [name])
        decide(api, run, terminal(api, run), 1, "OK", 0, visibleMs=700).raise_for_status()
    # Whoever else would find the change: only the look is asked here.
    monkeypatch.setattr(carried, "unreadable_action", lambda db, pids: None)
    home = inspection.home(project_)
    runs = [entry.name for entry in os.scandir(home) if entry.name[0] != "." and (home / entry.name / "run.sqlite").is_file()]
    assert len(runs) == 3

    def verdicts():
        with ledger.connection(store.v2_dir(project_)) as db:
            return [json.loads(db.execute("select body from mes.decisions where id=?", (run + "-1",)).fetchone()[0])["verdict"]
                    for run in runs]

    assert verdicts() == ["합격"] * 3
    return SimpleNamespace(project=project_, home=home, runs=runs, verdicts=verdicts)


@pytest.mark.parametrize("settled", [0, 10 ** 18], ids=["known from now on", "changed just now"])
def test_the_round_comes_to_the_inspections_behind_a_healthy_one(three, monkeypatch, settled):
    monkeypatch.setattr(carried, "SETTLED_NS", settled)
    for run in three.runs[1:]:
        change_outside(three.home / run / "run.sqlite")
    one_round(three.project)
    assert three.verdicts() == ["합격", "재검", "재검"]
    assert not unstarted.step_failed(store.v2_dir(three.project), "Decision follow-up failed")


def test_a_fault_at_one_inspection_keeps_no_other_from_its_look_and_is_told_once(three, monkeypatch, caplog):
    first, _, last = three.runs
    change_outside(three.home / last / "run.sqlite")
    mark = carried._mark

    def fails(root, *given, **more):
        if root.name == first:
            raise ValueError("no such thing")
        return mark(root, *given, **more)

    told = lambda: [record.getMessage() for record in caplog.records if "could not be looked at" in record.getMessage()]  # noqa: E731
    with monkeypatch.context() as patch:
        patch.setattr(carried, "_mark", fails)
        for _ in range(3):
            one_round(three.project)
            assert three.verdicts() == ["합격", "합격", "재검"]
    assert len(told()) == 1 and first in told()[0]
    change_outside(three.home / first / "run.sqlite")
    one_round(three.project)   # the fault is gone, and the inspection was not taken for known
    assert three.verdicts() == ["재검", "합격", "재검"] and len(told()) == 1
