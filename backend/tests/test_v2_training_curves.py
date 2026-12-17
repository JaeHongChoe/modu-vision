"""Training curves (competitor gap b6, wave 1-C): the engine's epoch records reach the screens and are kept.

The engine side is exercised without an engine: the GetiTune script's MODU_EPOCH line goes through the same parser
and status callback the worker uses. The server side uses one real CPU training (the smoke profile) and then
replaces the engine's view to show that the kept curve survives a restart and an engine that forgot the job.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import photo_pages, routes, store, training_curves
from backend.engine.getitune_adapter import epoch_record
from backend.engine.training_status import _StatusWriter, _TrainingStatusCallback, epoch_row
from backend.tests.test_api_v2 import create, imported, wait


class Recorder:
    def __init__(self):
        self.calls = []

    def on_epoch_end(self, *args):
        self.calls.append(args)


def test_epoch_rows_keep_finite_scores_per_epoch_and_never_invent_values():
    row = epoch_row(3, 0.5, None, 0.001, {"val/accuracy": 0.75, "missed": 2, "bad": float("nan"),
                                         "inf": float("inf"), "text": "x", "none": None})
    assert row == {"epoch": 3, "train_loss": 0.5, "val_loss": None, "lr": 0.001,
                   "metrics": {"val/accuracy": 0.75, "missed": 2.0}}
    assert "metrics" not in epoch_row(1, None, None, None, {})
    assert epoch_row(1, "nan", None, None, None)["train_loss"] is None


def test_curve_points_do_not_turn_unavailable_scores_or_invalid_counts_into_measurements():
    point = training_curves._point({"epoch": 2, "train_loss": 1e-6, "metrics": {
        "val/accuracy": 0.99996, "val/precision": -1, "val/recall": 0.00004,
        "val/map": 1.01, "val/map_50": 1, "val/Dice": 0, "val/mIoU": False,
        "missed": 1.5, "rejected": -1, "goods": 10, "defects": 5.0,
    }})
    assert point == {"epoch": 2, "trainLoss": 1e-6, "valLoss": None, "accuracy": 0.99996,
                     "recall": 0.00004, "map50": 1, "dice": 0, "goods": 10, "defects": 5}
    points = training_curves._point({"epoch": 3, "metrics": {
        "defects": 1, "missed": 2, "goods": 0, "rejected": 0,
    }})
    assert "missed" not in points and points["rejected"] == 0
    assert training_curves._point({"epoch": 4, "metrics": ["val/accuracy"]}) == {
        "epoch": 4, "trainLoss": None, "valLoss": None,
    }


def test_getitune_epoch_lines_reach_the_status_history_with_validation_scores(tmp_path):
    writer = _StatusWriter(tmp_path, "job_curve", "train", "a" * 64)
    callback = _TrainingStatusCallback(writer)
    epoch_record(callback, json.dumps({"epoch": 1, "epochs": 4, "trainLoss": 0.9, "lr": 0.01,
                                       "metrics": {"val/accuracy": 0.5, "missed": 3, "defects": 6}}), 4)
    epoch_record(callback, json.dumps({"epoch": 2, "epochs": 4, "trainLoss": 0.6,
                                       "metrics": {"val/accuracy": 0.75, "missed": 1, "defects": 6}}), 4)
    status = json.loads((tmp_path / "status.json").read_text())
    assert status["total_epochs"] == 4 and status["current_epoch"] == 2
    assert [r["epoch"] for r in status["loss_history"]] == [1, 2]
    assert status["loss_history"][1]["metrics"] == {"val/accuracy": 0.75, "missed": 1.0, "defects": 6.0}
    assert status["loss_history"][1]["val_loss"] is None


@pytest.mark.parametrize("line", ["", "{", "[]", json.dumps({"epoch": 0}), json.dumps({"trainLoss": 1}),
                                  json.dumps({"epoch": "two"})])
def test_a_malformed_epoch_line_is_ignored(line):
    recorder = Recorder()
    epoch_record(recorder, line, 5)
    assert recorder.calls == []


def test_epoch_record_passes_one_based_epochs_and_the_recipe_total_when_absent():
    recorder = Recorder()
    epoch_record(recorder, json.dumps({"epoch": 2, "trainLoss": 0.4}), 7)
    assert recorder.calls == [(1, 7, 0.4, None, 0.0, {})]


def project_context(tmp_path, task="classification"):
    root = tmp_path / "project"
    (root / "v2").mkdir(parents=True)
    return {"id": "p", "project_dir": str(root), "models_dir": str(tmp_path / "models"), "task": task}


def status(epochs, state="running", total=5, job="job_c"):
    return {"job_id": job, "status": state, "total_epochs": total,
            "loss_history": [{"epoch": e, "train_loss": 1 / e, "val_loss": None, "lr": 0.01,
                              "metrics": {"val/accuracy": e / 10, "missed": 5 - e, "defects": 5}} for e in epochs]}


def test_observe_keeps_the_curve_merges_epochs_and_never_shortens_it(tmp_path):
    project = project_context(tmp_path)
    training_curves.observe(project, "job_c", status([1, 2]))
    kept = training_curves.read(project, "job_c")
    assert [r["epoch"] for r in kept["epochs"]] == [1, 2] and kept["final"] is False and kept["totalEpochs"] == 5
    # An engine that lost its record (no history) and a shorter history leave the kept epochs in place.
    training_curves.observe(project, "job_c", {"job_id": "job_c", "status": "completed", "loss_history": []})
    training_curves.observe(project, "job_c", status([2, 3], state="completed"))
    kept = training_curves.read(project, "job_c")
    assert [r["epoch"] for r in kept["epochs"]] == [1, 2, 3] and kept["final"] is True
    point = training_curves._point(kept["epochs"][2])
    assert point == {"epoch": 3, "trainLoss": pytest.approx(1 / 3), "valLoss": None, "accuracy": 0.3,
                     "missed": 2, "defects": 5}


def test_observe_ignores_another_jobs_status_unsafe_ids_and_never_raises(tmp_path):
    project = project_context(tmp_path)
    training_curves.observe(project, "job_c", status([1], job="job_other"))
    training_curves.observe(project, "../escape", status([1], job="../escape"))
    training_curves.observe(project, "job_c", {"job_id": "job_c", "loss_history": "broken"})
    assert not (Path(project["project_dir"]) / "v2" / "training-curves").exists() or not any(
        (Path(project["project_dir"]) / "v2" / "training-curves").iterdir())
    assert not (tmp_path / "escape.json").exists()


def test_single_fit_methods_are_named_not_drawn(tmp_path):
    project = project_context(tmp_path)
    (Path(project["models_dir"]) / "job_f").mkdir(parents=True)
    (Path(project["models_dir"]) / "job_f" / "getitune-input.json").write_text(json.dumps({"frozenBackbone": "resnet18"}))
    assert training_curves.single_fit(project, "job_f")
    assert not training_curves.single_fit(project, "job_g")
    assert training_curves.single_fit(project_context(tmp_path / "a", task="anomaly"), "job_g")


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    from backend.main import create_app
    folder = tmp_path_factory.mktemp("v2-curves") / "projects"
    app = create_app(project_dir=str(folder))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "smoke"
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    project = create(api, "학습 곡선")
    imported(api, project)
    started = api.post(f"/api/v2/projects/{project}/training", json={"speed": "fast"})
    assert started.status_code == 202, started.text
    model = started.json()["id"]
    # Under CPU contention the smoke worker can still be preparing at 180s,
    # before there is an epoch to report. Keep a hard bound on this shared setup.
    assert wait(api, project, model, timeout=240)["state"] == "done"
    return app, api, project, model, folder


def test_a_finished_training_serves_its_recorded_curve(trained):
    _, api, project, model, _ = trained
    body = api.get(f"/api/v2/projects/{project}/trainings/{model}/curves").json()
    assert body["runId"] == model and body["kind"] == "training"
    (series,) = body["series"]
    assert series["method"] == "epochs" and series["state"] == "done" and series["candidate"] is None
    assert [p["epoch"] for p in series["points"]] == list(range(1, len(series["points"]) + 1))
    assert all(p["trainLoss"] is not None and p["valLoss"] is not None for p in series["points"])


def test_the_curve_survives_a_restart_and_an_engine_that_forgot_the_job(trained, monkeypatch):
    from backend.main import create_app
    _, _, project, model, folder = trained
    before = TestClient(trained[0], headers={"X-Vision-Token": trained[0].state.api_token}).get(
        f"/api/v2/projects/{project}/trainings/{model}/curves").json()["series"][0]["points"]
    restarted = create_app(project_dir=str(folder))
    api = TestClient(restarted, headers={"X-Vision-Token": restarted.state.api_token})
    monkeypatch.setattr(routes, "_engine", lambda *a, **k: {"status": "idle", "job_id": None})
    after = api.get(f"/api/v2/projects/{project}/trainings/{model}/curves").json()["series"][0]
    assert after["points"] == before and after["method"] == "epochs"


def test_a_search_returns_one_curve_per_candidate_and_marks_the_selected_one(trained):
    app, api, project, model, _ = trained
    root = next(Path(app.state.project_dir).glob("*-" + project))
    context = {"id": project, "project_dir": str(root), "models_dir": str(root / "models"), "task": "classification"}
    training_curves.observe(context, "job_cand_b", status([1, 2, 3], state="completed", job="job_cand_b"))
    now = time.time()
    with store.project_lock(context), photo_pages.connection(context) as db:
        photo_pages.insert_jobs(db, {
            "job_cand_b": {"kind": "training", "created_at": now, "last_state": "done", "searchId": "search_c",
                           "validationOnly": True},
            "search_c": {"kind": "search", "automatic": True, "created_at": now, "last_state": "done",
                         "selectedModelId": "job_cand_b", "runs": 2, "maxRuns": 2,
                         "candidates": [{"options": {}, "state": "failed", "jobId": None},
                                        {"options": {}, "state": "done", "jobId": "job_cand_b"}]}})
    body = api.get(f"/api/v2/projects/{project}/trainings/search_c/curves").json()
    assert body["kind"] == "search" and len(body["series"]) == 1
    series = body["series"][0]
    assert series["jobId"] == "job_cand_b" and series["selected"] and series["candidate"] == 2
    assert [p["accuracy"] for p in series["points"]] == [0.1, 0.2, 0.3]


def test_a_candidate_not_yet_handed_to_the_engine_is_queued_not_failed(trained, monkeypatch):
    app, api, project, _, _ = trained
    root = next(Path(app.state.project_dir).glob("*-" + project))
    context = {"id": project, "project_dir": str(root), "models_dir": str(root / "models"), "task": "classification"}
    asked = []
    # Background timing checks use the same entry point. Returning idle for
    # their real model can persist a failed state on the shared training.
    engine = routes._engine

    def record_call(*args, **kwargs):
        asked.append(kwargs.get("job_id"))
        return engine(*args, **kwargs)

    monkeypatch.setattr(routes, "_engine", record_call)
    now = time.time()
    with store.project_lock(context), photo_pages.connection(context) as db:
        photo_pages.insert_jobs(db, {
            "job_cand_new": {"kind": "training", "created_at": now, "last_state": "queued", "stage": "starting",
                             "preparing": "another-instance-or-this-one", "searchId": "search_new"},
            "search_new": {"kind": "search", "automatic": True, "created_at": now, "last_state": "running",
                           "runs": 2, "maxRuns": 2,
                           "candidates": [{"options": {}, "state": "running", "jobId": "job_cand_new"}]}})
    (series,) = api.get(f"/api/v2/projects/{project}/trainings/search_new/curves").json()["series"]
    assert series["state"] == "queued" and series["method"] == "epochs" and series["points"] == []
    assert "job_cand_new" not in asked  # the engine, which does not know the job yet, is not asked about it


def test_unknown_runs_and_other_projects_runs_are_not_found(trained):
    _, api, project, model, _ = trained
    assert api.get(f"/api/v2/projects/{project}/trainings/job_nope/curves").status_code == 404
    other = create(api, "다른 프로젝트")
    assert api.get(f"/api/v2/projects/{other}/trainings/{model}/curves").status_code == 404
