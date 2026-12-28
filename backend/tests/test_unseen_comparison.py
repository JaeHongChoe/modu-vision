"""The advisory comparison uses today's photos but neither model's learning or validation photos."""
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from backend.api.v2 import designation, inspection_region, model_manifests, routes, store, unseen_comparison as unseen
from backend.tests.model_fixture import write_model
from backend.tests.stored_result_models import HARMED, WHOLE, two  # noqa: F401
from backend.tests.test_api_v2 import create, imported, server, wait  # noqa: F401
from backend.tests.test_crosscheck_verdict import project_of

MODELS = ["job_" + char * 32 for char in "ab"]


class Runtime:
    def load_files(self, files):
        pass


@pytest.fixture
def case(server, monkeypatch):
    app, api = server
    pid = create(api)
    project = project_of(app, pid)
    imported(api, pid, per_label=4)
    with store.transaction(project) as state:
        state.update(normal_label="OK", labels=["OK", "NG"])
        photos = state["photos"]
        ids = sorted(photos, key=lambda k: photos[k]["file"])
        for i, mid in enumerate(MODELS):
            write_model(Path(project["models_dir"]) / mid)
            frozen = {k: dict(photos[k], split="train" if j == i else "val" if j == 4+i else "test")
                      for j, k in enumerate(ids)}
            digest = model_manifests.freeze(project, dict(state, photos=frozen), {})
            store.add_job(state, mid, "training", last_state="done", manifestDigest=digest)
    monkeypatch.setattr(routes, "_model", lambda *a: {})
    monkeypatch.setattr(unseen.inspection, "open_runtime", lambda *a: Runtime())
    calls = []

    def predict(request, project, mid, data, name, **kwargs):
        calls.append((mid, data))
        return dict(prediction="OK", confidence=.9, verdict="REVIEW" if mid == MODELS[0] else "NG",
                    heldModelGood=mid == MODELS[0])
    monkeypatch.setattr(routes, "_predict", predict)
    base = f"/api/v2/projects/{pid}/models/unseen"

    def preview():
        return api.get(base, params=dict(first=MODELS[0], second=MODELS[1]))

    def read():
        return preview().raise_for_status().json()

    def start():
        return api.post(base, json=dict(models=MODELS, revision=read()["revision"]))

    def finish(response):
        assert response.status_code in (200, 202), response.text
        if response.status_code == 202:
            return wait(api, pid, response.json()["id"])
        return dict(state="done")
    return SimpleNamespace(**locals())


def run(c):
    job = c.finish(c.start())
    assert job["state"] == "done", job
    return c.read()["result"]


def test_validation_and_training_of_either_model_and_renamed_copies_are_out(case):
    c = case
    assert (c.read()["defects"], c.read()["good"]) == (2, 2)
    assert c.read()["excluded"]["learned"] == 4
    with store.transaction(c.project) as state:
        photos = state["photos"]
        for index in (0, 2, 5):
            original = photos[c.ids[index]]
            copy = dict(original, file=f"copy{index}.png")
            store.photo_path(c.project, copy).write_bytes(store.photo_path(c.project, original).read_bytes())
            photos[store.new_photo_id()] = copy
        photos[c.ids[6]]["pixelSha256"] = photos[c.ids[7]]["pixelSha256"] = "same"
    preview = c.read()
    assert (preview["defects"], preview["good"]) == (2, 1)
    assert preview["excluded"]["learned"] == 6
    assert preview["excluded"]["duplicate"] == 2


def test_changed_truth_reuses_pixels_without_a_pass_or_a_designation_change(case):
    c = case

    def safety():
        state = store.snapshot_state(c.project)
        facts = designation.stored_pass_facts(c.project, state, MODELS[0])
        return state["jobs"], facts, designation.model_criterion(c.project, state, MODELS[0], facts)

    before = safety()
    first = run(c)
    assert safety() == before
    assert len(c.calls) == 8
    assert first["counts"][MODELS[0]]["missed"] == 2
    assert first["counts"][MODELS[1]]["rejected"] == 2
    assert "95%" in first["counts"][MODELS[1]]["bound"]
    assert [d["defect"] for d in first["differences"]] == [True, True, False, False]
    with store.transaction(c.project) as state:
        photo = state["photos"][c.ids[6]]
        old = store.photo_path(c.project, photo)
        photo.update(label="NG", storageFolder=store.photo_folder(state["photos"][c.ids[2]]))
        old.rename(store.photo_path(c.project, photo))
    assert c.read()["stale"] and c.read()["result"] is None
    assert run(c)["counts"][MODELS[0]]["missed"] == 3
    assert len(c.calls) == 8


@pytest.mark.parametrize("what", ["deleted", "exchanged", "criterion", "region", "model", "calibration"])
def test_changed_basis_never_returns_old_numbers(case, what):
    c = case
    assert run(c)
    path = store.photo_path(c.project, c.photos[c.ids[2]])
    if what == "deleted":
        path.unlink()
    elif what == "exchanged":
        path.write_bytes(store.photo_path(c.project, c.photos[c.ids[0]]).read_bytes())
    elif what == "model":
        (Path(c.project["models_dir"]) / MODELS[1] / "classifier.onnx").write_bytes(b"another graph")
    else:
        with store.transaction(c.project) as state:
            if what == "region":
                state[inspection_region.KEY] = inspection_region.empty(2)
            elif what == "criterion":
                state["review_threshold"] = .92
            else:
                state["calibrations"] = {MODELS[0]: dict(rejectCutoff=.91)}
    now = c.read()
    assert now["stale"] and now["result"] is None
    if what in ("deleted", "exchanged"):
        assert now["excluded"]["unavailable"] == 1 and now["defects"] == 1


def test_unreadable_or_absent_record_never_means_untrained(case, monkeypatch):
    c = case
    with monkeypatch.context() as patch:
        def locked(*args):
            raise PermissionError()
        patch.setattr(model_manifests, "read", locked)
        r = c.preview()
        assert r.status_code == 503 and "good" not in r.json()
    with store.transaction(c.project) as state:
        state["jobs"][MODELS[0]].pop("manifestDigest")
    r = c.preview()
    assert r.status_code == 409 and r.json()["code"] == "unseen_no_record"


def test_only_one_job_and_stop_during_prediction(case, monkeypatch):
    c = case
    entered, leave = Event(), Event()

    def held(*args, **kwargs):
        entered.set()
        assert leave.wait(30)
        return c.predict(*args, **kwargs)
    monkeypatch.setattr(routes, "_predict", held)
    try:
        first = c.start()
        assert first.status_code == 202 and entered.wait(10)
        second = c.start()
        assert second.status_code == 409 and second.json()["code"] == "unseen_busy"
        c.api.post(c.base + "/stop", json=dict(models=MODELS, revision=c.read()["revision"])).raise_for_status()
    finally:
        leave.set()
    assert c.finish(first)["code"] == "unseen_stopped"
    assert len(c.calls) == 1 and c.read()["result"] is None
    assert run(c)


def test_unconfirmed_unknown_and_empty(case):
    c = case
    with store.transaction(c.project) as state:
        photos = state["photos"]
        photos[c.ids[2]]["label"] = None
        photos[c.ids[3]]["label"] = "새 이름표"
        del photos[c.ids[6]], photos[c.ids[7]]
    now = c.read()
    assert now["good"] == now["defects"] == 0
    assert now["excluded"]["unlabelled"] == now["excluded"]["ambiguous"] == 1
    assert c.finish(c.start())["code"] == "unseen_changed"
    assert not c.calls


@pytest.mark.parametrize("task", ["anomaly", "classification"])
def test_stored_counts_and_operating_criterion_survive_comparison(two, monkeypatch, task):
    api, base, project = two(task, with_test=task == "anomaly")
    models = [WHOLE, HARMED]
    url = base + "/models/unseen"
    monkeypatch.setattr(unseen.inspection, "open_runtime", lambda *a: Runtime())
    monkeypatch.setattr(routes, "_predict", lambda *a, **kw: dict(
        prediction="NG", confidence=.96, score=.96, verdict="NG" if a[2] == WHOLE else "REVIEW"))

    def safety():
        state = store.snapshot_state(project)
        facts = designation.stored_pass_facts(project, state, WHOLE)
        assert facts
        return facts, designation.model_criterion(project, state, WHOLE, facts)

    def read():
        return api.get(url, params=dict(first=HARMED, second=WHOLE)).raise_for_status().json()

    before, preview = safety(), read()
    assert preview["defects"] and preview["good"]
    started = api.post(url, json=dict(models=models, revision=preview["revision"])).raise_for_status()
    if started.status_code == 202:
        job = wait(api, project["id"], started.json()["id"])
        assert job["state"] == "done", job
    result = read()["result"]
    assert result["counts"][HARMED]["review"] == preview["defects"] + preview["good"]
    assert result["counts"][WHOLE]["rejected"] == preview["good"]
    assert safety() == before
