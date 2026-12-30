"""Jobs for an evaluation sheet. A writer between two pages must never produce a mixed sheet."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, timezone
import threading
import time

import pytest

from backend.api.v2 import evaluation_jobs as jobs, evaluation_records as records, evaluation_sheets as sheets, store
from backend.tests.test_evaluation_sheets import item, server  # noqa: F401


def preview(item):
    return item.api.get(item.base + "/evaluation-sheet-preview")


def status(item, job):
    response = item.api.get(item.base + "/jobs/" + job["id"])
    assert response.is_success, response.text
    return response.json()


def finished(item, job):
    end = time.monotonic() + 10
    while time.monotonic() < end:
        result = status(item, job)
        if result["state"] != "running":
            return result
        time.sleep(.02)
    pytest.fail("sheet never finished")


def test_save_freezes_the_preview_without_another_read(item, monkeypatch):
    item.add("NG")
    sheet = item.preview()
    monkeypatch.setattr(sheets, "figures", lambda *_: pytest.fail("recounted the preview"))
    saved = item.api.post(item.base + "/evaluation-sheets", json=dict(expected=sheet["inputs"]))
    assert saved.status_code == 201
    assert {k: saved.json()[k] for k in sheet} == sheet


def test_an_earlier_preview_cannot_save_a_later_one(item):
    item.add("NG")
    first = item.preview()
    item.add("NG", candidate=True)
    second = item.preview()
    assert second["misses"]["missedParts"] == 1
    stale = item.api.post(item.base + "/evaluation-sheets", json=dict(expected=first["inputs"]))
    assert stale.status_code == 409
    assert item.api.get(item.base + "/evaluation-sheets").json()["items"] == []


@pytest.mark.parametrize("during", ["share", "restart", "write"])
def test_a_slow_sheet_returns_a_receipt_between_pages(item, monkeypatch, during):
    item.add("NG", count=4)
    monkeypatch.setattr(records, "PAGE", 2)
    waiting, release = threading.Event(), threading.Event()
    pages, calls = records._pages, []

    def slow(*args):
        calls.append(1)
        for number, row in enumerate(pages(*args)):
            if number == 2 and len(calls) == 1:
                waiting.set()
                assert release.wait(12)
            yield row

    monkeypatch.setattr(records, "_pages", slow)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(preview, item)
        try:
            assert waiting.wait(10)
            if during == "share":
                second = pool.submit(preview, item)
            response = first.result(2)
            assert response.status_code == 202
            job = response.json()
            assert job["kind"] == "sheet" and status(item, job)["progress"]["read"] == 2
            if during == "share":
                assert second.result(2).json()["id"] == job["id"]
                assert calls == [1]
            elif during == "restart":
                with monkeypatch.context() as patch:
                    patch.setattr(jobs, "_instance", "after-restart")
                    failed = status(item, job)
                    assert failed["state"] == "failed" and "다시 시작" in failed["error"]
                assert item.api.get(item.base + "/evaluation-sheets").json()["items"] == []
            else:
                def write():
                    with store.project_lock(item.project):
                        item.add("NG", candidate=True)
                pool.submit(write).result(1)
                later = pool.submit(preview, item)
        finally:
            release.set()
        done = finished(item, job)
        if during == "write":
            assert done["state"] == "done" and done["result"]["selection"]["records"] == 5
            fresh = later.result(5)
            assert fresh.json().get("id") != job["id"]
            assert fresh.json()["selection"]["records"] == 5
        else:
            assert done["state"] == "done" and done["result"]["selection"]["records"] == 4
            assert item.preview() == done["result"]


def test_a_long_ledger_uses_bounded_pages_and_keeps_every_field(item, monkeypatch):
    before, = item.add("NG", partId="part", candidate=True)
    item.add(None, modelId="other", partId="part")
    item.add("OK", trial=True)
    item.clock += timedelta(days=2)
    item.add("NG", partId="part")
    item.add("OK", photoHash=before["photoHash"])
    item.add("NG", count=8)
    day = item.clock.astimezone().date()
    state = store.read_state(item.project)
    now = item.clock + timedelta(days=1)
    original = sheets.figures(item.project, state, day, day, now=now)
    monkeypatch.setattr(sheets, "IN_MEMORY", 2, raising=False)
    from backend.api.v2 import evaluation_newness
    monkeypatch.setattr(evaluation_newness, "stored", lambda *_: pytest.fail("loaded every photo"))
    assert sheets.figures(item.project, state, day, day, now=now) == original


def test_spooled_rows_match_the_scale_ledger_including_old_and_unreadable_records(item, monkeypatch):
    from backend.api.v2 import decision_records, evaluation_newness
    from backend.tests.test_scale_requests_2026_12_29 import earlier, line, put
    directory = store.v2_dir(item.project)
    now = item.clock + timedelta(days=4)
    with decision_records.connection(directory) as db:
        earlier(db)
        for i in range(5000):
            at = item.clock + timedelta(minutes=i // 4 * 4)
            row = line(f"photo-{i}", "재검", when=at.isoformat(), trial=i % 17 == 0,
                       model="other" if i % 29 == 0 else "unknown" if i % 31 == 0 else "model")
            row.update(policy=item.policy, partId=f"part-{i % 31}", photoHash=f"photo-{i % 133}")
            if i % 7 == 0:
                row["receivedAt"] = (at - timedelta(hours=5)).timestamp()
            if i % 19 == 0:
                row.update(verdict="건너뜀", source="watch", reasons=["duplicate_content"])
            if i % 23 == 0:
                row["time"] = at.astimezone(timezone(timedelta(hours=9))).isoformat()
            if i == 1200:
                row.update(policy=dict(reviewThreshold=.7), trial=True)
            if i == 2300:
                row.update(normalRevision=1, verdict="건너뜀", source="watch")
            if i == 4900:
                row.update(photoHash=[])
            put(db, row)
    evaluation_newness.put(item.project, {f"photo-{n}": (str(n), str(n % 80)) for n in range(133)})
    state = store.read_state(item.project)
    monkeypatch.setattr(sheets, "IN_MEMORY", 10000, raising=False)
    periods = [None, (now - timedelta(days=1)).date()]
    reference = [sheets.figures(item.project, state, day, day, now=now) for day in periods]
    monkeypatch.setattr(sheets, "IN_MEMORY", 2, raising=False)
    monkeypatch.setattr(evaluation_newness, "stored", lambda *_: pytest.fail("loaded every photo"))
    for day, original in zip(periods, reference):
        assert sheets.figures(item.project, state, day, day, now=now) == original


def test_notice_delivery_does_not_invalidate_the_sheet(item, monkeypatch):
    from backend.api.v2 import decision_records
    item.add("NG")
    sheet = item.preview()
    with decision_records.connection(store.v2_dir(item.project)) as db:
        db.execute("insert or replace into mes.notice_place values(1,'ready','',null)")
    monkeypatch.setattr(sheets, "figures", lambda *_: pytest.fail("delivery caused a recount"))
    saved = item.api.post(item.base + "/evaluation-sheets", json=dict(expected=sheet["inputs"]))
    assert saved.status_code == 201, saved.text
    assert {k: saved.json()[k] for k in sheet} == sheet


def test_a_locked_ledger_still_answers_with_a_receipt(item):
    from backend.api.v2 import decision_records
    item.add("NG")
    with ThreadPoolExecutor(1) as pool:
        with decision_records.connection(store.v2_dir(item.project)) as db:
            db.execute("begin exclusive")
            response = pool.submit(preview, item).result(2)
            assert response.status_code == 202
        done = finished(item, response.json())
        assert done["state"] == "done" and done["result"]["selection"]["records"] == 1


def test_random_writes_during_pages_match_a_quiet_count(item, monkeypatch):
    import random
    from datetime import datetime
    from backend.tests.test_crosscheck_evalsheet_2026_12_22 import action

    pages = records._pages
    monkeypatch.setattr(records, "PAGE", 3)
    item.add("OK", count=8)
    for seed in range(12):
        rng = random.Random(seed)
        run = f"{seed + 1:032x}"
        item.add("OK", source="run", runId=run, rowId=1, decisionId=run + "-1")
        a, b = item.add(None, count=2, candidate=True)
        action(item.project, a, "first", "NG")
        begun = threading.Event()
        release = threading.Event()

        def write():
            assert begun.wait(8)
            changes = [lambda: item.add(None), lambda: action(item.project, a, "first", None),
                       lambda: action(item.project, b, "first", "NG"), lambda: item.add("OK"),
                       lambda: item.add("OK", photoHash=b["photoHash"], modelId="older"),
                       lambda: item.deleted_run(run),
                       lambda: item.add("NG", time=(item.clock - timedelta(days=1)).isoformat())]
            rng.shuffle(changes)
            for change in changes:
                change()
            release.set()

        def racing(*args):
            # Ensure that at least the undo and the inspection deletion
            # affect already-read rows, even when they were on the last page.
            pending = {a["decisionId"], run + "-1"}
            for row in pages(*args):
                yield row
                pending.discard(row[1])
                if not pending and not begun.is_set():
                    begun.set()
                    assert release.wait(8)

        with ThreadPoolExecutor(1) as pool, monkeypatch.context() as patch:
            patch.setattr(records, "_pages", racing)
            patch.setattr(sheets, "IN_MEMORY", 5 if seed % 2 else 4096)
            writer = pool.submit(write)
            previewed = sheets.computed(item.project)
            writer.result()
        saved = item.api.post(item.base + "/evaluation-sheets", json=dict(expected=previewed.inputs.model_dump()))
        assert saved.status_code == 201, (seed, saved.text)
        state = store.read_state(item.project)
        _, rows, outside = sheets.load(item.project, state, saved.json()["id"])
        quiet, expected, rest = sheets.figures(item.project, state, now=datetime.fromisoformat(previewed.countedAt))
        previewed = previewed.model_copy(deep=True)
        previewed.inputs.previewId = None
        assert (previewed, rows, outside) == (quiet, expected, rest), seed


def test_a_continuous_line_does_not_starve_a_count_or_save(item, monkeypatch):
    item.add(None, count=30)
    stop, started, received = threading.Event(), threading.Event(), threading.Event()
    pages = records._pages
    monkeypatch.setattr(records, "PAGE", 3)

    def slow(*args):
        for n, value in enumerate(pages(*args)):
            if n == 3:
                started.set()
                assert received.wait(5)
            yield value

    def line():
        assert started.wait(8)
        n = 0
        while not stop.is_set():
            item.add(None, step=timedelta(seconds=1))
            n += 1
            received.set()
        return n

    monkeypatch.setattr(records, "_pages", slow)
    with ThreadPoolExecutor(2) as pool:
        writer = pool.submit(line)
        try:
            sheet = pool.submit(sheets.computed, item.project).result(12)
            assert sheet.selection.records > 30 and sheet.countedAt
            saved = item.api.post(item.base + "/evaluation-sheets", json=dict(expected=sheet.inputs.model_dump()))
            assert saved.status_code == 201, saved.text
            assert saved.json()["countedAt"] == sheet.countedAt
        finally:
            stop.set()
        assert writer.result() + 30 > sheet.selection.records


def test_unrelated_updates_allow_save_but_a_changed_answer_names_why(item):
    from backend.tests.test_crosscheck_evalsheet_2026_12_22 import action
    row, = item.add(None)
    before = item.preview()
    with store.transaction(item.project) as state:
        state.setdefault("accessHistory", []).append({"event": "unrelated"})
    item.add("OK")
    saved = item.api.post(item.base + "/evaluation-sheets", json=dict(expected=before["inputs"]))
    assert saved.status_code == 201
    assert {k: saved.json()[k] for k in before} == before
    next_sheet = item.preview()
    action(item.project, row, "first", "NG")
    stale = item.api.post(item.base + "/evaluation-sheets", json=dict(expected=next_sheet["inputs"]))
    assert stale.status_code == 409 and "판정" in stale.json()["message"]


def test_previews_expire_and_leave_only_eight(item, monkeypatch):
    item.add("OK")
    first = item.preview()
    for _ in range(8):
        item.add("OK")
        last = item.preview()
    assert item.api.post(item.base + "/evaluation-sheets", json=dict(expected=first["inputs"])).status_code == 409
    assert len(sheets._previews) <= 8
    tick = time.monotonic()
    monkeypatch.setattr(sheets, "_now", lambda: tick + 3601, raising=False)
    assert item.api.post(item.base + "/evaluation-sheets", json=dict(expected=last["inputs"])).status_code == 409


@pytest.mark.parametrize("change,reason", [
    ("miss", "놓친 불량"), ("risk", "불량 의견"), ("unknown", "다시 판정"),
    ("unread", "읽을 수 없는"), ("picture", "사진"), ("part", "부품"),
])
def test_a_later_adverse_answer_names_the_reason(item, change, reason):
    from backend.api.v2 import decision_records, evaluation_newness
    from backend.tests.test_crosscheck_evalsheet_2026_12_22 import action
    row, = item.add("OK", partId="shared")
    before = item.preview()
    if change == "miss":
        item.add("NG", candidate=True)
    elif change == "risk":
        late, = item.add(None, candidate=True)
        action(item.project, late, "first", "NG")
        action(item.project, late, "first", None)
    elif change == "unknown":
        item.add("NG", policy=dict(item.policy, inspectionRegion=dict(digest="another")))
    elif change == "unread":
        late, = item.add(None)
        with decision_records.connection(store.v2_dir(item.project)) as db:
            db.execute("update mes.decisions set body='[1]' where id=?", (late["decisionId"],))
    elif change == "picture":
        late, = item.add("NG", pixels=False)
        evaluation_newness.put(item.project, {late["photoHash"]: ("another", row["pixels"])})
    else:
        item.add("NG", partId="shared")
    result = item.api.post(item.base + "/evaluation-sheets", json=dict(expected=before["inputs"]))
    assert result.status_code == 409 and reason in result.json()["message"], result.text


def test_a_late_reject_already_caught_outside_the_sheet_allows_save(item):
    caught, = item.add("NG", trial=True)
    item.add("OK")
    before = item.preview()
    item.add("NG", candidate=True, photoHash=caught["photoHash"],
             policy=dict(item.policy, inspectionRegion=dict(digest="another")))
    result = item.api.post(item.base + "/evaluation-sheets", json=dict(expected=before["inputs"]))
    assert result.status_code == 201, result.text


def test_a_running_camera_reuses_the_same_picture_and_name(item, monkeypatch):
    """Another unanswered upload touches only itself. A person's reject touches all peers."""
    from datetime import datetime
    from backend.api.v2 import decision_records
    from backend.tests.test_scale_requests_2026_12_29 import put
    directory = store.v2_dir(item.project)
    row, = item.add(None, candidate=True, name="image.jpg")
    def add(db, n):
        did = f"camera-{n:06d}"
        put(db, dict(row, decisionId=did))
        db.execute("insert into mes.line_words(id,pixels) values(?,?)", (did, row["pixels"]))

    with decision_records.connection(directory) as db:
        for n in range(3000):
            add(db, n)
    ready, sent, stop = threading.Event(), threading.Event(), threading.Event()
    pages = records._pages

    def scan(*args):
        for n, value in enumerate(pages(*args)):
            if n == 1500:
                ready.set()
                assert sent.wait(5)
            yield value

    def push():
        assert ready.wait(8)
        with decision_records.connection(directory) as db:
            db.execute("insert into mes.photo_decisions values('seen',1,?,?,'NG',1,0,0,null)",
                       (row["pixels"], row["name"]))
            n = 3000
            while not stop.is_set():
                add(db, n)
                db.commit()
                sent.set()
                n += 1
                stop.wait(.025)
        return n

    with ThreadPoolExecutor(2) as pool, monkeypatch.context() as patch:
        patch.setattr(records, "_pages", scan)
        writer = pool.submit(push)
        try:
            previewed = pool.submit(sheets.computed, item.project).result(10)
        finally:
            stop.set()
        assert writer.result() > 3001
    preview = sheets._previews[previewed.inputs.previewId]
    # Restore the exact cut by undoing only the appends beyond its journal cursor.
    with decision_records.connection(directory) as db:
        ids = db.execute("select distinct id from mes.sheet_changes where seq>?", (preview.snapshot.seq,)).fetchall()
        db.executemany("delete from mes.line_words where id=?", ids)
        db.executemany("delete from mes.decisions where id=?", ids)
    state = store.read_state(item.project)
    expected, rows, outside = sheets.figures(item.project, state, now=datetime.fromisoformat(previewed.countedAt))
    assert expected.misses.risks == 1
    saved = item.api.post(item.base + "/evaluation-sheets", json=dict(expected=previewed.inputs.model_dump()))
    assert saved.status_code == 201, saved.text
    _, actual, rest = sheets.load(item.project, store.read_state(item.project), saved.json()["id"])
    assert (previewed.model_copy(update={"inputs": previewed.inputs.model_copy(update={"previewId": None})}),
            actual, rest) == (expected, rows, outside)


def test_a_busy_ledger_releases_the_sheet_worker(item, monkeypatch):
    from backend.api.v2 import sheet_changes
    item.add("OK")
    with monkeypatch.context() as patch:
        patch.setattr(sheet_changes, "CATCH_UP_SECONDS", 0, raising=False)
        with pytest.raises(sheets.ApiV2Error, match="변경") as exc:
            sheets.computed(item.project)
        assert exc.value.code == "evaluation_sheet_changed"
    assert item.preview()["selection"]["records"] == 1


def test_first_open_does_not_journal_the_lookup_fill(item):
    from backend.api.v2 import decision_records
    with decision_records.connection(store.v2_dir(item.project)) as db:
        start = records.sheet_revision(db)
        db.executemany("insert into mes.line_words values(?,?,?,?)",
                       [(str(i), "same", "reject", i) for i in range(50)])
        db.executemany("insert into mes.photo_decisions values('made',?,'same','image.jpg','NG',?,0,0,null)",
                       [(i, i) for i in range(50)])
        assert records.sheet_revision(db) == start
    item.preview()
    with decision_records.connection(store.v2_dir(item.project)) as db:
        start = records.sheet_revision(db)
        db.execute("delete from mes.line_words where id='1'")
        assert records.sheet_revision(db) > start


def test_preview_bytes_evict_the_oldest_before_eight(item, monkeypatch):
    item.add("OK")
    first = item.preview()
    monkeypatch.setattr(sheets, "DISK_LIMIT", 1, raising=False)
    item.add("OK")
    newest = item.preview()
    assert first["inputs"]["previewId"] not in sheets._previews
    assert newest["inputs"]["previewId"] in sheets._previews


class Queue:
    """Questions about sheets whose readings wait until they are let go. ``read``: what was read, in order."""

    def __init__(self, item):
        self.item, self.read, self.gate, self.begun = item, [], threading.Event(), threading.Event()

    def ask(self, project, question, wait=0):
        def make(identifier, progress):
            self.read.append((project, question))
            self.begun.set()
            assert self.gate.wait(20)
            return dict(project=project, question=question)
        return jobs.sheet(dict(self.item.project, id=project), (project, question), make, wait)

    def job(self, answer):
        import json
        return json.loads(answer.body)["id"]

    def stands(self, project, question):
        until = time.monotonic() + 10
        while ("sheet", (project, question)) not in jobs._shared:
            assert time.monotonic() < until
            time.sleep(.01)

    def end(self):
        self.gate.set()
        until = time.monotonic() + 20
        while any(key[0] == "sheet" for key in list(jobs._shared)) and time.monotonic() < until:
            time.sleep(.02)


@pytest.fixture
def queue(item):  # noqa: F811
    made = Queue(item)
    yield made
    made.end()


def test_a_project_has_one_reading_and_one_that_waits_and_the_turns_alternate(queue):
    first = queue.ask("a", 0)
    assert queue.begun.wait(10)
    answers = [queue.ask("a", number) for number in range(1, 6)]
    others = [queue.ask(name, 0) for name in ("b", "c")]
    assert {answer.status_code for answer in (first, *answers, *others)} == {202}
    queue.end()
    # The last question of a has waited longer than those of b and c, and a had its turn already.
    assert queue.read == [("a", 0), ("b", 0), ("c", 0), ("a", 5)]
    states = [jobs.status(queue.item.project, queue.job(answer)) for answer in (first, *answers)]
    assert [state["state"] for state in states] == ["done", *["failed"] * 4, "done"]
    assert {state["code"] for state in states[1:5]} == {"evaluation_sheet_replaced"}
    assert all("나중에 요청한 평가표를 먼저 계산합니다" in state["error"] for state in states[1:5])


def test_whoever_waits_for_the_answer_itself_learns_of_it_at_once(queue):
    queue.ask("a", 0)
    assert queue.begun.wait(10)
    with ThreadPoolExecutor(2) as pool:
        page, program = pool.submit(queue.ask, "a", 1, 15), None
        queue.stands("a", 1)
        program = pool.submit(queue.ask, "a", 2, None)
        assert page.result(5).status_code == 202   # it gave way: its job says so
        queue.stands("a", 2)
        queue.ask("a", 3)
        with pytest.raises(jobs.ApiV2Error) as told:   # no caller goes on without the numbers
            program.result(5)
    assert told.value.code == "evaluation_sheet_replaced"


def test_the_same_question_is_never_replaced_by_itself(queue):
    queue.ask("a", 0)
    assert queue.begun.wait(10)
    assert queue.job(queue.ask("a", 1)) == queue.job(queue.ask("a", 1))
    queue.end()
    assert queue.read == [("a", 0), ("a", 1)]


def test_a_sheet_is_saved_while_previews_push_each_other_away(item, queue):  # noqa: F811
    item.add("NG")
    sheet = item.preview()
    queue.ask(item.project["id"], 0)
    assert queue.begun.wait(10)
    for number in range(1, 4):
        queue.ask(item.project["id"], number)
    saved = item.api.post(item.base + "/evaluation-sheets", json=dict(expected=sheet["inputs"]))
    assert saved.status_code == 201, saved.text
    assert {key: saved.json()[key] for key in sheet} == sheet


def test_a_receipt_that_cannot_be_written_keeps_nobody_waiting(queue, monkeypatch):
    queue.ask("a", 0)
    assert queue.begun.wait(10)
    with ThreadPoolExecutor(1) as pool:
        page = pool.submit(queue.ask, "a", 1, 15)
        queue.stands("a", 1)
        with monkeypatch.context() as patch:
            patch.setattr(jobs, "_write", lambda *_: (_ for _ in ()).throw(OSError(28, "No space left on device")))
            with pytest.raises(OSError):   # its own receipt cannot be written either
                queue.ask("a", 2)
            with pytest.raises(jobs.ApiV2Error, match="나중에 요청한"):
                page.result(5)
