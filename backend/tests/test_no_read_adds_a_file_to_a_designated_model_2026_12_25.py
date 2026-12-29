"""R245: the stored evaluation of a designated model is one of the files of its identity. A page, a comparison or the
time measurement that misses it does not make it again: it says what the next load says, and only a manager who
designates the model again gives it a new one."""
from contextlib import contextmanager
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import numpy as np
import pytest

from backend.tests.model_fixture import write_model
from backend.api.v2 import (
    designation, model_binding, model_manifests, model_timing, routes, segmentation, store, training_options)
from backend.api.v2.errors import ApiV2Error
from backend.engine import patchcore_runtime, segmentation_runtime
from backend.tests.test_evaluation_proves_its_photos_2026_12_25 import (  # noqa: F401
    AnomalyEvaluation, as_if_trained, trainings)
from backend.tests.test_no_page_compares_photos_2026_12_25 import locate_red_defects

READERS = {
    "the pages of an anomaly model": ("anomaly", lambda project, model: routes._anomaly_data(project, model)),
    "the pages and packages of a segmentation model": (
        "segmentation", lambda project, model: segmentation.model_root(project, model)),
    "the time measurement": ("segmentation", lambda project, model: model_timing._runtime(project, model)),
    "the comparison of anomaly models": ("anomaly", lambda project, model: compared(project, model)),
    "the comparison of segmentation models": ("segmentation", lambda project, model: compared(project, model)),
}


def compared(project, model):
    """The comparison opens the evaluation before it asks the model about a photo."""
    return training_options._score(None, project, [model], "val", model_manifests.model_state(project, model))


def no_engine(*_, **__):
    raise ApiV2Error(503, "engine_error", "no engine in this case")


def judged_rows(evaluation):
    """An evaluation without the time it took, which is another one each time."""
    return [{key: value for key, value in row.items() if key != "inferenceSeconds"}
            for row in json.loads(evaluation.read_text(encoding="utf-8"))]


@contextmanager
def designated(trainings, monkeypatch, task, *, identity=True, won_a_search=True):  # noqa: F811
    """The operating model of its project with its evaluation. The folder and the project are put back afterwards."""
    project, model = trainings(task, "no region")
    root = Path(project["models_dir"]) / model
    before = {path for path in root.iterdir()}
    monkeypatch.setattr(segmentation_runtime, "Segmenter", lambda _: SimpleNamespace(run=lambda image: (
        np.zeros((96, 96), np.uint8), np.ones((96, 96), np.float32))))
    monkeypatch.setattr(patchcore_runtime, "evaluate", lambda root, picture, shapes: (np.ones((8, 8)), []))
    monkeypatch.setattr(routes, "_predict", no_engine)
    evaluation = root / f"{task}-results.json"
    kept = store.metadata(project)[0]
    assert not (root / "model_meta.json").exists()   # what is made here is removed at the end
    with as_if_trained(project, model):
        try:
            if task == "segmentation":
                write_model(root, task, classes=["background", "pit"])
            (root / "validation-only.json").write_text("[]", encoding="utf-8")
            if task == "anomaly":
                source = json.dumps(str(AnomalyEvaluation.source(root)))
                (root / "test-source.json").write_text(source, encoding="utf-8")
            with store.transaction(project) as state:
                state["activeModelId"] = model
                state["jobs"][model]["last_state"] = "done"
            files = model_binding.identity(project, model)   # as a designation takes it
            assert evaluation.is_file() and evaluation.name in files["files"]
            if identity:
                with store.transaction(project) as state:
                    model_binding.record(state, model, files, "designation")
            if not won_a_search:
                (root / "validation-only.json").unlink()
            yield project, model, root, evaluation
        finally:
            for path in set(root.iterdir()) - before:
                path.unlink()
            with store.transaction(project) as state:
                for key in ("activeModelId", model_binding.KEY, "designationHistory"):
                    state.pop(key, None)
                    if key in kept:
                        state[key] = kept[key]


def contents(root):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}


@pytest.mark.parametrize("won_a_search", [True, False])
@pytest.mark.parametrize("reader", READERS)
def test_a_reader_does_not_make_the_lost_evaluation_again(trainings, monkeypatch, reader, won_a_search):  # noqa: F811
    task, read = READERS[reader]
    with designated(trainings, monkeypatch, task, won_a_search=won_a_search) as (project, model, root, evaluation):
        evaluation.unlink()
        left = contents(root)
        with pytest.raises(model_binding.Changed) as said:
            read(project, model)
        answer = said.value
        assert (answer.status, answer.code, str(answer)) == (409, model_binding.REASON, model_binding.NOTICE)
        assert contents(root) == left
        # The next photo finds the same and stops the model. The page alone changed nothing in the project.
        assert not store.metadata(project)[0][model_binding.KEY].get("changedAt")
        with pytest.raises(model_binding.Changed):
            model_binding.load(project, model)
        assert model_binding.changed_at(store.metadata(project)[0]) and contents(root) == left


@pytest.mark.parametrize("reader", READERS)
def test_a_model_without_a_recorded_identity_gets_it_as_before(trainings, monkeypatch, reader):  # noqa: F811
    task, read = READERS[reader]
    with designated(trainings, monkeypatch, task, identity=False) as (project, model, root, evaluation):
        made = judged_rows(evaluation)
        evaluation.unlink()
        read(project, model)
        assert made and judged_rows(evaluation) == made


@pytest.mark.parametrize("task", ["anomaly", "segmentation"])
def test_other_bytes_are_never_taken_for_the_designated_model(trainings, monkeypatch, task):  # noqa: F811
    """An evaluation that would come out differently today (another runtime, other photos) is not written either."""
    with designated(trainings, monkeypatch, task) as (project, model, root, evaluation):
        evaluation.unlink()
        for read in (made for kind, made in READERS.values() if kind == task):
            with pytest.raises(model_binding.Changed):
                read(project, model)
        evaluation.write_text("[]", encoding="utf-8")   # by hand: the load compares the bytes
        with pytest.raises(model_binding.Changed):
            model_binding.load(project, model)


@pytest.mark.parametrize("task", ["anomaly", "segmentation"])
def test_the_pages_say_it_and_a_manager_designates_the_model_again(trainings, monkeypatch, task):  # noqa: F811
    from backend.main import create_app

    shown = routes._job_view
    monkeypatch.setattr(designation, "needs_pretrained_file", lambda *_: False)   # the trainings had no such file
    with designated(trainings, monkeypatch, task) as (project, model, root, evaluation):
        # The engine of these trainings ends at once; to the pages the model is one that was trained to its end.
        monkeypatch.setattr(routes, "_job_view", lambda request, project, job, entry, **more: dict(
            shown(request, project, job, entry, **more), **dict(state="done", stage="done") if job == model else {}))
        folder = Path(project["project_dir"]).parent
        app = create_app(str(folder))
        with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
            base = "/api/v2/projects/" + project["id"]
            evaluation.unlink()
            answer = api.get(f"{base}/models/{model}/results")
            assert (answer.status_code, answer.json()["code"]) == (409, model_binding.REASON), answer.text
            assert answer.json()["message"] == model_binding.NOTICE
            for page in (base, "/api/v2/home", base + "/operations-status", base + "/models"):
                opened = api.get(page)
                assert opened.status_code == 200, (page, opened.text)
            assert not evaluation.exists()
            with pytest.raises(model_binding.Changed):   # the next photo
                model_binding.load(project, model)
            assert api.get(base).json()["modelFilesChangedAt"]
            preview = api.get(f"{base}/models/{model}/designation-preview")
            assert preview.status_code == 200 and preview.json()["reasonRequired"], preview.text
            assert not evaluation.exists()
            if task == "segmentation":   # a model that finds no area may not inspect, and is not designated
                locate_red_defects(monkeypatch, task)
            again = api.put(f"{base}/models/{model}/active", json=dict(reason="평가 기록을 다시 만듭니다."))
            assert again.status_code == 200, again.text
        assert evaluation.is_file()
        state = store.metadata(project)[0]
        assert evaluation.name in state[model_binding.KEY]["files"] and not model_binding.changed_at(state)
        assert model_binding.load(project, model).digest == state[model_binding.KEY]["digest"]
