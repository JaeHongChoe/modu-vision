"""Failed and stopped trainings stay visible, with a cause a line engineer can act on (service-readiness B3, S3).

No worker process is started or killed here: the engine's view of a killed worker is replaced by the exact record
the local worker supervisor writes when its owned process ends without a receipt (exit -9), and the trainer's CUDA
probe is replaced by a fixed answer.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import photo_pages, routes, store, training_device, training_history
from backend.engine.job_observation import classify_observation

KILLED = "Owned worker exited before terminal publication (exit -9)"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    from backend.main import create_app
    app = create_app(project_dir=str(tmp_path_factory.mktemp("v2-failures") / "projects"))
    app.state.device_preference = "cpu"
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    return app, api


def create(api, name, task="classification"):
    response = api.post("/api/v2/projects", json={"name": name, "task": task})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def context(app, project_id):
    root = next(Path(app.state.project_dir).glob("*-" + project_id))
    return {"id": project_id, "project_dir": str(root), "task": "classification"}


def put_jobs(app, project_id, jobs):
    project = context(app, project_id)
    with store.project_lock(project), photo_pages.connection(project) as db:
        for jid in jobs:
            db.execute("DELETE FROM jobs WHERE id=?", (jid,))
        photo_pages.insert_jobs(db, jobs)


def finished_model(created, user="kim"):
    return {"kind": "training", "created_at": created, "last_state": "done", "speed": "fast", "created_by": user,
            "started_ns": int(created * 1e9) + 10**9, "finished_ns": int(created * 1e9) + 61 * 10**9}


@pytest.mark.parametrize("error, cause, code, expected", [
    (KILLED, "killed", None, "worker_stopped"),
    ("Owned training worker exited without a terminal receipt (exit 1)", None, None, "worker_stopped"),
    (training_device.UNAVAILABLE, None, "engine_unavailable", "gpu_unavailable"),
    ("RuntimeError: No CUDA GPUs are available", None, None, "gpu_unavailable"),
    ("CUDA error: out of memory", "out_of_memory", None, "out_of_memory"),
    ("OSError: [Errno 28] No space left on device: '/srv/data/models/x'", "disk_full", None, "disk_full"),
    ("서버 재시작으로 탐색을 중단했습니다.", None, None, "server_restarted"),
    ("보존 원본이 없거나 해시가 다릅니다.", None, "photo_integrity", "data_changed"),
    ("pretrained weights not found", None, None, "pretrained_missing"),
    ("서버에 학습 환경을 설정하십시오.", None, "engine_unavailable", "setup_missing"),
    ("RuntimeError: 학습에 반영할 수 있는 합성 불량이 없습니다.", "worker_failed", None, "synthesis_empty"),
    ("학습용 사진에서 붙여넣을 실제 불량 영역을 찾지 못했습니다.", None, None, "synthesis_no_donor"),
    ("ValueError: something unexpected", "worker_failed", None, "unknown"),
    (None, None, None, "unknown"),
])
def test_internal_worker_errors_map_to_a_small_set_of_causes(error, cause, code, expected):
    assert training_history.failure_code(error, cause, code) == expected


@pytest.mark.parametrize("payload, fragment", [
    (None, "학습이 실패했습니다."),
    ({}, "학습이 실패했습니다."),
    ({"message": None, "details": "getitune 학습 실패 (종료 코드 -9)."}, "원인을 알 수 없습니다."),
    ({"message": "", "details": "준비 중 오류"}, "준비 중 오류"),
])
def test_training_view_handles_sparse_failure_records(monkeypatch, payload, fragment):
    monkeypatch.setattr(routes, "_engine", lambda *args, **kwargs: {"status": "failed", "error": payload})
    view = routes._training_view(None, {"id": "project"}, "job")
    assert view["state"] == "failed" and fragment in view["error"]


def test_a_killed_worker_is_observed_as_killed_and_its_detail_hides_server_folders():
    assert classify_observation("failed", exit_code=-9, error=KILLED).cause == "killed"
    explained = training_history.explain("OSError: [Errno 28] No space left on device: '/srv/team/data/models/job_1/x.pt'")
    assert explained["code"] == "disk_full"
    assert "/srv" not in explained["detail"] and "x.pt" in explained["detail"]


def test_a_killed_training_after_a_finished_model_is_the_last_run_on_every_screen(server, monkeypatch):
    app, api = server
    project = create(api, "실패 표시")
    now = time.time() - 600
    put_jobs(app, project, {"job_first": finished_model(now)})
    put_jobs(app, project, {"job_killed": {"kind": "training", "created_at": now + 300, "last_state": "running",
                                           "speed": "fast", "created_by": "lee",
                                           "durationBasis": {"advanced": {"model": "efficientnet_b0"}}}})
    original = routes._training_view

    def engine_view(request, project_, job_id):
        if job_id != "job_killed":
            return original(request, project_, job_id)
        # The supervisor's record after the owned worker died (exit -9) with nobody watching.
        return {"id": job_id, "projectId": project, "kind": "training", "state": "failed", "stage": "failed",
                "error": KILLED, "failureCause": "killed", "cancel": {"requested": False}}
    monkeypatch.setattr(routes, "_training_view", engine_view)

    # A read cannot settle an abandoned receipt. Startup recovers it even if nobody opens the job.
    api.get(f"/api/v2/projects/{project}/jobs/job_killed").raise_for_status()
    from backend.tests.test_operating_model import _project
    current = _project(app, project)
    assert store.job_entry(current, "job_killed")["last_state"] == "running"
    routes.recover_trainings(app, current)
    assert store.job_entry(current, "job_killed")["last_state"] == "failed"
    monkeypatch.setattr(routes, "_training_view", lambda *_: pytest.fail("settled twice"))
    routes.recover_trainings(app, current)
    monkeypatch.setattr(routes, "_training_view", engine_view)
    listed = next(p for p in api.get("/api/v2/projects").json()["items"] if p["id"] == project)
    assert listed["latestModelId"] == "job_first"
    last = listed["lastTraining"]
    assert last["id"] == "job_killed" and last["state"] == "failed" and last["kind"] == "advanced"
    assert last["failure"] == {"code": "worker_stopped", "detail": KILLED}
    assert last["createdBy"] == "lee" and last["modelId"] is None

    view = api.get(f"/api/v2/projects/{project}").json()
    assert view["lastTraining"]["failure"]["code"] == "worker_stopped"
    assert view["latestJob"]["state"] == "failed" and view["latestModelId"] == "job_first"

    job = api.get(f"/api/v2/projects/{project}/jobs/job_killed").json()
    assert job["state"] == "failed" and job["failure"] == {"code": "worker_stopped", "detail": KILLED}
    assert "failureCause" not in job

    # The cause is kept with the run, so the history still explains it after the engine record is gone.
    monkeypatch.setattr(routes, "_training_view", original)
    history = api.get(f"/api/v2/projects/{project}/trainings").json()["items"]
    assert [run["id"] for run in history] == ["job_killed", "job_first"]
    assert history[0]["failure"]["code"] == "worker_stopped"
    first = history[1]
    assert first["state"] == "done" and first["kind"] == "quick" and first["modelId"] == "job_first"
    assert first["durationSeconds"] == 60.0 and first["createdBy"] == "kim" and first["finishedAt"]


def test_missing_engine_record_refuses_model_use_without_rewriting_completion(server, monkeypatch):
    from backend.api import routes_training

    app, api = server
    pid = create(api, "복구 점검")
    model = "job_" + "c" * 32
    receipt = finished_model(time.time() - 600)
    put_jobs(app, pid, {model: receipt})
    base = f"/api/v2/projects/{pid}"
    monkeypatch.setattr(routes_training, "get_training_status", lambda **kw: {"job_id": None, "status": "idle"})
    for suffix in (f"/models/{model}/results", f"/jobs/{model}"):
        response = api.get(base + suffix)
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "training_history_unavailable"
        assert "복구" in response.json()["message"]
        assert store.job_entry(context(app, pid), model) == receipt
    history = api.get(base + "/trainings").json()["items"]
    assert history[0]["state"] == "done"
    # Recovery can make the same job verifiable again. No additional training is needed.
    monkeypatch.setattr(routes_training, "get_training_status",
                        lambda **kw: {"job_id": model, "status": "completed"})
    assert api.get(base + f"/jobs/{model}").json()["state"] == "done"


@pytest.mark.parametrize("last_state", ["failed", "stopped"])
def test_missing_engine_record_preserves_the_last_terminal_outcome(server, monkeypatch, last_state):
    from backend.api import routes_training

    app, api = server
    pid = create(api, "기록 보존 " + last_state)
    jid = "job_" + "d" * 32
    receipt = dict(finished_model(time.time() - 600), last_state=last_state)
    if last_state == "failed":
        receipt.update(error=KILLED, failureCause="killed")
    put_jobs(app, pid, {jid: receipt})
    monkeypatch.setattr(routes_training, "get_training_status", lambda **kw: {"job_id": None, "status": "idle"})
    response = api.get(f"/api/v2/projects/{pid}/jobs/{jid}")
    assert response.status_code == 200, response.text
    job = response.json()
    assert job["state"] == last_state
    if last_state == "failed":
        assert job["failure"]["code"] == "worker_stopped"
    else:
        assert not job.get("error")
    assert store.job_entry(context(app, pid), jid) == receipt


def test_deleted_automatic_selection_stays_only_in_history(server):
    app, api = server
    pid = create(api, "자동 학습 기록")
    candidate = dict(finished_model(100), searchId="auto", validationOnly=True,
                     deletedAt="2026-12-10T01:00:00Z")
    search = dict(kind="search", automatic=True, created_at=99, finished_at=162,
                  last_state="done", candidates=[{"jobId": "candidate", "state": "done"}],
                  selectedModelId="candidate")
    put_jobs(app, pid, {"candidate": candidate, "auto": search})
    prefix = f"/api/v2/projects/{pid}"
    view = api.get(prefix).json()
    assert view["resume"] == "train" and view["latestModelId"] is None
    recorded, = api.get(prefix + "/trainings").json()["items"]
    for row in (view["lastTraining"], recorded):
        assert row["state"] == "done"
        assert row["modelId"] is None
        assert row["deletedModelId"] == "candidate"


def test_the_history_and_the_list_of_models_say_one_strength(server):
    """The child of an automatic training has a speed of its own, which nobody chose."""
    app, api = server
    pid = create(api, "학습 강도")
    child = dict(finished_model(100), searchId="auto")
    search = dict(kind="search", automatic=True, created_at=99, finished_at=162, last_state="done", maxRuns=4,
                  candidates=[{"jobId": "child", "state": "done"}], selectedModelId="child")
    put_jobs(app, pid, {"child": child, "auto": search, "direct": dict(finished_model(50), speed="normal")})
    runs = api.get(f"/api/v2/projects/{pid}/trainings").json()["items"]
    assert {run["modelId"]: run["speed"] for run in runs} == {"child": "precise", "direct": "normal"}


def test_history_reaches_older_runs_once_even_during_a_new_training(server):
    app, api = server
    project = create(api, "이전 학습")
    at = time.time() - 900
    put_jobs(app, project, {f"job_{i:03}": finished_model(at) for i in range(203)})
    base = f"/api/v2/projects/{project}/trainings"
    page = api.get(base, params={"limit": 200}).json()["items"]
    assert len(page) == 200
    put_jobs(app, project, {"job_new": finished_model(at + 1)})
    older = api.get(base, params={"before": page[-1]["id"]}).json()["items"]
    assert [r["id"] for r in page + older] == [f"job_{i:03}" for i in reversed(range(203))]
    assert api.get(base, params={"before": older[-1]["id"]}).json()["items"] == []
    assert api.get(base, params={"before": "other-run"}).status_code == 404


def test_history_poll_reads_the_job_catalogue_once_without_loading_photos(server, monkeypatch):
    app, api = server
    project = create(api, "학습 기록 조회")
    put_jobs(app, project, {"job_finished": finished_model(time.time() - 900)})
    tables = []
    records = photo_pages.records

    def read(db, table, *args, **kwargs):
        tables.append(table)
        return records(db, table, *args, **kwargs)

    monkeypatch.setattr(photo_pages, "records", read)
    shown = api.get(f"/api/v2/projects/{project}/trainings").json()["items"]
    assert [row["id"] for row in shown] == ["job_finished"]
    assert tables == ["jobs"]


def test_a_stopped_automatic_training_and_a_failed_search_are_runs_of_their_own(server):
    app, api = server
    project = create(api, "중지 표시")
    now = time.time() - 900
    put_jobs(app, project, {
        "job_old": finished_model(now),
        "job_child": {"kind": "training", "created_at": now + 101, "last_state": "failed", "searchId": "search_a",
                      "error": "RuntimeError: No CUDA GPUs are available", "failureCause": "worker_failed"},
        "search_a": {"kind": "search", "automatic": True, "created_at": now + 100, "finished_at": now + 130,
                     "created_by": "park", "last_state": "failed", "error": "RuntimeError: No CUDA GPUs are available",
                     "runs": 1, "maxRuns": 2,
                     "candidates": [{"options": {}, "state": "failed", "jobId": "job_child"},
                                    {"options": {}, "state": "cancelled", "jobId": None}]},
    })
    failed = api.get(f"/api/v2/projects/{project}").json()["lastTraining"]
    assert failed["id"] == "search_a" and failed["kind"] == "automatic" and failed["state"] == "failed"
    assert failed["failure"]["code"] == "gpu_unavailable" and failed["durationSeconds"] == 30.0
    assert failed["candidates"] == 2 and failed["failedCandidates"] == 1

    put_jobs(app, project, {
        "search_b": {"kind": "search", "automatic": True, "created_at": now + 200, "finished_at": now + 220,
                     "created_by": "park", "last_state": "stopped", "runs": 1, "maxRuns": 2,
                     "candidates": [{"options": {}, "state": "cancelled", "jobId": None}]},
    })
    stopped = api.get(f"/api/v2/projects/{project}").json()["lastTraining"]
    assert stopped["id"] == "search_b" and stopped["state"] == "stopped" and stopped["failure"] is None
    ids = [run["id"] for run in api.get(f"/api/v2/projects/{project}/trainings").json()["items"]]
    assert ids == ["search_b", "search_a", "job_old"]  # the candidate training is part of its search


def test_an_unusable_configured_gpu_is_stated_on_the_gpu_page_home_and_training_screen(server, monkeypatch):
    app, api = server
    project = create(api, "GPU 없음")
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", sys.executable)
    monkeypatch.setattr(training_device, "_probe", lambda python: 0)
    training_device.clear_cache()
    monkeypatch.setattr(app.state, "device_preference", "cuda")
    try:
        gpus = api.get("/api/v2/server/gpus").json()["training"]
        assert gpus["state"] == "unavailable" and gpus["visibleDevices"] == 0
        assert gpus["message"] == training_device.UNAVAILABLE and gpus["action"] == training_device.ACTION
        assert api.get("/api/v2/home").json()["trainingDevice"]["state"] == "unavailable"
        estimate = api.get(f"/api/v2/projects/{project}/training/estimate").json()
        assert estimate["trainingDevice"]["message"] == training_device.UNAVAILABLE
        # The preflight refuses with the same sentence, and a run that failed with it is explained as the GPU.
        with pytest.raises(routes.ApiV2Error) as refused:
            routes._getitune_device(type("R", (), {"app": app})())
        assert refused.value.status == 503 and refused.value.message == training_device.UNAVAILABLE
        assert training_history.failure_code(refused.value.message) == "gpu_unavailable"

        monkeypatch.setattr(training_device, "_probe", lambda python: None)
        training_device.clear_cache()
        assert api.get("/api/v2/home").json()["trainingDevice"]["state"] == "unchecked"

        monkeypatch.setattr(training_device, "_probe", lambda python: 1)
        training_device.clear_cache()
        assert api.get("/api/v2/server/gpus").json()["training"]["state"] == "ok"
        assert api.get("/api/v2/home").json()["trainingDevice"] is None
    finally:
        training_device.clear_cache()


def test_auto_and_cpu_servers_never_report_an_unusable_gpu(server, monkeypatch):
    app, api = server
    monkeypatch.setattr(training_device, "_probe", lambda python: pytest.fail("auto and cpu do not probe"))
    for preference, state in (("auto", "ok"), ("cpu", "cpu")):
        monkeypatch.setattr(app.state, "device_preference", preference)
        assert api.get("/api/v2/server/gpus").json()["training"]["state"] == state
        assert api.get("/api/v2/home").json()["trainingDevice"] is None


def test_a_detection_project_states_the_missing_pretrained_file(server, monkeypatch, tmp_path):
    app, api = server
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(tmp_path / "empty"))
    monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)
    project = create(api, "검출 시작 파일", task="detection")
    estimate = api.get(f"/api/v2/projects/{project}/training/estimate").json()
    assert estimate["initialization"] == "scratch" and estimate["initializationReason"] == "file_missing"


def test_interrupted_preparation_without_request_evidence_is_not_labelled_quick(server):
    app, api = server
    project = create(api, "이전 학습 기록")
    put_jobs(app, project, {"job_old_preparation": dict(
        kind="training", created_at=100, preparing="earlier", last_state="stopped", finished_ns=102 * 10**9,
    )})
    run = api.get(f"/api/v2/projects/{project}/trainings").json()["items"][0]
    assert run["kind"] == "unrecorded" and run["durationSeconds"] == 2.0


@pytest.mark.parametrize("outcome", ["failed", "stopped"])
def test_retry_settings_are_only_the_submitted_fields_for_an_operator(server, outcome):
    app, api = server
    pid = create(api, "중단한 학습 조건")
    options = {"model": "patch_resnet18", "epochs": 7, "seed": 0, "synthesis": {
        "mode": "mixed", "roiFraction": [0, 0, .25, 1], "syntheticPerGood": .25}}
    entry = dict(kind="training", created_at=100, preparing="earlier", last_state=outcome,
                 finished_ns=102 * 10**9, advancedRequested=True, requestedSettings=options,
                 durationBasis={"advanced": {"model": "another", "internal": "private"}})
    put_jobs(app, pid, {"job_adv": entry})
    root = f"/api/v2/projects/{pid}"
    run = api.get(root).json()["lastTraining"]
    assert run["kind"] == "advanced" and run["state"] == outcome
    settings = run["requestedSettings"]
    assert set(settings) == set(options) and settings["epochs"] == 7 and settings["seed"] == 0
    assert settings["model"] == options["model"] and settings["synthesis"]["roiFraction"] == [0, 0, .25, 1]
    # Project lists and read-only history never carry the form.
    history = api.get(root + "/trainings").json()["items"][0]
    assert "requestedSettings" not in history
    assert "requestedSettings" not in training_history.with_retry_settings(history, {"job_adv": entry}, ["read"])
    for bad in (None, [], {"internal": "private"}, dict(options, epochs="wrong")):
        record = {"job_adv": dict(entry, requestedSettings=bad)}
        assert "requestedSettings" not in training_history.with_retry_settings(history, record, ["operate"])
    for change in ({"kind": "search"}, {"kind": "quick"}, {"state": "done"}, {"state": "running"}):
        raw = dict(history, **change)
        assert "requestedSettings" not in training_history.with_retry_settings(raw, {"job_adv": entry}, ["operate"])


def test_an_advanced_request_with_empty_options_is_still_advanced():
    base = dict(last_state="failed", created_at=time.time(), started_ns=time.time_ns(), finished_ns=time.time_ns(),
                error="이전 모델의 클래스 순서, 레시피 또는 입력 계약이 다릅니다.")
    assert training_history._training_row("job_a", {**base, "durationBasis": {"advanced": {}}})["kind"] == "advanced"
    assert training_history._training_row("job_q", {**base, "durationBasis": {"speed": "fast"}})["kind"] == "quick"
    # A Korean refusal the cause map does not know stays the detail, for the screen to show as the reason.
    failure = training_history._training_row("job_a", {**base, "durationBasis": {}})["failure"]
    assert failure == {"code": "unknown", "detail": base["error"]}


def test_member_receives_failure_code_without_worker_detail():
    run = {"failure": training_history.explain(KILLED, "killed")}
    assert training_history.visible_run(run, {"administrator": False})["failure"] == {
        "code": "worker_stopped", "detail": None}
    assert training_history.visible_run(run, {"administrator": True})["failure"]["detail"] == KILLED


def test_saved_candidate_progress_does_not_expose_worker_text():
    progress = {"error": KILLED, "failure": training_history.explain(KILLED, "killed")}
    saved = {"kind": "search", "error": KILLED, "candidates": [{"error": KILLED, "progress": progress}]}
    member = training_history.visible_job(saved, {"administrator": False})
    assert member["candidates"] == [{"progress": {"failure": {"code": "worker_stopped", "detail": None}}}]
    assert "error" not in member and progress["error"] == KILLED
