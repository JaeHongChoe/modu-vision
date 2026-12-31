"""How long a writer of the decision ledger waits while the review list reads it in one transaction, on the ledger of a scale test.

    python -m backend.tests.bench_one_moment_2026_12_30 build LEDGER FOLDER     (LEDGER: a copy, it is only read)
    python -m backend.tests.bench_one_moment_2026_12_30 measure FOLDER

``build`` turns the records of LEDGER into passes of the model in inspections of ``PER_RUN`` photos: this release holds them all.
``measure`` can be run by another version on the same FOLDER. A process of its own writes one record after the other meanwhile."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from statistics import median
from unittest.mock import patch

PER_RUN, INPUTS = 5000, 40
WRITER = """
import random, select, sqlite3, sys, time
db = sqlite3.connect(sys.argv[1], timeout=60, isolation_level=None)
body = "x" * 5000
while not select.select([sys.stdin], [], [], random.uniform(.1, .3))[0]:   # it ends between two records, never within one
    began = time.time()
    db.execute("begin immediate"); db.execute("insert into bench_writes values(?)", (body,)); db.execute("commit")
    print(began, time.time() - began, flush=True)
"""


def opened(folder):
    os.environ.update({name: str(folder / name.lower()) for name in (
        "VISION_AI_STUDIO_USER_DATA_DIR", "MODU_FLOW_TEMPLATE_DIR", "MODU_SPLIT_MANIFEST_DIR", "MODU_THUMBNAIL_CACHE_DIR")})
    os.environ.pop("VISION_RESOURCE_LEASE_DB", None)
    from fastapi.testclient import TestClient

    from backend.main import create_app
    app = create_app(project_dir=str(folder / "projects"))
    app.state.device_preference = "cpu"
    return app, TestClient(app, headers={"X-Vision-Token": app.state.api_token})


def build(source, folder):
    folder.mkdir(parents=True)
    from backend.api.v2 import decision_records as ledger, inspection, operation_trends as trends
    from backend.tests.test_v2_operation_trends import seed

    began, (_, project, directory, _) = time.time(), seed(*opened(folder))
    with ledger.connection(directory) as db:
        assert trends.prepare(db, budget=60) is None and trends._fill_lookup(db)
    with ledger.connection(directory) as db:
        db.execute("attach ? as kept", (str(source.resolve()),))
        first, = db.execute("select min(rowid) from kept.decisions").fetchone()
        db.execute(f"""insert into mes.decisions(id,at,body)
            select run||'-'||photo,at,json_set(body,'$.source','run','$.decisionId',run||'-'||photo,'$.runId',run,'$.rowId',photo,
                '$.name',photo||'.png','$.modelId','active','$.verdict','합격','$.modelVerdict','OK','$.humanVerdict',null,'$.reasons',json('[]'),
                '$.decisionSourceRun',null,'$.carriedDecision',null,'$.fieldAssignment',null,'$.overrideHistory',json('[]'),
                '$.pixels',printf('%064x',n),'$.passBasis',json('{{"receivedAt":1.0}}'),
                '$.intake',json_object('modelId','active','input','folder:'||(n%{INPUTS}),'driftSeen',json('{{"held":null,"holds":0}}')))
            from (select at,body,rowid-{first} as n,printf('%032x',(rowid-{first})/{PER_RUN}+1) as run,(rowid-{first})%{PER_RUN}+1 as photo
                  from kept.decisions)""")
        db.commit()
        db.execute("delete from mes.trend_ready")
        db.execute("update mes.trend_lookup_fill set last=0,done=0")
        db.execute("create table mes.bench_writes(body text)")
        db.commit()
        db.execute("detach kept")
        total, = db.execute("select count(*) from mes.decisions").fetchone()
    print(f"BUILT {total} in {time.time() - began:.0f} s", flush=True)
    with ledger.connection(directory) as db:
        while trends.prepare(db, directory=directory) is not None:
            pass
        while not trends._fill_lookup(db):
            pass
        print("FILLED", db.execute("select kind,count(*) from mes.trend_waiting group by kind").fetchall(), f"{time.time() - began:.0f} s", flush=True)
    for number in range(0, total, PER_RUN):
        root = inspection.home(project) / f"{number // PER_RUN + 1:032x}"
        root.mkdir(parents=True)
        for photo in range(1, min(PER_RUN, total - number) + 1):
            os.close(os.open(root / str(photo), os.O_CREAT))
    (folder / "project").write_text(json.dumps(project, default=str))
    print(f"READY {time.time() - began:.0f} s", flush=True)


def measure(folder):
    from backend.api.v2 import carried, store
    project = json.loads((folder / "project").read_text())
    _, api = opened(folder)
    file, base = store.v2_dir(project) / "line-decisions.sqlite", f"/api/v2/projects/{project['id']}/review"
    with sqlite3.connect(file) as db:
        print("journal", db.execute("pragma journal_mode").fetchone()[0], "sqlite", sqlite3.sqlite_version)
    asked = {"오늘": dict(summary="true", includeOtherProjects="true"), "a page of 20": dict(limit=20), "20 after 1,000": dict(limit=20, offset=1000),
             "a page of 500": dict(limit=500), "20 after 10,000": dict(limit=20, offset=10_000)}

    def ask(params):
        began = time.time()
        answer = api.get(base, params=params)
        assert answer.status_code == 200, answer.text
        return began, time.time() - began, answer.json()

    def reading(params):
        """One answer after the other for 10 seconds, so that most writes meet one."""
        until, taken = time.time() + 10, []
        while time.time() < until:
            taken.append(ask(params)[1])
        return taken

    def written(work):
        """What ``work`` returns, the waits of the writer in that time and how far the files beside the ledger grew."""
        with tempfile.TemporaryFile("w+") as out:
            writer = subprocess.Popen([sys.executable, "-c", WRITER, str(file)], stdin=subprocess.PIPE, stdout=out)
            try:
                time.sleep(1)
                began, value, ended = time.time(), work(), time.time()
                time.sleep(.5)
            finally:
                writer.communicate(b"end")
            out.seek(0)
            rows = [tuple(map(float, line.split())) for line in out if line.count(" ") == 1 and line.endswith("\n")]
        waits = [took for start, took in rows if start + took >= began and start <= ended]
        wal = file.with_name(file.name + "-wal")
        return value, waits, wal.stat().st_size if wal.exists() else None

    def line(name, waits, rest):
        print(f"RESULT {name:16} {rest} writer waits median {median(waits):.3f} max {max(waits):.3f} of {len(waits)}, over 0.25 s: "
              f"{sum(wait > .25 for wait in waits)}; load {os.getloadavg()[0]:.1f}", flush=True)

    # No comparison may find that these inspections have photos and no file of their own.
    with patch.object(carried, "follows", lambda *_, **__: None), patch.object(carried, "ready", lambda *_, **__: True):
        _, waits, wal = written(lambda: time.sleep(8))
        line("nobody reads", waits, f"log beside the ledger {wal}")
        for name, params in asked.items():
            *_, answer = ask(params)
            alone = [ask(params)[1] for _ in range(5)]
            taken, waits, wal = written(lambda: reading(params))  # noqa: B023
            line(name, waits, f"alone median {median(alone):.3f} max {max(alone):.3f}, beside the writer median {median(taken):.3f} "
                 f"max {max(taken):.3f}, log {wal}, {json.dumps(answer.get('counts'))};")


if __name__ == "__main__":
    if sys.argv[1] == "build":
        build(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        measure(Path(sys.argv[2]))
