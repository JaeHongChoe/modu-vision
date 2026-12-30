"""One receipt and one expiry record for the same file, including repairs that happen after a timeout."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
import os
from pathlib import Path
from threading import Event
import time
from types import SimpleNamespace

import pytest

from backend.api.v2 import live_copies as move_files
from backend.api.v2 import (
    copy_records, decision_records, inspection, inspection_folders, inspection_retention, live_copies, store,
)
from backend.tests.test_copy_folders_follow_2026_12_23 import (  # noqa: F401
    KINDS, PASS, REJECT, REVIEW, a_round_of_the_loop, floor, stored_evaluation_pass, team, unreadable,
)
from backend.tests.test_copy_retention_2026_12_22 import Installation, opened


@pytest.fixture
def day(floor, monkeypatch):  # noqa: F811
    server = Installation(Path(floor.project["project_dir"]).parent)
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "1")
    server.in_force(days=1, after=time.time())
    return server


def check(day, patch, stop=lambda: False):
    row, = [entry for entry in day.folders() if entry["output"]]
    with patch.context() as later:
        later.setattr(inspection_retention, "time", SimpleNamespace(time=lambda: time.time() + 2 * 86400,
                                                                    monotonic=time.monotonic))
        return inspection_retention.check(day.request, day.data, row, [], inspection_retention.rule(day.data), stop)


def stop_while_busy(day, patch):
    """A paused rename or its pending record makes the check wait. It still answers a stop."""
    calls = []

    def stop():
        calls.append(True)
        return len(calls) >= 3

    report = check(day, patch, stop)
    assert len(calls) >= 3 and not report["removed"]
    assert report["left"] == ({"unconfirmed": 1} if report.get("question") else {})


def recorded(day, folder):
    copy_records._writer.submit(lambda: None).result(30)
    path, = day.recorded()
    assert Path(path).parent.name == folder
    return path


def expires(day, floor, folder, patch):
    path = floor.out / recorded(day, folder)
    assert path.is_file()
    other = path.with_name("다른 사진.png")
    other.write_bytes(path.read_bytes())
    kept = {p: p.read_bytes() for p in floor.out.rglob("*") if p.is_file() and p != path}
    report = check(day, patch)
    if question := report.get("question"):
        # The clock jumped by two whole periods. Nothing goes until the administrator confirms.
        assert not report["removed"] and report["left"] == {"unconfirmed": 1}
        assert question["count"] == 1 and path.is_file()
        row, = [entry for entry in day.folders() if entry["output"]]
        with copy_records.connection(day.data) as db:
            copy_records.answer(db, row["id"], row["output"], question, "admin")
        report = check(day, patch)
    assert report["removed"] == 1, report
    assert not path.exists() and day.recorded() == []
    assert {p: p.read_bytes() for p in floor.out.rglob("*") if p.is_file()} == kept


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("first,second,where", [("OK", None, REVIEW), ("OK", "NG", REJECT),
                                               (None, "OK", PASS), ("NG", None, REVIEW)])
def test_expiry_follows_the_verdict(day, floor, monkeypatch, kind, first, second, where):  # noqa: F811
    part = floor.copied(kind)
    if first:
        floor.say(part, first)
        floor.check(part, PASS if first == "OK" else REJECT)
    floor.say(part, second)
    floor.check(part, where)
    expires(day, floor, where, monkeypatch)


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("back", [False, True])
def test_expiry_follows_the_settings_hold_and_its_end(day, floor, monkeypatch, kind, back):  # noqa: F811
    part = floor.copied(kind)
    floor.say(part, "OK")
    floor.check(part, PASS)
    with monkeypatch.context() as patch:
        unreadable(patch)
        a_round_of_the_loop(floor.project)
        a_round_of_the_loop(floor.project)
        assert floor.files(part.run) == [(part.pid, REVIEW)]
        recorded(day, REVIEW)
        if not back:
            expires(day, floor, REVIEW, monkeypatch)
            return
    a_round_of_the_loop(floor.project)
    floor.check(part, PASS)
    expires(day, floor, PASS, monkeypatch)


@pytest.mark.parametrize("kind", KINDS)
def test_a_late_pass_taken_out_again_expires(day, floor, monkeypatch, kind):  # noqa: F811
    part = floor.copied(kind)
    path = floor.out / recorded(day, REVIEW)
    began, resume, landed, replace = Event(), Event(), Event(), move_files._rename

    def late(src, src_dir_fd, dst, dst_dir_fd, file=None):
        if dst == path.name and not began.is_set():
            began.set()
            assert resume.wait(30)
            replace(src, src_dir_fd, dst, dst_dir_fd, file)
            landed.set()
            return
        replace(src, src_dir_fd, dst, dst_dir_fd, file)

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "LOCKED_SECONDS", .25)
        patch.setattr(move_files, "_rename", late)
        try:
            floor.say(part, "OK")
            assert began.wait(10)
            # The comparison holds the copy under its private name. A check must leave it there.
            assert floor.on_its_way(part)
            stop_while_busy(day, patch)
            assert not path.exists() and floor.on_its_way(part)
            floor.say(part, "NG")
        finally:
            resume.set()
            live_copies.settle(floor.project, retry=True, wait=None, join=True)
    assert landed.is_set()
    floor.check(part, REJECT)
    expires(day, floor, REJECT, monkeypatch)


def test_a_withdrawn_pass_is_settled_before_its_copy_record_is_written(day, floor, monkeypatch):  # noqa: F811
    part = floor.copied("watch")
    floor.say(part, "OK")
    floor.check(part, PASS)
    old = recorded(day, PASS)
    busy, resume, moved = Event(), Event(), copy_records.moved

    def delayed(*args):
        busy.set()
        assert resume.wait(30)
        moved(*args)

    monkeypatch.setattr(copy_records, "moved", delayed)
    try:
        floor.say(part, "NG")
        floor.check(part, REJECT)
        assert busy.wait(10)
        with decision_records.connection(store.v2_dir(floor.project)) as db:
            assert db.execute("select state from mes.live_copy_returns where run=?", (part.id,)).fetchone()[0] == "moved"
        stop_while_busy(day, monkeypatch)
        monkeypatch.setattr(inspection_retention, "COUNT_SECONDS", .1)
        start = time.monotonic()
        with pytest.raises(inspection_retention.CopiesUnknown, match="제한 시간"):
            inspection_retention.existing_copies(day.request, time.time(), lambda _: False)
        assert time.monotonic() - start >= .1
        assert day.recorded() == [old]  # forget_missing must wait too
    finally:
        resume.set()
    expires(day, floor, REJECT, monkeypatch)


def test_a_late_publication_keeps_its_original_write_time(day, floor, monkeypatch):  # noqa: F811
    stage, snapshot, name = ".stage", "묶음", "1-사진.png"
    dest = floor.out / stage / REVIEW
    dest.mkdir(parents=True)
    source = floor.inbox / name
    source.write_bytes(b"one")
    began, resume, ended, rename = Event(), Event(), Event(), os.rename

    def late(src, dst, **kwargs):
        if src == stage and dst == snapshot:
            began.set()
            assert resume.wait(20)
        rename(src, dst, **kwargs)

    with (inspection_folders.registered(day.request, "output", "sorted") as output,
          opened(dest) as fd, monkeypatch.context() as patch):
        written = inspection.copy_file(source, fd, name)
        patch.setattr(live_copies, "LOCKED_SECONDS", .25)
        patch.setattr(os, "rename", late)
        records = copy_records.Output(day.request, "sorted", *output, output.registration)
        try:
            with pytest.raises(live_copies.NoAnswer), copy_records.Publication(records, output[1]) as publication:
                live_copies.show(output[1], "sorted", stage, snapshot, ended.set, output, None,
                                 publication.rename([(f"{snapshot}/{REVIEW}/{name}", written)]))
            assert began.is_set() and not day.recorded()
        finally:
            resume.set()
            assert ended.wait(10)
    recorded(day, REVIEW)
    with copy_records.connection(day.data) as db:
        assert db.execute("select written_at from copies").fetchone()[0] == written.at
    expires(day, floor, REVIEW, monkeypatch)


@pytest.mark.parametrize("replaced", [False, True], ids=["original", "same bytes under a new file number"])
def test_the_record_follows_a_move_between_publication_and_receipt(day, floor, monkeypatch, replaced):  # noqa: F811
    part = floor.copied("sorted")
    path = floor.out / recorded(day, REVIEW)
    # A second copy under a different snapshot. The first one stays where the inspection put it.
    day.in_force(days=1, after=time.time())
    stage, snapshot = ".stage", "사본"
    dest = floor.out / stage / PASS
    dest.mkdir(parents=True)
    with inspection_folders.registered(day.request, "output", "sorted") as output, opened(dest) as fd:
        written = inspection.copy_file(path, fd, path.name)
        records = copy_records.Output(day.request, "sorted", *output, output.registration)
        with copy_records.Publication(records, output[1]) as publication:
            live_copies.show(output[1], "sorted", stage, snapshot, None, output, None,
                             publication.rename([(f"{snapshot}/{PASS}/{path.name}", written)]))
            if replaced:
                from backend.tests.test_replaced_copy_2026_12_25 import saved_again
                other = saved_again(floor.out / snapshot / PASS / path.name, path.read_bytes())
                assert other != written.ino
            row = dict(folder="sorted", snapshot=snapshot, name=path.name, run=part.id, pid=part.pid, label=PASS,
                       output=live_copies.identity(output[1]), inside=live_copies.identity(fd), target=REVIEW)
            assert live_copies._move(floor.project, row, True) == (live_copies.MOVED, None, REVIEW)
            assert day.recorded() == [str(path.relative_to(floor.out))]
    copy_records._writer.submit(lambda: None).result(30)
    moved = floor.out / snapshot / REVIEW / path.name
    assert moved.read_bytes() == path.read_bytes()
    if replaced:
        # The bytes justify moving this file out of pass. The pending receipt belongs to a different file.
        assert moved.stat().st_ino == other
        assert str(moved.relative_to(floor.out)) not in day.recorded()
        assert not check(day, monkeypatch)["removed"]
        assert moved.read_bytes() == path.read_bytes()
        return
    assert day.recorded() == sorted(str(file.relative_to(floor.out)) for file in (moved, path))
    report = check(day, monkeypatch)
    if question := report.get("question"):
        assert not report["removed"] and report["left"] == {"unconfirmed": 1}
        assert question["count"] == 1 and moved.is_file() and path.is_file()
        row, = [entry for entry in day.folders() if entry["output"]]
        with copy_records.connection(day.data) as db:
            copy_records.answer(db, row["id"], row["output"], question, "admin")
        report = check(day, monkeypatch)
    assert report["removed"] == 1, report
    assert not moved.exists() and path.is_file()
    assert day.recorded() == [str(path.relative_to(floor.out))]


def test_a_missing_output_mark_stops_cleanup(day, floor, monkeypatch):  # noqa: F811
    floor.copied("sorted")
    path = floor.out / recorded(day, REVIEW)
    mark = floor.out / inspection_folders.MARK
    kept = mark.read_bytes()
    mark.unlink()
    report = check(day, monkeypatch)
    assert report["error"] and not report["removed"] and path.exists()
    mark.write_bytes(kept)
    expires(day, floor, REVIEW, monkeypatch)


def old_copies(day, floor, count):
    """Real files recorded in the registered folder, already two days old."""
    source = floor.inbox / "photo.png"
    source.write_bytes(b"photo")
    folder = floor.out / REVIEW
    folder.mkdir(exist_ok=True)
    day.in_force(days=1, after=0)
    old = time.time() - 2 * 86400
    with inspection_folders.registered(day.request, "output", "sorted") as output, opened(folder) as dest:
        records = copy_records.Output(day.request, "sorted", *output, output.registration)
        names = [f"{n:04}-photo.png" for n in range(count)]
        records.wrote([(f"{REVIEW}/{name}", replace(inspection.copy_file(source, dest, name), at=old)) for name in names])
    # The administrator has approved the expired batch. The tests exercise cleanup during publication.
    if count >= inspection_retention.MANY:
        with copy_records.connection(day.data) as db:
            copy_records.answer(db, output.registration, floor.out, dict(until=old, count=count), "admin")
    return source


@contextmanager
def publishing(day, floor, source):
    """One photo in each new snapshot, through the same thread and final rename as sorted_copy."""
    done, published = Event(), []

    def run():
        with inspection_folders.registered(day.request, "output", "sorted") as output:
            records = copy_records.Output(day.request, "sorted", *output, output.registration)
            while not done.wait(.025):
                stage, snapshot, name = ".publishing", f"new-{len(published)}", "1-photo.png"
                folder = floor.out / stage / REVIEW
                folder.mkdir(parents=True)
                with opened(folder) as fd:
                    written = inspection.copy_file(source, fd, name)
                path = f"{snapshot}/{REVIEW}/{name}"
                with copy_records.Publication(records, output[1]) as publication:
                    live_copies.show(output[1], "sorted", stage, snapshot, None, output, None,
                                     publication.rename([(path, written)]))
                published.append(path)

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(run)
        try:
            yield published
        finally:
            done.set()
            future.result(timeout=30)
    assert len(published) >= 3
    assert all((floor.out / path).read_bytes() == b"photo" for path in published)


def test_one_check_finishes_on_a_running_line(day, floor, monkeypatch):  # noqa: F811
    count = 350
    source = old_copies(day, floor, count)
    row, = [entry for entry in day.folders() if entry["output"]]
    digest, finished, waits = copy_records.digest, [], []

    def read(fd):
        time.sleep(.004)  # allow a publication to arrive while a photo is in hand
        result = digest(fd)
        finished.append(time.monotonic())
        return result

    with opened(floor.out) as fd:
        changes = copy_records.changes_for(fd)
    lock = changes.lock

    class ObservedLock:
        def acquire(self, *args, **kwargs):
            start, before = time.monotonic(), len(finished)
            got = lock.acquire(*args, **kwargs)
            if not args and not kwargs:  # the publisher, after it has declared itself a waiter
                waits.append((time.monotonic() - start, len(finished) - before))
            return got

        release = lock.release

    monkeypatch.setattr(copy_records, "digest", read)
    monkeypatch.setattr(changes, "lock", ObservedLock())
    limit = time.monotonic() + 180
    with publishing(day, floor, source) as published:
        result = inspection_retention.check(day.request, day.data, row, [floor.inbox], inspection_retention.rule(day.data),
                                            stop=lambda: time.monotonic() >= limit)
    print(f"expired={len(finished)} publications={len(published)} max_wait_ms={max(waits)[0] * 1000:.2f} "
          f"photos_while_waiting={max(n for _, n in waits)} load={os.getloadavg()}")
    assert result["removed"] == result["removedTotal"] == len(finished) == count
    assert not result.get("error") and not result["left"].get("unavailable")
    assert not list((floor.out / REVIEW).iterdir()) and day.recorded() == sorted(published)
    assert len(waits) == len(published) and max(n for _, n in waits) <= 1


def test_count_during_publications(day, floor, monkeypatch):  # noqa: F811
    count = 250
    source = old_copies(day, floor, count)
    there, looked = inspection_retention._there, []

    def look(fd, row):
        time.sleep(.002)
        looked.append(row["path"])
        return there(fd, row)

    monkeypatch.setattr(inspection_retention, "_there", look)
    before = time.time()
    with publishing(day, floor, source):
        assert inspection_retention.existing_copies(day.request, before, lambda _: False) == (count, count)
    assert len(looked) == count  # no restart for a publication


@pytest.mark.parametrize("word", ["OK", "NG"])
def test_count_restarts_when_a_record_crosses_the_cursor(day, floor, monkeypatch, word):  # noqa: F811
    part = floor.copied("watch")
    path = recorded(day, REVIEW)
    old_copies(day, floor, 6)
    there, moved = inspection_retention._there, []
    monkeypatch.setattr(inspection_retention, "BATCH", 2)

    def look(fd, row):
        if not moved and row["path"] == path:
            # A pass moves forward after it was counted (duplicate); a reject
            # moves backward before it was counted (omission).
            already = word == "OK" and there(fd, row)
            moved.append(path)
            floor.say(part, word)
            floor.check(part, PASS if word == "OK" else REJECT)
            copy_records._writer.submit(lambda: None).result(30)
            return already or there(fd, row)
        return there(fd, row)

    monkeypatch.setattr(inspection_retention, "_there", look)
    before = time.time()
    assert inspection_retention.existing_copies(day.request, before, lambda at: at > before - 86400) == (7, 6)
    assert moved and path not in day.recorded()


def test_a_second_waiter_is_not_forgotten(tmp_path):
    """A enters first and declines the rename. Give the check the lock before B can resume."""
    with opened(tmp_path) as fd:
        changes = copy_records.changes_for(fd)
        lock = changes.lock
        arrived, proceed, passed = Event(), Event(), Event()

        class OrderedLock:
            def acquire(self, *args, **kwargs):
                if not args and not kwargs and not arrived.is_set():
                    arrived.set()  # B announced itself but has not yet acquired the lock
                    assert proceed.wait(10)
                return lock.acquire(*args, **kwargs)

            release = lock.release

        changes.lock = OrderedLock()
        occurrences = []

        def second():
            with copy_records.Publication(None, fd) as publication, publication.rename([]):
                passed.set()

        def stop():
            occurrences.append(True)
            if len(occurrences) == 2:
                proceed.set()
                assert passed.wait(10)
            return False

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(second)
            try:
                assert arrived.wait(10)
                with copy_records.moving({"project_dir": tmp_path}, (tmp_path, fd)):
                    pass  # A, no rename
                assert changes.waiting()
                with changes.checking(stop) as revision:
                    assert revision is not None and passed.is_set()
                assert not changes.waiting()
            finally:
                proceed.set()
                future.result(timeout=10)


@pytest.mark.parametrize("forget", [False, True], ids=["expiry", "missing"])
def test_after_a_handover_the_check_reads_the_new_path(day, floor, monkeypatch, forget):  # noqa: F811
    """A copy leaves the unexamined tail and lands before this page. Hold its DB write too."""
    old_copies(day, floor, 4)
    row, = [entry for entry in day.folders() if entry["output"]]
    first, second, third, last = day.recorded()
    if forget:
        (floor.out / last).unlink()
    target = floor.out / REJECT
    target.mkdir()
    source = floor.out / third
    moved, busy, start, resume = copy_records.moved, Event(), Event(), Event()

    def slow_record(*args):
        busy.set()
        assert resume.wait(10)
        return moved(*args)

    def move():
        assert start.wait(10)
        with inspection_folders.registered(day.request, "output", "sorted") as opened_folder:
            with copy_records.moving(floor.project, opened_folder):
                source.rename(target / source.name)
                copy_records.renamed(REVIEW, source.name, REJECT, source.name)

    monkeypatch.setattr(copy_records, "moved", slow_record)
    monkeypatch.setattr(inspection_retention, "BATCH", 3)
    with opened(floor.out) as fd, copy_records.connection(day.data) as db, ThreadPoolExecutor(max_workers=1) as pool:
        changes = copy_records.changes_for(fd)
        future = pool.submit(move)
        stat, remove = os.stat, inspection_retention._remove

        def yield_after_first():
            start.set()
            deadline = time.monotonic() + 10
            while not changes.waiting():
                assert time.monotonic() < deadline
                time.sleep(.001)

        def stat_copy(path, *args, **kwargs):
            if path == first and not start.is_set():
                yield_after_first()
            return stat(path, *args, **kwargs)

        def remove_copy(*args):
            remove(*args)
            if not start.is_set():
                yield_after_first()

        def stop():
            if busy.is_set() and not resume.is_set():
                assert (target / source.name).exists()
                assert third in day.recorded()
                resume.set()
            return False

        try:
            if forget:
                monkeypatch.setattr(os, "stat", stat_copy)
                inspection_retention.forget_missing(db, row["id"], floor.out, fd, time.time(), stop)
            else:
                monkeypatch.setattr(inspection_retention, "_remove", remove_copy)
                result = inspection_retention.sweep(db, row["id"], floor.out, fd, time.time(), stop=stop, since=0)
                assert result.removed == 3 and not any(result.left.values())
                assert (target / source.name).is_file()  # the move went behind the cursor
                assert day.recorded() == [f"{REJECT}/{source.name}"]
                assert inspection_retention.sweep(db, row["id"], floor.out, fd, time.time(), since=0).removed == 1
            assert resume.is_set()
        finally:
            start.set()
            resume.set()
            future.result(timeout=10)
    expected = sorted([first, second, f"{REJECT}/{source.name}"]) if forget else []
    assert day.recorded() == expected
    assert (target / source.name).exists() is forget


def test_a_rename_passes_while_the_check_writes_private_names(day, floor):  # noqa: F811
    old_copies(day, floor, 3)
    row, = [entry for entry in day.folders() if entry["output"]]
    source = floor.out / day.recorded()[0]
    target = floor.out / REJECT
    target.mkdir()
    writing, renamed, seen = Event(), Event(), []

    def move():
        with inspection_folders.registered(day.request, "output", "sorted") as folder:
            assert writing.wait(10)
            with copy_records.moving(floor.project, folder):
                source.rename(target / source.name)
                copy_records.renamed(REVIEW, source.name, REJECT, source.name)
            renamed.set()

    def trace(statement):
        if statement.startswith("update copies set aside="):
            seen.append(True)
            if len(seen) == 2:  # the first UPDATE already holds the database write lock
                writing.set()
                seen.append(renamed.wait(5))

    with opened(floor.out) as fd, copy_records.connection(day.data) as db, ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(move)
        db.set_trace_callback(trace)
        result = inspection_retention.sweep(db, row["id"], floor.out, fd, time.time(), since=0)
        future.result(timeout=10)
    assert len(seen) >= 3 and all(seen)
    assert result.removed == 3 and not day.recorded() and not (target / source.name).exists()


@pytest.fixture
def line_output(tmp_path, monkeypatch):
    projects = tmp_path / "data" / "projects"
    projects.mkdir(parents=True)
    server = Installation(projects)
    server.request.app.state.inspection_shutdown = Event()
    output = tmp_path / "allowed" / "output"
    output.mkdir(parents=True)
    monkeypatch.delenv("MODU_INSPECTION_FOLDERS", raising=False)
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(output.parent))
    monkeypatch.setenv("MODU_INSPECTION_COPY_RETENTION_DAYS", "1")
    server.register("sorted", output=output)
    return server, SimpleNamespace(out=output, inbox=tmp_path, project={"project_dir": projects / "p"})


@contextmanager
def decisions_during_pass(server, line, monkeypatch, paths, *, missing=False):
    """Move the last recorded file after each 60 looks. Bound the run even on a broken cursor."""
    page = 23
    monkeypatch.setattr(inspection_retention, "BATCH", page)
    (line.out / PASS).mkdir()
    name = Path(paths[-1]).name
    moves, looks = [], []
    stat, remove = os.stat, inspection_retention._remove

    def move():
        source, target = (REVIEW, PASS) if (line.out / REVIEW / name).exists() else (PASS, REVIEW)
        with copy_records.moving(line.project, output):
            (line.out / source / name).rename(line.out / target / name)
            copy_records.renamed(source, name, target, name)

    def seen(path):
        looks.append(path)
        assert len(looks) < len(paths) + len(moves) * page, (len(looks), len(moves), len(paths))
        if len(looks) % 60 == 0:
            moves.append(pool.submit(move))
            deadline = time.monotonic() + 10
            while not changes.waiting():
                assert time.monotonic() < deadline
                time.sleep(.001)

    def inspect_path(path, *args, **kwargs):
        if kwargs.get("dir_fd") == output[1] and path in names:
            seen(path)
        return stat(path, *args, **kwargs)

    def inspect_file(fd, row, *args):
        if os.path.samestat(os.fstat(fd), os.fstat(output[1])):
            seen(row["path"])
        return remove(fd, row, *args)

    with (inspection_folders.registered(server.request, "output", "sorted") as output,
          ThreadPoolExecutor(max_workers=1) as pool, monkeypatch.context() as patch):
        changes = copy_records.changes_for(output[1])
        names = set(paths) | {f"{PASS}/{name}"}
        if missing:
            patch.setattr(os, "stat", inspect_path)
        else:
            patch.setattr(inspection_retention, "_remove", inspect_file)
        yield output
        for future in moves:
            future.result(timeout=10)
    print(f"rows={len(paths)} looks={len(looks)} moves={len(moves)} limit={len(paths) + len(moves) * page}")
    assert len(moves) >= 3 and len(looks) < len(paths) + len(moves) * page


def test_missing_pass_makes_progress_during_decisions(line_output, monkeypatch):
    server, line = line_output
    old_copies(server, line, 1000)
    paths = server.recorded()
    for path in paths[1::37]:
        (line.out / path).unlink()
    with decisions_during_pass(server, line, monkeypatch, paths, missing=True) as output:
        with copy_records.connection(server.data) as db:
            inspection_retention.forget_missing(db, output.registration, *output, time.time())
    existing = sorted(str(path.relative_to(line.out)) for path in line.out.rglob("*") if path.is_file())
    assert len(existing) == len(paths) - len(paths[1::37])
    assert server.recorded() == existing


def test_expiry_pass_makes_progress_during_decisions(line_output, monkeypatch):
    server, line = line_output
    old_copies(server, line, 440)
    paths = server.recorded()
    for path in paths[:320]:
        (line.out / path).write_bytes(b"changed")
    with decisions_during_pass(server, line, monkeypatch, paths):
        result = server.sweep("sorted")
    assert result.removed == 120 and result.left["changed"] == 320
    assert server.recorded() == paths[:320]
    assert all((line.out / path).read_bytes() == b"changed" for path in paths[:320])
    assert len([path for path in line.out.rglob("*") if path.is_file()]) == 320


def test_one_busy_output_does_not_hold_the_hourly_check(line_output, monkeypatch):
    server, line = line_output
    source = old_copies(server, line, 250)
    paths = server.recorded()
    for path in paths[:180]:
        (line.out / path).write_bytes(b"changed")
    other = line.out.parent / "another"
    other.mkdir()
    server.register("two", output=other)
    with opened(other) as fd:
        copy = inspection.copy_file(source, fd, "photo.png")
        server.records("two", fd).wrote([("photo.png", replace(copy, at=time.time() - 2 * 86400))])
    checks = inspection_retention.Checks(server.request.app)
    with decisions_during_pass(server, line, monkeypatch, paths):
        checks.run()
    reports = copy_records.copy_reports(server.request).items
    assert [(r.name, r.removed, r.error) for r in reports] == [("sorted", 70, None), ("two", 1, None)]
    assert server.recorded() == paths[:180] and not (other / "photo.png").exists()


def test_missing_pass_asks_for_a_stop_before_each_page(line_output, monkeypatch):
    server, line = line_output
    old_copies(server, line, 51)
    monkeypatch.setattr(inspection_retention, "BATCH", 10)
    questions = []
    with opened(line.out) as fd, copy_records.connection(server.data) as db:
        changes = copy_records.changes_for(fd)

        def stop():
            assert not changes.lock.locked()
            questions.append(True)
            return False

        inspection_retention.forget_missing(db, server.folders()[0]["id"], line.out, fd, time.time(), stop)
    assert 6 <= len(questions) <= 7


SNAPSHOT = "검사_복사 2026-12-26_120000"
PHOTO = "1-photo.png"


@contextmanager
def published_before_receipt(server, line):
    source = line.inbox / PHOTO
    source.write_bytes(b"photo")
    stage = ".publishing"
    folder = line.out / stage / REVIEW
    folder.mkdir(parents=True)
    with inspection_folders.registered(server.request, "output", "sorted") as output, opened(folder) as fd:
        records = copy_records.Output(server.request, "sorted", *output, output.registration)
        written = inspection.copy_file(source, fd, PHOTO)
        with copy_records.Publication(records, output[1]) as publication:
            live_copies.show(output[1], "sorted", stage, SNAPSHOT, None, output, None,
                             publication.rename([(f"{SNAPSHOT}/{REVIEW}/{PHOTO}", written)]))
            yield  # the file is visible, but the receipt has yet to release its record


def earlier_release(line, older):
    if older:
        folder = line.out / "이전"
        folder.mkdir()
        (folder / f"{'a' * 32}-1-old.png").write_bytes(b"old")
        return 1, ["이전"], True
    return 0, [], True


@pytest.mark.parametrize("older", [False, True])
def test_survey_waits_for_a_publication_record(line_output, older):
    server, line = line_output
    expected = earlier_release(line, older)
    asked, waiting = Event(), Event()

    def survey():
        def stop():
            if asked.is_set():
                waiting.set()
            return False

        with copy_records.connection(server.data) as db, opened(line.out) as fd:
            db.set_trace_callback(lambda statement: asked.set() if PHOTO in statement else None)
            return inspection_retention.survey(db, line.out, fd, stop)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with published_before_receipt(server, line):
            future = pool.submit(survey)
            assert waiting.wait(5) and not future.done()
        assert future.result(timeout=10) == expected


@pytest.mark.parametrize("older", [False, True])
def test_survey_checks_again_after_a_move_since_the_listing(line_output, monkeypatch, older):
    server, line = line_output
    expected = earlier_release(line, older)
    with published_before_receipt(server, line):
        pass
    walk, moved = os.fwalk, Event()

    def list_then_move(*args, **kwargs):
        for entry in walk(*args, **kwargs):
            if PHOTO in entry[2] and not moved.is_set():
                with inspection_folders.registered(server.request, "output", "sorted") as output:
                    assert not copy_records.changes_for(output[1]).lock.locked()
                    with copy_records.moving(line.project, output, SNAPSHOT):
                        target = line.out / SNAPSHOT / PASS
                        target.mkdir()
                        (line.out / SNAPSHOT / REVIEW / PHOTO).rename(target / PHOTO)
                        copy_records.renamed(REVIEW, PHOTO, PASS, PHOTO)
                copy_records._writer.submit(lambda: None).result(10)
                moved.set()
            yield entry

    monkeypatch.setattr(os, "fwalk", list_then_move)
    assert server.survey("sorted") == expected
    assert moved.is_set() and server.recorded() == [f"{SNAPSHOT}/{PASS}/{PHOTO}"]


@pytest.mark.parametrize("older", [False, True])
def test_upgrade_notice_reopens_records_after_the_walk(line_output, monkeypatch, older):
    server, line = line_output
    count, _, _ = earlier_release(line, older)
    walk = os.fwalk
    with copy_records.connection(server.data):
        pass  # the notice sees an empty store at first

    def while_publishing(*args, **kwargs):
        with published_before_receipt(server, line):
            yield from walk(*args, **kwargs)
        # The publication's record did not exist at any point inside the walk.

    monkeypatch.setattr(os, "fwalk", while_publishing)
    notice = inspection_retention.upgrade_notice(server.data)
    assert server.recorded() == [f"{SNAPSHOT}/{REVIEW}/{PHOTO}"]
    assert f"sorted · 기록이 없는 사본 {count}장 ·" in notice
    assert SNAPSHOT not in notice and PHOTO not in notice


def earlier_files(folder, count):
    folder.mkdir(exist_ok=True)
    for i in range(count):
        (folder / f"{'b' * 32}-{i}-old.png").write_bytes(b"old")


@pytest.mark.parametrize("two_outputs", [False, True])
def test_upgrade_notice_reserves_time_for_each_second_look(line_output, monkeypatch, two_outputs):
    server, line = line_output
    for i in range(15):
        earlier_files(line.out / f"old-{i:02}", 40)
    if two_outputs:
        other = line.out.parent / "other"
        earlier_files(other, 4)
        server.register("two", output=other)
    walk, elapsed = os.fwalk, 0

    def slow_walk(*args, **kwargs):
        nonlocal elapsed
        for entry in walk(*args, **kwargs):
            if "old-" in entry[0]:
                elapsed += 5
            yield entry

    monkeypatch.setattr(os, "fwalk", slow_walk)
    monkeypatch.setattr(inspection_retention, "time", SimpleNamespace(monotonic=lambda: elapsed))
    notice = inspection_retention.upgrade_notice(server.data)
    count = int(notice.split("sorted · 기록이 없는 사본 ")[1].split("장 이상")[0])
    # Five seconds per folder, with roughly two thirds of this output's time for the walk.
    low, high = (120, 160) if two_outputs else (280, 320)
    assert low <= count <= high
    if two_outputs:
        assert "two · 기록이 없는 사본 4장 ·" in notice


def test_upgrade_notice_only_counts_completed_second_looks(line_output, monkeypatch):
    server, line = line_output
    earlier_files(line.out, 300)
    original_stat, elapsed = os.stat, 0

    def slow_stat(path, *args, **kwargs):
        nonlocal elapsed
        if str(path).endswith("-old.png") and kwargs.get("dir_fd") is not None:
            elapsed += 1
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", slow_stat)
    monkeypatch.setattr(inspection_retention, "time", SimpleNamespace(monotonic=lambda: elapsed))
    notice = inspection_retention.upgrade_notice(server.data)
    assert "sorted · 기록이 없는 사본 60장 이상" in notice


def test_survey_asks_once_per_page_outside_the_lock(line_output, monkeypatch):
    server, line = line_output
    earlier_files(line.out / "older", 51)
    monkeypatch.setattr(inspection_retention, "BATCH", 10)
    questions, queries, opened_folders = [], [], []
    open_folder = inspection_retention._open_folder

    def count_opens(*args):
        opened_folders.append(True)
        return open_folder(*args)

    def stop():
        assert not changes.lock.locked()
        questions.append(True)
        return False

    def query(statement):
        if "from copies" in statement:
            queries.append(changes.lock.locked())

    monkeypatch.setattr(inspection_retention, "_open_folder", count_opens)
    with opened(line.out) as fd, copy_records.connection(server.data) as db:
        changes = copy_records.changes_for(fd)
        db.set_trace_callback(query)
        assert inspection_retention.survey(db, line.out, fd, stop) == (51, ["older"], True)
    assert 0 < len(questions) <= 20  # walk, before and after the query for each page
    assert len(queries) == 12 and not any(queries)
    assert len(opened_folders) == 6


def test_survey_yields_and_rechecks_the_rest_of_the_page(line_output, monkeypatch):
    server, line = line_output
    older = line.out / "older"
    earlier_files(older, 12)
    source = line.inbox / "source.png"
    source.write_bytes(b"new")
    with opened(older) as dest:
        written = inspection.copy_file(source, dest, ".new")
    original_stat, seen, at_rename = os.stat, [], []

    def publish(name):
        records = server.records("sorted", fd)
        with copy_records.Publication(records, fd) as publication:
            with publication.rename([(f"older/{name}", written)]):
                at_rename.append(len(seen))
                (older / ".new").replace(older / name)

    def look(path, *args, **kwargs):
        if str(path).endswith("-old.png") and kwargs.get("dir_fd") is not None:
            seen.append(path)
            if len(seen) == 1:
                other = next(file.name for file in older.glob("*-old.png") if file.name != path)
                futures.append(pool.submit(publish, other))
                deadline = time.monotonic() + 10
                while not changes.waiting():
                    assert time.monotonic() < deadline
                    time.sleep(.001)
        return original_stat(path, *args, **kwargs)

    futures = []
    with opened(line.out) as fd, ThreadPoolExecutor(max_workers=1) as pool:
        changes = copy_records.changes_for(fd)
        monkeypatch.setattr(os, "stat", look)
        assert server.survey("sorted") == (11, ["older"], True)
        futures[0].result(timeout=10)
    assert at_rename == [1] and len(set(seen)) == len(seen) == 11


@pytest.mark.parametrize("change", ["publication", "move"])
def test_survey_discards_a_page_changed_during_the_query(line_output, monkeypatch, change):
    server, line = line_output
    older = line.out / "older"
    earlier_files(older, 12)
    incoming = line.out / "incoming"
    incoming.mkdir()
    source = line.inbox / "source.png"
    source.write_bytes(b"new")
    with opened(incoming) as dest:
        written = inspection.copy_file(source, dest, "new.png")

    with inspection_folders.registered(server.request, "output", "sorted") as output:
        records = server.records("sorted", output[1])
        if change == "move":
            records.wrote([("incoming/new.png", written)])
        lookup, queries = inspection_retention._unrecorded, []

        def change_after_query(db, root, parts, names):
            result = lookup(db, root, parts, names)
            if parts == ("older",):
                queries.append(list(names))
                if len(queries) == 2:
                    # The result just read says this name has no record. It now belongs to another file.
                    name = result[-1]
                    before, after = incoming / "new.png", older / name
                    if change == "move":
                        with copy_records.moving(line.project, output):
                            before.replace(after)
                            copy_records.renamed("incoming", before.name, "older", name)
                    else:
                        with copy_records.Publication(records, output[1]) as publication:
                            with publication.rename([(f"older/{name}", written)]):
                                before.replace(after)
                    copy_records._writer.submit(lambda: None).result(10)
            return result

        monkeypatch.setattr(inspection_retention, "_unrecorded", change_after_query)
        assert server.survey("sorted") == (11, ["older"], True)
        assert len(queries) == 3 and queries[1] == queries[2]
