from pathlib import Path
import threading

import pytest

from backend.api.v2 import routes
from backend.tests.test_api_v2 import create, imported, png, server, wait


def test_core_import_stops_at_multipart_body_limit(server, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    monkeypatch.setattr(routes, "MAX_UPLOAD_BYTES", 20)
    result = api.post(base + "/imports", files={"files": ("a.png", png())})
    assert result.status_code == 413 and result.json()["code"] == "too_large"
    assert result.json()["details"] == {"scope": "upload", "limitBytes": 20}
    assert api.get(base + "/photos").json()["items"] == []


def test_integrity_and_paged_move(server):
    app, api = server
    project = create(api)
    base = f"/api/v2/projects/{project}"
    file = ("files", ("part.png", png(), "image/png"))
    receipt = api.post(
        base + "/imports", files=[file, file], data={"label": "OK"}
    ).json()
    first, second = receipt["keptPhotoIds"]
    page = api.get(base + "/photos", params=dict(label="OK", duplicate=True)).json()
    assert [p["id"] for p in page["items"]] == [second]
    assert page["items"][0]["duplicateOf"] == first
    preview = api.get(page["items"][0]["previewUrl"])
    assert (
        preview.status_code == 200 and preview.headers["content-type"] == "image/jpeg"
    )
    assert (
        api.get(
            page["items"][0]["previewUrl"],
            headers={"If-None-Match": preview.headers["etag"]},
        ).status_code
        == 304
    )
    response = api.post(
        base + "/photos/move", json=dict(ids=[first, "missing"], label="NG", revisions={first: 0})
    )
    assert response.status_code == 404
    assert api.get(base + "/photos", params=dict(label="NG")).json()["items"] == []
    moved = api.post(
        base + "/photos/move", json=dict(ids=[first, second], label="NG", revisions={first: 0, second: 0})
    ).json()
    assert {p["label"] for p in moved["items"]} == {"NG"}
    assert api.post(base + "/photos/verify").json()["verified"] == 2
    from pathlib import Path

    from backend.api.v2.store import class_folder
    (folder,) = Path(app.state.project_dir).glob(f"*-{project}/v2/photos/{class_folder('NG')}")
    next(folder.iterdir()).write_bytes(png(dot=44))
    assert api.post(base + "/photos/verify").json()["code"] == "photo_integrity"
    assert api.post(base + "/photos/reindex").json()["indexed"] == 2
    assert api.post(base + "/photos/verify").json()["verified"] == 2
    assert api.get(base + "/training/estimate").json()["estimatedSeconds"] is None


def test_indexing_cancel_rolls_back(server, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    jid = api.post(base + "/imports/reserve").json()["id"]
    reached, resume = threading.Event(), threading.Event()
    original = routes.store.new_photo_id

    def pause():
        reached.set()
        assert resume.wait(10)
        return original()

    monkeypatch.setattr(routes.store, "new_photo_id", pause)
    result = []
    thread = threading.Thread(
        target=lambda: result.append(
            api.post(
                base + "/imports",
                params=dict(jobId=jid),
                files=[("files", ("x.png", png(), "image/png"))],
            )
        )
    )
    thread.start()
    try:
        assert reached.wait(10)
        assert api.post(base + f"/jobs/{jid}/cancel").json()["state"] == "stopping"
    finally:
        resume.set()
        thread.join(10)
    assert result[0].json()["code"] == "import_cancelled"
    assert api.get(base + f"/jobs/{jid}").json()["keptPhotoIds"] == []
    assert api.post(base + "/photos/verify").json()["verified"] == 0


def test_receiving_cancel_before_request_body_finishes(server):
    import asyncio
    import httpx

    app, api = server
    base = "/api/v2/projects/" + create(api)
    jid = api.post(base + "/imports/reserve").json()["id"]

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app),
            base_url="http://test",
            headers={"X-Vision-Token": app.state.api_token},
        ) as client:
            started = asyncio.Event()

            async def partial():
                yield b'--abc\r\nContent-Disposition: form-data; name="files"; filename="x.png"\r\n\r\n'
                started.set()
                await asyncio.Event().wait()

            post = asyncio.create_task(
                client.post(
                    base + "/imports?jobId=" + jid,
                    content=partial(),
                    headers={"Content-Type": "multipart/form-data; boundary=abc"},
                )
            )
            try:
                await asyncio.wait_for(started.wait(), 10)
                job = base + "/jobs/" + jid
                assert (await client.get(job)).json()["stage"] == "receiving"
                assert (await client.post(job + "/cancel")).json()[
                    "state"
                ] == "stopping"
                assert (await asyncio.wait_for(post, 10)).json()[
                    "code"
                ] == "import_cancelled"
                assert (await client.get(job)).json()["state"] == "stopped"
            finally:
                post.cancel()
                await asyncio.gather(post, return_exceptions=True)

    asyncio.run(check())


def test_keyset_survives_deleting_earlier_photo(server, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api)
    ids = api.post(
        base + "/imports", files=[("files", (f"{i}.png", png(dot=i))) for i in range(4)]
    ).json()["keptPhotoIds"]
    cursor = api.get(base + "/photos?limit=2").json()["nextCursor"]
    assert api.delete(base + "/photos/" + ids[0]).is_success

    def unexpected(*args):
        raise AssertionError("page loaded every photo")

    monkeypatch.setattr(routes.store, "read_state", unexpected)
    assert api.get(base + "/photos/counts").json()["counts"]["total"] == 3
    assert [
        p["id"]
        for p in api.get(base + "/photos", params=dict(cursor=cursor)).json()["items"]
    ] == ids[2:]


def test_bulk_move_rolls_back_second_rename(server, monkeypatch):
    from backend.api.v2.store import class_folder

    _, api = server
    base = "/api/v2/projects/" + create(api)
    ids = api.post(
        base + "/imports",
        files=[("files", (f"{i}.png", png(dot=i))) for i in range(2)],
        data={"label": "A"},
    ).json()["keptPhotoIds"]
    original = routes.os.replace

    def fail_once(src, dst):
        if Path(src).parent.name == class_folder("A") and Path(src).name == "1.png":
            raise OSError("injected move failure")
        return original(src, dst)

    monkeypatch.setattr(routes.os, "replace", fail_once)
    import pytest

    with pytest.raises(OSError):
        api.post(base + "/photos/move", json=dict(ids=ids, label="B", revisions={pid: 0 for pid in ids}))
    assert api.post(base + "/photos/verify").json()["verified"] == 2
    assert [p["id"] for p in api.get(base + "/photos?label=A").json()["items"]] == ids


def test_old_project_migrates_and_cancels_waiting_slot(tmp_path, server):
    import json
    from backend.api.v2 import store

    project = dict(project_dir=str(tmp_path), id="12345678", task="classification")
    store.init_project(project)
    old = store.read_legacy(project)
    pid = store.new_photo_id()
    old["photos"][pid] = dict(
        name="part.png",
        file="part.png",
        label="ok",
        sha256="a" * 64,
        added_at=1.0,
        split="train",
    )
    store.state_file(project).write_text(json.dumps(old), encoding="utf-8")
    # R6-4 (adjusted by the worker): the catalogue carries the state's revision from the migration on.
    migrated = store.read_state(project)
    assert migrated.pop("photoLabels") == ["ok"]   # counted from the photos at each reading, not stored
    assert migrated.pop("stateRevision") == 0 and migrated == old
    _, api = server
    base = "/api/v2/projects/" + create(api)
    jid = api.post(base + "/imports/reserve").json()["id"]
    stopped = api.post(base + "/jobs/" + jid + "/cancel").json()
    assert stopped["state"] == "stopped" and stopped["keptPhotoIds"] == []


def test_recover_interrupted_import_publication(tmp_path, monkeypatch):
    from backend.api.v2 import import_files, store

    project = dict(project_dir=str(tmp_path), task="classification", id="12345678")
    store.init_project(project)
    files = import_files.BatchFiles(project, "job")
    path = store.photos_dir(project) / "new" / "x.png"
    files.add(path, png())
    files.publish()
    monkeypatch.setattr(import_files, "_INSTANCE", "another-process")
    import_files.recover(project)
    assert not path.exists()
    assert not path.parent.exists()
    assert store.read_state(project)["photos"] == {}


def test_anomaly_counts_without_reading_photo_objects(server, monkeypatch):
    from backend.api.v2 import photo_pages

    _, api = server
    base = "/api/v2/projects/" + create(api, task="anomaly")
    for label in ("good", "defect"):
        files = [
            ("files", (f"{i}.png", png(dot=i)))
            for i in range(6 if label == "good" else 1)
        ]
        assert api.post(
            base + "/imports", data={"label": label}, files=files
        ).is_success
    with monkeypatch.context() as patch:

        def fail(*args):
            raise AssertionError("counts loaded complete photo rows")

        patch.setattr(photo_pages, "records", fail)
        counts = api.get(base + "/photos/counts").json()["counts"]
    page = api.get(base + "/photos").json()
    assert counts == page["counts"] and counts["total"] == 7
    first, *_, last = page["items"]
    assert first["split"] == last["split"] and last["duplicateOf"] == first["id"]

def test_training_uses_indexed_originals_and_reports_corrupt_photos(server):
    app, api = server
    pid = create(api)
    imported(api,pid)
    base = f"/api/v2/projects/{pid}"
    root, = Path(app.state.project_dir).glob(f"*-{pid}/v2")
    from backend.api.v2.store import class_folder
    live = next((root / "photos" / class_folder("NG")).iterdir())
    live.write_bytes(b"external change")
    response = api.post(base+"/training",json={})
    assert response.status_code == 202
    assert wait(api,pid,response.json()["id"])["state"] == "done"
    assert api.post(base+"/photos/verify").json()["code"] == "photo_integrity"
    original = next((root / "originals").glob("*/*"))
    original.write_bytes(b"corrupt")
    response = api.post(base+"/training",json={})
    assert response.status_code == 202
    failed = wait(api,pid,response.json()["id"])
    assert failed["state"] == "failed" and failed["code"] == "photo_integrity"
    assert failed["photoIds"]


@pytest.mark.parametrize("paths", [["a.png"], ["a.png", "b.png", "c.png"], ["group/a.png", "group/b.png"]], ids=["single", "many", "folder"])
def test_interrupted_multipart_receipt_survives_process_restart(tmp_path, paths):
    import socket
    from urllib.parse import urlparse

    from backend.tests.test_getitune_journey import live_daemon

    import random
    from requests import Request

    files = [("files", (Path(path).name, png(dot=i))) for i, path in enumerate(paths)]
    form = Request("POST", "http://localhost", files=files, data={"relativePaths": paths}).prepare()
    boundary = random.Random(len(paths)).randrange(1, len(form.body))
    with live_daemon(tmp_path) as start:
        api, process = start()
        base = "/api/v2/projects/" + create(api)
        reserved = api.post(base + "/imports/reserve", json={"paths": paths})
        reserved.raise_for_status()
        jid = reserved.json()["id"]
        url = urlparse(api.base)
        with socket.create_connection((url.hostname, url.port), timeout=10) as upload:
            upload.sendall((
                f"POST {base}/imports?jobId={jid} HTTP/1.1\r\n"
                f"Host: {url.netloc}\r\n"
                f"X-Vision-Token: {api.headers['X-Vision-Token']}\r\n"
                "Idempotency-Key: interrupted-test\r\n"
                f"Content-Type: {form.headers['Content-Type']}\r\n"
                f"Content-Length: {len(form.body)}\r\n\r\n"
            ).encode() + form.body[:boundary])
            import time
            deadline = time.monotonic() + 10
            while api.get(base + f"/jobs/{jid}").json()["stage"] != "receiving":
                assert time.monotonic() < deadline
                time.sleep(.05)
            process.kill()
            process.wait(timeout=10)
        api, _ = start()
        job = api.get(base + f"/jobs/{jid}").json()
        assert job["code"] == "upload_interrupted"
        assert job["receivedPaths"] == [] and job["resendPaths"] == paths
        assert api.get(base + "/photos").json()["items"] == []
        params = dict(files=files,
                      data={"relativePaths": paths},
                      headers={"Idempotency-Key": "interrupted-test"})
        receipt = api.post(base + "/imports", **params).json()
        assert receipt["receivedPaths"] == paths
        retry = api.post(base + "/imports", **params).json()
        assert retry["idempotentReplay"] and retry["id"] == receipt["id"]
        assert len(api.get(base + "/photos").json()["items"]) == len(paths)



@pytest.mark.parametrize("interrupt_cleanup", [False, True])
def test_successful_upload_deletes_only_its_interruption_receipt(server, monkeypatch, interrupt_cleanup):
    from backend.api.v2 import receiving
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    project = _project(app, pid)
    base = f"/api/v2/projects/{pid}"
    other = api.post(base + "/imports/reserve", json={"paths": ["second.png"]}).json()["id"]
    jid = api.post(base + "/imports/reserve", json={"paths": ["first.png"]}).json()["id"]
    with receiving.receipts(project) as db:
        assert {row[0] for row in db.execute("select id from uploads")} == {jid, other}
    payload = dict(files={"files": ("first.png", png())}, headers={"Idempotency-Key": "retry-batch"})
    with monkeypatch.context() as patch:
        if interrupt_cleanup:
            import sqlite3

            def fail_cleanup(_):
                raise sqlite3.OperationalError("interrupted receipt cleanup")
            patch.setattr(receiving, "receipts", fail_cleanup)
        response = api.post(base + "/imports", params={"jobId": jid}, **payload)
    assert response.status_code == 202, response.text
    assert wait(api, pid, jid)["state"] == "done"
    with receiving.receipts(project) as db:
        remaining = {row[0] for row in db.execute("select id from uploads")}
        assert remaining == ({jid, other} if interrupt_cleanup else {other})
    replay = api.post(base + "/imports", **payload)
    assert replay.json()["id"] == jid and replay.json()["idempotentReplay"]
    assert len(api.get(base + "/photos").json()["items"]) == 1


def test_anomaly_roles_look_below_the_top_folder_and_hold_conflicts(server):
    _, api = server
    project = create(api, task="anomaly")
    base = "/api/v2/projects/" + project
    paths = ["part/a.png", "part/OK/b.png", "part/불량/c.png", "part/good/NG/d.png"]
    files = [
        ("files", (Path(path).name, png(dot=i))) for i, path in enumerate(paths)
    ]
    response = api.post(base + "/imports", files=files, data={"relativePaths": paths})
    response.raise_for_status()
    assert wait(api, project, response.json()["id"])["state"] == "done"
    photos = api.get(base + "/photos").json()["items"]
    assert {photo["name"]: photo["label"] for photo in photos} == {
        "a.png": None,
        "b.png": "good",
        "c.png": "defect",
        "d.png": None,
    }


@pytest.mark.parametrize("task", ["anomaly", "segmentation"])
def test_cannot_force_good_on_a_defect_subfolder(server, task):
    _, api = server
    base = "/api/v2/projects/" + create(api, task=task)
    response = api.post(
        base + "/imports",
        files=[("files", ("a.png", png())), ("files", ("b.png", png(dot=1)))],
        data={"relativePaths": ["part/a.png", "part/item/Ng/b.png"], "label": "good"},
    )
    assert response.status_code == 422 and response.json()["code"] == "defect_folder"
    assert api.get(base + "/photos").json()["items"] == []
