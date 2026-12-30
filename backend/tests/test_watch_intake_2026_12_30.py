"""R691a, R691b, R692: a folder watch takes photos in while it judges, and says how far behind it is.

The model is a stand-in that takes a set time for one photo; the sender publishes faster than that."""
from contextlib import closing
from email import message_from_bytes, policy
import hashlib
import io
import json
import os
import sqlite3
import threading
import time
from types import SimpleNamespace

from PIL import Image
import pytest

from backend.api.v2 import decision_records, home_summary, inspection, routes, store, watch, watch_journal, watch_looks, watch_progress
from backend.tests.test_operating_model import _project, mark_designated

QUIET, LOOK = .3, .1


def picture(number):
    out = io.BytesIO()
    Image.new("RGB", (8, 8), (number % 256, number // 256, 30)).save(out, "BMP")
    return out.getvalue()


def until(reached, seconds=40):
    end = time.monotonic() + seconds
    while not (found := reached()):
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(.02)
    return found


@pytest.fixture
def live(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.tests.test_api_v2 import create

    folder = tmp_path / "share" / "input"
    folder.mkdir(parents=True)
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(folder)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(folder.parent))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state" / "user"))
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: None)
    monkeypatch.setattr(inspection, "Detector", lambda *a: object())
    monkeypatch.setattr(watch_looks, "LOOK_SECONDS", LOOK)
    go, pace, judged = threading.Event(), [0.], []
    go.set()

    def predict(request, project, model, data, name, **_):
        time.sleep(pace[0])
        assert go.wait(60)
        judged.append(hashlib.sha256(data).hexdigest())
        return dict(verdict="REVIEW", reason="low_confidence", confidence=.5, boxes=[])

    monkeypatch.setattr(routes, "_predict", predict)
    app = create_app(project_dir=str(tmp_path / "state" / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api, task="detection")
        mark_designated(tmp_path / "state" / "projects", pid, "test")
        project, base = _project(app, pid), f"/api/v2/projects/{pid}"

        def start(**options):
            answer = api.post(base + "/models/test/inspections/watch",
                              json={"folder": "cam", "quietSeconds": QUIET, "maxAttempts": 2, **options})
            it.run = base + "/inspections/" + answer.raise_for_status().json()["id"]
            it.root = inspection.home(project) / it.run.rsplit("/", 1)[1]

        def publish(name, number):
            (folder / "next.tmp").write_bytes(picture(number))
            os.replace(folder / "next.tmp", folder / name)
            return hashlib.sha256(picture(number)).hexdigest()

        def shown():
            status = api.get(it.run).raise_for_status().json()
            told = status["watchProgress"]
            if told["seen"] is not None:   # before the first look nothing was counted
                finished = status["processed"] - status["replacedPhotos"]["count"] + status["duplicateFrames"]["skipped"]
                assert told["seen"] == finished + told["unsecured"] + told["unjudged"] + told["lost"], status
            return status, told

        def digests():
            with inspection.connection(it.root) as db:
                return [row[0] for row in db.execute("select digest from snapshots order by pid")]

        def restart():
            app.state.inspection_shutdown.set()
            until(lambda: it.root not in inspection._workers)
            app.state.inspection_shutdown.clear()
            api.get(it.run).raise_for_status()

        it = SimpleNamespace(api=api, app=app, base=base, project=project, folder=folder, start=start, publish=publish,
                             shown=shown, digests=digests, restart=restart, go=go, pace=pace, judged=judged,
                             monkeypatch=monkeypatch)
        yield it
        go.set()


def idle(live):
    until(lambda: (told := live.shown()[1])["unsecured"] + told["unjudged"] == 0)


def ready(live):
    """The worker has looked once."""
    until(lambda: live.shown()[1]["lastLookAt"])


def test_a_sender_faster_than_the_model_gets_a_record_for_every_photo_and_the_counts_agree_at_every_look(live):
    live.start()
    ready(live)
    live.pace[0] = .12
    sent, behind = [], 0
    for number in range(60):
        sent.append(live.publish(f"{number:03}.bmp", number))
        behind = max(behind, live.shown()[1]["unjudged"])
        time.sleep(.03)
    assert behind > watch_looks.PORTION, "the model falls behind in this test"
    idle(live)
    status, told = live.shown()
    assert sorted(live.digests()) == sorted(sent) and len(live.judged) == len(sent)
    assert (told["seen"], told["lost"], told["oldestWaitingAt"], told["behind"]) == (60, 0, None, False)
    assert status["queueLength"] == 0


def test_photos_are_secured_within_the_bound_while_a_verdict_and_every_lock_of_the_project_hang(live):
    """The bound: the quiet time and two rounds of looking. The model hangs, and somebody holds the project and the ledger."""
    secured, looks, scan_folder, enqueue = {}, [], watch.scan_folder, watch._enqueue

    def timed(*args, **kwargs):
        began = time.monotonic()
        try:
            return scan_folder(*args, **kwargs)
        finally:
            looks.append(time.monotonic() - began)

    def noted(db, name, *args, **kwargs):
        secured[name] = time.monotonic()
        return enqueue(db, name, *args, **kwargs)

    live.monkeypatch.setattr(watch, "scan_folder", timed)
    live.monkeypatch.setattr(watch, "_enqueue", noted)
    live.start()
    ready(live)
    live.go.clear()
    live.publish("first.bmp", 1000)
    until(lambda: live.shown()[1]["unjudged"] == 1 and "first.bmp" in secured)
    published = {}
    with (store.project_lock(live.project),
          closing(sqlite3.connect(live.root / "run.sqlite", timeout=20)) as run,
          closing(sqlite3.connect(store.v2_dir(live.project) / decision_records.FILE, timeout=20)) as ledger):
        run.execute("begin immediate")
        ledger.execute("begin immediate")
        looks.clear()
        for number in range(25):
            live.publish(f"{number}.bmp", number)
            published[f"{number}.bmp"] = time.monotonic()
            time.sleep(.05)
        until(lambda: published.keys() <= secured.keys())
        run.rollback()
        ledger.rollback()
    bound = QUIET + 2 * (LOOK + max(looks))
    late = max(secured[name] - at for name, at in published.items())
    assert late <= bound + .2, f"{late:.2f} s, the bound is {bound:.2f} s"   # .2: the scheduler of a busy machine
    live.go.set()
    until(lambda: live.shown()[1]["unjudged"] == 0)
    assert len(live.digests()) == 26


def test_a_name_replaced_after_its_content_was_secured_gives_both_a_verdict(live):
    live.start()
    ready(live)
    live.go.clear()
    first = live.publish("part.bmp", 1)
    until(lambda: live.shown()[1]["unjudged"] == 1)
    second = live.publish("part.bmp", 2)
    until(lambda: live.shown()[1]["unjudged"] == 2)
    third = live.publish("part.bmp", 3)
    until(lambda: live.shown()[1]["unjudged"] == 3)
    live.go.set()
    until(lambda: live.shown()[1]["unjudged"] == 0)
    assert live.digests() == [first, second, third] and live.shown()[1]["lost"] == 0


@pytest.mark.parametrize("how", ["replaced", "removed", "rewritten with fewer bytes"])
def test_a_content_that_is_gone_before_it_was_secured_is_told_as_lost(live, how):
    live.start(quietSeconds=2)
    ready(live)
    live.publish("part.bmp", 1)
    until(lambda: live.shown()[1]["unsecured"] == 1)
    path = live.folder / "part.bmp"
    if how == "replaced":
        live.publish("part.bmp", 2)
    elif how == "removed":
        path.unlink()
    else:
        path.write_bytes(picture(1)[:40])
    status, told = until(lambda: (found := live.shown())[1]["lost"] == 1 and found[0]["replacedPhotos"]["count"] and found)
    lost, = status["replacedPhotos"]["recent"]
    assert lost["name"] == "part.bmp" and lost["receivedAt"] < lost["replacedAt"]
    assert (lost["removed"], lost["cause"]) == (how == "removed", "rewritten")
    if how == "replaced":
        idle(live)
        assert live.shown()[1]["seen"] == 2 and len(live.judged) == 1


def test_a_file_that_is_still_written_or_gets_another_name_is_no_loss(live):
    live.start(quietSeconds=1)
    ready(live)
    data = picture(1)
    with (live.folder / "slow.bmp").open("wb") as stream:
        for part in (data[:60], data[60:120], data[120:]):
            stream.write(part)
            stream.flush()
            until(lambda: live.shown()[1]["unsecured"] == 1)
            time.sleep(3 * LOOK)
    live.publish("before.bmp", 2)
    until(lambda: live.shown()[1]["unsecured"] == 2 or len(live.judged) == 1 and live.shown()[1]["unsecured"] == 1)
    os.rename(live.folder / "before.bmp", live.folder / "after.bmp")
    until(lambda: len(live.judged) == 2 and live.shown()[1]["unsecured"] == 0)
    status, told = live.shown()
    assert (told["seen"], told["lost"], status["total"]) == (2, 0, 2)


def test_a_restart_in_the_backlog_goes_on_without_a_second_verdict(live):
    live.start()
    ready(live)
    live.pace[0] = .05
    sent = [live.publish(f"{number:03}.bmp", number) for number in range(40)]
    until(lambda: 5 < len(live.judged) < 40)
    live.restart()
    again = live.publish("later.bmp", 500)
    until(lambda: len(live.digests()) == 41)
    idle(live)
    assert sorted(live.digests()) == sorted([*sent, again])
    assert live.shown()[0]["duplicateFrames"]["skipped"] == 0
    with decision_records.connection(store.v2_dir(live.project)) as db:
        assert db.execute("select count(*) from mes.decisions").fetchone()[0] == 41


def test_a_service_that_ends_between_the_two_files_makes_no_second_record(live):
    """The photo is in the inspection, and its row in the queue was not deleted."""
    drop, broken = watch._drop, []

    def dropped(queue, row, commit=True):
        if row["name"] == "part.bmp" and not broken:
            broken.append(1)
            raise sqlite3.OperationalError("database is locked")
        return drop(queue, row, commit)

    live.monkeypatch.setattr(watch, "_drop", dropped)
    live.monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", .05)
    live.start()
    ready(live)
    live.publish("part.bmp", 1)
    until(lambda: broken and live.judged)
    until(lambda: live.shown()[1]["unjudged"] == 0 and live.shown()[0]["processed"] == 1)
    status, told = live.shown()
    assert (status["total"], status["duplicateFrames"]["skipped"], told["seen"], len(live.judged)) == (1, 0, 1, 1)


def test_the_backlog_is_judged_oldest_first(live):
    live.start()
    ready(live)
    live.go.clear()
    sent = []
    for number, name in enumerate(["z", "m", "a", "k", "b", "x"]):
        sent.append(live.publish(name + ".bmp", number))
        time.sleep(2.5 * LOOK)
    until(lambda: live.shown()[1]["unjudged"] == 6)
    live.go.set()
    until(lambda: len(live.judged) == 6)
    assert live.judged == sent


def test_a_pause_ends_the_looks_beside_the_judging(live):
    live.start()
    ready(live)
    live.go.clear()
    live.publish("a.bmp", 1)
    until(lambda: live.shown()[1]["unjudged"] == 1)
    live.api.post(live.run + "/watch/pause").raise_for_status()
    live.publish("b.bmp", 2)
    time.sleep(QUIET + 6 * LOOK)
    told = live.shown()[1]
    assert (told["seen"], told["unsecured"], told["unjudged"], told["behind"]) == (1, 0, 1, False)
    live.go.set()
    live.api.post(live.run + "/watch/resume").raise_for_status()
    until(lambda: len(live.judged) == 2)


def test_a_repaired_folder_is_looked_into_again_after_one_restart_by_a_person(live):
    """A page that is open on a stopped watch starts its worker. What that one saw of the wrong folder is no fault later."""
    live.start()
    live.publish("before.bmp", 1)
    ready(live)
    away = live.folder.with_name("away")
    live.folder.rename(away)
    live.folder.mkdir()
    until(lambda: live.api.get(live.run).json()["state"] == "failed")
    end = time.monotonic() + 10 * LOOK
    while time.monotonic() < end:
        assert live.api.get(live.run).json()["state"] == "failed"   # and each of these reads may begin a worker
        time.sleep(LOOK / 2)
    live.folder.rmdir()
    away.rename(live.folder)
    live.api.post(live.run + "/watch/resume").raise_for_status()
    end = time.monotonic() + 20 * LOOK
    while time.monotonic() < end:
        status = live.api.get(live.run).json()
        assert status["state"] == "running", status.get("stopReason")
        time.sleep(LOOK / 2)
    after = live.publish("after.bmp", 2)
    until(lambda: after in live.judged)


def test_an_inspection_of_the_earlier_version_goes_on_with_what_it_had_found(live):
    """What stood in the file of the inspection moves once: finished files stay finished, a waiting copy is judged."""
    live.start(publication="rename", quietSeconds=60)
    ready(live)
    live.publish("kept.bmp", 1)
    until(lambda: any((live.root / watch.SPOOL).glob("*")))
    live.app.state.inspection_shutdown.set()
    until(lambda: live.root not in inspection._workers)
    with closing(sqlite3.connect(live.root / "run.sqlite")) as db, db:
        db.execute("attach database ? as own", (str(live.root / watch_journal.FILE),))
        for statement in (watch._COPY | {"mark": "text", "returned": "integer", "absent": "integer", "access": "text"}).items():
            if statement[0] not in {row[1] for row in db.execute("pragma main.table_info(arrivals)")}:
                db.execute(f"alter table main.arrivals add column {' '.join(statement)}")
        names = ",".join(row[1] for row in db.execute("pragma own.table_info(arrivals)"))
        db.execute(f"insert into main.arrivals({names}) select {names} from own.arrivals")
    (live.root / watch_journal.FILE).unlink()
    before = live.shown()[1]
    assert (before["seen"], before["unjudged"]) == (None, 1)
    live.app.state.inspection_shutdown.clear()
    live.api.get(live.run).raise_for_status()
    until(lambda: live.shown()[1]["seen"] == 1 and live.shown()[1]["unjudged"] == 1)
    live.api.post(live.run + "/cancel").raise_for_status()
    until(lambda: live.shown()[0]["state"] == "aborted")
    assert live.digests() == [hashlib.sha256(picture(1)).hexdigest()]


def test_the_fields_say_since_when_a_watch_is_behind_and_the_limit_is_a_setting(live):
    live.start()
    ready(live)
    assert live.shown()[1] | dict(lastLookAt=None) == dict(
        seen=0, unsecured=0, unjudged=0, oldestWaitingAt=None, lastLookAt=None, receivedPerMinute=None, finishedPerMinute=None,
        lost=0, behindLimitSeconds=300, behind=False)
    live.go.clear()
    live.publish("a.bmp", 1)
    told = until(lambda: (found := live.shown()[1])["unjudged"] == 1 and found)
    oldest = told["oldestWaitingAt"]
    live.publish("b.bmp", 2)
    until(lambda: live.shown()[1]["unjudged"] == 2)
    assert live.shown()[1]["oldestWaitingAt"] == oldest
    url = live.base + "/operations-status"
    source, = live.api.get(url).raise_for_status().json()["watches"]
    assert source["watchProgress"]["unjudged"] == 2 and not source["watchProgress"]["behind"]
    assert live.api.put(url + "/watch-limit", json=dict(seconds=59)).status_code == 422
    assert live.api.put(url + "/watch-limit", json=dict(seconds=60, expected=120)).json()["code"] == "watch_limit_changed"
    live.api.put(url + "/watch-limit", json=dict(seconds=60, expected=300)).raise_for_status()
    status = live.api.get(url).json()
    assert status["watchBehindLimitSeconds"] == status["watches"][0]["watchProgress"]["behindLimitSeconds"] == 60
    with inspection.connection(live.root) as db:
        state, intake = store.metadata(live.project)[0], watch_journal.snapshot(live.root)
        since = min(row[0] for row in db.execute("select receivedAt from snapshots"))
        late = [watch_progress.view(db, live.root, state, intake, running=running, now=since + age)["behind"]
                for running, age in ((True, 59), (True, 61), (False, 61))]
    assert late == [False, True, False]


def test_the_pace_is_told_once_there_is_one():
    pace = watch_progress.Pace()
    pace.came(3)
    assert pace.rates() == (None, None)
    pace.began -= 60
    pace.done()
    assert pace.rates() == (3., 1.)
    pace.began -= 1000
    assert pace.rates() == (.6, .2)   # over the last five minutes


def test_a_watch_that_is_behind_is_told_once_without_a_page_and_again_after_it_caught_up(live):
    from backend.api.v2 import alert_mail, notice_body, operations_status
    live.monkeypatch.setenv("MODU_SMTP_HOST", "localhost")
    live.monkeypatch.setenv("MODU_SMTP_FROM", "notice@" + "local.invalid")
    live.start()
    ready(live)
    directory = store.v2_dir(live.project)
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.hook values(1,'unused','test')")
        db.execute("insert into mes.mail_route values(1,'[]','test','')")

    def told(at):
        operations_status.queue_alerts(live.project, now=at)
        with decision_records.connection(directory) as db:
            return [[body for raw, in db.execute(f"select body from mes.{table} order by id")
                     if (body := json.loads(raw)).get("type") == "watch_behind"] for table in ("outbox", "mail_outbox")]

    live.go.clear()
    live.publish("a.bmp", 1)
    until(lambda: live.shown()[1]["unjudged"] == 1)
    since = watch_journal_oldest(live)
    assert told(since + 299) == [[], []]
    (notice,), (mail,) = told(since + 301)
    assert [len(kind) for kind in told(since + 500)] == [1, 1], "one notice for one delay"
    assert [len(kind) for kind in told(since + 200)] == [1, 1], "around the limit it does not end"
    told(since + 301)
    assert (notice["waiting"], notice["lost"], notice["limitSeconds"]) == (1, 0, 300)
    assert notice_body.alert(notice) == notice and notice["message"] == operations_status.BEHIND_MESSAGE
    text = message_from_bytes(alert_mail.compose(directory, mail, 1, ["a"]), policy=policy.default).get_content()
    assert "폴더 감시 지연" in text and "기다리는 사진: 1장" in text and "실시간 검사 폴더 cam" in text
    live.go.set()
    until(lambda: live.shown()[1]["unjudged"] == 0)
    told(time.time())
    live.go.clear()
    live.publish("b.bmp", 2)
    until(lambda: live.shown()[1]["unjudged"] == 1)
    assert [len(kind) for kind in told(watch_journal_oldest(live) + 301)] == [2, 2]
    live.api.post(live.run + "/watch/pause").raise_for_status()
    assert not live.api.get(live.base + "/operations-status").json()["watches"][0]["watchProgress"]["behind"]


def watch_journal_oldest(live):
    from datetime import datetime
    return datetime.fromisoformat(live.shown()[1]["oldestWaitingAt"]).timestamp()


def test_the_first_page_names_the_watch_whose_oldest_photo_waits_longest(tmp_path, monkeypatch):
    """Two watches of one project, and a model that hangs. The page is asked 400 s later than the clock says; the limit is 300 s."""
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.tests.test_api_v2 import create

    folders = {name: tmp_path / "share" / name for name in ("one", "two")}
    for folder in folders.values():
        folder.mkdir(parents=True)
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {name: str(folder) for name, folder in folders.items()}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path / "share"))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state" / "user"))
    monkeypatch.setattr(routes, "_model", lambda *a, **kw: None)
    monkeypatch.setattr(inspection, "Detector", lambda *a: object())
    go, late = threading.Event(), [0]
    monkeypatch.setattr(home_summary, "time", SimpleNamespace(time=lambda: time.time() + late[0]))

    def predict(*_, **__):
        assert go.wait(120)
        return dict(verdict="REVIEW", reason="low_confidence", confidence=.5, boxes=[])

    monkeypatch.setattr(routes, "_predict", predict)
    app = create_app(project_dir=str(tmp_path / "state" / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        try:
            pid = create(api, task="detection")
            mark_designated(tmp_path / "state" / "projects", pid, "test")
            runs = {name: api.post(f"/api/v2/projects/{pid}/models/test/inspections/watch",
                                   json={"folder": name, "quietSeconds": .3, "maxAttempts": 2}).raise_for_status().json()["id"]
                    for name in folders}

            def behind():
                item, = api.get("/api/v2/home").raise_for_status().json()["items"]
                return item["watchBehind"]

            def publish(name, number):
                (folders[name] / "next.tmp").write_bytes(picture(number))
                os.replace(folders[name] / "next.tmp", folders[name] / f"{number}.bmp")

            late[0] = 400
            assert behind() is None, "nothing waits"
            publish("two", 1)
            told = until(behind)
            assert (told["count"], told["inputId"], told["inputName"], told["waiting"]) == (1, runs["two"], "two", 1)
            oldest = told["oldestWaitingAt"]
            assert set(told) == {"count", "inputId", "inputName", "waiting", "oldestWaitingAt", "receivedPerMinute",
                                 "finishedPerMinute"} and str(tmp_path) not in json.dumps(told)
            publish("one", 2)
            told = until(lambda: (found := behind())["count"] == 2 and found)
            assert (told["inputId"], told["inputName"], told["oldestWaitingAt"]) == (runs["two"], "two", oldest)
            late[0] = 0
            assert behind() is None, "photos wait, and for less than the limit"
            go.set()
            late[0] = 400
            until(lambda: behind() is None)
        finally:
            go.set()


class Stop(BaseException):
    """The service ends here."""


@pytest.mark.parametrize("mode", ["settled", "rename", "marker"])
def test_a_stop_at_any_step_leaves_no_photo_that_is_neither_judged_nor_counted(tmp_path, monkeypatch, mode):
    """Every commit, every written file and every removed copy is a step. The service ends before it, and once after the
    last one; the camera takes its photo away meanwhile."""
    from pathlib import Path
    data, left = picture(7), [None]
    now = SimpleNamespace(at=10000.)
    monkeypatch.setattr(watch, "time", SimpleNamespace(time=lambda: now.at))

    def counted(original):
        def step(*args, **kwargs):
            if left[0] is not None:
                if left[0] == 0:
                    raise Stop
                left[0] -= 1
            return original(*args, **kwargs)
        return step

    # sqlite3 hands ``commit`` of a subclass to Python; the inspection file is opened with the same class here
    monkeypatch.setattr(watch_journal.Journal, "commit", counted(sqlite3.Connection.commit), raising=False)
    for name in ("write_bytes", "unlink"):
        monkeypatch.setattr(Path, name, counted(getattr(Path, name)))
    monkeypatch.setattr(os, "link", counted(os.link))

    def run(root, folder):
        db = sqlite3.connect(root / "run.sqlite", factory=watch_journal.Journal)
        db.row_factory = sqlite3.Row
        if not db.execute("select 1 from sqlite_master").fetchone():
            db.execute("create table photos(id integer primary key,name text,result text)")
            watch.initialize(db)
            watch.ensure_seen(db)
            watch._ensure_frames(db)
            watch._ensure_publications(db)
        journal = watch_journal.open_for(root, db)
        watch.clean_spool(root, db, journal)
        options = watch.Watch(folder="input", publication=mode, quietSeconds=5).model_dump()

        def look(after):
            now.at += after
            fd = os.open(folder, os.O_DIRECTORY)
            try:
                watch.scan_folder(root, journal, ".", options, {".bmp"}, 10000, fd, None, 0, None, None, 0, None)
            finally:
                os.close(fd)
            watch.admit_portion(root, db, journal, 10000, None, None, 8, None)
        return db, journal, look

    steps, ended = 0, False
    while not ended:
        root, folder = tmp_path / f"run{steps}", tmp_path / f"camera{steps}"
        root.mkdir()
        folder.mkdir()
        left[0] = None
        photo = folder / "part.bmp"
        db, journal, look = run(root, folder)
        photo.write_bytes(data)
        if mode == "marker":
            (folder / "part.bmp.ready").touch()
        left[0] = steps
        try:
            look(0)
            look(6)
            ended = True
        except Stop:
            pass
        left[0] = None
        for connection in (journal, db):
            connection.rollback()
            connection.close()
        with closing(sqlite3.connect(root / "intake.sqlite")) as other:
            found = other.execute("select count(*) from arrivals").fetchone()[0]
        photo.unlink()
        db, journal, look = run(root, folder)
        look(6)
        look(6)
        told = watch_progress.view(db, root, {}, watch_journal.snapshot(root), running=True, now=now.at)
        judged = [row[0] for row in db.execute("select digest from snapshots where digest is not null")]
        where = (mode, steps, told, judged)
        assert (told["seen"], told["unsecured"], len(judged) + told["lost"]) == (found, 0, found), where
        if judged:
            assert judged == [hashlib.sha256(data).hexdigest()] and any(
                path.read_bytes() == data for path in root.iterdir() if path.name.isdigit()), where
        copied = any(p.read_bytes() == data for p in root.glob("**/*") if p.is_file())
        assert judged or not found or not copied, where   # lost only where no whole copy is left
        for connection in (journal, db):
            connection.close()
        steps += 1
    assert steps > 6


def test_a_changed_file_of_the_inspection_is_no_verdict_and_its_photo_is_judged_when_it_comes_again(live):
    """Z7, with the counts of the pages and the record: the other bytes stand under no name."""
    original, swapped = watch.admit_portion, []

    def swap(root, *args, **kwargs):
        taken = original(root, *args, **kwargs)
        if taken and not swapped:
            swapped.append(True)
            (root / "1").write_bytes(picture(99))
        return taken

    live.monkeypatch.setattr(watch, "admit_portion", swap)
    live.start()
    first = live.publish("one.bmp", 1)
    until(lambda: live.shown()[1]["lost"] == 1)
    row = live.api.get(live.run + "/photos/1")
    status, told = live.shown()
    assert status["replacedPhotos"]["recent"][0]["cause"] == "changed" and told["unjudged"] == 0
    assert row.status_code in (404, 405, 422) or row.json().get("reason") == watch.CHANGED
    live.publish("again.bmp", 1)
    until(lambda: live.judged)
    idle(live)
    assert live.judged == [first]
    with decision_records.connection(store.v2_dir(live.project)) as db:
        records = [json.loads(body) for body, in db.execute("select body from mes.decisions order by id")]
    assert [(r["photoHash"], r["verdict"], r["reasons"]) for r in records][0] == (None, "재검", [watch.CHANGED])
    assert records[1]["photoHash"] == first
