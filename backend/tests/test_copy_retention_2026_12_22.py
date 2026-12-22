"""The retention period reaches every copy folder the product created, and no other folder.

From 2026-12-13 a copy folder is called ``<project>_<run time>_<run name>_복사 <copy time>`` and from 2026-12-14 a live
inspection sorts classes into ``분류 · <class>``. The clean-up knew only the earlier names, so with a retention period set
these copies stayed for ever. The copies here are made by the product's own functions.
"""
import json
import logging
import os
import re
import shutil
import sqlite3
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from backend.api.v2 import inspection, inspection_retention, live_copies
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_inspection_runs import sorting_folders, terminal  # noqa: F401

pytestmark = pytest.mark.skipif(not hasattr(os, "setxattr"), reason="Linux output filesystem required")
LATER = 2**62  # a cut-off after which every marked copy has expired
RUN = "a" * 32


@pytest.fixture(autouse=True)
def retention(monkeypatch):
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "2")


def sweep(output, cutoff=LATER, *args):
    fd = os.open(output, os.O_RDONLY)
    try:
        return inspection_retention.sweep(fd, cutoff, *args)
    finally:
        os.close(fd)


def files(folder):
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file())


def forget_folders(folder):
    """The state an earlier release left behind: marked files in folders that carry no mark."""
    for path in [folder, *folder.rglob("*")]:
        if path.is_dir():
            os.removexattr(path, inspection_retention.FOLDER)


@pytest.fixture(params=[False, True], ids=["operating", "trial"])
def batch(server, sorting_folders, monkeypatch, request):  # noqa: F811
    """A folder made with the button on the result screen. Returns (output folder, copy folder)."""
    _, api = server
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
    yield sorting_folders, sorting_folders / copied.json()["snapshot"]
    # The input and output folders belong to the whole module.
    for path in sorting_folders.iterdir():
        if path.is_dir() and path.name != "input":
            shutil.rmtree(path)


@pytest.mark.parametrize("earlier_release", [False, True])
def test_an_expired_copy_folder_is_removed_whole(batch, earlier_release):
    output, folder = batch
    inputs = files(output / "input")
    assert len(files(folder)) == 2
    if earlier_release:
        forget_folders(folder)
    assert sweep(output, 0) == [] and len(files(folder)) == 2, "not expired yet"
    assert sweep(output) == []
    assert not folder.exists()
    assert files(output / "input") == inputs


def test_copies_a_person_moved_or_copied_to_another_folder_stay_and_are_named(batch):
    output, folder = batch
    kept = output / "보관"
    shutil.copytree(folder, kept)  # copies the marks too
    own = folder / "따로 보관"
    own.mkdir()
    moved = next(folder.glob("나사/*"))
    moved.rename(own / moved.name)
    same_name = output / "다른 곳" / folder.name
    shutil.copytree(folder, same_name)
    before = files(kept), files(own), files(same_name)
    assert sweep(output) == sorted([f"{folder.name}/따로 보관", "다른 곳", "보관"])
    assert (files(kept), files(own), files(same_name)) == before
    assert files(folder) == [f"따로 보관/{moved.name}"]


@pytest.mark.parametrize("earlier_release", [False, True])
def test_a_pass_taken_back_expires_from_the_review_folder_of_its_copy(batch, monkeypatch, earlier_release):
    output, folder = batch
    (folder / "나사").rename(folder / "합격")
    if earlier_release:
        forget_folders(folder)
    name = files(folder / "합격")[0]
    row = dict(name=name, folder="out", snapshot=folder.name, exact=True, run=RUN, pid=1)

    @contextmanager
    def registered(*_):
        fd = os.open(output, os.O_RDONLY)
        yield None, fd
        os.close(fd)
    monkeypatch.setattr(live_copies, "_output", registered)
    assert live_copies._move(dict(id="p"), row, True) == (live_copies.MOVED, None)
    assert files(folder / "재검") == [name]
    assert sweep(output) == [] and not folder.exists()


def test_a_volume_that_takes_no_mark_does_not_keep_a_withdrawn_pass(batch, monkeypatch):
    output, folder = batch
    (folder / "나사").rename(folder / "합격")
    name = files(folder / "합격")[0]

    def refused(*_):
        raise OSError("not supported")

    @contextmanager
    def registered(*_):
        fd = os.open(output, os.O_RDONLY)
        yield None, fd
        os.close(fd)
    monkeypatch.setattr(live_copies, "_output", registered)
    monkeypatch.setattr(inspection_retention.os, "setxattr", refused)
    row = dict(name=name, folder="out", snapshot=folder.name, exact=True, run=RUN, pid=1)
    assert live_copies._move(dict(id="p"), row, True) == (live_copies.MOVED, None)
    assert files(folder / "재검") == [name]


def test_files_a_person_adds_to_a_copy_folder_stay(batch):
    output, folder = batch
    note = folder / "나사" / "3-메모.txt"
    note.write_text("현장 메모")
    sweep(output)
    assert files(folder) == ["나사/3-메모.txt"]


@pytest.fixture
def live(tmp_path):
    """A live inspection's class folders. Returns (output folder, projects folder)."""
    root = tmp_path / "projects" / "example" / "v2" / "inspections" / RUN
    root.mkdir(parents=True)
    output = tmp_path / "output"
    output.mkdir()
    recipe = {"mode": "sorting", "classes": ["나사", "가" * 100]}
    with sqlite3.connect(root / "run.sqlite") as db:
        db.row_factory = sqlite3.Row
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps({"watch": {"copyTo": "보관함"}}),))
        db.execute("create table photos(id, name, result, decision)")
        db.execute("create table snapshots(pid, copied)")
        db.execute("create table evidence(pid, details)")
        for i, label in enumerate(recipe["classes"], 1):
            (root / str(i)).write_bytes(str(i).encode())
            db.execute("insert into photos values(?,?,?,null)",
                       (i, f"{i}.jpg", json.dumps(dict(prediction=label, verdict=None))))
            db.execute("insert into snapshots values(?, 0)", (i,))
        db.commit()
        fd = os.open(output, os.O_RDONLY)
        try:
            inspection.copy_watch_results(root, db, fd, recipe=recipe)
        finally:
            os.close(fd)
    assert len(files(output)) == 2 and all(name.startswith("분류 · ") for name in files(output))
    return output, tmp_path / "projects"


def recorder(projects, *names):
    return lambda folder, label: inspection_retention.recorded_by_run(projects, names, folder, label)


def test_live_class_folders_expire(live):
    output, _ = live
    assert sweep(output, 0) == [] and len(files(output)) == 2
    assert sweep(output) == [] and not files(output)


def test_class_folders_of_an_earlier_release_expire_when_the_run_recorded_them(live):
    output, projects = live
    for folder in output.iterdir():
        forget_folders(folder)
    names = sorted(folder.name for folder in output.iterdir())
    assert sweep(output, LATER, recorder(projects, "다른 폴더")) == names and len(files(output)) == 2
    assert sweep(output, 0, recorder(projects, "보관함")) == []
    # From here on the folder itself carries the proof, also when the project is gone.
    shutil.rmtree(projects)
    assert sweep(output, LATER, recorder(projects, "보관함")) == [] and not files(output)


def test_a_class_folder_nobody_recorded_stays_and_is_named(live):
    output, projects = live
    source = next(output.glob("분류 · 나사"))
    own = output / "분류 · 보관"
    own.mkdir()
    file = next(source.iterdir())
    file.rename(own / file.name)
    assert sweep(output, LATER, recorder(projects, "보관함")) == ["분류 · 보관"]
    assert files(own) == [file.name]


def test_the_service_log_names_the_folders_it_kept_once(live, monkeypatch, caplog):
    """The hourly loop itself: it passes the run records on and reports a folder when it first finds it."""
    output, projects = live
    (output / "보관").mkdir()
    file = next(output.glob("분류 · 나사/*"))
    file.rename(output / "보관" / file.name)
    for folder in output.glob("분류 · *"):
        forget_folders(folder)
    monkeypatch.setattr(inspection_retention.time, "time", lambda: 2**40)

    class Stop:
        rounds = 0

        def is_set(self):
            return self.rounds >= 2

        def wait(self, seconds):
            self.rounds += 1

    from contextlib import contextmanager

    @contextmanager
    def registry(request):
        with sqlite3.connect(":memory:") as db:
            db.row_factory = sqlite3.Row
            db.execute("create table folders(name, output)")
            db.execute("insert into folders values('보관함', ?)", (str(output),))
            yield db

    @contextmanager
    def registered(request, kind, name):
        fd = os.open(output, os.O_RDONLY)
        try:
            yield output, fd
        finally:
            os.close(fd)

    monkeypatch.setattr(inspection_retention.inspection_folders, "registry", registry)
    monkeypatch.setattr(inspection_retention.inspection_folders, "registered", registered)
    started = []
    from backend.api.v2 import decision_records
    monkeypatch.setattr(decision_records, "background", lambda app, thread: started.append(thread))
    with caplog.at_level(logging.WARNING):
        inspection_retention.start(SimpleNamespace(state=SimpleNamespace(inspection_shutdown=Stop(),
                                                                          project_dir=str(projects))))
        started[0].join(30)
    told = [record.getMessage() for record in caplog.records if "확인할 수 없어 지우지 않았습니다" in record.getMessage()]
    assert len(told) == 1 and re.search("'보관'", told[0]) and "분류" not in told[0]
    assert files(output) == [f"보관/{file.name}"]
