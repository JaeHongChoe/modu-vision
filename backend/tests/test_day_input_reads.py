"""An input page holds no snapshot, even when another project is added to the same store."""
from contextlib import contextmanager
import sqlite3

import pytest

from backend.api.v2 import line_keys, operations_status


@pytest.mark.usefixtures("opened_release")
def test_home_opens_keys_once_per_page_and_reads_changes(tmp_path, monkeypatch):
    folder = tmp_path / "projects"
    folder.mkdir()
    kid = line_keys.issue(folder, "a", "actor", "입고")["id"]
    original = line_keys.connect
    opened = []

    @contextmanager
    def observe(target):
        with original(target) as db:
            opened.append(db)
            yield db

    monkeypatch.setattr(line_keys, "connect", observe)
    with line_keys.input_page():
        assert line_keys.input_sources(folder, "a")[0][1] == 0
        assert line_keys.input_sources(folder, "b") == []
        assert len(opened) == 1
        assert line_keys.revoke(folder, "a", kid, "actor")
        assert line_keys.input_sources(folder, "a")[0][1] == 1
        assert len(opened) == 2  # a separate connection for the write
    with pytest.raises(sqlite3.ProgrammingError):
        opened[0].execute("select 1")
    with line_keys.input_page():
        assert line_keys.input_sources(folder, "a")[0][1] == 1
    assert len(opened) == 3


def test_absent_delivery_ledger_needs_no_scan(tmp_path, monkeypatch):
    project = dict(project_dir=str(tmp_path))
    monkeypatch.setattr(operations_status, "status", lambda *_a, **_kw: pytest.fail("unexpected status scan"))
    operations_status.queue_alerts(project)
    assert not (tmp_path / "v2").exists()


@pytest.mark.usefixtures("opened_release")
def test_today_reuses_the_key_reader_across_projects_not_requests(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.tests.test_api_v2 import create

    folder = tmp_path / "projects"
    app = create_app(project_dir=str(folder))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        ids = {create(api, f"검사 {i}") for i in range(4)}
        line_keys.issue(folder, min(ids), "actor", "입고")
        original = line_keys.connect
        opened = []

        @contextmanager
        def observe(target):
            with original(target) as db:
                opened.append(db)
                yield db

        monkeypatch.setattr(line_keys, "connect", observe)
        seen = set()
        for offset in (0, 2):
            page = api.get("/api/v2/home", params={"offset": offset, "limit": 2}).raise_for_status()
            seen.update(item["projectId"] for item in page.json()["items"])
            assert len(opened) == offset // 2 + 1
        assert seen == ids


def test_first_cards_keep_the_counts_cover_and_labels_without_unpacking_photos(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.api.v2 import photo_pages
    from backend.tests.test_api_v2 import create, imported

    app = create_app(project_dir=str(tmp_path / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api)
        imported(api, pid)
        expected = api.get("/api/v2/projects/" + pid).json()
        assert expected["photoCount"] and expected["coverUrl"] and expected["labels"]
        read = photo_pages.records

        def observe(db, table, *args):
            assert table != "photos"
            return read(db, table, *args)

        monkeypatch.setattr(photo_pages, "records", observe)
        card, = api.get("/api/v2/projects").raise_for_status().json()["items"]
        for key in ("id", "photoCount", "coverUrl", "labels", "legacyNormalLabels", "resume", "access"):
            assert card.get(key) == expected.get(key), key


def test_inspection_list_reuses_one_reader_but_observes_job_transitions(tmp_path, monkeypatch):
    from backend.api.v2 import inspection
    from backend.engine.job_store import JobStore

    book = JobStore(tmp_path / "ledger.sqlite3")
    actor = dict(workspace_id="local", project_id="one", actor_id="test", mode="local")
    project = dict(project_dir=str(tmp_path))
    job = book.submit(actor, str(tmp_path), "inspection", {}, job_id="job_one")
    opened = []
    connect = book._connect

    @contextmanager
    def observe():
        with connect() as db:
            opened.append(db)
            yield db

    monkeypatch.setattr(book, "_connect", observe)
    monkeypatch.setattr(inspection, "ledger", lambda: book)
    with inspection.listed_jobs():
        assert inspection.registered_job(project, "job_one")["state"] == "accepted"
        book.transition("job_one", job.revision, "complete")
        assert inspection.registered_job(project, "job_one")["state"] == "completed"
        with pytest.raises(inspection.UnlinkedInspection):
            inspection.registered_job(dict(project_dir="other"), "job_one")
        assert len(opened) == 2  # reader and writer
    with pytest.raises(sqlite3.ProgrammingError):
        opened[0].execute("select 1")


@pytest.mark.parametrize("classes,gate,expected", [
    (["old", "NG"], dict(normalClass="old", cutoff=.7), "normal_label_changed"),
    (["OK", "NG"], dict(normalClass="NG", cutoff=.7), "normal_label_changed"),
    (["OK", "NG"], dict(normalClass=None, cutoff=None), "no_field_gate"),
    (["OK", "NG"], dict(normalClass="OK", cutoff=.7), None),
])
def test_training_hold_uses_the_current_good_label_and_the_models_own_gate(tmp_path, classes, gate, expected):
    from backend.tests.model_fixture import write_model

    project = dict(task="classification", models_dir=str(tmp_path))
    state = dict(labels=["OK", "NG"], photos={}, normal_label="OK", explicit_roles=True)
    write_model(tmp_path / "m", classes=classes, passGate=gate)
    assert operations_status.training_hold(project, state, "m") == expected


def test_notice_counts_only_return_folders_once_per_hour(tmp_path, monkeypatch):
    from backend.api.v2 import upgrade_space

    data = tmp_path / "data"
    kept = ".after-upgrade-20261201T000000Z"
    folders = [tmp_path / ("data" + kept), data / kept, data / "backups" / (kept + "-2")]
    for folder in folders:
        folder.mkdir(parents=True)
        (folder / "record").write_bytes(b"abc")
    (folders[0] / "link").symlink_to(folders[1])
    (folders[1] / "same").hardlink_to(folders[0] / "record")
    (data / (kept + "-bad")).mkdir()
    (data / (kept + "-3")).symlink_to(folders[2])
    assert upgrade_space._measure(data) == (3, 9)
    jobs = []
    clock = [0]
    from types import SimpleNamespace
    monkeypatch.setattr(upgrade_space, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(upgrade_space, "threading", SimpleNamespace(
        Thread=lambda target, args, daemon: SimpleNamespace(start=lambda: jobs.append(lambda: target(*args)))))
    assert upgrade_space.notice(data) is None and upgrade_space.notice(data) is None
    assert len(jobs) == 1
    jobs.pop()()
    clock[0] = 3599
    notice = upgrade_space.notice(data)
    assert "3개에 9바이트" in notice and "백업" in notice and not jobs
    current = dict(storageIssues=["low_disk_space"], afterUpgrade=notice)
    assert notice in operations_status._storage_notices(current)["storage", "low_disk_space"][1]
    clock[0] += 1
    assert upgrade_space.notice(data) == notice and len(jobs) == 1
    jobs.pop()()
