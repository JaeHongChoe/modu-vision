"""Home recommends work without opening any evaluation."""
from pathlib import Path

import pytest

from backend.api.v2 import designation, evaluation_jobs, home_summary, listed_use, store
from backend.tests.test_api_v2 import create, imported, server, train  # noqa: F401


@pytest.mark.parametrize("case,expected", [
    ("unusable", "retrain_model"), ("retrain", "retrain_model"),
    ("unknown", "start_inspection"), ("recent", "review_model"), ("choice", "review_model"),
    ("compared", "start_inspection"), ("designated", "start_inspection"),
    ("field", "start_inspection"), ("older", "start_inspection"), ("trial", "review_model"),
])
def test_next_model(case, expected, monkeypatch, tmp_path):
    project = dict(task="classification", models_dir=tmp_path)
    state = {"jobs": {"a": dict(manifestDigest="saved", created_at=2), "b": dict(created_at=1 if case == "older" else 3)}}
    if case == "designated":
        state[designation.HISTORY] = [{"modelId": "b"}]
    if case == "field":
        state["fieldComparisons"] = {"b": {"activeModelId": "a"}}
    if case in ("choice", "compared"):
        key = "selection-timed-calls" if case == "choice" else "test-timed-calls"
        state["jobs"]["b"]["comparisonScores"] = {key: {"split": "test"}}
    monkeypatch.setattr(home_summary.model_description, "unreadable", lambda *a: False)
    monkeypatch.setattr(home_summary, "should_retrain", lambda *a, **kw: case == "retrain")
    monkeypatch.setattr(store, "job_entry", lambda *a: store.JobRow())
    monkeypatch.setattr(listed_use, "_version", lambda *a: ("snapshot", case))
    if case != "unknown":
        listed_use.read(project, Path(tmp_path / "a"), {}, False, lambda: dict(
            code="not_usable" if case == "unusable" else "usable", good=5, defects=5,
            missed=0, review=0, goodPassed=5))
    newest = "a" if case == "unknown" else "b"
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
