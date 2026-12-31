"""What waits for a person or for a disk is shown at the summary, in the operation status and in the notices, and it ends
by itself: the question of the clean-up (P1, P3), copies that cannot be written (R141), backups that cannot be read."""
import errno
import json
import sys
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from backend import server_settings
from backend.api.v2 import copy_records, decision_records, inspection, inspection_folders, inspection_retention as retention
from backend.api.v2 import alert_mail, alert_retries, live_copies, notice_body, operations_status, store
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401  (fixtures)
    floor, shade, stored_evaluation_pass, team, until,
)
from backend.tests.test_copy_retention_2026_12_22 import Installation, opened

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux output filesystem required")
DAY = 86400


def issues(floor):  # noqa: F811
    return floor.api.get(floor.base + "/operations-status").raise_for_status().json()


def summary(floor):  # noqa: F811
    return floor.api.get("/api/v2/server/admin-summary").raise_for_status().json()


def mails(floor, monkeypatch, kind):  # noqa: F811
    """The text of every mail of this kind that is queued now."""
    monkeypatch.setenv("MODU_SMTP_HOST", "localhost")
    monkeypatch.setenv("MODU_SMTP_FROM", "vision" + "@" + "plant.test")
    directory = store.v2_dir(floor.project)
    operations_status.queue_alerts(floor.project)
    with decision_records.connection(directory) as db:
        bodies = [json.loads(body) for body, in db.execute("select body from mes.mail_outbox order by id")]
    return [alert_mail.compose(directory, body, 1, ["quality" + "@" + "plant.test"]).decode() for body in bodies
            if body["type"] == kind]


@pytest.fixture
def mailed(floor, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MODU_SMTP_HOST", "localhost")
    monkeypatch.setenv("MODU_SMTP_FROM", "vision" + "@" + "plant.test")
    floor.api.put(floor.base + "/alert-mail", json={"recipients": ["quality" + "@" + "plant.test"]}).raise_for_status()
    return floor


def asked(floor, **more):  # noqa: F811
    """The open question of a check, as ``retention.check`` leaves it."""
    data = store.v2_dir(floor.project).parents[2]
    with inspection_folders.registry(SimpleRequest(floor)) as db:
        row = db.execute("select id,name,output from folders where output is not null").fetchone()
    question = dict(count=25, total=35, serverTime=time.time(), newestAt=time.time(), until=time.time())
    with copy_records.connection(data) as db:
        copy_records.save_report(db, row["id"], row["name"], row["output"],
                                 dict(checkedAt=time.time(), days=30, question=question, **more))
    return data, row, question


class SimpleRequest:
    def __init__(self, floor):  # noqa: F811
        from types import SimpleNamespace

        self.app = SimpleNamespace(state=SimpleNamespace(project_dir=str(store.v2_dir(floor.project).parents[1])))


def text_of(message):
    from email import message_from_string, policy

    return message_from_string(message, policy=policy.default).get_content()


def test_a_clean_up_that_waits_for_an_answer_is_shown_everywhere_until_it_is_answered(mailed, monkeypatch):
    assert "copies_confirm" not in issues(mailed)["storageIssues"] and not summary(mailed)["storage"]["copyQuestions"]
    data, row, question = asked(mailed)
    shown = dict(name="sorted", output=str(mailed.out), count=25, total=35)
    status = issues(mailed)
    assert "copies_confirm" in status["storageIssues"] and status["copyQuestions"] == [shown]
    found = summary(mailed)
    assert found["storage"]["copyQuestions"] == [shown] and "copies_confirm" in found["alerts"]["storageIssues"]
    message, = mails(mailed, monkeypatch, "copies_confirm")
    text = text_of(message)
    assert "출력 폴더 ‘sorted’" in text and "지울 사본 25장" in text and "관리 → 저장 공간의 검사 사본 정리" in text
    assert len(mails(mailed, monkeypatch, "copies_confirm")) == 1, "told once"
    with copy_records.connection(data) as db:
        copy_records.answer(db, row["id"], row["output"], question, "admin")
    assert "copies_confirm" not in issues(mailed)["storageIssues"] and not summary(mailed)["storage"]["copyQuestions"]


def test_a_question_ends_with_the_registration_of_its_folder(floor):  # noqa: F811
    data, row, _ = asked(floor)
    assert copy_records.open_questions(data)
    with inspection_folders.registry(SimpleRequest(floor)) as db:
        db.execute("update folders set output=null where id=?", (row["id"],))
    assert not copy_records.open_questions(data)


def watch(floor):  # noqa: F811
    started = floor.api.post(floor.base + "/models/model/inspections/watch",
                             json={"folder": "cam", "quietSeconds": .1, "copyTo": "sorted"})
    assert started.status_code == 202, started.text
    return floor.base + "/inspections/" + started.json()["id"]


def waiting(floor):  # noqa: F811
    source, = issues(floor)["watches"]
    return source["copiesWaiting"]


def test_copies_that_do_not_fit_are_counted_until_they_are_written(mailed, monkeypatch):
    from backend.api.v2 import lifecycle

    whole = lifecycle.check_space

    def full(path, required=0):
        if required:   # the output folder; the disk of the data has room
            raise ApiV2Error(507, "disk_nearly_full", lifecycle.DISK_MESSAGE)
        return whole(path, required)
    with monkeypatch.context() as patch:
        patch.setattr(lifecycle, "check_space", full)
        run = watch(mailed)
        for name, value in ("a.png", 200), ("b.png", 120):
            (mailed.inbox / name).write_bytes(shade(value))
        until(lambda: (waiting(mailed) or {}).get("count"), 30)
        found = waiting(mailed)
        assert (found["name"], found["output"], found["cause"]) == ("sorted", str(mailed.out), "full")
        assert "copies_not_written" in issues(mailed)["storageIssues"]
        row, = summary(mailed)["alerts"]["copiesWaiting"]
        assert (row["name"], row["cause"]) == ("sorted", "full") and row["count"] >= 1
        message, = mails(mailed, monkeypatch, "copies_not_written")
        text = text_of(message)
        assert "출력 폴더 ‘sorted’" in text and "여유 공간이 부족합니다" in text and "기다리는 사본" in text
    until(lambda: len(mailed.files(run)) == 2, 40)   # the next attempt, by itself
    until(lambda: waiting(mailed) is None, 10)
    assert "copies_not_written" not in issues(mailed)["storageIssues"] and not summary(mailed)["alerts"]["copiesWaiting"]


def test_a_folder_that_is_away_is_named_and_the_copies_follow_when_it_is_back(floor, monkeypatch):  # noqa: F811
    write, away = inspection.write_watch_copies, floor.out.with_name("away")

    def goes_away(request, project, root, db, recipe):
        """The drive is gone when the first judged photo is to be copied."""
        if floor.out.exists() and db.execute("select 1 from photos where result is not null").fetchone():
            floor.out.rename(away)
        return write(request, project, root, db, recipe)

    with monkeypatch.context() as patch:
        patch.setattr(inspection, "write_watch_copies", goes_away)
        run = watch(floor)
        (floor.inbox / "a.png").write_bytes(shade(200))
        until(lambda: waiting(floor), 30)
    found = waiting(floor)
    assert (found["name"], found["output"], found["cause"], found["count"]) == ("sorted", str(floor.out), "unavailable", 1)
    source, = issues(floor)["watches"]
    assert source["state"] == "stopped" and source["canResume"]
    away.rename(floor.out)
    until(lambda: not inspection._workers, 30)
    floor.api.post(run + "/watch/resume").raise_for_status()
    until(lambda: floor.files(run), 30)
    until(lambda: waiting(floor) is None, 10)
    live_copies.settle(floor.project, wait=None, join=True)


@pytest.mark.parametrize("kind", ["copies_confirm", "copies_not_written", "backups_unreadable"])
def test_every_place_that_names_a_notice_knows_the_new_ones(kind):
    assert kind in alert_retries.ALERT_KINDS and kind in alert_mail.TITLES and kind in alert_mail.ACTIONS
    assert notice_body.ALERTS[kind] == notice_body.ALERTS["low_disk_space"]


def test_in_an_installation_without_a_team_the_person_at_it_answers(tmp_path, monkeypatch):
    """P3."""
    from backend.main import create_app

    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)
    out = tmp_path / "output"
    (out / "재검").mkdir(parents=True)
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(out))
    monkeypatch.setattr(retention, "check_now", lambda _: None)
    app = create_app(project_dir=str(tmp_path / "data" / "projects"))
    site = Installation(app.state.project_dir)
    site.register("보관함", output=out)
    source = tmp_path / "source"
    source.write_bytes(b"photo")
    with opened(out) as root, opened(out / "재검") as dest:
        site.records("보관함", root).wrote([(f"재검/{n}.png", inspection.copy_file(source, dest, f"{n}.png")) for n in range(25)])
    with copy_records.connection(site.data) as db, db:
        db.execute("update copies set written_at=?", (time.time() - 40 * DAY,))
    server_settings.save(site.data, retention.SETTING, 30, "", after=0)
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})

    def check():
        row, = site.folders()
        return retention.check(site.request, site.data, row, [], retention.rule(site.data), survey_due=False)
    assert check()["question"]["count"] == 25
    address = "/api/v2/server/copy-reports/confirm"
    seen, = api.get("/api/v2/server/copy-reports").json()["items"]
    answer = dict(folderId=seen["folderId"], name="보관함", until=seen["question"]["until"])
    refused = api.post(address, json=dict(answer, count=24))
    assert (refused.status_code, refused.json()["code"]) == (409, "copy_removal_changed")
    assert len(list(out.rglob("*.png"))) == 25
    answered = api.post(address, json=dict(answer, count=25))
    assert answered.status_code == 200, answered.text
    assert answered.json()["items"][0]["question"]["confirmedAt"]
    assert check()["removed"] == 25 and not list(out.rglob("*.png"))


def test_an_answer_does_not_move_to_the_folder_that_has_the_name_now(tmp_path, monkeypatch):
    """R586: two outputs with the same number of copies, their names exchanged between the look and the approval."""
    from backend.main import create_app

    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path / "outputs"))
    monkeypatch.setattr(retention, "check_now", lambda _: None)
    app = create_app(project_dir=str(tmp_path / "data" / "projects"))
    site = Installation(app.state.project_dir)
    source = tmp_path / "source"
    source.write_bytes(b"photo")
    outputs = {name: tmp_path / "outputs" / place for name, place in (("보관 1", "a"), ("보관 2", "b"))}
    for name, out in outputs.items():
        (out / "재검").mkdir(parents=True)
        site.register(name, output=out)
        with opened(out) as root, opened(out / "재검") as dest:
            site.records(name, root).wrote([(f"재검/{n}.png", inspection.copy_file(source, dest, f"{n}.png")) for n in range(25)])
    with copy_records.connection(site.data) as db, db:
        db.execute("update copies set written_at=?", (time.time() - 40 * DAY,))
    server_settings.save(site.data, retention.SETTING, 30, "", after=0)
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    now = time.time()

    def check():
        # Both folders are looked at at the same moment, so that only the registration tells them apart.
        return [retention.check(site.request, site.data, row, [], retention.rule(site.data), survey_due=False)
                for row in site.folders()]

    def there():
        return [len(list(out.rglob("*.png"))) for out in outputs.values()]

    monkeypatch.setattr(retention, "time", SimpleNamespace(**{**vars(time), "time": lambda: now}))
    assert [report["question"]["count"] for report in check()] == [25, 25]
    seen = api.get("/api/v2/server/copy-reports").json()["items"][0]
    assert (seen["name"], seen["output"]) == ("보관 1", str(outputs["보관 1"]))
    answer = dict(folderId=seen["folderId"], name=seen["name"], count=25, until=seen["question"]["until"])
    with inspection_folders.registry(site.request) as db, db:
        for before, after in (("보관 1", "x"), ("보관 2", "보관 1"), ("x", "보관 2")):
            db.execute("update folders set name=? where name=?", (after, before))
    address = "/api/v2/server/copy-reports/confirm"
    refused = api.post(address, json=answer)
    assert (refused.status_code, refused.json()["code"]) == (409, "copy_removal_changed"), refused.text
    assert api.post(address, json=dict(name="보관 1", count=25)).status_code == 422, "a name and a number say too little"
    assert all(report["question"] for report in check()) and there() == [25, 25]
    # Read again, the page names the same folder by its new name; only that one is emptied.
    assert api.post(address, json=dict(answer, name="보관 2")).status_code == 200
    check()
    assert there() == [0, 25]


def test_an_unreadable_watch_does_not_end_its_copy_alert(mailed, monkeypatch):
    import sqlite3

    project = mailed.project
    directory = store.v2_dir(project)
    run = "4" * 32
    root = inspection.home(project) / run
    root.mkdir(parents=True)
    (root / "run.sqlite").touch()

    def held(*args):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(operations_status, "_watch_source", held)
    monkeypatch.setattr(alert_retries, "webhook_enabled", lambda db: True)
    with decision_records.connection(directory) as db:
        for table in ("input_stopped", "mail_active"):
            db.execute(f"insert into mes.{table} values('copies_not_written',?,null)", (run,))
    operations_status.queue_alerts(project)
    with decision_records.connection(directory) as db:
        for table in ("input_stopped", "mail_active"):
            assert db.execute(f"select 1 from mes.{table} where kind='copies_not_written' and id=?", (run,)).fetchone()


@pytest.mark.parametrize("code, expected", [(errno.EACCES, "권한"), (errno.ENOTDIR, "파일"),
                                             (errno.ESTALE, "공유 서버"), (errno.EROFS, "읽기 전용")])
def test_a_copy_notice_keeps_the_specific_reason_for_the_stop(monkeypatch, code, expected):
    from contextlib import nullcontext

    def refused(*args):
        raise ApiV2Error(422, "folder_unavailable", "서버에서 폴더를 열 수 없습니다.") from OSError(code, "refused")

    monkeypatch.setattr(inspection_folders, "registered", refused)
    monkeypatch.setattr(inspection, "_copies_wait", lambda *args: None)
    writes = SimpleNamespace(store=lambda *_: nullcontext())
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(inspection_writes=writes)))
    with pytest.raises(ApiV2Error) as stopped:
        inspection.write_watch_copies(request, {}, SimpleNamespace(name="run"), None, dict(watch=dict(copyTo="보관함")))
    row = dict(name="보관함", cause="unavailable", count=7)
    watch = dict(id="watch", copiesWaiting=row, stopReason=stopped.value.message)
    notices = operations_status._storage_notices(dict(storageIssues=[], watches=[watch]))
    message = notices["copies_not_written", "watch"][1]
    assert expected in stopped.value.message and stopped.value.message in message
    assert ("서비스를 다시 시작" in message) is (code == errno.EROFS)
