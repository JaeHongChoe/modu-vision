"""Regression coverage for operating-model re-entry and input activity."""
import pytest

from backend.api.v2 import decision_reasons, field_evidence
from backend.tests.test_api_v2 import server  # noqa: F401

pytestmark = pytest.mark.usefixtures("line_passes")  # the pass path, which the product does not release yet


def test_old_field_evidence_cannot_open_a_redesignated_model():
    config = dict(key='["a"]', cutoff=.5, baseReason=None, goodOnly=False,
                  version=2, target=.05, reentryAt=100.)
    old = field_evidence.empty() | dict(caught=200, confirmedGood=100)
    gate = field_evidence.permission(config, old)
    assert gate["reason"] == "redesignation_confirmation_required"
    assert "목표 이내라고 확인할 수 없어" in decision_reasons.MESSAGES[gate["reason"]]
    assert gate["independentDefects"] == 200
    assert gate["reviewAllNormal"]


@pytest.mark.parametrize("last, state, stopped", [
    (None, "running", True),
    (50., "running", False),
    (40., "running", True),
    (None, "paused", False),
    (None, "stopped", False),
])
def test_input_status_at_deadline(last, state, stopped):
    from backend.api.v2.operations_status import input_status

    row = input_status("source", "a", "b", last, 30., 60, state, now=100.)
    assert row["inputStopped"] is stopped
    assert row["modelMismatch"]
    assert (row["lastPhotoAt"] is None) == (last is None)


@pytest.mark.usefixtures("opened_release")
def test_reentry_counts_only_new_confirmed_bundles(tmp_path):
    import time
    from backend.api.v2 import decision_records
    from backend.tests.test_field_evidence import config, confirm, inspect, seed_catches

    cfg = config("a")
    with decision_records.connection(tmp_path) as db:
        seed_catches(db, cfg, 97)
        assert not field_evidence.permission(cfg, field_evidence.read(db, cfg["key"]))["reviewAllNormal"]
        cfg = dict(cfg, reentryAt=time.time())
        repeated = inspect(db, cfg, "repeated", group="part-0")
        confirm(db, repeated, "NG")
        for i in range(97):
            row = inspect(db, cfg, f"new-{i:03}", group=f"new-part-{i:03}")
            assert row["fieldAssignment"]["suspended"] and row["fieldAssignment"]["stream"] == "held"
            confirm(db, row, "NG")
        held = field_evidence.permission(cfg, field_evidence.read(db, cfg["key"]))
        assert held["reviewAllNormal"] and held["reentryEvidence"]["caught"] == 97
        assert held["reentryEvidence"]["additionalZeroMissDefectsNeeded"] == 0
        confirm(db, inspect(db, cfg, "new-good", group="new-good"), "OK")
        opened = field_evidence.permission(cfg, field_evidence.read(db, cfg["key"]))
        assert not opened["reviewAllNormal"]
        assert opened["independentDefects"] == 194
        assert opened["reentryEvidence"]["missRateUpper95"] <= .05
        miss = inspect(db, cfg, "new-miss", group="new-miss", passed=True)
        confirm(db, miss, "NG")
        assert field_evidence.permission(cfg, field_evidence.read(db, cfg["key"]))["reviewAllNormal"]


@pytest.fixture(scope="module")
def camera_root(tmp_path_factory):
    # One migrated registration for the module-scoped server.
    return tmp_path_factory.mktemp("camera")


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("source", ["folder", "watch", "line"])
def test_a_b_a_holds_real_intake_paths(server, monkeypatch, tmp_path, source):
    from contextlib import contextmanager
    from io import BytesIO
    import os
    import threading
    from fastapi import Request, UploadFile
    from backend.api.v2 import decision_records, inspection, line_inference, store
    from backend.tests.test_api_v2 import png
    from backend.tests.test_field_evidence import config, seed_catches
    from backend.tests.test_inspection_carry import held_worker
    from backend.tests.test_operating_model import _project

    cfg = config("a")
    app, api = server
    _, _, rows, directory, _ = held_worker(server, monkeypatch, cfg)
    pid = directory.parent.name.rsplit("-", 1)[-1]
    project = _project(app, pid)
    base = f"/api/v2/projects/{pid}"
    with store.transaction(project) as state:
        for model in ("a", "b"):
            store.add_job(state, model, "training", last_state="done")
    from backend.tests.test_operating_model import seed_approved_dense_fixture, stand_in_weights
    for model in ("a", "b"):
        stand_in_weights(project, model)
        seed_approved_dense_fixture(project, model, tmp_path / "test-weights", monkeypatch)
    for model in ("a", "b", "a"):
        changed = api.put(f"{base}/models/{model}/active", json={"reason": "운영 확인"})
        assert changed.status_code == 200, changed.text
        if model == "a" and changed.json()["entry"]["previousModelId"] is None:
            with decision_records.connection(directory) as db:
                seed_catches(db, cfg, 97)

    if source == "line":
        request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
        request.state.scoped_project = project
        request.state.line_key_id = "test"
        monkeypatch.setattr(line_inference, "evaluate", lambda *args: dict(
            fieldScoreValid=True, fieldPhotoScore=.1, wouldPass=True, modelVerdict="OK", verdict="합격",
            policy=dict(fieldConfig=cfg), reasons=[]))
        # The first opening of the key store writes its tables, which takes over a second on a busy disk.
        decision = line_inference.infer(pid, "a", request, UploadFile(BytesIO(png()), filename="a.png"), 30)
        assert decision["verdict"] == "재검"
    else:
        inbox = tmp_path / "inbox"
        inbox.mkdir()
        (inbox / "photo.png").write_bytes(png())

        @contextmanager
        def registered(*args, **kwargs):
            fd = os.open(inbox, os.O_RDONLY)
            try:
                yield inspection.registry.OpenedFolder((inbox, fd))
            finally:
                os.close(fd)

        @contextmanager
        def registry(*args, **kwargs):
            yield None

        recorded = threading.Event()
        save = decision_records.run_record

        def record(*args, **kwargs):
            save(*args, **kwargs)
            recorded.set()

        monkeypatch.setattr(inspection.registry, "registered", registered)
        monkeypatch.setattr(inspection.registry, "registry", registry)
        monkeypatch.setattr(inspection.registry, "folder_id", lambda *_: None)
        monkeypatch.setattr(decision_records, "run_record", record)
        endpoint = "folder" if source == "folder" else "watch"
        body = {"folder": "input"}
        if source == "watch":
            body.update(quietSeconds=.1)
        start = api.post(f"{base}/models/a/inspections/{endpoint}", json=body)
        assert start.is_success, start.text
        try:
            assert recorded.wait(15)
            # The record is durable after the worker's transaction commits.
            run = start.json()["id"]
            with decision_records.connection(directory) as db:
                db.execute("begin immediate")
            decision = next(value for value in rows().values() if value.get("runId") == run)
            assert decision["verdict"] == "재검"
        finally:
            if source == "watch":
                api.post(f"{base}/inspections/{start.json()['id']}/cancel")

    assert decision["fieldAssignment"]["reason"] == field_evidence.REENTRY_REASON
    assert decision["fieldAssignment"]["stream"] == "held"


@pytest.mark.usefixtures("opened_release")
def test_line_input_stop_queues_once_then_rearms(server, monkeypatch):
    from pathlib import Path
    from types import SimpleNamespace
    from backend.api.v2 import decision_records, line_keys, operations_status, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    project = _project(app, pid)
    folder = Path(project["project_dir"]).parent
    base = f"/api/v2/projects/{pid}"
    clock = SimpleNamespace(time=lambda: 100.)
    monkeypatch.setattr(line_keys, "time", clock)
    monkeypatch.setattr(operations_status, "time", clock)
    monkeypatch.setenv("MODU_INPUT_EXPECTED_INTERVAL_SECONDS", "60")
    key = line_keys.issue(folder, pid, "test", "입고 라인")["id"]
    with store.transaction(project) as state:
        store.add_job(state, "b", "training", last_state="done")
        state["activeModelId"] = "b"
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.hook values(1,'unused','test')")
    line_keys.record_photo(folder, key, "a", 105.)
    assert not operations_status.status(project, now=500.)["lineKeys"][0]["inputStopped"]
    assert line_keys.configure(folder, pid, key, "test", "새 라인", True)
    clock.time = lambda: 164.
    response = api.get(base + "/operations-status").json()
    assert response["activeModelId"] == "b"
    assert response["lineKeys"][0]["displayName"] == "새 라인"
    assert response["lineKeys"][0]["modelMismatch"] and not response["lineKeys"][0]["inputStopped"]
    clock.time = lambda: 165.
    operations_status.queue_alerts(project)
    operations_status.queue_alerts(project)
    assert api.get(base + "/operations-status").json()["lineKeys"][0]["inputStopped"]
    assert api.get("/api/v2/home").json()["items"][0]["latestFieldNotice"]["type"] == "input_stopped"
    line_keys.record_photo(folder, key, "b", 180.)
    operations_status.queue_alerts(project, now=180.)
    operations_status.queue_alerts(project, now=240.)
    assert line_keys.revoke(folder, pid, key, "test")
    operations_status.queue_alerts(project, now=300.)
    with decision_records.connection(store.v2_dir(project)) as db:
        assert db.execute("select count(*) from mes.outbox where json_extract(body,'$.type')='input_stopped'").fetchone() == (2,)
    assert not operations_status.status(project, now=300.)["lineKeys"][0]["inputStopped"]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("damaged", ["name", "error"])
def test_one_damaged_text_of_a_line_key_hides_no_line_and_stops_no_alert(server, monkeypatch, damaged):
    """One byte that is not UTF-8 in the name or the error text of a line: the page answers, the alerts of that line and of
    the project's other line leave, and a person can repair it as usual."""
    import json
    from pathlib import Path
    import time
    from backend.api.v2 import decision_records, line_keys, operations_status, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    project = _project(app, pid)
    folder, base = Path(project["project_dir"]).parent, f"/api/v2/projects/{pid}"
    monkeypatch.setenv("MODU_INPUT_EXPECTED_INTERVAL_SECONDS", "60")
    broken, sound = (line_keys.issue(folder, pid, "test", name, True)["id"] for name in ("입고 라인", "출고 라인"))
    line_keys.set_error(folder, broken, 1., "모델 오류")
    table, column = dict(name=("key_settings", "name"), error=("key_errors", "message"))[damaged]
    with line_keys.connect(folder) as db:
        text, = db.execute(f"select cast({column} as blob) from {table} where id=?", (broken,)).fetchone()
        db.execute(f"update {table} set {column}=cast(? as text) where id=?", (text[:4] + b"\xff" + text[5:], broken))
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.hook values(1,'unused','test')")

    operations_status.queue_alerts(project, now=time.time() + 120)
    with decision_records.connection(store.v2_dir(project)) as db:
        told = [json.loads(row[0]) for row in db.execute("select body from mes.outbox order by id")]
    assert sorted(notice["inputId"] for notice in told if notice["type"] == "input_stopped") == sorted([broken, sound])

    def page():
        response = api.get(base + "/operations-status")
        assert response.status_code == 200 and "\ufffd" not in response.text, response.text
        return {row["id"]: row for row in response.json()["lineKeys"]}

    def listed():
        rows = api.get(base + "/inference-keys").raise_for_status().json()["items"]
        return {row["id"]: row for row in rows}

    rows, keys = page(), listed()
    assert rows[sound]["displayName"] == keys[sound]["name"] == line_keys.key_name(folder, sound) == "출고 라인"
    assert rows[sound]["stopReason"] is None and rows[broken]["canResume"]
    unreadable = damaged == "name"
    assert rows[broken]["displayName"] == (f"이름을 읽을 수 없는 라인 {broken[:8]}" if unreadable else "입고 라인")
    assert rows[broken]["stopReason"].startswith("모델 오류" if unreadable else line_keys.DAMAGED_ERROR)
    # The administrator's list and what a photo of this line is recorded with: a key without a readable name.
    name = None if unreadable else "입고 라인"
    assert keys[broken]["name"] == line_keys.review(folder, pid, broken)["name"] == name
    assert line_keys.key_name(folder, broken) == name
    # The usual repair of each.
    if unreadable:
        api.put(base + f"/inference-keys/{broken}", json=dict(name="입고 라인", monitor=True),
                headers={line_keys.KEY_REVISION: keys[broken]["revision"]}).raise_for_status()
        assert listed()[broken]["name"] == page()[broken]["displayName"] == "입고 라인"
    else:
        assert line_keys.resume(folder, pid, broken, "test", seen=line_keys.error_number(folder, broken))
        assert page()[broken]["stopReason"] is None


def test_receiver_change_does_not_duplicate_a_queued_stop_or_lose_an_active_condition(server, monkeypatch):
    from backend.api.v2 import decision_records as records, operations_status, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    project = _project(app, pid)
    directory = store.v2_dir(project)
    path = f"/api/v2/projects/{pid}/decision-webhook"
    monkeypatch.setattr(records.webhook_transport, "destination", lambda _: None)
    monkeypatch.setattr(records.webhook_transport, "post", lambda *_: 204)
    watch = dict(id="input", modelId=None, lastPhotoAt=None, expectedIntervalSeconds=60, inputStopped=True)
    monkeypatch.setattr(operations_status, "status", lambda *_, **__: {
        "watches": [watch], "lineKeys": [], "storageIssues": ["backup_failed"],
    })
    api.put(path, json={"url": "https://localhost/first"}).raise_for_status()
    operations_status.queue_alerts(project)
    assert api.get(path).json()["pendingCount"] == 2
    api.put(path, json={"url": None}).raise_for_status()
    api.put(path, json={"url": "https://localhost/second"}).raise_for_status()
    operations_status.queue_alerts(project)
    with records.connection(directory) as db:
        assert db.execute("select id from mes.outbox order by id").fetchall() == [(1,), (2,)]
    records.deliver(directory)
    api.put(path, json={"url": "https://localhost/third"}).raise_for_status()
    operations_status.queue_alerts(project)
    with records.connection(directory) as db:
        assert db.execute("select id from mes.outbox order by id").fetchall() == [(2,), (3,)]


def test_watch_reception_and_intentional_pause_use_fake_clock(server, tmp_path, monkeypatch):
    import json
    import os
    import sqlite3
    from types import SimpleNamespace
    from backend.api.v2 import inspection, operations_status, watch
    from backend.tests.test_api_v2 import create, png
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    project = _project(app, pid)
    root = inspection.home(project) / "run"
    root.mkdir(parents=True)
    params = watch.Watch(folder="input", quietSeconds=.1, expectedIntervalSeconds=15).model_dump()
    recipe = dict(watch=params, modelId="a", createdAt=operations_status.timestamp(100.))
    def watch_record(jid):
        assert jid == root.name
        return dict(kind="inspection", project_key=project["project_dir"], state="running")

    monkeypatch.setattr(inspection, "ledger", lambda: SimpleNamespace(record=watch_record))
    clock = SimpleNamespace(time=lambda: 101.)
    monkeypatch.setattr(watch, "time", clock)
    inbox = tmp_path / "input"
    inbox.mkdir()
    (inbox / "photo.png").write_bytes(png())
    with sqlite3.connect(root / "run.sqlite") as db:
        db.row_factory = sqlite3.Row
        watch.initialize(db)
        db.execute("create table run(spec text)")
        db.execute("create table photos(id integer primary key,name text,result text)")
        db.execute("insert into run values(?)", (json.dumps(recipe),))
        db.commit()
        fd = os.open(inbox, os.O_RDONLY)
        try:
            watch.scan(root, db, ".", params, {".png"}, 65536, dir_fd=fd)
            clock.time = lambda: 102.
            watch.scan(root, db, ".", params, {".png"}, 65536, dir_fd=fd)
        finally:
            os.close(fd)
        row, = operations_status.status(project, now=116.)["watches"]
        assert db.execute("select receivedAt from snapshots").fetchone()[0] == pytest.approx(101.)
        assert row["lastPhotoAt"] == operations_status.timestamp(102.)
        assert row["modelMismatch"] and not row["inputStopped"]
        assert operations_status.status(project, now=117.)["watches"][0]["inputStopped"]
        db.execute("update watch_state set paused=1")
        db.commit()
        assert not operations_status.status(project, now=200.)["watches"][0]["inputStopped"]
        db.execute("update watch_state set paused=0")
        db.execute("update input_activity set resumed=200.")
        db.commit()
        assert not operations_status.status(project, now=214.)["watches"][0]["inputStopped"]
        assert operations_status.status(project, now=215.)["watches"][0]["inputStopped"]


def test_model_change_before_line_publication_holds_non_field_pass(server, monkeypatch):
    from backend.api.v2 import decision_records, line_inference, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    project = _project(app, create(api))
    with store.transaction(project) as state:
        state["activeModelId"] = "replacement"
    saved = []
    monkeypatch.setattr(decision_records, "save", lambda db, item: saved.append(item.copy()))
    line_inference.record_line(project, {"modelId": "previous", "verdict": "합격"},
                               region_revision=None, wait_limit=None, deadline=None, answering=False)
    assert saved[0]["verdict"] == "재검" and saved[0]["reasons"] == ["model_not_designated"]


def test_model_change_during_line_inference_keeps_a_reject(server, monkeypatch):
    from backend.api.v2 import decision_records, line_inference, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    project = _project(app, create(api))
    with store.transaction(project) as state:
        state["activeModelId"] = "replacement"
    saved = []
    monkeypatch.setattr(decision_records, "save", lambda db, item: saved.append(item.copy()))
    admitted = ("previous", 0)
    line_inference.record_line(project, {"modelId": "previous", "verdict": "불합격", "modelVerdict": "NG",
                                         "reasons": ["model_reject"]}, admission=admitted,
                               region_revision=None, wait_limit=None, deadline=None, answering=False)
    line_inference.record_line(project, {"modelId": "previous", "verdict": "합격", "modelVerdict": "OK",
                                         "reasons": []}, admission=admitted,
                               region_revision=None, wait_limit=None, deadline=None, answering=False)
    assert saved[0]["verdict"] == "불합격" and saved[0]["reasons"] == ["model_reject"]
    assert saved[1]["verdict"] == "재검" and saved[1]["reasons"] == ["model_not_designated"]


def test_carried_photo_can_link_fresh_bundles_without_adding_a_confirmed_verdict(tmp_path):
    from backend.api.v2 import decision_records
    from backend.tests.test_field_evidence import config, confirm, inspect

    cfg = config("a")
    with decision_records.connection(tmp_path) as db:
        first = inspect(db, cfg, "first", group="one", digest="first-image")
        other = inspect(db, cfg, "other", group="two", digest="second-image")
        confirm(db, first, "NG")
        confirm(db, other, "NG")
        bridge = inspect(db, cfg, "bridge", group="two", digest="first-image")
        bridge["decisionSourceRun"] = "previous"
        rows = [first, other, bridge]
        assert field_evidence.summarize(rows)["caught"] == 1
        assert field_evidence.summarize_reentry(rows, 1)["caught"] == 1
        first["fieldAssignment"]["receivedAt"] = 0
        assert field_evidence.summarize_reentry(rows, 1)["caught"] == 0


def test_live_copy_preserves_original_basename(tmp_path):
    import os
    import sqlite3
    from backend.api.v2 import inspection

    root = tmp_path / "run"
    root.mkdir()
    (root / "1").write_bytes(b"photo")
    output = tmp_path / "output"
    output.mkdir()
    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        db.execute("create table photos(id, name, result, decision)")
        db.execute("create table snapshots(pid, copied)")
        db.execute("insert into photos values(1, ?, ?, null)", ("sub/사진 원본.png", '{"verdict":"REVIEW"}'))
        db.execute("insert into snapshots values(1,0)")
        fd = os.open(output, os.O_RDONLY)
        try:
            inspection.copy_watch_results(root, db, fd, opened=None)
        finally:
            os.close(fd)
        assert db.execute("select copied from snapshots").fetchone()[0] == 1
    assert (output / "재검" / "run-1-사진 원본.png").read_bytes() == b"photo"


def test_live_sorting_copies_class_names_separately_from_verdicts_and_keeps_review_blocks(tmp_path):
    import json
    import os
    import sqlite3
    from backend.api.v2 import inspection

    root = tmp_path / "run"
    root.mkdir()
    output = tmp_path / "output"
    output.mkdir()
    names = ["구리색", "합격", "NG", "재검", "../바깥", "..%2F바깥", "가" * 100, "가" * 99 + "나"]
    recipe = {"mode": "sorting", "classes": names}
    with sqlite3.connect(":memory:") as db:
        db.row_factory = sqlite3.Row
        db.execute("create table photos(id, name, result, decision)")
        db.execute("create table snapshots(pid, copied)")
        db.execute("create table evidence(pid, details)")
        for i, label in enumerate([*names, "구리색", "구리색", "구리색", "구리색", "기록에 없는 종류"], 1):
            (root / str(i)).write_bytes(str(i).encode())
            result = dict(prediction=label, verdict="REVIEW" if i in (9, 10) else None)
            if i == 11:
                result["processingError"] = "unreadable"
            if i == 12:
                db.execute("insert into evidence values(?, ?)", (i, json.dumps({"needsReview": True})))
            db.execute("insert into photos values(?, ?, ?, ?)",
                       (i, f"{i}.jpg", json.dumps(result), "NG" if i in (10, 11) else None))
            db.execute("insert into snapshots values(?, 0)", (i,))
        fd = os.open(output, os.O_RDONLY)
        try:
            inspection.copy_watch_results(root, db, fd, recipe=recipe, opened=None)
            inspection.copy_watch_results(root, db, fd, recipe=recipe, opened=None)
        finally:
            os.close(fd)
        assert db.execute("select sum(copied) from snapshots").fetchone()[0] == 13
    actual = {int(p.read_bytes()): p.parent.name for p in output.glob("*/*.jpg")}
    assert set(actual) == set(range(1, 14))
    assert [actual[i] for i in range(1, 7)] == [
        "분류 · 구리색", "분류 · 합격", "분류 · NG", "분류 · 재검", "분류 · ..%2F바깥", "분류 · ..%252F바깥",
    ]
    assert actual[7] != actual[8] and all(actual[i].startswith("분류 · 가") for i in (7, 8))
    assert actual[10] == "분류 · NG"
    assert all(actual[i] == "재검" for i in (9, 11, 12, 13))
    assert not (output / "합격").exists() and not (output / "불합격").exists()


@pytest.mark.usefixtures("opened_release")
def test_operational_alerts_reach_receiver_once_after_retry(server, tmp_path, monkeypatch):
    from collections import Counter
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from pathlib import Path
    from types import SimpleNamespace
    from urllib.parse import urlsplit
    import json
    import ssl
    import sys
    import subprocess
    import threading

    from backend import webhook_transport as transport
    from backend.api.v2 import decision_records, lifecycle, operations_status, store
    from backend.tests.test_api_v2 import create, imported, png, train
    from backend.tests.test_operating_model import _project

    app, api = server
    project_id = create(api)
    imported(api, project_id)
    model = train(api, project_id)["modelId"]
    project = _project(app, project_id)
    api_path = f"/api/v2/projects/{project_id}"
    directory = store.v2_dir(project)
    root = Path(project["project_dir"]).parent.parent
    backup = root / "backups"
    backup.mkdir(exist_ok=True)
    marker = backup / "last-scheduled-failure"
    marker.touch()
    monkeypatch.setenv("MODU_BACKUP_MAX_AGE_SECONDS", "60")
    monkeypatch.setattr(lifecycle, "capacity", lambda _: (1000, 1, 10))
    monkeypatch.setattr(operations_status, "catalog_state", lambda _: {"jobs": {}})
    monkeypatch.setattr(operations_status, "watch_sources", lambda *_, **__: [
        dict(id="watch", state="stopped", stopReason="실시간 검사가 중지되었습니다.",
             modelId=None, modelMismatch=False, lastPhotoAt=None, inputStopped=False,
             expectedIntervalSeconds=60, canResume=True),
    ])
    monkeypatch.setattr(operations_status.line_keys, "input_sources", lambda *_: [
        ("line", False, 1, None, None, "시험 라인", None, 0),
    ])
    before = api.get(api_path + "/operations-status").json()
    assert len(before["storageIssues"]) == 3 and before["lineKeys"][0]["inputStopped"]
    assert before["watches"][0]["stopReason"]
    payloads = []
    destinations = []
    ids = Counter()
    types = Counter()

    entered = threading.Event()
    release = threading.Event()

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            payloads.append(body)
            destinations.append(self.path)
            delivery = self.headers["X-Modu-Delivery-Id"]
            ids[delivery] += 1
            types[(body["type"], body.get("inputType"))] += 1
            if not entered.is_set():
                entered.set()
                release.wait(timeout=20)
            self.send_response(503 if delivery == "202" or ids[delivery] == 1 else 204)
            self.end_headers()

        def log_message(self, *_):
            pass

    key, cert = tmp_path / "listener.key", tmp_path / "listener.crt"
    subprocess.run([
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
        "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
        "-keyout", str(key), "-out", str(cert),
    ], check=True, capture_output=True)
    ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ssl_context.load_cert_chain(cert, key)
    monkeypatch.setenv("SSL_CERT_FILE", str(cert))
    # Exercise the real HTTPS client with a local listener. Production admission
    # deliberately rejects destinations on the server's own addresses.
    monkeypatch.setattr(transport, "destination", lambda url: (urlsplit(url), "127.0.0.1"))
    monkeypatch.setattr(transport, "post", transport._post)

    with HTTPServer(("127.0.0.1", 0), Receiver) as receiver:
        receiver.socket = ssl_context.wrap_socket(receiver.socket, server_side=True)
        thread = threading.Thread(target=receiver.serve_forever)
        thread.start()
        try:
            configured = api.put(api_path + "/decision-webhook", json={
                "url": f"https://localhost:{receiver.server_port}/",
            })
            assert configured.status_code == 200, configured.text
            system_time = decision_records.time
            clock = SimpleNamespace(time=lambda: system_time.time())
            monkeypatch.setattr(decision_records, "time", clock)

            for tick in (1000., 2000., 3000.):
                clock.time = lambda tick=tick: tick
                operations_status.queue_alerts(project, now=tick)
                if tick == 1000.:
                    # Include an old-format notice already waiting during upgrade.
                    with decision_records.connection(directory) as db:
                        db.execute("""update mes.outbox set body=json_set(body,
                                   '$.inputName','시험 라인','$.message','이전 진단 내용')
                                   where json_extract(body,'$.inputType')='line'""")
                    sender = threading.Thread(target=decision_records.deliver, args=(directory,))
                    sender.start()
                    try:
                        assert entered.wait(10)
                        clock.time = lambda: tick + 86400
                        decision_records.deliver(directory)
                        assert sum(ids.values()) == 1
                        clock.time = lambda: tick
                        prediction = api.post(api_path + f"/models/{model}/predict",
                                              files={"file": ("sample.png", png())})
                        assert prediction.is_success and prediction.json()["prediction"]
                    finally:
                        release.set()
                        sender.join(10)
                    assert not sender.is_alive()
                    for _ in range(4):
                        decision_records.deliver(directory)
                elif tick == 2000.:
                    # Replace the delivery process while all five notices are pending.
                    subprocess.run([sys.executable, "-c", """
from pathlib import Path
import sys
from urllib.parse import urlsplit
from backend import webhook_transport
from backend.api.v2 import decision_records
from types import SimpleNamespace
decision_records.time = SimpleNamespace(time=lambda: 2000.)
webhook_transport.destination = lambda url: (urlsplit(url), "127.0.0.1")
webhook_transport.post = webhook_transport._post
for _ in range(5):
    decision_records.deliver(Path(sys.argv[1]))
""", str(directory)], check=True, timeout=60)
                else:
                    for _ in range(5):
                        decision_records.deliver(directory)
            expected = {
                ("input_stopped", "watch"), ("input_stopped", "line"),
                ("backup_failed", None), ("backup_overdue", None), ("low_disk_space", None),
            }
            for payload in payloads:
                assert "inputName" not in payload
                assert "시험 라인" not in json.dumps(payload, ensure_ascii=False)
                assert payload["message"] != "이전 진단 내용"
            assert set(types) == expected
            assert set(types.values()) == {2}
            assert len(ids) == 5 and set(ids.values()) == {2}
            response = api.get(api_path + "/operations-status").json()
            assert set(response["storageIssues"]) == {kind for kind, source in expected if source is None}
            assert response["watches"][0]["stopReason"] and response["lineKeys"][0]["inputStopped"]
            webhook = api.get(api_path + "/decision-webhook").json()
            assert webhook["pendingCount"] == 0
            statuses = Counter(row["status"] for row in webhook["attempts"])
            assert statuses[204] == 5 and statuses[503] in (4, 5) and sum(statuses.values()) == 10
            with monkeypatch.context() as patch:
                patch.setattr(operations_status, "status", lambda *_, **__: {
                    "watches": [], "lineKeys": [], "storageIssues": [],
                })
                operations_status.queue_alerts(project)
            for tick in (4000., 5000., 6000.):
                clock.time = lambda tick=tick: tick
                operations_status.queue_alerts(project, now=tick)
                for _ in range(5):
                    decision_records.deliver(directory)
            assert len(ids) == 10 and set(ids.values()) == {2}
            assert set(types.values()) == {4}

            with decision_records.connection(directory) as db:
                stale = json.dumps({"type": "input_stopped", "message": "이전 진단 내용"})
                db.execute("insert into mes.failed_alerts values(?,?,?,?,?)",
                           (201, "input_stopped", stale, "2026-01-01", 10))
            retry = api_path + "/operations-status/alerts/201/retry"
            assert api.put(api_path + "/decision-webhook", json={"url": None}).is_success
            assert api.post(retry).status_code == 409
            assert api.put(api_path + "/decision-webhook", json={
                "url": f"https://localhost:{receiver.server_port}/replacement",
            }).is_success
            assert api.post(retry).status_code == 202
            release.clear()
            entered.clear()
            sender = threading.Thread(target=decision_records.deliver, args=(directory,))
            sender.start()
            try:
                assert entered.wait(10)
                decision_records.deliver(directory)
                prediction = api.post(api_path + f"/models/{model}/predict",
                                      files={"file": ("sample.png", png())})
                assert prediction.is_success
            finally:
                release.set()
                sender.join(10)
            assert not sender.is_alive()
            assert ids["201"] == 1 and destinations[-1] == "/replacement"
            assert payloads[-1] == {"type": "input_stopped", "message": "검사 입력 상태를 확인하십시오."}

            # A legacy failed notice has only its durable failure time. Advance
            # the clock across several restarts of the database connection.
            start = 20000.
            with decision_records.connection(directory) as db:
                stale = json.dumps(dict(type="input_stopped", inputName="합성 이름", detail="이전 진단"))
                db.execute("insert into mes.failed_alerts values(?,?,?,?,?)",
                           (202, "input_stopped", stale, operations_status.timestamp(start), 10))
            for tick, expected in [(start + 3599, 0), (start + 3600, 1), (start + 200, 1),
                                   (start + 7 * 86400 - 1, 2), (start + 7 * 86400, 2)]:
                clock.time = lambda tick=tick: tick
                decision_records.deliver(directory)
                decision_records.deliver(directory)
                assert ids["202"] == expected
            assert "detail" not in payloads[-1] and "inputName" not in payloads[-1]
            with decision_records.connection(directory) as db:
                assert db.execute("select count(*) from mes.failed_alerts where id=202").fetchone() == (1,)
                assert db.execute("select count(*) from mes.outbox where id=202").fetchone() == (0,)
                # The duplicate is not a verdict delivery. Only the third consecutive
                # frame queues an alert, without the file or registered folder name.
                spec = dict(projectId=project_id, modelId=model, folder="입력 폴더", watch=dict(publication="settled"))
                for i in (2, 3, 4):
                    decision_records.skipped_frame(db, root / "watch", spec, i, "반복.png", "a" * 64,
                                                   operations_status.timestamp(tick), i == 3, tick - 5)
                assert db.execute("select count(*) from mes.outbox").fetchone() == (1,)
            for attempt in (0., 3600.):
                clock.time = lambda: tick + attempt
                decision_records.deliver(directory)
            assert types[("frozen_camera", "watch")] == 2
            assert payloads[-1] == payloads[-2] == dict(
                type="frozen_camera", time=operations_status.timestamp(tick), project=project_id,
                inputId="watch", modelId=model, inputType="watch", consecutive=3, message=decision_records.FROZEN_CAMERA)
            assert api.get(api_path + "/decision-webhook").json()["pendingCount"] == 0
        finally:
            receiver.shutdown()
            thread.join()
            marker.unlink()


def test_exhausted_operational_alert_is_durable_and_can_be_retried(server, monkeypatch):
    import json

    from backend.api.v2 import decision_records, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    directory = store.v2_dir(_project(app, pid))
    base = f"/api/v2/projects/{pid}"
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'receiver','test-signing-key')")
        body = json.dumps(dict(type="input_stopped", project=pid, inputName="private",
                               message="old diagnostic"))
        delivery_id = db.execute("insert into mes.outbox(body,attempts) values(?,9)", (body,)).lastrowid
    sent = []

    def receive(_url, body, headers):
        sent.append((json.loads(body), headers["X-Modu-Delivery-Id"]))
        return 503 if len(sent) == 1 else 200

    monkeypatch.setattr(decision_records.webhook_transport, "post", receive)
    decision_records.deliver(directory)
    decision_records.deliver(directory)
    alerts = api.get(base + "/operations-status").json()["failedAlerts"]
    assert len(alerts) == 1
    assert alerts[0]["failedAt"] and alerts[0]["attempts"] == 10
    assert alerts[0]["deliveryId"] == delivery_id
    assert alerts[0]["type"] == "input_stopped"
    assert "private" not in str(alerts)

    retry = f"{base}/operations-status/alerts/{delivery_id}/retry"
    assert api.post(retry).status_code == 202
    assert api.post(retry).status_code == 404
    assert api.get(base + "/operations-status").json()["failedAlerts"] == []
    decision_records.deliver(directory)
    assert len(sent) == 2 and sent[0] == sent[1]
    payload, header = sent[1]
    assert header == str(delivery_id)
    assert "inputName" not in payload and payload["message"] != "old diagnostic"


def test_concurrent_dispatch_claims_one_attempt_and_filters_legacy_message(tmp_path, monkeypatch):
    import json
    import threading
    from concurrent.futures import ThreadPoolExecutor
    from backend.api.v2 import decision_records

    entered = threading.Event()
    resume = threading.Event()
    sent = []

    def receive(url, payload, headers):
        sent.append((url, json.loads(payload), headers["X-Modu-Delivery-Id"]))
        entered.set()
        assert resume.wait(10)
        return 503

    body = json.dumps({"type": "input_stopped", "message": "이전 진단 내용", "inputName": "합성 입력"})
    with decision_records.connection(tmp_path) as db:
        db.execute("insert into mes.hook values(1,'local-fixture','fixture')")
        db.execute("insert into mes.outbox(id,body,attempts) values(17,?,9)", (body,))
    monkeypatch.setattr(decision_records.webhook_transport, "post", receive)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(decision_records.deliver, tmp_path)
        try:
            assert entered.wait(10)
            pool.submit(decision_records.deliver, tmp_path).result(3)
        finally:
            resume.set()
        first.result(3)
    assert sent == [("local-fixture", {"type": "input_stopped", "message": "검사 입력 상태를 확인하십시오."}, "17")]
    with decision_records.connection(tmp_path) as db:
        assert db.execute("select id,attempts from mes.failed_alerts").fetchall() == [(17, 10)]


def test_readmit_once_with_current_receiver_and_fresh_attempt_budget(server, monkeypatch):
    import json
    from concurrent.futures import ThreadPoolExecutor
    from backend.api.v2 import decision_records, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    directory = store.v2_dir(_project(app, pid))
    retry = f"/api/v2/projects/{pid}/operations-status/alerts/34/retry"
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.failed_alerts values(34,?,?,?,10)",
                   ("input_stopped", json.dumps({"type": "input_stopped", "message": "기존 진단"}), "2026-01-01"))
    assert api.post(retry).status_code == 409
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'replacement','fixture')")
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sorted(pool.map(lambda _: api.post(retry).status_code, range(4))) == [202, 404, 404, 404]
    received = []

    def post(url, body, headers):
        received.append((url, json.loads(body)["message"], headers["X-Modu-Delivery-Id"]))
        return 503

    monkeypatch.setattr(decision_records.webhook_transport, "post", post)
    for _ in range(12):
        with decision_records.connection(directory) as db:
            db.execute("update mes.outbox set due=0")
        decision_records.deliver(directory)
    assert received == [("replacement", "검사 입력 상태를 확인하십시오.", "34")] * 10
    with decision_records.connection(directory) as db:
        assert db.execute("select id,attempts from mes.failed_alerts").fetchall() == [(34, 10)]


def test_automatic_alert_readmission_respects_interval_and_first_failure(tmp_path):
    import json
    from backend.api.v2 import decision_records, operations_status

    with decision_records.connection(tmp_path) as db:
        db.execute("insert into mes.hook values(1,'local-receiver','synthetic')")
        now = 10 * 86400
        at = operations_status.timestamp(now - 3600)
        body = json.dumps(dict(type="backup_failed", project="sample"))
        db.executemany("insert into mes.failed_alerts values(?,'backup_failed',?,?,10)", [
            (1, body, at), (2, body, at), (3, body, operations_status.timestamp(now - 3599)),
        ])
        db.executemany("insert into mes.alert_first_failure values(?,?)", [
            (1, now - 4000), (2, now - 7 * 86400), (3, now - 4000),
        ])
        db.execute("insert into mes.alert_round_start values(?,?)", (3, now - 3599))
        decision_records.readmit_alerts(db, now)
        decision_records.readmit_alerts(db, now)
        assert db.execute("select id,body,attempts from mes.outbox").fetchall() == [(1, body, 0)]
        assert db.execute("select id from mes.failed_alerts order by id").fetchall() == [(2,), (3,)]


@pytest.mark.usefixtures("opened_release")
def test_line_publication_checks_the_current_stored_evaluation_minimum(server, monkeypatch):
    from backend.api.v2 import carried, decision_records, line_inference, store
    from backend.tests.drift_seed import WATCH_OFF
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    project = _project(app, create(api))
    carried.ensure(project)  # the route compares the project before it stores a line record; this case calls past it
    with store.transaction(project) as state:
        # A missing model record independently holds a pass. This case varies only the evidence.
        store.add_job(state, "current", "training", last_state="done")
        state["activeModelId"] = "current"
        state.update(WATCH_OFF)
    current_facts = {"split": "test", "defects": 30, "missed": 0}
    monkeypatch.setattr(line_inference.designation, "stored_pass_facts", lambda *_: current_facts)
    monkeypatch.setattr(decision_records, "save", lambda *_: None)

    def publish():
        item = {"modelId": "current", "verdict": "합격", "reasons": ["OK"],
                "policy": {"passCriterion": {"rule": "stored_evaluation", "facts": {"split": "test", "defects": 30, "missed": 0}}}}
        line_inference.record_line(project, item,
                                   region_revision=None, wait_limit=None, deadline=None, answering=False)
        return item

    assert publish()["verdict"] == "합격"
    current_facts["missed"] = 1
    assert publish()["verdict"] == "재검"
    current_facts["missed"] = 0
    with store.transaction(project) as state:
        state["autoPassMinimumDefects"] = 31
    assert publish()["verdict"] == "재검"
    with store.transaction(project) as state:
        state["autoPassException"] = {"modelId": "current", "enabled": True, "reason": "복수 확인 기록을 검토했습니다."}
    # An exception stored by an earlier version is a record only: no task type passes on it.
    assert publish()["verdict"] == "재검"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("source", ["upload", "folder", "watch", "line"])
@pytest.mark.parametrize(("change", "model_call", "expected"), [
    ("none", "OK", "합격"), ("minimum", "OK", "재검"), ("evaluation", "OK", "재검"),
    ("model", "OK", "재검"), ("model", "NG", "불합격"),
    ("rule", "OK", "재검"), ("rule", "NG", "불합격"),
])
def test_current_controls_at_publication(server, camera_root, monkeypatch, source, change, model_call, expected):
    tmp_path = camera_root
    import json
    import time
    from io import BytesIO
    from pathlib import Path
    from fastapi import Request, UploadFile

    from backend.api.v2 import inspection, line_inference, store
    from backend.tests.evaluation_record import with_measured_files
    from backend.tests.test_api_v2 import create, png
    from backend.tests.test_operating_model import _project, mark_designated, named_files, stand_in_weights

    app, api = server
    pid = create(api, task="detection")
    project = _project(app, pid)
    base, model = f"/api/v2/projects/{pid}", "job_publication"
    stand_in_weights(project, model)
    with store.transaction(project) as state:
        store.add_job(state, model, "training", last_state="done",
                      resultSummary=dict(split="test", defectivePhotos=30, photosWithMatchedDefect=30))
        store.add_job(state, "job_next", "training", last_state="done")
    for name in (model, "job_next"):
        with_measured_files(project, name)
    mark_designated(app.state.project_dir, pid, model)
    monkeypatch.setattr(inspection.routes, "_model", lambda *_, **kw: {})
    monkeypatch.setattr(inspection, "Detector", lambda *_: object())
    monkeypatch.setattr(inspection.carry, "runtime_identity", lambda *_: "fixture")
    admitted = dict(reviewThreshold=.5, passCriterion=dict(rule="stored_evaluation", facts=dict(split="test", defects=30, missed=0)))
    monkeypatch.setattr(inspection, "run_policy", lambda *_: admitted)
    if change == "rule":
        monkeypatch.setattr(inspection.routes, "_evaluate", lambda *_: dict(validationScores=[], defaultThreshold=.5))
    changed = []

    def during_scoring():
        if change == "minimum":
            revision = api.get(base + "/operations-status").json()["passCriterionRevision"]
            response = api.put(base + "/pass-criterion",
                               json=dict(expectedModelId=model, minimumDefects=31, reason="기준 상향",
                                         expectedRevision=revision))
            response.raise_for_status()
        elif change == "rule":
            api.patch(base, json={"reviewThreshold": .4}).raise_for_status()
        elif change == "evaluation":
            with store.edit_job(project, model) as entry:
                entry["resultSummary"]["photosWithMatchedDefect"] = 29
        elif change == "model":
            mark_designated(app.state.project_dir, pid, "job_next")
        changed.append(True)

    def predict(*_, **kw):
        during_scoring()
        return dict(verdict=model_call, boxes=[])

    if source == "line":
        def evaluate(*_):
            files = named_files(project, model)
            during_scoring()
            return dict(modelVerdict=model_call, verdict=inspection.LABEL[model_call], policy=admitted, reasons=[], **files)
        monkeypatch.setattr(line_inference, "evaluate", evaluate)
        request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
        request.state.scoped_project = project
        request.state.line_key_id = "fixture"
        def submit():
            return line_inference.infer(pid, model, request, UploadFile(BytesIO(png()), filename="part.png"), 10,
                                        idempotency_key="same-part", bundleId=None, partId=None)

        row = submit()
        assert row["modelId"] == model
        verdict = row["verdict"]
        if change == "none" and model_call == "OK":
            assert submit()["verdict"] == verdict
            api.patch(base, json={"missRateTarget": .02}).raise_for_status()
            refused = submit()
            assert (refused["verdict"], refused["reasons"]) == ("재검", ["pass_rule_changed"])
    else:
        monkeypatch.setattr(inspection.routes, "_predict", predict)
        camera = tmp_path / "input"
        camera.mkdir(exist_ok=True)
        (camera / "part.png").write_bytes(png())
        folders = tmp_path / "folders.json"
        folders.write_text(json.dumps({"input": {"camera": str(camera)}}))
        monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(folders))
        monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(camera))
        post = base + f"/models/{model}/inspections/{source}"
        if source == "upload":
            response = api.post(post, files={"files": ("part.png", png())})
        else:
            body = dict(folder="camera")
            if source == "watch":
                body.update(quietSeconds=.1, publication="rename")
            response = api.post(post, json=body)
        response.raise_for_status()
        run = base + "/inspections/" + response.json()["id"]
        try:
            deadline = time.monotonic() + 15
            while not (rows := api.get(run + "/photos").json()["items"]):
                assert time.monotonic() < deadline, api.get(run).json()
                time.sleep(.05)
            verdict = inspection.LABEL[rows[0]["verdict"]]
        finally:
            if source == "watch":
                api.post(run + "/cancel").raise_for_status()
                while api.get(run).json()["state"] not in ("completed", "aborted", "failed"):   # the next case opens this folder
                    assert time.monotonic() < deadline + 20, api.get(run).json()
                    time.sleep(.05)
    assert changed == [True]
    assert verdict == expected
    if change == "none" and expected == "합격":
        import csv
        from io import StringIO

        response = api.get(base + "/decisions", params={"format": "csv"})
        response.raise_for_status()
        exported, = list(csv.DictReader(StringIO(response.content.decode("utf-8-sig"))))
        assert exported["자동 합격 기준"] == "저장 평가 기준 충족"
        assert exported["자동 합격 예외 사유"] == ""


@pytest.mark.parametrize("kind", [
    "reject_suspended", "drift_alert", "frozen_camera", "pass_copy_missing", "line_pass_withdrawn", "passes_changed",
])
def test_quality_webhook_alerts_keep_their_body_and_delivery_id_on_retry(server, monkeypatch, kind):
    import json

    from backend.api.v2 import decision_records, notice_body, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    directory = store.v2_dir(_project(app, pid))
    base = f"/api/v2/projects/{pid}/operations-status"
    # The fields this kind of notice is made with (``notice_body.ALERTS``).
    fields = dict(type=kind, project=pid, modelId="active", message="판정 기준을 확인하십시오.")
    body = json.dumps({key: value for key, value in fields.items() if key in notice_body.ALERTS[kind]})
    if kind == "frozen_camera":
        body = json.dumps(dict(type=kind, project=pid, modelId="active", message=decision_records.FROZEN_CAMERA,
                               inputType="watch", consecutive=3), ensure_ascii=False)
    sent = []

    def receive(_url, payload, headers):
        sent.append((payload, headers["X-Modu-Delivery-Id"], headers["X-Modu-Signature"]))
        return 503 if len(sent) == 1 else 204

    monkeypatch.setattr(decision_records.webhook_transport, "post", receive)
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'receiver','test-signing-key')")
        delivery = db.execute("insert into mes.outbox(body,attempts) values(?,9)", (body,)).lastrowid
    decision_records.deliver(directory)
    decision_records.deliver(directory)
    assert len(sent) == 1
    failed, = api.get(base).json()["failedAlerts"]
    assert failed["deliveryId"] == delivery and failed["type"] == kind
    assert failed["attempts"] == 10 and failed["failedAt"]
    assert "modelId" not in failed and "message" not in failed
    with decision_records.connection(directory) as db:
        assert db.execute("select id from mes.alert_first_failure").fetchall() == [(delivery,)]
    retry = f"{base}/alerts/{delivery}/retry"
    assert api.post(retry).status_code == 202
    assert api.post(retry).status_code == 404
    decision_records.deliver(directory)
    assert len(sent) == 2 and sent[0] == sent[1]
    assert sent[1][:2] == (body.encode(), str(delivery))
    history = api.get(f"/api/v2/projects/{pid}/decision-webhook").json()["attempts"]
    assert [(a["deliveryId"], a["type"], a["attempt"], a["status"]) for a in history] == [
        (delivery, kind, 1, 204), (delivery, kind, 10, 503),
    ]
    assert api.get(base).json()["failedAlerts"] == []
    with decision_records.connection(directory) as db:
        assert db.execute("select count(*) from mes.alert_first_failure").fetchone()[0] == 0


# The ledger keeps only the last twenty attempts. Exercise all kinds while retaining the legacy row.
@pytest.mark.parametrize("half", [0, 1])
def test_webhook_attempts_distinguish_alerts_from_decisions_and_tests_after_upgrade(server, monkeypatch, half):
    import json

    from backend.api.v2 import decision_records as records, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    directory = store.v2_dir(_project(app, pid))
    path = f"/api/v2/projects/{pid}/decision-webhook"
    received = []

    def post(_address, data, headers):
        received.append((int(headers["X-Modu-Delivery-Id"]), json.loads(data)))
        return 204

    monkeypatch.setattr(records.webhook_transport, "post", post)
    with records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'receiver','test-signing-key')")
        # Simulate an installation whose rows have no kind. Reopening it must not
        # turn a past success into evidence for a stop notice or a test.
        db.execute("drop table mes.delivery_attempts")
        db.execute("""create table mes.delivery_attempts(id integer primary key, outbox_id integer,
                      at text, attempt integer, http_status integer, error text)""")
        db.execute("insert into mes.delivery_attempts values(1,901,'2026-01-01T00:00:00Z',1,204,null)")
    row, = api.get(path).json()["attempts"]
    assert row["type"] is None and row["deliveryId"] == 901 and row["status"] == 204
    with records.connection(directory) as db:
        assert "kind" not in {column[1] for column in db.execute("pragma mes.table_info(delivery_attempts)")}

    queued = api.post(path + "/test")
    assert queued.status_code == 202
    expected = {queued.json()["deliveryId"]: "test"}
    with records.connection(directory) as db:
        payloads = [
            ({"decisionId": "synthetic", "overrideHistory": []}, "decision"),
            # Another decision: of two notices about one decision only the newer one is sent.
            ({"decisionId": "synthetic-2", "overrideHistory": [{}]}, "decision"),
            ({"type": "not-a-known-kind"}, None),
            ({}, None),
            *[({"type": kind}, kind) for kind in sorted(records.RETRYABLE_ALERTS)[half::2]],
        ]
        for notice, kind in payloads:
            oid = db.execute("insert into mes.outbox(body) values(?)", (json.dumps(notice),)).lastrowid
            expected[oid] = kind
    for _ in expected:
        records.deliver(directory)
    assert [key for key, _ in received] == list(expected)
    for (_, sent), (stored, _) in zip(received[1:3], payloads):
        assert type(sent.pop("noticeRevision")) is int and sent == stored
    attempts = api.get(path).json()["attempts"]
    assert len(attempts) == len(expected) + 1
    assert attempts[-1] == row
    assert {a["deliveryId"]: a["type"] for a in attempts[:-1]} == expected
    assert all(a["status"] == 204 and a["attempt"] == 1 for a in attempts)
    assert all(field not in json.dumps(attempts) for field in ("not-a-known-kind", "synthetic", "overrideHistory"))
    with records.connection(directory) as db:
        db.execute("update mes.delivery_attempts set kind='unrecognized' where outbox_id=901")
    assert api.get(path).json()["attempts"] == attempts


def test_replacing_a_webhook_only_drops_the_confirmed_decisions_and_tests(server, monkeypatch):
    import json
    from backend.api.v2 import decision_records as records, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    directory = store.v2_dir(_project(app, pid))
    path = f"/api/v2/projects/{pid}/decision-webhook"
    monkeypatch.setattr(records.webhook_transport, "destination", lambda _: None)
    body = {"url": "https://localhost/quality"}
    api.put(path, json=body).raise_for_status()

    def reviewed():
        reply = api.get(path)
        return {key: reply.headers[key] for key in (records.QUEUE_REVISION, records.HOOK_REVISION)}

    initial = reviewed()
    api.post(path + "/test").raise_for_status()
    first = reviewed()
    assert first[records.HOOK_REVISION] == initial[records.HOOK_REVISION]
    assert first[records.QUEUE_REVISION] != initial[records.QUEUE_REVISION]
    for target in ({"url": None}, body):
        rejected = api.put(path, headers=initial, json=target)
        assert rejected.status_code == 412 and rejected.json()["code"] == "delivery_queue_changed"
        assert api.get(path).json()["pendingCount"] == 1
        assert reviewed() == first

    # Repeated attempts do not change what will be discarded, but a new row with the same
    # total does. The first delivery attempt must not be a prerequisite for retaining an alert.
    monkeypatch.setattr(records.webhook_transport, "post", lambda *_: 503)
    records.deliver(directory)
    assert reviewed() == first
    with records.connection(directory) as db:
        db.execute("delete from mes.outbox")
        db.execute("insert into mes.outbox(body) values(?)", (json.dumps({"decisionId": "sample"}),))
    assert api.get(path).json()["pendingCount"] == 1
    assert api.put(path, headers=first, json=body).status_code == 412
    with records.connection(directory) as db:
        ids = [db.execute("insert into mes.outbox(body) values(?)", (json.dumps({"type": kind}),)).lastrowid
               for kind in sorted(records.RETRYABLE_ALERTS)]
    api.post(path + "/test").raise_for_status()
    assert api.get(path).json()["pendingCount"] == len(ids) + 2
    api.put(path, headers=reviewed(), json={"url": None}).raise_for_status()
    state = api.get(path).json()
    assert not state["enabled"] and state["pendingCount"] == len(ids) and state["attempts"] == []
    status = f"/api/v2/projects/{pid}/operations-status"
    disabled = api.get(status).json()
    assert not disabled["retryingAlerts"] and disabled["webhookBlocked"]
    assert [r["deliveryId"] for r in disabled["heldAlerts"]] == list(reversed(ids))
    assert all(r["attempts"] == 0 for r in disabled["heldAlerts"])
    api.put(path, headers=reviewed(), json=body).raise_for_status()
    restored = api.get(status).json()
    assert not restored["heldAlerts"] and not restored["webhookBlocked"]
    with records.connection(directory) as db:
        assert [row[0] for row in db.execute("select id from mes.outbox order by id")] == ids


@pytest.mark.parametrize("status", [204, 503])
def test_a_previous_receiver_cannot_confirm_delivery_to_the_new_one(server, monkeypatch, status):
    import json
    from backend.api.v2 import decision_records as records, store
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api)
    directory = store.v2_dir(_project(app, pid))
    path = f"/api/v2/projects/{pid}/decision-webhook"
    monkeypatch.setattr(records.webhook_transport, "destination", lambda _: None)
    api.put(path, json={"url": "https://localhost/first"}).raise_for_status()
    with records.connection(directory) as db:
        db.execute("insert into mes.outbox(body) values(?)", (json.dumps({"type": "reject_suspended"}),))

    def rotate(url, *_):
        assert url.endswith("/first")
        api.put(path, json={"url": "https://localhost/second"}).raise_for_status()
        return status

    monkeypatch.setattr(records.webhook_transport, "post", rotate)
    records.deliver(directory)
    state = api.get(path).json()
    assert state["url"].endswith("/second") and not state["attempts"]
    assert state["pendingCount"] == int(status == 503)


def test_stale_webhook_replacement_and_test_sends_are_rejected(server, monkeypatch):
    from backend.api.v2 import decision_records as records
    from backend.tests.test_api_v2 import create

    _, api = server
    pid = create(api)
    url = f"/api/v2/projects/{pid}/decision-webhook"
    monkeypatch.setattr(records.webhook_transport, "destination", lambda _: None)
    name = "X-Modu-Webhook-Revision"
    original = api.get(url).headers[name]
    body = {"url": "https://localhost/quality"}
    first = api.put(url, json=body, headers={name: original}).json()
    prior = api.get(url).headers[name]
    assert prior != original and first["secret"] not in prior
    second = api.put(url, json=body, headers={name: prior}).json()
    current = api.get(url).headers[name]
    assert current != prior and second["secret"] != first["secret"]
    assert api.post(url + "/test", headers={name: current}).status_code == 202
    for response in (
        api.post(url + "/test", headers={name: prior}),
        api.put(url, json={"url": None}, headers={name: prior}),
        api.put(url, json=body, headers={name: original}),
    ):
        assert response.status_code == 412 and response.json()["code"] == "stale_webhook"
    state = api.get(url)
    assert state.headers[name] == current and state.json()["pendingCount"] == 1
    assert state.json()["enabled"] and "secret" not in state.json()
