"""What the two start pages and the copy part say about a server folder (``folder_facts``): real folders, whose names
have spaces and Korean letters, and the registry an administrator fills."""
import os
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from backend.api.v2 import folder_facts, inspection, inspection_folders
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
    assert counted(api, project, "3라인 입고") == dict(photos=0, photosMore=False, unreadable=False)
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
    assert counted(api, project, "3라인 입고") == dict(photos=4, photosMore=False, unreadable=False)
    assert len(read) == 4
    missing = api.get(f"/api/v2/projects/{project}/inspection-folders/photos", params=dict(folder="없는 폴더"))
    assert missing.status_code == 404


def test_the_count_stops_at_its_limit_of_files(site):
    _, api, admin, shares = site
    folder = shares / "많은 사진"
    register(admin, folder, "많은 사진")
    project = create(api)
    files(folder, (f"{number}.png" for number in range(5_000)))
    assert counted(api, project, "많은 사진") == dict(photos=5_000, photosMore=False, unreadable=False)
    files(folder / "하위", ("마지막.png",))
    assert counted(api, project, "많은 사진") == dict(photos=5_000, photosMore=True, unreadable=False)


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
    assert answer["photosMore"] and not answer["unreadable"]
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
    assert counted(api, project, "닫힌 폴더") == dict(photos=None, photosMore=False, unreadable=True)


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
            assert counted(other, project, "1라인 입고") == dict(photos=2, photosMore=False, unreadable=False)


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
def test_the_added_photos_decide_and_not_the_policy_of_the_import(site, policy):
    app, api, admin, shares = site
    register(admin, shares / "학습 사진 모음", "학습 사진")
    project = create(api)
    request, options = SimpleNamespace(app=app), SimpleNamespace(folder="학습 사진", duplicatePolicy=policy)

    def finish(added):
        inspection_folders.record_import(request, dict(id=project), options, dict(job={"import": dict(added=added, skipped=[])}))
        return listed(api, project)["학습 사진"]["training"]

    assert finish(0) is False
    assert finish(3) is True
    # A later import from there that adds nothing takes nothing back.
    assert finish(0) is True


def test_an_import_before_the_records_began_is_not_known(site):
    app, api, admin, shares = site
    register(admin, shares / "학습 사진 모음", "학습 사진")
    older, newer = create(api), create(api, "새 프로젝트")
    registry = Path(app.state.project_dir).parent / "inspection-folders.sqlite"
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


def test_the_copy_folder_of_an_inspection_is_found_by_the_folder_it_read(site):
    _, api, admin, shares = site
    source = shares / "1라인 입고 사진"
    files(source, ("앞 1.png",), png())
    first = register(admin, source, "1라인 입고", shares / "1라인 복사")
    project = create(api)
    run, summary = inspect(api, project, "1라인 입고")
    assert summary["state"] == "completed" and summary["ownOutput"] == "1라인 입고"
    # The same folder under a new name.
    assert admin.patch(f"{REGISTRY}/{first}", json=dict(name="1라인")).is_success
    assert api.get(run).json()["ownOutput"] == "1라인"
    # Removed, and its first name given to another folder: the name matches, the folder does not.
    assert admin.delete(f"{REGISTRY}/{first}").status_code == 204
    register(admin, shares / "2라인 입고 사진", "1라인 입고", shares / "2라인 복사")
    summary = api.get(run).json()
    assert summary["folder"] == "1라인 입고" and summary["ownOutput"] is None
    # The first folder registered again, once without and once with a folder for copies.
    register(admin, source, "다시 등록")
    assert api.get(run).json()["ownOutput"] is None
    register(admin, source, "복사까지 등록", shares / "1라인 복사")
    assert api.get(run).json()["ownOutput"] == "복사까지 등록"
    # Two that fit, none with the name of the inspection's folder: the server cannot tell.
    register(admin, source, "셋째 등록", shares / "1라인 다른 복사")
    assert api.get(run).json()["ownOutput"] is None


def test_an_inspection_without_the_identity_of_its_folder_names_no_copy_folder(site):
    app, api, admin, shares = site
    files(shares / "1라인 입고 사진", ("1.png",), png())
    register(admin, shares / "1라인 입고 사진", "1라인 입고", shares / "1라인 복사")
    request = SimpleNamespace(app=app)
    status = os.stat(shares / "1라인 입고 사진")
    identity = [status.st_dev, status.st_ino]
    # Inspections of folders and live inspections keep it under two names. Older ones and uploads have neither.
    assert folder_facts.own_output(request, dict(folder="1라인 입고", folderIdentity=identity)) == "1라인 입고"
    assert folder_facts.own_output(request, dict(folder="1라인 입고", watchFolderIdentity=identity)) == "1라인 입고"
    assert folder_facts.own_output(request, dict(folder="1라인 입고")) is None
    assert folder_facts.own_output(request, dict(folder=None, folderIdentity=None)) is None


def test_stopping_an_inspection_keeps_the_name_of_its_copy_folder(site):
    _, api, admin, shares = site
    files(shares / "1라인 입고 사진", ("1.png",), png())
    register(admin, shares / "1라인 입고 사진", "1라인 입고", shares / "1라인 복사")
    run, _ = inspect(api, create(api), "1라인 입고")
    assert api.post(run + "/cancel").json()["ownOutput"] == "1라인 입고"
