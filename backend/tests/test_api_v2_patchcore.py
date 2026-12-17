import io
import os
from pathlib import Path
import pytest
from PIL import Image
from backend.tests.test_api_v2 import create, server, wait
from backend.tests.test_getitune_journey import daemon


def upload(api, pid, count):
    files = []
    for n in range(count):
        out = io.BytesIO()
        Image.new("RGB", (71 + n, 64), (20 + n, 80, 40)).save(out, "PNG")
        files.append(("files", (f"p{n}.png", out.getvalue(), "image/png")))
    base = f"/api/v2/projects/{pid}"
    response = api.post(base + "/imports", files=files, data={"label": "good"})
    response.raise_for_status()
    assert wait(api, pid, response.json()["id"])["state"] == "done"
    return files


def test_roles(server):
    _, api = server
    pid = create(api, "양품 참조", "anomaly")
    base = f"/api/v2/projects/{pid}"
    upload(api, pid, 3)
    view = api.get(base + "/photos").json()
    assert view["counts"]["ready"] and view["counts"]["warnings"]
    row = next(p for p in api.get("/api/v2/home").json()["items"] if p["projectId"] == pid)
    assert (row["stage"], row["nextAction"]) == ("model", "train_model")
    for item in view["items"]:
        res = api.patch(base + "/photos/" + item["id"], json={"groupKey": "part"})
        res.raise_for_status()
    assert not res.json()["counts"]["ready"]


def test_real_model(daemon, tmp_path):
    if (
        not Path(os.environ.get("MODU_ANOMALY_PYTHON", "")).is_file()
        or not Path(os.environ.get("MODU_ANOMALY_WEIGHTS", "")).is_file()
    ):
        pytest.skip("Isolated Anomalib interpreter and pinned ResNet weights required")
    api, first = daemon()
    pid = create(api, "PatchCore", "anomaly")
    base = f"/api/v2/projects/{pid}"
    files = upload(api, pid, 6)
    job = api.post(base + "/training", json={"speed": "fast"})
    assert job.status_code == 202, job.text
    import time

    journal = (
        next((p for p in tmp_path.glob("projects/*/models/") if p.is_dir()))
        / job.json()["id"]
        / "local_job.json"
    )
    deadline = time.monotonic() + 60
    while not journal.is_file() and time.monotonic() < deadline:
        time.sleep(0.1)
    assert journal.is_file()
    first.kill()
    first.wait(timeout=10)
    api, _ = daemon()
    done = wait(api, pid, job.json()["id"], timeout=240)
    assert done["state"] == "done", done
    assert done["stage"] == "done" and done["engineStage"] and done["elapsedSeconds"] > 0
    model = base + "/models/" + done["modelId"]
    facts = api.get(model + "/results").json()
    assert facts["reason"] == "no_independent_defect_check", facts
    api.get(facts["photos"][0]["heatmapUrl"]).raise_for_status()
    api.patch(base, json={"reviewThreshold": 1}).raise_for_status()

    def judge(file):
        res = api.post(model + "/predict", files={"file": file})
        res.raise_for_status()
        return res.json()

    result = judge(files[0][1])
    assert result["verdict"] == "REVIEW", result
    from backend.tests.inspection_checks import verify_inspection_package
    verify_inspection_package(api,base,done["modelId"], tmp_path, result,files[0][1][1])
    assert api.get(result["heatmapUrl"]).content.startswith(b"\x89PNG")
    api.put(
        model + "/auto-ok",
        headers={"If-Match": api.get(base).json()["validationPolicy"]["releaseRevision"]},
        json={"enabled": True, "writtenReason": "평가 기록을 검토했습니다.", "reason": facts["reason"], "threshold": 1},
    ).raise_for_status()
    assert judge(files[0][1])["verdict"] == "OK"
    assert judge(("broken.png", b"bad"))["verdict"] == "REVIEW"
    second = api.post(base + "/training", json={"speed": "fast"}).json()["id"]
    api.post(base + "/jobs/" + second + "/cancel").raise_for_status()
    stopped = wait(api, pid, second)
    assert stopped["state"] == "stopped" and stopped["cancel"]["reservationReleased"]
    assert judge(files[0][1])["verdict"] == "REVIEW"


def test_interrupted_before_worker_launch_is_terminal(monkeypatch):
    from backend.api.v2 import routes

    monkeypatch.setattr(
        routes,
        "_engine",
        lambda *a, **kw: dict(status="interrupted", phase="interrupted", job_id="job"),
    )
    view = routes._training_view(None, {"id": "project"}, "job")
    assert view["state"] == view["stage"] == "failed"


def test_broken_model_evidence_sends_photo_to_review(monkeypatch):
    from backend.api.v2 import routes

    def unavailable(*args):
        raise OSError("unreadable model metadata")

    monkeypatch.setattr(routes, "_anomaly_data", unavailable)
    result = routes._anomaly_predict({}, "model", b"photo", "photo.jpg")
    assert result["verdict"] == "REVIEW"
    assert result["processingError"] == "processing_failed"
    assert result["reason"] == "model_evidence_unavailable"


def test_first_allow_checks_selected_candidate_and_current_threshold(server, monkeypatch):
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import routes, store

    app, api = server
    pid = create(api, "후보 비교", "anomaly")
    directory, = Path(app.state.project_dir).glob(f"*-{pid}")
    project = _load_project_unfenced(directory)
    with store.transaction(project) as state:
        store.add_job(state, "first", "training", searchId="search", last_state="done", created_at=1)
        store.add_job(state, "second", "training", searchId="search", last_state="done", created_at=2)
        store.add_job(state, "search", "search", automatic=True, selectedModelId="first",
                      last_state="done", candidates=[{"jobId": "first"}, {"jobId": "second"}])

    # Give both candidates identical evidence to isolate model selection from inference.
    facts = dict(reason="miss_bound_exceeded", threshold=.5, missRateTarget=.05,
                 missRateUpper95=None, independentMisses=0, independentDefects=0)
    monkeypatch.setattr(routes, "_job_view", lambda *args: {"state": "done"})
    monkeypatch.setattr(routes, "_anomaly_data", lambda *args: (None, [], facts))

    def release(model, threshold):
        revision = api.get(f"/api/v2/projects/{pid}").json()["validationPolicy"]["releaseRevision"]
        return api.put(f"/api/v2/projects/{pid}/models/{model}/auto-ok", headers={"If-Match": revision},
                       json={"enabled": True, "writtenReason": "평가 기록을 검토했습니다.", "reason": facts["reason"], "threshold": threshold})

    with store.transaction(project) as state:
        store.add_job(state, "pending", "training", last_state="running", created_at=4)
    assert release("first", .5).status_code == 409
    with store.transaction(project) as state:
        del state["jobs"]["pending"]
    assert release("second", .5).status_code == 409
    assert release("first", .4).status_code == 409
    assert store.read_state(project).get("autoOkOverride") is None
    assert release("first", .5).status_code == 200
    assert store.read_state(project)["autoOkOverride"]["modelId"] == "first"
    with store.transaction(project) as state:
        state["activeModelId"] = "second"
    assert release("first", .5).status_code == 409
    assert release("second", .5).status_code == 200
    assert store.read_state(project)["autoOkOverride"]["modelId"] == "second"


def test_release_checks_the_decision_and_field_counts_that_were_shown(server, monkeypatch):
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import routes, store

    app, api = server
    pid = create(api, "예외의 근거 변경", "anomaly")
    path = f"/api/v2/projects/{pid}"
    directory, = Path(app.state.project_dir).glob(f"*-{pid}")
    project = _load_project_unfenced(directory)
    with store.transaction(project) as state:
        store.add_job(state, "first", "training", last_state="done", created_at=1)
    facts = dict(reason="miss_bound_exceeded", threshold=.5, missRateTarget=.05,
                 missRateUpper95=None, independentMisses=0, independentDefects=0)
    monkeypatch.setattr(routes, "_job_view", lambda *args: {"state": "done"})
    monkeypatch.setattr(routes, "_anomaly_data", lambda *args: (None, [], dict(facts)))

    def read():
        response = api.get(path)
        response.raise_for_status()
        return response.json()["validationPolicy"]["releaseRevision"]

    def change(enabled, revision):
        return api.put(f"{path}/models/first/auto-ok", headers={"If-Match": revision},
                       json={"enabled": enabled, "writtenReason": "평가 근거를 확인했습니다.",
                             "reason": facts["reason"], "threshold": facts["threshold"]})

    before = read()
    missing = api.put(f"{path}/models/first/auto-ok",
                      json={"enabled": True, "writtenReason": "이전 화면에서 확인했습니다.",
                            "reason": facts["reason"], "threshold": facts["threshold"]})
    assert missing.status_code == 409 and missing.json()["code"] == "limitation_changed"
    facts.update(independentDefects=1, missRateUpper95=.99)
    assert change(True, before).status_code == 409
    first = read()
    assert first != before
    assert change(True, first).status_code == 200
    stale = change(True, first)
    assert stale.status_code == 409 and stale.json()["code"] == "limitation_changed"
    accepted = read()
    assert accepted != first
    assert change(False, accepted).status_code == 200
    # Even after revocation restores the same counts, a previously opened form is stale.
    assert change(True, first).status_code == 409
    assert change(False, accepted).status_code == 409
    state = store.read_state(project)
    assert state["autoOkOverride"] is None
    assert [row["enabled"] for row in state["autoOkHistory"]] == [True, False]
    assert change(True, read()).status_code == 200
