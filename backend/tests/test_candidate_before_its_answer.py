"""A candidate of a comparison is no model until the comparison has answered for it (R322).

Between the end of its training and that answer it was listed, it judged photos and it could be designated. When the
answer then dropped it, the project had no operating model any more."""
import os
import time

import pytest

from backend.api.v2 import line_inference, model_binding, photo_pages, routes, search_jobs, store
from backend.api.v2.errors import ApiV2Error
from backend.tests.learnable_photos import coloured, imported_learnable
from backend.tests.test_api_v2 import save_good_label, create, server, wait  # noqa: F401
from backend.tests.test_automatic_training_restart import _child, _ledger, _project, _search
from backend.tests.test_getitune_journey import live_daemon

NOT_YET = "후보 시험이 끝나지 않은 후보입니다. 비교가 끝난 뒤 사용하십시오."


def _training(project, job, search, **fields):
    with store.project_lock(project), photo_pages.connection(project) as db:
        state = {"jobs": {}}
        store.add_job(state, job, "training", searchId=search, validationOnly=True, last_state="running", **fields)
        photo_pages.insert_jobs(db, state["jobs"])


@pytest.fixture
def ended(server, monkeypatch):  # noqa: F811
    """A comparison of two whose first training has ended in the engine; ``None`` for the search leaves no record."""
    app, api = server
    project = _project(app, create(api, "비교 전 후보"))
    monkeypatch.setattr(routes, "_training_view", lambda request, project, job: dict(
        id=job, projectId=project["id"], kind="training", state="done", stage="done", engineStage="completed", modelId=job))

    def make(*, state="training", search="running", engine="completed", **fields):
        job = _child()
        jid = _search(project, [dict(options={}, state=state, jobId=job), dict(options={}, state="queued", jobId=None)],
                      last_state=search)
        _training(project, job, jid, comparison="waiting", **fields)
        ledger = _ledger(monkeypatch, project, {job: engine} if engine else {})
        ledger.events = lambda job: []
        return project, jid, job

    make.request = routes.Request(dict(type="http", app=app, method="GET", headers=[], query_string=b"", state={}, path="/"))
    return make


def _view(ended, project, job, **kwargs):
    return routes._job_state_view(ended.request, project, job, store.job_entry(project, job), **kwargs)


def test_only_the_search_sees_that_the_training_has_ended(ended):
    project, jid, job = ended()
    shown = _view(ended, project, job)
    assert (shown["state"], shown["stage"], shown.get("modelId")) == ("running", "finishing", None)
    assert search_jobs.child_view(ended.request, project, job)["state"] == "done"
    assert store.job_entry(project, job)["last_state"] == "running"  # what every list reads, after both looks
    for door in (routes._model, line_inference.prepare_line_model):  # the line answers 재검 with this code
        with pytest.raises(ApiV2Error) as refused:
            door(ended.request, project, job)
        assert (refused.value.status, refused.value.code, refused.value.message) == (409, "model_not_ready", NOT_YET)
    with search_jobs.working_on(job):  # the scoring asks the same door, from the thread of the search
        assert routes._model(ended.request, project, job)["comparison"] == "waiting"


def _settle(project, jid, state, search="running", **row):
    with store.project_lock(project):
        entry = store.job_entry(project, jid)
        entry["candidates"][0].update(state=state, **row)
        if search in search_jobs.TERMINAL:
            search_jobs.finish(entry, search)
        search_jobs.save(project, jid, entry)


def test_the_answer_makes_the_candidate_a_model_in_the_same_write(ended):
    project, jid, job = ended()
    _settle(project, jid, "done")
    entry = store.job_entry(project, job)
    assert "comparison" not in entry and entry["last_state"] == "done"
    assert _view(ended, project, job)["modelId"] == job


@pytest.mark.parametrize("state, search, error, said", [
    ("failed", "running", "no memory", "no memory"),          # its photos could not be scored; the search goes on
    ("cancelled", "stopped", None, search_jobs.UNANSWERED),   # stopped in the window
    ("failed", "failed", search_jobs.RESTARTED, search_jobs.RESTARTED),
])
def test_a_comparison_that_ends_without_an_answer_settles_its_candidate(ended, state, search, error, said):
    project, jid, job = ended()
    _settle(project, jid, state, search, **({"error": error} if error else {}))
    entry = store.job_entry(project, job)
    assert (entry["comparison"], entry["last_state"], entry["error"]) == ("unanswered", "failed", said)
    shown = _view(ended, project, job)
    assert (shown["state"], shown["error"], shown.get("modelId")) == ("failed", said, None)
    with pytest.raises(ApiV2Error) as refused:
        routes._model(ended.request, project, job)
    assert refused.value.code == "model_not_ready"


def test_a_training_that_still_runs_when_its_search_ends_becomes_no_model_later(ended):
    """The stop has been asked for; a training that was faster than the stop ends as completed."""
    project, jid, job = ended(engine="running")
    _settle(project, jid, "cancelled", "failed")
    assert store.job_entry(project, job)["last_state"] == "running"
    assert _view(ended, project, job)["state"] == "failed"
    assert store.job_entry(project, job)["last_state"] == "running"
    routes.record_training(ended.request, project, job)
    assert store.job_entry(project, job)["last_state"] == "failed"


@pytest.mark.parametrize("gone", [False, True], ids=["ended by a restored backup", "without a record"])
def test_no_candidate_waits_for_a_search_that_will_not_answer(ended, gone):
    """A restore writes the end into the search alone (team_restore.settle)."""
    project, jid, job = ended(search="failed")
    if gone:
        with photo_pages.connection(project) as db:
            db.execute("DELETE FROM jobs WHERE id=?", (jid,))
    routes.record_training(ended.request, project, job)
    assert _view(ended, project, job)["state"] == "failed"
    assert store.job_entry(project, job)["last_state"] == "failed"


@pytest.mark.parametrize("busy", [False, True])
def test_search_records_candidate_duration_without_a_page_and_can_lose_the_estimate(ended, monkeypatch, busy):
    project, jid, job = ended(durationBasis={"validationOnly": True})
    root = model_binding.folder(project, job)
    root.mkdir(parents=True, exist_ok=True)
    (root / "classifier.onnx").write_bytes(b"candidate")
    with store.edit_job(project, jid) as search:
        search["candidates"] = [dict(state="failed", options={}), search["candidates"][0]]
    monkeypatch.setattr(routes, "_job_times", lambda *args: dict(finishedAt="2026-12-28T00:00:00Z", elapsedSeconds=15))
    monkeypatch.setattr("backend.api.v2.training_options.compare", lambda *args: {"models": [{"modelId": job}]})
    samples = []

    def record(request, pid, child, basis, seconds):
        samples.append((child, basis, seconds))
        if busy:
            raise OSError("estimate unavailable")

    monkeypatch.setattr(routes.durations, "record", record)
    assert search_jobs.child_view(ended.request, project, job)["state"] == "done"
    assert not samples
    search_jobs.run(ended.request, project, jid, index=1)
    assert store.job_entry(project, jid)["selectedModelId"] == job
    assert store.job_entry(project, job).get("durationRecorded", False) is not busy
    assert model_binding.evaluation_files(project, job, store.job_entry(project, job)).same is True
    assert _view(ended, project, job)["state"] == "done"
    assert samples == [(job, {"validationOnly": True}, 15)]


def test_a_stop_that_arrives_before_the_scoring_leaves_no_model(ended, monkeypatch):
    project, jid, job = ended(search="stopping")
    monkeypatch.setattr("backend.api.v2.training_options.compare", lambda *a: pytest.fail("a stopped search scores nothing"))
    search_jobs.run(ended.request, project, jid)
    entry = store.job_entry(project, jid)
    assert (entry["last_state"], entry["candidates"][0]["state"]) == ("stopped", "cancelled")
    assert store.job_entry(project, job)["last_state"] == "failed"


def test_a_model_of_an_earlier_version_stays_a_model(ended):
    """Its training carries no such field, whatever became of its search."""
    project, jid, job = ended(state="failed", search="failed")
    with store.edit_job(project, job) as entry:
        del entry["comparison"]
    assert _view(ended, project, job)["modelId"] == job


# The comparison of the first candidate waits, outside every lock, until the file "go" exists.
WINDOW = """
import time
from pathlib import Path
from backend.api.v2 import training_options
folder = Path({folder!r})
score = training_options.compare
def compare(request, project, models, *args, **kwargs):
    answer = score(request, project, models, *args, **kwargs)
    if len(models) == 1:
        (folder / "waiting").write_text(models[0])
        while not (folder / "go").exists():
            time.sleep(.1)
    return answer
training_options.compare = compare
"""


def _until(path, seconds=900):
    end = time.time() + seconds
    while not (path.exists() and path.read_text()):
        assert time.time() < end, path
        time.sleep(.2)
    return path.read_text()


@pytest.mark.skipif(not os.getenv("MODU_GETITUNE_PYTHON"), reason="isolated product engine required")
def test_in_the_window_no_door_takes_the_candidate_and_the_operating_model_stays(tmp_path):
    folder = tmp_path / "window"
    folder.mkdir()
    with live_daemon(tmp_path, setup=WINDOW.format(folder=str(folder))) as start:
        api, daemon = start()
        pid = create(api)
        base = f"/api/v2/projects/{pid}"
        imported_learnable(api, pid, per_label=24)
        save_good_label(api, base, "OK").raise_for_status()
        same = dict(model=api.get(base + "/training/catalogue").json()["default"])
        operating = api.post(base + "/training", json={"advanced": same}).json()["id"]
        assert wait(api, pid, operating, timeout=900, while_moving=True)["state"] == "done"
        put = api.put(f"{base}/models/{operating}/active", json={"reason": "운영 모델"})
        assert put.status_code == 200, put.text
        started = api.post(base + "/training/search", json=dict(maxRuns=2, candidates=[same, same]))
        assert started.status_code == 202, started.text
        search = started.json()["id"]

        def closed():
            waiting = _until(folder / "waiting")
            model, photo = f"{base}/models/{waiting}", dict(files={"file": ("a.png", coloured("OK", 90), "image/png")})
            answers = dict(
                judgement=api.post(model + "/predict", **photo),
                results=api.get(model + "/results"),
                preview=api.get(model + "/designation-preview"),
                designation=api.put(model + "/active", json={"reason": "비교가 끝나기 전 지정"}),
                inspection=api.post(model + "/inspections/upload", files=[("files", ("a.png", coloured("OK", 90), "image/png"))]),
                report=api.post(model + "/reports"),
            )
            for door, answer in answers.items():
                assert (answer.status_code, answer.json()["code"], answer.json()["message"]) == (
                    409, "model_not_ready", NOT_YET), (door, answer.text)
            # A training that starts from it: the search still works, so no other training starts at all.
            assert api.post(base + "/training", json={"advanced": {"warmStart": waiting}}).status_code in (409, 422)
            assert api.post(f"{base}/jobs/{waiting}/cancel").json()["code"] == "job_finished"
            assert [m["id"] for m in api.get(base + "/models").json()["items"]] == [operating]
            project = api.get(base).json()
            assert (project["activeModelId"], project["latestModelId"]) == (operating, operating)
            assert api.get(f"{base}/jobs/{waiting}").json()["state"] == "running"
            assert api.get(f"{base}/jobs/{search}").json()["state"] == "running"
            return waiting

        first = closed()
        # A restart in the window: the comparison is made again, and until then the candidate is still no model.
        daemon.kill()
        daemon.wait(timeout=30)
        (folder / "waiting").unlink()
        api, _ = start()
        assert closed() == first
        (folder / "go").touch()
        done = wait(api, pid, search, timeout=1200, while_moving=True)
        models = [m["id"] for m in api.get(base + "/models").json()["items"]]
        assert done["state"] == "done", done
        assert set(models) == {operating, *(row["jobId"] for row in done["candidates"] if row["state"] == "done")}
        assert api.get(base).json()["activeModelId"] == operating
        chosen = f"{base}/models/{done['selectedModelId']}"
        assert api.post(chosen + "/predict", files={"file": ("a.png", coloured("OK", 90), "image/png")}).status_code == 200
        assert api.put(chosen + "/active", json={"reason": "비교가 끝난 뒤 지정"}).status_code == 200


@pytest.mark.skipif(not os.getenv("MODU_GETITUNE_PYTHON"), reason="isolated product engine required")
def test_a_stop_in_the_window_settles_the_candidate(tmp_path):
    folder = tmp_path / "window"
    folder.mkdir()
    with live_daemon(tmp_path, setup=WINDOW.format(folder=str(folder))) as start:
        api, _ = start()
        pid = create(api)
        base = f"/api/v2/projects/{pid}"
        imported_learnable(api, pid, per_label=24)
        save_good_label(api, base, "OK").raise_for_status()
        same = dict(model=api.get(base + "/training/catalogue").json()["default"])
        search = api.post(base + "/training/search", json=dict(maxRuns=2, candidates=[same, same])).json()["id"]
        first = _until(folder / "waiting")
        assert api.post(f"{base}/jobs/{search}/cancel").status_code == 202
        assert api.get(f"{base}/jobs/{first}").json()["state"] != "done"
        (folder / "go").touch()
        done = wait(api, pid, search, timeout=300, while_moving=True)
        # The answer still came: the candidate that was scored is a model, and the second was never trained.
        assert (done["state"], [row["state"] for row in done["candidates"]]) == ("stopped", ["done", "cancelled"]), done
        assert api.get(f"{base}/jobs/{first}").json()["state"] == "done"
        assert [m["id"] for m in api.get(base + "/models").json()["items"]] == [first]
        assert api.post(base + "/training", json={"advanced": same}).status_code == 202  # nothing keeps the project busy
