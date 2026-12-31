"""The daily totals include the latest line request, even beyond ten pages."""
from contextlib import closing
import csv
import io
import json
import sqlite3

import pytest

from backend.api.v2 import carried, operation_trends, store
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_v2_operation_trends import line, seed


DAY = {"start": "2026-12-05T00:00:00+09:00", "end": "2026-12-06T00:00:00+09:00"}
FIRST = "2026-12-04T15:00:00+00:00"
LAST = "2026-12-05T14:59:59.999999+00:00"


def test_summary_includes_last_line_and_watch_beyond_ten_pages(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    with ledger.connection(directory) as db:
        base = dict(line("batch-1", "불합격", when=FIRST), source="run", runId="batch")
        db.executemany("insert into mes.decisions values(?,?,?)",
                       ((f"batch-{i}", FIRST, json.dumps(dict(base, decisionId=f"batch-{i}")))
                        for i in range(1, 10001)))
        for row in (
            dict(line("input-one-1", "재검", when=FIRST), source="watch"),
            dict(line("input-one-2", "재검", when=LAST), source="watch"),
            line("final", "불합격", when=LAST),
            line("before", "합격", when="2026-12-04T14:59:59.999999+00:00"),
            line("midnight", "합격", when="2026-12-05T15:00:00.000000+00:00"),
            line("after", "합격", when="2026-12-05T15:00:01+00:00"),
            dict(line("trial-1", "합격", when=LAST, trial=True), source="run"),
        ):
            ledger.save(db, row)
    # The 10,000 records were written past the index. A request helps to read them for some seconds at most and then says
    # that they are being prepared. The running server reads the rest behind the pages. Once that is done, one request answers.
    first = api.get(f"/api/v2/projects/{pid}/decision-summary", params=DAY)
    assert first.status_code == 200 or (first.status_code, first.json()["code"]) == (503, "records_preparing"), first.text
    with ledger.connection(directory) as db:
        while operation_trends.prepare(db, directory=directory) is not None or not operation_trends._fill_lookup(db):
            pass
    response = api.get(f"/api/v2/projects/{pid}/decision-summary", params=DAY)
    assert response.status_code == 200, response.text
    assert first.status_code == 503 or first.json() == response.json()
    assert response.json() == dict(inspected=10003, passed=0, failed=10001, sorted=0, waiting=2,
                                   confirmed=0, quick=0, trial=1, lineLast=LAST, lastByWatch={"input-one": LAST}, unreadable=[],
                                   unreadableLines=[], unreadableFailed=[],
                                   uncounted=0, uncountedRecords=[], humanPasses=dict(withoutEnlargement=0, unknownScale=0))
    assert len(response.content) < 500


def test_last_request_uses_the_instant_not_fractional_precision_or_offset(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    latest = "2026-12-05T04:00:00.000001Z"
    with ledger.connection(directory) as db:
        for i, at in enumerate(("2026-12-05T04:00:00Z", latest, "2026-12-05T13:00:00+09:00")):
            ledger.save(db, line(f"line-{i}", "불합격", when=at))
            ledger.save(db, dict(line(f"folder-{i}", "불합격", when=at), source="watch"))
    summary = api.get(f"/api/v2/projects/{pid}/decision-summary", params=DAY).json()
    assert (summary["inspected"], summary["lineLast"], summary["lastByWatch"]) == (
        6, "2026-12-05T04:00:00.000001+00:00", {"folder": "2026-12-05T04:00:00.000001+00:00"})


def test_transferred_decisions_are_not_new_confirmation_or_review_candidates(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    original = dict(sourceRun="origin", decision="OK", reviewer="reviewer", reviewedAt=FIRST)
    with ledger.connection(directory) as db:
        for i, carry in enumerate((dict(decisionSourceRun="origin"), dict(carriedDecision=original))):
            item = line(f"carried-{i}", "합격", human="OK", when=FIRST, **carry)
            ledger.save(db, dict(item, source="run", overrideHistory=[dict(decision="OK", at=FIRST)]))
        for i, event in enumerate((dict(actor="reviewer"), dict(event="undo", decision="NG"))):
            item = line(f"old-{i}", "불합격", human="NG", when=FIRST)
            ledger.save(db, dict(item, source="watch", overrideHistory=[event]))
    path = f"/api/v2/projects/{pid}"
    summary = api.get(path + "/decision-summary", params=DAY).json()
    assert (summary["inspected"], summary["confirmed"]) == (4, 1)
    assert api.get(path + "/decisions?reviewedOnly=true").json()["items"] == []
    assert len(api.get(path + "/decisions").json()["items"]) == 4


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("damage", [
    {"source": "unknown"}, {"trial": 1}, {"trial": "false"}, {"modelId": []}, {"modelId": ""},
    {"time": "2026-12-05T02:10:00+00:00"}, {"time": "2026-12-05T24:00:00Z"},
    {"overrideHistory": {}}, {"overrideHistory": ["NG"]}, {"overrideHistory": [None]},
    {"decisionId": "other"}, {"verdict": "unrecognized"},
], ids=["source", "integer-trial", "string-trial", "model-type", "missing-model", "inconsistent-time",
        "invalid-hour", "history-type", "history-event", "empty-event", "inconsistent-id", "verdict"])
def test_a_damaged_record_of_the_day_is_named_and_keeps_the_others_from_nobody(server, damage):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    with ledger.connection(directory) as db:
        ledger.save(db, line("valid", "합격", when=FIRST))
        row = line("damaged", "불합격", when=FIRST)
        row.update(damage)
        db.execute("insert into mes.decisions values(?,?,?)", ("damaged", FIRST, json.dumps(row)))
    response = api.get(f"/api/v2/projects/{pid}/decision-summary", params=DAY)
    if damage.keys() & {"modelId", "trial", "verdict"}:
        # We can attribute the row to this day. Count the explicit rejection,
        # otherwise hold the unreadable verdict. Name it in either case.
        counts = response.raise_for_status().json()
        assert counts["inspected"] == 2 and counts["unreadable"] == ["damaged"]
        assert counts["unreadableLines"] == ["damaged"]
        assert counts["unreadableFailed"] == ([] if "verdict" in damage else ["damaged"])
        result = api.get(f"/api/v2/projects/{pid}/decision-search", params=dict(q="damaged", field="decision"))
        assert [d["decisionId"] for d in result.raise_for_status().json()["items"]] == ["damaged"]
        assert (counts["failed"], counts["waiting"]) == ((0, 1) if "verdict" in damage else (1, 0))
    else:
        # S101. Nobody can say of which day it is, whose it is or what was decided last: it is in no count, and named.
        counts = response.raise_for_status().json()
        assert (counts["uncounted"], counts["uncountedRecords"], counts["unreadable"]) == (1, ["damaged"], [])
        assert (counts["inspected"], counts["passed"], counts["failed"], counts["waiting"], counts["confirmed"]) == (1, 1, 0, 0, 0)


@pytest.mark.parametrize("body", [b'{"name": "\xff"}', b"[]", b"7"], ids=["damaged byte", "list", "number"])
def test_a_row_of_the_day_that_is_no_record_is_named_too(server, body):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    with ledger.connection(directory) as db:
        ledger.save(db, line("valid", "불합격", when=FIRST))

    def counted():
        counts = api.get(f"/api/v2/projects/{pid}/decision-summary", params=DAY).raise_for_status().json()
        return tuple(counts[key] for key in ("inspected", "failed", "waiting", "uncounted", "uncountedRecords"))

    assert counted() == (1, 1, 0, 0, [])
    with ledger.connection(directory) as db:   # damaged after the comparison of the start
        db.execute("insert into mes.decisions values(?,?,cast(? as text))", ("no-record", FIRST, body))
    assert counted() == (1, 1, 0, 1, ["no-record"])
    carried.ask_again(directory, "text")   # the next comparison puts a re-check in its place (R467)
    assert counted() == (2, 1, 1, 0, [])


def test_the_files_say_which_decisions_are_of_a_deleted_inspection(server):
    """S341. The records of a deleted inspection stay in the ledger, and the page, the CSV and the JSON lines say so of each."""
    app, api = server
    pid, project, directory, ledger = seed(app, api)
    with ledger.connection(directory) as db:
        for name, source in (("gone-1", "run"), ("kept-1", "run"), ("line", "api")):
            ledger.save(db, dict(line(name, "불합격", when=FIRST), source=source, inspectionDeleted=True))   # a record cannot say it itself
    with store.transaction(project) as state:
        state.setdefault("archivedInspections", {})["gone"] = dict(deletedAt=LAST)
        state["archivedInspections"]["kept"] = dict(at=LAST)
    path = f"/api/v2/projects/{pid}/decisions"
    page = {row["decisionId"]: row.get("inspectionDeleted") for row in api.get(path).raise_for_status().json()["items"]}
    assert page == {"gone-1": True, "kept-1": None, "line": None}
    lines = [json.loads(text) for text in api.get(path, params=dict(format="jsonl")).raise_for_status().text.splitlines()]
    assert {row["decisionId"]: row.get("inspectionDeleted") for row in lines} == page
    table = csv.DictReader(io.StringIO(api.get(path, params=dict(format="csv")).raise_for_status().content.decode("utf-8-sig")))
    assert {row["판정 번호"]: row["삭제한 검사"] for row in table} == {"gone-1": "삭제한 검사의 기록", "kept-1": "", "line": ""}


def history(photo, decision, **more):
    return [dict(pid=photo, revision=1, event="decision", previous=None, decision=decision, actor="reviewer", at=FIRST, **more)]


@pytest.mark.usefixtures("opened_release")
def test_summary_counts_current_direct_decisions_and_frozen_categories(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    root = directory / "inspections" / "categories"
    root.mkdir(parents=True)
    with closing(sqlite3.connect(root / "run.sqlite")) as run, run:
        run.execute("create table run(spec text)")
        run.execute("insert into run values(?)", (json.dumps({"mode": "sorting"}),))
    rows = [
        dict(line("categories-1", "재검", model_verdict=None, reasons=["no_verdict"], prediction="재검"), source="run"),
        dict(line("categories-2", "불합격", human="NG"), source="run", overrideHistory=history(2, "NG")),
        dict(line("categories-3", "재검", human="OK", reasons=["changed_evidence"]), source="run",
             overrideHistory=history(3, "OK")),
        dict(line("categories-4", "불합격", human="NG"), source="run",
             overrideHistory=history(4, "NG", closureReason="처리 불가")),
        dict(line("new-1", "분류 · 합격", sorting=True), source="watch"),
        dict(line("new-2", "분류 · 재검", sorting=True), source="watch",
             overrideHistory=history(2, "재검")),
        dict(line("new-3", "재검"), source="watch",
             overrideHistory=[*history(3, "NG"), dict(history(3, None)[0], event="undo", revision=2, previous="NG")]),
        dict(line("new-4", "합격", human="OK"), source="run", carriedDecision={"decision": "OK"}),
        # A reject taken back does not bring the model's pass back: the record waits for a person.
        dict(line("undone", "재검", reasons=["REVIEW"]), initialVerdict="합격", initialReasons=["OK"], overrideHistory=[
            dict(actor="reviewer", at=FIRST, revision=1, decision="NG", previous=None),
            dict(actor="reviewer", at=FIRST, revision=2, event="undo", decision=None, previous="NG")]),
        dict(line("manual", "합격", human="OK"), overrideHistory=[dict(revision=1, decision="OK", previous=None, actor="reviewer", at=FIRST)]),
    ]
    with ledger.connection(directory) as db:
        for row in rows:
            ledger.save(db, dict(row, time=FIRST))
    api.get(f"/api/v2/projects/{pid}/decision-summary", params=DAY)   # the first request compares the records
    with ledger.connection(directory) as db:
        before = db.execute("select body from mes.decisions order by id").fetchall()
    response = api.get(f"/api/v2/projects/{pid}/decision-summary", params=DAY)
    assert response.status_code == 200, response.text
    assert response.json() == dict(inspected=10, passed=2, failed=1, sorted=4, waiting=3,
                                   confirmed=4, quick=0, trial=0, lineLast=FIRST, lastByWatch={"new": FIRST}, unreadable=[],
                                   unreadableLines=[], unreadableFailed=[],
                                   uncounted=0, uncountedRecords=[], humanPasses=dict(withoutEnlargement=0, unknownScale=1))
    with ledger.connection(directory) as db:
        assert before == db.execute("select body from mes.decisions order by id").fetchall()


def test_daily_records_reverse_the_full_cursor_order_including_timestamp_ties(server):
    app, api = server
    pid, _, directory, ledger = seed(app, api)
    with ledger.connection(directory) as db:
        for n, when in enumerate([FIRST, FIRST, LAST, LAST, "2026-12-05T15:00:00+00:00"]):
            ledger.save(db, line(f"row-{n}", "재검", when=when))
    path = f"/api/v2/projects/{pid}/decisions"

    def ids(page):
        assert page.status_code == 200, page.text
        return [row["decisionId"] for row in page.json()["items"]]

    assert ids(api.get(path, params=DAY)) == ["row-0", "row-1", "row-2", "row-3"]
    query = dict(DAY, limit=1, newestFirst=True)
    page = api.get(path, params=query)
    assert ids(page) == ["row-3"]
    after = page.json()["nextCursor"]
    assert after == "row-3"
    with ledger.connection(directory) as db:
        ledger.save(db, line("row-5", "재검", when=LAST))
    rest = api.get(path, params=dict(query, after=after, limit=3))
    assert ids(rest) == ["row-2", "row-1", "row-0"]
    assert rest.json()["nextCursor"] is None
    download = api.get(path, params=dict(query, format="jsonl", limit=2))
    assert [json.loads(row)["decisionId"] for row in download.text.splitlines()] == ["row-5", "row-3"]
    assert download.headers["X-Next-Cursor"] == "row-3"


@pytest.mark.parametrize("end", ["2026-12-04", "2026-12-05", "2026-12-07", "invalid"])
def test_summary_requires_a_bounded_day(server, end):
    app, api = server
    pid, *_ = seed(app, api)
    path = f"/api/v2/projects/{pid}/decision-summary"
    assert api.get(path, params={"start": "2026-12-05", "end": end}).status_code == 422


def test_summary_accepts_a_day_with_fall_back(server):
    app, api = server
    pid, *_ = seed(app, api)
    day = {"start": "2026-11-01T00:00:00-04:00", "end": "2026-11-02T00:00:00-05:00"}
    response = api.get(f"/api/v2/projects/{pid}/decision-summary", params=day)
    assert response.status_code == 200, response.text
    assert response.json() == dict(inspected=0, passed=0, failed=0, sorted=0, waiting=0,
                                   confirmed=0, quick=0, trial=0, lineLast=None, lastByWatch={}, unreadable=[],
                                   unreadableLines=[], unreadableFailed=[],
                                   uncounted=0, uncountedRecords=[], humanPasses=dict(withoutEnlargement=0, unknownScale=0))
