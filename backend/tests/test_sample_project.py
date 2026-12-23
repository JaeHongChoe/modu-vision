import time
from concurrent.futures import ThreadPoolExecutor

from backend.tests.test_api_v2 import photos, wait
from backend.tests.test_team_server import login, team


CAPABILITIES = "/api/v2/capabilities"
SAMPLE = "/api/v2/sample-project"


def test_sample_unavailable_without_engine(team, monkeypatch):
    _, client = team
    monkeypatch.delenv("MODU_GETITUNE_PYTHON", raising=False)
    admin = login(client, "admin")
    assert client.get(CAPABILITIES).json()["sampleProject"] is False
    response = client.post(SAMPLE, headers=admin)
    assert response.status_code == 503
    assert not client.get("/api/v2/projects").json()["items"]


def test_sample_is_private_idempotent_and_removable(team, monkeypatch):
    import sys

    _, client = team
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", sys.executable)
    assert client.post(SAMPLE).status_code == 401
    member = login(client, "member")
    caps = client.get(CAPABILITIES).json()
    assert caps["sampleProject"] is True
    assert caps["sampleProjectDetails"] == {"photos": 24, "labels": {"양품": 12, "불량": 12}}
    assert client.post(SAMPLE).status_code == 403  # CSRF token required
    with ThreadPoolExecutor(max_workers=2) as workers:
        responses = list(workers.map(lambda _: client.post(SAMPLE, headers=member), range(2)))
    assert all(response.is_success for response in responses), [r.text for r in responses]
    first, second = [r.json() for r in responses]
    assert first["id"] == second["id"]
    assert first["sample"] is second["sample"] is True
    assert first["variant"] == "goodbad" and first["normalLabel"] == "양품"
    assert first["name"].startswith("샘플") and first["latestModelId"] is None
    assert photos(client, first["id"])["counts"]["labels"] == {"양품": 12, "불량": 12}
    path = "/api/v2/projects/" + first["id"]
    assert client.patch(path, headers=member, json={"name": "Renamed sample"}).is_success
    assert client.post(SAMPLE, headers=member).json()["id"] == first["id"]
    assert client.get(path).json()["sample"] is True
    admin = login(client, "admin")
    own = client.post(SAMPLE, headers=admin).json()
    assert own["id"] != first["id"]
    member = login(client, "member")
    assert client.get("/api/v2/projects/" + own["id"]).status_code == 404
    assert client.delete(path, headers=member).is_success
    assert client.post(SAMPLE, headers=member).json()["id"] != first["id"]


def test_sample_made_without_a_mode_is_read_as_good_and_defect(team, monkeypatch, tmp_path):
    import json
    import sys

    from backend.api.v2 import store
    from backend.api.routes_project import _load_project_unfenced

    _, client = team
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", sys.executable)
    member = login(client, "member")
    made = client.post(SAMPLE, headers=member).json()
    # A sample stored before the classification mode was recorded has no variant.
    folder = next(f.parent for f in tmp_path.rglob("project.json")
                  if json.loads(f.read_text()).get("id") == made["id"])
    with store.transaction(_load_project_unfenced(folder)) as state:
        state.pop("variant")
    assert client.get("/api/v2/projects/" + made["id"]).json()["variant"] is None
    again = client.post(SAMPLE, headers=member).json()
    assert again["id"] == made["id"] and again["variant"] == "goodbad"


def test_sample_trains_with_the_default_product_cpu_recipe(team):
    import os

    import pytest

    from backend.api.v2.training_options import frozen_available
    from backend.engine.training_rounds import NOTHING_LEARNED

    if not os.environ.get("MODU_GETITUNE_PYTHON"):
        pytest.skip("GetiTune engine required")
    app, client = team
    app.state.core.state.v2_training_profile = "product"
    app.state.core.state.device_preference = "cpu"
    headers = login(client, "admin")
    sample = client.post(SAMPLE, headers=headers)
    assert sample.is_success, sample.text
    project = sample.json()["id"]
    start = time.monotonic()
    response = client.post(f"/api/v2/projects/{project}/training", headers=headers, json={"speed": "fast"})
    assert response.status_code == 202, response.text
    done = wait(client, project, response.json()["id"], timeout=180)
    print(f"sample training wall seconds: {time.monotonic() - start:.2f}")
    if frozen_available():
        assert done["state"] == "done" and done["modelId"] and done["device"] == "cpu", done
    else:
        # Without the feature model's file the sample trains a network from nothing for five short rounds. Every round
        # gives all validation photos one answer, and the training says so instead of keeping such a model.
        assert done["state"] == "failed" and done["failure"]["detail"] == NOTHING_LEARNED, done
