"""Independent conformance checks using temporary registrations, projects and services."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import ipaddress
import json
import os
from pathlib import Path, PureWindowsPath
import socket
import sqlite3
import sys
from threading import Barrier, Event
import unicodedata

from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
import pytest

from backend import team_restore
from backend.api.v2 import inspection, inspection_folders as folders, label_exchange, line_keys
from backend.assistant import label_preview, operation_preview
from backend.main import create_app
from backend.tests.folder_admin import admin_client, grant
from backend.tests.test_api_v2 import create, png
from backend.tests.test_inspection_runs import terminal
from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401

REG = "/api/v2/server/inspection-folders"
ROOTS = REG + "/roots"
PROJECTS = "/api/v2/projects"


class Gap(AssertionError):
    """Only a demonstrated contract discrepancy may be an expected failure."""


def known(reason):
    return pytest.mark.xfail(strict=True, raises=Gap, reason=reason)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name in ("MODU_INSPECTION_ROOTS", "MODU_INSPECTION_FOLDERS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))


def client_for(data):
    app = create_app(project_dir=str(data / "projects"))
    return admin_client(app)


@pytest.fixture
def local(tmp_path):
    data = tmp_path / "data"
    (data / "projects").mkdir(parents=True)
    share = tmp_path / "사진 공유"
    for name in ("in", "out"):
        (share / name).mkdir(parents=True)
    (share / "in" / "a.png").write_bytes(png())
    with client_for(data) as api:
        yield api, data, share


def allow(api, path):
    reply = grant(api, path)
    assert reply.status_code == 201, reply.text
    return ROOTS + "/" + reply.json()["id"]


def register(api, share):
    reply = api.post(REG, json=dict(name="검사", input=str(share / "in"), output=str(share / "out")))
    assert reply.status_code == 201, reply.text
    return REG + "/" + reply.json()["id"]


def test_order_normalization_and_fixed_boundaries(local, tmp_path, monkeypatch):
    api, data, share = local
    fixed = tmp_path / "fixed" / "narrow"
    fixed.mkdir(parents=True)
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(fixed))
    alias = tmp_path / "alias"
    alias.symlink_to(fixed.parent)
    for path in (alias, fixed.parent, fixed):
        assert grant(api, path).status_code == 409
    for path in (data, data.parent, data / "projects", "relative", f"{share}/../", share / "missing"):
        assert grant(api, path).status_code == 422
    synthetic = tmp_path / "system" / "tree"
    synthetic.mkdir(parents=True)
    monkeypatch.setattr(folders, "SYSTEM_TREES", (synthetic,))
    for path in (synthetic, synthetic.parent):
        assert grant(api, path).json()["code"] == "allowed_folder_system"
    one = allow(api, share / "in")
    two = allow(api, share / "out")
    for item in (two, one):
        assert grant(api, share).status_code == 409
        assert api.delete(item).status_code == 204
    wide = allow(api, str(share) + "/./")
    assert grant(api, share / "out").status_code == 409
    assert api.delete(wide).status_code == 204
    fixed_row, = api.get(REG).json()["allowedFolders"]
    assert fixed_row["fixed"] and fixed_row["id"] is None and fixed_row["path"] == str(fixed)


def test_registration_and_removal_serialize(local):
    api, _, share = local
    root = allow(api, share)
    together = Barrier(2, timeout=15)

    def register_input():
        together.wait()
        return api.post(REG, json=dict(name="등록", input=str(share / "in")))

    with ThreadPoolExecutor(1) as pool:
        registration = pool.submit(register_input)
        together.wait()
        deletion = api.delete(root)
        reply = registration.result()
    assert (reply.status_code, deletion.status_code) in ((201, 409), (422, 204))
    listing = api.get(REG).json()
    assert bool(listing["items"]) == bool(listing["roots"]) == (reply.status_code == 201)


def test_exact_filesystem_names(local):
    api, _, share = local
    name = "Input가"
    directory = share / name
    directory.mkdir()
    allow(api, directory)
    for variant in (name.lower(), unicodedata.normalize("NFD", name)):
        other = share / variant
        other.mkdir()
        response = api.post(REG, json=dict(name="다른 폴더", input=str(other)))
        assert response.json()["code"] == "folder_outside_roots"
    assert api.post(REG, json=dict(name="같은 폴더", input=f"{directory}/.")).status_code == 201


def test_read_permission(local, monkeypatch):
    api, _, share = local
    original = os.access
    monkeypatch.setattr(os, "access", lambda p, mode, **kw: False if p == "." and kw.get("dir_fd") is not None
                        else original(p, mode, **kw))
    assert grant(api, share).json()["code"] == "folder_permission"


@known("W1: absolute requires a POSIX anchor even for a drive-rooted path")
def test_windows_path_parser_contract(monkeypatch):
    # Parser only. No Windows I/O or filesystem semantics are emulated.
    monkeypatch.setattr(folders, "Path", PureWindowsPath)
    path = PureWindowsPath("C:/검사 자료")
    try:
        assert folders.absolute(str(path)) == path
    except folders.ApiV2Error as exc:
        assert exc.code == "invalid_folder_path"
        raise Gap("valid drive anchor refused") from None


def test_migrated_registration_respects_new_roots(local, monkeypatch):
    api, data, share = local
    config = data / "legacy.json"
    config.write_text(json.dumps({"input": {"이전": str(share / "in")}}))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    allow(api, share / "out")
    assert api.get(REG).json()["roots"] == [str(share / "out")]
    response = api.post(f"{PROJECTS}/{create(api)}/label-imports/folder",
                        json=dict(folder="이전", format="folders", reviewed=False))
    if response.status_code == 200:
        assert response.json()["preview"]["photos"] == 1
        raise Gap("unlisted input was previewed")
    assert response.json()["code"] == "folder_outside_roots"


def test_existing_project_folder_is_not_widened(local, monkeypatch):
    api, data, share = local
    config = data / "legacy.json"
    config.write_text(json.dumps({"input": {"기존": str(share / "in")}}))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(share / "in"))
    base = f"{PROJECTS}/{create(api)}"
    assert "기존" in api.get(base + "/inspection-folders").json()["input"]
    preview = api.post(base + "/label-imports/folder", json=dict(folder="기존", format="folders", reviewed=False))
    assert preview.status_code == 200 and preview.json()["preview"]["photos"] == 1
    monkeypatch.delenv("MODU_INSPECTION_ROOTS")
    response = grant(api, share)
    if response.status_code == 201:
        assert api.post(REG, json=dict(name="옆 폴더", input=str(share / "out"))).status_code == 201
        raise Gap("sibling newly available")
    assert response.status_code in (409, 422)


def test_assistant_uses_current_registry(local):
    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    try:
        revision = label_preview.check_label_folder(api.app.core, None, create(api), "검사")
    except HTTPException as exc:
        assert exc.status_code == 409 and exc.detail == label_preview.LABEL_FOLDER_UNAVAILABLE
        raise Gap("current registration rejected") from None
    request = Request({"type": "http", "app": api.app.core})
    with folders.registry(request) as db, folders.registered(request, "input", "검사", db=db) as (_, fd):
        row = db.execute("select * from folders where name=?", ("검사",)).fetchone()
        assert registration == REG + "/" + row["id"]
        assert revision == folders.directory_revision(row, "input", fd)


@pytest.mark.parametrize("change", ["link", "outside"])
def test_reader_boundaries(local, monkeypatch, tmp_path, change):
    api, _, share = local
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(share))
    register(api, share)
    base = f"{PROJECTS}/{create(api)}"
    monkeypatch.setattr(inspection.routes, "_model", lambda *a, **kw: None)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *a, **kw: dict(prediction="종류", confidence=1, verdict=None))
    route = base + "/models/test/inspections/"
    submitted = api.post(route + "folder", json=dict(folder="검사"))
    assert submitted.status_code == 202
    run = base + "/inspections/" + submitted.json()["id"]
    assert terminal(api, run)["state"] == "completed"
    other = tmp_path / "other"
    other.mkdir()
    if change == "link":
        share.rename(tmp_path / "saved")
        for sub in ("in", "out"):
            (other / sub).mkdir()
        share.symlink_to(other)
        expected = "folder_symlink"
    else:
        monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(other))
        expected = "folder_outside_roots"
    for endpoint, extra in ((route + "folder", {}), (route + "watch", {}), (run + "/copy", {}),
                            (base + "/label-imports/folder", dict(format="folders", reviewed=False))):
        reply = api.post(endpoint, json=dict(folder="검사", **extra))
        assert reply.status_code == 422 and reply.json()["code"] == expected, reply.text
    request = Request(dict(type="http", app=api.app.core))
    for action in ("inspect_folder", "start_watch", "copy_inspection"):
        with pytest.raises(HTTPException) as error:
            operation_preview._directories(request, action, dict(folder="검사"))
        assert error.value.status_code == 422
    # The stored image and CSV are project snapshots, independent of the input folder.
    image = api.get(run + "/photos").json()["items"][0]["thumbnailUrl"]
    assert api.get(image).headers["content-type"] == "image/jpeg"
    assert b"a.png" in api.get(run + "/results.csv").content
    assert not list(other.rglob("*.*"))


def test_pending_inspection_holds_folder(local, monkeypatch):
    api, _, share = local
    root = allow(api, share)
    registration = register(api, share)
    monkeypatch.setattr(inspection.routes, "_model", lambda *a, **kw: None)
    monkeypatch.setattr(inspection, "launch", lambda *a: None)
    base = f"{PROJECTS}/{create(api)}"
    reply = api.post(base + "/models/test/inspections/folder", json=dict(folder="검사"))
    assert reply.status_code == 202
    job = reply.json()["id"]
    assert inspection.ledger().get(job).state == "accepted"
    refused = api.delete(root)
    assert refused.status_code == 409 and refused.json()["details"]["inspections"][0]["project"] == "분류"
    assert api.delete(registration).status_code == 409
    response = api.delete(root)
    assert response.status_code == 409
    if response.status_code == 204:
        assert inspection.ledger().get(job).state == "accepted"
        raise Gap("root removed before intake")


@pytest.mark.parametrize("unregister", [False, True])
def test_import_holds_folder(local, monkeypatch, unregister):
    api, _, share = local
    root = allow(api, share)
    registration = register(api, share)
    opened, resume = Event(), Event()
    original = label_exchange.run

    def wait_inside_import(*args, **kwargs):
        opened.set()
        assert resume.wait(15)
        return original(*args, **kwargs)

    monkeypatch.setattr(label_exchange, "run", wait_inside_import)
    path = f"{PROJECTS}/{create(api)}/label-imports/folder"
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(api.post, path, json=dict(folder="검사", format="folders", reviewed=False))
        try:
            assert opened.wait(15)
            if unregister:
                assert api.delete(registration).status_code == 409
            response = api.delete(root)
        finally:
            resume.set()
        assert future.result().status_code == 200
    if response.status_code == 204:
        raise Gap("removed during active import")
    assert response.status_code == 409
    if "분류" not in json.dumps(response.json(), ensure_ascii=False):
        raise Gap("project absent from conflict")


def test_restart_and_restore(local, tmp_path):
    api, data, share = local
    allow(api, share)
    with client_for(data) as restarted:
        assert restarted.get(REG).json()["roots"] == [str(share)]
    archive = tmp_path / "backup.tar.gz"
    team_restore.backup(data, archive)
    target = tmp_path / "restored"
    team_restore.restore(target, archive)
    with client_for(target) as restored:
        listing = restored.get(REG).json()
        assert listing["roots"] == []
        item, = listing["allowedFolders"]
        assert item["pending"] and not item["writable"]
        assert restored.post(REG, json=dict(name="검사", input=str(share / "in"))).status_code == 422
        assert restored.post(ROOTS, json=dict(path=str(share), pendingId=item["id"],
                                              orderRevision=listing["orderRevision"])).status_code == 403
        assert grant(restored, share, pendingId=item["id"]).status_code == 201
        assert restored.get(REG).json()["roots"] == [str(share)]
        register(restored, share)


def test_restore_does_not_revive_revocation(local, tmp_path):
    api, data, share = local
    root = allow(api, share)
    archive = tmp_path / "before.tar.gz"
    team_restore.backup(data, archive)
    assert api.delete(root).status_code == 204
    assert api.get(REG).json()["roots"] == []
    target = tmp_path / "restored"
    team_restore.restore(target, archive)
    with client_for(target) as restored:
        if str(share) in restored.get(REG).json()["roots"]:
            register(restored, share)
            raise Gap("revoked directory is usable again")


@pytest.fixture
def shared(tmp_path_factory):
    return tmp_path_factory.mktemp("share")


def add_as_admin(api, headers, share):
    response = api.post(ROOTS, headers=headers, json=dict(path=str(share), password=PASSWORD,
                                                          orderRevision=api.get(REG).json()["orderRevision"]))
    assert response.status_code == 201
    return ROOTS + "/" + response.json()["id"]


@pytest.mark.usefixtures("opened_release")
def test_team_roles_and_stale_requests(team, shared):
    app, api = team
    headers = login(api, "admin")
    assert api.post(ROOTS, headers=headers, json=dict(path=str(shared))).status_code == 403
    assert api.post(ROOTS, headers=headers, json=dict(path=str(shared), password="")).status_code == 403
    root = add_as_admin(api, headers, shared)
    project = api.post(PROJECTS, headers=headers, json=dict(name="담당 프로젝트")).json()["id"]
    access = f"{PROJECTS}/{project}/access"
    uid = next(u["userId"] for u in api.get(access).json()["users"] if u["usesDefault"])
    member = TestClient(app, base_url=ORIGIN)
    member_headers = login(member, "member")

    def refused(client, auth, status):
        assert client.delete(root, headers=auth).status_code == status
        assert client.post(ROOTS, headers=auth, json=dict(path=str(shared), password=PASSWORD)).status_code == status

    refused(member, member_headers, 403)
    api.put(access + "/assignment", headers=headers, json=dict(userId=uid, role="manager")).raise_for_status()
    assert next(u["role"] for u in api.get(access).json()["users"] if u["userId"] == uid) == "manager"
    refused(member, member_headers, 403)
    line = line_keys.issue(app.state.core.state.project_dir, project, "admin", "시험")
    refused(TestClient(app, base_url=ORIGIN), {"Authorization": "Bearer " + line["key"]}, 401)
    session = app.state.accounts.login("admin", PASSWORD, ttl_seconds=-1, transport="cookie")
    expired = TestClient(app, base_url=ORIGIN)
    expired.cookies.set("__Host-mv-session", session["token"])
    refused(expired, {"Origin": ORIGIN, "X-CSRF-Token": session["csrf_token"]}, 401)
    assert api.delete(root, headers=headers).status_code == 204
    current = add_as_admin(api, headers, shared)
    assert current != root and api.delete(root, headers=headers).status_code == 404
    assert api.get(REG).json()["roots"] == [str(shared)]


@pytest.mark.parametrize("method", ["post", "delete"])
def test_script_has_no_administrator_session(team, shared, method):
    app, api = team
    script = TestClient(app, base_url=ORIGIN, headers={"X-Vision-Token": app.state.core.state.api_token})
    headers = login(api, "admin")
    if method == "post":
        response = script.post(ROOTS, json=dict(path=str(shared)))
    else:
        response = script.delete(add_as_admin(api, headers, shared))
    if response.is_success:
        assert api.get(REG).json()["roots"] == ([str(shared)] if method == "post" else [])
        raise Gap("team script credential alone changed the registry")
    assert response.status_code in (401, 403)


def test_no_user_cannot_modify_registrations_or_grants(local):
    api, _, share = local
    core = api.app.core
    script = TestClient(core, headers={"X-Vision-Token": core.state.api_token})
    revision = api.get(REG).json()["orderRevision"]
    assert script.post(ROOTS, json=dict(path=str(share), password=PASSWORD, orderRevision=revision)).status_code == 403
    root = allow(api, share)
    assert script.post(REG, json=dict(name="입고", input=str(share / "in"))).status_code == 403
    registration = register(api, share)
    assert script.patch(registration, json=dict(name="변경")).status_code == 403
    assert script.delete(registration).status_code == 403
    assert script.delete(root).status_code == 403
    assert api.get(REG).json()["items"][0]["name"] == "검사"


def test_stale_add_cannot_reverse_removal(team, shared):
    _, api = team
    headers = login(api, "admin")
    body = dict(path=str(shared), password=PASSWORD, orderRevision=api.get(REG).json()["orderRevision"])
    root = add_as_admin(api, headers, shared)
    assert api.post(ROOTS, headers=headers, json=body).status_code == 409
    assert api.delete(root, headers=headers).status_code == 204
    replay = api.post(ROOTS, headers=headers, json=body)
    if replay.status_code == 201:
        assert api.get(REG).json()["roots"] == [str(shared)]
        raise Gap("same still-valid session and request accepted after removal")
    assert replay.status_code in (403, 409, 412)


@pytest.mark.parametrize("case", ["duplicate", "stale", "member", "reauth"])
def test_refusals_are_audited(team, shared, case):
    app, api = team
    headers = login(api, "admin")
    root = add_as_admin(api, headers, shared)
    actor = "admin"
    if case == "member":
        actor = "member"
        client = TestClient(app, base_url=ORIGIN)
        headers = login(client, actor)
    if case == "stale":
        assert api.delete(root, headers=headers).status_code == 204
    with closing(sqlite3.connect(Path(app.state.team_data) / "inspection-folders.sqlite")) as db:
        rows = db.execute("select at, actor from audit").fetchall()
        assert rows and all(at > 0 and who == "admin" for at, who in rows)
        if case == "duplicate":
            revision = api.get(REG).json()["orderRevision"]
            assert api.post(ROOTS, headers=headers, json=dict(path=str(shared), password=PASSWORD,
                                                              orderRevision=revision)).status_code == 409
        elif case == "stale":
            assert api.delete(root, headers=headers).status_code == 404
        elif case == "member":
            assert client.delete(root, headers=headers).status_code == 403
        else:
            assert api.post(ROOTS, headers=headers, json=dict(path=str(shared))).status_code == 403
        after = db.execute("select at, actor from audit").fetchall()
        if after == rows:
            raise Gap("no record of refusal")
        assert after[-1][0] >= rows[-1][0] and after[-1][1] == actor
        event, data = db.execute("select event,current from audit order by rowid desc limit 1").fetchone()
        assert event == "refused" and PASSWORD not in data
        assert json.loads(data)["reason"] == dict(duplicate="allowed_folder_covered", stale="not_found",
                                                   member="forbidden", reauth="reauthentication_required")[case]


def test_no_assistant_mutations(local, tmp_path):
    from backend.assistant.runtime import Runtime

    api, _, share = local
    root = allow(api, share)
    runtime = Runtime(api.app.core, tmp_path / "assistant")
    for name, args in (("remove_allowed_folder", dict(identifier=root.rsplit("/", 1)[1])),
                       ("add_allowed_folder", dict(body=dict(path=str(tmp_path / "assistant"))))):
        assert name not in runtime.entries
        with pytest.raises(HTTPException) as exc:
            asyncio.run(runtime.action(dict(history=[], intent=None), name, args))
        assert exc.value.status_code in (403, 422)
    assert api.get(REG).json()["roots"] == [str(share)]


def test_fixed_scope_after_restart(local, monkeypatch):
    api, data, share = local
    allow(api, share)
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(share / "in"))
    with client_for(data) as restarted:
        listed = restarted.get(REG).json()["allowedFolders"]
        assert any(row["fixed"] and row["path"] == str(share / "in") for row in listed)
        result = restarted.post(REG, json=dict(name="다른 폴더", input=str(share / "out")))
        if result.status_code == 201:
            raise Gap("registration outside narrower fixed scope succeeded")
        assert result.status_code in (409, 422)


def test_fixed_root_validation(local, monkeypatch):
    api, data, _ = local
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(data))
    result = api.post(REG, json=dict(name="저장소", input=str(data / "projects")))
    if result.status_code == 201:
        raise Gap("fixed root inside application data was effective")
    assert result.status_code in (409, 422)
    for unsafe in (data, data / "projects", Path("/etc")):
        monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(unsafe))
        with pytest.raises(ValueError, match="MODU_INSPECTION_ROOTS"):
            create_app(project_dir=str(data / "projects"))


def test_running_inspection_keeps_source(local, monkeypatch):
    api, _, share = local
    root = allow(api, share)
    registration = register(api, share)
    monkeypatch.setattr(inspection.routes, "_model", lambda *a, **kw: None)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *a, **kw: dict(prediction="종류", confidence=1, verdict=None))
    entered, resume = Event(), Event()
    original = inspection._receive_folder

    def wait_before_intake(*args):
        entered.set()
        assert resume.wait(15)
        return original(*args)

    monkeypatch.setattr(inspection, "_receive_folder", wait_before_intake)
    base = f"{PROJECTS}/{create(api)}"
    reply = api.post(base + "/models/test/inspections/folder", json=dict(folder="검사"))
    assert reply.status_code == 202
    job = reply.json()["id"]
    try:
        assert entered.wait(15)
        assert inspection.ledger().get(job).state == "running"
        assert api.delete(registration).status_code == 409
        result = api.delete(root)
    finally:
        resume.set()
    summary = terminal(api, base + "/inspections/" + job)
    if result.status_code == 204:
        assert summary["state"] == "failed" and summary["processed"] == 0
        raise Gap("the active job failed after losing its registration")
    assert result.status_code == 409 and summary["state"] == "completed"


# Reuse only the temporary shell harness. The package clients and service manager are inert.
if sys.platform == "linux":
    from backend.tests.test_installer_first_day import free_port, run, site  # noqa: F401


@pytest.mark.skipif(sys.platform != "linux", reason="Linux deployment scripts")
class TestInstall:
    def test_tls_and_supplied_pair(self, site):
        import ssl

        _, env, tmp = site
        data = tmp / "검사 자료"
        env["MV_DATA"] = str(data)
        result = run(site, "install", extra={"MV_TLS": "self-signed"})
        result.check_returncode()
        tls = data / "tls"
        cert, key = tls / "server.crt", tls / "server.key"
        assert [p.stat().st_mode & 0o777 for p in (tls, cert, key)] == [0o700, 0o644, 0o600]
        info = ssl._ssl._test_decode_cert(str(cert))
        names = info["subjectAltName"]
        assert ("DNS", "localhost") in names
        assert any(kind == "IP Address" and ipaddress.ip_address(value).is_loopback for kind, value in names)
        assert ("DNS", socket.getfqdn()) in names or ("DNS", socket.gethostname()) in names
        assert ssl.cert_time_to_seconds(info["notAfter"]) - ssl.cert_time_to_seconds(info["notBefore"]) == 365 * 86400
        for phrase in ("경고", "대조", "시범", "바꾸는 법", "600", "restart"):
            assert phrase in result.stdout
        identity = [(item.stat().st_ino, item.stat().st_mtime_ns) for item in (cert, key)]
        run(site, "install", extra={"MV_TLS": "self-signed"}).check_returncode()
        assert [(item.stat().st_ino, item.stat().st_mtime_ns) for item in (cert, key)] == identity
        data = data.rename(tmp / "자료")
        env["MV_DATA"] = str(data)
        issued = (data / "tls").rename(data / "발급")
        port = free_port()
        reply = run(site, "install-service", "--no-start", "--port", port, "--cert", str(issued / cert.name),
                    "--key", str(issued / key.name))
        reply.check_returncode()
        unit = Path(env["XDG_CONFIG_HOME"]) / "systemd/user/modu-team.service"
        assert f"--cert {issued / cert.name} --key {issued / key.name}" in unit.read_text()
        assert not (data / "tls").exists()

    def test_ip_name(self, site):
        import ssl

        _, env, _ = site
        address = str(ipaddress.IPv4Address(socket.INADDR_LOOPBACK))
        run(site, "self-signed-cert", "--name", address).check_returncode()
        info = ssl._ssl._test_decode_cert(str(Path(env["MV_DATA"]) / "tls/server.crt"))
        assert ("IP Address", address) in info["subjectAltName"]

    def test_notice_when_adding_an_option(self, site):
        run(site, "install").check_returncode()
        result = run(site, "install", extra={"MV_ENABLE_OCR_TRAIN": "1"})
        result.check_returncode()
        assert "UV-CALLED pip install" in result.stdout
        before = result.stdout.split("UV-CALLED", 1)[0]
        if "문자 읽기 추가 학습" not in before or "GiB" not in before or "분" not in before:
            raise Gap("no estimate on changed installation")

    def test_service_with_space(self, site):
        import shlex

        root, env, tmp = site
        env["MV_DATA"] = str(tmp / "검사 자료")
        run(site, "install").check_returncode()
        result = run(site, "install-service", "--port", free_port(), "--no-start", "--self-signed")
        if result.returncode == 2 and "공백" in result.stderr:
            raise Gap("service registration rejected")
        result.check_returncode()
        unit = Path(env["XDG_CONFIG_HOME"]) / "systemd/user/modu-team.service"
        values = dict(line.split("=", 1) for line in unit.read_text().splitlines() if "=" in line)
        command = shlex.split(values["ExecStart"])
        assert command[0] == str(root / "deploy/run")
        assert command[command.index("--cert") + 1] == str(Path(env["MV_DATA"]) / "tls/server.crt")
        assert command[command.index("--key") + 1] == str(Path(env["MV_DATA"]) / "tls/server.key")
        # The dash lets the service start while a late disk is not there yet; a folder with a space stays one word.
        assert shlex.split(values["ReadWritePaths"]) == ["-" + env["MV_DATA"]]

    def test_another_service_under_same_parent(self, site):
        root, env, _ = site
        run(site, "install").check_returncode()
        unit = Path(env["XDG_CONFIG_HOME"]) / "systemd/user/modu-team.service"
        unit.parent.mkdir(parents=True)
        other = root / "별도설치"
        other.mkdir()
        previous = f"[Service]\nWorkingDirectory={other}\nExecStart={other}/deploy/run\n"
        unit.write_text(previous)
        result = run(site, "install-service", "--port", free_port(), "--no-start", "--self-signed")
        if result.returncode == 0 and unit.read_text() != previous:
            raise Gap("other service overwritten without explicit replacement")
        assert result.returncode == 1 and "--replace" in result.stderr and unit.read_text() == previous

    def test_different_port_on_rerun(self, site):
        _, _, tmp = site
        run(site, "install").check_returncode()
        with socket.socket() as listener:
            listener.bind((str(ipaddress.IPv4Address(socket.INADDR_LOOPBACK)), 0))
            listener.listen()
            port = str(listener.getsockname()[1])
            run(site, "install-service", "--port", free_port(), "--no-start", "--self-signed").check_returncode()
            (tmp / "bin" / "systemctl").write_text("#!/bin/sh\nexit 0\n")
            result = run(site, "install-service", "--port", port, "--no-start")
        if result.returncode == 0:
            raise Gap("unrelated listener was ignored")
        assert result.returncode == 1 and "--port" in result.stderr

    def test_origin_without_explicit_port(self, site):
        import ssl

        _, env, _ = site
        run(site, "install").check_returncode()
        address = ipaddress.IPv6Address(1)
        result = run(site, "install-service", "--origin", f"https://[{address}]", "--port", free_port(),
                     "--no-start", "--self-signed")
        cert = Path(env["MV_DATA"]) / "tls/server.crt"
        if result.returncode == 1 and not cert.exists():
            raise Gap("no certificate for the valid origin")
        result.check_returncode()
        names = ssl._ssl._test_decode_cert(str(cert))["subjectAltName"]
        if not any(kind == "IP Address" and ipaddress.ip_address(value) == address for kind, value in names):
            raise Gap("issued certificate lacks the requested IPv6 address")

    def test_service_preserves_configured_roots(self, site):
        _, env, tmp = site
        root = tmp / "고정"
        root.mkdir()
        env["MODU_INSPECTION_ROOTS"] = str(root)
        run(site, "install").check_returncode()
        run(site, "install-service", "--port", free_port(), "--no-start", "--self-signed").check_returncode()
        config = Path(env["XDG_CONFIG_HOME"])
        unit = (config / "systemd/user/modu-team.service").read_text()
        assert str(root) in next(line for line in unit.splitlines() if line.startswith("ReadWritePaths="))
        environment = (config / "modu-team/env").read_text()
        if f"MODU_INSPECTION_ROOTS={root}" not in environment + unit:
            raise Gap("write permission was generated without the startup setting")
        del env["MODU_INSPECTION_ROOTS"]
        run(site, "install-service", "--port", free_port(), "--no-start").check_returncode()
        assert f"MODU_INSPECTION_ROOTS={root}" in (config / "modu-team/env").read_text()
        assert str(root) in (config / "systemd/user/modu-team.service").read_text()

    def test_rerun_with_new_data(self, site):
        _, env, tmp = site
        run(site, "install").check_returncode()
        run(site, "install-service", "--port", free_port(), "--no-start", "--self-signed").check_returncode()
        previous = env["MV_DATA"]
        env["MV_DATA"] = str(tmp / "새자료")
        run(site, "install").check_returncode()
        reply = run(site, "install-service", "--port", free_port(), "--no-start", "--self-signed")
        config = Path(env["XDG_CONFIG_HOME"])
        unit = (config / "systemd/user/modu-team.service").read_text()
        env_text = (config / "modu-team/env").read_text()
        if reply.returncode == 0 and f"MV_DATA={previous}\n" in env_text and env["MV_DATA"] in unit:
            raise Gap("service reads the former data directory with new write and certificate paths")
        assert reply.returncode or f"MV_DATA={env['MV_DATA']}\n" in env_text
