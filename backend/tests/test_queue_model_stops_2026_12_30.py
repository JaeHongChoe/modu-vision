"""A remedy for a whole model is not a decision on each photo."""
import pytest

from backend import release_gate
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_held_numbers_2026_12_30 import case, grow  # noqa: F401
from backend.tests.test_one_verdict_at_every_exit import STATES
from backend.tests.test_team_server import team  # noqa: F401


@pytest.mark.parametrize("shipped", [False, True])
@pytest.mark.parametrize("change,page", [
    ("another operating model", "model"), ("another pass criterion", "settings"),
    ("another good label", "settings"), ("no good label", "settings"),
    ("another inspection region", "region"), ("something is hidden from the model now", "region"),
    ("other model files", "model"), ("the evaluation no longer allows it", "evidence"),
])
def test_one_action_for_the_model(case, monkeypatch, change, page, shipped):  # noqa: F811
    grow(case, 2, 5)
    _, act, (_, _, reason) = STATES[change]
    act(case)
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", not shipped)
    # One dirty record of the same group. Its old and new contributions must not both count.
    case.record(lambda row: row.update(name="changed.png"))
    for options in ({}, dict(summary=True), dict(summary=True, includeOtherProjects=True)):
        answer = case.api.get(case.base + "/review", params=options).raise_for_status().json()
        assert answer["modelStops"] == [dict(projectId=case.project["id"], reason=reason, count=4, page=page)]
        assert not [item for item in answer["items"] if item.get("run") == case.root.name], answer
