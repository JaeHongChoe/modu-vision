"""Crosscheck of backend/api/v2/held_now.py after hand-join a5e5fa79b4 and merge e290be8475.

Verification only: no product files are modified.
Cases that demonstrate a finding that is still open carry ``xfail(strict=True)`` with the finding number;
cases that confirm expected behavior pass.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import closing

import pytest

from backend import release_gate
from backend.api.v2 import (
    decision_records as ledger,
    drift_watch,
    held_now,
    inspection,
    operation_trends as trends,
    review_claims,
    review_queue,
    store,
    verdicts,
    waiting_records,
)
from backend.tests.test_v2_operation_trends import at
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_lock_order_2026_12_29 import (  # noqa: F401  (helpers & fixtures)
    goodbad,
    stand_in,
    stored_evaluation_pass,
    terminal,
    upload,
)
from backend.tests.test_queue_scale_2026_12_29 import (  # noqa: F401  (helpers & fixtures)
    RUN,
    files,
    listed,
    photo,
    plant,
    put,
    ready,
    said,
    write,
)


class Finding(AssertionError):
    """Only a discrepancy at the named observation can be an expected failure."""


def compare(actual, expected):
    if actual != expected:
        raise Finding(f"{actual!r} != {expected!r}")


def _reject(db, other, pixels):
    put(db, dict(photo(1, "불합격", [said(1, "NG")], pixels=pixels), decisionId=f"{other}-1", runId=other))
    db.execute("""insert into mes.photo_decisions(run,pid,pixels,name,decision,seq,trial,sorting,fingerprint)
                  values(?,1,?,'1.png','NG',1,0,0,null)""", (other, pixels))


def _daily(plant):
    result = plant.api.get(
        plant.base + "/decision-summary",
        params=dict(start="2026-11-30T15:00:00Z", end="2026-12-01T15:00:00Z"),
    ).raise_for_status().json()
    assert result["uncounted"] == 0
    return result["passed"], result["failed"], result["waiting"]


def _plan(db, sql, args=()):
    return [row[3] for row in db.execute("EXPLAIN QUERY PLAN " + sql, args)]


# ------------------------------------------------------------------ Part A: hand-join & merge e290be8475


# Form changed on 2026-12-30 by the coordinator's ruling: stops.ledger is the ledger as the caller's connection read it, no more the connection itself; asked is that the watch opens no second connection, neither in the reading nor after it.
def test_a_hand_join_keeps_snapshot_transaction_and_grouped_reject_priority(plant, monkeypatch):  # noqa: F811
    """Confirm hand-join a5e5fa79b4 keeps single-snapshot read, ledger attachment during watch check,
    rollback of its own transaction, and grouped reject-elsewhere priority."""
    other = "b" * 32
    files(plant, 1, 2)
    pix = "ab" * 32
    write(plant, [
        photo(1, "합격", pixels=pix),
        photo(2, "합격", pixels="cd" * 32),
    ])
    with ledger.connection(plant.directory) as db:
        _reject(db, other, pix)
        db.commit()
    assert ready(plant)
    saw_ledger = []
    real_state = drift_watch.ledger_state

    def spy_state(directory, book=None):
        saw_ledger.append((book is not None, db.in_transaction))   # without a book it opens a connection of its own
        return real_state(directory, book)

    monkeypatch.setattr(drift_watch, "ledger_state", spy_state)
    with ledger.connection(plant.directory) as db:
        held = held_now.read(plant.project, store.metadata(plant.project)[0], ledger=db)
        assert not db.in_transaction
        assert set(saw_ledger) == {(True, True)}
        saw_ledger.clear()
        held.photo(f"{RUN}-1", "active", True, photo(1, "합격")["intake"] | dict(input="folder:later"))   # an arrival the reading did not meet
        assert all(book for book, _ in saw_ledger), "the watch opened a second connection after the reading"
        saw_ledger.clear()
        assert held.release == release_gate.AUTOMATIC_PASS_CODE
        assert f"{RUN}-1" in held.rejected
        db.execute("begin")
        held_now.read(plant.project, store.metadata(plant.project)[0], ledger=db)
        assert db.in_transaction and set(saw_ledger) == {(True, True)}
        db.rollback()
        grouped = list(held_now.waiting_models(plant.project, held, grouped=True))
    assert len(grouped) == 1
    shown, reason, number = grouped[0]
    assert shown == f"{RUN}-1" and number == 2 and reason == verdicts.CONFLICT


@pytest.mark.xfail(strict=True, raises=Finding, reason="H7: e290be8475 omits index hints for shipped release and report_access")
def test_h7_model_without_whole_scans_every_pass_under_release_and_report_access(plant, monkeypatch):  # noqa: F811
    """Under the shipped release, waiting_models(grouped=False) sorts all model passes using
    trend_waiting_kind instead of trend_waiting_oldest, and report_access lacks whole=True."""
    write(plant, [photo(1, "합격")])
    assert ready(plant)
    state = store.metadata(plant.project)[0]
    held = held_now.read(plant.project, state)
    assert held.release == release_gate.AUTOMATIC_PASS_CODE
    with ledger.connection(plant.directory) as db:
        assert held_now.bases(db, "active")
        query, args = held.model("(w.at,w.id)>(?,?)", ("", ""))
        release_plan = _plan(db, f"{query} order by w.at,w.id limit {held_now.TAIL}", args)
        rep_query, rep_args = held.model(
            "w.basis in (select value from json_each(?)) and (? is null or substr(w.at,1,19)<=?)",
            (json.dumps(held_now.bases(db, "active")), None, None),
        )
        rep_plan = _plan(db, rep_query, rep_args)
    if ("TEMP B-TREE" in " ".join(release_plan) or "trend_waiting_model" not in " ".join(rep_plan)):
        raise Finding((release_plan, rep_plan))


def test_h8_watch_opens_second_connection_when_not_ready(plant, monkeypatch):  # noqa: F811
    """When waiting_records.ready is False, Held.__init__ still clears stops.ledger=None before
    held.record()/photo() ask drift_watch."""
    write(plant, [photo(1, "합격")])
    seen_ledgers = []
    original_ledger = drift_watch.ledger_state

    def observe(directory, db=None):
        seen_ledgers.append(db)
        return original_ledger(directory, db)

    with ledger.connection(plant.directory) as db:
        db.execute("update mes.trend_lookup_fill set done=0")
        db.commit()
    assert not ready(plant)
    from backend.tests.drift_seed import confirm_inputs

    confirm_inputs(store.metadata(plant.project)[0], "active", drift_watch.RUN)
    monkeypatch.setattr(drift_watch, "ledger_state", observe)
    before = store.metadata(plant.project)[0]
    assert isinstance(before, store.State) and before.directory == plant.directory
    with ledger.connection(plant.directory) as db:
        db.execute("begin")
        held = held_now.read(plant.project, before, ledger=db)
        assert db.in_transaction and not held.ready
        held.photo(f"{RUN}-1", "active", True, dict(modelId="active", input="run", driftSeen=dict(held=None, holds=0)))
    assert seen_ledgers
    compare(all(book is db for book in seen_ledgers), True)


@pytest.mark.xfail(strict=True, raises=Finding, reason="H8: read_after loses the directory on a revision change")
def test_h8_refresh_preserves_watch_confirmation(plant):
    from backend.tests.drift_seed import confirm_inputs

    before = store.metadata(plant.project)[0]
    confirm_inputs(before, "active", drift_watch.RUN)
    assert drift_watch.unwatched(before, "active", drift_watch.RUN) is None
    with store.transaction(plant.project) as state:
        state["secondCheckPercent"] = 100
    after = review_claims.read_after(plant.project, before)
    assert after is not before and after["secondCheckPercent"] == 100
    fresh = store.metadata(plant.project)[0]
    assert drift_watch.unwatched(fresh, "active", drift_watch.RUN) is None
    compare((getattr(after, "directory", None) == plant.directory, drift_watch.unwatched(after, "active", drift_watch.RUN)),
            (True, None))


# ------------------------------------------------------------------ Part B: transaction controls and divergent verdict exits


def test_b_single_transaction_callers_hold_model_passes_across_all_four_conditions(plant, monkeypatch):  # noqa: F811
    """When trend_waiting is ready and dirty<=2000, single-transaction callers (operation_trends,
    decision-search) hold model passes under release, unlinked (with exempt), drift hold, and
    reject-elsewhere."""
    other = "b" * 32
    pix_rej = "11" * 32
    write(plant, [
        photo(1, "합격", pixels=pix_rej, time=at()),
        photo(2, "합격", pixels="22" * 32, time=at()),
    ])
    with ledger.connection(plant.directory) as db:
        _reject(db, other, pix_rej)
        db.commit()
    assert ready(plant)

    def trends_passed():
        return plant.api.get(plant.base + "/operation-trends", params=dict(days=60)).raise_for_status().json()["totals"]["passed"]

    def search_ids(verdict):
        return {
            row["decisionId"]
            for row in plant.api.get(plant.base + "/decision-search", params=dict(verdict=verdict)).raise_for_status().json()["items"]
        }

    # 1. Shipped release holds both model passes.
    assert trends_passed() == 0
    assert search_ids("합격") == set()
    assert {f"{RUN}-1", f"{RUN}-2"} <= search_ids("재검")

    # 2. Opened release + reject elsewhere holds RUN-1, releases RUN-2.
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)
    assert trends_passed() == 1
    assert search_ids("합격") == {f"{RUN}-2"}
    assert f"{RUN}-1" in search_ids("재검")

    # 3. Opened release + unlinked_words (exempt RUN-2) holds RUN-1 and leaves RUN-2.
    with ledger.connection(plant.directory) as db:
        db.execute("insert into mes.unlinked_words values(?,?,?,?,?,?)", (f"{RUN}-2", RUN, 2, "2.png", "picture", at()))
        db.commit()
    held_unlinked = held_now.read(plant.project, store.metadata(plant.project)[0])
    assert held_unlinked.unlinked and held_unlinked.exempt == f"{RUN}-2"
    assert held_unlinked.record(photo(1, "합격")) == ledger.record_recovery.UNLINKED
    assert held_unlinked.record(photo(2, "합격")) is None
    assert trends_passed() == 1
    assert search_ids("합격") == {f"{RUN}-2"}

    # 4. Opened release + drift hold holds both (even the exempt photo for unlinked_words).
    with ledger.connection(plant.directory) as db:
        db.execute("delete from mes.unlinked_words")
        db.commit()
    with store.transaction(plant.project) as state:
        drift_watch.place(state, "active")
    assert trends_passed() == 0
    assert search_ids("합격") == set()
    assert {f"{RUN}-1", f"{RUN}-2"} <= search_ids("재검")


# Expectation changed on 2026-12-30 by the coordinator's ruling: held.ready is no longer demanded, because an index with this many records past it does not count as whole any more; what the exits count stays the question.
def test_h1_dirty_rows_past_unindexed_cap_count_as_passed_under_shipped_release(plant):  # noqa: F811
    """When >2000 ledger rows are dirty=1 (while waiting_records.ready stays True), held model passes
    past UNINDEXED are dropped from both Held.rejected and Held.model() even in the shipped release."""
    total = held_now.UNINDEXED + 5
    write(plant, [photo(n, "합격", time=at()) for n in range(1, total + 1)])
    assert ready(plant)
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.decisions set at=at")
        db.commit()
        assert db.execute("select count(*) from mes.trend_lookup where dirty=1").fetchone()[0] == total
        assert waiting_records.ready(db)
    held = held_now.read(plant.project, store.metadata(plant.project)[0])
    assert held.release == release_gate.AUTOMATIC_PASS_CODE
    got_trends = plant.api.get(plant.base + "/operation-trends", params=dict(days=60)).raise_for_status().json()
    got_search = plant.api.get(plant.base + "/decision-search", params=dict(verdict="합격", limit=10)).raise_for_status().json()
    compare((got_trends["totals"]["passed"], len(got_search["items"]), len(held.of(RUN))), (0, 0, total))


def test_h2_project_without_ledger_file_counts_earlier_model_pass_as_ok(server, monkeypatch):  # noqa: F811
    """Remove the synthetic ledger after creating a formerly automatic pass. Check both status and HTTP."""
    from backend.tests import test_crosscheck_verdict as stand

    app, api = server
    _, base, project = goodbad(app, api, "원장 없음")
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)
    monkeypatch.setitem(stand._STORED_EVALUATION_PASSES, "on", True)
    stand_in(monkeypatch, stand.model_pass)
    run = upload(api, base, ["part.png"])
    assert terminal(api, run)["counts"].get("OK") == 1
    root = inspection.home(project) / run.rsplit("/", 1)[1]
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    directory = store.v2_dir(project)
    for name in (ledger.FILE, f"{ledger.FILE}-wal", f"{ledger.FILE}-shm", "line-ledger.json"):
        (directory / name).unlink(missing_ok=True)
    ledger.forget(directory)
    state = store.metadata(project)[0]
    held = held_now.read(project, state)
    status = inspection.status(root, project=project, check_state=state)
    public = api.get(run)
    assert public.status_code in (200, 409, 503)
    shown = public.json()["counts"].get("OK", 0) if public.status_code == 200 else None
    if status["counts"].get("OK", 0) or shown:
        raise Finding((held.release, status["counts"].get("OK", 0), public.status_code, shown))


def test_h3_while_index_not_ready_rejected_picture_model_pass_counts_as_pass(plant, monkeypatch, opened_release):  # noqa: F811
    """When trend_waiting is not ready yet, Held._by_picture leaves self.rejected empty, so
    decision_summary counts a model pass on a picture rejected elsewhere as passed."""
    other = "b" * 32
    pix = "33" * 32
    write(plant, [
        photo(1, "합격", pixels=pix),
    ])
    with ledger.connection(plant.directory) as db:
        _reject(db, other, pix)
        db.commit()
    assert ready(plant) and _daily(plant) == (0, 1, 1)
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.trend_lookup_fill set done=0")
        db.commit()
    assert not ready(plant)
    held = held_now.read(plant.project, store.metadata(plant.project)[0])
    reason = held.record(photo(1, "합격", pixels=pix))
    result = _daily(plant)
    assert not ready(plant)
    if reason is None or result != (0, 1, 1):
        raise Finding((reason, result))


def test_h3_closed_release_while_lookup_is_filling(plant):
    """The trend facts are complete. The background lookup has not reached this pass yet."""
    files(plant, 1)
    write(plant, [photo(1, "합격", time=at())])
    state = store.metadata(plant.project)[0]

    def exits():
        held = held_now.read(plant.project, state)
        assert held.record(photo(1, "합격")) == release_gate.AUTOMATIC_PASS_CODE
        result = plant.api.get(plant.base + "/operation-trends", params={"days": 60}).raise_for_status().json()
        search = plant.api.get(plant.base + "/decision-search", params={"verdict": "합격"}).raise_for_status().json()
        assert result["totals"]["total"] == 1
        return (result["totals"]["passed"], len(search["items"]), len(held.of(RUN)), len(listed(plant, state)))

    assert ready(plant) and exits() == (0, 0, 1, 1)
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.trend_lookup_fill set done=0,last=0")
        db.execute("delete from mes.trend_waiting")
        db.commit()
    assert not ready(plant)
    during = exits()
    assert not ready(plant)
    with ledger.connection(plant.directory) as db:
        assert trends._fill_lookup(db)
    assert exits() == (0, 0, 1, 1)
    compare(during, (0, 0, 1, 1))


# Form changed on 2026-12-30 by the coordinator's ruling: the reject is stored by a person beside the summary, who waits for the ledger; both readings are one transaction now, so a write inside it that nobody waits for ends in a locked ledger.
@pytest.mark.parametrize("first", ["model", "person"])
def test_h4_hold_written_after_held_now_read_rollback_counts_as_pass_in_summary(plant, monkeypatch, first):
    """Force a committed change between the summary's two reads. Either complete snapshot is valid."""
    other = "b" * 32
    pix = "44" * 32
    if first == "model":
        monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)
        write(plant, [photo(1, "합격", pixels=pix)])
    else:
        assert not release_gate.automatic_pass()
        with ledger.connection(plant.directory) as db:
            put(db, photo(1, "합격", [said(1, "OK", actor="other")], pixels=pix))
            db.execute("""insert into mes.photo_decisions(run,pid,pixels,name,decision,seq,trial,sorting,fingerprint)
                          values(?,1,?,'1.png','OK',1,0,0,null)""", (RUN, pix))
            db.commit()
    assert ready(plant)
    before = _daily(plant)
    assert before == (1, 0, 0)
    real_read = held_now.read
    injected, people = [], []

    def reject():
        with ledger.connection(plant.directory) as writer:
            _reject(writer, other, pix)
            writer.commit()
        injected.append(True)

    def read_then_reject(project, state, **kwargs):
        found = real_read(project, state, **kwargs)
        if not people:
            people.append(threading.Thread(target=reject))
            people[0].start()
            people[0].join(2)   # stored now, or after the summary has read all of it
        return found

    with monkeypatch.context() as race:
        race.setattr(held_now, "read", read_then_reject)
        mixed = _daily(plant)
    people[0].join()
    after = _daily(plant)
    assert injected == [True] and after == (0, 1, 1)
    if mixed not in (before, after):
        raise Finding((before, mixed, after))


# ------------------------------------------------------------------ Part C: named index trend_waiting_model


def test_c_missing_named_index_raw_preview_today_and_writer(plant):  # noqa: F811
    """Read-only raw, private preview and the normal request need not see the same schema."""
    files(plant, 1)
    write(plant, [photo(1, "합격")])
    assert ready(plant)
    with closing(sqlite3.connect(plant.directory / ledger.FILE)) as raw, raw:
        raw.execute("drop index trend_waiting_model")
    ledger.forget(plant.directory)
    state = store.metadata(plant.project)[0]
    with review_queue._ledger(plant.project) as raw_db, pytest.raises(sqlite3.OperationalError, match="trend_waiting_model"):
        held_now.read(plant.project, state, ledger=raw_db)
    with ledger.preview_connection(plant.directory) as preview_db:
        assert preview_db.execute(
            "select 1 from mes.sqlite_master where type='index' and name='trend_waiting_model'"
        ).fetchone()
    with review_queue._ledger(plant.project) as raw_db:
        assert not raw_db.execute("select 1 from mes.sqlite_master where name='trend_waiting_model'").fetchone()
    today = plant.api.get(plant.base + "/review?summary=true&includeOtherProjects=true").raise_for_status().json()
    with review_queue._ledger(plant.project) as raw_db:
        rebuilt = raw_db.execute("select 1 from mes.sqlite_master where name='trend_waiting_model'").fetchone()
    assert rebuilt and plant.project["id"] not in today["unavailable"], today
    assert any(item["id"] == f"inspection/{RUN}-1" for item in today["items"]), today
    with closing(sqlite3.connect(plant.directory / ledger.FILE)) as raw, raw:
        raw.execute("drop index trend_waiting_model")
    ledger.forget(plant.directory)
    with ledger.connection(plant.directory) as healed_db:
        assert healed_db.execute(
            "select 1 from mes.sqlite_master where type='index' and name='trend_waiting_model'"
        ).fetchone()
    assert held_now.read(plant.project, state).release == release_gate.AUTOMATIC_PASS_CODE


# ------------------------------------------------------------------ Part D: waiting_models read in parts


@pytest.mark.xfail(strict=True, raises=Finding, reason="H5: split-part review list skips passes confirmed or taken back between parts")
@pytest.mark.parametrize("automatic", [False, True])
def test_h5_list_read_in_parts_skips_passes_confirmed_or_taken_back(plant, monkeypatch, automatic):  # noqa: F811
    """Between part 1 and part 2 of waiting_models, adding RUN-11 (sorts before RUN-3), confirming
    RUN-4 under secondCheckPercent=100 (PASSED->CHECKED), and taking back RUN-5 to 재검
    (PASSED->PHOTO). Require only photos waiting both before and after the change."""
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", automatic)
    files(plant, 2, 3, 4, 5, 11)
    write(plant, [photo(n, "합격") for n in (2, 3, 4, 5)])
    assert ready(plant)
    with store.transaction(plant.project) as state:
        state["secondCheckPercent"] = 100
        drift_watch.place(state, "active")
    monkeypatch.setattr(held_now, "TAIL", 2)
    real_opened = held_now.opened
    calls = []

    def mutate_before_part_2(project, passed_ledger=None):
        if passed_ledger is None:
            calls.append(1)
            if len(calls) == 3:
                write(plant, [
                    photo(11, "합격"),
                    photo(4, "합격", [said(4, "OK")]),
                    photo(5, "재검"),
                ])
        return real_opened(project, passed_ledger)

    monkeypatch.setattr(held_now, "opened", mutate_before_part_2)
    state = store.metadata(plant.project)[0]
    ids = {item["photoId"] for item in listed(plant, state)}
    expected = {"2", "3", "4", "5", "11"}
    assert len(calls) >= 3
    refreshed = {item["photoId"] for item in listed(plant, state)}
    assert expected <= refreshed, refreshed
    prior = expected - {"11"}
    compare(ids & prior, prior)


@pytest.mark.xfail(strict=True, raises=Finding, reason="H5: deleting rows[-1][0] between fetchall and follow-up at lookup raises TypeError")
def test_h5_deleted_tail_row_between_part_queries_raises_type_error(plant, monkeypatch):  # noqa: F811
    """Under the shipped release, opened(project) is autocommit; if rows[-1][0] is deleted from
    trend_waiting between the part fetch and `select at ... where id=?`, unpacking None raises TypeError."""
    write(plant, [photo(1, "합격"), photo(2, "합격"), photo(3, "합격")])
    assert ready(plant)
    monkeypatch.setattr(held_now, "TAIL", 2)
    held = held_now.read(plant.project, store.metadata(plant.project)[0])
    real_opened = held_now.opened
    deleted = []

    class _RacingDB:
        def __init__(self, db):
            self._db = db

        def execute(self, sql, args=()):
            if not deleted and sql.startswith("select w.at from mes.trend_waiting w") and sql.endswith("where w.id=?"):
                deleted.append(args[0])
                with closing(sqlite3.connect(plant.directory / ledger.FILE)) as writer, writer:
                    writer.execute("delete from decisions where id=?", (args[0],))
            return self._db.execute(sql, args)

        def __getattr__(self, name):
            return getattr(self._db, name)

    from contextlib import contextmanager

    @contextmanager
    def racing_opened(project, passed_ledger=None):
        with real_opened(project, passed_ledger) as db:
            yield _RacingDB(db)

    monkeypatch.setattr(held_now, "opened", racing_opened)
    try:
        got = [identifier for identifier, _, _ in held_now.waiting_models(plant.project, held)]
    except TypeError as error:
        assert deleted == [f"{RUN}-2"] and "NoneType" in str(error)
        raise Finding("deleted cursor row") from error
    assert f"{RUN}-1" in got and f"{RUN}-3" in got


@pytest.mark.xfail(strict=True, raises=Finding, reason="H6: waiting_models yields dirty pass once in alone and again after _fill_lookup clears dirty")
def test_h6_list_read_in_parts_returns_pass_twice_when_dirty_clears(plant, monkeypatch):  # noqa: F811
    """A held model pass marked dirty=1 when held_now.read runs is yielded first from `alone`; if
    _fill_lookup clears dirty=1 before the part query reaches it, waiting_models yields it twice."""
    files(plant, 1, 2, 3, 4)
    write(plant, [photo(n, "합격") for n in (1, 2, 3, 4)])
    assert ready(plant)
    target = f"{RUN}-3"
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.decisions set at=at where id=?", (target,))
        db.commit()
    monkeypatch.setattr(held_now, "TAIL", 2)
    held = held_now.read(plant.project, store.metadata(plant.project)[0])
    assert target in held.rejected
    stream = held_now.waiting_models(plant.project, held)
    first = [next(stream)[0]]
    with ledger.connection(plant.directory) as db:
        assert trends._fill_lookup(db)
    rest = [identifier for identifier, _, _ in stream]
    ids = first + rest
    assert set(ids) == {f"{RUN}-{n}" for n in range(1, 5)}
    compare(ids.count(target), 1)
