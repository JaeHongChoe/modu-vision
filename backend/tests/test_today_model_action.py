"""Home recommends work without opening any evaluation."""
from pathlib import Path

import pytest

from backend.api.v2 import designation, evaluation_jobs, home_summary, listed_use, model_binding, model_manifests, store
from backend.tests.test_api_v2 import create, imported, server, train  # noqa: F401


@pytest.mark.parametrize("case,expected", [
    ("unusable", "retrain_model"), ("retrain", "retrain_model"),
    ("new_unusable", "review_model"), ("compared_unusable", "retrain_model"),
    ("aged", "retrain_model"), ("changed", "start_inspection"),
    ("unknown", "start_inspection"), ("recent", "review_model"), ("choice", "review_model"),
    ("compared", "start_inspection"), ("designated", "start_inspection"),
    ("field", "start_inspection"), ("older", "start_inspection"), ("trial", "review_model"),
    ("other_photos", "review_model"), ("evaluated_again", "start_inspection"),
])
def test_next_model(case, expected, monkeypatch, tmp_path):
    project = dict(task="classification", models_dir=tmp_path)
    state = {"jobs": {"a": dict(manifestDigest="saved", created_at=2), "b": dict(created_at=1 if case == "older" else 3)}}
    if case == "designated":
        state[designation.HISTORY] = [{"modelId": "b"}]
    if case == "field":
        state["fieldComparisons"] = {"b": {"activeModelId": "a"}}
    if case in ("choice", "compared", "compared_unusable"):
        key = "selection-timed-calls" if case == "choice" else "test-timed-calls"
        state["jobs"]["b"]["comparisonScores"] = {key: {"split": "test"}}
    monkeypatch.setattr(home_summary.model_description, "unreadable", lambda *a: False)
    monkeypatch.setattr(home_summary, "should_retrain", lambda *a, **kw: case == "retrain")
    monkeypatch.setattr(store, "job_entry", lambda *a: store.JobRow())
    # Whether the stored evaluation speaks for the photos and labels of today has tests of its own.
    monkeypatch.setattr(model_manifests, "inputs_changed", lambda *a: case in ("other_photos", "evaluated_again"))
    monkeypatch.setattr(model_binding, "current_evaluation", lambda *a: dict(id="e") if case == "evaluated_again" else None)
    version, now = 1, 100
    monkeypatch.setattr(listed_use, "monotonic", lambda: now)
    monkeypatch.setattr(listed_use, "_version", lambda *a: ("snapshot", version))
    if case != "unknown":
        listed_use.read(project, Path(tmp_path / "a"), {}, False, lambda: dict(
            code="not_usable" if case.endswith("unusable") or case in ("aged", "changed") else "usable", good=5, defects=5,
            missed=0, review=0, goodPassed=5))
    if case in ("aged", "changed"):
        now += 61
    if case == "changed":
        version += 1
    newest = "a" if case in ("unknown", "unusable", "retrain", "aged", "changed", "other_photos", "evaluated_again") else "b"
    if case == "trial":
        assert home_summary.model_action(project, state, "b", None, newest, "a") == expected
    else:
        assert home_summary.model_action(project, state, "a", "a", newest) == expected


def test_home_does_not_request_evaluation(server, monkeypatch):  # noqa: F811
    _, api = server
    pid = create(api)
    imported(api, pid)
    train(api, pid)

    def forbidden(*args, **kwargs):
        pytest.fail("home requested an evaluation")

    monkeypatch.setattr(evaluation_jobs, "run", forbidden)
    monkeypatch.setattr(evaluation_jobs, "evaluated", forbidden)
    monkeypatch.setattr(listed_use, "_dense", forbidden)
    item = next(p for p in api.get("/api/v2/home").json()["items"] if p["projectId"] == pid)
    assert item["nextAction"] == "start_inspection"


def test_home_keeps_a_result_link_but_only_resumes_unfinished_inspections(server, monkeypatch):  # noqa: F811
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    imported(api, pid)
    project = _project(app, pid)
    (home_summary.inspection.home(project) / "run").mkdir(parents=True)
    monkeypatch.setattr(store, "run_file", lambda root: True)
    with store.transaction(project) as state:
        store.add_job(state, "a", "training", last_state="done")
    monkeypatch.setattr(home_summary, "model_action", lambda *a: "start_inspection")
    for status in ("accepted", "running", "paused", "stopping", "failed", "needs_review", "completed", "aborted"):
        monkeypatch.setattr(home_summary.inspection, "status", lambda *a, **kw: dict(
            id="run", state=status, createdAt="2026-01-01", modelId="a", reviewCount=0, needsReviewCount=0))
        row = home_summary.summarize(project)
        assert row["latestRun"]["id"] == "run"
        assert row["nextAction"] == ("start_inspection" if status in ("completed", "aborted") else "open_inspection"), status
