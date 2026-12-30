"""Acceptance review: a power cut during a restore leaves the previous installation usable.

A small installation is backed up once. The restore command's work runs 200 times and is cut with SIGKILL at a
seeded point each time: once at every write, and the rest of the rounds between the writes. After every cut:

* the previous installation is byte for byte what it was and a server started on it signs in and lists its
  project;
* the new data folder either does not exist, is marked unfinished (and a server refuses to start on it), or is a
  complete, checked restore that a server starts on;
* a second restore to the same new folder succeeds when the first one was cut.
"""
import hashlib
import json
import os
from pathlib import Path

from backend.tests import fault_harness as h

SEED = 20261216


def tree_digest(root: Path):
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        digest.update(str(path.relative_to(root)).encode())
        if path.is_file() and not path.is_symlink():
            digest.update(path.read_bytes())
    return digest.hexdigest()


def serve(data: Path, dist: Path):
    """Start the team listener on ``data`` and return the project names an administrator sees."""
    h.fast_openapi()
    from fastapi.testclient import TestClient

    from backend.team_server import make_app

    try:
        app = make_app(data, dist, h.ORIGIN)
    except RuntimeError:
        return "refused"
    # A whole service start and stop: the startup's recovery runs on the folder, as it does for an administrator.
    with TestClient(app, base_url=h.ORIGIN, raise_server_exceptions=False) as client:
        login = client.post("/api/session/login", headers={"Origin": h.ORIGIN},
                            json={"username": "admin", "password": h.PASSWORD})
        if login.status_code != 200:
            return f"login {login.status_code}"
        listed = client.get("/api/v2/projects")
        if listed.status_code != 200:
            return f"projects {listed.status_code}"
        names = sorted(row["name"] for row in listed.json()["items"])
        for row in listed.json()["items"]:
            photos = client.get(f"/api/v2/projects/{row['id']}/photos")
            if photos.status_code != 200 or len(photos.json()["items"]) != 2:
                return f"photos {photos.status_code}"
        return names


class Restore:
    plain = True
    # The cuts between two writes are set by the file accesses of the restore too, not by the clock alone. By the
    # clock alone a slow trial run put most of them after the end of the faster rounds that followed.
    guard_timers = True
    timeout = 120
    imports = ("backend.team_restore", "backend.team_server", "backend.main")
    listener = True

    def prepare(self, work):
        h.fast_openapi()
        from fastapi.testclient import TestClient

        from backend.team_restore import backup
        from backend.team_server import make_app

        old, dist = work / "old", work / "dist"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("frontend", encoding="utf-8")
        old.mkdir()
        app = make_app(old, dist, h.ORIGIN)
        app.state.accounts.bootstrap("admin", h.PASSWORD)
        client = TestClient(app, base_url=h.ORIGIN)
        login = client.post("/api/session/login", headers={"Origin": h.ORIGIN},
                            json={"username": "admin", "password": h.PASSWORD})
        headers = {"Origin": h.ORIGIN, "X-CSRF-Token": login.json()["csrf_token"]}
        for name in ("가공 라인", "조립 라인"):
            project = h.create_project(client, headers, name)
            h.import_photos(client, headers, project, {"OK": 1, "NG": 1})
        backup(old, work / "backup.tar.gz")
        # A server start writes to its data folder (sessions, logs); take the digest after one, as the folder is
        # when an administrator restores to a new place.
        names = serve(old, dist)
        return {"old": tree_digest(old), "names": names}

    def run(self, work, ctx):
        from backend.team_restore import restore

        os.umask(0o077)
        target = work / "new"
        os.environ["VISION_AI_STUDIO_USER_DATA_DIR"] = str(target / "state")
        restore(target, work / "backup.tar.gz")

    def check(self, work, ctx, finished):
        problems = []
        old, new, dist = work / "old", work / "new", work / "dist"
        if tree_digest(old) != ctx["old"]:
            problems.append("previous: the previous installation changed")
        if serve(old, dist) != ctx["names"]:
            problems.append("previous: the previous installation does not serve its projects")
        from backend.team_restore import INCOMPLETE

        if new.exists() and not (new / INCOMPLETE).exists():
            if (new / ".team-backup.json").exists():
                problems.append("half: the new folder still carries the restore manifest")
            served = serve(new, dist)
            if served != ctx["names"]:
                problems.append(f"half: a server on the new folder shows {served}")
            return problems
        if finished:
            problems.append("lost: the restore reported success but the new folder is missing or unfinished")
        if new.exists() and serve(new, dist) != "refused":
            problems.append("half: a server starts on a folder whose restore was cut")
        self.run(work, ctx)
        served = serve(new, dist)
        if served != ctx["names"]:
            problems.append(f"retry: a second restore shows {served}")
        return problems

    def outcome(self, work):
        new = work / "new"
        return "absent" if not new.exists() else "marked" if (new / ".team-restore-incomplete").exists() else "restored"


SCENARIO = Restore()


def test_power_cut_during_restore_leaves_the_previous_installation_usable(tmp_path):
    summary = h.sweep(tmp_path, f"{__name__}:SCENARIO", points=200, seed=SEED)
    assert summary["calibration"] == [], summary
    assert summary["violation_rounds"] == 0, summary
    assert summary["boundary_points"] == summary["boundaries"], summary
    assert summary["killed"] >= 150, summary
