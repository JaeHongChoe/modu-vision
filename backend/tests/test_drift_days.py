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
        for n in reversed(range(days)):
            day = now.date() - timedelta(days=n)
            rows = old._dated(old.day_rows(self.db, day, model, self.directory, modes, self.zone, self.state, held))
            expected.append(dict(day=day.isoformat(), **old.summarize(rows, baseline, limits)))
        assert actual == dict(generatedAt=now.isoformat(), activeModelId=model, timeZone=drift.zone_name(self.zone),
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
           "import broken zone limits published baseline erase").split()


@pytest.mark.parametrize("seed", range(int(os.getenv("MV_DRIFT_SEEDS", "10"))))
def test_sequence(project, seed):
    rng = random.Random(seed)
    actions = ACTIONS * 14 + rng.choices(ACTIONS, k=6)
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
            project.write(row, outside=True, body="[]")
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
