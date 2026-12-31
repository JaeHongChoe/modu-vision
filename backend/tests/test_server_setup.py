"""Administrator setup: approved pretrained file upload and registration, backup records, admin summary."""

import errno
import hashlib
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import pretrained_registry
from backend.engine import training_recipes
from backend.team_upgrade_precheck import weight_approved

SAMPLE = bytes(range(256)) * 300  # 76,800 bytes: several chunks when the chunk size is lowered below


@pytest.fixture
def setup_api(tmp_path, monkeypatch):
    from backend.main import create_app

    cache = tmp_path / "weights"
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(cache))
    monkeypatch.delenv("MODU_GETITUNE_PRETRAINED", raising=False)
    digest = hashlib.sha256(SAMPLE).hexdigest()
    monkeypatch.setitem(training_recipes.DENSE_WEIGHTS, "yolox_tiny", ("fixture_tiny.pth", digest))
    monkeypatch.setitem(training_recipes.PINNED_WEIGHTS, "yolox_tiny", ("fixture_tiny.pth", digest))
    monkeypatch.setattr(pretrained_registry, "DENSE_WEIGHTS", training_recipes.DENSE_WEIGHTS)
    monkeypatch.setattr(pretrained_registry, "CHUNK_BYTES", 32 * 1024)
    app = create_app(project_dir=str(tmp_path / "projects"))
    actor = {"administrator": True, "username": "admin"}

    @app.middleware("http")
    async def team_actor(request, call_next):
        if actor is not None:
            request.state.team_actor = dict(actor)
        return await call_next(request)

    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    return api, cache, digest, actor


def item(api, recipe="yolox_tiny"):
    return next(i for i in api.get("/api/v2/server/pretrained").json()["items"] if i["recipe"] == recipe)


def send(api, upload, data, offset):
    return api.put(f"/api/v2/server/pretrained/uploads/{upload}?offset={offset}", content=data,
                   headers={"Content-Type": "application/octet-stream"})


def test_upload_keeps_the_reviewed_basename_for_resume(setup_api):
    api, cache, _, _ = setup_api
    name = "a" * 200 + "-끝-①.bin"
    start = api.post("/api/v2/server/pretrained/yolox_tiny/uploads",
                     json={"fileName": "folder/" + name, "sizeBytes": len(SAMPLE)})
    assert start.status_code == 200
    assert start.json()["fileName"] == name
    upload = start.json()["uploadId"]
    assert send(api, upload, SAMPLE[:20], 0).json()["fileName"] == name
    assert item(api)["pendingUpload"]["fileName"] == name
    assert item(api)["pendingUpload"]["receivedBytes"] == 20
    assert not (cache / "folder").exists()
    assert api.delete(f"/api/v2/server/pretrained/uploads/{upload}").status_code == 204


def test_upload_resumes_verifies_full_hash_and_records_review(setup_api):
    api, cache, digest, _ = setup_api
    assert item(api)["state"] == "missing"
    start = api.post("/api/v2/server/pretrained/yolox_tiny/uploads",
                     json={"fileName": "fixture_tiny.pth", "sizeBytes": len(SAMPLE)})
    assert start.status_code == 200, start.text
    upload = start.json()["uploadId"]
    chunk = pretrained_registry.CHUNK_BYTES
    assert send(api, upload, SAMPLE[:chunk], 0).json()["receivedBytes"] == chunk
    # A repeated or stale chunk is refused with the server's position, so the client resumes there.
    stale = send(api, upload, SAMPLE[:chunk], 0)
    assert stale.status_code == 409 and stale.json()["details"]["receivedBytes"] == chunk
    # Another browser sees the unfinished upload (resume after closing the page).
    pending = item(api)["pendingUpload"]
    assert pending["uploadId"] == upload and pending["receivedBytes"] == chunk
    early = api.post(f"/api/v2/server/pretrained/uploads/{upload}/complete", json={"licenceNote": "검토 완료"})
    assert early.status_code == 409 and early.json()["code"] == "upload_incomplete"
    offset = chunk
    while offset < len(SAMPLE):
        response = send(api, upload, SAMPLE[offset:offset + chunk], offset)
        assert response.status_code == 200, response.text
        offset = response.json()["receivedBytes"]
    blank = api.post(f"/api/v2/server/pretrained/uploads/{upload}/complete", json={"licenceNote": "   "})
    assert blank.status_code == 422 and blank.json()["code"] == "licence_note_required"
    assert not weight_approved(cache, digest)
    done = api.post(f"/api/v2/server/pretrained/uploads/{upload}/complete",
                    json={"licenceNote": "Apache-2.0 표기 확인, 사내 사용 승인"})
    assert done.status_code == 200, done.text
    row = next(i for i in done.json()["items"] if i["recipe"] == "yolox_tiny")
    assert (row["state"], row["approvedVia"], row["approvedBy"]) == ("approved", "upload", "admin")
    assert row["licenceNote"] == "Apache-2.0 표기 확인, 사내 사용 승인" and row["pendingUpload"] is None
    assert (cache / "fixture_tiny.pth").read_bytes() == SAMPLE
    # The training path's own rule (hash + recorded review) now accepts the file.
    assert weight_approved(cache, digest)
    assert training_recipes.weight_state("yolox_tiny", cache, refresh=True) == "verified"
    assert not any((cache / pretrained_registry.UPLOADS).iterdir())


def test_received_upload_can_be_completed_later_and_leftovers_go_once_approved(setup_api):
    """Review finding: a file sent in full stayed listed as interrupted after the page was reopened."""
    api, cache, digest, _ = setup_api
    row = item(api)
    # The screen names the official source and terms next to the pinned hash.
    assert row["source"].startswith("https://") and row["sourcePage"].startswith("https://")
    assert row["licenceUrl"].startswith("https://") and row["licence"]

    def upload(data):
        uid = api.post("/api/v2/server/pretrained/yolox_tiny/uploads",
                       json={"fileName": "fixture_tiny.pth", "sizeBytes": len(data)}).json()["uploadId"]
        for offset in range(0, len(data), pretrained_registry.CHUNK_BYTES):
            send(api, uid, data[offset:offset + pretrained_registry.CHUNK_BYTES], offset).raise_for_status()
        return uid

    # A second browser left a partial copy of the same file behind.
    stray = api.post("/api/v2/server/pretrained/yolox_tiny/uploads",
                     json={"fileName": "other-name.pth", "sizeBytes": len(SAMPLE)}).json()["uploadId"]
    send(api, stray, SAMPLE[:pretrained_registry.CHUNK_BYTES], 0).raise_for_status()
    full = upload(SAMPLE)
    # Reopening the page: the newest upload is received in full, so it can be approved without sending again.
    pending = item(api)["pendingUpload"]
    assert pending["uploadId"] == full and pending["receivedBytes"] == pending["sizeBytes"] == len(SAMPLE)
    done = api.post(f"/api/v2/server/pretrained/uploads/{full}/complete", json={"licenceNote": "검토 완료"})
    assert done.status_code == 200, done.text
    row = item(api)
    assert row["state"] == "approved" and row["pendingUpload"] is None
    assert weight_approved(cache, digest)
    assert api.get(f"/api/v2/server/pretrained/uploads/{stray}").status_code == 404
    assert not any((cache / pretrained_registry.UPLOADS).iterdir())


def test_wrong_file_is_refused_and_removed(setup_api):
    api, cache, digest, _ = setup_api
    wrong = SAMPLE[:-1] + b"x"
    upload = api.post("/api/v2/server/pretrained/yolox_tiny/uploads",
                      json={"fileName": "other.pth", "sizeBytes": len(wrong)}).json()["uploadId"]
    for offset in range(0, len(wrong), pretrained_registry.CHUNK_BYTES):
        send(api, upload, wrong[offset:offset + pretrained_registry.CHUNK_BYTES], offset).raise_for_status()
    refused = api.post(f"/api/v2/server/pretrained/uploads/{upload}/complete", json={"licenceNote": "검토 완료"})
    assert refused.status_code == 422 and refused.json()["code"] == "hash_mismatch"
    assert refused.json()["details"]["sha256"] == hashlib.sha256(wrong).hexdigest()
    assert "받은 파일은 지웠습니다." in refused.json()["message"]
    assert not (cache / "fixture_tiny.pth").exists() and not weight_approved(cache, digest)
    assert api.get(f"/api/v2/server/pretrained/uploads/{upload}").status_code == 404
    assert item(api)["state"] == "missing"


@pytest.mark.parametrize("operation", ["discard", "mismatch"])
@pytest.mark.parametrize("failure", [errno.EACCES, errno.ENOSPC], ids=["permission", "space"])
def test_upload_delete_failure_keeps_the_transfer_for_retry(setup_api, monkeypatch, operation, failure):
    api, cache, digest, _ = setup_api
    data = b"not the pinned contents"
    base = "/api/v2/server/pretrained"
    upload = api.post(base + "/yolox_tiny/uploads",
                      json={"fileName": "part.bin", "sizeBytes": len(data)}).json()["uploadId"]
    assert send(api, upload, data, 0).status_code == 200
    url = f"{base}/uploads/{upload}"
    folder = cache / pretrained_registry.UPLOADS / upload
    unlink = os.unlink

    def refuse_part(path, *args, **kwargs):
        if Path(path).name == "data.part":
            raise OSError(failure, "test")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as blocked:
        blocked.setattr(os, "unlink", refuse_part)
        if operation == "discard":
            response = api.delete(url)
        else:
            response = api.post(url + "/complete", json={"licenceNote": "검토 완료"})
    if failure == errno.ENOSPC:
        assert response.status_code == 507 and response.json()["code"] == "disk_nearly_full"
    else:
        if operation == "discard":
            assert response.status_code == 409 and response.json()["code"] == "upload_delete_failed"
        else:
            assert response.status_code == 422 and response.json()["code"] == "hash_mismatch"
            assert response.json()["details"]["sha256"] == hashlib.sha256(data).hexdigest()
        assert "받은 파일을 지우지 못했습니다." in response.json()["message"]
        assert "설치 관리자" in response.json()["message"]
    assert "지웠습니다" not in response.json()["message"]
    assert not (cache / "fixture_tiny.pth").exists() and not weight_approved(cache, digest)
    assert (folder / "data.part").read_bytes() == data
    assert item(api)["pendingUpload"]["uploadId"] == upload
    assert api.get(url).json()["receivedBytes"] == len(data)
    assert api.delete(url).status_code == 204
    assert not folder.exists()
    assert item(api)["pendingUpload"] is None


def test_partial_upload_cleanup_does_not_claim_the_payload_remains(setup_api, monkeypatch):
    api, cache, _, _ = setup_api
    base = "/api/v2/server/pretrained"
    upload = api.post(base + "/yolox_tiny/uploads", json={"fileName": "part.bin", "sizeBytes": 4}).json()["uploadId"]
    assert send(api, upload, b"abc", 0).status_code == 200
    url = f"{base}/uploads/{upload}"
    folder = cache / pretrained_registry.UPLOADS / upload
    unlink = os.unlink

    def refuse_meta(path, *args, **kwargs):
        if Path(path).name == "meta.json":
            raise PermissionError
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as blocked:
        blocked.setattr(os, "unlink", refuse_meta)
        response = api.delete(url)
    assert response.status_code == 409 and response.json()["code"] == "upload_cleanup_failed"
    assert "받은 파일은 지웠지만 임시 폴더를 정리하지 못했습니다." in response.json()["message"]
    assert not (folder / "data.part").exists() and (folder / "meta.json").is_file()
    assert item(api)["pendingUpload"]["receivedBytes"] == 0
    assert api.delete(url).status_code == 204
    assert not folder.exists()


def test_oversized_chunk_unknown_recipe_and_cancel(setup_api):
    api, cache, _, _ = setup_api
    assert api.post("/api/v2/server/pretrained/dinov3/uploads",
                    json={"fileName": "x.pth", "sizeBytes": 10}).status_code == 404
    assert api.post("/api/v2/server/pretrained/yolox_tiny/uploads",
                    json={"fileName": "x.pth", "sizeBytes": 5 * 1024**3}).json()["code"] == "invalid_size"
    upload = api.post("/api/v2/server/pretrained/yolox_tiny/uploads",
                      json={"fileName": "x.pth", "sizeBytes": len(SAMPLE)}).json()["uploadId"]
    too_big = send(api, upload, b"\0" * (pretrained_registry.CHUNK_BYTES + 1), 0)
    assert too_big.status_code == 413
    assert api.put(f"/api/v2/server/pretrained/uploads/{upload}?offset=0", content=b"x",
                   headers={"Content-Type": "text/plain"}).status_code == 415
    assert api.delete(f"/api/v2/server/pretrained/uploads/{upload}").status_code == 204
    assert api.get(f"/api/v2/server/pretrained/uploads/{upload}").status_code == 404
    assert api.get("/api/v2/server/pretrained/uploads/..%2f..").status_code == 404


def test_server_path_registration_requires_hash_and_note(setup_api):
    api, cache, digest, _ = setup_api
    path = "/api/v2/server/pretrained/yolox_tiny/approval"
    missing = api.post(path, json={"licenceNote": "검토 완료"})
    assert missing.status_code == 409 and missing.json()["code"] == "file_missing"
    assert missing.json()["details"]["installDir"] == str(cache)
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "fixture_tiny.pth").write_bytes(SAMPLE[:-1])
    assert item(api)["state"] == "invalid"
    assert api.post(path, json={"licenceNote": "검토 완료"}).json()["code"] == "hash_mismatch"
    (cache / "fixture_tiny.pth").write_bytes(SAMPLE)
    assert item(api)["state"] == "unapproved"
    assert api.post(path, json={"licenceNote": ""}).status_code == 422
    approved = api.post(path, json={"licenceNote": "서버에 복사한 원본, 사용 조건 검토"})
    assert approved.status_code == 200, approved.text
    assert item(api)["approvedVia"] == "server_path" and weight_approved(cache, digest)


def _finished_upload(api):
    path = "/api/v2/server/pretrained"
    start = api.post(f"{path}/yolox_tiny/uploads", json={"fileName": "review.pth", "sizeBytes": len(SAMPLE)})
    start.raise_for_status()
    upload = start.json()["uploadId"]
    chunk = pretrained_registry.CHUNK_BYTES
    for offset in range(0, len(SAMPLE), chunk):
        send(api, upload, SAMPLE[offset:offset + chunk], offset).raise_for_status()
    return f"{path}/uploads/{upload}/complete"


@pytest.mark.parametrize("via", ["server_path", "upload"])
def test_conditional_approval_preserves_a_newer_review(setup_api, via):
    api, cache, digest, _ = setup_api
    cache.mkdir(exist_ok=True)
    target = cache / "fixture_tiny.pth"
    target.write_bytes(SAMPLE)
    direct = "/api/v2/server/pretrained/yolox_tiny/approval"
    first = {"licenceNote": "먼저 확인한 근거", "ifUnapproved": True}
    api.post(direct, json=first).raise_for_status()
    receipt = cache / f"{digest}.approval.json"
    before = receipt.read_bytes()
    original = target.stat()
    request = direct if via == "server_path" else _finished_upload(api)
    stale = api.post(request, json={"licenceNote": "이전 화면의 승인", "ifUnapproved": True})
    assert stale.status_code == 412 and stale.json()["code"] == "approval_changed"
    assert receipt.read_bytes() == before
    assert target.stat().st_ino == original.st_ino and target.read_bytes() == SAMPLE
    assert item(api)["licenceNote"] == first["licenceNote"] and item(api)["approvedVia"] == "server_path"
    # Unconditional registration remains available to existing administrative tools.
    api.post(direct, json={"licenceNote": "의도적으로 다시 검토한 내용"}).raise_for_status()
    assert item(api)["licenceNote"] == "의도적으로 다시 검토한 내용"


def test_restoring_a_missing_approved_file_allows_a_fresh_review(setup_api):
    api, cache, digest, _ = setup_api
    cache.mkdir(exist_ok=True)
    (cache / f"{digest}.approval.json").write_text(json.dumps({"sha256": digest, "licenceNote": "이전 검토"}))
    assert item(api)["state"] == "missing"
    api.post(_finished_upload(api), json={"licenceNote": "복구 후 검토", "ifUnapproved": True}).raise_for_status()
    assert item(api)["licenceNote"] == "복구 후 검토" and item(api)["approvedVia"] == "upload"


@pytest.mark.parametrize("first_via", ["server_path", "upload"])
def test_simultaneous_reviews_share_the_same_digest_lock(setup_api, monkeypatch, first_via):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from backend import team_pretrained

    api, cache, digest, _ = setup_api
    upload = _finished_upload(api)
    direct = "/api/v2/server/pretrained/yolox_tiny/approval"
    first, second = (upload, direct) if first_via == "upload" else (direct, upload)
    if first_via == "server_path":
        (cache / "fixture_tiny.pth").write_bytes(SAMPLE)
    original = pretrained_registry.write_receipt
    started, release = Event(), Event()

    def hold(folder, recipe, note, actor, via):
        if note == "먼저 요청한 승인":
            started.set()
            assert release.wait(10)
        return original(folder, recipe, note, actor, via)

    monkeypatch.setattr(pretrained_registry, "write_receipt", hold)
    with ThreadPoolExecutor(max_workers=1) as pool:
        active = pool.submit(api.post, first, json={"licenceNote": "먼저 요청한 승인", "ifUnapproved": True})
        try:
            assert started.wait(10)
            other = api.post(second, json={"licenceNote": "동시에 요청한 승인", "ifUnapproved": True})
            assert other.status_code == 409 and other.json()["code"] == "approval_busy"
            monkeypatch.setattr(sys, "argv", ["register", digest, "--licence-note", "명령으로 동시 요청"])
            with pytest.raises(SystemExit) as refused:
                team_pretrained.main()
            assert refused.value.code == 2 and not weight_approved(cache, digest)
        finally:
            release.set()
        active.result(10).raise_for_status()
    assert item(api)["approvedVia"] == first_via and item(api)["licenceNote"] == "먼저 요청한 승인"
    assert weight_approved(cache, digest)


def test_unreadable_review_never_installs_or_approves_a_file(setup_api, monkeypatch):
    from backend import team_pretrained

    api, cache, digest, _ = setup_api
    base = "/api/v2/server/pretrained"
    target = cache / "fixture_tiny.pth"
    upload = api.post(f"{base}/yolox_tiny/uploads",
                      json={"fileName": target.name, "sizeBytes": len(SAMPLE)}).json()["uploadId"]
    chunk = pretrained_registry.CHUNK_BYTES
    for offset in range(0, len(SAMPLE), chunk):
        send(api, upload, SAMPLE[offset:offset + chunk], offset).raise_for_status()
    samples = ("\u3164", "\u115f\u1160", "\u034f", "\u2800", "\uffa0", "\u0300", "\u200b", "\u2060")
    for text in samples:
        refused = api.post(f"{base}/uploads/{upload}/complete", json={"licenceNote": text})
        assert refused.status_code == 422 and refused.json()["code"] == "licence_note_required"
        assert not target.exists() and not weight_approved(cache, digest)
        assert item(api)["pendingUpload"]["receivedBytes"] == len(SAMPLE)

    target.write_bytes(SAMPLE)
    path = f"{base}/yolox_tiny/approval"
    for text in samples:
        refused = api.post(path, json={"licenceNote": text})
        assert refused.status_code == 422 and refused.json()["code"] == "licence_note_required"
        monkeypatch.setattr(sys, "argv", ["register", digest, "--licence-note", text])
        with pytest.raises(SystemExit) as error:
            team_pretrained.main()
        assert error.value.code == 2
        assert not weight_approved(cache, digest)
    assert item(api)["pendingUpload"]["uploadId"] == upload
    assert not (cache / f"{digest}.approval.json").exists()


def test_unreadable_review_on_old_installation_needs_renewal(setup_api, tmp_path):
    api, cache, digest, _ = setup_api
    cache.mkdir(exist_ok=True)
    (cache / "fixture_tiny.pth").write_bytes(SAMPLE)
    receipt = cache / f"{digest}.approval.json"
    receipt.write_text(json.dumps({"sha256": digest, "licenceNote": "\u115f\u1160\u3164"}))
    assert item(api)["state"] == "unapproved" and item(api)["licenceNote"] is None
    assert not weight_approved(cache, digest)
    assert training_recipes.weight_state("yolox_tiny", cache, refresh=True) == "missing"

    # As in the upgrade script, run just the candidate precheck on the existing data, before any write.
    from backend import team_upgrade_precheck

    data = tmp_path / "older"
    project = data / "projects" / "review"
    (project / "v2").mkdir(parents=True)
    model = project / "models" / "current"
    model.mkdir(parents=True)
    (project / "project.json").write_text(json.dumps({"task": "detection"}))
    (project / "v2" / "state.json").write_text(json.dumps({"activeModelId": model.name}))
    (model / "model_meta.json").write_text(json.dumps({"pretrained": True, "initialWeightsSha256": digest}))
    script = Path(team_upgrade_precheck.__file__).read_text(encoding="utf-8")

    def check(code):
        reply = subprocess.run([sys.executable, "-I", "-", str(data)], input=script, capture_output=True,
                               text=True, timeout=20)
        assert reply.returncode == code
        assert ("--ack-pretrained-removal" in reply.stderr) == (code == 3)
        assert (project / "v2" / "state.json").read_text() == json.dumps({"activeModelId": model.name})

    check(3)
    note = "사용 범위 검토 · 자료 e\u0301"
    assert api.post("/api/v2/server/pretrained/yolox_tiny/approval",
                    json={"licenceNote": " " + note + " "}).status_code == 200
    assert item(api)["state"] == "approved" and item(api)["licenceNote"] == note
    assert weight_approved(cache, digest)
    assert training_recipes.weight_state("yolox_tiny", cache, refresh=True) == "verified"
    check(0)


def test_members_read_state_only_and_cannot_install(setup_api):
    api, cache, _, actor = setup_api
    actor.update(administrator=False, username="member")
    view = api.get("/api/v2/server/pretrained").json()
    assert view["installDir"] is None and all(i["pendingUpload"] is None for i in view["items"])
    assert api.post("/api/v2/server/pretrained/yolox_tiny/uploads",
                    json={"fileName": "x.pth", "sizeBytes": 10}).status_code == 403
    assert api.post("/api/v2/server/pretrained/yolox_tiny/approval",
                    json={"licenceNote": "검토"}).status_code == 403
    assert api.get("/api/v2/server/admin-summary").status_code == 403
    assert api.get("/api/v2/server/backups").status_code == 403


def test_admin_summary_single_install(setup_api):
    api, _, _, actor = setup_api
    actor.clear()
    summary = api.get("/api/v2/server/admin-summary")
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["users"] is None
    assert body["pretrained"]["total"] == 2 and body["pretrained"]["approved"] == 0
    assert body["pretrained"]["states"] == {"detection": "missing", "segmentation": "missing"}
    assert body["backup"]["teamInstall"] is False and body["backup"]["history"] == []
    assert body["storage"]["totalBytes"] > 0 and body["alerts"]["failedAlerts"] == 0


def test_summary_lists_only_affected_projects_and_marks_partial_results(setup_api, monkeypatch):
    from backend.api.v2 import operations_status, paging, server_setup

    api, _, _, actor = setup_api
    actor.clear()
    projects = [{"id": str(i), "name": f"검사 {i}"} for i in range(3)]
    monkeypatch.setattr(paging, "project_page", lambda *args: projects)
    monkeypatch.setattr(operations_status, "status", lambda project: {"storageIssues": []})
    monkeypatch.setattr(operations_status, "stopped_inputs", lambda current: [])

    def failed(project, active_model):
        if project == projects[2]:
            raise OSError
        return server_setup._ProjectAlerts(failed=int(project == projects[0]))

    monkeypatch.setattr(server_setup, "_project_alerts", failed)
    alerts = api.get("/api/v2/server/admin-summary").json()["alerts"]
    assert alerts["projectIdsByAlert"] == {"failedAlerts": ["0"]}
    assert alerts["affectedProjects"] == [projects[0]]
    assert alerts["projectsWithIssues"] == 1 and alerts["projectsChecked"] == 2
    assert alerts["incomplete"] is True


def test_summary_counts_failed_mail_and_webhook_with_same_delivery_number(tmp_path, monkeypatch):
    from backend.api.v2 import alert_mail, decision_records, server_setup, store

    monkeypatch.setattr(store, "v2_dir", lambda _: tmp_path)
    with decision_records.connection(tmp_path) as db:
        alert_mail.schema(db)
        db.execute("insert into mes.mail_failed values(1,'reject_suspended','{}','2026-12-14',10)")
        db.execute("insert into mes.failed_alerts values(1,'input_stopped','{}','2026-12-14',10)")
    assert server_setup._project_alerts({}, None) == server_setup._ProjectAlerts(
        failed=2, retrying=0, blocked_mail=False, held=0, reject_stopped=False
    )


def _project(root, pid="p1"):
    folder = root / "projects" / pid
    folder.mkdir(parents=True)
    return folder


def test_backup_command_prints_counts_and_records_history(tmp_path, monkeypatch):
    from backend import team_restore

    root = tmp_path / "data"
    (root / "projects").mkdir(parents=True)
    (root / "state").mkdir()
    (root / "state" / "note.txt").write_text("x" * 5000)
    monkeypatch.setattr(team_restore, "inventory", lambda root: {
        "a": dict(photos=1200, labels=2, models=2, decisions=350, hashes={}),
        "b": dict(photos=816, labels=2, models=1, decisions=0, hashes={}),
    })
    record = team_restore.backup(root, tmp_path / "manual.tar.gz")
    assert record["result"] == "succeeded" and record["kind"] == "manual"
    assert (record["projects"], record["photos"], record["models"], record["decisions"]) == (2, 2016, 3, 350)
    assert record["sizeBytes"] == (tmp_path / "manual.tar.gz").stat().st_size and record["durationSeconds"] >= 0
    line = team_restore.backup_summary(record)
    assert line.startswith("백업 완료 · manual.tar.gz · 크기 ") and "사진 2,016장" in line and "판정 350건" in line
    assert "소요 " in line
    team_restore.backup(root, tmp_path / "scheduled.tar.gz", "scheduled")
    history = team_restore.backup_history(root)
    assert [row["kind"] for row in history] == ["scheduled", "manual"]
    status = json.loads((root / "backups" / team_restore.BACKUP_STATUS).read_text(encoding="utf-8"))
    assert status["finishedAt"] == history[0]["finishedAt"] and status["kind"] == "scheduled"


@pytest.mark.parametrize("size,text", [
    (0, "0 B"), (37, "37 B"), (5000, "5 KiB"), (5 * 1024**2, "5.0 MiB"), (21 * 1024**2 // 4, "5.3 MiB"),
    (157 * 1024**2, "157 MiB"), (3 * 1024**3, "3.0 GiB"), (1500 * 1024**3, "1,500.0 GiB"),
])
def test_human_size(size, text):
    from backend.team_restore import human_size
    assert human_size(size) == text


def test_backup_cli_reports_success_and_failure(tmp_path):
    root = tmp_path / "data"
    (root / "projects").mkdir(parents=True)
    repo = Path(__file__).resolve().parents[2]
    from backend.tests.prepared_installation import prepare
    prepare(root)
    command = [sys.executable, "-m", "backend.team_restore", "backup", str(root), str(tmp_path / "one.tar.gz")]
    done = subprocess.run(command, cwd=repo, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("백업 완료 · one.tar.gz · 크기 ") and "프로젝트 0개 · 사진 0장" in done.stdout
    again = subprocess.run(command, cwd=repo, capture_output=True, text=True)
    assert again.returncode == 1 and "백업 파일이 이미 있습니다" in again.stderr
    from backend.team_restore import backup_history
    assert [row["result"] for row in backup_history(root)] == ["failed", "succeeded"]


@pytest.mark.parametrize("signum", ["SIGINT", "SIGTERM"])
def test_interrupted_backup_is_visible_and_previous_archive_restores(tmp_path, signum):
    from backend.team_restore import backup_history

    root = tmp_path / "data"
    (root / "projects").mkdir(parents=True)
    (root / "cache").mkdir(exist_ok=True)
    (root / "cache" / "sample").write_bytes(b"original")
    previous = tmp_path / "first.tar.gz"
    from backend.tests.prepared_installation import prepare
    prepare(root)
    command = [sys.executable, "-m", "backend.team_restore"]
    subprocess.run([*command, "backup", root, previous], check=True)
    target = tmp_path / "next.tar.gz"
    # Deliver the signal after writing a member, before publishing the archive.
    script = """
import os, signal, sys, tarfile
from backend.team_restore import main
add = tarfile.TarFile.add
def interrupt(*args, **kwargs):
    add(*args, **kwargs)
    os.kill(os.getpid(), signum)
signum = getattr(signal, sys.argv.pop())
signal.signal(signal.SIGINT, signal.SIG_IGN)
tarfile.TarFile.add = interrupt
main()
"""
    stopped = subprocess.run([sys.executable, "-c", script, "backup", root, target, signum],
                             capture_output=True, text=True)
    assert stopped.returncode == 1 and "백업이 중단되었습니다" in stopped.stderr
    assert not target.exists() and not list(tmp_path.glob(".backup-*"))
    failure, success = backup_history(root)
    assert failure["result"] == "failed" and "새 파일 이름" in failure["error"]
    assert success["result"] == "succeeded"
    fresh = tmp_path / "fresh"
    subprocess.run([*command, "restore", fresh, previous], check=True)
    assert (fresh / "cache" / "sample").read_bytes() == b"original"


def test_backups_endpoint_shows_records_and_next_run(setup_api, monkeypatch, tmp_path):
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from backend import backup_schedule, team_restore

    api, _, _, _ = setup_api
    root = tmp_path
    team_restore.record_backup(root, dict(result="succeeded", kind="scheduled", finishedAt="2026-12-12T03:00:20+00:00",
                                          durationSeconds=17.2, sizeBytes=157 * 1024**2, archive="x.tar.gz",
                                          projects=1, photos=350, models=2, decisions=350))
    monkeypatch.setattr(api.app.state, "team_accounts", SimpleNamespace(display_names=dict), raising=False)
    monkeypatch.setattr(backup_schedule, "read", lambda root: backup_schedule.Schedule(
        "active", next_run=datetime(2026, 12, 13, 3, tzinfo=timezone.utc)))
    view = api.get("/api/v2/server/backups").json()
    assert view["schedule"] == "active" and view["nextRunAt"].startswith("2026-12-13T03:00:00")
    assert view["history"][0]["photos"] == 350 and view["history"][0]["kind"] == "scheduled"


def test_the_backup_folder_shows_what_it_holds_and_when_the_next_backup_will_not_fit(monkeypatch, tmp_path):
    """Nothing deletes a backup made by hand, so the administrator has to see what they take."""
    from backend import disk_space
    from backend.api.v2.server_setup import backup_overview

    empty = backup_overview(tmp_path, True).files
    assert (empty.count, empty.bytes, empty.keptCount, empty.keptBytes) == (0, 0, 0, 0)
    assert empty.nextFits is None, "the size of a first backup is not known"
    assert backup_overview(tmp_path, False).files is None
    scheduled = tmp_path / "backups" / "scheduled"
    scheduled.mkdir(parents=True, exist_ok=True)
    (scheduled / "20261221T030000000000000Z.tar.gz").write_bytes(b"x" * 300)
    (tmp_path / "backups" / "20261220T010203Z-0123456789ab-Abcdefgh.tar.gz").write_bytes(b"x" * 500)
    (scheduled / "before-line2.tgz").write_bytes(b"x" * 70)
    (tmp_path / "backups" / "history.json").write_text("[]")
    (tmp_path / "backups" / "last-scheduled-failure").write_text("")
    (scheduled / "elsewhere.tar.gz").symlink_to(tmp_path / "backups" / "history.json")
    before = sorted(tmp_path.rglob("*"))
    for free, fits in ((510, True), (509, False)):
        monkeypatch.setattr(disk_space, "capacity", lambda path, free=free: (10000, free, 10))
        found = backup_overview(tmp_path, True).files.model_dump()
        assert found == dict(count=3, bytes=870, keptCount=1, keptBytes=70, nextFits=fits,
                             upgradesToRemove=[], damaged=[], withoutRecord=[
                                 dict(name="20261220T010203Z-0123456789ab-Abcdefgh.tar.gz", folder="backups", bytes=500),
                                 dict(name="20261221T030000000000000Z.tar.gz", folder="backups/scheduled", bytes=300)])
    assert sorted(tmp_path.rglob("*")) == before, "nothing is deleted"


def test_forced_stop_preserves_unconfirmed_attempt_and_previous_backup(tmp_path):
    from backend import team_restore
    from backend.api.v2.server_setup import backup_overview
    from backend.tests.prepared_installation import prepare

    root = tmp_path / "data"
    prepare(root)
    (root / "projects").mkdir(parents=True)
    (root / "cache").mkdir(exist_ok=True)
    (root / "cache" / "sample").write_bytes(b"before")
    previous = tmp_path / "previous.tar.gz"
    team_restore.backup(root, previous)
    status_path = root / "backups" / team_restore.BACKUP_STATUS
    previous_status = status_path.read_bytes()
    target = tmp_path / "interrupted.tar.gz"
    # A forced stop cannot execute finally blocks or write an error after the fact.
    script = """
import os, signal, tarfile
from backend.team_restore import main
def interrupt(*args, **kwargs):
    os.kill(os.getpid(), signal.SIGKILL)
tarfile.TarFile.add = interrupt
main()
"""
    stopped = subprocess.run([sys.executable, "-c", script, "backup", root, target],
                             capture_output=True, text=True)
    assert stopped.returncode == -signal.SIGKILL and not target.exists()
    assert status_path.read_bytes() == previous_status
    view = backup_overview(root, True)
    attempt, success = view.history
    assert attempt.result == "unconfirmed" and attempt.startedAt and attempt.finishedAt is None
    assert attempt.sizeBytes is None and attempt.photos is None
    assert success.result == "succeeded" and view.lastSuccessAt is not None
    team_restore.backup(root, tmp_path / "next.tar.gz")
    assert [row["result"] for row in team_restore.backup_history(root)] == [
        "succeeded", "unconfirmed", "succeeded"
    ]
    fresh = tmp_path / "fresh"
    team_restore.restore(fresh, previous)
    assert (fresh / "cache" / "sample").read_bytes() == b"before"
    restored = backup_overview(fresh, True)
    assert not restored.history and restored.lastSuccessAt is None
    assert restored.lastRestore and restored.lastRestore.verified and restored.lastRestore.projects == 0


@pytest.mark.parametrize("raw", ["{", "{}", "[null]", '[{"result":"succeeded"}]'])
def test_invalid_backup_history_never_looks_like_a_first_install(setup_api, tmp_path, raw):
    from backend import team_restore

    api, *_ = setup_api
    folder = tmp_path / "backups"
    folder.mkdir(exist_ok=True)
    history = folder / team_restore.BACKUP_HISTORY
    history.write_text(raw, encoding="utf-8")
    response = api.get("/api/v2/server/backups")
    assert response.status_code == 200
    assert response.json()["historyIncomplete"] is True
    assert history.read_text(encoding="utf-8") == raw


def test_legacy_restore_counts_are_not_misreported_as_verified(tmp_path):
    import tarfile
    from backend import team_restore
    from backend.api.v2.server_setup import backup_overview

    source, target = tmp_path / "source", tmp_path / "target"
    (source / "projects").mkdir(parents=True)
    archive = tmp_path / "legacy.tar.gz"
    with tarfile.open(archive, "w:gz") as stream:
        stream.add(source, arcname=".")
    team_restore.restore(target, archive)
    result = backup_overview(target, True).lastRestore
    assert result is not None and not result.verified and result.modelFiles is None
    assert result.projects == 0 and result.decisions == 0 and result.photos == 0
    assert str(source) not in result.model_dump_json()
    assert str(target) not in result.model_dump_json()


def test_bad_restore_receipt_is_distinct_from_no_restore(setup_api, tmp_path):
    from backend import team_restore

    api, *_ = setup_api
    endpoint = "/api/v2/server/backups"
    clean = api.get(endpoint).json()
    assert clean["lastRestore"] is None and not clean["restoreIncomplete"]
    folder = tmp_path / "backups"
    folder.mkdir(exist_ok=True)
    path = folder / team_restore.RESTORE_STATUS
    path.write_text('{"verified":true}', encoding="utf-8")
    view = api.get(endpoint).json()
    assert view["lastRestore"] is None and view["restoreIncomplete"]
    assert path.read_text(encoding="utf-8") == '{"verified":true}'


def test_history_does_not_follow_links_or_treat_invalid_times_as_success(setup_api, tmp_path):
    from backend import team_restore

    api, *_ = setup_api
    folder = tmp_path / "backups"
    folder.mkdir(exist_ok=True)
    path = folder / team_restore.BACKUP_HISTORY
    elsewhere = tmp_path / "external"
    elsewhere.write_text('[{"result":"succeeded","kind":"manual","finishedAt":"2026-01-01T01:02:03+00:00"}]')
    path.symlink_to(elsewhere)
    endpoint = "/api/v2/server/backups"
    view = api.get(endpoint).json()
    assert view["historyIncomplete"] and not view["history"]
    path.unlink()
    for row in [
        dict(result="failed", kind="manual", finishedAt="bad"),
        dict(result="failed", kind="manual", finishedAt="2026-01-01T01:02:03+00:00", photoProjectId="../x"),
        dict(result="failed", kind="manual", finishedAt="2026-01-01T01:02:03+00:00", photoProjectId=".."),
        dict(result="failed", kind="manual", finishedAt="2026-01-01T01:02:03+00:00", photoProjectId=34),
        dict(result="succeeded", kind="manual", finishedAt="2026-01-01T01:02:03+00:00", photoProjectId="x"),
        dict(result="unconfirmed", kind="manual", startedAt="2026-01-01T01:02:03+00:00", photoProjectId="x"),
        dict(result="succeeded", kind="manual", finishedAt=None),
        dict(result="unconfirmed", kind="manual", startedAt=None),
        dict(result="unconfirmed", kind="manual", startedAt="2026-01-01T01:02:03+00:00", sizeBytes=0),
    ]:
        path.write_text(json.dumps([row]))
        view = api.get(endpoint).json()
        assert view["historyIncomplete"] and not view["history"]


def test_admin_summary_continues_after_a_full_page_and_separates_read_errors(setup_api, monkeypatch):
    import sqlite3
    from backend.api.v2 import operations_status, paging, server_setup

    api, _, _, actor = setup_api
    actor.clear()
    projects = [{"id": str(i), "name": f"검사 {i}"} for i in range(202)]
    monkeypatch.setattr(paging, "project_page", lambda req, start, limit: projects[start:start + limit])
    monkeypatch.setattr(operations_status, "status", lambda project: {"storageIssues": []})
    monkeypatch.setattr(operations_status, "stopped_inputs", lambda current: [])

    def failed(project, active_model):
        if project is projects[-1]:
            raise sqlite3.OperationalError("unavailable")
        return server_setup._ProjectAlerts(failed=int(project is projects[-2]))

    monkeypatch.setattr(server_setup, "_project_alerts", failed)
    endpoint = "/api/v2/server/admin-summary"
    first = api.get(endpoint).json()["alerts"]
    assert first["projectsChecked"] == 200 and first["nextOffset"] == 200 and first["incomplete"]
    assert first["failedAlerts"] == 0 and not first["unavailableProjects"]
    tail = api.get(endpoint, params={"alertOffset": first["nextOffset"]}).json()["alerts"]
    assert tail["projectsChecked"] == 1 and tail["nextOffset"] is None and tail["incomplete"]
    assert tail["failedAlerts"] == 1 and tail["affectedProjects"] == [projects[-2]]
    assert tail["projectIdsByAlert"] == {"failedAlerts": [projects[-2]["id"]]}
    assert tail["unavailableProjects"] == [projects[-1]]
    assert api.get(endpoint, params={"alertOffset": -1}).status_code == 422
    assert first["beforeDigest"] is None and tail["nextDigest"] is None
    assert first["nextDigest"] and tail["beforeDigest"] == first["nextDigest"]
    projects.insert(0, {"id": "new", "name": "다음 검사"})
    assert api.get(endpoint, params={"alertOffset": 200}).json()["alerts"]["beforeDigest"] != first["nextDigest"]
    del projects[:3]
    shifted = api.get(endpoint, params={"alertOffset": 200}).json()["alerts"]
    assert shifted["beforeDigest"] != first["nextDigest"] and shifted["projectsChecked"] == 0
    del projects[-2:]
    assert api.get(endpoint, params={"alertOffset": 200}).json()["alerts"]["beforeDigest"] is None


def test_admin_summary_cannot_clear_an_unreadable_project_folder(setup_api, tmp_path):
    api, _, _, actor = setup_api
    actor.clear()
    root = tmp_path / "projects"
    folder = root / "unreadable"
    (folder / "v2").mkdir(parents=True)
    (folder / "v2" / "state.json").write_text("{}")
    (folder / "project.json").write_text("{")
    (root / "old").mkdir()
    (root / "alias").symlink_to(folder, target_is_directory=True)
    for _ in range(2):
        alerts = api.get("/api/v2/server/admin-summary").json()["alerts"]
        assert alerts["incomplete"] and alerts["unreadableFolders"] == 1
        assert alerts["projectsChecked"] == 0 and alerts["unavailableProjects"] == []
        assert str(folder) not in json.dumps(alerts)
    (folder / "v2" / "state.json").unlink()
    partial = api.get("/api/v2/server/admin-summary").json()["alerts"]
    assert partial["incomplete"] and partial["unreadableFolders"] == 1
    folder.rename(root / ".removed")
    alerts = api.get("/api/v2/server/admin-summary").json()["alerts"]
    assert alerts["unreadableFolders"] == 0 and not alerts["incomplete"]


def test_receipt_is_only_recorded_after_all_restore_checks(tmp_path):
    import tarfile
    from backend import team_restore

    root = tmp_path / "data"
    (root / "projects").mkdir(parents=True)
    (root / "weights").mkdir()
    (root / "weights" / "fixture").write_bytes(b"one")
    archive = tmp_path / "first.tar.gz"
    team_restore.backup(root, archive)
    tampered = tmp_path / "changed.tar.gz"
    changed = tmp_path / "changed"
    changed.write_bytes(b"two")
    with tarfile.open(archive) as source, tarfile.open(tampered, "w:gz") as dest:
        for item in source:
            if item.name == "weights/fixture":
                dest.add(changed, arcname=item.name)
            else:
                dest.addfile(item, source.extractfile(item) if item.isfile() else None)
    fresh = tmp_path / "fresh"
    with pytest.raises(ValueError, match="SHA-256"):
        team_restore.restore(fresh, tampered)
    assert not fresh.exists()
    team_restore.restore(fresh, archive)
    status = (fresh / "backups" / team_restore.RESTORE_STATUS).read_text(encoding="utf-8")
    assert json.loads(status)["verified"] is True and str(tmp_path) not in status
    assert "fixture" not in status and "first.tar.gz" not in status


def test_backup_rejects_a_linked_history_folder_and_preserves_existing_files(tmp_path):
    from backend import team_restore

    root, external = tmp_path / "data", tmp_path / "outside"
    (root / "projects").mkdir(parents=True)
    external.mkdir()
    (root / "backups").symlink_to(external, target_is_directory=True)
    archive = tmp_path / "blocked.tar.gz"
    with pytest.raises((OSError, ValueError)):
        team_restore.backup(root, archive)
    assert list(external.iterdir()) == [] and not archive.exists()


def test_finishing_one_backup_keeps_separate_interrupted_attempts(tmp_path):
    from backend import team_restore

    first = dict(result="unconfirmed", kind="scheduled", startedAt="2026-05-10T03:00:00+00:00")
    second = dict(first, startedAt="2026-05-11T03:00:00+00:00")
    team_restore.record_backup(tmp_path, first)
    team_restore.record_backup(tmp_path, second)
    finished = dict(second, result="succeeded", finishedAt="2026-05-11T03:01:00+00:00")
    team_restore.record_backup(tmp_path, finished)
    assert team_restore.backup_history(tmp_path) == [finished, first]


def test_invalid_metadata_is_not_discarded_when_backups_resume(tmp_path):
    from backend import team_restore
    from backend.api.v2.server_setup import backup_overview

    root = tmp_path / "data"
    (root / "projects").mkdir(parents=True)
    folder = root / "backups"
    folder.mkdir()
    history = folder / team_restore.BACKUP_HISTORY
    history.write_text("[", encoding="utf-8")
    team_restore.backup(root, tmp_path / "next.tar.gz")
    assert [path.read_text() for path in folder.glob("history-unreadable-*.json")] == ["["]
    view = backup_overview(root, True)
    assert view.historyIncomplete and len(view.history) == 1 and view.history[0].result == "succeeded"
    assert view.lastSuccessAt is not None


def test_invalid_last_success_is_distinct_from_no_success(tmp_path):
    from backend import team_restore
    from backend.api.v2.server_setup import backup_overview

    folder = tmp_path / "backups"
    folder.mkdir()
    path = folder / team_restore.BACKUP_STATUS
    stamp = "2026-02-01T00:00:00+00:00"
    for value in [None, {"finishedAt": stamp, "result": "failed"}, {"finishedAt": "2026-02-01T00:00:00"}]:
        path.write_text(json.dumps(value))
        view = backup_overview(tmp_path, True)
        assert view.historyIncomplete and view.lastSuccessAt is None
    path.unlink()
    outside = tmp_path / "other"
    outside.write_text(json.dumps({"finishedAt": stamp}))
    path.symlink_to(outside)
    assert backup_overview(tmp_path, True).lastSuccessAt is None
    assert backup_overview(tmp_path, True).historyIncomplete


def test_unverified_or_invalid_counts_cannot_appear_as_verified_metadata(tmp_path):
    from backend import team_restore
    from backend.api.v2.server_setup import backup_overview

    folder = tmp_path / "backups"
    folder.mkdir()
    stamp = "2026-02-01T00:00:00+00:00"
    attempt = dict(finishedAt=stamp, result="succeeded", kind="manual")
    (folder / team_restore.BACKUP_HISTORY).write_text(json.dumps([
        dict(attempt, photos=-2), dict(attempt, sizeBytes=True), dict(attempt, decisions="0"),
        dict(attempt, durationSeconds=float("inf")), dict(attempt, durationSeconds=-1),
        dict(attempt, startedAt="2026-02-02T00:00:00+00:00"), attempt,
    ]))
    record = dict(finishedAt=stamp, projects=2, photos=0, models=0, decisions=0, verified=True)
    for invalid in [record, dict(record, modelFiles=-1), dict(record, verified="true", modelFiles=0),
                    dict(record, photosVerified=True, verified=False), dict(record, modelFiles=1, photosVerified=1),
                    dict(record, modelFiles=0, photos=-1), dict(record, modelFiles=2, verified=False),
                    dict(record, models=1, modelFiles=0), dict(record, models=2, modelFiles=1)]:
        (folder / team_restore.RESTORE_STATUS).write_text(json.dumps(invalid))
        view = backup_overview(tmp_path, True)
        assert view.historyIncomplete and len(view.history) == 1
        assert view.restoreIncomplete and view.lastRestore is None


@pytest.mark.parametrize("name", ["history.json", "last-restore.json", "last-success.json", "last-scheduled-failure", "upgrade.lock",
                                  "requested.json", "last-drill.json", "last-upgrade-check.json"])
def test_backup_paths_must_be_distinct_from_backup_metadata(tmp_path, name):
    from backend import team_restore

    root = tmp_path / "data"
    (root / "projects").mkdir(parents=True)
    folder = root / "backups"
    folder.mkdir()
    with pytest.raises(ValueError, match="백업 기록"):
        team_restore.backup(root, folder / name)
    assert not list(folder.iterdir())
