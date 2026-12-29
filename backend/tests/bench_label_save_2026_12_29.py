"""CPU only, never collected. The times behind docs/rebuild/label-save-time-2026-12-29.md.

python -m backend.tests.bench_label_save_2026_12_29 NEW_FOLDER TASK [PHOTOS [MODELS [TURNS]]]

A project of TASK whose models all have an input record of their own and were tested on nearly the same photos. Every save
goes through its route. ``RESULT name median longest load``; the memory is that of this process, server and client together.
"""
import json
import os
import resource
import statistics
import sys
from pathlib import Path
from time import perf_counter as clock, process_time, sleep


def say(name, times):
    print("RESULT", name, f"median={statistics.median(times):.3f} longest={max(times):.3f} n={len(times)}",
          f"cpu={statistics.median(getattr(took, 'cpu', 0) for took in times):.3f}", f"load={os.getloadavg()[0]:.0f}", f"rss={_rss()}MiB", flush=True)


def _rss():
    for line in open("/proc/self/status"):
        if line.startswith("VmRSS"):
            return int(line.split()[1]) // 1024


def record(task, i, count):
    pid, defect = f"p_{i:032x}", i < count // 5
    photo = dict(file=pid + ".png", name=pid + ".png", label=None, split=("train", "val", "test")[i % 3], width=64, height=64,
                 sha256=f"{i:064x}", pixelSha256=f"{i:040x}", revision=1, added_at=1000. + i, reviewed=True,
                 reviewedAt=2000. + i, reviewedBy="admin")
    if task == "classification":
        photo["label"] = "NG" if defect else "OK"
    elif task == "anomaly":
        photo["label"] = "defect" if defect else "good"
    elif task == "detection":
        photo["boxes"] = [dict(id=f"b{i}", cls="scratch", x=4., y=5., w=20., h=10.)] if defect else []
    else:
        photo.update(maskClasses=["scratch"] if defect else [], defectPixels={"scratch": 200} if defect else {},
                     maskPng="iVBORw0KGgo" + f"{i:0200x}")
    return pid, photo


def seeded(root, task, count, models):
    from backend.api.v2 import model_manifests, store
    from backend.tests.evaluation_record import measured_files
    from backend.tests.model_fixture import write_model
    from backend.tests.test_api_v2 import create, png
    from backend.tests.test_crosscheck_verdict import project_of
    from backend.tests.test_team_server import login, team

    root.mkdir(parents=True)
    app, api = team.__wrapped__(root)
    api.headers.update(login(api, "admin"))
    made = create(api, "측정", task)
    project, base = project_of(app.state.core, made), f"/api/v2/projects/{made}"
    photos = dict(record(task, i, count) for i in range(count))
    data = png()
    for photo in photos.values():
        path = store.photo_path(project, photo)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    names = dict(classification=dict(labels=["OK", "NG"], normal_label="OK"), anomaly={}).get(task, dict(labels=["scratch"]))
    with store.transaction(project) as state:
        state.update(photos=photos, **names)
        state["frozenTrainingSplits"] = {photo["sha256"]: photo["split"] for photo in photos.values()}
        for j in range(models):
            model = f"job_model_{j}"
            manifest = model_manifests.encoded(dict(version=1, task=task, options=dict(number=j), state=dict(photos=photos, **names)))
            digest = model_manifests.digest_bytes(manifest)
            folder = model_manifests.directory(project, digest)
            folder.mkdir(parents=True)
            (folder / "manifest.json").write_bytes(manifest)
            write_model(Path(project["models_dir"]) / model)
            store.add_job(state, model, "training", last_state="done", manifestDigest=digest, inputReference=digest,
                          splitCounts={side: sum(photo["split"] == side for photo in photos.values()) for side in ("train", "val", "test")},
                          **measured_files(Path(project["models_dir"]) / model))
    print("one input record", len(manifest) // 2 ** 20, "MiB, rss", _rss(), "MiB", flush=True)
    return app, api, base, project, list(photos)


def stored(project, ids):
    from backend.api.v2 import photo_pages
    with photo_pages.connection(project) as db:
        return photo_pages.records(db, "photos", f"WHERE id IN ({','.join(map(repr, ids))})")


class Took(float):
    """Seconds, and those of them that this process worked: a busy machine changes these much less."""
    cpu = 0.


def timed(work):
    start, worked = clock(), process_time()
    answer = work()
    took = Took(clock() - start)
    took.cpu = process_time() - worked
    assert answer.status_code == 200, answer.text[:2000]
    return took


def quiet(below, seconds):
    """The times are asked for at a low load of a shared machine: wait for one, but not for ever."""
    until = clock() + seconds
    while os.getloadavg()[0] >= below and clock() < until:
        sleep(5)


def main(root, task, count=100_000, models=12, turns=10):
    app, api, base, project, ids = seeded(root, task, count, models)
    from backend.api.v2 import input_answers, input_index
    input_index._checked.clear()   # a server that starts, and what it prepares behind its first answers
    start = clock()
    input_answers.prepare(project)
    say("prepared behind a start", [clock() - start])
    input_index._checked.clear()   # and a save that comes before it checked the records
    quiet(20, int(os.environ.get("QUIET", 0)))
    many = min(1000, count // 10)
    good, defect = ("good", "defect") if task == "anomaly" else ("OK", "NG")
    tested = [pid for pid in ids[count // 2:] if int(pid[2:], 16) % 3 == 2]
    learned = [pid for pid in ids[count // 2:] if int(pid[2:], 16) % 3 == 0]

    def edit(pid, bad, chosen=None):
        photo = stored(project, [pid])[pid]
        if task in ("classification", "anomaly"):
            return timed(lambda: api.patch(f"{base}/photos/{pid}", json=dict(
                label=defect if bad else good, revision=photo["revision"])))
        if task == "detection":
            box = dict(id="new", cls="scratch", x=1, y=1, w=9, h=9)
            return timed(lambda: api.put(f"{base}/photos/{pid}/annotation", json=dict(
                revision=photo["revision"], reviewed=True, boxes=[box] if bad else [])))
        stroke = dict(kind="rectangle", cls="scratch", points=[[1, 1], [9, 9]])
        return timed(lambda: api.put(f"{base}/photos/{pid}/mask", json=dict(
            revision=photo["revision"], reviewed=True, strokes=[stroke] if bad else [])))

    def move(chosen, label):
        revisions = {pid: photo["revision"] for pid, photo in stored(project, chosen).items()}
        return timed(lambda: api.post(base + "/photos/move", json=dict(ids=chosen, label=label, revisions=revisions)))

    say("first save", [edit(learned[0], True)])
    say("one photo of the training", [edit(pid, True) for pid in learned[1:turns + 1]])
    say("one photo every model was tested on", [edit(pid, True) for pid in tested[:turns]])
    say("the same photos back", [edit(pid, False) for pid in tested[:turns]])
    if task in ("classification", "anomaly"):
        say("one photo to no label", [move([pid], None) for pid in tested[20:20 + turns]])
        say("one photo gets its label again", [move([pid], good) for pid in tested[20:20 + turns]])
        batches = [ids[count // 2 + many * k:count // 2 + many * (k + 1)] for k in range(1, 4)]
        say(f"{many} photos to defect", [move(batch, defect) for batch in batches])
        say(f"{many} photos to no label", [move(batch, None) for batch in batches])
    for name, chosen in (("one", [[pid] for pid in tested[40:40 + turns]]),
                         (str(many), [ids[count // 2 + many * 4:count // 2 + many * 5]] * 3)):
        out, back = [], []
        for batch in chosen:
            out.append(timed(lambda: api.post(base + "/photos/exclude", json=dict(ids=batch))))
            back.append(timed(lambda: api.post(base + "/photos/restore", json=dict(ids=batch))))
        say(f"{name} excluded", out)
        say(f"{name} restored", back)
    say("first page of the models", [timed(lambda: api.get(base + "/models")) for _ in range(3)])
    rounds = []
    for pid in learned[turns + 1:turns + 4]:   # the division stands: what a start alone costs the next save
        input_index._checked.clear()
        rounds.append(edit(pid, True))
    say("first save after another start", rounds)
    print("RESULT peak memory", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024, "MiB", flush=True)


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    main(Path(sys.argv[1]).resolve(), sys.argv[2], *map(int, sys.argv[3:]))
    os._exit(0)
