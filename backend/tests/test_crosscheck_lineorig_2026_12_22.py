"""Independent line-photo checks. ``Violation`` names the invariant each defect of the first version broke."""
from concurrent.futures import ThreadPoolExecutor
import errno
import json
from io import BytesIO
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import compare_readings, team_restore
from backend.api.v2 import decision_records, field_learning, lifecycle, line_inference, line_originals as photos, store
from backend.tests.test_api_v2 import create, png, relabel
from backend.tests.test_crosscheck_paths import line_pass
from backend.tests.test_line_originals import DEFAULTS, fresh, line, outcome, sha  # noqa: F401
from backend.tests.test_team_server import ORIGIN, login, team  # noqa: F401


class Violation(AssertionError):
    pass


def ledger(line, item):
    with decision_records.connection(store.v2_dir(line.project)) as db:
        return json.loads(db.execute("select body from mes.decisions where id=?", (item["decisionId"],)).fetchone()[0])


def candidate(line, item, revision=1):
    return line.field("candidates", decisionId=item["decisionId"], decisionRevision=revision, flagged=True)


def freeze(line, item, revision=1):
    did = item["decisionId"]
    return line.field("holdout", decisionIds=[did], decisionRevisions={did: revision})


def member_of(line, team, role):
    client = TestClient(team[0], base_url=ORIGIN)
    client.headers.update(login(client, "member"))
    uid = client.get("/api/session/me").json()["id"]
    with store.transaction(line.project) as state:
        state.update(accessMode="team" if role == "team" else "assigned",
                     projectRoles={uid: role} if role not in ("team", None) else {})
    return client


@pytest.mark.parametrize("error", [errno.ENOSPC, errno.EROFS, errno.ENOENT])
def test_failed_write_and_resend(line, monkeypatch, error, caplog):
    def broken(*args):
        raise OSError(error, "write failure")

    monkeypatch.setattr(photos, "_write", broken)
    name, part = "synthetic-marker.png", "synthetic-marker-part"

    def send(data):
        return line.api.post(line.base + "/models/operating/infer", params={"partId": part},
                             headers={"Authorization": "Bearer " + line.key, "Idempotency-Key": "retry"},
                             files={"file": (name, data, "image/png")})

    first = send(png(1))
    assert first.status_code == 200 and photos.drain()
    item = first.json()
    before = ledger(line, item)
    assert item["verdict"] == before["verdict"] == "재검"
    assert line.original(item)["reason"] == "write_failed"
    assert send(png(1)).json()["decisionId"] == item["decisionId"]
    assert send(png(2)).status_code == 409
    assert ledger(line, item) == before and line.photo(item).status_code == 404
    assert line.decide(item, "OK").status_code == 422
    assert not any("synthetic-marker" in r.message for r in caplog.records if r.name == photos.__name__)


def test_simultaneous_requests(line, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    evaluate = line_inference.evaluate

    def pause(*args):
        entered.set()
        assert release.wait(15)
        return evaluate(*args)

    monkeypatch.setattr(line_inference, "evaluate", pause)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(line.send, png(3), timeoutSeconds=20)
        try:
            assert entered.wait(10)
            second = line.send(png(4))
        finally:
            release.set()
        first = future.result()
    assert second["reasons"] == ["inference_busy"] and first["reasons"] != second["reasons"]
    assert photos.drain()
    for item, data in ((first, png(3)), (second, png(4))):
        assert ledger(line, item)["photoHash"] == sha(data)
        assert (line.folder / sha(data)).read_bytes() == data


def test_slow_writer_path_does_not_block_next_answer(line, monkeypatch):
    entered, release, committed = threading.Event(), threading.Event(), threading.Event()
    resolve, keep = Path.resolve, photos.keep

    def slow(path, *args, **kwargs):
        if threading.current_thread() is photos._writer.thread and not entered.is_set():
            entered.set()
            release.wait(20)
        return resolve(path, *args, **kwargs)

    def observe(project, item, data):
        if data == png(6):
            committed.set()
        return keep(project, item, data)

    monkeypatch.setattr(Path, "resolve", slow)
    monkeypatch.setattr(photos, "keep", observe)
    with ThreadPoolExecutor(1) as pool:
        try:
            line.send(png(5))
            assert entered.wait(5)
            future = pool.submit(line.send, png(6))
            assert committed.wait(10)
            with decision_records.connection(store.v2_dir(line.project)) as db:
                assert db.execute("select count(*) from mes.decisions").fetchone()[0] == 2
            try:
                future.result(timeout=1)
                stalled = False
            except TimeoutError:
                stalled = True
        finally:
            release.set()
        assert future.result()["verdict"] == "재검"
    if stalled:
        raise Violation("Second answer unavailable for one second after both commits")


def test_stalled_writer_bounds_queued_work(line, monkeypatch):
    # Scale the budget down. Count only retained bytes and tuple shells, ignoring strings and maps.
    budget = 4096
    monkeypatch.setattr(photos, "PENDING_BYTES", budget)
    release = threading.Event()
    monkeypatch.setattr(photos, "_store", lambda *args: release.wait(10))
    try:
        for i in range(100):
            data = png(i)
            photos.keep(line.project, dict(source="api", verdict="재검", decisionId=str(i), photoHash=sha(data)), data)
        with photos._writer.changed:
            held = photos._writer.bytes
            queued = sum(sys.getsizeof(job) for job in photos._writer.jobs)
        assert held <= budget
    finally:
        release.set()
        assert photos.drain()
    if queued > budget:
        raise Violation(f"Job tuples alone hold {queued} bytes for a {budget}-byte budget")


def test_undo_during_sweep(line, monkeypatch):
    item = line.confirmed(png(7))
    assert photos.drain()
    remove = photos._remove

    def interleave(project, db, digests, why):
        if sha(png(7)) in digests:
            assert line.decide(item, None, 1).json()["verdict"] == "재검"
        remove(project, db, digests, why)

    monkeypatch.setattr(photos, "_remove", interleave)
    photos.sweep(line.project, time.time() + 31 * photos.DAY)
    assert ledger(line, item)["verdict"] == "재검"
    assert line.queue()[0]["id"] == "line/" + item["decisionId"]
    if line.photo(item).status_code == 404:
        raise Violation("Review lost the photo after undo committed")


def test_pending_duplicate_survives_index_failure(line, monkeypatch):
    data = png(8)
    line.confirmed(data, partId="first")
    assert photos.drain()
    with monkeypatch.context() as patch:
        def unavailable(*args, **kwargs):
            raise sqlite3.OperationalError("readonly database")
        patch.setattr(photos, "_index", unavailable)
        item = line.send(data, partId="second")
        assert photos.drain()
    assert item["verdict"] == "재검" and line.photo(item).status_code == 200
    assert line.queue()[0]["id"] == "line/" + item["decisionId"]
    photos.sweep(line.project, time.time() + 31 * photos.DAY)
    if line.photo(item).status_code == 404:
        raise Violation("The only copy of a pending photo was deleted")


def test_exit_after_rename(line, monkeypatch):
    data = png(9)
    with monkeypatch.context() as patch:
        patch.setattr(photos, "keep", lambda *_: None)
        item = line.confirmed(data)
    # Terminate only the isolated writer process, at the real file/index boundary.
    script = """
import os, sys, time
from backend.api.v2 import line_originals as p, lifecycle
lifecycle.capacity = lambda *_: (10**12, 10**11, 10**9)
write = p._write
def exit_after_write(*args):
    write(*args)
    os._exit(37)
p._write = exit_after_write
p._store(dict(project_dir=sys.argv[1]), sys.argv[2], sys.argv[3], time.time(), sys.stdin.buffer.read(), None, p.REVIEW)
"""
    result = subprocess.run([sys.executable, "-c", script, str(line.project["project_dir"]),
                             item["decisionId"], sha(data)], input=data, timeout=60)
    assert result.returncode == 37 and (line.folder / sha(data)).read_bytes() == data
    assert ledger(line, item)["humanVerdict"] == "NG"
    monkeypatch.setattr(photos, "limit_bytes", lambda *a, **kw: 1)
    photos.sweep(line.project, time.time() + 365 * photos.DAY)
    if line.status()["photos"] == 0 and line.photo(item).status_code == 200:
        raise Violation("A photo older and larger than both limits is still served but counted as zero")


def test_interrupted_delete_then_restart(line, monkeypatch):
    item = line.confirmed(png(10))
    assert photos.drain()
    with monkeypatch.context() as patch:
        remove = photos._remove

        def interrupted(*args):
            remove(*args)
            if args[2]:
                raise InterruptedError

        patch.setattr(photos, "_remove", interrupted)
        patch.setattr(photos, "limit_bytes", lambda *a, **kw: 1)
        with pytest.raises(InterruptedError):
            photos.sweep(line.project)
    # Reopen the index with normal limits. The missing file is not expired yet.
    photos.sweep(line.project)
    assert line.photo(item).status_code == 404
    if line.status()["photos"] != 0:
        raise Violation("Status still counts one missing review file")


def test_shared_disk_reserve_includes_refusal_index(line, monkeypatch):
    projects = [line.project]
    from backend.tests.test_crosscheck_verdict import project_of
    app = line.api.app.state.core
    projects.append(project_of(app, create(line.api, "추가 검사")))
    minimum = 256 * 1024**2
    monkeypatch.setattr(lifecycle, "capacity", lambda *_: (10**10, minimum + 1, minimum))
    sizes = []
    for project in projects:
        data = png(11)
        for i in range(100):
            photos._store(project, str(i), sha(data), time.time(), data, None, photos.REVIEW)
        photos.sweep(project, time.time() + 365 * photos.DAY)
        index = photos.folder(store.v2_dir(project)) / photos.INDEX
        if index.exists():
            with photos._index(store.v2_dir(project)) as db:
                count = db.execute("select count(*) from uses where problem='disk_low'").fetchone()[0]
            if count == 100:
                sizes.append(index.stat().st_size)
    if sum(sizes) > 1:
        raise Violation(f"Refusal indexes took {sum(sizes)} bytes with only one byte above the reserve")


def test_undo_during_candidate_send(line, monkeypatch):
    item = line.confirmed(png(12), "OK")
    record = field_learning.record

    def interleave(*args, **kwargs):
        result = record(*args, **kwargs)
        assert line.decide(item, None, 1).json()["verdict"] == "재검"
        return result

    monkeypatch.setattr(field_learning, "record", interleave)
    sent = candidate(line, item)
    assert ledger(line, item)["verdict"] == "재검"
    if sent.status_code == 200:
        photo = store.read_state(line.project)["photos"][sent.json()["photoId"]]
        assert photo["label"] is None and photo["pendingLabel"] == "OK"
        raise Violation("Proposal carries the withdrawn OK")
    assert sent.status_code == 409


@pytest.mark.parametrize("first", ["training", "holdout"])
def test_same_part_two_views(line, first):
    a, b = [line.confirmed(png(i), partId="shared") for i in (13, 14)]
    assert ledger(line, a)["partId"] == ledger(line, b)["partId"] == "shared"
    if first == "holdout":
        assert freeze(line, b).status_code == 200
    sent = candidate(line, a)
    if sent.status_code == 409 and first == "holdout":
        return
    assert sent.status_code == 200
    pid = sent.json()["photoId"]
    relabel(line.api, line.pid, {"id": pid}, "NG").raise_for_status()
    if first == "training":
        result = freeze(line, b)
        if result.status_code == 409:
            return
        assert result.status_code == 200
    state = store.read_state(line.project)
    assert state["photos"][pid]["label"] == "NG"
    from backend.api.v2 import training_options
    assert training_options.apply_split(line.project, state, (1, 0, 0), 1)[pid] == "train"
    if sha(png(14)) in state["fieldHoldout"]:
        raise Violation("Same part in both sets")


def test_two_person_unsettled_and_dispute(line, team):
    inspector = member_of(line, team, "inspector")
    with store.transaction(line.project) as state:
        state.update(secondCheckPercent=100, secondCheckBlind=True)
    item = line.confirmed(png(15), "OK")
    did = item["decisionId"]
    for revision in (1, 2):
        assert ledger(line, item)["verdict"] == "재검"
        assert line.api.get(line.base + "/field/line-photos").json()["items"] == []
        assert candidate(line, item, revision).status_code == freeze(line, item, revision).status_code == 409
        if revision == 1:
            assert inspector.get(line.base + "/field/line-photos").json()["items"] == []
            assert inspector.get(line.base + "/line-originals/" + did).json()["state"] == "kept"
            shown, = inspector.get(line.base + "/review?kind=line").json()["items"]  # rc-guard-1: the number they see
            result = inspector.put(f"{line.base}/line-decisions/{did}/confirmation",
                                   json=dict(revision=shown["revision"], verdict="NG"))
            assert result.status_code == 200
    assert ledger(line, item)["lineSecondCheck"]["state"] == "disagreed"
    assert photos.drain()
    photos.sweep(line.project, time.time() + 31 * photos.DAY)
    assert line.photo(item).status_code == 200


def test_blind_candidate_does_not_identify_first_pass(line, team):
    inspector = member_of(line, team, "inspector")
    with store.transaction(line.project) as state:
        state.update(secondCheckPercent=100, secondCheckBlind=True)
    item = line.confirmed(png(16), "OK")
    did = item["decisionId"]
    row, = inspector.get(line.base + "/review?kind=line").json()["items"]
    assert row["revision"] != 1  # merged with rc-guard-1: the count of decisions is hidden from the second person too
    response = inspector.post(line.base + "/field/candidates", json=dict(decisionId=did, decisionRevision=row["revision"]))
    assert response.status_code in (403, 409)
    if response.json()["code"] == "second_check_pending":
        raise Violation("The response singles out the only verdict requiring a second reader")


def test_project_roles_and_scope(line, team):
    item = line.confirmed(png(17), partId="synthetic-part")
    assert photos.drain()
    did = item["decisionId"]
    paths = ["/line-originals", "/line-originals/" + did, "/field/line-photos", f"/line-decisions/{did}/photo"]
    for role in ("admin", "team", "manager", "inspector", "labeller", "viewer", None):
        client = line.api if role == "admin" else member_of(line, team, role)
        for path in paths:
            response = client.get(line.base + path)
            assert response.status_code == (200 if role else 404), (role, path)
            if path != "/field/line-photos" or not role:
                assert b"synthetic-part" not in response.content and b"part.png" not in response.content
        saved = client.put(line.base + "/line-originals/settings", json=DEFAULTS)
        assert saved.status_code == (200 if role == "admin" else 403 if role else 404)
    other = "/api/v2/projects/" + create(line.api, "다른 검사")
    for path in (paths[1], paths[-1]):
        assert line.api.get(other + path).status_code == 404
    assert line.api.get(other + paths[2]).json()["items"] == []


def test_backup_before_promotion(line, monkeypatch, tmp_path_factory):
    item = line_pass(line.project, monkeypatch, png(18), "original")
    assert photos.drain() and item["verdict"] == "합격"
    assert line.decide(item, "NG").status_code == 200
    assert line.decide(item, None, 1).json()["verdict"] == "재검"
    assert line.photo(item).status_code == 200
    root = line.folder.parents[3]
    output = tmp_path_factory.mktemp("recovery")
    archive, target = output / "copy.tar.gz", output / "restored"
    team_restore.migrate(root, str(root))
    team_restore.backup(root, archive)
    team_restore.restore(target, archive)
    directory = target / line.folder.parent.relative_to(root)
    with decision_records.connection(directory) as db:
        row = json.loads(db.execute("select body from mes.decisions where id=?", (item["decisionId"],)).fetchone()[0])
        assert row["verdict"] == "재검"
        if line_inference.kept_photo(db, row["photoHash"]) is None:
            raise Violation("Restored pending record lost the original before promotion")


def test_backup_reason_in_review_queue(line, monkeypatch):
    item = line_pass(line.project, monkeypatch, png(19), "returned")
    assert photos.drain()
    (line.passes / sha(png(19))).unlink()  # same index and absent file as after restore
    assert line.decide(item, "NG").status_code == 200
    assert line.decide(item, None, 1).json()["verdict"] == "재검"
    assert line.original(item)["reason"] == "missing_pass"
    row, = line.queue()
    if "백업" not in (row.get("originalNote") or ""):
        raise Violation("The detail page explains the missing pass, but review does not")


def test_replay_refuses_substitution(line):
    item = line.send(png(20))
    assert photos.drain()
    (line.folder / sha(png(20))).write_bytes(png(21))
    assert line.photo(item).status_code == 409
    seen = []
    compare_readings.replay(Path(line.project["project_dir"]), "model",
                            lambda name, data: seen.append(data) or {}, lambda _: None)
    if png(21) in seen:
        raise Violation("Replay scored bytes other than the ones judged")


def test_absent_ledger_during_cleanup(line):
    item = line.send(png(22))
    assert photos.drain() and line.queue()[0]["id"] == "line/" + item["decisionId"]
    db = line.folder.parent / decision_records.FILE
    hidden = db.with_suffix(".saved")
    db.rename(hidden)
    try:
        photos.sweep(line.project, time.time() + 31 * photos.DAY)
    finally:
        hidden.rename(db)
    assert ledger(line, item)["verdict"] == "재검"
    if line.photo(item).status_code == 404:
        raise Violation("Missing ledger made a waiting photo removable")


def test_legacy_and_new_bytes_match_or_fail_closed(line):
    data = png(23)
    item = line.send(data, partId="part-23")
    assert photos.drain()
    with decision_records.connection(store.v2_dir(line.project)) as db:
        db.execute("create table mes.field_images(digest text primary key, data blob not null)")
        db.execute("insert into mes.field_images values(?,?)", (sha(data), data))
    target = line.folder / sha(data)
    target.write_bytes(png(24))
    assert line.photo(item).status_code == 409
    target.unlink()
    assert line.photo(item).status_code == 200 and line.decide(item, "NG").status_code == 200
    assert freeze(line, item).status_code == 200
    assert (line.folder.parent / "field-holdout" / sha(data)).read_bytes() == data


def test_pass_files_still_present_until_sweep(line):
    line.passed(png(25))
    assert photos.drain()
    line.api.put(line.base + "/line-originals/settings", json=dict(DEFAULTS, passes=False)).raise_for_status()
    status = line.status()
    assert status["settings"]["passes"] is False
    assert status["passes"]["photos"] == len(list(line.passes.iterdir())) == 1
    assert status["passes"]["usedBytes"] == len(png(25))
    photos.sweep(line.project)
    assert line.status()["passes"]["photos"] == 0


def test_unscored_never_freezes(line):
    item = outcome(line, png(26), "busy")
    assert line.photo(item).status_code == 200
    assert freeze(line, item, 0).status_code == candidate(line, item, 0).status_code == 409
    assert not store.read_state(line.project).get("fieldHoldout")


def test_extensionless_photo(line):
    item = line.send(png(27), name="capture")
    assert line.decide(item, "NG").status_code == 200 and line.photo(item).status_code == 200
    sent = candidate(line, item)
    if sent.status_code == 422 and sent.json()["code"] == "no_images":
        raise Violation("The import rejects a verified PNG by filename")
    assert sent.status_code == 200


def test_truncated_photo(line):
    stream = BytesIO()
    Image.new("RGB", (256, 256), "grey").save(stream, "JPEG")
    data = stream.getvalue()[:-100]
    with Image.open(BytesIO(data)) as image, pytest.raises(OSError):
        image.load()
    item = outcome(line, data, "busy")
    assert item["verdict"] == "재검"
    if line.original(item)["state"] == "kept":
        api = TestClient(line.api.app, base_url=ORIGIN, raise_server_exceptions=False)
        api.headers.update(login(api, "admin"))
        response = api.get(f"{line.base}/line-decisions/{item['decisionId']}/photo")
        if response.status_code == 500:
            raise Violation("The file passed verification but the photo route failed during decode")
        assert response.status_code in (200, 409)


def test_backup_reports_missing_review_original(line, tmp_path_factory):
    pending = line.send(png(28))
    reject = outcome(line, png(29), "reject")
    assert photos.drain() and reject["verdict"] == "불합격"
    assert line.status()["photos"] == 2
    (line.folder / sha(png(28))).unlink()
    root = line.folder.parents[3]
    output = tmp_path_factory.mktemp("missing")
    archive, target = output / "copy.tar.gz", output / "restored"
    team_restore.migrate(root, str(root))
    try:
        report = team_restore.backup(root, archive)
        team_restore.restore(target, archive)
    except ValueError as error:
        assert "사진" in str(error)
        return
    directory = target / line.folder.parent.relative_to(root)
    assert (photos.folder(directory) / sha(png(29))).read_bytes() == png(29)
    assert photos.state_of(directory, pending).reason == "missing"
    if report["result"] == "succeeded" and not report.get("warnings"):
        raise Violation("No indication of the missing pending photo in a successful backup")
