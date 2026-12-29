import pytest

from backend.api.v2 import model_manifests as manifests
from backend.api.v2 import store
from backend.tests.stored_answers import classified, reevaluated


def test_input_changes_separate_repartitioned_photos_from_changed_labels(tmp_path):
    project = {"project_dir": str(tmp_path), "task": "anomaly"}
    store.init_project(project)
    photos = {}
    for pid in ("changed", "unchanged", "removed", "split"):
        data = pid.encode()
        photo = dict(file=pid, sha256=manifests.digest_bytes(data), label="good", split="train")
        path = store.photo_path(project, photo)
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        photos[pid] = photo
    digest = manifests.freeze(project, {"photos": photos}, {})
    photos["added"] = photos.pop("removed")
    photos["split"]["split"] = "test"
    photos["split"]["inputIssue"] = "older_input"
    photos["changed"].update(split="val", label="defect")
    state = {"photos": photos, "jobs": {"model": {"manifestDigest": digest}}}
    row, = manifests.changes(project, state, "model")
    assert row["count"] == 4
    assert row["added"] == ["added"] and row["removed"] == ["removed"]
    assert row["edited"] == ["changed", "split"]
    assert row["splitOnlyCount"] == 1
    assert manifests.read(project, digest)["state"]["photos"]["split"]["split"] == "train"


def test_detection_evidence_keeps_original_boxes_and_an_explicit_empty_truth(tmp_path):
    project = {"project_dir": str(tmp_path), "task": "detection"}
    store.init_project(project)
    box = dict(id="a", cls="점", x=3, y=8, w=4, h=9, rotated={"angle": 0})
    photos = {}
    for pid in ("present", "empty"):
        data = pid.encode()
        photo = dict(file=pid, sha256=manifests.digest_bytes(data), split="val",
                     boxes=[dict(box, internal=True)] if pid == "present" else [])
        path = store.photo_path(project, photo)
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        photos[pid] = photo
    digest = manifests.freeze(project, {"photos": photos}, {})
    photos["empty"]["boxes"].append(box)
    photos["present"]["boxes"].clear()
    result = {"mistakes": [{"photoId": pid} for pid in ("present", "empty", "missing")]}
    rows = manifests.evaluation_labels(project, digest, result)["mistakes"]
    assert [row["truthBoxes"] for row in rows] == [[box], [], None]
    assert "truthBoxes" not in result["mistakes"][0]


def test_interrupted_migration_then_relabel_replace_delete(tmp_path):
    project = {"project_dir": str(tmp_path), "task": "classification"}
    store.init_project(project)
    photos = {}
    for name in ("a", "b"):
        data = name.encode()
        photo = dict(file=name, label="OK", sha256=manifests.digest_bytes(data), split="train")
        path = store.photo_path(project, photo)
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        photos[name] = photo
    state = dict(photos=photos, jobs={})
    first = manifests.preserve(project, photos["a"])
    inode = first.stat().st_ino
    digest = manifests.freeze(project, state, {"epochs": 3})
    assert manifests.freeze(project, state, {"epochs": 3}) == digest
    source = manifests.directory(project, digest) / "photos" / "OK"
    assert (source / "a").stat().st_ino == inode
    store.photo_path(project, photos["a"]).write_bytes(b"replacement")
    from backend.api.v2 import moves
    with moves.journaled(project):
        store.move_photo(project, state, "b", "NG")
    with moves.journaled(project):
        store.delete_photo(project, state, "b")
    assert (source / "a").read_bytes() == b"a"
    assert (source / "b").read_bytes() == b"b"
    assert manifests.read(project, digest)["state"]["photos"]["b"]["label"] == "OK"


def test_resume_after_partial_legacy_catalogue_migration(tmp_path, monkeypatch):
    import json

    project = {"project_dir": str(tmp_path), "task": "classification"}
    store.init_project(project)
    legacy = store._empty_state()
    for i in range(3):
        body = bytes([i])
        p = dict(file=f"{i}.png", name=f"{i}.png", label="OK", added_at=i, sha256=manifests.digest_bytes(body), split="val")
        path = store.photo_path(project, p)
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(body)
        legacy["photos"][str(i)] = p
    store.state_file(project).write_text(json.dumps(legacy), encoding="utf-8")
    state = store.read_state(project)
    assert state["photos"] == legacy["photos"]
    original = manifests.preserve
    def interrupt(project, photo):
        if photo["file"] == "1.png":
            raise InterruptedError
        return original(project, photo)
    with monkeypatch.context() as patch:
        patch.setattr(manifests, "preserve", interrupt)
        with pytest.raises(InterruptedError):
            manifests.freeze(project, state, {})
    assert not list((store.v2_dir(project) / "manifests").iterdir())
    first = manifests.object_path(project, state["photos"]["0"]["sha256"])
    inode = first.stat().st_ino
    digest = manifests.freeze(project, state, {})
    assert first.stat().st_ino == inode
    assert manifests.read(project, digest)["state"]["photos"] == legacy["photos"]


def test_twenty_team_sessions_save_during_training(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from fastapi.testclient import TestClient
    from backend.team_server import make_app
    from backend.tests.test_team_server import ORIGIN, PASSWORD, login
    from backend.tests.test_api_v2 import create, imported, photos, wait

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    app = make_app(tmp_path, dist, ORIGIN)
    app.state.core.state.v2_training_profile = "smoke"
    app.state.accounts.bootstrap("admin", PASSWORD)
    with TestClient(app, base_url=ORIGIN) as admin:
        admin.headers.update(login(admin, "admin"))
        pid = create(admin)
        base = f"/api/v2/projects/{pid}"
        imported(admin, pid, per_label=12)
        sample = photos(admin, pid)["items"][:20]
        sessions = []
        for i in range(20):
            name = f"labeller-{i}"
            user = app.state.accounts.create_user(name, PASSWORD)
            assert admin.put(base + "/access/assignment", json={"userId": user["id"], "role": "labeller"}).is_success
            client = TestClient(app, base_url=ORIGIN)
            client.headers.update(login(client, name))
            sessions.append((name, client))
        job = admin.post(base + "/training", json={"speed": "precise"}).json()["id"]
        try:
            refused = admin.patch(base + "/photos/" + sample[0]["id"],
                                  json={"label": "new-class", "revision": sample[0]["revision"]})
            assert refused.status_code == 409 and refused.json()["code"] == "training_running"
            def edit(i):
                name, client = sessions[i]
                photo = sample[i]
                response = client.patch(base + "/photos/" + photo["id"],
                                        json={"label": "OK" if photo["label"] == "NG" else "NG",
                                              "revision": photo["revision"]})
                assert response.is_success, response.text
                assert response.json()["photo"]["reviewedBy"] == name
                assert any(change["modelId"] == job and change["running"] for change in response.json()["inputChanges"])
            with ThreadPoolExecutor(max_workers=20) as pool:
                list(pool.map(edit, range(20)))
            delta, = admin.get(base).json()["inputChanges"]
            assert set(delta["edited"]) == {photo["id"] for photo in sample}
        finally:
            admin.post(base + f"/jobs/{job}/cancel")
            wait(admin, pid, job)
            for _, client in sessions:
                client.close()


def test_separate_scores_for_same_test_photos_with_different_labels(tmp_path, monkeypatch):
    from backend.api.v2 import routes, training_options

    project = {"project_dir": str(tmp_path), "task": "classification"}
    store.init_project(project)
    photo = dict(file="sample.png", name="sample.png", added_at=1, label="OK",
                 sha256=manifests.digest_bytes(b"same bytes"), split="test")
    path = store.photo_path(project, photo)
    path.parent.mkdir()
    path.write_bytes(b"same bytes")
    from backend.api.v2 import moves
    with moves.journaled(project), store.transaction(project) as state:
        state["photos"]["sample"] = photo
        for model, label in (("one", "OK"), ("two", "NG")):
            store.move_photo(project, state, "sample", label)
            digest = manifests.freeze(project, state, {})
            store.add_job(state, model, "training", manifestDigest=digest)
    monkeypatch.setattr(routes, "_model", lambda *args: None)
    def score(request, project, models, split, state, **kwargs):
        label = state["photos"]["sample"]["label"]
        return dict(split=split, splitDigest="d", models=[dict(modelId=models[0], correct=int(label == "OK"))])
    monkeypatch.setattr(training_options, "_score", score)
    first = training_options.compare(None, project, ["one", "two"])
    assert first["comparability"] == "same_photos"
    assert first["differentLabelPhotos"] == 1 and not first["rankingAllowed"] and first["canReevaluate"]
    assert [row["correct"] for row in first["models"]] == [1, 0]
    from backend.api.v2 import moves
    with moves.journaled(project), store.transaction(project) as state:
        store.delete_photo(project, state, "sample")
    monkeypatch.setattr(training_options, "_score", lambda *a, **kw: pytest.fail("unexpected scoring"))
    assert training_options.compare(None, project, ["one", "two"]) == first


def test_training_finishes_on_original_test_photos_after_live_edits(tmp_path):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.tests.test_api_v2 import create, imported, photos, png, wait

    app = create_app(project_dir=str(tmp_path / "projects"))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "smoke"
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api)
        imported(api, pid, per_label=20)
        base = f"/api/v2/projects/{pid}"
        previous = api.post(base + "/training", json={}).json()["id"]
        assert wait(api, pid, previous)["state"] == "done"
        previous_results = api.get(base + f"/models/{previous}/results").json()
        started = api.post(base + "/training", json={})
        assert started.status_code == 202, started.text
        model = started.json()["id"]
        held = [p for p in photos(api, pid)["items"] if p["split"] == "test"]
        edit, replace, drop = held[:3]
        response = api.patch(base + "/photos/" + edit["id"],
                             json={"label": "OK" if edit["label"] == "NG" else "NG", "revision": edit["revision"]})
        assert any(row["running"] and row["modelId"] == model for row in response.json()["inputChanges"])
        context = {"project_dir": str(next((tmp_path / "projects").glob("*-" + pid))), "task": "classification"}
        current = store.read_state(context)["photos"][replace["id"]]
        original_url = base + "/photos/" + replace["id"] + "/original"
        original = api.get(original_url)
        assert original.is_success
        store.photo_path(context, current).write_bytes(png(dot=2048))
        assert api.get(original_url).content == original.content
        assert api.post(base + "/photos/reindex").status_code == 200
        assert api.delete(base + "/photos/" + drop["id"]).status_code == 200
        assert wait(api, pid, model)["state"] == "done"
        view = api.get(base).json()
        assert view["activeModelId"] is None
        assert view["latestModelId"] == model
        change, = view["inputChanges"]
        assert change["modelId"] == model and change["active"] and change["count"] > 0
        models = api.get(base + "/models").json()["items"]
        assert next(row for row in models if row["id"] == model)["canReevaluate"] is True
        url = base + f"/models/{model}"
        result = api.get(url + "/results").json()
        assert result["total"] == len(held) and result["split"] == "test"
        earlier = api.get(base + f"/models/{previous}/results").raise_for_status().json()
        # Reindexing the replacement removed its old photo ID, and one more was deleted.
        for key in ("evaluationOrientation", "evaluationRequired"):
            notice = earlier.pop(key)
            assert notice["change"] == "gone" and notice["photos"] == 2
        assert earlier == previous_results
        compared = api.post(base + "/models/compare", json={"models": [previous, model]}).json()
        assert compared["rankingAllowed"] and compared["total"] == len(held)
        saved = api.post(url + "/evaluations")
        assert saved.status_code == 201, saved.text
        assert saved.json()["exclusions"] == {replace["id"]: "replaced", drop["id"]: "removed"}
        assert saved.json()["excludedPhotos"] == [
            {"id": photo["id"], "name": photo["name"]}
            for photo in sorted((replace, drop), key=lambda photo: photo["id"])
        ]
        assert saved.json()["partial"] and not saved.json()["rankingAllowed"]
        assert api.get(url + "/results").json() == result


def test_evaluating_again_makes_no_reference_for_the_drift_watch_and_a_new_training_does(tmp_path):
    """What the drift manual says where nothing can be compared: photos added later are in no evaluation of a model that
    was trained before, whichever version computed it, and the reference reads its first one."""
    from fastapi.testclient import TestClient
    from backend.api.v2 import drift_watch as watch
    from backend.main import create_app
    from backend.tests.test_api_v2 import create, imported, wait

    app = create_app(project_dir=str(tmp_path / "projects"))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "smoke"
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api)
        imported(api, pid, per_label=20)
        base = f"/api/v2/projects/{pid}"
        project = {"project_dir": str(next((tmp_path / "projects").glob("*-" + pid))), "task": "classification"}

        def trained():
            model = api.post(base + "/training", json={}).json()["id"]
            assert wait(api, pid, model)["state"] == "done"
            with store.transaction(project) as state:
                state["activeModelId"] = model
            return model

        def reference(model):
            api.post(base + "/drift/watch/reference").raise_for_status()
            state = store.read_state(project)
            assert state[watch.REFERENCE]["modelId"] == model
            return state[watch.REFERENCE], watch.unwatched(state, model, watch.ANY_INPUT)

        model = trained()
        with store.edit_job(project, model) as entry:
            entry.pop("driftBaseline")          # an earlier version kept no figures of the training photos
        before, hold = reference(model)
        assert before["goodPhotos"] < watch.MIN_REFERENCE and hold == watch.NO_REFERENCE
        imported(api, pid, labels=("OK",), per_label=60, root="more", offset=100)
        again = api.post(base + f"/models/{model}/evaluations")
        assert again.status_code == 201, again.text
        assert again.json()["originalTotal"] == before["evaluationPhotos"]
        after, hold = reference(model)
        assert dict(after, builtAt=None) == dict(before, builtAt=None) and hold == watch.NO_REFERENCE
        built, hold = reference(trained())
        assert built["inputSource"] == "training" and hold != watch.NO_REFERENCE


def test_background_transfer_restarts_at_checkpoint_and_continues_after_bad_photo(tmp_path, monkeypatch):
    from backend.api.v2 import original_transfer as transfer
    project = dict(project_dir=str(tmp_path),task="classification")
    store.init_project(project)
    transfer.marker(project).unlink()
    state = store.read_state(project)
    for i in range(5):
        data = bytes([i])
        p = dict(file=f"{i}.png",name=f"{i}.png",label=None,added_at=i,sha256=manifests.digest_bytes(data))
        store.photo_path(project,p).write_bytes(data if i != 2 else b"changed")
        state["photos"][str(i)] = p
    bad_existing = manifests.object_path(project, state["photos"]["4"]["sha256"])
    bad_existing.parent.mkdir(parents=True, exist_ok=True)
    bad_existing.write_bytes(b"damaged original")
    store.write_state(project,state)
    monkeypatch.setattr(transfer,"BATCH",1)
    assert transfer.batch(project)
    assert transfer.progress(project)["checked"] == 1
    original = manifests.object_path(project,state["photos"]["0"]["sha256"])
    ino = original.stat().st_ino
    transfer.start(project).join(20)
    assert transfer.progress(project) == dict(state="partial",checked=5,total=5,failures={"2":"photo_integrity","4":"photo_integrity"},estimatedSeconds=0)
    assert original.stat().st_ino == ino
    assert manifests.object_path(project,state["photos"]["3"]["sha256"]).read_bytes() == b"\x03"


@pytest.mark.parametrize("kind", ["comparison", "reevaluation"])
def test_slow_evaluation_returns_scoped_pollable_job(tmp_path, monkeypatch, kind):
    import threading
    from fastapi.testclient import TestClient
    from backend.api.v2 import evaluation_jobs, routes, training_options
    from backend.main import create_app
    from backend.tests.test_api_v2 import create, wait

    app = create_app(project_dir=str(tmp_path / "projects"))
    entered, release = threading.Event(), threading.Event()

    def evaluate(*args):
        entered.set()
        assert release.wait(5)
        return {"testResult": kind}

    monkeypatch.setattr(evaluation_jobs, "WAIT_SECONDS", .05)
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api)
        base = f"/api/v2/projects/{pid}"
        other = create(api)
        assert api.get(base).json()["supportsEvaluationPolling"]
        if kind == "comparison":
            monkeypatch.setattr(training_options, "compare", evaluate)
            response = api.post(base+"/models/compare", json={"models":["one","two"]})
        else:
            monkeypatch.setattr(routes, "_reevaluate", evaluate)
            response = api.post(base+"/models/one/evaluations")
        try:
            assert entered.is_set() and response.status_code == 202
            jid = response.json()["id"]
            assert api.get(base+"/jobs/"+jid).json()["state"] == "running"
            assert api.get(f"/api/v2/projects/{other}/jobs/{jid}").status_code == 404
        finally:
            release.set()
        assert wait(api,pid,jid)["result"] == {"testResult":kind}


def test_killed_transfer_discards_partial_copy_and_resumes(tmp_path):
    import os
    import signal
    import subprocess
    import sys
    import textwrap

    from backend.api.v2 import original_transfer as transfer

    if os.name != "posix":
        pytest.skip("SIGKILL requires POSIX")
    project = dict(project_dir=str(tmp_path), task="classification")
    store.init_project(project)
    transfer.marker(project).unlink()
    with store.transaction(project) as state:
        for index in range(transfer.BATCH + 2):
            data = bytes([index])
            photo = dict(file=f"{index}.png", label=None, added_at=index,
                         sha256=manifests.digest_bytes(data))
            state["photos"][f"{index:03}"] = photo
            store.photo_path(project, photo).write_bytes(data)
    child = textwrap.dedent("""
        import os, signal, sys
        from backend.api.v2 import original_transfer as transfer
        project = {"project_dir":sys.argv[1],"task":"classification"}
        assert transfer.batch(project)
        def kill_during_copy(fd):
            os.kill(os.getpid(),signal.SIGKILL)
        transfer.os.fsync = kill_during_copy
        transfer.batch(project)
    """)
    result = subprocess.run([sys.executable, "-c", child, str(tmp_path)], timeout=60)
    assert result.returncode == -signal.SIGKILL
    assert transfer.progress(project)["checked"] == transfer.BATCH
    root = store.v2_dir(project)
    assert list(root.glob(".original-transfer-*"))
    first = manifests.object_path(project, state["photos"]["000"]["sha256"])
    inode = first.stat().st_ino
    transfer.start(project).join(30)
    assert transfer.progress(project)["state"] == "done"
    assert not list(root.glob(".original-transfer-*"))
    assert first.stat().st_ino == inode
    for photo in state["photos"].values():
        assert store.sha256_file(manifests.object_path(project,photo["sha256"])) == photo["sha256"]


def test_training_pins_deleted_photo_while_legacy_transfer_is_paused(tmp_path, monkeypatch):
    import threading
    from fastapi.testclient import TestClient
    from backend.api.v2 import original_transfer as transfer
    from backend.main import create_app
    from backend.tests.test_api_v2 import create, imported, wait

    app = create_app(project_dir=str(tmp_path / "projects"))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "smoke"
    entered, resume = threading.Event(), threading.Event()
    copy = transfer.copy_verified

    def paused(source):
        entered.set()
        assert resume.wait(15)
        return copy(source)

    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api)
        imported(api, pid, per_label=12)
        project = dict(project_dir=str(next((tmp_path / "projects").glob("*-" + pid))), task="classification")
        state = store.read_state(project)
        photo_id = max(state["photos"])  # The last photo has no open descriptor in the first batch.
        photo = state["photos"][photo_id]
        for path in (store.v2_dir(project) / "originals").glob("*/*"):
            path.unlink()
        transfer.marker(project).unlink()
        monkeypatch.setattr(transfer, "copy_verified", paused)
        base = f"/api/v2/projects/{pid}"
        try:
            headers = {"Idempotency-Key": "paused-transfer"}
            accepted = api.post(base + "/training", json={}, headers=headers)
            assert accepted.status_code == 202 and accepted.json()["inputReference"]
            job = accepted.json()["id"]
            assert entered.wait(5)
            assert api.delete(base + "/photos/" + photo_id).is_success
            assert not store.photo_path(project, photo).exists()
        finally:
            resume.set()
        assert wait(api, pid, job)["state"] == "done"
        replay = api.post(base + "/training", json={}, headers=headers)
        assert replay.status_code == 202
        assert replay.json()["id"] == job and replay.json()["inputReference"] == accepted.json()["inputReference"]
        frozen = manifests.model_state(project, job)["photos"]
        assert frozen[photo_id]["sha256"] == photo["sha256"]
        assert store.sha256_file(manifests.object_path(project, photo["sha256"])) == photo["sha256"]
        assert photo_id not in store.read_state(project)["photos"]


def test_evaluation_wait_includes_worker_queue(tmp_path, monkeypatch):
    import json
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from backend.api.v2 import evaluation_jobs

    project = dict(id="project", project_dir=str(tmp_path), task="classification")
    store.init_project(project)
    release = threading.Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        monkeypatch.setattr(evaluation_jobs, "_workers", pool)
        monkeypatch.setattr(evaluation_jobs, "WAIT_SECONDS", 0.025)
        try:
            first = evaluation_jobs.run(project, "comparison", release.wait, 10)
            second = evaluation_jobs.run(project, "reevaluation", lambda: {"score": 1})
            assert first.status_code == second.status_code == 202
            jid = json.loads(second.body)["id"]
            assert evaluation_jobs.status(project, jid)["stage"] == "waiting"
        finally:
            release.set()
    assert evaluation_jobs.status(project, jid)["result"] == {"score": 1}


def test_comparison_requires_matching_good_roles_and_uses_first_truth(tmp_path, monkeypatch):
    from backend.api.v2 import routes, training_options

    project = {"project_dir": str(tmp_path), "task": "classification"}
    store.init_project(project)
    photo = dict(file="part.png", name="part.png", added_at=1, label="원형",
                 sha256=manifests.digest_bytes(b"part"), split="test")
    path = store.photo_path(project, photo)
    path.parent.mkdir()
    path.write_bytes(b"part")
    with store.transaction(project) as state:
        state.update(photos={"a": photo}, labels=["원형", "사각형"])
        for model, normal in (("one", "원형"), ("two", "사각형")):
            store.set_normal_label(state, normal)
            store.add_job(state, model, "training", manifestDigest=manifests.freeze(project, state, {}))
    monkeypatch.setattr(routes, "_model", lambda *args: None)
    monkeypatch.setattr(training_options, "_score", lambda *a, **kw: dict(models=[dict(total=1)]))
    comparison = training_options.compare(None, project, ["one", "two"])
    assert not comparison["rankingAllowed"]
    assert comparison["differentLabelPhotos"] == 1
    assert comparison["photos"][0]["defective"] is False


def test_comparison_separates_good_predictions_from_passes_in_saved_calls(tmp_path, monkeypatch):
    from backend.api.v2 import routes, training_options
    from backend.api.v2.response_models import ComparedModel

    project = {"project_dir": str(tmp_path), "task": "classification"}
    store.init_project(project)
    photos = {}
    for pid, label in (("a", "불량"), ("b", "불량"), ("c", "양품"), ("d", "균열")):
        row = dict(file=pid, name=pid, added_at=1, label=label, split="test",
                   sha256=manifests.digest_bytes(pid.encode()))
        path = store.photo_path(project, row)
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(pid.encode())
        photos[pid] = row
    with store.transaction(project) as state:
        state.update(photos=photos, labels=["양품", "불량", "균열"])
        store.set_normal_label(state, "양품")
        state["normal_aliases"] = ["예전 양품"]
        frozen = manifests.freeze(project, state, {})
        for model in ("one", "two"):
            store.add_job(state, model, "training", manifestDigest=frozen)
        store.set_normal_label(state, "불량")

    monkeypatch.setattr(routes, "_model", lambda *a: None)

    def scores(request, project, models, *args, **kw):
        calls = [dict(photoId=pid, prediction=prediction, missed=False, modelVerdict="REVIEW")
                 for pid, prediction in (("d", "불량"), ("c", "양품"), ("b", "예전 양품"), ("a", "양품"))]
        if models == ["two"]:
            calls[-1].update(missed=True, modelVerdict="OK")
        return dict(split="test", splitDigest="d", models=[dict(modelId=models[0], photos=calls, total=4,
                                                                   missed=int(models == ["two"]), wrong=3)])

    monkeypatch.setattr(training_options, "_score", scores)
    first = training_options.compare(None, project, ["one", "two"])
    monkeypatch.setattr(training_options, "_score", lambda *a, **kw: pytest.fail("already scored"))
    repeated = training_options.compare(None, project, ["one", "two"])
    assert first == repeated
    for index, raw in enumerate(first["models"]):
        model = ComparedModel.model_validate(raw)
        assert model.missed == index and model.wrong == 3
        assert model.misclassifiedDefects == 2 and model.defects == 3
        assert [p.photoId for p in model.photos if p.misclassifiedDefect] == ["b", "a"]
        assert sum(p.missed for p in model.photos) == index
    with store.edit_job(project, "one") as entry:
        cache = next(iter(entry["comparisonScores"].values()))["models"][0]
        cache["photos"][0]["photoId"] = "b"
    incomplete = training_options.compare(None, project, ["one", "two"])["models"][0]
    assert incomplete.get("misclassifiedDefects") is None
    assert all(p.get("misclassifiedDefect") is None for p in incomplete["photos"])


def test_reevaluation_pins_current_role_with_the_corrected_answer(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from backend.api.v2 import moves, routes, training_options
    from backend.tests.model_fixture import write_model

    project = {"project_dir": str(tmp_path), "models_dir": str(tmp_path / "models"), "task": "classification"}
    store.init_project(project)
    write_model(tmp_path / "models" / "m", classes=["원형", "흠"])
    photo = dict(file="part.png", name="part.png", added_at=1, label="흠",
                 sha256=manifests.digest_bytes(b"part"), split="test")
    path = store.photo_path(project, photo)
    path.parent.mkdir()
    path.write_bytes(b"part")
    with store.transaction(project) as state:
        state.update(photos={"a": photo}, labels=["원형", "흠"], normal_label="원형")
        digest = manifests.freeze(project, state, {})
        store.add_job(state, "m", "training", manifestDigest=digest)
        state.update(normal_label="원판", normal_aliases=["원형"], labels=["원판", "흠"])
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: store.job_entry(project, "m"))
    monkeypatch.setattr(training_options, "_score", lambda *a, **kw: dict(models=[dict(total=1, missed=1)]))
    request = SimpleNamespace(headers={}, state=SimpleNamespace())
    result = routes._reevaluate(request, project, "m")
    frozen = manifests.read(project, result["manifestDigest"])["state"]
    assert store.normal_names(frozen) == ["원판", "원형"]
    assert store.all_labels(frozen) == ["원판", "흠"]
    assert store.normal_names(manifests.model_state(project, "m")) == ["원형"]

    with moves.journaled(project), store.transaction(project) as state:
        store.move_photo(project, state, "a", "원판")
    monkeypatch.setattr(training_options, "_score", lambda *a, **kw: dict(models=[dict(total=1, missed=0)]))
    all_good = routes._reevaluate(request, project, "m")
    assert all_good["metrics"]["missed"] is None and not all_good["rankingAllowed"]


def test_project_list_uses_pinned_roles_even_after_switch_from_sorting(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from backend.api.v2 import routes, training_options

    project = {"project_dir": str(tmp_path), "models_dir": str(tmp_path / "models"), "task": "classification"}
    store.init_project(project)
    model = "job_" + "a" * 32
    (tmp_path / "models" / model).mkdir(parents=True)
    saved = dict(classified(["원형", "흠"], [[1, 0], [2, 0]]), readUpright=True)
    with store.transaction(project) as state:
        state.update(labels=["원형", "흠"], normal_label=None, explicit_roles=True)
        digest = manifests.freeze(project, state, {})
        store.add_job(state, model, "training", manifestDigest=digest, last_state="done", evaluation=saved)
        store.set_normal_label(state, "원형")
    monkeypatch.setattr(routes, "_project", lambda _: project)
    listing = training_options.project_models("id", SimpleNamespace(headers={}))
    item, = listing["items"]
    metrics = item["metrics"]["test"]
    # Sorting had no good class. The size of the test remains, but the figures belong to that role.
    assert item["evaluationRequired"]["change"] == "good"
    assert metrics["correct"] is None and metrics["total"] == 3
    assert metrics.get("missed") is None
    assert store.job_entry(project, model)["evaluation"]["correct"] == 1


def test_reassessment_misses_are_paged_by_recorded_id_and_answer(tmp_path):
    from backend.api.v2 import routes
    from backend.api.v2.errors import ApiV2Error

    project = {"project_dir": str(tmp_path), "task": "classification"}
    store.init_project(project)
    photos = {}
    for name in ("a", "b", "c"):
        photo = dict(label="원형", name=name, file=name, split="test", sha256=manifests.digest_bytes(name.encode()))
        path = store.photo_path(project, photo)
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(name.encode())
        photos[name] = photo
    original = manifests.freeze(project, dict(photos=photos), {})
    corrected = {pid: dict(p, label="흠" if pid != "b" else "원형") for pid, p in photos.items()}
    revised = manifests.freeze(project, dict(photos=corrected, labels=["원형", "흠"], normal_label="원형"),
                               {"evaluationOf": original})
    calls = [dict(photoId=pid, prediction="원형", missed=pid != "b", modelVerdict="OK", verdict="REVIEW")
             for pid in ("c", "b", "a")]
    report = reevaluated(id="old", modelId="m", trainingManifestDigest=original, manifestDigest=revised,
                         metrics=dict(modelId="m", total=3, missed=2, photos=calls))
    current = dict(report, id="new", metrics=dict(modelId="m", total=3, missed=0, photos=[]))
    with store.transaction(project) as state:
        store.add_job(state, "m", "training", manifestDigest=original, evaluations=[report, current])
    # No live photos are left. A later evaluation, current labels and training labels must not replace the record.
    get = routes._missed_evaluation_photos
    page = get(project, "m", "old", 0, 1)
    assert page["total"] == 2 and len(page["items"]) == 1
    assert page["items"][0]["id"] == "c" and page["items"][0]["truth"] == ["흠"]
    assert page["items"][0]["verdict"] == "REVIEW" and page["items"][0]["modelVerdict"] == "OK"
    assert get(project, "m", "old", 1, 1)["items"][0]["id"] == "a"
    assert get(project, "m", "old", 2, 1)["items"] == []
    with pytest.raises(ApiV2Error) as missing:
        get(project, "m", "unknown", 0, 1)
    assert missing.value.status == 404
    for change in [dict(missed=3), dict(photos=[calls[0], calls[0], calls[1]]), dict(photos=None)]:
        with store.edit_job(project, "m") as entry:
            entry["evaluations"][0]["metrics"] = dict(report["metrics"], **change)
        with pytest.raises(ApiV2Error) as damaged:
            get(project, "m", "old", 0, 1)
        assert damaged.value.status == 409


def test_wrong_category_uses_the_labels_and_predictions_of_that_reassessment(tmp_path):
    from backend.api.v2 import routes
    from backend.api.v2.errors import ApiV2Error

    project = {"project_dir": str(tmp_path), "task": "classification"}
    store.init_project(project)
    photos = {}
    for name in ("one", "two", "three"):
        photo = dict(label="합격", name=name, file=name, split="test", sha256=manifests.digest_bytes(name.encode()))
        path = store.photo_path(project, photo)
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(name.encode())
        photos[name] = photo
    base = dict(photos=photos, labels=["합격", "REVIEW"], explicit_roles=True, normal_label=None)
    original = manifests.freeze(project, base, {})
    corrected = {pid: dict(p, label="합격" if pid == "two" else "REVIEW") for pid, p in photos.items()}
    later = manifests.freeze(project, dict(base, photos=corrected), {"evaluationOf": original})
    calls = [dict(photoId=pid, prediction="합격", missed=None) for pid in ("three", "two", "one")]
    metrics = dict(modelId="m", total=3, wrong=2, missed=None, photos=calls)
    record = reevaluated(id="snapshot", modelId="m", trainingManifestDigest=original, manifestDigest=later, metrics=metrics)
    with store.transaction(project) as state:
        store.add_job(state, "m", "training", manifestDigest=original, evaluations=[record])
        store.set_normal_label(state, "합격")
    get = routes._missed_evaluation_photos
    page = get(project, "m", "snapshot", 0, 1, metric="wrong")
    assert page["total"] == 2 and len(page["items"]) == 1
    photo = page["items"][0]
    assert photo["id"] == "three" and photo["truth"] == ["REVIEW"]
    assert photo["prediction"] == "합격" and photo["verdict"] is None and photo["defective"] is None
    assert get(project, "m", "snapshot", 1, 2, metric="wrong")["items"][0]["id"] == "one"
    assert get(project, "m", "snapshot", 2, 2, metric="wrong")["items"] == []
    with pytest.raises(ApiV2Error) as absent:
        get(project, "m", "snapshot", 0, 1)
    assert absent.value.status == 409
    for change in [dict(wrong=1), dict(photos=[calls[0], calls[0], calls[1]]),
                   dict(photos=[calls[0], calls[1], dict(calls[2], prediction=None)]), dict(failed=1)]:
        with store.edit_job(project, "m") as entry:
            entry["evaluations"][0]["metrics"] = dict(metrics, **change)
        with pytest.raises(ApiV2Error) as corrupt:
            get(project, "m", "snapshot", 0, 2, metric="wrong")
        assert corrupt.value.status == 409


@pytest.mark.parametrize("baseline", [False, True])
def test_format_check_is_not_an_edit_but_a_real_label_change_still_counts(monkeypatch, baseline):
    photo = dict(file="part.tif", label="정상", split="test")
    recorded = {"state": {"photos": {"p": photo}}}
    if baseline:
        recorded["editBaseline"] = {"p": manifests.digest_bytes(manifests.encoded(photo))}
    monkeypatch.setattr(manifests, "read", lambda *_: recorded)
    state = {"jobs": {"m": dict(kind="training", manifestDigest="frozen", last_state="done")},
             "photos": {"p": dict(photo, inputIssue="multiple_frames")}}
    assert manifests.changes({}, state, "m")[0]["count"] == 0
    state["photos"]["p"]["label"] = "흠집"
    changed = manifests.changes({}, state, "m")[0]
    assert changed["edited"] == ["p"]
    assert changed["splitOnlyCount"] == (None if baseline else 0)


@pytest.mark.parametrize("baseline", [False, True])
def test_later_pixel_digest_is_not_an_edit_of_a_known_original(monkeypatch, baseline):
    original = dict(file="part.png", sha256="a" * 64, label="정상", split="test")
    photos = {pid: original.copy() for pid in ("same", "source", "label", "split", "pixel", "unknown")}
    photos["pixel"]["pixelSha256"] = "b" * 64
    del photos["unknown"]["sha256"]
    recorded = {"state": {"photos": photos}}
    if baseline:
        recorded["editBaseline"] = {pid: manifests.digest_bytes(manifests.encoded(p)) for pid, p in photos.items()}
    monkeypatch.setattr(manifests, "read", lambda *_: recorded)
    current = {pid: dict(p, pixelSha256="c" * 64) for pid, p in photos.items()}
    current["source"]["sha256"] = "d" * 64
    current["label"]["label"] = "흠집"
    current["split"]["split"] = "val"
    state = {"jobs": {"m": dict(kind="training", manifestDigest="frozen", last_state="done")}, "photos": current}
    changed = manifests.changes({}, state, "m")[0]
    assert changed["edited"] == ["label", "pixel", "source", "split", "unknown"]
    assert changed["splitOnlyCount"] == (None if baseline else 1)
