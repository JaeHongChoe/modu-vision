"""Round two. Exercise real registry, inspection and decision transactions in temporary installations."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import errno
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from threading import Event

from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
import pytest

from backend import team_restore
from backend.api.v2 import decision_records, inspection, inspection_folders as folders, live_copies, store
from backend.api.v2.errors import ApiV2Error
from backend.assistant import label_preview, operation_preview
from backend.engine.shared_accounts import AccountError
from backend.tests.test_api_v2 import create
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import (  # noqa: F401
    REG, ROOTS, add_as_admin, allow, client_for, isolated, local, register, shared,
)
from backend.tests.test_crosscheck_paths import publish, returns, shade, stop, until
from backend.tests.test_crosscheck_verdict import (  # noqa: F401
    allow_exception, decide, goodbad, model_pass, passed, stand_in, stored_evaluation_pass,
)
from backend.tests.test_review_claude_allowed_folders_2026_12_22 import REPO, precheck, replace_folder
from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401


class Gap(AssertionError):
    """The defect a test reproduces. All of them were strict expected failures when this file was written (R1 to R18
    in docs/rebuild/crosscheck-allowed-folders-round2-2026-12-22.md)."""


def request_for(api):
    return Request(dict(type="http", app=api.app.core))


@pytest.mark.parametrize("operation", ["list", "register", "inspect_folder", "start_watch", "copy_inspection"])
def test_release_before_open(local, monkeypatch, operation):
    api, _, share = local
    root = allow(api, share)
    registration = None if operation == "register" else register(api, share)
    entered, resume = Event(), Event()
    opened = []
    original = folders.open_directory
    target = share / ("out" if operation == "copy_inspection" else "in")

    @contextmanager
    def paused(value, *args, **kwargs):
        if Path(value) == target:
            entered.set()
            assert resume.wait(30)
        with original(value, *args, **kwargs) as pair:
            if Path(value) == target:
                opened.append(os.path.samestat(os.fstat(pair[1]), target.stat()))
            yield pair

    def probe():
        if operation == "list":
            return api.get(REG).status_code
        if operation == "register":
            return api.post(REG, json=dict(name="검사", input=str(target))).status_code
        try:
            operation_preview._directories(request_for(api), operation, dict(folder="검사"))
        except HTTPException as exc:
            return exc.status_code
        return 200

    monkeypatch.setattr(folders, "open_directory", paused)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(probe)
        try:
            assert entered.wait(10)
            if registration and (refused := api.delete(registration)).status_code == 409:
                assert refused.json()["code"] == "folder_in_use"
                return
            result = api.delete(root)
            if result.status_code == 409:
                assert result.json()["code"] == "allowed_folder_in_use"
                return
            assert result.status_code == 204
        finally:
            resume.set()
        status = future.result()
    assert status in (200, 404, 409, 422)
    assert not api.get(REG).json()["roots"]
    if opened == [True]:
        raise Gap("opened the released folder before returning the response")
    assert not opened


def test_watch_cannot_switch_destinations_during_admission(local, monkeypatch):
    api, _, share = local
    allow(api, share)
    api.post(REG, json=dict(name="입력", input=str(share / "in"))).raise_for_status()
    output = register(api, share)
    replacement = share / "new"
    replacement.mkdir()
    _, base, project = goodbad(api.app.core, api, "출력 변경")
    stand_in(monkeypatch, model_pass)
    entered, resume = Event(), Event()
    original = folders.open_directory

    @contextmanager
    def pause_input(value, *args, **kwargs):
        if Path(value) == share / "in" and not entered.is_set():
            entered.set()
            assert resume.wait(30)
        with original(value, *args, **kwargs) as pair:
            yield pair

    monkeypatch.setattr(folders, "open_directory", pause_input)
    monkeypatch.setattr(inspection, "launch", lambda *args: None)
    with ThreadPoolExecutor(1) as pool:
        start = pool.submit(api.post, base + "/models/model/inspections/watch", json=dict(folder="입력", copyTo="검사"))
        try:
            assert entered.wait(10)
            changed = api.patch(output, json=dict(name="이전"))
            if changed.status_code == 409:
                assert changed.json()["code"] == "folder_in_use"
                return
            changed.raise_for_status()
            api.post(REG, json=dict(name="검사", input=str(share / "in"), output=str(replacement))).raise_for_status()
        finally:
            resume.set()
        reply = start.result()
    if reply.status_code == 202:
        job = inspection.ledger().get(reply.json()["id"])
        with inspection.connection(inspection.home(project) / job.id) as db:
            spec = json.loads(db.execute("select spec from run").fetchone()[0])
        assert spec["watchCopyInode"] == replacement.stat().st_ino != (share / "out").stat().st_ino
        raise Gap("watch accepted with the second destination")
    assert reply.status_code in (404, 409, 412, 422)


def test_second_service_cannot_enter_data_lock(local):
    _, data, _ = local
    script = """from backend.team_restore import data_lock
import sys
try:
    with data_lock(sys.argv[1]):
        sys.exit(2)
except ValueError:
    sys.exit(0)
"""
    with team_restore.data_lock(data):
        subprocess.run([sys.executable, "-c", script, str(data)], cwd=REPO, check=True, timeout=30)


def test_disabled_before_grant_commit(team, shared, monkeypatch):
    app, api = team
    app.state.accounts.create_user("second", PASSWORD, administrator=True)
    other = TestClient(app, base_url=ORIGIN)
    headers = login(api, "admin")
    second = login(other, "second")
    uid = api.get("/api/session/me").json()["id"]
    entered, resume = Event(), Event()
    original = folders.check_allowed_folder

    def pause(*args, **kwargs):
        entered.set()
        assert resume.wait(30)
        return original(*args, **kwargs)

    monkeypatch.setattr(folders, "check_allowed_folder", pause)
    body = dict(path=str(shared), password=PASSWORD, orderRevision=api.get(REG).json()["orderRevision"])
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(api.post, ROOTS, headers=headers, json=body)
        try:
            assert entered.wait(10)
            other.patch("/api/session/users/" + uid, headers=second, json=dict(disabled=True)).raise_for_status()
            assert api.get("/api/session/me").status_code == 401
        finally:
            resume.set()
        response = future.result()
    if response.status_code == 201:
        assert other.get(REG).json()["roots"] == [str(shared)]
        raise Gap("a disabled account granted access")
    assert response.status_code in (401, 403, 409)


def test_release_needs_the_session_only_and_a_grant_the_password(team, shared):
    """R4, decided on 2026-12-22: allowing a folder widens what the server may read and needs the password, releasing
    one narrows it and needs the confirmation on the screen only. The exception is a registration whose pass folder
    may still hold a withdrawn pass (test_released_folder_copies_2026_12_22)."""
    app, api = team
    app.state.accounts.create_user("second", PASSWORD, administrator=True)
    root = add_as_admin(api, login(api, "admin"), shared)
    other = TestClient(app, base_url=ORIGIN)
    headers = login(other, "second")
    assert other.delete(root, headers=headers).status_code == 204
    state = other.get(REG).json()
    assert not state["roots"]
    refused = other.post(ROOTS, headers=headers, json=dict(path=str(shared), orderRevision=state["orderRevision"]))
    assert refused.status_code == 403 and refused.json()["code"] == "reauthentication_required", refused.text
    with closing(sqlite3.connect(Path(app.state.team_data) / "inspection-folders.sqlite")) as db:
        assert db.execute("select actor from audit where event='remove_root'").fetchall() == [("second",)]


@pytest.fixture
def line(local, monkeypatch):
    api, _, share = local
    root = allow(api, share)
    registration = register(api, share)
    (share / "in" / "a.png").unlink()
    stand_in(monkeypatch, model_pass)
    monkeypatch.setattr(inspection, "load_watch_model", lambda *args: object())
    _, base, project = goodbad(api.app.core, api, "회수 시험")
    assert allow_exception(api, base).status_code == 200
    started = api.post(base + "/models/model/inspections/watch",
                       json=dict(folder="검사", copyTo="검사", quietSeconds=.1, publication="rename"))
    assert started.status_code == 202, started.text
    run = base + "/inspections/" + started.json()["id"]
    try:
        yield api, project, run, share, root, registration
    finally:
        if inspection._workers:
            stop(api, run)


def deliver(share):
    publish(share / "in" / "part.png", shade(200))
    folder = share / "out" / "합격"
    until(lambda: len(list(folder.glob("*.png"))) == 1)
    return next(folder.glob("*.png"))


@pytest.fixture
def sorted_pass(line):
    api, project, run, share, root, registration = line
    copy = deliver(share)
    stop(api, run)
    assert passed(api, run) == 1
    with inspection.connection(inspection.home(project) / run.split("/")[-1]) as db:
        assert tuple(db.execute("select copied,copiedLabel,copiedName from snapshots").fetchone()) == (1, "합격", copy.name)
    return api, project, run, share, root, registration, copy


def reject(api, run, project):
    reply = decide(api, run, api.get(run).json(), 1, "NG", 0, override=True)
    assert reply.status_code == 200, reply.text
    assert passed(api, run) == 0
    live_copies.settle(project, retry=True, wait=None)


def status_of_copy(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        row, = db.execute("select state,detail from mes.live_copy_returns").fetchall()
    return tuple(row)


@pytest.mark.usefixtures("opened_release")
def test_double_rename_without_reuse(sorted_pass):
    api, project, run, _, _, registration, copy = sorted_pass
    for name in ("중간", "마지막"):
        api.patch(registration, json=dict(name=name)).raise_for_status()
    reject(api, run, project)
    assert not copy.exists() and (copy.parents[1] / "불합격" / copy.name).exists()   # adjusted: a reject is in 불합격


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("how", ["current", "former", "reregister"])
def test_reused_name(sorted_pass, how):
    api, project, run, share, root, registration, copy = sorted_pass
    if how == "reregister":
        assert api.delete(registration).status_code == 204
        assert api.delete(root).status_code == 204
        allow(api, share)
    else:
        api.patch(registration, json=dict(name="보관")).raise_for_status()
    dest = share / "other"
    (dest / "합격").mkdir(parents=True)
    added = api.post(REG, json=dict(name="검사", input=str(share / "in"), output=str(dest)))
    added.raise_for_status()
    if how == "former":
        api.patch(REG + "/" + added.json()["id"], json=dict(name="변경")).raise_for_status()
    reject(api, run, project)
    if copy.exists() and status_of_copy(project) == ("missing", "not_in_pass_folder"):
        assert not list(dest.rglob("*.png"))
        raise Gap("the watch copy remains in the first folder")
    # A registration that was released is said to be released: the server may not take the copy out, a person has to.
    left = "released" if how == "reregister" else "waiting"
    assert not copy.exists() or live_copies.issues(project)[left] == 1


@pytest.mark.usefixtures("opened_release")
def test_reconnected_share_with_empty_pass_subfolder(sorted_pass):
    api, project, run, share, _, _, copy = sorted_pass
    away, back = replace_folder(share / "out")
    (share / "out" / "합격").mkdir()
    reject(api, run, project)
    assert (away / "합격" / copy.name).exists()
    back()
    live_copies.settle(project, retry=True, wait=None)
    if copy.exists() and status_of_copy(project) == ("missing", "not_in_pass_folder"):
        raise Gap("no retry after the original share came back")
    assert not copy.exists()


@pytest.mark.usefixtures("opened_release")
def test_unavailable_is_not_acknowledgeable(sorted_pass):
    api, project, run, share, _, _, copy = sorted_pass
    away, back = replace_folder(share / "out")
    reject(api, run, project)
    assert (away / "합격" / copy.name).exists()
    issues = live_copies.issues(project)
    if issues["missing"] == 1:
        with decision_records.connection(store.v2_dir(project)) as db:
            db.execute("begin immediate")
            live_copies.acknowledge(db, [(run.split("/")[-1], 1)], "현장 확인", "test")
        assert live_copies.issues(project) is None
        raise Gap("an unreachable copy was acknowledged as gone")
    assert issues["waiting"] == 1
    back()
    live_copies.settle(project, retry=True, wait=None)
    assert not copy.exists()


@pytest.mark.usefixtures("opened_release")
def test_moved_means_the_pass_entry_is_gone(sorted_pass):
    api, project, run, share, _, _, copy = sorted_pass
    review = share / "out" / "재검"
    review.mkdir()
    os.link(copy, review / copy.name)
    reject(api, run, project)
    if copy.exists() and status_of_copy(project)[0] == "moved":
        assert live_copies.issues(project) is None
        raise Gap("rename returned success but the pass entry remains")
    assert not copy.exists() or live_copies.issues(project)["waiting"] == 1


@pytest.mark.usefixtures("opened_release")
def test_symlink_is_not_proof_of_a_move(sorted_pass, tmp_path):
    api, project, run, share, _, _, copy = sorted_pass
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / copy.name).write_bytes(shade(42))
    (share / "out" / "재검").symlink_to(outside, target_is_directory=True)
    copy.unlink()
    reject(api, run, project)
    if status_of_copy(project) == ("moved", "already_in_review_folder"):
        assert live_copies.issues(project) is None
        raise Gap("unrelated file outside the list hid a missing pass")
    assert live_copies.issues(project) is not None


@pytest.mark.usefixtures("opened_release")
def test_full_output_retries_and_blocks_release_during_move(sorted_pass, monkeypatch):
    api, project, run, _, _, registration, copy = sorted_pass
    original = live_copies._rename
    blocked = []

    def full(src, src_dir_fd, dst, dst_dir_fd, file=None):
        if src == copy.name:
            blocked.append(api.delete(registration).status_code)
            raise OSError(errno.ENOSPC, "full")
        return original(src, src_dir_fd, dst, dst_dir_fd, file)

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_rename", full)
        reject(api, run, project)
        assert copy.exists() and live_copies.issues(project)["waiting"] == 1
    assert blocked and set(blocked) == {409}
    live_copies.settle(project, retry=True, wait=None)
    assert not copy.exists() and status_of_copy(project)[0] == "moved"


@pytest.mark.usefixtures("opened_release")
def test_full_receipt_then_reject_and_resume(line, monkeypatch):
    api, project, run, share, _, _ = line
    failed = Event()

    def full(*args):
        failed.set()
        raise sqlite3.OperationalError("database or disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "copied", full)
        copy = deliver(share)
        assert failed.wait(10)
        until(lambda: not inspection._workers)
    assert api.get(run).json()["state"] in ("failed", "interrupted")
    reject(api, run, project)
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: (share / "out" / "불합격" / copy.name).exists())
    stop(api, run)
    live_copies.settle(project, retry=True, wait=None)
    if copy.exists() and not returns(project):
        assert live_copies.issues(project) is None
        raise Gap("the same rejected photo is also in the pass folder")
    assert not copy.exists()


@pytest.mark.parametrize("layout", ["same-path", "no-binding-or-projects"])
def test_explicit_migrate_of_raw_copy(tmp_path, layout):
    data, share = tmp_path / "data", tmp_path / "share"
    (data / "projects").mkdir(parents=True)
    (share / "in").mkdir(parents=True)
    if layout == "same-path":
        (data / team_restore.BINDING).write_text(json.dumps(dict(root=str(data))))
    with client_for(data) as api:
        root = allow(api, share)
    if layout == "same-path":
        raw = shutil.copytree(data, tmp_path / "copy")
    else:
        # Only the registry was brought over. Neither a location record nor a project names the source.
        raw = tmp_path / "copy"
        (raw / "projects").mkdir(parents=True)
        shutil.copytree(data / "accounts", raw / "accounts")
        shutil.copy2(data / "inspection-folders.sqlite", raw)
    with client_for(data) as api:
        assert api.delete(root).status_code == 204
    if layout == "same-path":
        data.rename(tmp_path / "old")
        raw.rename(data)
        raw = data
    assert team_restore.old_root(raw) == str(raw)
    subprocess.run([sys.executable, "-m", "backend.team_restore", "migrate", str(raw)], cwd=REPO, check=True)
    with client_for(raw) as api:
        state = api.get(REG).json()
        if state["roots"] == [str(share)]:
            register_input = api.post(REG, json=dict(name="복사본", input=str(share / "in")))
            assert register_input.status_code == 201
            raise Gap("the permission in the raw copy was accepted without reapproval")
        assert state["allowedFolders"][0]["pending"]


def test_signed_in_refusal_retention(team):
    app, api = team
    with pytest.raises(AccountError, match="unavailable"):
        app.state.accounts.create_user(folders.ANONYMOUS, PASSWORD)
    # An account of an earlier version can have the name already.
    app.state.accounts.create_user("earlier", PASSWORD)
    with closing(sqlite3.connect(app.state.accounts.path)) as db, db:
        db.execute("update users set username=? where username='earlier'", (folders.ANONYMOUS,))
    headers = login(api, folders.ANONYMOUS)
    assert api.delete(ROOTS + "/first", headers=headers).status_code == 403
    stranger = TestClient(app, base_url=ORIGIN)
    assert stranger.delete(ROOTS + "/other").status_code == 401
    with closing(sqlite3.connect(Path(app.state.team_data) / "inspection-folders.sqlite")) as db:
        first, other = db.execute("select * from audit where event='refused' order by rowid").fetchall()
        assert json.loads(first[-1])["path"].endswith("/first")
        db.executemany("insert into audit values(?,?,?,?,?,?)", [other] * 999)
        db.commit()
        folders._strangers.clear()  # a minute later: this one is recorded, and the cap is applied
        assert stranger.delete(ROOTS + "/other").status_code == 401
        if not db.execute("select 1 from audit where current=?", (first[-1],)).fetchone():
            assert first[1] == other[1]
            raise Gap("the signed-in refusal expired in the anonymous bucket")


def test_migration_audit_is_bounded(local, monkeypatch):
    api, data, share = local
    legacy = data / "legacy.json"
    name = "가" * 50_000
    legacy.write_text(json.dumps({"input": {name: str(share)}}))
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(legacy))
    with folders.registry(request_for(api)) as db:
        row = db.execute("select current from audit where event='migrate'").fetchone()
    if row and json.loads(row[0]).get("name") == name:
        assert len(row[0]) > 100_000
        raise Gap("legacy name recorded verbatim")


def test_upgrade_control_character(local, monkeypatch, tmp_path):
    api, data, share = local
    value = str(share / "a\tb")
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", value)
    with pytest.raises(ValueError, match="MODU_INSPECTION_ROOTS"):
        folders.validate_startup(api.app.core)
    result = precheck(data, tmp_path, roots=value, service=False)
    if result.returncode == 0:
        raise Gap("precheck did not flag the setting")
    assert "MODU_INSPECTION_ROOTS" in result.stderr


# Keep every mount in a private, temporary user and mount namespace.
MOUNT_TEST = """
from pathlib import Path
import sys
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import REG, PROJECTS, client_for, allow, create
base, case = Path(sys.argv[1]), sys.argv[2]
share = base / "share"
with client_for(base / "data") as api:
    allow(api, share)
    folder = share / "in"
    if case == "direct":
        folder = folder / "alias"
    reply = api.post(REG, json=dict(name="검사", input=str(folder)))
    if reply.status_code == 422:
        print("REFUSED")
    else:
        assert reply.status_code == 201, reply.status_code
        preview = api.post(f"{PROJECTS}/{create(api)}/label-imports/folder",
                           json=dict(folder="검사", format="folders", reviewed=False))
        if preview.status_code == 422:
            print("REFUSED")
        else:
            assert preview.status_code == 200, preview.text
            print("COUNT", preview.json()["preview"]["photos"])
"""


@pytest.mark.parametrize("case", ["direct", "nested"])
def test_product_data_is_not_label_input(tmp_path, case):
    if shutil.which("unshare") is None or subprocess.run(["unshare", "-Urm", "true"], capture_output=True).returncode:
        pytest.skip("needs an unprivileged mount namespace")
    base = tmp_path / "base"
    private = base / "data" / "projects" / "internal"
    private.mkdir(parents=True)
    (private / "internal.png").write_bytes(shade(15))
    inbox = base / "share" / "in"
    (inbox / "alias").mkdir(parents=True)
    source = private if case == "direct" else private.parent
    command = ['unshare', '-Urm', 'bash', '-c',
               'mount --bind "$1" "$2" && exec "$3" -c "$4" "$5" "$6"', 'bash',
               str(source), str(inbox / "alias"), sys.executable, MOUNT_TEST, str(base), case]
    result = subprocess.run(command, cwd=REPO, capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, result.stderr[-1500:]
    if "COUNT 1" in result.stdout.splitlines():
        raise Gap("the only photo came from protected project storage")
    assert "REFUSED" in result.stdout.splitlines() or "COUNT 0" in result.stdout.splitlines()


def test_one_watch_per_input_path(local, monkeypatch):
    api, _, share = local
    allow(api, share)
    register(api, share)
    _, base, _ = goodbad(api.app.core, api, "중복 접수")
    stand_in(monkeypatch, model_pass)
    route = base + "/models/model/inspections/watch"
    entered, resume = Event(), Event()
    original = inspection.start

    def pause_first(*args, **kwargs):
        if not entered.is_set():
            entered.set()
            assert resume.wait(30)
        return original(*args, **kwargs)

    monkeypatch.setattr(inspection, "start", pause_first)
    monkeypatch.setattr(inspection, "launch", lambda *args: None)
    with ThreadPoolExecutor(1) as pool:
        start = pool.submit(api.post, route, json=dict(folder="검사"))
        try:
            assert entered.wait(10)
            replace_folder(share / "in")
            second = api.post(route, json=dict(folder="검사"))
        finally:
            resume.set()
        first = start.result()
    if first.status_code == second.status_code == 202:
        ids = {first.json()["id"], second.json()["id"]}
        jobs = [json.loads(job["spec_json"]) for job in inspection.ledger().active("inspection") if job["id"] in ids]
        assert [job["folder"] for job in jobs] == ["검사", "검사"]
        assert jobs[0]["watchFolderIdentity"] != jobs[1]["watchFolderIdentity"]
        raise Gap("two accepted watches on one path")
    assert sorted([first.status_code, second.status_code]) == [202, 409]


def test_retention_holds_destination(local, monkeypatch):
    from backend.api.v2 import inspection_retention

    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    entered, resume = Event(), Event()
    app = api.app.core
    original = inspection_retention.sweep

    def paused(*args, **kwargs):
        entered.set()
        assert resume.wait(30)
        return original(*args, **kwargs)

    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "1")
    monkeypatch.setattr(inspection_retention, "sweep", paused)
    inspection_retention.start(app)
    thread = app.state.inspection_threads[-1]
    try:
        assert entered.wait(10)
        assert api.delete(registration).status_code == 409
    finally:
        app.state.inspection_shutdown.set()
        resume.set()
        thread.join(10)
    assert not thread.is_alive()
    assert api.delete(registration).status_code == 204


@pytest.mark.parametrize("level", ["root", "middle", "leaf"])
def test_symlink_after_registration(local, level):
    api, data, share = local
    allow(api, share)
    target = share / "in" / "leaf"
    target.mkdir()
    api.post(REG, json=dict(name="검사", input=str(target))).raise_for_status()
    path = {"root": share, "middle": share / "in", "leaf": target}[level]
    path.rename(path.with_name("saved"))
    path.symlink_to(data / "projects", target_is_directory=True)
    with pytest.raises(ApiV2Error) as error:
        with folders.registered(request_for(api), "input", "검사"):
            pytest.fail("followed a directory link")
    assert error.value.code == "folder_symlink"


def test_assistant_approval_cannot_be_reused_for_another_registration(local):
    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    pid = create(api)
    revision = label_preview.check_label_folder(api.app.core, None, pid, "검사")
    assert api.delete(registration).status_code == 204
    register(api, share)
    with operation_preview.guard_folders("import_labels_folder", {"inputRevision": revision}):
        with pytest.raises(ApiV2Error) as error:
            with folders.registered(request_for(api), "input", "검사"):
                pytest.fail("used approval for another registration")
    assert error.value.status == 412


@pytest.mark.usefixtures("opened_release")
def test_restart_after_publish_before_recheck(tmp_path, monkeypatch):
    data, share = tmp_path / "data", tmp_path / "share"
    for directory in (data / "projects", share / "in", share / "out"):
        directory.mkdir(parents=True)
    stand_in(monkeypatch, model_pass)
    monkeypatch.setattr(inspection, "load_watch_model", lambda *args: object())
    with client_for(data) as api:
        allow(api, share)
        register(api, share)
        _, base, project = goodbad(api.app.core, api, "재시작 시험")
        assert allow_exception(api, base).status_code == 200
        started = api.post(base + "/models/model/inspections/watch",
                           json=dict(folder="검사", copyTo="검사", quietSeconds=.1, publication="rename"))
        assert started.status_code == 202
        run = base + "/inspections/" + started.json()["id"]
        confirm, take_back = live_copies.StagedCopy.confirm, live_copies.take_back
        rejected, published, cut = [], [], Event()

        def reject_after_publish(staged):
            # A rejection before the publication stops it (round 3, T1), so this one arrives right after it.
            published.extend((share / "out" / "합격").glob("*.png"))
            rejected.append(decide(api, run, api.get(run).json(), 1, "NG", 0, override=True).status_code)
            confirm(staged)

        def fail_recheck(project, db, root, pid, reason, *args, **kwargs):
            if reason == "changed_before_copy":
                cut.set()
                raise sqlite3.OperationalError("database or disk is full")
            return take_back(project, db, root, pid, reason, *args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(live_copies.StagedCopy, "confirm", reject_after_publish)
            patch.setattr(live_copies, "take_back", fail_recheck)
            publish(share / "in" / "part.png", shade(200))
            assert cut.wait(30)
            until(lambda: not inspection._workers)
        assert rejected == [200]
        copy, = published
    with client_for(data) as api:
        try:
            api.post(run + "/watch/resume").raise_for_status()
            publish(share / "in" / "ng.png", shade(20))
            until(lambda: len(list((share / "out" / "불합격").glob("*.png"))) >= 1)
            assert passed(api, run) == 0
            photos = api.get(run + "/photos").json()["items"]
            assert next(row for row in photos if row["name"] == "part.png")["decision"] == "NG"
            live_copies.settle(project, retry=True, wait=None)
            if copy.exists() and not returns(project):
                assert live_copies.issues(project) is None
                raise Gap("the resumed watch skips a published pass that was never rechecked")
            assert not copy.exists()
        finally:
            stop(api, run)


def _watch_on_two_devices(base):
    data, share = base / "data", base / "share"
    out = share / "out"
    for directory in (data / "projects", share / "in", out):
        directory.mkdir(parents=True)

    def mount():
        subprocess.run(["mount", "-t", "tmpfs", "-o", "size=512m", "tmpfs", str(out)], check=True)
        return out.stat()

    first = mount()
    with pytest.MonkeyPatch.context() as patch, client_for(data) as api:
        stand_in(patch, model_pass)
        patch.setattr(inspection, "load_watch_model", lambda *args: object())
        allow(api, share)
        register(api, share)
        _, base_url, project = goodbad(api.app.core, api, "출력 연결")
        started = api.post(base_url + "/models/model/inspections/watch",
                           json=dict(folder="검사", copyTo="검사", quietSeconds=.1, publication="rename"))
        assert started.status_code == 202
        run = base_url + "/inspections/" + started.json()["id"]
        try:
            publish(share / "in" / "ng1.png", shade(10))
            until(lambda: len(list(out.rglob("*.png"))) == 1)
            second = mount()
            assert first.st_dev != second.st_dev and first.st_ino == second.st_ino
            assert not list(out.iterdir())
            publish(share / "in" / "ng2.png", shade(20))
            until(lambda: list(out.rglob("*.png")) or api.get(run).json()["state"] in ("failed", "interrupted"))
            if list(out.rglob("*.png")):
                root = inspection.home(project) / started.json()["id"]

                def saved():
                    with inspection.connection(root) as db:
                        return db.execute("select sum(copied) from snapshots").fetchone()[0] == 2

                until(saved)
                print("COPIED TO SECOND DEVICE")
            else:
                print("WATCH STOPPED")
        finally:
            stop(api, run)


def test_watch_output_changed_to_another_device(tmp_path):
    if shutil.which("unshare") is None or subprocess.run(["unshare", "-Urm", "true"], capture_output=True).returncode:
        pytest.skip("needs an unprivileged mount namespace")
    script = f"from backend.tests.{Path(__file__).stem} import _watch_on_two_devices, Path, sys; " \
             "_watch_on_two_devices(Path(sys.argv[1]))"
    result = subprocess.run(["unshare", "-Urm", sys.executable, "-c", script, str(tmp_path)],
                            cwd=REPO, capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, result.stderr[-1500:]
    if "COPIED TO SECOND DEVICE" in result.stdout.splitlines():
        raise Gap("output on the replacement volume was reported copied")
    assert "WATCH STOPPED" in result.stdout.splitlines()
