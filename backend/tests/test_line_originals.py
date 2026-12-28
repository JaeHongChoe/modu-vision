"""The photos of line requests that people need to see again (docs/rebuild/ft-lineorig-1-2026-12-22.md).

Requests go through the real line route with a key. Inference is the only part replaced."""
import hashlib
import json
import sqlite3
import threading
import time

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import decision_records, field_learning, lifecycle, line_inference, line_originals, store
from backend.tests.line_photos import damage, file_of, lose, record, record_pass
from backend.tests.test_api_v2 import png, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import goodbad, held_pass, model_pass, stand_in
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401  (fixture)

DAY = 86400


GIB = 1024**3


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    line_originals._blocked.clear()
    line_originals._measured.clear()
    # The server these tests run on may be nearly full. What a full disk does has its own tests.
    monkeypatch.setattr(lifecycle, "capacity", lambda *_: (1000 * GIB, 600 * GIB, 5 * GIB))
    yield
    assert line_originals.drain()


class Line:
    def __init__(self, team, monkeypatch, answer=held_pass):  # noqa: F811
        app, self.api = team
        self.monkeypatch = monkeypatch
        self.api.headers.update(login(self.api, "admin"))
        self.pid, self.base, self.project = goodbad(app.state.core, self.api, "라인 사진")
        stand_in(monkeypatch, answer)
        issued = self.api.post(self.base + "/inference-keys", json={"name": "검사 라인"}).json()
        self.key, self.key_id = issued["key"], issued["id"]

    def send(self, data, name="part.png", **params):
        sent = self.api.post(self.base + "/models/operating/infer", files={"file": (name, data, "image/png")},
                             params=params, headers={"Authorization": "Bearer " + self.key})
        assert sent.status_code == 200, sent.text
        return sent.json()

    def decide(self, item, verdict, revision=0, **more):
        if verdict == "OK":  # a person looks at the photo before passing the part
            self.photo(item)
            time.sleep(.45)
        return self.api.put(f"{self.base}/line-decisions/{item['decisionId']}/confirmation",
                            json=dict(revision=revision, verdict=verdict, **more))

    def confirmed(self, data, verdict="NG", **params):
        item = self.send(data, **params)
        assert item["verdict"] == "재검"
        done = self.decide(item, verdict)
        assert done.status_code == 200, done.text
        return item

    def original(self, item):
        assert line_originals.drain()
        return self.api.get(f"{self.base}/line-originals/{item['decisionId']}").json()

    def photo(self, item):
        return self.api.get(f"{self.base}/line-decisions/{item['decisionId']}/photo")

    def status(self):
        line_originals.drain()
        line_originals._measured.clear()
        return self.api.get(self.base + "/line-originals").json()

    def queue(self):
        return self.api.get(self.base + "/review?kind=line").json()["items"]

    def field(self, path, **body):
        return self.api.post(f"{self.base}/field/{path}", json=body)

    @property
    def folder(self):
        return line_originals.folder(store.v2_dir(self.project))

    @property
    def passes(self):
        return line_originals.folder(store.v2_dir(self.project), line_originals.PASSES)

    def passed(self, data, name=None):
        return record_pass(self.project, name or sha(data)[:8], data)


@pytest.fixture
def line(team, monkeypatch):  # noqa: F811
    return Line(team, monkeypatch)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def outcome(line, data, name):
    """One line request in each outcome whose bytes arrive, answered by the real route."""
    if name == "score":
        stand_in(line.monkeypatch, lambda _: dict(prediction="NG", confidence=.5, verdict="REVIEW"))
        return line.send(data)
    if name == "held pass":
        return line.send(data)
    if name == "reject":
        stand_in(line.monkeypatch, model_pass)
        return line.send(data, "ng.png")
    if name == "busy":
        assert line_inference._slot.acquire(timeout=5)
        try:
            return line.send(data)
        finally:
            line_inference._slot.release()
    if name == "error":
        def fail(*_, **__):
            raise RuntimeError("stand-in failure")
        line.monkeypatch.setattr(line_inference, "evaluate", fail)
        return line.send(data)
    assert name == "timeout"
    release = threading.Event()
    line.monkeypatch.setattr(line_inference, "evaluate", lambda *_: release.wait(20) and {})
    try:
        return line.send(data, timeoutSeconds=.05)
    finally:
        release.set()
        assert line_inference._slot.acquire(timeout=10)
        line_inference._slot.release()


# ------------------------------------------------------------------ what is kept

@pytest.mark.parametrize("name,verdict,reason", [
    ("score", "재검", None), ("held pass", "재검", None), ("reject", "불합격", None),
    ("busy", "재검", "inference_busy"), ("timeout", "재검", "timeout"), ("error", "재검", "processing_failed")])
def test_every_outcome_sent_to_people_keeps_the_exact_bytes(line, name, verdict, reason):
    data = png(3)
    item = outcome(line, data, name)
    assert item["verdict"] == verdict, item
    assert reason is None or item["reasons"][0] == reason
    assert file_of(line.project, sha(data)).read_bytes() == data
    assert line.original(item) == {"state": "kept", "reason": None, "message": None}
    assert line.photo(item).status_code == 200
    with decision_records.connection(store.v2_dir(line.project)) as db:  # nothing is added to the ledger's size
        assert not db.execute("select 1 from mes.sqlite_master where name='field_images'").fetchone()


@pytest.mark.parametrize("name", ["busy", "timeout", "error"])
def test_a_photo_that_was_never_scored_can_be_seen_but_not_passed(line, name):
    item = outcome(line, png(4), name)
    assert line.photo(item).status_code == 200
    assert line.queue() == []
    for verdict in ("OK", "NG"):
        assert line.decide(item, verdict).status_code == 404
    assert line.field("candidates", decisionId=item["decisionId"], decisionRevision=0).json()["code"] == "line_not_confirmed"


def test_a_file_without_a_hash_is_not_kept(line, monkeypatch):
    monkeypatch.setattr(line_inference.routes, "MAX_FILE_BYTES", 10)
    large = line.send(png(5), partId="a")   # without a part or a request key it is refused, and no record is left
    assert large["verdict"] == "재검" and large["reasons"] == ["too_large"]
    assert line.original(large)["reason"] == "no_hash" and line.original(large)["state"] == "not_kept"
    # A record a person later passed or rejected is still judged by its first answer.
    group = line_originals.group_of
    assert group(dict(source="api", verdict="합격", initialVerdict="재검")) == "review"
    assert group(dict(source="api", verdict="불합격", initialVerdict="합격")) == group(dict(source="api", verdict="합격")) == "passes"
    assert group(dict(source="run", verdict="재검")) is None
    assert group(dict(source="api", verdict="재검", commissioningRun="a" * 16)) is None
    # Should the decision that this pass repeats change, a person has to see the photo.
    assert group(dict(source="api", verdict="합격", carriedDecision={"decision": "OK"})) == "review"


def test_bytes_that_cannot_be_shown_are_not_kept_and_the_record_says_so(line):
    item = line.send(b"not a photo")
    assert item["verdict"] == "재검"
    assert line.original(item)["reason"] == "unreadable"
    assert line.status()["recentNotKept"][0]["reason"] == "unreadable"
    line_originals.keep(line.project, dict(item, photoHash=sha(png(1))), png(2))
    assert line_originals.drain()
    assert line.original(dict(item, photoHash=sha(png(1))))["reason"] in ("unreadable", "hash_mismatch")
    assert not [path for path in line.folder.iterdir() if path.name != line_originals.INDEX]


# ------------------------------------------------------------------ storing is outside the decision

def test_a_failure_to_store_never_changes_delays_or_drops_the_answer(line, monkeypatch):
    """The same requests with a working store, a store that raises, a folder that cannot be made and a disk that
    does not answer: the line receives the same verdict and the same reasons, and the record is there."""
    def answer(item):
        with decision_records.connection(store.v2_dir(line.project)) as db:
            row = db.execute("select body from mes.decisions where id=?", (item["decisionId"],)).fetchone()
        body = json.loads(row[0])
        assert (body["verdict"], body["reasons"]) == (item["verdict"], item["reasons"])
        return item["verdict"], item["reasons"], item.get("score")

    expected = answer(line.send(png(10)))
    assert expected[0] == "재검" and line_originals.drain()

    with monkeypatch.context() as broken:
        def full(*_):
            raise OSError(28, "No space left on device")
        broken.setattr(line_originals, "_write", full)
        failed = line.send(png(11))
        assert answer(failed) == expected
        assert line.status()["recentNotKept"] == [
            {"reason": "write_failed", "message": line_originals.REASONS["write_failed"], "count": 1}]
    assert line.original(failed) == {"state": "not_kept", "reason": "write_failed",
                                     "message": line_originals.REASONS["write_failed"]}

    with monkeypatch.context() as broken:
        def no_index(*_, **__):
            raise sqlite3.OperationalError("unable to open database file")
        broken.setattr(line_originals, "_store", no_index)
        lost = line.send(png(12))
        assert answer(lost) == expected and line_originals.drain()
    assert line.original(lost)["reason"] == "write_failed"
    counted = line.status()  # also what could not be written to the index is counted, with what should be there
    assert counted["recentWanted"] == 3 and counted["recentNotKept"][0]["count"] == 2

    with monkeypatch.context() as broken:
        def refuse(*_):
            raise RuntimeError("cannot start a thread")
        broken.setattr(line_originals._writer, "put", refuse)
        dropped = line.send(png(13))
        assert answer(dropped) == expected
    assert line.original(dropped)["reason"] == "no_record"

    release = threading.Event()
    with monkeypatch.context() as slow:
        real = line_originals._write
        slow.setattr(line_originals, "_write", lambda *args: (release.wait(30), real(*args)))
        try:
            before = time.monotonic()
            waiting = line.send(png(14))
            assert answer(waiting) == expected and time.monotonic() - before < 10
            assert not (line.folder / sha(png(14))).exists()
            # The person who opens the review now already sees the photo, and can decide on it.
            assert line.photo(waiting).status_code == 200
            assert next(r for r in line.queue() if r["id"] == "line/" + waiting["decisionId"]).get("photoAvailable") is not False
        finally:
            release.set()
        assert line_originals.drain()
    assert (line.folder / sha(png(14))).read_bytes() == png(14)

    # Every one of them is in the ledger. The three without a photo are decided on the part, and a pass without
    # that statement is refused.
    listed = {row["id"].removeprefix("line/"): row for row in line.queue()}
    for item in (failed, lost, dropped):
        row = listed[item["decisionId"]]
        assert row["photoAvailable"] is False and "originalUrl" not in row
        assert row["originalNote"] == line.original(item)["message"]
        refused = line.decide(item, "OK")
        assert refused.status_code == 422 and refused.json()["code"] == "part_check_required"


def test_photos_that_pile_up_in_memory_are_refused_not_awaited(line, monkeypatch):
    release = threading.Event()
    real = line_originals._store
    monkeypatch.setattr(line_originals, "_store", lambda *args: (release.wait(30), real(*args)))
    monkeypatch.setattr(line_originals, "PENDING_BYTES", len(png(20)) + 5)
    try:
        first, second = line.send(png(20)), line.send(png(21))
    finally:
        release.set()
    assert line_originals.drain()
    assert first["verdict"] == second["verdict"] == "재검"
    assert line.original(first)["state"] == "kept" and line.original(second)["reason"] == "writer_busy"
    assert line_originals._writer.bytes == 0 and not line_originals._writer.waiting


def test_a_broken_index_does_not_close_the_review_queue(line):
    item = line.send(png(22))
    lose(line.project, sha(png(22)))
    (line.folder / line_originals.INDEX).write_bytes(b"not a database" * 100)
    row, = line.queue()
    assert row["photoAvailable"] is False and row["originalNote"] == line_originals.REASONS["unknown"]
    assert line.original(item)["reason"] == "unknown"
    assert line.send(png(23))["verdict"] == "재검"


def test_a_damaged_file_is_replaced_when_the_photo_arrives_again(line):
    first = line.send(png(24))
    damage(line.project, sha(png(24)))
    assert line.photo(first).status_code == 409
    again = line.send(png(24))
    assert file_of(line.project, sha(png(24))).read_bytes() == png(24)
    assert line.photo(first).status_code == line.photo(again).status_code == 200


# ------------------------------------------------------------------ space and age

def test_confirmed_photos_go_first_and_a_waiting_photo_never_goes(line, monkeypatch):
    size = len(png(30))
    decided = [line.confirmed(png(30)), line.confirmed(png(31), "OK")]
    waiting = line.send(png(32))
    busy = outcome(line, png(33), "busy")
    stand_in(monkeypatch, model_pass)
    reject = line.send(png(34), "ng.png")
    stand_in(monkeypatch, held_pass)
    assert line_originals.drain()
    line_originals._blocked.clear()
    sizes = [len(png(n)) for n in range(30, 40)]
    assert max(sizes) - min(sizes) < size // 4  # the limits below count in photos
    monkeypatch.setattr(line_originals, "limit_bytes", lambda *_, **__: int(size * 5.5))

    def states():
        return [line.original(item)["state"] for item in (*decided, reject, busy, waiting)]

    assert states() == ["kept"] * 5
    more = [line.send(png(35))]
    assert states() == ["removed", "kept", "kept", "kept", "kept"]
    assert line.original(decided[0]) == {"state": "removed", "reason": "space", "message": line_originals.REASONS["space"]}
    more.append(line.send(png(36)))
    assert states() == ["removed", "removed", "kept", "kept", "kept"]
    more.append(line.send(png(37)))
    assert states() == ["removed", "removed", "removed", "kept", "kept"]
    more.append(line.send(png(38)))
    assert states() == ["removed", "removed", "removed", "removed", "kept"]
    # Only photos that wait for a person are left. The next one is answered as always and says why it was not kept.
    refused = line.send(png(39))
    assert refused["verdict"] == "재검" and line.original(refused)["reason"] == "limit_reached"
    assert all(line.original(item)["state"] == "kept" for item in (waiting, *more))
    status = line.status()
    assert status["level"] == "full" and status["waitingPhotos"] == status["photos"] == 5
    assert status["recentWanted"] == 10 and status["recentRemovedForSpace"] == 4
    assert status["recentNotKept"] == [dict(reason="limit_reached", message=line_originals.REASONS["limit_reached"], count=1)]
    line_originals.sweep(line.project)
    assert line.original(waiting)["state"] == "kept"
    # A person decides one: there is room again as soon as the store looks.
    assert line.decide(waiting, "NG").status_code == 200
    line_originals._blocked.clear()
    assert line.original(line.send(png(39)))["state"] == "kept"
    assert line.original(waiting)["state"] == "removed"


def test_a_disk_without_room_stops_the_store_before_the_product_stops(line, monkeypatch):
    monkeypatch.setattr(lifecycle, "capacity", lambda *_: (1000 * GIB, 9 * GIB, 5 * GIB))
    item = line.send(png(40))
    assert item["verdict"] == "재검" and line.original(item)["reason"] == "disk_low"
    assert line.status()["level"] == "disk_low"
    assert line.decide(item, "NG").status_code == 200  # deciding needs far less room than the store leaves


def test_the_retention_period_spares_photos_that_wait(line, monkeypatch):
    done, waiting = line.confirmed(png(41)), line.send(png(42))
    assert line_originals.drain()
    assert line_originals.sweep(line.project, time.time() + 29 * DAY) == 0
    assert line_originals.sweep(line.project, time.time() + 31 * DAY) == 1
    assert line.original(done)["reason"] == "expired" and line.original(waiting)["state"] == "kept"
    assert line.photo(done).status_code == 404 and line.photo(waiting).status_code == 200
    # The same photo sent again is kept again, and then both records have it.
    again = line.send(png(41))
    assert line.original(again)["state"] == line.original(done)["state"] == "kept"


def test_one_file_that_two_records_share_is_as_protected_as_the_waiting_one(line):
    data = png(43)
    line.confirmed(data, partId="A")
    second = line.send(data, partId="B")
    if second["verdict"] != "재검":
        pytest.fail(f"the second part was answered {second['verdict']}")
    assert line_originals.drain()
    assert line_originals.sweep(line.project, time.time() + 400 * DAY) == 0
    assert line.photo(second).status_code == 200


def test_warning_levels_and_defaults(line, monkeypatch):
    status = line.status()
    assert status["settings"] == DEFAULTS
    assert status["limitBytes"] == 50 * GIB and status["passes"]["limitBytes"] == int(37.5 * GIB)
    monkeypatch.setattr(lifecycle, "capacity", lambda *_: (40_000 * GIB, 30_000 * GIB, 5 * GIB))
    assert line.status()["limitBytes"] == 200 * GIB
    assert status["photos"] == status["recentWanted"] == 0 and status["level"] == "ok" and status["oldestAt"] is None
    first = line.confirmed(png(44))
    line.confirmed(png(45))
    size = len(png(44))
    monkeypatch.setattr(line_originals, "limit_bytes", lambda *_, **__: int(size * 2.3))
    assert line.status()["level"] == "near"       # full of photos that may go
    assert line.status()["daysToLimit"] is None
    with line_originals._index(store.v2_dir(line.project)) as db:
        db.execute("update uses set at=at-? where id=?", (DAY, first["decisionId"]))
    assert line.status()["daysToLimit"] == 0
    assert line.decide(first, None, 1).status_code == 200
    waiting = line.send(png(46))
    assert line.original(waiting)["state"] == "kept"
    monkeypatch.setattr(line_originals, "limit_bytes", lambda *_, **__: int(size * 2.4))
    assert line.status()["level"] == "full"       # photos that wait leave no room for one more
    monkeypatch.setattr(line_originals, "NEAR", .5)
    monkeypatch.setattr(line_originals, "limit_bytes", lambda *_, **__: int(size * 3.5))
    assert line.status()["level"] == "filling"

    def locked(*_):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(line_originals, "_records", locked)
    unknown = line.status()
    assert unknown["waitingPhotos"] is None and unknown["waitingBytes"] is None  # not measured is not zero
    assert unknown["level"] != "ok"


DEFAULTS = {"days": 30, "gigabytes": None, "passes": True, "passDays": 7, "passGigabytes": None}


def test_only_an_administrator_changes_what_is_kept(line, team):  # noqa: F811
    api = line.api
    path = line.base + "/line-originals/settings"
    changed = dict(DEFAULTS, days=7, gigabytes=1, passDays=3)
    saved = api.put(path, json=dict(changed, expected=DEFAULTS))
    assert saved.status_code == 200 and saved.json() == changed
    stale = api.put(path, json=dict(changed, days=9, expected=DEFAULTS))
    assert stale.status_code == 409 and stale.json()["code"] == "retention_changed"
    assert api.put(path, json={"days": 0, "gigabytes": 1}).status_code == 422
    assert api.put(path, json={"days": 7, "gigabytes": 0}).status_code == 422
    status = line.status()
    assert status["settings"] == changed and status["limitBytes"] == GIB
    assert status["passes"]["limitBytes"] == GIB * 3 // 4
    entry = store.read_state(line.project)["artifactAudit"][-1]
    assert entry["action"] == "set_line_originals" and entry["days"] == 7 and entry["gigabytes"] == 1

    # Someone who works in the project reads the state and may not change it.
    app, _ = team
    with store.transaction(line.project) as state:
        state["teamDefaultRole"] = "team"
    member = TestClient(app, base_url=ORIGIN)
    member.headers.update(login(member, "member"))
    assert member.get(line.base + "/line-originals").status_code == 200
    assert member.put(path, json={"days": 1, "gigabytes": 1}).status_code == 403
    assert line.status()["settings"]["days"] == 7


def test_the_folder_is_counted_on_the_storage_screen(line):
    before = line.api.get(line.base + "/disk-usage").json()
    line.send(png(47))
    assert line_originals.drain()
    one = line.api.get(line.base + "/disk-usage").json()["bytes"]["linePhotos"]
    assert one >= len(png(47)) and before["bytes"]["linePhotos"] == 0
    line.passed(png(48))
    assert line_originals.drain()
    assert line.api.get(line.base + "/disk-usage").json()["bytes"]["linePhotos"] >= one + len(png(48))


def test_kept_photos_are_in_the_backup_and_leave_with_the_project(tmp_path):
    from pathlib import Path

    from backend import team_restore
    from backend.main import create_app
    from backend.tests.test_api_v2 import create
    from backend.tests.test_crosscheck_verdict import project_of

    root = tmp_path / "source"
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api)
        project = project_of(app, pid)
        item = dict(decisionId="a", source="api", project=pid, time="2026-12-10T00:00:00+00:00", modelId="m",
                    modelVersion=None, policyVersion=None, name="part.png", photoHash=sha(png(49)), overrideHistory=[],
                    policy={}, regions=[], reasons=["low_confidence"], verdict="재검", fieldScoreValid=True,
                    modelVerdict="REVIEW")
        record(project, item, png(49))
        path = file_of(project, sha(png(49)))
    archive, target = tmp_path / "backup.tar.gz", tmp_path / "restored"
    team_restore.migrate(root, str(root))
    team_restore.backup(root, archive)
    team_restore.restore(target, archive)
    restored = target / path.relative_to(root)
    assert restored.read_bytes() == png(49)
    # The restored installation reads it, and removing the project removes the photo.
    assert line_originals.state_of(restored.parent.parent, item).state == "kept"
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        assert path.exists()
        removed = api.delete(f"/api/v2/projects/{pid}")
        assert removed.is_success, removed.text
    assert not path.exists() and not list(Path(root / "projects").glob(f"*-{pid}/v2/line-originals/*"))


def test_photos_kept_by_an_earlier_version_stay_readable(line):
    item = line.send(png(48))
    digest = sha(png(48))
    lose(line.project, digest)
    assert line.photo(item).status_code == 404 and line.original(item)["reason"] == "missing"
    with decision_records.connection(store.v2_dir(line.project)) as db:
        db.execute("create table mes.field_images(digest text primary key, data blob not null)")
        db.execute("insert into mes.field_images values(?,?)", (digest, png(48)))
    assert line.photo(item).status_code == 200 and line.original(item)["state"] == "kept"
    assert line.queue()[0].get("photoAvailable") is not False
    assert line.decide(item, "NG").status_code == 200
    assert line.field("candidates", decisionId=item["decisionId"], decisionRevision=1).status_code == 200


# ------------------------------------------------------------------ photos of passed parts

def test_a_passed_photo_can_be_looked_back_at_for_its_own_period(line):
    item = line.passed(png(80))
    assert item["verdict"] == "합격"
    assert line_originals.drain() and (line.passes / sha(png(80))).read_bytes() == png(80)
    assert not (line.folder / sha(png(80))).exists()
    assert line.original(item)["state"] == "kept" and line.photo(item).status_code == 200
    assert line.queue() == []  # nothing for anybody to do
    status = line.status()
    assert status["passes"]["photos"] == status["passes"]["recentWanted"] == 1 and status["passes"]["recentNotKept"] == []
    assert status["photos"] == status["recentWanted"] == 0 and status["level"] == "ok"
    refused = line.field("candidates", decisionId=item["decisionId"], decisionRevision=0)
    assert refused.status_code == 409 and refused.json()["code"] == "line_not_confirmed"
    assert line.api.get(line.base + "/field/line-photos").json()["items"] == []
    review = line.send(png(81))
    assert line_originals.sweep(line.project, time.time() + 6 * DAY) == 0
    assert line_originals.sweep(line.project, time.time() + 8 * DAY) == 1
    assert line.original(item)["state"] == "hash_only" and line.photo(item).status_code == 404
    assert line.original(review)["state"] == "kept"
    with line_originals._index(store.v2_dir(line.project)) as db:  # the index does not grow with every part for ever
        assert db.execute("select count(*) from uses where class='passes'").fetchone()[0] == 0


def test_a_failure_to_store_a_pass_leaves_the_pass_and_is_counted(line, monkeypatch):
    def full(*_):
        raise OSError(28, "No space left on device")
    expected = line.passed(png(82))
    assert line_originals.drain()
    with monkeypatch.context() as broken:
        broken.setattr(line_originals, "_write", full)
        failed = line.passed(png(83))
        assert line_originals.drain()
    assert (failed["verdict"], failed["reasons"]) == (expected["verdict"], expected["reasons"]) == ("합격", ["OK"])
    with decision_records.connection(store.v2_dir(line.project)) as db:
        assert json.loads(db.execute("select body from mes.decisions where id=?",
                                     (failed["decisionId"],)).fetchone()[0])["verdict"] == "합격"
    assert line.original(failed)["reason"] == "write_failed"
    passes = line.status()["passes"]
    assert passes["recentWanted"] == 2 and passes["recentNotKept"][0]["count"] == 1


def test_passes_go_before_any_confirmed_photo_and_never_push_one_out(line, monkeypatch):
    size = len(png(84))
    room = [4.4]
    monkeypatch.setattr(line_originals, "limit_bytes", lambda *_, **__: int(size * room[0]))
    monkeypatch.setattr(line_originals, "pass_limit", lambda chosen, limit: int(size * 2.4))
    confirmed, waiting = line.confirmed(png(84)), line.send(png(85))
    passes = [line.passed(png(86 + n)) for n in range(3)]
    states = lambda items: [line.original(item)["state"] for item in items]  # noqa: E731
    assert states(passes) == ["removed", "kept", "kept"]            # their own share, oldest first
    assert states([confirmed, waiting]) == ["kept", "kept"]
    more = [line.send(png(89))]
    assert states(passes) == ["removed", "removed", "kept"]          # a photo for people takes the place of a pass
    more.append(line.send(png(90)))
    assert states(passes) == ["removed"] * 3 and states([confirmed, waiting, *more]) == ["kept"] * 4
    refused = line.passed(png(91))                                   # and a pass takes nobody's place
    assert line.original(refused)["reason"] == "limit_reached" and refused["verdict"] == "합격"
    assert states([confirmed, waiting, *more]) == ["kept"] * 4
    status = line.status()
    assert status["passes"]["recentRemovedForSpace"] == 3 and status["passes"]["recentNotKept"][0]["count"] == 1
    assert status["recentNotKept"] == [] and status["recentRemovedForSpace"] == 0


def test_passes_leave_a_fifth_of_the_disk_free(line, monkeypatch):
    first = line.passed(png(92))
    assert line_originals.drain()
    monkeypatch.setattr(lifecycle, "capacity", lambda *_: (1000 * GIB, 199 * GIB, 5 * GIB))
    late = line.passed(png(93))
    review = line.send(png(94))
    assert line.original(late)["reason"] == "disk_low" and line.original(review)["state"] == "kept"
    assert line_originals.sweep(line.project) == 1
    assert line.original(first)["reason"] == "space" and line.original(review)["state"] == "kept"


def test_a_project_can_switch_passes_off(line):
    item, review = line.passed(png(95)), line.send(png(96))
    path = line.base + "/line-originals/settings"
    assert line_originals.drain()
    assert line.api.put(path, json=dict(DEFAULTS, passes=False, expected=DEFAULTS)).status_code == 200
    after = line.passed(png(97))
    assert after["verdict"] == "합격" and line.original(after)["state"] == "hash_only"
    assert line_originals.sweep(line.project) == 1
    assert line.original(item)["state"] == "hash_only" and not list(line.passes.iterdir())
    assert line.original(review)["state"] == "kept"
    status = line.status()
    assert status["passes"]["limitBytes"] == status["passes"]["photos"] == 0


def test_a_pass_that_people_need_again_moves_to_the_photos_that_are_protected(line):
    rejected, same = line.passed(png(98), "found-miss"), line.passed(png(99), "same-photo")
    assert line_originals.drain()
    with decision_records.connection(store.v2_dir(line.project)) as db:  # a person found the part defective
        body = dict(rejected, verdict="불합격", initialVerdict="합격", humanVerdict="NG")
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(body), rejected["decisionId"]))
    again = line.send(png(99))
    assert again["verdict"] == "재검" and line_originals.drain()
    assert (line.folder / sha(png(99))).exists() and not (line.passes / sha(png(99))).exists()
    assert line_originals.sweep(line.project, time.time() + 8 * DAY) == 0
    assert (line.folder / sha(png(98))).read_bytes() == png(98)
    assert all(line.original(item)["state"] == "kept" for item in (rejected, same, again))


def test_passes_are_not_in_the_backup_and_the_restored_record_says_so(tmp_path):
    from backend import team_restore
    from backend.main import create_app
    from backend.tests.test_api_v2 import create
    from backend.tests.test_crosscheck_verdict import project_of

    root = tmp_path / "source"
    app = create_app(project_dir=str(root / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        project = project_of(app, create(api))
        item = record_pass(project, "a", png(100))
        path = file_of(project, sha(png(100)))
        assert path.parent.name == "line-passes" and path.exists()
    archive, target = tmp_path / "backup.tar.gz", tmp_path / "restored"
    team_restore.migrate(root, str(root))
    team_restore.backup(root, archive)
    team_restore.restore(target, archive)
    assert path.exists() and not (target / path.relative_to(root)).exists()
    restored = target / path.parent.parent.relative_to(root)
    assert line_originals.state_of(restored, item).reason == "missing_pass"


# ------------------------------------------------------------------ retraining and frozen evaluation

def test_a_confirmed_line_photo_becomes_a_candidate_like_a_folder_photo(line):
    data = png(50)
    item = line.confirmed(data, "NG")
    listed, = line.api.get(line.base + "/field/line-photos").json()["items"]
    assert listed["decision"]["decisionId"] == item["decisionId"] and listed["originalAvailable"] is True
    sent = line.field("candidates", decisionId=item["decisionId"], decisionRevision=1)
    assert sent.status_code == 200, sent.text
    event, = sent.json()["provenance"]
    assert event["decisionId"] == item["decisionId"] and event["reviewer"] == "admin" and event["decision"] == "NG"
    photo = store.read_state(line.project)["photos"][sent.json()["photoId"]]
    assert photo["sha256"] == sha(data)
    # Nothing enters training by itself: the answer is a proposal until a person confirms the label.
    assert photo["label"] is None and photo["pendingLabel"] == "NG" and sent.json()["pendingReview"] is True
    listed, = line.api.get(line.base + "/field/line-photos").json()["items"]
    assert listed["decision"]["reservedTraining"] is True
    frozen = line.field("holdout", decisionIds=[item["decisionId"]], decisionRevisions={item["decisionId"]: 1})
    assert frozen.status_code == 409 and "이미 프로젝트" in frozen.json()["message"]


def test_a_confirmed_line_photo_can_be_frozen_for_evaluation_and_then_never_trained(line):
    items = {verdict: line.confirmed(png(number), verdict, partId=f"part-{number}")
             for number, verdict in ((51, "OK"), (52, "NG"))}
    ids = [item["decisionId"] for item in items.values()]
    frozen = line.field("holdout", decisionIds=ids, decisionRevisions=dict.fromkeys(ids, 1))
    assert frozen.status_code == 200 and frozen.json() == {"count": 2}, frozen.text
    summary = line.api.get(line.base + "/field").json()["holdout"]
    assert summary["byDecision"] == {"OK": 1, "NG": 1} and summary["unavailable"] == 0
    assert line.api.get(f"{line.base}/field/holdout/{ids[1]}/image").status_code == 200
    refused = line.field("candidates", decisionId=ids[0], decisionRevision=1)
    assert refused.status_code == 409 and refused.json()["code"] == "reserved_holdout"
    # The frozen photo is its own copy: removing the kept line photo does not take it away.
    lose(line.project, sha(png(52)))
    assert line.api.get(line.base + "/field").json()["holdout"]["unavailable"] == 0


@pytest.mark.parametrize("path", ["candidates", "holdout"])
def test_line_photos_that_do_not_qualify_are_refused(line, path):
    def send(item, revision=None):
        did = item["decisionId"]
        return (line.field(path, decisionId=did, decisionRevision=revision) if path == "candidates"
                else line.field(path, decisionIds=[did], decisionRevisions=None if revision is None else {did: revision}))

    def refused(answer, code):
        assert answer.status_code == 409 and answer.json()["code"] == code, answer.text
        assert not store.read_state(line.project)["photos"] and not store.read_state(line.project).get("fieldHoldout")
        return answer.json()["message"]

    undecided = line.send(png(60))
    refused(send(undecided, 0), "line_not_confirmed")
    taken_back = line.confirmed(png(61), "OK")
    assert line.decide(taken_back, None, 1).status_code == 200
    refused(send(taken_back, 2), "line_not_confirmed")
    changed = line.confirmed(png(62), "OK")
    assert line.decide(changed, None, 1).status_code == 200 and line.decide(changed, "NG", 2).status_code == 200
    refused(send(changed, 1), "revision_conflict")
    refused(send(changed), "revision_required")
    gone = line.confirmed(png(63), "NG")
    lose(line.project, sha(png(63)))
    assert line_originals.REASONS["missing"] in refused(send(gone, 1), "original_unavailable")
    other = line.confirmed(png(64), "NG")
    damage(line.project, sha(png(64)), png(65))
    refused(send(other, 1), "original_unavailable")
    items = line.api.get(line.base + "/field/line-photos").json()["items"]
    listed = {row["decision"]["decisionId"]: row for row in items}
    assert undecided["decisionId"] not in listed and taken_back["decisionId"] not in listed
    assert listed[gone["decisionId"]]["originalAvailable"] is False
    assert listed[gone["decisionId"]]["originalReason"] == line_originals.REASONS["missing"]


def test_a_photo_waiting_for_the_second_person_does_not_qualify(line):
    item = line.confirmed(png(66), "OK")
    with decision_records.connection(store.v2_dir(line.project)) as db:
        body = json.loads(db.execute("select body from mes.decisions where id=?", (item["decisionId"],)).fetchone()[0])
        body.update(verdict="재검", lineSecondCheck={"state": "pending"})
        db.execute("update mes.decisions set body=? where id=?", (json.dumps(body), item["decisionId"]))
    refused = line.field("candidates", decisionId=item["decisionId"], decisionRevision=1)
    assert refused.status_code == 409 and refused.json()["code"] == "line_not_confirmed"
    assert line.api.get(line.base + "/field/line-photos").json()["items"] == []


def test_a_frozen_line_photo_whose_verdict_waits_again_is_no_truth(line):
    """Its reject was frozen; then the person passes it while the two-person check is on. Turning the check off again
    does not make one person's word a truth: the record itself still waits."""
    item = line.confirmed(png(67), "NG", partId="frozen")
    did = item["decisionId"]
    assert line.field("holdout", decisionIds=[did], decisionRevisions={did: 1}).status_code == 200
    holdout = lambda: field_learning.holdout_summary(line.project, store.read_state(line.project))  # noqa: E731
    assert holdout()["byDecision"] == {"NG": 1} and holdout()["unverified"] == 0
    for percent in (100, 0):
        with store.transaction(line.project) as state:
            state.update(secondCheckPercent=percent)
        if percent:
            assert line.decide(item, "OK", 1).status_code == 200
        assert holdout()["byDecision"] == {} and holdout()["unverified"] == 1


def test_confirmed_line_photos_are_paged_latest_decision_first(line):
    items = [line.confirmed(png(70 + n)) for n in range(5)]
    path, seen, after = line.base + "/field/line-photos", [], ""
    while True:
        page = line.api.get(path, params={"limit": 2, "after": after}).json()
        seen += [row["decision"]["decisionId"] for row in page["items"]]
        if not (after := page["nextCursor"]):
            break
    assert seen == [item["decisionId"] for item in reversed(items)]
    assert line.api.get(path, params={"after": "unknown"}).status_code == 422


def test_line_page_checks_the_histories_of_one_page_and_its_cursor(line, monkeypatch):
    from backend.api.v2 import history_entries

    ids = [line.confirmed(png(90 + n), "OK")["decisionId"] for n in range(5)]
    seen = []
    original = history_entries._unsupported

    def checked(raw):
        seen.append(json.loads(raw)["decisionId"])
        return original(raw)

    monkeypatch.setattr(history_entries, "_unsupported", checked)
    page = line.api.get(line.base + "/field/line-photos", params={"limit": 1}).raise_for_status().json()
    assert page["nextCursor"] == ids[-1]
    assert set(seen) == set(ids[-2:])


def test_days_to_line_limit_counts_arrivals_even_after_removal(tmp_path):
    now = 3 * DAY
    estimate = line_originals._days_to_limit
    assert estimate(None, 600, now) is None
    with line_originals._index(tmp_path, create=True) as db:
        assert estimate(db, 600, now) is None

        def photo(key, size, at, group, state="kept"):
            db.execute("insert into photos values(?,?,?,?,?,?)", (key, size, at, state, now, group))
            line_originals._note(db, key, key, at, None, group)

        photo("review", 100, now - 3600, line_originals.REVIEW)
        assert estimate(db, 600, now) is None
        photo("older", 999, now - DAY - 1, line_originals.REVIEW)
        assert estimate(db, 600, now) == 6
        photo("removed", 200, now - 60, line_originals.PASSES, "space")
        line_originals._note(db, "refusal", "older", now, "limit_reached", line_originals.REVIEW)
        assert estimate(db, 600, now) == 2
        assert estimate(db, 900, now) == 3
        assert estimate(db, 300, now) == 1
        assert estimate(db, 299, now) == 0
        assert estimate(db, -1, now) == 0
        assert estimate(db, 600, now + DAY) is None
