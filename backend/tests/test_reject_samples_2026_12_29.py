"""Rejects without pass evidence, from the original photo through a person's decision."""
import hashlib
import json
import time

import pytest

from backend.api.v2 import calibration, decision_records as ledger, field_evidence, inspection, line_inference, routing_forecast, store
from backend.engine import getitune_runtime
from backend.tests.folder_admin import admin_client
from backend.tests.test_api_v2 import png, save_good_label, server  # noqa: F401
from backend.tests.test_day_one_routing import FakeClassifier, _held_project, _inspect


def prepare(server, monkeypatch, tmp_path, percent, kind="scratch"):
    _, api, pid, project = _held_project(server, monkeypatch, "classification", percent)
    labels = ["defect", "good"] + (["dent"] if kind == "multi" else [])
    for name in labels:
        api.post(f"/api/v2/projects/{pid}/labels", json={"name": name}).raise_for_status()
    save_good_label(api, f"/api/v2/projects/{pid}", "good").raise_for_status()
    root = tmp_path / "model"
    root.mkdir()
    fake = FakeClassifier(root, {i: ("defect", 1.) for i in range(256)}, cutoff=None)
    fake.metadata.update(engine="getitune" if kind == "scratch" else "frozen_classifier",
                         pretrained=False, classes=labels)
    monkeypatch.setattr(getitune_runtime, "classifier", lambda *args, **kwargs: fake)
    monkeypatch.setattr(inspection, "classifier", lambda *args, **kwargs: fake)
    return api, pid, project


def folder(api, pid, tmp_path, monkeypatch, photos):
    source = tmp_path / "input"
    source.mkdir()
    for name, data in photos.items():
        (source / name).write_bytes(data)
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    registration = admin_client(api.app).post("/api/v2/server/inspection-folders",
        json={"name": pid, "input": str(source)})
    registration.raise_for_status()
    return f"/api/v2/projects/{pid}/models/model/inspections/folder"


def run(api, pid, path):
    start = api.post(path, json={"folder": pid}).raise_for_status().json()
    url = f"/api/v2/projects/{pid}/inspections/{start['id']}"
    for _ in range(3000):
        response = api.get(url)
        if response.status_code == 503:
            time.sleep(.1)
            continue
        status = response.raise_for_status().json()
        if status["state"] in ("completed", "needs_review", "failed", "aborted"):
            assert status["state"] in ("completed", "needs_review"), status
            return url
        time.sleep(.1)
    pytest.fail("folder did not complete")


def cases():
    photos = {}
    for i in range(4096):
        data = png(120, i)
        selected = field_evidence.reject_sampled("model", hashlib.sha256(data).hexdigest(), 1)
        photos.setdefault(selected, data)
        if len(photos) == 2:
            return {"draw.png": photos[True], "other.png": photos[False]}
    pytest.fail("both sides of the draw are needed")


def on_line(project, name, data):
    item = dict(modelId="model", decisionId="line-" + name, time="2026-12-29T01:00:00Z", name=name,
                photoHash=hashlib.sha256(data).hexdigest(), modelVerdict="NG", verdict="불합격", reasons=["NG"],
                fieldScoreValid=True, source="api", overrideHistory=[], policy={}, project=project["id"])
    line_inference.record_line(project, item, data=data, region_revision=None, wait_limit=None, deadline=None,
                               answering=False, received_at=time.time())
    return item


@pytest.mark.parametrize("kind", ["scratch", "multi", "patch", "enhanced"])
@pytest.mark.parametrize("percent", [1, 100])
def test_folder_again_upload_line_and_forecast(server, monkeypatch, tmp_path, kind, percent):
    api, pid, project = prepare(server, monkeypatch, tmp_path, percent, kind)
    if kind in ("patch", "enhanced"):
        from pathlib import Path
        from backend.tests.test_day_one_routing import _fake_predict
        _fake_predict(monkeypatch, {120: dict(prediction="defect", verdict="NG", confidence=1.)})
        if kind == "patch":
            from backend.tests.model_fixture import write_model
            write_model(Path(project["models_dir"]) / "model", "patch", classes=["good", "defect"],
                        threshold=.7, normalClasses=["good"])
        else:
            with store.transaction(project) as state:
                state["jobs"]["model"]["enhancement"] = dict(method="restoration")
    photos = cases()
    path = folder(api, pid, tmp_path, monkeypatch, photos)
    expected = set(photos) if percent == 100 else {"draw.png"}
    with ledger.connection(store.v2_dir(project)) as db:
        before = db.execute("select * from mes.field_summary").fetchall()
    for _ in range(2):
        url = run(api, pid, path)
        policy = api.get(url).json()["policy"]
        assert policy and not policy.get("fieldConfig")
        rows = api.get(url + "/photos").json()["items"]
        assert {r["name"] for r in rows if r.get("reason") == "reject_sample"} == expected, rows
        for row in rows:
            assert not row.get("fieldAssignment")
            if row["name"] in expected:
                assert row["verdict"] == "REVIEW" and row["sampleOf"] == "NG"
                assert row["rejectSample"]["percent"] == percent
                assert ("100%" in row["reasonMessage"]) == (percent == 100)
            else:
                assert row["verdict"] == "NG" and not row.get("rejectSample")
    upload = _inspect(api, pid, list(photos.items()))
    assert {name for name, row in upload.items() if row.get("rejectSample")} == expected
    line = [on_line(project, name, data) for name, data in photos.items()]
    assert {r["name"] for r in line if r["reasons"] == ["reject_sample"] and r["verdict"] == "재검"} == expected
    with ledger.connection(store.v2_dir(project)) as db:
        assert db.execute("select * from mes.field_summary").fetchall() == before
        records = [json.loads(body) for body, in db.execute("select body from mes.decisions")]
        assert len(records) == 8
        for record in records:
            assert not record.get("fieldAssignment")
            if record["name"] in expected:
                assert set(record["rejectSample"]) == {"percent", "receivedAt", "assignedAt"}
            else:
                assert "rejectSample" not in record and record["verdict"] == "불합격"
    model_state = {"photos": {name: {"sha256": hashlib.sha256(data).hexdigest()} for name, data in photos.items()}}
    rows = [dict(photoId=name, verdict="NG", defective=True) for name in photos]
    from backend.api.v2 import report_tables
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: ({"split": "test"}, model_state, {}, policy, rows, True))
    counts = routing_forecast.forecast(None, project, "model")["evaluation"]
    assert counts["rejectSample"] == counts["toPerson"] == len(expected)
    # The comparison of two models on unseen photos announces the same share.
    from backend.api.v2 import unseen_comparison
    report = dict(calls={"model": dict.fromkeys(photos, "NG")}, basis=model_state, result={"counts": {"model": {}}})
    unseen_comparison.current_workload(None, project, report)
    assert report["result"]["counts"]["model"]["toPerson"] == len(expected)


def test_waiting_draw_is_retained(server, monkeypatch, tmp_path):
    api, pid, _ = prepare(server, monkeypatch, tmp_path, 100)
    row = _inspect(api, pid, [("r.png", png())])["r.png"]
    url = row["previewUrl"].split("/photos/")[0]
    api.post(url + "/archive").raise_for_status()
    refused = api.delete(url)
    assert refused.status_code == 409 and refused.json()["code"] == "inspection_evidence_pending"
    archived, = api.get(f"/api/v2/projects/{pid}/inspections?archive=archived").json()["items"]
    assert archived["pendingFieldReview"]


def test_two_overturns_stop_rejects_without_pass_evidence(server, monkeypatch, tmp_path):
    from backend.api.v2 import alert_mail
    from backend.tests.photo_shown import look
    api, pid, project = prepare(server, monkeypatch, tmp_path, 100)
    notices = []
    monkeypatch.setattr(alert_mail, "enqueue", lambda db, body: notices.append(body))
    rows = _inspect(api, pid, [("a.png", png(50)), ("b.png", png(150))])
    url = rows["a.png"]["previewUrl"].split("/photos/")[0]
    for row in rows.values():
        look(api, url, row["id"])
        api.post(f"{url}/photos/{row['id']}/decision", json={"decision": "OK", "revision": 0,
                 "policyRevision": api.get(url).json()["policyRevision"]}).raise_for_status()
    with ledger.connection(store.v2_dir(project)) as db:
        assert calibration.sampled_rejects(db, "model", 0.) == (2, 2)
        assert calibration.safety_row(db, "model")["suspended"]
        assert not db.execute("select * from mes.field_policy").fetchall()
    stop, = [n for n in notices if n["type"] == "reject_suspended"]
    assert stop["overturned"] == stop["samples"] == 2
    held = _inspect(api, pid, [("c.png", png(210))])["c.png"]
    assert held["reason"] == "reject_suspended" and not held.get("rejectSample")


def test_old_reject_and_trial_unchanged_after_share_increases(server, monkeypatch, tmp_path):
    api, pid, project = prepare(server, monkeypatch, tmp_path, 1)
    data = cases()["other.png"]
    old = _inspect(api, pid, [("old.png", data)])["old.png"]
    url = old["previewUrl"].split("/photos/")[0]
    with store.transaction(project) as state:
        state["secondCheckPercent"] = 100
    now = _inspect(api, pid, [("now.png", data)])["now.png"]
    assert now.get("reason") == "reject_sample" and now["rejectSample"]["percent"] == 100
    earlier, = api.get(url + "/photos").json()["items"]
    assert earlier["verdict"] == old["verdict"] == "NG" and "rejectSample" not in earlier
    monkeypatch.setattr(inspection, "is_trial", lambda *_: True)
    trial = _inspect(api, pid, [("trial.png", data)])["trial.png"]
    assert trial["verdict"] == "NG" and not trial.get("rejectSample")


def test_only_direct_draws_from_both_paths_count_and_both_look_up_by_model(tmp_path):
    from backend.tests.test_day_one_routing import assign, config
    from backend.tests.test_field_evidence import confirm
    with ledger.connection(tmp_path) as db:
        item = assign(db, config(n=12), "field", rejected=True)
        confirm(db, item, "NG")
        sample = dict(modelId="m", time="2026-12-29T00:00:00Z", reasons=["reject_sample"],
                      rejectSample=dict(percent=100, receivedAt=1., assignedAt=3.))
        for key, changes in (("direct", {}), ("copy", dict(decisionSourceRun="old")),
                             ("withdrawn", dict(fieldAssignment={"withdrawn": True})), ("trial", dict(trial=True))):
            confirm(db, dict(sample, decisionId=key, **changes), "NG")
        queries = []
        db.set_trace_callback(queries.append)
        assert calibration.sampled_rejects(db, "m", 0.) == (2, 0)
        assert calibration.sampled_rejects(db, "m", 2.) == (1, 0)
        db.set_trace_callback(None)
        plan = " ".join(row[3] for row in db.execute("explain query plan " + queries[0]))
        assert "field_checked_rejects" in plan and "checked_reject_samples" in plan and "SCAN" not in plan
