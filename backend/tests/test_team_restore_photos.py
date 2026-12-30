"""A matching count alone cannot establish that the restored photos are the same."""
from contextlib import closing
import copy
import hashlib
import io
import json
import shutil
import sqlite3
import tarfile

import pytest
from fastapi.testclient import TestClient

from backend import team_restore
from backend.api.v2 import model_manifests
from backend.api.v2.server_setup import backup_overview
from backend.main import create_app
from backend.tests.test_api_v2 import create, imported, png


@pytest.fixture
def photos(tmp_path):
    root = tmp_path / "source"
    from backend.tests.prepared_installation import prepare
    prepare(root)
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api)
        imported(api, pid, per_label=2)
    v2 = next((root / "projects").glob(f"*-{pid}/v2"))
    live = next((v2 / "photos").glob("*/*.png"))
    digest = hashlib.sha256(live.read_bytes()).hexdigest()
    original = v2 / "originals" / digest[:2] / digest
    assert live.read_bytes() == original.read_bytes() != png(200)
    return root, live, original


@pytest.mark.parametrize("bound", [True, False])
def test_copied_installation_must_be_migrated_before_backup(photos, tmp_path, bound):
    import subprocess
    import sys

    root, live, original = photos
    if bound:
        team_restore.migrate(root, str(root))
    assert (root / team_restore.BINDING).exists() == bound
    copied = shutil.copytree(root, tmp_path / "copied")
    archive = tmp_path / "backup.tar.gz"
    command = [sys.executable, "-m", "backend.team_restore"]
    failed = subprocess.run([*command, "backup", str(copied), str(archive)],
                            capture_output=True, text=True, timeout=60)
    assert failed.returncode == 1 and "backend.team_restore migrate" in failed.stderr
    assert str(root) not in failed.stderr and str(copied) not in failed.stderr
    assert not archive.exists() and not (copied / "backups" / team_restore.BACKUP_STATUS).exists()
    attempt = backup_overview(copied, True).history[0]
    assert attempt.result == "failed" and "migrate" in attempt.error
    assert team_restore.old_root(copied) == str(root)
    subprocess.run([*command, "migrate", str(copied)], check=True, timeout=60)
    assert team_restore.old_root(copied) == str(copied)
    team_restore.backup(copied, archive)
    target = tmp_path / "restored"
    team_restore.restore(target, archive)
    assert (target / live.relative_to(root)).read_bytes() == original.read_bytes()
    assert backup_overview(target, True).lastRestore.photosVerified is True


@pytest.mark.parametrize("issue", ["live", "original", "project", "catalog"])
def test_failed_command_only_links_a_photo_error_to_a_known_project(photos, tmp_path, issue):
    import subprocess
    import sys

    root, live, original = photos
    project = original.parents[3] / "project.json"
    pid = json.loads(project.read_bytes())["id"]
    if issue == "project":
        project.write_text("{}")
    else:
        {"live": live, "original": original, "catalog": original.parents[2] / "catalog.sqlite"}[issue].unlink()
    archive = tmp_path / "failure.tar.gz"
    failed = subprocess.run(
        [sys.executable, "-m", "backend.team_restore", "backup", str(root), str(archive)],
        capture_output=True, text=True, timeout=60,
    )
    assert failed.returncode == 1 and not archive.exists()
    assert "재확인 필요" in failed.stderr
    view = backup_overview(root, True)
    assert not view.historyIncomplete and len(view.history) == 1
    attempt = view.history[0]
    assert attempt.result == "failed" and "재확인 필요" in attempt.error
    assert attempt.photoProjectId == (pid if issue in ("live", "original") else None)


def replace_member(source, target, name, change):
    found = False
    with tarfile.open(source) as before, tarfile.open(target, "w:gz") as after:
        for member in before:
            item = copy.copy(member)
            data = before.extractfile(member) if member.isfile() or member.islnk() else None
            if item.islnk():
                item.type = tarfile.REGTYPE
                item.linkname = ""
                data = io.BytesIO(data.read())
                item.size = len(data.getbuffer())
            if item.name == str(name):
                found = True
                updated = change(data.read())
                if updated is not None:
                    item.size = len(updated)
                    after.addfile(item, io.BytesIO(updated))
            else:
                after.addfile(item, data)
    assert found


@pytest.mark.parametrize("which", ["live", "original", "missing_original"])
def test_backup_checks_current_photos_against_the_catalogue(photos, tmp_path, which):
    root, live, original = photos
    archive = tmp_path / "first.tar.gz"
    team_restore.backup(root, archive)
    previous = (root / "backups" / team_restore.BACKUP_STATUS).read_bytes()
    if which == "missing_original":
        original.unlink()
    else:
        changed = live if which == "live" else original
        changed.unlink()
        changed.write_bytes(png(200))
        assert live.read_bytes() != original.read_bytes()
    failed = tmp_path / "second.tar.gz"
    with pytest.raises(ValueError, match="사진"):
        team_restore.backup(root, failed)
    assert not failed.exists()
    assert (root / "backups" / team_restore.BACKUP_STATUS).read_bytes() == previous
    target = tmp_path / "clean"
    team_restore.restore(target, archive)
    assert backup_overview(target, True).lastRestore.photosVerified is True
    assert (target / live.relative_to(root)).read_bytes() == (target / original.relative_to(root)).read_bytes()


@pytest.mark.parametrize("which", ["live", "original", "missing_original"])
def test_restore_refuses_a_changed_photo_even_with_a_matching_count(photos, tmp_path, which):
    root, live, original = photos
    archive = tmp_path / "backup.tar.gz"
    team_restore.backup(root, archive)
    bad = tmp_path / "other.tar.gz"
    name = live if which == "live" else original
    replace_member(archive, bad, name.relative_to(root),
                   lambda _: None if which == "missing_original" else png(200))
    target = tmp_path / "fresh"
    with pytest.raises(ValueError, match="사진"):
        team_restore.restore(target, bad)
    assert not target.exists()
    assert original.read_bytes() == live.read_bytes()


def test_legacy_photos_are_inventoried_without_finishing_an_interrupted_transfer(photos, tmp_path):
    root, live, original = photos
    v2 = original.parents[2]
    (v2 / "originals-ready").unlink()
    original.unlink()
    with closing(sqlite3.connect(v2 / "catalog.sqlite")) as db:
        db.execute("update photos set digest=null, body=json_remove(body, '$.sha256')")
        db.commit()
    archive = tmp_path / "backup.tar.gz"
    team_restore.backup(root, archive)
    assert not original.exists()
    other = tmp_path / "changed.tar.gz"
    replace_member(archive, other, live.relative_to(root), lambda _: png(200))
    target = tmp_path / "fresh"
    with pytest.raises(ValueError, match="사진 목록 SHA-256 불일치"):
        team_restore.restore(target, other)
    assert not target.exists()
    team_restore.restore(target, archive)
    assert (target / live.relative_to(root)).read_bytes() == live.read_bytes()
    assert not (target / original.relative_to(root)).exists()


def test_existing_archives_without_a_photo_inventory_still_restore(photos, tmp_path):
    root, live, original = photos
    archive = tmp_path / "backup.tar.gz"
    team_restore.backup(root, archive)

    def previous_format(raw):
        manifest = json.loads(raw)
        for project in manifest["projects"].values():
            assert len(project.pop("photoInventory")) == 64
        return json.dumps(manifest).encode()

    previous = tmp_path / "previous.tar.gz"
    replace_member(archive, previous, team_restore.MANIFEST, previous_format)
    target = tmp_path / "fresh"
    team_restore.restore(target, previous)
    assert backup_overview(target, True).lastRestore.photosVerified is False
    assert (target / live.relative_to(root)).read_bytes() == original.read_bytes()


@pytest.mark.parametrize("issue", ["project", "state", "catalog", "empty", "bad_state", "orphans", "no_meta", "extra_meta", "count", "digest", "label", "name"])
def test_damaged_catalogue_cannot_shrink_or_reinitialize_a_backup(photos, tmp_path, issue):
    root, live, original = photos
    v2 = original.parents[2]
    db_file = v2 / "catalog.sqlite"
    if issue in ("project", "state", "catalog"):
        {"project": v2.parent / "project.json", "state": v2 / "state.json", "catalog": db_file}[issue].unlink()
    elif issue == "empty":
        db_file.write_bytes(b"")
    elif issue == "bad_state":
        (v2 / "state.json").write_text("{")
    elif issue == "orphans":
        db_file.unlink()
        for photo in (v2 / "photos").rglob("*.png"):
            photo.unlink()
    else:
        with closing(sqlite3.connect(db_file)) as db:
            db.execute({
                "no_meta": "delete from meta",
                "extra_meta": "insert into meta select 2,body,counts from meta",
                "count": "delete from photos where rowid=(select min(rowid) from photos)",
                "digest": "update photos set digest=null",
                "label": "update photos set label=null",
                "name": "update photos set filename='lost.png'",
            }[issue])
            db.commit()
    before = db_file.read_bytes() if db_file.exists() else None
    archive = tmp_path / "partial.tar.gz"
    with pytest.raises(ValueError, match="재확인 필요"):
        team_restore.backup(root, archive)
    assert not archive.exists()
    assert not (root / "backups" / team_restore.BACKUP_STATUS).exists()
    assert (db_file.read_bytes() if db_file.exists() else None) == before
    if issue != "orphans":
        assert live.read_bytes() == original.read_bytes()
    else:
        assert original.is_file()


@pytest.mark.parametrize("empty", [False, True])
def test_unmigrated_project_is_counted_in_memory(photos, tmp_path, empty):
    root, live, original = photos
    v2 = original.parents[2]
    db_file = v2 / "catalog.sqlite"
    with closing(sqlite3.connect(db_file)) as db:
        state = json.loads(db.execute("select body from meta").fetchone()[0])
        for key in ("photos", "jobs"):
            state[key] = {pid: json.loads(raw) for pid, raw in db.execute(f"select id,body from {key}")}
    if empty:
        for photo in (v2 / "photos").rglob("*.png"):
            photo.unlink()
        for photo in (v2 / "originals").rglob("*"):
            if photo.is_file():
                photo.unlink()
        state.update(photos={}, jobs={})
    else:
        (v2 / "originals-ready").unlink()
    (v2 / "state.json").write_text(json.dumps(state))
    db_file.unlink()
    archive = tmp_path / "snapshot.tar.gz"
    receipt = team_restore.backup(root, archive)
    assert receipt["projects"] == 1
    assert receipt["photos"] == len(state["photos"]) == (0 if empty else 4)
    assert not db_file.exists()
    target = tmp_path / "fresh"
    team_restore.restore(target, archive)
    assert not (target / db_file.relative_to(root)).exists()
    assert backup_overview(target, True).lastRestore.photos == receipt["photos"]


@pytest.mark.parametrize("issue", ["missing", "corrupt", "manifest"])
def test_training_inputs_remain_protected_after_photo_deletion(photos, tmp_path, issue):
    from backend.api.v2 import model_manifests

    root, live, original = photos
    v2 = original.parents[2]
    key = "snapshot"
    with closing(sqlite3.connect(v2 / "catalog.sqlite")) as db:
        pid, raw = db.execute("select id,body from photos where digest=?", (original.name,)).fetchone()
        project = dict(json.loads((v2.parent / "project.json").read_text()), project_dir=str(v2.parent))
        snapshot = model_manifests.freeze(project, {"photos": {pid: json.loads(raw)}}, {})
        job = dict(kind="training", last_state="stopped", manifestDigest=snapshot)
        db.execute("insert into jobs values(?,0,0,?)", (key, json.dumps(job)))
        db.execute("delete from photos where id=?", (pid,))
        db.execute("update meta set counts=json_set(counts,'$.total',(select count(*) from photos))")
        db.commit()
    live.unlink()
    assert team_restore.backup(root, tmp_path / "valid.tar.gz")["photos"] == 3
    if issue == "manifest":
        (model_manifests.directory(project, snapshot) / "manifest.json").unlink()
    else:
        original.unlink()
        if issue == "corrupt":
            original.write_bytes(png(200))
    archive = tmp_path / "invalid.tar.gz"
    with pytest.raises(ValueError, match="사진 원본|학습 입력 기록"):
        team_restore.backup(root, archive)
    assert not archive.exists()


@pytest.mark.parametrize("issue", ["missing", "corrupt", "symlink", "disk_full"])
def test_storage_verification_distinguishes_an_absent_copy_from_a_conflicting_one(photos, tmp_path, issue, monkeypatch):
    import errno
    from backend.api.v2 import model_manifests

    root, live, original = photos
    pid = json.loads((original.parents[3] / "project.json").read_bytes())["id"]
    path = f"/api/v2/projects/{pid}/photos"
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        assert api.post(path + "/verify").json()["verified"] == 4
        original.unlink()
        if issue == "corrupt":
            original.write_bytes(png(200))
        if issue == "symlink":
            outside = tmp_path / "previous"
            outside.write_bytes(live.read_bytes())
            original.symlink_to(outside)
        if issue == "disk_full":
            def full(*_):
                raise OSError(errno.ENOSPC, "no space")
            monkeypatch.setattr(model_manifests, "preserve", full)
        before = api.get(path).json()["items"]
        check = api.post(path + "/verify")
        assert check.status_code == 409
        assert "보관한 원본" in check.json()["message"]
        assert original.is_symlink() == (issue == "symlink")
        if issue in {"missing", "disk_full"}:
            assert not original.exists()
            assert check.json()["code"] == "stored_original_missing"
        else:
            assert check.json()["code"] == "stored_original_integrity"
        reindexed = api.post(path + "/reindex")
        if issue == "missing":
            assert reindexed.json()["indexed"] == 4
            assert original.read_bytes() == live.read_bytes()
            assert api.post(path + "/verify").json()["verified"] == 4
        elif issue == "disk_full":
            assert reindexed.status_code == 507
            assert reindexed.json()["code"] == "disk_nearly_full"
            assert not original.exists()
        else:
            assert reindexed.status_code == 409
            assert reindexed.json()["code"] == "stored_original_integrity"
            if issue == "symlink":
                assert original.is_symlink() and outside.read_bytes() == live.read_bytes()
            else:
                assert original.read_bytes() == png(200) != live.read_bytes()
        assert api.get(path).json()["items"] == before


@pytest.mark.parametrize("issue", ["folder", "photo", "missing", "link", "unlabeled"])
def test_an_incomplete_folder_scan_never_discards_photos(photos, tmp_path, issue):
    import os
    from backend.api.v2 import store

    root, live, original = photos
    project = json.loads((original.parents[3] / "project.json").read_bytes())
    path = "/api/v2/projects/" + project["id"] + "/photos"
    v2 = original.parents[2]
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        before = api.get(path).json()["items"]
        assert len(before) == 4
        previous = original.read_bytes()
        with pytest.MonkeyPatch.context() as patch:
            if issue == "folder":
                scan = os.scandir

                def inaccessible(directory):
                    if directory == live.parent:
                        raise PermissionError("no access")
                    return scan(directory)

                patch.setattr(os, "scandir", inaccessible)
            elif issue == "photo":
                checksum = store.sha256_file

                def inaccessible_file(filename):
                    if filename == live:
                        raise PermissionError("no access")
                    return checksum(filename)

                patch.setattr(store, "sha256_file", inaccessible_file)
            elif issue == "link":
                link = live.parent / "linked.png"
                link.symlink_to(original)
            else:
                folder = v2 / ("photos" if issue == "missing" else "unlabeled")
                folder.rename(tmp_path / "detached")
            for operation in ("verify", "reindex-preview", "reindex"):
                result = api.post(path + "/" + operation)
                assert result.status_code == 409
                assert result.json()["code"] == ("photo_folder_link" if issue == "link" else "photo_folder_unavailable")
                assert str(root) not in result.json()["message"]
                assert api.get(path).json()["items"] == before
                assert original.read_bytes() == previous
            if issue == "link":
                link.unlink()
            elif issue in {"missing", "unlabeled"}:
                (tmp_path / "detached").rename(folder)
        assert api.post(path + "/verify").json()["verified"] == 4


def test_preservation_does_not_publish_an_index_when_an_old_evaluation_input_is_gone(photos):
    from backend.api.v2 import model_manifests

    root, live, original = photos
    v2 = original.parents[2]
    project = dict(json.loads((v2.parent / "project.json").read_text()), project_dir=str(v2.parent))
    app = create_app(project_dir=str(root / "projects"))
    path = "/api/v2/projects/" + project["id"] + "/photos"
    with closing(sqlite3.connect(v2 / "catalog.sqlite")) as db:
        pid, raw = db.execute("select id,body from photos where digest=?", (original.name,)).fetchone()
        current = model_manifests.freeze(project, {"photos": {}}, {})
        evaluation = model_manifests.freeze(project, {"photos": {pid: json.loads(raw)}}, {})
        job = dict(kind="training", last_state="stopped", manifestDigest=current,
                   evaluations=[{"manifestDigest": evaluation}])
        db.execute("insert into jobs values(?,0,0,?)", ("snapshot", json.dumps(job)))
        db.commit()
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        assert api.delete(path + "/" + pid).is_success
        assert not live.exists() and original.is_file()
        assert api.post(path + "/verify").json()["verified"] == 3
        source = original.read_bytes()
        original.unlink()
        assert api.post(path + "/verify").json()["code"] == "stored_original_integrity"
        live.write_bytes(png(201))
        previous = api.get(path).json()["items"]
        bad = api.post(path + "/reindex")
        assert bad.status_code == 409
        assert bad.json()["code"] == "stored_original_integrity"
        assert api.get(path).json()["items"] == previous
        assert not original.exists()
        original.write_bytes(source)
        assert api.post(path + "/reindex").json()["indexed"] == 4
        assert api.post(path + "/verify").json()["verified"] == 4


def test_reindex_requires_the_same_photo_paths_and_bytes_as_the_preview(photos, tmp_path):
    root, live, original = photos
    project = json.loads((original.parents[3] / "project.json").read_bytes())
    path = "/api/v2/projects/" + project["id"] + "/photos/reindex"
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        before = api.get(path.removesuffix("/reindex")).json()["items"]
        moved = next(p for p in live.parents[1].glob("*/*.png") if p != live)
        moved.rename(tmp_path / "removed.png")
        live.unlink()
        live.write_bytes(png(200))
        added = live.with_name("added.png")
        added.write_bytes(png(201))
        preview = api.post(path + "-preview")
        assert preview.status_code == 200
        counts = preview.json()
        revision = counts.pop("revision")
        assert len(revision) == 64
        assert counts == dict(projectName=project["name"], registered=4, unchanged=2, missing=1, added=1, changed=1, indexed=4)
        assert api.get(path.removesuffix("/reindex")).json()["items"] == before
        # Swapping two contents preserves every count. The approval must still become stale.
        added.write_bytes(png(200))
        live.write_bytes(png(201))
        current = api.post(path + "-preview").json()
        latest = current.pop("revision")
        assert current == counts and latest != revision
        for invalid in (revision, ""):
            stale = api.post(path, headers={"X-Modu-Photo-Revision": invalid})
            assert stale.status_code == 412 and stale.json()["code"] == "photo_index_changed"
            assert api.get(path.removesuffix("/reindex")).json()["items"] == before
        assert api.post(path, headers={"X-Modu-Photo-Revision": latest}).json() == {"indexed": 4}
        after = api.get(path.removesuffix("/reindex")).json()["items"]
        assert len({p["id"] for p in before} & {p["id"] for p in after}) == 2
        assert api.post(path + "-preview").json()["unchanged"] == 4


def test_reindex_declines_a_late_change_or_a_changed_project(photos, monkeypatch):
    from backend.api.v2 import original_verification

    root, live, original = photos
    project = json.loads((original.parents[3] / "project.json").read_bytes())
    base = "/api/v2/projects/" + project["id"]
    path = base + "/photos/reindex"
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        def reviewed():
            return {"X-Modu-Photo-Revision": api.post(path + "-preview").json()["revision"]}

        first = reviewed()
        before = api.get(base + "/photos").json()["items"]
        assert api.patch(base, json={"name": "새 검사"}).is_success
        assert api.post(path, headers=first).status_code == 412
        check = original_verification.verify_storage

        def move_after_check(*args, **kwargs):
            check(*args, **kwargs)
            live.unlink()

        monkeypatch.setattr(original_verification, "verify_storage", move_after_check)
        stale = api.post(path, headers=reviewed())
        assert not live.exists()
        assert stale.status_code == 412 and stale.json()["code"] == "photo_index_changed"
        assert api.get(base + "/photos").json()["items"] == before


def test_the_digest_in_a_backup_takes_the_names_as_they_are_stored(photos):
    """A restore compares it with the one that an earlier version wrote. Two spellings of one label are the same mark for
    the evaluation of a model, never for this digest: a changed rule would refuse every backup made before it."""
    root, _, original = photos
    box = dict(cls="Scratch", x=1, y=2, w=3, h=4)
    assert model_manifests.truth(dict(label="NG", maskClasses=["Dent"], boxes=[box]), stored=True) == [
        b'["label","NG"]', b'["maskClasses",["Dent"]]', b'{"cls":"Scratch","h":4,"w":3,"x":1,"y":2}']

    def inventory():
        return next(iter(team_restore.inventory(root).values()))["photoInventory"]

    found = []
    with closing(sqlite3.connect(original.parents[2] / "catalog.sqlite")) as db:
        for name in ("Dent", "dent", "Dent"):
            db.execute("update photos set body=json_set(body,'$.maskClasses',json_array(?))", (name,))
            db.commit()
            found.append(inventory())
    assert found[0] == found[2] != found[1]


def test_inventory_tracks_effective_split_and_accepted_annotations(photos):
    root, _, original = photos
    v2 = original.parents[2]

    def inventory():
        return next(iter(team_restore.inventory(root).values()))["photoInventory"]

    before = inventory()
    with closing(sqlite3.connect(v2 / "catalog.sqlite")) as db:
        db.execute("update photos set body=json_set(body,'$.split','unused')")
        db.commit()
        assert inventory() == before
        db.execute("update photos set split='val'")
        db.commit()
        after_split = inventory()
        assert after_split != before
        db.execute("update photos set body=json_set(body,'$.acceptedText','확인')")
        db.commit()
        assert inventory() not in {before, after_split}
