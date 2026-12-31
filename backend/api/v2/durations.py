"""Server-local training durations. Only successful runs with a terminal ledger event contribute."""

import hashlib
import json
import socket
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from statistics import median

from . import read_form


def basis(request, project, state, speed, profile, backbone=None):
    task = project["task"]
    photos = [
        p for p in state["photos"].values()
        if (p.get("reviewed") if task in ("detection", "segmentation") else p["label"])
    ]
    # A photo of 4096 pixels is hundreds of tiles for an anomaly model and slower to read for every other one.
    sizes = sorted(Counter(f"{p.get('width')}x{p.get('height')}" for p in photos).items())
    engine = (
        "anomalib"
        if task == "anomaly"
        else "getitune"
        if task == "detection" or profile == "product"
        else "resnet"
    )
    return dict(
        task=task,
        # An old classification sample has no model key, even when the current choice is unavailable.
        **({"model": backbone} if task == "classification" else {}),
        preset=speed,
        photoCount=len(photos),
        photoSizes=hashlib.sha256(json.dumps(sizes).encode()).hexdigest()[:16],
        labelCount=len({p["label"] for p in photos if p.get("label")}),
        engine=engine,
        profile=profile,
        host=socket.gethostname(),
        devicePreference=getattr(request.app.state, "device_preference", None)
        or "auto",
    )


def _db(request):
    db = read_form.connect(Path(request.app.state.project_dir) / ".v2-training-times.sqlite")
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


def device_kind(device):
    return "cuda" if str(device).startswith("cuda") else "cpu"


def estimate(request, project_id, basis, device=None):
    """``device`` asks what a training would run on now. It takes seconds, so it is called only when a finished
    training exists that differs in nothing else."""
    with closing(_db(request)) as db:
        def found(basis):
            return db.execute(
                "SELECT job,project,seconds FROM durations WHERE basis=? ORDER BY rowid",
                (json.dumps(basis, sort_keys=True),),
            ).fetchall()
        if device is not None:
            known = any(found({**basis, "device": kind}) for kind in ("cpu", "cuda"))
            basis = {**basis, "device": device()} if known else basis
        rows = found(basis)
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
