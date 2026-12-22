"""Independent checks on exact line photos. Only the stated observation may be an expected failure."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import threading
import time

import pytest

from backend import kept_line_photos, team_restore
from backend.api.v2 import field_learning, lifecycle, line_originals as photos, store, training_options
from backend.tests.line_photos import damage
from backend.tests.test_api_v2 import png, relabel
from backend.tests.test_crosscheck_lineorig_2026_12_22 import Violation, candidate, freeze, ledger, member_of
from backend.tests.test_crosscheck_verdict import decide, terminal, upload
from backend.tests.test_line_originals import DEFAULTS, fresh, line, outcome, sha  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


def defect(reason):
    return pytest.mark.xfail(strict=True, raises=Violation, reason=reason)


@pytest.mark.parametrize("where", ["cold", "check", "confirm", "carried"])
def test_storage_barrier(line, monkeypatch, where):
    entered, release = threading.Event(), threading.Event()

    def stop():
        entered.set()
        assert release.wait(30)

    def send():
        return line.send(png(31))

    background = None
    if where == "cold":
        home = photos._home
        resolve = Path.resolve
        inside = threading.local()

        def cold(project):
            inside.handoff = threading.current_thread() is not photos._writer.thread
            try:
                return home(project)
            finally:
                inside.handoff = False

        def slow(path, *args, **kwargs):
            if getattr(inside, "handoff", False):
                stop()
            return resolve(path, *args, **kwargs)

        monkeypatch.setattr(photos, "_home", cold)
        monkeypatch.setattr(Path, "resolve", slow)
    elif where == "carried":
        run = upload(line.api, line.base, ["part.png"])
        assert decide(line.api, run, terminal(line.api, run), 1, "OK", 0).status_code == 200
        # ``carried.keep_line_photo`` is gone: this photo takes the same way as every other one, so that is where the
        # storage stands still now.
        original = photos._store

        def store_copy(*args):
            stop()
            return original(*args)

        monkeypatch.setattr(photos, "_store", store_copy)
        send = lambda: line.send(png())  # noqa: E731
    elif where == "check":
        line.confirmed(png(32))
        assert photos.drain()
        ask = photos._ask
        versions = []

        def slow_query(db, sql, *args):
            if sql == "pragma data_version":
                versions.append(sql)
                if len(versions) == 2:
                    stop()
            return ask(db, sql, *args)

        monkeypatch.setattr(photos, "_ask", slow_query)
        background = lambda: photos.sweep(line.project, time.time() + 31 * photos.DAY)  # noqa: E731
    else:
        old = line.send(png(33))
        assert photos.drain()
        read = Path.read_bytes

        def slow_read(path):
            if path == line.folder / sha(png(33)):
                stop()
            return read(path)

        monkeypatch.setattr(Path, "read_bytes", slow_read)
        background = lambda: line.decide(old, "NG").raise_for_status()  # noqa: E731
    with ThreadPoolExecutor(2) as pool:
        try:
            if background:
                work = pool.submit(background)
                assert entered.wait(10)
            request = pool.submit(send)
            if not background and not entered.wait(3):
                assert request.result(timeout=10)
                return
            try:
                request.result(timeout=1)
                blocked = False
            except TimeoutError:
                blocked = True
        finally:
            release.set()
        if background:
            work.result()
        item = request.result()
    assert item["verdict"] == ("합격" if where == "carried" else "재검")
    assert ledger(line, item)["verdict"] == item["verdict"]
    if blocked:
        raise Violation(f"{where} held the answer for over one second")


def test_dead_writer_at_capacity(line, monkeypatch):
    assert photos.drain()
    current = photos._writer
    writer = photos._Writer()
    monkeypatch.setattr(photos, "_writer", writer)
    monkeypatch.setattr(photos, "PENDING_BYTES", 2 * photos.JOB_BYTES)
    entered, release = threading.Event(), threading.Event()
    real = photos._store

    def stop(*args):
        entered.set()
        assert release.wait(20)
        raise SystemExit

    # End this one private test thread without an unhandled exception warning.
    run = writer.run

    def once():
        try:
            run()
        except SystemExit:
            return

    monkeypatch.setattr(writer, "run", once)
    monkeypatch.setattr(photos, "_store", stop)
    try:
        first = line.send(png(34))
        assert entered.wait(5)
        pending = [line.send(png(i)) for i in (35, 36)]
    finally:
        release.set()
    writer.thread.join(10)
    assert not writer.thread.is_alive() and len(writer.jobs) == 2
    monkeypatch.setattr(photos, "_store", real)
    last = line.send(png(37))
    assert all(row["verdict"] == "재검" for row in [first, *pending, last])
    try:
        if not writer.drain(1) and not writer.thread.is_alive():
            assert line.photo(pending[0]).status_code == 200
            assert not (line.folder / sha(png(35))).exists()
            raise Violation("Only RAM holds two originals, the dead writer will never dequeue them")
    finally:
        monkeypatch.setattr(photos, "_writer", current)


@pytest.mark.parametrize("kind", ["reject", "busy", "timeout", "error"])
@pytest.mark.parametrize("cause", ["period", "limit"])
def test_no_human_disposition(line, monkeypatch, kind, cause):
    item = outcome(line, png(40), kind)
    assert photos.drain() and line.photo(item).status_code == 200
    if cause == "limit":
        monkeypatch.setattr(photos, "limit_bytes", lambda *a, **kw: 1)
    photos.sweep(line.project, time.time() + (31 if cause == "period" else 0) * photos.DAY)
    row = ledger(line, item)
    assert row["verdict"] == ("불합격" if kind == "reject" else "재검") and not row.get("humanVerdict")
    # The documented rule (ruling on D-1): an automatic reject and a recheck without a score wait for nobody. Their
    # photo goes after the long period or for space, and how many went and why is written down.
    assert line.photo(item).status_code == 404
    reason = "expired" if cause == "period" else "space"
    assert line.original(item)["reason"] == reason
    assert line.status()["undecidedRemoved"] == [
        dict(kind="rejected" if kind == "reject" else "unscored", cause=reason, count=1)]


def test_pending_at_unlink(line, monkeypatch):
    item = line.confirmed(png(41))
    assert photos.drain()
    with store.transaction(line.project) as state:
        state.update(secondCheckPercent=100, secondCheckBlind=True)
    unlink = Path.unlink
    seen = []

    def after_proof(path, *args, **kwargs):
        if path == line.folder / sha(png(41)):
            assert path.read_bytes() == png(41)
            assert line.decide(item, None, 1).json()["verdict"] == "재검"
            answer = line.decide(item, "OK", 2, partChecked=True, note="직접 확인했습니다.")
            assert answer.status_code == 200
            seen.append(ledger(line, item)["lineSecondCheck"]["state"])
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", after_proof)
    photos.sweep(line.project, time.time() + 31 * photos.DAY)
    if seen == ["pending"] and line.photo(item).status_code == 404:
        raise Violation("Pending second check at physical deletion")


def test_remove_with_open_second_check(line):
    with store.transaction(line.project) as state:
        state.update(secondCheckPercent=100, secondCheckBlind=True)
    item = line.confirmed(png(42), "OK")
    assert ledger(line, item)["lineSecondCheck"]["state"] == "pending"
    assert photos.drain() and line.photo(item).status_code == 200
    path = line.folder / sha(png(42))
    undecided = line.send(png(142))
    assert undecided["verdict"] == "재검"
    # An administrator's deletion is explicit (ruling on D-5). It is not silent: it says what goes with the project.
    from backend.api.v2 import project_removal
    counts = project_removal.preview(line.project).counts()
    assert {key: counts[key] for key in ("inspections", "decisions", "pending", "failed", "secondChecks", "undecided")} == dict(
        inspections=0, decisions=2, pending=0, failed=0, secondChecks=1, undecided=1)
    response = line.api.delete(line.base)
    assert response.status_code == 200 and response.json()["complete"] and not path.exists()
    removed = response.json()["removed"]
    assert removed["secondChecks"] == 1 and removed["undecided"] == 1
    import json
    record, = (json.loads(row) for row in
               (Path(line.project["project_dir"]).parent / project_removal.RECORD).read_text().splitlines())
    assert record["project"] == line.pid and record["by"] == "admin"
    assert record["secondChecks"] == 1 and record["undecided"] == 1


def test_lost_cached_reference(line):
    data = png(43)
    line.confirmed(data, partId="a")
    item = line.send(data, partId="b")
    assert photos.drain() and photos.sweep(line.project) == 0
    with photos._index(line.folder.parent) as db:
        for table in ("named", "uses"):
            assert db.execute(f"delete from {table} where id=?", (item["decisionId"],)).rowcount == 1
    photos.sweep(line.project, time.time() + 31 * photos.DAY)
    assert ledger(line, item)["verdict"] == "재검"
    if line.photo(item).status_code == 404:
        raise Violation("Cached high-water mark concealed an incomplete digest map")


def test_pass_folder_alone(line):
    item = line.passed(png(44))
    assert photos.drain()
    shutil.rmtree(line.folder)
    assert line.photo(item).status_code == 200
    photos.sweep(line.project)
    if line.status()["passes"]["photos"] == 0:
        raise Violation("An accessible pass file has no row after cleanup")


def test_disk_reserve_after_missing_pass(line, monkeypatch):
    data = png(45) + b"padding" * 100
    line.passed(data)
    assert photos.drain()
    (line.passes / sha(data)).unlink()
    minimum = 256 * 1024**2
    monkeypatch.setattr(lifecycle, "capacity", lambda *_: (10**10, 2 * minimum, minimum))
    item = line.send(png(46))
    assert photos.drain()
    if (line.folder / sha(png(46))).exists():
        assert line.original(item)["state"] == "kept"
        raise Violation("The absent file freed no bytes but a new write used the reserve")


def test_retry_reason(line, monkeypatch):
    data = png(47)
    line.confirmed(data)
    assert photos.drain() and photos.sweep(line.project, time.time() + 31 * photos.DAY) == 1

    def full(*args):
        raise OSError(28, "full")

    monkeypatch.setattr(photos, "_write", full)
    item = line.send(data)
    assert photos.drain() and line.photo(item).status_code == 404
    assert line.status()["recentNotKept"][0]["reason"] == "write_failed"
    if line.original(item)["reason"] == "expired":
        assert line.queue()[0]["originalNote"] == photos.REASONS["expired"]
        raise Violation("A new failed write was reported as an expired original")

def archive_photo(line, tmp_path_factory):
    assert photos.drain()
    root = line.folder.parents[3]
    output = tmp_path_factory.mktemp("archive")
    archive, target = output / "copy.tar.gz", output / "restored"
    team_restore.migrate(root, str(root))
    report = team_restore.backup(root, archive)
    team_restore.restore(target, archive)
    receipt = (target / "backups" / team_restore.RESTORE_STATUS).read_text()
    return report, receipt, target / line.folder.parent.relative_to(root), archive


def test_pass_outside_pass_folder(line, tmp_path_factory):
    item = line.passed(png(50))
    assert photos.drain()
    digest = sha(png(50))
    (line.passes / digest).rename(line.folder / digest)
    photos.sweep(line.project)
    assert ledger(line, item)["verdict"] == "합격"
    _, _, directory, _ = archive_photo(line, tmp_path_factory)
    if kept_line_photos.file_bytes(directory, digest) == png(50):
        raise Violation("An automatic pass in the review folder survived backup and restore")


@pytest.mark.parametrize("loss", ["index", "refusal", "folder"])
def test_missing_before_archive(line, tmp_path_factory, monkeypatch, loss):
    if loss == "refusal":
        monkeypatch.setattr(photos, "limit_bytes", lambda *a, **kw: 1)
    item = line.send(png(51))
    assert photos.drain() and ledger(line, item)["verdict"] == "재검"
    if loss != "refusal":
        assert line.photo(item).status_code == 200
        if loss == "folder":
            shutil.rmtree(line.folder)
        else:
            (line.folder / sha(png(51))).unlink()
            (line.folder / photos.INDEX).unlink()
    assert line.photo(item).status_code == 404
    report, receipt, directory, _ = archive_photo(line, tmp_path_factory)
    assert kept_line_photos.file_bytes(directory, sha(png(51))) is None
    if not report["warnings"] and item["decisionId"] not in receipt:
        raise Violation("Neither receipt identifies the missing review photo")


def test_older_archive_never_overwrites_newer_bytes(line, tmp_path_factory):
    item = line.send(png(52))
    _, _, directory, archive = archive_photo(line, tmp_path_factory)
    assert kept_line_photos.file_bytes(directory, sha(png(52))) == png(52)
    newer = line.send(png(53))
    assert photos.drain()
    with pytest.raises(ValueError, match="이미 있습니다"):
        team_restore.restore(line.folder.parents[3], archive)
    for row in (item, newer):
        assert line.photo(row).status_code == 200


@pytest.mark.parametrize("page", ["queue", "training"])
def test_damaged_after_preview(line, page):
    item = line.send(png(54))
    if page == "training":
        assert line.decide(item, "NG").status_code == 200

    def offered():
        if page == "queue":
            row, = line.queue()
            return bool(row.get("originalUrl"))
        row, = line.api.get(line.base + "/field/line-photos").json()["items"]
        return row["originalAvailable"]

    assert photos.drain() and offered()
    damage(line.project, sha(png(54)))
    assert line.original(item)["reason"] == "changed"
    stale = offered()
    assert line.photo(item).status_code == 409
    if stale:
        raise Violation("The list offered a file which detail already reported as changed")


def test_original_read_error(line, monkeypatch):
    item = line.send(png(55))
    assert photos.drain()
    target = line.folder / sha(png(55))
    real = Path.read_bytes

    def denied(path):
        if path == target:
            raise PermissionError
        return real(path)

    monkeypatch.setattr(Path, "read_bytes", denied)
    assert line.photo(item).status_code == 404
    if line.original(item) == {"state": "kept", "message": None, "reason": None}:
        raise Violation("Unreadable original advertised without any explanation")


def blind(line, team, role):
    reader = member_of(line, team, role)
    with store.transaction(line.project) as state:
        state.update(secondCheckPercent=100, secondCheckBlind=True)
    return reader


@pytest.mark.parametrize("role", ["inspector", "viewer", "labeller"])
def test_blind_cursor(line, team, role):
    reader = blind(line, team, role)
    pending = line.send(png(56))
    marker = line.confirmed(png(57))
    did = pending["decisionId"]

    def page():
        response = reader.get(line.base + "/field/line-photos", params={"after": did})
        if response.status_code in (403, 422):
            return []
        assert response.status_code == 200
        return [entry["decision"]["decisionId"] for entry in response.json()["items"]]

    assert page() == []
    assert line.decide(pending, "OK").status_code == 200
    assert ledger(line, pending)["lineSecondCheck"]["state"] == "pending"
    if page() == [marker["decisionId"]]:
        raise Violation("Cursor moved past a confirmed reject only after a first OK")


@pytest.mark.parametrize("role", ["inspector", "viewer", "labeller"])
def test_blind_filtered_count(line, team, role):
    reader = blind(line, team, role)
    a, b = line.send(png(58)), line.send(png(59))
    assert line.decide(b, "OK").status_code == 200
    assert ledger(line, b)["lineSecondCheck"]["state"] == "pending"

    def find(**params):
        response = reader.get(line.base + "/decision-search", params=dict(q="part.png", **params))
        assert response.status_code == 200
        return {row["decisionId"] for row in response.json()["items"] if row["verdict"] == "재검"}

    if find() == {a["decisionId"], b["decisionId"]} and find(verdict="재검") == {a["decisionId"]}:
        raise Violation("Only the record with the first OK disappeared")


def test_blind_summary(line, team):
    reader = blind(line, team, "inspector")
    item = line.send(png(60))
    # Undecided photos of the line close the summary already, so the first OK changes nothing.
    before = reader.get(line.base + "/field")
    assert line.decide(item, "OK").status_code == 200
    response = reader.get(line.base + "/field")
    assert before.status_code in (200, 403)
    if before.status_code == 200 and response.status_code == 403 and response.json()["code"] == "blind_second_check":
        raise Violation("Only one decision exists, and a pending first OK changed access")


def train(line, item):
    sent = candidate(line, item)
    assert sent.status_code == 200, sent.text
    pid = sent.json()["photoId"]
    relabel(line.api, line.pid, {"id": pid}, "NG").raise_for_status()
    return pid


def verify_overlap(line, pid, digest):
    state = store.read_state(line.project)
    assert digest in state["fieldHoldout"]
    assert training_options.apply_split(line.project, state, (1, 0, 0), 1)[pid] == "train"
    if not field_learning.shares_a_part(line.project, state):
        raise Violation("Training and holdout contain views of the same part")


def test_retry_forgets_named_part(line):
    a = line.confirmed(png(61))
    b = line.confirmed(png(61), partId="paired")
    c = line.confirmed(png(62), partId="paired")
    pid = train(line, a)
    assert candidate(line, b).json()["photoId"] == pid
    assert candidate(line, a).json()["photoId"] == pid
    result = freeze(line, c)
    if result.status_code == 409:
        return
    assert result.status_code == 200
    verify_overlap(line, pid, sha(png(62)))


def test_holdout_deduplication(line):
    a = line.confirmed(png(63), partId="first")
    b = line.confirmed(png(63), partId="second")
    c = line.confirmed(png(64), partId="second")
    ids = [item["decisionId"] for item in (a, b)]
    result = line.field("holdout", decisionIds=ids, decisionRevisions=dict.fromkeys(ids, 1))
    if result.status_code == 409:
        return
    assert result.status_code == 200
    if candidate(line, c).status_code == 409:
        return
    verify_overlap(line, train(line, c), sha(png(63)))


def test_part_without_identifier(line):
    # Same synthetic part and pixels, different incoming file bytes.
    a = line.confirmed(png(65), name="front.png", bundleId="pair")
    data = png(65) + b"changed metadata"
    b = line.confirmed(data, name="front.png", bundleId="pair")
    assert ledger(line, a)["photoHash"] != ledger(line, b)["photoHash"]
    pid = train(line, a)
    result = freeze(line, b)
    if result.status_code == 409:
        return
    assert result.status_code == 200
    verify_overlap(line, pid, sha(data))


def test_wrong_supported_extension(line):
    item = line.confirmed(png(66), name="camera.jpg")
    pid = train(line, item)
    photo = store.read_state(line.project)["photos"][pid]
    assert photo["sha256"] == sha(png(66))
    if photo["name"].lower().endswith(".jpg"):
        raise Violation("PNG kept under a JPEG name")


def test_refusal_matrix_and_protected_review(line, team, monkeypatch):
    reader = blind(line, team, "inspector")
    items = [line.send(png(67)), line.confirmed(png(68), "OK"), outcome(line, png(69), "busy")]
    assert photos.drain()
    monkeypatch.setattr(photos, "limit_bytes", lambda *a, **kw: 1)
    assert photos.sweep(line.project) <= 1
    for item in items[:2]:
        assert line.photo(item).status_code == 200
    responses = set()
    for item in items:
        for revision in (None, 0, 1, 27):
            response = reader.post(line.base + "/field/candidates", json=dict(
                decisionId=item["decisionId"], decisionRevision=revision, flagged=False))
            assert response.status_code == 409
            body = response.json()
            responses.add((body["code"], body["message"]))
    assert len(responses) == 1 and next(iter(responses))[0] == "line_not_confirmed"


def test_promotion_with_conflicting_copies(line):
    data = png(70)
    line.passed(data)
    assert photos.drain()
    digest = sha(data)
    # The folders now both contain the name. Only the review copy is the original.
    (line.folder / digest).write_bytes(data)
    (line.passes / digest).write_bytes(png(71))
    item = line.send(data)
    assert photos.drain() and ledger(line, item)["verdict"] == "재검"
    if line.photo(item).status_code == 409 and (line.folder / digest).read_bytes() == png(71):
        assert not (line.passes / digest).exists()
        raise Violation("The intact review photo was replaced with the corrupted pass copy")


def test_unknown_files_use_capacity(line, monkeypatch):
    item = line.send(png(72))
    assert photos.drain()
    data = png(73) + bytes(2000)
    solitary = line.folder / sha(data)
    solitary.write_bytes(data)
    cap = len(data) + len(png(72))
    monkeypatch.setattr(photos, "limit_bytes", lambda *a, **kw: cap)
    photos.sweep(line.project)
    assert line.status()["check"]["unknownBytes"] == len(data)
    extra = line.send(png(74))
    assert photos.drain() and line.photo(item).status_code == 200
    if solitary.exists() and line.photo(extra).status_code == 200:
        assert sum(p.stat().st_size for p in line.folder.iterdir() if kept_line_photos.DIGEST.fullmatch(p.name)) > cap
        raise Violation("The store knowingly exceeds the project limit")


def test_conflicting_index_under_pressure(line, monkeypatch):
    item = line.confirmed(png(75))
    assert photos.drain()
    with photos._index(line.folder.parent) as db:
        db.execute("insert into uses values (?,?,?,null,?)", ("missing", sha(png(75)), time.time(), photos.REVIEW))
    monkeypatch.setattr(photos, "limit_bytes", lambda *a, **kw: 1)
    assert photos.sweep(line.project) == 0
    assert line.photo(item).status_code == 200
    check = line.status()["check"]
    if check["ledgerRead"] and not check["heldPhotos"] and not check["unknownPhotos"]:
        raise Violation("Conflicting index and ledger have no warning before age expiry")


def test_substituted_before_backup(line, tmp_path_factory):
    item = line.send(png(76))
    damage(line.project, sha(png(76)), png(77))
    assert line.photo(item).status_code == 409
    report, receipt, directory, _ = archive_photo(line, tmp_path_factory)
    if not report["warnings"] and item["decisionId"] not in receipt:
        assert kept_line_photos.file_bytes(directory, sha(png(76))) == png(77)
        raise Violation("The stored file was present but the judged original was missing")


def test_pass_failure_after_switch_off(line, monkeypatch):
    def full(*args):
        raise OSError(28, "full")

    monkeypatch.setattr(photos, "_write", full)
    item = line.passed(png(78))
    assert photos.drain() and line.original(item)["reason"] == "write_failed"
    line.api.put(line.base + "/line-originals/settings", json=dict(DEFAULTS, passes=False)).raise_for_status()
    assert line.status()["passes"]["recentNotKept"][0]["count"] == 1
    photos.sweep(line.project)
    if not line.status()["passes"]["recentNotKept"] and line.original(item)["reason"] == "hash_only":
        raise Violation("The last hour's failure and reason are gone")


def test_legacy_upgrade_and_replay(line, monkeypatch, tmp_path_factory):
    from backend import compare_readings
    from backend.api.v2 import decision_records

    data = png(79)
    with monkeypatch.context() as patch:
        patch.setattr(photos, "keep", lambda *_: None)
        item = line.send(data)
    with decision_records.connection(line.folder.parent) as db:
        db.execute("create table mes.field_images(digest text primary key, data blob not null)")
        db.execute("insert into mes.field_images values(?,?)", (sha(data), data))
    assert not line.folder.exists() and line.photo(item).status_code == 200
    newer = line.send(png(80))
    assert photos.drain()
    photos.sweep(line.project, time.time() + 365 * photos.DAY)
    assert line.photo(newer).status_code == line.photo(item).status_code == 200
    _, _, directory, _ = archive_photo(line, tmp_path_factory)
    assert {row[-1] for row in compare_readings.saved_photos(directory.parent)} == {data, png(80)}
    with decision_records.connection(directory) as db:
        db.execute("update mes.field_images set data=?", (png(81),))
    assert {row[-1] for row in compare_readings.saved_photos(directory.parent)} == {None, png(80)}


def test_blind_empty_reason(line, team):
    reader = blind(line, team, "inspector")
    item = line.send(png(82))

    def reasons():
        row, = reader.get(line.base + "/decisions").json()["items"]
        assert row["decisionId"] == item["decisionId"] and row["verdict"] == "재검"
        return row["reasons"]

    before = reasons()
    assert line.decide(item, "OK").status_code == 200
    assert ledger(line, item)["lineSecondCheck"]["state"] == "pending"
    if before and reasons() == []:
        raise Violation("Only the record with a pending first OK loses its reason")


def test_pass_in_review_folder_switch_off(line):
    data = png(83)
    item = line.passed(data)
    assert photos.drain()
    (line.passes / sha(data)).rename(line.folder / sha(data))
    (line.folder / photos.INDEX).unlink()
    line.api.put(line.base + "/line-originals/settings", json=dict(DEFAULTS, passes=False)).raise_for_status()
    photos.sweep(line.project)
    if line.status()["photos"] == 1 and line.photo(item).status_code == 200:
        raise Violation("A known automatic pass was adopted as review despite retention being off")


def test_reader_during_cleanup(line, monkeypatch):
    item = line.confirmed(png(84))
    assert photos.drain() and line.original(item)["state"] == "kept"
    target = line.folder / sha(png(84))
    read = Path.read_bytes
    opening, release = threading.Event(), threading.Event()

    def slow(path):
        if path == target:
            opening.set()
            assert release.wait(30)
        return read(path)

    monkeypatch.setattr(Path, "read_bytes", slow)
    with ThreadPoolExecutor(2) as pool:
        request = pool.submit(line.photo, item)
        try:
            assert opening.wait(10)
            cleanup = pool.submit(photos.sweep, line.project, time.time() + 31 * photos.DAY)
            try:
                cleanup.result(timeout=2)
            except TimeoutError:
                pass
        finally:
            release.set()
        response = request.result()
        cleanup.result()
    if not target.exists() and response.status_code == 404:
        raise Violation("An in-progress photo request lost the file between stat and read")
    assert response.status_code == 200


@pytest.mark.parametrize("role", ["inspector", "viewer", "labeller"])
def test_thumbnail_and_candidate_timing(line, team, role):
    from io import BytesIO
    from statistics import median
    from PIL import Image

    reader = blind(line, team, role)
    buf = BytesIO()
    Image.new("RGB", (2304, 64), "gray").save(buf, "PNG")
    item = line.send(buf.getvalue())
    assert photos.drain()
    did = item["decisionId"]
    timings, bodies, pixels = [], [], []
    for index in range(2):
        response = reader.get(f"{line.base}/line-decisions/{did}/photo")
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        with Image.open(BytesIO(response.content)) as image:
            assert image.width == (2048 if role == "viewer" else 2304)
            pixels.append(image.tobytes())
        elapsed = []
        for _ in range(6):
            start = time.perf_counter()
            answer = reader.post(line.base + "/field/candidates", json=dict(decisionId=did, decisionRevision=0))
            elapsed.append(1000 * (time.perf_counter() - start))
            assert answer.status_code == (403 if role == "viewer" else 409)
            bodies.append((answer.status_code, answer.json()["code"], answer.json()["message"]))
        timings.append(round(median(elapsed), 1))
        if index == 0:
            assert line.decide(item, "OK").status_code == 200
    assert len(set(bodies)) == 1 and pixels[0] == pixels[1]
    print("candidate median ms", role, timings)
