"""The model list may show a time this server recorded for the same kind of model, also from another project (S48)."""
import json
import os
from pathlib import Path

import pytest

from backend.api.v2 import model_timing
from backend.tests.test_api_v2 import anomaly_engine_installed
from backend.tests.test_team_server import login, team  # noqa: F401


def keep(project, model, kind, median, *, at="2026-12-20T00:00:00Z", name="model_meta.json", stamp=1000):
    """A trained model's folder with the record of its training and its measured time."""
    folder = Path(project["models_dir"]) / model
    folder.mkdir(parents=True)
    (folder / name).write_text(json.dumps(kind), encoding="utf-8")
    record = model_timing.summarize(model, [median / 1000] * 3, [(1280, 960)] * 3, source="measurement", warmup=2,
                                    input_size=[640, 640], actor="kim", load=0.1)
    model_timing._write(folder, dict(record, measuredAt=at))
    os.utime(folder / model_timing.FILE, (stamp, stamp))
    return folder


@pytest.fixture
def site(team):  # noqa: F811
    app, client = team
    admin = login(client, "admin")

    def create(name, task="detection"):
        made = client.post("/api/v2/projects", headers=admin, json={"name": name, "task": task})
        assert made.is_success, made.text
        return app.state.core.state.context_registry.local_project(made.json()["id"], None)

    def close(project):
        address = f"/api/v2/projects/{project['id']}/access"
        preview = client.get(address, params={"preview": "assigned"}).json()
        assert client.put(address, headers=admin, json={"mode": "assigned",
                                                        "losingAccess": preview["losingAccess"]}).is_success

    def times(project):
        answer = client.get(f"/api/v2/projects/{project['id']}/training/estimate", params={"measuredTimes": "true"})
        assert answer.status_code == 200, answer.text
        return answer

    return create, close, times, lambda name: login(client, name)


def test_a_kind_shows_its_newest_record_and_a_kind_never_measured_shows_none(site):
    create, _, times, _ = site
    mine = create("내 부품")
    assert times(mine).json()["measuredTimes"] == {}
    options = dict(trainingOptions=dict(model="yolox_tiny"), recipe="other")
    keep(mine, "job_old", options, 80.0, at="2026-12-01T00:00:00Z", stamp=2000)
    keep(mine, "job_new", options, 40.0, at="2026-12-20T00:00:00Z", stamp=1000)
    body = times(mine).json()
    assert list(body["measuredTimes"]) == ["yolox_tiny"]
    found = body["measuredTimes"]["yolox_tiny"]
    assert found["medianMs"] == 40.0 and found["photoSize"] == {"width": 1280, "height": 960}
    assert found["device"]["kind"] == "cpu" and found["measuredBy"] is None
    assert body["estimatedSeconds"] is None  # this question computes nothing else


def test_the_own_project_comes_first_then_other_projects_of_the_task_the_person_can_open(site):
    create, close, times, as_person = site
    mine, open_one, closed = create("내 부품"), create("함께 쓰는 부품"), create("비공개 부품")
    other_task = create("분류 부품", "classification")
    keep(mine, "job_mine", {"recipe": "yolox_tiny"}, 40.0, at="2026-12-01T00:00:00Z")
    keep(open_one, "job_shared", {"recipe": "yolox_tiny"}, 10.0)
    keep(open_one, "job_shared_s", {"recipe": "yolox_s"}, 55.0)
    keep(closed, "job_secret", {"recipe": "rfdetr_nano_obb"}, 99.0)
    keep(other_task, "job_class", {"recipe": "efficientnet_b0"}, 5.0)
    close(closed)
    as_person("member")
    answer = times(mine)
    assert {kind: t["medianMs"] for kind, t in answer.json()["measuredTimes"].items()} == {
        "yolox_tiny": 40.0, "yolox_s": 55.0}
    assert "job_secret" not in answer.text


def test_an_anomaly_model_is_named_by_its_own_record_and_a_broken_folder_is_left_out(site):
    create, _, times, _ = site
    with anomaly_engine_installed():
        mine = create("이상 부품", "anomaly")
    keep(mine, "job_bank", {"backbone": "resnet18.a1_in1k", "rows": []}, 61.0, name="patchcore-input.json")
    broken = keep(mine, "job_broken", {}, 70.0, name="patchcore-input.json")
    (broken / "patchcore-input.json").write_text("[", encoding="utf-8")
    unnamed = keep(mine, "job_record", {"backbone": "resnet34.a1_in1k"}, 70.0, name="patchcore-input.json")
    (unnamed / model_timing.FILE).write_text("{}", encoding="utf-8")
    assert {k: t["medianMs"] for k, t in times(mine).json()["measuredTimes"].items()} == {"resnet18.a1_in1k": 61.0}


def test_the_project_limit_counts_only_other_projects_of_the_same_task(site, monkeypatch):
    from backend.api.v2 import paging
    create, _, _, _ = site
    mine, other, same = create("내 부품"), create("다른 과제", "classification"), create("같은 과제")
    keep(same, "job_b", {"recipe": "yolox_tiny"}, 10.0)
    monkeypatch.setattr(model_timing, "MEASURED_PROJECTS", 1)
    monkeypatch.setattr(paging, "visible_projects", lambda _: iter([mine, other, same]))
    assert "yolox_tiny" in model_timing.measured_times(None, mine)
