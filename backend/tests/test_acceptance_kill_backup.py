"""Acceptance review: a power cut during a backup never leaves a backup that lies or a folder that fills up.

A small installation (two projects, two photos each) is backed up by the backup command's work. The harness cuts
it with SIGKILL before every write boundary and at seeded random times, each capped by a seeded file access
so that faster backups cannot outrun the timer. After every cut:

* the installation outside its ``backups`` folder holds what it held (files byte for byte, SQLite stores row for
  row), and a server on it serves;
* an archive under the final name restores completely and a server starts on the result;
* the backup history never reports a success for an archive that is not there;
* the next backup to the same folder succeeds and leaves no partial file of an earlier cut behind.
"""
from backend.tests import fault_harness as h
from backend.tests.test_acceptance_kill_restore import serve

SEED = 20261219


def outside_backups(root):
    """Every path of the installation outside its ``backups`` folder with a digest of its content. A SQLite store
    is compared by its rows (opening one may rewrite its header without changing a row; a journal a cut left behind
    is rolled back first, as the next server start does), other files by their bytes."""
    import hashlib
    import sqlite3

    found = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if relative.parts[0] == "backups" or path.name.endswith(("-journal", "-wal", "-shm")):
            continue
        if not path.is_file() or path.is_symlink():
            found[str(relative)] = None
        elif path.suffix in (".sqlite", ".sqlite3", ".db"):
            with sqlite3.connect(path) as db:
                found[str(relative)] = hashlib.sha256("\n".join(db.iterdump()).encode()).hexdigest()
        else:
            found[str(relative)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


class Backup:
    plain = True
    guard_timers = True
    timeout = 120
    imports = ("backend.team_restore", "backend.team_server", "backend.main")
    listener = True

    def prepare(self, work):
        h.fast_openapi()
        from fastapi.testclient import TestClient

        from backend.team_server import make_app

        data, dist = work / "data", work / "dist"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("frontend", encoding="utf-8")
        data.mkdir()
        (work / "out").mkdir()
        app = make_app(data, dist, h.ORIGIN)
        app.state.accounts.bootstrap("admin", h.PASSWORD)
        client = TestClient(app, base_url=h.ORIGIN)
        login = client.post("/api/session/login", headers={"Origin": h.ORIGIN},
                            json={"username": "admin", "password": h.PASSWORD})
        headers = {"Origin": h.ORIGIN, "X-CSRF-Token": login.json()["csrf_token"]}
        for name in ("가공 라인", "조립 라인"):
            project = h.create_project(client, headers, name)
            h.import_photos(client, headers, project, {"OK": 1, "NG": 1})
        names = serve(data, dist)
        return {"data": outside_backups(data), "names": names}

    def run(self, work, ctx, name="backup.tar.gz"):
        from backend.team_restore import backup

        backup(work / "data", work / "out" / name)

    def check(self, work, ctx, finished):
        from backend.team_restore import backup_history, restore

        problems = []
        data, dist, archive = work / "data", work / "dist", work / "out" / "backup.tar.gz"
        now = outside_backups(data)
        changed = sorted(key for key in set(now) | set(ctx["data"]) if now.get(key) != ctx["data"].get(key))
        if changed:
            problems.append(f"installation: the backup changed {changed[:6]}")
        if serve(data, dist) != ctx["names"]:
            problems.append("installation: the installation no longer serves its projects")
        recorded = [row for row in backup_history(data) if row.get("result") == "succeeded"]
        if finished and not archive.is_file():
            problems.append("lost: the backup reported success but there is no archive")
        if recorded and not archive.is_file():
            problems.append("history: a success is recorded for a missing archive")
        if archive.is_file():
            try:
                restore(work / "check", archive)
                served = serve(work / "check", dist)
            except Exception as exc:  # noqa: BLE001  (any refusal is the finding)
                served = f"refused: {exc}"
            if served != ctx["names"]:
                problems.append(f"half: the archive under the final name restores as {served}")
        self.run(work, ctx, "again.tar.gz")
        left = sorted(p.name for p in (work / "out").iterdir() if p.name.startswith("."))
        if left:
            problems.append(f"leftover: partial files {left} after the next backup")
        return problems


SCENARIO = Backup()


def test_power_cut_during_backup_leaves_no_lying_archive_and_no_leftovers(tmp_path):
    summary = h.sweep(tmp_path, f"{__name__}:SCENARIO", points=200, seed=SEED)
    assert summary["calibration"] == [], summary
    assert summary["violation_rounds"] == 0, summary
    assert summary["killed"] >= 150, summary
