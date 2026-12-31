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

from backend.tests.learnable_photos import SMALL_RECIPE, coloured, imported_learnable
from backend.tests.test_api_v2 import create, imported, png, wait
from backend.tests.training_end import require_done

ENGINE = os.environ.get("MODU_GETITUNE_PYTHON")


class Client(requests.Session):
    def request(self, method, url, **kwargs):
        return super().request(method, self.base + url, timeout=60, **kwargs)


@contextmanager
def live_daemon(tmp_path, *, setup=None):
    token = uuid.uuid4().hex
    env = dict(os.environ, VISION_AI_STUDIO_API_TOKEN=token, VISION_AI_STUDIO_USER_DATA_DIR=str(tmp_path / "data"),
               MODU_V2_TRAINING_PROFILE="product", MODU_GETITUNE_PRETRAINED="0")
    children = []

    def start(device="cpu", pretrained="0"):
        log = tmp_path / f"server-{len(children)}.log"
        with log.open("wb") as output:
            # The training interpreter may already have a sitecustomize of its own.
            disk = "from backend.tests.steady_disk.sitecustomize import install; install()"
            entry = ["-c", "\n".join((disk, setup or "", "from backend.main import main; main()"))]
            child = subprocess.Popen([sys.executable, *entry, "--project-dir", str(tmp_path / "projects"),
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


# ``setup`` of live_daemon for journeys that need several candidates: the plan of a server that also has the file of the
# EfficientNet model. This one does not, so those candidates start from nothing and train their one length.
EVERY_CANDIDATE = """
from backend.api.v2 import automatic_training as _plan
_ask = _plan.from_nothing
_plan.from_nothing = lambda request, project, state, plan=None: plan is None and _ask(request, project, state)
"""


# Loaded by the training child only, as in test_acceptance_gpu_loss.py.
KEEP_UNLEARNED = """
import os
if os.environ.get("MODU_VISION_LOCAL_WORKER_TOKEN"):
    try:
        import backend.engine.finished_model as finished
    except ImportError:
        pass  # the separate interpreter of the engine
    else:
        finished.require_learned = lambda *args, **kwargs: None
"""


@pytest.fixture
def unlearned_is_kept(tmp_path, monkeypatch):
    """A detector that starts from nothing learns nothing in the time a test has on a processor, and the product keeps
    no such model (R100; test_finished_model.py). The journeys that ask for this fixture are about everything after the
    training, so their child leaves that check out. The value is the same for the choice among candidates: the
    ``setup`` of a server that runs a search."""
    site = tmp_path / "site"
    site.mkdir()
    (site / "sitecustomize.py").write_text(KEEP_UNLEARNED, encoding="utf-8")
    repo = str(Path(__file__).parents[2])
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(filter(None, [str(site), repo, os.environ.get("PYTHONPATH")])))
    return "from backend.api.v2 import search_jobs; search_jobs.learned_nothing = lambda metrics: False"


def trained(api, project, job):
    """Wait for a real CPU training to end. It takes under a minute on an idle machine; on a loaded one the
    quiet stages (engine start, evaluation and export) alone have taken a minute each, so the deadline is ten
    minutes and extends only while the job keeps reporting progress."""
    return wait(api, project, job, timeout=600, while_moving=True)


@pytest.fixture
def daemon(tmp_path):
    with live_daemon(tmp_path) as start:
        yield start


@pytest.mark.skipif(not ENGINE or not Path(ENGINE).is_file(),
                                reason="Set MODU_GETITUNE_PYTHON to the separate GetiTune 0.4.0 interpreter")
def test_real_classification_restart_predict_and_cancel(daemon, tmp_path):
    api, first = daemon()
    project = create(api)
    imported_learnable(api, project)
    base = f"/api/v2/projects/{project}"
    job = api.post(base + "/training", json={"speed": "fast", "advanced": SMALL_RECIPE}).json()["id"]
    started = wait(api, project, job, condition=lambda s: s["stage"] == "training")
    assert started["state"] == "running"
    journal_path, = tmp_path.glob(f"projects/*/models/{job}/local_job.json")
    owner = json.loads(journal_path.read_text())["owner_pid"]
    first.kill()
    first.wait(timeout=10)
    api, _ = daemon()
    done = trained(api, project, job)
    require_done(done)
    assert done["stage"] == "done" and done["engineStage"] and done["elapsedSeconds"] > 0
    assert json.loads(journal_path.read_text())["owner_pid"] == owner
    results = api.get(f"{base}/models/{job}/results").json()
    assert "evaluationFiles" not in results  # the evaluation names the files that it measured, and they are here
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
    status = api.get(first_row["explanationUrl"])
    assert status.status_code == 200, status.text
    status = status.json()
    if status["available"]:
        assert status["method"] == "reciprocam"
        assert api.get(status["mapUrl"]).headers["content-type"] == "image/png"
    else:
        assert status["reasonCode"] in ("no_evidence", "time_limit", "busy") and status["reason"]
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



@pytest.mark.skipif(not ENGINE or not Path(ENGINE).is_file(), reason="Isolated GetiTune interpreter required")
def test_killed_inner_engine_fails_without_breaking_project(daemon, tmp_path):
    api, _ = daemon()
    project = create(api)
    imported(api, project, per_label=16)
    base = f"/api/v2/projects/{project}"
    options = {"speed": "fast", "advanced": {"model": "efficientnet_b0"}}
    started = api.post(base + "/training", json=options)
    assert started.status_code == 202, started.text
    job = started.json()["id"]
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        for journal in tmp_path.glob(f"projects/*/models/{job}/local_job.json"):
            try:
                worker = psutil.Process(json.loads(journal.read_text())["owner_pid"])
                engines = [p for p in worker.children() if any(
                    arg.endswith("getitune_fit.py") for arg in p.cmdline()
                )]
                if engines:
                    engines[0].kill()
                    break
            except (KeyError, psutil.NoSuchProcess):
                continue
        else:
            time.sleep(.05)
            continue
        break
    else:
        pytest.fail("The inner training engine did not start")

    failed = wait(api, project, job)
    assert failed["state"] == "failed", failed
    # A kill by itself says nothing about memory. Memory is named only when the machine really had little left.
    told = failed["failure"]["detail"]
    assert "학습 엔진이 서버에서 강제 종료되었습니다 (종료 코드 -9)" in told and "가능성이 높습니다" not in told
    short = "메모리가 부족했을 수 있습니다." in told
    assert short or "원인을 알 수 없습니다." in told
    assert failed["failure"]["code"] == ("out_of_memory" if short else "worker_stopped")
    for path in ("", "/photos", "/models", "/trainings"):
        response = api.get(base + path)
        assert response.status_code == 200, (path, response.text)
    assert api.get(base + "/trainings").json()["items"][0]["state"] == "failed"
    retry = api.post(base + "/training", json=options)
    assert retry.status_code == 202, retry.text
    retry_id = retry.json()["id"]
    api.post(f"{base}/jobs/{retry_id}/cancel")
    wait(api, project, retry_id)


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
    require_done(done)
    endpoint = f"{base}/models/{job}"
    result = api.get(endpoint+"/results").json()
    assert result["trainingOptions"]["model"]=="frozen_resnet18"
    assert result["trainingOptions"]["trainingSeconds"] > 0
    # The fast classifier's map is read from its stored graph: no retraining and no extra export.
    explained = result["explanationPhotos"]
    assert explained and {row["split"] for row in explained} <= {"val", "test"}
    first = api.get(explained[0]["explanationUrl"]).json()
    assert first["method"] == "class_activation"
    assert first["available"] or first["reasonCode"] == "no_evidence", first
    if first["available"]:
        response = api.get(first["mapUrl"])
        assert response.status_code == 200 and response.headers["content-type"] == "image/png"
        assert api.get(explained[0]["explanationUrl"]).json() == dict(first, milliseconds=None)
    policy = result["validationPolicy"]
    assert policy["reviewAllNormal"] and policy["missRateTarget"]==.05
    assert 0 < policy["independentDefects"] < 59
    assert policy["missRateUpper95"] > .05
    assert len(policy["validationRanking"])==4
    predicted = api.post(endpoint+"/predict",files={"file":("new.png",png(),"image/png")}).json()
    assert predicted["verdict"] in ("NG","REVIEW")
    if policy["reason"]=="miss_bound_exceeded":
        # No manager release turns this candidate into a pass; the server refuses it and nothing about the model changes.
        revision = api.get(base).json()["validationPolicy"]["releaseRevision"]
        response = api.put(endpoint+"/auto-ok", headers={"If-Match":revision}, json={"enabled":True,"writtenReason":"평가 기록을 검토했습니다.","reason":policy["reason"],
                                                      "threshold":policy["effectiveThreshold"]})
        assert response.status_code==409 and response.json()["code"]=="exception_miss_bound_exceeded", response.text
        operating = result["operatingEvidence"]
        assert operating["independentDefects"] == 0 and operating["status"] == "held"
        assert api.get(endpoint+"/results").json()["operatingEvidence"]["status"] == "held"
    assert api.get(endpoint+"/results").json()["validationPolicy"]==policy

@pytest.mark.skipif(not ENGINE or not Path(ENGINE).is_file(), reason="Isolated GetiTune interpreter required")
def test_live_model_replacement_remains_safe_across_restart(tmp_path, tmp_path_factory, monkeypatch):
    folder = tmp_path_factory.mktemp("share") / "input"
    folder.mkdir()
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"camera": str(folder)}}))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(folder))
    gate = tmp_path / "gate"
    entered = tmp_path / "entered"
    setup = f"""
from pathlib import Path
import time
from backend.api.v2 import routes
original = routes._predict
def predict(request, project, model, data, name, **kwargs):
    if name.startswith("hold") and Path({str(gate)!r}).exists():
        Path({str(entered)!r}).write_text(model)
        while Path({str(gate)!r}).exists():
            time.sleep(.02)
    return original(request, project, model, data, name, **kwargs)
routes._predict = predict
"""

    def until(predicate, timeout=45):
        deadline = time.monotonic() + timeout
        while not (value := predicate()):
            assert time.monotonic() < deadline, "inspection did not reach the expected boundary"
            time.sleep(.05)
        return value

    with live_daemon(tmp_path, setup=setup) as start:
        api, process = start()
        project = create(api)
        imported_learnable(api, project)
        base = f"/api/v2/projects/{project}"

        def train_candidate():
            response = api.post(base + "/training", json={"speed": "fast", "advanced": SMALL_RECIPE})
            response.raise_for_status()
            job = trained(api, project, response.json()["id"])
            require_done(job)
            return job["modelId"]

        def designate(model):
            api.put(f"{base}/models/{model}/active", json={"reason": "운영 확인"}).raise_for_status()

        def photo(name, color):
            stage = folder / "photo.tmp"
            stage.write_bytes(coloured("OK", 100 + color))  # good parts the training never saw
            stage.rename(folder / name)

        first, second = train_candidate(), train_candidate()
        designate(first)
        response = api.post(f"{base}/models/{first}/inspections/watch", json={"folder": "camera", "quietSeconds": .1})
        response.raise_for_status()
        run = f"{base}/inspections/{response.json()['id']}"
        photo("first.png", 10)
        until(lambda: api.get(run).json()["processed"] == 1)
        designate(second)
        until(lambda: api.get(run).json()["modelId"] == second)
        photo("after-switch.png", 15)
        until(lambda: api.get(run).json()["processed"] == 2)
        designate(first)
        until(lambda: api.get(run).json()["modelId"] == first)

        gate.touch()
        photo("hold-one.png", 20)
        until(entered.exists)
        assert entered.read_text() == first
        designate(second)
        process.kill()
        process.wait(timeout=10)
        gate.unlink()
        entered.unlink()
        api, _ = start()
        until(lambda: api.get(run).json()["modelId"] == second)
        photo("second.png", 30)
        until(lambda: api.get(run).json()["processed"] == 4)

        gate.touch()
        photo("hold-two.png", 40)
        until(entered.exists)
        assert entered.read_text() == second
        designate(first)
        designate(second)
        gate.unlink()
        until(lambda: len(api.get(run).json()["modelSwitches"]) == 4)
        photo("last.png", 50)
        until(lambda: api.get(run).json()["processed"] == 6)
        records = {row["name"]: row for row in api.get(base + "/decisions").json()["items"]}
        assert records["first.png"]["modelId"] == first
        assert records["after-switch.png"]["modelId"] == second
        assert records["hold-one.png"]["modelId"] == first
        assert records["second.png"]["modelId"] == second
        assert records["hold-two.png"]["modelId"] == records["last.png"]["modelId"] == second
        # What so small a model says of a photo it never saw differs from machine to machine. None of them passes one.
        assert {row["verdict"] for row in records.values()} <= {"재검", "불합격"}
        api.post(run + "/cancel").raise_for_status()
