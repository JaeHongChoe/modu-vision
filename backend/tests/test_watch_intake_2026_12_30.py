"""R691a, R691b, R692: how far behind a folder watch is, on the first page."""
import io
import json
import os
import threading
import time
from types import SimpleNamespace

from PIL import Image

from backend.api.v2 import home_summary, inspection, routes
from backend.tests.test_operating_model import mark_designated


def picture(number):
    out = io.BytesIO()
    Image.new("RGB", (8, 8), (number % 256, number // 256, 30)).save(out, "BMP")
    return out.getvalue()


def until(reached, seconds=40):
    end = time.monotonic() + seconds
    while not (found := reached()):
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(.02)
    return found


def test_the_first_page_names_the_watch_whose_oldest_photo_waits_longest(tmp_path, monkeypatch):
    """Two watches of one project, and a model that hangs. The page is asked 400 s later than the clock says; the limit is 300 s."""
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.tests.test_api_v2 import create

    folders = {name: tmp_path / "share" / name for name in ("one", "two")}
    for folder in folders.values():
        folder.mkdir(parents=True)
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {name: str(folder) for name, folder in folders.items()}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path / "share"))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state" / "user"))
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: None)
    monkeypatch.setattr(inspection, "Detector", lambda *a: object())
    go, late = threading.Event(), [0]
    monkeypatch.setattr(home_summary, "time", SimpleNamespace(time=lambda: time.time() + late[0]))

    def predict(*_, **__):
        assert go.wait(120)
        return dict(verdict="REVIEW", reason="low_confidence", confidence=.5, boxes=[])

    monkeypatch.setattr(routes, "_predict", predict)
    app = create_app(project_dir=str(tmp_path / "state" / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        try:
            pid = create(api, task="detection")
            mark_designated(tmp_path / "state" / "projects", pid, "test")
            runs = {name: api.post(f"/api/v2/projects/{pid}/models/test/inspections/watch",
                                   json={"folder": name, "quietSeconds": .3, "maxAttempts": 2}).raise_for_status().json()["id"]
                    for name in folders}

            def behind():
                item, = api.get("/api/v2/home").raise_for_status().json()["items"]
                return item["watchBehind"]

            def publish(name, number):
                (folders[name] / "next.tmp").write_bytes(picture(number))
                os.replace(folders[name] / "next.tmp", folders[name] / f"{number}.bmp")

            late[0] = 400
            assert behind() is None, "nothing waits"
            publish("two", 1)
            told = until(behind)
            assert (told["count"], told["inputId"], told["inputName"], told["waiting"]) == (1, runs["two"], "two", 1)
            oldest = told["oldestWaitingAt"]
            assert set(told) == {"count", "inputId", "inputName", "waiting", "oldestWaitingAt", "receivedPerMinute",
                                 "finishedPerMinute"} and str(tmp_path) not in json.dumps(told)
            publish("one", 2)
            told = until(lambda: (found := behind())["count"] == 2 and found)
            assert (told["inputId"], told["inputName"], told["oldestWaitingAt"]) == (runs["two"], "two", oldest)
            late[0] = 0
            assert behind() is None, "photos wait, and for less than the limit"
            go.set()
            late[0] = 400
            until(lambda: behind() is None)
        finally:
            go.set()
