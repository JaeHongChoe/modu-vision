"""Compare complete reports at the ledger boundary with the previous reader."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
import random
import sqlite3
from zoneinfo import ZoneInfo

import pytest

from backend.api.v2 import (
    decision_records as ledger, drift, drift_days, drift_watch, held_now, operation_trends,
    record_recovery, store,
)
from backend.tests import former_drift as old
from backend.tests.test_v2_operation_trends import decided, line

pytestmark = pytest.mark.usefixtures("opened_release")

NOW = datetime(2026, 11, 3, 2, 30, tzinfo=timezone.utc)
BASE = dict(brightness=30, sharpness=10, pixels=800)
ZONES = [ZoneInfo(name) for name in ("UTC", "Asia/Seoul", "America/New_York", "Asia/Kathmandu")]


class Clock(datetime):
    @classmethod
    def now(cls, zone):
        return NOW.astimezone(zone)


class Project:
    def __init__(self, db, folder, patch):
        self.project = dict(id="p", task="classification", project_dir=str(folder))
        self.directory = store.v2_dir(self.project)
        self.zone, self.db = ZONES[0], db
        self.state = store.State(activeModelId="active", designationHistory=[], jobs={
            k: dict(kind="training", last_state="done", driftBaseline=BASE) for k in ("active", "other")
        }, **{drift_watch.SETTINGS: dict(holdAt="off")})
        patch.setattr(drift.routes, "_project", lambda request: self.project)
        patch.setattr(drift, "model_state", lambda project: self.state)
        patch.setattr(drift, "server_zone", lambda: self.zone)
        patch.setattr(drift, "datetime", Clock)
        patch.setattr(ledger, "reading", lambda directory: self.db)

    def write(self, row, *, outside=False, body=None):
        self.db.execute("insert or replace into mes.decisions values(?,?,?)",
                        (row["decisionId"], row["time"], body if body is not None else json.dumps(row)))
        if not outside:
            operation_trends.record(self.db, row)

    def report(self, days):
        self.db.commit()
        actual = drift.drift_report("p", None, days)
        now = NOW.astimezone(self.zone)
        limits = drift.Thresholds(**self.state.get("driftThresholds", {}))
        model = drift.routes.active_model(self.project, self.state)
        baseline = self.state["jobs"].get(model, {}).get("driftBaseline")
        held = held_now.read(self.project, self.state, ledger=self.db)
        modes, expected = {}, []
        others = old._other_models(self.db, now.date()-timedelta(days=days-1), now.date(), model, self.zone)
        for n in reversed(range(days)):
            day = now.date() - timedelta(days=n)
            unread = []
            rows = old._dated(old.day_rows(self.db, day, model, self.directory, modes, self.zone, self.state, held, unread))
            expected.append(dict(day=day.isoformat(), unreadableRecords=len(unread),
                                 otherModels=None if others is None else others[day], **old.summarize(rows, baseline, limits)))
        assert actual == dict(since=old._since(self.state, model, self.zone), generatedAt=now.isoformat(), activeModelId=model, timeZone=drift.zone_name(self.zone),
                              thresholds=limits.model_dump(), days=expected)
        assert [list(d["verdictMix"]) for d in actual["days"]] == [list(d["verdictMix"]) for d in expected]
        return actual["days"][-1]


@pytest.fixture
def project(tmp_path, monkeypatch):
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("attach database ':memory:' as mes")
        record_recovery.as_text(db, tmp_path)
        ledger._schema(db)
        yield Project(db, tmp_path, monkeypatch)


def photo(pid=1, *, person=False, ago=0, model="active"):
    when = (NOW - timedelta(hours=ago)).isoformat()
    row = dict(line(f"r-{pid}", "합격", when=when, human="OK" if person else None, model=model),
               source="run", runId="r", rowId=pid, score=.85, inputStats=BASE,
               intake=dict(modelId=model, input="run", driftSeen=dict(held=None, holds=0)), passBasis={})
    return decided(row) if person else row


def agree(state):
    key = "second/inspection/r-1/1"
    state["reviewResults"] = {key: dict(kind="second", action="agree", source="inspection", id=key, item=key,
                                        run="r", photoId="1", who="another", firstReviewer="reviewer", decision="OK",
                                        verdict="OK", at=NOW.isoformat())}


def test_second_person_and_their_answer(project):
    project.write(photo(person=True))
    assert project.report(1)["reviewed"] == 1
    project.state["secondCheckPercent"] = 100
    assert project.report(1)["reviewed"] == 0
    agree(project.state)
    assert project.report(1)["reviewed"] == 1
    project.state["reviewResults"].clear()
    assert project.report(1)["verdictMix"] == {"재검": 1}


def test_model_basis_and_watch_release(project):
    project.write(photo())
    project.write(dict(photo(2), passBasis=None))
    assert project.report(1)["verdictMix"] == {"합격": 1, "재검": 1}
    project.state.update({drift_watch.HOLD: dict(modelId="active"), drift_watch.HOLDS: 1})
    assert project.report(1)["verdictMix"] == {"재검": 2}
    project.state.pop(drift_watch.HOLD)
    assert project.report(1)["verdictMix"] == {"재검": 2}
    project.write(dict(photo(3), intake=dict(modelId="active", input="run", driftSeen=dict(held=None, holds=1))))
    assert project.report(1)["verdictMix"] == {"재검": 2, "합격": 1}


def test_deleted_inspection_releases_unlinked_stop(project):
    project.write(photo())
    db = project.db
    record_recovery.schema(db)
    db.execute("insert into mes.unlinked_words values('x-1','x',1,'','picture',?)", (NOW.isoformat(),))
    assert project.report(1)["verdictMix"] == {"재검": 1}
    project.state["archivedInspections"] = {"x": dict(deletedAt=NOW.isoformat())}
    assert project.report(1)["verdictMix"] == {"합격": 1}


def test_model_and_calendar(project):
    project.write(photo(ago=4))
    project.write(photo(2, model="other"))
    assert not project.report(1)["volume"]
    project.zone = ZONES[1]
    assert project.report(1)["volume"] == 1
    project.state["activeModelId"] = "other"
    project.zone = ZONES[0]
    assert project.report(1)["volume"] == 1


def test_allowance_reference_and_all_witnesses_in_order(project):
    for n in reversed(range(12)):
        project.write(dict(photo(n+1), score=n/12, modelVerdict="REVIEW", verdict="재검", inputStats=dict(BASE, pixels=500)))
    day = project.report(1)
    assert len(day["alerts"][-1]["evidence"]) == 12
    assert day["scores"]["median"] == (5/12 + .5)/2
    project.state["driftThresholds"] = dict(reviewRate=1, inputRelativeChange=1)
    assert not project.report(1)["alerts"]
    project.state["jobs"]["active"]["driftBaseline"] = dict(BASE, brightness=1)
    assert project.report(1)["alerts"][0]["metric"] == "brightness"


def test_partial_fill_resume_and_previous_writer(project, monkeypatch):
    monkeypatch.setattr(operation_trends, "FILL_CHUNK", 1)
    for n in range(1, 4):
        project.write(photo(n), outside=True)
    db = project.db
    db.execute("delete from mes.drift_facts")
    db.execute("update mes.drift_fill set done=0,last=null")
    db.commit()
    assert not drift_days.fill(db)
    assert project.report(1)["volume"] == 3
    project.write(dict(photo(1), verdict="재검"), outside=True)
    db.execute("delete from mes.trend_lookup")
    db.commit()
    while not drift_days.fill(db):
        pass
    assert project.report(1)["verdictMix"] == {"재검": 1, "합격": 2}
    db.execute("update mes.decisions set id='new',at=? where id='r-3'", ((NOW - timedelta(days=4)).isoformat(),))
    db.execute("delete from mes.decisions where id='r-1'")
    assert project.report(1)["volume"] == 1
    project.report(7)


ACTIONS = ("decision undo correction second settlement trial sorting hold release model label criterion delete restore "
           "import broken zone limits published baseline erase no_cutoff").split()


@pytest.mark.parametrize("seed", range(int(os.getenv("MV_DRIFT_SEEDS", "10"))))
def test_sequence(project, seed):
    rng = random.Random(seed)
    actions = ACTIONS * 13 + rng.choices(ACTIONS, k=14)
    rng.shuffle(actions)
    state, db = project.state, project.db
    for step, action in enumerate(actions):
        pid = rng.randint(1, 5)
        when = rng.choice([0, 4, 72, 360, 720])
        row = photo(pid, ago=when, model=rng.choice(["active", "other"]))
        row.update(score=rng.random(), inputStats=dict(BASE, brightness=rng.random()*100), photoHash=str(step))
        if action == "decision":
            project.write(decided(dict(row, humanVerdict="OK")))
        elif action == "undo":
            project.write(dict(row, overrideHistory=[dict(event="undo", decision=None, revision=2, pid=pid)]))
        elif action in ("correction", "settlement"):
            changed = decided(dict(row, humanVerdict="NG", verdict="불합격"))
            if action == "settlement":
                changed["overrideHistory"][-1].update(event="settlement", revision=3)
            project.write(changed)
        elif action == "second":
            state["secondCheckPercent"] = rng.choice([0, 100])
            if rng.randrange(2):
                agree(state)
            else:
                state.pop("reviewResults", None)
        elif action == "trial":
            project.write(dict(row, trial=True))
        elif action == "sorting":
            project.write(dict(row, sorting=True, modelVerdict=None, verdict="분류 · OK", prediction="OK"))
        elif action == "hold":
            state[drift_watch.HOLD] = dict(modelId=state["activeModelId"])
            state[drift_watch.HOLDS] = state.get(drift_watch.HOLDS, 0) + 1
        elif action == "release":
            state.pop(drift_watch.HOLD, None)
        elif action == "model":
            state["activeModelId"] = rng.choice(["active", "other", None])
        elif action in ("label", "criterion"):
            state.update(normalLabel=str(step), normalRevision=step, passRuleRevision=step)
            project.write(dict(row, policy=dict(normalLabel=str(step)), modelVerdict="REVIEW", verdict="재검"))
        elif action == "delete":
            state["archivedInspections"] = {"r": dict(deletedAt=NOW.isoformat())}
            db.execute("delete from mes.decisions where id=?", (row["decisionId"],))
        elif action == "restore":
            state.pop("archivedInspections", None)
            db.execute("update mes.drift_fill set last=null,done=0")
            db.commit()
            assert drift_days.fill(db)
        elif action == "import":
            for number in (6, 7):
                project.write(photo(number, person=True, ago=when))
        elif action == "broken":
            project.write(row, outside=bool(rng.randrange(2)), body="[]")
        elif action == "no_cutoff":
            project.write(dict(row, verdict="재검", modelVerdict="REVIEW",
                               policy=dict(noCutoffReason="model_without_pass_cutoff")))
        elif action == "zone":
            project.zone = rng.choice(ZONES)
        elif action == "limits":
            state["driftThresholds"] = dict(reviewRate=rng.random(), passToFailRate=rng.random(), revision=step)
        elif action == "published":
            project.write(row, outside=True)
            db.execute("delete from mes.trend_lookup where id=?", (row["decisionId"],))
        elif action == "baseline":
            state["jobs"]["active"]["driftBaseline"] = rng.choice([BASE, None, dict(BASE, pixels=1)])
        else:
            assert action == "erase"
            db.execute("delete from mes.decisions where id=?", (row["decisionId"],))
        for days in (1, 7, 30):
            project.report(days)


def test_removed_legacy_sorting_file(project):
    project.write(dict(photo(), modelVerdict=None, verdict="재검", prediction="OK", reasons=["no_verdict"]))
    folder = project.directory / "inspections" / "r"
    folder.mkdir(parents=True)
    path = folder / "run.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(mode="sorting")),))
        db.commit()
    assert project.report(1)["sortingCount"] == 1
    path.unlink()
    assert project.report(1)["sortingCount"] == 0


@pytest.mark.parametrize("setting,value", [("normalLabel", "other"), ("passRuleRevision", 42)])
def test_changed_rule_does_not_rejudge_the_original_prediction(project, setting, value):
    project.write(photo())
    before = project.report(1)
    project.state[setting] = value
    assert project.report(1) == before
    project.write(dict(photo(), verdict="재검", modelVerdict="REVIEW", **{setting: value}))
    assert project.report(1) != before


def test_only_dirty_record_needs_a_body(project, monkeypatch):
    for n in range(1, 10):
        project.write(photo(n))
    project.write(dict(photo(3), verdict="재검"), outside=True)
    seen = []
    original = drift.day_rows

    def track(*args, **kwargs):
        seen.append(kwargs.get("identifier"))
        return original(*args, **kwargs)

    monkeypatch.setattr(drift, "day_rows", track)
    assert project.report(30)["volume"] == 9
    assert seen == ["r-3"]
    assert drift_days.fill(project.db)
    project.report(30)
    assert seen == ["r-3"]


@pytest.mark.parametrize("reason", sorted(old.NO_CUTOFF_FAMILY))
def test_model_without_a_cutoff_does_not_judge_the_recheck_rate(project, reason):
    project.write(dict(photo(), policy=dict(noCutoffReason=reason), modelVerdict="REVIEW", verdict="재검"))
    result = project.report(1)
    assert not result["reviewJudged"] and result["reviewRate"] == 1 and not result["alerts"]
    project.write(photo(2))
    assert project.report(1)["reviewJudged"]


def test_unreadable_in_any_model_then_repaired(project, monkeypatch, caplog):
    monkeypatch.setattr(ledger, "_uninterpreted", set())
    project.write(photo())
    row = photo(2, model="other")
    project.write(row)
    before = project.report(1)
    project.write(row, outside=True, body="[]")
    assert project.report(1) == dict(before, unreadableRecords=1)
    assert drift_days.fill(project.db)
    assert project.report(1) == dict(before, unreadableRecords=1)
    project.write(row)
    assert project.report(1) == before
    assert sum("decision record r-2 cannot be read" in record.message for record in caplog.records) == 1


def test_release_is_asked_at_read(project, monkeypatch):
    from backend import release_gate
    project.write(photo())
    project.write(decided(line("line", "합격", human="OK", when=NOW.isoformat())))
    before = project.report(1)
    monkeypatch.setattr(release_gate, "LINE", False)
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    assert project.report(1)["verdictMix"] == {"재검": 2}
    monkeypatch.setattr(release_gate, "LINE", True)
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)
    assert project.report(1) == before


def _verdict(directory, n):
    with ledger.connection(directory) as db:
        db.execute("pragma busy_timeout=0")
        db.execute("begin immediate")
        ledger.save(db, dict(photo(n), verdict="재검", modelVerdict="REVIEW"))


@pytest.fixture
def stored(project, monkeypatch):
    directory = project.directory
    directory.mkdir()
    (directory.parent / "project.json").write_text(json.dumps(project.project))
    monkeypatch.setattr(drift_watch, "tick", lambda *_: None)
    with ledger.connection(directory) as db:
        db.execute("insert into mes.mail_route(id,recipients) values(1,'[]')")
    _verdict(directory, 1)
    return project


def _sent(directory):
    with ledger.connection(directory) as db:
        return db.execute("select count(*) from mes.drift_sent").fetchone()[0]


def test_d1_the_alarm_comes_while_verdicts_keep_arriving(stored, monkeypatch):
    read, count = drift_days.Days.read, iter(range(2, 1000))

    def meanwhile(self, *args, **kwargs):
        result = read(self, *args, **kwargs)
        _verdict(stored.directory, next(count))
        return result

    monkeypatch.setattr(drift_days.Days, "read", meanwhile)
    for _ in range(40):
        drift.queue_alerts(stored.directory)
    assert _sent(stored.directory) == 1, "40 rounds over a day that is over its allowance, and no alarm"


def test_queue_reads_without_a_write_lock_and_retries_a_changed_day(stored, monkeypatch):
    directory, read = stored.directory, drift_days.Days.read
    count = iter(range(2, 7))

    def concurrent(self, *args, **kwargs):
        result = read(self, *args, **kwargs)
        _verdict(directory, next(count))
        return result

    with monkeypatch.context() as patch:
        patch.setattr(drift_days.Days, "read", concurrent)
        for _ in range(5):
            drift.queue_alerts(directory)
            with ledger.connection(directory) as db:
                assert db.execute("select day,model from mes.drift_dirty").fetchall() == [(NOW.date().isoformat(), "active")]
                assert db.execute("select count(*) from mes.drift_sent").fetchone() == (1,)
    drift.queue_alerts(directory)
    with ledger.connection(directory) as db:
        assert not db.execute("select 1 from mes.drift_dirty").fetchone()
        [(body,)] = db.execute("select body from mes.mail_outbox").fetchall()
        notice = json.loads(body)
        assert notice["day"] == NOW.date().isoformat() and notice["metric"] == "reviewRate" and notice["value"] == 1
        assert [row["decisionId"] for row in notice["evidence"]] == ["r-1"]


def test_busy_day_cannot_block_the_next_alarm(stored, monkeypatch):
    directory, read = stored.directory, drift_days.Days.read
    with ledger.connection(directory) as db:
        ledger.save(db, dict(photo(2, ago=24), verdict="재검", modelVerdict="REVIEW"))
    count = iter((3, 4))

    def concurrent(self, *args, **kwargs):
        result = read(self, *args, **kwargs)
        _verdict(directory, next(count))
        return result

    monkeypatch.setattr(drift_days.Days, "read", concurrent)
    drift.queue_alerts(directory)
    drift.queue_alerts(directory)
    assert _sent(directory) == 2
