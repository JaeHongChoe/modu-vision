import numpy as np

from backend.engine.label_priority import Candidate, disagree, rank
from backend.tests.test_api_v2 import create, server  # noqa: F401


def test_ranking_uses_uncertainty_disagreement_and_diversity():
    rows = [
        Candidate("a", np.array([1., 0.]), .99, True),
        Candidate("b", np.array([1., 0.]), .98, True),
        Candidate("c", np.array([0., 1.]), .9, False),
    ]
    entries = rank(rows, [np.array([1., 0.])], 3)
    assert [entry["photoId"] for entry in entries] == ["a", "c", "b"]
    assert any("두 모델" in text for text in entries[0]["reasons"])
    assert any("학습" in text for text in entries[1]["reasons"])
    assert entries[2]["diversity"] == 0


def test_queue_refuses_an_unsupported_task_and_missing_model(server):
    _, api = server
    for task, status, code in (("segmentation", 422, "unsupported_task"),
                               ("classification", 404, "not_found")):
        project = create(api, task, task)
        response = api.get(f"/api/v2/projects/{project}/models/job_missing/label-queue")
        assert (response.status_code, response.json()["code"]) == (status, code)


def test_detection_models_can_disagree_on_location_with_the_same_class():
    left = dict(cls="defect", x=0., y=0., w=10., h=10.)
    close = dict(left, x=1.)
    elsewhere = dict(left, x=30.)
    assert not disagree(("NG", [left]), ("NG", [close]))
    assert disagree(("NG", [left]), ("NG", [elsewhere]))
