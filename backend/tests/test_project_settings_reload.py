"""The project settings form should reload the same goals it saved."""
import pytest

from backend.tests.test_api_v2 import installed_optional_task_engines  # noqa: F401
from backend.tests.test_team_assistant import session  # noqa: F401

pytest_plugins = ["backend.tests.test_team_server"]
API = "/api/v2/projects"


@pytest.mark.parametrize("task", ["classification", "anomaly", "detection", "segmentation"])
def test_settings_reload_preserves_the_selected_miss_rate_on_every_supported_task(session,  # noqa: F811
                                                                                  installed_optional_task_engines, task):
    _, client = session
    created = client.post(API, json={"name": "기준 확인", "task": task, "missRateTarget": .02})
    created.raise_for_status()
    url = f"{API}/{created.json()['id']}"
    original = client.get(url)
    changed = client.patch(url, json={"missRateTarget": .012}, headers={"If-Match": original.headers["etag"]})
    changed.raise_for_status()
    assert client.get(url).json()["missRateTarget"] == .012
    assert changed.json()["missRateTarget"] == .012
    assert original.json()["missRateTarget"] == .02
    refused = client.patch(url, json={"missRateTarget": .05}, headers={"If-Match": original.headers["etag"]})
    assert refused.status_code == 409 and refused.json()["code"] == "policy_changed"
    assert client.get(url).json()["missRateTarget"] == .012
