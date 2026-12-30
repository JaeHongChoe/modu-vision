"""How long the drift watch needs for many projects on one service: the closure after a start, and one round.

    python scripts/rebuild/measure_drift_watch.py 20 50

Synthetic projects only, in a temporary folder that is removed at the end. Each has an operating model with a
comparison baseline and ``INPUTS`` line keys whose last 200 photos are in range, so every input is open once the watch
has looked. No image, no model and no inference: the watch reads the decision ledger. Printed per number of projects:

- start: from ``dispatch`` until the last input is open again (what a line waits after a start), and the first;
- round: one new photo in every project at the same moment, until every project was looked at again;
- blocked: the same while another process of the service keeps the lock of one project.
"""
import json
import random
import shutil
import statistics
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.api.v2 import decision_records as ledger, drift_gate, drift_watch as watch, photo_pages, store  # noqa: E402
from backend.tests.test_drift_watch import _rows, sim  # noqa: E402

INPUTS, OLDER = 4, 1000


def template(root):
    folder = root / "template"
    directory = folder / "v2"
    directory.mkdir(parents=True)
    (folder / "models").mkdir()
    project = dict(id="template", name="template", task="anomaly", project_dir=str(folder), models_dir=str(folder / "models"))
    (folder / "project.json").write_text(json.dumps(project), encoding="utf-8")
    state = store._empty_state()
    store.add_job(state, "active", "training", last_state="done")
    state.update(activeModelId="active", driftReference=dict(sim.reference(random.Random(5)), modelId="active"))
    store.write_state(project, state)
    begun = datetime.now(timezone.utc) - timedelta(days=2)
    with ledger.connection(directory) as db:
        for key in range(INPUTS):
            for n in range(1 + OLDER // 200):
                for i, row in enumerate(_rows(21, "none", 200, begun + timedelta(hours=n))):
                    ledger.save(db, dict(row, decisionId=f"{key:02}{n:03}{i:04}".ljust(32, "0"), modelId="active",
                                         project="template", source="api", lineKey=dict(id=key + 1, name=f"line {key}")))
    return folder


def spread(root, folder, count):
    projects = []
    for i in range(count):
        target = root / "projects" / f"p{i:03}"
        shutil.copytree(folder, target)
        manifest = json.loads((target / "project.json").read_text(encoding="utf-8"))
        manifest.update(id=f"p{i:03}", project_dir=str(target), models_dir=str(target / "models"))
        (target / "project.json").write_text(json.dumps(manifest), encoding="utf-8")
        projects.append(manifest)
    return projects


def opened(project):
    with photo_pages.connection(project) as db:
        state = photo_pages.metadata(db)[0]
    return all(watch.unwatched(state, "active", f"line:{key + 1}") is None for key in range(INPUTS))


def until_all(projects, done, limit=120):
    """Seconds from now until ``done`` holds for each project."""
    begun, left, took = time.monotonic(), dict.fromkeys(p["id"] for p in projects), {}
    by_id = {p["id"]: p for p in projects}
    while left and time.monotonic() - begun < limit:
        for ident in list(left):
            if done(by_id[ident]):
                took[ident] = time.monotonic() - begun
                del left[ident]
        time.sleep(.02)
    return sorted(took.values()), len(left)


def look_of(project):
    return drift_gate.read(store.v2_dir(project))["look"]["number"]


def new_photo(projects, n):
    for project in projects:
        with ledger.connection(store.v2_dir(project)) as db:
            row = _rows(21, "none", 1)[0]
            ledger.save(db, dict(row, decisionId=f"new{n}".ljust(32, "0"), time=datetime.now(timezone.utc).isoformat(),
                                 modelId="active", project=project["id"], source="api", lineKey=dict(id=1, name="line 0")))


def round_of(projects, n):
    before = {p["id"]: look_of(p) for p in projects}
    new_photo(projects, n)
    return until_all(projects, lambda p: look_of(p) > before[p["id"]], 60)


def text(took, left):
    return (f"first {took[0]:.2f} s, median {statistics.median(took):.2f} s, last {took[-1]:.2f} s"
            + (f", {left} never" if left else "")) if took else f"none of {left}"


def main(counts):
    print("load", " ".join(Path("/proc/loadavg").read_text(encoding="utf-8").split()[:3]), "stall limit", drift_gate.STALL, "s")
    with tempfile.TemporaryDirectory() as name:
        folder = template(Path(name))
        for count in counts:
            root = Path(name) / str(count)
            projects = spread(root, folder, count)
            for project in projects:         # one look before the measurement: the inputs have earned their passes
                watch.tick(store.v2_dir(project), force=True)
            alone = []
            for project in projects[:20]:
                begun = time.monotonic()
                watch.tick(store.v2_dir(project), force=True)
                alone.append(time.monotonic() - begun)
            drift_gate.RUN = f"start {count}"   # what a new process has
            watch._SEEN.clear()
            assert not any(opened(p) for p in projects)
            app = SimpleNamespace(state=SimpleNamespace(project_dir=root / "projects", inspection_shutdown=threading.Event()))
            watch.dispatch(app)
            print(f"{count} projects x {INPUTS} inputs, one look alone {statistics.median(alone) * 1000:.0f} ms")
            print("  start:  ", text(*until_all(projects, opened)))
            time.sleep(watch.THROTTLE + .5)
            print("  round:  ", text(*round_of(projects, 1)))
            time.sleep(watch.THROTTLE + .5)
            release, held = threading.Event(), threading.Event()

            def keep():
                with store.project_lock(projects[0]):
                    held.set()
                    release.wait(60)
            keeper = threading.Thread(target=keep)
            keeper.start()
            held.wait()
            print("  blocked:", text(*round_of(projects[1:], 2)))
            quiet = time.monotonic()
            while time.monotonic() - quiet < drift_gate.STALL + 2:   # nothing new: an idle project must stay open
                shut = [p["id"] for p in projects[1:] if not opened(p)]
                assert not shut, shut
                time.sleep(.5)
            print("  idle for longer than the stall limit: every other project stayed open")
            release.set()
            keeper.join()
            app.state.inspection_shutdown.set()
            for thread in app.state.inspection_threads:
                thread.join(20)


if __name__ == "__main__":
    main([int(value) for value in sys.argv[1:]] or [20, 50])
