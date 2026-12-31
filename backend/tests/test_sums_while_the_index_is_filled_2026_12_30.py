"""R682. After an update the ledger is indexed again in the background: at 1,000,000 records for some ten minutes. Until that
has ended no page, list, filter or file says more passes than the photos themselves do. The states and the exits are those of
``test_one_verdict_at_every_exit``; every exit is asked at both moments of the filling."""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing

import pytest

from backend import release_gate
from backend.api.v2 import carried, decision_records, held_now, inspection, operation_trends, pass_releases, report_access, store, waiting_records
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_release_lock_exits import CODE, NOT_SERVED, _expected, earlier  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)

PASS, REVIEW = "합격", "재검"


def index_being_filled(case):
    """The facts of the trends stand, and the table of what waits is empty: the longer part of the filling."""
    with decision_records.connection(store.v2_dir(case.project)) as db:
        while operation_trends.prepare(db, directory=store.v2_dir(case.project)) is not None:
            pass
        for table in ("trend_waiting", "trend_lookup", "sheet_choices"):
            db.execute(f"delete from mes.{table}")
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
        db.commit()


def nothing_counted(case):
    """The moment after the update: no record has been counted either."""
    index_being_filled(case)
    with decision_records.connection(store.v2_dir(case.project)) as db:
        for table in ("trend_facts", "trend_totals", "trend_types", "trend_line_reviews", "trend_run_reviews", "trend_ready"):
            db.execute(f"delete from mes.{table}")
        db.commit()


def filled(case):
    with decision_records.connection(store.v2_dir(case.project)) as db:
        while operation_trends.prepare(db, directory=store.v2_dir(case.project)) is not None:
            pass
        while not operation_trends._fill_lookup(db):
            pass


def run_in_the_list(case):
    runs = case.api.get(case.base + "/inspections").raise_for_status().json()["items"]
    counts, = [run["counts"] for run in runs if run["id"] == exits.run_id(case.run)]
    return exits._count(counts.get("OK", 0), counts.get("REVIEW", 0))


def overview(case):
    """The photos to confirm of the project. Those of the other inspection of the case are asked of it."""
    found, = [item for item in case.api.get("/api/v2/home").raise_for_status().json()["items"] if item["projectId"] == case.project["id"]]
    others = sum(run["reviewCount"] for run in case.api.get(case.base + "/inspections").raise_for_status().json()["items"]
                 if run["id"] != exits.run_id(case.run))
    return exits._count(int(found["awaitingReviewCount"] == others), found["awaitingReviewCount"] - others)


SUMS = (*exits.COUNTS, run_in_the_list, overview)
MOMENTS = (index_being_filled, nothing_counted)


def _asked(case, moment, exits_asked):
    """Each exit at this moment: a reading may finish a part of a small filling itself."""
    found = {}
    for exit in exits_asked:
        moment(case)
        found[exit.__name__] = exit(case)
    return found


@pytest.mark.parametrize("state", [state for state in exits.STATES if state != NOT_SERVED])   # no request meets that one
def test_no_sum_says_pass_where_the_photo_does_not(state, reviewers, monkeypatch, earlier):  # noqa: F811
    """As this release ships. A pass that a person gave stays one at both moments, and nothing the model passed is one."""
    make, happen, before = exits.STATES[state]
    case = earlier(make, exits.Case(reviewers, monkeypatch))
    case.expected, case.happened, case.state = _expected(make, before), happen, state
    if happen is not None:
        with monkeypatch.context() as then:
            then.setattr(release_gate, "LINE", True)
            happen(case)
    wanted = case.expected[0]
    assert wanted == REVIEW or make in (exits.Case.by_person, exits.Case.by_person_with_region)
    if state == exits.UNNAMED:   # known, and the same with a whole index: nobody kept the identity of the picture
        filled(case)
        before = {exit.__name__: exit(case) for exit in SUMS}
        for moment in MOMENTS:
            assert _asked(case, moment, SUMS) == before
        return
    for moment in MOMENTS:
        assert _asked(case, moment, SUMS) == {exit.__name__: wanted for exit in SUMS}, moment.__name__


@pytest.mark.parametrize("state", ("the model's pass", "held by the drift watch", "a person's pass",
                                   "the same picture rejected in another inspection", "a reject nobody can link to its photo",
                                   "a person's pass, a reject nobody can link to its photo", "waits for its second person"))
def test_a_later_release_that_opens_the_pass_says_no_more_either(state, reviewers, monkeypatch, opened_release):  # noqa: F811
    """What holds a pass is not known before the index is whole, so all of the model wait until then."""
    make, happen, expected = exits.STATES[state]
    listed = expected[0]
    case = make(exits.Case(reviewers, monkeypatch))
    case.expected, case.happened, case.state = expected, happen, state
    if happen is not None:
        happen(case)
    # A single inspection can still give its own conservative answer from the photo file.
    # The combined counts and work list wait for the small index to finish first.
    for moment in MOMENTS:
        assert _asked(case, moment, SUMS) == {
            exit.__name__: REVIEW if make is exits.Case.automatic and exit in (exits.summary_count, exits.pass_filter)
            else listed for exit in SUMS}, moment.__name__
    filled(case)
    assert {exit.__name__: exit(case) for exit in SUMS} == {exit.__name__: listed for exit in SUMS}


@pytest.mark.parametrize("moment", MOMENTS)
def test_every_other_exit_reads_the_photo_itself(moment, reviewers, monkeypatch, earlier):  # noqa: F811
    case = earlier(exits.Case.automatic, exits.Case(reviewers, monkeypatch))
    case.expected, case.state = (REVIEW, REVIEW, CODE), "the model's pass"
    assert _asked(case, moment, exits.SHOWN) == {exit.__name__: (REVIEW, CODE) for exit in exits.SHOWN}
    assert _asked(case, moment, exits.HANDING_OUT) == {exit.__name__: REVIEW for exit in exits.HANDING_OUT}


@pytest.mark.parametrize("moment", MOMENTS)
def test_an_inspection_that_an_earlier_version_deleted_counts_no_pass(moment, reviewers, monkeypatch, earlier):  # noqa: F811
    case = earlier(exits.Case.automatic, exits.Case(reviewers, monkeypatch))
    case.api.post(case.run + "/archive").raise_for_status()

    def deleted():
        case.api.delete(case.run).raise_for_status()
    earlier(deleted)
    moment(case)
    kept, = case.api.get(case.base + "/inspections", params=dict(archive="deleted")).raise_for_status().json()["items"]
    assert kept["counts"].get("OK", 0) == 0 and kept["counts"]["REVIEW"] == kept["reviewCount"] == 1, kept


def test_a_large_ledger_gives_no_work_list_before_its_records_are_counted(reviewers, monkeypatch, earlier):  # noqa: F811
    case = earlier(exits.Case.automatic, exits.Case(reviewers, monkeypatch))
    monkeypatch.setattr(pass_releases, "BOUND", 0)
    nothing_counted(case)
    with monkeypatch.context() as stalled:
        stalled.setattr(operation_trends, "FILL_SECONDS", 0)
        for url in (case.base + "/review", case.base + "/review?summary=true&includeOtherProjects=true",
                    case.base + "/inspections", "/api/v2/home"):
            answer = case.api.get(url)
            if url == "/api/v2/home":
                body = answer.raise_for_status().json()
                assert case.project["id"] in [item["projectId"] for item in body["uncounted"]]
                assert case.project["id"] not in [item["projectId"] for item in body["items"]]
            elif "includeOtherProjects" in url:
                body = answer.raise_for_status().json()
                assert body["unavailable"][case.project["id"]] == "records_preparing"
                assert not body["items"] and body["counts"] == {}
            else:
                assert answer.status_code == 503 and answer.json()["code"] == "records_preparing", answer.text
                assert answer.json()["message"] == held_now.PREPARING
    assert exits.summary_count(case) == run_in_the_list(case) == overview(case) == REVIEW
    index_being_filled(case)
    assert exits.to_confirm(case) == REVIEW


# ------------------------------------------------------------------ what falls out of the index, and no ledger at all

def written_past_the_index(case):
    """More records were written by something else than the product than one question reads (``held_now.UNINDEXED``)."""
    filled(case)
    case.monkeypatch.setattr(held_now, "UNINDEXED", 0)
    with decision_records.connection(store.v2_dir(case.project)) as db:
        db.execute("update mes.decisions set at=at")
        db.commit()
        assert db.execute("select 1 from mes.trend_lookup where dirty=1").fetchone() and waiting_records.ready(db)


@pytest.mark.parametrize("state", ("the model's pass", "held by the drift watch", "a person's pass"))
def test_records_past_the_index_are_no_passes_however_many_they_are(state, reviewers, monkeypatch, earlier):  # noqa: F811
    make, happen, before = exits.STATES[state]
    case = earlier(make, exits.Case(reviewers, monkeypatch))
    case.expected, case.happened, case.state = _expected(make, before), happen, state
    if happen is not None:
        happen(case)
    assert _asked(case, written_past_the_index, SUMS) == {exit.__name__: case.expected[0] for exit in SUMS}
    # The facts of the trends may not know the record either: one that something else wrote for the first time.
    def unknown(of):
        written_past_the_index(of)
        with decision_records.connection(store.v2_dir(of.project)) as db:
            db.execute("delete from mes.trend_facts where id=?", (of.id,))
            db.commit()
    if case.expected[0] == REVIEW:
        assert _asked(case, unknown, (exits.to_confirm, exits.summary_count)) == dict(to_confirm=REVIEW, summary_count=REVIEW)


def test_a_report_waits_for_a_pass_past_the_index(reviewers, monkeypatch, earlier):  # noqa: F811
    case = earlier(exits.Case.automatic, exits.Case(reviewers, monkeypatch))
    written_past_the_index(case)
    with decision_records.connection(store.v2_dir(case.project)) as db:
        for kind, target in (("inspection", exits.run_id(case.run)), ("model", "model")):
            assert report_access._any_open(db, case.project, store.metadata(case.project)[0], "somebody", kind, target, "model", None), kind


def without_a_ledger(case):
    """The project of a version that kept none, or one that lost it."""
    directory = store.v2_dir(case.project)
    for path in directory.glob(decision_records.FILE + "*"):
        path.unlink()
    (directory / "line-ledger.json").unlink(missing_ok=True)
    decision_records.forget(directory)


def test_the_release_holds_without_a_ledger(reviewers, monkeypatch, earlier):  # noqa: F811
    case = earlier(exits.Case.automatic, exits.Case(reviewers, monkeypatch))
    state, run = store.metadata(case.project)[0], exits.run_id(case.run)
    assert carried.idle(30)
    without_a_ledger(case)
    held = held_now.read(case.project, state)
    assert held.release == held.rest == CODE and held.photo(case.id, "model", True, {}) == CODE and held.of(run) == {}
    counts = inspection.status(inspection.home(case.project) / run, project=case.project, check_state=state)["counts"]
    assert counts.get("OK", 0) == 0 and counts["REVIEW"] == 1
    deleted = dict(summary=dict(counts=dict(OK=3), reviewCount=0, mode="inspection"))
    assert held.deleted_run("f" * 32, deleted)["counts"] == dict(REVIEW=3)
    assert not (store.v2_dir(case.project) / decision_records.FILE).exists()   # asking makes none
    _restart(case.project, service=True)   # the first start of this version
    assert (store.v2_dir(case.project) / decision_records.FILE).is_file()
    case.expected, case.state = (REVIEW, REVIEW, CODE), "the model's pass"
    for moment in (lambda case: None, filled, *MOMENTS):
        assert _asked(case, moment, SUMS) == {exit.__name__: REVIEW for exit in SUMS}


def test_a_page_of_a_project_without_a_ledger_says_recheck(reviewers, monkeypatch, earlier):  # noqa: F811
    """Over HTTP, as a person asks: the file is gone while the server runs."""
    case = earlier(exits.Case.automatic, exits.Case(reviewers, monkeypatch))
    assert carried.idle(30)
    without_a_ledger(case)
    answer = case.api.get(case.run)
    assert (answer.status_code, answer.json().get("counts")) == (200, dict(REVIEW=1)), answer.text


def test_the_release_holds_in_a_ledger_without_the_decisions_of_photos(tmp_path, earlier):
    with closing(sqlite3.connect(tmp_path / "old.sqlite")) as db:
        db.execute("attach database ? as mes", (str(tmp_path / "ledger.sqlite"),))
        db.execute("create table mes.decisions(id text primary key,at text,body text)")
        held = held_now.Held(dict(id="p", project_dir=str(tmp_path)), {}, db)
    assert held.release == held.rest == CODE == held.photo("a" * 32 + "-1", "model", True, {})


def test_a_reject_elsewhere_holds_the_models_pass_while_the_index_is_filled(reviewers, monkeypatch, opened_release):  # noqa: F811
    """What asks each record (the sums of a day, the change watch, a report) as well as the lists."""
    make, happen, expected = exits.STATES["the same picture rejected in another inspection"]
    case = make(exits.Case(reviewers, monkeypatch))
    happen(case)
    index_being_filled(case)
    with decision_records.connection(store.v2_dir(case.project)) as db:
        row = db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()
        held = held_now.read(case.project, store.metadata(case.project)[0], ledger=db)
        assert not held.ready and held.record(json.loads(row[0]))
        assert case.id in {found for found, *_ in held_now.waiting_models(case.project, held)}
