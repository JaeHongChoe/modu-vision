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
    monkeypatch.setattr(routes, "_model", lambda *a, **kwargs: {})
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
    assert len(c.calls) == 8  # the completed photo survived the stop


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


def test_parts_share_exposure_but_unseen_views_both_count(case):
    c = case
    with store.transaction(c.project) as state:
        photos = state["photos"]
        # The original training view is gone, only the model's frozen record knows its part.
        photo = photos.pop(c.ids[0])
        photos[c.ids[2]]["groupKey"] = "used"
        photos[c.ids[6]]["groupKey"] = photos[c.ids[7]]["groupKey"] = "new"
        frozen = dict(state, photos={c.ids[0]: dict(photo, groupKey="used", split="train"),
                                     c.ids[4]: dict(photos[c.ids[4]], split="val")})
        state["jobs"][MODELS[0]]["manifestDigest"] = model_manifests.freeze(c.project, frozen, {})
    assert c.read()["defects"] == 1
    assert c.read()["good"] == 2
    assert c.read()["excluded"]["duplicate"] == 0


def continued(c, parent):
    with store.transaction(c.project) as state:
        current = model_manifests.read(c.project, state["jobs"][MODELS[1]]["manifestDigest"])["state"]
        assert current["photos"][c.ids[2]]["split"] == "test"
        options = dict(config_overrides=dict(advanced=dict(warmStart=parent)))
        state["jobs"][MODELS[1]]["manifestDigest"] = model_manifests.freeze(c.project, current, options)


def test_parent_training_view_now_in_test_and_another_view_of_parent_part(case):
    c = case
    parent = "job_" + "c"*32
    with store.transaction(c.project) as state:
        photos = state["photos"]
        photos[c.ids[6]]["groupKey"] = "parent"
        frozen = dict(state, photos={c.ids[2]: dict(photos[c.ids[2]], split="train", groupKey="parent")})
        digest = model_manifests.freeze(c.project, frozen, {})
        store.add_job(state, parent, "training", last_state="done", manifestDigest=digest)
    continued(c, parent)
    assert c.read()["excluded"]["learned"] == 6
    assert (c.read()["good"], c.read()["defects"]) == (1, 1)


def test_missing_parent_record_refuses_numbers(case):
    c = case
    continued(c, "job_" + "d"*32)
    response = c.preview()
    assert response.status_code == 409 and response.json()["code"] == "unseen_no_record"
    assert "good" not in response.json()


def test_old_warm_start_and_field_bundle(case, monkeypatch):
    c = case
    original = model_manifests.read
    bundle = dict(hashes=[c.photos[c.ids[2]]["sha256"]], groups=["alias"])
    with store.transaction(c.project) as state:
        state["photos"][c.ids[3]]["partId"] = "alias"
    monkeypatch.setattr(model_manifests, "read", lambda *a: dict(original(*a), priorFieldEvidence=[bundle]))
    assert c.read()["defects"] == 0 and c.read()["good"] == 2
    options = dict(config_overrides=dict(advanced=dict(warmStart="job_parent")))
    monkeypatch.setattr(model_manifests, "read", lambda *a: dict(original(*a), options=options))
    assert c.preview().json()["code"] == "unseen_no_record"


def test_preview_only_stats_and_job_proves_even_cached_answers(case, monkeypatch):
    c = case
    root = store.photos_dir(c.project)
    original = Path.open

    def no_original(path, *args, **kwargs):
        assert not path.is_relative_to(root), path
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", no_original)
        preview = c.read()
        assert preview["good"] == preview["defects"] == 2
    assert run(c)
    store.photo_path(c.project, c.photos[c.ids[2]]).unlink()
    store.photo_path(c.project, c.photos[c.ids[7]]).write_bytes(b"changed")
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", no_original)
        assert c.read()["stale"] and not c.read()["result"]
    response = c.api.post(c.base, json=dict(models=MODELS, revision=preview["revision"]))
    assert c.finish(response)["state"] == "done"
    now = c.read()
    assert now["good"] == now["defects"] == 1 and now["excluded"]["unavailable"] == 2
    assert now["result"]["counts"][MODELS[0]]["missed"] == 1
    assert now["result"]["counts"][MODELS[1]]["rejected"] == 1
    assert len(c.calls) == 8


def test_job_detects_a_replacement_without_a_previous_stamp(case):
    c = case
    store.photo_path(c.project, c.photos[c.ids[2]]).write_bytes(b"other bytes")
    assert c.read()["defects"] == 2
    assert len(run(c)["differences"]) == 3
    assert c.read()["defects"] == 1 and c.read()["excluded"]["unavailable"] == 1
    assert len(c.calls) == 6


@pytest.mark.parametrize("field", ["reason", "processingError"])
def test_one_failed_prediction_removes_the_photo_from_both_columns(case, monkeypatch, field):
    c = case
    bad = c.photos[c.ids[2]]

    def predict(request, project, mid, data, name, **kwargs):
        if mid == MODELS[1] and data == store.photo_path(c.project, bad).read_bytes():
            return {field: "processing_failed", "verdict": "REVIEW"}
        return dict(prediction="OK", confidence=.9, verdict="REVIEW" if mid == MODELS[0] else "OK")
    monkeypatch.setattr(routes, "_predict", predict)
    result = run(c)
    assert result["counts"][MODELS[0]]["review"] == 3
    assert result["counts"][MODELS[1]]["missed"] == 1
    assert len(result["differences"]) == 3
    assert c.read()["processingFailed"] == [bad.get("name") or bad["file"]]
    assert c.read()["excluded"]["processing_failed"] == 1
    assert c.read()["defects"] == 1


@pytest.mark.parametrize("reason", ["model_not_ready", "model_evidence_unavailable"])
def test_model_failure_is_not_a_skipped_picture(case, monkeypatch, reason):
    c = case
    monkeypatch.setattr(routes, "_predict", lambda *a, **kw: dict(
        verdict="REVIEW", reason=reason, processingError="processing_failed"))
    assert c.finish(c.start())["code"] == "unseen_unscored"
    assert c.read()["result"] is None


def test_lost_first_copy_does_not_cancel_the_job(case):
    c = case
    with store.transaction(c.project) as state:
        original = state["photos"][c.ids[2]]
        copy = dict(original, file="new-copy.png", added_at=original["added_at"] + 1)
        path = store.photo_path(c.project, original)
        store.photo_path(c.project, copy).write_bytes(path.read_bytes())
        other = store.new_photo_id()
        state["photos"][other] = copy
    preview = c.read()
    path.unlink()
    response = c.api.post(c.base, json=dict(models=MODELS, revision=preview["revision"]))
    assert c.finish(response)["state"] == "done"
    now = c.read()
    assert now["defects"] == 2 and now["excluded"]["unavailable"] == 1
    assert other in {row["photoId"] for row in now["result"]["differences"]}


def test_broken_runtime_is_not_counted_as_individual_processing_failures(case, monkeypatch):
    c = case

    class Broken(Runtime):
        def load_files(self, files):
            self.session = unseen.model_files.failed(PermissionError())

    monkeypatch.setattr(unseen.inspection, "open_runtime", lambda *a: Broken())
    assert c.finish(c.start())["state"] == "failed"
    assert not c.calls and c.read()["result"] is None


def test_a_job_that_fails_before_it_compares_leaves_the_project_free(case, monkeypatch):
    c = case
    body = dict(models=MODELS, revision=c.read()["revision"])

    def full(*args):
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(unseen.evaluation_jobs.model_manifests, "pin", full)
        response = c.api.post(c.base, json=body)
        # The request met the failure itself, or its receipt tells it.
        assert response.status_code == 507 or c.finish(response)["state"] == "failed"
    assert not c.calls
    assert run(c)


def test_late_stop_does_not_stop_a_repeat_with_the_same_photos(case, monkeypatch):
    c = case
    entered, leave = Event(), Event()
    def wait_for_stop(request, project, body, stop):
        entered.set()
        assert leave.wait(30)
        unseen.check_stop(stop)
        return dict(revision=body.revision)
    monkeypatch.setattr(unseen, "evaluate", wait_for_stop)
    first = dict(models=MODELS, revision=c.read()["revision"], runId="first")
    for body in (first, dict(first, runId="next")):
        entered.clear()
        leave.clear()
        job = c.api.post(c.base, json=body)
        try:
            assert job.status_code == 202 and entered.wait(10)
            if body != first:
                assert c.api.post(c.base + "/stop", json=first).status_code == 409
                assert not unseen._running[c.project["project_dir"]][1].is_set()
            c.api.post(c.base + "/stop", json=body).raise_for_status()
        finally:
            leave.set()
        assert c.finish(job)["code"] == "unseen_stopped"
