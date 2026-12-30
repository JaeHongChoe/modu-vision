"""Offline relocation rehearsal. Each fresh process uses only the fixture installation."""

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
import time


def stage(root, action, ids):
    from fastapi.testclient import TestClient
    from backend.main import create_app

    app = create_app(str(root / "projects"))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "smoke"
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        exercise(api, root, action, ids)


def exercise(api, root, action, ids):
    from backend.tests.test_api_v2 import create, imported, png, wait
    from backend.api.v2 import decision_records

    if action == "create":
        projects = [create(api, task, task) for task in ("classification", "detection", "segmentation")]
        from backend.tests.test_api_v2_segmentation import sample

        for task_id, files in zip(projects[1:], [[("files", ("one.png", png(), "image/png"))], sample(0)]):
            base = f"/api/v2/projects/{task_id}"
            api.post(base + "/labels", json={"name": "pit"}).raise_for_status()
            job = api.post(base + "/imports", files=files).json()["id"]
            assert wait(api, task_id, job)["state"] == "done"
        pid = projects[0]
        imported(api, pid)
        model = api.post(f"/api/v2/projects/{pid}/training", json={"speed": "fast"}).json()["id"]
        assert wait(api, pid, model)["state"] == "done"
        designated = api.put(f"/api/v2/projects/{pid}/models/{model}/active", json={"reason": "이전 시험"})
        assert designated.status_code == 200, designated.text
        folder = next((root / "projects").glob("classification-*"))
        with decision_records.connection(folder / "v2") as db:
            decision_records.save(db, dict(decisionId="saved", source="run", time="2026-12-03T00:00:00Z", modelId=model))
        ids.write_text(json.dumps([projects, model]), encoding="utf-8")
    else:
        projects, model = json.loads(ids.read_bytes())
        for pid in projects:
            assert api.get(f"/api/v2/projects/{pid}").status_code == 200
        for pid in projects[1:]:
            assert len(api.get(f"/api/v2/projects/{pid}/photos").json()["items"]) == 1
        base = f"/api/v2/projects/{projects[0]}"
        assert api.get(base + "/decisions").json()["items"][0]["decisionId"] == "saved"
        # The operating model and its designation record travel with the project through backup and restore.
        record = api.get(base + "/designations").json()
        assert record["activeModelId"] == model
        assert [(e["modelId"], e["reason"]) for e in record["items"]] == [(model, "이전 시험")]
        response = api.post(
            base + f"/models/{model}/predict", files={"file": ("input.png", png(), "image/png")}
        )
        assert response.status_code == 200, response.text
        assert response.json()["prediction"] in {"OK", "NG"}
        check_restored_thumbnails(api, root)


def check_restored_thumbnails(api, root):
    """Open the actual saved links after the source tree is no longer available."""
    from urllib.parse import parse_qs, urlsplit

    def records(value):
        if isinstance(value, dict):
            if "thumbnail_url" in value and "file_path" in value:
                yield value
            for item in value.values():
                yield from records(item)
        elif isinstance(value, list):
            for item in value:
                yield from records(item)

    opened = 0
    for path in root.glob("projects/*/models/**/*.json"):
        for item in records(json.loads(path.read_bytes())):
            url = item["thumbnail_url"]
            assert url.startswith("/api/dataset/thumbnail/")
            image = Path(item["file_path"])
            assert image.is_relative_to(root) and image.is_file()
            assert parse_qs(urlsplit(url).query) == {"file_path": [str(image)]}
            response = api.get(url)
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("image/") and response.content
            opened += 1
    assert opened > 0


def test_relocated_thumbnail_urls_follow_only_the_matching_saved_file(tmp_path):
    from urllib.parse import parse_qs, quote, urlsplit

    from backend.team_restore import translate

    old = tmp_path / "이전 + 자료"
    new = tmp_path / "복원 #1"
    image = old / "input" / "사진 + 10% & #1.png"
    target = new / image.relative_to(old)
    prefix = "/api/dataset/thumbnail/"
    plain = prefix + image.name + "?file_path=" + str(image)
    encoded = prefix + quote(image.name) + "?file_path=" + quote(str(image))
    preview = prefix + "preview?file_path=" + quote(str(image))
    for url in (plain, encoded, preview):
        source = {"file_path": str(image), "thumbnail_url": url, "label": url}
        updated = translate([source], str(old), str(new))[0]
        assert source["file_path"] == str(image)
        assert updated["file_path"] == str(target)
        assert updated["label"] == url
        parsed = urlsplit(updated["thumbnail_url"])
        assert parsed.path == prefix + ("preview" if url == preview else quote(image.name))
        assert parse_qs(parsed.query) == {"file_path": [str(target)]}
        assert not parsed.fragment
    # Similar paths, arbitrary URLs, and thumbnails of a different file are not owned by this binding.
    for other in (str(old) + "-external/photo.png", str(tmp_path / "other.png")):
        row = {"file_path": other, "thumbnail_url": prefix + "preview?file_path=" + other}
        assert translate(row, str(old), str(new)) == row
    for value in ("other" + plain, plain + "&extra=1", plain.replace(image.name, "other.png")):
        row = {"file_path": str(image), "thumbnail_url": value}
        assert translate(row, str(old), str(new))["thumbnail_url"] == value


def test_installation_round_trip(tmp_path):
    source, target = tmp_path / "old", tmp_path / "새 서버"
    archive, ids = tmp_path / "backup.tar.gz", tmp_path / "ids.json"

    def run(root, *args):
        env = dict(
            os.environ,
            MV_DATA=str(root),
            VISION_AI_STUDIO_USER_DATA_DIR=str(root / "state"),
            MODU_SPLIT_MANIFEST_DIR=str(root / "splits"),
            MODU_THUMBNAIL_CACHE_DIR=str(root / "thumbs"),
            MODU_FLOW_TEMPLATE_DIR=str(root / "flows"),
        )
        start = time.monotonic()
        subprocess.run(args, env=env, check=True)
        print(f"{args[0]} {time.monotonic() - start:.2f}s", flush=True)

    run(source, sys.executable, "-m", "backend.tests.test_team_relocation", "create", str(ids))
    from backend.tests.prepared_installation import prepare
    prepare(source)
    desktop_id = "0123abcd"
    desktop = source / "projects" / f"desktop-{desktop_id}"
    desktop.mkdir()
    example = next((source / "projects").glob("classification-*/project.json"))
    manifest = json.loads(example.read_text(encoding="utf-8").replace(str(example.parent), str(desktop)))
    manifest.update(id=desktop_id, name="desktop")
    (desktop / "project.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )
    legacy_tar = tmp_path / "legacy.tar.gz"
    with tarfile.open(legacy_tar, "w:gz") as stream:
        stream.add(source, arcname=".")
    legacy_target = tmp_path / "구형 백업"
    run(legacy_target, "deploy/restore", str(legacy_tar))
    assert (legacy_target / "projects" / desktop.name / "project.json").is_file()
    run(legacy_target, sys.executable, "-m", "backend.tests.test_team_relocation", "verify", str(ids))

    from backend.engine.job_store import JobStore
    from backend.engine.shared_scheduler import ResourceLeases

    ledger = JobStore(source / "state/jobs/ledger.sqlite3")
    ctx = dict(
        workspace_id="test", actor_id="test", project_id=json.loads(ids.read_bytes())[0][0], mode="team"
    )
    project_dir = next((source / "projects").glob(f"*-{ctx['project_id']}"))
    job = ledger.submit(ctx, str(project_dir), "inspection", {})
    ledger.transition(job.id, job.revision, "start")
    ResourceLeases(source / "state/resource_leases.sqlite3").acquire(job.id, "rehearsal")
    missing = str(tmp_path / "offline-camera")
    with sqlite3.connect(source / "inspection-folders.sqlite") as db:
        db.execute(
            "create table folders(id text primary key,name text,input text,output text,legacy integer)"
        )
        db.execute("insert into folders(id,name,input,output,legacy) values('external','camera',?,null,1)", (missing,))
    run(source, "deploy/backup", str(archive))
    from datetime import datetime

    status = json.loads((source / "backups/last-success.json").read_text(encoding="utf-8"))
    assert datetime.fromisoformat(status["finishedAt"]).utcoffset() is not None
    source.rename(tmp_path / "offline")
    run(target, "deploy/restore", str(archive))
    assert JobStore(target / "state/jobs/ledger.sqlite3").get(job.id).state == "interrupted"
    with sqlite3.connect(target / "state/jobs/ledger.sqlite3") as db:
        assert db.execute("select project_key from jobs where id=?", (job.id,)).fetchone() == (
            str(target / project_dir.relative_to(source)),
        )
    with sqlite3.connect(target / "state/resource_leases.sqlite3") as db:
        assert db.execute("select count(*) from leases").fetchone() == (0,)
    with sqlite3.connect(target / "inspection-folders.sqlite") as db:
        assert db.execute("select input from folders").fetchone() == (missing,)
    run(target, sys.executable, "-m", "backend.tests.test_team_relocation", "verify", str(ids))
    # Older raw extractions have absolute paths and no root binding or backup manifest.
    legacy = tmp_path / "legacy"
    (tmp_path / "offline").rename(legacy)
    for _ in range(2):
        run(legacy, sys.executable, "-m", "backend.team_restore", "migrate", str(legacy))
    run(legacy, sys.executable, "-m", "backend.tests.test_team_relocation", "verify", str(ids))


if __name__ == "__main__":
    stage(Path(os.environ["MV_DATA"]), sys.argv[1], Path(sys.argv[2]))
