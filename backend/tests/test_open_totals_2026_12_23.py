"""No total, file or list is closed because a photo waits for its second person (screen walk of 2026-12-23, 1-1 to 1-3).

Whoever is not shown a waiting first verdict gets the totals with that photo undecided. A manager who holds the
second check finds each photo once in what is left to do. A record without a model number does not close a list.
"""
from contextlib import closing
import csv
import io
import json
import os
import re
import sqlite3
import time

import pytest

from backend.api.v2 import calibration, decision_records, inspection, reader_view, store
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, project_of, stand_in, terminal, upload
from backend.tests.test_review_claude_guard_2026_12_22 import comparable
from backend.tests.test_review_pace_2026_12_20 import act, second_item
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

NAMES = ["a.png", "b.png", "c.png"]


@pytest.fixture
def three(team, monkeypatch):
    """Three photos in re-check. ``by`` changes the person, ``first`` is the first opinion of the administrator."""
    app, api = team
    api.headers.update(login(api, "admin"))
    stand_in(monkeypatch, held_pass)
    _, base, project = goodbad(app.state.core, api, "열린 집계")
    assign(app, api, base)
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    run = upload(api, base, NAMES)
    summary = terminal(api, run)
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")

    def by(name, role=None):
        if role:
            api.headers.update(login(api, "admin"))
            api.put(base + "/access/assignment", json=dict(userId=member, role=role)).raise_for_status()
        api.headers.update(login(api, name))

    def first(pid, verdict):
        by("admin")
        decide(api, run, summary, pid, verdict, 0).raise_for_status()
    return api, base, run, by, first, project


def report(api, base, run):
    """The files of a new inspection report, without what differs between any two reports."""
    job = api.post(run + "/reports").raise_for_status().json()
    deadline = time.monotonic() + 45
    while job["state"] in ("accepted", "running"):
        assert time.monotonic() < deadline
        time.sleep(.05)
        job = api.get(f"{base}/report-jobs/{job['id']}").json()
    assert job["state"] == "completed", job
    answer = api.get(f"{base}/report-jobs/{job['id']}/html")
    answer.raise_for_status()
    text = comparable(answer, base.rsplit("/", 1)[1])[1]
    return re.sub(r"RPT-\w+", "RPT", text)


@pytest.mark.parametrize("role", ["inspector", "viewer", "labeller"])
def test_an_inspection_report_counts_a_waiting_photo_as_undecided(three, role):
    api, base, run, by, first, _ = three
    first(1, "NG")
    by("member", role)
    before = report(api, base, run)
    first(2, "OK")
    first(3, "NG")
    by("member")
    assert report(api, base, run) == before
    by("admin")
    assert report(api, base, run) != before  # who gave the opinions reads them in the report


def test_a_report_shows_only_the_answers_on_areas_that_the_reader_may_know(three):
    api, base, run, by, first, project = three
    first(1, "NG")
    jid = run.rsplit("/", 1)[1]
    path = inspection.home(project) / jid / "run.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table if not exists region_decisions(id integer primary key,pid,evidenceHash,previous,decision,actor,at)")
        rows = [(1, "h", None, "confirm", "admin", "2026-12-22T01:00:00Z"), (1, "h", "confirm", "dismiss", "member", "2026-12-22T02:00:00Z"),
                (1, "h", "dismiss", None, "admin", "2026-12-22T03:00:00Z"), (1, "h", None, "confirm", "member", "2026-12-22T04:00:00Z")]
        db.executemany("insert into region_decisions(pid,evidenceHash,previous,decision,actor,at) values(?,?,?,?,?,?)", rows)
    seen = reader_view.Seen(project, store.metadata(project)[0], "member")
    with inspection.connection(path.parent) as db:
        told = [(row["actor"], row["previous"], row["decision"]) for row in seen.region_rows(db, jid)]
    # Neither the answers of the first person nor that there were any.
    assert [(actor, decision) for actor, _, decision in told] == [("member", "dismiss"), ("member", "confirm")]
    assert [previous for _, previous, _ in told] == [None, "dismiss"], told


def test_a_copy_puts_a_waiting_photo_with_the_ones_to_check(three, tmp_path):
    """A person who may start a copy but is not shown the waiting verdict gets the folders of what they see."""
    api, base, run, by, first, project = three
    first(1, "NG")
    seen = reader_view.Seen(project, store.metadata(project)[0], "member")
    root = inspection.home(project) / run.rsplit("/", 1)[1]
    copied = {}
    for name, view in (("theirs", seen), ("stored", None)):
        (tmp_path / name).mkdir()
        folder = os.open(tmp_path / name, os.O_RDONLY | os.O_DIRECTORY)
        try:
            copied[name] = inspection.sorted_copy(root, name, folder, project_name="p", unprocessed=0, seen=view)["copied"]
        finally:
            os.close(folder)
    assert copied == dict(theirs={"재검": 3}, stored={"불합격": 1, "재검": 2})


def candidates(api, base, run):
    row = api.get(run + "/photos").json()["items"][0]
    sent = api.post(base + "/field/candidates", json=dict(
        decisionId=f"{run.rsplit('/', 1)[1]}-1", decisionRevision=row["decisionRevision"]))
    sent.raise_for_status()


def test_the_field_summary_opens_and_counts_a_waiting_photo_as_undecided(three):
    """The summary of what was learnt in the field is open to everyone. A photo sent to the labels before its second
    check is counted, without the verdict that is not shown to this person."""
    api, base, run, by, first, _ = three
    first(1, "NG")
    candidates(api, base, run)
    assert api.get(base + "/field").raise_for_status().json()["byDecision"] == {"NG": 1}
    for role in ("inspector", "viewer"):
        by("member", role)
        told = api.get(base + "/field").raise_for_status().json()
        assert told["byDecision"] == {"unknown": 1} and told["byAgreement"] == {"unknown": 1}, told
    by("member", "manager")
    assert api.get(base + "/field").raise_for_status().json()["byDecision"] == {"NG": 1}
    act(api, base, second_item(api, base), "claim").raise_for_status()
    assert api.get(base + "/field").raise_for_status().json()["byDecision"] == {"unknown": 1}
    act(api, base, second_item(api, base), "decide", verdict="NG").raise_for_status()
    for role in ("manager", "inspector"):
        by("member", role)
        assert api.get(base + "/field").raise_for_status().json()["byDecision"] == {"NG": 1}


def test_a_photo_that_waits_unseen_is_refused_by_name_for_the_comparison_set(three):
    """The set is frozen from what a person sees; the refusal is about the one photo and says what to do."""
    api, base, run, by, first, _ = three
    first(1, "NG")
    did = run.rsplit("/", 1)[1] + "-1"
    by("member", "manager")
    act(api, base, second_item(api, base), "claim").raise_for_status()
    refused = api.post(base + "/field/holdout", json=dict(decisionIds=[did], decisionRevisions={did: 1}))
    assert refused.status_code == 409 and refused.json()["code"] == "invalid_holdout", refused.text
    assert "두 사람 확인을 마치지 않아" in refused.json()["message"] and "NG" not in refused.text


def test_calibration_uses_the_older_confirmation_a_waiting_one_would_replace(three):
    """An unseen decision on the same photo leaves the numbers of the person as they were: neither the confirmation it
    replaces nor the count of photos left out tells of it. Managers see that one is left out."""
    api, base, run, by, first, project = three
    first(1, "NG")
    by("member", "manager")
    act(api, base, second_item(api, base), "claim").raise_for_status()
    act(api, base, second_item(api, base), "decide", verdict="NG").raise_for_status()
    first(2, "OK")
    jid = run.rsplit("/", 1)[1]
    with decision_records.connection(store.v2_dir(project)) as db:
        for pid in (1, 2):  # one photo inspected twice, the second time by the first person alone
            body = json.loads(db.execute("select body from mes.decisions where id=?", (f"{jid}-{pid}",)).fetchone()[0])
            body.update(photoHash="f" * 64, score=.9, prediction="OK")
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(body, ensure_ascii=False), body["decisionId"]))
    state = store.metadata(project)[0]
    for seen, confirmed, left_out in ((reader_view.Seen(project, state, "member"), 1, 0), (None, 0, 1)):
        unverified = set()
        with decision_records.connection(store.v2_dir(project)) as db:
            if seen:
                seen.ledger(db)
            rows, _ = calibration.confirmed_rows(db, "model", {"OK"}, state, unverified=unverified)
        assert (len(rows), len(unverified)) == (confirmed, left_out)


# ------------------------------------------------------------------ 1-2: one photo, one place in what is left to do


def left(api, base, run):
    """What is left to do as the operation page adds it up: re-checks of the inspections, and second checks."""
    row, = api.get(base + "/inspections").json()["items"]
    second = [item for item in api.get(base + "/review").json()["items"] if item["kind"] == "second"]
    assert api.get(run).json().get("awaitingSecondCount") == row.get("awaitingSecondCount")
    waits = row.get("awaitingSecondCount")
    open_ = row["reviewCount"] - (row.get("unconfirmedPassCount") or 0 if waits is None else waits)
    project = next(p for p in api.get("/api/v2/home").json()["items"] if base.endswith(p["projectId"]))
    assert project["awaitingReviewCount"] == open_  # the start screen adds the same way
    return open_, len(second)


@pytest.mark.parametrize("verdict", ["OK", "NG"])
def test_the_two_lines_of_what_is_left_add_up_to_the_photos(three, verdict):
    """An administrator, a manager with or without a second check, and an inspector find the same total."""
    api, base, run, by, first, _ = three
    by("member", "manager")
    for pid in (1, 2):
        decide(api, run, api.get(run).json(), pid, verdict, 0).raise_for_status()
    by("admin")
    assert left(api, base, run) == (1, 2)
    item = next(item for item in api.get(base + "/review").json()["items"] if item["kind"] == "second")
    act(api, base, item, "claim").raise_for_status()
    held = api.get(run).json()
    assert (held["reviewCount"], held["awaitingSecondCount"], held["counts"]) == (3, 2, {"REVIEW": 3})
    assert left(api, base, run) == (1, 2)
    look(api, run, int(item["photoId"]))
    act(api, base, item, "decide", verdict=verdict).raise_for_status()
    assert left(api, base, run) == (1, 1)


def test_an_inspector_finds_the_waiting_photos_among_the_re_checks_only(three):
    api, base, run, by, first, _ = three
    first(1, "OK")
    first(2, "NG")
    by("member")
    assert left(api, base, run) == (3, 0)
    assert "awaitingSecondCount" not in api.get(run).json() or api.get(run).json()["awaitingSecondCount"] is None


# ------------------------------------------------------------------ 1-3: a record without a model number


@pytest.mark.parametrize("name,role", [("member", "inspector"), ("member", "viewer"), ("member", "manager"), ("admin", None)])
@pytest.mark.parametrize("missing", [False, True], ids=["empty", "absent"])
def test_a_record_without_a_model_number_does_not_close_the_list(three, name, role, missing):
    api, base, run, by, first, project = three
    identifier = run.rsplit("/", 1)[1] + "-2"
    with decision_records.connection(store.v2_dir(project)) as db:
        body = json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
        body.update(modelId=None, modelDisplayName=None)
        if missing:
            del body["modelId"], body["modelDisplayName"]
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(body, ensure_ascii=False), identifier))
    by(name, role)
    listed = api.get(base + "/decisions")
    assert listed.status_code == 200, listed.text
    rows = {row["decisionId"]: row for row in listed.json()["items"]}
    assert len(rows) == 3 and rows[identifier]["modelDisplayName"] == "학습 모델"
    table = api.get(base + "/decisions?format=csv")
    assert table.status_code == 200 and len(list(csv.reader(io.StringIO(table.text)))) == 4
    assert len(api.get(base + "/decisions?format=jsonl").raise_for_status().text.splitlines()) == 3
    # The search leaves out a record it cannot place (``operation_trends``); it does not fail on it.
    found = api.get(base + "/decision-search?q=.png").raise_for_status().json()["items"]
    assert len(found) == (3 if missing else 2)
