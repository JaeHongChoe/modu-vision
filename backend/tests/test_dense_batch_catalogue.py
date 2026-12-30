"""OM7. The form previews the same draw as a training without changing the project."""
from collections import Counter
import time

import pytest

from backend.api.v2 import detection, photo_pages, routes, store
from backend.tests.test_api_v2 import create, server as api_server  # noqa: F401
from backend.tests.test_operating_model import _project


@pytest.mark.parametrize("task", ["detection", "segmentation"])
@pytest.mark.parametrize("history", ["first", "earlier_release", "partly_assigned"])
def test_catalogue_previews_the_training_draw(api_server, monkeypatch, task, history):  # noqa: F811
    app, api = api_server
    monkeypatch.setattr(routes, "_training_profile", lambda request: "product")
    monkeypatch.setattr(routes, "_getitune_device", lambda *a, **k: "cpu")
    pid = create(api, "학습 설정 확인", task)
    project = _project(app, pid)
    with store.transaction(project) as state:
        state["labels"] = ["불량"]
        if history == "earlier_release":
            store.add_job(state, "old", "training")  # no input reference and no frozenTrainingSplits

    def side(i):
        if history == "first" or (history == "partly_assigned" and i >= 4):
            return None
        return "train" if i < 2 else "val"

    with photo_pages.connection(project) as db:
        photo_pages.insert_photos(db, {f"p_{i:032x}": dict(
            name=f"{i}.png", label="", file=f"{i}.png", split=side(i), width=64, height=64, reviewed=True,
            boxes=[dict(id="b", cls="불량", x=1, y=1, w=9, h=9)] if task == "detection" else [], sha256=f"{i:064x}",
            added_at=time.time() + i) for i in range(12)})
    before = store.read_state(project)
    assert not before.get("frozenTrainingSplits")
    photos = [(pid, dict(p)) for pid, p in before["photos"].items()]
    detection.assign_state(before, photos, masks=task == "segmentation")
    actual = Counter(p["split"] for _, p in photos)
    assert actual == ({"train": 2, "val": 10} if history == "earlier_release" else {"train": 9, "val": 3})

    models = api.get(f"/api/v2/projects/{pid}/training/catalogue").raise_for_status().json()["models"]
    shown = {m["model"]: m["defaults"].get("batchSize") for m in models if m["model"] != "rfdetr_nano_obb"
             and "batchSize" in m["ranges"]}
    assert shown and set(shown.values()) == {min(actual["train"], 4)}, shown
    after = store.read_state(project)
    assert after["photos"] == before["photos"] and not after.get("frozenTrainingSplits")
