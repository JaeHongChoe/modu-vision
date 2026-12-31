import json
from pathlib import Path
import uuid

from backend.api.v2 import inspection, lifecycle, routes, store
from backend.engine.job_store import ledger
from backend.tests.folder_admin import admin_client
from backend.tests.test_api_v2 import create, imported, server, train
from backend.tests.test_crosscheck_verdict import project_of


def test_model_description_edits_preserve_untouched_fields_and_reject_stale_values(server):
    _, api = server
    project_id = create(api, "교대 메모")
    imported(api, project_id, per_label=4)
    model_id = train(api, project_id)["modelId"]
    models = f"/api/v2/projects/{project_id}/models"
    path = f"{models}/{model_id}"

    # Existing clients can still update just a note. A stale name-only editor keeps it.
    assert api.patch(path, json={"note": "사진 확인"}).status_code == 200
    saved = api.patch(path, json={"name": " 경량 ", "expectedName": None})
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"id": model_id, "name": "경량", "note": "사진 확인"}
    for stale in [
        {"name": "원본", "expectedName": None},
        {"note": None, "expectedNote": "이전 기록"},
        {"name": "원본", "expectedName": "경량", "note": "교대", "expectedNote": None},
    ]:
        conflict = api.patch(path, json=stale)
        assert conflict.status_code == 409
        assert conflict.json()["code"] == "model_description_conflict"
        current, = api.get(models).json()["items"]
        assert current["name"] == "경량" and current["note"] == "사진 확인"

    cleared = api.patch(path, json={"note": None, "expectedNote": "사진 확인"})
    assert cleared.json() == {"id": model_id, "name": "경량", "note": None}


def test_model_and_run_lifecycle(server, monkeypatch):
    app, api = server
    project_id = create(api, "보관")
    prefix = f"/api/v2/projects/{project_id}"
    project = next(routes_project(path) for path in Path(app.state.project_dir).iterdir()
                   if not path.name.startswith(".") and store.is_v2_project(path)
                   and routes_project(path)["id"] == project_id)
    model_id, run_id = uuid.uuid4().hex, uuid.uuid4().hex
    model = Path(project["models_dir"]) / model_id
    model.mkdir()
    (model/"model.onnx").write_bytes(b"weights")
    root = inspection.home(project)/run_id
    root.mkdir(parents=True)
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(modelId=model_id, mode="inspection",
                                                                  createdAt="2026-12-02T00:00:00Z")),))
        db.execute("create table photos(id integer primary key,result text,decision text)")
    jobs = ledger()
    jobs.submit(dict(workspace_id="local",project_id=project_id,actor_id="test",mode="local"),
                project["project_dir"], "inspection", {}, job_id=run_id)
    with store.transaction(project) as state:
        store.add_job(state, model_id, "training", last_state="done", evaluation={"total": 8})
        state["activeModelId"] = model_id
    assert api.get(prefix+"/disk-usage").json()["bytes"]["models"] == len(b"weights")
    assert api.delete(prefix+f"/models/{model_id}").json()["code"] == "model_active"
    assert api.post(prefix+f"/inspections/{run_id}/archive").json()["code"] == "inspection_active"
    with store.transaction(project) as state:
        state.pop("activeModelId")
    jobs.transition(run_id,jobs.get(run_id).revision,"complete")
    assert api.delete(prefix+f"/models/{model_id}").json()["code"] == "model_inspection_reference"
    assert api.delete(prefix+f"/inspections/{run_id}").json()["code"] == "inspection_not_archived"
    assert api.post(prefix+f"/inspections/{run_id}/archive").json()["archivedAt"]
    assert api.get(prefix + "/inspections?archive=active").json()["items"] == []
    archived, = api.get(prefix + "/inspections?archive=archived").json()["items"]
    assert archived["id"] == run_id and archived["archivedAt"] and archived["deletedAt"] is None
    assert api.get(prefix + "/inspections?archive=archived&modelId=other").json()["items"] == []
    with monkeypatch.context() as active:
        active.setattr(routes, "_active_jobs", lambda *args, **kwargs: {"job":"running"})
        assert api.delete(prefix+f"/models/{model_id}").json()["code"] == "model_job_active"
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: None)
    assert api.delete(prefix+f"/models/{model_id}").json()["deletedAt"]
    assert not model.exists()
    assert api.get(prefix+f"/models/{model_id}/results").json()["total"] == 8
    view = api.get(prefix).json()
    assert view["resume"] == "train" and view["latestModelId"] is None
    assert view["lastTraining"]["modelId"] is None
    assert view["lastTraining"]["deletedModelId"] == model_id
    assert view["modelCount"] == 1
    assert api.get(prefix, headers={"X-MV-Approval-Preview": "1"}).json()["modelCount"] == 1
    recorded, = api.get(prefix + "/trainings").json()["items"]
    assert recorded["modelId"] is None and recorded["deletedModelId"] == model_id
    assert api.delete(prefix+f"/inspections/{run_id}").json()["deletedAt"]
    assert not root.exists()
    assert api.get(prefix + "/inspections").json()["items"] == []
    deleted, = api.get(prefix + "/inspections?archive=deleted").json()["items"]
    assert deleted["id"] == run_id and deleted["archivedAt"] and deleted["deletedAt"]
    assert [r["action"] for r in api.get(prefix+"/artifact-audit").json()["items"]] == [
        "archive_inspection","delete_model","delete_inspection"]


def test_model_cleanup_retries_only_original_deletion_and_includes_uploads(server, monkeypatch, tmp_path):
    from backend.api.v2 import image_cache
    from backend.api.v2.explanations import _display_scope

    app, api = server
    pid = create(api, "모델 파일 정리")
    project = routes_project(next(app.state.project_dir.glob(f"*-{pid}")))
    model_id = uuid.uuid4().hex
    root = Path(project["models_dir"]) / model_id
    root.mkdir()
    weights = root / "model.onnx"
    weights.write_bytes(b"weights")
    with store.transaction(project) as state:
        store.add_job(state, model_id, "training", last_state="done", evaluation={"total": 8})
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: None)
    cache = tmp_path / "preview-cache"
    cache.mkdir()
    monkeypatch.setattr(image_cache, "THUMBNAIL_CACHE_DIR", cache)
    mask, upload, other = [
        image_cache.mask_path(store.v2_dir(project), scope, "a" * 64)
        for scope in (model_id, _display_scope(project, model_id), _display_scope(project, "another"))
    ]
    for file in (mask, upload, other):
        file.write_bytes(b"test")
    base = f"/api/v2/projects/{pid}/models"
    url = base + "/" + model_id
    stale = {"cleanupOf": "2026-04-01"}
    assert api.delete(url, params=stale).status_code == 409
    assert weights.is_file() and api.get(url + "/results").json()["total"] == 8
    with monkeypatch.context() as blocked:
        unlink = Path.unlink

        def stop_upload(file, *args, **kwargs):
            if file == upload:
                raise PermissionError("read only")
            return unlink(file, *args, **kwargs)

        blocked.setattr(Path, "unlink", stop_upload)
        failed = api.delete(url)
        assert failed.status_code == 503 and failed.json()["code"] == "artifact_cleanup_pending"
    summary = api.get(url + "/results").json()
    at = summary["deletedAt"]
    assert at and summary["cleanupPending"] and summary["total"] == 8
    listing = api.get(base).json()
    assert listing["items"] == [] and listing["pendingCleanup"] == {model_id: at}
    assert api.delete(url, params=stale).status_code == 409 and upload.is_file()
    params = {"cleanupOf": at}
    assert api.delete(url, params=params).json() == dict(id=model_id, deletedAt=at)
    assert not root.exists() and not mask.exists() and not upload.exists() and other.is_file()
    assert not api.get(base).json().get("pendingCleanup")
    assert not api.get(url + "/results").json()["cleanupPending"]
    # A legacy deletion may have removed the folder but missed the preview cache.
    upload.write_bytes(b"test")
    assert api.get(base).json()["pendingCleanup"] == {model_id: at}
    assert api.delete(url, params=params).json()["deletedAt"] == at
    assert not upload.exists() and other.is_file()
    assert [r["action"] for r in api.get(f"/api/v2/projects/{pid}/artifact-audit").json()["items"]] == ["delete_model"]


def test_interrupted_inspection_cleanup_blocks_reopening_and_preserves_the_receipt(server, monkeypatch):
    app, api = server
    pid = create(api, "검사 파일 정리")
    prefix = f"/api/v2/projects/{pid}"
    project = next(routes_project(path) for path in Path(app.state.project_dir).iterdir()
                   if store.is_v2_project(path) and routes_project(path)["id"] == pid)
    run_id, model_id = uuid.uuid4().hex, uuid.uuid4().hex
    root = inspection.home(project) / run_id
    root.mkdir(parents=True)
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(modelId=model_id, mode="inspection",
                                                                 createdAt="2026-12-02T00:00:00Z")),))
        db.execute("create table photos(id integer primary key,result text,decision text)")
        db.execute("insert into photos values(1,?,null)", (json.dumps(dict(verdict="REVIEW")),))
    (root / "1").write_bytes(b"test")
    jobs = ledger()
    jobs.submit(dict(workspace_id="local", project_id=pid, actor_id="test", mode="local"),
                project["project_dir"], "inspection", {}, job_id=run_id)
    jobs.transition(run_id, jobs.get(run_id).revision, "complete")
    url = prefix + f"/inspections/{run_id}"
    assert api.get(url).status_code == 200
    assert api.post(url + "/archive").json()["archivedAt"]
    stale = {"cleanupOf": "2026-04-01"}
    assert api.delete(url, params=stale).status_code == 409 and root.is_dir()
    remove = lifecycle.shutil.rmtree

    def refuse(path, *args, **kwargs):
        if path == root:
            raise PermissionError()
        return remove(path, *args, **kwargs)

    with monkeypatch.context() as unable:
        unable.setattr(lifecycle.shutil, "rmtree", refuse)
        failure = api.delete(url)
        assert failure.status_code == 503 and failure.json()["code"] == "artifact_cleanup_pending"
    receipt = api.get(url + "/archive").json()
    assert receipt["deletedAt"] and (root / "run.sqlite").is_file()
    assert api.get(url).status_code == 404
    assert receipt["cleanupPending"]
    item, = api.get(prefix + "/inspections?archive=deleted").json()["items"]
    assert item["cleanupPending"] and item["reviewCount"] == 1
    for suffix in ("/photos", "/rows", "/photos/1/image", "/results.csv"):
        assert api.get(url + suffix).status_code == 404
    assert api.post(url + "/reports").status_code == 404
    assert api.post(url + "/photos/1/decision", json={"decision": "OK"}).status_code == 404
    assert api.get(prefix + "/inspections").json()["items"] == []
    # A crash may leave an unreadable database. Retrying must never reopen or reconstruct it.
    (root / "run.sqlite").write_bytes(b"partial")
    assert api.delete(url, params=stale).status_code == 409 and root.is_dir()
    done = api.delete(url, params={"cleanupOf": receipt["deletedAt"]})
    assert done.status_code == 200 and done.json()["deletedAt"] == receipt["deletedAt"]
    assert not done.json()["cleanupPending"] and not root.exists()
    assert api.get(url + "/archive").json() == done.json()
    assert api.delete(url).json() == done.json()
    assert [r["action"] for r in api.get(prefix + "/artifact-audit").json()["items"]] == [
        "archive_inspection", "delete_inspection"]


def test_live_inspection_references_every_designation_until_archive(server, monkeypatch):
    """The job receipt never changes, while the live spec follows the latest designation."""
    app, api = server
    project_id = create(api, "감시 중 모델 변경")
    prefix = f"/api/v2/projects/{project_id}"
    project = next(routes_project(path) for path in Path(app.state.project_dir).iterdir()
                   if not path.name.startswith(".") and store.is_v2_project(path)
                   and routes_project(path)["id"] == project_id)
    models = [uuid.uuid4().hex for _ in range(3)]
    with store.transaction(project) as state:
        for mid in models:
            folder = Path(project["models_dir"]) / mid
            folder.mkdir()
            (folder / "model.onnx").write_bytes(b"weights")
            store.add_job(state, mid, "training", last_state="done", evaluation={"total": 8})
    jobs = ledger()

    def run(ids):
        jid = uuid.uuid4().hex
        root = inspection.home(project) / jid
        root.mkdir(parents=True)
        created = "2026-12-02T00:00:00Z"
        specs = [dict(modelId=mid, createdAt=created, mode="inspection", watch=dict(folder="검사"))
                 for mid in ids]
        with inspection.connection(root) as db:
            db.execute("create table run(spec text)")
            db.execute("insert into run values(?)", (json.dumps(specs[-1]),))
            db.execute("create table photos(id integer primary key,result text,decision text)")
            inspection.watch.initialize(db)
            inspection.watch_schema(db)
            for old, new in zip(specs, specs[1:]):
                db.execute("insert into watch_models(last_photo,at,previous_spec,model) values(0,?,?,?)",
                           (created, json.dumps(old), new["modelId"]))
        jobs.submit(dict(workspace_id="local", project_id=project_id, actor_id="test", mode="local"),
                    project["project_dir"], "inspection", specs[0], job_id=jid)
        jobs.transition(jid, jobs.get(jid).revision, "complete")
        return jid

    jid = run(models)
    unrelated = run([models[0]])
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: None)
    for mid in models:
        refused = api.delete(prefix + "/models/" + mid)
        assert refused.status_code == 409, refused.text
        assert refused.json()["code"] == "model_inspection_reference"
        assert set(refused.json()["details"]["inspectionIds"]) == ({jid, unrelated} if mid == models[0] else {jid})
        assert (Path(project["models_dir"]) / mid / "model.onnx").is_file()

    def matching(mid, archive, offset=0):
        page = api.get(prefix + "/inspections", params=dict(modelId=mid, archive=archive, limit=1, offset=offset))
        assert page.status_code == 200, page.text
        return [item["id"] for item in page.json()["items"]]

    assert matching(models[0], "active") == [unrelated]
    assert matching(models[0], "active", 1) == [jid]
    for mid in models[1:]:
        assert matching(mid, "active") == [jid]
        assert matching(mid, "active", 1) == []
    assert api.post(prefix + f"/inspections/{jid}/archive").json()["archivedAt"]
    for mid in models:
        assert matching(mid, "archived") == [jid]
    assert api.delete(prefix + "/models/" + models[0]).json()["code"] == "model_inspection_reference"
    for mid in models[1:]:
        assert api.delete(prefix + "/models/" + mid).json()["deletedAt"]
    assert api.delete(prefix + f"/inspections/{jid}").json()["deletedAt"]
    for mid in models:
        assert matching(mid, "deleted") == [jid]
    assert matching("other", "all") == []


def routes_project(path):
    from backend.api.routes_project import _load_project_unfenced
    return _load_project_unfenced(path)


def test_disk_refuses_before_training(server, monkeypatch):
    _, api = server
    project_id = create(api, "디스크")
    monkeypatch.setattr(lifecycle, "capacity", lambda _: (100,1,2))
    response = api.post(f"/api/v2/projects/{project_id}/training", json={})
    assert response.status_code == 507, response.text
    assert response.json()["code"] == "disk_nearly_full"


def test_stale_field_settings_preserve_first_edit(server):
    app, api = server
    project = create(api, "동시 설정")
    path = f"/api/v2/projects/{project}/review/field-settings"
    opened = api.get(path).json()
    first = dict(opened, fieldAuditPercent=17)
    assert api.put(path, json=dict(first, expected=opened)).json() == first
    stale = api.put(path, json=dict(opened, expected=opened, fieldPendingHours=12))
    assert stale.status_code == 409
    assert stale.json()["code"] == "field_settings_changed"
    assert api.get(path).json() == first
    # The page asks for a reason before a lower share is saved. It is kept with the change and is no setting.
    # A lower share has to name the state that was read.
    lower = dict(first, fieldPendingHours=12, fieldAuditPercent=5, reason=" 표본을 볼 사람이 부족함 ")
    assert api.put(path, json=lower).json()["code"] == "field_settings_changed" and api.get(path).json() == first
    lowered = api.put(path, json=dict(lower, expected=first))
    assert lowered.status_code == 200 and "reason" not in lowered.json()
    changed = store.read_state(project_of(app, project))["accessHistory"][-1]   # the page of the rights needs a team server
    assert (changed["reason"], changed["current"]["fieldAuditPercent"]) == ("표본을 볼 사람이 부족함", 5)


def test_combined_pass_criteria_check_both_revisions_before_saving_either(server):
    _, api = server
    path = f"/api/v2/projects/{create(api, '운영 기준 교대')}"
    field_path = path + "/review/field-settings"
    opened = api.get(path)
    first = api.get(field_path).json()
    guard = {"If-Match": opened.headers["etag"]}
    body = dict(missRateTarget=.001, fieldSettings=dict(first, expected=first, fieldAuditPercent=30))
    assert api.patch(path, json=body).status_code == 409
    assert api.patch(path, json=dict(body, fieldSettings=first), headers=guard).status_code == 409
    assert api.patch(path, json=dict(body, name="다른 이름"), headers=guard).status_code == 422
    assert api.get(path).json()["name"] == opened.json()["name"]
    assert api.get(field_path).json() == first
    assert api.get(path).json()["missRateTarget"] == .05

    # A new sampling requirement should leave the miss-rate target untouched on conflict.
    changed = dict(first, fieldPendingHours=12)
    assert api.put(field_path, json=dict(changed, expected=first)).json() == changed
    conflict = api.patch(path, json=body, headers=guard)
    assert conflict.status_code == 409 and conflict.json()["code"] == "field_settings_changed"
    assert api.get(path).json()["missRateTarget"] == .05
    assert api.get(field_path).json() == changed

    # An old target should not change today's sample or deadline either.
    assert api.patch(path, json=dict(missRateTarget=.02), headers=guard).status_code == 200
    body["fieldSettings"] = dict(changed, expected=changed, fieldAuditPercent=30)
    conflict = api.patch(path, json=body, headers=guard)
    assert conflict.status_code == 409 and conflict.json()["code"] == "policy_changed"
    assert api.get(path).json()["missRateTarget"] == .02
    assert api.get(field_path).json() == changed

    saved = api.patch(path, json=body, headers={"If-Match": api.get(path).headers["etag"]})
    assert saved.status_code == 200 and saved.json()["missRateTarget"] == .001
    assert saved.headers["etag"] == api.get(path).headers["etag"] != guard["If-Match"]
    assert api.get(field_path).json() == dict(changed, fieldAuditPercent=30)


def test_retention_stale_save_keeps_the_newer_policy_and_audit(server):
    _, api = server
    prefix = "/api/v2/projects/" + create(api, "보관 정책")
    path = prefix + "/retention"
    headers = {"X-Modu-Retention-Previous": "null"}
    assert api.put(path, json={"keepRecentModels": 4}, headers=headers).status_code == 200
    for previous in ("null", "2", "invalid"):
        refused = api.put(path, json={"keepRecentModels": 1}, headers={"X-Modu-Retention-Previous": previous})
        assert refused.status_code == 409
        assert refused.json()["code"] == "retention_changed"
        assert api.get(path).json()["keepRecentModels"] == 4
    changes = [row for row in api.get(prefix + "/artifact-audit").json()["items"] if row["action"] == "set_retention"]
    assert [row["keepRecentModels"] for row in changes] == [4]
    assert api.put(path, json={"keepRecentModels": None}, headers={"X-Modu-Retention-Previous": "4"}).status_code == 200
    assert api.get(path).json()["keepRecentModels"] is None


def test_storage_subtotal_identifies_unreadable_projects(server, monkeypatch):
    _, api = server
    create(api, "읽을 수 있는 프로젝트")
    missing = create(api, "확인할 프로젝트")
    load = lifecycle._load_project_unfenced

    def unreadable(path):
        item = load(path)
        if item["id"] == missing:
            raise ValueError("unreadable")
        return item

    path = "/api/v2/server/disk-usage"
    assert api.get(path).json()["unavailableProjects"] == 0
    monkeypatch.setattr(lifecycle, "_load_project_unfenced", unreadable)
    result = api.get(path)
    assert result.status_code == 200
    assert result.json()["unavailableProjects"] == 1
    assert missing not in result.text


def test_admin_registration_never_trims_a_linux_folder_path(server, tmp_path, monkeypatch):
    api = admin_client(server[0])
    endpoint = "/api/v2/server/inspection-folders"
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    source, output = (tmp_path / "검사,  앞 ", tmp_path / "보관 ")
    for folder in (source, output):
        folder.mkdir()
        folder.with_name(folder.name.strip()).mkdir()
    body = dict(name=" 현장 확인 ", input=str(source) + "/", output=str(output) + "/", outputName=" 분류 사본 ")
    before = api.get(endpoint).json()
    for key, value in (("input", str(source)), ("output", str(output)), ("input", " " + str(source).rstrip())):
        refused = api.post(endpoint, json={**body, key: value})
        assert refused.status_code == 422
        assert refused.json()["code"] == "ambiguous_folder_path"
        assert str(tmp_path) not in refused.text
    split = tmp_path / "두\n줄"
    split.mkdir()
    rejected = api.post(endpoint, json={**body, "input": str(split)})
    assert rejected.status_code == 422 and rejected.json()["code"] == "invalid_folder_path"
    assert api.get(endpoint).json() == before
    saved = api.post(endpoint, json=body)
    assert saved.status_code == 201
    row = next(row for row in api.get(endpoint).json()["items"] if row["id"] == saved.json()["id"])
    assert row["name"] == "현장 확인" and row["outputName"] == "분류 사본"
    assert row["input"] == str(source) and row["output"] == str(output)
    assert not row["issues"]
    assert api.delete(endpoint + "/" + row["id"]).status_code == 204


def test_stale_admin_folder_rename_and_removal_leave_the_reviewed_registration_intact(server, tmp_path, monkeypatch):
    api = admin_client(server[0])
    source = tmp_path / "originals"
    output = tmp_path / "copies"
    source.mkdir()
    output.mkdir()
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    path = "/api/v2/server/inspection-folders"
    previous = api.post(path, json={"name": "첫 번째 입력", "input": str(source), "output": str(output)})
    assert previous.status_code == 201
    first = previous.json()
    entry = path + "/" + first["id"]
    listed = next(row for row in api.get(path).json()["items"] if row["id"] == first["id"])
    assert listed["revision"] and listed["revision"] == first["revision"]
    header = "X-Modu-Folder-Revision"
    original = {header: first["revision"]}
    updated = api.patch(entry, json={"name": first["name"], "outputName": "확정 보관"}, headers=original)
    assert updated.status_code == 200
    latest = updated.json()["revision"]
    assert latest and latest != first["revision"]
    for stale in (original, {header: ""}, {header: "invalid"}):
        for reply in (api.patch(entry, json={"name": "변경"}, headers=stale), api.delete(entry, headers=stale)):
            assert reply.status_code == 409
            assert reply.json()["code"] == "folder_changed"
            assert str(source) not in reply.text
    current = next(row for row in api.get(path).json()["items"] if row["id"] == first["id"])
    assert current["revision"] == latest
    assert current["name"] == first["name"] and current["outputName"] == "확정 보관"
    renamed = api.patch(entry, json={"name": "새 이름"}, headers={header: latest})
    assert renamed.status_code == 200
    assert api.delete(entry, headers={header: latest}).status_code == 409
    assert api.delete(entry, headers={header: renamed.json()["revision"]}).status_code == 204
    assert source.is_dir() and output.is_dir()
