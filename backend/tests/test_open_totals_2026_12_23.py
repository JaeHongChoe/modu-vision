"""No total and no list is closed because a photo waits for its second person (screen walk of 2026-12-23, 1-1 to 1-3).

Every reader gets the same verdict and the same totals: a reject counts at once, a waiting pass is a re-check. What the
first person said is left out for whoever can still decide second; a report, which says it, is
refused to them. Each photo is once in what is left to do. A record
without a model number does not close a list.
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

from backend.api.v2 import decision_records, inspection, store
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, stand_in, terminal, upload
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


def refused_report(api, base, run, issued):
    """No report is made for this person, and one that somebody else had made is not handed out to them either."""
    for answer in (api.post(run + "/reports"), api.get(f"{base}/report-jobs/{issued}/html")):
        assert (answer.status_code, answer.json()["code"]) == (403, "blind_second_check"), answer.text
        assert "admin" not in answer.text


@pytest.mark.parametrize("role", ["inspector", "viewer", "labeller", "manager"])
def test_a_report_is_whole_or_refused(three, role):
    """A report says who decided what and cannot be taken back: whoever is not shown what the first person said gets
    none until nothing waits for them, and nobody gets one with rows left out. The figures stay open to everybody."""
    api, base, run, by, first, _ = three
    for pid, verdict in ((1, "NG"), (2, "OK"), (3, "NG")):
        first(pid, verdict)
    stored = report(api, base, run)
    issued = api.post(run + "/reports").raise_for_status().json()["id"]
    assert "admin" in stored and "두 사람 확인 대기" in stored
    counts = api.get(run).json()["counts"]
    by("member", role)
    assert api.get(run).json()["counts"] == counts == {"NG": 2, "REVIEW": 1}
    if role == "inspector":
        refused_report(api, base, run, issued)
        return
    assert report(api, base, run) == stored
    if role != "manager":
        return
    # A manager who holds a second check is not shown the first opinion until they decided or gave the photo back.
    items = [item for item in api.get(base + "/review").json()["items"] if item["kind"] == "second"]
    act(api, base, items[0], "claim").raise_for_status()
    refused_report(api, base, run, issued)
    act(api, base, items[0], "release").raise_for_status()
    assert report(api, base, run) == stored


def test_the_answers_on_areas_reach_a_report_whole_or_not_at_all(three):
    api, base, run, by, first, project = three
    first(1, "NG")
    jid = run.rsplit("/", 1)[1]
    path = inspection.home(project) / jid / "run.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table if not exists region_decisions(id integer primary key,pid,evidenceHash,previous,decision,actor,at)")
        rows = [(1, "h", None, "confirm", "admin", "2026-12-22T01:00:00Z"), (1, "h", "confirm", "dismiss", "member", "2026-12-22T02:00:00Z")]
        db.executemany("insert into region_decisions(pid,evidenceHash,previous,decision,actor,at) values(?,?,?,?,?,?)", rows)
    issued = api.post(run + "/reports").raise_for_status().json()["id"]
    by("member")
    refused_report(api, base, run, issued)
    by("member", "manager")
    text = report(api, base, run)
    lines = [line.strip() for line in re.sub(r"<[^>]+>", "\n", text).splitlines()]
    assert "member" in lines and "admin" in lines


@pytest.mark.parametrize("role", ["inspector", "viewer"])
def test_a_copy_has_the_folders_everybody_reads(three, tmp_path, role):
    """A reject is copied to 불합격 at once, a waiting pass to 재검, whoever starts the copy."""
    api, base, run, by, first, project = three
    first(1, "NG")
    first(2, "OK")
    jid = run.rsplit("/", 1)[1]
    root, now = inspection.home(project) / jid, {}
    for name in ("admin", "member"):
        by(name, role if name == "member" else None)
        now[name] = {row["id"]: row["decision"] or row["verdict"] for row in api.get(run + "/photos").json()["items"]}
    assert now["admin"] == now["member"] == {1: "NG", 2: "REVIEW", 3: "REVIEW"}
    folder = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        copied = inspection.sorted_copy(root, "사본", folder, project_name="p", unprocessed=0, opened=None)["copied"]
    finally:
        os.close(folder)
    assert copied == {"불합격": 1, "재검": 2}


def candidates(api, base, run):
    row = api.get(run + "/photos").json()["items"][0]
    sent = api.post(base + "/field/candidates", json=dict(
        decisionId=f"{run.rsplit('/', 1)[1]}-1", decisionRevision=row["decisionRevision"]))
    sent.raise_for_status()


def test_the_field_summary_opens_and_counts_the_same_for_every_reader(three):
    """The summary of what was learnt in the field is open to everyone and is one set of numbers, also while the reader
    holds the second check of the photo."""
    api, base, run, by, first, _ = three
    first(1, "NG")
    candidates(api, base, run)
    totals = lambda: {key: value for key, value in api.get(base + "/field").raise_for_status().json().items()  # noqa: E731
                      if key.startswith("by")}
    stored = totals()
    assert stored["byDecision"] == {"NG": 1}
    for role in ("inspector", "viewer", "manager"):
        by("member", role)
        assert totals() == stored
    act(api, base, second_item(api, base), "claim").raise_for_status()
    assert totals() == stored
    act(api, base, second_item(api, base), "decide", verdict="NG").raise_for_status()
    agreed = totals()
    assert agreed["byDecision"] == {"NG": 1}
    by("member", "inspector")
    assert totals() == agreed


def test_a_photo_that_waits_unseen_is_refused_by_name_for_the_comparison_set(three):
    """The refusal is about the one photo, says what to do and does not say what the first person said."""
    api, base, run, by, first, _ = three
    first(1, "NG")
    did = run.rsplit("/", 1)[1] + "-1"
    by("member", "manager")
    act(api, base, second_item(api, base), "claim").raise_for_status()
    refused = api.post(base + "/field/holdout", json=dict(decisionIds=[did], decisionRevisions={did: 1}))
    assert refused.status_code == 409 and refused.json()["code"] == "invalid_holdout", refused.text
    assert "두 사람 확인을 마치지 않아" in refused.json()["message"] and "NG" not in refused.text


# ------------------------------------------------------------------ 1-2: one photo, one place in what is left to do


def left(api, base, run):
    """What is left to do as the operation page adds it up: re-checks of the inspections, and second checks."""
    row, = api.get(base + "/inspections").json()["items"]
    second = [item for item in api.get(base + "/review").json()["items"] if item["kind"] == "second"]
    assert api.get(run).json().get("unconfirmedPassCount") == row.get("unconfirmedPassCount")
    project = next(p for p in api.get("/api/v2/home").json()["items"] if base.endswith(p["projectId"]))
    # The start screen adds the same way, and its number is the inspection's own.
    assert project["awaitingReviewCount"] == row["reviewCount"]
    assert "unconfirmedPassCount" not in project    # the start screen says the whole number to everybody and no part of it
    open_ = row["reviewCount"] - (row.get("unconfirmedPassCount") or 0)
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
    held = api.get(run).json()  # holding a check changes no number
    assert held["counts"] == ({"REVIEW": 3} if verdict == "OK" else {"NG": 2, "REVIEW": 1})
    assert left(api, base, run) == (1, 2)
    look(api, run, int(item["photoId"]))
    act(api, base, item, "decide", verdict=verdict).raise_for_status()
    assert left(api, base, run) == (1, 1)


def test_an_inspector_finds_a_waiting_pass_among_the_re_checks_only(three):
    api, base, run, by, first, _ = three
    first(1, "OK")
    first(2, "NG")
    counts = api.get(run).json()["counts"]
    by("member")
    # The waiting pass is one of the re-checks and says no more. The reject counts as one and is listed for a second look.
    assert left(api, base, run) == (2, 1)
    assert second_item(api, base)["confirmsReject"] is True
    mine = api.get(run).json()
    assert mine["counts"] == counts == {"NG": 1, "REVIEW": 2}
    assert mine.get("unconfirmedPassCount") is None and mine.get("secondChecks") is None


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
