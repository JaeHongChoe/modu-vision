"""Second-family review of the allowed-folder fixes (docs/rebuild/review-claude-allowed-folders-2026-12-22.md).

``Gap`` marks only the demonstrated defect. A broken setup or another response is an ordinary failure.
"""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as Waiting
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from threading import Event
import time

from fastapi import Request
from fastapi.testclient import TestClient
import pytest

from backend import team_restore
from backend.api.v2 import decision_records, inspection, inspection_folders as folders, live_copies, store
from backend.api.v2.errors import ApiV2Error
from backend.tests.folder_admin import grant
from backend.tests.test_api_v2 import create, png
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import (  # noqa: F401  (fixtures)
    PROJECTS, REG, ROOTS, add_as_admin, allow, client_for, isolated, local, register, shared,
)
from backend.tests.test_inspection_runs import terminal
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401  (fixture)

REPO = Path(__file__).resolve().parents[2]


class Gap(AssertionError):
    """Only a demonstrated contract discrepancy may be an expected failure."""


def known(reason):
    return pytest.mark.xfail(strict=True, raises=Gap, reason=reason)


def second_folder(api, share):
    """Another line's folder: its own permission and its own registration."""
    other = share.with_name("다른 라인")
    (other / "in").mkdir(parents=True)
    allow(api, other)
    api.post(REG, json=dict(name="다른 라인", input=str(other / "in"))).raise_for_status()
    return other


def readable(api, name):
    with folders.registered(Request({"type": "http", "app": api.app.core}), "input", name) as (path, _):
        return path


# ------------------------------------------------------------------ C1: one folder must not stop the others

@pytest.mark.parametrize("where", ["registered", "fixed"])
def test_a_folder_that_does_not_answer_leaves_the_others_readable(local, monkeypatch, where):  # noqa: F811
    api, _, share = local
    allow(api, share)
    register(api, share)
    other = second_folder(api, share)
    reached, answer = Event(), Event()

    def hang():
        reached.set()
        assert answer.wait(60)

    if where == "registered":
        original = folders.os.open

        def slow(path, *args, **kwargs):
            if path == share.name:
                hang()
            return original(path, *args, **kwargs)

        monkeypatch.setattr(folders.os, "open", slow)
    else:
        # A network folder fixed by the installation went away after the service had started.
        gone = share.with_name("고정 경로")
        gone.mkdir()
        monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(gone))
        assert api.get(REG).json()["allowedFolders"][0]["fixed"]
        original = Path.resolve

        def slow(self, *args, **kwargs):
            if self == gone:
                hang()
            return original(self, *args, **kwargs)

        monkeypatch.setattr(Path, "resolve", slow)
    with ThreadPoolExecutor(2) as pool:
        try:
            pool.submit(readable, api, "검사")
            if where == "registered":
                assert reached.wait(15)
            try:
                assert pool.submit(readable, api, "다른 라인").result(5) == other / "in"
            except Waiting:
                raise Gap("another line's folder cannot be opened") from None
        finally:
            answer.set()


@pytest.mark.parametrize("kind", ["folder", "watch"])
def test_a_start_that_waits_for_its_project_leaves_other_folders_readable(local, monkeypatch, kind):  # noqa: F811
    api, _, share = local
    root = allow(api, share)
    registration = register(api, share)
    other = second_folder(api, share)
    entered, resume = Event(), Event()

    def waiting_for_the_project(*args, **kwargs):
        # stage_run takes the project's lock, which a long label import holds until it has read every file.
        entered.set()
        assert resume.wait(60)
        raise ApiV2Error(409, "stopped_by_test", "시험에서 멈췄습니다.")

    monkeypatch.setattr(inspection, "start", waiting_for_the_project)
    url = f"{PROJECTS}/{create(api)}/models/test/inspections/{kind}"
    with ThreadPoolExecutor(2) as pool:
        starting = pool.submit(api.post, url, json=dict(folder="검사"))
        try:
            assert entered.wait(15)
            try:
                assert pool.submit(readable, api, "다른 라인").result(5) == other / "in"
            except Waiting:
                raise Gap("another line's folder cannot be opened") from None
            # The folder of the inspection that is starting stays protected meanwhile.
            for url in (registration, root):
                refused = api.delete(url)
                assert refused.status_code == 409, refused.text
                assert "분류" in refused.json()["message"]
        finally:
            resume.set()
        assert starting.result().json()["code"] == "stopped_by_test"
    assert api.delete(registration).status_code == 204


# ------------------------------------------------------------------ C2: a copy that is still being written

def test_a_copy_in_progress_holds_its_destination(local, monkeypatch):  # noqa: F811
    api, _, share = local
    root = allow(api, share)
    registration = register(api, share)
    monkeypatch.setattr(inspection.routes, "_model", lambda *a, **kw: None)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *a, **kw: dict(prediction="종류", confidence=1, verdict=None))
    base = f"{PROJECTS}/{create(api)}"
    run = base + "/inspections/" + api.post(base + "/models/test/inspections/folder", json=dict(folder="검사")).json()["id"]
    assert terminal(api, run)["state"] == "completed"
    entered, resume = Event(), Event()
    original = inspection.sorted_copy

    def slow(*args, **kwargs):
        entered.set()
        assert resume.wait(60)
        return original(*args, **kwargs)

    monkeypatch.setattr(inspection, "sorted_copy", slow)
    with ThreadPoolExecutor(1) as pool:
        copying = pool.submit(api.post, run + "/copy", json=dict(folder="검사"))
        try:
            assert entered.wait(15)
            released = api.delete(registration)
            removed = api.delete(root)
        finally:
            resume.set()
        assert copying.result().status_code == 200, copying.result().text
    written = [path for path in (share / "out").rglob("*") if path.is_file()]
    assert (share / "out" / folders.MARK) in written and len(written) == 2   # the photo, and the mark of the registration
    if removed.status_code == 204:
        assert str(share) not in api.get(REG).json()["roots"]
        raise Gap("a photo was written outside the allowed folders")
    assert (released.status_code, removed.status_code) == (409, 409)
    assert "분류" in released.json()["message"] and "사본" in released.json()["message"]
    assert api.delete(registration).status_code == 204 and api.delete(root).status_code == 204


# ------------------------------------------------------------------ C3: the record of who allowed what

def test_refusals_do_not_erase_who_allowed_a_folder(team, shared):  # noqa: F811
    app, api = team
    add_as_admin(api, login(api, "admin"), shared)
    stranger = TestClient(app, base_url=ORIGIN)
    with closing(sqlite3.connect(Path(app.state.team_data) / "inspection-folders.sqlite")) as db:
        assert stranger.delete(ROOTS + "/x").status_code == 401
        row = db.execute("select at,actor,event,folder_id,previous,current from audit order by rowid desc").fetchone()
        assert row[1:3] == ("anonymous", "refused")
        # The same refused request, repeated.
        db.executemany("insert into audit values(?,?,?,?,?,?)", (row for _ in range(100_000)))
        db.commit()
        folders._strangers.clear()  # a minute later: this one is recorded, and the cap is applied
        assert stranger.delete(ROOTS + "/x").status_code == 401
        kept = db.execute("select actor,current from audit where event='allow_root'").fetchall()
    if not kept:
        raise Gap("the record of the permission is gone")
    assert [(who, json.loads(what)["path"]) for who, what in kept] == [("admin", str(shared))]


def test_a_refusal_stores_a_bounded_row(team):  # noqa: F811
    app, _ = team
    stranger = TestClient(app, base_url=ORIGIN)
    assert stranger.delete(ROOTS + "/" + "가" * 5000).status_code == 401
    with closing(sqlite3.connect(Path(app.state.team_data) / "inspection-folders.sqlite")) as db:
        size, = db.execute("select max(length(current)) from audit where event='refused'").fetchone()
    if size > 5000:
        raise Gap(f"{size} characters stored for one refusal")
    assert size < 1000


def test_refusals_without_a_session_make_one_row_a_minute_and_the_next_row_counts_the_rest(team, monkeypatch):  # noqa: F811
    app, api = team
    headers, stranger = login(api, "admin"), TestClient(app, base_url=ORIGIN)

    def rows():
        with closing(sqlite3.connect(Path(app.state.team_data) / "inspection-folders.sqlite")) as db:
            return [(who, json.loads(what).get("unrecordedBefore")) for who, what in db.execute(
                "select actor,current from audit where event='refused' order by rowid")]

    for _ in range(4):
        assert stranger.delete(ROOTS + "/x").status_code == 401
    assert rows() == [("anonymous", None)]
    # A person with an account is recorded every time.
    for _ in range(2):
        assert api.post(ROOTS, json=dict(path="relative", password="wrong-password-1"),
                        headers=headers).status_code in (403, 422)
    assert [who for who, _ in rows()] == ["anonymous", "admin", "admin"]
    monkeypatch.setattr(folders, "STRANGER_SECONDS", 0)
    assert stranger.delete(ROOTS + "/x").status_code == 401
    assert rows()[-1] == ("anonymous", 3)


# ------------------------------------------------------------------ C4: a restored permission waits for the password

@pytest.mark.parametrize("way", ["restore", "unpacked", "migrate", "copied"])
def test_no_way_of_bringing_data_back_keeps_a_permission_active(tmp_path, way):
    data, share = tmp_path / "data", tmp_path / "share"
    (data / "projects").mkdir(parents=True)
    (share / "in").mkdir(parents=True)
    archive = tmp_path / "backup.tar.gz"
    with client_for(data) as api:
        create(api)
        root = allow(api, share)
        before = shutil.copytree(data, tmp_path / "copied") if way == "copied" else None
        team_restore.backup(data, archive)
        assert api.delete(root).status_code == 204
    if way == "restore":
        target = tmp_path / "restored"
        team_restore.restore(target, archive)
    elif way == "copied":
        target = before
    else:
        # Unpacked by hand at the original location, or at a new one with the documented move command.
        data.rename(tmp_path / "old")
        target = data if way == "unpacked" else tmp_path / "moved"
        with tarfile.open(archive) as tar:
            tar.extractall(target, filter="data")
    if way in ("migrate", "copied"):
        subprocess.run([sys.executable, "-m", "backend.team_restore", "migrate", str(target)], cwd=REPO, check=True)
    with client_for(target) as api:
        listing = api.get(REG).json()
        item, = listing["allowedFolders"]
        assert item["path"] == str(share)
        if listing["roots"]:
            assert api.post(REG, json=dict(name="검사", input=str(share / "in"))).status_code == 201
            raise Gap("the removed permission works again without the password")
        assert item["pending"]
        assert api.post(REG, json=dict(name="검사", input=str(share / "in"))).status_code == 422
        assert grant(api, share, pendingId=item["id"]).status_code == 201


# ------------------------------------------------------------------ C5: the same folder under another name

ALIAS = """
import json, sys
from pathlib import Path
from backend.tests.folder_admin import grant
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import REG, client_for
base = Path(sys.argv[1])
data, share = base / "data", base / "share"
with client_for(data) as api:
    seen = {}
    if sys.argv[2] == "grant":
        for name in ("data", "all"):
            seen[name] = grant(api, share / name).status_code
    else:
        assert grant(api, share).status_code == 201
        for name in ("projects", "accounts"):
            seen[name] = api.post(REG, json=dict(name=name, input=str(share / "data" / name))).status_code
        assert api.post(REG, json=dict(name="검사", input=str(share / "in"))).status_code == 201
print("SEEN " + json.dumps(seen))
"""


@pytest.mark.parametrize("case", ["grant", "inside"])
def test_a_second_mount_of_the_data_folder_is_still_the_data_folder(tmp_path, case):
    base = tmp_path / "base"
    for name in ("data/projects", "data/accounts", "share/in", "share/data", "share/all"):
        (base / name).mkdir(parents=True)
    mount = 'mount --bind "$1/data" "$1/share/data"'
    if case == "grant":
        mount += ' && mount --bind "$1" "$1/share/all"'
    command = ["unshare", "-Urm", "bash", "-c", mount + ' && exec "$2" -c "$3" "$1" "$4"', "bash", str(base),
               sys.executable, ALIAS, case]
    if shutil.which("unshare") is None or subprocess.run(["unshare", "-Urm", "true"], capture_output=True).returncode:
        pytest.skip("needs an unprivileged mount namespace")
    done = subprocess.run(command, cwd=REPO, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr[-3000:]
    seen = json.loads(next(line for line in done.stdout.splitlines() if line.startswith("SEEN "))[5:])
    assert len(seen) == 2
    if 201 in seen.values():
        raise Gap(str(seen))
    assert set(seen.values()) == {422}


# ------------------------------------------------------------------ C6: a withdrawn pass still in the pass folder

def withdrawn_pass(api, share):
    """A finished watch copied a pass. It was rejected, and the copy could not be taken out yet."""
    pid = create(api)
    directory = next(Path(api.app.core.state.project_dir).glob("*-" + pid))
    project = dict(id=pid, project_dir=str(directory), task="classification")
    name = "a" * 32 + "-1-part.png"
    (share / "out" / "합격").mkdir()
    # Before the file list, the inspection's stored photo proves this is the copy that must leave.
    original = inspection.home(project) / ("a" * 32) / "1"
    original.parent.mkdir(parents=True)
    original.write_bytes(png())
    (share / "out" / "합격" / name).write_bytes(original.read_bytes())

    def record():
        # The tests say when the server tries again. On a busy machine its own round came in the middle of one.
        live_copies._retry_at[str(store.v2_dir(project))] = time.monotonic() + 3600
        with decision_records.connection(store.v2_dir(project)) as db:
            live_copies.schema(db)
            db.execute("insert into mes.live_copy_returns(run,pid,name,photo,folder,state,reason,at) "
                       "values(?,1,?,'part.png','검사','failed','person_rejected','2026-12-22T00:00:00+00:00')",
                       ("a" * 32, name))
    return project, share / "out" / "합격" / name, record


def test_a_withdrawn_pass_is_taken_out_when_the_folder_answers_again(local):  # noqa: F811
    api, _, share = local
    allow(api, share)
    register(api, share)
    project, copy, record = withdrawn_pass(api, share)
    record()
    live_copies.settle(project, retry=True, wait=None)
    assert not copy.exists() and list((share / "out" / "재검").iterdir())


@pytest.mark.parametrize("change", ["rename", "rename-first"])
def test_a_withdrawn_pass_is_taken_out_of_a_renamed_folder(local, change):  # noqa: F811
    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    project, copy, record = withdrawn_pass(api, share)
    if change == "rename":
        record()
    assert api.patch(registration, json=dict(name="새 이름")).status_code == 200
    if change == "rename-first":
        record()
    live_copies.settle(project, retry=True, wait=None)
    if copy.exists():
        raise Gap("the copy of a rejected part is still in the pass folder")
    assert list((share / "out" / "재검").iterdir())


def test_releasing_a_folder_names_the_withdrawn_passes_in_it(local):  # noqa: F811
    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    project, copy, record = withdrawn_pass(api, share)
    record()
    reply = api.delete(registration)
    live_copies.settle(project, retry=True, wait=None)
    if reply.status_code == 204 and copy.exists():
        raise Gap("the copy of a rejected part is still in the pass folder and nothing can take it out")
    assert reply.status_code == 409 and "분류" in reply.json()["message"]


# ------------------------------------------------------------------ C8: another folder in the place of the output

def replace_folder(path):
    """What an unmounted share leaves behind: the same path, an empty directory."""
    away = path.with_name(path.name + " 분리됨")
    path.rename(away)
    path.mkdir()

    def back():
        shutil.rmtree(path)
        away.rename(path)
    return away, back


def test_a_withdrawn_pass_is_taken_out_after_the_share_comes_back(local):  # noqa: F811
    api, _, share = local
    allow(api, share)
    register(api, share)
    project, copy, record = withdrawn_pass(api, share)
    record()
    _, back = replace_folder(share / "out")
    live_copies.settle(project, retry=True, wait=None)
    back()
    live_copies.settle(project, retry=True, wait=None)
    if copy.exists():
        raise Gap("the copy of a rejected part is still in the pass folder")
    assert list((share / "out" / "재검").iterdir())


def test_a_watch_does_not_copy_into_a_replaced_output(local, monkeypatch):  # noqa: F811
    from backend.tests.test_review_verdict_third_2026_12_19 import (
        allow_exception, goodbad, model_pass, must, shade, stand_in, until)

    api, _, share = local
    allow(api, share)
    register(api, share)
    (share / "in" / "a.png").unlink()
    stand_in(monkeypatch, model_pass)
    monkeypatch.setattr(inspection, "load_watch_model", lambda request, project, recipe: object())
    _, base, _ = goodbad(api.app.core, api, "C8 바뀐 복사 폴더")
    must(allow_exception(api, base).status_code == 200)
    started = api.post(base + "/models/model/inspections/watch",
                       json=dict(folder="검사", quietSeconds=.1, copyTo="검사"))
    must(started.status_code == 202, started.text)
    run = base + "/inspections/" + started.json()["id"]
    (share / "in" / "one.png").write_bytes(shade(200))
    until(lambda: len(list((share / "out").rglob("*.png"))) == 1)
    away, _ = replace_folder(share / "out")
    (share / "in" / "two.png").write_bytes(shade(210))
    until(lambda: list((share / "out").rglob("*.png")) or api.get(run).json()["state"] not in ("accepted", "running"), 60)
    state = api.get(run).json()
    if list((share / "out").rglob("*.png")):
        api.post(run + "/cancel")
        until(lambda: not inspection._workers, 30)
        raise Gap("a copy was written into another folder")
    assert state["state"] == "interrupted" or state["state"] == "failed", state
    assert len(list(away.rglob("*.png"))) == 1


# ------------------------------------------------------------------ C9: an upgrade that would leave the line without folders

def precheck(data, tmp_path, *, roots, service):
    from backend import team_upgrade_precheck

    env = {key: value for key, value in os.environ.items() if not key.startswith("MODU_INSPECTION")}
    env["XDG_CONFIG_HOME"] = str(tmp_path / "config")
    if service:
        # deploy/upgrade runs in a terminal. The roots are in the service's own environment file.
        (tmp_path / "config" / "modu-team").mkdir(parents=True, exist_ok=True)
        (tmp_path / "config" / "modu-team" / "env").write_text(f"MV_DATA={data}\nMODU_INSPECTION_ROOTS={roots}\n")
    else:
        env["MODU_INSPECTION_ROOTS"] = roots
    return subprocess.run([sys.executable, "-", str(data)], env=env, capture_output=True, text=True,
                          input=Path(team_upgrade_precheck.__file__).read_text(encoding="utf-8"))


@pytest.mark.parametrize("service", [True, False])
def test_the_upgrade_check_names_a_root_that_stops_the_service(local, tmp_path, service):  # noqa: F811
    _, data, share = local
    assert precheck(data, tmp_path, roots=str(share), service=service).returncode == 0
    for root in ("/mnt", str(data), str(data.parent), "/etc/x"):
        done = precheck(data, tmp_path, roots=root, service=service)
        if done.returncode == 0:
            raise Gap(f"no word about {root}")
        assert "MODU_INSPECTION_ROOTS" in done.stderr and root in done.stderr


def test_the_upgrade_check_names_registrations_outside_the_list(local, tmp_path):  # noqa: F811
    api, data, share = local
    allow(api, share)
    register(api, share)
    other = tmp_path / "이전 설정"
    with closing(sqlite3.connect(data / "inspection-folders.sqlite")) as db, db:
        db.execute("insert into folders(id,name,input,output,legacy) values('x','이전 라인',?,null,1)", (str(other),))
    done = precheck(data, tmp_path, roots="", service=True)
    assert done.returncode == 0, done.stderr
    if "이전 라인" not in done.stderr:
        raise Gap("no word about the registration")
    assert "검사" not in [part.strip() for part in done.stderr.split("|")]


# ------------------------------------------------------------------ C10: who can change the list, said before the attempt

def test_the_list_says_whether_this_session_may_change_it(local):  # noqa: F811
    api, _, _ = local
    signed_in = api.get(REG).json().get("changeable")
    core = api.app.core
    without = TestClient(core, headers={"X-Vision-Token": core.state.api_token})
    assert without.post(REG, json=dict(name="검사", input="/x")).status_code == 403
    if without.get(REG).json().get("changeable") is not False:
        raise Gap("the screen cannot tell that changes are refused")
    assert signed_in is True


# ------------------------------------------------------------------ Examined and sound

def test_the_team_server_serves_no_route_of_the_desktop_program(team, shared):  # noqa: F811
    """Those routes take any path of the server. None may answer on the team listener, whoever asks."""
    app, api = team
    (shared / "a.png").write_bytes(png())
    core = app.state.core
    headers = login(api, "admin")
    script = TestClient(app, base_url=ORIGIN, headers={"X-Vision-Token": core.state.api_token})
    checked = 0
    for path, methods in core.openapi()["paths"].items():
        if path.startswith("/api/v2/") or not path.startswith("/api/"):
            continue
        for method in methods:
            url = path.replace("{", "").replace("}", "")
            for client, auth in ((api, headers), (script, {})):
                reply = client.request(method.upper(), url, headers=auth, params=dict(file_path=str(shared / "a.png")),
                                       **({} if method in ("get", "delete") else dict(json={})))
                assert reply.status_code in (401, 403, 404, 405), (method, path, reply.status_code)
            checked += 1
    assert checked > 200


def test_a_file_link_inside_an_allowed_folder_is_never_followed(local, monkeypatch, tmp_path):  # noqa: F811
    api, _, share = local
    allow(api, share)
    register(api, share)
    secret = tmp_path / "밖"
    secret.mkdir()
    (secret / "outside.png").write_bytes(png())
    (share / "in" / "link.png").symlink_to(secret / "outside.png")
    (share / "in" / "하위").symlink_to(secret)
    monkeypatch.setattr(inspection.routes, "_model", lambda *a, **kw: None)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *a, **kw: dict(prediction="종류", confidence=1, verdict=None))
    base = f"{PROJECTS}/{create(api)}"
    run = base + "/inspections/" + api.post(base + "/models/test/inspections/folder", json=dict(folder="검사")).json()["id"]
    assert terminal(api, run)["total"] == 1
    preview = api.post(base + "/label-imports/folder", json=dict(folder="검사", format="folders", reviewed=False))
    assert preview.status_code == 200 and preview.json()["preview"]["photos"] == 1


@pytest.mark.parametrize("path", ["{0}/../data", "{0}/in/..", "//{1}", "in", "{0}/없음", "{0}/in\n"])
def test_spellings_that_leave_the_folder_are_refused(local, path):  # noqa: F811
    api, _, share = local
    allow(api, share)
    value = path.format(share, str(share).lstrip("/"))
    assert api.post(REG, json=dict(name="검사", input=value)).status_code == 422
    assert not api.get(REG).json()["items"]


def test_a_separator_at_the_end_and_a_name_ending_in_a_space_stay_exact(local):  # noqa: F811
    api, _, share = local
    allow(api, share)
    (share / "입고 ").mkdir()
    added = api.post(REG, json=dict(name="끝 공백", input=str(share / "입고 ") + "/"))
    assert added.status_code == 201 and added.json()["input"] == str(share / "입고 ")
    assert api.post(REG, json=dict(name="다른 이름", input=str(share / "입고"))).status_code == 422
