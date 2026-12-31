"""Exercise the HTTP boundaries, saving real receipts, with inspection dispatch held for deterministic races."""
from concurrent.futures import ThreadPoolExecutor
from backend.tests.stored_result_models import finish, pictures, WHOLE
from backend.tests.evaluation_record import with_measured_files
import json
from pathlib import Path
import re
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock
import threading
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import evaluation_jobs, inspection, one_press, routes
from backend.api.v2.errors import ApiV2Error
from backend.main import create_app
from backend.tests.test_api_v2 import png, wait
from backend.tests.test_operating_model import mark_designated
from backend.tests.test_photo_hold_gap_2026_12_22 import red_mark_classifier

ACTS = ["project", "evaluations", "folder", "watch", "upload"]


def client(directory):
    app = create_app(project_dir=str(directory))

    @app.middleware("http")
    async def test_account(request, call_next):
        who = request.headers.get("test-actor")
        if who:
            request.state.team_actor = dict(id=who, username=who, administrator=True)
        return await call_next(request)

    return TestClient(app, headers={"X-Vision-Token": app.state.api_token})


@pytest.fixture(scope="module")
def saved(tmp_path_factory):
    directory = tmp_path_factory.mktemp("once") / "projects"
    pid = client(directory).post("/api/v2/projects", json={"name": "검사 평가"}).json()["id"]
    project = _load_project_unfenced(next(directory.glob("*-" + pid)))
    finish(project, "classification", WHOLE, pictures(project, "classification"), 0, None, None)
    red_mark_classifier(Path(project["models_dir"]) / WHOLE)
    with_measured_files(project, WHOLE)
    mark_designated(directory, pid, WHOLE)
    source = tmp_path_factory.mktemp("camera") / "input"
    source.mkdir()
    (source / "part.png").write_bytes(png())
    config = source.parent / "once-folders.json"
    config.write_text(json.dumps({"input": {"camera": str(source)}}))
    return directory, pid, WHOLE, config


@pytest.fixture
def submit(saved, monkeypatch):
    directory, pid, model, config = saved
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(config.parent))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    # As in stored_result_models.two, the synthetic model has real files but no engine training process.
    lookup = routes._model

    def synthetic(request, project, model_id, *, kind=None, require_files=True):
        if model_id == model:
            return routes.require_model_kind(project, model_id, kind=kind)
        return lookup(request, project, model_id, kind=kind, require_files=require_files)

    monkeypatch.setattr(routes, "_model", synthetic)
    monkeypatch.setattr(inspection, "launch", lambda *_: None)
    api = client(directory)
    base = "/api/v2/projects"
    scope = base + "/" + pid
    runs = set()

    def press(kind, key, *, changed=False, other=False, restart=False, refused=False):
        headers = {"Idempotency-Key": key} if key else {}
        if other:
            headers["test-actor"] = "second"
        path = scope + "/models/" + ("absent" if refused else model)
        options = {}
        if kind == "project":
            path = base
            options["json"] = {"name": " " if refused else "변경" if changed else "신규"}
        elif kind == "evaluations":
            path += "/evaluations" + ("?expectedRegionRevision=17" if changed else "")
        else:
            path += "/inspections/" + kind
            if kind == "upload":
                options["files"] = [("files", ("a.png", png(80 if changed else 100), "image/png"))]
            else:
                options["json"] = {"folder": "other" if changed else "camera"}
        response = (client(directory) if restart else api).post(path, headers=headers, **options)
        if refused:
            assert response.status_code in (404, 409, 422), response.text
            return
        if changed:
            assert response.status_code == 409 and response.json()["code"] == "idempotency_conflict", response.text
            return
        assert response.status_code in (201, 202), response.text
        view = response.json()
        if kind in ("watch", "folder", "upload") and not view.get("idempotentReplay"):
            runs.add(view["id"])
        return view

    def finish():
        for jid in runs:
            inspection.transition(jid, "fail")
        runs.clear()

    press.finish, press.api, press.scope = finish, api, scope
    yield press
    finish()


@pytest.mark.parametrize("kind", ACTS)
@pytest.mark.parametrize("case", ["repeat", "race", "restart", "conflict", "account", "no_key", "refused"])
def test_once(submit, kind, case):
    key = None if case == "no_key" else uuid4().hex
    if case == "race":
        gate = threading.Barrier(2)

        def start(_):
            gate.wait(timeout=10)
            return submit(kind, key)

        with ThreadPoolExecutor(2) as workers:
            first, second = workers.map(start, range(2))
        assert first["id"] == second["id"]
        assert sum(bool(row.get("idempotentReplay")) for row in [first, second]) == 1
        return
    if case == "refused":
        submit(kind, key, refused=True)
    first = submit(kind, key)
    if case == "conflict":
        submit(kind, key, changed=True)
        return
    if case in ("account", "no_key", "restart"):
        submit.finish()
    second = submit(kind, key, restart=case == "restart", other=case == "account")
    if case in ("account", "no_key"):
        assert first["id"] != second["id"]
        if key:
            assert submit(kind, key)["id"] == first["id"]
    else:
        assert first["id"] == second["id"]
        assert second["idempotentReplay"]


def test_query_before_resending(submit):
    key = uuid4().hex
    path = submit.scope + "/inspections?idempotencyKey=" + key
    assert submit.api.get(path).json()["items"] == []
    receipt = submit("upload", key)
    assert submit.api.get(path, headers={"test-actor": "second"}).json()["items"] == []
    found, = submit.api.get(path).json()["items"]
    assert found["id"] == receipt["id"]


def test_pending_then_done(submit, monkeypatch, saved):
    monkeypatch.setattr(evaluation_jobs, "WAIT_SECONDS", 0)
    key = uuid4().hex
    release = threading.Event()
    run = routes._reevaluate

    def slow(*args):
        assert release.wait(15)
        return run(*args)

    monkeypatch.setattr(routes, "_reevaluate", slow)
    try:
        first = submit("evaluations", key)
        assert first["state"] == "running"
        assert submit("evaluations", key)["id"] == first["id"]
    finally:
        release.set()
    done = wait(submit.api, saved[1], first["id"])
    assert submit("evaluations", key, restart=True)["id"] == done["result"]["id"]


def test_restart_after_evaluation_publish(submit, monkeypatch):
    # Leave a stale polling receipt as if the server stopped immediately after the result commit.
    write = evaluation_jobs._write

    def stale(project, payload):
        write(project, dict(payload, state="running", stage="evaluating", result=None))

    monkeypatch.setattr(evaluation_jobs, "_write", stale)
    key = uuid4().hex
    result = submit("evaluations", key)
    monkeypatch.setattr(evaluation_jobs, "_instance", uuid4().hex)
    recovered = submit("evaluations", key, restart=True)
    assert not {"requestDigest", "inputDigest"}.intersection(recovered)
    assert recovered["id"] == result["id"] and recovered["idempotentReplay"]
    assert recovered["metrics"] == result["metrics"]   # a repeated press is answered with the same numbers (R820)


def test_snapshot_replay_and_conflict(submit):
    path = submit.scope + "/snapshots"
    headers = {"Idempotency-Key": uuid4().hex}

    def send(name):
        return submit.api.post(path, json=dict(name=name), headers=headers)

    first = send("첫 목록")
    assert first.status_code == 201, first.text
    assert "idempotentReplay" not in first.json()
    second = send("첫 목록")
    assert second.json() == dict(first.json(), idempotentReplay=True)
    assert send("다른 목록").json()["code"] == "idempotency_conflict"


def test_report_reuses_job_after_failure(submit, saved, monkeypatch):
    from backend.api.v2 import reports
    calls = []
    ended = threading.Event()

    def fail(request, project, jid, spec):
        calls.append(jid)
        inspection.transition(jid, "fail")
        with reports._guard:
            reports._pending.discard(jid)
        ended.set()

    monkeypatch.setattr(reports, "generate", fail)
    path = submit.scope + "/models/" + saved[2] + "/reports"
    headers = {"Idempotency-Key": uuid4().hex}
    first = submit.api.post(path, headers=headers)
    assert first.status_code == 202, first.text
    assert ended.wait(10)
    second = submit.api.post(path, headers=headers).json()
    assert second["state"] == "failed" and second["idempotentReplay"]
    assert calls == [first.json()["id"]] == [second["id"]]


def test_project_replay_does_not_read_later_photos(submit, monkeypatch):
    key = uuid4().hex
    first = submit("project", key)
    monkeypatch.setattr(routes.store, "read_state", lambda *_: pytest.fail("replay opened the full catalogue"))
    assert submit("project", key) == dict(first, idempotentReplay=True)


def test_readable_project_folder_and_renamed_replay(saved, submit):
    key = uuid4().hex
    first = submit("project", key)
    folder = saved[0] / ("신규-" + first["id"])
    assert folder.is_dir()
    assert first["id"] == one_press.digest(["project", None, key])[:8]
    renamed = submit.api.patch("/api/v2/projects/" + first["id"], json={"name": "바꾼 이름"})
    assert renamed.status_code == 200, renamed.text
    assert submit("project", key, restart=True) == dict(first, idempotentReplay=True)
    assert _load_project_unfenced(folder)["name"] == "바꾼 이름"


def test_project_prefix_is_not_a_receipt(saved, submit, monkeypatch):
    foreign = submit("project", uuid4().hex)
    folder = saved[0] / ("신규-" + foreign["id"])
    original = (folder / "project.json").read_bytes()
    monkeypatch.setattr(one_press, "number", lambda *_: foreign["id"] + "f" * 56)
    own = submit("project", "other")
    assert own["id"] != foreign["id"] and "idempotentReplay" not in own
    assert submit("project", "other", restart=True) == dict(own, idempotentReplay=True)
    assert (folder / "project.json").read_bytes() == original


@pytest.mark.parametrize("table", ["jobs", "checks", "drafts"])
def test_broken_row_does_not_hide_receipts(table):
    fields = dict(requestDigest="key", inputDigest="body")
    with sqlite3.connect(":memory:") as db:
        db.execute(f"CREATE TABLE {table}(id TEXT, body TEXT)")
        db.execute(f"INSERT INTO {table} VALUES('broken','{{')")
        assert one_press.existing(db, table, fields) is None
        db.execute(f"INSERT INTO {table} VALUES('ok',?)", (json.dumps(fields),))
        assert one_press.existing(db, table, fields) == ("ok", fields)


def test_keep_recent_receipts_and_running_job(tmp_path):
    project = {"project_dir": str(tmp_path)}
    (tmp_path / "v2").mkdir()
    evaluation_jobs._write(project, dict(id="live", state="running", kind="comparison"))
    for i in range(201):
        evaluation_jobs._write(project, dict(id=str(i), state="done", result={}))
    assert evaluation_jobs.status(project, "live")["state"] == "running"
    with sqlite3.connect(tmp_path / "v2" / "evaluation-jobs.sqlite") as db:
        assert {row[0] for row in db.execute("SELECT id FROM receipts")} == {"live", *map(str, range(1, 201))}


# One policy inventory for v2 POSTs, the browser's generic create() and approved cards.
# CARD takes the header from either client. KEY is direct or already has its own upload number.
CARD, KEY = "card", "key"
CREATIONS = {
    "create_project": CARD,
    "inspect_uploaded": CARD,
    "inspect_folder": CARD,
    "start_watch": CARD,
    "reevaluate": CARD,
    "start_training": CARD,
    "search_models": CARD,
    "start_prelabel": CARD,
    "create_reader": CARD,
    "fine_tune": CARD,
    "paired_training": CARD,
    "create_snapshot": CARD,
    "create_evaluation_sheet": CARD,
    "create_model_report": CARD,
    "create_inspection_report": CARD,
    "create_evaluation_sheet_report": CARD,
    "compare_models": CARD,
    "compare_field": CARD,
    "compare_unseen": CARD,
    "start_acceleration_check": CARD,
    "copy_inspection": CARD,
    "add_defect_reference": CARD,
    "measure_model_timing": CARD,
    "import_photos": KEY,
    "find_similar_drafts": KEY,
    "convert_box_drafts": KEY,
    "start_example_drafts": KEY,
    "create_smart_proposal": KEY,
    "start_embeddings": KEY,
    "check_upgrade_readiness": KEY,
    "reserve_import": "Unused reservations expire without importing a photo",
    "create_label": "Unique label name",
    "add_registered_folder": "Unique registered name",
    "add_allowed_folder": "Unique allowed root",
    "cancel_job": "Stops the same job",
    "ask_label_confirmation": "Confirmation has its own state and is outside creation retries",
    "start_backup": "Only one maintenance operation can run",
    "start_backup_drill": "Only one maintenance operation can run",
    "test_webhook": "External delivery cannot be confirmed, never resend automatically",
    "test_alert_mail": "External delivery cannot be confirmed, never resend automatically",
    "retry_alert_mail": "Explicit resend of an existing delivery",
    "retry_operational_alert": "Explicit resend of an existing delivery",
}


def web_creations():
    """Resolve the path expressions in http.create. Reject new syntax until it too is understood."""
    root = Path(__file__).resolve().parents[2] / "web" / "src"
    import os
    for folder, children, files in os.walk(root):
        children[:] = [name for name in children if not name.startswith("private-")]
        for file in files:
            if not file.endswith((".ts", ".tsx")):
                continue
            source = (Path(folder) / file).read_text(encoding="utf-8")
            for call in re.finditer(r"\bhttp\.create\b", source):
                rest = source[call.end():]
                args = re.match(r"(?:<[^>]+>)?\(\s*'[^']+',\s*", rest)
                assert args, file
                path = rest[args.end():]
                if path.startswith("route(p, f)"):
                    path = source.split("const route = ", 1)[1].split("=>", 1)[1].strip()
                if path.startswith("target.kind"):
                    parts = re.findall(r"`([^`]+)`", path.split(",\n", 1)[0])
                    assert len(parts) == 3, file
                elif path.startswith("base("):
                    parts = ["${base(p)}" + path.split("'", 2)[1]]
                else:
                    part = re.match(r"[`']([^`']+)[`']", path)
                    assert part, (file, path[:100])
                    parts = [part[1]]
                for part in parts:
                    part = re.sub(r"\$\{base\(\w+,\s*\w+\)\}", "/projects/{}/models/{}/acceleration", part)
                    part = re.sub(r"\$\{base\(\w+\)\}", "/projects/{}", part)
                    part = re.sub(r"\$\{model\(.*?\)\}", "/projects/{}/models/{}", part)
                    yield "/api/v2" + re.sub(r"\$\{[^}]+\}", "{}", part.split("?")[0])


def test_creation_coverage(saved):
    from backend.assistant import runtime
    from backend.assistant.catalogue import operation_coverage
    routes_by_path = {}
    for name, method, path, op, _ in operation_coverage(client(saved[0]).app.openapi()):
        if method != "post":
            continue
        if {"201", "202"}.intersection(op["responses"]):
            assert name in CREATIONS, path
        routes_by_path[re.sub(r"\{[^}]+\}", "{}", path)] = name
    assert not CREATIONS.keys() - set(routes_by_path.values())
    paths = set(web_creations())
    assert paths
    for path in paths:
        assert CREATIONS.get(routes_by_path.get(path)) in (CARD, KEY), path
    assert runtime.RECEIPT_TOOLS == {name for name, policy in CREATIONS.items() if policy == CARD}


@pytest.fixture
def action(tmp_path, monkeypatch):
    # Isolate each store. Invoke the real route with a request already bound to this project.
    request = SimpleNamespace(headers={"idempotency-key": uuid4().hex}, state=SimpleNamespace(),
                              app=SimpleNamespace(state=SimpleNamespace(project_dir=str(tmp_path))))
    project = routes._create_project(request, "검사", "classification", staging_root=tmp_path)
    monkeypatch.setattr(routes, "_project", lambda *_: project)
    return request, project


def assert_once(call):
    first = call(1)
    assert not first.get("idempotentReplay")
    assert call(1) == dict(first, idempotentReplay=True)
    with pytest.raises(ApiV2Error) as exc:
        call(2)
    assert (exc.value.status, exc.value.code) == (409, "idempotency_conflict")


def body_with(value):
    return SimpleNamespace(model_dump=lambda **_: {"input": value})


@pytest.mark.parametrize("kind", ["paired_training", "create_reader", "fine_tune", "start_prelabel"])
def test_project_job(action, monkeypatch, kind):
    from backend.api.v2 import enhancement, ocr_family, ocr_learning, photo_pages, prelabel
    request, project = action
    if kind == "start_prelabel":
        project["task"] = "detection"
    module, start = {
        "paired_training": (enhancement, "_start_restoration"),
        "create_reader": (ocr_family, "_new_reader"),
        "fine_tune": (ocr_learning, "_start_tune"),
        "start_prelabel": (prelabel, "_start_boxes"),
    }[kind]
    result = {"modelId": "model"}

    def begin(*args):
        with photo_pages.connection(project) as db:
            db.execute("INSERT INTO jobs VALUES('model',0,0,?)", (json.dumps(args[-1]),))
            db.commit()
        return result

    monkeypatch.setattr(module, start, begin)
    monkeypatch.setattr(ocr_family, "read", lambda *_: {})
    monkeypatch.setattr(routes, "_job_view", lambda *_: result)
    monkeypatch.setattr(prelabel, "job_view", lambda *_: result)
    args = [project["id"], "base"] if kind == "fine_tune" else [project["id"]]
    assert_once(lambda version: getattr(module, kind)(*args, request, body_with(version)))


@pytest.mark.parametrize("kind", ["compare_field", "compare_models", "compare_unseen"])
def test_comparison(action, monkeypatch, kind):
    from backend.api.v2 import field_learning, training_options, unseen_comparison
    request, project = action
    pid = project["id"]
    compute = Mock(return_value={"revision": "first"})
    monkeypatch.setattr(field_learning, "compare_holdout", compute)
    monkeypatch.setattr(training_options, "compare", compute)
    monkeypatch.setattr(unseen_comparison, "evaluate", compute)
    # Let the test wait for the worker even on the route that normally returns 202 immediately.
    run = evaluation_jobs.run
    monkeypatch.setattr(evaluation_jobs, "run", lambda *a, **kw: run(*a, **dict(kw, wait=10)))

    def compare(value):
        if kind == "compare_field":
            return field_learning.compare_field(pid, str(value), request)
        if kind == "compare_models":
            return training_options.compare_models(pid, request, SimpleNamespace(models=["base", str(value)]))
        body = body_with(value)
        body.models, body.revision = [], "same"   # what every real body has besides
        return unseen_comparison.compare_unseen(pid, request, body)

    assert_once(compare)
    compute.assert_called_once()


def test_check_acceleration(action, monkeypatch):
    from backend.api.v2 import acceleration as a
    request, project = action
    monkeypatch.setattr(a, "_target", lambda *_: project)
    monkeypatch.setattr(a, "_supported", lambda *_: None)
    monkeypatch.setattr(a, "_running", {})
    monkeypatch.setattr(a, "fingerprint", lambda *_: {})
    monkeypatch.setattr(a, "_run", lambda *_: None)
    monkeypatch.setattr(a.runtime_session, "versions", lambda: {})
    assert_once(lambda v: a.start_acceleration_check(project["id"], "base", request,
                a.CheckRequest(runtime="openvino" if v == 1 else "tensorrt")))
    assert len(a._running) == 1


def test_reference_photo(submit):
    path = submit.scope + "/defect-book/classes/references?cls=NG"
    headers = {"Idempotency-Key": uuid4().hex}

    def send(caption):
        return submit.api.post(path, headers=headers, json=dict(photoId=f"p_{0:032x}", kind="defect", caption=caption))

    first = send("첫 기준")
    assert first.status_code == 200, first.text
    assert send("첫 기준").json() == dict(first.json(), idempotentReplay=True)
    other = send("다른 설명")
    assert other.status_code == 409 and other.json()["code"] == "idempotency_conflict"


def test_copy_inspection(action, monkeypatch, tmp_path):
    request, project = action
    with inspection.connection(tmp_path) as db:
        db.execute("CREATE TABLE run(spec TEXT)")
        db.execute("INSERT INTO run VALUES('{}')")

    def copy(request, jid, body, root, receipt):
        number, fingerprint = receipt
        result = dict(folder=uuid4().hex)
        with inspection.connection(root) as db:
            db.execute("UPDATE run SET spec=?", (json.dumps({"copies": {
                number: dict(inputDigest=fingerprint, result=result)}}),))
        return result

    monkeypatch.setattr(inspection, "context", lambda *_: tmp_path)
    monkeypatch.setattr(inspection, "_copy_once", copy)
    assert_once(lambda v: inspection.copy_inspection(project["id"], "run", request, inspection.Folder(folder=str(v))))


def test_evaluation_sheet(action, monkeypatch):
    from backend.api.v2 import evaluation_sheets as sheets
    request, project = action
    state = {sheets.INDEX: []}
    record = sheets.EvaluationSheet.model_construct(id="first")
    monkeypatch.setattr(sheets, "_open", lambda *_: (project, state))
    monkeypatch.setattr(sheets, "load", lambda *_: (record,))

    def publish(project, request, body, state, fields):
        state[sheets.INDEX].append(dict(id=record.id, **fields))
        return record

    monkeypatch.setattr(sheets, "_new_sheet", publish)
    assert_once(lambda v: sheets.create_evaluation_sheet(project["id"], request, body_with(v)).model_dump())
    assert len(state[sheets.INDEX]) == 1


@pytest.mark.parametrize("kind", ["similar", "convert", "examples"])
def test_label_draft(action, monkeypatch, kind):
    from backend.api.v2 import label_drafts as drafts
    request, project = action
    project["task"] = "segmentation"
    pid = project["id"]
    ids = pictures(project, "segmentation")
    box = (30, 30, 10, 10)
    monkeypatch.setattr(drafts, "region_example", lambda *_: ("scratch", box, {}, None))
    monkeypatch.setattr(drafts, "similar_on", lambda *_: [box])
    monkeypatch.setattr(drafts, "drafts_on", lambda *_: [drafts.new_draft("scratch", box, 1, "similar")])
    monkeypatch.setattr(drafts, "outlines", lambda *_: [([[(30, 30), (40, 30), (40, 40)]], box)])
    monkeypatch.setattr(drafts, "_jobs", {})
    monkeypatch.setattr(drafts, "check_examples", lambda *_: {"state": "off"})

    def send(v):
        if kind == "similar":
            body = drafts.SimilarRequest(photoId=ids[0], photoIds=[ids[1]], box=box, turns=v == 2)
            return drafts.find_similar_drafts(pid, request, body)
        if kind == "convert":
            body = drafts.ConvertRequest(photoId=ids[0], label="scratch", boxes=[(30, 30, 10, 10 + v)])
            return drafts.convert_box_drafts(pid, request, body)
        result = drafts.start_example_drafts(pid, request, drafts.ExamplesRequest(photoIds=[ids[v]]))
        # The state of a background job may have advanced between reads.
        return {key: result[key] for key in ("id", "idempotentReplay") if key in result}

    assert_once(send)


def test_smart_proposal(action, monkeypatch):
    from backend.api.v2 import smartlabel
    request, project = action
    project["task"] = "detection"
    photo = pictures(project, "detection")[0]
    compute = Mock(return_value={"maskPng": None})
    monkeypatch.setattr(smartlabel, "infer", compute)
    monkeypatch.setattr(smartlabel, "prompt_data", lambda *_: {})
    assert_once(lambda v: smartlabel.create_smart_proposal(project["id"], photo, request,
                                                          smartlabel.Prompt(positive=[(v, 2)])))
    compute.assert_called_once()


# These three POSTs have no input fields. Changing the project or model changes the target.
def test_embeddings(action, monkeypatch):
    from backend.api.v2 import smartlabel
    request, project = action
    project["task"] = "detection"
    monkeypatch.setattr(smartlabel, "_jobs", {})
    monkeypatch.setattr(smartlabel, "precompute", lambda *_: None)
    first = smartlabel.start_embeddings(project["id"], request)
    assert smartlabel.start_embeddings(project["id"], request) == dict(first, idempotentReplay=True)
    assert len(smartlabel._jobs) == 1


def test_measurement(action, monkeypatch, tmp_path):
    from backend.api.v2 import model_timing as timing
    request, project = action
    monkeypatch.setattr(timing, "_root", lambda *_: tmp_path)
    monkeypatch.setattr(timing, "recent_inspections", lambda *_: [])
    monkeypatch.setattr(timing, "device", lambda: {"kind": "cpu", "provider": "cpu"})

    def measure(request, project, model, **kw):
        stats = timing.summarize(model, [0.1], [(8, 8)], source="measurement", warmup=0)
        timing._write(tmp_path, dict(stats, requestDigest=request.state.measurement_key))

    start = Mock(side_effect=measure)
    monkeypatch.setattr(timing, "measure", start)
    first = timing.measure_model_timing(project["id"], "model", request)
    assert timing.measure_model_timing(project["id"], "model", request) == dict(first, idempotentReplay=True)
    start.assert_called_once()


def test_upgrade_check(action, monkeypatch):
    from backend.api.v2 import server_care as care
    request, _ = action
    check, record = Mock(), {}
    check.record.side_effect = lambda: record
    check.start.side_effect = lambda *a, request_digest: record.update(requestDigest=request_digest) or object()
    monkeypatch.setenv("MV_RUNNING_REVISION", "current")
    monkeypatch.setattr(care, "_Action", Mock())
    monkeypatch.setattr(care, "_background", Mock())
    monkeypatch.setattr(care, "_check", lambda *_: check)
    monkeypatch.setattr(care, "server_upgrade_readiness", lambda *_: care.UpgradeReadiness.model_construct())
    assert not care.check_upgrade_readiness(request).idempotentReplay
    assert care.check_upgrade_readiness(request).idempotentReplay
    check.start.assert_called_once()
