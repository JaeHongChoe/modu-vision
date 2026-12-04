import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import field_evidence as evidence


def config(model="m", n=12, **extra):
    return evidence.configuration(model, dict(independentDefects=n, independentMisses=0,
        missRateUpper95=None, threshold=.8, reason="miss_bound_exceeded", **extra), {"fieldAuditPercent":100})


def inspect(db, cfg, ident, *, group=None, digest=None, visual=None, excluded=False, passed=False):
    assignment = evidence.assign(db, cfg, digest or ident, group, "run", visual, excluded, passed)
    item = dict(decisionId=ident, time=ident, modelId="m", reasons=[], photoHash=digest or ident,
                overrideHistory=[], fieldAssignment=assignment, runId="run", rowId=ident)
    ledger.save(db, item)
    return item


def confirm(db, item, verdict):
    item.setdefault("overrideHistory", []).append(dict(at=item["time"], decision=verdict))
    item["humanVerdict"] = verdict
    ledger.save(db, item)


def test_bundles_exclusion_revisions_and_recompute(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        for ident, group, visual in (("a","LOT-1",None), ("b","LOT-1",None), ("c",None,"0000"),
                                     ("d",None,"0001"), ("e","training",None)):
            row = inspect(db, cfg, ident, group=group, visual=visual, excluded=ident=="e")
            confirm(db, row, "NG")
        assert evidence.read(db, cfg["key"])["caught"] == 2
        assert evidence.read(db, cfg["key"])["approximateUnits"]
        confirm(db, row, None)
        assert evidence.read(db, config("other")["key"]) == evidence.empty()
        different_cutoff = evidence.configuration("m", dict(threshold=.75, missRateUpper95=None), {})
        assert evidence.read(db, different_cutoff["key"]) == evidence.empty()
        assert evidence.read(db, cfg["key"]) == evidence.summarize(evidence.assignments(db, cfg["key"]))


def test_audit_miss_notice_close_and_reopen(tmp_path):
    cfg = config(n=58)
    with ledger.connection(tmp_path) as db:
        db.execute("insert into mes.hook values(1,'unused','test')")
        confirm(db, inspect(db, cfg, "000"), "NG")
        assert not evidence.permission(cfg, evidence.read(db,cfg["key"]))["reviewAllNormal"]
        miss = inspect(db, cfg, "001", passed=True)
        assert miss["fieldAssignment"]["stream"] == "audit"
        confirm(db, miss, "NG")
        assert evidence.permission(cfg, evidence.read(db,cfg["key"]))["reviewAllNormal"]
        assert db.execute("select count(*) from mes.outbox where json_extract(body,'$.type')='field_pass_miss'").fetchone()[0] == 1
        for i in range(2, 43):
            confirm(db, inspect(db, cfg, f"{i:03}"), "NG")
        s = evidence.read(db,cfg["key"])
        assert s["auditMissed"] == 1 and s["auditCaught"] == 41
        assert not evidence.permission(cfg,s)["reviewAllNormal"]
        notices = [json.loads(row[0]) for row in db.execute("select body from mes.field_notices order by id")]
        assert [n["type"] for n in notices] == ["field_gate_opened", "field_pass_miss", "field_gate_opened"]
        assert notices[0]["runId"] == "run" and notices[0]["rowId"] == "000"
        assert not notices[0]["goodOnlyUnverified"] and not notices[1]["goodOnlyFirstMiss"]
        assert notices[2]["previousGate"]["reviewAllNormal"] and not notices[2]["gate"]["reviewAllNormal"]
        assert db.execute("select count(*) from mes.outbox where json_extract(body,'$.type')='field_gate_opened'").fetchone()[0] == 2
        confirm(db, miss, "OK")
        assert evidence.read(db, cfg["key"])["auditMissed"] == 0
        confirm(db, miss, None)
        assert evidence.read(db, cfg["key"]) == evidence.summarize(evidence.assignments(db, cfg["key"]))


def test_good_only_modes_and_unsampled_miss(tmp_path):
    cfg = config(n=0, onlyGoodCalibration=True)
    assert not evidence.permission(cfg, evidence.empty())["reviewAllNormal"]
    assert evidence.permission(dict(cfg, mode="hold_until_verified"), evidence.empty())["reviewAllNormal"]
    with ledger.connection(tmp_path) as db:
        row = inspect(db, dict(cfg, percent=0), "001", passed=True)
        confirm(db, row, "NG")
        s = evidence.read(db, cfg["key"])
        assert s["unsampledConfirmations"] == 1 and not s["missed"]
        assert evidence.permission(cfg,s)["reviewAllNormal"]
        notice = json.loads(db.execute("select body from mes.field_notices").fetchone()[0])
        assert notice["goodOnlyUnverified"] and notice["goodOnlyFirstMiss"]
        confirm(db, row, None)
        confirm(db, row, "NG")
        notices = [json.loads(row[0]) for row in db.execute("select body from mes.field_notices order by id")]
        assert [n["type"] for n in notices] == ["field_pass_miss", "field_gate_opened", "field_pass_miss"]
        assert not notices[-1]["goodOnlyFirstMiss"]


def test_reviewer_revision_race(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from backend.api.v2 import line_inference as line
    from backend.api.v2.errors import ApiV2Error
    cfg = config()
    with ledger.connection(tmp_path) as db:
        row = inspect(db, cfg, "a")
        row.update(source="api", verdict="재검")
        ledger.save(db, row)
    monkeypatch.setattr(line.routes, "_project", lambda request: {})
    monkeypatch.setattr(line.store, "v2_dir", lambda project: tmp_path)
    monkeypatch.setattr(line.store, "metadata", lambda project: ({}, {}))
    barrier = Barrier(2)
    def decide(user):
        req = SimpleNamespace(state=SimpleNamespace(team_actor={"username":user}))
        barrier.wait()
        try:
            line.confirm_line("p", "a", line.LineConfirmation(revision=0, verdict="NG"), req)
            return 200
        except ApiV2Error as exc:
            return exc.status
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(decide, ["a","b"])) == [200,409]
    with ledger.connection(tmp_path) as db:
        assert evidence.read(db, cfg["key"])["caught"] == 1


def test_frozen_membership_and_unfinished_reviews(tmp_path, monkeypatch):
    from backend.api.v2 import model_manifests
    monkeypatch.setattr(model_manifests, "model_state", lambda p,m: {"photos":{
        "train":{"sha256":"digest", "groupKey":"LOT-8"}, "calibration":{"sha256":"cal"}
    }})
    hashes, groups, known = evidence.excluded_inputs({}, "m")
    assert known and hashes == {"digest", "cal"} and groups == {"LOT-8"}
    cfg = config(n=58)
    with ledger.connection(tmp_path) as db:
        for ident, digest, group in (("1","digest","other"), ("2","other","LOT-8")):
            confirm(db, inspect(db, cfg, ident, digest=digest, group=group,
                               excluded=digest in hashes or group in groups), "NG")
        first = inspect(db, cfg, "3", passed=True)
        confirm(db, inspect(db, cfg, "4"), "NG")
        assert evidence.permission(cfg, evidence.read(db,cfg["key"]))["reviewAllNormal"]
        confirm(db, first, "OK")
        assert not evidence.permission(cfg, evidence.read(db,cfg["key"]))["reviewAllNormal"]


def test_notice_even_when_permission_stays_open(tmp_path):
    cfg = config(n=200)
    with ledger.connection(tmp_path) as db:
        item = inspect(db, cfg, "1", passed=True)
        confirm(db, item, "NG")
        state = evidence.permission(cfg, evidence.read(db,cfg["key"]))
        assert not state["reviewAllNormal"]
        assert db.execute("select count(*) from mes.field_notices").fetchone()[0] == 1


def test_line_review_routing_and_recompute_command(team, monkeypatch):
    import hashlib
    import subprocess
    import sys
    from backend.api.v2 import line_inference, model_manifests, store
    from backend.tests.test_api_v2 import png
    from backend.tests.test_team_server import login
    from backend.tests.test_api_v2_lifecycle import routes_project

    app, api = team
    admin = login(api, "admin")
    project_id = api.post("/api/v2/projects", headers=admin, json={"name":"field", "task":"classification"}).json()["id"]
    project = routes_project(next(app.state.core.state.project_dir.glob(f"*-{project_id}")))
    path = "/api/v2/projects/" + project_id
    with store.transaction(project) as state:
        store.add_job(state, "model", "training", last_state="done")
    image = png()
    monkeypatch.setattr(model_manifests, "model_state", lambda *args: {"photos":{"train":{
        "sha256":hashlib.sha256(image).hexdigest(), "groupKey":"train-lot"}}})
    cfg = config("model", n=58)
    monkeypatch.setattr(line_inference, "evaluate", lambda *args: dict(
        fieldScoreValid=True, modelVerdict="NG", wouldPass=False, score=.99, policy={"fieldConfig":cfg},
        verdict="불합격", reasons=["NG"]))
    auth = {"Authorization": "Bearer " + api.post(path+"/inference-keys", headers=admin).json()["key"]}
    for digest_reused, group, data in ((True, "new", image), (False, "second", png(90))):
        api.cookies.clear()
        response = api.post(path+"/models/model/infer", params={"bundleId": group}, headers=auth,
                            files={"file":("line.png", data, "image/png")})
        assert response.status_code == 200, response.text
        record = response.json()
        assert record["verdict"] == "재검"
        assert record["fieldAssignment"]["excluded"] == digest_reused
        admin = login(api, "admin")
        pending = next(row for row in api.get(path+"/review").json()["items"] if row["kind"]=="line")
        assert api.get(pending["originalUrl"]).headers["content-type"] == "image/png"
        confirm_url = path+"/line-decisions/"+record["decisionId"]+"/confirmation"
        assert api.put(confirm_url, headers=admin, json={"revision":0, "verdict":"NG"}).status_code == 200
        assert api.put(confirm_url, headers=admin, json={"revision":0, "verdict":"OK"}).status_code == 409
    directory = store.v2_dir(project)
    with ledger.connection(directory) as db:
        assert evidence.read(db, cfg["key"])["caught"] == 1
        notice = json.loads(db.execute("select body from mes.field_notices").fetchone()[0])
        assert notice["type"] == "field_gate_opened"
        assert notice["lineDecisionId"] == record["decisionId"]
        assert notice["runId"] is None and notice["rowId"] is None
    result = subprocess.run([sys.executable, "scripts/rebuild/recompute_field_evidence.py", str(directory)],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0 and "0 mismatches" in result.stdout, result.stderr


from backend.tests.test_team_server import team


def test_older_anomaly_cutoff_accepts_prospective_evidence():
    from backend.api.v2 import anomaly
    # This recipe had no calibration defects but a genuine held-out defect.
    rows = [dict(photoId=str(i), split="val", label="good", score=v) for i,v in enumerate((.1,.2,.3))]
    rows.append(dict(photoId="bad", split="test", label="defect", score=.9))
    original = anomaly.assessment(rows, {}, "model", .1)
    facts = anomaly.assessment(rows, {}, "model", .1, field_gate=True)
    assert facts["passThreshold"] == original["passThreshold"]
    cfg = evidence.configuration("model", facts, {})
    assert cfg["validationDefects"] == 1 and cfg["validationMisses"] == 0
    assert evidence.permission(cfg, evidence.empty())["reviewAllNormal"]
    assert not evidence.permission(cfg, dict(evidence.empty(), caught=58))["reviewAllNormal"]


def test_dense_pass_uses_prospective_confirmations_and_localization(tmp_path, monkeypatch):
    from backend.api.v2 import localization_gate, store

    monkeypatch.setattr(store, "v2_dir", lambda project: tmp_path)
    from backend.engine.training_recipes import YOLOX_TINY_SHA256
    import json
    project = {"project_dir": str(tmp_path), "models_dir":str(tmp_path)}
    folder = tmp_path / "m"
    folder.mkdir()
    metadata = folder / "model_meta.json"
    metadata.write_text(json.dumps(dict(recipe="yolox_tiny", pretrained=True, initialWeightsSha256=YOLOX_TINY_SHA256)), encoding="utf-8")
    good = {"defect": {"found": 90, "missed": 10}}
    initial = localization_gate.policy(project, "m", {}, good)
    assert initial["reviewAllNormal"] and initial["independentDefects"] == 0
    with ledger.connection(tmp_path) as db:
        for i in range(59):
            confirm(db, inspect(db, initial["fieldConfig"], f"{i:03}", group=f"group-{i}"), "NG")
    assert not localization_gate.policy(project, "m", {}, good)["reviewAllNormal"]
    assert localization_gate.policy(project, "m", {"review_threshold": .8}, good)["reviewAllNormal"]
    bad = localization_gate.policy(project, "m", {}, {"defect": {"found": 1, "missed": 9}})
    assert bad["reviewAllNormal"] and bad["reason"] == "insufficient_localization"
    metadata.write_text(json.dumps(dict(recipe="yolox_tiny", pretrained=False)), encoding="utf-8")
    scratch = localization_gate.policy(project, "m", {}, good)
    assert scratch["reviewAllNormal"] and scratch["reason"] == "scratch_initialization"
    record = dict(enabled=True, reason="scratch_initialization", threshold=.6, modelId="m",
                  independentDefects=59, independentMisses=0, missRateTarget=.05)
    assert not localization_gate.policy(project, "m", {"autoOkOverride":record}, good)["reviewAllNormal"]
    assert localization_gate.policy(project, "m", {"autoOkOverride":record}, {})["reviewAllNormal"]


def test_dense_empty_predictions_are_valid_field_observations():
    for task, key in (("detection", "boxes"), ("segmentation", "regions")):
        assert evidence.score_valid({key: []}, {"task": task})
        assert not evidence.score_valid({key: [], "processingError": "failed"}, {"task": task})
        assert not evidence.score_valid({key: [{"confidence": None}]}, {"task": task})
