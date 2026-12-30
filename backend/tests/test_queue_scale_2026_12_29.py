"""The review list and the list of disagreements read what waits, not the ledger (``waiting_records``).

Counted are the steps SQLite takes, the statements and the photos read, never the seconds."""
import json
import os
import random
import sqlite3
import threading
from contextlib import closing
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records as ledger, held_now, inspection, line_flights, line_inference, operation_trends as trends
from backend.api.v2 import review_queue, store, waiting_records
from backend.tests.line_photos import damage, file_of
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_earlier_records_2026_12_24 import FILES, corpus, is_line, state_of
from backend.tests.test_line_originals import Line, fresh, team  # noqa: F401  (fixtures)
from backend.tests.test_v2_operation_trends import decided, line, seed

RUN = "a" * 32
NOW = "2026-12-01T00:00:00+00:00"


@pytest.fixture
def plant(server):  # noqa: F811
    _, project, directory, _ = seed(*server)
    with ledger.connection(directory) as db:   # the background filling of an empty ledger
        assert trends.prepare(db, budget=60) is None and trends._fill_lookup(db)
    return SimpleNamespace(project=project, directory=directory, api=server[1], base=f"/api/v2/projects/{project['id']}")


def write(plant, items):
    with ledger.connection(plant.directory) as db:
        for item in items:
            put(db, item)


def put(db, item):
    db.execute("insert or replace into mes.decisions values(?,?,?)", (item["decisionId"], item.get("time"), json.dumps(item)))
    trends.record(db, item)


def waits(n, **more):
    return dict(line(f"w{n:05d}", "재검", answerState="unconfirmed", when=NOW), **more)


def photo(n, verdict, history=(), **more):
    item = dict(decisionId=f"{RUN}-{n}", runId=RUN, rowId=n, source="run", time=NOW, project="p", modelId="active",
                name=f"{n}.png", verdict=verdict, modelVerdict="OK", humanVerdict=None, reasons=[], regions=[],
                overrideHistory=list(history), passBasis=dict(receivedAt=1.),
                intake=dict(modelId="active", input="run", driftSeen=dict(held=None, holds=0)))
    if history and "humanVerdict" not in more:
        item["humanVerdict"] = history[-1].get("decision")
    return dict(item, **more)


def said(n, decision, actor="first", revision=1, **more):
    return dict(event="decision", actor=actor, decision=decision, revision=revision, pid=n, at=NOW, previous=None, **more)


def agreement(n, decision="OK", who="second", revision=1):
    key = f"second/inspection/{RUN}-{n}/{revision}"
    return key, dict(id=key, item=key, kind="second", source="inspection", run=RUN, photoId=str(n), decision=decision,
                     firstReviewer="first", action="agree", who=who, verdict=decision, at="2026-12-02T00:00:00+00:00")


def files(plant, *numbers):
    root = inspection.home(plant.project) / RUN
    root.mkdir(parents=True, exist_ok=True)
    for n in numbers:
        (root / str(n)).touch()


def listed(plant, state=None, actor=None, **more):
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()), state=SimpleNamespace(**({"team_actor": actor} if actor else {})))
    return list(review_queue.entries(plant.project, {"photos": {}, **(state or {})}, request, **more))


@pytest.fixture
def steps(monkeypatch):
    """How many steps SQLite took on every connection opened from now on, in hundreds."""
    taken, connect = [0], sqlite3.connect

    def step():
        taken[0] += 1

    def counted(*args, **kwargs):
        db = connect(*args, **kwargs)
        db.set_progress_handler(step, 100)
        return db

    monkeypatch.setattr(sqlite3, "connect", counted)

    def measure(call):
        taken[0] = 0
        value = call()
        return taken[0], value
    return measure


# ------------------------------------------------------------------ the work

def decisions(first, last):
    """Records on which everything is said: lines a person passed or rejected, and photos of an inspection."""
    for n in range(first, last):
        yield decided(line(f"d{n:05d}", "합격", human="OK", when=NOW, answerState="unconfirmed")) if n % 2 else (
            photo(n, "불합격", [said(n, "NG")]))


@pytest.mark.parametrize("path", ["/review?kind=line&limit=21", "/review?kind=line&limit=21&offset=21", "/review?limit=21",
                                  "/review?kind=line&summary=true", "/review?summary=true&includeOtherProjects=true",
                                  "/review?kind=line&summary=true&focus=line/w00025", "/review/disagreements"])
def test_a_page_costs_the_same_whatever_was_decided_before(plant, steps, path):
    write(plant, [*(waits(n) for n in range(60)), *decisions(0, 200)])
    plant.api.get(plant.base + path)   # the first request of the application opens more than its page
    few, before = steps(lambda: plant.api.get(plant.base + path).json())
    write(plant, decisions(200, 3000))
    many, after = steps(lambda: plant.api.get(plant.base + path).json())
    assert after == before and (before["items"] or "disagreements" in path)
    # 2,800 more decisions are more than 1,000 when all is read. Today opens every project of this application, and each case
    # of this file leaves one: what those cost depends on the order of the cases, so only what the decisions add is held there.
    assert many - few < 300 and (many < 600 or "Other" in path), (few, many)


def test_what_the_watch_holds_costs_the_same_whatever_the_number_of_passes(plant, steps):
    """Nearly every page asks it. One record says for all whose photos came in alike, so it goes from one kind to the next;
    SQLite read and sorted every pass of the model for each step (19 s for a page over 1,000,000)."""
    passes = lambda first, last: (  # noqa: E731
        photo(n, "합격", intake=dict(modelId="active", input=f"folder:{n % 5}", driftSeen=dict(held=None, holds=0))) for n in range(first, last))
    asked = lambda: held_now.read(plant.project, store.metadata(plant.project)[0])  # noqa: E731
    write(plant, passes(0, 200))
    asked()
    few, before = steps(asked)
    write(plant, passes(200, 3000))
    many, after = steps(asked)
    assert before.ready and len(before.watch.said) == len(after.watch.said) == 5
    assert many < few * 1.5 + 20, (few, many)


@pytest.mark.usefixtures("opened_release")   # a pass by the model alone is a re-check while the release opens none
def test_a_search_of_the_rechecks_does_not_look_at_every_pass(plant, steps):
    """Few of many records are re-checks: they are named first. It looked through all of them from the newest back
    (3.6 s for 100,000)."""
    passes = lambda first, last: (photo(n, "합격") for n in range(first, last))  # noqa: E731
    search = lambda: plant.api.get(plant.base + "/decision-search", params=dict(verdict="재검")).raise_for_status().json()  # noqa: E731
    write(plant, [*passes(0, 200), photo(9001, "재검"), photo(9002, "합격", [said(9002, "OK")])])
    search()
    few, before = steps(search)
    write(plant, passes(200, 3000))
    many, after = steps(search)
    assert [item["decisionId"] for item in after["items"]] == [item["decisionId"] for item in before["items"]] == [f"{RUN}-9001"]
    assert (many - few) * 100 / 2800 < 20, (few, many)


@pytest.mark.usefixtures("opened_release")   # a pass by the model alone is a re-check while the release opens none
@pytest.mark.parametrize("some", range(9))
def test_a_search_of_the_rechecks_finds_them_all_however_many_there_are(plant, monkeypatch, some):
    """A record that two of the lists name counts once, so a list that was cut is never taken for a whole one."""
    monkeypatch.setattr(trends, "SOME", some)
    signed = [photo(n, "합격", [said(n, "OK")]) for n in range(4)]
    write(plant, [*signed, *(photo(n, "재검") for n in range(10, 13)), *(photo(n, "합격") for n in range(20, 40))])
    with store.transaction(plant.project) as state:
        state["secondCheckPercent"] = 100   # what a person passed waits for a second one
    found = plant.api.get(plant.base + "/decision-search", params=dict(verdict="재검")).raise_for_status().json()["items"]
    assert {item["decisionId"] for item in found} == {f"{RUN}-{n}" for n in (0, 1, 2, 3, 10, 11, 12)}


def test_a_claim_costs_the_same_whatever_was_decided_before(plant, steps):
    write(plant, [*(waits(n) for n in range(60)), *decisions(0, 200)])

    def claim(n):
        assert plant.api.post(plant.base + "/review/actions", json=dict(item=f"line/w{n:05d}", action="claim")).is_success

    claim(1)   # the first request of the application opens more
    few, _ = steps(lambda: claim(3))
    write(plant, decisions(200, 3000))
    many, _ = steps(lambda: claim(40))
    assert many < few * 1.5 + 20, (few, many)


def test_the_check_asks_nothing_more_of_what_two_people_agreed_on(plant, steps):
    files(plant, *range(1, 2000))
    state = dict(secondCheckPercent=100, reviewResults={})
    write(plant, [photo(n, "합격", [said(n, "OK")]) for n in range(1, 100)])
    state["reviewResults"].update(agreement(n) for n in range(1, 90))
    few, before = steps(lambda: listed(plant, state))
    write(plant, [photo(n, "합격", [said(n, "OK")]) for n in range(100, 1500)])
    state["reviewResults"].update(agreement(n) for n in range(100, 1500))
    many, after = steps(lambda: listed(plant, state))
    assert before == after and [item["photoId"] for item in after] == [str(n) for n in range(90, 100)]
    assert many - few < 1400, (few, many)   # a hundred steps for each answer (the state holds it), and its record is not read


def test_photos_that_are_gone_cost_no_statement_each(plant, monkeypatch):
    made, connect = [], sqlite3.connect

    def traced(*args, **kwargs):
        db = connect(*args, **kwargs)
        db.set_trace_callback(made.append)
        return db

    monkeypatch.setattr(sqlite3, "connect", traced)

    def ask(n):
        write(plant, [waits(i, fieldImageAvailable=True, photoHash=f"{i:064x}") for i in range(n)])
        made.clear()
        page = plant.api.get(plant.base + "/review?kind=line&limit=5").json()
        assert len(page["items"]) == 5 and all(item["photoUnreadable"] for item in page["items"])
        assert plant.api.get(plant.base + "/review?kind=line&summary=true").json()["counts"] == {"lineWithoutPhoto": n}
        return len(made)

    ask(5)   # the first request of the application opens more
    assert ask(10) == ask(200)


@pytest.fixture
def photographed(team, monkeypatch):  # noqa: F811
    from backend.api.v2 import line_originals

    line_ = Line(team, monkeypatch)
    sent = [line_.send(png(20 + n), partId=str(n)) for n in range(12)]
    assert line_originals.drain()
    line_inference._readable.clear()
    decoded, real = [], line_inference._photo_fault
    monkeypatch.setattr(line_inference, "_photo_fault", lambda data, digest: decoded.append(digest) or real(data, digest))
    return line_, sent, decoded


@pytest.mark.usefixtures("opened_release")
def test_after_a_start_only_the_photos_of_the_page_are_read(photographed):
    line_, sent, decoded = photographed
    get = lambda query: line_.api.get(line_.base + "/review?" + query).json()  # noqa: E731
    page = get("kind=line&limit=3")
    assert [item["id"] for item in page["items"]] == [f"line/{item['decisionId']}" for item in sent[:3]]
    assert len(decoded) == 3
    assert len(get("kind=line&limit=3&offset=6")["items"]) == 3 and len(decoded) == 6
    summary = get("summary=true&kind=line")
    assert summary["counts"] == {"line": 12} and summary["items"][0]["group"]["total"] == 12 and len(decoded) == 6
    focused = get(f"summary=true&kind=line&focus=line/{sent[10]['decisionId']}")
    assert focused["items"][0]["id"] == f"line/{sent[10]['decisionId']}" and len(decoded) == 7


@pytest.mark.usefixtures("opened_release")
def test_an_unreadable_photo_is_named_when_its_page_is_shown_and_no_record_is_lost(photographed):
    line_, sent, decoded = photographed
    with ledger.connection(store.v2_dir(line_.project)) as db:
        digests = {n: json.loads(db.execute("select body from mes.decisions where id=?", (sent[n]["decisionId"],)
                                            ).fetchone()[0])["photoHash"] for n in (0, 4)}
    for digest in digests.values():
        damage(line_.project, digest)
    pages = [line_.api.get(f"{line_.base}/review?kind=line&limit=5&offset={n}").json()["items"] for n in (0, 5, 10)]
    found = {item["id"]: item.get("photoUnreadable", False) for page in pages for item in page}
    assert sum(map(len, pages)) == len(found) == 12
    assert found == {f"line/{item['decisionId']}": n in digests for n, item in enumerate(sent)}
    assert [item.get("photoUnreadable", False) for item in pages[0]] == [False] * 3 + [True] * 2   # behind the others of its page
    # Today counts what the pages have found, and opens a photo that can be read.
    def summary():
        got = line_.api.get(line_.base + "/review?kind=line&summary=true").json()
        return got["counts"], [(item["id"], item.get("photoAvailable")) for item in got["items"]]

    first = [(f"line/{sent[1]['decisionId']}", None), (f"line/{sent[0]['decisionId']}", False)]
    assert summary() == ({"line": 10, "lineWithoutPhoto": 2}, first)
    again = [line_.api.get(f"{line_.base}/review?kind=line&limit=5&offset={n}").json()["items"] for n in (0, 5, 10)]
    assert again == pages   # and what was found moves no record between the pages
    line_inference._broken.clear()   # a start: the first photo is looked at again, the other one once its page is shown
    assert summary() == ({"line": 11, "lineWithoutPhoto": 1}, first)
    assert summary() == ({"line": 11, "lineWithoutPhoto": 1}, first)


@pytest.mark.usefixtures("opened_release")
def test_a_photo_that_is_put_back_is_looked_at_again(photographed):
    line_, sent, _ = photographed
    with ledger.connection(store.v2_dir(line_.project)) as db:
        digest = json.loads(db.execute("select body from mes.decisions where id=?", (sent[0]["decisionId"],)).fetchone()[0])["photoHash"]
    file = file_of(line_.project, digest)
    whole_file = file.read_bytes()
    damage(line_.project, digest)
    counts = lambda: line_.api.get(line_.base + "/review?kind=line&summary=true").json()["counts"]  # noqa: E731
    assert counts() == {"line": 11, "lineWithoutPhoto": 1}
    file.write_bytes(whole_file)
    assert counts() == {"line": 12}


# ------------------------------------------------------------------ the same photos

def whole(monkeypatch, call):
    """The list read from every record. What holds a pass (``held_now``) is asked as before: while the index is not whole all of
    the model's passes wait (test_sums_while_the_index_is_filled_2026_12_30.py)."""
    with monkeypatch.context() as slow:
        slow.setattr(held_now, "waiting_records", SimpleNamespace(**vars(waiting_records)))
        slow.setattr(waiting_records, "ready", lambda db: False)
        return call()


def kinds():
    """``{name: record}``: every kind that can wait, and the neighbour of each that does not."""
    unread = dict(event="nobody knows", actor="first", revision=1, pid=1, at=NOW)
    second = dict(state="pending", first="first", revision=1)
    return {
        "line re-check": waits(1), "line whose photo is kept": waits(2, fieldImageAvailable=True, photoHash="0" * 64),
        "line nobody can decide": line("w3", "재검"), "line that is decided": decided(line("w4", "합격", human="OK", answerState="unconfirmed")),
        "line pass that waits for a second person": dict(waits(5), lineSecondCheck=second, overrideHistory=[
            dict(actor="first", at=NOW, revision=1, decision="OK", previous=None)]),
        "line pass its history does not support": line("w6", "합격", human="OK", answerState="unconfirmed"),
        "line pass that is damaged": line("w7", "합격", answerState="unconfirmed", reasons=[False]),
        "line that was tried": line("w8", "재검", trial=True, answerState="unconfirmed"),
        "photo re-check": photo(1, "재검"), "photo passed": photo(2, "합격"), "photo rejected by one": photo(3, "불합격", [said(3, "NG")]),
        "photo passed by one": photo(4, "합격", [said(4, "OK")]), "photo agreed": photo(5, "합격", [said(5, "OK")]),
        "photo with an entry nobody can read": photo(6, "합격", [unread, said(6, "OK", revision=2)]),
        "photo somebody answered about": photo(7, "합격", [said(7, "OK")]),
        "photo passed after an undo": photo(8, "합격", [said(8, "OK", stands=True), dict(said(8, None, revision=2), event="undo")],
                                            humanVerdict="OK"),
        "photo settled": photo(9, "합격", [said(9, "NG"), dict(said(9, "OK", "manager", 2), event="settlement", reason="r")]),
        "photo whose own reject holds it": photo(10, "합격", [said(10, "OK")]),
        "photo that is damaged": photo(11, "합격", policy=dict(normalLabel=[1])),
        "photo with an odd sample": photo(12, "합격", fieldAssignment=[1]), "photo with a broken end": photo(13, "합격", ["x"], humanVerdict="OK"),
        "sorted photo": photo(14, "분류 · A", [said(14, "A")], sorting=True),
        "watched photo": dict(photo(15, "재검"), source="watch"),
        "photo of an earlier version": {key: value for key, value in photo(16, "재검").items() if key not in ("runId", "rowId")},
        "skipped photo": dict(photo(17, "건너뜀"), source="watch", reasons=["duplicate_content"]),
    }


def states():
    answered = dict([agreement(5), agreement(7)])
    answered[f"second/inspection/{RUN}-7/1"].update(action="disagree", verdict="NG")
    return [dict(secondCheckPercent=percent, reviewResults=results)
            for percent in (0, 100) for results in ({}, answered, {**answered, f"second/inspection/{RUN}-4/1": "damaged"})]


PEOPLE = [None, *(dict(username=name, administrator=True) for name in ("first", "second", "manager"))]


def compare(plant, monkeypatch, states):
    found = set()
    for state in states:
        for actor in PEOPLE:
            now = listed(plant, state, actor)
            assert now == whole(monkeypatch, lambda: listed(plant, state, actor))   # noqa: B023
            found |= {item["id"] for item in now}
        now = review_queue.open_differences(plant.project, state, set(), {(RUN, "3"): {}})
        assert now == whole(monkeypatch, lambda: review_queue.open_differences(plant.project, state, set(), {(RUN, "3"): {}}))   # noqa: B023
    return found


def stored(plant, identifier):
    with ledger.connection(plant.directory) as db:
        return db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0]


def ready(plant):
    with ledger.connection(plant.directory) as db:
        return waiting_records.ready(db)


@pytest.mark.usefixtures("opened_release")
def test_every_kind_that_waits_is_named(plant, monkeypatch):
    items = kinds()
    files(plant, *range(20))
    held = review_queue.held_now.Held()
    held.persons = {f"{RUN}-10": review_queue.held_now.Hold(review_queue.verdicts.DELETED_REJECT, frozenset({"first"}))}
    monkeypatch.setattr(review_queue.held_now, "read", lambda *_, **__: held)
    write(plant, items.values())
    assert ready(plant)
    found = compare(plant, monkeypatch, states())
    kept = lambda name: any(items[name]["decisionId"] in identifier for identifier in found)  # noqa: E731
    assert {name for name in items if not kept(name)} == {
        "line nobody can decide", "line that is decided", "photo passed", "skipped photo"}
    # With the check off nothing but the state names these two.
    mine = {item["photoId"]: item.get("reason") for item in listed(plant, states()[1], PEOPLE[1]) if item["kind"] == "inspection"}
    assert mine["10"] == review_queue.verdicts.DELETED_REJECT and "7" in {item.get("photoId") for item in listed(plant, states()[1], PEOPLE[2])}


def test_a_pass_held_after_a_restore_is_named_by_its_own_table(plant, monkeypatch):
    write(plant, [line("held", "합격", answerState="unconfirmed", when=NOW), line("free", "합격", answerState="unconfirmed")])
    with ledger.connection(plant.directory) as db:
        db.executemany("insert into mes.restored_records(id,said,held) values(?,'[]',?)", [("held", 1), ("free", 0)])
    assert compare(plant, monkeypatch, states()[:1]) == {"line/held"}
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.restored_records set held=0")
    assert compare(plant, monkeypatch, states()[:1]) == set()


def earlier():
    """The records of every earlier version, each under a number of its own, and the answers kept beside them."""
    n, answers = 0, {}
    for name in FILES:
        for saved in corpus(name):
            n += 1
            old, new = "0" * 31 + "1", f"{n:032x}"
            item = json.loads(json.dumps(saved["ledger"]).replace(old, "f" + new[1:]))
            answers.update(json.loads(json.dumps(state_of(saved)["reviewResults"]).replace(old, "f" + new[1:])))
            yield item, answers


@pytest.mark.usefixtures("opened_release")
def test_the_records_of_earlier_versions(plant, monkeypatch):
    rows = list(earlier())
    items, answers = [item for item, _ in rows], rows[-1][1]
    monkeypatch.setattr(store, "file_there", lambda path: True)
    with ledger.connection(plant.directory) as db:   # as a ledger that an earlier version filled
        db.execute("drop table mes.trend_waiting")
        db.execute("delete from mes.trend_lookup_fill")
        db.executemany("insert or replace into mes.decisions values(?,?,?)",
                       ((item["decisionId"], item.get("time"), json.dumps(item)) for item in items))
    ledger.forget(plant.directory)
    monkeypatch.setattr(trends, "FILL_CHUNK", 3000)
    everything = [dict(secondCheckPercent=percent, reviewResults=answers) for percent in (0, 100)]
    with ledger.connection(plant.directory) as db:
        db.execute("delete from mes.trend_ready")
        db.commit()
        assert trends.prepare(db, budget=120) is None
        before = [listed(plant, state, PEOPLE[1]) for state in everything]
        assert not waiting_records.ready(db) and not trends._fill_lookup(db)   # cut in the middle
        assert not waiting_records.ready(db)
    assert [listed(plant, state, PEOPLE[1]) for state in everything] == before
    with ledger.connection(plant.directory) as db:
        while not trends._fill_lookup(db):
            pass
        assert waiting_records.ready(db)
        filled = sorted(db.execute("select * from mes.trend_waiting"), key=str)
        waiting_records.mark(db, "1", ())
        assert sorted(db.execute("select * from mes.trend_waiting"), key=str) == filled
        assert 0 < len(filled) < len({item["decisionId"] for item in items})
    assert [listed(plant, state, PEOPLE[1]) for state in everything] == before and all(before)
    compare(plant, monkeypatch, everything)


@pytest.mark.usefixtures("opened_release")
def test_changes_past_the_index_are_seen_at_once(plant, monkeypatch):
    """A repair, an older version or another tool writes the ledger: the trigger names the record until it is read anew."""
    files(plant, *range(20))
    items = list(kinds().values())
    write(plant, items)
    rng = random.Random(29)
    with closing(sqlite3.connect(plant.directory / ledger.FILE)) as db, db:
        for item in items:
            other = rng.choice([one for one in items if one["source"] == item["source"]])
            db.execute("update decisions set body=? where id=?", (json.dumps(
                {**other, **{key: item[key] for key in ("decisionId", "runId", "rowId") if key in item}}), item["decisionId"]))
        db.execute("delete from decisions where id='w00001'")
        db.execute("update decisions set id='renamed' where id='w00002'")
    assert ready(plant)
    compare(plant, monkeypatch, states())
    with ledger.connection(plant.directory) as db:
        while not trends._fill_lookup(db):
            pass
        assert not trends._dirty_lookup(db)
    found = compare(plant, monkeypatch, states())
    assert "line/w00001" not in found and "line/w00002" not in found


def test_another_version_of_the_index_is_not_believed(plant, monkeypatch):
    write(plant, [waits(1)])
    with ledger.connection(plant.directory) as db:
        assert waiting_records.ready(db)
        db.execute("delete from mes.trend_waiting")   # what a filling that was cut leaves
        db.execute("update mes.trend_lookup_fill set done=0,last=0")
    assert [item["id"] for item in listed(plant)] == ["line/w00001"]
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.trend_lookup_fill set done=1,id=id-1")
    assert [item["id"] for item in listed(plant)] == ["line/w00001"]
    ledger.forget(plant.directory)
    with ledger.connection(plant.directory) as db:   # opened by this version again
        assert db.execute("select id,done from mes.trend_lookup_fill").fetchall() == [(trends.LOOKUP_REVISION, 0)]


def test_a_record_that_is_no_json_stops_no_filling_and_no_list_of_disagreements(plant, monkeypatch):
    differ = [dict(actor=actor, at=NOW, revision=n, decision=said, previous=None, **more) for n, (actor, said, more) in enumerate(
        [("first", "NG", {}), ("second", None, dict(event="disagreement", opinion="OK", act=dict(
            kind="disagree", target=1, verdict="NG", via="decide")))], 1)]
    write(plant, [waits(1), dict(line("d1", "재검", when=NOW, answerState="unconfirmed"), overrideHistory=differ)])

    def ask(call):
        try:
            return call()
        except sqlite3.OperationalError as exc:
            return str(exc)

    lists = [lambda: [item["id"] for item in listed(plant)],
             lambda: [row["item"] for row in review_queue.open_differences(plant.project, {}, set(), {})[0]]]
    assert [ask(call) for call in lists] == [["line/d1", "line/w00001"], ["d1"]]
    with closing(sqlite3.connect(":memory:")) as db:   # a damaged file: the ledger's other indexes refuse such a row
        ledger.record_recovery.as_text(db, plant.directory)
        db.execute("attach database ? as mes", (str(plant.directory / ledger.FILE),))
        for name, in db.execute("""select name from mes.sqlite_master where type='index' and tbl_name='decisions'
                                   and sql like '%json%' and sql not like '%json_valid%'""").fetchall():
            db.execute(f"drop index mes.{name}")
        db.execute("insert into mes.decisions values('broken',?,'{')", (NOW,))
        db.commit()
        for _ in range(2):   # as it was written, and once the filling has looked at it
            found = [ask(call) for call in lists]
            assert found == [whole(monkeypatch, lambda: ask(call)) for call in lists]   # noqa: B023
            assert found[1] == ["d1"]
            while not trends._fill_lookup(db):
                pass
        assert db.execute("select kind from mes.trend_waiting where id='broken'").fetchone() == (waiting_records.UNREAD,)


@pytest.mark.parametrize("verdict", ["재검", "합격"])
def test_a_record_that_is_json_to_sqlite_and_no_utf_8_is_named_by_both_lists(plant, monkeypatch, verdict):
    """SQLite reads such a body, and Python refuses it with the whole answer when it gets the text and not its bytes."""
    differ = [dict(actor=actor, at=NOW, revision=n, decision=said, previous=None, **more) for n, (actor, said, more) in enumerate(
        [("first", "NG", {}), ("second", None, dict(event="disagreement", opinion="OK", act=dict(
            kind="disagree", target=1, verdict="NG", via="decide")))], 1)]
    broken = dict(line("broken", verdict, when=NOW, answerState="unconfirmed"), name="@@", overrideHistory=differ,
                  humanVerdict="OK" if verdict == "합격" else None)
    shot = photo(1, verdict, [said(1, "OK")] if verdict == "합격" else [], name="@@")
    files(plant, 1)
    write(plant, [waits(1), dict(broken, decisionId="d1", name="whole", verdict="재검", humanVerdict=None), broken, shot])
    file = plant.directory / ledger.FILE
    with closing(sqlite3.connect(file)) as db, db:
        for item in (broken, shot):
            db.execute("update decisions set body=cast(? as text) where id=?",
                       (json.dumps(item, ensure_ascii=False).encode().replace(b"@@", b"\xff\xfe"), item["decisionId"]))
        assert db.execute("select count(*) from decisions where json_valid(body)").fetchone() == (4,)
    names = {"line/w00001", "line/d1", "line/broken", f"inspection/{RUN}-1"}
    lists = [lambda: [item["id"] for item in listed(plant, dict(secondCheckPercent=100))],
             lambda: [row["item"] for row in review_queue.open_differences(plant.project, {}, set(), {})[0]]]
    for _ in range(2):   # as it was written, and once the filling has looked at it
        assert ready(plant)
        found = [call() for call in lists]
        assert found == [whole(monkeypatch, call) for call in lists]
        assert set(found[0]) == names and found[1] == ["d1"]
        with ledger.connection(plant.directory) as db:
            while not trends._fill_lookup(db):
                pass
            assert not trends._dirty_lookup(db)
    ledger.record_recovery.no_text(plant.directory)   # what the other lists met before
    ledger.record_recovery._no_text.pop(str(plant.directory), None)
    lists[1]()
    assert ledger.record_recovery.no_text(plant.directory)   # so the project is compared again, which puts it aside
    ledger.forget(plant.directory)
    assert ledger.record_recovery.set_aside(plant.directory, ledger.FILE, inspection.home(plant.project), plant.project["id"]) == 2
    assert ready(plant)
    # The reject that the trends still know of stands from then on (``line_record``), and nothing waits.
    stands = json.loads(stored(plant, "broken"))["humanVerdict"] == "NG"
    assert stands == (verdict == "재검") and set(lists[0]()) == names - ({"line/broken"} if stands else set())
    assert [call() for call in lists] == [whole(monkeypatch, call) for call in lists]


def test_a_group_counts_and_opens_only_photos_whose_file_is_there(plant, monkeypatch):
    """One row stands for all the passes of an inspection that are held together."""
    files(plant, *range(1, 13))
    root = inspection.home(plant.project) / RUN
    write(plant, [photo(n, "합격") for n in range(1, 13)])
    assert ready(plant)
    with ledger.connection(plant.directory) as db:
        db.execute("insert into mes.unlinked_words values(?,?,?,?,?,?)", ("f" * 32 + "-1", "f" * 32, 1, "other.png", "picture", NOW))
    group = lambda: [(row["id"], row.get("stands", 1)) for row in listed(plant, held="grouped")]  # noqa: E731
    assert group() == [(f"inspection/{RUN}-1", 12)]
    for gone, left in (((1, 5), (f"inspection/{RUN}-10", 10)), ((12,), (f"inspection/{RUN}-10", 9)),
                       (range(2, 12), None)):
        for n in gone:
            (root / str(n)).unlink(missing_ok=True)
        assert group() == ([left] if left else []) and len(listed(plant)) == (left[1] if left else 0), gone
    files(plant, *range(1, 13))
    os.utime(root, (1, 1))   # nothing changed it for a while: it is listed once
    asked, real = [], os.listdir
    monkeypatch.setattr(held_now.os, "listdir", lambda path: asked.append(path) or real(path))
    assert [group(), group()] == [[(f"inspection/{RUN}-1", 12)]] * 2 and asked == [root]
    (root / "3").unlink()
    assert group() == [(f"inspection/{RUN}-1", 11)] and len(asked) == 2


def test_the_filling_lets_go_of_the_ledger_after_a_time_and_not_after_a_number_of_records(plant, monkeypatch):
    write(plant, decisions(0, 450))
    clock = [0.0]
    monkeypatch.setattr(trends, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda seconds: None))
    real = trends._lookup, trends._reconcile
    monkeypatch.setattr(trends, "_lookup", lambda *a, **k: (clock.__setitem__(0, clock[0] + .0015), real[0](*a, **k)))
    monkeypatch.setattr(trends, "_reconcile", lambda *a, **k: (clock.__setitem__(0, clock[0] + .0015), real[1](*a, **k)))
    with ledger.connection(plant.directory) as db:
        for restart, turn, done in [
                ("update mes.trend_lookup_fill set last=0,done=0", lambda: trends._fill_lookup(db), True),
                ("update mes.decisions set at=at", lambda: trends._fill_lookup(db), True),
                ("delete from mes.trend_ready", lambda: trends.prepare(db, budget=0), None)]:
            db.execute(restart)
            db.commit()
            holds = []
            while not holds or end != done:
                before, end = clock[0], turn()
                assert not db.in_transaction
                holds.append(clock[0] - before)
            assert len(holds) > 2 and max(holds) <= max(trends.FILL_HOLD, trends.FILL_STEP * .0031), holds
        assert waiting_records.ready(db)


def test_a_request_that_has_the_project_puts_the_filling_off_for_a_moment_only(plant, monkeypatch):
    folder, tried, waited = plant.directory.parent, [], []

    def step(one, stop, finished):
        if one == folder:
            tried.append(one)
            if len(tried) == 4:
                stop.set()
            return real(one, stop, finished)

    real, ended = trends._fill_step, threading.Event()
    stop = SimpleNamespace(set=ended.set, is_set=ended.is_set, wait=lambda seconds: waited.append(seconds))
    monkeypatch.setattr(trends, "_fill_step", step)
    app = SimpleNamespace(state=SimpleNamespace(project_dir=folder.parent, inspection_shutdown=stop))
    with store.project_lock(plant.project):
        worker = trends.start_filling(app)
        worker.join(30)
    assert not worker.is_alive() and len(tried) == 4 and set(waited) == {trends.FILL_PAUSE}


def test_the_filling_waits_for_a_line_that_waits_for_its_answer_and_not_for_ever(monkeypatch):
    clock, seen = [0.0], []
    monkeypatch.setattr(trends, "time", SimpleNamespace(monotonic=lambda: clock[0]))

    def wait(seconds):
        clock[0] += seconds
        seen.append(line_flights.any_request())

    trends._give_way(SimpleNamespace(wait=wait))
    assert clock == [0] and not seen
    with line_flights.request("one"):
        trends._give_way(SimpleNamespace(wait=wait))
    assert trends.FILL_GIVES_WAY <= clock[0] < trends.FILL_GIVES_WAY + .05 and all(seen)
    flight, before = line_flights.request("one"), clock[0]
    flight.__enter__()
    trends._give_way(SimpleNamespace(wait=lambda seconds: (wait(seconds), flight.__exit__(None, None, None))[0]))
    assert clock[0] - before < .05 and not line_flights.any_request()


def test_a_decision_stored_while_the_page_is_made_leaves_no_gap(plant, monkeypatch):
    write(plant, [waits(n) for n in range(5)])
    real, asked = review_queue._line_records, []

    def meanwhile(db, heads):
        if not asked:
            write(plant, [decided(line("w00001", "불합격", human="NG", when=NOW, answerState="unconfirmed"))])
        asked.append(len(heads))
        return real(db, heads)

    monkeypatch.setattr(review_queue, "_line_records", meanwhile)
    page = plant.api.get(plant.base + "/review?kind=line&limit=3").json()["items"]
    assert [item["id"] for item in page] == ["line/w00000", "line/w00002", "line/w00003"] and asked == [3, 3]


def test_the_page_behind_the_line_records_goes_on_with_the_photos(plant):
    files(plant, *range(5))
    write(plant, [*(waits(n) for n in range(3)), *(photo(n, "재검") for n in range(4))])
    everything = plant.api.get(plant.base + "/review").json()["items"]
    assert [item["kind"] for item in everything] == ["line"] * 3 + ["inspection"] * 4
    for limit in (1, 2, 3, 5):
        pages = [plant.api.get(f"{plant.base}/review?limit={limit}&offset={n}").json()["items"] for n in range(0, 8, limit)]
        assert [item for page in pages for item in page] == everything


@pytest.mark.parametrize("check, answered", [(100, True), (100, False), (0, False)],
                         ids=["check on", "nobody answered yet", "check off"])
def test_the_passes_without_a_doubt_are_not_read_to_find_the_one_with(plant, monkeypatch, check, answered):
    """S100 on the operation status: every 30 seconds, of a ledger with every pass people ever gave."""
    write(plant, [*(photo(n, "합격", [said(n, "OK")]) for n in range(1, 1000)),
                  photo(1000, "합격", [said(1000, "OK"), 5], humanVerdict="OK")])
    state = dict(secondCheckPercent=check, photos={}, reviewResults=dict(agreement(n) for n in range(1, 1000)) if answered else {})
    read, readable = [], ledger.record_recovery.readable
    monkeypatch.setattr(ledger.record_recovery, "readable", lambda body: read.append(body) or readable(body))
    found = ledger.unmatched_passes(plant.project, state)
    assert found["count"] == 1 and found["items"][0]["decisionId"] == f"{RUN}-1000" and len(read) == 1, (found, len(read))
    with ledger.connection(plant.directory) as db:   # an index that is still being made says nothing
        db.execute("update mes.trend_lookup_fill set done=0")
    assert ledger.unmatched_passes(plant.project, state) is None


@pytest.mark.parametrize("last", [dict(actor=""), dict(actor=None), dict(at=""), dict(at=None), dict(revision=0), dict(pid=7),
                                  dict(revision="1"), dict(decision="NG"), dict(event="undo"), dict(event="something")],
                         ids=lambda last: "-".join(f"{key} {value}" for key, value in last.items()))
def test_a_pass_whose_entry_is_not_whole_is_found_although_nobody_answered(plant, last):
    """What the index leaves out is what the record itself says only waits: both ask the same of every such entry."""
    row = photo(12, "합격", [dict(said(12, "OK"), **last)], humanVerdict="OK")
    write(plant, [photo(11, "합격", [said(11, "OK")]), row])
    state = dict(secondCheckPercent=100, photos={}, reviewResults={})
    found = ledger.unmatched_passes(plant.project, state)
    assert ledger.unmatched(row, state)
    assert found and [item["decisionId"] for item in found["items"]] == [f"{RUN}-12"]


def test_shipped_release_counts_the_tail_in_arrival_order(plant):  # noqa: F811
    files(plant, 1, 2, 3)
    write(plant, [photo(1, "합격"), photo(2, "OK", time="2026-12-02T00:00:00+00:00"), photo(3, "REVIEW")])
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.decisions set at=at where id=?", (f"{RUN}-2",))
    page = plant.api.get(plant.base + "/review").raise_for_status().json()
    summary = plant.api.get(plant.base + "/review", params=dict(summary=True)).raise_for_status().json()
    assert [row["photoId"] for row in page["items"]] == ["3", "1", "2"]
    assert page["counts"] == summary["counts"] == {"inspection": 3}
