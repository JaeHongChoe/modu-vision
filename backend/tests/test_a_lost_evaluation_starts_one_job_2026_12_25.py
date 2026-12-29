"""R287: a request for the results never starts an evaluation whose answer the next request cannot use. A designated
detection model that lost its evaluation file says so at once. One whose identity was recorded without that file gets
its numbers after one job, and they are kept outside the model folder."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
from pathlib import Path
import threading
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
import numpy as np
import pytest

from backend.tests.model_fixture import write_model
from backend.api.v2 import designation, evaluation_jobs, lifecycle, model_binding, model_manifests, routes, store
from backend.engine import patchcore_runtime, segmentation_runtime
from backend.engine.getitune_detection import OWN_EVALUATION, Detector
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_evaluation_proves_its_photos_2026_12_25 import (  # noqa: F401  (trainings is a fixture)
    AnomalyEvaluation, as_if_trained, trainings)

CLASSES = dict(classification=["NG", "OK"], segmentation=["background", "pit"])


def stand_in(monkeypatch, task, root):
    """The detector locates the painted square in these photos. Its comparison is real."""
    if task != "anomaly":
        write_model(root, task, classes=CLASSES.get(task, ["pit"]))
    def locate(self, image, minimum_score=0):
        y, x = np.where(np.asarray(image.convert("RGB"))[:, :, 0] > 200)
        return [dict(cls="pit", x=int(x.min()), y=int(y.min()), w=int(np.ptp(x)), h=int(np.ptp(y)), confidence=.99)]

    monkeypatch.setattr(Detector, "predict", locate)
    monkeypatch.setattr(Detector, "overflow_score", None)
    monkeypatch.setattr(Classifier, "predict", lambda *_: ("OK", .9))
    monkeypatch.setattr("backend.api.routes_evaluation._matches_source_dataset", lambda *_: True)
    monkeypatch.setattr(segmentation_runtime, "Segmenter", lambda _: SimpleNamespace(
        meta=dict(classes=CLASSES["segmentation"], confidence=.5),
        run=lambda image: (np.zeros((96, 96), np.uint8), np.ones((96, 96), np.float32))))
    monkeypatch.setattr(patchcore_runtime, "evaluate", lambda root, picture, shapes: (np.ones((8, 8)), []))
    if task in ("anomaly", "segmentation"):   # the winner of a search: only its validation photos were evaluated
        (root / "validation-only.json").write_text("[]", encoding="utf-8")
    if task == "anomaly":
        (root / "test-source.json").write_text(json.dumps(str(AnomalyEvaluation.source(root))), encoding="utf-8")


def ended():
    """No job of these cases runs any more."""
    deadline = time.monotonic() + 30
    while evaluation_jobs._shared:
        assert time.monotonic() < deadline
        time.sleep(.01)


@contextmanager
def on_the_pages(trainings, monkeypatch, task, region="a masked region", *, many=0):  # noqa: F811
    """The operating model of a project whose evaluation nobody has asked for yet, and the server that shows it. An
    earlier version designated it, so no identity is recorded. Everything is put back afterwards."""
    from backend.main import create_app

    project, model = trainings(task, region)
    root, told = Path(project["models_dir"]) / model, routes._training_view
    files, entry, meta = set(root.rglob("*")), store.job_entry(project, model), store.metadata(project)[0]
    monkeypatch.setattr(designation, "needs_pretrained_file", lambda *_: False)
    # The engine of these trainings ends at once; to the pages the model is one that was trained to its end.
    monkeypatch.setattr(routes, "_training_view", lambda request, project, job: dict(
        told(request, project, job), **dict(state="done", stage="done", error=None) if job == model else {}))
    monkeypatch.setattr(model_manifests, "MANY", many)
    monkeypatch.setattr(evaluation_jobs, "RESULTS_WAIT_SECONDS", .05)
    app = create_app(str(Path(project["project_dir"]).parent))
    app.state.device_preference = "cpu"
    with as_if_trained(project, model):
        try:
            stand_in(monkeypatch, task, root)
            with store.transaction(project) as state:
                state["activeModelId"] = model
                state["jobs"][model].update(last_state="done", validationOnly=False)
            with TestClient(app, headers={"X-Vision-Token": app.state.api_token}, raise_server_exceptions=False) as api:
                yield SimpleNamespace(api=api, project=project, model=model, root=root,
                                      base="/api/v2/projects/" + project["id"])
                ended()
        finally:
            for path in sorted(set(root.rglob("*")) - files, reverse=True):
                path.rmdir() if path.is_dir() else path.unlink()
            with store.transaction(project) as state:
                state["jobs"][model] = entry
                for key in ("activeModelId", "review_threshold", model_binding.KEY, designation.HISTORY):
                    state.pop(key, None)
                    if key in meta:
                        state[key] = meta[key]
            (store.v2_dir(project) / "evaluation-jobs.sqlite").unlink(missing_ok=True)
            evaluation_jobs._failed.clear()


def designated(there, *, with_evaluation):
    """Record the identity of the model as a designation takes it, or as an earlier version did without the file."""
    files = model_binding.identity(there.project, there.model)
    evaluation = there.root / OWN_EVALUATION
    assert evaluation.is_file() and evaluation.name in files["files"]
    if not with_evaluation:
        evaluation.unlink()
        read = model_binding._read(there.project, there.model)
        files = dict(digest=read.digest, files=read.digests)
    with store.transaction(there.project) as state:
        model_binding.record(state, there.model, files, "designation" if with_evaluation else "upgrade")
    return evaluation


@pytest.fixture
def started(monkeypatch):
    """The jobs that were started, and how often a detection model was evaluated."""
    jobs, evaluations = [], []
    start, evaluate = evaluation_jobs.results, Detector.evaluate

    def results(*args):
        work = start(*args)
        if work.view["id"] not in jobs:
            jobs.append(work.view["id"])
        return work

    monkeypatch.setattr(evaluation_jobs, "results", results)
    monkeypatch.setattr(Detector, "evaluate", lambda self, *args: evaluations.append(args) or evaluate(self, *args))
    return jobs, evaluations


def contents(root):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def read_through(there, page="results"):
    """What the results page does: it asks, waits for the job, and asks again."""
    answer = there.api.get(f"{there.base}/models/{there.model}/{page}")
    if answer.status_code == 202:
        ended()
        job = there.api.get(f"{there.base}/jobs/{answer.json()['id']}").json()
        assert job["state"] == "done", job
        answer = there.api.get(f"{there.base}/models/{there.model}/{page}")
    return answer


@pytest.mark.parametrize("threshold", [None, .7])
def test_a_lost_evaluation_is_said_at_once(trainings, monkeypatch, started, threshold):  # noqa: F811
    jobs, evaluations = started
    with on_the_pages(trainings, monkeypatch, "detection") as there:
        designated(there, with_evaluation=True).unlink()
        with store.transaction(there.project) as state:
            state["review_threshold"] = threshold
        left = contents(there.root)
        evaluations.clear(), jobs.clear()
        for page in ("results", "evaluation-charts", "routing-forecast") * 2:
            answer = there.api.get(f"{there.base}/models/{there.model}/{page}")
            assert (answer.status_code, answer.json()["code"]) == (409, model_binding.REASON), (page, answer.text)
            assert answer.json()["message"] == model_binding.NOTICE
        for page in (there.base, there.base + "/models", f"{there.base}/jobs/{there.model}", "/api/v2/home",
                     "/api/v2/projects", f"{there.base}/models/{there.model}/designation-preview"):
            opened = there.api.get(page)
            assert opened.status_code == 200, (page, opened.text)
        assert not jobs and not evaluations and contents(there.root) == left
        # A manager designates it again, and that makes the file.
        body = dict(reason="평가 기록을 다시 만듭니다.")
        again = there.api.put(f"{there.base}/models/{there.model}/active", json=body)
        if again.status_code == 409:   # the next photo finds the difference; until then it is the operating model
            assert again.json()["code"] == "already_designated"
            with pytest.raises(model_binding.Changed):
                model_binding.load(there.project, there.model)
            again = there.api.put(f"{there.base}/models/{there.model}/active", json=body)
        assert again.status_code == 200, again.text
        assert (there.root / OWN_EVALUATION).is_file() and read_through(there).status_code == 200


@pytest.mark.parametrize("threshold", [None, .7])
def test_a_model_that_never_had_the_file_is_evaluated_once(trainings, monkeypatch, started, threshold):  # noqa: F811
    jobs, evaluations = started
    with on_the_pages(trainings, monkeypatch, "detection") as there:
        designated(there, with_evaluation=False)
        with store.transaction(there.project) as state:
            state["review_threshold"] = threshold
        left = contents(there.root)
        evaluations.clear(), jobs.clear()
        answers = [read_through(there) for _ in range(5)]
        assert [answer.status_code for answer in answers] == [200] * 5, answers[-1].text
        assert len(jobs) == 1 and evaluations == ([(.5,), (.7,)] if threshold else [(.5,)])
        assert answers[0].json()["totalPhotos"] > 1
        assert all(answer.json()["evaluatedAt"] == answers[0].json()["evaluatedAt"] for answer in answers)
        assert read_through(there, "evaluation-charts").status_code == 200
        assert len(jobs) == 1 and len(evaluations) == (2 if threshold else 1)
        # The threshold of the project has a file of its own, which is no part of the identity.
        added = {str(path) for path in contents(there.root).keys() - left.keys()}
        assert added == ({"detection_evaluation_override.json"} if threshold else set())
        assert model_binding.load(there.project, there.model)   # still the designated model


def test_a_kept_evaluation_belongs_to_the_record_the_threshold_and_the_files(trainings, monkeypatch):  # noqa: F811
    with on_the_pages(trainings, monkeypatch, "detection") as there:
        designated(there, with_evaluation=False)
        assert read_through(there).status_code == 200
        project, model = there.project, there.model
        assert evaluation_jobs.kept(project, model, .5)["confidenceThreshold"] == .5
        assert evaluation_jobs.kept(project, model, .7) is None and evaluation_jobs.kept(project, "other", .5) is None
        graph = there.root / "detector.onnx"
        whole = graph.read_bytes()
        graph.write_bytes(b"other numbers")
        assert evaluation_jobs.kept(project, model, .5) is None
        graph.write_bytes(whole)
        assert evaluation_jobs.kept(project, model, .5)
        digest = store.job_entry(project, model)["manifestDigest"]
        with store.edit_job(project, model) as entry:
            entry["manifestDigest"] = "0" * 64
        assert evaluation_jobs.kept(project, model, .5) is None
        with store.edit_job(project, model) as entry:
            entry["manifestDigest"] = digest
        evaluation_jobs.forget(project, model)   # the files of the model are deleted
        assert evaluation_jobs.kept(project, model, .5) is None


def test_the_kept_evaluation_goes_with_the_files_of_its_model(trainings, monkeypatch):  # noqa: F811
    with on_the_pages(trainings, monkeypatch, "detection") as there:
        designated(there, with_evaluation=False)
        assert read_through(there).status_code == 200
        assert evaluation_jobs.kept(there.project, there.model, .5)
        monkeypatch.setattr(lifecycle, "remove_tree", lambda _: None)   # the other cases need the folder
        lifecycle.purge_files(there.project, there.model)
        assert evaluation_jobs.kept(there.project, there.model, .5) is None


def test_files_that_are_replaced_during_the_evaluation_get_no_numbers_of_it(trainings, monkeypatch, started):  # noqa: F811
    """Neither the new files nor the old ones, when they come back: what was read is not known."""
    _, evaluations = started
    with on_the_pages(trainings, monkeypatch, "detection") as there:
        designated(there, with_evaluation=False)
        graph, evaluate, during = there.root / "detector.onnx", Detector.evaluate, [b"other numbers"]
        whole = graph.read_bytes()

        def replaced_meanwhile(self, *args):
            found = evaluate(self, *args)
            if during:
                graph.write_bytes(during.pop())
            return found

        monkeypatch.setattr(Detector, "evaluate", replaced_meanwhile)
        evaluations.clear()
        from backend.api.v2.errors import ApiV2Error
        with pytest.raises(ApiV2Error, match="평가 중"):
            Detector(there.project, there.model).saved_evaluation()
        assert not during and evaluation_jobs.kept(there.project, there.model, .5) is None
        graph.write_bytes(whole)
        assert evaluation_jobs.kept(there.project, there.model, .5) is None
        graph.write_bytes(b"other numbers")
        done = len(evaluations)
        assert read_through(there).status_code == 200
        assert len(evaluations) == done + 1 and evaluation_jobs.kept(there.project, there.model, .5)


@pytest.mark.parametrize("with_evaluation", [True, False])
def test_the_figures_of_a_stopped_model_are_called_earlier_ones_only_when_they_are(  # noqa: F811
        trainings, monkeypatch, started, with_evaluation):
    """A model that was recorded without its evaluation is evaluated anew, with its files as they are now."""
    _, evaluations = started
    monkeypatch.setattr(designation, "warning_for", lambda _: None)   # nothing else asks for a reason
    with on_the_pages(trainings, monkeypatch, "detection") as there:
        designated(there, with_evaluation=with_evaluation)
        address = f"{there.base}/models/{there.model}/designation-preview"
        assert read_through(there).status_code == 200
        assert "evaluationBeforeChange" not in there.api.get(address).json()   # nothing has changed
        (there.root / "detector.onnx").write_bytes(b"other numbers")
        with pytest.raises(model_binding.Changed):
            model_binding.load(there.project, there.model)
        evaluations.clear()
        preview = read_through(there, "designation-preview").json()
        assert preview["warning"] == "model_files_changed" and preview["reasonRequired"]
        assert preview["candidate"] is None and preview["evaluationBeforeChange"] is False
        assert bool(evaluations) != with_evaluation
        refused = there.api.put(f"{there.base}/models/{there.model}/active", json={})
        assert (refused.status_code, refused.json()["code"]) == (422, "reason_required")
        assert "운영 모델 파일이 없거나 바뀌었습니다." in refused.json()["message"]
        assert "표시한 평가" not in refused.json()["message"]


@pytest.mark.parametrize("identity", ["recorded without the file", "not recorded"])
def test_eight_requests_at_once_start_one_job(trainings, monkeypatch, started, identity):  # noqa: F811
    jobs, evaluations = started
    with on_the_pages(trainings, monkeypatch, "detection") as there:
        if identity != "not recorded":
            designated(there, with_evaluation=False)
        evaluations.clear(), jobs.clear()
        together = threading.Barrier(8)

        def ask(_):
            together.wait(10)
            return there.api.get(f"{there.base}/models/{there.model}/results")

        with ThreadPoolExecutor(8) as people:
            answers = list(people.map(ask, range(8)))
        assert {answer.status_code for answer in answers} <= {200, 202}, answers
        ended()
        assert read_through(there).status_code == 200
        assert len(jobs) == len(evaluations) == 1


def test_a_failed_evaluation_is_not_started_by_every_look(trainings, monkeypatch, started):  # noqa: F811
    jobs, _ = started
    with on_the_pages(trainings, monkeypatch, "detection") as there:
        monkeypatch.setattr(Detector, "evaluate", lambda *_: (_ for _ in ()).throw(RuntimeError("no engine")))
        first = there.api.get(f"{there.base}/models/{there.model}/results")
        ended()
        for _ in range(3):
            assert there.api.get(f"{there.base}/jobs/{there.model}").status_code == 200
            charts = there.api.get(f"{there.base}/models/{there.model}/evaluation-charts")
            assert (charts.status_code, charts.json()["code"]) == (502, "evaluation_not_made"), charts.text
            assert there.api.get(there.base).status_code == 200
        assert first.status_code in (202, 502) and len(jobs) == 1
        monkeypatch.setattr(evaluation_jobs, "ASKED_AGAIN_SECONDS", .5)
        time.sleep(.6)   # a person opens the results again later
        there.api.get(f"{there.base}/models/{there.model}/results")
        ended()
        assert len(jobs) == 2
