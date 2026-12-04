import hashlib
import io
import os

import pytest
from PIL import Image

from backend.api.v2.watch_intake import FileChanged, signature, snapshot


@pytest.fixture
def inbox(tmp_path):
    handle = os.open(tmp_path, os.O_RDONLY)
    try:
        yield tmp_path, handle
    finally:
        os.close(handle)


def jpeg():
    buf = io.BytesIO()
    Image.new("RGB", (120, 100)).save(buf, "JPEG")
    return buf.getvalue()


def test_snapshot_rejects_replacement_and_truncated_image(inbox):
    folder, fd = inbox
    path = folder / "검사.jpg"
    original = jpeg()
    path.write_bytes(original)
    expected = signature(path.stat())
    assert snapshot(fd, path.name, expected, 4096).digest == hashlib.sha256(original).hexdigest()
    staged = folder / "staging"
    staged.write_bytes(original[:-12])
    staged.replace(path)
    with pytest.raises(FileChanged):
        snapshot(fd, path.name, expected, 4096)
    with pytest.raises(OSError):
        snapshot(fd, path.name, signature(path.stat()), 4096)


def test_scan_restart_dedup_and_replacement(tmp_path):
    import sqlite3
    from backend.api.v2 import watch
    folder = tmp_path / "input"
    folder.mkdir()
    source = folder / "a.jpg"
    source.write_bytes(jpeg())
    options = watch.Watch(folder="camera").model_dump()
    options["quietSeconds"] = 0
    for turn in range(5):
        with sqlite3.connect(tmp_path / "receipt") as db:
            db.row_factory = sqlite3.Row
            if turn == 0:
                watch.initialize(db)
                db.execute("create table photos(id integer primary key,name text,result text)")
            if turn == 2:
                source.rename(folder / "b.jpg")
                Image.new("RGB", (30, 30), "red").save(source)
            watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
            assert db.execute("select count(*) from photos").fetchone()[0] == [0, 1, 1, 2, 2][turn]
        db.close()


def test_unpublished_file_stops_counting_and_can_return(tmp_path):
    import sqlite3
    from contextlib import closing
    from backend.api.v2 import watch

    folder = tmp_path / "input"
    folder.mkdir()
    photo = folder / "a.jpg"
    options = watch.Watch(folder="camera", publication="marker").model_dump()
    options["quietSeconds"] = 0
    with closing(sqlite3.connect(tmp_path / "receipt")) as db:
        db.row_factory = sqlite3.Row
        watch.initialize(db)
        db.execute("create table photos(id integer primary key,name text,result text)")
        photo.write_bytes(jpeg())
        marker = folder / "a.jpg.ready"
        marker.touch()
        watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
        assert db.execute("select count(*) from arrivals where done=0").fetchone()[0] == 1
        marker.unlink()
        watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
        assert db.execute("select count(*) from arrivals where done=0").fetchone()[0] == 0
        marker.touch()
        watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
        watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
        assert db.execute("select count(*) from photos").fetchone()[0] == 1


def test_background_recovery_without_browser_and_pause(tmp_path, monkeypatch):
    import json
    import time
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.api.v2 import inspection
    from backend.tests.test_api_v2 import create
    folder = tmp_path / "in"
    folder.mkdir()
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input":{"cam":str(folder)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS",str(config))
    monkeypatch.setattr(inspection.routes,"_model",lambda *a, **kwargs:None)
    calls = []
    def predict(request,project,model,data,name,**kwargs):
        calls.append(name)
        return dict(prediction="x",confidence=1,verdict="NG")
    monkeypatch.setattr(inspection.routes,"_predict",predict)
    def client():
        app = create_app(project_dir=str(tmp_path / "projects"))
        return TestClient(app,headers={"X-Vision-Token":app.state.api_token})
    def until(predicate):
        deadline = time.monotonic() + 10
        while not predicate():
            assert time.monotonic() < deadline
            time.sleep(.05)
    with client() as api:
        base = "/api/v2/projects/"+create(api)
        r = api.post(base+"/models/test/inspections/watch",json={"folder":"cam","quietSeconds":.1})
        r.raise_for_status()
        run = base+"/inspections/"+r.json()["id"]
        folders = "/api/v2/server/inspection-folders"
        registration = api.get(folders).json()["items"][0]
        registered = f"{folders}/{registration['id']}"
        refused = api.delete(registered)
        assert refused.status_code == 409 and refused.json()["code"] == "folder_in_use"
        (folder / "first.jpg").write_bytes(jpeg())
        until(lambda: api.get(run).json()["processed"] == 1)
        api.post(run+"/watch/pause").raise_for_status()
        assert api.get(run).json()["state"] == "paused"
    until(lambda:not inspection._workers)
    with client() as api:
        assert api.get(run).json()["state"] == "paused"
        api.post(run+"/watch/resume").raise_for_status()
    until(lambda:not inspection._workers)
    Image.new("RGB",(32,32),"red").save(folder / "after.jpg")
    with client() as api:
        until(lambda: "after.jpg" in calls)
        until(lambda: api.get(run).json()["processed"] == 2)
        assert calls.count("first.jpg") == 1
        records = api.get(base+"/decisions").json()["items"]
        assert len(records) == 2
        assert all(r["publication"] == "settled" and r["discovery"] == "scan" for r in records)
        api.post(run+"/cancel").raise_for_status()
        until(lambda:api.get(run).json()["state"] == "aborted")
        refused = api.post(run+"/watch/resume")
        assert refused.status_code == 409 and refused.json()["code"] == "job_finished"
        assert api.delete(registered).status_code == 204


def test_unreadable_snapshot_keeps_hash_and_bytes_for_review(tmp_path):
    import sqlite3
    from backend.api.v2 import watch

    folder = tmp_path / "camera"
    folder.mkdir()
    source = folder / "broken.jpg"
    source.write_bytes(b"unfinished")
    options = watch.Watch(folder="camera", maxAttempts=1).model_dump()
    options["quietSeconds"] = 0
    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        watch.initialize(db)
        db.execute("create table photos(id integer primary key,name text,result text)")
        for _ in range(3):
            watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
        row = db.execute("select digest,result from photos join snapshots on photos.id=snapshots.pid").fetchone()
        assert row["digest"] == hashlib.sha256(source.read_bytes()).hexdigest()
        assert '"REVIEW"' in row["result"]
        assert (tmp_path / "1").read_bytes() == source.read_bytes()


@pytest.mark.parametrize("mode", ["rename", "marker"])
def test_publication_contract_and_scan_recovery(tmp_path, mode):
    import sqlite3
    from backend.api.v2 import watch

    folder = tmp_path / "inbox"
    folder.mkdir()
    options = watch.Watch(folder="camera", publication=mode).model_dump()
    options["quietSeconds"] = 0
    partial = folder / "camera.tmp.jpg"
    partial.write_bytes(jpeg())
    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        watch.initialize(db)
        db.execute("create table photos(id integer primary key,name text,result text)")

        def scans():
            for _ in range(2):
                watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)

        scans()
        assert not db.execute("select * from arrivals").fetchall()
        published = folder / "camera.jpg"
        partial.rename(published)
        if mode == "marker":
            marker = folder / "camera.jpg.ready"
            marker.touch()
            os.utime(marker, (0, 0))
            scans()
            assert not db.execute("select * from photos").fetchall()
            marker.touch()
        scans()
        assert db.execute("select name from photos").fetchone()[0] == "camera.jpg"


@pytest.mark.parametrize("marker", ["modu.synthetic", "modu.enhanced"])
def test_marked_derivative_is_never_snapshotted(tmp_path, marker):
    import sqlite3
    from contextlib import closing
    from PIL import PngImagePlugin
    from backend.api.v2 import watch

    folder = tmp_path / "input"
    folder.mkdir()
    info = PngImagePlugin.PngInfo()
    info.add_text(marker, "1")
    Image.new("RGB", (16, 16)).save(folder / "derived.png", pnginfo=info)
    options = watch.Watch(folder="camera").model_dump()
    options["quietSeconds"] = 0
    with closing(sqlite3.connect(tmp_path / "receipt")) as db:
        db.row_factory = sqlite3.Row
        watch.initialize(db)
        db.execute("create table photos(id integer primary key,name text,result text)")
        watch.scan(tmp_path, db, folder, options, {".png"}, 4096)
        watch.scan(tmp_path, db, folder, options, {".png"}, 4096)
        assert db.execute("select count(*) from photos").fetchone()[0] == 0
        assert db.execute("select done from arrivals").fetchone()[0] == 1
        assert not (tmp_path / "1").exists()
