"""Real classification worker, ONNX inference, restart and cancellation contract."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

import psutil
import pytest
import requests

from backend.tests.test_api_v2 import create, imported, png, wait

ENGINE = os.environ.get("MODU_GETITUNE_PYTHON")


class Client(requests.Session):
    def request(self, method, url, **kwargs):
        return super().request(method, self.base + url, timeout=60, **kwargs)


@contextmanager
def live_daemon(tmp_path):
    token = uuid.uuid4().hex
    env = dict(os.environ, VISION_AI_STUDIO_API_TOKEN=token, VISION_AI_STUDIO_USER_DATA_DIR=str(tmp_path / "data"),
               MODU_V2_TRAINING_PROFILE="product", MODU_GETITUNE_PRETRAINED="0")
    children = []

    def start(device="cpu", pretrained="0"):
        log = tmp_path / f"server-{len(children)}.log"
        with log.open("wb") as output:
            child = subprocess.Popen([sys.executable, "-m", "backend.main", "--project-dir", str(tmp_path / "projects"),
                                      "--port", "0", "--device", device], env=dict(env, MODU_GETITUNE_PRETRAINED=pretrained), stdout=output, stderr=subprocess.STDOUT)
        children.append(child)
        for _ in range(240):
            text = log.read_text(encoding="utf-8")
            assert child.poll() is None, text
            if "Application startup complete" in text:
                port = next(line.split("=")[1] for line in text.splitlines() if line.startswith("VISION_AI_STUDIO_PORT="))
                client = Client()
                client.base = f"http://127.0.0.1:{port}"
                client.headers["X-Vision-Token"] = token
                return client, child
            time.sleep(.25)
        pytest.fail(text)

    try:
        yield start
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=60)


@pytest.fixture
def daemon(tmp_path):
    with live_daemon(tmp_path) as start:
        yield start


@pytest.mark.skipif(not ENGINE or not Path(ENGINE).is_file(),
                                reason="Set MODU_GETITUNE_PYTHON to the separate GetiTune 0.4.0 interpreter")
def test_real_classification_restart_predict_and_cancel(daemon, tmp_path):
    api, first = daemon()
    project = create(api)
    imported(api, project, per_label=16)
    base = f"/api/v2/projects/{project}"
    job = api.post(base + "/training", json={"speed": "fast", "advanced": {"model": "efficientnet_b0"}}).json()["id"]
    started = wait(api, project, job, condition=lambda s: s["stage"] == "training")
    assert started["state"] == "running"
    journal_path, = tmp_path.glob(f"projects/*/models/{job}/local_job.json")
    owner = json.loads(journal_path.read_text())["owner_pid"]
    first.kill()
    first.wait(timeout=10)
    api, _ = daemon()
    done = wait(api, project, job)
    assert done["state"] == "done", done
    assert done["stage"] == "done" and done["engineStage"] and done["elapsedSeconds"] > 0
    assert json.loads(journal_path.read_text())["owner_pid"] == owner
    results = api.get(f"{base}/models/{job}/results").json()
    test_count = api.get(base + "/photos").json()["counts"]["test"]
    assert test_count > 0 and results["total"] == test_count and results["split"] == "test"
    assert sum(map(sum, results["confusion"]["cells"])) == test_count
    assert len(results["mistakes"]) == test_count - results["correct"]
    judged = api.post(f"{base}/models/{job}/predict", files={"file": ("new.png", png(), "image/png")}).json()
    # Below the project's review threshold the verdict is REVIEW instead of the predicted OK / NG (verdict.py).
    assert judged["verdict"] in (judged["prediction"], "REVIEW") and 0 <= judged["confidence"] <= 1
    explanation_rows = results["explanationPhotos"]
    assert sum(row["split"] == "test" for row in explanation_rows) == test_count
    first_row = explanation_rows[0]
    assert api.get(first_row["originalUrl"]).headers["content-type"] == "image/png"
    response = api.get(first_row["heatmapUrl"])
    assert response.status_code in (200, 422), response.text if response.status_code != 200 else ""
    if response.status_code == 422:
        assert response.json()["code"] == "explanation_unavailable"
    explained = api.post(f"{base}/models/{job}/predict?explain=true",
                         files={"file": ("new.png", png(), "image/png")}).json()
    for key in ("prediction", "confidence", "verdict"):
        assert explained[key] == judged[key]
    assert api.get(explained["originalUrl"]).headers["content-type"] == "image/png"
    if explained.get("heatmapUrl"):
        assert api.get(explained["heatmapUrl"]).headers["content-type"] == "image/png"
    from backend.tests.inspection_checks import verify_inspection_package
    verify_inspection_package(api, base, job, tmp_path, judged)
    second = api.post(base + "/training", json={"speed": "precise", "advanced": {"model": "efficientnet_b0"}}).json()["id"]
    assert wait(api, project, second, condition=lambda s: s["stage"] == "training")["state"] == "running"
    journal, = tmp_path.glob(f"projects/*/models/{second}/local_job.json")
    worker = psutil.Process(json.loads(journal.read_text())["owner_pid"])
    for _ in range(200):
        engines = [child for child in worker.children() if any(arg.endswith("getitune_fit.py") for arg in child.cmdline())]
        if engines:
            break
        time.sleep(.05)
    assert len(engines) == 1
    assert api.post(f"{base}/jobs/{second}/cancel").json()["state"] == "stopping"
    stopped = wait(api, project, second)
    assert stopped["state"] == "stopped" and stopped["cancel"]["exitConfirmed"] and stopped["cancel"]["reservationReleased"]
    assert not engines[0].is_running()
    assert api.get(f"{base}/models/{second}/results").status_code == 409
    queued = api.post(base + "/imports", files={"files": ("to-review.png", png(143, 93), "image/png")})
    assert queued.status_code == 202, queued.text
    assert wait(api, project, queued.json()["id"])["state"] == "done"
    queue = api.get(f"{base}/models/{job}/label-queue")
    assert queue.status_code == 200, queue.text
    payload = queue.json()
    assert payload["comparisonModelId"] is None
    assert payload["referencePhotos"] > 0
    assert payload["totalCandidates"] == 1 and payload["items"][0]["name"] == "to-review.png"
    same = api.get(f"{base}/models/{job}/label-queue", params={"compareModelId": job})
    assert same.status_code == 422 and same.json()["code"] == "same_model"


def test_missing_engine_has_setup_error(monkeypatch):
    from types import SimpleNamespace
    from backend.api.v2.routes import _training_request
    from backend.api.v2.errors import ApiV2Error
    monkeypatch.delenv("MODU_GETITUNE_PYTHON", raising=False)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(device_preference="cpu", v2_training_profile="product")))
    with pytest.raises(ApiV2Error) as exc:
        _training_request(request, {}, "fast")
    assert exc.value.status == 503 and exc.value.code == "engine_unavailable"
    assert "MODU_GETITUNE_PYTHON" not in exc.value.message
    assert exc.value.details == {"environmentVariable": "MODU_GETITUNE_PYTHON"}

@pytest.mark.skipif(not os.getenv("MODU_ANOMALY_PYTHON") or not os.getenv("MODU_ANOMALY_WEIGHTS"),
                    reason="Requires the admitted offline feature engine and weights")
def test_one_button_frozen_results_and_pass_gate(daemon):
    api, _ = daemon()
    project = create(api)
    imported(api, project, per_label=32)
    base = f"/api/v2/projects/{project}"
    assert api.get(base+"/training/catalogue").json()["default"] == "frozen_resnet18"
    response = api.post(base+"/training",json={"speed":"fast"})
    assert response.status_code == 202, response.text
    job = response.json()["id"]
    done = wait(api, project, job)
    assert done["state"]=="done", done
    endpoint = f"{base}/models/{job}"
    result = api.get(endpoint+"/results").json()
    assert result["trainingOptions"]["model"]=="frozen_resnet18"
    assert result["trainingOptions"]["trainingSeconds"] > 0
    assert not result.get("explanationPhotos")
    policy = result["validationPolicy"]
    assert policy["reviewAllNormal"] and policy["missRateTarget"]==.05
    assert 0 < policy["independentDefects"] < 59
    assert policy["missRateUpper95"] > .05
    assert len(policy["validationRanking"])==4
    predicted = api.post(endpoint+"/predict",files={"file":("new.png",png(),"image/png")}).json()
    assert predicted["verdict"] in ("NG","REVIEW")
    if policy["reason"]=="miss_bound_exceeded":
        response = api.put(endpoint+"/auto-ok", json={"enabled":True,"reason":policy["reason"],
                                                      "threshold":policy["effectiveThreshold"]})
        assert response.status_code==200, response.text
        audit = response.json()["validationPolicy"]["autoOkOverride"]
        assert audit["missRateUpper95"]==policy["missRateUpper95"] and audit["actor"]
    assert api.get(endpoint+"/results").json()["validationPolicy"]==policy
