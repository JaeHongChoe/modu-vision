"""What the first page keeps of a project between two questions never answers for a project that was renamed, deleted, put back
from a backup or moved: the project file and the numbers of the page (kept over requests), and the open catalogue (kept inside
the card of one project in one request)."""
import json
import os
from pathlib import Path
import shutil
import sqlite3

import pytest

from backend.api.v2 import at_rest, drift_watch, home_summary, paging, photo_pages, routes, shared_cards, store
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, stand_in, terminal, upload


@pytest.fixture
def listed(server, monkeypatch):  # noqa: F811
    """A project of which both pages keep everything, and what they say of it."""
    app, api = server
    stand_in(monkeypatch, held_pass)
    monkeypatch.setattr(at_rest, "SETTLED", 0)
    monkeypatch.setattr(drift_watch, "speaks", lambda directory: True)
    for module, names in ((home_summary, ("COMPUTE_SECONDS", "WAIT_SECONDS")), (routes, ("LIST_COMPUTE_SECONDS", "LIST_WAIT_SECONDS"))):
        for name in names:
            monkeypatch.setattr(module, name, 120)
    shared_cards.forget()
    pid, base, project = goodbad(app, api, "처음 이름")
    terminal(api, upload(api, base, ["a.png"]))
    folder = Path(project["project_dir"])

    def say():
        """(name, photos that wait for a person) in the two pages, or None."""
        found = []
        for route, key in (("projects", "id"), ("home", "projectId")):
            rows = api.get(f"/api/v2/{route}?limit=500").raise_for_status().json()["items"]
            found.append(next((row for row in rows if row[key] == pid), None))
        return None if found == [None, None] else (found[0]["name"], found[1]["awaitingReviewCount"])

    def kept():
        """Asked until both pages answer from what they keep, so that the case is about a kept answer."""
        said = [say() for _ in range(3)][-1]
        held = [key for key in shared_cards._kept if json.loads(key[0])[1] == project["project_dir"]]
        assert str(folder) in paging._manifests and len(held) == 2, held
        return said
    assert kept() == ("처음 이름", 1)
    yield api, base, folder, say, kept
    shared_cards.forget()


def renamed(folder, name):
    """By another program, in the way the service writes the file."""
    manifest = folder / "project.json"
    other = manifest.with_suffix(".new")
    other.write_text(json.dumps(dict(json.loads(manifest.read_text(encoding="utf-8")), name=name), ensure_ascii=False), encoding="utf-8")
    other.replace(manifest)


def test_a_renamed_project_has_its_new_name(listed):
    api, base, folder, say, kept = listed
    api.patch(base, json={"name": "둘째 이름"}).raise_for_status()
    assert kept() == ("둘째 이름", 1)
    renamed(folder, "셋째 이름")
    assert say() == ("셋째 이름", 1)


def test_a_deleted_project_is_in_no_list(listed):
    api, base, folder, say, kept = listed
    aside = folder.with_name("." + folder.name)
    folder.rename(aside)          # away by hand: nothing told the service
    assert say() is None
    aside.rename(folder)
    assert kept() == ("처음 이름", 1)
    shutil.rmtree(folder)
    assert say() is None


def test_a_project_put_back_from_a_backup_is_the_one_of_the_backup(listed, tmp_path):
    api, base, folder, say, kept = listed
    shutil.copytree(folder, tmp_path / "backup")   # keeps the times of the files, as a backup does
    terminal(api, upload(api, base, ["b.png"]))
    renamed(folder, "나중 이름")
    assert kept() == ("나중 이름", 2)
    folder.rename(tmp_path / "later")
    shutil.copytree(tmp_path / "backup", folder)
    assert say() == ("처음 이름", 1)


def test_another_project_in_the_same_place_answers_for_itself(tmp_path, monkeypatch):
    """The folder of the data was moved: its projects say their new place, and what stands in the old one speaks for itself."""
    from backend.api import routes_project

    monkeypatch.setattr(at_rest, "SETTLED", 0)
    monkeypatch.setattr(routes_project, "reading", lambda: True)

    def made(root, name):
        folder = tmp_path / root / "project"
        folder.mkdir(parents=True)
        (folder / "project.json").write_text(json.dumps(dict(
            id="0123456789ab", name=name, task="classification", created_at="2026-12-30T00:00:00Z", updated_at="2026-12-30T00:00:00Z",
            **{key: str(folder / key) for key in ("project_dir", "dataset_dir", "models_dir", "reports_dir", "annotations_dir")})), encoding="utf-8")
        return folder
    first = made("data", "하나")
    for _ in range(2):
        said = paging._load(first, True)
        assert (said["name"], said["project_dir"]) == ("하나", str(first)) and str(first) in paging._manifests
    said["name"] = "바꾼 답"   # an answer belongs to the one who asked
    assert paging._load(first, True)["name"] == "하나"
    (tmp_path / "data").rename(tmp_path / "moved")
    moved = tmp_path / "moved" / "project"
    said = paging._load(moved, True)
    assert (said["name"], said["project_dir"], said["models_dir"]) == ("하나", str(moved), str(moved / "models"))
    with pytest.raises(routes_project.HTTPException):
        paging._load(first, True)
    assert paging._load(made("data", "둘"), True)["name"] == "둘"


@pytest.mark.skipif(os.name == "nt", reason="open SQLite files cannot be moved on Windows")
@pytest.mark.parametrize("change", ("renamed", "deleted", "restored", "moved"))
def test_the_open_catalogue_of_a_card_never_answers_for_another_one(tmp_path, change):
    folder = tmp_path / "data" / "project"
    folder.mkdir(parents=True)
    project = store.ListedProject(dict(project_dir=str(folder), task="classification"), folder)
    store.init_project(project)

    def says(name):
        with store.transaction(project) as state:
            state["probe"] = name
    says("하나")
    shutil.copytree(folder, tmp_path / "backup")
    says("둘")
    with photo_pages.card(project):
        assert store.metadata(project)[0]["probe"] == "둘"
        assert photo_pages._card.get().db is not None   # the handle that the next question would take
        if change == "renamed":   # by another connection, while this one is idle
            with sqlite3.connect(folder / "v2" / "catalog.sqlite") as db:
                db.execute("update meta set body=json_set(body,'$.probe','셋')")
            db.close()
            assert store.metadata(project)[0]["probe"] == "셋"
            return
        if change == "deleted":
            shutil.rmtree(folder)
        else:
            (folder if change == "restored" else folder.parent).rename(tmp_path / "away")
        if change == "restored":
            shutil.copytree(tmp_path / "backup", folder)
            assert store.metadata(project)[0]["probe"] == "하나"
        else:
            with pytest.raises((sqlite3.Error, OSError, store.ApiV2Error)):
                store.metadata(project)
