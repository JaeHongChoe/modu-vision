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
            assert done["state"] == "failed" and done["code"] == "evaluation_sheet_changed"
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
