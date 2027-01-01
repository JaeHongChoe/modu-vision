"""Crosscheck of the repaired work list and held counts. A finding that is still open is a strict expected failure."""
import csv
import io
import json
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from backend import release_gate
from backend.api.v2 import (
    at_rest, carried, decision_records as ledger, drift_watch, held_now, inspection, operation_trends as trends, pass_stops, project_removal,
    report_access, review_queue, store,
)
from backend.api.v2.errors import ApiV2Error
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests import test_crosscheck_listread_2026_12_30 as small
# Each case needs its own set of projects, including those under repair.
from backend.tests.test_drift_join_2026_12_23 import server  # noqa: F401
from backend.tests.test_crosscheck_verdict import held_pass, model_pass, stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_drift_hold_paths import hold
from backend.tests.test_held_numbers_2026_12_30 import grow
from backend.tests.test_queue_scale_2026_12_29 import RUN, files, photo, plant, write  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401

PASS = ("합격", "OK")


class Finding(AssertionError):
    """Only the named observation may be the expected failure."""


def compare(actual, expected):
    if actual != expected:
        raise Finding(f"{actual!r} != {expected!r}")


def finding(number):
    return pytest.mark.xfail(strict=True, raises=Finding, reason=number)


def whole(project):
    folder = store.v2_dir(project)
    with ledger.connection(folder) as db:
        while trends.prepare(db, directory=folder) is not None or not trends._fill_lookup(db):
            pass


@pytest.fixture
def make(reviewers, monkeypatch, opened_release):  # noqa: F811
    def made(answer=model_pass):
        case = exits.Case(reviewers, monkeypatch).automatic(answer)
        assert carried.idle(30)
        case.expected = ("재검", "재검", None)
        whole(case.project)
        # The files of the inspection and the ledger are changed here at once: no comparison may find that.
        monkeypatch.setattr(carried, "follows", lambda *_, **__: None)
        monkeypatch.setattr(carried, "ready", lambda *_, **__: True)
        return case
    return made


# ------------------------------------------------------------------ the question of the release: every exit

def stall(monkeypatch):
    monkeypatch.setattr(trends, "FILL_SECONDS", 0)
    monkeypatch.setattr(trends, "_fill_lookup", lambda db: False)


def refilled(case):
    with ledger.connection(store.v2_dir(case.project)) as db:
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
        db.execute("delete from mes.trend_waiting")
    stall(case.monkeypatch)


def first_start(case):
    refilled(case)
    with ledger.connection(store.v2_dir(case.project)) as db:
        for table in ("trend_ready", "trend_facts", "trend_totals"):
            db.execute(f"delete from mes.{table}")
    case.monkeypatch.setattr(trends, "prepare", lambda *_, **__: (0, 1))


def outside(case):
    stall(case.monkeypatch)
    case.monkeypatch.setattr(held_now, "UNINDEXED", 0)
    case.record(lambda row: row.update(name="late.png"))


def spelled(word):
    def change(case):
        case.record(lambda row: row.update(verdict=word))
        whole(case.project)
    return change


STATES = {"refill": refilled, "first start": first_start, "over the limit": outside, "OK": spelled("OK"), "REVIEW": spelled("REVIEW")}


def asked(case, path, **params):
    answer = case.api.get(path, params=params)
    if answer.status_code == 503:
        return None
    return answer.raise_for_status()


def rows_of(case, answer):
    return [row for row in answer.json()["items"] if row.get("decisionId") == case.id]


def shown_words(case):
    """``{exit: does it say pass}``. An exit that refuses says nothing."""
    said = {}

    def say(name, answer, read):
        said[name] = None if answer is None else bool(read(answer))

    base, run = case.base, case.run
    say("records", asked(case, base + "/decisions", newestFirst=True), lambda a: any(r["verdict"] in PASS for r in rows_of(case, a)))
    say("records.jsonl", asked(case, base + "/decisions", format="jsonl"),
        lambda a: any(json.loads(line)["verdict"] in PASS for line in a.text.splitlines()))
    say("records.csv", asked(case, base + "/decisions", format="csv"),
        lambda a: any(r["판정"] in PASS for r in csv.DictReader(io.StringIO(a.content.decode("utf-8-sig")))))
    say("search", asked(case, base + "/decision-search", verdict="합격"), lambda a: rows_of(case, a))
    say("photos", asked(case, run + "/photos"), lambda a: any("OK" in (r["verdict"], r["decision"]) for r in a.json()["items"]))
    say("photos, passed", asked(case, run + "/photos", verdict="OK", current=True), lambda a: a.json()["items"])
    say("rows", asked(case, run + "/rows"), lambda a: any("OK" in (r["verdict"], r["decision"]) for r in a.json()["items"]))
    say("inspection.csv", asked(case, run + "/results.csv"),
        lambda a: any(r["현재 판정"] in PASS for r in csv.DictReader(io.StringIO(a.content.decode("utf-8-sig")))))
    say("inspection", asked(case, run), lambda a: a.json()["counts"].get("OK", 0))
    say("inspections", asked(case, base + "/inspections"), lambda a: any(r["counts"].get("OK", 0) for r in a.json()["items"]))
    project = case.project["id"]
    home = case.api.get("/api/v2/home").raise_for_status().json()
    cards = [p for p in home["items"] if p["projectId"] == project]
    unknown = [p for p in home["uncounted"] if p["projectId"] == project]
    if unknown:
        assert not cards and len(unknown) == 1 and set(unknown[0]) == {"projectId", "name"}
        said["home"] = None
    else:
        card, = cards
        said["home"] = card["awaitingReviewCount"] != 1
    now = datetime.now(timezone.utc)
    say("day", asked(case, base + "/decision-summary", start=(now - timedelta(hours=20)).isoformat(), end=(now + timedelta(hours=1)).isoformat()),
        lambda a: a.json()["passed"])
    say("trends", asked(case, base + "/operation-trends", days=7), lambda a: a.json()["totals"]["passed"])
    for name, params in (("work list", {}), ("today", dict(summary=True, includeOtherProjects=True))):
        response = asked(case, base + "/review", **params)
        if name == "today":
            assert response is not None
            body = response.json()
            if project in body["unavailable"]:
                assert body["unavailable"][project] == "records_preparing" and not cards
                assert body["items"] == [] and body["counts"] == {} and project not in body["otherProjects"]
                assert not any(row["projectId"] == project for row in body.get("modelStops", []))
                assert all(not str(row["id"]).endswith(case.id) for rows in body["otherProjects"].values() for row in rows)
                said[name] = None
                continue
        say(name, response, lambda a: not any(str(i["id"]).endswith(case.id) for i in a.json()["items"]))
    say("printed report", True, lambda _: printed(case) in PASS)
    say("evaluation sheet", True, lambda _: on_the_sheet(case))
    return said


def printed(case):
    from types import SimpleNamespace
    from backend.api.v2 import report_tables

    request = SimpleNamespace(state=SimpleNamespace(), headers={}, app=None, query_params={})
    case.monkeypatch.setattr(report_tables, "report_person", lambda request: lambda value: value)
    case.monkeypatch.setattr(report_tables, "display_zone", lambda request: timezone.utc)
    tables = report_tables.make_inspection(request, case.project, case.root, datetime.now(timezone.utc))
    table, = [t for t in tables if t.name == "사진별 판정"]
    return dict(zip(table.columns, table.rows[0]))["현재 판정"]


def on_the_sheet(case):
    from backend.api.v2 import evaluation_records

    with ledger.connection(store.v2_dir(case.project)) as db:
        records = evaluation_records.read_records(db, case.project, store.read_state(case.project), "model")
    record, = [r for r in records if r["decisionId"] == case.id]
    return record["now"] in PASS or record["state"] == "OK"


def handed(case):
    said = {}
    for way in (*exits.HANDING_OUT, exits.photo_example):
        said[way.__name__] = way(case) in PASS
    return said


@pytest.mark.parametrize("release", ["shipped", "open, held by the change watch", "open, rejected elsewhere"])
@pytest.mark.parametrize("state", STATES)
def test_no_exit_says_pass(make, state, release):
    case = make(held_pass if state == "REVIEW" else model_pass)
    if release == "shipped":
        case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    elif "watch" in release:
        hold(case.project)
    else:
        exits.rejected_elsewhere(case)
        whole(case.project)
    STATES[state](case)
    said = shown_words(case) | handed(case)
    print("EXITS", state, "|", release, "|", said)
    assert not [name for name, passed in said.items() if passed], said


@pytest.mark.parametrize("kind", ["inspection", "model"])
@pytest.mark.parametrize("state", STATES)
def test_second_person_gets_no_report_of_an_open_photo(make, state, kind):
    case = make(held_pass if state == "REVIEW" else model_pass)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    STATES[state](case)
    settings = store.metadata(case.project)[0]
    with ledger.connection(store.v2_dir(case.project)) as db:
        assert report_access._any_open(db, case.project, settings, "member", kind, case.root.name, "model", None)


@pytest.mark.parametrize("word", ["합격", "재검", "OK", "REVIEW"])
def test_deleting_a_project_counts_what_waits(make, word):
    case = make(model_pass if word in PASS else held_pass)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    spelled(word)(case)
    assert case.api.get(case.run).raise_for_status().json()["reviewCount"] == 1
    compare(project_removal.preview(case.project).counts()["undecided"], 1)


# ------------------------------------------------------------------ one line for each cause

def queue(case, **params):
    return case.api.get(case.base + "/review", params=params).raise_for_status().json()


def totals(case):
    found = queue(case, summary=True)
    return sum(found["counts"].values()), sum(stop["count"] for stop in found.get("modelStops", ()))


@pytest.mark.parametrize("shipped", [True, False])
def test_line_and_list_hold_each_pass_once(make, shipped):
    case = make()
    grow(case, 2, 5)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
    assert totals(case) == ((4, 0) if shipped else (0, 0))
    case.settings(passRuleRevision=7)
    assert totals(case) == ((4, 0) if shipped else (0, 4))


@pytest.mark.parametrize("shipped", [True, False])
def test_a_pass_with_a_second_cause_stands_in_one_place(make, shipped):
    case = make()
    grow(case, 2, 5)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
    hold(case.project)
    case.settings(passRuleRevision=7)
    compare(sum(totals(case)), 4)
    assert totals(case) == (4, 0)


@pytest.mark.parametrize("shipped", [True, False])
def test_the_line_counts_only_photos_that_are_there(make, shipped):
    case = make()
    grow(case, 2, 5)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
    (case.root / "3").unlink()
    assert totals(case) == ((3, 0) if shipped else (0, 0))
    case.settings(passRuleRevision=7)
    compare(totals(case), (3, 0) if shipped else (0, 3))


@pytest.mark.parametrize("shipped", [True, False])
def test_unknown_cause_stays_in_the_list(make, shipped):
    case = make()
    grow(case, 2, 5)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
    case.settings(passRuleRevision=7)
    case.monkeypatch.delitem(held_now.MODEL_PAGE, "pass_rule_changed")
    assert totals(case) == (4, 0)


def test_every_answer_of_the_asked_conditions_has_a_page():
    from backend.api.v2 import inspection_region, model_binding

    assert {"normal_label_required", "model_not_designated", "normal_label_changed", "pass_rule_changed", inspection_region.HIDDEN_REASON,
            inspection_region.CHANGED_REASON, inspection_region.UNREADABLE_REASON, model_binding.REASON, model_binding.UNCONFIRMED,
            "label_added_after_training", "pass_candidate_held"} == set(held_now.MODEL_PAGE)


@pytest.mark.parametrize("shipped", [True,
                                     pytest.param(False, marks=finding("LR3 before automatic pass opens: restoring the same value must end the hold"))])
@pytest.mark.parametrize("cause", ["criterion", "good label"])
def test_the_cause_put_right_gives_the_photos_back(make, cause, shipped):
    """The settings are put back as they were, on the page to which the line leads. Every change has a number of its own, so the
    passes stay held: then the photos have to be in the list again, or nothing on the page says what is left to do."""
    case = make()
    grow(case, 2, 5)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
    key = "passRuleRevision" if cause == "criterion" else "normalRevision"
    now = store.metadata(case.project)[0].get(key, 0)
    case.settings(**{key: now + 1})
    assert totals(case) == ((4, 0) if shipped else (0, 4))
    case.settings(**{key: now + 2})   # the old value again, under the next number
    expected = 4 if shipped else 0
    assert case.api.get(case.run).raise_for_status().json()["reviewCount"] == expected
    compare(totals(case), (expected, 0))


@pytest.mark.parametrize("shipped", [True, False])
@pytest.mark.parametrize("indexed", [True, False])
def test_one_damaged_record_refuses_no_other_work(make, shipped, indexed):
    """Not a filling: the kept region of one pass is lost. That does not end by waiting. Every exit holds such a pass by itself."""
    case = make()
    grow(case, 2, 5)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
    assert totals(case) == ((4, 0) if shipped else (0, 0))
    case.record(lambda row: row["passBasis"].pop("region"))
    if indexed:
        whole(case.project)
    other = case.api.post("/api/v2/projects", json=dict(name="다른 프로젝트", task="classification")).raise_for_status().json()["id"]
    codes = []
    for base in (case.base, f"/api/v2/projects/{other}"):
        answer = case.api.get(base + "/review", params=dict(summary=True, includeOtherProjects=True))
        codes.append((answer.status_code, answer.json().get("code")))
    compare(codes, [(200, None)] * 2)
    assert totals(case) == ((4, 0) if shipped else (1, 0))
    damaged = [item for item in queue(case)["items"] if item["id"] == "inspection/" + case.id]
    assert [item["reason"] for item in damaged] == [pass_stops.UNREADABLE]


@pytest.mark.parametrize("shipped", [True, False])
def test_photos_of_one_arrival_under_two_criteria_are_told_apart(make, shipped):
    """One photo speaks for all that came in alike: only for those that were judged by the same settings."""
    case = make()
    grow(case, 2, 5)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
    case.settings(passRuleRevision=7)
    case.record(lambda row: row["passBasis"].update(passRuleRevision=7))
    whole(case.project)
    assert totals(case) == ((4, 0) if shipped else (0, 3))


@pytest.mark.parametrize("shipped", [True, False])
def test_a_deleted_inspection_is_in_no_line(make, shipped):
    case = make()
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
    case.settings(passRuleRevision=7)
    assert totals(case) == ((1, 0) if shipped else (0, 1))
    case.settings(archivedInspections={case.root.name: dict(at="2026-12-30T00:00:00+00:00", deletedAt="2026-12-30T00:00:00+00:00")})
    assert totals(case) == (0, 0)


@pytest.mark.parametrize("shipped", [True, False])
def test_no_line_of_a_project_without_the_right(make, shipped):
    case = make()
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
    case.settings(passRuleRevision=7)
    assert totals(case) == ((1, 0) if shipped else (0, 1))
    other = case.api.post("/api/v2/projects", json=dict(name="다른 프로젝트", task="classification")).raise_for_status().json()["id"]
    reader = exits._person(case, "elsewhere", "viewer")
    user = next(u["id"] for u in case.api.app.state.accounts.users() if u["username"] == "elsewhere")
    case.api.put(f"/api/v2/projects/{other}/access/assignment", json=dict(userId=user, role="inspector")).raise_for_status()
    path = f"/api/v2/projects/{other}/review"
    try:
        for mode in ("viewer", "none"):
            if mode == "none":
                case.settings(accessMode="assigned", projectRoles={})
            answer = reader.get(path, params=dict(summary=True, includeOtherProjects=True)).raise_for_status().json()
            assert not answer.get("modelStops") and case.project["id"] not in answer["otherProjects"], (mode, answer)
        mine = case.api.get(path, params=dict(summary=True, includeOtherProjects=True)).raise_for_status().json()
        if shipped:
            assert not mine.get("modelStops") and mine["otherProjects"][case.project["id"]][0]["group"]["total"] == 1
        else:
            assert [s["projectId"] for s in mine["modelStops"]] == [case.project["id"]]
    finally:
        reader.close()


# ------------------------------------------------------------------ the refusal

def test_readers_that_ask_again_do_not_keep_the_filling_from_ending(plant, monkeypatch):  # noqa: F811
    files(plant, 1)
    with ledger.connection(plant.directory) as db:
        db.executemany("insert into mes.decisions values(?,?,?)", (
            (f"{RUN}-{n}", photo(n, "합격")["time"], json.dumps(photo(n, "합격"))) for n in range(1, 12_001)))
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
        db.execute("delete from mes.trend_ready")
    monkeypatch.setattr(review_queue.carried, "checking", lambda _: None)
    monkeypatch.setattr(review_queue.pass_stops, "starting", lambda _: False)
    ended, answers, wrong = threading.Event(), [], []

    def ask():
        while not ended.is_set():
            answer = plant.api.get(plant.base + "/review", params=dict(summary=True))
            (answers if answer.status_code in (200, 503) else wrong).append(answer.status_code)

    readers = [threading.Thread(target=ask) for _ in range(6)]
    for reader in readers:
        reader.start()
    began, done, stop, busy, steps = time.monotonic(), {}, threading.Event(), 0, 0
    try:
        while plant.directory.parent not in done and time.monotonic() - began < 90:
            try:
                busy += trends._fill_step(plant.directory.parent, stop, done) == trends.BUSY
            except Exception as exc:
                if not trends.record_wait.busy(exc):
                    raise
                busy += 1
            steps += 1
            time.sleep(trends.FILL_PAUSE)
    finally:
        took = time.monotonic() - began
        ended.set()
        for reader in readers:
            reader.join(60)
    print(f"POLLED filled in {took:.1f} s, {steps} steps, {busy} busy, answers {answers.count(200)}/{answers.count(503)}")
    assert plant.directory.parent in done and not wrong


def test_a_record_without_a_number_does_not_refuse_for_ever(plant, monkeypatch):  # noqa: F811
    """One row without a key keeps the index from ever being whole. The comparison of the project mends it on the way."""
    files(plant, 1)
    write(plant, [photo(1, "합격")])
    with ledger.connection(plant.directory) as db:
        db.execute("insert into mes.decisions values(null,?,?)", (photo(2, "합격")["time"], json.dumps(photo(2, "합격"))))
    whole(plant.project)
    monkeypatch.setattr(trends, "FILL_SECONDS", .3)
    codes = {path: plant.api.get(path).status_code for path in (plant.base + "/review", "/api/v2/home")}
    compare(codes, dict.fromkeys(codes, 200))


def test_today_names_or_refuses_a_project_that_is_filled(plant, monkeypatch):  # noqa: F811
    files(plant, 1)
    write(plant, [photo(1, "합격")])
    other = plant.api.post("/api/v2/projects", json=dict(name="다른 프로젝트", task="classification")).raise_for_status().json()["id"]
    path = f"/api/v2/projects/{other}/review"
    ask = lambda: plant.api.get(path, params=dict(summary=True, includeOtherProjects=True))  # noqa: E731
    assert ask().raise_for_status().json()["otherProjects"][plant.project["id"]]
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
    stall(monkeypatch)
    body = ask().raise_for_status().json()
    assert body["unavailable"] == {plant.project["id"]: "records_preparing"}
    assert plant.project["id"] not in body["otherProjects"] and other not in body["unavailable"]
    primary = plant.api.get(plant.base + "/review", params=dict(summary=True, includeOtherProjects=True)).raise_for_status().json()
    assert primary["unavailable"] == body["unavailable"] and other in primary["otherProjects"]
    assert primary["items"] == [] and primary["counts"] == {}
    refused = plant.api.get(plant.base + "/review", params=dict(summary=True))
    assert (refused.status_code, refused.json()["code"]) == (503, "records_preparing")


def test_the_overview_goes_on_beside_a_project_that_is_filled(plant, monkeypatch):  # noqa: F811
    files(plant, 1)
    write(plant, [photo(1, "합격")])
    other = plant.api.post("/api/v2/projects", json=dict(name="다른 프로젝트", task="classification")).raise_for_status().json()["id"]
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
    stall(monkeypatch)
    home = plant.api.get("/api/v2/home")
    compare(home.status_code, 200)
    compare([[p["projectId"] for p in home.json()[key]] for key in ("items", "uncounted")], [[other], [plant.project["id"]]])


# ------------------------------------------------------------------ two files at one moment

def test_no_reading_waits_for_an_inspection_while_it_holds_the_ledger(make):
    """A decision takes the file of its inspection and then the ledger. A reading that has a transaction on the ledger and then
    WAITS for the other file stops both until one gives up. (With ``timeout=0`` it does not wait.)"""
    import sqlite3
    import traceback

    case = make()
    grow(case, 2, 5)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    connect, opened, met = sqlite3.connect, [], {}
    place = [""]

    def watched(file, *args, **kwargs):
        name = next((n for n in ("run.sqlite", "catalog.sqlite", "drift") if n in str(file)), None)
        me = threading.get_ident()
        if name and kwargs.get("timeout", 5):
            for thread, db in opened:
                try:
                    if thread == me and db.in_transaction and any("decisions" in str(row[2]) or row[1] == "mes" for row in db.execute("pragma database_list")):
                        where = [f"{f.filename.rpartition('/')[2]}:{f.name}" for f in traceback.extract_stack() if "/api/v2/" in f.filename][-7:-1]
                        met.setdefault((place[0], name), " < ".join(reversed(where)))
                except sqlite3.ProgrammingError:
                    pass   # closed, or of another thread
        db = connect(file, *args, **kwargs)
        opened.append((me, db))
        return db

    case.monkeypatch.setattr(sqlite3, "connect", watched)
    now = datetime.now(timezone.utc)
    span = dict(start=(now - timedelta(hours=20)).isoformat(), end=(now + timedelta(hours=1)).isoformat())
    for name, path, params in (
            ("work list", "/review", {}), ("today", "/review", dict(summary=True, includeOtherProjects=True)),
            ("search", "/decision-search", dict(verdict="재검")), ("search.csv", "/decision-search", dict(verdict="재검", format="csv")),
            ("records", "/decisions", {}), ("records.csv", "/decisions", dict(format="csv")), ("records.jsonl", "/decisions", dict(format="jsonl")),
            ("day", "/decision-summary", span), ("trends", "/operation-trends", {}), ("inspections", "/inspections", {}),
            ("inspection.csv", case.run.removeprefix(case.base) + "/results.csv", {}), ("home", None, {})):
        place[0] = name
        opened.clear()
        case.api.get(case.base + path if path else "/api/v2/home", params=params).raise_for_status()
    place[0] = "report"
    opened.clear()
    printed(case)
    place[0] = "report, may it be read"
    with ledger.connection(store.v2_dir(case.project)) as db:
        report_access._any_open(db, case.project, store.metadata(case.project)[0], "member", "model", "model", "model", None)
    for key, where in met.items():
        print("HOLDS", key, where)
    assert not [key for key in met if key[1] == "run.sqlite"]


def test_the_question_of_the_causes_takes_no_lock_of_the_project(make):
    """The question reads the evidence of the model inside the transaction of the ledger. A person who decides holds the project and
    waits for the ledger."""
    case = make()
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    real, inside, taken = store.project_lock, [], []
    question = held_now.model_stops

    def asked(*args):
        inside.append(threading.get_ident())
        try:
            return question(*args)
        finally:
            inside.pop()

    def lock(project):
        if threading.get_ident() in inside:
            import traceback
            taken.append([f.name for f in traceback.extract_stack()][-8:])
        return real(project)

    case.monkeypatch.setattr(held_now, "model_stops", asked)
    case.monkeypatch.setattr(store, "project_lock", lock)
    assert totals(case) == (1, 0)
    print("LOCKS", taken)
    assert not taken


small_project = small.project


@pytest.mark.parametrize("ordinary_first", [True, False])
def test_a_change_after_the_ledger_was_let_go_is_not_in_the_answer(small_project, monkeypatch, ordinary_first):
    """The first reader's case changes the photo when the open inspections are asked, which is now before the moment of the reading."""
    kinds = small.photo(1), small.photo(1, reasons=["changed_evidence", "low_confidence"])
    before, after = kinds if ordinary_first else kinds[::-1]
    small.put(small_project, before)
    real, keep, moments = small.inspection.deleted_run_ids, small.queue._keep_names, []

    def kept(*args):
        moments.append("read")
        return keep(*args)

    def between(state):
        if moments == ["read"]:
            moments.append("changed")
            small.put(small_project, after)
        return real(state)

    monkeypatch.setattr(small.queue, "_keep_names", kept)
    monkeypatch.setattr(small.inspection, "deleted_run_ids", between)
    counts = small.read(small_project, summary=True)["counts"]
    assert moments == ["read", "changed"] and sum(counts.values()) == 1, counts


def test_an_older_pass_outside_the_index_still_comes_first(small_project):
    """The first reader's case rewrites the later of two photos; that order also comes out without any sorting."""
    small.put(small_project, small.photo(1, "합격"), small.photo(2, "합격", time="2026-12-02T00:00:00+00:00"))
    with ledger.connection(store.v2_dir(small_project)) as db:
        db.execute("update mes.decisions set at=at where id=?", (f"{small.RUN}-1",))
    assert [i["photoId"] for i in small.read(small_project)["items"]] == ["1", "2"]


def test_a_write_after_the_last_look_is_found_in_the_next_round(plant, monkeypatch):  # noqa: F811
    files(plant, 1)
    write(plant, [photo(1, "재검")])
    monkeypatch.setattr(small.queue.carried, "checking", lambda _: None)
    monkeypatch.setattr(small.queue.pass_stops, "starting", lambda _: False)
    directory, done, stop, real, written = plant.directory, {}, threading.Event(), trends._dirty_lookup, []
    folder = directory.parent

    def looks(db):
        found = real(db)
        if not found and not written and sys._getframe(1).f_code.co_name == "_fill_step":
            db.rollback()
            written.append(1)
            with ledger.connection(directory) as other:
                other.execute("update mes.decisions set at=at")
        return found

    monkeypatch.setattr(trends, "_dirty_lookup", looks)
    for _ in range(50):
        trends._fill_step(folder, stop, done)
    assert written
    with ledger.connection(directory) as db:
        assert not real(db)


@pytest.mark.parametrize("page", ["home", "today", "inspections", "work list", "search", "report"])
def test_a_long_reading_beside_a_decision_takes_no_project_from_a_page_unsaid(make, page):
    """No hook in the product: somebody reads the ledger for three seconds (a long list, a file), a person decides, a page is asked."""
    import sqlite3

    from backend.tests import test_crosscheck_verdict as stand

    case = make(held_pass)
    file, reading, answers = store.v2_dir(case.project) / ledger.FILE, threading.Event(), []

    def reads():
        with sqlite3.connect(file) as db:
            db.execute("begin")
            db.execute("select count(*) from decisions").fetchone()
            reading.set()
            time.sleep(3)
            db.rollback()

    def decides():
        answers.append(stand.decide(case.other, case.run, case.summary, 1, "NG", 0, override=True).status_code)

    threads = [threading.Thread(target=reads), threading.Thread(target=decides)]
    threads[0].start()
    assert reading.wait(5)
    row = f"inspection/{case.run.rsplit('/', 1)[1]}-1"   # as 오늘 names it
    from backend.api.v2 import shared_cards

    commits, snapshots, kept = [], {}, None
    snapshot = review_queue._inspection_snapshot

    def observed(db, *args, **kwargs):
        # readAt identifies the selected computation. It may have begun before it could open the ledger.
        note = shared_cards._note.get()
        if note and page == "today":
            assert db.in_transaction
            verdict, = db.execute("select json_extract(body,'$.verdict') from mes.decisions where id=?", (case.id,)).fetchone()
            key = datetime.fromtimestamp(note.began, timezone.utc).timestamp()
            snapshots[key] = time.time(), verdict
        return snapshot(db, *args, **kwargs)

    case.monkeypatch.setattr(review_queue, "_inspection_snapshot", observed)
    connection = inspection.record_wait.Ledger
    record, finish = ledger.run_record, connection.__exit__

    def mark(db, root, project_id, spec, pid, *args, **kwargs):
        result = record(db, root, project_id, spec, pid, *args, **kwargs)
        if root == case.root and pid == 1:
            db.reviewed = True
        return result

    def commit(db, *exc):
        reviewed = getattr(db, "reviewed", False) and db.in_transaction and exc[0] is None
        result = finish(db, *exc)
        if reviewed:
            commits.append(time.time())
        return result

    case.monkeypatch.setattr(ledger, "run_record", mark)
    case.monkeypatch.setattr(connection, "__exit__", commit)
    threads[1].start()
    time.sleep(.7)
    began = time.monotonic()
    if page == "report":
        try:
            code, body = 200, printed(case)
        except Exception as exc:
            code, body = 500, repr(exc)
        named = code == 200
    else:
        path, params = {"home": ("/api/v2/home", {}), "today": (case.base + "/review", dict(summary=True, includeOtherProjects=True)),
                        "inspections": (case.base + "/inspections", {}), "work list": (case.base + "/review", {}),
                        "search": (case.base + "/decision-search", dict(verdict="재검"))}[page]
        answer = case.api.get(path, params=params)
        code, body, name = answer.status_code, answer.json(), case.project["id"]
        if page == "today" and name in (body.get("readAt") or {}):
            kept = datetime.fromisoformat(body["readAt"][name]).timestamp()   # when its figures were read
            assert 0 <= time.time() - kept < 15 and name not in body["unavailable"], body
        said = {"home": lambda: [p["projectId"] for p in (*body["items"], *body["uncounted"], *body["stoppedProjects"])],
                "today": lambda: [name] if any(item["id"] == row for item in body["items"]) else list(body["unavailable"])}.get(page, lambda: [name])
        named = code == 503 or name in said()
    took = time.monotonic() - began
    for thread in threads:
        thread.join(40)
    print("BESIDE", page, code, f"{took:.1f} s", "decision", answers, "project there", named, str(body)[:600])
    assert answers == [200]
    decides_at, = commits
    if kept and not named:
        # The very transaction that supplied these figures must have seen the committed decision.
        read_at, verdict = snapshots[kept]
        assert read_at >= decides_at and verdict == "불합격", (kept, decides_at, snapshots)
        print("READ", f"{read_at - decides_at:.1f} s after the decision was committed")
        end = time.monotonic() + 30
        while name in ((now := case.api.get(path, params=params).raise_for_status().json()).get("readAt") or {}) or now["unavailable"]:
            assert time.monotonic() < end, now
            time.sleep(.2)
        named = all(item["id"] != row for item in now["items"])
    assert named, body


# ------------------------------------------------------------------ second reading: the start page and what is not ready

def listed(api):
    began = time.monotonic()
    rows = api.get("/api/v2/projects", params=dict(limit=100)).raise_for_status().json()["items"]
    return time.monotonic() - began, {row["id"]: row for row in rows}


def test_the_project_list_waits_for_no_decision_of_one_project(make):
    """No hook in the product: somebody reads the ledger of one project for four seconds and a person decides there. The decision
    keeps the lock of its project while it waits. An import keeps it for minutes."""
    import sqlite3

    from backend.tests import test_crosscheck_verdict as stand

    case = make(held_pass)
    other = case.api.post("/api/v2/projects", json=dict(name="다른 프로젝트", task="classification")).raise_for_status().json()["id"]
    listed(case.api)
    file, reading, answers = store.v2_dir(case.project) / ledger.FILE, threading.Event(), []

    def reads():
        with sqlite3.connect(file) as db:
            db.execute("begin")
            db.execute("select count(*) from decisions").fetchone()
            reading.set()
            time.sleep(4)
            db.rollback()

    def decides():
        answers.append(stand.decide(case.other, case.run, case.summary, 1, "NG", 0, override=True).status_code)

    threads = [threading.Thread(target=reads), threading.Thread(target=decides)]
    threads[0].start()
    assert reading.wait(5)
    threads[1].start()
    time.sleep(.5)
    took, rows = listed(case.api)
    for thread in threads:
        thread.join(40)
    print("LIST beside a decision", f"{took:.1f} s", answers)
    assert answers == [200] and other in rows
    compare(took < 2, True)


def test_the_project_list_waits_for_no_page_that_counts(plant, monkeypatch):  # noqa: F811
    """One ledger is being filled. Each request for the first page then sleeps on a thread of the server for its whole allowance,
    also after its page was closed. As many of them as there are threads keep the list from starting. With 150 projects twenty closed
    first pages were enough without any filling: they count on to their end (measured, see the report)."""
    files(plant, 1)
    write(plant, [photo(1, "합격")])
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
    monkeypatch.setattr(trends, "_fill_lookup", lambda db: False)
    pages, codes = [], []
    with plant.api as api:   # one event loop with its threads, as the running service has
        listed(api)
        pages = [threading.Thread(target=lambda: codes.append(api.get("/api/v2/home").status_code)) for _ in range(45)]
        for page in pages:
            page.start()
        time.sleep(1)
        took, rows = listed(api)
        for page in pages:
            page.join(60)
    print("LIST beside 45 first pages", f"{took:.1f} s")
    assert set(codes) == {200} and plant.project["id"] in rows
    compare(took < 2, True)


def test_a_look_of_the_watch_at_an_unchanged_project_is_cheap(make, monkeypatch):
    """Every project is looked at each two seconds in the process that answers the pages. While nothing changes that has to cost next
    to nothing: otherwise the time of every page grows with the projects twice, by its own work and by this."""
    import sqlite3

    case = make(held_pass)
    # The case has just written. A project counts as unchanged once its files were left alone for two seconds: until then a
    # second write within the same tick of the clock could go unseen, and every look is a whole one.
    monkeypatch.setattr(at_rest, "SETTLED", 0)
    directory = store.v2_dir(case.project)
    for _ in range(3):
        drift_watch.tick(directory)
        monkeypatch.setattr(drift_watch, "THROTTLE", 0)
    opened, connect, mine = [], sqlite3.connect, threading.get_ident()

    def counted(*args, **kwargs):
        if threading.get_ident() == mine:
            opened.append(str(args[0])[-24:])
        return connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", counted)
    began = time.thread_time()
    drift_watch.tick(directory)
    print("LOOK", len(opened), "files opened", f"{(time.thread_time() - began) * 1000:.1f} ms", opened)
    compare(len(opened) <= 1, True)


@pytest.mark.parametrize("shipped", [True, False])
def test_today_shows_no_number_of_a_project_that_is_filled(make, shipped):
    """It has photos to confirm, or a line per cause, and a line of its own once it is counted. Until then only its number stands there."""
    case = make()
    grow(case, 2, 5)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
    case.settings(passRuleRevision=7)
    other = case.api.post("/api/v2/projects", json=dict(name="다른 프로젝트", task="classification")).raise_for_status().json()["id"]
    mine, paths = case.project["id"], (case.base, f"/api/v2/projects/{other}")

    def today(base):
        return case.api.get(base + "/review", params=dict(summary=True, includeOtherProjects=True)).raise_for_status().json()

    for base in paths:   # ready: it is counted, and nothing is called unknown
        body = today(base)
        assert body["unavailable"] == {} and case.root.name in json.dumps(body) or not shipped and body["modelStops"][0]["count"] == 4
    refilled(case)
    for base in paths:
        body = today(base)
        assert body["unavailable"] == {mine: "records_preparing"}
        assert mine not in body["otherProjects"] and not body.get("modelStops") and mine not in (body.get("leftOut") or {})
        assert case.root.name not in json.dumps(body)
        assert body["counts"] == {} and body["items"] == []   # no sum that could pass for the whole
    home = case.api.get("/api/v2/home").raise_for_status().json()
    assert home["uncounted"] == [dict(projectId=mine, name=case.project["name"])]
    assert mine not in [row["projectId"] for row in home["items"]] and case.root.name not in json.dumps(home)


@pytest.mark.parametrize("path", ["home", "projects"])
def test_the_start_page_reads_rights_at_every_request(make, path):
    case = make(held_pass)
    reader = exits._person(case, "somebody", "viewer")
    user = next(u["id"] for u in case.api.app.state.accounts.users() if u["username"] == "somebody")
    key = "projectId" if path == "home" else "id"
    seen = lambda: case.project["id"] in [row[key] for row in reader.get("/api/v2/" + path).raise_for_status().json()["items"]]  # noqa: E731
    try:
        for role in ("viewer", None, "inspector", None):
            case.settings(accessMode="assigned", teamDefaultRole=None, projectRoles={str(user): role} if role else {})
            assert seen() is bool(role), role
    finally:
        reader.close()


def test_the_start_page_follows_a_decision_and_a_catalogue_put_in_place(make):
    """One folder name, another content: a decision changes the ledger, and a restore puts an earlier catalogue there."""
    import shutil

    case = make(held_pass)
    directory, mine = store.v2_dir(case.project), case.project["id"]

    def card():
        home, = [row for row in case.api.get("/api/v2/home").raise_for_status().json()["items"] if row["projectId"] == mine]
        return home["awaitingReviewCount"], listed(case.api)[1][mine]["photoCount"], listed(case.api)[1][mine]["name"]

    first = card()
    assert first[0] == 1
    kept = directory / "catalog.sqlite.kept"
    shutil.copy2(directory / "catalog.sqlite", kept)
    from backend.tests import test_crosscheck_verdict as stand
    assert stand.decide(case.other, case.run, case.summary, 1, "NG", 0, override=True).status_code == 200
    case.api.post(case.base + "/labels", json=dict(name="긁힘")).raise_for_status()
    assert card()[0] == 0
    labels = listed(case.api)[1][mine]["labels"]
    kept.replace(directory / "catalog.sqlite")
    now = listed(case.api)[1][mine]["labels"]
    assert len(now) == len(labels) - 1, (labels, now)


@pytest.mark.parametrize("cause", ["model files", "criterion", "another model"])
def test_one_number_of_a_model_wide_stop_in_the_shipped_release(make, cause):
    """This release leaves every pass to a person, photo by photo: no line per cause. The list, the search, the inspection and the first
    page count the same photos, and what is wrong with the model stands on the photo and on the page of its operation."""
    case = make()
    grow(case, 2, 5)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    if cause == "model files":
        exits.without_model_files(case)
    else:
        case.settings(**(dict(passRuleRevision=7) if cause == "criterion" else dict(activeModelId=None)))
    get = lambda path, **params: case.api.get(path, params=params).raise_for_status().json()  # noqa: E731
    summary = get(case.base + "/review", summary=True)
    assert "modelStops" not in summary and "modelStops" not in get(case.base + "/review")
    home, = [row for row in get("/api/v2/home")["items"] if row["projectId"] == case.project["id"]]
    numbers = dict(list=len(get(case.base + "/review")["items"]), today=sum(i["group"]["total"] for i in summary["items"]),
                   search=len(get(case.base + "/decision-search", verdict="재검")["items"]), home=home["awaitingReviewCount"],
                   inspection=get(case.run)["reviewCount"])
    photo = get(case.run + "/photos")["items"][0]
    print("STOP", cause, numbers, "| photo", photo["reasonCode"], photo["reasonMessage"], "| list", get(case.base + "/review")["items"][0].get("reasonText"),
          "| home", {k: home[k] for k in ("automaticPassHeld", "nextAction", "latestFieldNotice", "latestInputNotice", "passCriterion")},
          "| project", get(case.base).get("modelFilesChangedAt"), "| operation", get(case.base + "/operations-status").get("storageIssues"))
    assert set(numbers.values()) == {4}, numbers


def test_the_one_cause_of_many_photos_is_said_somewhere_above_the_photo(make):
    """The files of the operating model cannot be confirmed: that holds every photo. A person who opens the first page, the work list, the
    project or its operation has to learn it there; the photo page alone says it, one photo at a time."""
    case = make()
    grow(case, 2, 5)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    exits.without_model_files(case)
    get = lambda path, **params: case.api.get(path, params=params).raise_for_status().text  # noqa: E731
    cause = "model_files_unconfirmed"
    assert cause in get(case.run + "/photos")
    pages = {"home": get("/api/v2/home"), "today": get(case.base + "/review", summary=True), "list": get(case.base + "/review"),
             "project": get(case.base), "operation": get(case.base + "/operations-status")}
    compare([name for name, text in pages.items() if cause in text] != [], True)


def test_today_says_that_a_project_is_being_prepared(plant, monkeypatch):  # noqa: F811
    """The same word is given for a damaged file. A person cannot tell "in a moment" from "somebody has to look"."""
    files(plant, 1)
    write(plant, [photo(1, "합격")])
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
    stall(monkeypatch)
    body = plant.api.get(plant.base + "/review", params=dict(summary=True, includeOtherProjects=True)).raise_for_status().json()
    assert list(body["unavailable"]) == [plant.project["id"]]
    compare(body["unavailable"][plant.project["id"]], "records_preparing")


# ------------------------------------------------------------------ third reading: the warning about the files, and what never ends

UNCONFIRMED = "model_files_unconfirmed"


def warned(case):
    """The warning on 오늘, on the work list and on the page of the operation. All three say the same."""
    mine = case.project["id"]
    said = [queue(case, **params).get("modelWarnings", {}).get(mine) for params in (
        dict(summary=True, includeOtherProjects=True), {}, dict(kind="second", source="inspection", summary=True))]
    assert len(set(said)) == 1, said
    return said[0]


def unnamed_files(case):
    """No record of the ledger says which files judged its photo. The body is changed, and the index follows."""
    with ledger.connection(store.v2_dir(case.project)) as db:
        db.execute("update mes.decisions set body=json_remove(body,'$.passBasis.modelFingerprint')")
        db.commit()
    whole(case.project)


@pytest.mark.parametrize("indexed", [True, False])
def test_the_warning_takes_no_photo_from_a_list_a_count_or_the_search(make, indexed):
    case = make()
    grow(case, 2, 5)
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)

    def seen():
        get = lambda path, **params: case.api.get(path, params=params).raise_for_status().json()  # noqa: E731
        home, = [row for row in get("/api/v2/home")["items"] if row["projectId"] == case.project["id"]]
        return (sorted(item["id"] for item in queue(case)["items"]), queue(case)["counts"], queue(case, summary=True)["counts"],
                sorted(row["decisionId"] for row in get(case.base + "/decision-search", verdict="재검")["items"]),
                home["awaitingReviewCount"], get(case.run)["reviewCount"])

    before = seen()
    assert len(before[0]) == len(before[3]) == before[4] == before[5] == 4 and warned(case) is None
    if indexed:
        unnamed_files(case)
    else:
        case.record(lambda row: row["passBasis"].pop("modelFingerprint"))
    assert warned(case) == UNCONFIRMED
    assert seen() == before
    assert "modelStops" not in queue(case) and "modelStops" not in queue(case, summary=True)


def test_a_deleted_inspection_does_not_hide_the_warning_of_the_others(make):
    """One photo speaks for all that were judged alike. The one that is asked lies in a deleted inspection: four others still wait."""
    case = make()
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    run = "0" * len(case.root.name)   # the first of its group in the index
    with ledger.connection(store.v2_dir(case.project)) as db:
        body = json.loads(db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()[0])
        item = dict(body, decisionId=run + "-1", runId=run, rowId=1, pixels="f" * 64)
        db.execute("insert into mes.decisions(id,at,body) values(?,?,?)", (item["decisionId"], item.get("time"), json.dumps(item)))
        trends.record(db, item)
        db.commit()
    grow(case, 2, 5)
    unnamed_files(case)
    case.settings(archivedInspections={run: dict(at="2026-12-30T00:00:00+00:00", deletedAt="2026-12-30T00:00:00+00:00")})
    assert totals(case) == (4, 0)
    compare(warned(case), UNCONFIRMED)


def test_the_warning_is_given_for_records_of_an_earlier_version(make):
    """Before a record kept its basis the inspection kept it. The page of the photo reads it there and names the files."""
    case = make()
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    exits.without_model_files(case)
    case.record(lambda row: row.pop("passBasis"))
    whole(case.project)
    photo, = case.api.get(case.run + "/photos").raise_for_status().json()["items"]
    assert photo["reasonCode"] == UNCONFIRMED and totals(case) == (1, 0)
    compare(warned(case), UNCONFIRMED)


def test_no_warning_asks_for_photos_when_none_waits(make):
    """"Check the photos one by one": the files of all of them are gone, and the list is empty."""
    case = make()
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    unnamed_files(case)
    (case.root / "1").unlink()
    assert totals(case) == (0, 0)
    compare(warned(case), None)


def test_the_files_of_the_model_are_not_read_while_the_ledger_is_held(make):
    """After a start the first question reads every file of the model. Nobody can store a decision meanwhile."""
    import sqlite3
    from backend.api.v2 import model_binding

    case = make()
    case.monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    path, read, held = store.v2_dir(case.project) / ledger.FILE, model_binding.fingerprint, []

    def looked(*args):
        db = sqlite3.connect(path, timeout=0, isolation_level=None)
        try:
            db.execute("begin exclusive")
            db.execute("rollback")
            held.append(False)
        except sqlite3.OperationalError:
            held.append(True)
        finally:
            db.close()
        return read(*args)

    case.monkeypatch.setattr(model_binding, "fingerprint", looked)
    assert totals(case) == (1, 0)
    compare(any(held), False)


@pytest.mark.parametrize("size", ["small", "large"])
def test_a_preparation_that_fails_is_not_called_a_preparation(plant, monkeypatch, size):  # noqa: F811
    """The index cannot be written: a full disk, a file without the right to write. The loop of the server fails at each try, and
    waiting ends nothing. A short ledger is tried by the request itself, which meets the fault. Of a longer one only the loop knows."""
    import logging
    from types import SimpleNamespace

    files(plant, 1, 2, 3)
    write(plant, [photo(n, "합격") for n in (1, 2, 3)])
    whole(plant.project)
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
        db.execute("create trigger mes.no_room before update on trend_lookup_fill begin select raise(abort,'no room'); end")
        db.commit()
    if size == "large":
        monkeypatch.setattr(trends, "FILL_CHUNK", 2)
    monkeypatch.setattr(trends, "FILL_SECONDS", .6)
    monkeypatch.setattr(review_queue.carried, "checking", lambda _: None)
    monkeypatch.setattr(pass_stops, "starting", lambda _: False)
    failed, stop = threading.Event(), threading.Event()

    class Heard(logging.Handler):
        def emit(self, record):
            if "Could not index decisions" in record.getMessage():
                failed.set()

    heard, log = Heard(), logging.getLogger(trends.__name__)
    log.addHandler(heard)
    app = SimpleNamespace(state=SimpleNamespace(inspection_shutdown=stop, project_dir=plant.directory.parent.parent))
    thread = trends.start_filling(app)
    try:
        assert failed.wait(30), "the loop did not meet the fault"
        body = plant.api.get(plant.base + "/review", params=dict(summary=True, includeOtherProjects=True)).raise_for_status().json()
    finally:
        stop.set()
        thread.join(30)
        log.removeHandler(heard)
    compare(body["unavailable"], {plant.project["id"]: "unavailable"})


# ------------------------------------------------------------------ the repairs of LR8 and LR9

def test_the_project_list_waits_for_no_page_of_today_that_counts(plant, monkeypatch):  # noqa: F811
    """The same as beside the first page. 오늘 asks for all projects too, waits for the ledger that is filled on a thread of the
    server, and has no room of its own: 45 of them keep the list from starting."""
    files(plant, 1)
    write(plant, [photo(1, "합격")])
    with ledger.connection(plant.directory) as db:
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
    monkeypatch.setattr(trends, "_fill_lookup", lambda db: False)
    codes, ask = [], dict(summary=True, includeOtherProjects=True)
    with plant.api as api:
        listed(api)
        pages = [threading.Thread(target=lambda: codes.append(api.get(plant.base + "/review", params=ask).status_code)) for _ in range(45)]
        for page in pages:
            page.start()
        time.sleep(1)
        took, rows = listed(api)
        for page in pages:
            page.join(60)
    print("LIST beside 45 pages of today", f"{took:.1f} s")
    assert set(codes) == {200} and plant.project["id"] in rows
    compare(took < 2, True)


def test_a_closed_page_of_today_ends_at_the_next_project(plant, monkeypatch):  # noqa: F811
    """Its client leaves while the first project is read. Nobody waits for the others."""
    for number in range(5):
        plant.api.post("/api/v2/projects", json=dict(name=f"프로젝트 {number}", task="classification")).raise_for_status()
    read, asked = review_queue._read_queue, []

    def reads(project, request, **given):
        asked.append(project["id"])
        page = trends.record_wait.current()
        assert page is not None
        page.gone.set()   # as the connection says it (``record_wait._Reading._listening``)
        return read(project, request, **given)

    monkeypatch.setattr(review_queue, "_read_queue", reads)
    plant.api.get(plant.base + "/review", params=dict(summary=True, includeOtherProjects=True))
    assert asked[0] == plant.project["id"]
    compare(len(asked), 1)


@pytest.mark.parametrize("written", ["once", "all the time"])
def test_what_a_look_costs_with_the_two_seconds_of_the_product(make, monkeypatch, written):
    """``SETTLED`` as it ships. After a write the looks are whole ones until the files were left alone for two seconds. Then a look opens
    nothing. A project that is written to more often than that has whole looks only, one each two seconds, as before the repair."""
    import os
    import sqlite3

    assert at_rest.SETTLED == 2 * 10**9
    case = make(held_pass)
    directory = store.v2_dir(case.project)
    monkeypatch.setattr(drift_watch, "THROTTLE", 0)
    opened, connect, mine = [], sqlite3.connect, threading.get_ident()

    def counted(*args, **kwargs):
        if threading.get_ident() == mine:
            opened.append(str(args[0])[-24:])
        return connect(*args, **kwargs)

    def look():
        if written == "all the time":
            os.utime(directory / ledger.FILE)
        opened.clear()
        began = time.thread_time()
        drift_watch.tick(directory)
        return len(opened), round((time.thread_time() - began) * 1000, 2)

    for _ in range(3):
        drift_watch.tick(directory)
    monkeypatch.setattr(sqlite3, "connect", counted)
    os.utime(directory / ledger.FILE)
    within = [look() for _ in range(3)]
    time.sleep(2.2)
    after = [look() for _ in range(4)]
    print("LOOK (files, ms)", written, "within two seconds", within, "| later", after)
    assert all(files > 1 for files, _ in within)
    assert after[0][0] > 1   # the first look at files at rest is a whole one
    assert all((files > 1) if written == "all the time" else files == 0 for files, _ in after[1:])


@pytest.mark.parametrize("change", ["criterion", "decision", "ledger put back"])
def test_the_resting_watch_sees_the_next_change(make, monkeypatch, change):
    """The next look after a change is a whole one, also when the times of the file are those of the earlier one."""
    import shutil

    case = make(held_pass)
    monkeypatch.setattr(at_rest, "SETTLED", 0)
    monkeypatch.setattr(drift_watch, "THROTTLE", 0)
    directory = store.v2_dir(case.project)
    kept = directory / "ledger.kept"
    shutil.copy2(directory / ledger.FILE, kept)
    for _ in range(3):
        drift_watch.tick(directory)
    begun = time.monotonic()
    assert drift_watch._still(directory, at_rest.records(directory), begun)
    if change == "criterion":
        case.settings(passRuleRevision=7)
    elif change == "decision":
        case.record(lambda row: row.update(name="late.png"))
    else:
        kept.replace(directory / ledger.FILE)
    assert not drift_watch._still(directory, at_rest.records(directory), time.monotonic())
