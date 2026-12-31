"""Fourth reading. Only a failed final expectation counts as the recorded finding."""
import ast
from contextlib import closing, contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time

import pytest
from PIL import Image

from backend import release_gate
from backend.api.v2 import (
    carried, decision_records, drift_watch, held_now, inspection, live_copies,
    pass_invariant, pass_stops, photo_tiles, store, stored_values, waiting_records, watch, watch_journal, watch_progress,
)
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_crosscheck_paths import watching  # noqa: F401
from backend.tests.test_crosscheck_watchintake_second_2026_12_31 import camera, default_watch, site  # noqa: F401


class Violation(AssertionError):
    pass


@contextmanager
def expect():
    try:
        yield
    except AssertionError as error:
        raise Violation(str(error)) from error


def finding(reason):
    return pytest.mark.xfail(reason=reason, strict=True, raises=Violation)


def until(call):
    limit = time.monotonic() + 40
    while time.monotonic() < limit:
        if answer := call():
            return answer
        time.sleep(.04)
    pytest.fail("setup did not finish")


def bitmap(value):
    stream = io.BytesIO()
    Image.new("RGB", (8, 8), (value, 7, 9)).save(stream, "BMP")
    return stream.getvalue()


def old_run(project, name, way):
    root = store.v2_dir(project) / "inspections" / name
    root.mkdir(parents=True)
    with closing(sqlite3.connect(root / "run.sqlite")) as db, db:
        db.execute("create table run(spec)")
        db.execute("insert into run values(?)", (json.dumps(dict(watch=dict(publication=way))),))
        db.execute("create table photos(id,result)")
        db.execute("""insert into photos values(1,'{"verdict":"OK"}')""")
    return root


@finding("Z61 two old watches share a basis but not their completion signal")
@pytest.mark.parametrize("opened", [False, True])
def test_z61_by_basis_is_not_by_run(tmp_path, monkeypatch, opened):
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", opened)
    project = dict(project_dir=str(tmp_path))
    held = held_now.Held(project)
    held.asks = held.ready = True
    held.watch = held_now._Watch(project, {})
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            attach ':memory:' as mes;
            create table mes.trend_waiting(id,kind,basis);
            create index mes.trend_waiting_model on trend_waiting(basis,id);
            create table mes.trend_lookup(id,dirty);
            create table mes.decisions(id,body);
        """)
        waiting_records.register(db)
        for run, way in (("a", "rename"), ("b", "settled")):
            old_run(project, run, way)
            key = run + "-1"
            entry = dict(decisionId=key, source="watch", modelId="m", verdict="합격",
                         passBasis=dict(createdAt="2026-12-01T00:00:00Z", receivedAt=1 if run == "a" else 2),
                         intake=dict(modelId="m", input="folder:f", driftSeen=dict(held=False)))
            db.execute("insert into mes.decisions values(?,?)", (key, json.dumps(entry)))
            db.execute(f"""insert into mes.trend_waiting select id,?,arrival_basis({waiting_records.ARRIVAL},
                cast(json_extract(json_remove(body,'$.passBasis.receivedAt'),'$.passBasis') as blob))
                from mes.decisions where id=?""", (waiting_records.PASSED, key))
        assert db.execute("select count(distinct basis) from mes.trend_waiting").fetchone()[0] == 1
        assert held.watch.signal("a-1", {}, entry["intake"]) is None
        assert held.watch.signal("b-1", {}, entry["intake"]) == watch.NO_SIGNAL
        held.closed = held.watch.unsigned(db)
        observed = {name: getattr(held.of(name, ledger=db).get(1), "reason", None) for name in ("a", "b")}
        with expect():
            assert observed == dict(a=held.release, b=watch.NO_SIGNAL)


@finding("Z62 no copy, no operator notice and a completed copy flag")
def test_z62_live_copy_should_tell_the_operator(site, monkeypatch, caplog):
    copy = inspection.copy_watch_results
    damaged = []

    def before_copy(root, db, *args, **kwargs):
        if not damaged and db.execute("select 1 from photos where result is not null").fetchone():
            db.execute("""update photos set result=json_set(result,'$.photoDigest',json('[1]'))""")
            db.commit()
            damaged.append(root)
        return copy(root, db, *args, **kwargs)

    monkeypatch.setattr(inspection, "copy_watch_results", before_copy)
    url, file, _ = site.start("watch", live=True)
    until(lambda: damaged)
    with inspection.connection(file.parent) as db:
        until(lambda: db.execute("select copied from snapshots where pid=1").fetchone()[0])
        waiting = inspection.waiting_copies(db)
    assert file.read_bytes() == site.judged[0]
    status = site.api.get(url).raise_for_status().json()
    assert not list(site.out.rglob("*.bmp"))
    with expect():
        assert waiting or status.get("passCopyWarning") or status.get("stopReason") or status.get("notCopied"), caplog.messages


@finding("Z63 a release-only hold reaches a fresh default photo before the completion guard")
def test_z63_preheld_candidate_and_earlier_candidate(monkeypatch):
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    recipe = dict(watch=dict(publication="settled"), modelId="m")
    result = pass_invariant.enforce(dict(verdict="OK", prediction="OK"), "classification")
    assert result["heldModelGood"] and result["verdict"] == "REVIEW"
    inspection.hold_pass(result, {}, recipe, {}, None, None)
    old = pass_stops._signal(None, pass_stops.Pass(pass_stops.PHOTO, pass_stops.OWN,
                                                 judged=dict(withoutSignal=True)))
    assert old == watch.NO_SIGNAL
    with expect():
        assert result["reason"] == old


@finding("Z64 a new comparison due after a successful one is reported as failed")
def test_z64_due_again(tmp_path, monkeypatch):
    project = dict(project_dir=str(tmp_path), id="p")
    store.v2_dir(project).mkdir()
    generation, compared = [1], [0]
    monkeypatch.setattr(carried, "ready", lambda project: generation == compared)
    monkeypatch.setattr(drift_watch, "numbering", lambda *a, **k: False)

    def compare(project, **kwargs):
        compared[0] = generation[0]
        assert carried.ready(project)
        generation[0] += 1

    monkeypatch.setattr(carried, "compare", compare)
    with pytest.raises(ApiV2Error) as refusal:
        carried.require_ready(project)
    assert compared == [1] and generation == [2] and carried._key(project) not in carried._failed
    with expect():
        assert (refusal.value.status, refusal.value.code) == (503, carried.CHECK_RUNNING)


@finding("Z65 the stored intake method remains cached across a restore")
def test_z65_restore_without_a_size_or_time_change(tmp_path):
    project = dict(project_dir=str(tmp_path))
    path = old_run(project, "r", "rename") / "run.sqlite"
    stamp = path.stat()
    assert held_now._Watch(project, {}).signal("r-1", {}, None) is None
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""update run set spec='{"watch":{"publication":"settled"}}'""")
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert (path.stat().st_ino, path.stat().st_size, path.stat().st_mtime_ns) == (
        stamp.st_ino, stamp.st_size, stamp.st_mtime_ns)
    with closing(sqlite3.connect(path)) as db:
        assert watch.without_signal(stored_values.run_spec(db))
    actual = held_now._Watch(project, {}).signal("r-1", {}, None)
    with expect():
        assert actual == watch.NO_SIGNAL


@finding("Z66 a damaged watch in an earlier pass is mistaken for a non-watch")
@pytest.mark.parametrize("damage", [None, {}])
def test_z66_old_watch_without_settings(default_watch, monkeypatch, damage):
    c = default_watch
    with monkeypatch.context() as patch:
        patch.setattr(release_gate, "AUTOMATIC_PASS", True)
        patch.setattr(watch, "without_signal", lambda recipe: False)
        c.begin()
        assert c.rows(1)[0]["verdict"] == "OK"
        c.api.post(c.url + "/cancel").raise_for_status()
        until(lambda: c.api.get(c.url).json().get("state") == "aborted")
    with inspection.connection(c.root) as db:
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        assert watch.without_signal(spec)
        spec["watch"] = damage
        db.execute("update run set spec=?", (json.dumps(spec),))
        db.commit()
    with decision_records.connection(store.v2_dir(c.project)) as db:
        record = json.loads(db.execute("select body from mes.decisions").fetchone()[0])
        assert record["source"] == "watch" and not record.get("humanVerdict")
        record["passBasis"].pop("withoutSignal")
        now = live_copies.verdict_now(c.project, db, store.metadata(c.project)[0], c.root.name, 1,
                                       body=json.dumps(record))
    if now.why not in (watch.NO_SIGNAL, stored_values.UNREADABLE):
        assert (now.label, now.why) == ((live_copies.PASS, None) if c.opened else
                                        (live_copies.REVIEW, release_gate.AUTOMATIC_PASS_CODE))
    with expect():
        assert now.label == live_copies.REVIEW and now.why in (watch.NO_SIGNAL, stored_values.UNREADABLE), now


@finding("Z67 an unknown reason or an invalid arrival time leaves a stored model pass intact")
@pytest.mark.parametrize("key,value", [("reason", "unrecognized_reason"), ("receivedAt", -1), ("receivedAt", 1e13)])
def test_z67_bad_fact_still_reads_as_a_pass(key, value):
    raw = dict(verdict="OK", **{key: value})
    assert raw[key] == value
    item = inspection.values(dict(id=1, name="part.bmp", result=json.dumps(raw)))
    with expect():
        assert (item["verdict"], item.get("reason")) == ("REVIEW", stored_values.UNREADABLE)


@finding("Z68 an explicit null digest in a current batch can still say pass")
def test_z68_null_current_digest(site):
    url, file, _ = site.start("upload")
    with inspection.connection(file.parent) as db:
        assert stored_values.run_spec(db)["recordsPhotoDigests"]
        db.execute("""update photos set result='{"verdict":"OK","photoDigest":null}'""")
        db.commit()
        item = inspection.values(db.execute("select * from photos").fetchone())
    assert site.api.get(url + "/photos/1/image").status_code == 409
    with expect():
        assert (item["verdict"], item.get("reason")) == ("REVIEW", stored_values.UNREADABLE)


@finding("Z69 the invalid earliest arrival hides its overdue neighbour")
def test_z69_minimum_before_validation(camera):
    c = camera
    for name in ("a", "b"):
        c.path.with_stem(name).write_bytes(bitmap(ord(name)))
    c.scan()
    c.scan(6)
    assert c.take() == 2
    c.db.execute("update snapshots set receivedAt=-1 where pid=1")
    c.db.commit()
    c.now += 320
    state = c.progress()
    assert state["unjudged"] == 2 and c.db.execute("select receivedAt from snapshots where pid=2").fetchone()[0] == 10000
    with expect():
        assert state["oldestWaitingAt"] and state["behind"]


@finding("Z70 one malformed long wait prevents the next valid delay being recorded")
@pytest.mark.parametrize("field,value", [("since", "bad"), ("seconds", 1e300)])
def test_z70_damaged_wait_keeps_out_a_shorter_overrun(camera, field, value):
    c = camera
    watch_progress.finished(c.db, 100., 1000.)
    c.db.execute(f"update watch_waits set {field}=?", (value,))
    c.db.commit()
    watch_progress.finished(c.db, 2000., 2400.)
    c.db.commit()
    actual = watch_progress.longest(c.db, c.root)
    with expect():
        assert actual == (2000., 400.)


@finding("Z71 an exhausted numeric ticket counter ends the next look")
def test_z71_unusable_counter_after_open(camera):
    c = camera
    c.j.execute("update intake set given=?", (2**63 - 1,))
    c.j.commit()
    c.reopen()
    c.path.write_bytes(bitmap(1))
    try:
        c.scan()
        answer = c.progress()["seen"]
    except ValueError as exc:
        assert "format code" in str(exc)
        answer = str(exc)
    with expect():
        assert answer == 1


@finding("Z72 the last field of an interrupted copy is bound to SQLite without being read")
@pytest.mark.parametrize("value", [[], {}])
def test_z72_bad_link_flag_after_open(camera, value):
    c = camera
    c.mode = "marker"
    c.path.write_bytes(bitmap(1))
    c.path.with_suffix(".bmp.ready").touch()
    c.scan()
    spool, digest = c.j.execute("select spool,digest from arrivals").fetchone()
    assert spool and digest
    c.j.execute("update arrivals set spool=null,keeping=?", (json.dumps([spool, digest, value]),))
    c.j.commit()
    c.reopen()
    try:
        c.scan(6)
        answer = c.take()
    except sqlite3.ProgrammingError as exc:
        assert "binding" in str(exc)
        answer = str(exc)
    with expect():
        assert answer == 1


@finding("Z73 the status page takes the raw stored marker count")
@pytest.mark.parametrize("value", ["[]", "{}", "wrong", -1])
def test_z73_bad_marker_count(camera, value):
    camera.j.execute("insert or replace into watch_marker_count values(1,?)", (value,))
    camera.j.commit()
    result = watch_journal.snapshot(camera.root)
    assert result["seen"] == 0
    with expect():
        assert result["marker"] is None


@finding("Z74 a null done flag is restored as waiting after the count has been calculated")
def test_z74_null_done_and_first_reopened_count(camera):
    c = camera
    c.path.write_bytes(bitmap(1))
    c.scan()
    assert c.progress()["seen"] == 1
    c.j.execute("update arrivals set done=null")
    c.j.commit()
    c.reopen()
    status = c.progress()
    assert status["unsecured"] == 1
    with expect():
        assert status["seen"] == 1


@finding("Z75 malformed result JSON ends the picture read and copy label calculation")
@pytest.mark.parametrize("exit_name", ["picture", "copy"])
def test_z75_malformed_result_page(camera, exit_name):
    c = camera
    c.path.write_bytes(bitmap(1))
    c.scan()
    c.scan(6)
    assert c.take() == 1
    c.db.execute("""update photos set result='not JSON'""")
    c.db.commit()
    assert photo_tiles.recorded_digest(c.root, 1, c.db) == hashlib.sha256(bitmap(1)).hexdigest()
    try:
        if exit_name == "picture":
            item = photo_tiles.display_item(c.root, 1)
            outcome = item["verdict"] == "REVIEW" and item.get("reason") == stored_values.UNREADABLE
        else:
            label = inspection.watch_copy_label(c.root, c.db, 1, 255, recipe={}, project=None)
            outcome = label == live_copies.REVIEW
    except json.JSONDecodeError:
        outcome = False
    with expect():
        assert outcome


@pytest.mark.parametrize("value", [[], {}, 7, None, "wrong"])
@pytest.mark.parametrize("field", ["reason", "processingError", "verdict", "photoDigest", "receivedAt", "name"])
def test_damaged_result_does_not_promote_a_reject(camera, field, value):
    raw = dict(verdict="NG", verdictAtThreshold="NG")
    raw[field] = value
    camera.db.execute("insert into photos values(1,'part.bmp',?)", (json.dumps(raw),))
    camera.db.commit()
    photo_tiles.recorded_digest(camera.root, 1, camera.db)
    item = inspection.values(camera.db.execute("select *,null as decision from photos").fetchone())
    assert item["verdict"] in ("NG", "REVIEW")
    assert inspection.live_copy_label(item, {}, {}, 255) in (live_copies.REJECT, live_copies.REVIEW)
    if field != "processingError" or not isinstance(value, str):
        assert item["verdict"] == "NG"


@finding("Z76 an unrecognized processing error erases an explicit reject")
def test_z76_wrong_error_word_does_not_erase_reject():
    row = dict(id=1, name="part.bmp", result=json.dumps(dict(verdict="NG", verdictAtThreshold="NG")), decision=None)
    assert inspection.values(row)["verdict"] == "NG"
    row["result"] = json.dumps(dict(verdict="NG", verdictAtThreshold="NG", processingError="wrong_word"))
    item = inspection.values(row)
    label = inspection.live_copy_label(item, {}, {}, 255)
    with expect():
        assert (item["verdict"], label) == ("NG", live_copies.REJECT)


@finding("Z77 a deleted watch keeps its automatic pass in the list if the release lock opens")
def test_z77_old_deleted_watch_summary(tmp_path, monkeypatch):
    from backend.api.v2 import release_answers

    project = dict(project_dir=str(tmp_path))
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)
    summary = dict(mode="inspection", watch=dict(publication="settled"), counts=dict(OK=1), reviewCount=0)
    assert held_now._Watch(project, {}).signal("gone-1", {}, dict(input="folder:f")) == watch.NO_SIGNAL
    answer = release_answers.record(held_now.Held(project).deleted_run("gone", dict(summary=summary)))
    with expect():
        assert answer["counts"].get("OK", 0) == 0 and answer["reviewCount"] == 1


FIRST = "1eb724fa74f1403d8def1695837ec59bdf05b1fe"
SECOND = "9613fe3bc07bfb9f0d597f2ab9cae844ef5ed432"


def published(revision, module, names):
    """Use the two pinned versions' own input, reading and copying functions, without starting old servers."""
    from types import SimpleNamespace

    path = f"backend/api/v2/{module}.py"
    source = subprocess.run(["git", "show", f"{revision}:{path}"], cwd=Path(__file__).resolve().parents[2],
                            capture_output=True)
    if source.returncode:
        pytest.skip("The published commit is missing in this checkout")
    assert b"recordsPhotoDigests" not in source.stdout and b"photoDigest" not in source.stdout
    tree = ast.parse(source.stdout)
    tree.body = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name in names]
    values = dict(vars(inspection if module == "inspection" else watch), __package__="backend.api.v2", Image=Image)
    exec(compile(tree, path, "exec"), values)
    return SimpleNamespace(**values)


@contextmanager
def output(folder):
    folder.mkdir()
    fd = os.open(folder, os.O_DIRECTORY)
    try:
        yield fd
    finally:
        os.close(fd)


@pytest.mark.parametrize("revision", [FIRST, SECOND], ids=["04", "17"])
@pytest.mark.parametrize("mode", ["upload", "folder", "watch"])
def test_published_photo_and_copies(site, tmp_path, revision, mode, monkeypatch):
    from backend.api.v2 import image_cache, inspection_retention

    if revision == SECOND:
        # The later release used its own retention marker on a copy. Keep retention off in this fixture.
        retention = published(revision, "inspection_retention", {"mark_copy", "retention_days"})
        monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "0")
        monkeypatch.setattr(inspection_retention, "mark_copy", retention.mark_copy, raising=False)
    old = published(revision, "inspection", {
        "_stage_photos", "values", "photo", "category", "failed", "checked_result", "live_copy_label",
        "copy_watch_results", "copy_photo_name", "copy_file", "sorted_copy", "_copy_plan", "_copy_label",
        "copy_folder_name", "child_directory",
    })
    url, file, _ = site.start(mode)
    if mode == "watch":
        site.api.post(url + "/cancel").raise_for_status()
        until(lambda: site.api.get(url).json().get("state") == "aborted")
    data, = site.judged
    stage = tmp_path / "old"
    stage.mkdir()
    with closing(sqlite3.connect(":memory:")) as writer, inspection.connection(file.parent) as db:
        writer.row_factory = sqlite3.Row
        writer.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        if mode == "watch":
            scanner = published(revision, "watch", {"initialize", "ensure_activity", "marked", "_record_waiting", "scan"})
            scanner.initialize(writer)
            options = dict(publication="settled", quietSeconds=0, temporaryPattern="*.tmp", maxAttempts=3)
            for _ in range(2):
                scanner.scan(stage, writer, site.inbox, options, {".bmp"}, 10**6)
            digest, = writer.execute("select digest from snapshots").fetchone()
            assert digest == hashlib.sha256(data).hexdigest()
            db.execute("update snapshots set digest=?,copied=0", (digest,))
        else:
            old._stage_photos(writer, stage, [("a.bmp", io.BytesIO(data))])
        assert (stage / "1").read_bytes() == data
        assert writer.execute("select result from photos").fetchone()[0] is None
        # Stand-in prediction as serialized by the two releases. Retain the harness's current page and ledger.
        result = json.dumps(dict(verdict="REVIEW", reason="low_confidence", boxes=[], confidence=.5))
        writer.execute("update photos set result=? where id=?", (result, 1))
        assert old.photo(writer, 1)["verdict"] == "REVIEW"
        spec = json.loads(db.execute("select spec from run").fetchone()[0])
        spec.pop("recordsPhotoDigests")
        db.execute("update run set spec=?", (json.dumps(spec),))
        db.execute("update photos set name=?,result=?", writer.execute("select name,result from photos").fetchone())
        db.commit()

    assert site.api.get(url + "/photos").raise_for_status().json()["items"][0]["verdict"] == "REVIEW"
    assert image_cache.judged_bytes(file.parent, 1) == data
    preview = site.api.get(url + "/photos/1/image").raise_for_status()
    assert preview.content == inspection.render_image(file.parent, dict(id=1), 2048, False, data=data)
    site.api.post(url + "/copy", json=dict(folder="out")).raise_for_status()
    folders = [site.out, tmp_path / "returned"]
    with output(folders[-1]) as fd:
        if revision == FIRST:
            old.sorted_copy(file.parent, file.parent.name, "out", fd)
        else:
            old.sorted_copy(file.parent, "out", fd, project_name="검사", unprocessed=0)
    with inspection.connection(file.parent) as db:
        assert old.photo(db, 1)["verdict"] == "REVIEW"
        if mode == "watch":
            folders.extend((tmp_path / "new-live", tmp_path / "old-live"))
            with output(folders[-2]) as fd:
                inspection.copy_watch_results(file.parent, db, fd, opened=None, recipe=spec)
            db.execute("update snapshots set copied=0")
            db.commit()
            with output(folders[-1]) as fd:
                old.copy_watch_results(file.parent, db, fd)
    for folder in folders:
        assert [(p.parent.name, p.read_bytes()) for p in folder.rglob("*.bmp")] == [("재검", data)]


@finding("Z78 a damaged deadline in a running watch ends its next scan")
def test_z78_damaged_deadline_after_start(camera):
    c = camera
    c.path.write_bytes(bitmap(3))
    c.scan()
    assert c.progress()["unsecured"] == 1
    c.j.execute("update arrivals set due=null")
    c.j.commit()
    try:
        c.scan(6)
        answer = c.progress()["seen"]
    except TypeError as exc:
        assert "not supported" in str(exc)
        answer = str(exc)
    with expect():
        assert answer == 1


@finding("Z79 a missing publication key stops reconstruction of a watch decision")
def test_z79_missing_publication_when_rebuilding(site):
    url, file, _ = site.start("watch")
    site.api.post(url + "/cancel").raise_for_status()
    until(lambda: site.api.get(url).json().get("state") == "aborted")
    with inspection.connection(file.parent) as db:
        spec = stored_values.run_spec(db)
        assert decision_records.derive(db, file.parent, "p", spec, 1)["publication"] == "settled"
        del spec["watch"]["publication"]
        assert watch.without_signal(spec)
        try:
            record = decision_records.derive(db, file.parent, "p", spec, 1)
            answer = record["verdict"]
        except KeyError as exc:
            assert exc.args == ("publication",)
            answer = None
    with expect():
        assert answer == "재검"


@finding("Z80 an invalid hash in the ledger replaces the recorded digest when rebuilding")
def test_z80_bad_previous_hash(site):
    _, file, _ = site.start("upload")
    expected = hashlib.sha256(file.read_bytes()).hexdigest()
    with inspection.connection(file.parent) as db:
        spec = stored_values.run_spec(db)
        assert photo_tiles.recorded_digest(file.parent, 1, db) == expected
        assert decision_records.derive(db, file.parent, "p", spec, 1)["photoHash"] == expected
        assert db.execute("""update mes.decisions set body=json_set(body,'$.photoHash','wrong')""").rowcount == 1
        actual = decision_records.derive(db, file.parent, "p", spec, 1)["photoHash"]
        db.rollback()
    with expect():
        assert actual == expected


@pytest.mark.parametrize("bad", [[], {}, 7, None, "wrong"])
def test_bad_publication_is_no_signal(tmp_path, bad):
    project = dict(project_dir=str(tmp_path))
    old_run(project, "run", bad)
    assert watch.without_signal(dict(watch=dict(publication=bad)))
    assert held_now._Watch(project, {}).signal("run-1", dict(withoutSignal=bad), None) == watch.NO_SIGNAL
