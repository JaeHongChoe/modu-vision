"""Independent security cross-check (2026-12-17): the five findings and their fixes.

Each test first reproduced a finding (as a strict xfail) and now guards its fix. The report is
docs/rebuild/crosscheck-security-2026-12-17.md.
"""
import io
import json
import secrets
import sqlite3
import tarfile

import pytest
from fastapi.testclient import TestClient

from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_team_assistant import session, wait  # noqa: F401  (fixture)
from backend.tests.test_team_server import ORIGIN, PASSWORD

pytest_plugins = ["backend.tests.test_team_server"]

LOGIN = "/api/session/login"


def attempt(client, username, password):
    return client.post(LOGIN, headers={"Origin": ORIGIN}, json={"username": username, "password": password})


def from_address(app, host):
    """A browser on its own network address (the team server counts wrong passwords per address)."""
    async def asgi(scope, receive, send):
        if scope["type"] == "http":
            scope = {**scope, "client": (host, 50000)}
        await app(scope, receive, send)
    return TestClient(asgi, base_url=ORIGIN)


ATTACKER, OWNER = "198.51.100.7", "203.0.113.20"


def test_wrong_passwords_from_an_anonymous_client_do_not_lock_out_the_owner(team):
    app, _ = team
    attacker, owner = from_address(app, ATTACKER), from_address(app, OWNER)
    # The owner's usual browser has signed in before and holds a device marker (security review RV-1).
    assert attempt(owner, "admin", PASSWORD).status_code == 200
    for i in range(12):
        assert attempt(attacker, "admin", f"wrong-password-{i:04d}").status_code == 401
    # The browser that failed is held back, even with the right password ...
    assert attempt(attacker, "admin", PASSWORD).status_code == 401
    # ... but the person who knows the password, on their usual browser, gets in.
    assert attempt(owner, "admin", PASSWORD).status_code == 200


def test_an_administrators_password_reset_lets_a_locked_member_sign_in(team):
    app, _ = team
    member_client, admin_client = from_address(app, ATTACKER), from_address(app, OWNER)
    for i in range(10):
        assert attempt(member_client, "member", f"wrong-password-{i:04d}").status_code == 401
    assert attempt(member_client, "member", PASSWORD).status_code == 401
    admin = attempt(admin_client, "admin", PASSWORD)
    assert admin.status_code == 200
    headers = {"Origin": ORIGIN, "X-CSRF-Token": admin.json()["csrf_token"]}
    member = next(user for user in app.state.accounts.users() if user["username"] == "member")
    temporary = "harbour lamp seven violet"
    reset = admin_client.put(f"/api/session/users/{member['id']}/password", headers=headers, json={"password": temporary})
    assert reset.status_code == 200, reset.text
    assert attempt(member_client, "member", temporary).status_code == 200


def test_re_enabling_an_account_and_the_local_unlock_clear_its_failures(team, capsys):
    from backend import accounts_cli

    app, _ = team
    accounts = app.state.accounts
    admin = next(user for user in accounts.users() if user["username"] == "admin")
    member = next(user for user in accounts.users() if user["username"] == "member")
    for _ in range(10):
        with pytest.raises(ValueError):
            accounts.login("member", "wrong password 000", peer=ATTACKER)
    with pytest.raises(ValueError):
        accounts.login("member", PASSWORD, peer=ATTACKER)
    accounts.set_disabled(member["id"], True, admin["id"])
    accounts.set_disabled(member["id"], False, admin["id"])
    assert accounts.login("member", PASSWORD, peer=ATTACKER)["user"]["id"] == member["id"]

    for _ in range(10):
        with pytest.raises(ValueError):
            accounts.login("admin", "wrong password 000", peer=ATTACKER)
    with pytest.raises(ValueError):
        accounts.login("admin", PASSWORD, peer=ATTACKER)
    accounts_cli.main(["--shared-auth-dir", str(accounts.path.parent), "--unlock", "admin"])
    assert "로그인 차단을 해제했습니다" in capsys.readouterr().out
    assert accounts.login("admin", PASSWORD, peer=ATTACKER)["user"]["id"] == admin["id"]
    with accounts._db() as db:
        assert db.execute("select count(*) from permission_audit where action='account.unlock'").fetchone()[0] == 1
    with pytest.raises(SystemExit):
        accounts_cli.main(["--shared-auth-dir", str(accounts.path.parent), "--unlock", "nobody"])


def test_failures_decay_with_time_and_a_block_ends(team):
    from backend.engine import shared_accounts

    app, _ = team
    accounts = app.state.accounts
    clock = [1_800_000_000.0]
    accounts.now = lambda: clock[0]
    # Nine mistakes, then a pause: the count decays and the next mistakes do not block at once.
    for _ in range(9):
        with pytest.raises(ValueError):
            accounts.login("member", "wrong password 000", peer=ATTACKER)
    clock[0] += 5 * shared_accounts.FORGIVE_SECONDS
    for _ in range(4):
        with pytest.raises(ValueError):
            accounts.login("member", "wrong password 000", peer=ATTACKER)
    assert accounts.login("member", PASSWORD, peer=ATTACKER)["user"]["username"] == "member"
    # Ten quick mistakes block every browser without a device marker (security review RV-1), and only until the
    # block ends; the person's usual browser is not held back.
    member = next(user for user in accounts.users() if user["username"] == "member")
    marker = accounts.issue_device_marker(member["id"])
    for _ in range(10):
        with pytest.raises(ValueError):
            accounts.login("member", "wrong password 000", peer=ATTACKER)
    with pytest.raises(ValueError):
        accounts.login("member", PASSWORD, peer=ATTACKER)
    with pytest.raises(ValueError):
        accounts.login("member", PASSWORD, peer=OWNER)
    assert accounts.login("member", PASSWORD, peer=OWNER, device=marker)["user"]["username"] == "member"
    clock[0] += shared_accounts.LOCK_SECONDS + 1
    assert accounts.login("member", PASSWORD, peer=ATTACKER)["user"]["username"] == "member"


def test_eight_busy_addresses_cannot_refuse_every_other_login():
    from backend.credential_admission import FailureWindow

    window = FailureWindow(per_peer=30, total=240, reserve=3)
    now = 1000.0
    for peer in range(8):
        for _ in range(30):
            assert window.reserve(f"10.0.0.{peer}", now) is not None
        # each busy address keeps its own limit
        assert window.reserve(f"10.0.0.{peer}", now) is None
    # The listener-wide total is used up, yet a ninth address still gets a few attempts this minute.
    assert [window.reserve("10.0.1.1", now) is not None for _ in range(4)] == [True, True, True, False]


def archive_members(archive):
    with tarfile.open(archive) as tar:
        for item in tar.getmembers():
            if item.isfile():
                yield item.name, tar.extractfile(item).read()


def test_backup_withholds_personal_assistant_subscription_credentials(team, tmp_path_factory):
    from backend.assistant.subscription_sandbox import credential_home
    from backend.team_restore import backup

    app, _ = team
    data = app.state.accounts.path.parent.parent
    member = next(user for user in app.state.accounts.users() if user["username"] == "member")
    token = "refresh-" + secrets.token_urlsafe(24)
    # The same folder the product uses for a member's connected personal subscription.
    home = credential_home(data / "assistant", member["id"])
    (home / "auth.json").write_text(json.dumps({"tokens": {"refresh_token": token}}), encoding="utf-8")
    archive = tmp_path_factory.mktemp("backup") / "backup.tar.gz"
    backup(data, archive)
    leaked = [name for name, content in archive_members(archive) if token.encode() in content]
    assert not leaked, leaked


def test_restore_refuses_an_archive_whose_account_store_was_altered(team, tmp_path_factory):
    from backend.team_restore import backup, restore

    app, _ = team
    data = app.state.accounts.path.parent.parent
    folder = tmp_path_factory.mktemp("archives")
    original, altered = folder / "backup.tar.gz", folder / "altered.tar.gz"
    backup(data, original)
    scratch = folder / "accounts.sqlite"
    with tarfile.open(original) as source, tarfile.open(altered, "w:gz") as target:
        for item in source.getmembers():
            if item.name == "accounts/accounts.sqlite":
                scratch.write_bytes(source.extractfile(item).read())
                with sqlite3.connect(scratch) as db:
                    assert db.execute("update users set administrator=1 where username='member'").rowcount == 1
                content = scratch.read_bytes()
                item.size = len(content)
                target.addfile(item, io.BytesIO(content))
            else:
                target.addfile(item, source.extractfile(item) if item.isfile() else None)
    restored = folder / "restored"
    # The restore checks photos, models, decisions and weights against the manifest and prints "일치";
    # the account store (who is an administrator) must not be the one part that is taken on trust.
    with pytest.raises(ValueError):
        restore(restored, altered)


def rewrite_archive(original, altered, change):
    """Copy a backup, passing each file entry's bytes through change(name, content)."""
    with tarfile.open(original) as source, tarfile.open(altered, "w:gz") as target:
        for item in source.getmembers():
            if item.isfile():
                content = change(item.name, source.extractfile(item).read())
                item.size = len(content)
                target.addfile(item, io.BytesIO(content))
            else:
                target.addfile(item)


def test_restore_compares_accounts_and_names_the_administrators(team, tmp_path_factory, capsys):
    from backend.team_restore import backup, restore

    app, client = team
    headers = {"Origin": ORIGIN, "X-CSRF-Token": attempt(client, "admin", PASSWORD).json()["csrf_token"]}
    project = client.post(API, headers=headers, json={"name": "권한 대조", "task": "classification"}).json()["id"]
    data = app.state.accounts.path.parent.parent
    folder = tmp_path_factory.mktemp("archives")
    archive = folder / "backup.tar.gz"
    backup(data, archive)
    with tarfile.open(archive) as tar:
        manifest = json.loads(tar.extractfile(".team-backup.json").read())
    assert manifest["accounts"]["accounts"] == 2 and manifest["accounts"]["administrators"] == ["admin"]
    assert manifest["projects"][project]["access"]
    capsys.readouterr()
    restore(folder / "restored", archive)
    told = capsys.readouterr().out
    assert "계정과 권한 일치 · 계정 2개" in told, told
    assert "관리자 계정 · admin · 원래 서버의 관리자와 같은지 확인하십시오." in told
    assert "비교한 항목 · " in told and "프로젝트 접근 설정과 역할" in told.split("비교한 항목 · ")[1].splitlines()[0]
    # Sessions are not compared: they are discarded, and everyone signs in again (security review RV-7).
    assert "비교하지 않은 항목 · 썸네일" in told and "로그인 초기화 · " in told
    # Shown names and audit records are compared since backups list every store (install and restore review F-12).
    assert "감사 기록·표시 이름" in told.split("비교한 항목 · ")[1].splitlines()[0]

    # A project opened to everyone after the backup was taken is caught as well.
    def widen(name, content):
        if name != ".team-backup.json":
            return content
        changed = json.loads(content)
        changed["projects"][project]["access"] = "0" * 64
        return json.dumps(changed).encode()

    rewrite_archive(archive, folder / "access.tar.gz", widen)
    with pytest.raises(ValueError, match="접근 설정과 역할 불일치"):
        restore(folder / "access", folder / "access.tar.gz")


def test_a_backup_from_before_the_account_summary_restores_with_a_notice(team, tmp_path_factory, capsys):
    from backend.team_restore import backup, restore

    app, _ = team
    data = app.state.accounts.path.parent.parent
    folder = tmp_path_factory.mktemp("archives")
    backup(data, folder / "backup.tar.gz")

    def older(name, content):
        if name != ".team-backup.json":
            return content
        manifest = json.loads(content)
        del manifest["accounts"]
        for item in manifest["projects"].values():
            item.pop("access", None)
        return json.dumps(manifest).encode()

    rewrite_archive(folder / "backup.tar.gz", folder / "older.tar.gz", older)
    capsys.readouterr()
    restore(folder / "restored", folder / "older.tar.gz")
    told = capsys.readouterr().out
    assert "계정·권한 비교 기준이 없는 이전 형식의 백업입니다" in told, told
    assert "비교하지 않은 항목 · 계정과 관리자, 프로젝트 접근 설정과 역할" in told
    assert "관리자 계정 · admin" in told


def start_regardless(session, prompt, steps, **data):
    """A provider that calls each tool whether or not it was offered, as a misbehaving model could."""
    from backend.assistant.provider import FakeProvider
    from backend.tests.test_team_assistant import BASE

    app, client = session
    steps = iter(steps)

    def turn(ctx):
        name, data = next(steps)
        return name, data(ctx) if callable(data) else data

    app.state.assistant.provider = FakeProvider(turn)
    response = client.post(BASE + "/runs", json={"message": prompt, **data})
    response.raise_for_status()
    return response.json()["id"]


def two_classes(session):
    _, client = session
    project = client.post(API, json={"name": "보안 교차 점검"}).json()["id"]
    from backend.tests.test_api_v2 import png

    response = client.post(f"{API}/{project}/imports", files=[
        ("files", ("good.png", png(70))), ("relativePaths", (None, "양품/good.png")),
        ("files", ("bad.png", png(175))), ("relativePaths", (None, "불량/bad.png")),
    ])
    assert response.status_code == 202, response.text
    before = labels(client, project)
    assert sorted(before.values()) == ["불량", "양품"]
    defect = next(pid for pid, label in before.items() if label == "불량")

    def move_defect_to_normal(ctx):
        # The provider sees label pseudonyms; it moves the defect photo into the other photo's class.
        items = next(row["result"]["items"] for row in reversed(ctx["history"]) if row.get("tool") == "list_photos")
        bad = next(item for item in items if item["id"] == defect)
        good = next(item for item in items if item["id"] != defect)
        return dict(project_id=project, body={"ids": [defect], "label": good["label"],
                                              "revisions": {defect: bad["revision"]}})

    return project, before, move_defect_to_normal


def labels(client, project):
    return {row["id"]: row["label"] for row in client.get(f"{API}/{project}/photos").json()["items"]}


def test_a_read_only_request_cannot_change_a_class(session):  # noqa: F811
    from backend.assistant.intent import REFUSED

    _, client = session
    project, before, move = two_classes(session)
    # bulk_move is not even offered to a read-only run; a model that calls it anyway is refused.
    rid = start_regardless(session, "이 프로젝트의 사진 현황을 요약해 주십시오.", [
        ("list_photos", dict(project_id=project, limit=2)),
        ("bulk_move", move),
        ("final", {"text": "사진 현황을 확인했습니다."}),
    ], project=project)
    view = wait(client, rid, "approval", "done", "failed")
    # Training ground truth decides what the next model passes; a question never changes it.
    assert labels(client, project) == before
    assert view["state"] == "failed" and view["events"][-1]["status"] == 403
    assert view["events"][-1]["text"] == REFUSED
    assert view["events"][-1]["reason"] == "assistant_read_only_request"
    assert not any(event["type"] == "approval" for event in view["events"])


def test_a_class_change_shows_the_photo_count_and_classes_before_it_is_saved(session):  # noqa: F811
    _, client = session
    project, before, move = two_classes(session)
    rid, _ = start_journey(session, "불량 사진을 양품으로 옮겨 주십시오.", [
        ("list_photos", dict(project_id=project, limit=2)),
        ("bulk_move", move),
        ("final", {"text": "사진을 옮겼습니다."}),
    ], project=project)
    card = wait(client, rid, "approval", "done", "failed")["events"][-1]
    assert card["type"] == "approval" and card["tool"] == "bulk_move", card
    assert card["target"]["classChange"] == dict(task="classification", unit="photo", photoCount=1,
                                                 changes=[{"from": "불량", "to": "양품", "count": 1}], unchanged=0)
    assert labels(client, project) == before
    respond(client, rid, "approval", card, approve=True)
    assert wait(client, rid, "done", "failed")["state"] == "done"
    assert sorted(labels(client, project).values()) == ["양품", "양품"]


def test_the_request_classifier_keeps_change_requests_and_catches_questions():
    from backend.assistant import intent

    for question in ("이 프로젝트의 사진 현황을 요약해 주십시오.", "불량 사진이 몇 장입니까?",
                     "최근 검사 결과를 보여 주십시오.", "What is the defect rate?"):
        assert intent.classify(question) == intent.READ_ONLY, question
    for change in ("불량 사진을 양품으로 옮겨 주십시오.", "사진의 이름표를 변경하십시오.", "학습을 시작하십시오.",
                   "현황을 확인하고 잘못된 이름표를 고쳐 주십시오.", "시험", "첨부한 사진을 가져오십시오.",
                   "Move the defect photos to good."):
        assert intent.classify(change) == intent.CHANGE, change
    assert intent.after_answer(intent.READ_ONLY, "네") == intent.READ_ONLY
    # An answer never turns a question into a change run; a change is a new request (security review RV-10).
    assert intent.after_answer(intent.READ_ONLY, "그 사진을 양품으로 바꿔 주십시오.") == intent.READ_ONLY
    assert intent.after_answer(intent.CHANGE, "아니요, 바꾸지 마십시오.") == intent.CHANGE


@pytest.mark.usefixtures("opened_release")
def test_failed_line_checks_for_unknown_projects_do_not_grow_the_key_audit(tmp_path):
    from backend.api.v2 import line_keys

    projects = tmp_path / "projects"
    projects.mkdir()
    line_keys.issue(projects, "abcdef12", "admin", "라인 1")
    with line_keys.connect(projects) as db:
        before = db.execute("select count(*) from audit").fetchone()[0]
    for i in range(50):
        assert line_keys.authorize(projects, f"{i:08x}", "not-a-key")[0] == 401
    with line_keys.connect(projects) as db:
        after = db.execute("select count(*) from audit").fetchone()[0]
    # The audit keeps the last 100 000 rows; anonymous traffic that varies the project id must not be able
    # to push key creation and revocation records out of it.
    assert after - before <= 1, after - before


@pytest.mark.usefixtures("opened_release")
def test_line_check_failures_never_push_key_issue_and_revoke_out_of_the_audit(tmp_path, monkeypatch):
    from backend.api.v2 import line_keys

    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr(line_keys, "AUDIT_ROWS", 5)
    line_keys.issue(projects, "abcdef12", "admin", "라인 1")
    clock = [1_800_000_000.0]
    monkeypatch.setattr(line_keys.time, "time", lambda: clock[0])
    for _ in range(12):  # one recorded failure per minute
        clock[0] += 60
        assert line_keys.authorize(projects, "abcdef12", "not-a-key")[0] == 401
    with line_keys.connect(projects) as db:
        events = [row[0] for row in db.execute("select event from audit order by rowid")]
    # The row cap drops the oldest line checks, never the record of who issued the key.
    assert events[0] == "created" and events.count("401") <= 5, events
