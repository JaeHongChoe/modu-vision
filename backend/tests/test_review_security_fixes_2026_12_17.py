"""Independent review of the security fixes of 2026-12-17 (docs/rebuild/review-security-fixes-2026-12-17.md).

Each test first reproduced one finding (the RV-n in its name or docstring) as a strict xfail and now guards its fix.
Where the owner's decision changed what a reproduction could expect (RV-1: browsers that have never signed in share
one budget per account), the test says so.
"""
import hashlib
import io
import json
import logging
import secrets
import sqlite3
import tarfile
import time

import pytest
from fastapi.testclient import TestClient

from backend.tests.test_assistant_product_journeys import API, respond, start_journey
from backend.tests.test_crosscheck_security_2026_12_17 import (ATTACKER, attempt, from_address, labels,
                                                               start_regardless, two_classes)
from backend.tests.test_team_assistant import session, wait  # noqa: F401  (fixture)
from backend.tests.test_team_server import ORIGIN, PASSWORD

pytest_plugins = ["backend.tests.test_team_server"]


def wrong(accounts, username, peer, times=1):
    for n in range(times):
        with pytest.raises(ValueError):
            accounts.login(username, f"wrong password {n:04d}", peer=peer)


def frozen_clock(accounts, start=1_800_000_000.0):
    clock = [start]
    accounts.now = lambda: clock[0]
    return clock


# ---------------------------------------------------------------- XS-1 login lockout


def test_many_addresses_do_not_multiply_the_guesses_against_one_account(team):
    app, _ = team
    accounts = app.state.accounts
    frozen_clock(accounts)
    live = 0
    for host in range(1, 16):
        peer = f"198.51.100.{host}"
        wrong(accounts, "admin", peer, 9)
        try:
            # The right password still opens the account from this address, so all nine guesses were real ones.
            accounts.login("admin", PASSWORD, peer=peer)
        except ValueError:
            continue
        live += 9
    # Before the change one account took ten wrong guesses and then four an hour, whatever the address.
    assert live <= 100, f"{live} unrefused guesses against one account within one second"


def test_addresses_rotated_inside_one_ipv6_64_are_one_requester(team):
    from backend.credential_admission import FailureWindow, address_bucket

    app, _ = team
    accounts = app.state.accounts
    admin = next(user for user in accounts.users() if user["username"] == "admin")
    marker = accounts.issue_device_marker(admin["id"])  # the administrator's usual browser
    frozen_clock(accounts)
    for host in range(1, 13):  # one machine, twelve of its 2**64 addresses, one guess each
        wrong(accounts, "admin", f"2001:db8:5:1::{host:x}")
    with pytest.raises(ValueError):
        accounts.login("admin", PASSWORD, peer="2001:db8:5:1::ffff")
    # Owner decision (RV-1): every browser that has never signed in shares the account's budget, so another network
    # without a device marker is held back too. The person's own browser is not.
    with pytest.raises(ValueError):
        accounts.login("admin", PASSWORD, peer="2001:db8:9:9::1")
    assert accounts.login("admin", PASSWORD, peer="2001:db8:9:9::1", device=marker)["user"]["username"] == "admin"
    # The per-minute admission counts the whole /64 as one requester, and only that /64.
    assert address_bucket("2001:db8:5:1::1") == address_bucket("2001:db8:5:1:ffff::9") == "2001:db8:5:1::/64"
    assert address_bucket("::ffff:198.51.100.7") == "198.51.100.7"
    window = FailureWindow(per_peer=30, total=240, reserve=3)
    assert sum(window.reserve(f"2001:db8:5:1::{host:x}", 1000.0) is not None for host in range(100)) == 30
    assert window.reserve("2001:db8:9:9::1", 1000.0) is not None


def test_the_listener_wide_total_still_bounds_password_checks_from_many_addresses():
    from backend.credential_admission import FailureWindow

    window = FailureWindow(per_peer=30, total=240, reserve=3)
    admitted = sum(window.reserve(f"2001:db8:5:1::{host:x}", 1000.0) is not None
                   for host in range(2000) for _ in range(3))
    # Each admitted login is one scrypt computation (16 MiB) on the shared server.
    assert admitted <= 2 * window.total, f"{admitted} password checks admitted in one minute"
    assert len(window.counts) <= 2 * window.total


def test_the_reserve_has_a_server_wide_ceiling_for_distinct_ipv4_addresses():
    """RV-2 without the /64 shortcut: 2,000 distinct IPv4 addresses still get at most total + reserve_total checks."""
    from backend.credential_admission import FailureWindow

    window = FailureWindow(per_peer=30, total=240, reserve=3)
    admitted = sum(window.reserve(f"10.{host // 250}.{host % 250}.1", 1000.0) is not None
                   for host in range(2000) for _ in range(3))
    assert admitted == 2 * window.total
    assert len(window.counts) <= 2 * window.total
    # A new minute starts afresh.
    assert window.reserve("10.200.0.1", 1060.0) is not None


def behind_proxy(app, forwarded=None):
    """The listener as started with --behind-proxy: the proxy connects from loopback."""
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    proxied = ProxyHeadersMiddleware(app, trusted_hosts="127.0.0.1")

    async def asgi(scope, receive, send):
        if scope["type"] == "http":
            headers = [(key, value) for key, value in scope["headers"] if key != b"x-forwarded-for"]
            headers.append((b"x-forwarded-proto", b"https"))
            if forwarded:
                headers.append((b"x-forwarded-for", forwarded.encode()))
            scope = {**scope, "client": ("127.0.0.1", 40000), "headers": headers}
        await proxied(scope, receive, send)

    return TestClient(asgi, base_url=ORIGIN)


def test_a_proxy_that_does_not_forward_the_client_address_does_not_bring_the_lockout_back(team, capsys):
    from backend import team_installation
    from backend.credential_admission import NO_CLIENT_ADDRESS, proxy_warning

    app, _ = team
    app.state.behind_proxy = app.state.core.state.team_behind_proxy = True
    owner = behind_proxy(app)
    # The owner's usual browser has signed in before (owner decision RV-1: it holds a device marker).
    assert attempt(owner, "admin", PASSWORD).status_code == 200
    attacker = behind_proxy(app)
    for i in range(10):
        assert attempt(attacker, "admin", f"wrong-password-{i:04d}").status_code == 401
    # Everyone shares one address now, yet the stranger's guesses do not lock the owner out.
    response = attempt(owner, "admin", PASSWORD)
    assert response.status_code == 200, response.text
    # The server does not fall back silently: the operation status and the installation check both say so.
    data = app.state.accounts.path.parent.parent
    assert proxy_warning(data) is not None
    headers = {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}
    summary = owner.get("/api/v2/server/admin-summary", headers=headers)
    assert summary.status_code == 200, summary.text
    assert summary.json()["users"]["proxyClientAddressMissing"] is True
    capsys.readouterr()
    team_installation.warn_proxy_address(data)
    assert "[proxy_client_address]" in capsys.readouterr().err
    with app.state.accounts._db() as db:
        locked = [json.loads(row["details"]) for row in
                  db.execute("select details from permission_audit where action='account.lockout'")]
    assert [row["address"] for row in locked] == [NO_CLIENT_ADDRESS]


def test_a_proxy_that_forwards_the_client_address_is_not_reported(team):
    from backend.credential_admission import proxy_warning

    app, _ = team
    app.state.behind_proxy = app.state.core.state.team_behind_proxy = True
    assert attempt(behind_proxy(app, "203.0.113.20"), "admin", PASSWORD).status_code == 200
    assert proxy_warning(app.state.accounts.path.parent.parent) is None


def test_a_block_leaves_a_record_an_administrator_can_find(team, caplog, capsys):
    app, _ = team
    attacker = from_address(app, ATTACKER)
    with caplog.at_level(logging.INFO):
        for i in range(11):
            assert attempt(attacker, "admin", f"wrong-password-{i:04d}").status_code == 401
    with app.state.accounts._db() as db:
        audit = " ".join(f"{row['action']} {row['details']}" for row in db.execute("select * from permission_audit"))
    printed = capsys.readouterr()
    # The manual says: "서비스 로그에서 요청 주소를 확인하십시오."
    assert ATTACKER in caplog.text + printed.out + printed.err + audit
    # One block, one line in each record, with the account and the address and never the password.
    blocks = [record.getMessage() for record in caplog.records if "Sign-in blocked" in record.getMessage()]
    assert blocks == [f"Sign-in blocked for 15 minutes: account=admin address={ATTACKER} scope=browsers-without-marker"]
    assert audit.count("account.lockout") == 1 and "wrong-password" not in caplog.text + audit
    # The unlock is recorded the same way.
    from backend import accounts_cli

    caplog.clear()
    with caplog.at_level(logging.INFO):
        accounts_cli.main(["--shared-auth-dir", str(app.state.accounts.path.parent), "--unlock", "admin"])
    assert "Sign-in failures cleared: account=admin via=unlock-command by=local-cli address=local" in caplog.text
    with app.state.accounts._db() as db:
        unlock = db.execute("select details from permission_audit where action='account.unlock'").fetchone()
    assert json.loads(unlock["details"]) == {"username": "admin", "cleared": 1, "address": "local"}


def test_a_block_ends_fifteen_minutes_after_it_began_even_if_the_person_kept_trying(team):
    from backend.engine import shared_accounts

    app, _ = team
    accounts = app.state.accounts
    clock = frozen_clock(accounts)
    wrong(accounts, "member", ATTACKER, 10)
    began = clock[0]
    for _ in range(14):  # the person who knows the password tries once a minute
        clock[0] += 60
        with pytest.raises(ValueError):
            accounts.login("member", PASSWORD, peer=ATTACKER)
    clock[0] = began + shared_accounts.LOCK_SECONDS + 1
    assert accounts.login("member", PASSWORD, peer=ATTACKER)["user"]["username"] == "member"


# ---------------------------------------------------------------- XS-2, XS-3 backup and restore


def repack(original, altered, change=None, add=()):
    """Copy a backup; change(name, content) rewrites file entries, add is a list of (name, content or None)."""
    with tarfile.open(original) as source, tarfile.open(altered, "w:gz") as target:
        for item in source.getmembers():
            if not item.isfile():
                target.addfile(item)
                continue
            content = source.extractfile(item).read()
            if change:
                content = change(item.name, content)
            if content is None:
                continue
            item.size = len(content)
            target.addfile(item, io.BytesIO(content))
        for name, content in add:
            item = tarfile.TarInfo(name)
            item.mtime = int(time.time())
            if content is None:
                item.type, item.mode = tarfile.DIRTYPE, 0o700
                target.addfile(item)
            else:
                item.size, item.mode = len(content), 0o600
                target.addfile(item, io.BytesIO(content))


def before_the_fix(name, content):
    """The manifest as written before the account summary and the subscription exclusion existed."""
    if name != ".team-backup.json":
        return content
    manifest = json.loads(content)
    manifest.pop("accounts", None)
    for item in manifest["projects"].values():
        item.pop("access", None)
    return json.dumps(manifest).encode()


def test_restoring_a_backup_made_before_the_fix_does_not_revive_subscription_credentials(team, tmp_path_factory, capsys):
    from backend.api.v2.server_setup import backup_overview
    from backend.team_restore import backup, restore

    app, _ = team
    data = app.state.accounts.path.parent.parent
    folder = tmp_path_factory.mktemp("archives")
    backup(data, folder / "backup.tar.gz")
    member = next(user for user in app.state.accounts.users() if user["username"] == "member")
    home = "assistant/assistant-subscriptions/" + hashlib.sha256(member["id"].encode()).hexdigest()
    token = "refresh-" + secrets.token_urlsafe(24)
    with tarfile.open(folder / "backup.tar.gz") as tar:
        present = set(tar.getnames())
    folders = [name for name in ("assistant", "assistant/assistant-subscriptions", home) if name not in present]
    repack(folder / "backup.tar.gz", folder / "older.tar.gz", before_the_fix,
           add=[*((name, None) for name in folders),
                (home + "/auth.json", json.dumps({"tokens": {"refresh_token": token}}).encode())])
    capsys.readouterr()
    restore(folder / "restored", folder / "older.tar.gz")
    told = capsys.readouterr().out
    revived = folder / "restored" / home / "auth.json"
    # Archives made before 2026-12-17 exist; the fix only keeps new archives clean.
    assert not revived.exists() and not revived.parent.exists(), told
    assert "개인 구독" in told and "다시 로그인하십시오" in told, told
    assert "subscription" in backup_overview(folder / "restored", True).lastRestore.resetItems


def test_restoring_any_archive_drops_a_subscription_folder_and_records_it(team, tmp_path_factory, capsys):
    """RV-6 with a current manifest: a folder slipped into a new archive is dropped and listed for re-setup."""
    from backend.api.v2.server_setup import backup_overview
    from backend.team_restore import backup, restore

    app, _ = team
    data = app.state.accounts.path.parent.parent
    folder = tmp_path_factory.mktemp("archives")
    backup(data, folder / "backup.tar.gz")
    home = "assistant/assistant-subscriptions/" + "0" * 64
    with tarfile.open(folder / "backup.tar.gz") as tar:
        present = set(tar.getnames())
    repack(folder / "backup.tar.gz", folder / "slipped.tar.gz",
           add=[*((name, None) for name in ("assistant", "assistant/assistant-subscriptions", home)
                  if name not in present), (home + "/auth.json", b"{}")])
    capsys.readouterr()
    restore(folder / "restored", folder / "slipped.tar.gz")
    told = capsys.readouterr().out
    assert not (folder / "restored" / "assistant" / "assistant-subscriptions").exists()
    assert "개인 구독" in told
    assert "subscription" in backup_overview(folder / "restored", True).lastRestore.resetItems


def test_restore_does_not_bring_back_a_session_planted_in_the_archive(team, tmp_path_factory, capsys):
    from backend.engine.shared_accounts import AccountStore
    from backend.team_restore import backup, restore

    app, _ = team
    data = app.state.accounts.path.parent.parent
    admin = next(user for user in app.state.accounts.users() if user["username"] == "admin")
    folder = tmp_path_factory.mktemp("archives")
    backup(data, folder / "backup.tar.gz")
    # Whoever can write the backup file adds one row: a browser session for the administrator whose token they know.
    token, now = secrets.token_urlsafe(48), time.time()
    scratch = folder / "store"
    scratch.mkdir()
    store = "accounts/accounts.sqlite"
    with tarfile.open(folder / "backup.tar.gz") as tar:
        for item in tar.getmembers():
            if item.name in (store, store + "-wal", store + "-shm"):
                (scratch / item.name.rsplit("/", 1)[1]).write_bytes(tar.extractfile(item).read())
    db = sqlite3.connect(scratch / "accounts.sqlite")
    db.execute("insert into sessions(token_hash,user_id,expires,transport,csrf_hash,absolute_expires,last_seen) "
               "values(?,?,?,?,?,?,?)", (hashlib.sha256(token.encode()).hexdigest(), admin["id"], now + 8 * 3600,
                                         "cookie", hashlib.sha256(b"csrf").hexdigest(), now + 12 * 3600, now))
    db.commit()
    db.execute("pragma wal_checkpoint(truncate)")
    db.close()
    planted = (scratch / "accounts.sqlite").read_bytes()

    def plant(name, content):
        if name in (store + "-wal", store + "-shm"):
            return None
        return planted if name == store else content

    repack(folder / "backup.tar.gz", folder / "listed.tar.gz", plant)  # the manifest is untouched
    with pytest.raises(ValueError, match="기록 저장소 SHA-256 불일치 · " + store):
        restore(folder / "refused", folder / "listed.tar.gz")

    def forge(name, content):
        """The same, by someone who also corrects the list of stores inside the archive."""
        if name != ".team-backup.json":
            return plant(name, content)
        listed = json.loads(content)
        for suffix in ("-wal", "-shm"):
            listed["stores"].pop(store + suffix, None)
        listed["stores"][store] = hashlib.sha256(planted).hexdigest()
        return json.dumps(listed).encode()

    repack(folder / "backup.tar.gz", folder / "planted.tar.gz", forge)
    capsys.readouterr()
    restore(folder / "restored", folder / "planted.tar.gz")
    told = capsys.readouterr().out
    assert "계정과 권한 일치" in told
    # Owner decision: sessions never survive a restore, so the planted row opens nothing and everyone signs in again.
    assert "로그인 초기화 · " in told and "모든 사람이 다시 로그인해야 합니다" in told
    restored = AccountStore(folder / "restored" / "accounts" / "accounts.sqlite")
    with pytest.raises(ValueError):  # SessionUnavailable
        restored.cookie_session(token)
    with restored._db() as db:
        assert db.execute("select count(*) from sessions").fetchone()[0] == 0
    # The accounts themselves come back: the administrator signs in with the password.
    assert restored.login("admin", PASSWORD)["user"]["username"] == "admin"


# ---------------------------------------------------------------- XS-4 assistant


def test_the_assistant_cannot_take_a_photo_out_of_training_without_approval(session):  # noqa: F811
    _, client = session
    project, before, _ = two_classes(session)
    defect = next(pid for pid, label in before.items() if label == "불량")
    # A question that names training: before the fix the word 학습 made it a change request and the exclusion ran
    # with no card. Now it is read-only (RV-10) and, independently, exclude_photos always needs a card (RV-8).
    rid = start_regardless(session, "학습에 쓰는 사진 현황을 요약해 주십시오.", [
        ("list_photos", dict(project_id=project, limit=2)),
        ("exclude_photos", dict(project_id=project, body={"ids": [defect]})),
        ("final", {"text": "사진 현황을 확인했습니다."}),
    ], project=project)
    view = wait(client, rid, "approval", "done", "failed")
    # The defect photo still counts for training and evaluation.
    assert defect in labels(client, project), view["events"][-1]
    assert view["state"] == "failed" and view["events"][-1]["reason"] == "assistant_read_only_request"
    assert not any(event["type"] == "approval" for event in view["events"])


def test_a_read_only_run_gives_no_hint_towards_a_write_tool(session):  # noqa: F811
    """A hosted model that names a tool it was not offered normally gets a hint to open that tool's area; in a
    read-only run the write tool is refused instead."""
    from backend.assistant.intent import REFUSED
    from backend.assistant.provider import OpenAIProvider
    from backend.tests.test_team_assistant import BASE

    app, client = session
    project, before, _ = two_classes(session)
    defect = next(pid for pid, label in before.items() if label == "불량")

    class Hosted(OpenAIProvider):
        def __init__(self):
            super().__init__("unused", "unused")
            self.offered = []

        async def turn(self, ctx, tools, limit):
            self.offered.append({tool["name"] for tool in tools})
            return ("exclude_photos", dict(project_id=project, body={"ids": [defect]})), 1

    provider = app.state.assistant.provider = Hosted()
    response = client.post(BASE + "/runs", json={"message": "사진 현황을 요약해 주십시오.", "project": project})
    response.raise_for_status()
    view = wait(client, response.json()["id"], "approval", "done", "failed")
    assert view["state"] == "failed" and view["events"][-1]["text"] == REFUSED
    assert not any("exclude_photos" in names for names in provider.offered)
    assert not any(event["type"] == "approval" for event in view["events"])
    assert defect in labels(client, project)


def test_the_approval_card_tells_a_moved_box_from_an_unchanged_one(session):  # noqa: F811
    from backend.tests.test_api_v2 import png

    _, client = session
    project = client.post(API, json={"name": "박스 위치", "task": "detection"}).json()["id"]
    client.post(f"{API}/{project}/labels", json={"name": "긁힘"}).raise_for_status()
    client.post(f"{API}/{project}/imports", files=[("files", ("part.png", png()))]).raise_for_status()

    def photo():
        return client.get(f"{API}/{project}/photos").json()["items"][0]

    pid = photo()["id"]
    box = dict(id="b1", cls="긁힘", x=1, y=1, w=4, h=4)
    client.put(f"{API}/{project}/photos/{pid}/annotation",
               json=dict(revision=0, reviewed=False, boxes=[box])).raise_for_status()
    # Same box id, same class; the box no longer covers the defect.
    moved = dict(box, x=0, y=0, w=1, h=1)
    rid, _ = start_journey(session, "박스를 저장하십시오.", [
        ("put_annotation", dict(project_id=project, photo_id=pid,
                                body=dict(revision=photo()["revision"], reviewed=False, boxes=[moved]))),
        ("final", {"text": "박스를 저장했습니다."}),
    ], project=project)
    card = wait(client, rid, "approval", "done", "failed")["events"][-1]
    assert card["type"] == "approval", card
    # This is exactly the card of a save that changes nothing: "분류는 바뀌지 않습니다. 분류가 그대로인 박스 1개".
    assert card["target"]["classChange"] != dict(task="detection", unit="box", photoCount=1, boxCount=1,
                                                 changes=[], unchanged=1)
    assert card["target"]["classChange"]["moved"] == [
        {"cls": "긁힘", "before": dict(x=1.0, y=1.0, w=4.0, h=4.0), "after": dict(x=0.0, y=0.0, w=1.0, h=1.0)}]
    assert card["target"]["classChange"]["unchanged"] == 0
    assert photo()["boxes"][0]["w"] == 4  # nothing saved before the person approves
    respond(client, rid, "approval", card, approve=True)
    assert wait(client, rid, "done", "failed")["state"] == "done"
    assert photo()["boxes"][0]["w"] == 1


def test_declining_a_change_in_an_answer_keeps_the_run_read_only():
    from backend.assistant import intent

    for answer in ("아니요, 바꾸지 마십시오.", "아니요. 삭제하지 말고 그대로 두십시오.", "No, do not change anything."):
        assert intent.after_answer(intent.READ_ONLY, answer) == intent.READ_ONLY, answer


def test_questions_that_only_name_a_product_area_are_read_only():
    from backend.assistant import intent

    for question in ("학습에 쓰는 사진 현황을 요약해 주십시오.", "아무것도 바꾸지 말고 현황만 알려 주십시오.",
                     "검사 설정이 어떻게 되어 있습니까?", "모델 비교 결과를 보여 주십시오.",
                     "태그별 사진 수를 알려 주십시오.", "What does the training status show?"):
        assert intent.classify(question) == intent.READ_ONLY, question


# ---------------------------------------------------------------- RV-1 device markers and re-authentication (HTTP)


def device_cookies(client):
    return {name: value for name, value in client.cookies.items() if name.startswith("__Host-mv-device-")}


def test_a_stranger_who_uses_up_the_account_budget_does_not_lock_out_the_usual_browser(team):
    from backend.tests.test_crosscheck_security_2026_12_17 import OWNER

    app, _ = team
    usual = from_address(app, OWNER)
    assert attempt(usual, "member", PASSWORD).status_code == 200
    assert len(device_cookies(usual)) == 1
    set_cookie = [h for h in usual.post("/api/session/login", headers={"Origin": ORIGIN},
                                        json={"username": "member", "password": PASSWORD}).headers.get_list("set-cookie")
                  if h.startswith("__Host-mv-device-")]
    assert set_cookie and all(flag in set_cookie[0].lower() for flag in ("httponly", "secure", "samesite=strict"))
    stranger = from_address(app, ATTACKER)
    for i in range(12):
        assert attempt(stranger, "member", f"wrong-password-{i:04d}").status_code == 401
    # Any browser that has never signed in to this account is held back, from any address ...
    assert attempt(from_address(app, "192.0.2.44"), "member", PASSWORD).status_code == 401
    assert attempt(from_address(app, OWNER), "member", PASSWORD).status_code == 401
    # ... the person's usual browser is not.
    assert attempt(usual, "member", PASSWORD).status_code == 200
    # A marker copied to another account, or made up, is no marker at all.
    forged = from_address(app, "192.0.2.45")
    for name, value in device_cookies(usual).items():
        forged.cookies.set(name, value.split(".")[0] + "." + "0" * 64, domain="team.test")
    assert attempt(forged, "member", PASSWORD).status_code == 401


def test_a_marked_browser_has_a_small_budget_of_its_own(team):
    from backend.engine import shared_accounts

    app, _ = team
    accounts = app.state.accounts
    member = next(user for user in accounts.users() if user["username"] == "member")
    first, second = accounts.issue_device_marker(member["id"]), accounts.issue_device_marker(member["id"])
    clock = frozen_clock(accounts)
    for n in range(shared_accounts.DEVICE_LOCK_AFTER):
        with pytest.raises(ValueError):
            accounts.login("member", f"wrong password {n:04d}", peer=ATTACKER, device=first)
    with pytest.raises(ValueError):
        accounts.login("member", PASSWORD, peer=ATTACKER, device=first)
    # Another browser of the same person, and the shared budget, are untouched.
    assert accounts.login("member", PASSWORD, peer=ATTACKER, device=second)["user"]["username"] == "member"
    assert accounts.login("member", PASSWORD, peer=ATTACKER)["user"]["username"] == "member"
    clock[0] += shared_accounts.LOCK_SECONDS + 1
    assert accounts.login("member", PASSWORD, peer=ATTACKER, device=first)["user"]["username"] == "member"


def test_a_password_change_or_reset_ends_the_device_markers(team):
    app, _ = team
    accounts = app.state.accounts
    admin = next(user for user in accounts.users() if user["username"] == "admin")
    member = next(user for user in accounts.users() if user["username"] == "member")
    marker = accounts.issue_device_marker(member["id"])
    with accounts._db() as db:
        assert accounts._scope(db, db.execute("select * from users where id=?", (member["id"],)).fetchone(),
                               marker) != "account"
    accounts.reset_password(member["id"], "harbour lamp seven violet", admin["id"], None)
    with accounts._db() as db:
        assert accounts._scope(db, db.execute("select * from users where id=?", (member["id"],)).fetchone(),
                               marker) == "account"


def test_re_authentication_draws_on_the_same_budgets(team):
    """RV-1: renewing a session and changing the password count wrong passwords like signing in (run, not read)."""
    from backend.engine import shared_accounts
    from backend.tests.test_crosscheck_security_2026_12_17 import OWNER

    app, _ = team
    browser = from_address(app, OWNER)
    response = attempt(browser, "member", PASSWORD)
    headers = {"Origin": ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}
    # This browser holds a marker: its wrong answers use its own small budget, then it is refused even with the
    # right password, without a password check (429).
    for n in range(shared_accounts.DEVICE_LOCK_AFTER):
        renew = browser.post("/api/session/renew", headers=headers, json={"password": f"wrong password {n:04d}"})
        assert renew.status_code == 422 and renew.json()["code"] == "invalid_current_password", renew.text
    refused = browser.post("/api/session/renew", headers=headers, json={"password": PASSWORD})
    assert refused.status_code == 429 and refused.json()["code"] == "rate_limited"
    refused = browser.post("/api/session/password", headers=headers,
                           json={"current_password": PASSWORD, "new_password": "harbour lamp seven violet"})
    assert refused.status_code == 429
    # A stolen session without the marker draws on the account's shared budget instead.
    thief = from_address(app, ATTACKER)
    for name, value in browser.cookies.items():
        if not name.startswith("__Host-mv-device-"):
            thief.cookies.set(name, value, domain="team.test")
    for n in range(shared_accounts.LOCK_AFTER):
        changed = thief.post("/api/session/password", headers=headers,
                             json={"current_password": f"wrong password {n:04d}",
                                   "new_password": "harbour lamp seven violet"})
        assert changed.status_code == 422, changed.text
    assert thief.post("/api/session/renew", headers=headers, json={"password": PASSWORD}).status_code == 429
    # The shared budget is used up for every browser without a marker, as for signing in.
    assert attempt(from_address(app, "192.0.2.44"), "member", PASSWORD).status_code == 401
    with app.state.accounts._db() as db:
        scopes = [json.loads(row["details"])["scope"] for row in
                  db.execute("select details from permission_audit where action='account.lockout' order by seq")]
    assert scopes == ["marked-browser", "browsers-without-marker"]


def test_password_checks_after_sign_in_are_admitted_through_the_same_minute_window(team, monkeypatch):
    """RV-2: renew, password change and account linking hash a password too; they share the login window."""
    from backend import team_server

    calls = []

    class Recording(team_server.FailureWindow):
        def reserve(self, peer, now):
            calls.append((id(self), peer))
            return super().reserve(peer, now)

    monkeypatch.setattr(team_server, "FailureWindow", Recording)  # before the first request builds the listener
    app, _ = team
    client = from_address(app, OWNER_ADDRESS)
    headers = {"Origin": ORIGIN, "X-CSRF-Token": attempt(client, "admin", PASSWORD).json()["csrf_token"]}
    assert client.post("/api/session/renew", headers=headers, json={"password": "wrong password 0000"}
                       ).status_code == 422
    assert client.post("/api/session/password", headers=headers,
                       json={"current_password": "wrong password 0001", "new_password": "harbour lamp seven violet"}
                       ).status_code == 422
    assert client.get("/api/session/me").status_code == 200
    assert len(calls) == 3 and len({window for window, _ in calls}) == 1, calls
    assert {peer for _, peer in calls} == {OWNER_ADDRESS}
    assert team_server.PASSWORD_PATHS == {"/api/session/login", "/api/session/renew", "/api/session/password",
                                          "/api/session/sso/link"}


OWNER_ADDRESS = "203.0.113.21"


# ---------------------------------------------------------------- RV-8 every assistant write needs a card


def test_every_write_capable_assistant_tool_waits_for_an_approval_card(session):  # noqa: F811
    from backend.assistant import intent
    from backend.assistant.route_policy import APPROVAL_FIELDS, NO_STORED_CHANGE, classify
    from backend.assistant.write_preview import WRITES

    app, _ = session
    entries = app.state.assistant.entries
    writers = {name for name, entry in entries.items() if entry["method"] not in ("GET", "HEAD")}
    # Every tool that can write is behind a card; the few others only return a result. A new tool that is
    # neither fails here (and already when the catalogue is built).
    assert {name for name in writers if not entries[name]["approval"]} == set(NO_STORED_CHANGE)
    assert sorted(NO_STORED_CHANGE) == ["candidate_training_estimate", "crop", "import_labels", "photo_search",
                                        "photo_selection_summary", "predict", "preview_enhancement",
                                        "training_preflight", "verify_photos"]
    assert all(entries[name]["approval"] for name in writers - set(NO_STORED_CHANGE))
    assert set(WRITES) <= set(APPROVAL_FIELDS) and set(WRITES) <= writers
    assert {name for name in writers if intent.writes(name, entries[name], {"previewToken": "x"})} == (
        writers - set(NO_STORED_CHANGE))
    with pytest.raises(ValueError, match="approval card"):
        classify("new_writer", "/api/v2/projects/{project_id}/new", {"risk": "write", "role": "member",
                                                                       "approval": False}, "post")


def test_a_read_only_run_is_offered_no_write_tool(session):  # noqa: F811
    from backend.assistant import intent

    app, _ = session
    runtime = app.state.assistant
    run = dict(intent=intent.READ_ONLY, admin=True, project=None, tool_area="projects")
    offered = {tool["name"] for tool in runtime.tools(run)}
    assert "list_projects" in offered and "create_project" not in offered and "exclude_photos" not in offered
    assert not any(runtime.withheld(dict(run, intent=intent.CHANGE), name) for name in runtime.entries)


def test_excluding_photos_shows_what_leaves_training_and_writes_nothing_before_approval(session):  # noqa: F811
    _, client = session
    project, before, _ = two_classes(session)
    defect = next(pid for pid, label in before.items() if label == "불량")
    rid, _ = start_journey(session, "불량 사진을 학습에서 빼 주십시오.", [
        ("list_photos", dict(project_id=project, limit=2)),
        ("exclude_photos", dict(project_id=project, body={"ids": [defect]})),
        ("final", {"text": "사진을 뺐습니다."}),
    ], project=project)
    card = wait(client, rid, "approval", "done", "failed")["events"][-1]
    assert card["type"] == "approval" and card["tool"] == "exclude_photos", card
    assert card["target"]["writeChange"]["lines"] == [
        "사진 1장을 학습과 평가에서 뺍니다.", "‘불량’ · 1장",
        "뺀 사진은 다음 학습과 평가에 쓰이지 않습니다. ‘제외한 사진’에서 되돌릴 수 있습니다."]
    assert "ids" not in card["target"]
    assert labels(client, project) == before
    respond(client, rid, "approval", card, approve=True)
    assert wait(client, rid, "done", "failed")["state"] == "done"
    assert defect not in labels(client, project)
    # Putting it back is a write as well, with its own card.
    rid, _ = start_journey(session, "뺀 사진을 되돌려 주십시오.", [
        ("restore_photos", dict(project_id=project, body={"ids": [defect]})),
        ("final", {"text": "되돌렸습니다."}),
    ], project=project)
    card = wait(client, rid, "approval", "done", "failed")["events"][-1]
    assert card["tool"] == "restore_photos" and card["target"]["writeChange"]["lines"][:2] == [
        "제외한 사진 1장을 프로젝트로 되돌립니다.", "‘불량’ · 1장"]
    assert defect not in labels(client, project)
    respond(client, rid, "approval", card, approve=False)
    assert wait(client, rid, "done", "failed")["state"] in ("done", "failed")
    assert defect not in labels(client, project)


@pytest.mark.parametrize("change", ["decline", "restore", "approve"])
def test_purge_uses_the_excluded_files_and_rechecks_them(session, change):  # noqa: F811
    _, client = session
    project, before, _ = two_classes(session)
    path = f"{API}/{project}/photos"
    ids = list(before)
    client.post(f"{path}/exclude", json={"ids": ids}).raise_for_status()
    assert not labels(client, project)
    excluded = {v["id"]: v["name"] for v in client.get(f"{path}/excluded").json()["items"]}
    rid, _ = start_journey(session, "제외한 사진 두 장을 영구 삭제해 주십시오.", [
        ("purge_excluded", dict(project_id=project, body={"ids": ids})),
        ("final", {"text": "마쳤습니다."}),
    ], project=project)
    card = wait(client, rid, "approval", "done", "failed")["events"][-1]
    assert card["tool"] == "purge_excluded" and card["recoverable"] is False
    assert card["projectPhotoCount"] == 0
    assert card["target"]["ids"] == ids and card["target"]["photoNames"] == excluded
    assert card["target"]["writeChange"]["lines"] == [
        "제외한 사진 2장의 파일과 기록을 영구 삭제합니다.", "‘불량’ · 1장", "‘양품’ · 1장",
        "삭제한 뒤에는 복구할 수 없습니다."]
    assert client.get(f"{path}/excluded").json()["total"] == 2
    if change == "restore":
        client.post(f"{path}/restore", json={"ids": ids[:1]}).raise_for_status()
    respond(client, rid, "approval", card, approve=change != "decline")
    end = wait(client, rid, "done", "failed")
    if change != "decline":
        assert end["state"] == ("failed" if change == "restore" else "done")
    expected = {"approve": [], "decline": ids, "restore": ids[1:]}[change]
    assert {v["id"] for v in client.get(f"{path}/excluded").json()["items"]} == set(expected)
    assert labels(client, project) == ({ids[0]: before[ids[0]]} if change == "restore" else {})


@pytest.mark.parametrize("change", ["decline", "replace", "approve"])
def test_snapshot_deletion_names_the_frozen_record_and_rechecks_it(session, change):  # noqa: F811
    _, client = session
    project, before, _ = two_classes(session)
    path = f"{API}/{project}/snapshots"
    saved = client.post(path, json={"name": "교대 전"}).json()
    assert saved["summary"]["total"] == 2
    rid, _ = start_journey(session, "교대 전 저장한 시점을 지워 주십시오.", [
        ("delete_snapshot", dict(project_id=project, snapshot_id=saved["id"])),
        ("final", {"text": "마쳤습니다."}),
    ], project=project)
    card = wait(client, rid, "approval", "done", "failed")["events"][-1]
    assert card["tool"] == "delete_snapshot" and card["recoverable"] is False
    assert card["target"]["snapshot_id"] == saved["id"]
    assert card["target"]["writeChange"]["lines"] == [
        "저장한 시점 ‘교대 전’을 지웁니다. 기록한 사진은 2장입니다.",
        "저장한 시점 기록만 지워지며 사진과 이름표는 그대로입니다. 지운 시점은 되돌릴 수 없습니다."]
    assert [item["id"] for item in client.get(path).json()["items"]] == [saved["id"]]
    if change == "replace":
        assert client.delete(f"{path}/{saved['id']}").status_code == 204
        saved = client.post(path, json={"name": "교대 전"}).json()
    respond(client, rid, "approval", card, approve=change != "decline")
    end = wait(client, rid, "done", "failed")
    if change != "decline":
        assert end["state"] == ("failed" if change == "replace" else "done")
    assert [item["id"] for item in client.get(path).json()["items"]] == (
        [] if change == "approve" else [saved["id"]])
    assert labels(client, project) == before


def test_simple_writes_show_their_values_on_the_card(session):  # noqa: F811
    _, client = session
    project, _, _ = two_classes(session)
    for message, call, expected in [
        ("이름표를 추가해 주십시오.", ("create_label", dict(project_id=project, body={"name": "찍힘"})),
         ["이름표 ‘찍힘’을 추가합니다.", "사진의 이름표는 바뀌지 않습니다."]),
        ("자료 시점을 저장해 주십시오.", ("create_snapshot", dict(project_id=project, body={"name": "1차"})),
         ["지금의 사진과 이름표로 자료 시점 ‘1차’를 저장합니다.", "사진과 이름표는 바뀌지 않습니다."]),
    ]:
        rid, _ = start_journey(session, message, [call, ("final", {"text": "끝났습니다."})], project=project)
        card = wait(client, rid, "approval", "done", "failed")["events"][-1]
        assert card["type"] == "approval" and card["target"]["writeChange"]["lines"] == expected, card
        respond(client, rid, "approval", card, approve=False)
    assert "찍힘" not in client.get(f"{API}/{project}").json().get("labels", [])
    rid, _ = start_journey(session, "새 검출 프로젝트를 만들어 주십시오.", [
        ("create_project", {"body": {"name": "새 검사", "task": "detection"}}),
        ("final", {"text": "만들었습니다."}),
    ])
    card = wait(client, rid, "approval", "done", "failed")["events"][-1]
    assert card["target"]["writeChange"]["lines"] == [
        "새 프로젝트 ‘새 검사’를 만듭니다.", "작업 종류 · 검출 (기본값과 다름)",
        "팀 전체 기본 역할 · 보기 전용 (기본값)",
        "개별 역할이 없는 사람은 사진과 결과를 확인하고 결정 기록과 보고서를 내려받습니다.",
        "방향 표시 · 사용 안 함 (기본값)", "놓친 불량 비율 목표 · 5% (기본값)", "재검 기준값 · 0.6 (기본값)",
    ], card


@pytest.mark.parametrize("request_text,role,direction", [
    ("방향 확인이라는 이름으로 검출 프로젝트를 만들어 주십시오.", "viewer", False),
    ("팀원과 함께 쓸 검출 프로젝트를 만들고 기본 역할을 팀원으로 바꾸지 마십시오. 방향 표시도 켜지 마십시오.",
     "viewer", False),
    ("검출 프로젝트를 만들고 팀 전체 기본 역할은 팀원으로 지정하고 방향 표시를 켜 주십시오.", "team", True),
], ids=["unrequested", "declined", "explicit"])
def test_create_uses_the_operators_words_and_saves_the_card(session, request_text, role, direction):  # noqa: F811
    _, client = session
    proposed = dict(name="방향 확인", task="detection", teamDefaultRole="team", directionEnabled=True,
                    normalLabel="먼저 제안한 이름표", variant="kinds", missRateTarget=.03,
                    targetReviewShare=.15, reviewThreshold=.91)
    rid, _ = start_journey(session, request_text, [
        ("create_project", {"body": proposed}), ("final", {"text": "마쳤습니다."}),
    ])
    card = wait(client, rid, "approval", "done", "failed")["events"][-1]
    assert card["type"] == "approval" and card["tool"] == "create_project"
    target = card["target"]
    assert target["teamDefaultRole"] == role and target["directionEnabled"] is direction
    assert not {"normalLabel", "variant", "missRateTarget", "targetReviewShare", "reviewThreshold"} & target.keys()
    lines = target["writeChange"]["lines"]
    assert ("팀 전체 기본 역할 · 팀원 (기본값과 다름)" if role == "team" else "팀 전체 기본 역할 · 보기 전용 (기본값)") in lines
    assert ("방향 표시 · 사용 (기본값과 다름)" if direction else "방향 표시 · 사용 안 함 (기본값)") in lines
    assert "놓친 불량 비율 목표 · 5% (기본값)" in lines and "재검 기준값 · 0.6 (기본값)" in lines
    respond(client, rid, "approval", card, approve=True)
    assert wait(client, rid, "done", "failed")["state"] == "done"
    found = [x for x in client.get(API).json()["items"] if x["name"] == proposed["name"]]
    assert len(found) == 1
    saved = client.get(f"{API}/{found[0]['id']}").json()
    assert saved["access"]["teamDefaultRole"] == role
    assert saved["directionEnabled"] is direction and saved["task"] == "detection"
    assert saved["normalLabel"] is None and saved["variant"] is None
    assert saved["missRateTarget"] == .05 and saved["reviewThreshold"] == .6


def test_project_options_require_the_specific_value_in_the_operators_own_words():
    from backend.api.v2.routes import CreateProjectBody
    from backend.assistant.project_creation import lines, prepare

    body = dict(name="기본 역할은 팀원으로 지정하고 방향 표시를 켜기", task="detection", teamDefaultRole="team",
                directionEnabled=True, variant="goodbad", normalLabel="양품 A", missRateTarget=.025,
                targetReviewShare=.15, reviewThreshold=.91)
    defaults = dict(name=body["name"], task="classification", teamDefaultRole="viewer", directionEnabled=False)
    for message in [
        f"‘{body['name']}’이라는 이름으로 프로젝트를 만들어 주십시오.",
        f"프로젝트 이름은 {body['name']} 입니다. 새로 만들어 주십시오.",
        "프로젝트를 만들어 주십시오. 방향 표시를 사용하면 여기에 화살표가 보입니다.",
        "프로젝트를 만들어 주십시오. 기본 역할을 팀원으로 지정한 적이 있습니다.",
        "프로젝트를 만들고 기본 역할은 검사자로 지정하십시오. 방향 표시 사용 여부는 나중에 정하겠습니다.",
        "프로젝트를 만들고 기본 역할은 팀원 대신 보기 전용으로 지정하십시오. 방향 표시를 사용하지 마십시오.",
        "프로젝트를 만들어 주십시오. 목표 미검률은 15%, 재검 기준값은 0.915로 지정하십시오.",
        "프로젝트를 만들어 주십시오. 팀원 한 명이 확인합니다. 양품 이름표는 양품 ABC로 설정하십시오.",
        "프로젝트를 만들어 주십시오. 기본 역할은 팀원으로 지정할 수 있습니까? 방향 표시를 켜면 어떻게 됩니까?",
        "Create a project. Do not enable direction display or set the default team role to team.",
    ]:
        assert prepare(body, [message]) == defaults
    assert prepare(body, ["새 프로젝트를 만들고 기본 역할은 팀원으로 지정하십시오.",
                          "기본 역할을 팀원으로 지정하지 마십시오."]) == defaults
    named = prepare(body, ["새 양품/불량 분류 프로젝트를 만들어 주십시오.",
                           "양품 이름표는 ‘양품 A’로 지정하십시오. 목표 미검률은 2.5%, "
                           "확인으로 보낼 양품 비율은 15%, 재검 기준값은 0.91로 지정하십시오."])
    assert named == dict(defaults, variant="goodbad", normalLabel="양품 A", missRateTarget=.025,
                         targetReviewShare=.15, reviewThreshold=.91)
    shown = lines(CreateProjectBody(**named))
    assert "검사 구분 · 양품/불량 분류 (기본값과 다름)" in shown
    assert "양품 이름표 · ‘양품 A’ (기본값과 다름)" in shown
    assert "놓친 불량 비율 목표 · 2.5% (기본값과 다름)" in shown
    assert "확인으로 보낼 양품 비율 · 15% (기본값과 다름)" in shown
    assert "재검 기준값 · 0.91 (기본값과 다름)" in shown
    for role, label in [("team", "팀원"), ("labeller", "라벨러"), ("inspector", "검사자")]:
        custom = prepare(dict(body, teamDefaultRole=role),
                         [f"검출 프로젝트를 만들고 팀 전체 기본 역할을 {label}로 지정하십시오."])
        assert custom == dict(defaults, task="detection", teamDefaultRole=role)


@pytest.mark.parametrize("answer,expected", [
    ("네", "viewer"), ("팀 전체 기본 역할은 검사자로 지정하십시오.", "inspector"),
], ids=["bare-yes", "named-role"])
def test_project_options_do_not_treat_the_providers_question_as_an_instruction(session, answer, expected):  # noqa: F811
    _, client = session
    rid, _ = start_journey(session, "분류 프로젝트를 만들어 주십시오.", [
        ("ask_user", {"text": "팀 전체 기본 역할은 검사자로 지정하고 방향 표시를 켜 주십시오. 동의하십니까?"}),
        ("create_project", {"body": {"name": "역할 확인", "teamDefaultRole": "inspector", "directionEnabled": True}}),
        ("final", {"text": "마쳤습니다."}),
    ])
    question = wait(client, rid, "question", "failed")["events"][-1]
    assert question["type"] == "question"
    respond(client, rid, "answer", question, answer=answer)
    card = wait(client, rid, "approval", "done", "failed")["events"][-1]
    assert card["type"] == "approval" and card["target"]["teamDefaultRole"] == expected
    assert card["target"]["directionEnabled"] is False
    respond(client, rid, "approval", card, approve=False)
    assert not [x for x in client.get(API).json()["items"] if x["name"] == "역할 확인"]
