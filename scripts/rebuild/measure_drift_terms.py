"""What ``drift_terms.gate`` adds to storing one verdict, and how long the ledger's write lock is held.

Synthetic photos and throwaway ledgers in the temporary folder; nothing of a project is read. Each photo is stored the
way the product does it: a new ledger connection, ``begin immediate``, ``decision_records.save``, commit. With the gate
that is done inside ``writing``, and the photo's receipt is a write of its own before it, as the product will do it. With
and without the gate alternate photo by photo on the same ledgers, so that a slow moment of the disk meets both. The note
in the settings is not part of it (step 2 measures it). A percentile is the value at that rank of the runs shown, so p99
of 30 runs is their maximum.

    python -m scripts.rebuild.measure_drift_terms one 1 20 50     one photo at a time over 1, 20 and 50 projects
    python -m scripts.rebuild.measure_drift_terms pace 1 20 50    photos that arrive at a fixed pace, waiting included
    python -m scripts.rebuild.measure_drift_terms batch 200 2000  so many photos of a folder received in one block, then judged
    python -m scripts.rebuild.measure_drift_terms lost 0 9 50     so many lost photos in the window of each verdict
"""
import json
import random
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from backend.api.v2 import decision_records as ledger, drift_terms as gate
from scripts.rebuild import simulate_drift_watch as simulate

LINE = 1830.1 / 60            # photos a second: the fastest line of docs/rebuild/line-connection-2026-12-14.md
DEADLINE = 1.                 # and the answer time of that test
FIRST, OTHERS = 50_000, 2_000   # photos already in the first ledger and in each other one
RNG = random.Random(5)
REFERENCE = dict(simulate.reference(random.Random(7)), modelId="m")
KEY = json.dumps(["m", "p", .5])
CONFIG = dict(key=KEY, model="m", cutoff=.5, target=.05, goodOnly=False, mode="hold", version=1, dense=False,
              baseReason=None, evaluation=None, verified=False)


def values(found):
    return dict(found["inputStats"], score=found["defectScore"])


PHOTOS = [values(simulate.photo(RNG, "none")) for _ in range(3000)]
DARK = [values(simulate.photo(RNG, "lighting")) for _ in range(300)]
# A window of ordinary photos with one dark photo in seven stays at caution: the costly tests run every time.
MIXED = [DARK[i % 300] if i % 7 == 0 else PHOTOS[i] for i in range(1400)]


def record(name, number, at, found):
    assignment = dict(key=KEY, config=CONFIG, stream="unsampled", bundle=name, newBundle=True, group=name, approximate=False,
                      excluded=False, wouldPass=True, automaticPass=True, suspended=False, reason=None, photoScore=.1,
                      assignedAt=at, passAuthority=None)
    return dict(decisionId=name, runId="line", rowId=number, time=datetime.fromtimestamp(at, timezone.utc).isoformat(),
                project="p", source="api", modelId="m", verdict="합격", initialVerdict="합격", reasons=["OK"], humanVerdict=None,
                overrideHistory=[], regions=[], photoHash=f"{number:064x}", name=f"{number}.png", decisionSourceRun=None,
                carriedDecision=None, policy={}, policyVersion=None, defectScore=found["score"],
                inputStats={k: v for k, v in found.items() if k != "score"}, fieldAssignment=assignment, modelWouldPass=True)


class Project:
    def __init__(self, folder, stored):
        self.folder, self.lock, self.count, self.known = folder, threading.Lock(), 0, None
        self.start = time.time() - stored - 10
        folder.mkdir()
        with ledger.connection(folder) as db:
            gate.migrate(db)
            self.begin(db, gate.DESIGNATED)
            db.execute("begin immediate")
            term, rows, receipts, photos = gate.current(db).id, [], [], []
            step, chain = gate._head(db)
            for number in range(stored):
                name, found, at = f"old-{number}", PHOTOS[number % len(PHOTOS)], self.start + number
                item = record(name, number, at, found)
                rows.append((name, item["time"], json.dumps(item, ensure_ascii=False)))
                chain = gate._digest(chain, name)
                receipts.append((number + 1, name, term, "line:1", gate.LINE, name, at, step + 1, chain))
                photos.append((name, term, "line:1", number + 1, name, at, 0, *(found[k] for k in gate._VALUES)))
            db.executemany("insert into mes.decisions values(?,?,?)", rows)
            db.executemany("insert into mes.watch_intake(id,uid,term,input,source,request,at,step,chain) "
                           "values(?,?,?,?,?,?,?,?,?)", receipts)
            db.executemany(f"insert into mes.watch_photo(id,term,input,intake,digest,at,allowed,{','.join(gate._VALUES)}) "
                           "values(?,?,?,?,?,?,?,?,?,?,?,?)", photos)
            step, chain = gate._head(db)
            ends = []
            for number in range(stored):
                chain = gate._digest(chain, number)
                ends.append((step + number + 1, chain, number + 1))
            db.executemany("update mes.watch_intake set endStep=?,endChain=? where id=?", ends)
            db.commit()
            self.known = gate.anchor(db)

    def keep(self, new):
        self.known = gate.advance(self.known, new)

    def begin(self, db, cause):
        last = gate.current(db)
        with gate.writing(db, note=self.keep) as write:
            gate.begin(write, cause=cause, model="m", basis="b", reference=REFERENCE, request=f"{cause}-{time.time_ns()}",
                       expected=last.uid if last else None, known=self.known, actor="manager", note="측정")

    def receive(self, db, name, camera):
        with gate.writing(db, note=self.keep) as write:
            return gate.receive(write, source=gate.LINE, input=camera, request=name, basis="b", known=self.known).intake

    def photo(self, name, camera, intake, found):
        return gate.Photo(id=name, model="m", basis="b", input=camera, source=gate.LINE, request=name, part=None,
                          intake=intake, digest=name, values=found, candidate=True)

    def judge(self, db, name, camera, found):
        """One photo with nothing else around it, to fill a window."""
        photo = self.photo(name, camera, self.receive(db, name, camera), found)
        with gate.writing(db, note=self.keep) as write:
            return gate.gate(write, photo, basis="b", known=self.known)

    def store(self, found, with_gate, camera="line:1"):
        """(gate, lock held, from the call to the committed answer, the answer, processor time of the gate, the receipt
        with its own commit); seconds. The receipt is part of the time from the call."""
        called = time.perf_counter()
        with self.lock:
            self.count += 1
            name, spent, answer, worked, received = f"new-{self.count}", 0., None, 0., 0.
            with ledger.connection(self.folder) as db:
                if with_gate:
                    photo = self.photo(name, camera, self.receive(db, name, camera), found)
                    received = time.perf_counter() - called
                    with gate.writing(db, note=self.keep) as write:
                        held = time.perf_counter()
                        before = time.thread_time()
                        answer = gate.gate(write, photo, basis="b", known=self.known)
                        spent, worked = time.perf_counter() - held, time.thread_time() - before
                        ledger.save(write, record(name, self.count, time.time(), found))
                else:
                    db.execute("begin immediate")
                    held = time.perf_counter()
                    ledger.save(db, record(name, self.count, time.time(), found))
                    db.commit()
                done = time.perf_counter()
        return spent, done - held, time.perf_counter() - called, answer, worked, received


def shown(seconds):
    ordered = sorted(1000 * s for s in seconds)
    pick = [ordered[min(int(q * len(ordered)), len(ordered) - 1)] for q in (.5, .95, .99)]
    return f"{pick[0]:.2f} / {pick[1]:.2f} / {pick[2]:.2f} / {ordered[-1]:.2f}"


def projects(folder, count):
    return [Project(Path(folder) / f"p{i}", FIRST if not i else OTHERS) for i in range(count)]


def one(count):
    print(f"\n{count} projects, one photo at a time; ms: median / p95 / p99 / max", flush=True)
    with tempfile.TemporaryDirectory() as folder:
        made = projects(folder, count)
        for title, source in (("ordinary", PHOTOS), ("caution", MIXED)):
            camera = "line:1" if source is PHOTOS else "line:2"
            if source is MIXED:      # a full window of that kind first
                for project in made:
                    with ledger.connection(project.folder) as db:
                        for i, found in enumerate(MIXED[:200]):
                            project.judge(db, f"fill-{i}", camera, found)
            without, gated = [], []
            for i in range(600):
                project = made[i // 2 % count]
                (gated if i % 2 else without).append(project.store(source[i], bool(i % 2), camera))
            reasons = {g[3].reason for g in gated}
            print(f"  {title} {sorted(map(str, reasons))}\n    gate alone       {shown([g[0] for g in gated])}"
                  f"\n    its processor    {shown([g[4] for g in gated])}"
                  f"\n    receipt, commit  {shown([g[5] for g in gated])}"
                  f"\n    lock, without    {shown([g[1] for g in without])}\n    lock, with gate  {shown([g[1] for g in gated])}"
                  f"\n    in all, without  {shown([g[2] for g in without])}\n    in all, with     {shown([g[2] for g in gated])}", flush=True)
        closing = []
        for i in range(30):
            project = made[i % count]
            with ledger.connection(project.folder) as db:     # up to the photo before the one that closes
                if gate.current(db).ended is not None:
                    project.begin(db, gate.RELEASED)
                rng = random.Random(i)
                for k in range(99):
                    project.judge(db, f"close-{i}-{k}", "line:3", DARK[rng.randrange(300)])
                assert gate.current(db).ended is None
            closing.append(project.store(DARK[i], True, "line:3"))
            assert closing[-1][3].ended, closing[-1]
        print(f"  the photo that closes a term ({len(closing)})\n    gate alone       {shown([c[0] for c in closing])}"
              f"\n    its processor    {shown([c[4] for c in closing])}"
              f"\n    lock             {shown([c[1] for c in closing])}\n    in all           {shown([c[2] for c in closing])}", flush=True)


def pace(count, seconds=20):
    with tempfile.TemporaryDirectory() as folder:
        made = projects(folder, count)
        for rate, title in ((LINE, f"{LINE:.1f} a second over all projects"), (count, "1 a second for each project")):
            print(f"\n{count} projects, {title}; ms from the planned arrival to the stored answer", flush=True)
            for with_gate in (False, True, True, False):
                total, begun = int(rate * seconds), time.perf_counter() + .2

                def arrive(i):
                    due = begun + i / rate
                    time.sleep(max(0, due - time.perf_counter()))
                    spent, held, *_ = made[i % count].store(PHOTOS[i % 3000], with_gate)
                    return spent, held, time.perf_counter() - due
                with ThreadPoolExecutor(40) as pool:
                    found = list(pool.map(arrive, range(total)))
                late = sum(f[2] > DEADLINE for f in found)
                print(f"  {'gate   ' if with_gate else 'without'}  answer {shown([f[2] for f in found])}  lock {shown([f[1] for f in found])}"
                      f"  over {DEADLINE:g} s: {late} of {total}" + (f"  gate {shown([f[0] for f in found])}" if with_gate else ""), flush=True)


def batch(size):
    """The photos of one look at a live folder: all receipts in one write, then a verdict for each in its order."""
    with tempfile.TemporaryDirectory() as folder:
        project = Project(Path(folder) / "p", OTHERS)
        with ledger.connection(project.folder) as db:
            begun = time.perf_counter()
            with gate.writing(db, note=project.keep) as write:
                numbers = [gate.receive(write, source=gate.LIVE, input="folder:1", request=f"b-{i}", basis="b",
                                        known=project.known).intake for i in range(size)]
            received, spent = time.perf_counter() - begun, []
            for i, number in enumerate(numbers):
                photo = gate.Photo(id=f"b-{i}", model="m", basis="b", input="folder:1", source=gate.LIVE, request=f"b-{i}",
                                   part=None, intake=number, digest=f"b-{i}", values=PHOTOS[i % 3000], candidate=True)
                with gate.writing(db, note=project.keep) as write:
                    before = time.perf_counter()
                    gate.gate(write, photo, basis="b", known=project.known)
                    spent.append(time.perf_counter() - before)
        tenth = max(1, size // 10)
        print(f"\n{size} photos in one block: received in {1000 * received:.0f} ms, all verdicts {sum(spent):.2f} s\n"
              f"  gate, each       {shown(spent)}\n  the first tenth  {shown(spent[:tenth])}\n"
              f"  the last tenth   {shown(spent[-tenth:])}", flush=True)


def lost(count):
    """``count`` photos that never got a verdict, evenly spread behind the newest 200 judged ones."""
    with tempfile.TemporaryDirectory() as folder:
        project = Project(Path(folder) / "p", OTHERS)
        with ledger.connection(project.folder) as db:
            spent = []
            for i in range(400):
                for k in range((i + 1) * count // 200 - i * count // 200):
                    project.receive(db, f"lost-{i}-{k}", "line:2")
                photo = project.photo(f"l-{i}", "line:2", project.receive(db, f"l-{i}", "line:2"), PHOTOS[i])
                if gate.current(db).ended is not None:
                    project.begin(db, gate.RELEASED)
                    continue
                with gate.writing(db, note=project.keep) as write:
                    before = time.perf_counter()
                    answer = gate.gate(write, photo, basis="b", known=project.known)
                    spent.append((time.perf_counter() - before, answer.reason))
        print(f"\n{count} lost photos for 200 judged ones\n  gate             {shown([t for t, _ in spent[-150:]])}  "
              f"{sorted({str(reason) for _, reason in spent[-150:]})}", flush=True)


if __name__ == "__main__":
    for size in map(int, sys.argv[2:]):
        dict(one=one, pace=pace, batch=batch, lost=lost)[sys.argv[1]](size)
