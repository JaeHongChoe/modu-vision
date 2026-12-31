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


def test_previous_content_under_reused_name_retries_the_whole_skip(tmp_path):
    import sqlite3
    from contextlib import closing
    from backend.api.v2 import watch

    folder = tmp_path / "input"
    folder.mkdir()
    source = folder / "frame.jpg"
    options = dict(watch.Watch(folder="camera").model_dump(), quietSeconds=0)
    with closing(sqlite3.connect(tmp_path / "receipt")) as db:
        db.row_factory = sqlite3.Row
        watch.initialize(db)
        db.execute("create table photos(id integer primary key,name text,result text)")

        def scan(record=None):
            watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096, record_skip=record)

        source.write_bytes(jpeg())
        scan()
        scan()
        Image.new("RGB", (30, 30), "red").save(source)
        scan()
        scan()
        source.write_bytes(jpeg())
        scan()

        def interrupted(*_):
            raise sqlite3.OperationalError("unavailable")

        with pytest.raises(sqlite3.OperationalError), db:
            scan(interrupted)
        assert watch.duplicate_frames(db)["skipped"] == 0
        assert not db.execute("select done from arrivals").fetchone()[0]
        received = []
        for _ in range(2):
            scan(lambda *args: received.append(args))
        assert len(received) == 1
        assert received[0][:3] == (1, source.name, hashlib.sha256(jpeg()).hexdigest())
        assert watch.duplicate_frames(db)["skipped"] == 1
        assert db.execute("select count(*) from photos").fetchone()[0] == 2


def test_a_secured_photo_is_judged_although_its_marker_was_taken_back(tmp_path):
    """Ruling on Z5 of 2026-12-30: it does not go back to waiting for its marker."""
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
        assert watch.waiting_for_marker(db) == 0
        marker.unlink()
        watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
        assert db.execute("select count(*) from arrivals where done=0").fetchone()[0] == 0
        assert watch.waiting_for_marker(db) == 0
        assert db.execute("select count(*) from photos").fetchone()[0] == 1
        marker.touch()
        watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
        watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
        assert db.execute("select count(*) from photos").fetchone()[0] == 1
        marker.unlink()
        watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
        assert watch.waiting_for_marker(db) == 0
        Image.new("RGB", (30, 30), "red").save(photo)
        watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
        assert watch.waiting_for_marker(db) == 1
        assert db.execute("select count(*) from photos").fetchone()[0] == 1


def test_marker_count_waits_for_a_complete_scan_without_admitting_files(tmp_path, monkeypatch):
    from contextlib import closing
    import sqlite3
    from backend.api.v2 import watch

    folder = tmp_path / "input"
    nested = folder / "batch"
    nested.mkdir(parents=True)
    source = nested / "camera.JPG"
    source.write_bytes(jpeg())
    (nested / "partial.tmp.jpg").write_bytes(jpeg())
    (nested / "link.jpg").symlink_to(source)
    (nested / "notes.txt").touch()
    (folder / ".batch.ready").touch()  # A marker is local to its own directory.
    options = watch.Watch(folder="camera", publication="marker").model_dump()
    options["quietSeconds"] = 0
    receipt = tmp_path / "receipt"

    def scan(**kwargs):
        watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096, **kwargs)

    with closing(sqlite3.connect(receipt)) as db:
        db.row_factory = sqlite3.Row
        watch.initialize(db)
        db.execute("create table photos(id integer primary key,name text,result text)")
        assert watch.waiting_for_marker(db) is None
        scan()
        assert watch.waiting_for_marker(db) == 1
        before = db.total_changes
        scan()
        assert db.total_changes == before
        assert not db.execute("select * from arrivals").fetchall()
        assert not db.execute("select * from photos").fetchall()
        assert db.execute("select last_photo from input_activity").fetchone()[0] is None

    with closing(sqlite3.connect(receipt)) as db:
        db.row_factory = sqlite3.Row
        assert watch.waiting_for_marker(db) == 1
        with monkeypatch.context() as patch:
            def incomplete(*args, onerror, **kwargs):
                onerror(PermissionError())
                return iter(())

            patch.setattr(watch.os, "fwalk", incomplete)
            with pytest.raises(watch.ApiV2Error, match="하위 폴더") as error:
                scan()
            assert error.value.code == "watch_incomplete"
            assert watch.waiting_for_marker(db) is None
        marker = nested / ".batch.ready"
        marker.touch()
        os.utime(marker, (0, 0))
        scan()
        assert watch.waiting_for_marker(db) == 1
        marker.touch()
        scan()
        assert watch.waiting_for_marker(db) == 0
        scan(may_admit=lambda: False)
        assert watch.waiting_for_marker(db) is None
        assert db.execute("select count(*) from photos").fetchone()[0] == 0
        scan()
        assert watch.waiting_for_marker(db) == 0
        assert db.execute("select name from photos").fetchone()[0] == "batch/camera.JPG"


PAUSED_STEPS = ("a new file", "a photo that is ready", "a repeated photo", "a photo that cannot be read yet", "a derived file",
                "a file that is gone", "a file without its mark", "a folder that cannot be read")


@pytest.mark.parametrize("step", PAUSED_STEPS)
def test_what_a_listing_finds_after_the_pause_is_neither_stored_nor_counted(tmp_path, monkeypatch, step):
    """The worker read that the watch runs, and the pause is pressed before the folder is listed. Every step of a listing
    that stores something is tried, and after the pause the same step is made."""
    from contextlib import closing
    import sqlite3
    from backend.api.v2 import watch

    folder = tmp_path / "input"
    folder.mkdir()
    (tmp_path / "run").mkdir()
    marks = step == "a file without its mark"
    options = watch.Watch(folder="camera", publication="marker" if marks else "settled").model_dump()
    options["quietSeconds"] = 0
    receipt = tmp_path / "run/receipt"
    with closing(sqlite3.connect(receipt)) as db:
        db.row_factory = sqlite3.Row
        watch.initialize(db)
        db.execute("create table photos(id integer primary key,name text,result text)")

        def look():
            watch.scan(tmp_path / "run", db, folder, options, {".jpg"}, 4096)

        def kept():
            names = [row[0] for row in db.execute("select name from sqlite_master where type='table' order by name")]
            return ({name: [tuple(row) for row in db.execute(f"select * from {name}")] for name in names if name != "watch_state"},
                    sorted(path.name for path in (tmp_path / "run").iterdir()))

        def pause(value):
            with closing(sqlite3.connect(receipt)) as other, other:
                other.execute("update watch_state set paused=?", (value,))

        look()
        photo = folder / "part.jpg"
        photo.write_bytes(b"no picture" if step == "a photo that cannot be read yet" else jpeg())
        if step not in ("a new file", "a file without its mark"):
            look()
        if step == "a repeated photo":
            look()
            (folder / "again.jpg").write_bytes(photo.read_bytes())
            look()
        if step == "a derived file":
            def derived(*args):
                raise watch.ApiV2Error(422, "derived", "a derived file")
            monkeypatch.setattr(watch, "snapshot", derived)
        if step == "a file that is gone":
            photo.unlink()
        before, walk = kept(), os.fwalk

        def paused_first(*args, **kwargs):
            pause(1)
            if step == "a folder that cannot be read":
                kwargs["onerror"](PermissionError())
                return iter(())
            return walk(*args, **kwargs)

        with monkeypatch.context() as held:
            held.setattr(watch.os, "fwalk", paused_first)
            with pytest.raises(watch.Paused):
                look()
        assert kept() == before and not db.in_transaction
        pause(0)
        if step != "a folder that cannot be read":
            look()
            assert kept() != before, "the step stores something when nobody pauses the watch"


def test_a_file_that_comes_after_the_pause_is_not_counted_by_a_look_that_had_begun(tmp_path, tmp_path_factory, monkeypatch):
    """The worker is held between reading that the watch runs and listing the folder."""
    import json
    import threading
    import time
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.api.v2 import inspection
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import mark_designated

    folder = tmp_path_factory.mktemp("share") / "in"
    folder.mkdir()
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(folder)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(folder))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(inspection.routes, "_model", lambda *a, **kwargs: None)
    monkeypatch.setattr(inspection, "classifier", lambda *args: object())
    hold, arrived, go, ended, listing = (threading.Event(), threading.Event(), threading.Event(), threading.Event(),
                                         inspection.watch.scan)

    def held(*args, **kwargs):
        if not hold.is_set() or arrived.is_set():
            return listing(*args, **kwargs)
        arrived.set()
        assert go.wait(30)
        try:
            return listing(*args, **kwargs)
        finally:
            ended.set()

    monkeypatch.setattr(inspection.watch, "scan", held)

    def until(predicate):
        deadline = time.monotonic() + 20
        while not predicate():
            assert time.monotonic() < deadline
            time.sleep(.05)

    app = create_app(project_dir=str(tmp_path / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        project = create(api)
        mark_designated(tmp_path / "projects", project, "test")
        base = "/api/v2/projects/" + project
        started = api.post(base + "/models/test/inspections/watch", json={"folder": "cam", "publication": "marker"})
        run = base + "/inspections/" + started.raise_for_status().json()["id"]

        def waiting():
            return api.get(run).raise_for_status().json()["waitingForMarker"]

        (folder / "first.jpg").write_bytes(jpeg())
        until(lambda: waiting() == 1)
        hold.set()
        assert arrived.wait(20)
        assert api.post(run + "/watch/pause").raise_for_status().json()["state"] == "paused"
        (folder / "second.jpg").write_bytes(jpeg())
        go.set()
        assert ended.wait(20)
        answer = api.get(run).raise_for_status().json()
        assert (answer["state"], answer["waitingForMarker"], answer["total"]) == ("paused", 1, 0)
        api.post(run + "/watch/resume").raise_for_status()
        until(lambda: waiting() == 2)


@pytest.mark.parametrize("then", ["during the pause", "after a resume", "after a stop"])
def test_a_photo_stored_before_the_pause_gets_its_record(tmp_path, tmp_path_factory, monkeypatch, then):
    """Neither file is a picture, so each is stored with its result. The pause is pressed in one listing between the two."""
    import json
    import threading
    import time
    from pathlib import Path
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.api.v2 import decision_records, inspection
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import mark_designated

    folder = tmp_path_factory.mktemp("share") / "in"
    folder.mkdir()
    (folder / "a.jpg").write_bytes(b"no picture")
    (folder / "b.jpg").write_bytes(b"no picture either")
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(folder)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(folder))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(inspection.routes, "_model", lambda *a, **kwargs: None)
    monkeypatch.setattr(inspection, "classifier", lambda *args: object())
    arrived, go, ended, listing, reading = (threading.Event(), threading.Event(), threading.Event(), inspection.watch.scan,
                                            inspection.watch.snapshot)
    looks = []   # the records at the start of each listing after the one that the pause ended

    def records(root):
        with decision_records.connection(Path(root).parents[1]) as db:
            return dict(db.execute("select id,body from mes.decisions"))

    def look(root, *args, **kwargs):
        if ended.is_set():
            looks.append(records(root))
        try:
            return listing(root, *args, **kwargs)
        except inspection.watch.Paused:
            ended.set()
            raise

    def read(fd, name, *args):
        if name == "b.jpg" and not arrived.is_set():
            arrived.set()
            assert go.wait(30)
        return reading(fd, name, *args)

    monkeypatch.setattr(inspection.watch, "scan", look)
    monkeypatch.setattr(inspection.watch, "snapshot", read)

    def until(predicate):
        deadline = time.monotonic() + 20
        while not predicate():
            assert time.monotonic() < deadline
            time.sleep(.05)

    app = create_app(project_dir=str(tmp_path / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        project = create(api)
        mark_designated(tmp_path / "projects", project, "test")
        base = "/api/v2/projects/" + project
        started = api.post(base + "/models/test/inspections/watch",
                           json={"folder": "cam", "quietSeconds": .1, "maxAttempts": 1}).raise_for_status().json()["id"]
        run = base + "/inspections/" + started
        root = next((tmp_path / "projects").glob(f"**/{started}"))
        assert arrived.wait(20)
        assert api.post(run + "/watch/pause").raise_for_status().json()["state"] == "paused"
        go.set()
        assert ended.wait(20)
        if then == "during the pause":
            until(lambda: list(records(root)) == [f"{started}-1"])
            answer = api.get(run).raise_for_status().json()
            assert (answer["state"], answer["total"]) == ("paused", 1)
        elif then == "after a resume":
            api.post(run + "/watch/resume").raise_for_status()
            until(lambda: len(records(root)) == 2)
            assert list(looks[0]) == [f"{started}-1"], "it is there before the next listing"
            assert records(root)[f"{started}-1"] == looks[0][f"{started}-1"]
        else:
            api.post(run + "/cancel").raise_for_status()
            until(lambda: api.get(run).raise_for_status().json()["state"] == "aborted")
            assert api.get(run).raise_for_status().json()["total"] == 1
            assert list(records(root)) == [f"{started}-1"]


@pytest.mark.parametrize("ledger_state", ["missing", "other_project"])
def test_unlinked_watch_cannot_start_or_block_another_project(tmp_path, monkeypatch, ledger_state):
    import json
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.api.v2 import decision_records, inspection, inspection_counts, watch
    from backend.tests.test_api_v2 import create

    projects = tmp_path / "projects"
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))

    def client():
        app = create_app(project_dir=str(projects))
        return TestClient(app, headers={"X-Vision-Token": app.state.api_token})

    with client() as api:
        pid = create(api)
        other = create(api, name="확인용")
    dirs = {json.loads(p.read_text())["id"]: p.parent for p in projects.glob("*/project.json")}
    jid = "a" * 32
    run = dirs[pid] / "v2" / "inspections" / jid
    run.mkdir(parents=True)
    with inspection.connection(run) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values (?)", (json.dumps({"watch": {"folder": "cam"}, "modelId": "test"}),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        inspection_counts.initialize(db)
        watch.initialize(db)
    with decision_records.connection(dirs[pid] / "v2") as db:
        for i in (1, 2):
            (run / str(i)).write_bytes(b"review")
            fields = {"runId": jid, "rowId": i} if i == 2 else {}
            decision_records.save(db, dict(decisionId=f"{jid}-{i}", time="2026-12-03T00:00:00Z",
                                           name=f"{i}.png", reasons=[], verdict="재검", source="watch", **fields))
    if ledger_state == "other_project":
        inspection.ledger().submit(dict(workspace_id="local", project_id=other, actor_id="local", mode="local"),
                                   str(dirs[other]), "inspection", {"watch": {"folder": "cam"}}, job_id=jid)
    calls = []
    monkeypatch.setattr(inspection, "work", lambda *args: calls.append(args[-1]))
    with client() as api:
        base = f"/api/v2/projects/{pid}"
        listing = {p["id"]: p for p in api.get("/api/v2/projects").json()["items"]}
        assert listing[pid]["unlinkedInspections"] == 1
        assert not listing[other].get("unlinkedInspections")
        assert api.get(base).json()["unlinkedInspections"] == 1
        assert api.get("/api/v2/home").status_code == 200
        assert api.get(f"/api/v2/projects/{other}/inspections").status_code == 200
        for method, suffix in [("GET", ""), ("POST", "/watch/resume"), ("POST", "/cancel")]:
            response = api.request(method, f"{base}/inspections/{jid}{suffix}")
            assert response.status_code == 409, response.text
            assert response.json()["code"] == "inspection_history_unavailable"
            assert "사용자 데이터" in response.json()["message"]
        assert api.get(base + "/review").json()["items"] == []
        for i in (1, 2):
            claim = api.post(base + "/review/actions", json={"item": f"inspection/{jid}-{i}", "action": "claim"})
            assert claim.status_code == 404
        with decision_records.connection(dirs[pid] / "v2") as db:
            assert db.execute("select count(*) from mes.decisions").fetchone()[0] == 2
        assert not calls and (run / "run.sqlite").is_file()
        if ledger_state == "other_project":
            assert inspection.ledger().get(jid).state == "accepted"


@pytest.mark.parametrize("replacement", [None, "before_restart", "while_running", "load_failed", "changed_classes", "changed_mode", "after_restore", "partial_scan"])
def test_background_recovery_without_browser_and_pause(tmp_path, tmp_path_factory, monkeypatch, replacement):
    import json
    import time
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.api.v2 import inspection
    from backend.tests.test_api_v2 import create
    folder = tmp_path_factory.mktemp("share") / "in"
    folder.mkdir()
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input":{"cam":str(folder)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS",str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(folder))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(inspection.routes,"_model",lambda *a, **kwargs:None)
    monkeypatch.setattr(inspection, "classifier", lambda *args: object())
    if replacement in ("changed_classes", "changed_mode"):
        freeze = inspection.freeze_policy
        def class_policy(project, model_id, *args, **kwargs):
            spec = freeze(project, model_id, *args, **kwargs)
            spec.update(mode="sorting", classes=["가", "나"])
            if model_id == "replacement":
                spec.update(classes=["다", "라"], mode="inspection" if replacement == "changed_mode" else "sorting")
            return spec
        monkeypatch.setattr(inspection, "freeze_policy", class_policy)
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
        pid = create(api)
        from backend.tests.test_operating_model import mark_designated
        mark_designated(tmp_path / "projects", pid, "test")
        base = "/api/v2/projects/"+pid
        r = api.post(base+"/models/test/inspections/watch",json={"folder":"cam","quietSeconds":.1})
        r.raise_for_status()
        run = base+"/inspections/"+r.json()["id"]
        repeated = api.post(base + "/models/test/inspections/watch", json={"folder": "cam"})
        assert repeated.status_code == 409
        assert repeated.json()["code"] == "watch_input_in_use"

        folders = "/api/v2/server/inspection-folders"
        registration = api.get(folders).json()["items"][0]
        registered = f"{folders}/{registration['id']}"
        from backend.tests.folder_admin import admin_client
        refused = admin_client(api.app).delete(registered)
        assert refused.status_code == 409 and refused.json()["code"] == "folder_in_use"
        (folder / "first.jpg").write_bytes(jpeg())
        until(lambda: api.get(run).json()["processed"] == 1)
        api.post(run+"/watch/pause").raise_for_status()
        assert api.get(run).json()["state"] == "paused"
    until(lambda:not inspection._workers)
    if replacement == "after_restore":
        from backend.team_restore import settle

        settle(tmp_path)
        with client() as api:
            # It says why it stopped, and a person can start it again (test_restore_followup.py); nothing else does.
            stopped = api.get(run).json()
            assert stopped["state"] == "failed" and stopped["stopReason"] == inspection.RESTORED_WATCH
            assert api.get(base + "/inspections").json()["items"][0]["state"] == "failed"
            restored, = api.get(base + "/operations-status").json()["watches"]
            assert restored["state"] == "stopped" and not restored["inputStopped"]
            assert restored["stopReason"] == inspection.RESTORED_WATCH and restored["canResume"]
            assert api.post(run + "/watch/pause").json()["code"] == "job_finished"
            assert not inspection._workers
            assert calls == ["first.jpg"]
        return
    if replacement == "before_restart":
        mark_designated(tmp_path / "projects", pid, "replacement")
        Image.new("RGB", (32, 32), "blue").save(folder / "later.jpg")
        with client() as api:
            assert api.get(run).json()["state"] == "paused"
            api.post(run + "/watch/resume").raise_for_status()
            until(lambda: api.get(run).json()["processed"] == 2)
            assert api.get(run).json()["modelId"] == "replacement"
            assert calls == ["first.jpg", "later.jpg"]
        return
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
        if replacement == "partial_scan":
            original_walk = os.fwalk

            def interrupted(*args, onerror, **kwargs):
                yield from original_walk(*args, onerror=onerror, **kwargs)
                onerror(PermissionError("private-path"))

            with monkeypatch.context() as patch:
                patch.setattr(os, "fwalk", interrupted)
                until(lambda: api.get(run).json()["state"] == "failed")
            stopped, = api.get(base + "/operations-status").json()["watches"]
            assert stopped["state"] == "stopped" and stopped["canResume"]
            assert "읽기 권한" in stopped["stopReason"] and "private-path" not in stopped["stopReason"]
            assert api.get(run).json()["stopReason"] == stopped["stopReason"]
            assert api.get(run).json()["processed"] == 2
        if replacement in ("changed_classes", "changed_mode"):
            mark_designated(tmp_path / "projects", pid, "replacement")
            until(lambda: api.get(run).json()["state"] == "failed")
            stopped, = api.get(base + "/operations-status").json()["watches"]
            assert stopped["state"] == "stopped" and stopped["canResume"]
            assert ("이름표" if replacement == "changed_classes" else "검사 방식") in stopped["stopReason"]
            mark_designated(tmp_path / "projects", pid, "test")
        if replacement == "load_failed":
            from backend.api.v2.errors import ApiV2Error
            original = inspection.load_watch_model

            def fail_load(request, project, recipe):
                if recipe["modelId"] == "replacement":
                    raise ApiV2Error(409, "model_unavailable", "운영 모델의 저장 파일을 확인하십시오.")
                return original(request, project, recipe)

            monkeypatch.setattr(inspection, "load_watch_model", fail_load)
            mark_designated(tmp_path / "projects", pid, "replacement")
            until(lambda: api.get(run).json()["state"] == "failed")
            stopped, = api.get(base + "/operations-status").json()["watches"]
            assert stopped["state"] == "stopped" and stopped["canResume"]
            assert stopped["displayName"] == "cam" and "저장 파일" in stopped["stopReason"]
    if replacement in ("load_failed", "changed_classes", "changed_mode", "partial_scan"):
        until(lambda: not inspection._workers)
        with client() as api:
            stopped, = api.get(base + "/operations-status").json()["watches"]
            assert stopped["state"] == "stopped" and stopped["canResume"]
            if replacement == "load_failed":
                monkeypatch.setattr(inspection, "load_watch_model", original)
            api.post(run + "/watch/resume").raise_for_status()
            Image.new("RGB", (32, 32), "blue").save(folder / "later.jpg")
            until(lambda: api.get(run).json()["processed"] == 3)
            assert api.get(run).json()["state"] == "running"
            if replacement == "partial_scan":
                assert calls == ["first.jpg", "after.jpg", "later.jpg"]
                assert not api.get(run).json().get("stopReason")
        return
    until(lambda: not inspection._workers)
    with client() as api:
        if replacement == "while_running":
            mark_designated(tmp_path / "projects", pid, "replacement")
            Image.new("RGB", (32, 32), "blue").save(folder / "later.jpg")
            until(lambda: api.get(run).json()["processed"] == 3)
            assert api.get(run).json()["modelSwitches"][0]["modelId"] == "replacement"
            assert "later.jpg" in calls
            return
        api.post(run+"/cancel").raise_for_status()
        until(lambda:api.get(run).json()["state"] == "aborted")
        refused = api.post(run+"/watch/resume")
        assert refused.status_code == 409 and refused.json()["code"] == "job_finished"
        assert admin_client(api.app).delete(registered).status_code == 204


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
        assert watch.waiting_for_marker(db) == (0 if mode == "marker" else None)
        published = folder / "camera.jpg"
        partial.rename(published)
        if mode == "marker":
            marker = folder / "camera.jpg.ready"
            marker.touch()
            os.utime(marker, (0, 0))
            scans()
            assert not db.execute("select * from photos").fetchall()
            assert watch.waiting_for_marker(db) == 1
            assert not db.execute("select * from arrivals").fetchall()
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


def test_reject_stands_when_the_operating_model_changes_during_inference(tmp_path, tmp_path_factory, monkeypatch):
    """A photo the admitting model rejected stays rejected; only a would-be pass is held for a person."""
    import json
    import time
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.api.v2 import inspection
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import mark_designated

    folder = tmp_path_factory.mktemp("share") / "in"
    folder.mkdir()
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(folder)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(folder))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(inspection.routes, "_model", lambda *a, **kwargs: None)
    monkeypatch.setattr(inspection, "classifier", lambda *args: object())
    verdicts = {"reject.jpg": "NG", "pass.jpg": "OK"}
    project_id = []

    def predict(request, project, model, data, name, **kwargs):
        # The operating model is replaced while this photo is being inspected.
        mark_designated(tmp_path / "projects", project_id[0], "replacement" if model == "test" else "test")
        return dict(prediction="x", confidence=1, verdict=verdicts[name])

    monkeypatch.setattr(inspection.routes, "_predict", predict)
    app = create_app(project_dir=str(tmp_path / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        project_id.append(create(api))
        mark_designated(tmp_path / "projects", project_id[0], "test")
        base = "/api/v2/projects/" + project_id[0]
        started = api.post(base + "/models/test/inspections/watch", json={"folder": "cam", "quietSeconds": .1})
        started.raise_for_status()
        run = base + "/inspections/" + started.json()["id"]
        for name in verdicts:
            Image.new("RGB", (32, 32), "red" if name == "reject.jpg" else "green").save(folder / name)
        deadline = time.monotonic() + 15
        while api.get(run).json()["processed"] < 2:
            assert time.monotonic() < deadline
            time.sleep(.05)
        rows = {row["name"]: row for row in api.get(run + "/photos").json()["items"]}
        assert rows["reject.jpg"]["verdict"] == "NG"
        assert rows["pass.jpg"]["verdict"] == "REVIEW" and rows["pass.jpg"]["reason"] == "model_not_designated"
        api.post(run + "/cancel").raise_for_status()
        while inspection._workers:
            assert time.monotonic() < deadline + 15
            time.sleep(.05)


def test_watch_history_uses_each_admission_rule_not_the_current_normal_class():
    import json
    import sqlite3
    from contextlib import closing
    from backend.api.v2.inspection import watch_changes
    from backend.api.v2.inspection_contract import InspectionModelSwitch

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("create table watch_models(seq integer primary key, last_photo integer, at text, previous_spec text, model text)")
        for seq, last, label, model in ((1, 6, "앞면", "first"), (2, 10, "뒷면", "next")):
            earlier = dict(modelId="first", task="classification", policyState=dict(normal_label=label, normalRevision=seq))
            db.execute("insert into watch_models values(?,?,?,?,?)", (seq, last, str(seq), json.dumps(earlier), model))
        history = [InspectionModelSwitch.model_validate(item) for item in
                   watch_changes(db, dict(normal_label="앞면", normalRevision=3))]
    assert [(e.lastPhotoNumber, e.previousModelId, e.modelId, e.previousNormalLabel, e.normalLabel) for e in history] == [
        (6, "first", "first", "앞면", "뒷면"), (10, "first", "next", "뒷면", "앞면")]
    assert all(e.normalChanged and not e.regionChanged for e in history)


def test_watch_photo_uses_recorded_normal_for_its_own_period(tmp_path):
    import json
    import sqlite3
    from contextlib import closing
    from backend.api.v2.inspection import photo_view
    from backend.api.v2.inspection_contract import InspectionPhoto

    def spec(label):
        return dict(watch={"folder": "입력"}, task="classification", mode="inspection",
                    policy={"normalLabel": label}, policyState={})

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("create table photos(id integer primary key, decision text)")
        db.execute("create table watch_models(seq integer primary key, last_photo integer, previous_spec text)")
        for seq, label in enumerate(("앞면", "뒷면", "표면"), start=1):
            # The middle period took no photos. The first policy resolved an implicit normal label.
            db.execute("insert into watch_models values(?,?,?)",
                       (seq, 3 if seq == 3 else 1, json.dumps(spec(label))))
        for pid, expected in enumerate(("앞면", "표면", "표면", "뒷면"), start=1):
            db.execute("insert into photos values(?,null)", (pid,))
            item = dict(id=pid, name="검사.png", prediction="앞면", confidence=.9,
                        decision=None, reviewedAt=None, reviewer=None, verdict="REVIEW")
            view = photo_view(db, tmp_path, "p", item, spec("뒷면"))
            assert view["appliedNormalLabel"] == expected
            assert InspectionPhoto.model_validate(view).defectScore == pytest.approx(.1 if pid == 1 else .9)


@pytest.mark.parametrize("stop", [False, True])
def test_a_rename_at_the_first_look_is_copied_and_held_in_both_inspections(tmp_path, stop):
    import sqlite3
    from contextlib import closing
    from backend.api.v2 import decision_records, restored_passes, watch

    folder = tmp_path / "input"
    folder.mkdir()
    photo = folder / "part.jpg"
    photo.write_bytes(jpeg())
    original = photo.stat().st_ctime_ns
    options = dict(watch.Watch(folder="camera", publication="rename").model_dump(), quietSeconds=0)
    for name in ("first", "second"):
        root = tmp_path / name
        root.mkdir()
        with closing(sqlite3.connect(root / "receipt")) as db:
            db.row_factory = sqlite3.Row
            watch.initialize(db)
            db.execute("create table photos(id integer primary key,name text,result text)")
            decision_records.attach(db, tmp_path)
            db.execute("insert or ignore into mes.restored_revision values(1,1)")
            db.execute("insert into mes.restored_runs values(?,10000001)", (name,))
            db.commit()
            fd = os.open(folder, os.O_RDONLY)
            try:
                lying = restored_passes.lying(db, "camera", fd)
            finally:
                os.close(fd)
            watch.scan(root, db, folder, options, {".jpg"}, 4096, lying=lying)
            assert tuple(db.execute("select restore_hold,linked from arrivals").fetchone()) == (1, 0)
            if stop:
                db.execute("update watch_state set paused=1")
                db.commit()
                watch.admit_stopped(root, db, options, 4096, None)
            else:
                watch.scan(root, db, folder, options, {".jpg"}, 4096, lying=lying)
            assert (root / "10000001").read_bytes() == jpeg()
            assert restored_passes.hold(db, f"{name}-10000001")
            assert photo.stat().st_ctime_ns == original


def test_a_pause_keeps_the_copy_whose_row_was_stored_before_it(tmp_path, monkeypatch):
    import sqlite3
    from contextlib import closing
    from backend.api.v2 import watch

    folder = tmp_path / "input"
    folder.mkdir()
    options = dict(watch.Watch(folder="camera", publication="rename").model_dump(), quietSeconds=60)
    receipt = tmp_path / "receipt"
    with closing(sqlite3.connect(receipt)) as db:
        db.row_factory = sqlite3.Row
        watch.initialize(db)
        db.execute("create table photos(id integer primary key,name text,result text)")
        (folder / "first.jpg").write_bytes(jpeg())
        watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
        spool = db.execute("select spool from arrivals").fetchone()[0]
        (folder / "next.jpg").write_bytes(jpeg())
        secure = watch.secure

        def pause(*args, **kwargs):
            copy = secure(*args, **kwargs)
            with closing(sqlite3.connect(receipt)) as other, other:
                other.execute("update watch_state set paused=1")
            return copy

        monkeypatch.setattr(watch, "secure", pause)
        with pytest.raises(watch.Paused):
            watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
        copy, = {p.name for p in (tmp_path / watch.SPOOL).iterdir()} - {spool}
        watch.clean_spool(tmp_path, db)
        db.execute("update watch_state set paused=0")
        db.commit()
        monkeypatch.setattr(watch, "secure", secure)
        (folder / "next.jpg").unlink()
        watch.scan(tmp_path, db, folder, options, {".jpg"}, 4096)
        assert dict(db.execute("select name,spool from arrivals").fetchall()) == {"first.jpg": spool, "next.jpg": copy}


@pytest.mark.parametrize("earlier", [None, 0, -50])
def test_a_copy_waiting_at_the_time_of_a_restore_stays_held_when_the_watch_stops(tmp_path, earlier):
    import sqlite3
    from contextlib import closing
    from backend.api.v2 import decision_records, restored_passes, watch

    folder, root = tmp_path / "input", tmp_path / "run"
    folder.mkdir()
    root.mkdir()
    (folder / "part.jpg").write_bytes(jpeg())
    options = dict(watch.Watch(folder="camera", publication="rename").model_dump(), quietSeconds=0)
    with closing(sqlite3.connect(root / "receipt")) as db:
        db.row_factory = sqlite3.Row
        watch.initialize(db)
        db.execute("create table photos(id integer primary key,name text,result text)")
        decision_records.attach(db, tmp_path)
        watch.scan(root, db, folder, options, {".jpg"}, 4096)
        db.execute("update arrivals set restore_hold=?", (earlier,))
        db.execute("insert into mes.restored_revision values(1,100)")
        db.commit()
        watch.admit_stopped(root, db, options, 4096, None)
        assert restored_passes.marked(db, "run-1")
