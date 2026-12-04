"""Server-local training durations. Only successful runs with a terminal ledger event contribute."""

import json
import socket
import sqlite3
from contextlib import closing
from pathlib import Path
from statistics import median


def basis(request, project, state, speed, profile):
    task = project["task"]
    photos = state["photos"].values()
    count = sum(
        bool(p.get("reviewed") if task in ("detection", "segmentation") else p["label"]) for p in photos
    )
    engine = (
        "anomalib"
        if task == "anomaly"
        else "getitune"
        if task == "detection" or profile == "product"
        else "resnet"
    )
    return dict(
        task=task,
        preset=speed,
        photoCount=count,
        engine=engine,
        profile=profile,
        host=socket.gethostname(),
        devicePreference=getattr(request.app.state, "device_preference", None)
        or "auto",
    )


def _db(request):
    db = sqlite3.connect(
        Path(request.app.state.project_dir) / ".v2-training-times.sqlite"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS durations(job PRIMARY KEY,project,basis,seconds)"
    )
    db.execute("CREATE INDEX IF NOT EXISTS duration_basis ON durations(basis)")
    return db


def record(request, project_id, jid, basis, seconds):
    with closing(_db(request)) as db:
        db.execute(
            "INSERT OR IGNORE INTO durations VALUES(?,?,?,?)",
            (jid, project_id, json.dumps(basis, sort_keys=True), seconds),
        )
        db.commit()


def estimate(request, project_id, basis):
    with closing(_db(request)) as db:
        rows = db.execute(
            "SELECT job,project,seconds FROM durations WHERE basis=? ORDER BY rowid",
            (json.dumps(basis, sort_keys=True),),
        ).fetchall()
    if not rows:
        return dict(estimatedSeconds=None, basis=None)
    samples = [
        dict(jobId=jid if pid == project_id else None, seconds=s)
        for jid, pid, s in rows
    ]
    return dict(
        estimatedSeconds=median(s for _, _, s in rows),
        basis={**{k: v for k, v in basis.items() if k != "host"}, "samples": samples},
    )
