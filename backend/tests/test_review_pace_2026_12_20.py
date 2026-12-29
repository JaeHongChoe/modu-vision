"""The time a photo was on screen before a person decided, and the blind second check.

- A decision may report ``visibleMs``. It is kept in the decision history (``decision_actions``) in the same
  transaction as the decision, and the ledger record shows it on the history event.
- A pass is asked for two things: the server's own record that the photo was sent to that account at least 0.4 s
  earlier (422 ``photo_not_shown`` otherwise), and no reported time under 0.4 s (422 ``pass_too_fast``). A reject needs
  neither. A decision without the value is accepted and counted as unmeasured.
- ``/review-pace`` counts, per reviewer and period, decisions under one second and unmeasured ones (managers).
- The second person of an inspection check does not get the first decision while the check is blind (the
  default) and sends their own verdict (``decide``); the server records it as agreeing or disagreeing.
- A restored backup keeps the values, and history written before the field existed reads as unmeasured.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import decision_records, inspection, review_queue, store
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_paths import line_pass
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict import (
    decide,
    goodbad,
    held_pass,
    project_of,
    stand_in,
    terminal,
    model_pass,
    upload,
)
from backend.tests.photo_shown import look
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet


def period():
    now = datetime.now(timezone.utc)
    return dict(start=(now - timedelta(days=1)).isoformat(), end=(now + timedelta(days=1)).isoformat())


def run_db(project, run):
    """The inspection's own database: the decision history (``decisions``, ``decision_actions``) lives there."""
    return closing(sqlite3.connect(inspection.home(project) / run.rsplit("/", 1)[1] / "run.sqlite"))


def actions(project, run, pid):
    with run_db(project, run) as db:
        if not db.execute("select 1 from sqlite_master where name='decision_actions'").fetchone():
            return []  # nobody has acted on a photo of this inspection yet
        return [(revision, json.loads(body)) for revision, body in db.execute(
            "select revision,body from decision_actions where pid=? order by revision", (pid,))]


def record(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        return {json.loads(body)["rowId"]: json.loads(body) for (body,) in db.execute("select body from mes.decisions")}


def line_history(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        return json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])[
            "overrideHistory"]


def held_run(app, api, monkeypatch, name, photos):
    stand_in(monkeypatch, held_pass)
    pid, base, _ = goodbad(app, api, name)
    run = upload(api, base, photos)
    summary = terminal(api, run)
    rows = {r["name"]: r for r in api.get(run + "/photos").json()["items"]}
    assert all(r["decision"] is None for r in rows.values()), rows
    return pid, base, run, summary, rows


def as_person(monkeypatch, person):
    # The routes name the person through these two (the team server sets ``request.state.team_actor``).
    monkeypatch.setattr(inspection, "actor", lambda request: person)
    monkeypatch.setattr(review_queue, "identity", lambda request: person)


def test_a_pass_needs_the_photo_served_and_no_hasty_time_a_reject_neither_and_the_time_is_kept(server, monkeypatch):  # noqa: F811
    app, api = server
    pid, base, run, summary, rows = held_run(app, api, monkeypatch, "표시 시간 기록", ["a.png", "b.png", "c.png"])
    project = project_of(app, pid)
    a, b, c = (rows[n]["id"] for n in ("a.png", "b.png", "c.png"))
    as_person(monkeypatch, "검사자")

    api.get(f"{run}/photos/{a}/image")  # sent this moment
    refused = decide(api, run, summary, a, "OK", 0, visibleMs=5000, seen=False)
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "photo_not_shown"
    assert "0.4초" in refused.json()["message"]
    assert actions(project, run, a) == [] or all(rev == 0 for rev, _ in actions(project, run, a))

    look(api, run, a, c)
    hasty = decide(api, run, summary, a, "OK", 0, visibleMs=390, seen=False)   # sent long ago, drawn for too short a time
    assert (hasty.status_code, hasty.json()["code"]) == (422, "pass_too_fast"), hasty.text
    assert actions(project, run, a) == [] or all(rev == 0 for rev, _ in actions(project, run, a))
    assert decide(api, run, summary, a, "OK", 0, visibleMs=400, seen=False).status_code == 200
    assert decide(api, run, summary, b, "NG", 0, visibleMs=120).status_code == 200
    assert decide(api, run, summary, c, "OK", 0, seen=False).status_code == 200

    shown = {row: [body.get("visibleMs") for rev, body in actions(project, run, row) if rev > 0] for row in (a, b, c)}
    assert shown == {a: [400], b: [120], c: [None]}
    ledger = record(project)
    assert [e.get("visibleMs") for e in ledger[a]["overrideHistory"]] == [400]
    assert [e.get("visibleMs") for e in ledger[b]["overrideHistory"]] == [120]
    assert "visibleMs" not in ledger[c]["overrideHistory"][0]

    # Undoing is not a decision: it is not counted, and the reject it took back still is (append-only history).
    undone = api.delete(f"{run}/photos/{b}/decision",
                        params=dict(revision=1, policyRevision=summary["policyRevision"]))
    assert undone.status_code == 200, undone.text

    pace = api.get(base + "/review-pace", params=period())
    assert pace.status_code == 200, pace.text
    mine, = [i for i in pace.json()["items"] if i["reviewer"] == "검사자"]
    assert mine == dict(reviewer="검사자", decisions=3, underOneSecond=2, unmeasured=1)
    # The page of the inspection and today's figures count photos that are decided now, so not the one taken back.
    assert api.get(run).json()["quickDecisionCount"] == 1
    day = datetime.now(timezone.utc)
    today = api.get(base + "/decision-summary", params=dict(start=(day - timedelta(hours=12)).isoformat(),
                                                            end=(day + timedelta(hours=12)).isoformat())).json()
    assert (today["confirmed"], today["quick"]) == (2, 1)


@pytest.mark.usefixtures("opened_release")
def test_a_line_record_takes_the_same_rule_and_is_counted_with_the_photos(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "라인 판정 표시 시간")
    stand_in(monkeypatch, model_pass)
    assert line_pass(project, monkeypatch, png(dot=0), "part-1")["verdict"] == "합격"
    # The two-person check at 100 %.
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 100}).status_code == 200
    url = base + "/line-decisions/line-pass/confirmation"

    def confirm(person, revision, verdict, **more):
        with monkeypatch.context() as acting:
            acting.setattr(inspection, "actor", lambda request: person)
            return api.put(url, json=dict(revision=revision, verdict=verdict, **more))

    hasty = confirm("alice", 0, "OK", visibleMs=150)
    assert hasty.status_code == 422 and hasty.json()["code"] == "pass_too_fast", hasty.text
    assert line_history(project) == []
    # A reject under 0.4 s is the safe side and is kept.
    assert confirm("bob", 0, "NG", visibleMs=150).status_code == 200
    # A reported time does not stand for the photo or for a check of the part.
    unseen = confirm("alice", 1, "OK", visibleMs=5000)
    assert unseen.status_code == 422 and unseen.json()["code"] == "part_check_required", unseen.text
    assert len(line_history(project)) == 1
    # This record's photo was not kept: a pass states that the part itself was checked. Over bob's reject that
    # stands it is a disagreement (verdicts rule 2), which is a decision of alice's for the counts.
    passed = confirm("alice", 1, "OK", visibleMs=450, partChecked=True, note="부품을 직접 확인했습니다.")
    assert passed.status_code == 200, passed.text
    assert passed.json()["verdict"] == "재검", passed.text   # no second person is asked about a disagreement
    # A third person rejects as well: a decision of theirs.
    assert confirm("carol", 2, "NG", visibleMs=2500).status_code == 200
    history = line_history(project)
    assert [(e["actor"], e.get("event", "decision"), e.get("visibleMs")) for e in history] == [
        ("bob", "decision", 150), ("alice", "disagreement", 450), ("carol", "decision", 2500)], history
    pace = {i["reviewer"]: i for i in api.get(base + "/review-pace", params=period()).json()["items"]}
    assert pace["alice"] == dict(reviewer="alice", decisions=1, underOneSecond=1, unmeasured=0)
    assert pace["bob"] == dict(reviewer="bob", decisions=1, underOneSecond=1, unmeasured=0)
    assert pace["carol"] == dict(reviewer="carol", decisions=1, underOneSecond=0, unmeasured=0)


def test_review_pace_is_for_managers_and_checks_its_period(server, monkeypatch):  # noqa: F811
    from backend.api.v2 import access

    app, api = server
    pid, base, _ = goodbad(app, api, "검토 속도 범위")
    wide = api.get(base + "/review-pace", params=dict(start="2026-01-01", end="2027-06-01"))
    assert wide.status_code == 422, wide.text
    assert api.get(base + "/review-pace", params=dict(start="2026-02-01", end="2026-01-01")).status_code == 422
    empty = api.get(base + "/review-pace", params=dict(start="2026-01-01", end="2026-02-01"))
    assert empty.status_code == 200 and empty.json()["items"] == []
    monkeypatch.setattr(access, "role", lambda state, actor: "inspector")
    refused = api.get(base + "/review-pace", params=dict(start="2026-01-01", end="2026-02-01"))
    assert refused.status_code == 403, refused.text


def second_item(api, base):
    item, = [r for r in api.get(base + "/review").json()["items"] if r["kind"] == "second"]
    return item


def act(api, base, item, action, **more):
    return api.post(base + "/review/actions", json={"item": item["id"], "action": action, **more})


def test_a_blind_second_check_hides_the_first_decision_and_takes_the_persons_own_verdict(server, monkeypatch):  # noqa: F811
    app, api = server
    pid, base, run, summary, rows = held_run(app, api, monkeypatch, "앞선 판정 가림", ["a.png", "b.png", "c.png"])
    project = project_of(app, pid)
    settings = api.get(base + "/review/settings").json()
    assert settings["secondCheckBlind"] is True and settings["secondCheckPercent"] == 0
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 100}).status_code == 200
    assert api.get(base + "/review/settings").json()["secondCheckBlind"] is True

    first, second = "첫 확인자", "두 번째 확인자"
    a, b, c = (rows[n]["id"] for n in ("a.png", "b.png", "c.png"))

    # Agreeing is refused on a blind check: the person would be agreeing with a decision they did not see.
    as_person(monkeypatch, first)
    assert decide(api, run, summary, a, "NG", 0, visibleMs=900).status_code == 200
    as_person(monkeypatch, second)
    item = second_item(api, base)
    assert item["blind"] is True and "decision" not in item and item["firstReviewer"] == first
    assert act(api, base, item, "claim").status_code == 200
    blocked = act(api, base, item, "agree")
    assert blocked.status_code == 409 and blocked.json()["code"] == "blind_second_check"
    # A pass on a photo this person was not sent is refused; so is a verdict other than a pass or a reject.
    unseen = act(api, base, item, "decide", verdict="OK", visibleMs=3000)
    assert unseen.status_code == 422 and unseen.json()["code"] == "photo_not_shown"
    look(api, run, a)   # and one reported under 0.4 s is refused here too, with the photo open
    hasty = act(api, base, item, "decide", verdict="OK", visibleMs=300)
    assert hasty.status_code == 422 and hasty.json()["code"] == "pass_too_fast"
    assert act(api, base, item, "decide", verdict="REVIEW").status_code == 422
    # The same reject as the first person: recorded as an agreement, with the time it was on screen.
    same = act(api, base, item, "decide", verdict="NG", visibleMs=2000)
    assert same.status_code == 200, same.text
    result = store.read_state(project)["reviewResults"][item["id"]]
    assert result["action"] == "agree" and result["verdict"] == "NG" and result["visibleMs"] == 2000

    # A different verdict: recorded as a disagreement, the first decision is undone and the photo returns.
    as_person(monkeypatch, first)
    assert decide(api, run, summary, b, "NG", 0).status_code == 200
    as_person(monkeypatch, second)
    item = second_item(api, base)
    assert act(api, base, item, "claim").status_code == 200
    look(api, run, b)
    other = act(api, base, item, "decide", verdict="OK", visibleMs=1500, note="먼지로 보입니다.")
    assert other.status_code == 200, other.text
    result = store.read_state(project)["reviewResults"][item["id"]]
    assert result["action"] == "disagree"
    row = {r["id"]: r for r in api.get(run + "/photos").json()["items"]}[b]
    assert row["decision"] is None and row.get("returnedForDisagreement"), row
    assert [body.get("visibleMs") for rev, body in actions(project, run, b) if rev > 0][-1] == 1500

    pace = {i["reviewer"]: i for i in api.get(base + "/review-pace", params=period()).json()["items"]}
    assert pace[second] == dict(reviewer=second, decisions=2, underOneSecond=0, unmeasured=0)
    assert pace[first] == dict(reviewer=first, decisions=2, underOneSecond=1, unmeasured=1)

    # Turned off: the first decision is shown and agreeing works again. A ratio-only save leaves it off.
    assert api.put(base + "/review/settings",
                   json={"secondCheckPercent": 100, "secondCheckBlind": False}).json()["secondCheckBlind"] is False
    audit = [e for e in store.read_state(project).get("accessHistory", []) if e.get("event") == "second_check_blind"]
    assert audit and audit[-1].get("previous") is True and audit[-1].get("current") is False, audit
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 100}).json()["secondCheckBlind"] is False
    as_person(monkeypatch, first)
    assert decide(api, run, summary, c, "NG", 0).status_code == 200
    as_person(monkeypatch, second)
    item = second_item(api, base)
    assert item["decision"] == "NG" and not item.get("blind")
    assert act(api, base, item, "claim").status_code == 200
    assert act(api, base, item, "agree").status_code == 200


def test_history_written_before_the_field_reads_as_unmeasured(tmp_path):
    """An upgrade: actions stored by an earlier version carry no ``visibleMs``; nothing is refused or invented."""
    state = {"reviewResults": {"second/inspection/run-1/1": dict(
        action="agree", who="이전 확인자", at=datetime.now(timezone.utc).isoformat())}}
    items, unreadable = decision_records.review_pace_counts(tmp_path, state, datetime.now(timezone.utc) - timedelta(days=1),
                                                datetime.now(timezone.utc) + timedelta(days=1))
    assert unreadable == 0
    assert items == [dict(reviewer="이전 확인자", decisions=1, underOneSecond=0, unmeasured=1)]


def test_an_upgraded_and_a_restored_installation_keep_what_was_measured(tmp_path, monkeypatch):
    from backend import team_restore
    from backend.main import create_app

    def site(root):
        monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(root / "state"))
        app = create_app(project_dir=str(root / "projects"))
        return app, TestClient(app, headers={"X-Vision-Token": app.state.api_token})

    root, archive = tmp_path / "site", tmp_path / "backup.tar.gz"
    app, client = site(root)
    with client as api:
        pid, base, run, summary, rows = held_run(app, api, monkeypatch, "복원 뒤 표시 시간", ["a.png", "b.png"])
        project = project_of(app, pid)
        a, b = rows["a.png"]["id"], rows["b.png"]["id"]
        as_person(monkeypatch, "검사자")
        assert decide(api, run, summary, a, "NG", 0, visibleMs=650).status_code == 200
        assert decide(api, run, summary, b, "NG", 0, visibleMs=3000).status_code == 200
        # Data from before the field: strip it from the stored action and from the derived record of one photo,
        # as an earlier version would have written them.
        with run_db(project, run) as db, db:
            (revision, body), = [(r, json.loads(x)) for r, x in db.execute(
                "select revision,body from decision_actions where pid=? and revision>0", (b,))]
            body.pop("visibleMs")
            db.execute("update decision_actions set body=? where pid=? and revision=?",
                       (json.dumps(body), b, revision))
        with decision_records.connection(store.v2_dir(project)) as db:
            (did, saved), = [(i, json.loads(x)) for i, x in db.execute("select id, body from mes.decisions")
                             if json.loads(x)["rowId"] == b]
            for event in saved["overrideHistory"]:
                event.pop("visibleMs", None)
            db.execute("update mes.decisions set body=? where id=?", (json.dumps(saved), did))
            db.commit()
        team_restore.backup(root, archive)

    restored = tmp_path / "restored"
    team_restore.restore(restored, archive)
    app2, client2 = site(restored)
    with client2 as api2:
        project2 = project_of(app2, pid)
        assert [body.get("visibleMs") for rev, body in actions(project2, run, a) if rev > 0] == [650]
        # A new decision on the restored site keeps the derived record in step with the history.
        summary2 = api2.get(run).json()
        assert [e.get("visibleMs") for e in record(project2)[b]["overrideHistory"]] == [None]
        look(api2, run, a, b)
        changed = decide(api2, run, summary2, a, "OK", 1, visibleMs=1200, override=True, seen=False)
        assert changed.status_code == 200, changed.text
        # The older photo is derived again from its history: the earlier action stays unmeasured.
        changed = decide(api2, run, summary2, b, "OK", 1, visibleMs=1500, override=True, seen=False)
        assert changed.status_code == 200, changed.text
        ledger = record(project2)
        assert [e.get("visibleMs") for e in ledger[a]["overrideHistory"]] == [650, 1200]
        assert [e.get("visibleMs") for e in ledger[b]["overrideHistory"]] == [None, 1500]
        pace, = api2.get(base + "/review-pace", params=period()).json()["items"]
        assert pace == dict(reviewer="검사자", decisions=4, underOneSecond=1, unmeasured=1)


def test_blind_reader_and_manager_get_the_same_verdicts_and_the_manager_who_said_them(team, monkeypatch):
    """Adjusted by the worker (ruling of 2026-12-23: the role changes no verdict and no count, only what is told of the
    first person)."""
    from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, run, summary, _ = held_run(app.state.core, api, monkeypatch, "독립 판정", ["a.png"])
    assign(app, api, base)
    api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    decide(api, run, summary, 1, "NG", 0, visibleMs=678).raise_for_status()
    for username in ("member", "admin"):
        api.headers.update(login(api, username))
        manager = username == "admin"
        for suffix in ("/photos", "/photos?changedAfter=0"):
            row, = api.get(run + suffix).json()["items"]
            assert row["decision"] == "NG" and bool(row["reviewer"]) == bool(row["reviewedAt"]) == manager
        listed = api.get(run + "/rows?awaitingSecond=true")   # a list for managers and administrators
        assert listed.status_code == (200 if manager else 403)
        lookup = api.get(base + "/decision-search", params={"verdict": "불합격"})
        assert len(lookup.json()["items"]) == 1
        row, = api.get(base + "/decisions").json()["items"]
        assert row.get("humanVerdict") == ("NG" if manager else None)
        assert row["overrideHistory"][0].get("visibleMs") == (678 if manager else None)
        assert api.get(run + "/photos?current=true&verdict=NG").json()["total"] == 1
        assert api.get(base + "/operation-trends?days=7").status_code == 200


def test_the_count_of_fast_answers_reads_only_the_fast_ones(tmp_path):
    """The page of an open inspection asks for it at every look: 50,000 decided photos are not read again each time."""
    from backend.api.v2 import review_pace

    def item(n, ms):
        return dict(decisionId=f"run-{n}", overrideHistory=[dict(actor="a", at="2026-12-29T00:00:00Z", decision="OK", visibleMs=ms)])

    with decision_records.connection(tmp_path) as db:
        for n, ms in enumerate((5_000, 999, 1_000, None, True, 0)):
            db.execute("insert into mes.decisions values(?,?,?)", (f"run-{n}", "2026-12-29", json.dumps(item(n, ms))))
            review_pace.record(db, item(n, ms))
        # Changed outside of ``save``: read from the record itself.
        db.execute("insert into mes.decisions values('run-9','2026-12-29',?)", (json.dumps(item(9, 10)),))
        asked = []
        db.set_trace_callback(asked.append)
        assert review_pace.quick(db, {}, run="run") == {"run-1", "run-5", "run-9"}
        db.set_trace_callback(None)
        plan = db.execute("explain query plan " + next(q for q in asked if "review_pace" in q)).fetchall()
        assert any("pace_fast" in row[3] for row in plan), plan
