"""Every completed publication leaves one record. The product keeps a published photo from the moment a scan first sees it
and inspects it even when another photo takes its name. One it could not keep is recorded as not inspected: re-check,
never a pass, and closed by a person as handled, which is no verdict."""
import csv
import errno
import hashlib
import io
import json
import os
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from backend.api.v2 import watch
from backend.tests.photo_shown import look

MODES = ["rename", "marker"]


def picture(level):
    out = io.BytesIO()
    Image.new("RGB", (40, 30), (level, 20, 30)).save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def inbox(tmp_path, monkeypatch):
    """One watched folder scanned by hand at chosen times, ``quietSeconds`` = 5."""
    folder, root = tmp_path / "input", tmp_path / "run"
    folder.mkdir()
    root.mkdir()
    db = sqlite3.connect(tmp_path / "run.sqlite")
    db.row_factory = sqlite3.Row
    watch.initialize(db)
    db.execute("create table photos(id integer primary key,name text,result text)")
    db.commit()
    now = [1000.]
    monkeypatch.setattr(watch.time, "time", lambda: now[0])
    monkeypatch.setattr(watch, "monotonic", lambda: now[0])   # both clocks stand still between two looks
    steps = [0]

    def publish(mode, level, name="part.png", in_place=False):
        """As a camera does: a finished file is renamed, or written and then marked."""
        steps[0] += 1
        path = folder / name
        if in_place:
            path.write_bytes(picture(level))
        else:
            (folder / "part.tmp").write_bytes(picture(level))
            os.replace(folder / "part.tmp", path)
        stamp = 10 ** 18 + steps[0] * 10 ** 9
        os.utime(path, ns=(stamp, stamp))
        if mode == "marker":
            mark(name)

    def mark(name="part.png"):
        marker = folder / (name + ".ready")
        marker.touch()
        stamp = (folder / name).stat().st_mtime_ns
        os.utime(marker, ns=(stamp, stamp))

    def scan(mode, at, **kwargs):
        now[0] = at
        options = watch.Watch(folder="camera", publication=mode).model_dump()
        watch.scan(root, db, folder, options, {".png"}, 10 ** 6, **kwargs)

    def photos():
        return [(row["name"], json.loads(row["result"]) if row["result"] else None)
                for row in db.execute("select * from photos order by id")]

    yield SimpleNamespace(folder=folder, root=root, db=db, publish=publish, mark=mark, scan=scan, photos=photos)
    db.close()


@pytest.fixture
def unsecured(monkeypatch):
    """The product cannot keep a copy, as with a full disk."""
    monkeypatch.setattr(watch, "secure", lambda *args, **kwargs: (None, None, None, "no_space"))


KINDS = pytest.mark.parametrize("mode,in_place", [("rename", False), ("marker", False), ("marker", True)],
                                ids=["rename", "marker", "marker on the same file"])


def received(inbox):
    return [row[0] for row in inbox.db.execute("select receivedAt from snapshots order by pid")]


def spooled(inbox):
    folder = inbox.root / ".spool"
    return sorted(folder.iterdir()) if folder.is_dir() else []


@pytest.mark.parametrize("linkable", [True, False], ids=["link", "copy"])
@pytest.mark.parametrize("publications", [2, 3])
@KINDS
def test_every_publication_within_the_quiet_time_is_inspected(inbox, monkeypatch, mode, in_place, publications, linkable):
    if not linkable:  # another file system
        def refuse(*args, **kwargs):
            raise OSError(18, "Invalid cross-device link")
        monkeypatch.setattr(os, "link", refuse)
    for index in range(publications):
        inbox.publish(mode, 10 + index, in_place=in_place)
        inbox.scan(mode, 1000 + index)
        inbox.scan(mode, 1000.5 + index)
        if index == 0:
            kept, = spooled(inbox)
            # A marked file can be written again in place. A link would share those bytes.
            linked = mode == "rename" and linkable
            assert kept.samefile(inbox.folder / "part.png") is linked and kept.read_bytes() == picture(10)
    last = 1000 + publications - 1
    inbox.scan(mode, last + 4.9)
    assert len(inbox.photos()) == publications - 1  # the last one is still waiting out its own quiet time
    inbox.scan(mode, last + 5.1)
    inbox.scan(mode, last + 20)
    assert inbox.photos() == [("part.png", None)] * publications
    assert [(inbox.root / str(pid + 1)).read_bytes() for pid in range(publications)] == [
        picture(10 + index) for index in range(publications)]
    assert received(inbox) == [1000. + index for index in range(publications)]
    assert watch.replaced_photos(inbox.db)["count"] == 0 and watch.duplicate_frames(inbox.db)["skipped"] == 0
    assert spooled(inbox) == []


@KINDS
def test_a_publication_that_cannot_be_kept_is_recorded_with_time_and_cause(inbox, unsecured, mode, in_place):
    for index in range(3):
        inbox.publish(mode, 10 + index, in_place=in_place)
        inbox.scan(mode, 1000 + index)
    inbox.scan(mode, 1007.1)
    rows = inbox.photos()
    assert [name for name, _ in rows] == ["part.png"] * 3
    for index, (_, result) in enumerate(rows[:2]):
        assert result == dict(verdict="REVIEW", reason="replaced_before_inspection",
                              processingError="replaced_before_inspection",
                              receivedAt=1000. + index, replacedAt=1001. + index)
        assert not (inbox.root / str(index + 1)).exists()
    assert rows[2][1] is None and (inbox.root / "3").read_bytes() == picture(12)
    facts = watch.replaced_photos(inbox.db)
    assert facts["count"] == 2
    assert facts["recent"][0] == dict(name="part.png", receivedAt="1970-01-01T00:16:41+00:00",
                                      replacedAt="1970-01-01T00:16:42+00:00", removed=False, cause="no_space")


def test_a_photo_overwritten_after_its_marker_is_recorded_once_while_the_next_is_written(inbox):
    inbox.publish("marker", 10)
    inbox.scan("marker", 1000)
    for step in range(3):  # the marker is older than the file until the next photo is complete
        inbox.publish("settled", 50 + step, in_place=True)
        inbox.scan("marker", 1001 + step)
    assert len(inbox.photos()) == 1 and watch.waiting_for_marker(inbox.db) == 1
    inbox.mark()
    inbox.scan("marker", 1004)
    inbox.scan("marker", 1009.1)
    assert [result for _, result in inbox.photos()] == [None, None]
    assert [(inbox.root / pid).read_bytes() for pid in "12"] == [picture(10), picture(52)]


def test_a_marker_taken_back_changes_nothing_for_a_secured_photo_and_loses_nothing(inbox):
    inbox.publish("marker", 10)
    inbox.scan("marker", 1000.)
    (inbox.folder / "part.png.ready").unlink()
    inbox.scan("marker", 1006.)
    # Ruling on Z5 of 2026-12-30: the photo was secured, so it is judged, and it is not one that waits for its marker.
    assert inbox.photos() == [("part.png", None)] and watch.waiting_for_marker(inbox.db) == 0
    inbox.mark()
    inbox.scan("marker", 1007.)
    inbox.scan("marker", 1013.)
    assert inbox.photos() == [("part.png", None)] and received(inbox) == [1000.]
    # Taking the marker away is also how a camera begins the next photo of this name: the marked one is still inspected.
    inbox.publish("marker", 20)
    inbox.scan("marker", 1014.)
    (inbox.folder / "part.png.ready").unlink()
    inbox.scan("marker", 1015.)
    (inbox.folder / "part.png").write_bytes(picture(30))
    inbox.scan("marker", 1016.)
    assert inbox.photos() == [("part.png", None)] * 2 and received(inbox) == [1000., 1014.]
    assert (inbox.root / "2").read_bytes() == picture(20) and watch.waiting_for_marker(inbox.db) == 1
    assert watch.replaced_photos(inbox.db)["count"] == 0


@pytest.mark.parametrize("mode", MODES)
def test_a_photo_that_left_the_folder_is_inspected(inbox, mode):
    """A camera program may delete the old file first, and a scan can fall in between."""
    inbox.publish(mode, 10)
    inbox.scan(mode, 1000)
    (inbox.folder / "part.png").unlink()
    inbox.scan(mode, 1001)
    assert inbox.photos() == []
    inbox.publish(mode, 11)
    inbox.scan(mode, 1002)
    assert len(inbox.photos()) == 1  # its name is taken: nothing more will be written to it
    (inbox.folder / "part.png").unlink()
    inbox.scan(mode, 1003)
    inbox.scan(mode, 1007.1)
    assert [result for _, result in inbox.photos()] == [None, None] and received(inbox) == [1000., 1002.]


@pytest.mark.parametrize("mode", MODES)
def test_a_photo_that_left_and_was_not_kept_is_recorded_as_removed(inbox, unsecured, mode):
    inbox.publish(mode, 10)
    inbox.scan(mode, 1000)
    (inbox.folder / "part.png").unlink()
    inbox.scan(mode, 1001)
    (_, result), = inbox.photos()
    assert (result["reason"], result["receivedAt"], result["replacedAt"]) == ("removed_before_inspection", 1000., 1001.)
    assert watch.replaced_photos(inbox.db)["recent"][0]["removed"] is True
    inbox.publish(mode, 11)
    inbox.scan(mode, 1002)
    inbox.scan(mode, 1007.1)
    assert [bool(result) for _, result in inbox.photos()] == [True, False]


def test_one_photo_is_never_taken_for_two(inbox):
    # Attributes change, a marker is taken back and set again: the same photo.
    inbox.publish("marker", 10)
    inbox.scan("marker", 1000)
    os.chmod(inbox.folder / "part.png", 0o640)
    inbox.scan("marker", 1001)
    (inbox.folder / "part.png.ready").unlink()
    inbox.scan("marker", 1002)
    inbox.mark()
    inbox.scan("marker", 1003)
    inbox.scan("marker", 1008.1)
    # Already inspected, then replaced: both were read.
    inbox.publish("marker", 11)
    inbox.scan("marker", 1010)
    inbox.scan("marker", 1015.1)
    assert [result for _, result in inbox.photos()] == [None, None]
    # A camera set to rename but still writing under the final name: one photo that grows.
    whole = picture(12)
    with (inbox.folder / "slow.png").open("wb") as stream:
        for step in range(3):
            stream.write(whole[step * 20:(step + 1) * 20] if step < 2 else whole[40:])
            stream.flush()
            inbox.scan("rename", 1020 + step)
    assert watch.replaced_photos(inbox.db)["count"] == 0


def test_the_default_mode_tells_a_photo_that_another_file_replaced_before_its_quiet_time(inbox):
    for index in range(3):
        inbox.publish("settled", 10 + index)
        inbox.scan("settled", 1000 + index)
    inbox.scan("settled", 1007.1)
    assert [result and result["reason"] for _, result in inbox.photos()] == [watch.REPLACED] * 2 + [None]


@pytest.mark.parametrize("mode", MODES)
def test_a_photo_replaced_while_the_model_changes_is_admitted_under_the_next_model(inbox, mode):
    for index in range(2):
        inbox.publish(mode, 10 + index)
        inbox.scan(mode, 1000 + index, may_admit=lambda: False)
    assert inbox.photos() == [] and watch.superseded(inbox.db) == 1
    inbox.publish(mode, 12)  # seen and kept although nothing may be admitted yet
    inbox.scan(mode, 1002, may_admit=lambda: False)
    inbox.scan(mode, 1008, may_admit=lambda: True)
    assert [result for _, result in inbox.photos()] == [None] * 3 and received(inbox) == [1000., 1001., 1002.]


@pytest.mark.parametrize("mode", MODES)
def test_an_interrupted_record_is_written_once_after_the_restart(inbox, unsecured, mode):
    inbox.publish(mode, 10)
    inbox.scan(mode, 1000)
    inbox.publish(mode, 11)
    # The process ends after the photo's row and before the commit.
    inbox.db.execute("create trigger stop before insert on watch_replaced begin select raise(abort,'stopped'); end")
    with pytest.raises(sqlite3.IntegrityError):
        inbox.scan(mode, 1001)
    inbox.db.rollback()
    inbox.db.execute("drop trigger stop")
    assert inbox.photos() == []
    inbox.scan(mode, 1002)
    inbox.scan(mode, 1007.1)
    assert [bool(result) for _, result in inbox.photos()] == [True, False]


def test_a_photo_noted_by_the_earlier_version_is_recorded_after_the_upgrade(inbox):
    inbox.publish("rename", 10)
    info = (inbox.folder / "part.png").stat()
    from backend.api.v2.watch_intake import signature
    inbox.db.execute("insert into arrivals values(?,?,1005,0,0,null)", ("part.png", json.dumps(signature(info))))
    inbox.db.commit()
    assert watch.replaced_photos(inbox.db) is None
    inbox.publish("rename", 11)
    inbox.scan("rename", 1003)
    (_, result), = inbox.photos()
    assert (result["receivedAt"], result["replacedAt"]) == (1000., 1003.)


@pytest.mark.parametrize("there", [
    ["alter table arrivals add column seen real"],
    ["alter table arrivals add column cause text", "create index withdrawn_arrivals on arrivals(name) where done=2"],
    [watch.PUBLICATION_TABLES["watch_superseded"]],
    [watch.PUBLICATION_TABLES["watch_replaced"], "alter table arrivals add column driftSeen text"],
    [*watch.PUBLICATION_TABLES.values(), *(f"alter table arrivals add column {name} {kind}"
                                           for name, kind in watch.PUBLICATION_COLUMNS["arrivals"].items())],
])
def test_a_run_that_has_a_part_of_the_columns_gets_only_what_is_missing(inbox, there):
    """Another branch of the product adds columns to the same tables. A run may hold any part of both."""
    for statement in there:
        inbox.db.execute(statement)
    inbox.db.commit()
    inbox.publish("rename", 10)
    inbox.scan("rename", 1000)
    inbox.publish("rename", 11)
    inbox.scan("rename", 1001)
    assert watch._missing_publications(inbox.db) == []
    columns = [row[1] for row in inbox.db.execute("pragma table_info(arrivals)")]
    assert len(columns) == len(set(columns)) and set(watch.PUBLICATION_COLUMNS["arrivals"]) <= set(columns)
    inbox.scan("rename", 1007.1)
    assert len(inbox.photos()) == 2 and received(inbox) == [1000., 1001.]


def test_the_first_sighting_survives_read_retries_of_an_earlier_version(inbox):
    inbox.publish("settled", 10)
    from backend.api.v2.watch_intake import signature
    info = (inbox.folder / "part.png").stat()
    # Two attempts failed before the upgrade: 1000 first seen, due 1005, 1010 and now 1015.
    inbox.db.execute("insert into arrivals values(?,?,1015,2,0,null)", ("part.png", json.dumps(signature(info))))
    inbox.db.commit()
    inbox.scan("settled", 1015.1)
    assert received(inbox) == [1000.]


def test_a_kept_photo_survives_a_restart_and_so_does_a_file_that_nobody_claims(inbox):
    inbox.publish("rename", 10)
    inbox.scan("rename", 1000)
    kept, = spooled(inbox)
    (inbox.root / ".spool" / "left by a crash").write_bytes(b"x")
    watch.clean_spool(inbox.root, inbox.db)
    # Nothing proves that the product wrote it and that nobody needs it (ruling on Z19 of 2026-12-30).
    foreign = inbox.root / ".spool" / "left by a crash"
    assert spooled(inbox) == sorted([kept, foreign])
    assert [name for name, in inbox.db.execute("select name from watch_kept")] == [foreign.name]
    foreign.unlink()
    kept.unlink()
    watch.clean_spool(inbox.root, inbox.db, ended=True)
    assert not (inbox.root / ".spool").exists() and not inbox.db.execute("select 1 from watch_kept").fetchone()
    # The copy is gone, the photo is not: it is read from its folder.
    inbox.scan("rename", 1005.1)
    inbox.scan("rename", 1005.4)
    assert inbox.photos() == [("part.png", None)] and received(inbox) == [1000.]


@pytest.mark.parametrize("mode", MODES)
def test_a_kept_photo_that_cannot_be_read_as_a_picture_is_never_passed(inbox, mode):
    inbox.publish(mode, 10)
    path = inbox.folder / "part.png"
    path.write_bytes(picture(10)[:60])
    if mode == "marker":
        inbox.mark()
    inbox.scan(mode, 1000)
    inbox.publish(mode, 11)
    inbox.scan(mode, 1001)
    (_, result), = inbox.photos()
    assert (result["verdict"], result["reason"]) == ("REVIEW", "unreadable")
    assert (inbox.root / "1").read_bytes() == picture(10)[:60]


@pytest.mark.parametrize("mode", MODES)
def test_the_inspection_counts_shows_and_never_passes_replaced_photos(tmp_path, tmp_path_factory, monkeypatch, unsecured, mode):
    from fastapi.testclient import TestClient
    from backend.api.v2 import inspection
    from backend.main import create_app
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import mark_designated

    folder = tmp_path_factory.mktemp("share") / "in"
    folder.mkdir()
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(folder)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(folder))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(inspection.routes, "_model", lambda *a, **kwargs: None)
    monkeypatch.setattr(inspection, "Detector", lambda *args: object())
    judged = []

    def predict(request, project, model, data, name, **kwargs):
        judged.append(data)
        return dict(verdict="REVIEW", boxes=[dict(x=0, y=0, w=2, h=3, confidence=.5)])

    monkeypatch.setattr(inspection.routes, "_predict", predict)

    def client():
        app = create_app(project_dir=str(tmp_path / "projects"))
        return TestClient(app, headers={"X-Vision-Token": app.state.api_token})

    def until(predicate):
        deadline = time.monotonic() + 60
        while not predicate():
            assert time.monotonic() < deadline
            time.sleep(.05)

    def publish(level):
        (folder / "part.tmp").write_bytes(picture(level))
        os.replace(folder / "part.tmp", folder / "part.png")
        if mode == "marker":
            (folder / "part.png.ready").touch()
            os.utime(folder / "part.png.ready")

    with client() as api:
        pid = create(api, task="detection")
        mark_designated(tmp_path / "projects", pid, "test")
        base = "/api/v2/projects/" + pid
        # An earlier part of the same file name, rejected by a person.
        first = api.post(base + "/models/test/inspections/upload", files=[("files", ("part.png", picture(200), "image/png"))])
        first = base + "/inspections/" + first.json()["id"]
        until(lambda: api.get(first).json()["state"] in ("completed", "needs_review"))
        decided = api.post(first + "/photos/1/decision", json=dict(decision="NG"))
        assert decided.status_code == 200, decided.text
        started = api.post(base + "/models/test/inspections/watch",
                           json={"folder": "cam", "publication": mode, "quietSeconds": 3})
        started.raise_for_status()
        run = base + "/inspections/" + started.json()["id"]
        for index in range(3):
            publish(10 + index)
            until(lambda: (api.get(run).json()["replacedPhotos"] or {}).get("count") == index
                  and api.get(run).json()["queueLength"] >= 1)
        until(lambda: len(judged) == 2 and api.get(run).json()["processed"] == 3)
        assert judged[1] == picture(12)
    until(lambda: not inspection._workers)
    with client() as api:  # what was recorded also stands after a restart
        until(lambda: api.get(run).json()["state"] == "running")
        view = api.get(run).json()
        assert (view["total"], view["processed"], view["replacedPhotos"]["count"]) == (3, 3, 2)
        assert view["counts"].get("REVIEW", 0) >= 2 and sum(view["counts"].values()) == 3
        assert not view["counts"].get("OK")
        newest, oldest = view["replacedPhotos"]["recent"]
        assert oldest["receivedAt"] < oldest["replacedAt"] == newest["receivedAt"] < newest["replacedAt"]
        photos = sorted(api.get(run + "/photos").json()["items"], key=lambda row: row["id"])
        for row in photos[:2]:
            assert (row["name"], row["verdict"], row["reason"]) == ("part.png", "REVIEW", "replaced_before_inspection")
            assert row["decision"] is None and row["decisionSourceRun"] is None and not row["needsReview"]
            assert "검사하지 못했습니다" in row["reasonMessage"]
            refused = api.post(run + f"/photos/{row['id']}/decision", json=dict(decision="OK"))
            assert refused.status_code == 422 and refused.json()["code"] == "no_picture"
            assert api.get(run + f"/photos/{row['id']}/image").status_code == 422
        records = [r for r in api.get(base + "/decisions").json()["items"] if r["reasons"] == ["replaced_before_inspection"]]
        assert len(records) == 2 and {r["verdict"] for r in records} == {"재검"}
        table = list(csv.reader(io.StringIO(api.get(run + "/results.csv").content.decode("utf-8-sig"))))
        assert sum(any("검사하지 못했습니다" in cell for cell in row) for row in table) == 2
        # Ruling: a person can only close it as handled, with a note. That is no verdict and carries nowhere.
        closed = api.post(run + "/photos/1/decision", json=dict(decision="NG", closureReason="다시 촬영함"))
        assert closed.status_code == 422 and closed.json()["code"] == "no_picture"
        before = api.get(run).json()
        assert api.post(run + "/photos/1/handled", json=dict(note="  ")).status_code == 422
        assert api.post(run + "/photos/3/handled", json=dict(note="x")).json()["code"] == "picture_exists"
        assert before["handledCount"] == 0
        assert api.get(run + "/photos?verdict=HANDLED&current=true").json()["items"] == []
        handled = api.post(run + "/photos/1/handled", json=dict(note="부품을 다시 촬영해 검사함"))
        assert handled.status_code == 200, handled.text
        assert handled.json()["handled"]["note"] == "부품을 다시 촬영해 검사함"
        assert handled.json()["decision"] is None and handled.json()["verdict"] == "REVIEW"
        assert api.post(run + "/photos/1/handled", json=dict(note="다시")).json()["code"] == "already_handled"
        # It has a state of its own in the list, and moves the number by which a screen sees that something changed.
        closed = api.get(run + "/photos?verdict=HANDLED&current=true").json()
        assert [(row["id"], row["handled"]["note"]) for row in closed["items"]] == [(1, "부품을 다시 촬영해 검사함")]
        assert closed["total"] == 1 and closed["nextCursor"] is None
        assert 1 not in [row["id"] for row in api.get(run + "/photos?verdict=REVIEW&current=true").json()["items"]]
        status = api.get(run).json()
        assert status["handledCount"] == 1 and status["decisionVersion"] == before["decisionVersion"] + 1
        moved = api.get(run + f"/photos?changedAfter={before['decisionVersion']}").json()["items"]
        assert [row["id"] for row in moved] == [1] and moved[0]["handled"]
        assert not api.get(run + f"/photos?changedAfter={status['decisionVersion']}").json()["items"]
        after = api.get(run).json()
        assert after["reviewCount"] == before["reviewCount"] - 1  # nothing waits for a person any more
        for key in ("total", "processed", "counts", "replacedPhotos"):
            assert after[key] == before[key]
        waiting = api.get(run + "/photos?verdict=REVIEW&current=true").json()["items"]
        assert 1 not in [row["id"] for row in waiting] and 2 in [row["id"] for row in waiting]
        record = next(r for r in api.get(base + "/decisions").json()["items"] if r["decisionId"].endswith("-1") and r["source"] == "watch")
        assert record["verdict"] == "재검" and record["overrideHistory"] == [] and record["handled"]["by"]
        # The next photo of the same name is judged normally: no repeated decision, no hold from the closed record.
        seen = len(judged)
        publish(90)
        until(lambda: len(judged) == seen + 1 and api.get(run).json()["processed"] == 4)
        fourth = next(row for row in api.get(run + "/photos").json()["items"] if row["id"] == 4)
        third = next(row for row in api.get(run + "/photos").json()["items"] if row["id"] == 3)
        for key in ("verdict", "decision", "reason", "needsReview", "decisionSourceRun", "previousDecision"):
            assert fourth[key] == third[key], key
        api.post(run + "/cancel").raise_for_status()
    until(lambda: not inspection._workers)


def digests(inbox):
    return [row[0] for row in inbox.db.execute("select digest from snapshots order by pid")]


def digest(level):
    return hashlib.sha256(picture(level)).hexdigest()


def same_size(level):
    return next(n for n in range(level + 1, 256) if len(picture(n)) == len(picture(level)))


def rewrite(path, level):
    """Other bytes in the same file, with the size and the modification time put back."""
    stamp = path.stat()
    time.sleep(.02)
    path.write_bytes(picture(level))
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert path.stat().st_size == stamp.st_size and path.stat().st_ino == stamp.st_ino


def test_writing_in_place_under_the_rename_method_gives_one_photo_with_the_last_bytes(inbox):
    """Outside the sender's contract, and what then happens: the kept link shares the bytes of the file, so the first
    photo is lost without a record. The administrator manual says so."""
    inbox.publish("rename", 10)
    inbox.scan("rename", 1000)
    rewrite(inbox.folder / "part.png", same_size(10))
    for at in (1002, 1008, 1014):
        inbox.scan("rename", at)
    assert (received(inbox), digests(inbox)) == ([1000.], [digest(same_size(10))])
    assert watch.replaced_photos(inbox.db)["count"] == 0


@pytest.mark.parametrize("seen_away", [True, False], ids=["the scan saw the mark away", "the scan did not"])
def test_a_marker_that_is_back_after_the_inspection_is_read_again(inbox, seen_away):
    inbox.publish("marker", 10)
    inbox.scan("marker", 1000)
    inbox.scan("marker", 1006)
    assert digests(inbox) == [digest(10)]
    mark, path = inbox.folder / "part.png.ready", inbox.folder / "part.png"

    def again(at, level=None):
        mark.unlink()
        if seen_away:
            inbox.scan("marker", at)
        if level:
            rewrite(path, level)
        inbox.mark()
        inbox.scan("marker", at + 1)
        inbox.scan("marker", at + 7)

    again(1010)  # the same bytes: the same photo, and no repeat of it
    assert digests(inbox) == [digest(10)] and watch.duplicate_frames(inbox.db)["skipped"] == 0
    again(1020, same_size(10))
    assert digests(inbox) == [digest(10), digest(same_size(10))] and received(inbox) == [1000., 1021.]


@pytest.mark.parametrize("seen_away", [True, False], ids=["the scan saw the mark away", "the scan did not"])
def test_a_folder_mark_that_is_back_has_every_inspected_photo_read_once(inbox, monkeypatch, seen_away):
    """Ruling P4-3: compared by content, whatever the times say. The mark that stays costs no read."""
    path, mark = inbox.folder / "part.png", inbox.folder / ".batch.ready"
    path.write_bytes(picture(10))
    mark.touch()
    inbox.scan("marker", 1000)
    inbox.scan("marker", 1006)
    reads = []
    original = watch.digest_now
    monkeypatch.setattr(watch, "digest_now", lambda *args: reads.append(1) or original(*args))

    def again(at, level=None):
        mark.unlink()
        if seen_away:
            inbox.scan("marker", at)
        if level:
            rewrite(path, level)
        time.sleep(.02)
        mark.touch()
        for later in (1, 7, 8):
            inbox.scan("marker", at + later)

    inbox.scan("marker", 1008)
    assert not reads
    again(1010)
    assert len(reads) == 1 and digests(inbox) == [digest(10)] and watch.duplicate_frames(inbox.db)["skipped"] == 0
    again(1020, same_size(10))
    assert len(reads) == 2 and digests(inbox) == [digest(10), digest(same_size(10))]


@pytest.fixture
def unreadable(monkeypatch):
    """The photo cannot be opened while the switch is on."""
    switch, original = [], os.open

    def refuse(name, *args, **kwargs):
        if switch and name == "part.png":
            raise OSError(errno.EIO, "read error")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(os, "open", refuse)
    return switch


@pytest.mark.parametrize("name", [".batch.ready", "part.png.ready"])
@pytest.mark.parametrize("ending", ["the same photo", "another photo", "never readable", "gone"])
def test_a_photo_that_cannot_be_read_when_its_mark_is_back_waits_as_one_of_its_own(inbox, unreadable, name, ending):
    path, mark = inbox.folder / "part.png", inbox.folder / name
    path.write_bytes(picture(10))
    mark.touch()
    inbox.scan("marker", 1000)
    inbox.scan("marker", 1006)
    mark.unlink()
    inbox.scan("marker", 1010)
    if ending != "the same photo":
        rewrite(path, same_size(10))
    mark.touch()
    unreadable.append(1)
    inbox.scan("marker", 1011)
    assert len(inbox.photos()) == 1
    inbox.scan("marker", 1017)
    if ending == "gone":
        path.unlink()
        mark.unlink()
        inbox.scan("marker", 1018)
        inbox.scan("marker", 1019)
        first, (_, result) = inbox.photos()
        assert first[1] is None and result["reason"] == "removed_before_inspection" and result["receivedAt"] == 1011
        assert watch.replaced_photos(inbox.db)["recent"][0]["cause"] == "read_failed"
        return
    if ending == "never readable":
        for at in (1023, 1029, 1035, 1041):
            inbox.scan("marker", at)
        first, (_, result) = inbox.photos()
        assert first[1] is None and result["reason"] == result["processingError"] == "unreadable"
        assert digests(inbox) == [digest(10), None]
        return
    unreadable.clear()
    for at in (1023, 1029):
        inbox.scan("marker", at)
    expected = [digest(10)] if ending == "the same photo" else [digest(10), digest(same_size(10))]
    assert digests(inbox) == expected and watch.duplicate_frames(inbox.db)["skipped"] == 0
    assert watch.replaced_photos(inbox.db)["count"] == 0


def test_a_kept_photo_and_its_unreadable_successor_are_two(inbox, unreadable):
    """The first still waits with its copy when the mark comes back over something nobody can read."""
    inbox.publish("marker", 10)
    inbox.scan("marker", 1000)
    path, mark = inbox.folder / "part.png", inbox.folder / "part.png.ready"
    mark.unlink()
    inbox.scan("marker", 1001)
    rewrite(path, same_size(10))
    inbox.mark()
    unreadable.append(1)
    inbox.scan("marker", 1002)
    path.unlink()
    mark.unlink()
    inbox.scan("marker", 1003)
    inbox.scan("marker", 1009)
    (_, first), (_, second) = inbox.photos()
    assert digests(inbox) == [digest(10), None]
    assert first is None and second["reason"] == "removed_before_inspection"


def test_a_waiting_photo_is_not_replaced_by_a_change_of_its_permissions(inbox):
    inbox.publish("marker", 10)
    inbox.scan("marker", 1000)
    path = inbox.folder / "part.png"
    time.sleep(.02)
    path.chmod(0o000)  # unreadable for the comparison: the kept copy is inspected all the same
    inbox.scan("marker", 1001)
    inbox.scan("marker", 1006)
    assert digests(inbox) == [digest(10)]
    time.sleep(.02)
    path.chmod(0o644)
    inbox.scan("marker", 1010)
    inbox.scan("marker", 1016)
    assert digests(inbox) == [digest(10)] and watch.duplicate_frames(inbox.db)["skipped"] == 0
    assert watch.replaced_photos(inbox.db)["count"] == 0


def test_the_first_sighting_of_a_skipped_repeat_reaches_the_journal_and_an_older_store_gets_the_column(inbox):
    inbox.db.execute("create table watch_frames(id integer primary key check(id=1), digest text, consecutive integer, last_alert text)")
    inbox.db.execute("create table watch_skips(id integer primary key, name text not null, original_pid integer not null, at text not null)")
    inbox.db.execute("insert into watch_frames values(1,null,0,null)")
    inbox.db.execute("insert into watch_skips values(1,'old.png',1,'2026-12-01T00:00:00+00:00')")
    inbox.db.commit()
    journal = []
    for at in (1000, 1010):
        inbox.publish("rename", 10)
        inbox.scan("rename", at, record_skip=lambda *args: journal.append(args))
        inbox.scan("rename", at + 6, record_skip=lambda *args: journal.append(args))
    assert [row[0] for row in inbox.db.execute("select seen from watch_skips order by id")] == [None, 1010.]
    assert [entry[-1] for entry in journal] == [1010.]


@pytest.mark.parametrize("mode", MODES)
def test_a_stop_keeps_every_received_photo_oldest_first(inbox, mode):
    for index in range(2):
        inbox.publish(mode, 10 + index)
        inbox.scan(mode, 1000 + index)
    inbox.publish(mode, 20, name="taken-back.png")
    inbox.scan(mode, 1002)
    if mode == "marker":
        (inbox.folder / "taken-back.png.ready").unlink()
        inbox.scan(mode, 1003)
    options = watch.Watch(folder="camera", publication=mode).model_dump()
    watch.admit_stopped(inbox.root, inbox.db, options, 10 ** 6, None)
    assert received(inbox) == [1000., 1001., 1002.] and digests(inbox) == [digest(10), digest(11), digest(20)]
    assert [result for _, result in inbox.photos()] == [None] * 3 and spooled(inbox) == []
    watch.admit_stopped(inbox.root, inbox.db, options, 10 ** 6, None)
    assert len(inbox.photos()) == 3


@pytest.mark.parametrize("mode", MODES)
def test_a_stop_records_a_photo_without_a_copy_and_leaves_an_unconfirmed_file_in_the_folder(inbox, unsecured, mode):
    inbox.publish(mode, 10)
    inbox.scan(mode, 1000)
    watch.admit_stopped(inbox.root, inbox.db, watch.Watch(folder="camera", publication=mode).model_dump(), 10 ** 6, None)
    (_, result), = inbox.photos()
    assert result == dict(verdict="REVIEW", reason="stopped_without_copy", processingError="stopped_without_copy",
                          receivedAt=1000.)
    assert watch.replaced_photos(inbox.db)["count"] == 0  # nothing took its name


def test_a_stop_takes_nothing_from_a_folder_without_a_completion_method(inbox):
    inbox.publish("settled", 10)
    inbox.scan("settled", 1000)
    watch.admit_stopped(inbox.root, inbox.db, watch.Watch(folder="camera").model_dump(), 10 ** 6, None)
    assert inbox.photos() == [] and (inbox.folder / "part.png").exists()


@pytest.mark.parametrize("mode", MODES)
def test_a_photo_that_waited_at_the_stop_can_be_judged_by_a_person(tmp_path, tmp_path_factory, monkeypatch, mode):
    from fastapi.testclient import TestClient
    from backend.api.v2 import inspection
    from backend.main import create_app
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import mark_designated

    folder = tmp_path_factory.mktemp("share") / "in"
    folder.mkdir()
    (tmp_path / "folders.json").write_text(json.dumps({"input": {"cam": str(folder)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(tmp_path / "folders.json"))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(folder))
    monkeypatch.setenv("VISION_AI_STUDIO_USER_DATA_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(inspection.routes, "_model", lambda *a, **kwargs: None)
    monkeypatch.setattr(inspection, "Detector", lambda *args: object())
    app = create_app(project_dir=str(tmp_path / "projects"))
    with TestClient(app, headers={"X-Vision-Token": app.state.api_token}) as api:
        pid = create(api, task="detection")
        mark_designated(tmp_path / "projects", pid, "test")
        base = "/api/v2/projects/" + pid
        for level in (10, 20):
            (folder / f"{level}.png").write_bytes(picture(level))
            if mode == "marker":
                (folder / f"{level}.png.ready").touch()
        started = api.post(base + "/models/test/inspections/watch",
                           json={"folder": "cam", "publication": mode, "quietSeconds": 600})
        started.raise_for_status()
        run = base + "/inspections/" + started.json()["id"]
        deadline = time.monotonic() + 60
        while api.get(run).json()["queueLength"] != 2:
            assert time.monotonic() < deadline
            time.sleep(.05)
        api.post(run + "/cancel").raise_for_status()
        while (view := api.get(run).json())["state"] != "aborted":
            assert time.monotonic() < deadline
            time.sleep(.05)
        assert (view["total"], view["processed"], view["reviewCount"], view["counts"]) == (2, 2, 2, {"REVIEW": 2})
        rows = api.get(run + "/photos?verdict=REVIEW&current=true").json()["items"]
        assert [row["reason"] for row in rows] == ["stopped_before_inspection"] * 2
        assert all(row["reasonMessage"].startswith("검사 전에 중지되었습니다") for row in rows)
        assert {row["verdict"] for row in api.get(base + "/decisions").json()["items"]} == {"재검"}
        look(api, run, *(row["id"] for row in rows))   # a pass needs the photo on this account's screen (``shown``)
        for row, decision in zip(rows, ("OK", "NG"), strict=True):
            assert api.get(run + f"/photos/{row['id']}/image").status_code == 200
            look(api, run, row["id"])
            decided = api.post(run + f"/photos/{row['id']}/decision", json=dict(
                decision=decision, revision=row["decisionRevision"], policyRevision=view["policyRevision"]))
            assert decided.status_code == 200, decided.text
        assert api.get(run).json()["counts"] == {"OK": 1, "NG": 1}
        assert not (folder.parent / ".spool").exists()


@pytest.fixture
def closed(monkeypatch):
    """Names, of the folder of the kept copies or of one copy, that cannot be opened while they are in this set."""
    names, original = set(), os.open

    def refuse(name, *args, **kwargs):
        if os.path.basename(name) in names:
            raise OSError(errno.EIO, "read error")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(os, "open", refuse)
    return names


@pytest.mark.parametrize("what", ["the folder of the copies", "one copy"])
@pytest.mark.parametrize("mode", MODES)
def test_a_kept_photo_that_cannot_be_read_for_a_while_is_inspected_afterwards(inbox, closed, mode, what):
    """Row R157: an error that says nothing about the copy does not end in its deletion."""
    inbox.publish(mode, 10)
    inbox.scan(mode, 1000)
    kept, = spooled(inbox)
    closed.add(kept.name if what == "one copy" else ".spool")
    inbox.publish(mode, 11)
    for at in (1001, 1007, 1013, 1060):
        inbox.scan(mode, at)
    # It holds up none behind it: the next photo is inspected when only this copy cannot be read.
    behind = [digest(11)] if what == "one copy" else []
    assert digests(inbox) == behind and watch.superseded(inbox.db) == 1 and kept in spooled(inbox)
    assert [row[0] for row in inbox.db.execute("select unread from watch_superseded")] == [1001.]
    closed.clear()
    inbox.scan(mode, 1060.9)
    assert sorted(digests(inbox)) == sorted([digest(10), digest(11)]) and sorted(received(inbox)) == [1000., 1001.]
    assert [result for _, result in inbox.photos()] == [None, None] and spooled(inbox) == []
    assert watch.replaced_photos(inbox.db)["count"] == 0


@pytest.mark.parametrize("mode", MODES)
def test_a_kept_photo_that_cannot_be_read_for_too_long_is_recorded_and_its_copy_stays(inbox, closed, mode, caplog):
    inbox.publish(mode, 10)
    inbox.scan(mode, 1000)
    first, = spooled(inbox)
    inbox.publish(mode, 11)
    closed.add(".spool")
    inbox.scan(mode, 1001)  # the first waits as one whose name was taken, the second for its own quiet time
    second, = set(spooled(inbox)) - {first}
    for at in (1007, 1060.9):
        inbox.scan(mode, at)
    assert inbox.photos() == []
    inbox.scan(mode, 1061.1)
    assert len(inbox.photos()) == 1
    inbox.scan(mode, 1067.1)

    def expected(seen, copy):
        return "part.png", dict(verdict="REVIEW", reason="kept_photo_unused",
                                processingError="kept_photo_unused", receivedAt=seen, keptFile=copy.name)

    recorded = [expected(1000., first), expected(1001., second)]
    assert inbox.photos() == recorded and digests(inbox) == [None, None] and received(inbox) == [1000., 1001.]
    closed.clear()
    inbox.scan(mode, 1080)  # readable again: no record gets its picture afterwards, and none is inspected twice
    watch.clean_spool(inbox.root, inbox.db)
    assert inbox.photos() == recorded and not (inbox.root / "1").exists()
    assert first.read_bytes() == picture(10) and second.read_bytes() == picture(11)
    assert [caplog.text.count(copy.name) for copy in (first, second)] == [1, 1]
    assert watch.superseded(inbox.db) == 0 and watch.replaced_photos(inbox.db)["count"] == 0
    inbox.publish(mode, 12)
    inbox.scan(mode, 1081)
    inbox.scan(mode, 1087)
    assert digests(inbox) == [None, None, digest(12)] and sorted(spooled(inbox)) == sorted([first, second])


@pytest.mark.parametrize("ending", ["replaced", "stopped"])
@pytest.mark.parametrize("answer", ["not found", "too large"])
def test_an_answer_about_the_copy_ends_the_wait_at_once(inbox, answer, ending):
    inbox.publish("rename", 10)
    inbox.scan("rename", 1000)
    kept, = spooled(inbox)
    if answer == "not found":
        kept.unlink()
    limit = 10 if answer == "too large" else 10 ** 6
    options = watch.Watch(folder="camera", publication="rename").model_dump()
    if ending == "replaced":
        inbox.publish("rename", 11)
        watch.scan(inbox.root, inbox.db, inbox.folder, options, {".png"}, limit)
    else:
        watch.admit_stopped(inbox.root, inbox.db, options, limit, None)
    (_, result), = inbox.photos()
    assert result["reason"] == ("replaced_before_inspection" if ending == "replaced" else "stopped_without_copy")
    assert "keptFile" not in result and watch.superseded(inbox.db) == 0
    # A copy that is there and was not used stays (ruling on Z16 to Z19 of 2026-12-30), unless the file has another name yet.
    assert (kept in spooled(inbox)) is (answer == "too large" and ending == "replaced")


@pytest.mark.parametrize("mode", MODES)
def test_photos_that_cannot_be_written_at_a_stop_leave_their_copies(inbox, closed, monkeypatch, mode):
    """Also when the copies could not be read before, so that the write fails for the first time in a later round."""
    inbox.publish(mode, 10)
    inbox.scan(mode, 1000)
    first, = spooled(inbox)
    inbox.publish(mode, 11)
    closed.add(".spool")
    inbox.scan(mode, 1001)  # the first waits as one whose name was taken
    second, = set(spooled(inbox)) - {first}
    options, original = watch.Watch(folder="camera", publication=mode).model_dump(), Path.write_bytes

    def full(path, data):
        if path.parent == inbox.root:
            raise OSError(errno.ENOSPC, "no space")
        return original(path, data)

    with monkeypatch.context() as storage:
        storage.setattr(Path, "write_bytes", full)
        watch.admit_stopped(inbox.root, inbox.db, options, 10 ** 6, None)
        assert inbox.photos() == [] and watch.superseded(inbox.db) == 2
        closed.clear()
        with pytest.raises(OSError):
            watch.admit_stopped(inbox.root, inbox.db, options, 10 ** 6, None)
        assert inbox.photos() == [] and watch.superseded(inbox.db) == 2
        watch.admit_stopped(inbox.root, inbox.db, options, 10 ** 6, None, without_copy=True)
    recorded = [("part.png", dict(verdict="REVIEW", reason="kept_photo_unused", processingError="kept_photo_unused",
                                  receivedAt=seen, keptFile=copy.name))
                for seen, copy in ((1000., first), (1001., second))]
    watch.admit_stopped(inbox.root, inbox.db, options, 10 ** 6, None)  # the storage works again
    watch.clean_spool(inbox.root, inbox.db)
    assert inbox.photos() == recorded and digests(inbox) == [None, None] and watch.superseded(inbox.db) == 0
    assert first.read_bytes() == picture(10) and second.read_bytes() == picture(11)
    assert watch.replaced_photos(inbox.db)["count"] == 0


def test_a_closed_record_has_a_state_of_its_own_and_moves_the_change_number(inbox, unsecured):
    """The two logs, decisions and closed records, give one growing number and one list of changes."""
    from backend.api.v2 import inspection_counts as counts
    db = inbox.db
    assert counts.change_number(db) == 0 and counts.changed_since(db, 0) is None
    order = [("handled", 1), ("decision", 2), ("decision", 3), ("handled", 4), ("handled", 5), ("decision", 2)]
    for kind, pid in order:
        if kind == "handled":
            counts.note_handled(db, pid)
        else:
            db.execute("create table if not exists decisions(pid integer, revision integer)")
            db.execute("insert into decisions values(?,1)", (pid,))
    assert counts.change_number(db) == len(order)
    for number in range(len(order) + 1):
        sql, parameters = counts.changed_since(db, number)
        assert {row[0] for row in db.execute(sql, parameters)} == {pid for _, pid in order[number:]}, number
