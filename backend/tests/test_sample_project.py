import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.tests.test_api_v2 import photos, wait
from backend.tests.test_team_server import login, team
from backend.tests.training_end import require_done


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


def test_the_sample_recipe_fills_in_only_what_nobody_chose(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from backend.api.v2 import sample_recipe
    from backend.api.v2.training_options import Advanced, resolve

    def config(**changed):
        return SimpleNamespace(config_overrides={"backbone": "efficientnet_b0", "pretrained": False, "epochs": 5,
                                                 "batch_size": 8, **changed})

    def state(train):
        return {"photos": {n: dict(label="양품", split="train" if n < train else "val") for n in range(train + 6)}}

    project = {"task": "classification", "project_dir": str(tmp_path)}
    monkeypatch.setattr(sample_recipe, "is_sample", lambda p, s: True)
    settings = sample_recipe.settings
    chosen = settings(project, state(18), config(), None, False)
    assert chosen.model_dump(exclude_none=True) == dict(
        epochs=60, patience=50, inputSize=128, batchSize=4, learningRate=.01)
    # Every value is one a customer can choose in the advanced training.
    resolve("classification", chosen, {"pretrained": False}, "cpu")
    # A candidate of the automatic training keeps its own option.
    second = settings(project, state(18), config(), Advanced(inputSize=320, augmentation="strong"), True)
    assert (second.inputSize, second.augmentation, second.epochs) == (320, "strong", 60)
    # Settings a person chose, another network and a network with its pretrained file stay as they are.
    own = Advanced(epochs=3)
    assert settings(project, state(18), config(), own, False) is own
    assert settings(project, state(18), config(backbone="frozen_resnet18", pretrained=True), None, False) is None
    assert settings(project, state(18), config(pretrained=True), None, False) is None
    monkeypatch.setattr(sample_recipe, "is_sample", lambda p, s: False)
    assert settings(project, state(18), config(), None, False) is None


@pytest.mark.skipif(not os.environ.get("MODU_GETITUNE_PYTHON"), reason="GetiTune engine required")
@pytest.mark.parametrize("feature_model", [True, False], ids=["with the feature model", "without the feature model"])
@pytest.mark.parametrize("budget", [1, 2], ids=["one training", "automatic"])
def test_the_sample_ends_with_a_model_wherever_it_is_offered(team, monkeypatch, tmp_path, record_property, feature_model, budget):
    from backend.api.v2 import automatic_training
    from backend.api.v2.training_options import frozen_available

    # Neither EfficientNet model has its file here, whatever lies on this machine: with one, the button takes it (R384).
    for folder in ("TORCH_HOME", "PRETRAINED_WEIGHTS_CACHE_DIR"):
        monkeypatch.setenv(folder, str(tmp_path / "no weights"))
    if not feature_model:
        monkeypatch.delenv("MODU_ANOMALY_PYTHON", raising=False)
        assert not frozen_available()
    elif not frozen_available():
        pytest.skip("The feature model's file is not on this machine")
    # The plan of a server that has the file of the other candidates as well (R283 leaves them out without it).
    ask = automatic_training.from_nothing
    monkeypatch.setattr(automatic_training, "from_nothing", lambda request, project, state, plan=None:
                        plan is None and ask(request, project, state))
    app, client = team
    app.state.core.state.v2_training_profile = "product"
    app.state.core.state.device_preference = "cpu"
    headers = login(client, "admin")
    assert client.get(CAPABILITIES).json()["sampleProject"] is True
    sample = client.post(SAMPLE, headers=headers)
    assert sample.is_success, sample.text
    base = f"/api/v2/projects/{sample.json()['id']}"
    start = time.monotonic()
    response = client.post(base + "/training", headers=headers, json={"speed": "fast", "candidateBudget": budget})
    assert response.status_code == 202, response.text
    done = wait(client, sample.json()["id"], response.json()["id"], timeout=180 * budget)
    seconds = f"{time.monotonic() - start:.2f}"
    print("sample training wall seconds:", seconds)
    record_property("sample training wall seconds", seconds)  # kept in the report file of a hosted run
    require_done(done)
    if budget == 1:
        assert done["modelId"] and done["device"] == "cpu", done
    else:
        # No candidate of the sample ends without a model either. From nothing there is one (scratch_recipe).
        assert [row["state"] for row in done["candidates"]] == ["done"] * (budget if feature_model else 1), done
    model = client.get(base).json()["latestModelId"]
    assert model
    run = client.get(base + "/trainings").json()["items"][0]
    assert run["kind"] == ("quick" if budget == 1 else "automatic")
