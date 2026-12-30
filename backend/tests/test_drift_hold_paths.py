"""The drift hold on the derived verdicts (verdicts.py, photo_history.py): it stops every automatic pass and
rewrites nothing.

- A held photo the model would pass waits for a person in folder inspection and on the line; it is never
  recorded as passed. A reject stays a reject.
- The hold keeps stopping passes after the check that reads every inspection again (an upgrade), after a
  restart and after a backup is restored.
- A manager's release or a new designation changes only photos inspected afterwards; every earlier verdict
  stays as it was derived.

Inference is the only thing replaced by a stand-in. The stored evaluation is a stand-in that meets the minimum
(``stored_allowance``), so the model may pass by the real pass criterion; for a designation the evaluation preview
is a stand-in too.
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

import pytest

from backend.api.v2 import carried, decision_records, designation, drift_watch as watch, field_evidence, inspection
from backend.api.v2 import line_answers, line_inference, store
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.drift_seed import baseline
from backend.tests.test_carried_decisions import forget_index, ledger
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import (
    goodbad, model_pass, passed, rows, stand_in, terminal, upload)
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

# The stops of a model's own pass and the pass path of the line are the subject; the product releases neither yet.
pytestmark = pytest.mark.usefixtures("line_passes", "opened_release")

NOTE = "카메라와 조명을 점검했습니다."


def stored_allowance(monkeypatch):
    """A stored evaluation that allows the operating model to pass by itself (designation.pass_criterion)."""
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"split": "test", "defects": 10_000, "missed": 0})


def hold(project, model="model"):
    with store.transaction(project) as state:
        watch.place(state, model, level=2, placedAt="2026-12-19T00:00:00+00:00", measures=["brightness"])


def held_review(result):
    """A photo the model would pass, held for a person: review, no decision, never the automatic pass."""
    verdict, reason, decision = result
    return verdict == "REVIEW" and decision is None and reason is not None


def passes_in_ledger(api, base):
    return {key for key, row in ledger(api, base).items() if row["verdict"] in ("합격", "OK")}


def said_pass(api, base):
    """Passes from before the hold: re-check now, the pass is named as what was said then."""
    return {key for key, row in ledger(api, base).items()
            if (row["verdict"], row.get("recordedVerdict"), row["reasons"]) == ("재검", "합격", ["drift_hold"])}


HELD_SINCE = ("REVIEW", None, None)   # a pass of the model from before the hold; nobody has answered it


def test_the_pass_criterion_with_a_hold_never_allows_what_it_would_not_allow_without():
    rng = random.Random(7)
    for _ in range(3000):
        model = rng.choice(["a", "b", None])
        state = dict(photoLabels=[], activeModelId=rng.choice(["a", "b", None]), normalLabelRequired=rng.random() < .1,
                     autoPassMinimumDefects=rng.choice([30, 40, 60]))
        facts = rng.choice([None, dict(split="test", defects=rng.randint(0, 80), missed=rng.choice([0, 0, 1]))])
        free = designation.pass_criterion(state, model, facts)
        held = designation.pass_criterion(dict(state, driftHold=dict(modelId=rng.choice(["a", "b"]))), model, facts)
        assert held["rule"] in ("held", free["rule"])
        if held["rule"] != "held":
            assert held == free
        if model and state["activeModelId"] == model and free["rule"] != "held":
            same = designation.pass_criterion(dict(state, driftHold=dict(modelId=model)), model, facts)
            assert same["rule"] == "held" and same["reason"] == watch.CRITERION_REASON


def test_the_hold_stops_folder_passes_through_the_upgrade_check_and_release_changes_only_new_photos(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "변화 감지 보류와 폴더 검사")
    stand_in(monkeypatch, model_pass)
    stored_allowance(monkeypatch)
    before = upload(api, base, ["a.png", "ng.png"])
    terminal(api, before)
    assert rows(api, before) == {"a.png": ("OK", None, None), "ng.png": ("NG", None, None)}
    open_passes = passes_in_ledger(api, base)
    assert len(open_passes) == 1

    hold(project)
    held = upload(api, base, ["a.png", "b.png", "ng.png"])
    terminal(api, held)
    result = rows(api, held)
    assert held_review(result["a.png"]) and held_review(result["b.png"]), result
    assert result["ng.png"] == ("NG", None, None)            # a reject stays a reject
    assert passed(api, held) == 0
    assert not passes_in_ledger(api, base) and said_pass(api, base) == open_passes   # nothing held was recorded as passed
    assert rows(api, before) == {"a.png": HELD_SINCE, "ng.png": ("NG", None, None)}
    waiting = json.dumps(api.get(base + "/review").json()["items"], ensure_ascii=False)
    assert '"a.png"' in waiting and '"b.png"' in waiting, waiting

    # The check after an upgrade reads every inspection again and derives every verdict anew.
    forget_index(project)
    inspection.recover_watches(app)
    until(lambda: not api.get(base + "/start-check").json()["running"], 60)
    assert carried.checking(project) is None
    assert rows(api, before) == {"a.png": HELD_SINCE, "ng.png": ("NG", None, None)}
    assert rows(api, held) == result and passed(api, held) == 0
    after_check = upload(api, base, ["a.png", "ng.png"])
    terminal(api, after_check)
    assert held_review(rows(api, after_check)["a.png"]) and passed(api, after_check) == 0
    assert not passes_in_ledger(api, base) and said_pass(api, base) == open_passes
    derived = {run: rows(api, run) for run in (before, held, after_check)}

    # A manager's release: only photos inspected afterwards may pass again.
    released = api.post(base + "/drift/watch/release", json={"note": NOTE, "holdId": api.get(base + "/drift/watch").json()["hold"]["holdId"]})
    assert released.status_code == 200 and released.json()["state"] != "held", released.text
    assert {run: rows(api, run) for run in derived} == derived
    assert passed(api, held) == passed(api, after_check) == 0
    later = upload(api, base, ["a.png", "ng.png"])
    terminal(api, later)
    assert rows(api, later) == {"a.png": ("OK", None, None), "ng.png": ("NG", None, None)}

    # A new designation ends a hold the same way.
    hold(project)
    held_again = upload(api, base, ["c.png"])
    terminal(api, held_again)
    assert held_review(rows(api, held_again)["c.png"])
    derived = {run: rows(api, run) for run in (before, held, after_check, later, held_again)}
    with store.transaction(project) as state:
        store.add_job(state, "other", "training", last_state="done")
    folder = Path(project["models_dir"]) / "other"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "weights.bin").write_bytes(b"stand-in")
    preview = dict(pretrainedRequired=False, fieldComparisonRequired=False, reasonRequired=False, warning=None,
                   rollback=False, candidate=None, candidateTraining=None, candidateField=None)
    monkeypatch.setattr(designation, "_preview", lambda request, project, model_id: (
        store.metadata(project)[0], "model", preview))
    switched = api.put(base + "/models/other/active", json={"reason": "변화 감지 뒤 다시 지정"})
    assert switched.status_code == 200, switched.text
    state = store.read_state(project)
    assert state["activeModelId"] == "other" and watch.HOLD not in state
    assert watch.history(state)[-1]["event"] == "designation_cleared"
    assert {run: rows(api, run) for run in derived} == derived
    assert passed(api, held_again) == 0
    with store.transaction(project) as state:
        state[watch.REFERENCE] = baseline("other")   # the stand-in model has no evaluation to make one from
    fresh = upload(api, base, ["c.png", "ng.png"], model="other")
    terminal(api, fresh)
    assert rows(api, fresh) == {"c.png": ("OK", None, None), "ng.png": ("NG", None, None)}


def line_request(project, monkeypatch, data, key, decision):
    """One line request recorded through ``record_line`` (the same as ``test_crosscheck_paths.line_pass``, with
    its own decision id): open field evidence, so without a hold the product answers with an automatic pass."""
    from backend.api.v2 import model_binding, model_manifests
    from backend.tests.test_field_evidence import config, seed_catches
    from backend.tests.test_operating_model import judged_by

    cfg = config("model")
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"split": "test", "defects": 30, "missed": 0})
    monkeypatch.setattr(model_manifests, "model_state", lambda *args: {"photos": {"t": {"sha256": "a" * 64}}})
    monkeypatch.setattr(field_evidence, "DEFAULT_AUDIT_PERCENT", 0)
    with decision_records.connection(store.v2_dir(project)) as db:
        if not db.execute("select 1 from mes.field_summary where key=?", (cfg["key"],)).fetchone():
            seed_catches(db, cfg, 97)
    digest = hashlib.sha256(data).hexdigest()
    taken = line_answers.take_request(project, key, json.dumps(["operating", "part.png", digest, 5.0]), None, owner="test",
                                      decision_id=decision, unproven=False, only_key=lambda: True)
    assert taken == (None, decision, False)
    item = dict(decisionId=decision, source="api", project=project["id"], time="2026-12-10T00:00:00+00:00",
                modelId="model", modelVersion=None, policyVersion=None, name="part.png", photoHash=digest,
                overrideHistory=[], policy=dict(fieldConfig=cfg), regions=[], reasons=["OK"], verdict="합격",
                fieldScoreValid=True, wouldPass=True, modelVerdict="OK", score=.99, **judged_by(project, "model"))
    state = store.metadata(project)[0]
    # What judged it, as ``line_inference.evaluate`` writes it: a pass that does not say so is held at every exit.
    item.update(modelFingerprint=model_binding.load(project, "model").digest,
                designationRevision=len(designation.history(state)))
    line_inference.record_line(project, item, key, data=data, normal_revision=state.get("normalRevision", 0),
                               rule_revision=state.get("passRuleRevision", 0),
                               region_revision=line_inference._region_revision(state), wait_limit=None, deadline=None,
                               answering=False)
    with decision_records.connection(store.v2_dir(project)) as db:
        return json.loads(db.execute("select body from mes.decisions where id=?", (decision,)).fetchone()[0])


def test_the_hold_stops_a_line_pass_and_its_release_leaves_the_record(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "변화 감지 보류와 라인")
    stand_in(monkeypatch, model_pass)
    opened = line_request(project, monkeypatch, png(dot=1), "part-1", "line-open")
    assert opened["verdict"] == "합격" and opened["fieldAssignment"]["automaticPass"] is True   # the gate is open

    hold(project)
    held = line_request(project, monkeypatch, png(dot=2), "part-2", "line-held")
    assert held["verdict"] == "재검" and held["fieldAssignment"]["automaticPass"] is False, held
    assert held["fieldAssignment"]["reason"] == field_evidence.DRIFT_HOLD
    assert ledger(api, base)["line-held"]["verdict"] in ("재검", "REVIEW")
    waiting = {item["id"] for item in api.get(base + "/review", params=dict(kind="line")).json()["items"]}
    assert "line/line-held" in waiting, waiting

    assert api.post(base + "/drift/watch/release", json={"note": NOTE, "holdId": api.get(base + "/drift/watch").json()["hold"]["holdId"]}).status_code == 200
    # The release rewrote neither record. The pass from before the hold is not handed out again after it, so every list reads
    # it as a re-check and keeps what was said at the time (one current verdict at every exit).
    rows = ledger(api, base)
    assert (rows["line-held"]["verdict"], rows["line-open"]["verdict"], rows["line-open"]["recordedVerdict"]) == (
        held["verdict"], "재검", opened["verdict"])
    after = line_request(project, monkeypatch, png(dot=3), "part-3", "line-after")
    assert after["verdict"] == "합격"


def test_the_hold_stops_passes_after_a_restart_and_after_a_backup_restore(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.team_restore import backup, restore
    from backend.team_server import make_app

    origin, password = "https://team.test", "fixture-password-123"
    data, dist = tmp_path / "data", tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("frontend", encoding="utf-8")
    data.mkdir()

    def client(folder):
        app = make_app(folder, dist, origin)
        api = TestClient(app, base_url=origin)
        signed = api.post("/api/session/login", headers={"Origin": origin},
                          json={"username": "admin", "password": password})
        assert signed.status_code == 200, signed.text
        api.headers.update({"Origin": origin, "X-CSRF-Token": signed.json()["csrf_token"]})
        return app, api

    make_app(data, dist, origin).state.accounts.bootstrap("admin", password)
    app, api = client(data)
    _, base, project = goodbad(app.state.core, api, "변화 감지 보류 유지")
    stand_in(monkeypatch, model_pass)
    stored_allowance(monkeypatch)
    control = upload(api, base, ["a.png"])
    terminal(api, control)
    assert rows(api, control) == {"a.png": ("OK", None, None)}
    hold(project)

    def still_held(api, earlier=True):
        run = upload(api, base, ["a.png", "ng.png"])
        terminal(api, run)
        result = rows(api, run)
        assert held_review(result["a.png"]) and result["ng.png"] == ("NG", None, None), result
        assert passed(api, run) == 0
        if earlier:                                          # the earlier pass may not leave either
            assert rows(api, control) == {"a.png": HELD_SINCE}

    still_held(api)
    _, restarted = client(data)                              # a restart reads the same project record
    still_held(restarted)
    archive = tmp_path / "backup.tar.gz"
    backup(data, archive)
    restore(tmp_path / "restored", archive)
    restored_app, restored = client(tmp_path / "restored")
    # The first start after a restore reads every inspection again (carried.py) before the project answers.
    inspection.recover_watches(restored_app.state.core)
    until(lambda: not restored.get(base + "/start-check").json()["running"], 60)
    # This test's restore answers an inspection from before it with inspection_history_unavailable; only the
    # photos inspected in the restored installation are read here.
    still_held(restored, earlier=False)
    assert restored.get(base + "/drift/watch").json()["state"] == "held"
    # The hold is what stopped them: once released in the restored installation the same photo passes.
    assert restored.post(base + "/drift/watch/release", json={"note": NOTE, "holdId": restored.get(base + "/drift/watch").json()["hold"]["holdId"]}).status_code == 200
    run = upload(restored, base, ["a.png"])
    terminal(restored, run)
    assert rows(restored, run) == {"a.png": ("OK", None, None)}
