"""Acceptance review: backup and restore of a team installation.

* A backup holds no secret the server keeps. Every secret an installation can hold is planted (TLS private key,
  first administrator password file, mail relay and single sign-on secret files, assistant keys, the webhook
  signing key, a line key, a live session token and an account password), the backup is taken with the product
  function, and every byte of every archive member is scanned for each of them.
* The restored installation starts, keeps its accounts and projects, and asks for the secrets it did not carry.
* Archives from an unknown format version, a foreign archive, and archives with links, device nodes, FIFOs and
  absolute paths are refused without writing anything outside the new data folder, and the folder is removed.
"""
import base64
import hashlib
import io
import json
import os
import secrets
import tarfile
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ORIGIN = "https://team.test"
PASSWORD = "fixture-password-123"


def png():
    from backend.tests.test_api_v2 import png as make

    return make(dot=9)


@pytest.fixture
def installation(tmp_path, monkeypatch):
    """A team installation with every kind of secret in place. Returns (data folder, {name: secret bytes})."""
    from backend.team_server import make_app

    data, dist = tmp_path / "data", tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("frontend", encoding="utf-8")
    data.mkdir()
    planted = {}

    def plant(name, relative, value):
        path = data / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8")
        path.chmod(0o600)
        return path

    key_body = base64.b64encode(secrets.token_bytes(600)).decode()
    pem = "-----BEGIN PRIVATE KEY-----\n" + "\n".join(key_body[i:i + 64] for i in range(0, len(key_body), 64))
    plant("tls", "tls/server.key", pem + "\n-----END PRIVATE KEY-----\n")
    plant("cert", "tls/server.crt", "-----BEGIN CERTIFICATE-----\nMIIBcertificate\n-----END CERTIFICATE-----\n")
    planted["tls private key"] = key_body[64:128]
    planted["first administrator password"] = secrets.token_urlsafe(18)
    plant("admin", "admin-password", planted["first administrator password"] + "\n")
    planted["mail relay password"] = secrets.token_urlsafe(20)
    smtp = plant("smtp", "secrets/smtp-password", planted["mail relay password"])
    planted["single sign-on client secret"] = secrets.token_urlsafe(24)
    oidc = plant("oidc", "secrets/oidc-client-secret", planted["single sign-on client secret"])
    monkeypatch.setenv("MODU_SMTP_HOST", "relay.mail.test")
    monkeypatch.setenv("MODU_SMTP_FROM", "alerts@mail.test")
    monkeypatch.setenv("MODU_SMTP_USERNAME", "alerts")
    monkeypatch.setenv("MODU_SMTP_PASSWORD_FILE", str(smtp))
    monkeypatch.setenv("MODU_OIDC_CLIENT_SECRET_FILE", str(oidc))
    monkeypatch.setenv("MODU_WEBHOOK_ALLOWLIST", "203.0.113.10/32")

    app = make_app(data, dist, ORIGIN)
    app.state.accounts.bootstrap("admin", PASSWORD)
    client = TestClient(app, base_url=ORIGIN)
    login = client.post("/api/session/login", headers={"Origin": ORIGIN},
                        json={"username": "admin", "password": PASSWORD})
    assert login.status_code == 200, login.text
    headers = {"Origin": ORIGIN, "X-CSRF-Token": login.json()["csrf_token"]}
    planted["session token"] = next(value for name, value in client.cookies.items() if "session" in name)
    planted["account password"] = PASSWORD
    project = client.post("/api/v2/projects", headers=headers,
                          json={"name": "백업 대상", "task": "classification"}).json()["id"]
    uploaded = client.post(f"/api/v2/projects/{project}/imports", headers=headers,
                           files=[("files", ("part.png", png(), "image/png"))], data={"relativePaths": ["OK/part.png"]})
    assert uploaded.status_code == 202, uploaded.text
    planted["line key"] = client.post(f"/api/v2/projects/{project}/inference-keys", headers=headers,
                                      json={"name": "라인 1"}).json()["key"]
    hook = client.put(f"/api/v2/projects/{project}/decision-webhook", headers=headers,
                      json={"url": "https://203.0.113.10/mes"})
    assert hook.status_code == 200, hook.text
    planted["webhook signing key"] = hook.json()["secret"]
    planted["assistant key"] = "sk-" + secrets.token_urlsafe(30)
    planted["assistant local key"] = "local-" + secrets.token_urlsafe(24)
    saved = client.put("/api/v2/assistant/settings", headers=headers,
                       json={"provider": "openai", "key": planted["assistant key"]})
    assert saved.status_code == 200, saved.text
    local = client.put("/api/v2/assistant/settings", headers=headers,
                       json={"provider": "local", "local_url": "https://127.0.0.1:9/v1", "local_model": "m",
                             "local_key": planted["assistant local key"]})
    assert local.status_code == 200, local.text
    # A member's personal assistant subscription sign-in, in the folder the product uses for it.
    from backend.assistant.subscription_sandbox import credential_home

    admin = next(user for user in app.state.accounts.users() if user["username"] == "admin")
    planted["personal assistant subscription"] = "refresh-" + secrets.token_urlsafe(24)
    subscription = credential_home(data / "assistant", admin["id"]) / "auth.json"
    subscription.write_text(json.dumps({"tokens": {"refresh_token": planted["personal assistant subscription"]}}),
                            encoding="utf-8")
    subscription.chmod(0o600)
    for _ in range(100):
        rows = client.get(f"/api/v2/projects/{project}/photos", headers=headers).json()["items"]
        if rows:
            break
    assert rows, "the import did not finish"
    return data, {name: value.encode() for name, value in planted.items()}, project


def members(archive):
    with tarfile.open(archive) as tar:
        for item in tar.getmembers():
            if item.isfile():
                yield item.name, tar.extractfile(item).read()


@pytest.mark.usefixtures("opened_release")
def test_a_backup_holds_no_secret_the_server_keeps(installation, tmp_path):
    from backend.team_restore import backup

    data, planted, _ = installation
    archive = tmp_path / "backup.tar.gz"
    backup(data, archive)
    found = []
    for name, content in members(archive):
        for secret, value in planted.items():
            if value in content:
                found.append((secret, name))
        if b"PRIVATE KEY-----" in content:
            found.append(("a private key", name))
    assert not found, found


@pytest.mark.usefixtures("opened_release")
def test_a_restored_installation_starts_and_asks_for_the_secrets_it_did_not_carry(installation, tmp_path, capsys):
    from backend.team_restore import backup, restore
    from backend.team_server import make_app

    data, planted, project = installation
    archive = tmp_path / "backup.tar.gz"
    backup(data, archive)
    target = tmp_path / "restored"
    restore(target, archive)
    told = capsys.readouterr().out
    assert "재설정 필요" in told, told
    assert "개인 구독을 다시 연결해야 합니다" in told, told
    assert not (target / "assistant" / "assistant-subscriptions").exists()
    app = make_app(target, tmp_path / "dist", ORIGIN)
    client = TestClient(app, base_url=ORIGIN)
    login = client.post("/api/session/login", headers={"Origin": ORIGIN},
                        json={"username": "admin", "password": PASSWORD})
    assert login.status_code == 200, login.text
    headers = {"Origin": ORIGIN, "X-CSRF-Token": login.json()["csrf_token"]}
    assert [row["name"] for row in client.get(f"/api/v2/projects/{project}/photos", headers=headers).json()["items"]] \
        == ["part.png"]
    hook = client.get(f"/api/v2/projects/{project}/decision-webhook", headers=headers)
    assert hook.status_code == 200 and not hook.json().get("enabled"), hook.text
    assistant = client.get("/api/v2/assistant/settings", headers=headers).json()
    # The on-premises address and model are settings, not secrets, and come back; both keys do not.
    assert assistant["provider"] == "local" and assistant["local_url"] == "https://127.0.0.1:9/v1", assistant
    assert not assistant.get("local_key_set"), assistant
    import sqlite3

    with sqlite3.connect(target / "assistant" / "assistant.sqlite") as db:
        assert db.execute("select count(*) from settings where secret is not null").fetchone() == (0,)
        assert db.execute("select count(*) from local_secret").fetchone() == (0,)
    # The line key was stored as a hash and still works after the move.
    assert client.get(f"/api/v2/projects/{project}/inference-keys", headers=headers).json()["items"]


def archive_with(tmp_path, entries, name="hostile.tar.gz"):
    """A gzip tar built from (TarInfo fields, payload) pairs."""
    path = tmp_path / name
    with tarfile.open(path, "w:gz") as tar:
        for fields, payload in entries:
            info = tarfile.TarInfo(fields.pop("name"))
            for key, value in fields.items():
                setattr(info, key, value)
            if payload is not None:
                info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload) if payload is not None else None)
    return path


def manifest(version):
    return json.dumps(dict(version=version, root="/srv/old", projects={}, weights={}, model_files={})).encode()


@pytest.mark.parametrize("case", ["newer version", "older version", "no list of stores", "foreign tar", "zip file", "empty file",
                                  "symlink outside", "symlink absolute", "hardlink outside", "device node",
                                  "fifo", "absolute path", "parent path"])
def test_a_hostile_or_foreign_archive_is_refused_and_writes_nothing_outside(tmp_path, case):
    from backend.team_restore import FORMAT, restore

    outside = tmp_path / "outside"
    absolute = tmp_path / "absolute-target.txt"
    projects = {"name": "projects", "type": tarfile.DIRTYPE, "mode": 0o700}
    versions = {"newer version": FORMAT + 1, "older version": 0, "no list of stores": FORMAT}
    if case in versions:
        archive = archive_with(tmp_path, [(dict(projects), None), ({"name": ".team-backup.json"},
                                          manifest(versions[case]))])
    elif case == "foreign tar":
        archive = archive_with(tmp_path, [({"name": "README.txt"}, b"not a team backup"),
                                          ({"name": "photos/a.jpg"}, b"\xff\xd8\xff")])
    elif case == "zip file":
        archive = tmp_path / "backup.tar.gz"
        with zipfile.ZipFile(archive, "w") as stream:
            stream.writestr("projects/x.txt", "zip")
    elif case == "empty file":
        archive = tmp_path / "backup.tar.gz"
        archive.write_bytes(b"")
    elif case == "symlink outside":
        archive = archive_with(tmp_path, [(dict(projects), None), ({"name": "projects/escape", "type": tarfile.SYMTYPE,
                                          "linkname": "../../outside"}, None)])
    elif case == "symlink absolute":
        archive = archive_with(tmp_path, [(dict(projects), None), ({"name": "projects/passwd", "type": tarfile.SYMTYPE,
                                          "linkname": "/etc/passwd"}, None)])
    elif case == "hardlink outside":
        archive = archive_with(tmp_path, [(dict(projects), None), ({"name": "projects/hard", "type": tarfile.LNKTYPE,
                                          "linkname": "../outside/target"}, None)])
    elif case == "device node":
        archive = archive_with(tmp_path, [(dict(projects), None), ({"name": "projects/null", "type": tarfile.CHRTYPE,
                                          "devmajor": 1, "devminor": 3}, None)])
    elif case == "fifo":
        archive = archive_with(tmp_path, [(dict(projects), None), ({"name": "projects/pipe", "type": tarfile.FIFOTYPE},
                                          None)])
    elif case == "absolute path":
        archive = archive_with(tmp_path, [(dict(projects), None), ({"name": str(absolute)}, b"planted")])
    else:
        archive = archive_with(tmp_path, [(dict(projects), None), ({"name": "../outside/planted.txt"}, b"planted")])
    target = tmp_path / "restored"
    with pytest.raises(Exception) as refused:
        restore(target, archive)
    if case in versions:  # the version is the reason, not something else this small archive lacks
        assert ("기록 저장소 목록이 없습니다" if case == "no list of stores" else "지원하지 않는 백업 버전") in str(refused.value)
    assert not target.exists(), sorted(str(p) for p in target.rglob("*"))
    assert not outside.exists() and not absolute.exists()
    assert not any(p.name.startswith("restored") and p != archive for p in tmp_path.iterdir()), \
        sorted(p.name for p in tmp_path.iterdir())


@pytest.mark.usefixtures("opened_release")
def test_a_tampered_archive_is_refused(installation, tmp_path):
    """A photo count that does not match the manifest (one photo removed from the archive) fails the check."""
    from backend.team_restore import backup, restore

    data, _, _ = installation
    archive = tmp_path / "backup.tar.gz"
    backup(data, archive)
    tampered = tmp_path / "tampered.tar.gz"
    with tarfile.open(archive) as source, tarfile.open(tampered, "w:gz") as out:
        for item in source.getmembers():
            if item.isfile() and item.name.endswith("part.png"):
                continue
            out.addfile(item, source.extractfile(item) if item.isfile() else None)
    target = tmp_path / "restored"
    with pytest.raises(ValueError, match="누락|불일치"):
        restore(target, tampered)
    assert not target.exists()
