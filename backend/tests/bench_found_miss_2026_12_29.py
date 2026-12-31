"""CPU only, never collected. The times behind docs/rebuild/blind-sample-and-found-miss-2026-12-29.md.

python -m backend.tests.bench_found_miss_2026_12_29 labels NEW_FOLDER      a defect loses its label: 100,000 photos, 12 models
python -m backend.tests.bench_found_miss_2026_12_29 ledger COPIED_PROJECT  the first opening of a ledger
python -m backend.tests.bench_found_miss_2026_12_29 filling COPIED_PROJECT the filling of its index, twice

The last two change the ledger they are given: give it a copy. They run on an earlier version of the server too.
"""
import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from time import perf_counter as clock

PHOTOS, DEFECTS, MODELS, BATCH = 100_000, 20_000, 12, 1000


def say(name, *values):
    print("RESULT", name, *(f"{value:.3f}" if isinstance(value, float) else value for value in values),
          f"load={os.getloadavg()[0]:.0f}", flush=True)


def timed(work):
    start = clock()
    value = work()
    return clock() - start, value


def seeded(root):
    """Every model was evaluated on 20,000 defects and 10,000 good photos and has an input record of its own. It passed two
    of a hundred defects, which the record of misses has. ``late``: photos that got their defect label after that."""
    from backend.api.v2 import model_manifests, store
    from backend.tests.evaluation_record import measured_files
    from backend.tests.model_fixture import write_model
    from backend.tests.test_api_v2 import create, png
    from backend.tests.test_crosscheck_verdict import project_of
    from backend.tests.test_team_server import login, team

    root.mkdir(parents=True)
    app, api = team.__wrapped__(root)
    api.headers.update(login(api, "admin"))
    pid = create(api, "측정", "classification")
    project, base = project_of(app.state.core, pid), f"/api/v2/projects/{pid}"
    data = png()
    photos = {}
    for i in range(PHOTOS):
        name = f"p_{i:032x}"
        label = "NG" if i < DEFECTS else "OK"
        photos[name] = dict(file=name + ".png", name=name + ".png", label=label, split=("train", "val", "test")[i % 3], width=64,
                            height=64, sha256=f"{i:064x}", pixelSha256=f"{i:064x}", revision=1, added_at=1000. + i, reviewed=True,
                            reviewedAt=2000. + i, reviewedBy="admin")
    ids = list(photos)
    late = {name for k in range(8, 16) for name in ids[k * BATCH:k * BATCH + 24]}   # in the second half of the batches only
    for label in ("OK", "NG"):
        (store.photos_dir(project) / label).mkdir(parents=True, exist_ok=True)
    for name in ids[:DEFECTS]:
        (store.photos_dir(project) / "NG" / (name + ".png")).write_bytes(data)
    then = {name: dict(photo, label="OK") if name in late else photo for name, photo in photos.items()}
    with store.transaction(project) as state:
        state.update(photos=photos, labels=["OK", "NG"], normal_label="OK")
        for j in range(MODELS):
            manifest = model_manifests.encoded(dict(version=1, task="classification", options=dict(number=j), state=dict(
                photos=then, labels=["OK", "NG"], normal_label="OK")))
            digest = model_manifests.digest_bytes(manifest)
            folder = model_manifests.directory(project, digest)
            folder.mkdir(parents=True)
            (folder / "manifest.json").write_bytes(manifest)
            rows = []
            for i, name in enumerate(ids[:DEFECTS + 10_000]):
                truth = then[name]["label"]
                missed = truth == "NG" and i % 50 == j % 50
                good = missed or truth == "OK" and (name not in late or i % MODELS == j)
                rows.append(dict(photoId=name, name=name + ".png", truth=truth, prediction="OK" if good else "NG", confidence=.98,
                                 missed=missed))
            model = f"job_sort_{j}"
            write_model(Path(project["models_dir"]) / model)
            store.add_job(state, model, "training", last_state="done", manifestDigest=digest, comparisonScores={
                "every-photo-upright": dict(split="val", models=[dict(modelId=model, photos=rows)])}, **measured_files(Path(project["models_dir"]) / model))
    print("one input record", len(manifest) // 2 ** 20, "MiB", flush=True)
    return api, base, project, ids


def labels(root):
    from backend.api.v2 import label_requests, missed_evidence, store

    api, base, project, ids = seeded(root)
    state = store.read_state(project)
    took, evidence = timed(lambda: missed_evidence.load(project, state))
    say("first reading of the record", took)
    assert not evidence.unread and _recorded(project) and len(label_requests.found_misses(
        project, state, {pid: state["photos"][pid] for pid in ids[8 * BATCH:9 * BATCH] if not evidence.of(
            pid, state["photos"][pid])})) == 24
    def batch(k, n=BATCH):
        return ids[k * BATCH:k * BATCH + n]

    # What the save, the exclusion and the deletion do more than before is this one call: nothing of it is stored here.
    # Batch 0: no miss that only the label of today shows. Batch 8: 24 of them, two by each model.
    for kind, k in (("no found miss", 0), ("24 found misses", 8)):
        for n in (1, BATCH):
            for turn in range(3):
                now = store.read_state(project)
                took, _ = timed(lambda: label_requests.keep_found_misses(project, now, batch(k, n)))
                say(f"{kind}, {n} photos, more time", took, "new", len(now.get("missedAgreements") or ()))
    # The save as a whole, and the way back to good, which asks the same.
    chosen = batch(9)
    revisions = {pid: state["photos"][pid]["revision"] for pid in chosen}
    before = _recorded(project)
    took, answer = timed(lambda: api.post(base + "/photos/move", json=dict(ids=chosen, label="OK", revisions=revisions)))
    say("refused, 1000 to good", took, answer.status_code, len(answer.json()["details"]["photoIds"]))
    took, answer = timed(lambda: api.post(base + "/photos/move", json=dict(ids=chosen, label=None, revisions=revisions)))
    answer.raise_for_status()
    say("the whole save of 1000", took, "new in the record", _recorded(project) - before)


def _recorded(project):
    from backend.api.v2 import store
    with closing(sqlite3.connect(store.v2_dir(project) / "catalog.sqlite")) as db:
        return db.execute("select count(*) from missed_defects").fetchone()[0]


def _raw(directory):
    from backend.api.v2 import decision_records

    def raw(*statements):
        with closing(sqlite3.connect(directory / decision_records.FILE)) as db, db:
            return [db.execute(*statement).fetchall() for statement in statements]
    return raw


def filling(folder):
    from backend.api.v2 import decision_records, operation_trends

    directory = folder / "v2"
    raw = _raw(directory)
    with decision_records.connection(directory):
        pass   # the version makes what this ledger lacks
    for turn in range(2):
        raw(["update trend_lookup_fill set last=0,done=0"])
        holds = []
        with decision_records.connection(directory) as db:
            while operation_trends.prepare(db, budget=0, directory=directory) is not None:
                pass
            done = False
            while not done:
                took, done = timed(lambda: operation_trends._fill_lookup(db))
                holds.append(took)
        waiting, = raw(["select count(*) from trend_waiting"], )
        reviews, = raw(["select count(*) from trend_line_reviews"])
        say("filling", float(sum(holds)), "longest hold", max(holds), "holds", len(holds), "waiting", waiting[0][0], reviews[0][0])


def ledger(folder):
    from backend.api.v2 import decision_records

    directory = folder / "v2"
    raw = _raw(directory)

    def opening(name):
        def work():
            with decision_records.connection(directory):
                pass
        say(name, timed(work)[0])

    opening("opening, what this ledger lacks of the version is made")
    print(raw(["""select json_extract(body,'$.source'), json_extract(body,'$.verdict'), json_extract(body,'$.humanVerdict'),
        json_type(body,'$.fieldAssignment'), json_extract(body,'$.fieldAssignment.stream')='audit', count(*)
        from decisions where json_valid(body) group by 1,2,3,4,5"""])[0], flush=True)
    opening("opening again")
    day = raw(["select substr(at,1,10),count(*) from decisions group by 1 order by 2 desc limit 1"])[0][0][0]
    for turn in range(3):
        with decision_records.reading(directory) as db:
            took, rows = timed(lambda: [json.loads(payload) for _, _, payload, _ in decision_records._daily_rows(
                db, day, day + "T99", [])])   # noqa: B023
        say("the records of one day for its summary", took, "records", len(rows))
    names = {row[0] for row in raw(["select name from sqlite_master where type='index'"])[0]}
    if "decisions_blind_samples" in names:
        for turn in range(3):
            raw(["drop index decisions_blind_samples"])
            opening("opening, the index of the blind samples is made")
    if "decisions_blind_samples" in names:
        # A record cut off by a bad block. The other indexes are left out as ``record_recovery`` leaves them out.
        for name, in raw(["select name from sqlite_master where type='index' and tbl_name='decisions' and sql like '%json%'"])[0]:
            raw([f'drop index "{name}"'])
        raw(["update decisions set body=substr(body,1,length(body)/2) where rowid=500000"])
        from backend.api.v2 import explanation_access
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("attach database ? as mes", (str(directory / decision_records.FILE),))
            db.execute(f"create index mes.decisions_line_waiting on decisions(id) where {explanation_access.PENDING_LINE}")
            say("the index of the blind samples with a record that is no JSON", timed(lambda: explanation_access.schema(db))[0])


if __name__ == "__main__":
    dict(labels=labels, ledger=ledger, filling=filling)[sys.argv[1]](Path(sys.argv[2]).resolve())
