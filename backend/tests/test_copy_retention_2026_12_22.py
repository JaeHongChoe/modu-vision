"""The clean-up deletes only the copies the server recorded when it wrote them, and says what it left and why.

The copies here are made by the product's own functions, in folders registered in a real folder registry. What a person,
a camera or an earlier release puts into the same output folder has no record.
"""
from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import shutil
import sqlite3
from types import SimpleNamespace

import pytest

from backend import server_settings
from backend.api.v2 import copy_records, inspection, inspection_folders, inspection_retention, live_copies
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_inspection_runs import sorting_folders, terminal  # noqa: F401

pytestmark = pytest.mark.skipif(not hasattr(os, "setxattr"), reason="Linux output filesystem required")
LATER = 2**62  # a cut-off after which every recorded copy has expired
RUN = "a" * 32


@pytest.fixture(autouse=True)
def retention(monkeypatch):
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "2")
    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)


def files(folder):
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file())


class Installation:
    """The data folder of a server with its folder registry and its record of copies."""

    def __init__(self, projects):
        self.data = Path(projects).resolve().parent
        self.request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(project_dir=str(projects))),
                                       state=SimpleNamespace())

    def sign_in(self):
        from backend.engine.shared_accounts import AccountStore
        from backend.tests.test_team_server import PASSWORD

        accounts = AccountStore(self.data / "accounts.sqlite")
        accounts.bootstrap("admin", PASSWORD)
        self.request.state.team_accounts = accounts
        self.request.state.account_session_token = accounts.login("admin", PASSWORD, transport="cookie")["token"]

    def register(self, name, *, output=None, input=None):
        """Straight into the registry, as releases before the refusal of overlapping folders accepted it."""
        with inspection_folders.registry(self.request) as db:
            db.execute("insert into folders(id,name,input,output,legacy) values(?,?,?,?,0)",
                       ("id-" + name, name, input and str(input), output and str(output)))

    def folders(self):
        with inspection_folders.registry(self.request) as db:
            return [dict(row) for row in db.execute("select * from folders order by name")]

    def records(self, name, fd):
        row, = (row for row in self.folders() if row["name"] == name)
        return copy_records.Output(self.request, name, row["output"], fd)

    def sweep(self, name="보관함", cutoff=LATER, since=0):
        folders = self.folders()
        row, = (row for row in folders if row["name"] == name)
        with opened(row["output"]) as fd, copy_records.connection(self.data) as db:
            return inspection_retention.sweep(db, row["id"], row["output"], fd, cutoff,
                                              [other["input"] for other in folders if other["input"]], since=since)

    def survey(self, name="보관함"):
        row, = (row for row in self.folders() if row["name"] == name)
        with opened(row["output"]) as fd, copy_records.connection(self.data) as db:
            return inspection_retention.survey(db, row["output"], fd)

    def in_force(self, days=2, after=0):
        """The period was set before the copies were written."""
        server_settings.save(self.data, inspection_retention.ENVIRONMENT, days, "", after=after)

    def recorded(self):
        with copy_records.connection(self.data) as db:
            return sorted(row["path"] for row in db.execute("select path from copies"))


@contextmanager
def opened(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        yield fd
    finally:
        os.close(fd)


def left(report):
    return {reason: count for reason, count in report.left.items() if count}


@pytest.fixture
def label():
    return "나사"


@pytest.fixture(params=[False, True], ids=["operating", "trial"])
def batch(server, sorting_folders, monkeypatch, request, label):  # noqa: F811
    """A folder made with the button on the result screen. Returns (installation, output folder, copy folder)."""
    app, api = server
    base = "/api/v2/projects/" + create(api)
    api.post(base + "/labels", json={"name": label}).raise_for_status()
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(sorting_folders / "folders.json"))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(sorting_folders))
    if not request.param:
        monkeypatch.setattr(inspection.model_kind, "active_model", lambda *_: "test")

    def model(_, project, model_id, **kwargs):
        if not request.param:
            with inspection.store.transaction(project) as state:
                state["activeModelId"] = model_id

    monkeypatch.setattr(inspection.routes, "_model", model)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *_, **__: dict(
        prediction=label, confidence=1.0, verdict=None))
    started = api.post(base + "/models/test/inspections/folder", json={"folder": "camera"})
    assert started.status_code == 202, started.text
    run = base + "/inspections/" + started.json()["id"]
    assert terminal(api, run)["trial"] is request.param
    copied = api.post(run + "/copy", json={"folder": "out"})
    assert copied.status_code == 200, copied.text
    installation = Installation(app.state.project_dir)
    output = Path(next(row["output"] for row in installation.folders() if row["name"] == "out"))
    yield installation, output, output / copied.json()["snapshot"]
    # The input and output folders belong to the whole module.
    for path in sorting_folders.iterdir():
        if path.is_dir() and path.name != "input":
            shutil.rmtree(path)


def test_an_expired_copy_folder_is_removed_whole(batch):
    installation, output, folder = batch
    originals = files(output / "input")
    assert len(files(folder)) == 2
    report = installation.sweep("out", 0)
    assert not report.removed and left(report) == {"not_expired": 2} and len(files(folder)) == 2
    report = installation.sweep("out")
    assert report.removed == 2 and not left(report)
    assert not folder.exists() and not installation.recorded()
    assert files(output / "input") == originals


@pytest.mark.parametrize("changed", [0, 1])
@pytest.mark.parametrize("label", [".name", "..."])
def test_copies_of_a_class_that_begins_with_a_dot_expire_like_any_other(batch, label, changed):
    installation, output, folder = batch
    assert len(files(folder / label)) == 2
    if changed:
        (folder / label / files(folder / label)[0]).write_bytes(b"a person's")
    confirmed, _ = inspection_retention.existing_copies(installation.request, 2**40, lambda at: True)
    assert confirmed == 2 - changed
    assert left(installation.sweep("out", 0)) == {"not_expired": 2}
    report = installation.sweep("out")
    assert report.removed == confirmed and left(report) == ({"changed": 1} if changed else {})
    assert folder.exists() == bool(changed) and len(installation.recorded()) == changed
    if changed:  # with its record gone it is one of the copies a person has to remove, and it is named
        with copy_records.connection(installation.data) as db, db:
            db.execute("delete from copies")
        assert installation.survey("out") == (1, [folder.name], True)


def test_what_a_person_moved_copied_or_added_stays(batch):
    installation, output, folder = batch
    kept = output / "보관"
    shutil.copytree(folder, kept)
    own = folder / "따로 보관"
    own.mkdir()
    moved = next(folder.glob("나사/*"))
    moved.rename(own / moved.name)
    note = folder / "나사" / "3-메모.txt"
    note.write_text("현장 메모")
    same_name = output / "다른 곳" / folder.name
    shutil.copytree(folder, same_name)
    before = files(kept), files(same_name)
    report = installation.sweep("out")
    assert report.removed == 1 and not left(report)
    assert (files(kept), files(same_name)) == before
    assert files(folder) == sorted(["나사/3-메모.txt", f"따로 보관/{moved.name}"])


def test_a_copy_whose_record_cannot_be_written_is_made_and_never_deleted(live, monkeypatch, caplog):
    installation, output, run = live
    photo = run.photos[0]
    with monkeypatch.context() as patch:
        patch.setattr(copy_records, "connection", lambda _: (_ for _ in ()).throw(sqlite3.OperationalError("disk full")))
        run.copy([photo], name="세 번째")
    assert "기록하지 못했습니다" in caplog.text
    assert installation.sweep().removed == 2
    assert len(files(output)) == 1 and installation.survey()[0] == 1


@pytest.fixture
def live(tmp_path):
    """A live inspection's class folders. Returns (installation, output folder, run)."""
    installation = Installation(tmp_path / "data" / "projects")
    root = installation.data / "projects" / "example" / "v2" / "inspections" / RUN
    root.mkdir(parents=True)
    output = tmp_path / "allowed" / "output"
    output.mkdir(parents=True)
    installation.register("보관함", output=output)
    recipe = {"mode": "sorting", "classes": ["나사", "가" * 100]}
    with sqlite3.connect(root / "run.sqlite") as db:
        db.row_factory = sqlite3.Row
        db.execute("create table photos(id, name, result, decision)")
        db.execute("create table snapshots(pid, copied)")
        db.execute("create table evidence(pid, details)")

        def copy(labels, name="사진"):
            for label in labels:
                pid = db.execute("select count(*)+1 from photos").fetchone()[0]
                (root / str(pid)).write_bytes(str(pid).encode())
                db.execute("insert into photos values(?,?,?,null)",
                           (pid, f"{name}.jpg", json.dumps(dict(prediction=label, verdict=None))))
                db.execute("insert into snapshots(pid, copied) values(?, 0)", (pid,))
            db.commit()
            with opened(output) as fd:
                inspection.copy_watch_results(root, db, fd, opened=None, recipe=recipe, records=installation.records("보관함", fd))

        copy(recipe["classes"])
        assert len(files(output)) == 2 and all(name.startswith("분류 · ") for name in files(output))
        yield installation, output, SimpleNamespace(copy=copy, photos=recipe["classes"])


def test_live_copies_expire_and_their_folders_stay_for_the_next_photo(live):
    installation, output, _ = live
    folders = sorted(path.name for path in output.iterdir())
    assert left(installation.sweep(cutoff=0)) == {"not_expired": 2} and len(files(output)) == 2
    assert installation.sweep().removed == 2 and not files(output)
    assert sorted(path.name for path in output.iterdir()) == folders


def test_a_copy_is_recorded_after_its_place_is_committed(live, monkeypatch):
    """A pass taken back meanwhile finds the place in the committed row and leaves the pass folder at once."""
    installation, output, run = live
    store, wrote, seen = next(installation.data.rglob("run.sqlite")), copy_records.Output.wrote, []

    def record(self, copies, folders=()):
        with sqlite3.connect(store) as other:
            seen.append(other.execute("select count(*) from snapshots where copied=0").fetchone()[0])
        wrote(self, copies, folders)

    monkeypatch.setattr(copy_records.Output, "wrote", record)
    run.copy(run.photos[:1], name="다음 사진")
    assert seen == [0] and installation.recorded() == files(output)


def test_a_copy_taken_to_the_review_folder_meanwhile_is_recorded_there(live, monkeypatch):
    installation, output, run = live
    copied = inspection.live_copies.copied

    def moved(db, pid, label, name):
        copied(db, pid, label, name)
        (output / "재검").mkdir(exist_ok=True)
        (output / label / name).rename(output / "재검" / name)

    monkeypatch.setattr(inspection.live_copies, "copied", moved)
    run.copy(run.photos[:1], name="다음 사진")
    assert installation.recorded() == files(output)
    assert installation.sweep().removed == 3 and not files(output)


def test_the_file_checked_last_is_the_file_removed(live, monkeypatch):
    """A new photo appears under the name just before the clean-up takes the copy, and another one just after."""
    installation, output, _ = live
    first, second = (output / name for name in files(output))
    rename, unlink, waiting = os.rename, os.unlink, {first.name: b"before", second.name: b"after"}

    def publish(photo):
        new = output.parent / "new"
        new.write_bytes(waiting.pop(photo.name))
        os.replace(new, photo)

    def rename_after_publishing(source, *args, **options):
        if source == first.name and source in waiting:
            publish(first)
        return rename(source, *args, **options)

    def unlink_after_publishing(name, *args, **options):
        if second.name in waiting and not second.exists():
            publish(second)
        return unlink(name, *args, **options)

    with monkeypatch.context() as patch:
        patch.setattr(inspection_retention.os, "rename", rename_after_publishing)
        patch.setattr(inspection_retention.os, "unlink", unlink_after_publishing)
        report = installation.sweep()
    assert not waiting and report.removed == 1 and left(report) == {"changed": 1}
    assert (first.read_bytes(), second.read_bytes()) == (b"before", b"after")
    assert len(files(output)) == 2, "nothing is left under a private name"


def test_a_newer_file_is_not_replaced_when_a_wrong_file_is_put_back(live, monkeypatch):
    installation, output, _ = live
    photo = output / files(output)[0]
    rename = os.rename

    def swapped(source, *args, **options):
        if source == photo.name:
            photo.unlink()
            photo.write_bytes(b"first new photo")
            rename(source, *args, **options)
            photo.write_bytes(b"second new photo")
            return
        rename(source, *args, **options)

    with monkeypatch.context() as patch:
        patch.setattr(inspection_retention.os, "rename", swapped)
        installation.sweep()
    assert sorted(path.read_bytes() for path in photo.parent.iterdir()) == [b"first new photo", b"second new photo"]
    assert photo.read_bytes() == b"second new photo"


def test_a_clean_up_stopped_in_the_middle_is_finished_by_the_next_one(live, monkeypatch):
    installation, output, _ = live
    with monkeypatch.context() as patch:
        patch.setattr(copy_records, "digest", lambda fd: (_ for _ in ()).throw(KeyboardInterrupt))
        patch.setattr(inspection_retention, "_put_back", lambda *args: None)
        with pytest.raises(KeyboardInterrupt):
            installation.sweep()
    assert any(name.startswith(".modu-expired-") for name in files(output))
    # By the clock of the next check nothing is due any more: the clock was set right, or the period became longer.
    assert not installation.sweep(cutoff=0).removed and len(files(output)) == 2
    assert not any(name.startswith(".modu-expired-") for name in files(output))
    assert installation.sweep().removed == 2 and not files(output) and not installation.recorded()


def test_a_file_under_a_private_name_keeps_its_record_until_its_folder_is_back(live, monkeypatch):
    """The check was cut between the new name and the comparison, so the file can be a customer's: here it is one."""
    installation, output, _ = live
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(output.parent))
    path = installation.recorded()[0]
    first = output / path
    kept = first.stat()
    customers = b"x" * kept.st_size
    first.write_bytes(customers)
    os.utime(first, ns=(kept.st_atime_ns, kept.st_mtime_ns))
    installation.in_force()
    interrupted(installation, output, monkeypatch)
    private, = output.glob(".modu-expired-*")
    away = first.parent.rename(output.with_name("folder taken away"))
    monkeypatch.setattr(inspection_retention.time, "time", lambda: 2**33)
    run_loop(installation, monkeypatch)
    report, = copy_records.copy_reports(installation.request).items
    assert private.read_bytes() == customers and path in installation.recorded()
    assert left(report)["unavailable"] == 1 and report.waiting == {private.name: path}

    away.rename(first.parent)
    run_loop(installation, monkeypatch)
    report, = copy_records.copy_reports(installation.request).items
    assert first.read_bytes() == customers and not private.exists()
    assert left(report)["changed"] == 1 and not report.waiting


def test_another_folder_at_the_same_path_is_left_alone(live):
    """A volume that is not mounted, or a restored copy of the output: same path, same names, other folder."""
    installation, output, _ = live
    away = output.rename(output.with_name("보낸 저장소"))
    shutil.copytree(away, output)
    report = installation.sweep()
    assert not report.removed and left(report) == {"folder_changed": 2}
    assert len(files(output)) == len(files(away)) == 2


@pytest.mark.parametrize("snapshot", [None, "예시_복사 2026-12-22_090000"], ids=["live", "per-verdict"])
def test_a_copy_the_server_moved_to_review_still_expires(tmp_path, snapshot):
    installation = Installation(tmp_path / "data" / "projects")
    project = installation.data / "projects" / "example"
    project.mkdir(parents=True)
    output = tmp_path / "output"
    folder, within = output / (snapshot or "."), f"{snapshot}/" if snapshot else ""
    (folder / "합격").mkdir(parents=True)
    installation.register("보관함", output=output)
    source = tmp_path / "source"
    source.write_bytes(b"photo")
    name = f"{RUN}-1-사진.jpg"
    with opened(output) as fd, opened(folder / "합격") as dest:
        installation.records("보관함", fd).wrote([(f"{within}합격/{name}", inspection.copy_file(source, dest, name))])
        row = dict(folder="보관함", name=name, run=RUN, pid=1, snapshot=snapshot, target=live_copies.REVIEW,
                   label=live_copies.PASS, output=live_copies.identity(fd), inside=live_copies.identity(dest))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(live_copies, "_output", lambda *_: _nested(output))
        assert live_copies._move(dict(project_dir=str(project)), row, True) == (live_copies.MOVED, None, live_copies.REVIEW)
        # A retry finds it where the first attempt put it and must leave just one row.
        assert live_copies._move(dict(project_dir=str(project)), row, True) == (
            live_copies.MOVED, "already_there", live_copies.REVIEW)
    copy_records._writer.submit(lambda: None).result(30)
    assert files(output) == installation.recorded() == [f"{within}재검/{name}"]
    assert installation.sweep().removed == 1 and not files(output)


FOLDERS = "합격", "불합격", "재검"
SNAPSHOT = "예시_복사 2026-12-22_090000"


class Copied:
    """One recorded copy of a watch, or of a per-verdict copy, and the mover of ``live_copies``."""

    def __init__(self, folder, snapshot, before):
        self.installation = Installation(folder / "data" / "projects")
        self.project = self.installation.data / "projects" / "example"
        self.project.mkdir(parents=True)
        self.output, self.within, self.snapshot = folder / "output", f"{snapshot}/" if snapshot else "", snapshot
        (self.output / self.within / before).mkdir(parents=True)
        self.installation.register("보관함", output=self.output)
        self.source, self.name = folder / "source", f"{RUN}-1-사진.jpg"
        self.source.write_bytes(b"photo")
        own = [(snapshot, (self.output / snapshot).stat().st_ino),
               (f"{snapshot}/{before}", (self.output / snapshot / before).stat().st_ino)] if snapshot else []
        with opened(self.output) as fd, opened(self.output / self.within / before) as dest:
            self.installation.records("보관함", fd).wrote(
                [(self.path(before), inspection.copy_file(self.source, dest, self.name))], own)

    def path(self, folder):
        return f"{self.within}{folder}/{self.name}"

    def move(self, target, **row):
        row = dict(folder="보관함", name=self.name, run=RUN, pid=1, snapshot=self.snapshot, target=target, **row)
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(live_copies, "_output", lambda *_: _nested(self.output))
            moved = live_copies._move(dict(project_dir=str(self.project)), row, True)
        live_copies._recorder.submit(lambda: None).result(30)
        copy_records._writer.submit(lambda: None).result(30)
        return moved


@pytest.mark.parametrize("snapshot", ["", SNAPSHOT], ids=["live", "per-verdict"])
@pytest.mark.parametrize("before, after", [(a, b) for a in FOLDERS for b in FOLDERS if a != b])
def test_a_copy_the_server_moved_still_expires_at_its_new_place(tmp_path, snapshot, before, after):
    """Every direction. The period deletes the moved file and nothing else, and a folder of the server's own goes whole."""
    copied = Copied(tmp_path, snapshot, before)
    neighbour = copied.output / copied.within / "사람이 넣은 파일.jpg"
    neighbour.write_bytes(b"photo")
    assert copied.move(after) == (live_copies.MOVED, None, after)
    assert copied.installation.recorded() == [copied.path(after)]
    assert files(copied.output) == sorted([copied.path(after), f"{copied.within}{neighbour.name}"])
    assert copied.installation.sweep().removed == 1 and files(copied.output) == [f"{copied.within}{neighbour.name}"]
    neighbour.unlink()
    copied.installation.sweep()
    assert sorted(path.name for path in copied.output.iterdir()) == ([] if snapshot else sorted({before, after}))


@pytest.mark.parametrize("snapshot", ["", SNAPSHOT], ids=["live", "per-verdict"])
@pytest.mark.parametrize("after, asked", [("재검", "재검"), ("불합격", "불합격"), ("합격", None)])
def test_a_move_that_was_cut_before_its_record_is_told_by_the_next_look(tmp_path, monkeypatch, snapshot, after, asked):
    """The file lies where it belongs already; a file whose record passes is only looked for (``target`` None)."""
    copied = Copied(tmp_path, snapshot, before := "재검" if after == "합격" else "합격")
    with monkeypatch.context() as patch:
        patch.setattr(copy_records, "moved_files", lambda *_: None)
        copied.move(after)
    assert copied.installation.recorded() == [copied.path(before)]
    assert copied.move(asked)[2] == after
    assert copied.installation.recorded() == [copied.path(after)] and copied.installation.sweep().removed == 1


def test_a_reject_that_can_only_reach_the_review_folder_is_recorded_there(tmp_path):
    copied = Copied(tmp_path, "", "합격")
    (copied.output / "불합격").write_bytes(b"in the place of the folder")
    state, _, place = copied.move("불합격")
    assert (state, place) == (live_copies.FAILED, "재검") and copied.installation.recorded() == [copied.path("재검")]


def test_a_copy_that_is_only_found_elsewhere_keeps_its_record(tmp_path):
    """A person moved it. The server did not, and its period does not follow the file."""
    copied = Copied(tmp_path, "", "합격")
    (copied.output / "불합격").mkdir()
    (copied.output / copied.path("합격")).rename(copied.output / copied.path("불합격"))
    assert copied.move(None) == (live_copies.FOUND, None, "불합격")
    assert copied.installation.recorded() == [copied.path("합격")]
    assert not copied.installation.sweep().removed and files(copied.output) == [copied.path("불합격")]


@contextmanager
def _nested(output):
    with opened(output) as fd:
        yield output, fd


class Rounds:
    def __init__(self, rounds):
        self.rounds = rounds

    def is_set(self):
        return self.rounds <= 0

    def wait(self, seconds):
        self.rounds -= 1


def run_loop(installation, monkeypatch, rounds=1):
    from backend.api.v2 import decision_records

    started = []
    monkeypatch.setattr(decision_records, "background", lambda app, thread: started.append(thread))
    inspection_retention.start(SimpleNamespace(state=SimpleNamespace(
        inspection_shutdown=Rounds(rounds), project_dir=str(installation.data / "projects"))))
    started[0].join(30)
    assert not started[0].is_alive()


def test_the_hourly_check_writes_nothing_where_no_folder_is_registered(tmp_path, monkeypatch):
    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)
    (tmp_path / "data/projects").mkdir(parents=True)
    # A period of the installation is noted the day it is first seen, folder or not: it covers only what comes after.
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "0")
    run_loop(SimpleNamespace(data=tmp_path / "data"), monkeypatch)
    assert [path.name for path in (tmp_path / "data").iterdir()] == ["projects"]


def test_a_move_does_not_wait_for_the_record_of_its_copy(tmp_path, monkeypatch):
    """The record serves the clean-up weeks later. A store that is busy must not hold up the move of a rejected part."""
    import threading

    busy, written = threading.Event(), []
    monkeypatch.setattr(copy_records, "moved_files", lambda *told: (busy.wait(30), written.append(told)))
    copied = Copied(tmp_path, "", "합격")
    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_output", lambda *_: _nested(copied.output))
        row = dict(folder="보관함", name=copied.name, run=RUN, pid=1, snapshot="", target="불합격")
        try:
            assert live_copies._move(dict(project_dir=str(copied.project)), row, True)[0] == live_copies.MOVED and not written
        finally:
            busy.set()
    live_copies._recorder.submit(lambda: None).result(30)
    assert written == [(copied.installation.data, str(copied.output), [(copied.path("합격"), copied.path("불합격"))], [], [])]


@pytest.mark.parametrize("days", ["2", "0"])
def test_the_hourly_check_reports_what_it_removed_and_left(live, monkeypatch, caplog, days):
    installation, output, run = live
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(output.parent))
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", days)
    removed, changed = (output / name for name in files(output))
    changed.write_bytes(b"new contents")
    older = output / "합격" / f"{'b' * 32}-7-이전.jpg"
    older.parent.mkdir()
    older.write_bytes(b"copy of an earlier release")
    if days != "0":
        installation.in_force(int(days))
    monkeypatch.setattr(inspection_retention.time, "time", lambda: 2**33)
    with caplog.at_level(logging.WARNING):
        run_loop(installation, monkeypatch, rounds=2)
    told = [record.getMessage() for record in caplog.records if "검사 사본 정리" in record.getMessage()]
    report, = copy_records.copy_reports(installation.request).items
    assert (report.name, report.output, report.days, report.checkedAt) == ("보관함", str(output), int(days), 2**33)
    assert (report.unrecorded, report.unrecordedFolders) == (1, ["합격"]) and older.exists() and changed.exists()
    if days == "0":
        assert removed.exists() and not told and report.left == {"not_expired": 2} and not report.removedTotal
        return
    assert not removed.exists() and report.left == {"changed": 1} and report.error is None
    assert (report.removed, report.removedTotal, report.removedAt) == (0, 1, 2**33)
    assert len(told) == 1 and "보관함" in told[0] and "1장" in told[0]
    assert not any(photo.name in caplog.text for photo in (removed, changed, older))


def test_a_period_applies_only_to_copies_written_after_it_was_set(live, monkeypatch):
    """Set for the first time, shortened, or set again after it was off: what is there already stays and is counted."""
    installation, output, run = live
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(output.parent))
    kept, clock = files(output), [2.0**33]
    monkeypatch.setattr(copy_records.time, "time", lambda: clock[0])   # one clock for the record and for the check
    for step, days in enumerate(("30", "2", "0", "2")):
        monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", days)
        run_loop(installation, monkeypatch)
        clock[0] += 1
        run.copy(run.photos[:1], name=f"다음 사진 {step}")
        new = [path for path in files(output) if path not in kept]
        assert len(new) == 1
        clock[0] += 40 * 86400
        if step < 3:
            kept = files(output)   # the next period finds this copy already there
    run_loop(installation, monkeypatch)   # a restart with the same period does not set it anew
    report, = copy_records.copy_reports(installation.request).items
    assert files(output) == kept and report.removed == 1 and report.left == {"before_period": len(kept)}


def test_an_output_that_cannot_be_opened_says_so(live, monkeypatch):
    installation, output, _ = live
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(output.parent))
    output.rename(output.with_name("연결 끊김"))
    run_loop(installation, monkeypatch)
    report, = copy_records.copy_reports(installation.request).items
    assert "폴더가 없습니다" in report.error and report.unrecorded is None


def test_overlapping_registrations_are_refused_in_both_directions(tmp_path, monkeypatch):
    installation = Installation(tmp_path / "data" / "projects")
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path / "allowed"))
    for name in ("in/a", "out/a", "free", "free2"):
        (tmp_path / "allowed" / name).mkdir(parents=True)
    (installation.data / "projects").mkdir(parents=True)

    installation.sign_in()

    def add(name, input, output=None):
        inspection_folders.add_registered_folder(installation.request, inspection_folders.FolderRegistration(
            name=name, input=str(tmp_path / "allowed" / input), output=output and str(tmp_path / "allowed" / output)))

    add("첫째", "in", "out")
    for input, output in [("out", None), ("out/a", None), ("free", "in"), ("free", "in/a"), ("free", "free"),
                          (".", None)]:
        with pytest.raises(ApiV2Error) as refused:
            add("둘째", input, output)
        assert refused.value.code == "overlapping_folders", (input, output)
    assert [row["name"] for row in installation.folders()] == ["첫째"]
    # Two registrations may read the same input or write to the same output.
    add("둘째", "in/a", "out/a")
    add("셋째", "free", "free2")


def test_the_upgrade_notice_counts_older_copies_without_changing_anything(live):
    installation, output, _ = live
    older = output / "분류 · 나사" / f"{'b' * 32}-7-이전.jpg"
    older.write_bytes(b"copy of an earlier release")
    before = {path.name: path.read_bytes() for path in installation.data.iterdir() if path.is_file()}
    told = inspection_retention.upgrade_notice(installation.data)
    assert "보관함 · 기록이 없는 사본 1장" in told and str(output) in told and older.name not in told
    (installation.data / copy_records.FILE).unlink()
    assert "보관함 · 기록이 없는 사본 3장" in inspection_retention.upgrade_notice(installation.data)
    before.pop(copy_records.FILE)
    assert {path.name: path.read_bytes() for path in installation.data.iterdir() if path.is_file()} == before


# ---------- what the two ways of cleaning up protected before they became one ----------

def test_a_copy_of_an_earlier_release_stays_with_its_mark_and_is_named(batch):
    """Until the record existed a mark on the file and the name of its folder were the proof. They prove nothing: the
    copy stays and is counted for a person."""
    installation, output, folder = batch
    for path in folder.glob("나사/*"):
        os.setxattr(path, inspection_retention.EARLIER_MARK, b"1")
    with copy_records.connection(installation.data) as db, db:
        db.execute("delete from copies")
    assert not installation.sweep("out").removed and len(files(folder)) == 2
    assert installation.survey("out") == (2, [folder.name], True)


def test_the_record_of_a_run_is_no_proof_either(live):
    """A class folder of an earlier release: its run says that it wrote the file, but not which file that was."""
    installation, output, _ = live
    with copy_records.connection(installation.data) as db, db:
        db.execute("delete from copies")
    with sqlite3.connect(next(installation.data.rglob("run.sqlite"))) as db:
        assert db.execute("select count(*) from snapshots where copied=1").fetchone()[0] == 2
    names = sorted(folder.name for folder in output.iterdir())
    assert not installation.sweep().removed and len(files(output)) == 2
    assert installation.survey() == (2, names, True)


def test_a_live_copy_a_person_moved_to_a_folder_of_the_same_kind_stays_and_is_named(live):
    installation, output, _ = live
    own = output / "분류 · 보관"
    own.mkdir()
    file = next(output.glob("분류 · 나사/*"))
    file.rename(own / file.name)
    assert installation.sweep().removed == 1 and files(output) == [f"분류 · 보관/{file.name}"]
    assert installation.survey() == (1, ["분류 · 보관"], True)


@pytest.mark.parametrize("contents", ["other", "same"])
def test_a_file_the_customer_put_at_the_recorded_path_stays(live, contents):
    """Size and modification time are those on record, and the bytes may be, too. It is another file."""
    installation, output, _ = live
    photo, other = (output / name for name in files(output))
    before = photo.stat()
    new = output.parent / "new"
    new.write_bytes(photo.read_bytes() if contents == "same" else b"x" * before.st_size)
    os.utime(new, ns=(before.st_atime_ns, before.st_mtime_ns))
    kept = new.read_bytes()
    new.replace(photo)
    report = installation.sweep()
    assert report.removed == 1 and left(report) == {"changed": 1}
    assert photo.read_bytes() == kept and not other.exists()


def test_a_file_of_another_account_stays(live, monkeypatch):
    installation, output, _ = live
    monkeypatch.setattr(inspection_retention.os, "geteuid", lambda: os.stat(output).st_uid + 1)
    report = installation.sweep()
    assert not report.removed and left(report) == {"owner": 2} and len(files(output)) == 2


def test_another_volume_whose_top_folder_has_the_same_number_is_left_alone(live):
    """The top folders of two volumes often have the same number. Then each file has to prove itself, and none can."""
    installation, output, _ = live
    away = output.rename(output.with_name("보낸 저장소"))
    shutil.copytree(away, output)
    with copy_records.connection(installation.data) as db, db:
        db.execute("update copies set root_ino=?", (output.stat().st_ino,))
    report = installation.sweep()
    assert not report.removed and left(report) == {"changed": 2} and len(files(output)) == len(files(away)) == 2


@pytest.mark.parametrize("broken", ["saved period", "saved without since when", "since when of the environment",
                                    "since when is no time", "no note"])
def test_a_setting_that_cannot_be_read_deletes_nothing(live, monkeypatch, broken):
    """And the administrator reads why. The environment does not stand in for a saved period."""
    installation, output, _ = live
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(output.parent))
    installation.in_force()
    monkeypatch.setattr(inspection_retention.time, "time", lambda: 2**33)
    folder = installation.data / server_settings.FOLDER
    saved, noted = (folder / f"{name}.json" for name in (inspection_retention.SETTING, inspection_retention.ENVIRONMENT))
    row = dict(value=2, at="2026-12-23T00:00:00+00:00", by="admin")
    if broken == "saved period":
        saved.write_text("{")
    elif broken == "saved without since when":
        saved.write_text(json.dumps(row))
    elif broken == "since when is no time":
        saved.write_text(json.dumps(dict(row, after=float("-inf"))))
    elif broken == "since when of the environment":
        noted.write_text("{")
    else:
        monkeypatch.setattr(inspection_retention, "note_environment", lambda root: None)
        noted.unlink()
    run_loop(installation, monkeypatch)
    report, = copy_records.copy_reports(installation.request).items
    assert len(files(output)) == 2 and not report.removedTotal and "지우지 않습니다" in report.error
    assert report.unrecorded == 0, "the copies are counted all the same"


def interrupted(installation, output, monkeypatch):
    """A check that was cut after it gave the first copy its private name."""
    with monkeypatch.context() as patch:
        patch.setattr(copy_records, "digest", lambda fd: (_ for _ in ()).throw(KeyboardInterrupt))
        patch.setattr(inspection_retention, "_put_back", lambda *args: None)
        with pytest.raises(KeyboardInterrupt):
            installation.sweep()
    assert any(name.startswith(".modu-expired-") for name in files(output))


@pytest.mark.parametrize("then", ["a new period", "no period", "unreadable"])
def test_an_interrupted_delete_is_undone_when_the_period_no_longer_covers_the_copy(live, monkeypatch, then):
    installation, output, _ = live
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(output.parent))
    before = {name: (output / name).read_bytes() for name in files(output)}
    interrupted(installation, output, monkeypatch)
    if then == "unreadable":
        server_settings.save(installation.data, inspection_retention.SETTING, 2, "admin", after=0)
        (installation.data / server_settings.FOLDER / f"{inspection_retention.SETTING}.json").write_text("{")
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "0" if then == "no period" else "1")
    run_loop(installation, monkeypatch)
    assert {name: (output / name).read_bytes() for name in files(output)} == before
    report, = copy_records.copy_reports(installation.request).items
    assert report.left == {"not_expired" if then != "a new period" else "before_period": 2} and not report.removedTotal


@pytest.mark.parametrize("batch", [1, 200])
def test_a_period_changed_during_a_check_ends_that_check(live, monkeypatch, batch):
    """The rest of a long clean-up does not go on under the period that was taken back."""
    installation, output, _ = live
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(output.parent))
    installation.in_force()
    monkeypatch.setattr(inspection_retention.time, "time", lambda: 2**33)
    monkeypatch.setattr(inspection_retention, "BATCH", batch)
    remove = inspection_retention._remove

    def then_switched_off(*args):
        remove(*args)
        server_settings.save(installation.data, inspection_retention.SETTING, 0, "admin")

    monkeypatch.setattr(inspection_retention, "_remove", then_switched_off)
    run_loop(installation, monkeypatch)
    assert len(files(output)) == 1
    with copy_records.connection(installation.data) as db:
        assert [row["aside"] for row in db.execute("select aside from copies")] == [None]


def test_a_copy_in_the_making_when_the_period_is_set_is_not_covered(live, tmp_path):
    installation, output, _ = live
    source = tmp_path / "source"
    source.write_bytes(b"photo")
    with opened(output) as fd:
        written = inspection.copy_file(source, fd, f"{RUN}-9-사진.jpg")
        set_at = inspection_retention.time.time()
        installation.records("보관함", fd).wrote([(f"{RUN}-9-사진.jpg", written)])
    report = installation.sweep(since=set_at)
    assert not report.removed and left(report) == {"before_period": 3}


def test_the_number_of_earlier_copies_is_what_the_period_could_delete(live):
    installation, output, run = live
    count_of = lambda covers=lambda at: False: inspection_retention.existing_copies(installation.request, 2**40, covers)  # noqa: E731
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("MODU_INSPECTION_ROOTS", str(output.parent))
        assert count_of() == (2, 2) and count_of(lambda at: True) == (2, 0)
        assert inspection_retention.existing_copies(installation.request, 0, lambda at: False) == (0, 0)
        first, second = (output / name for name in files(output))
        (output / "합격").mkdir()
        (output / "합격" / f"{'b' * 32}-7-이전.jpg").write_bytes(b"copy of an earlier release")
        first.write_bytes(b"new contents")
        assert count_of() == (1, 1), "neither a copy without a record nor a changed one"
        # Another folder is there now. The period would cover the copies again when theirs is back.
        away = output.rename(output.with_name("보낸 저장소"))
        output.mkdir()
        assert count_of() == (2, 2)
        output.rmdir()
        with pytest.raises(inspection_retention.CopiesUnknown):
            count_of()
        away.rename(output)
        (installation.data / copy_records.FILE).write_bytes(b"no store" * 1000)
        with pytest.raises(inspection_retention.CopiesUnknown):
            count_of()


def test_copy_report_explains_output_outside_allowed_roots(live, monkeypatch):
    installation, output, _ = live
    before = files(output)
    monkeypatch.delenv("MODU_INSPECTION_ROOTS", raising=False)
    run_loop(installation, monkeypatch)
    report, = copy_records.copy_reports(installation.request).items
    assert report.outsideRoots
    assert "허용한 경로 밖" in report.error
    assert "사본을 세거나 지우지 않습니다" in report.error
    assert "선택하십시오" not in report.error
    assert report.unrecorded is None and not report.removed and files(output) == before
    with copy_records.connection(installation.data) as db:
        copy_records.save_report(db, "id-보관함", "보관함", output, {"error": copy_records._OLD_OUTSIDE_ROOTS})
    previous, = copy_records.copy_reports(installation.request).items
    assert previous.outsideRoots and previous.error == report.error
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(output.parent))
    run_loop(installation, monkeypatch)
    report, = copy_records.copy_reports(installation.request).items
    assert not report.outsideRoots and report.error is None
