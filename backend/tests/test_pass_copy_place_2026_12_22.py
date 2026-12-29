"""The rules behind the fixes of the second cross-check of the allowed folders: a pass copy is written down before it
appears in the pass folder, and a withdrawn one is looked for in the folder it was put in and nowhere else."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from threading import Event

from fastapi.testclient import TestClient
import pytest

from backend.api.v2 import carried, decision_records, inspection, inspection_folders as folders, live_copies, store
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import (  # noqa: F401  (fixtures)
    REG, ROOTS, allow, client_for, isolated, local, register, shared,
)
from backend.tests.test_crosscheck_allowed_folders_round2_2026_12_22 import (  # noqa: F401  (fixture)
    deliver, line, reject, sorted_pass, status_of_copy,
)
from backend.tests.test_crosscheck_paths import decide, returns, shade, stop, until
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_review_claude_allowed_folders_2026_12_22 import REPO, replace_folder
from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401  (fixture)


@pytest.fixture(autouse=True)
def no_round_by_itself(isolated, monkeypatch):  # noqa: F811
    """The loop that looks at interrupted copies must not come between a stop and the look at what it left; a test that
    needs a round makes one."""
    monkeypatch.setattr(carried, "RETRY_SECONDS", 3600)


def receipt(project, run):
    with inspection.connection(inspection.home(project) / run.split("/")[-1]) as db:
        live_copies.run_columns(db)
        return tuple(db.execute("select copied,copiedLabel,copiedStage from snapshots").fetchone() or (0, None, None))


def alerts(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        return [body for text, in db.execute("select body from mes.outbox")
                if (body := json.loads(text)).get("type") == "pass_copy_missing"]


def listen(project):
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.hook(url,secret) values('http://127.0.0.1:9/hook','s')")


# ------------------------------------------------------------------ the plan and the receipt

def stop_at_publication(share, monkeypatch, meanwhile=None):
    """The watch stops right before the staged pass is renamed into the pass folder, as a power cut leaves it."""
    replace, cut = live_copies._rename, Event()

    def cut_off(source, src_dir_fd, target, dst_dir_fd, file=None):
        if str(source).startswith(".") and target.endswith("part.png"):
            if meanwhile:
                meanwhile()
            cut.set()
            raise KeyboardInterrupt
        return replace(source, src_dir_fd, target, dst_dir_fd, file)

    def unable(*args, **kwargs):
        raise sqlite3.OperationalError("the service is gone")

    monkeypatch.setattr(live_copies, "_rename", cut_off)
    monkeypatch.setattr(live_copies, "never_published", unable)
    (share / "in" / "part.png").write_bytes(shade(200))
    assert cut.wait(30)
    until(lambda: not inspection._workers)


def staged(share):
    return [path.name for path in (share / "out").iterdir() if path.name.startswith(".")]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("verdict", ["OK", "NG"])
def test_a_stop_before_publication_leaves_a_plan_that_the_resumed_watch_settles(line, monkeypatch, verdict):  # noqa: F811
    api, project, run, share, _, _ = line
    with monkeypatch.context() as patch:
        stop_at_publication(share, patch)
    done, label, stage = receipt(project, run)
    assert (done, label) == (0, "합격") and staged(share) == [stage]
    if verdict == "NG":
        reject(api, run, project)
        # The staged copy can never be published now, and nothing is reported as missing.
        assert staged(share) == [] and returns(project) == [] and live_copies.issues(project) is None
        assert receipt(project, run) == (0, None, None)
    api.post(run + "/watch/resume").raise_for_status()
    folder = share / "out" / ("합격" if verdict == "OK" else "불합격")
    until(lambda: receipt(project, run)[0] == 1)
    assert len(list(folder.glob("*.png"))) == 1 and staged(share) == []
    assert verdict == "OK" or not list((share / "out" / "합격").glob("*.png"))


@pytest.mark.usefixtures("opened_release")
def test_a_pass_taken_back_right_before_publication_never_reaches_the_pass_folder(line, monkeypatch):  # noqa: F811
    api, project, run, share, _, _ = line
    seen, planned, plan, begin = [], [], live_copies.plan, live_copies._begin

    def plan_first(*args, **kwargs):
        plan(*args, **kwargs)
        planned.append(1)

    def rejected_first(*args):
        # The plan is stored and the file staged. From here to the rename the ledger is held (AC1): a decision that comes
        # later waits for the rename, and the file leaves again. Until 2026-12-23 this test rejected inside the rename.
        if planned and not seen:
            seen.append(1)
            reject(api, run, project)
        return begin(*args)

    # An automatic pass is published under the project lock; this one was decided by a person, and is not.
    monkeypatch.setattr(inspection.store, "project_lock", lambda *args, **kwargs: folders.nullcontext())
    monkeypatch.setattr(live_copies, "plan", plan_first)
    monkeypatch.setattr(live_copies, "_begin", rejected_first)
    (share / "in" / "part.png").write_bytes(shade(200))
    until(lambda: receipt(project, run)[0] == 1)
    assert seen and not list((share / "out" / "합격").glob("*.png")) and staged(share) == []
    assert len(list((share / "out" / "불합격").glob("*.png"))) == 1
    assert returns(project) == [] and live_copies.issues(project) is None


@pytest.mark.usefixtures("opened_release")
def test_a_published_copy_without_a_receipt_is_not_published_twice(line, monkeypatch):  # noqa: F811
    api, project, run, share, _, _ = line
    listen(project)

    def full(*args):
        raise sqlite3.OperationalError("database or disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "copied", full)
        copy = deliver(share)
        until(lambda: not inspection._workers)
    copy.unlink()  # the next process takes it before the watch goes on
    api.post(run + "/watch/resume").raise_for_status()
    until(lambda: receipt(project, run)[0] == 1)
    stop(api, run)
    assert not copy.exists()  # a second copy would hide that the first one is gone
    reject(api, run, project)
    assert status_of_copy(project) == ("missing", "not_in_pass_folder") and len(alerts(project)) == 1


# ------------------------------------------------------------------ the folder the copy was put in

@pytest.mark.usefixtures("opened_release")
def test_another_folder_in_its_place_is_reported_once_and_cannot_be_recorded_as_dealt_with(sorted_pass):  # noqa: F811
    api, project, run, share, _, registration, copy = sorted_pass
    listen(project)
    base = run.rsplit("/inspections", 1)[0]
    away, back = replace_folder(share / "out")
    reject(api, run, project)
    live_copies.settle(project, retry=True, wait=None)
    shown = api.get(base + "/operations-status").json()["passCopyIssues"]
    assert (shown["waiting"], shown["folderChanged"], shown["missing"]) == (1, 1, 0), shown
    assert shown["items"][0]["state"] == "waiting" and shown["items"][0]["folderChanged"]
    alert, = alerts(project)
    assert alert["folderChanged"] and alert["file"] == copy.name and str(share) not in json.dumps(alert, ensure_ascii=False)
    refused = api.post(base + "/operations-status/pass-copies/acknowledge", json=dict(
        items=[dict(run=run.split("/")[-1], photoId=1)], note="현장에서 확인했습니다.", removed=True))
    assert refused.status_code == 409 and refused.json()["code"] == "pass_copy_changed", refused.text
    assert api.delete(registration).json()["code"] == "withdrawn_copies_remain"
    # The original is back, and the copy was taken from it in the meantime: now it is known to be gone.
    (away / "합격" / copy.name).unlink()
    back()
    live_copies.settle(project, retry=True, wait=None)
    assert status_of_copy(project) == ("missing", "not_in_pass_folder") and len(alerts(project)) == 2


@pytest.mark.usefixtures("opened_release")
def test_a_copy_found_in_another_folder_is_taken_out_and_the_original_still_looked_for(sorted_pass):  # noqa: F811
    api, project, run, share, _, _, copy = sorted_pass
    away, back = replace_folder(share / "out")
    (share / "out" / "합격").mkdir()
    shutil.copy2(away / "합격" / copy.name, copy)  # a restored copy of the share
    reject(api, run, project)
    assert not copy.exists() and live_copies.issues(project)["folderChanged"] == 1
    back()
    live_copies.settle(project, retry=True, wait=None)
    assert not copy.exists() and status_of_copy(project) == ("moved", None)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("recorded", [True, False])
@pytest.mark.parametrize("there", [True, False])
def test_a_share_connected_again_is_known_by_both_of_its_folders(sorted_pass, recorded, there):  # noqa: F811
    """The device number of a network share changes with every connection. The output's inode alone says nothing, and
    neither do other copies of the inspection: a duplicate of the share has them all. The pass folder's agrees too."""
    api, project, run, share, _, _, copy = sorted_pass
    output = share / "out"
    root = inspection.home(project) / run.split("/")[-1]
    place = f"1:{output.stat().st_ino}", f"1:{copy.parent.stat().st_ino}" if recorded else None
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.copy_files set output=?,inside=?", place)
    with inspection.connection(root) as db:
        db.execute("update snapshots set copiedOutput=?,copiedInside=?", place)
        (output / "불합격").mkdir()
        (output / "불합격" / "other.png").write_bytes(b"x")
        db.execute("insert into snapshots(pid,copied,copiedLabel,copiedName) values(99,1,'불합격','other.png')")
    if not there:
        copy.unlink()
    reject(api, run, project)
    assert not copy.exists()
    assert status_of_copy(project) == (("failed", "output_unconfirmed") if not recorded else
                                       ("moved", None) if there else ("missing", "not_in_pass_folder"))


@pytest.mark.usefixtures("opened_release")
def test_a_registration_that_took_the_name_is_not_opened(sorted_pass):  # noqa: F811
    """The registry was replaced and has no history: the name is all that is left, and it is not enough."""
    api, project, run, share, _, _, copy = sorted_pass
    away, _ = replace_folder(share / "out")
    (share / "out" / "합격").mkdir()
    copy.write_bytes(b"another inspection's file")
    with closing(sqlite3.connect(Path(api.app.core.state.project_dir).parent / "inspection-folders.sqlite")) as db, db:
        db.execute("update folders set id='another'")
        db.execute("delete from audit")
    reject(api, run, project)
    assert copy.read_bytes() == b"another inspection's file" and (away / "합격" / copy.name).exists()
    assert status_of_copy(project) == ("failed", "output_changed")


# ------------------------------------------------------------------ a move that takes longer than its request

@pytest.fixture
def slow_drive(monkeypatch):
    """The drive takes the rename at once and does not finish the flush after it until it is told to."""
    reached, go, flush = Event(), Event(), live_copies._flush

    def slow(*directories):
        reached.set()
        assert go.wait(60)
        flush(*directories)

    monkeypatch.setattr(live_copies, "_flush", slow)
    yield reached, go
    go.set()


def shown(api, run):
    return api.get(run.rsplit("/inspections", 1)[0] + "/operations-status").json()["passCopyIssues"]


@pytest.mark.usefixtures("opened_release")
def test_a_move_that_outlasts_its_request_is_shown_as_waiting_until_it_is_on_record(sorted_pass, slow_drive):  # noqa: F811
    """The request answers after REQUEST_SECONDS. The part is a reject from then on, its copy has left the pass
    folder, and nothing says that the copy is dealt with before the drive has the move."""
    api, project, run, _, _, _, copy = sorted_pass
    reached, go = slow_drive
    began = folders.time.monotonic()
    reply = decide(api, run, api.get(run).json(), 1, "NG", 0, override=True)
    assert reply.status_code == 200, reply.text
    assert folders.time.monotonic() - began < 10
    assert reached.wait(10) and not copy.exists()
    assert api.get(run).json()["counts"].get("OK", 0) == 0
    assert status_of_copy(project)[0] == "pending"
    issues = shown(api, run)
    assert (issues["waiting"], issues["moved"], issues["items"][0]["state"]) == (1, 0, "waiting"), issues
    go.set()
    until(lambda: status_of_copy(project) == ("moved", None))
    assert not copy.exists() and shown(api, run) is None


@pytest.mark.usefixtures("opened_release")
def test_a_retry_while_the_earlier_move_is_still_ending_does_not_finish_it(sorted_pass, slow_drive, monkeypatch):  # noqa: F811
    api, project, run, share, _, _, copy = sorted_pass
    reached, go = slow_drive
    limit = live_copies.MOVE_SECONDS
    monkeypatch.setattr(live_copies, "MOVE_SECONDS", .3)
    reject(api, run, project)
    assert reached.wait(10) and not copy.exists()
    until(lambda: status_of_copy(project) == ("failed", "timeout"))
    live_copies.settle(project, retry=True, wait=None)  # finds the file in the reject folder, but the move has not ended
    assert status_of_copy(project) == ("failed", "timeout") and shown(api, run)["waiting"] == 1
    go.set()
    until(lambda: not any(thread.is_alive() for thread in live_copies._stuck.values()))
    # The short limit is for the drive that does not end the move. One that does may take longer on a busy machine.
    monkeypatch.setattr(live_copies, "MOVE_SECONDS", limit)
    live_copies.settle(project, retry=True, wait=None)
    assert status_of_copy(project) == ("moved", "already_there") and shown(api, run) is None
    assert not copy.exists() and len(list((share / "out" / "불합격").glob("*.png"))) == 1


# ------------------------------------------------------------------ a look at a folder and a release

def test_a_release_waits_for_a_look_that_ends(local, monkeypatch):  # noqa: F811
    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    looked, original = Event(), folders.open_directory

    @folders.contextmanager
    def slow(value, *args, **kwargs):
        if Path(value) == share / "in":
            looked.set()
            folders.time.sleep(.5)
        with original(value, *args, **kwargs) as pair:
            yield pair

    monkeypatch.setattr(folders, "open_directory", slow)
    with ThreadPoolExecutor(1) as pool:
        listing = pool.submit(api.get, REG)
        assert looked.wait(10)
        assert api.delete(registration).status_code == 204
        assert listing.result().status_code == 200


def test_a_listing_that_took_too_long_opens_no_folder_released_since(local, monkeypatch):  # noqa: F811
    api, _, share = local
    root = allow(api, share)
    registration = register(api, share)
    opened, original = [], folders.open_directory
    entered, resume = Event(), Event()

    @folders.contextmanager
    def silent(value, *args, **kwargs):
        opened.append(Path(value))
        if len(opened) == 1:
            entered.set()
            assert resume.wait(30)
        with original(value, *args, **kwargs) as pair:
            yield pair

    monkeypatch.setattr(folders, "open_directory", silent)
    monkeypatch.setattr(folders, "LOOK_LIMIT", .2)
    with ThreadPoolExecutor(1) as pool:
        listing = pool.submit(api.get, REG)
        assert entered.wait(10)
        folders.time.sleep(.3)
        try:
            assert api.delete(registration).status_code == 204 and api.delete(root).status_code == 204
        finally:
            resume.set()
        body = listing.result().json()
    assert opened == [share / "in"]  # neither its output folder nor the allowed folder
    assert "output" in body["items"][0]["issues"] and body["allowedFolders"][0]["issue"]


@pytest.mark.parametrize("change", ["register", "release"])
def test_an_account_disabled_meanwhile_changes_no_registration(team, shared, monkeypatch, change):  # noqa: F811
    from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import add_as_admin
    app, api = team
    app.state.accounts.create_user("second", PASSWORD, administrator=True)
    other = TestClient(app, base_url=ORIGIN)
    headers, second = login(api, "admin"), login(other, "second")
    add_as_admin(api, headers, shared)
    uid = api.get("/api/session/me").json()["id"]
    disable = lambda: other.patch("/api/session/users/" + uid, headers=second, json=dict(disabled=True)).raise_for_status()  # noqa: E731
    body = dict(name="검사", input=str(shared))
    if change == "register":
        overlap = folders._identity
        monkeypatch.setattr(folders, "_identity", lambda fd: (disable(), overlap(fd))[1])
        reply = api.post(REG, headers=headers, json=body)
        assert not other.get(REG).json()["items"]
    else:
        created = api.post(REG, headers=headers, json=body).json()["id"]
        left_in = live_copies.left_in
        monkeypatch.setattr(live_copies, "left_in", lambda *args: (disable(), left_in(*args))[1])
        reply = api.post(f"{REG}/{created}/release", headers=headers, json=dict(
            password=PASSWORD, statement="사본을 꺼냈습니다.", copies=live_copies.listed([])))
        assert other.get(REG).json()["items"]
    assert reply.status_code == 401, reply.text


# ------------------------------------------------------------------ permissions and the data folder

@pytest.mark.parametrize("change", ["restart", "raw copy", "registry only", "same path"])
def test_only_a_restart_of_the_same_data_folder_keeps_the_permissions(tmp_path, change):
    data, share = tmp_path / "data", tmp_path / "share"
    (data / "projects").mkdir(parents=True)
    share.mkdir()
    with client_for(data) as api:
        allow(api, share)
    if change == "raw copy":
        data = Path(shutil.copytree(data, tmp_path / "copy"))
    elif change == "registry only":
        (tmp_path / "copy" / "projects").mkdir(parents=True)
        shutil.copy2(data / "inspection-folders.sqlite", tmp_path / "copy")
        data = tmp_path / "copy"
    elif change == "same path":
        raw = shutil.copytree(data, tmp_path / "copy")
        data.rename(tmp_path / "old")
        Path(raw).rename(data)
    with client_for(data) as api:  # no migrate: the service is just started
        state = api.get(REG).json()
        assert state["roots"] == ([str(share)] if change == "restart" else [])
        assert state["allowedFolders"][0]["pending"] == (change != "restart")
        again = dict(path=str(share), password=PASSWORD, orderRevision=state["orderRevision"],
                     pendingId=state["allowedFolders"][0]["id"])
        if change != "restart":
            assert api.post(ROOTS, json=again).status_code == 201
    with client_for(data) as api:
        assert api.get(REG).json()["roots"] == [str(share)]


# Every way through a registered folder, with a part of the product's data mounted below it.
WALKS = """
from pathlib import Path
import os, sqlite3, sys
from fastapi import Request
from backend.api.v2 import inspection, inspection_folders, watch
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import client_for
base = Path(sys.argv[1])
with client_for(base / "data") as api:
    own = inspection_folders.own_folders(Request(dict(type="http", app=api.app.core)))
    fd = os.open(base / "share", os.O_RDONLY)
    assert not own.holds(fd)
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("create table photos(id integer primary key,name text,result text)")
    watch.initialize(db)
    options = dict(publication="settled", quietSeconds=.1, maxAttempts=1, temporaryPattern="*.tmp*")
    for walk in (lambda: list(inspection.folder_sources(fd, own.refuse)),
                 lambda: watch.scan(base, db, ".", options, {".png"}, 10**7, dir_fd=fd, check=own.refuse)):
        try:
            walk()
        except ApiV2Error as exc:
            print(exc.code)
"""


def test_a_deep_part_of_the_data_folder_is_recognised_wherever_it_is_mounted(tmp_path):
    if shutil.which("unshare") is None or subprocess.run(["unshare", "-Urm", "true"], capture_output=True).returncode:
        pytest.skip("needs an unprivileged mount namespace")
    deep = tmp_path / "data" / "projects" / "one" / "v2" / "inspections" / "run"
    deep.mkdir(parents=True)
    (deep / "1.png").write_bytes(shade(15))
    (deep.parents[2] / "project.json").write_text("{}")   # a project without one is not opened
    alias = tmp_path / "share" / "a b" / "alias"
    alias.mkdir(parents=True)
    result = subprocess.run(["unshare", "-Urm", "bash", "-c", 'mount --bind "$1" "$2" && exec "$3" -c "$4" "$5"', "bash",
                             str(deep), str(alias), sys.executable, WALKS, str(tmp_path)],
                            cwd=REPO, capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, result.stderr[-1500:]
    assert result.stdout.splitlines()[-2:] == ["folder_holds_product_data"] * 2
