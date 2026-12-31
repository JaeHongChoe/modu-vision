"""A backup taken while the service writes holds only whole transactions, for every store of the installation.

The product's own command refuses to run beside a live server: both take the lock on the data folder. What it copies is
nevertheless not always at rest. The accounts command that unlocks a member does not take that lock, and a caller that
uses ``team_restore.backup`` directly gets no lock at all. This test asks what such a backup is worth, store by store.

A small team installation runs first, in a process of its own: three projects, photos, a label, a folder registration, a
line key and a decision. Then the server stops and that process stays as the writer. For one store at a time it commits
small transactions through the store's own opener, so the journal mode, the locks and the way a connection is closed are
the product's. Every transaction writes the same number into two rows that lie at the two ends of the file. Meanwhile
``team_restore.backup`` makes archives, and ``team_restore.restore`` restores each into a new folder.

Whether a commit falls into the few milliseconds in which the archive reads one file is chance. ``held_in_the_middle``
takes the chance out: when half of the store is in the archive, the reading waits until the writer has committed more
and SQLite has written it into the file itself. That is what a larger store or a slower disk does on its own. A store
that the backup copies through SQLite does not notice, because the archive then reads a private copy.

A round counts only if the writer also committed between the start and the end of the backup outside that wait. A round
without such a commit is repeated, and a case without enough such rounds fails as not proven.
"""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import select
import sqlite3
import subprocess
import sys
import tarfile
import time
from types import SimpleNamespace

import pytest

from backend import team_restore
from backend.tests.release_values import by_name, opening

REPO = Path(__file__).resolve().parents[2]
ORIGIN = "https://localhost:8443"
PASSWORD = "a-long-test-password"

ROUNDS = 3
ATTEMPTS = 8             # how many backups one case may take to get its rounds
SLOTS = 256              # the pairs of rows. Each row fills a page of its own: a megabyte at either end of the file
FILLING = 2 * 1024 ** 2  # between the two ends: a store that has been in use, not an empty one


class NotWhole(AssertionError):
    """A backup that ended with an error, or a restored store that is damaged or holds a part of a transaction."""


# Every store the short run leaves, and every name in SECRET_STORES. {classification} is the folder of that project.
THROUGH_SQLITE = (
    "assistant/assistant.sqlite",
    "projects/{classification}/v2/line-decisions.sqlite",
    "accounts/accounts.sqlite",
    "inspection-folders.sqlite",
    "line-keys.sqlite",
    "line-timing.sqlite",
    "projects/.context.sqlite3",
    "projects/dataset_index.sqlite3",
    "projects/{classification}/v2/catalog.sqlite",
    "projects/{classification}/v2/upload-receipts.sqlite",
    "projects/{classification}/v2/drift-watch.sqlite",
    "projects/{detection}/v2/label-drafts.sqlite",
    "projects/{text_reading}/v2/reading-drafts.sqlite",
    "state/jobs/ledger.sqlite3",
    "state/resource_leases.sqlite3",
)


# ---------- the process that is the service: first the server, then the writer ----------


def service(work):
    work = Path(work)
    folders = run_installation(work)
    (work / "projects.json").write_text(json.dumps(folders), encoding="utf-8")
    print("ready", flush=True)
    while command := sys.stdin.readline().split():
        write_until_told(work / "data", folders, command[0], work / "commits")
        print("stopped", flush=True)


def run_installation(work):
    """Use the team server for a moment and stop it. Returns the folder name of the project of each task."""
    from fastapi.testclient import TestClient

    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import decision_records, drift_gate, store
    from backend.engine.ocr_runtime import files as reading_files
    from backend.team_restore import data_lock
    from backend.team_server import make_app
    from backend.tests.fault_harness import wait_job
    from backend.tests.test_api_v2 import png

    data, dist, allowed = work / "data", work / "dist", work / "allowed"
    for folder in (data, dist / "assets", allowed / "in", allowed / "out", work / "reading"):
        folder.mkdir(parents=True, exist_ok=True)
    (dist / "index.html").write_text("frontend", encoding="utf-8")
    for name in reading_files("mobile", "mobile"):  # a reading project can be created; nothing here reads a photo
        (work / "reading" / name).touch()
    os.environ["MODU_OCR_WEIGHTS"] = str(work / "reading")

    def done(response, *expected):
        assert response.status_code in (expected or (200,)), (str(response.request.url), response.status_code, response.text)
        return response.json()

    with data_lock(data):
        app = make_app(data, dist, ORIGIN)
        app.state.accounts.bootstrap("admin", PASSWORD)
        with TestClient(app, base_url=ORIGIN) as client:
            signed_in = done(client.post("/api/session/login", headers={"Origin": ORIGIN},
                                         json={"username": "admin", "password": PASSWORD}))
            client.headers.update({"Origin": ORIGIN, "X-CSRF-Token": signed_in["csrf_token"]})
            projects = {}
            for task in ("classification", "detection", "text_reading"):
                projects[task] = done(client.post("/api/v2/projects", json={"name": task, "task": task}), 201)["id"]
                labels = ("OK", "NG") * 2 if task == "classification" else ("",) * 2
                names = [f"{label}/{index}.png".strip("/") for index, label in enumerate(labels)]
                files = [("files", (Path(name).name, png(dot=index * 7 + 3), "image/png")) for index, name in enumerate(names)]
                sent = done(client.post(f"/api/v2/projects/{projects[task]}/imports", files=files,
                                        data={"relativePaths": names}), 202)
                assert wait_job(client, {}, projects[task], sent["id"])["state"] == "done"
            base = f"/api/v2/projects/{projects['classification']}"
            photo = done(client.get(f"{base}/photos"))["items"][0]
            done(client.patch(f"{base}/photos/{photo['id']}", json={
                "label": "NG" if photo["label"] == "OK" else "OK", "revision": photo["revision"]}))
            registry = "/api/v2/server/inspection-folders"
            done(client.post(f"{registry}/roots", json={
                "path": str(allowed), "password": PASSWORD, "orderRevision": done(client.get(registry))["orderRevision"]}), 201)
            done(client.post(registry, json={"name": "line", "input": str(allowed / "in"), "output": str(allowed / "out")}), 201)
            done(client.post(f"{base}/inference-keys", json={"name": "line"}), 200, 201)
            done(client.get(f"/api/v2/projects/{projects['detection']}/label-drafts"))
            done(client.put(f"/api/v2/projects/{projects['text_reading']}/ocr/region-draft",
                            json={"revision": None, "draft": {}}))
            folders = {task: next((data / "projects").glob(f"*-{identifier}")).name for task, identifier in projects.items()}
            with decision_records.connection(
                    store.v2_dir(_load_project_unfenced(data / "projects" / folders["classification"]))) as db:
                decision_records.save(db, dict(
                    decisionId="one", time="2026-06-03T01:01:02+09:00", modelId="a", source="run", verdict="재검",
                    initialVerdict="재검", overrideHistory=[]))
            # The watch makes its store at its first look after the first decision record, which comes a moment later. When it
            # does not come at all, the case of the stores says so.
            watched, until = data / "projects" / folders["classification"] / "v2" / drift_gate.FILE, time.monotonic() + 30
            while not watched.is_file() and time.monotonic() < until:
                time.sleep(.05)
    return folders


def opener(data, folders, place):
    """The product's own way to a store: a context manager that yields a connection and commits at its end."""
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import (decision_records, drift_gate, inspection_folders, label_drafts, line_keys, photo_pages, receiving,
                                region_drafts, store)
    from backend.assistant.runtime import Runtime
    from backend.contracts.context import ContextRegistry
    from backend.engine.dataset_index import DatasetIndex
    from backend.engine.job_store import JobStore
    from backend.engine.shared_accounts import AccountStore
    from backend.engine.shared_scheduler import ResourceLeases
    from backend.line_timing import Recorder

    projects = data / "projects"
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(project_dir=str(projects))),
                              state=SimpleNamespace(team_actor={"id": "backup-probe"}))

    def project(task):
        return _load_project_unfenced(projects / folders[task])

    @contextmanager
    def assistant():
        with Runtime.db(SimpleNamespace(folder=data / "assistant")) as db:
            yield db
            db.commit()

    @contextmanager
    def reading_drafts():
        region_drafts.routes._project = lambda _: project("text_reading")
        with region_drafts.draft_store(request) as (db, *_):
            yield db

    @contextmanager
    def timing():
        # The production recorder keeps this WAL connection between commits.
        with timed:
            yield timed

    path = data / place.format(**folders)
    if place == "line-timing.sqlite":
        timed = Recorder()._store(path)
        return timing
    return {
        "assistant/assistant.sqlite": lambda: assistant,
        "projects/{classification}/v2/line-decisions.sqlite":
            lambda: lambda directory=store.v2_dir(project("classification")): decision_records.connection(directory),
        "accounts/accounts.sqlite": lambda: AccountStore(path)._db,
        "inspection-folders.sqlite": lambda: lambda: inspection_folders.registry(request),
        "line-keys.sqlite": lambda: lambda: line_keys.connect(projects),
        "projects/.context.sqlite3": lambda: ContextRegistry(projects).transaction,
        "projects/dataset_index.sqlite3": lambda: DatasetIndex(path)._tx,
        "projects/{classification}/v2/catalog.sqlite":
            lambda: lambda item=project("classification"): photo_pages.connection(item),
        "projects/{classification}/v2/upload-receipts.sqlite":
            lambda: lambda item=project("classification"): receiving.receipts(item),
        "projects/{classification}/v2/drift-watch.sqlite":
            lambda: lambda directory=store.v2_dir(project("classification")): drift_gate._write(directory),
        "projects/{detection}/v2/label-drafts.sqlite": lambda: lambda item=project("detection"): label_drafts.drafts_db(item),
        "projects/{text_reading}/v2/reading-drafts.sqlite": lambda: reading_drafts,
        "state/jobs/ledger.sqlite3": lambda: JobStore(path)._tx,
        "state/resource_leases.sqlite3": lambda: ResourceLeases(path).connect,
    }[place]()


def write_until_told(data, folders, place, counter):
    """Commit transactions until a line arrives. ``counter`` holds the number of the last one that is committed."""
    open_store = opener(data, folders, place)
    # The decision store is attached to a connection in memory under this name.
    schema = "mes." if place.endswith("line-decisions.sqlite") else ""
    much = counter.with_name("much")
    with open_store() as db:
        for table in ("probe_front", "probe_filling", "probe_back"):
            db.execute(f"create table {schema}{table}(slot integer primary key, number integer, body blob)")
            rows = FILLING // 65536 if table == "probe_filling" else SLOTS
            size = 65536 if table == "probe_filling" else 3500
            db.executemany(f"insert into {schema}{table} values(?,0,randomblob(?))", [(row, size) for row in range(rows)])
    number = 0
    with counter.open("wb", buffering=0) as count:
        count.write(number.to_bytes(8, "big"))
        print("writing", flush=True)
        pause = 0
        while not select.select([sys.stdin], [], [], pause)[0]:
            began = time.monotonic()
            number += 1
            with open_store() as db:
                for table in ("probe_front", "probe_back"):
                    db.execute(f"update {schema}{table} set number=? where slot=?", (number, number % SLOTS))
            os.pwrite(count.fileno(), number.to_bytes(8, "big"), 0)
            if much.exists():
                # More than the 1000 pages after which SQLite moves a write-ahead log into the file.
                for _ in range(3):
                    with open_store() as db:
                        db.execute(f"update {schema}probe_filling set body=randomblob(65536)")
                much.unlink()
            pause = max(0.002, time.monotonic() - began)  # the store is free half of the time, on a slow disk too
    sys.stdin.readline()
    with open_store() as db:
        for table in ("probe_front", "probe_filling", "probe_back"):
            db.execute(f"drop table {schema}{table}")
    with closing(sqlite3.connect(data / place.format(**folders), timeout=30)) as db:
        db.execute("vacuum")  # the next case starts with the store as small as the run left it


# ---------- the test ----------


class Halved:
    """A file that calls ``then`` once, when ``half`` of it has been read."""

    def __init__(self, stream, half, then):
        self.stream, self.left, self.then = stream, half, then

    def read(self, size=-1):
        if self.then and self.left <= 0:
            self.then()
            self.then = None
        data = self.stream.read(size)
        self.left -= len(data)
        return data


class Service:
    def __init__(self, work, environment, values):
        self.work, self.data = work, work / "data"
        self.log = (work / "service.log").open("w+", encoding="utf-8")
        self.process = subprocess.Popen(
            [sys.executable, "-c", values + f"from backend.tests.{Path(__file__).stem} import service; service({str(work)!r})"],
            cwd=REPO, env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True)
        self.expect("ready")
        self.folders = json.loads((work / "projects.json").read_text(encoding="utf-8"))

    def expect(self, word):
        while (line := self.process.stdout.readline()) and line.strip() != word:
            pass
        if not line:
            self.log.seek(0)
            pytest.fail(f"the service process ended before it said {word!r}:\n{self.log.read()[-6000:]}")

    def tell(self, line):
        self.process.stdin.write(line + "\n")
        self.process.stdin.flush()

    @contextmanager
    def writing(self, place):
        self.tell(place)
        self.expect("writing")
        try:
            yield
        finally:
            self.tell("stop")
            self.expect("stopped")

    def committed(self):
        return int.from_bytes((self.work / "commits").read_bytes(), "big")

    @contextmanager
    def held_in_the_middle(self, place):
        """Let the archive read the first half of ``place``, then wait for commits that reach the file. Yields a list
        that receives how many transactions each wait let through."""
        waits, add = [], tarfile.TarFile.addfile

        def wait():
            before, deadline = self.committed(), time.monotonic() + 60
            much = self.work / "much"
            much.touch()
            while much.exists() or self.committed() < before + 3:
                if time.monotonic() > deadline or self.process.poll() is not None:
                    pytest.fail("not proven: the writer did not go on while the archive read the store")
                time.sleep(0.005)
            waits.append(self.committed() - before)

        def addfile(tar, info, fileobj=None):
            if info.name == place and fileobj is not None:
                fileobj = Halved(fileobj, info.size // 2, wait)
            return add(tar, info, fileobj)

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(tarfile.TarFile, "addfile", addfile)
            yield waits

    def close(self):
        self.process.stdin.close()
        try:
            self.process.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.process.stdout.close()
        self.log.close()


@pytest.fixture(scope="module")
def installation(request, tmp_path_factory):
    work = tmp_path_factory.mktemp("installation")
    data = work / "data"
    environment = {name: value for name, value in os.environ.items() if name != "VISION_RESOURCE_LEASE_DB"}
    environment.update(PYTHONPATH=str(REPO), VISION_AI_STUDIO_USER_DATA_DIR=str(data / "state"),
                       MODU_FLOW_TEMPLATE_DIR=str(data / "flows"), MODU_SPLIT_MANIFEST_DIR=str(data / "splits"),
                       MODU_THUMBNAIL_CACHE_DIR=str(data / "thumbs"))
    running = Service(work, environment, opening(by_name(request)))   # its short run writes the two stores of the line
    try:
        yield running
    finally:
        running.close()


def databases(root):
    found = set()
    for path in root.rglob("*"):
        if path.is_file():
            with path.open("rb") as stream:
                if stream.read(16) == b"SQLite format 3\0":
                    found.add(path.relative_to(root).as_posix())
    return found


def look_at(copy, before):
    """The state of one restored store. ``before``: the last number committed when the backup started."""
    try:
        with closing(sqlite3.connect(copy)) as db:
            state = db.execute("pragma integrity_check").fetchone()[0]
            front, back = (dict(db.execute(f"select slot, number from {table}")) for table in ("probe_front", "probe_back"))
    except sqlite3.Error as error:
        raise NotWhole(f"the restored copy cannot be read: {error}") from error
    if state != "ok":
        raise NotWhole(f"the restored copy is damaged: {state[:200]}")
    last = max(front.values())
    alone = {slot: (front[slot], back[slot]) for slot in front if front[slot] != back[slot]}
    if alone:
        raise NotWhole(f"the restored copy holds one row of a transaction without the other (slot: front, back): {alone}")
    if last < before:
        raise NotWhole(f"the restored copy ends at transaction {last}, but {before} was committed before the backup started")
    lost = [number for number in range(max(1, last - SLOTS + 1), last + 1) if front[number % SLOTS] != number]
    if lost:
        raise NotWhole(f"the restored copy holds transaction {last} but not {len(lost)} earlier ones: {lost[:8]}")


def back_up_and_restore(service, scratch, place, name):
    """One backup and its restore. Returns how many transactions were committed while the backup ran, without those
    that the wait in the middle of the store let through."""
    archive, target = scratch / f"{name}.tar.gz", scratch / name
    before = service.committed()
    try:
        with service.held_in_the_middle(place) as waits:
            team_restore.backup(service.data, archive)
    except Exception as error:
        raise NotWhole(f"the backup ended with an error: {type(error).__name__}: {error}") from error
    commits = service.committed() - before - sum(waits)
    assert waits, f"the archive was never seen reading {place}"
    try:
        team_restore.restore(target, archive)
    except Exception as error:
        raise NotWhole(f"the restore refused the backup: {type(error).__name__}: {error}") from error
    look_at(target / place, before)
    return commits


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("place", THROUGH_SQLITE)
def test_a_backup_taken_while_the_store_is_written_is_whole(installation, tmp_path, place):
    proven = 0
    with installation.writing(place):
        for attempt in range(ATTEMPTS):
            proven += back_up_and_restore(installation, tmp_path, place.format(**installation.folders), f"round{attempt}") > 0
            if proven == ROUNDS:
                return
    pytest.fail(f"not proven: the writer committed during {proven} of {ATTEMPTS} backups, {ROUNDS} are needed")


@pytest.mark.usefixtures("opened_release")
def test_every_store_of_the_run_and_every_secret_store_has_a_case(installation):
    cases = {place.format(**installation.folders) for place in THROUGH_SQLITE}
    # The second and third project hold the same stores as the first.
    first = installation.folders["classification"]
    found = databases(installation.data)
    for folder in installation.folders.values():
        found = {place if place in cases else place.replace(folder, first) for place in found}
    assert found == cases, (
        "the stores of a short run and the cases of this file differ. A new store needs a line in THROUGH_SQLITE and its way to open in opener(): "
        f"without a case {sorted(found - cases)}, without a store {sorted(cases - found)}")
    for name in team_restore.SECRET_STORES:
        assert any(place == name or place.endswith(f"/v2/{name}") for place in cases), name


def test_a_journal_disappears_after_listing_before_the_copy(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    path = data / "line-keys.sqlite"
    journal = path.with_name(path.name + "-journal")
    with closing(sqlite3.connect(path)) as db:
        db.executescript("create table witness(value); insert into witness values(1),(2); delete from witness where value=1")
        db.execute("begin immediate")
        db.execute("update witness set value=3")
        assert journal.exists()
        snapshot = team_restore._snapshot

        def at_copy(store, *args):
            if store == path:
                db.rollback()
                assert not journal.exists()
            return snapshot(store, *args)

        monkeypatch.setattr(team_restore, "_snapshot", at_copy)
        archive = tmp_path / "copy.tar"
        with tarfile.open(archive, "w") as tar:
            team_restore._archive_tree(tar, data, tmp_path, ".copy-", ([], []))
        assert not db.in_transaction
    with tarfile.open(archive) as tar:
        assert journal.name not in tar.getnames()
        restored = tmp_path / path.name
        restored.write_bytes(tar.extractfile(path.name).read())
    with closing(sqlite3.connect(restored)) as result:
        assert result.execute("select rowid, value from witness").fetchall() == [(2, 2)]


def test_an_unreadable_ordinary_database_is_named_and_copied(tmp_path, capsys):
    data = tmp_path / "data"
    data.mkdir()
    path = data / "line-keys.sqlite"
    path.write_bytes(b"not a sqlite database" * 50)
    archive = tmp_path / "copy.tar"
    with tarfile.open(archive, "w") as tar:
        team_restore._archive_tree(tar, data, tmp_path, ".copy-", ([], []))
    assert path.name in capsys.readouterr().err
    with tarfile.open(archive) as tar:
        assert tar.extractfile(path.name).read() == path.read_bytes()


def test_the_journal_of_attached_stores_disappears_at_the_copy(tmp_path, monkeypatch):
    data = tmp_path / "data"
    folder = data / "projects" / "example" / "v2" / "inspections" / ("a" * 32)
    folder.mkdir(parents=True)
    path = folder / "run.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.executescript("create table witness(value); insert into witness values(7)")
    # The transaction across the inspection and the attached decision ledger ends after the listing.
    journal = folder / "run.sqlite-mj8D72C29FB"
    journal.write_bytes(b"pending")
    other = folder / "run.sqlite-mj-notes"
    other.write_bytes(b"keep")
    walk = os.walk

    def listed(*args, **kwargs):
        for here, dirs, files in walk(*args, **kwargs):
            if Path(here) == folder and journal.name in files:
                journal.unlink()
            yield here, dirs, files

    monkeypatch.setattr(os, "walk", listed)
    archive = tmp_path / "copy.tar"
    with tarfile.open(archive, "w") as tar:
        team_restore._archive_tree(tar, data, tmp_path, ".copy-", ([], []))
    assert not journal.exists()
    with tarfile.open(archive) as tar:
        assert journal.relative_to(data).as_posix() not in tar.getnames()
        assert tar.extractfile(other.relative_to(data).as_posix()).read() == b"keep"
        restored = tmp_path / "restored"
        restored.write_bytes(tar.extractfile(path.relative_to(data).as_posix()).read())
    with closing(sqlite3.connect(restored)) as db:
        assert db.execute("select value from witness").fetchall() == [(7,)]
