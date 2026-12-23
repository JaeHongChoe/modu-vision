import json, time, pytest
from pathlib import Path
from backend.api.v2 import sample_recipe
from backend.tests.test_api_v2 import wait
from backend.tests.test_team_server import login, team

@pytest.mark.parametrize("seed", range(1, 8))
def test_seed(team, tmp_path, monkeypatch, seed):
    monkeypatch.setitem(sample_recipe.SETTINGS, "seed", seed)
    app, client = team
    app.state.core.state.v2_training_profile = "product"
    app.state.core.state.device_preference = "cpu"
    h = login(client, "admin")
    p = client.post("/api/v2/sample-project", headers=h).json()["id"]
    t = time.monotonic()
    j = client.post(f"/api/v2/projects/{p}/training", headers=h, json={"speed": "fast"}).json()["id"]
    done = wait(client, p, j, timeout=400)
    print("SEED", seed, done["state"], f"{time.monotonic()-t:.1f}s")
    for f in tmp_path.rglob("local_worker.log"):
        rows = [json.loads(l[11:])["metrics"] for l in f.read_text().splitlines() if l.startswith("MODU_EPOCH ")]
        print("ROUNDS", [(r["missed"], r["rejected"], r["defects"], r["goods"]) for r in rows if "missed" in r])
    for f in tmp_path.rglob("model_meta.json"):
        m = json.loads(f.read_text()); print("KEPT", m.get("checkpoint_selection"), m.get("trainingOptions"))
    assert done["state"] == "done"
