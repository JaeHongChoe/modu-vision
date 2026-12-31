"""The rule of the watched folder (``watch.scan``) under generated sequences.

Every photo that a complete scan saw ends as exactly one of: a judged record, a waiting row, a record "not inspected".
A stop ends only when its total equals what was admitted.

One seed gives one sequence of what a sender, a disk and the people around them can do. The product's own worker
(``inspection.work``: the real scan, the real intake, the real records, the real stop) runs in the thread of the test,
and each time it waits, the next things happen. The clock of the scan is the test's, the files and their attributes
are real. A failure prints the seed and the sequence; ``MV_WATCH_RULE_SEED=<seed>`` runs that one alone.
"""
from contextlib import closing
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import random
import sqlite3
import time
from types import SimpleNamespace

from fastapi import Request
from PIL import Image
import pytest

from backend.api.v2 import decision_records, inspection, routes, watch, watch_journal, watch_looks
from backend.tests.test_operating_model import _project, mark_designated

MODES = ("marker", "rename", "settled")
SEQUENCES = 120  # of each completion method in the ordinary run
QUIET = 5
ROOT_NAMES, BATCH_NAMES = ("a.bmp", "b.bmp"), ("c.bmp", "d.bmp")


class Broken(BaseException):
    """The rule does not hold. The worker handles every ``Exception`` as an inspection that failed: this is none."""


@pytest.fixture(scope="module")
def service(tmp_path_factory):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.tests.test_api_v2 import create

    state, share = tmp_path_factory.mktemp("service"), tmp_path_factory.mktemp("share")
    (share / "input").mkdir()
    config = state / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(share / "input")}}), encoding="utf-8")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("MODU_INSPECTION_FOLDERS", str(config))
        patch.setenv("MODU_INSPECTION_ROOTS", str(share))
        patch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(state / "user"))
        patch.setattr(routes, "_model", lambda *a, **kw: None)
        patch.setattr(inspection, "Detector", lambda *a: object())
        patch.setattr(inspection, "launch", lambda *a: None)  # the test is the only worker
        patch.setattr(inspection, "launch_later", lambda *a: None)
        patch.setattr(watch_looks, "LOOK_SECONDS", 3600)  # only the worker looks: a thread would have no place in a sequence
        app = create_app(project_dir=str(state / "projects"))
        with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
            pid = create(api, task="detection")
            mark_designated(state / "projects", pid, "test")
            yield SimpleNamespace(app=app, api=api, pid=pid, share=share, project=_project(app, pid),
                                  shutdown=app.state.inspection_shutdown)
            app.state.inspection_shutdown.set()


class World:
    """The folder, the disk and the service of one sequence. It stands in for the event that ends the service, so that
    the worker comes here whenever it waits."""

    def __init__(self, service, seed, mode):
        self.service, self.mode, self.random = service, mode, random.Random(seed)
        self.log, self.now, self.ended = [], 1000., False
        self.steps = self.random.randint(5, 16)
        self.folder, self.away = service.share / "input", service.share / f"away-{mode}-{seed}"
        (self.folder / "batch").mkdir()
        self.out = False  # the subfolder is outside
        self.batch_mark = self.random.random() < .6
        self.linkable = self.random.random() < .7
        # Few names, one of them in most of what happens: a loss needs several things to happen to one photo.
        self.names = self.random.sample(ROOT_NAMES, 1) + self.random.sample(BATCH_NAMES, self.random.randint(1, 2))
        self.weights = self.random.sample([6, 2, 1][:len(self.names)], len(self.names))
        self.faults = {}  # what does not work, and for how many more scans
        self.versions = {}  # digest -> what the sender published and what the scans saw of it
        self.signatures = set()
        self.stopping = False
        self.levels = 0
        response = service.api.post(f"/api/v2/projects/{service.pid}/models/test/inspections/watch",
                                    json=dict(folder="cam", publication=mode, quietSeconds=QUIET, maxAttempts=2))
        assert response.status_code == 202, response.text
        self.jid = response.json()["id"]
        self.root = inspection.home(service.project) / self.jid

    # -- the event the worker waits on
    def is_set(self):
        return self.ended

    def set(self):
        self.ended = True

    def wait(self, seconds):
        if seconds == inspection.STOP_RETRY_SECONDS:  # an open stop tries again
            self.tick(seconds)
            if self.random.random() < .4:
                self.note("shutdown")
                self.ended = True
        elif not self.stopping:
            self.step()
        return self.ended

    def note(self, *what):
        self.log.append((self.now, *what))

    def tick(self, seconds):
        self.now += seconds
        self.faults = {name: left - 1 for name, left in self.faults.items() if left > 1}

    # -- the sender
    def path(self, name):
        if name in ROOT_NAMES:
            return self.folder / name
        return (self.away if self.out else self.folder / "batch") / name

    def mark(self, name):
        return self.path(name).with_name(".batch.ready" if self.batch_mark and name in BATCH_NAMES else name + ".ready")

    def differs(self, path, again):
        """A file system says that something happened by moving a time. Wait for it as long as its clock is coarse."""
        while (found := (str(path.name), watch.signature(path.stat()))) in self.signatures:
            time.sleep(.001)
            again()
        self.signatures.add(found)

    def write(self, name, keep_times=False):
        path = self.path(name)
        before = path.stat() if path.exists() else None
        keep_times = keep_times and before is not None
        self.levels += 1
        out = io.BytesIO()
        Image.new("RGB", (8, 8), (self.levels % 256, self.levels // 256, 30)).save(out, "BMP")
        data = out.getvalue()
        in_place = self.mode != "rename" and self.random.random() < .5

        def put():
            target = path if in_place else path.with_name("next.tmp")
            target.write_bytes(data)
            if keep_times:
                os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
            if not in_place:
                os.replace(target, path)

        put()
        self.differs(path, put)
        if self.mode == "settled":
            # What stood here was not finished, unless it had been there for its whole quiet time and every look could read it:
            # then it is a photo of its own, and the entry of another one says nothing about it.
            for earlier in self.versions.values():
                earlier.unfinished = earlier.unfinished or earlier.name == name and (not earlier.complete or earlier.faulted)
        self.versions[hashlib.sha256(data).hexdigest()] = SimpleNamespace(
            name=name, number=self.levels, first=None, last=None, since=None, complete=False, faulted=False,
            unfinished=False, file=self.file_of(path))
        self.note("write", name, self.levels, "same size and time" if keep_times else "",
                  "in place" if in_place else "")

    @staticmethod
    def file_of(path):
        info = path.stat()
        return info.st_dev, info.st_ino, info.st_size

    def set_mark(self, name):
        mark = self.mark(name)
        mark.touch()
        self.differs(mark, mark.touch)
        self.note("mark", mark.name)

    def step(self):
        for _ in range(self.random.randint(1, 2)):
            self.act()
        self.steps -= 1
        if self.steps <= 0:
            self.stop()
        elif self.random.random() < .08:
            self.note("shutdown")
            self.ended = True
        self.tick(self.random.choice((2, 6, 6) if self.mode == "settled" else (1, 2, 6, 6)))

    def act(self):
        name = self.random.choices(self.names, self.weights)[0]
        path, there = self.path(name), self.path(name).exists()
        action = self.random.choices(
            ("photo", "replace", "unmark", "mark", "folder", "unreadable", "remove", "full", "folder fault", "ledger"),
            (4, 6, 2, 4, 6, 3, 3, 1, 1, 1))[0]
        if action == "photo":
            self.write(name)
            if self.mode == "marker" and self.random.random() < .8:
                self.set_mark(name)
        elif action == "replace" and there:
            self.write(name, keep_times=True)
            if self.random.random() < .4:
                self.break_reading(name)
        elif action == "unmark" and self.mark(name).exists():
            self.mark(name).unlink()
            self.note("unmark", self.mark(name).name)
        elif action == "mark" and self.mode == "marker" and there:
            self.set_mark(name)
        elif action == "folder":
            source, target = (self.away, self.folder / "batch") if self.out else (self.folder / "batch", self.away)
            source.rename(target)
            self.out = not self.out
            self.note("folder", "out" if self.out else "back")
        elif action == "unreadable":
            self.break_reading(name)
        elif action == "remove" and there:
            path.unlink()
            if self.random.random() < .5:
                self.mark(name).unlink(missing_ok=True)
            self.note("remove", name)
        elif action in ("full", "folder fault", "ledger"):
            self.faults[action] = self.random.randint(1, 3)
            self.note(action, self.faults[action])

    def break_reading(self, name):
        self.faults[name] = self.random.randint(1, 5)
        self.note("unreadable", name, self.faults[name])

    def stop(self):
        self.stopping = True
        if self.random.random() < .6:
            self.faults[self.random.choice(("full", "ledger"))] = self.random.randint(2, 4)
        self.note("stop", dict(self.faults))
        inspection.transition(self.jid, "stop")

    def between(self):
        """The worker has ended, by a shutdown or an error. Things go on, then somebody starts it again."""
        if not self.stopping:
            for _ in range(self.random.randint(0, 2)):
                self.act()
        self.tick(self.random.choice((1, 6)))
        if self.ended and self.random.random() < .4:
            self.faults["lock"] = 1
        self.ended = False
        with inspection.connection(self.root) as db:
            why = inspection.watch_error(db)
            inspection.watch_schema(db)
            db.execute("delete from watch_error")
            db.commit()
        self.note("start", why or "", dict(self.faults))

    # -- what a scan can see
    def published(self):
        found = {}
        for name in ROOT_NAMES + BATCH_NAMES:
            path = self.path(name)
            if name in BATCH_NAMES and self.out or not path.exists():
                continue
            if self.mode == "marker":
                marks = path.with_name(name + ".ready"), path.with_name(".batch.ready")
                times = [mark.stat().st_mtime_ns for mark in marks if mark.exists()]
                if not any(at >= path.stat().st_mtime_ns for at in times):
                    continue
            found[hashlib.sha256(path.read_bytes()).hexdigest()] = name
        return found

    def scanned(self, scan):
        there, at = self.published(), self.now
        for digest in there:
            version = self.versions[digest]
            version.first, version.last = version.first or at, at
            if self.faults:
                version.faulted = True
        scan()
        # From here on the scan was complete: only such a scan says what was there and what was not.
        for digest, version in self.versions.items():
            if digest not in there:
                version.since = None
                # Without a completion method a photo that left before its quiet time was over is a lost one, and one of
                # its own when it comes back (R692).
                version.faulted = version.faulted or self.mode == "settled" and version.first is not None
                continue
            version.since = version.since or at
            # Without a completion method a file counts once it stayed for its quiet time.
            if self.mode != "settled" or at >= version.since + QUIET:
                version.complete = True
        self.note("scan", sorted(self.versions[digest].number for digest in there))
        self.check()

    # -- the rule
    def check(self, stopped=False):
        with inspection.connection(self.root) as db:
            digests = [row[0] for row in db.execute("select digest from snapshots where digest is not null")]
            records = [(row["name"], row["receivedAt"]) for row in db.execute(
                "select name,receivedAt from photos join snapshots on pid=id where digest is null")]
        with closing(watch_journal.connect(self.root)) as intake:
            waiting = [(row["name"], row["seen"]) for row in intake.execute("select name,seen from arrivals where done!=1")]
            waiting += [(row["name"], row["seen"]) for row in intake.execute("select name,seen from watch_superseded")]
            undecided, = intake.execute("select unknown from intake").fetchone()
        if len(set(digests)) != len(digests):
            raise Broken("the same photo stands in two records")
        spare = records + waiting   # what no photo has claimed yet
        for digest, version in self.versions.items():
            if version.first is None:
                if digest in digests:
                    raise Broken(f"photo {version.number} was admitted before a scan saw it")
                continue
            relative = version.name if version.name in ROOT_NAMES else "batch/" + version.name

            def of(entries, version=version, relative=relative):
                found = [at for name, at in entries if name == relative and version.first <= at <= version.last]
                for at in found if version.complete and not version.unfinished else ():
                    if (relative, at) in spare:
                        spare.remove((relative, at))
                return found

            admitted, noted, queued = digest in digests, of(records), of(waiting)
            if version.complete and not version.unfinished and not (admitted or noted or queued):
                # Without a completion method a file that nobody could read, or that changed before it was secured, is one
                # that is still written: it waits since its first sight, which can be before these bytes were there. One
                # entry stands for one photo, and only for the file that was seen then: it is one that was still written
                # while it is this very file and did not get shorter. Any other one was another photo with an entry of its own.
                # The same file is not the same photo. A photo that every look could read is known by its bytes and has an entry
                # of its own. One that could not be read and was replaced before its quiet time was over is an unfinished file: one
                # waiting photo. After its quiet time its entry stands for this one only where the product says so itself: it
                # counts every photo of which it could not tell (``lostUnknown``).
                since = [entry for entry in spare if entry[0] == relative and entry[1] < version.first
                         and any(earlier.name == version.name and earlier.unfinished and earlier.faulted
                                 and earlier.first is not None and (undecided or not earlier.complete)
                                 and earlier.first <= entry[1] <= earlier.last and earlier.file[:2] == version.file[:2]
                                 and earlier.file[2] <= version.file[2] for earlier in self.versions.values())]
                if self.mode == "settled" and since:
                    undecided = max(0, undecided - 1)
                    spare.remove(max(since, key=lambda entry: entry[1]))
                    continue
                raise Broken(f"photo {version.number} ({relative}) was seen and is nowhere")
            if not version.faulted and admitted + len(noted) + len(queued) > 1:
                raise Broken(f"photo {version.number} ({relative}) is counted {(admitted, noted, queued)}")
            if stopped and self.mode != "settled" and queued:
                raise Broken(f"photo {version.number} ({relative}) still waits after the stop")

    def check_stop(self):
        self.check(stopped=True)
        status = inspection.status(self.root, project=self.service.project)
        with inspection.connection(self.root) as db:
            decision_records.attach(db, self.root.parent.parent)
            photos = db.execute("select count(*) from photos").fetchone()[0]
            decisions, = db.execute("select count(*) from mes.decisions where id like ?", (self.jid + "-%",)).fetchone()
            repeats = watch.duplicate_frames(db)["skipped"]  # each has an entry of its own in the ledger, and no photo
            left = 0
            if self.mode == "settled":
                with closing(watch_journal.connect(self.root)) as intake:
                    left, = intake.execute("select count(*) from arrivals where done!=1").fetchone()
        counts = (status["total"], status["processed"], sum(status["counts"].values()), decisions - repeats,
                  status["queueLength"])
        if counts != (photos, photos, photos, photos, left):
            raise Broken(f"the numbers of the stop differ: {counts}, {photos} photos")


def run(service, seed, mode):
    """One sequence, from the start of the inspection to the end of its stop."""
    world = World(service, seed, mode)
    opened, linked, written = os.open, os.link, Path.write_bytes
    path_open, recorded, scan = Path.open, decision_records.run_record, watch.scan

    def open_file(name, *args, **kwargs):
        if (name in world.faults and kwargs.get("dir_fd") is not None
                or name == "batch" and "folder fault" in world.faults):
            raise OSError(errno.EIO, "read error")
        return opened(name, *args, **kwargs)

    def link(*args, **kwargs):
        if not world.linkable:
            raise OSError(errno.EXDEV, "another file system")
        return linked(*args, **kwargs)

    def write_bytes(path, data):
        if "full" in world.faults and world.root in path.parents:
            written(path, data[:10])
            raise OSError(errno.ENOSPC, "no space")
        return written(path, data)

    def open_path(path, *args, **kwargs):
        if path.name == ".worker.lock" and "lock" in world.faults:
            raise OSError(errno.EROFS, "read only")
        return path_open(path, *args, **kwargs)

    def record(*args, **kwargs):
        if "ledger" in world.faults:
            raise sqlite3.OperationalError("database or disk is full")
        return recorded(*args, **kwargs)

    request = Request(dict(type="http", app=service.app, headers=[], state={"scoped_project": service.project},
                           path_params={"project_id": service.pid}))
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(service.app.state, "inspection_shutdown", world)
            patch.setattr(watch, "time", SimpleNamespace(time=lambda: world.now))
            patch.setattr(watch, "monotonic", lambda: world.now)   # nobody sets the clock in these sequences
            patch.setattr(watch, "scan", lambda *a, **kw: world.scanned(lambda: scan(*a, **kw)))
            patch.setattr(os, "open", open_file)
            patch.setattr(os, "link", link)
            patch.setattr(Path, "write_bytes", write_bytes)
            patch.setattr(Path, "open", open_path)
            patch.setattr(decision_records, "run_record", record)
            for _ in range(100):
                inspection.work(request, service.project, world.root)
                state = inspection.ledger().get(world.jid).state
                if state == "aborted":
                    break
                if state != ("stopping" if world.stopping else "running"):
                    raise Broken(f"the inspection is {state}")
                world.between()
            else:
                raise Broken("the stop never ended")
        world.check_stop()
    except (Exception, Broken) as exc:
        steps = "\n".join("  " + " ".join(str(part) for part in entry if part != "") for entry in world.log)
        raise AssertionError(f"{mode}, seed {seed}: {exc!r}\nlinks {world.linkable}, "
                             f"one mark per folder {world.batch_mark}\n{steps}") from exc
    finally:
        import shutil
        shutil.rmtree(world.folder)
        shutil.rmtree(world.away, ignore_errors=True)
        world.folder.mkdir()
        service.shutdown.clear()
        if inspection.ledger().get(world.jid).state in ("running", "stopping"):
            if inspection.ledger().get(world.jid).state == "running":
                inspection.transition(world.jid, "stop")
            inspection.transition(world.jid, "abort")
    return world


CHOSEN = os.environ.get("MV_WATCH_RULE_SEED")


@pytest.mark.parametrize("mode", MODES)
def test_every_photo_a_scan_saw_is_accounted_for(service, mode, caplog):
    caplog.set_level("CRITICAL")
    first = int(os.environ.get("MV_WATCH_RULE_FIRST", 0))
    seeds = [int(CHOSEN)] if CHOSEN else range(first, first + int(os.environ.get("MV_WATCH_RULE_COUNT", SEQUENCES)))
    done, failures = [], []
    for seed in seeds:
        try:
            done.append(run(service, seed, mode))
        except AssertionError as exc:
            failures.append(str(exc))
    if failures:
        summary = "\n".join(text.splitlines()[0] for text in failures)
        pytest.fail(f"{len(failures)} of {len(seeds)} sequences break the rule:\n{summary}\n\n{failures[0]}",
                    pytrace=False)
    if not CHOSEN:
        # The sequences are worth nothing when the interesting things did not happen in them.
        happened = {entry[1] for world in done for entry in world.log}
        assert {"write", "folder", "unreadable", "remove", "full", "folder fault", "ledger", "shutdown", "start",
                "stop"} <= happened
        assert sum(version.complete for world in done for version in world.versions.values()) > len(done) / 2
