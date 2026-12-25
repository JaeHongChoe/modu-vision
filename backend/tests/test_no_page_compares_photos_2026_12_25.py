"""R288: one place decides for every reader whether the comparison of many photos is known. No request of a page
compares photos in its own thread, whichever page is the first, and what is not known yet never reads as good."""
import re
import threading

import pytest

from backend.api.v2 import evaluation_jobs, inspection, model_manifests, model_timing, store
from backend.tests.test_a_lost_evaluation_starts_one_job_2026_12_25 import (  # noqa: F401  (started is a fixture)
    contents, ended, on_the_pages, read_through, started)
from backend.tests.test_api_v2 import png, wait_for_model_timings
from backend.tests.test_evaluation_by_the_frozen_photos_2026_12_25 import replaced
from backend.tests.test_evaluation_proves_its_photos_2026_12_25 import (  # noqa: F401  (trainings is a fixture)
    EVALUATIONS, evaluated, left_as_it_was, trainings)

TASKS = ("classification", "detection", "anomaly", "segmentation")
# The pages that show something of the evaluation of the operating model, and that start or join its job.
READERS = {
    "results": "{base}/models/{model}/results", "charts": "{base}/models/{model}/evaluation-charts",
    "forecast": "{base}/models/{model}/routing-forecast", "models": "{base}/models", "project": "{base}",
    "projects": "/api/v2/projects", "home": "/api/v2/home", "progress": "{base}/jobs/{model}",
    "designation": "{base}/models/{model}/designation-preview", "package": "{base}/models/{model}/package"}
STATES = {   # they start the job and show their page without the answer
    "classification": {"progress"}, "detection": {"project", "projects", "home", "models", "progress"},
    "anomaly": {"project", "projects", "home", "progress"},
    "segmentation": {"project", "projects", "home", "models", "progress"}}
ANSWERS = {   # the job as the answer. The readers of a task that are in neither read only what is stored
    "classification": {"results", "forecast", "designation"},
    "detection": {"results", "charts", "forecast", "designation"},
    "anomaly": {"results", "forecast", "designation", "package"},
    "segmentation": {"results", "forecast", "designation", "package"}}


@pytest.fixture
def compared(monkeypatch):
    """Which thread compared photos, and whether it had the request of a page."""
    seen, compare = [], model_manifests.frozen_difference

    def noted(*args, **more):
        seen.append((threading.current_thread().name.split("_")[0], evaluation_jobs._page.get() is not None))
        return compare(*args, **more)

    monkeypatch.setattr(model_manifests, "frozen_difference", noted)
    return seen


def forget_everything(there, kept):
    """As if nobody had opened a page since the training ended."""
    ended()
    files, entry = kept
    for name in contents(there.root).keys() - files:
        (there.root / name).unlink()
    with store.transaction(there.project) as state:
        state["jobs"][there.model] = dict(entry)
    (store.v2_dir(there.project) / "evaluation-jobs.sqlite").unlink(missing_ok=True)
    evaluation_jobs._failed.clear()
    model_manifests._painted.clear()
    model_manifests._refused.clear()


def pages(there):
    """Every GET address of the product, with this model and one of its photos in it."""
    photo = next(iter(store.read_state(there.project)["photos"]))
    given = dict(project_id=there.project["id"], model_id=there.model, job_id=there.model, run_id=there.model,
                 photo_id=photo, pid=photo, rendition="full", format="labelme")
    found = {}
    for path, methods in there.api.get("/openapi.json").json()["paths"].items():
        if "get" in methods and path.startswith("/api/v2/"):
            found[path] = re.sub(r"\{(\w+)\}", lambda name: given.get(name[1], "none"), path)
    return found


@pytest.mark.parametrize("task", TASKS)
def test_no_page_compares_photos_itself(trainings, monkeypatch, compared, task):  # noqa: F811
    """Each page is the first one that is opened after the training, so each of them meets the missing evaluation."""
    with on_the_pages(trainings, monkeypatch, task) as there:
        kept, meet = (contents(there.root).keys(), store.job_entry(there.project, there.model)), set()
        every = pages(there)
        assert len(every) > 80
        for path, address in every.items():
            forget_everything(there, kept)
            if path.endswith("/jobs/{job_id}"):   # the first look at a training that ended evaluates its model
                with store.edit_job(there.project, there.model) as entry:
                    entry["last_state"] = "running"
            compared.clear()
            answer = there.api.get(address)
            wait_for_model_timings()   # a training that ended is timed behind its page
            ended()
            assert answer.status_code < 500 or answer.status_code == 501, (path, answer.text)   # 501: another task
            assert set(compared) <= {("model-evaluation", False)}, path
            if compared:
                meet.add(path)
        shown = {name: address.format(base="/api/v2/projects/{project_id}", model="{model_id}").replace(
            "/jobs/{model_id}", "/jobs/{job_id}") for name, address in READERS.items()}
        assert {name for name, path in shown.items() if path in meet} == ANSWERS[task] | STATES[task]


@pytest.mark.parametrize("task", TASKS)
def test_what_is_not_known_yet_never_reads_as_good(trainings, monkeypatch, compared, task):  # noqa: F811
    go, compare = threading.Event(), model_manifests.frozen_difference

    def held(*args, **more):
        if not go.wait(30):
            go.set()   # a request compares itself and would wait for its own end: go on, and fail below
        return compare(*args, **more)

    monkeypatch.setattr(model_manifests, "frozen_difference", held)
    with on_the_pages(trainings, monkeypatch, task) as there:
        def look():
            return {name: there.api.get(address.format(base=there.base, model=there.model))
                    for name, address in READERS.items()}
        try:
            first, again = look(), look()
        finally:
            go.set()
        without = {"charts": 422} if task in ("anomaly", "segmentation") else {}
        for answers in (first, again):
            codes = {name: answer.status_code for name, answer in answers.items()}
            assert codes == {name: 202 if name in ANSWERS[task] else 200 for name in READERS} | without
            assert len({answer.json()["id"] for answer in answers.values() if answer.status_code == 202}) == 1
            facts = answers["project"].json().get("validationPolicy")
            assert facts is None or facts["reviewAllNormal"], facts
            row, = (row for row in answers["models"].json()["items"] if row["id"] == there.model)
            assert not row.get("recorded"), row
            for page in ("home", "projects"):
                assert '"automaticPassHeld":false' not in answers[page].text.replace(" ", ""), page
        ended()
        assert read_through(there).status_code == 200
        known = look()
        codes = {name: answer.status_code for name, answer in known.items()}
        assert codes.pop("package") in (200, 409)   # the stand-in is no graph that a package can hold
        assert codes == {name: 200 for name in codes} | without
        if task != "classification":   # its policy needs the scores of a real training
            assert known["project"].json()["validationPolicy"]


@pytest.mark.parametrize("task", TASKS)
def test_a_model_is_not_designated_on_a_photo_that_is_another_one(trainings, monkeypatch, task):  # noqa: F811
    """Nobody evaluated the model yet. Its evaluation is made for the designation and meets the changed photo."""
    with on_the_pages(trainings, monkeypatch, task, many=100) as there:
        with store.transaction(there.project) as state:
            state["activeModelId"] = None
        address = f"{there.base}/models/{there.model}/active"
        file, photo, _ = evaluated(there.project, there.model, EVALUATIONS[task], on_its_side=False)
        with left_as_it_was(file):
            replaced(file, png(shade=9))
            refused = there.api.put(address, json=dict(reason="평가 결과를 확인했습니다."))
            assert refused.status_code == 409 and refused.json()["code"] == "photo_integrity", refused.text
            assert photo["name"] in refused.json()["message"]
            assert not store.metadata(there.project)[0].get("activeModelId")
        accepted = there.api.put(address, json=dict(reason="평가 결과를 확인했습니다."))
        assert accepted.status_code == 200, accepted.text


@pytest.mark.parametrize("task", TASKS)
def test_the_time_of_a_new_model_is_measured_after_the_job_of_its_page(trainings, monkeypatch, compared, started,  # noqa: F811
                                                                         task):
    """The first look at a training that ended starts the measurement behind the page. It needs the evaluation, too."""
    with on_the_pages(trainings, monkeypatch, task) as there:
        with store.edit_job(there.project, there.model) as entry:
            entry["last_state"] = "running"
        assert there.api.get(f"{there.base}/jobs/{there.model}").status_code == 200
        wait_for_model_timings()
        assert model_timing.read(there.project, there.model)
        ended()
        assert len(started[0]) <= 1 and set(compared) <= {("model-evaluation", False)}


def test_an_inspection_that_a_page_starts_again_is_no_page(monkeypatch, tmp_path):
    """The list of inspections starts one that the last stop left unfinished. It gets every verdict it asks for."""
    seen, done = [], threading.Event()
    monkeypatch.setattr(inspection, "registered_job", lambda *_: dict(state="accepted"))
    monkeypatch.setattr(inspection, "work", lambda *_: (seen.append(evaluation_jobs._page.get()), done.set()))
    asked = evaluation_jobs._page.set(evaluation_jobs._Page())
    try:
        inspection.launch(None, dict(id="project"), tmp_path)
        assert done.wait(30) and evaluation_jobs._page.get() is not None
    finally:
        evaluation_jobs._page.reset(asked)
        inspection._workers.discard(tmp_path)
    assert seen == [None]
