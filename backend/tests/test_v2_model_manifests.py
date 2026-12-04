import pytest

from backend.api.v2 import model_manifests as manifests
from backend.api.v2 import store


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
    store.move_photo(project, state, "b", "NG")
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
            refused = admin.patch(base + "/photos/" + sample[0]["id"], json={"label": "new-class"})
            assert refused.status_code == 409 and refused.json()["code"] == "training_running"
            def edit(i):
                name, client = sessions[i]
                photo = sample[i]
                response = client.patch(base + "/photos/" + photo["id"],
                                        json={"label": "OK" if photo["label"] == "NG" else "NG"})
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
    with store.transaction(project) as state:
        state["photos"]["sample"] = photo
        for model, label in (("one", "OK"), ("two", "NG")):
            store.move_photo(project, state, "sample", label)
            digest = manifests.freeze(project, state, {})
            store.add_job(state, model, "training", manifestDigest=digest)
    monkeypatch.setattr(routes, "_model", lambda *args: None)
    def score(request, project, models, split, state, **kwargs):
        label = state["photos"]["sample"]["label"]
        return dict(split=split, models=[dict(modelId=models[0], correct=int(label == "OK"))])
    monkeypatch.setattr(training_options, "_score", score)
    first = training_options.compare(None, project, ["one", "two"])
    assert first["comparability"] == "same_photos"
    assert first["differentLabelPhotos"] == 1 and not first["rankingAllowed"] and first["canReevaluate"]
    assert [row["correct"] for row in first["models"]] == [1, 0]
    with store.transaction(project) as state:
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
                             json={"label": "OK" if edit["label"] == "NG" else "NG"})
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
        assert api.get(base + f"/models/{previous}/results").json() == previous_results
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
