"""No page waits while the photos of an evaluation are compared with the record of the training: with many photos that
happens in a job, beside the evaluation, and what was compared is not compared again while it is the same."""
import json
from pathlib import Path
import threading
import time

from fastapi.testclient import TestClient
import pytest

from backend.api.v2 import evaluation_jobs, inspection_region, model_manifests, patch_family, routes, store
from backend.api.v2.errors import ApiV2Error
from backend.engine import patch_runtime
from backend.engine.training_files import MissingPicture
from backend.tests.test_api_v2 import create, imported, train, wait, wait_for_model_timings
from backend.tests.test_evaluation_proves_its_photos_2026_12_25 import (  # noqa: F401  (trainings is a fixture)
    DetectionEvaluation, evaluated, left_as_it_was, trainings)
from backend.tests.test_masked_frozen_photos_2026_12_25 import one_pixel, saved
from backend.tests.test_model_identity_after_a_move_2026_12_24 import opened

SAID = "학습 사진이 바뀌었습니다."


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    from backend.main import create_app

    folder = tmp_path_factory.mktemp("server")
    app = create_app(str(folder / "projects"))
    app.state.device_preference, app.state.v2_training_profile = "cpu", "smoke"
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api, "사진이 많은 모델")
        imported(api, pid, per_label=6)
        model = train(api, pid)["modelId"]
        wait_for_model_timings()
        yield api, opened(folder, pid), f"/api/v2/projects/{pid}", model


@pytest.fixture
def nobody_looked(trained, monkeypatch):
    """The model as it is when its training ended and no page was open. Every number of photos counts as many."""
    api, project, base, model = trained
    whole = api.get(f"{base}/models/{model}/results").json()
    with store.edit_job(project, model) as entry:
        entry.pop("evaluation"), entry.pop("frozenResults")
    evaluation_jobs._failed.clear()   # another case lets the evaluation of this model fail
    monkeypatch.setattr(model_manifests, "MANY", 0)
    monkeypatch.setattr(evaluation_jobs, "RESULTS_WAIT_SECONDS", .05)
    return api, project, base, model, whole


@pytest.fixture
def held(monkeypatch):
    """The evaluation of the engine waits for this event."""
    go, asked, engine = threading.Event(), [], routes._evaluate_classes

    def evaluate(*args, **more):
        asked.append(args)
        assert go.wait(20)
        return engine(*args, **more)

    monkeypatch.setattr(routes, "_evaluate_classes", evaluate)
    yield go, asked
    go.set()


def without_time(results):
    return {key: value for key, value in results.items() if key != "evaluatedAt"}


def test_the_page_gets_a_job_and_later_the_results(nobody_looked, held):
    api, _, base, model, whole = nobody_looked
    go, asked = held
    first = api.get(f"{base}/models/{model}/results")
    assert first.status_code == 202, first.text
    job = first.json()
    assert (job["kind"], job["state"], job["stage"]) == ("results", "running", "evaluating")
    again = api.get(f"{base}/models/{model}/results")   # another person, or the same page opened again
    assert (again.status_code, again.json()["id"], len(asked)) == (202, job["id"], 1)
    for page in ("", "/models", f"/jobs/{model}", f"/jobs/{job['id']}"):
        assert api.get(base + page).status_code == 200
    go.set()
    assert wait(api, Path(base).name, job["id"])["result"] == dict(modelId=model)
    found = api.get(f"{base}/models/{model}/results")
    assert found.status_code == 200 and without_time(found.json()) == without_time(whole)


def test_an_evaluation_that_ends_soon_needs_no_job(nobody_looked, monkeypatch):
    api, _, base, model, whole = nobody_looked
    monkeypatch.setattr(evaluation_jobs, "RESULTS_WAIT_SECONDS", 60)
    found = api.get(f"{base}/models/{model}/results")
    assert found.status_code == 200 and without_time(found.json()) == without_time(whole)


@pytest.mark.parametrize("ends", ["soon", "later"])
def test_a_refusal_keeps_its_sentence(nobody_looked, monkeypatch, ends):
    api, _, base, model, _ = nobody_looked
    go = threading.Event()

    def evaluate(*_, **__):
        assert go.wait(20)
        raise ApiV2Error(409, "photo_integrity", SAID)

    monkeypatch.setattr(routes, "_evaluate_classes", evaluate)
    if ends == "soon":
        go.set()
        monkeypatch.setattr(evaluation_jobs, "RESULTS_WAIT_SECONDS", 60)
        refused = api.get(f"{base}/models/{model}/results")
        assert (refused.status_code, refused.json()["code"]) == (409, "photo_integrity") and SAID in refused.text
        return
    job = api.get(f"{base}/models/{model}/results").json()
    go.set()
    ended = wait(api, Path(base).name, job["id"])
    assert (ended["state"], ended["code"], ended["error"]) == ("failed", "photo_integrity", SAID)


@pytest.mark.parametrize("why", ["few photos", "results are there"])
def test_no_job_where_nothing_takes_long(nobody_looked, monkeypatch, why):
    api, _, base, model, _ = nobody_looked
    if why == "few photos":
        monkeypatch.setattr(model_manifests, "MANY", 100)
    else:
        monkeypatch.setattr(evaluation_jobs, "RESULTS_WAIT_SECONDS", 60)
        assert api.get(f"{base}/models/{model}/results").status_code == 200
    monkeypatch.setattr(evaluation_jobs, "results", lambda *_: pytest.fail("a job was started"))
    assert api.get(f"{base}/models/{model}/results").status_code == 200


def test_the_progress_page_does_not_wait_for_the_first_evaluation(nobody_looked, held):
    """Recovery starts the shared evaluation. A progress read does not have to start or wait for it."""
    api, project, base, model, _ = nobody_looked
    go, asked = held
    with store.edit_job(project, model) as entry:
        entry["last_state"] = "running"
    routes.recover_trainings(api.app, project)
    assert store.job_entry(project, model)["last_state"] == "done"
    assert api.get(f"{base}/jobs/{model}").json()["state"] == "done"
    deadline = time.monotonic() + 10
    while not asked and time.monotonic() < deadline:
        time.sleep(.01)
    assert len(asked) == 1
    pending = api.get(f"{base}/models/{model}/results")   # joins the evaluation that is already running
    assert pending.status_code == 202 and len(asked) == 1
    go.set()
    assert wait(api, Path(base).name, pending.json()["id"])["state"] == "done"
    assert store.job_entry(project, model)["evaluation"]["total"]


def test_what_was_compared_is_not_painted_again(trainings, monkeypatch):   # noqa: F811
    project, model = trainings("detection", "a masked region")
    file, photo, kept = evaluated(project, model, DetectionEvaluation, on_its_side=False)
    painted, paint = [], inspection_region.masked_photo
    monkeypatch.setattr(inspection_region, "masked_photo", lambda *args: painted.append(args) or paint(*args))
    model_manifests._painted.clear()
    photos = DetectionEvaluation.run(project, model, monkeypatch)
    assert len(painted) == photos
    DetectionEvaluation.run(project, model, monkeypatch)
    assert len(painted) == photos
    with left_as_it_was(file):
        saved(file, one_pixel)
        with pytest.raises(MissingPicture):
            DetectionEvaluation.run(project, model, monkeypatch)
        assert len(painted) == photos + 1   # the file is another one: this photo only
    with left_as_it_was(kept):
        kept.unlink()
        with pytest.raises(MissingPicture):
            DetectionEvaluation.run(project, model, monkeypatch)
    other = dict(include=[dict(kind="rect", points=[[0, 0], [.5, 1]])], outside="mask", exclude=[])
    assert model_manifests.frozen_difference(project, photo, file, other) == "photo"   # another manifest


def test_the_project_stays_open_while_the_photos_of_a_patch_model_are_compared(trainings, monkeypatch):   # noqa: F811
    project, model = trainings("patch", "a masked region")
    root = Path(project["models_dir"]) / model
    with store.edit_job(project, model) as entry:
        before = {key: entry.get(key) for key in ("validationOnly", "splitCounts")}
        entry.update(validationOnly=True, splitCounts=dict(test=1))
    (root / "patch-results.json").write_text("[]", encoding="utf-8")
    free = threading.Event()

    class Compared(Exception):
        pass

    def another_request():
        with store.project_lock(project):
            free.set()

    def compare(*_):
        other = threading.Thread(target=another_request)
        other.start()
        assert free.wait(5), "the project is locked while photos are compared"
        other.join()
        raise Compared

    monkeypatch.setattr(patch_runtime, "prove_rows", compare)
    monkeypatch.setattr(patch_family.training_files, "recipe", lambda folder, given, splits: dict(given, rows=[]))
    try:
        with pytest.raises(Compared):
            patch_family.results(project, model)
    finally:
        (root / "patch-results.json").unlink()
        with store.edit_job(project, model) as entry:
            entry.update(before)


def test_a_job_of_results_is_no_secret_of_the_first_person(nobody_looked, held):
    """Its receipt names the model only: what a person may see of the results is asked again with their own rights."""
    api, project, base, model, _ = nobody_looked
    go, _ = held
    job = api.get(f"{base}/models/{model}/results?includeCurrentLabels=true").json()
    go.set()
    assert json.loads(json.dumps(wait(api, Path(base).name, job["id"])["result"])) == dict(modelId=model)
