"""R288: one place decides for every reader whether the comparison of many photos is known. No request of a page
compares photos in its own thread, whichever page is the first, and what is not known yet never reads as good."""
import re
import threading
from types import SimpleNamespace

import numpy as np
import pytest

from backend.api.v2 import approval_revision, evaluation_jobs, inspection, model_manifests, model_timing, routes, store
from backend.engine import patchcore_runtime, segmentation_runtime
from backend.engine.getitune_detection import OWN_EVALUATION, Detector
from backend.engine.getitune_portable import rect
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
    "classification": set(), "detection": {"project", "projects", "home", "models"},
    "anomaly": {"project", "projects", "home"},
    "segmentation": {"project", "projects", "home", "models"}}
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
            if path.endswith("/jobs/{job_id}"):   # a progress read can no longer settle a worker's outcome
                with store.edit_job(there.project, there.model) as entry:
                    entry["last_state"] = "running"
            compared.clear()
            answer = there.api.get(address)
            if path.endswith("/jobs/{job_id}"):
                assert store.job_entry(there.project, there.model)["last_state"] == "running"
                assert not compared
            wait_for_model_timings()
            ended()
            assert answer.status_code < 500 or answer.status_code == 501, (path, answer.text)   # 501: another task
            workers = {("model-evaluation", False)}
            if path.endswith("/evaluation-sheet-preview"):
                workers.add(("evaluation-sheet", False))
            assert set(compared) <= workers, path
            if compared:
                meet.add(path)
        shown = {name: address.format(base="/api/v2/projects/{project_id}", model="{model_id}").replace(
            "/jobs/{model_id}", "/jobs/{job_id}") for name, address in READERS.items()}
        assert {name for name, path in shown.items() if path in meet} == ANSWERS[task] | STATES[task]


def said(answers):
    """What the first page and the project say of the automatic pass of the operating model."""
    row, = (row for row in answers["home"].json()["items"] if row["projectId"] == answers["project"].json()["id"])
    project = answers["project"].json()
    policy = project.get("validationPolicy")
    assert (policy is None) == bool(project.get("automaticPassState")) and (not policy or policy["reviewAllNormal"]
                                                                            or "reviewAllNormal" not in policy)
    return row["automaticPassHeld"], row["automaticPassUnknown"], project.get("automaticPassState"), (
        policy or {}).get("reason")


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
            if task != "classification":   # its policy rests on the scores of the training, not on this evaluation
                assert said(answers) == (None, True, "unknown", None)
        ended()
        assert read_through(there).status_code == 200
        known = look()
        codes = {name: answer.status_code for name, answer in known.items()}
        assert codes.pop("package") in (200, 409)   # the stand-in is no graph that a package can hold
        assert codes == {name: 200 for name in codes} | without
        if task != "classification":   # its policy needs the scores of a real training
            assert known["project"].json()["validationPolicy"]
            assert said(known)[1:3] == (False, None)


class Later:
    """The jobs of the evaluations, held back until the case lets them run."""

    def __init__(self):
        self.calls = []

    def submit(self, *call):
        self.calls.append(call)

    def run(self):
        while self.calls:
            run, *args = self.calls.pop()
            run(*args)


@pytest.mark.parametrize("task", ("detection", "anomaly", "segmentation"))
def test_the_preview_of_the_assistant_does_not_compare_either(trainings, monkeypatch, compared, task):  # noqa: F811
    """It reads the project for the card on which a person approves a change. For a detector it starts nothing at all."""
    with on_the_pages(trainings, monkeypatch, task) as there:
        with approval_revision.scope("get_project", {}, preview=True):
            card = there.api.get(there.base, headers={"x-mv-approval-preview": "1"})
        assert card.status_code == 200 and card.json()["automaticPassState"] == "unknown", card.text
        ended()
        assert set(compared) == (set() if task == "detection" else {("model-evaluation", False)})
        there.api.get(there.base).raise_for_status()
        ended()
        assert set(compared) == {("model-evaluation", False)}
        assert there.api.get(there.base).json()["validationPolicy"]


@pytest.mark.parametrize("task", ("detection", "anomaly", "segmentation"))
def test_a_model_whose_evaluation_failed_is_held_until_there_is_one(trainings, monkeypatch, task):  # noqa: F811
    """Also while the next job runs, for every page that shows a state only."""
    pages = ("home", "project")
    with on_the_pages(trainings, monkeypatch, task) as there:
        def look():
            return {name: there.api.get(READERS[name].format(base=there.base, model=there.model)) for name in pages}

        file, *_ = evaluated(there.project, there.model, EVALUATIONS[task], on_its_side=False)
        workers, later = evaluation_jobs._workers, Later()
        monkeypatch.setattr(evaluation_jobs, "_workers", later)
        monkeypatch.setattr(evaluation_jobs, "AGAIN_SECONDS", 0)
        monkeypatch.setattr(evaluation_jobs, "_shared", {})
        held = (True, False, "held", None) if task == "anomaly" else (True, False, None, "inspection_region_hidden")
        with left_as_it_was(file):
            replaced(file, png(shade=9))
            for _ in range(2):   # the first of these looks starts the job
                assert said(look()) == (None, True, "unknown", None) and len(later.calls) == 1
            later.run()
            assert not evaluation_jobs._shared
            assert said(look()) == held and said(look()) == held
            assert not later.calls and not evaluation_jobs._shared
        look()
        assert len(later.calls) == 1
        later.run()   # the photo is the one of the training again
        monkeypatch.setattr(evaluation_jobs, "_workers", workers)
        look()
        ended()
        assert evaluation_jobs._failed == {}
        assert said(look())[1:3] == (False, None)


def locate_red_defects(monkeypatch, task):
    """Only the two designation cases need a model that can locate the defect once the original is back."""
    def mask(image):
        return (np.asarray(image.convert("RGB"))[:, :, 0] > 170).astype(np.uint8)

    def boxes(self, image, minimum_score=0):
        y, x = np.nonzero(mask(image))
        if not len(x):
            return []
        return [rect("pit", (x.min(), y.min(), x.max() + 1, y.max() + 1), .99)]

    if task == "detection":
        monkeypatch.setattr(Detector, "predict", boxes)
    elif task == "segmentation":
        monkeypatch.setattr(segmentation_runtime, "Segmenter", lambda _: SimpleNamespace(
            meta=dict(classes=["background", "pit"], confidence=.5),
            run=lambda image: (mask(image), np.ones((image.height, image.width), np.float32))))


@pytest.mark.parametrize("task", TASKS)
def test_a_model_is_not_designated_on_a_photo_that_is_another_one(trainings, monkeypatch, task):  # noqa: F811
    """Nobody evaluated the model yet. Its evaluation is made for the designation and meets the changed photo."""
    with on_the_pages(trainings, monkeypatch, task, many=100) as there:
        locate_red_defects(monkeypatch, task)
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


@pytest.mark.parametrize("task", ("detection", "anomaly", "segmentation"))
def test_a_lost_evaluation_is_not_made_from_a_photo_that_is_another_one(trainings, monkeypatch, task):  # noqa: F811
    """The results are stored, so nothing is evaluated for them. The designation needs the file and says which photo it is.
    A classification model has no such file: its evaluation is in the project record."""
    with on_the_pages(trainings, monkeypatch, task, many=100) as there:
        locate_red_defects(monkeypatch, task)
        with store.transaction(there.project) as state:
            state["activeModelId"] = None
        assert read_through(there).status_code == 200
        lost = there.root / (OWN_EVALUATION if task == "detection" else f"{task}-results.json")
        lost.unlink()
        address, body = f"{there.base}/models/{there.model}/active", dict(reason="평가 결과를 확인했습니다.")
        file, photo, _ = evaluated(there.project, there.model, EVALUATIONS[task], on_its_side=False)
        with left_as_it_was(file):
            replaced(file, png(shade=9))
            refused = there.api.put(address, json=body)
            assert (refused.status_code, refused.json()["code"]) == (409, "photo_integrity"), refused.text
            assert photo["name"] in refused.json()["message"] and not lost.exists()
            assert not store.metadata(there.project)[0].get("activeModelId")
        accepted = there.api.put(address, json=body)
        assert accepted.status_code == 200 and lost.is_file(), accepted.text


@pytest.mark.parametrize("task", TASKS)
def test_the_time_of_a_new_model_is_measured_after_the_job_of_its_page(trainings, monkeypatch, compared, started,  # noqa: F811
                                                                         task):
    """The worker starts timing even if nobody opens a page. It needs the shared evaluation job, too."""
    with on_the_pages(trainings, monkeypatch, task) as there:
        with store.edit_job(there.project, there.model) as entry:
            entry["last_state"] = "running"
        routes.recover_trainings(there.api.app, there.project)
        assert store.job_entry(there.project, there.model)["last_state"] == "done"
        wait_for_model_timings()
        assert model_timing.read(there.project, there.model)
        ended()
        assert len(started[0]) <= 1 and set(compared) <= {("model-evaluation", False)}


@pytest.mark.parametrize("task", TASKS)
def test_a_time_is_no_time_of_photos_that_were_not_judged(trainings, monkeypatch, started, task):  # noqa: F811
    """The timing meets the evaluation while its job runs. It waits for the job, and every photo it times was judged."""
    timed, judged, measure, predict = threading.Event(), [], model_timing.measure, routes._predict
    compare = model_manifests.frozen_difference

    def held(*args, **more):
        if threading.current_thread().name.startswith("model-evaluation"):
            assert timed.wait(120)
        return compare(*args, **more)

    def measured(*args, **more):
        try:
            return measure(*args, **more)
        finally:
            timed.set()   # it waits for the job from here on, or went on without it

    def noted(*args, **more):
        result = predict(*args, **more)
        judged.append(result.get("processingError"))
        return result

    monkeypatch.setattr(model_manifests, "frozen_difference", held)
    monkeypatch.setattr(model_timing, "measure", measured)
    monkeypatch.setattr(routes, "_predict", noted)
    with on_the_pages(trainings, monkeypatch, task) as there:
        stands = patchcore_runtime.evaluate   # the stand-in of the training is asked with shapes, a prediction asks without
        monkeypatch.setattr(patchcore_runtime, "evaluate", lambda root, source, shapes=(), **_: stands(root, source, shapes))
        with store.edit_job(there.project, there.model) as entry:
            entry["last_state"] = "running"
        routes.recover_trainings(there.api.app, there.project)
        wait_for_model_timings()
        assert model_timing.read(there.project, there.model)
        ended()
        assert judged and set(judged) == {None} and len(started[0]) <= 1


def test_a_job_that_ends_between_the_look_and_the_lock_is_not_made_again(trainings, monkeypatch):  # noqa: F811
    with on_the_pages(trainings, monkeypatch, "anomaly") as there:
        ended()
        stored, made, looks = [], [], []
        shared = (str(there.project["project_dir"]), there.model,
                  store.job_entry(there.project, there.model).get("manifestDigest"), "the gap")

        def make():
            made.append(threading.current_thread().name)
            stored.append("evaluated")

        def have():
            looks.append(len(stored))
            if len(looks) > 1:
                return stored[0] if stored else None
            with evaluation_jobs._shared_lock:   # not there yet, and before anything else is asked its job begins and ends
                job = evaluation_jobs.results(there.project, there.model, shared, make)
            job.future.result(60)
            return None

        page = evaluation_jobs._Page()
        page.photos = model_manifests.MANY + 1
        token = evaluation_jobs._page.set(page)
        try:
            assert evaluation_jobs.evaluated(there.project, there.model, "the gap", have, make) == "evaluated"
        finally:
            evaluation_jobs._page.reset(token)
        ended()
        assert len(made) == 1 and looks == [0, 1]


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
