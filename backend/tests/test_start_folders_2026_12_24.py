"""What the two start pages and the copy part say about a server folder (``folder_facts``): real folders, whose names
have spaces and Korean letters, and the registry an administrator fills."""
import json
import logging
import os
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from backend.api.v2 import folder_facts, inspection, inspection_folders, label_exchange, store
from backend.api.v2.errors import ApiV2Error
from backend.engine.job_store import ledger
from backend.tests.folder_admin import admin_client
from backend.tests.test_api_v2 import create, png, server  # noqa: F401  (fixture)
from backend.tests.test_inspection_runs import terminal
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401  (fixture)
from backend.tests.test_v2_label_import_duplicates import coco, originals

REGISTRY = "/api/v2/server/inspection-folders"


@pytest.fixture
def site(server, tmp_path, monkeypatch):  # noqa: F811
    app, api = server
    (tmp_path / "data/projects").mkdir(parents=True)
    shares = tmp_path / "공유 폴더"
    shares.mkdir()
    monkeypatch.setattr(app.state, "project_dir", str(tmp_path / "data/projects"))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(shares))
    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)
    # The inspections here only have to read their folder.
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *args, **kwargs: dict(
        prediction="종류", confidence=1.0, verdict=None))
    return app, api, admin_client(app), shares


def register(admin, folder, name, output=None):
    for path in filter(None, (folder, output)):
        path.mkdir(exist_ok=True)
    reply = admin.post(REGISTRY, json=dict(name=name, input=str(folder), output=str(output) if output else None))
    assert reply.status_code == 201, reply.text
    return reply.json()["id"]


def listed(api, project):
    reply = api.get(f"/api/v2/projects/{project}/inspection-folders")
    assert reply.status_code == 200, reply.text
    return {item["name"]: item for item in reply.json()["inputs"]}


def counted(api, project, folder):
    reply = api.get(f"/api/v2/projects/{project}/inspection-folders/photos", params=dict(folder=folder))
    assert reply.status_code == 200, reply.text
    answer = reply.json()
    assert datetime.fromisoformat(answer.pop("countedAt")).tzinfo
    return answer


def files(folder, names, content=b"0"):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_bytes(content)


def test_the_list_names_each_input_folder_beside_the_three_older_fields(site):
    _, api, admin, shares = site
    register(admin, shares / "1라인 입고 사진", "1라인 입고", shares / "1라인 복사")
    register(admin, shares / "2라인 입고 사진", "2라인 입고")
    project = create(api)
    reply = api.get(f"/api/v2/projects/{project}/inspection-folders").json()
    assert (reply["input"], reply["output"], reply["outputNames"]) == (["1라인 입고", "2라인 입고"], ["1라인 입고"], {})
    assert reply["inputs"] == [
        dict(name="1라인 입고", path=str(shares / "1라인 입고 사진"), unreadable=False, training=False, output=True),
        dict(name="2라인 입고", path=str(shares / "2라인 입고 사진"), unreadable=False, training=False, output=False)]


def test_the_count_follows_the_rules_of_the_folder_inspection(site):
    _, api, admin, shares = site
    folder = shares / "3라인 입고 사진"
    register(admin, folder, "3라인 입고")
    project = create(api)
    # An empty folder was counted: 0 is an answer here.
    assert counted(api, project, "3라인 입고") == dict(photos=0, photosMore=False, unreadable=False, tooMany=False)
    files(folder, ("앞 면 1.png", "2.JPG", ".숨김.png", "메모.txt", "3.png.ready"))
    files(folder / "오후 근무" / "2차", ("4.tif",))
    (folder / "link.png").symlink_to(folder / "2.JPG")
    (folder / "linked").symlink_to(folder / "오후 근무", target_is_directory=True)
    (folder / "folder.png").mkdir()
    fd = os.open(folder, os.O_RDONLY)
    try:
        read = [stream.read() for _, stream in inspection.folder_sources(fd)]
    finally:
        os.close(fd)
    assert counted(api, project, "3라인 입고") == dict(photos=4, photosMore=False, unreadable=False, tooMany=False)
    assert len(read) == 4
    missing = api.get(f"/api/v2/projects/{project}/inspection-folders/photos", params=dict(folder="없는 폴더"))
    assert missing.status_code == 404


def test_the_count_stops_at_its_limit_of_files(site):
    _, api, admin, shares = site
    folder = shares / "많은 사진"
    register(admin, folder, "많은 사진")
    project = create(api)
    files(folder, (f"{number}.png" for number in range(5_000)))
    assert counted(api, project, "많은 사진") == dict(photos=5_000, photosMore=False, unreadable=False, tooMany=False)
    files(folder / "하위", ("마지막.png",))
    assert counted(api, project, "많은 사진") == dict(photos=5_000, photosMore=True, unreadable=False, tooMany=True)
    assert folder_facts.COUNT_PHOTOS == inspection.MAX_INSPECTION_FILES


def test_a_count_that_ran_out_of_time_at_the_limit_proves_nothing(site, monkeypatch):
    """Exactly as many photos as an inspection accepts, and the time is over before the listing: it may be the last one."""
    _, api, admin, shares = site
    folder = shares / "가득 찬 폴더"
    register(admin, folder, "가득 찬 폴더")
    project = create(api)
    files(folder, (f"{number}.png" for number in range(3)))
    monkeypatch.setattr(folder_facts, "COUNT_PHOTOS", 3)
    entries = folder_facts._entries

    def then_slow(*args):
        yield from entries(*args)
        time.sleep(.3)
        yield False     # one more entry, no photo

    monkeypatch.setattr(folder_facts, "_entries", then_slow)
    monkeypatch.setattr(folder_facts, "COUNT_SECONDS", .2)
    assert counted(api, project, "가득 찬 폴더") == dict(photos=3, photosMore=True, unreadable=False, tooMany=False)


class Slow:
    """The entries of a folder on a slow drive."""
    def __init__(self, path, pause):
        self.entries, self.pause = os._scandir_of_the_test(path), pause

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.entries.close()

    def __iter__(self):
        for entry in self.entries:
            time.sleep(self.pause)
            yield entry


@pytest.mark.parametrize("pause,reached", [(.1, True), (4, False)])
def test_the_count_stops_at_its_limit_of_time(site, monkeypatch, pause, reached):
    """A slow drive gives the number reached. A drive that answers nothing in time gives no number, never 0."""
    _, api, admin, shares = site
    folder = shares / "느린 폴더"
    register(admin, folder, "느린 폴더")
    project = create(api)
    files(folder, (f"{number}.png" for number in range(100)))
    monkeypatch.setattr(os, "_scandir_of_the_test", os.scandir, raising=False)
    monkeypatch.setattr(folder_facts, "os", SimpleNamespace(**{**vars(os), "scandir": lambda path: Slow(path, pause)}))
    started = time.monotonic()
    answer = counted(api, project, "느린 폴더")
    assert time.monotonic() - started < 3.5
    assert answer["photosMore"] and not answer["unreadable"] and not answer["tooMany"]
    assert 5 <= answer["photos"] <= 20 if reached else answer["photos"] is None
    # Its thread must not outlive the replaced listing.
    deadline = time.monotonic() + 6
    while folder_facts._asked and time.monotonic() < deadline:
        time.sleep(.05)
    assert not folder_facts._asked


def test_a_folder_that_does_not_answer_holds_up_neither_the_list_nor_the_registry(site, monkeypatch):
    _, api, admin, shares = site
    register(admin, shares / "끊긴 드라이브", "끊긴 드라이브")
    register(admin, shares / "2라인 입고 사진", "2라인 입고")
    project = create(api)
    original = folder_facts.folders.open_directory

    broken = [True]

    def hanging(path, *args, **kwargs):
        if broken and "끊긴" in str(path):
            time.sleep(4)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(folder_facts.folders, "open_directory", hanging)
    started = time.monotonic()
    rows = listed(api, project)
    assert time.monotonic() - started < 3.5
    assert rows["끊긴 드라이브"]["unreadable"] and not rows["2라인 입고"]["unreadable"]
    # Asked again while the first question is open: it is joined, not asked a second time.
    listed(api, project)
    assert len([thread for thread in threading.enumerate() if thread.name == "server-folder"]) <= 1
    broken.clear()
    deadline = time.monotonic() + 6
    while folder_facts._asked and time.monotonic() < deadline:
        time.sleep(.05)
    assert not listed(api, project)["끊긴 드라이브"]["unreadable"]


SILENT = dict(photos=None, photosMore=True, unreadable=True, tooMany=False)


@pytest.fixture
def drive(site, monkeypatch):
    """One folder with two photos whose opening waits as long as ``stuck`` holds an event."""
    _, api, admin, shares = site
    register(admin, shares / "네트워크 드라이브", "네트워크 드라이브")
    files(shares / "네트워크 드라이브", ("1.png", "2.png"))
    project = create(api)
    opened, stuck, released = [], [], threading.Event()
    original = folder_facts.folders.open_directory

    def opening(*args, **kwargs):
        opened.append(args)
        if stuck:
            released.wait(30)
        return original(*args, **kwargs)

    monkeypatch.setattr(folder_facts.folders, "open_directory", opening)
    monkeypatch.setattr(folder_facts, "COUNT_SECONDS", .1)
    monkeypatch.setattr(folder_facts, "ANSWER_SECONDS", .1)
    monkeypatch.setattr(folder_facts, "_reported", set())
    yield SimpleNamespace(api=api, project=project, opened=opened, stuck=stuck, released=released,
                          count=lambda: counted(api, project, "네트워크 드라이브"),
                          unreadable=lambda: listed(api, project)["네트워크 드라이브"]["unreadable"])
    released.set()
    deadline = time.monotonic() + 10
    while folder_facts._asked and time.monotonic() < deadline:
        time.sleep(.02)
    assert not folder_facts._asked


def test_a_drive_that_works_again_is_not_held_by_the_question_that_hangs(drive, monkeypatch):
    monkeypatch.setattr(folder_facts, "JOIN_SECONDS", 3)
    drive.stuck.append(True)
    assert drive.count() == SILENT and drive.unreadable()
    assert len(drive.opened) == 2      # one for the count, one for the list
    drive.stuck.clear()                # it works again, and the two threads still hang
    assert drive.count() == SILENT     # joined: the question is new
    assert len(drive.opened) == 2
    time.sleep(3)
    assert drive.count() == dict(photos=2, photosMore=False, unreadable=False, tooMany=False)
    assert not drive.unreadable()
    assert not drive.released.is_set()


def test_a_folder_that_never_answers_gets_a_small_number_of_threads(drive, monkeypatch):
    monkeypatch.setattr(folder_facts, "JOIN_SECONDS", 0)
    drive.stuck.append(True)
    for _ in range(folder_facts.OPEN_QUESTIONS + 3):
        assert drive.count() == SILENT
    assert drive.unreadable()
    assert len(drive.opened) == folder_facts.OPEN_QUESTIONS
    drive.stuck.clear()
    drive.released.set()               # the threads return, and with them the right to ask
    deadline = time.monotonic() + 10
    while folder_facts._asked and time.monotonic() < deadline:
        time.sleep(.02)
    assert drive.count()["photos"] == 2 and not drive.unreadable()


def test_a_question_that_does_not_start_is_forgotten(drive, monkeypatch):
    class NoThread(threading.Thread):
        def start(self):
            raise RuntimeError("can't start new thread")

    with monkeypatch.context() as patch:
        patch.setattr(folder_facts, "Thread", NoThread)
        assert drive.count() == SILENT and drive.unreadable()
        assert not folder_facts._asked
    assert drive.count()["photos"] == 2 and not drive.unreadable()


def test_an_unknown_error_is_never_taken_for_an_open_folder(drive, monkeypatch, caplog):
    def changed(path, kind, *, allowed, own):
        """As if another change gave the function a new argument."""

    with monkeypatch.context() as patch:
        patch.setattr(folder_facts.folders, "open_directory", changed)
        with caplog.at_level(logging.WARNING, logger=folder_facts.__name__):
            for _ in range(2):
                assert drive.count() == dict(photos=None, photosMore=False, unreadable=True, tooMany=False)
                assert drive.unreadable()
    assert len([record for record in caplog.records if record.name == folder_facts.__name__]) == 1
    assert drive.count()["photos"] == 2 and not drive.unreadable()


@pytest.mark.parametrize("case", ["removed", "permission", "below"])
def test_a_folder_that_cannot_be_opened_has_no_number(site, monkeypatch, case):
    _, api, admin, shares = site
    folder = shares / "닫힌 폴더"
    register(admin, folder, "닫힌 폴더")
    project = create(api)
    files(folder, ("1.png",))
    if case == "removed":
        (folder / "1.png").unlink()
        folder.rmdir()
    else:
        # Refused for the opened folder itself or for one inside it, also when the suite runs with all permissions.
        (folder / "안쪽").mkdir()
        refused = "닫힌 폴더" if case == "permission" else "안쪽"
        original = os.open

        def denied(path, *args, **kwargs):
            if path == refused:
                raise PermissionError("private-path")
            return original(path, *args, **kwargs)

        monkeypatch.setattr(os, "open", denied)
    assert listed(api, project)["닫힌 폴더"]["unreadable"] is (case != "below")
    assert counted(api, project, "닫힌 폴더") == dict(photos=None, photosMore=False, unreadable=True, tooMany=False)


def test_a_folder_with_the_products_data_below_it_has_no_number(site, monkeypatch):
    """The inspection refuses such a folder (``folder_sources``), so the page may not offer its photos."""
    _, api, admin, shares = site
    source = shares / "1라인 입고 사진"
    files(source, ("1.png",))
    files(source / "연결된 폴더", ("2.png",))
    register(admin, source, "1라인 입고")
    project = create(api)
    assert counted(api, project, "1라인 입고")["photos"] == 2
    mounted, holds = os.stat(source / "연결된 폴더"), inspection_folders._Own.holds
    monkeypatch.setattr(inspection_folders._Own, "holds",
                        lambda self, fd: os.path.samestat(os.fstat(fd), mounted) or holds(self, fd))
    assert counted(api, project, "1라인 입고") == dict(photos=None, photosMore=False, unreadable=True, tooMany=False)


def test_only_an_administrator_sees_the_path(team, tmp_path_factory, monkeypatch):  # noqa: F811
    app, admin = team
    shares = tmp_path_factory.mktemp("shares") / "공유 폴더"
    shares.mkdir()
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(shares))
    admin.headers.update(login(admin, "admin"))
    register(admin, shares / "1라인 입고 사진", "1라인 입고")
    files(shares / "1라인 입고 사진", ("1.png", "2.png"))
    project = create(admin)
    assert listed(admin, project)["1라인 입고"]["path"] == str(shares / "1라인 입고 사진")
    member = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    for role in ("manager", "inspector", "viewer"):
        assert admin.put(f"/api/v2/projects/{project}/access/assignment", json=dict(userId=member, role=role)).is_success
        with TestClient(app, base_url=ORIGIN) as other:
            other.headers.update(login(other, "member"))
            reply = other.get(f"/api/v2/projects/{project}/inspection-folders")
            assert str(shares) not in reply.text
            assert reply.json()["inputs"][0]["path"] is None
            # The number of photos is for everybody who may read the project.
            assert counted(other, project, "1라인 입고") == dict(photos=2, photosMore=False, unreadable=False, tooMany=False)


def test_the_assistant_never_hands_a_path_to_its_provider(site, tmp_path):
    from backend.assistant.runtime import Runtime

    app, api, admin, shares = site
    register(admin, shares / "1라인 입고 사진", "1라인 입고")
    raw = api.get(f"/api/v2/projects/{create(api)}/inspection-folders").json()
    assert raw["inputs"][0]["path"]
    runtime = Runtime(app, tmp_path / "assistant")
    assert "inspection_folder_photos" not in runtime.entries
    seen = runtime.compact(dict(aliases={}, alias_values={}), dict(raw, input=[], output=[]))
    assert "inputs" not in seen and "공유" not in str(seen)


def bring_in(api, project, folder, **options):
    url = f"/api/v2/projects/{project}/label-imports/folder"
    body = {**dict(folder=folder, format="folders", reviewed=False), **options}
    preview = api.post(url, json=body)
    assert preview.status_code == 200, preview.text
    return url, dict(body, previewToken=preview.json()["preview"]["previewToken"])


@pytest.mark.parametrize("labelled", [True, False])
def test_the_folder_of_the_training_photos_is_known_by_its_identity(site, labelled):
    _, api, admin, shares = site
    folder = shares / "학습 사진 모음"
    identifier = register(admin, folder, "학습 사진")
    register(admin, shares / "1라인 입고 사진", "1라인 입고")
    files(folder / "흠집" if labelled else folder, ("앞 1.png",), png())
    project, second = create(api), create(api, "다른 프로젝트")
    url, body = bring_in(api, project, "학습 사진")
    # A preview brings in nothing.
    assert listed(api, project)["학습 사진"]["training"] is False
    done = api.post(url, json=body)
    assert done.status_code == 200 and done.json()["job"], done.text
    assert {name: item["training"] for name, item in listed(api, project).items()} == {"학습 사진": True, "1라인 입고": False}
    assert listed(api, second)["학습 사진"]["training"] is False

    # Another name for the same folder keeps the mark; the same name for another folder does not get it.
    assert admin.patch(f"{REGISTRY}/{identifier}", json=dict(name="예전 학습 사진")).is_success
    register(admin, shares / "새 폴더", "학습 사진")
    rows = listed(api, project)
    assert rows["예전 학습 사진"]["training"] is True and rows["학습 사진"]["training"] is False
    # Not only while it can be opened.
    folder.rename(shares / "옮긴 폴더")
    row = listed(api, project)["예전 학습 사진"]
    assert row["unreadable"] and row["training"] is True
    # Another folder at the same path is not the folder the photos came from, and nobody confirmed what it is.
    folder.mkdir()
    assert listed(api, project)["예전 학습 사진"]["training"] is None


def test_labels_for_photos_the_project_already_has_are_no_import_of_photos(site):
    _, api, admin, shares = site
    folder = shares / "이름표 모음"
    register(admin, folder, "이름표 모음")
    files(folder, ("a.png",), png())
    (folder / "labels.json").write_bytes(coco(["a.png"]))
    project = create(api, "검출", "detection")
    originals(api, f"/api/v2/projects/{project}", [("a.png", png())])
    url, body = bring_in(api, project, "이름표 모음", format="coco", reviewed=True, duplicatePolicy="attach")
    done = api.post(url, json=body)
    assert done.status_code == 200 and done.json()["job"]["import"]["added"] == 0, done.text
    assert listed(api, project)["이름표 모음"]["training"] is False


@pytest.mark.parametrize("policy", ["add", "skip", "attach"])
def test_the_added_photos_decide_and_not_the_policy_of_the_import(site, monkeypatch, policy):
    app, api, admin, shares = site
    register(admin, shares / "학습 사진 모음", "학습 사진")
    project = create(api)
    request, options = SimpleNamespace(app=app), SimpleNamespace(folder="학습 사진", duplicatePolicy=policy)

    def finish(added):
        with monkeypatch.context() as patch:
            patch.setattr(store, "job_entry", lambda *_: dict(kind="import", added=added))
            inspection_folders.record_import(request, dict(id=project), options, "job")
        return listed(api, project)["학습 사진"]["training"]

    assert finish(0) is False
    assert finish(3) is True
    # A later import from there that adds nothing takes nothing back.
    assert finish(0) is True


@pytest.mark.parametrize("stored", [True, False])
def test_an_import_that_fails_after_it_stored_photos_marks_the_folder(site, monkeypatch, stored):
    _, api, admin, shares = site
    register(admin, shares / "학습 사진 모음", "학습 사진")
    files(shares / "학습 사진 모음", ("앞 1.png",), png())
    project = create(api)
    url, body = bring_in(api, project, "학습 사진")
    run = label_exchange.run

    def fails(*args, **kwargs):
        if stored:
            run(*args, **kwargs)
        raise ApiV2Error(500, "an_error_of_another_change", "사진을 추가한 뒤의 오류")

    monkeypatch.setattr(label_exchange, "run", fails)
    reply = api.post(url, json=body)
    assert (reply.status_code, reply.json()["code"]) == (500, "an_error_of_another_change")
    assert listed(api, project)["학습 사진"]["training"] is stored


@pytest.mark.parametrize("error", [ApiV2Error(404, "not_found", "작업 없음"),
                                   ApiV2Error(503, "storage_unavailable", "저장소 오류"), OSError("disk"),
                                   sqlite3.OperationalError("database is locked")], ids=["missing", "api", "os", "database"])
def test_an_import_stays_finished_when_its_job_cannot_be_read_for_the_record(site, monkeypatch, caplog, error):
    _, api, admin, shares = site
    register(admin, shares / "학습 사진 모음", "학습 사진")
    files(shares / "학습 사진 모음", ("앞 1.png",), png())
    project = create(api)
    url, body = bring_in(api, project, "학습 사진")
    record, reads = inspection_folders.record_import, []

    def cannot_read(*_):
        reads.append(1)
        raise error

    def record_import(*args):
        # Only the reading for the record fails, not the reading by the import itself.
        with monkeypatch.context() as patch:
            patch.setattr(store, "job_entry", cannot_read)
            return record(*args)

    monkeypatch.setattr(inspection_folders, "record_import", record_import)
    reply = api.post(url, json=body)
    assert reads and reply.status_code == 200, reply.text
    job = reply.json()["job"]
    assert job["import"]["added"] == 1
    kept = api.get(f"/api/v2/projects/{project}/jobs/{job['id']}")
    assert kept.status_code == 200 and kept.json()["state"] == job["state"] != "failed", kept.text
    # A job that is not there is no error of the record; everything else is written to the log.
    logged = [r for r in caplog.records if "could not be recorded" in r.getMessage()]
    assert len(logged) == (0 if isinstance(error, ApiV2Error) and error.status == 404 else 1)
    assert listed(api, project)["학습 사진"]["training"] is False


def test_an_import_before_the_records_began_is_not_known(site):
    app, api, admin, shares = site
    register(admin, shares / "학습 사진 모음", "학습 사진")
    older, newer = create(api), create(api, "새 프로젝트")
    registry = registry_of(app)
    assert listed(api, older)["학습 사진"]["training"] is False   # a new installation has missed no import
    # An installation that is updated: its registry has folders and no records.
    with closing(sqlite3.connect(registry)) as db, db:
        db.execute("drop table training_inputs")
        db.execute("drop table training_recorded")
    assert listed(api, older)["학습 사진"]["training"] is None
    with closing(sqlite3.connect(registry)) as db, db:
        db.execute("update training_recorded set at=at-60")
    assert listed(api, newer)["학습 사진"]["training"] is False


def inspect(api, project, folder):
    reply = api.post(f"/api/v2/projects/{project}/models/test/inspections/folder", json=dict(folder=folder))
    assert reply.status_code == 202, reply.text
    run = f"/api/v2/projects/{project}/inspections/{reply.json()['id']}"
    return run, terminal(api, run)


def test_the_copy_folder_of_an_inspection_is_found_by_its_registration(site):
    app, api, admin, shares = site
    source = shares / "1라인 입고 사진"
    files(source, ("앞 1.png",), png())
    first = register(admin, source, "1라인 입고", shares / "1라인 복사")
    project = create(api)
    run, summary = inspect(api, project, "1라인 입고")
    assert summary["state"] == "completed" and summary["ownOutput"] == "1라인 입고"
    marks = api.get(f"/api/v2/projects/{project}/inspection-folders").json()["outputMarks"]
    assert summary["ownOutputMark"] == marks["1라인 입고"]
    # The same folder under a new name.
    assert admin.patch(f"{REGISTRY}/{first}", json=dict(name="1라인")).is_success
    assert api.get(run).json()["ownOutput"] == "1라인"
    # Removed, and its first name given to another folder: the name matches, the registration does not.
    assert admin.delete(f"{REGISTRY}/{first}").status_code == 204
    other = register(admin, shares / "2라인 입고 사진", "1라인 입고", shares / "2라인 복사")
    summary = api.get(run).json()
    assert summary["folder"] == "1라인 입고" and summary["ownOutput"] is None
    # A file system gives the number of a removed folder to the next new one: the numbers match as well.
    with stored_spec(run) as spec, closing(sqlite3.connect(registry_of(app))) as db, db:
        number = ":".join(map(str, spec["folderIdentity"]))
        assert db.execute("update label_inputs set identity=? where folder_id=?", (number, other)).rowcount == 1
    assert api.get(run).json()["ownOutput"] is None
    # An inspection from before the id was kept: nothing is concluded from its name and its number.
    with stored_spec(run) as spec:
        assert spec.pop("folderId") == first
    assert api.get(run).json()["ownOutput"] is None
    # The same folder registered again is a new registration.
    register(admin, source, "다시 등록", shares / "1라인 복사")
    assert api.get(run).json()["ownOutput"] is None


def registry_of(app):
    return Path(app.state.project_dir).parent / "inspection-folders.sqlite"


@contextmanager
def stored_spec(run):
    """What the job ledger keeps of an inspection, to read and to change."""
    jid = run.rsplit("/", 1)[1]
    with closing(sqlite3.connect(ledger().path)) as db, db:
        spec = json.loads(db.execute("select spec_json from jobs where id=?", (jid,)).fetchone()[0])
        yield spec
        db.execute("update jobs set spec_json=? where id=?", (json.dumps(spec), jid))


def test_a_registration_without_a_folder_for_copies_offers_none(site):
    _, api, admin, shares = site
    files(shares / "1라인 입고 사진", ("1.png",), png())
    register(admin, shares / "1라인 입고 사진", "1라인 입고")
    register(admin, shares / "2라인 입고 사진", "2라인 입고", shares / "2라인 복사")
    _, summary = inspect(api, create(api), "1라인 입고")
    assert summary["state"] == "completed" and summary["ownOutput"] is None


def test_stopping_an_inspection_keeps_the_name_of_its_copy_folder(site):
    _, api, admin, shares = site
    files(shares / "1라인 입고 사진", ("1.png",), png())
    register(admin, shares / "1라인 입고 사진", "1라인 입고", shares / "1라인 복사")
    run, _ = inspect(api, create(api), "1라인 입고")
    assert api.post(run + "/cancel").json()["ownOutput"] == "1라인 입고"


@pytest.fixture
def live(site, monkeypatch):
    """A live inspection at rest: its worker opens the registry only while the inspection is not paused."""
    app, api, admin, shares = site
    source = shares / "1라인 입고 사진"
    files(source, ("앞 1.png",), png())
    register(admin, source, "1라인 입고", shares / "1라인 복사")
    base = f"/api/v2/projects/{create(api)}"

    def designated(request, project, model_id, **kwargs):
        with inspection.store.transaction(project) as state:
            state["activeModelId"] = model_id

    monkeypatch.setattr(inspection.routes, "_model", designated)
    monkeypatch.setattr(inspection, "load_watch_model", lambda *args: object())
    monkeypatch.setattr(folder_facts, "_reported", set())
    started = api.post(base + "/models/test/inspections/watch", json=dict(folder="1라인 입고", quietSeconds=.1))
    assert started.status_code == 202, started.text
    run = f"{base}/inspections/{started.json()['id']}"
    deadline = time.monotonic() + 20
    while api.get(run).json()["processed"] < 1 and time.monotonic() < deadline:
        time.sleep(.05)
    paused = api.post(run + "/watch/pause").json()
    assert paused["processed"] == 1 and paused["ownOutput"] == "1라인 입고"
    time.sleep(1)
    registry = registry_of(app)
    content = registry.read_bytes()
    yield api, run, registry
    registry.write_bytes(content)
    api.post(run + "/cancel")
    terminal(api, run)


def test_the_three_answers_of_one_inspection_name_the_same_copy_folder(live):
    api, run, _ = live
    answers = [api.get(run), api.post(run + "/watch/pause"), api.post(run + "/watch/resume"), api.post(run + "/cancel")]
    assert [reply.json()["ownOutput"] for reply in answers] == ["1라인 입고"] * 4


def broken(*args, **kwargs):
    raise RuntimeError("an error nobody thought of")


@pytest.mark.parametrize("action", ["status", "pause", "cancel"])
@pytest.mark.parametrize("cause", ["no database", "locked", "no registration", "lookup", "ledger"])
def test_a_failed_lookup_of_the_copy_folder_changes_nothing_else_in_the_answer(live, monkeypatch, caplog, cause, action):
    api, run, registry = live
    answers, translate = [], inspection._status_for_reader

    def own_answer(*args):
        answers.append(translate(*args))
        return dict(answers[-1])

    monkeypatch.setattr(inspection, "_status_for_reader", own_answer)
    lock = sqlite3.connect(registry, isolation_level=None)
    if cause == "no database":
        registry.write_bytes("데이터베이스가 아닌 파일".encode() * 200)
    elif cause == "locked":
        lock.execute("begin exclusive")
    elif cause == "no registration":
        with stored_spec(run) as spec:
            assert spec.pop("folderId")
    else:
        monkeypatch.setattr(folder_facts, "own_output" if cause == "lookup" else "ledger", broken)
    try:
        with caplog.at_level(logging.WARNING, logger=folder_facts.__name__):
            for _ in range(2 if action != "cancel" else 1):
                reply = {"status": lambda: api.get(run), "pause": lambda: api.post(run + "/watch/pause"),
                         "cancel": lambda: api.post(run + "/cancel")}[action]()
                assert reply.status_code == 200, reply.text
                assert reply.json() == dict(json.loads(json.dumps(answers[-1])), ownOutput=None, ownOutputMark=None)
            if action == "cancel":
                assert terminal(api, run)["state"] == "aborted"
        # Every cause is in the log once, however often the page asks. A missing id is no failure.
        said = [record for record in caplog.records if record.name == folder_facts.__name__]
        assert len(said) == (cause != "no registration") and all(record.exc_info for record in said)
    finally:
        lock.close()


def test_the_errors_of_the_route_itself_stay_as_they_are(live, monkeypatch):
    api, run, _ = live
    before = [api.get(run[:-1] + ("0" if run[-1] != "0" else "1"))]
    api.post(run + "/cancel")
    terminal(api, run)
    before.append(api.post(run + "/watch/pause"))
    monkeypatch.setattr(folder_facts, "own_output", broken)
    after = [api.get(run[:-1] + ("0" if run[-1] != "0" else "1")), api.post(run + "/watch/pause")]
    assert [reply.status_code for reply in after] == [404, 409]
    assert [reply.json() for reply in after] == [reply.json() for reply in before]


def test_folder_claim_survives_a_partial_import_until_the_training_folder_is_recorded(site, monkeypatch):
    from backend.api.v2 import label_pairing, receiving

    _, api, admin, shares = site
    folder = shares / "자료"
    register(admin, folder, "자료")
    files(folder, ("a.png",), png(dot=1))
    files(folder, ("b.png",), png(dot=2))
    (folder / "labels.json").write_bytes(coco(["a.png", "b.png"]))
    project = create(api, "검출", "detection")
    originals(api, f"/api/v2/projects/{project}", [("a.png", png(dot=1))])
    url, body = bring_in(api, project, "자료", format="coco", reviewed=True)
    record = inspection_folders.record_import
    claims = []

    def observe(request, saved, options, jid):
        claims.append((saved["project_dir"], options.folder) in receiving.folder_imports())
        record(request, saved, options, jid)

    def full(*args):
        raise OSError("full")

    with monkeypatch.context() as patch:
        patch.setattr(label_pairing, "attach", full)
        patch.setattr(inspection_folders, "record_import", observe)
        reply = api.post(url, json=body)
    assert reply.status_code == 500 and reply.json()["code"] == "label_import_incomplete"
    assert claims == [True] and listed(api, project)["자료"]["training"] is True
    url, body = bring_in(api, project, "자료", format="coco", reviewed=True)
    done = api.post(url, json=body).raise_for_status().json()
    assert done["job"]["import"]["added"] == 0
    assert listed(api, project)["자료"]["training"] is True


def test_folder_inspection_can_take_the_project_lock_before_the_import_records_its_folder(site, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    _, api, admin, shares = site
    for n, folder in enumerate(("자료", "검사")):
        register(admin, shares / folder, folder)
        files(shares / folder, ("a.png",), png(dot=n + 1))
    project = create(api)
    url, body = bring_in(api, project, "자료")
    record, start = inspection_folders.record_import, inspection.start
    stored, inspecting, acquired = threading.Event(), threading.Event(), threading.Event()

    def before_registry(request, saved, options, jid):
        stored.set()
        assert inspecting.wait(10)
        assert acquired.wait(10)  # A project lock held here would prevent the inspection from taking it.
        record(request, saved, options, jid)

    def before_project(request, saved, *args, **kwargs):
        inspecting.set()
        with store.project_lock(saved):
            acquired.set()
        return start(request, saved, *args, **kwargs)

    monkeypatch.setattr(inspection_folders, "record_import", before_registry)
    monkeypatch.setattr(inspection, "start", before_project)
    with ThreadPoolExecutor(max_workers=1) as pool:
        imported = pool.submit(api.post, url, json=body)
        assert stored.wait(10)
        _, summary = inspect(api, project, "검사")
        assert summary["state"] == "completed"
        assert imported.result(timeout=10).raise_for_status().json()["job"]["import"]["added"] == 1
    assert listed(api, project)["자료"]["training"] is True
