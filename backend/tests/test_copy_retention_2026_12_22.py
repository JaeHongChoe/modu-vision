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


@pytest.fixture(params=[False, True], ids=["operating", "trial"])
def batch(server, sorting_folders, monkeypatch, request):  # noqa: F811
    """A folder made with the button on the result screen. Returns (installation, output folder, copy folder)."""
    app, api = server
    base = "/api/v2/projects/" + create(api)
    api.post(base + "/labels", json={"name": "나사"}).raise_for_status()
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
        prediction="나사", confidence=1.0, verdict=None))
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
                inspection.copy_watch_results(root, db, fd, recipe=recipe, records=installation.records("보관함", fd))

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
    assert installation.sweep(cutoff=0).removed == 1, "it had expired already"
    assert installation.sweep().removed == 1 and not files(output) and not installation.recorded()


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
    row = dict(folder="보관함", name=name, run=RUN, pid=1, snapshot=snapshot)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(live_copies, "_output", lambda *_: _nested(output))
        assert live_copies._move(dict(project_dir=str(project)), row, True) == (live_copies.MOVED, None)
        # A move that ran out of time and is found done by the retry names the same two places.
        placed = row.pop("placed")
        assert live_copies._move(dict(project_dir=str(project)), row, True) == (live_copies.MOVED, "already_in_review_folder")
        assert row["placed"] == placed
    copy_records.moved(installation.data, *placed)
    assert files(output) == installation.recorded() == [f"{within}재검/{name}"]
    assert installation.sweep().removed == 1 and not files(output)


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
    run_loop(SimpleNamespace(data=tmp_path / "data"), monkeypatch)
    assert [path.name for path in (tmp_path / "data").iterdir()] == ["projects"]


def test_a_withdrawn_pass_is_settled_before_its_copy_record_is_written(tmp_path, monkeypatch):
    """The record serves the clean-up weeks later. A store that is busy must not keep the move from being recorded."""
    import threading

    from backend.api.v2 import decision_records, store

    project = dict(id="example", task="classification", project_dir=str(tmp_path / "projects/example"))
    store.v2_dir(project).mkdir(parents=True)
    with decision_records.connection(store.v2_dir(project)) as db:
        db.execute("insert into mes.live_copy_returns(run,pid,name,photo,folder,state,at) "
                   "values(?,1,'name','photo','보관함','pending','2026-12-22')", (RUN,))
    busy, written = threading.Event(), []

    def move(project, row, known):
        row["placed"] = "output", "합격/name", "재검/name"
        return live_copies.MOVED, None

    monkeypatch.setattr(live_copies, "_known_pass", lambda *_: (True, True))
    monkeypatch.setattr(live_copies, "_move", move)
    monkeypatch.setattr(copy_records, "moved", lambda *placed: (busy.wait(30), written.append(placed)))
    try:
        assert live_copies.settle(project, retry=True, wait=20) == 1
        with decision_records.connection(store.v2_dir(project)) as db:
            assert db.execute("select state from mes.live_copy_returns").fetchone()[0] == "moved" and not written
    finally:
        busy.set()
    live_copies._recorder.submit(lambda: None).result(30)
    assert written == [(tmp_path.resolve(), "output", "합격/name", "재검/name")]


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
    with copy_records.connection(installation.data) as db:
        copy_records.period_since(db, int(days), 0)   # in force since before the copies were written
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
