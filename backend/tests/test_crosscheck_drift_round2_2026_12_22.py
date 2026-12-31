"""Independent checks of hold publication, receipt time, service lifetime and evidence."""
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import drift_watch as watch, field_evidence as field, inspection, line_inference, store
from backend.assistant.catalogue import catalogue
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_assistant_decision_preview import pending, respond, session, wait  # noqa: F401
from backend.tests.test_assistant_operation_preview import pair  # noqa: F401
from backend.tests.test_crosscheck_drift_2026_12_20 import (
    Unsafe, fixed_draw, held_cfg, line_client, release_body, require, shifted)
from backend.tests.test_crosscheck_paths import shade, until, watching  # noqa: F401
from backend.tests.test_crosscheck_verdict import goodbad, model_pass, rows, stand_in, terminal, upload
from backend.tests.test_drift_hold_paths import NOTE, hold, stored_allowance
from backend.tests.test_drift_watch import _operating_project, _rows, _save
from backend.tests.test_field_evidence import config, confirm, inspect, opened, seed_catches
from backend.tests.test_review_claude_drift_2026_12_22 import drifted, earn, held_within, in_pass_folder, reference
from backend.tests.test_team_server import login, team  # noqa: F401

# "line_passes": the pass path of a line, which the product does not release yet
pytestmark = pytest.mark.usefixtures("opened_release", "line_passes")


def defect(reason):
    return pytest.mark.xfail(raises=Unsafe, strict=True, reason=reason)


def place(project):
    with store.transaction(project) as state:
        watch.place(state, "model", holdId="h", level=2, measures=["brightness"])
        watch._record(state, event="placed", modelId="model", level=2, measures=["brightness"])


def release(api, base):
    path = base + "/drift/watch"
    api.post(path + "/release", json=release_body(api, path)).raise_for_status()


def switch(project):
    folder = Path(project["models_dir"]) / "next"
    folder.mkdir()
    (folder / "weights.bin").write_bytes(b"stand-in")
    with store.transaction(project) as state:
        store.add_job(state, "next", "training", last_state="done")
        state["activeModelId"] = "next"
        state["designationHistory"].append(dict(id="new", at=watch.now_iso(), actor="test", origin="designation",
                                                modelId="next", previousModelId="model"))
        watch.designated(state, "next", None)


# R1: a live pass redirected to review leaves through a second copy of the stopped watch
@pytest.mark.parametrize("end", ["release", "switch"])
def test_recopy_after_live_interception(watching, monkeypatch, end):  # noqa: F811
    api, base, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    run = start()
    original = inspection.copy_file

    def delayed(*args):
        original(*args)
        place(project)

    with monkeypatch.context() as patch:
        patch.setattr(inspection, "copy_file", delayed)
        drop("first.png", 140)
        until(lambda: copies() == {"재검": ["first.png"]})
    api.post(run + "/cancel").raise_for_status()
    assert terminal(api, run)["state"] == "aborted"
    if end == "switch":
        switch(project)
    else:
        release(api, base)
    reply = api.post(run + "/copy", json={"folder": "sorted"})
    assert reply.status_code in (200, 409), reply.text
    require(not in_pass_folder(copies.folder), (end, rows(api, run), in_pass_folder(copies.folder)))


def paused(watching, monkeypatch):
    """The input had earned its automatic pass before the hold; the shipped rule (real_watch) then decides."""
    api, _, project, start, *_ = watching
    stored_allowance(monkeypatch)
    reference(project)
    earn(project, "folder:cam", "run")
    run = start()
    api.post(run + "/watch/pause").raise_for_status()
    time.sleep(.35)
    place(project)
    time.sleep(.1)
    return run


# R2: timestamps or a designation change hide a file present during a live hold
@pytest.mark.parametrize("change", ["touch", "old-tree", "ahead", "switch"])
def test_unseen_photo(watching, monkeypatch, tmp_path, change, real_watch):  # noqa: F811
    api, base, project, _, drop, copies = watching
    inbox = tmp_path / "in"
    if change == "old-tree":
        batch = tmp_path / "batch"
        batch.mkdir()
        (batch / "old.png").write_bytes(shade(120))
        time.sleep(.1)
    run = paused(watching, monkeypatch)
    if change == "old-tree":
        batch.rename(inbox / "batch")  # POSIX rename leaves the child inode untouched
    else:
        drop("first.png", 120)
    time.sleep(.1)
    if change == "switch":
        switch(project)
    else:
        release(api, base)
    if change == "touch":
        (inbox / "first.png").touch()
    if change == "ahead":
        # Model a remote volume whose timestamps come from a fast file server.
        original = watch.taken_in_hold
        monkeypatch.setattr(watch, "taken_in_hold", lambda s, m, modified: original(s, m, modified + 60))
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: sum(map(len, copies().values())) == 1)
    require(set(copies()) == {"재검"}, (change, rows(api, run), copies()))


def test_preserved_mtime_on_local_copy(watching, monkeypatch, tmp_path):  # noqa: F811
    api, base, _, _, drop, copies = watching
    run = paused(watching, monkeypatch)
    drop("preserved.png", 120)
    os.utime(tmp_path / "in" / "preserved.png", (100, 100))
    time.sleep(.1)
    release(api, base)
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: sum(map(len, copies().values())) == 1)
    assert set(copies()) == {"재검"}


# R3: one-time inspection of the paused input bypasses live receipt tracking
def test_same_inbox_as_folder(watching, monkeypatch, real_watch):  # noqa: F811
    api, base, _, _, drop, copies = watching
    run = paused(watching, monkeypatch)
    drop("first.png", 130)
    time.sleep(.1)
    release(api, base)
    reply = api.post(base + "/models/model/inspections/folder", json={"folder": "cam"})
    if reply.status_code == 409:
        return
    reply.raise_for_status()
    other = base + "/inspections/" + reply.json()["id"]
    assert terminal(api, other)["processed"] == 1
    exported = api.post(other + "/copy", json={"folder": "sorted"})
    assert exported.status_code in (200, 409), exported.text
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: api.get(run).json()["processed"] == 1)
    assert rows(api, run)["first.png"][0] == "REVIEW"
    require(not in_pass_folder(copies.folder), (rows(api, other), in_pass_folder(copies.folder)))


# R4: a clock rollback leaves even a full shifted window behind older normal photos
def test_clock_rollback(server):  # noqa: F811
    app, api = server
    _, project, directory = _operating_project(app, api)
    now = datetime.now(timezone.utc)
    _save(directory, _rows(87, "none", 200, now + timedelta(minutes=10)))
    assert watch.tick(directory, force=True)["level"] == 0
    recent = _rows(41, "lighting", 200, now)
    _save(directory, recent)
    assert watch.assess(store.read_state(project)[watch.REFERENCE], recent, project["task"])["level"] == 2
    shown = watch.tick(directory, force=True)
    require(watch.held(store.read_state(project), "active"), (shown["photos"], shown["level"]))


# R5: release after a backwards clock step loses an in-flight line hold
def test_clock_rollback_at_release(team, monkeypatch):  # noqa: F811
    project, send = line_client(team, monkeypatch)
    original = line_inference.evaluate

    def completed(*args):
        result = original(*args)
        watch.number(store.v2_dir(project))     # what a look does before it can place a hold
        place(project)
        with store.transaction(project) as state:
            earlier = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
            monkeypatch.setattr(watch, "now_iso", lambda: earlier)
            assert watch.release(state, SimpleNamespace(state=SimpleNamespace()), NOTE, "h")
        return result

    monkeypatch.setattr(line_inference, "evaluate", completed)
    response = send()
    response.raise_for_status()
    assert not watch.held(store.read_state(project), "model")
    require(response.json()["verdict"] == "재검", response.json()["verdict"])


def service(root):
    return SimpleNamespace(state=SimpleNamespace(project_dir=root, inspection_shutdown=threading.Event()))


def stop(app):
    app.state.inspection_shutdown.set()
    for thread in app.state.inspection_threads:
        thread.join(10)
        assert not thread.is_alive()


def test_dispatch_restart(server):  # noqa: F811
    _, _, project, directory = shifted(server)
    for index in range(2):
        app = service(directory.parent.parent)
        watch.dispatch(app)
        try:
            if index:
                until(lambda: watch.held(store.read_state(project), "active"), 10)
        finally:
            stop(app)
    assert len(watch.history(store.read_state(project))) == 1


# R6: both dispatch loops wait for the same busy project while another project passes
def test_stalled_project(server, monkeypatch):  # noqa: F811
    app, api = server
    projects = {}
    for _ in range(2):
        _, project, directory = _operating_project(app, api)
        _save(directory, _rows(41, "lighting", 200))
        projects[directory] = project
    root = directory.parent.parent
    first, second = [p.parent for p in root.glob("*/v2/" + ledger.FILE) if p.parent in projects]
    entered = set()
    original = watch.evaluate_inputs

    def evaluate(project, state):
        result = original(project, state)
        if store.v2_dir(project) == first:
            entered.add(threading.current_thread().name)
        return result

    monkeypatch.setattr(watch, "evaluate_inputs", evaluate)
    loops = service(root)
    try:
        with store.project_lock(projects[first]):
            watch.dispatch(loops)
            ledger.dispatch(loops)
            until(lambda: "DriftWatch" in entered, 10)
            time.sleep(2.5)
            protected = watch.held(store.read_state(projects[second]), "active")
    finally:
        stop(loops)
    require(protected, entered)


# R7: a stopped service can still commit a hold after lifespan exit
def test_shutdown_in_flight(tmp_path, monkeypatch):
    from backend.main import create_app
    app = create_app(project_dir=str(tmp_path / "projects"))
    evaluating, resume = threading.Event(), threading.Event()
    original = watch.evaluate_inputs

    def evaluate(project, state):
        result = original(project, state)
        if threading.current_thread().name == "DriftWatch" and any(r["level"] == 2 for r in result[2].values()):
            evaluating.set()
            assert resume.wait(20)
        return result

    monkeypatch.setattr(watch, "evaluate_inputs", evaluate)
    monkeypatch.setattr(ledger, "dispatch", lambda app: None)  # isolate the new loop
    try:
        with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
            _, project, directory = _operating_project(app, api)
            _save(directory, _rows(41, "lighting", 200))
            assert evaluating.wait(10)
            thread, = [t for t in app.state.inspection_threads if t.name == "DriftWatch"]
        assert not watch.held(store.read_state(project), "active")
    finally:
        resume.set()
    thread.join(10)
    assert not thread.is_alive()
    require(not watch.held(store.read_state(project), "active"), watch.history(store.read_state(project)))


def child_cannot_hold(project):
    app = service(store.v2_dir(project).parent.parent)
    watch.dispatch(app)
    try:
        assert not held_within(project, 8)
    finally:
        stop(app)


# R8: an unsupported setup, not a promise. Two server processes over one projects folder do not see each other's
# project locks, and no server can be started that way (backend/server_lock.py); this test goes round that lock. The
# ledger and the watch's own store are locked across processes from the last check of a copy until its rename. The photos
# that would show a change cannot be recorded in between, nor can a hold: it is placed after them, and the copy went out
# before there was one.
def test_second_process_during_rename(watching, monkeypatch):  # noqa: F811
    api, base, project, _, _, copies = watching
    stored_allowance(monkeypatch)
    run = upload(api, base, ["first.png"])
    assert terminal(api, run)["processed"] == 1
    # Two core processes over one directory, outside the single-instance team launcher.
    rename = os.rename
    published = []

    def racing(source, dest, **kwargs):
        if str(source).startswith(".") and kwargs.get("src_dir_fd") is not None:
            with pytest.raises(sqlite3.OperationalError, match="locked"), ledger.connection(store.v2_dir(project)) as db:
                db.execute("begin immediate")
            code = ("import sys; from backend.tests.test_crosscheck_drift_round2_2026_12_22 import child_cannot_hold; "
                    "child_cannot_hold(dict(project_dir=sys.argv[1]))")
            subprocess.run([sys.executable, "-c", code, str(project["project_dir"])], check=True, timeout=45)
            # Read without the project lock: the request holds it, and this is the thread that renames for it.
            published.append(watch.held(store.metadata(project)[0], "model"))
        return rename(source, dest, **kwargs)

    from backend.api.v2 import live_copies
    monkeypatch.setattr(live_copies, "LOCKED_SECONDS", 120)   # the second process takes longer than a folder may
    monkeypatch.setattr(os, "rename", racing)
    result = api.post(run + "/copy", json={"folder": "sorted"})
    assert result.status_code in (200, 409), result.text
    assert published == [False]                     # no hold between the check and the publication
    assert result.status_code == 200 and in_pass_folder(copies.folder)
    monkeypatch.setattr(os, "rename", rename)
    drifted(project)
    assert held_within(project, 15)                 # and it is placed as soon as the photos that show it are recorded


# R9: unknown inputs excluded the held miss before the field gate first opened
def test_unknown_inputs_before_first_opening(tmp_path):
    with ledger.connection(tmp_path) as db:
        cfg = config()
        item = inspect(db, dict(cfg, inputsKnown=False), "a", excluded=True, passed=True)
        a = item["fieldAssignment"]
        assert a["stream"] == "held" and a["suspended"] and a["wouldPass"]
        confirm(db, item, "NG")
        seed_catches(db, cfg, 97, "b")
        totals = field.read(db, cfg["key"])
        assert totals["caught"] == 97
        gate = field.permission(cfg, totals)
        require(totals["missed"] == 1 and gate["reviewAllNormal"], (totals["missed"], gate["reason"]))


# R10: changing the cutoff bypassed a held miss of the same model
def test_other_cutoff_after_held_miss(tmp_path, monkeypatch):
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)
        other = opened(db, prefix="b", threshold=.75)
        fixed_draw(monkeypatch)
        item = inspect(db, dict(cfg, storedPassHeld=True, percent=5), "miss", passed=True, score=.99)
        confirm(db, item, "NG")
        totals = field.read(db, cfg["key"])
        assert totals["missed"] == 1 and field.permission(cfg, totals)["reviewAllNormal"]
        assert field.read(db, config("different")["key"]) == field.empty()
        after = inspect(db, dict(other, percent=5), "next", passed=True)["fieldAssignment"]
        require(not after["automaticPass"], (totals["observedPassMiss"], after["reason"]))


@defect("R11: the earliest rejected view hides a later mandatory audit of the same part")
def test_audit_after_reject(tmp_path):
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)
        held = dict(cfg, storedPassHeld=True)
        first = field.assign(db, held, "first", "same", "run", None, False, False, rejected=True)
        assert first["stream"] == field.REJECTED_STREAM
        ledger.save(db, dict(decisionId="a", modelId="m", time="a", photoHash="first", reasons=[],
                             overrideHistory=[], fieldAssignment=first, runId="run", rowId="a"))
        second = inspect(db, cfg, "b", group="same", passed=True)["fieldAssignment"]
        assert second["bundle"] == first["bundle"] and second["stream"] == "audit"
        assert not field.reject_sampled(cfg["key"], "another", 5)
        third = field.assign(db, dict(held, percent=5), "another", "same", "run", None, False, False, rejected=True)
        assert third["bundle"] == second["bundle"]
        require(field.route("NG", third)["verdict"] == "REVIEW", third["stream"])


def test_repeated_held_miss_and_model_isolation(tmp_path, monkeypatch):
    with ledger.connection(tmp_path) as db:
        cfg = opened(db)
        fixed_draw(monkeypatch)
        for key in ("one", "two"):
            item = inspect(db, held_cfg(cfg), key, group="same", passed=True)
            confirm(db, item, "NG")
        # Two records are two misses, also under one number (ruling of 2026-12-22; one until then).
        assert field.read(db, cfg["key"])["missed"] == 2
        assert field.read(db, config("different")["key"]) == field.empty()
        field.recount_withdrawals(db, {cfg["key"]: cfg})
        assert field.read(db, cfg["key"])["missed"] == 2


# R12: confirming an automatic line pass as defective clears the flag used to stop the model
def test_line_miss_after_release(team, monkeypatch):  # noqa: F811
    _, api = team
    project, send = line_client(team, monkeypatch)
    place(project)
    base = f"/api/v2/projects/{project['id']}"
    api.headers.update(login(api, "admin"))
    release(api, base)
    api.cookies.clear()
    first = send().json()
    assignment = first["fieldAssignment"]
    assert first["verdict"] == "합격" and assignment["automaticPass"]
    api.headers.update(login(api, "admin"))
    response = api.put(base + f"/line-decisions/{first['decisionId']}/confirmation",
                       json={"revision": 0, "verdict": "NG"})
    response.raise_for_status()
    assert response.json()["verdict"] == "불합격"
    with ledger.connection(store.v2_dir(project)) as db:
        totals = field.read(db, assignment["key"])
        gate = field.permission(assignment["config"], totals)
        require(gate["reviewAllNormal"], (totals["observedPassMiss"], gate["reason"]))


def test_roles_and_assistant_copy(team, tmp_path, monkeypatch):  # noqa: F811
    app, api = team
    folder = tmp_path.with_name(tmp_path.name + "-out")
    folder.mkdir()
    settings = tmp_path / "folders.json"
    settings.write_text(json.dumps({"output": {"sorted": str(folder)}, "input": {}}))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(settings))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(folder))
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "복사 권한")
    stand_in(monkeypatch, model_pass)
    stored_allowance(monkeypatch)
    run = upload(api, base, ["first.png"])
    assert terminal(api, run)["processed"] == 1
    hold(project)
    assert "copy_inspection" in catalogue(app.state.core.openapi())
    for role in ("admin", "team", "manager", "labeller", "inspector", "viewer"):
        if role == "team":
            api.cookies.clear()
            api.headers.update(login(api, "member"))
            uid = api.get("/api/session/me").json()["id"]
            with store.transaction(project) as state:
                state["teamDefaultRole"] = "team"
        elif role != "admin":
            with store.transaction(project) as state:
                state["projectRoles"] = {uid: role}
        response = api.post(run + "/copy", json={"folder": "sorted"})
        if role in ("admin", "team", "manager"):
            # Nothing is refused: the held pass goes into the re-check folder (one verdict at every exit, C5).
            assert response.status_code == 200 and response.json()["copied"] == {"재검": 1}, (role, response.text)
        else:
            assert response.status_code == 403, (role, response.text)
        assert not in_pass_folder(folder)


def test_assistant_copy_across_approval(session, pair, monkeypatch):  # noqa: F811
    app, api = session
    body, _ = pair
    pid, base, project = goodbad(app.state.core, api, "복사 승인")
    stand_in(monkeypatch, model_pass)
    stored_allowance(monkeypatch)
    run = upload(api, base, ["first.png"])
    assert terminal(api, run)["processed"] == 1 and rows(api, run)["first.png"][0] == "OK"
    target = dict(project_id=pid, jid=run.rsplit("/", 1)[1], body=dict(folder=body["name"]))
    rid, _, event = pending(session, "copy_inspection", target)
    place(project)
    respond(api, rid, "approval", event, approve=True)
    end = wait(api, rid, "failed", "done")
    told = end["events"][-1]
    # The card was made while the pass stood. The hold placed after it changes what the copy would write, so the
    # approved act is not run and nothing is written; asked again, the copy says the re-check as every exit does (C5).
    assert (end["state"], told.get("reason"), told.get("status"), told.get("tool")) == (
        "failed", "assistant_operation_changed", 412, "copy_inspection"), told
    assert not list(Path(body["output"]).rglob("*first.png"))
    rid, _, event = pending(session, "copy_inspection", target)
    respond(api, rid, "approval", event, approve=True)
    end = wait(api, rid, "failed", "done")
    assert end["state"] == "done" and not in_pass_folder(Path(body["output"])), end["events"][-1]
    assert [path.parent.name for path in Path(body["output"]).rglob("*first.png")] == ["재검"]


def test_concurrent_line_requests(team, monkeypatch):  # noqa: F811
    project, send = line_client(team, monkeypatch)
    original = line_inference.evaluate
    competing = []

    def second_request(*args):
        answer = original(*args)
        place(project)
        competing.append(send().status_code)
        return answer

    monkeypatch.setattr(line_inference, "evaluate", second_request)
    first = send()
    assert competing == [503] and first.status_code == 200
    assert first.json()["verdict"] == "재검"
    assert send().json()["verdict"] == "재검"


# R13: a pre-hold line pass replays even after a confirmed drift miss keeps fresh passes closed
def test_replay_after_held_miss(team, monkeypatch):  # noqa: F811
    _, api = team
    project, send = line_client(team, monkeypatch)
    base = f"/api/v2/projects/{project['id']}"
    first = send().json()
    assert first["verdict"] == "합격"
    place(project)
    headers = next(c.cell_contents for c in send.__closure__ if isinstance(c.cell_contents, dict))

    def another(part, shade_value):
        reply = api.post(base + "/models/operating/infer", params={"partId": part},
                         headers={**headers, "Idempotency-Key": part},
                         files={"file": (part + ".png", shade(shade_value), "image/png")})
        reply.raise_for_status()
        return reply.json()

    miss = another("other", 100)
    assert miss["verdict"] == "재검" and miss["fieldAssignment"]["wouldPass"]
    api.headers.update(login(api, "admin"))
    api.put(base + f"/line-decisions/{miss['decisionId']}/confirmation",
            json={"revision": 0, "verdict": "NG"}).raise_for_status()
    release(api, base)
    api.cookies.clear()
    new = another("new", 130)
    assert new["verdict"] == "재검" and new["fieldAssignment"]["suspended"]
    assert new["fieldAssignment"]["reason"] == "unmeasured_pass_miss"
    replay = send()
    assert replay.status_code in (200, 409)
    require(replay.status_code == 409 or replay.json()["verdict"] != "합격", replay.status_code)


# R14: the SDK retries a busy response after release and the gateway passes a held frame
def test_gateway_retry_over_release(team, tmp_path, monkeypatch, real_watch):  # noqa: F811
    import runpy
    import sqlite3
    from backend.api.v2 import line_keys
    from integrations.python import modu_line
    from integrations.gateway import line_platform

    # Use the real inspector and SDK with an in-process HTTP transport and no PLC drivers.
    monkeypatch.setitem(sys.modules, "modu_line", modu_line)
    monkeypatch.setitem(sys.modules, "line_platform", line_platform)
    monkeypatch.setitem(sys.modules, "protocols", SimpleNamespace(INITIAL=[], transport=None))
    monkeypatch.syspath_prepend(str(Path(line_platform.__file__).parent))   # the gateway's own modules beside it
    gateway = runpy.run_path(str(Path(line_platform.__file__).with_name("gateway.py")))
    _, api = team
    project, send = line_client(team, monkeypatch)
    base = f"/api/v2/projects/{project['id']}"
    headers = next(c.cell_contents for c in send.__closure__ if isinstance(c.cell_contents, dict))
    reference(project)
    earn(project, "line:1")
    place(project)
    statuses = []
    original = line_keys.authorize

    def busy(*args):
        if not statuses:
            error = sqlite3.OperationalError("busy")
            error.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise error
        return original(*args)

    monkeypatch.setattr(line_keys, "authorize", busy)

    class Connection:
        def request(self, method, path, body, headers):
            self.response = api.request(method, path, content=body, headers=headers)
            statuses.append(self.response.status_code)

        def getresponse(self):
            return SimpleNamespace(status=self.response.status_code, read=lambda limit: self.response.content[:limit])

        def close(self):
            if statuses == [429]:
                with store.transaction(project) as state:
                    assert watch.release(state, SimpleNamespace(state=SimpleNamespace()), NOTE, "h")

    client = modu_line.Client("http://localhost" + base + "/models/operating/infer",
                              headers["Authorization"].removeprefix("Bearer "))
    @contextmanager
    def within(seconds):
        connection = Connection()
        try:
            yield connection
        finally:
            connection.close()

    monkeypatch.setattr(client, "_within", within)
    frames = SimpleNamespace(take=lambda part: (shade(130), "sample.png"), ambiguous=lambda part: False,
                             folder=tmp_path, acknowledged=lambda part: None)
    part = gateway["Part"](1, "frame", time.monotonic() + 15)
    answer = gateway["Inspector"](client, frames)(part)
    assert statuses == [429, 200] and part.remaining() > 0, statuses
    require(gateway["RESULT"][answer.verdict] != 1, answer.verdict)


# R15: newer incidents on the next model evict the only hold marker for a delayed live copy
def test_delayed_copy_after_history_rollover(watching, monkeypatch):  # noqa: F811
    api, _, project, start, drop, copies = watching
    stored_allowance(monkeypatch)
    run = start()
    copy = inspection.copy_file
    checks = []

    def delayed(*args):
        written = copy(*args)
        place(project)
        switch(project)
        with store.transaction(project) as state:
            checks.append(watch.history(state)[-1]["event"])
            # Compress the intervening history while the original delivery is outstanding.
            for i in range(watch.HISTORY_LIMIT // 2):
                watch._record(state, event="placed", modelId="next", level=2, measures=["brightness"])
                watch._record(state, event="released", modelId="next", holdId=str(i), note=NOTE, level=2)
        return written

    monkeypatch.setattr(inspection, "copy_file", delayed)
    drop("waiting.png", 144)
    until(lambda: sum(map(len, copies().values())) == 1)
    assert checks == ["designation_cleared"] and [
        (row["verdict"], row["recordedVerdict"]) for row in api.get(run + "/photos").json()["items"]] == [("REVIEW", "OK")]
    require(set(copies()) == {"재검"}, copies())
