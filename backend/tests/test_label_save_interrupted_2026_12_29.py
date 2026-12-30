"""The server ends between two steps of a save of 1,000 photos. The next start shows the photos as before the save or as after
it, every file where its photo says, and the kept answers belong to them."""
import json
import os
import random
import signal
import sqlite3
import time

import pytest

from backend.api.v2 import evidence_units, input_answers, model_manifests, photo_pages, store
from backend.tests import label_save_measure as measure
from backend.tests.label_save_sequences import ANSWERS, Site

MANY = 1000


def cut_off(work, at):
    """Do ``work`` in a copy of this process that ends without a word before step ``at``. The number of steps if it came to
    the end. A step is a file that is moved, written through or removed, or a statement of the catalogue."""
    reading, writing = os.pipe()
    child = os.fork()
    if not child:
        try:
            steps = 0

            def step(*_):
                nonlocal steps
                steps += 1
                if steps == at:
                    os._exit(9)

            for name in ("replace", "fsync", "unlink", "rmdir", "mkdir"):
                real = getattr(os, name)
                setattr(os, name, lambda *args, real=real, **kwargs: (step(), real(*args, **kwargs))[1])
            connect = sqlite3.connect

            def connected(*args, **kwargs):
                db = connect(*args, **kwargs)
                db.set_trace_callback(step)
                return db
            sqlite3.connect = connected
            answer = work()
            os.write(writing, json.dumps([steps, answer.status_code, answer.text[:500]]).encode())
        except BaseException as error:
            os.write(writing, json.dumps([0, 0, repr(error)]).encode())
        finally:
            os._exit(0)
    os.close(writing)
    until = time.monotonic() + 120
    while not (ended := os.waitpid(child, os.WNOHANG))[0]:
        if time.monotonic() > until:
            os.kill(child, signal.SIGKILL)
            os.waitpid(child, 0)
            raise AssertionError(f"step {at}: the save did not end")
        time.sleep(.01)
    with os.fdopen(reading, "rb") as stream:
        said = stream.read()
    if os.waitstatus_to_exitcode(ended[1]) == 9:
        return None
    steps, status, text = json.loads(said)
    assert status == 200, text
    return steps


def shape(site):
    return {pid: (photo["label"], photo.get("split"), photo["revision"]) for pid, photo in site.rows().items()}


def whole(site):
    """Nothing is left of the cut, every photo has its file, and the answers are those of a comparison of everything."""
    site.restart()
    site.api.get(site.base + "/photos").raise_for_status()
    rows = site.rows()
    assert not [pid for pid, photo in rows.items() if not store.photo_path(site.project, photo).is_file()]
    assert not (store.v2_dir(site.project) / "pending-move.json").exists()
    with photo_pages.connection(site.project) as db:
        meta, _ = photo_pages.metadata(db)
        full = dict({key: value for key, value in meta.items() if key not in ANSWERS}, photos=rows, jobs=photo_pages.records(db, "jobs"))
        full[evidence_units.KEY] = meta[evidence_units.KEY]
        measure.compare_inputs(site.project, full, db)
        assert {key: meta[key] for key in ANSWERS} == {key: full[key] for key in ANSWERS}
        # The kept answers go on from here: with no change, and with one that is taken back.
        state = dict(meta, photos=rows, jobs=full["jobs"])
        input_answers.compare(site.project, state, db)
        assert {key: state[key] for key in ANSWERS} == {key: full[key] for key in ANSWERS}
        db.rollback()


@pytest.mark.parametrize("what", ["move", "exclude"])
def test_a_save_that_is_cut_off_is_done_or_not_done(tmp_path, what):
    site = Site(tmp_path, "classification", 5, MANY + 200)
    site.train()
    site.train()
    chosen, draw = sorted(site.rows())[:MANY], random.Random(7)

    def moved(label):
        rows = site.rows()
        return site.api.post(site.base + "/photos/move", json=dict(
            ids=chosen, label=label, revisions={pid: rows[pid]["revision"] for pid in chosen}))

    def taken():
        return site.api.post(site.base + "/photos/exclude", json=dict(ids=chosen))

    def back():
        return site.api.post(site.base + "/photos/restore", json=dict(ids=chosen))

    works = [lambda: moved("NG"), lambda: moved(None)] if what == "move" else [taken, back]
    turn, ends = 0, dict(before=0, after=0)
    for work in works:   # how many steps it has
        works[works.index(work)] = work, cut_off(work, -1)
        whole(site)
    print("RESULT steps", what, [steps for _, steps in works])
    cuts = {n: [*range(1, 10), *draw.sample(range(10, steps - 60), 12), *range(steps - 60, steps, 4), *range(steps - 8, steps + 1)]
            for n, (_, steps) in enumerate(works)}
    while any(cuts.values()):
        if not cuts[turn]:
            cut_off(works[turn][0], -1)
            turn = 1 - turn
            continue
        before = shape(site)
        at = cuts[turn].pop(0)
        cut_off(works[turn][0], at)   # the last steps are not always there: then the save came to its end
        whole(site)
        now = shape(site)
        if now == before:
            ends["before"] += 1
            continue
        ends["after"] += 1
        if what == "move":
            assert {now[pid][0] for pid in chosen} == {"NG" if turn == 0 else None}, at
            assert {pid: now[pid] for pid in now if pid not in set(chosen)} == {pid: before[pid] for pid in before if pid not in set(chosen)}
        else:
            assert len(now) == (200 if turn == 0 else MANY + 200), at
        turn = 1 - turn
    print("RESULT cut", what, ends)
    assert ends["before"] and ends["after"]
