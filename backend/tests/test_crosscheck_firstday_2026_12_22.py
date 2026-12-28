"""Independent first-day probes from the cross-check. Every invariant holds."""
import sys
from types import SimpleNamespace

import pytest

from backend.api.v2 import designation, durations, store
from backend.tests.test_api_v2 import create, folder_drop, imported, server, wait


class Violation(AssertionError):
    pass


def fresh(api):
    response = api.post("/api/v2/projects", json=dict(task="classification", variant="goodbad", name="이름표 시험"))
    assert response.status_code == 201
    pid = response.json()["id"]
    imported(api, pid, labels=("원형", "찍힘"))
    return f"/api/v2/projects/{pid}"


def test_two_answers_with_same_revision(server):
    _, api = server
    path = fresh(api)
    headers = {"If-Match": api.get(path).headers["etag"]}
    assert api.patch(path, headers=headers, json=dict(normalLabel="원형")).status_code == 200
    other = api.patch(path, headers=headers, json=dict(normalLabel="찍힘"))
    assert other.status_code == 409 and other.json()["code"] == "policy_changed"
    assert api.get(path).json()["normalLabel"] == "원형"


def test_recycled_label_does_not_take_the_good_role(server):
    _, api = server
    path = fresh(api)
    headers = {"If-Match": api.get(path).headers["etag"]}
    for old, new in [("원형", "원형 부품"), ("찍힘", "원형")]:
        assert api.patch(f"{path}/labels/{old}", json={"name": new}).status_code == 200
    response = api.patch(path, headers=headers, json=dict(normalLabel="원형"))
    if response.status_code == 200 and response.json()["normalLabel"] == "원형":
        raise Violation("The original defect photos now carry the good role")
    assert response.status_code in (409, 412)


def test_second_answer_requires_revision(server):
    _, api = server
    path = fresh(api)
    headers = {"If-Match": api.get(path).headers["etag"]}
    assert api.patch(path, headers=headers, json=dict(normalLabel="원형")).status_code == 200
    response = api.patch(path, json=dict(normalLabel="찍힘"))
    if response.status_code == 200 and response.json()["normalLabel"] == "찍힘":
        raise Violation("No version was supplied")
    assert response.status_code in (409, 412, 428)


def test_good_role_audit(server):
    app, api = server
    path = fresh(api)
    root = next(app.state.project_dir.glob("*-" + path.split("/")[-1]))
    context = {"project_dir": str(root), "task": "classification"}
    for field, value in [("reviewThreshold", .92), ("normalLabel", "원형")]:
        before = store.read_state(context).get("accessHistory", [])
        headers = {"If-Match": api.get(path).headers["etag"]}
        assert api.patch(path, headers=headers, json={field: value}).status_code == 200
        log = store.read_state(context).get("accessHistory", [])[len(before):]
        recorded = any(row.get("field") == field and row.get("value") == value
                       and row.get("actor") and row.get("at") for row in log)
        if field == "normalLabel" and not recorded:
            raise Violation("No actor, time and choice in project history")
        assert recorded


def test_empty_anomaly_weights(server, tmp_path, monkeypatch):
    _, api = server
    weights = tmp_path / "empty.safetensors"
    weights.touch()
    monkeypatch.setenv("MODU_ANOMALY_PYTHON", sys.executable)
    monkeypatch.setenv("MODU_ANOMALY_WEIGHTS", str(weights))
    missing = api.get("/api/v2/capabilities").json().get("unavailableTasks", {})
    created = api.post("/api/v2/projects", json=dict(name="빈 파일 시험", task="anomaly"))
    if not missing.get("anomaly") and created.status_code == 201:
        raise Violation("Both checks accepted an empty file")
    assert missing["anomaly"] and created.status_code == 409


def test_existing_anomaly_preflight(server, monkeypatch):
    _, api = server
    pid = create(api, "기존 검사", "anomaly")
    monkeypatch.delenv("MODU_ANOMALY_PYTHON", raising=False)
    imported(api, pid, labels=("good",), per_label=24)
    path = f"/api/v2/projects/{pid}/training"
    estimate = api.get(path + "/estimate")
    assert api.get("/api/v2/capabilities").json()["unavailableTasks"]["anomaly"]
    response = api.post(path, json={"speed": "fast"})
    if response.status_code == 202:
        job = wait(api, pid, response.json()["id"])
        assert job["state"] == "failed" and job["code"] == "anomaly_engine_unavailable"
    else:
        assert response.status_code == 503 and response.json()["code"] == "anomaly_engine_unavailable"
    if estimate.status_code == 200 and not estimate.json().get("trainingDevice"):
        raise Violation("No preflight warning before a repeatable refusal")


def test_different_tile_counts_do_not_reuse_duration(tmp_path):
    from backend.api.v2.training_cost import tiles_per_photo

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(project_dir=tmp_path)))

    def basis(size):
        state = {"photos": {i: dict(width=size, height=size, label="good") for i in range(24)}}
        return durations.basis(request, {"task": "anomaly"}, state, "fast", "product")

    assert tiles_per_photo(4096, 4096) > 100 * tiles_per_photo(128, 128)
    durations.record(request, "p", "first", basis(128), 42)
    if durations.estimate(request, "p", basis(4096))["estimatedSeconds"] == 42:
        raise Violation("Same count, different work")


@pytest.mark.parametrize("defect", [None, {"score": None, "label": "defect"}])
def test_unknown_is_not_zero(defect):
    rows = [dict(split="test", label="good", score=.1, verdictAtThreshold="OK")]
    if defect:
        rows.append(dict(defect, split="test"))
    facts = designation.summarize({"task": "anomaly"}, {}, {"photos": rows})
    assert facts is None and designation.warning_for(facts) == "no_defect_comparison"


def test_direct_training_without_answer_is_sorting(server):
    from backend.tests.test_api_v2 import png, train

    _, api = server
    path = fresh(api)
    model = train(api, path.split("/")[-1])["modelId"]
    result = api.post(f"{path}/models/{model}/predict",
                      files={"file": ("photo.png", png(dot=3999), "image/png")})
    assert result.status_code == 200
    assert result.json()["verdict"] is None
    assert api.get(path).json()["normalLabel"] is None


@pytest.mark.parametrize("mode", ["hold_until_verified", "pass_while_unverified"])
def test_no_defects_no_automatic_pass(mode):
    from backend.api.v2 import field_evidence

    config = dict(version=2, target=.05, goodOnly=True, mode=mode, baseReason=None)
    gate = field_evidence.permission(config, field_evidence.empty())
    assert gate["missRateUpper95"] is None
    assert gate["reviewAllNormal"] and not gate["verified"]


def test_rename_and_reuse_after_answer(server):
    _, api = server
    path = fresh(api)
    headers = {"If-Match": api.get(path).headers["etag"]}
    assert api.patch(path, headers=headers, json=dict(normalLabel="원형")).status_code == 200
    assert api.patch(path + "/labels/원형", json={"name": "원형 부품"}).status_code == 200
    # Nobody can tell which label a folder with the earlier name means: it is refused, and the good label stays.
    files, data = folder_drop(labels=("원형",), per_label=5, offset=100)
    refused = api.post(path + "/imports", files=files, data=data)
    assert (refused.status_code, refused.json()["code"]) == (409, "label_source_name_used")
    assert api.get(path).json()["normalLabel"] == "원형 부품"


def test_changing_anomaly_availability_keeps_sample_and_other_tasks(server, tmp_path, monkeypatch):
    _, api = server
    monkeypatch.delenv("MODU_ANOMALY_PYTHON", raising=False)
    before = api.get("/api/v2/capabilities").json()
    assert before["unavailableTasks"].pop("anomaly")
    weights = tmp_path / "fixture"
    weights.write_bytes(b"synthetic")
    monkeypatch.setenv("MODU_ANOMALY_PYTHON", sys.executable)
    monkeypatch.setenv("MODU_ANOMALY_WEIGHTS", str(weights))
    after = api.get("/api/v2/capabilities").json()
    after.get("unavailableTasks", {}).pop("anomaly", None)
    assert before == after


def test_new_role_cannot_reuse_cutoff_or_revive_exception():
    from backend.api.v2.classification_gate import policy

    state = dict(normal_label="원형", explicit_roles=True, activeModelId="m", photos={}, photoLabels=[], labels=["원형", "찍힘"],
                 review_threshold=.81, autoPassException={"enabled": True})
    rows = [("원형", "원형", .99), ("찍힘", "찍힘", .99)]
    meta = {"classes": ["원형", "찍힘"], "passGate": {"normalClass": "원형", "cutoff": .65}}
    store.set_normal_label(state, "찍힘")
    gate = policy(rows, {"찍힘"}, meta, [0, 1], state, "m")
    assert gate["reason"] == "normal_label_changed" and gate["reviewAllNormal"]
    assert state["review_threshold"] == .81 and "autoPassException" not in state
    assert state["activeModelId"] == "m"
