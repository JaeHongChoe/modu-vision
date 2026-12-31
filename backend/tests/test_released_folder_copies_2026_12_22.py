"""A registration is not released silently while a withdrawn pass may still be in its pass folder, and a pass
withdrawn after the release is reported until a person records that its copy was removed."""
from contextlib import closing
from email import message_from_bytes, policy
import json
from pathlib import Path
import shutil
import sqlite3
from threading import Event

from fastapi.testclient import TestClient
import pytest

from backend.api.v2 import alert_mail, decision_records, inspection_folders as folders, live_copies, store
from backend.tests.folder_admin import admin_client
from backend.tests.test_crosscheck_allowed_folders_2026_12_20 import (  # noqa: F401  (fixtures)
    PROJECTS, REG, allow, isolated, local, register,
)
from backend.tests.test_crosscheck_paths import stop, until, watching  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (autouse fixture)
    allow_exception, decide, goodbad, stored_evaluation_pass,
)
from backend.tests.test_review_claude_allowed_folders_2026_12_22 import withdrawn_pass
from backend.tests.test_team_server import PASSWORD, login, team  # noqa: F401  (fixture)

STATEMENT = "합격 폴더에서 사본을 직접 꺼내 재검 구역으로 옮겼습니다."


def release(api, registration, copies, password=PASSWORD, statement=STATEMENT):
    return api.post(registration + "/release", json=dict(password=password, statement=statement, copies=copies))


def registered(api):
    return [row["name"] for row in api.get(REG).json()["items"]]


def audit(api):
    data = Path(api.app.core.state.project_dir).resolve().parent
    with closing(sqlite3.connect(data / "inspection-folders.sqlite")) as db:
        return db.execute('select event,actor,"current" from audit order by rowid').fetchall()


def notice(api, base):
    return api.get(base + "/operations-status").json()["passCopyIssues"]


def add_copy(project, pid, **values):
    row = dict(run="a" * 32, pid=pid, name=f"{'a' * 32}-{pid}-part.png", photo=f"part-{pid}.png", folder="검사",
               state="failed", reason="person_rejected", at=f"2026-12-22T00:00:0{pid}+00:00", detail="timeout", **values)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute(f"insert into mes.live_copy_returns({','.join(row)}) values({','.join('?' * len(row))})",
                   tuple(row.values()))


# ------------------------------------------------------------------ the refusal and the statement

def test_the_refusal_says_how_many_copies_remain_and_which(local):  # noqa: F811
    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    project, copy, record = withdrawn_pass(api, share)
    record()
    add_copy(project, 2)
    # A name the registration had earlier is still this folder. Another folder's copies are not listed.
    assert api.patch(registration, json=dict(name="새 이름")).status_code == 200
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.live_copy_returns(run,pid,name,photo,folder,state,at) "
                   "values(?,9,'x.png','x.png','다른 폴더','failed','2026-12-22T00:00:09+00:00')", ("a" * 32,))
    reply = api.delete(registration)
    body = reply.json()
    assert reply.status_code == 409 and body["code"] == "withdrawn_copies_remain", reply.text
    assert "2장" in body["message"] and "분류" in body["message"]
    assert body["details"]["count"] == 2
    assert body["details"]["items"][0] == dict(project="분류", projectId=project["id"], run="a" * 32, photoId=1,
                                               file=copy.name, name="part.png", folder="검사",
                                               at="2026-12-22T00:00:00+00:00")
    assert registered(api) == ["새 이름"] and copy.exists()
    event, actor, current = audit(api)[-1]
    assert (event, actor, json.loads(current)["reason"]) == ("refused", "admin", "withdrawn_copies_remain")


@pytest.mark.parametrize("state,detail,held", [
    ("pending", None, True), ("failed", "timeout", True), ("failed", "folder_outside_roots", True),
    ("missing", "pass_folder_missing", True),  # the share was away: the copy may come back with it
    ("missing", "not_in_pass_folder", False), ("moved", None, False)])
def test_only_a_copy_that_may_still_be_there_holds_the_registration(local, state, detail, held):  # noqa: F811
    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    project, _, record = withdrawn_pass(api, share)
    record()
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.live_copy_returns set state=?,detail=?", (state, detail))
    assert api.delete(registration).status_code == (409 if held else 204)


def test_an_unreadable_project_record_refuses_the_release(local):  # noqa: F811
    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    project, _, record = withdrawn_pass(api, share)
    record()
    (store.v2_dir(project) / decision_records.FILE).write_bytes(b"not a database" * 100)
    reply = api.delete(registration)
    assert reply.status_code == 503 and reply.json()["code"] == "withdrawn_copies_unreadable", reply.text
    assert registered(api) == ["검사"]


def test_an_administrator_releases_it_with_the_password_and_a_statement(local):  # noqa: F811
    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    project, copy, record = withdrawn_pass(api, share)
    record()
    seen = api.delete(registration).json()["details"]["copies"]
    for password, statement, status, code in (
            (None, STATEMENT, 403, "reauthentication_required"),
            ("wrong-password-1", STATEMENT, 403, "reauthentication_failed"),
            (PASSWORD, "   ", 422, "statement_required"),
            (PASSWORD, "\u200b…", 422, "statement_required")):
        reply = release(api, registration, seen, password, statement)
        assert (reply.status_code, reply.json()["code"]) == (status, code), reply.text
    # The process token is no administrator.
    script = TestClient(api.app.core, headers={"X-Vision-Token": api.app.core.state.api_token})
    assert release(script, registration, seen).status_code == 403
    # Another pass was withdrawn after the list was shown: the statement does not cover it.
    add_copy(project, 2)
    stale = release(api, registration, seen)
    assert stale.status_code == 409 and stale.json()["code"] == "withdrawn_copies_changed", stale.text
    assert stale.json()["details"]["count"] == 2 and registered(api) == ["검사"]
    done = release(api, registration, stale.json()["details"]["copies"])
    assert done.status_code == 204 and registered(api) == [], done.text
    event, actor, current = audit(api)[-1]
    kept = json.loads(current)
    assert (event, actor, kept["statement"]) == ("remove", "admin", STATEMENT)
    assert kept["withdrawnCopies"] == stale.json()["details"]["items"]
    assert PASSWORD not in json.dumps(audit(api), ensure_ascii=False)
    # The statement is not the project's record: its people go on seeing both copies, by folder and file.
    live_copies.settle(project, retry=True, wait=None)
    shown = notice(api, f"{PROJECTS}/{project['id']}")
    assert (shown["released"], shown["waiting"], shown["missing"]) == (2, 0, 0)
    assert {(row["state"], row["folder"], row["path"]) for row in shown["items"]} == {
        ("released", "검사", str(share / "out"))}
    assert copy.name in [row["file"] for row in shown["items"]] and copy.exists()


def test_a_folder_that_never_answers_can_be_released_with_the_statement(local, monkeypatch):  # noqa: F811
    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    project, copy, record = withdrawn_pass(api, share)
    record()
    monkeypatch.setattr(live_copies, "MOVE_SECONDS", .3)
    original, answer = folders.os.open, Event()

    def silent(path, *args, **kwargs):
        if path == share.name:
            assert answer.wait(60)
        return original(path, *args, **kwargs)

    with monkeypatch.context() as away:
        away.setattr(folders.os, "open", silent)
        try:
            live_copies.settle(project, retry=True, wait=None)
            until(lambda: api.delete(registration).json()["code"] == "withdrawn_copies_remain")
            refused = api.delete(registration)
            assert refused.json()["details"]["count"] == 1, refused.text
            assert release(api, registration, refused.json()["details"]["copies"]).status_code == 204
        finally:
            answer.set()
        stuck = live_copies._stuck.get("검사")
        stuck and stuck.join(15)
    # The folder answered after the release: the server left it alone, and the project says where the copy is.
    live_copies.settle(project, retry=True, wait=None)
    assert copy.exists() and notice(api, f"{PROJECTS}/{project['id']}")["released"] == 1


def test_a_statement_about_copies_that_are_gone_from_the_list_is_not_recorded(local):  # noqa: F811
    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    project, copy, record = withdrawn_pass(api, share)
    record()
    out = (share / "out").stat()
    with decision_records.connection(store.v2_dir(project)) as db:  # the folder it was put in is on record
        live_copies.plan(db, "a" * 32, "검사", [(1, copy.name, "part.png", "합격")], output=f"{out.st_dev}:{out.st_ino}")
        live_copies.published(db, "a" * 32)
    seen = api.delete(registration).json()["details"]["copies"]
    live_copies.settle(project, retry=True, wait=None)  # the server took the copy out in the meantime
    assert not copy.exists()
    reply = release(api, registration, seen)
    assert reply.status_code == 409 and reply.json()["details"]["count"] == 0
    assert api.delete(registration).status_code == 204


# ------------------------------------------------------------------ a pass withdrawn after the release

@pytest.fixture
def released(watching):  # noqa: F811
    """A real watch sorted a pass, stopped, and its output folder was released while the pass still stood."""
    api, base, project, start, drop, copies = watching
    assert allow_exception(api, base).status_code == 200
    run = start()
    drop("a.png", 200)
    until(lambda: copies() == {"합격": ["a.png"]})
    stop(api, run)
    admin = admin_client(api.app)
    target = next(row for row in admin.get(REG).json()["items"] if row["name"] == "sorted")
    assert admin.delete(f"{REG}/{target['id']}").status_code == 204

    def reject():
        assert decide(api, run, api.get(run).json(), 1, "NG", 0, override=True).status_code == 200
        live_copies.settle(project, retry=True, wait=None)

    return api, admin, base, project, copies, run, reject


def acknowledge(api, base, run, **extra):
    return api.post(base + "/operations-status/pass-copies/acknowledge", json=dict(
        items=[dict(run=run.rsplit("/", 1)[1], photoId=1)], note="합격 폴더에서 사본을 꺼냈습니다.", **extra))


@pytest.mark.usefixtures("opened_release")
def test_a_pass_withdrawn_after_the_release_is_shown_until_a_person_records_the_removal(released):
    api, _, base, project, copies, run, reject = released
    reject()
    assert copies() == {"합격": ["a.png"]}

    def warnings():
        photo, = api.get(run + "/photos").raise_for_status().json()["items"]
        return [answer.get("passCopyWarning") for answer in (
            photo, api.get(run).raise_for_status().json(), api.get(base + "/operations-status").raise_for_status().json())]

    assert warnings() == [live_copies.REMOVE_WARNING] * 3
    shown = notice(api, base)
    assert shown["warnsPhoto"] == shown["inPassFolder"] == 1
    assert shown["items"][0]["warnsPhoto"] is shown["items"][0]["inPassFolder"] is True
    assert (shown["released"], shown["waiting"], shown["missing"]) == (1, 0, 0), shown
    item, = shown["items"]
    assert (item["state"], item["name"], item["folder"], item["path"]) == (
        "released", "a.png", "sorted", str(copies.folder))
    assert (copies.folder / "합격" / item["file"]).is_file()
    # Neither time nor a general note takes it off the screen.
    live_copies.settle(project, retry=True, wait=None)
    assert notice(api, base) == shown
    refused = acknowledge(api, base, run)
    assert refused.status_code == 422 and refused.json()["code"] == "copy_removal_required", refused.text
    assert notice(api, base) == shown
    assert warnings() == [live_copies.REMOVE_WARNING] * 3
    done = acknowledge(api, base, run, removed=True)
    assert done.status_code == 200, done.text
    assert warnings() == [None] * 3
    assert notice(api, base) is None
    live_copies.settle(project, retry=True, wait=None)
    assert notice(api, base) is None
    # The record stays: on the copy's row and in the project's audit record.
    with decision_records.connection(store.v2_dir(project)) as db:
        row = db.execute("select state,detail,ackBy,ackNote,place from mes.live_copy_returns").fetchone()
    assert row[0:2] == ("failed", "folder_released") and row[2] and row[3] and row[4] == str(copies.folder)
    event = store.read_state(project)["accessHistory"][-1]
    assert event["event"] == "pass_copy_acknowledged" and event["note"] == "합격 폴더에서 사본을 꺼냈습니다."
    assert event["removedCopies"] == [dict(run=item["run"], photoId=1, file=item["file"], folder="sorted",
                                           path=str(copies.folder))]
    again = acknowledge(api, base, run, removed=True)
    assert again.status_code == 200 and again.json() == done.json()
    assert store.read_state(project)["accessHistory"][-1] == event


@pytest.mark.usefixtures("opened_release")
def test_the_existing_alert_names_the_folder_and_the_file_once(released):
    api, _, base, project, copies, _, reject = released
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.hook(url,secret) values('http://127.0.0.1:9/hook','s')")
    reject()
    live_copies.settle(project, retry=True, wait=None)
    with decision_records.connection(store.v2_dir(project)) as db:
        bodies = [json.loads(row[0]) for row in db.execute("select body from mes.outbox")]
    body, = [body for body in bodies if body.get("type") == "pass_copy_missing"]
    assert body["folderReleased"] and body["folder"] == "sorted" and body["file"].endswith("a.png")
    assert body["file"] in body["message"] and str(copies.folder) not in json.dumps(body, ensure_ascii=False)


def test_the_mail_does_not_call_a_copy_that_is_still_there_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(alert_mail.mail_transport, "settings", lambda: dict(sender="vision" + "@" + "plant.test"))
    body = dict(type="pass_copy_missing", name="a.png", folder="sorted", file="run-1-a.png", folderReleased=True,
                message="직접 꺼내십시오.")
    message = message_from_bytes(alert_mail.compose(tmp_path / "v2", body, 1, ["quality" + "@" + "plant.test"]),
                                 policy=policy.default)
    text = message.get_content()
    assert "사본 없음" not in message["Subject"] + text and "run-1-a.png" in text and "직접 꺼내고" in text


@pytest.mark.usefixtures("opened_release")
def test_registering_the_same_folder_again_takes_the_copy_out(released):
    api, admin, base, project, copies, _, reject = released
    reject()
    assert notice(api, base)["released"] == 1
    # Under any name: the folder is what counts.
    inbox = copies.folder.parent / "in2"
    inbox.mkdir()
    with pytest.MonkeyPatch.context() as setting:
        setting.setenv("MODU_INSPECTION_ROOTS", f"{inbox}:{copies.folder}")
        added = admin.post(REG, json=dict(name="다시 등록", input=str(inbox), output=str(copies.folder)))
        assert added.status_code == 201, added.text
        live_copies.settle(project, retry=True, wait=None)
    assert copies() == {"불합격": ["a.png"]} and notice(api, base) is None


@pytest.mark.usefixtures("opened_release")
def test_another_folder_under_the_released_name_does_not_hide_the_copy(released):
    api, admin, base, project, copies, _, reject = released
    other, inbox = copies.folder.parent / "새 공유", copies.folder.parent / "in2"
    for path in (other, other / "합격", inbox):
        path.mkdir()
    with pytest.MonkeyPatch.context() as setting:
        setting.setenv("MODU_INSPECTION_ROOTS", f"{inbox}:{other}")
        added = admin.post(REG, json=dict(name="sorted", input=str(inbox), output=str(other)))
        assert added.status_code == 201, added.text
        reject()
        shown = notice(api, base)
        # Not "gone from the pass folder": nobody would look in the folder where it still is.
        assert (shown["released"], shown["missing"]) == (1, 0), shown
        assert shown["items"][0]["path"] == str(copies.folder)
        # The new folder holds none of these copies, so it can be released.
        assert admin.delete(f"{REG}/{added.json()['id']}").status_code == 204


def test_a_copy_reported_missing_while_its_share_was_away_is_not_forgotten_at_the_release(local):  # noqa: F811
    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    project, copy, record = withdrawn_pass(api, share)
    record()
    # As an earlier version recorded it: at once missing, to be looked for again.
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("update mes.live_copy_returns set state='missing',detail='pass_folder_missing'")
    shutil.move(share / "out" / "합격", share / "away")
    live_copies.settle(project, retry=True, wait=None)
    base = f"{PROJECTS}/{project['id']}"
    assert notice(api, base)["missing"] == 1
    refused = api.delete(registration)
    assert refused.status_code == 409, refused.text
    assert release(api, registration, refused.json()["details"]["copies"]).status_code == 204
    shutil.move(share / "away", share / "out" / "합격")  # the share is back, with the copy in the pass folder
    live_copies.settle(project, retry=True, wait=None)
    shown = notice(api, base)
    assert copy.exists() and (shown["released"], shown["missing"]) == (1, 0), shown


def test_only_those_answerable_see_the_path_and_record_the_removal(team):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    _, base, project = goodbad(app.state.core, api, "해제한 폴더의 사본")
    member = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.live_copy_returns(run,pid,name,photo,folder,state,detail,place,at) values"
                   "('run-a',1,'run-a-1-p.png','p.png','sorted','failed','folder_released','/srv/line/out',"
                   "'2026-12-22T00:00:00+00:00')")
    for role, path, status in (("inspector", None, 403), ("manager", "/srv/line/out", 200)):
        api.headers.update(login(api, "admin"))
        assert api.put(base + "/access/assignment", json=dict(userId=member, role=role)).is_success
        api.headers.update(login(api, "member"))
        item, = notice(api, base)["items"]
        assert (item["state"], item["file"], item["path"]) == ("released", "run-a-1-p.png", path)
        assert acknowledge(api, base, "/run-a", removed=True).status_code == status
    assert notice(api, base) is None


def test_a_release_recorded_before_this_version_is_found_in_the_history(local):  # noqa: F811
    api, _, share = local
    allow(api, share)
    registration = register(api, share)
    assert api.patch(registration, json=dict(name="새 이름")).status_code == 200
    assert api.delete(registration).status_code == 204
    data = Path(api.app.core.state.project_dir)
    owner = live_copies._owner(dict(project_dir=str(data / "p")))
    with folders.registry(owner) as db:
        for name in ("검사", "새 이름"):
            where = folders.whereabouts(db, name)
            assert where["name"] is None and where["output"] == str(share / "out")
        assert folders.whereabouts(db, "모르는 이름") == dict(id=None, name=None, output=None)
