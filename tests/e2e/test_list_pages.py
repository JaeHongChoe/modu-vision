"""The review and Today responses that feed the two work lists, through the team server."""
import pytest

from backend import release_gate
from backend.conftest import drift_watch_already_satisfied  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_held_numbers_2026_12_30 import case, grow  # noqa: F401
from backend.tests.test_one_verdict_at_every_exit import another_model, unlinked_reject
from backend.tests.test_team_server import team  # noqa: F401


@pytest.fixture
def opened_release(monkeypatch):
    """Only the setup needs to record passes from an earlier release."""
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)


@pytest.mark.parametrize("today", [False, True], ids=["review", "today"])
def test_held_pass_has_one_place(case, monkeypatch, today):  # noqa: F811
    grow(case, 2, 5)
    another_model(case)

    def totals(*, opened):
        with monkeypatch.context() as gate:
            gate.setattr(release_gate, "AUTOMATIC_PASS", opened)
            response = case.api.get(case.base + "/review", params=dict(summary=True, includeOtherProjects=today))
        data = response.raise_for_status().json()
        if not opened:
            assert "modelStops" not in data
        model = sum(stop["count"] for stop in data.get("modelStops", []) if stop["projectId"] == case.project["id"])
        photos = sum(item["group"]["total"] for item in data["items"] if item.get("run") == case.root.name)
        return model, photos

    assert totals(opened=False) == (0, 4)
    before = totals(opened=True)
    assert sum(before) == 4 and before == (4, 0)
    unlinked_reject(case)
    assert totals(opened=False) == (0, 4)
    after = totals(opened=True)
    assert sum(after) == 4 and after == (0, 4)
