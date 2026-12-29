"""What a sheet stands on besides its records: stored pixels, recorded changes of the criterion, and restores."""
from __future__ import annotations

import hashlib
import io
import json
import os
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import team_restore
from backend.api.v2 import decision_records as ledger
from backend.api.v2 import (duplicate_labels, evaluation_newness, inspection_evidence, line_inference, photo_identity, routes,
                            report_evaluation, restored_state, store)
from backend.api.v2 import evaluation_sheets as sheets
from backend.main import create_app
from backend.tests.test_api_v2_reports import files
from backend.tests.test_day_one_calibration import SHADES
from backend.tests.test_day_one_routing import _image, _inspect
from backend.tests.test_evaluation_sheets import Item, codes, keep, reading_pixels, ready, saved, trained_on  # noqa: F401


@pytest.fixture
def item(monkeypatch, tmp_path):
    """An installation of its own: the receipt of a restore belongs to the data folder, which other tests share."""
    app = create_app(project_dir=str(tmp_path / "own" / "projects"))
    return Item((app, TestClient(app, headers={"X-Vision-Token": app.state.api_token})), monkeypatch, tmp_path)


# ---------------------------------------------------------------- stored pixels

def rewritten(mode="RGB", orientation=None, fmt="PNG"):
    image = Image.effect_noise((40, 24), 60).convert(mode)
    out, exif = io.BytesIO(), Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    image.save(out, fmt, exif=exif)
    return out.getvalue()


@pytest.mark.parametrize("data", [
    rewritten(), rewritten("L"), rewritten("RGBA"), rewritten("P"), rewritten(fmt="JPEG"),
    rewritten(orientation=6, fmt="JPEG"), rewritten(orientation=3)],
    ids=["rgb", "grey", "alpha", "palette", "jpeg", "turned-jpeg", "turned-png"])
def test_one_reading_gives_the_two_hashes_the_other_sides_store(data):
    with Image.open(io.BytesIO(data)) as image:
        file = duplicate_labels.pixel_digest(image)
    assert evaluation_newness.identities(data) == (file, inspection_evidence.pixel_identity(data))


def test_the_helper_process_reads_like_the_server_and_a_lost_one_is_replaced():
    helper = photo_identity.Helper()
    try:
        for data in (rewritten(), b"no picture", rewritten(orientation=6, fmt="JPEG")):
            assert helper.identities(data) == photo_identity.identities(data)
        first = helper.child
        assert first.pid != os.getpid() and first.poll() is None
        first.kill()
        first.wait(10)
        data = rewritten()
        assert helper.identities(data) == photo_identity.identities(data) and helper.child is not first
        child = helper.child
        child.stdin.close()  # what the end of the server does
        assert child.wait(10) == 0
        child.stdout.close()
        helper.child = None
    finally:
        helper.close()


def test_a_file_that_is_no_picture_has_no_pixels_and_stops_nothing(item, monkeypatch):
    assert evaluation_newness.identities(b"no picture") is None
    evaluation_newness.keep(item.project, b"no picture")
    assert evaluation_newness.stored(item.project) == {}
    monkeypatch.setattr(evaluation_newness, "put", lambda *_: 1 / 0)
    evaluation_newness.keep(item.project, saved(9))


def test_an_inspection_stores_the_pixels_of_every_photo(item):
    data = {f"{shade}.png": _image(shade) for shade in SHADES}
    _inspect(item.api, item.pid, list(data.items()))
    assert evaluation_newness.stored(item.project) == {
        hashlib.sha256(d).hexdigest(): evaluation_newness.identities(d) for d in data.values()}


def test_making_the_application_starts_no_thread(tmp_path):
    before = set(threading.enumerate())
    app = create_app(project_dir=str(tmp_path / "projects"))
    assert not set(threading.enumerate()) - before
    assert not hasattr(app.state, "pixel_reader")


def test_only_a_running_service_reads_its_line_photos_and_it_can_restart(item):
    expected = {}
    for shade in (31, 32):
        # Neither a never-started service nor a stopped one may leave work for the next start.
        evaluation_newness.note(item.project, saved(shade + 100))
        evaluation_newness.drain()
        assert evaluation_newness.stored(item.project) == expected
        with TestClient(item.app):
            reader = item.app.state.pixel_reader
            assert reader.is_alive()
            data = saved(shade)
            evaluation_newness.note(item.project, data)
            evaluation_newness.drain()
            expected[hashlib.sha256(data).hexdigest()] = evaluation_newness.identities(data)
            assert evaluation_newness.stored(item.project) == expected
            child = reader.helper.child
            assert child is not None and child.poll() is None
        assert not reader.is_alive() and child.poll() is not None


def test_an_idle_reader_stops_with_the_other_inspection_threads(item):
    with TestClient(item.app):
        reader = item.app.state.pixel_reader
        evaluation_newness.drain()
        assert reader.is_alive()
        item.app.state.inspection_shutdown.set()
        reader.join(5)
        assert not reader.is_alive()


@pytest.mark.parametrize("busy", ["decoding", "writer", "reader"])
def test_late_pixels_and_waiting_photos_are_dropped_at_shutdown(item, monkeypatch, busy):
    from contextlib import closing
    from backend import main

    monkeypatch.setattr(main, "INSPECTION_SHUTDOWN_SECONDS", 0)
    entered, resume = threading.Event(), threading.Event()
    path = store.v2_dir(item.project) / evaluation_newness.FILE
    evaluation_newness.put(item.project, {})
    connect, decode = sqlite3.connect, photo_identity.Helper.identities

    def opening(file, *args, **kwargs):
        db = connect(file, *args, **kwargs)
        if file == path:
            entered.set()
        return db

    def decoding(helper, data):
        result = decode(helper, data)
        entered.set()
        assert resume.wait(30)
        return result

    with closing(connect(path)) as db:
        reader = None
        try:
            with TestClient(item.app):
                reader = item.app.state.pixel_reader
                if busy == "decoding":
                    monkeypatch.setattr(photo_identity.Helper, "identities", decoding)
                else:
                    db.execute("begin exclusive" if busy == "writer" else "begin")
                    db.execute("select count(*) from photos").fetchone()
                    monkeypatch.setattr(sqlite3, "connect", opening)
                evaluation_newness.note(item.project, saved(80))
                assert entered.wait(15)
                child = reader.helper.child
                assert child is not None and child.poll() is None
                evaluation_newness.note(item.project, saved(81))
            assert reader.is_alive() and child.poll() is not None
            evaluation_newness.drain()
        finally:
            resume.set()
            db.rollback()
            if reader is not None:
                reader.join(10)
    assert not reader.is_alive()
    assert evaluation_newness.stored(item.project) == {}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.usefixtures("reading_pixels")
def test_a_line_answer_does_not_wait_for_the_pixels(item, monkeypatch):
    """The reader is held for the whole answer; the answer is there all the same, and the pixels follow it."""
    from fastapi import Request, UploadFile
    request = Request(dict(type="http", app=item.app, path_params={"project_id": item.pid}))
    request.state.scoped_project, request.state.line_key_id = item.project, "test"
    evaluation_newness.drain()
    release, entered, original = threading.Event(), threading.Event(), evaluation_newness.keep

    def held(*args, **kwargs):
        assert args[-1].__self__.__class__ is photo_identity.Helper  # read by another process
        entered.set()
        assert release.wait(30)
        original(*args, **kwargs)

    monkeypatch.setattr(evaluation_newness, "keep", held)
    monkeypatch.setattr(line_inference, "evaluate", lambda *_: dict(verdict="재검", reasons=["low_confidence"], regions=[]))
    data = [saved(shade) for shade in range(20, 20 + evaluation_newness.QUEUE + 4)]
    try:
        with monkeypatch.context() as unlocked:
            unlocked.setattr(evaluation_newness, "_reader_guard", None)
            for i, one in enumerate(data):
                answer = line_inference.infer(item.pid, "model", request, UploadFile(io.BytesIO(one), filename=f"{i}.png"), 10)
                assert answer["verdict"] == "재검" and answer["photoHash"] == hashlib.sha256(one).hexdigest()
                assert entered.wait(10) and not release.is_set()
        assert evaluation_newness.stored(item.project) == {}
    finally:
        release.set()
    evaluation_newness.drain()
    # A photo beyond the queue is left out and never delays the line.
    kept = evaluation_newness.stored(item.project)
    assert len(kept) == evaluation_newness.QUEUE + 1
    first = hashlib.sha256(data[0]).hexdigest()
    assert kept[first] == evaluation_newness.identities(data[0])


@pytest.mark.usefixtures("reading_pixels")
def test_the_line_reader_waits_for_a_busy_pixel_store(item, monkeypatch):
    from contextlib import closing

    evaluation_newness.drain()
    data = saved(42)
    path = store.v2_dir(item.project) / evaluation_newness.FILE
    connect, opened, waits = sqlite3.connect, threading.Event(), []

    def observe(file, *args, **kwargs):
        db = connect(file, *args, **kwargs)
        if file == path:
            waits.append(db.execute("pragma busy_timeout").fetchone()[0])
            opened.set()
        return db

    with closing(connect(path)) as busy, monkeypatch.context() as patch:
        busy.execute("begin exclusive")
        patch.setattr(sqlite3, "connect", observe)
        evaluation_newness.note(item.project, data)
        assert opened.wait(10)
        assert waits == [15000]
    evaluation_newness.drain()
    assert evaluation_newness.stored(item.project)[hashlib.sha256(data).hexdigest()] == evaluation_newness.identities(data)


@pytest.mark.usefixtures("opened_release")
def test_caught_defects_whose_photos_cannot_be_compared_do_not_carry_the_conclusion(item):
    """An installation upgraded with records whose photos were not kept: shown as before, and the sheet holds."""
    ready(item, pixels=False)
    sheet = item.preview()
    assert sheet["misses"]["defectiveParts"] == 97 and sheet["evidence"]["parts"] == 0
    assert sheet["holds"] == [dict(code="uncompared_defects", count=97)]
    item.add("NG", count=96)
    assert item.preview()["holds"] == [dict(code="uncompared_defects", count=1)]
    item.add("NG")
    sheet = item.preview()
    assert sheet["conclusion"] == "expandable"
    assert (sheet["misses"]["defectiveParts"], sheet["evidence"]["parts"]) == (194, 97)
    html, _, xml = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{item.create()['id']}/reports"))
    assert all("불량 부품 194개 중 사진을 대조한 97개" in text for text in (html, xml))


def test_a_miss_without_pixels_still_holds(item):
    ready(item)
    item.add("NG", candidate=True, pixels=False)
    assert codes(item.preview())[0] == "missed_defects"


@pytest.mark.usefixtures("opened_release")
def test_the_sheet_holds_until_the_kept_originals_were_read(item, monkeypatch):
    ready(item)
    keep(item, saved(70), "NG")
    release, original = threading.Event(), evaluation_newness._catch_up
    monkeypatch.setattr(evaluation_newness, "WAIT_SECONDS", .05)
    monkeypatch.setattr(evaluation_newness, "_catch_up", lambda *args: release.wait(30) and original(*args))
    try:
        assert dict(code="comparing", count=1) in item.preview()["holds"]
    finally:
        release.set()
    monkeypatch.setattr(evaluation_newness, "WAIT_SECONDS", 30)
    sheet = item.preview()
    assert sheet["conclusion"] == "expandable" and sheet["evidence"]["parts"] == 98


def test_a_line_photo_kept_by_its_own_record_is_read_as_the_line_keeps_it(item, monkeypatch):
    """Pins the place where the line keeps its photos: a record written by the line's own function, whose pixels were
    never stored, is still recognized as a training photo saved again. Whoever moves the photos must move this read."""
    trained_on(item, monkeypatch, saved(90))
    data, now = saved(90, format="BMP"), datetime.now(timezone.utc)
    row = dict(decisionId="e" * 32, fieldScoreValid=True, time=now.isoformat(), project=item.pid, source="api", modelId="model",
               modelVersion=None, policy=item.policy, policyVersion="p", regions=[], reasons=["low_confidence"],
               photoHash=hashlib.sha256(data).hexdigest(), name="again.bmp", verdict="재검", modelVerdict="REVIEW",
               prediction="defect", score=.7, partId="again", overrideHistory=[])
    line_inference.record_line(item.project, row, data=data, group="again", part_id="again", received_at=now.timestamp(),
                               region_revision=line_inference._region_revision(store.metadata(item.project)[0]),
                               wait_limit=None, deadline=None, answering=False)
    assert row["fieldImageAvailable"] and evaluation_newness.stored(item.project) == {}
    sheet = item.preview()
    assert (sheet["photos"]["training"], sheet["newness"]["copies"], sheet["newness"]["notCompared"]) == (1, 1, 0)
    assert evaluation_newness.stored(item.project)[row["photoHash"]] == evaluation_newness.identities(data)


# ---------------------------------------------------------------- a defect that was settled as good

def said(actor, decision, revision, **more):
    return dict(at=datetime.now(timezone.utc).isoformat(), actor=actor, decision=decision, previous=None, revision=revision, **more)


OPENED = [said("first", "OK", 1, act=dict(kind="decide", verdict="OK", pending=True), secondCheck="pending"),
          said("second", None, 2, event="disagreement", opinion="NG", act=dict(kind="disagree", verdict="OK"))]


MISSED, WAITS, CLEAR = ("hold", 1), ("hold", 0), ("expandable", 0)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("history,expected", [
    ([said("a", "NG", 1), said("b", "OK", 2)], MISSED),
    ([*OPENED, said("third", "NG", 3)], MISSED),
    (OPENED[1:] + [said("third", "OK", 3)], MISSED),
    ([*OPENED, said("third", "OK", 3)], MISSED),
    ([said("a", "NG", 1), said("b", "OK", 2), said("c", "OK", 3)], WAITS),
    ([said("a", "NG", 1), said("lead", "OK", 2, event="settlement", act=dict(kind="settle", verdict="OK"))], MISSED),
    ([said("a", "NG", 1), said("lead", "OK", 2, event="settlement", act=dict(kind="settle", verdict="OK")),
      said("c", "OK", 3)], CLEAR),
    ([said("a", "NG", 1), said("a", None, 2, event="undo", act=dict(kind="undo", target=1)), said("b", "OK", 3)], CLEAR),
    ([said("a", "NG", 1), said("a", "OK", 2)], CLEAR),
    ([said("a", "NG", 1), said("b", None, 2, event="undo", act=dict(kind="disagree", verdict="NG", via="undo")),
      said("c", "OK", 3)], MISSED),
    ([said("a", "NG", 1), said("b", None, 2, event="disagreement", act=dict(kind="disagree", verdict="NG")),
      said("c", "OK", 3)], MISSED),
    ([said("a", "NG", 1), said("", "OK", 2), said("c", "OK", 3)], MISSED),
    ([said("a", "NG", 1), said("process-token", "OK", 2), said("c", "OK", 3)], MISSED),
    ([said("process-token", "NG", 1), said("process-token", "OK", 2)], CLEAR),
    ([said("", "NG", 1), said("", "OK", 2)], MISSED),
    # After an undo its author has no standing statement: what they said before is history, a reject as much as a good
    # (ruling of 2026-12-23). Only their saying it again brings the reject back.
    ([said("a", "NG", 1), said("a", None, 2, event="disagreement", act=dict(kind="disagree", verdict="NG")),
      said("a", None, 3, event="undo", act=dict(kind="undo", target=2)), said("c", "OK", 4)], CLEAR),
    ([said("a", "NG", 1), said("a", None, 2, event="disagreement", act=dict(kind="disagree", verdict="NG")),
      said("a", None, 3, event="undo", act=dict(kind="undo", target=2)), said("a", "NG", 4), said("c", "OK", 5)], MISSED),
    # An undo restores nothing, also as an opinion: only b said good after c's reject.
    ([said("c", "NG", 1), said("a", "OK", 2), said("a", "NG", 3),
      said("a", None, 4, event="undo", act=dict(kind="undo", target=3)), said("b", "OK", 5)], MISSED)],
    ids=["one-passes", "confirmed", "one-passes-a-dispute", "one-good-came-before", "two-pass-and-nobody-settles",
         "one-settles", "two-settle", "taken-back", "own-correction",
         "undo-is-no-pass", "dispute-is-no-pass", "nameless-pass", "shared-access-pass", "the-one-user-corrects",
         "nameless-correction", "undo-of-a-dispute", "undo-of-a-dispute-and-rejected-again", "undo-brings-no-pass-back"])
def test_one_person_cannot_settle_a_missed_defect_as_good(item, history, expected):
    """The rules are those of ``opinions``: two people with accounts of their own say good after the defect opinion."""
    ready(item)
    verdict = history[-1]["decision"]
    item.add(verdict, candidate=True, name="settled.png", partId="settled", overrideHistory=history)
    sheet = item.preview()
    assert (sheet["conclusion"], sheet["misses"]["elsewhere"] + sheet["misses"]["missedParts"]) == expected
    if expected is MISSED:
        html, _, xml = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{item.create()['id']}/reports"))
        assert "settled.png" in html and "settled.png" in xml


SETTLED = said("lead", "NG", 3, event="settlement", act=dict(kind="settle", verdict="NG"))


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("history,initial,group,holds", [
    ([said("a", "OK", 1), said("b", "NG", 2)], "재검", "conflicting", ["conflicting"]),
    ([said("a", "OK", 1), said("b", "NG", 2), SETTLED], "재검", "opposed", []),
    ([said("a", "NG", 1), said("a", "OK", 2), said("a", "NG", 3)], "재검", "defect", []),
    ([said("a", "OK", 1)], "불합격", "good", []),
    ([said("a", "OK", 1), said("b", "NG", 2)], "불합격", "conflicting", ["conflicting"]),
    ([said("a", "NG", 1)], "불합격", "defect", [])],
    ids=["people-disagree", "a-manager-settled-it", "own-corrections", "a-reject-nobody-needed",
         "disagree-about-a-reject", "a-reject-confirmed"])
def test_a_caught_defect_is_one_that_nobody_speaks_against(item, history, initial, group, holds):
    """``opinions.undisputed_defect_stands`` and ``undisputed_good_stands``. A record whose first answer was a reject
    stays one whatever people say, so a good on it answers the record: it does not wait for a person for ever."""
    ready(item)
    before = item.preview()["photos"]
    item.add(history[-1]["decision"], verdict="불합격" if initial == "불합격" else "재검", initialVerdict=initial,
             modelVerdict="NG" if initial == "불합격" else "REVIEW", overrideHistory=history)
    with ledger.connection(store.v2_dir(item.project)) as db:  # as the product stores what it derives
        row = json.loads(db.execute("select body from mes.decisions where id=?", (f"line-{item.n}",)).fetchone()[0])
        from backend.api.v2 import verdicts
        out = verdicts.line(row)
        ledger.save(db, dict(row, **{key: out[key] for key in ("verdict", "reasons", "humanVerdict")}))
    sheet = item.preview()
    assert {key: n - before[key] for key, n in sheet["photos"].items() if n != before[key]} == {group: 1, "total": 1}
    assert codes(sheet) == holds
    assert sheet["load"]["waiting"] == 0


def test_missed_photos_and_missed_records_are_two_figures(item):
    ready(item)
    first, = item.add("NG", candidate=True, partId="7")
    item.add("NG", candidate=True, partId="7", photoHash=first["photoHash"])
    item.add("NG", candidate=True, partId="7")
    sheet = item.preview()
    assert (sheet["misses"]["missedPhotos"], sheet["misses"]["missedRecords"]) == (2, 3)
    html, _, xml = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{item.create()['id']}/reports"))
    assert report_evaluation.cutoff(1.25, anomaly=True) == "1.25"
    expected = "합격 " + report_evaluation.cutoff(sheet["basis"]["criterion"]["passThreshold"])
    assert "%" in expected and all(expected in text for text in (html, xml))
    assert all(text.index(">사진<") < text.index(">부품 번호<") for text in (html, xml))
    assert all("놓친 불량 사진 2장(판정 기록 3건) · 찾아낸 불량 부품 97개" in text for text in (html, xml))


@pytest.mark.usefixtures("opened_release")
def test_a_line_photo_of_an_uncertain_part_speaks_only_against_the_model(item):
    """``capture``: the line computer could not prove which part the photo shows."""
    ready(item, defects=96)
    item.add("NG", capture="late")
    item.add("OK", candidate=True, capture="late")
    sheet = item.preview()
    assert sheet["photos"]["ineligible"] == 2 and sheet["misses"]["defectiveParts"] == 96
    assert codes(sheet) == ["insufficient_defects"]
    item.add("NG", candidate=True, capture="late")
    assert item.preview()["misses"]["missedParts"] == 1


# ---------------------------------------------------------------- the criterion's time

def test_an_enhancement_taken_back_is_two_events(item):
    ready(item)
    version = item.preview()["basis"]["criterion"]["version"]
    recipe = dict(name="밝기", method="illumination", gamma=.5)
    for value in (recipe, None):
        assert item.api.put(item.base + "/enhancement/recipe", json=dict(recipe=value)).is_success
    sheet = item.preview()
    assert (sheet["basis"]["criterion"]["version"], sheet["basis"]["fixedBy"]) == (version, "enhancement")
    assert sheet["misses"]["defectiveParts"] == 0
    assert [e["kind"] for e in store.read_state(item.project)["criterionEvents"]] == ["enhancement"] * 2
    # Saving the same setting again changes nothing.
    assert item.api.put(item.base + "/enhancement/recipe", json=dict(recipe=None)).is_success
    assert len(store.read_state(item.project)["criterionEvents"]) == 2


def test_a_cut_off_taken_back_restarts_the_evidence_and_keeps_the_miss(item):
    ready(item)
    item.add("NG", candidate=True)
    assert item.api.patch(item.base, json=dict(reviewThreshold=.9999)).is_success
    refused = item.api.patch(item.base, json=dict(reviewThreshold=None))
    assert (refused.status_code, refused.json()["code"]) == (422, "looser_pass_rule"), refused.text
    with pytest.MonkeyPatch.context() as earlier:   # an earlier version took it back
        earlier.setattr(routes, "check_pass_rule", lambda *args, **kwargs: None)
        assert item.api.patch(item.base, json=dict(reviewThreshold=None)).is_success
    sheet = item.preview()
    assert sheet["basis"]["fixedBy"] == "threshold" and sheet["misses"]["defectiveParts"] == 0
    assert dict(code="missed_elsewhere", count=1) in sheet["holds"]


@pytest.mark.usefixtures("opened_release")
def test_a_defect_the_figures_cannot_answer_is_no_catch_and_is_named(item):
    """Judged under another region: its figures say nothing about the region in force."""
    policy = json.loads(json.dumps(item.policy))
    policy["inspectionRegion"] = dict(digest="another", revision=1)
    item.add("NG", policy=policy, name="earlier-region.png")
    ready(item)
    sheet = item.preview()
    assert sheet["misses"]["unanswered"] == 1 and sheet["misses"]["defectiveParts"] == 97
    assert sheet["conclusion"] == "expandable"  # it was no pass candidate; the limit is stated
    html, _, xml = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{item.create()['id']}/reports"))
    for text in (html, xml):
        assert "현재 기준으로 다시 판정하지 못한 불량 1장" in text and "earlier-region.png" in text


# ---------------------------------------------------------------- after a restore

def restored(item, **changes):
    """The receipt a restore leaves in the data folder."""
    now = datetime.now(timezone.utc)
    receipt = dict(finishedAt=now.isoformat(), snapshotAt=(now - timedelta(days=1)).isoformat(), verified=True,
                   decisionFilesVerified=True, undatedDecisions=0, projects=1, photos=0, models=0, decisions=0,
                   modelFiles=0, **changes)
    folder = Path(item.project["project_dir"]).resolve().parents[1] / "backups"
    folder.mkdir(exist_ok=True)
    (folder / team_restore.RESTORE_STATUS).write_text(json.dumps(receipt))
    return receipt


def confirm(item, restore):
    return item.api.put(item.base + "/restored-state", json=dict(restoreId=restore))


@pytest.mark.usefixtures("opened_release")
def test_nothing_said_before_a_restore_is_carried_over(item):
    ready(item, defects=96)
    item.add("NG", partId=None)
    item.state_one_per_part()
    made, seen = item.create(), item.preview()["inputs"]
    assert made["conclusion"] == "expandable" and made["restores"] == [] and made["outdated"] is None
    receipt = restored(item)

    listed = item.api.get(item.base + "/evaluation-sheets").json()
    assert listed["restore"] == dict(id=receipt["finishedAt"], backupAt=receipt["snapshotAt"],
                                     restoredAt=receipt["finishedAt"], confirmedBy=None, confirmedAt=None)
    assert listed["items"][0]["outdated"] == "restore"
    # The figures of the earlier sheet stay; it is only no longer the present conclusion.
    kept = item.api.get(f"{item.base}/evaluation-sheets/{made['id']}").json()
    assert kept == dict(made, outdated="restore")
    html, _, _ = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{made['id']}/reports"))
    assert "복원 전 작성 · 당시 결론 확대 가능" in html

    sheet = item.preview()
    assert sheet["statement"] is None and codes(sheet) == ["restore_unconfirmed", "insufficient_defects"]
    refused = item.api.post(item.base + "/evaluation-sheets", json=dict(expected=seen))
    assert refused.status_code == 409 and refused.json()["code"] in ("restore_changed", "unnumbered_parts_changed")

    # The restore the person looked at, once, by name.
    assert confirm(item, "another").json()["code"] == "restore_changed"
    said = confirm(item, receipt["finishedAt"])
    assert said.is_success and said.json()["confirmedBy"] and said.json()["backupAt"] == receipt["snapshotAt"]
    assert confirm(item, receipt["finishedAt"]).json() == said.json()
    state = store.read_state(item.project)
    audited = [e for e in state["accessHistory"] if e["event"] == "restore_confirmed"]
    assert len(audited) == 1 and audited[0]["backupAt"] == receipt["snapshotAt"]
    assert codes(item.preview()) == ["insufficient_defects"]

    item.state_one_per_part()
    again = item.create()
    assert again["conclusion"] == "expandable" and again["outdated"] is None
    assert [r["id"] for r in again["restores"]] == [receipt["finishedAt"]]
    html, _, xml = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{again['id']}/reports"))
    for text in (html, xml):
        assert "백업 시각부터 복원 시각까지의 판정은 이 자료에 없습니다" in text

    # A second restore needs its own confirmation; both gaps stay on record.
    later = restored(item)
    sheet = item.preview()
    assert codes(sheet) == ["restore_unconfirmed", "insufficient_defects"]
    assert {r["id"] for r in sheet["restores"]} == {receipt["finishedAt"], later["finishedAt"]}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("text", ["{", "[]", '{"finishedAt": "yesterday"}'])
def test_an_unreadable_receipt_counts_as_a_restore(item, text):
    ready(item)
    restored(item)
    path = Path(item.project["project_dir"]).resolve().parents[1] / "backups" / team_restore.RESTORE_STATUS
    path.write_text(text)
    sheet = item.preview()
    assert codes(sheet) == ["restore_unconfirmed"] and sheet["restores"][0]["restoredAt"] is None
    assert confirm(item, restored_state.UNREADABLE).is_success
    sheet = item.preview()
    assert sheet["conclusion"] == "expandable"
    assert "백업에서 복원한 기록을 읽을 수 없습니다" in " ".join(
        report_evaluation.limits(sheets.SheetFigures.model_validate(sheet)))


# ---------------------------------------------------------------- sheets of the earlier rules

@pytest.mark.usefixtures("opened_release")
def test_a_sheet_of_the_earlier_rules_opens_and_is_no_present_conclusion(item):
    """As 026944c94 stored it: without the fields added since."""
    ready(item)
    made = item.create()
    assert made["conclusion"] == "expandable", made["holds"]
    path = store.v2_dir(item.project) / sheets.FOLDER / f"{made['id']}.json"
    body = json.loads(path.read_bytes())
    sheet = body["sheet"]
    for key in ("inputs", "waitingPhotos", "restores", "outdated"):
        sheet.pop(key, None)
    for part, names in (("selection", ["lineRecords"]), ("misses", ["unanswered", "risks", "missedRecords"]), ("evidence", ["parts"]),
                        ("newness", ["earlierPhotos", "earlierWithPixels"]), ("photos", ["missed_part"])):
        for name in names:
            sheet[part].pop(name)
    body.pop("outside", None)
    data = json.dumps(body, ensure_ascii=False).encode()
    path.write_bytes(data)
    with store.transaction(item.project) as state:
        entry = next(e for e in state[sheets.INDEX] if e["id"] == made["id"])
        for key in ("rules", "restore"):
            entry.pop(key, None)
        entry["sha256"] = hashlib.sha256(data).hexdigest()
    opened = item.api.get(f"{item.base}/evaluation-sheets/{made['id']}")
    assert opened.is_success, opened.text
    assert (opened.json()["conclusion"], opened.json()["outdated"]) == ("expandable", "rules")
    assert opened.json()["misses"]["risks"] is opened.json()["photos"]["missed_part"] is None  # not counted is not zero
    assert item.api.get(item.base + "/evaluation-sheets").json()["items"][0]["outdated"] == "rules"
    html, _, _ = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{made['id']}/reports"))
    assert "이전 집계 방법으로 작성 · 당시 결론 확대 가능" in html and "기록 없음" in html


@pytest.mark.parametrize("value,text", [(.05, "5%"), (.0496, "4.96%"), (.001, "0.1%"), (.00055, "0.055%"), (.1, "10%")])
def test_a_target_is_printed_with_its_own_digits(value, text):
    assert report_evaluation.target_percent(value) == text


def test_the_ledger_is_read_in_pages(item, monkeypatch):
    from backend.api.v2 import evaluation_records
    item.add("NG", count=7)
    item.add("OK", count=3, modelId="other", partId="P")
    directory = store.v2_dir(item.project)
    with ledger.connection(directory) as db:
        read = lambda *links: evaluation_records.read_records(  # noqa: E731
            db, item.project, store.read_state(item.project), "model", *links)
        whole, links = read(), []
        monkeypatch.setattr(evaluation_records, "PAGE", 3)
        monkeypatch.setattr(evaluation_records, "_READ", evaluation_records._READ.replace("limit 500", "limit 3"))
        assert read(links) == whole and len(whole) == 7
    assert [link["partId"] for link in links] == ["P"] * 3


# ---------------------------------------------------------------- one computation at a time (SB-ft-evalsheet-1-1)

def settle_files():
    """Longer than one tick of the file system, so that the stored state counts as unchanged."""
    time.sleep(sheets.TICK * 3)


def test_requests_share_one_computation_until_something_changes(item, monkeypatch):
    ready(item)
    settle_files()
    begun, release, runs, original = threading.Event(), threading.Event(), [], sheets.figures

    def counted(*args, **kw):
        runs.append(args[2:])
        begun.set()
        assert release.wait(30)
        return original(*args, **kw)

    monkeypatch.setattr(sheets, "figures", counted)
    with ThreadPoolExecutor(4) as pool:
        first = pool.submit(item.preview)
        assert begun.wait(30)
        others = [pool.submit(item.preview) for _ in range(3)]
        time.sleep(.3)
        assert len(runs) == 1 and not any(other.done() for other in others)  # nobody starts another one
        release.set()
        answers = [first.result(60), *(other.result(60) for other in others)]
    assert len(runs) == 1 and all(answer == answers[0] for answer in answers)
    assert item.preview() == answers[0] and len(runs) == 1  # a later request reads the kept result

    today = datetime.now(timezone.utc).astimezone().date().isoformat()
    item.preview(firstDay=today, lastDay=today)
    assert len(runs) == 2  # another period is another question

    changes = [lambda: item.add("NG", candidate=True), lambda: item.capacity(shiftHours=4, reviewsPerShift=3),
               lambda: evaluation_newness.put(item.project, {"f" * 64: (None, None)}), lambda: restored(item)]
    for change in changes:
        settle_files()
        item.preview()
        before = len(runs)
        change()
        item.preview()
        assert len(runs) == before + 1, change
    assert {"missed_defects", "restore_unconfirmed"} <= set(codes(item.preview()))
    # Save exactly the preview, including its end time, without reading the ledger again.
    settle_files()
    expected, before = item.preview()["inputs"], len(runs)
    assert item.api.post(item.base + "/evaluation-sheets", json=dict(expected=expected)).status_code == 201
    assert len(runs) == before


def test_waiters_share_the_final_moment_when_the_ledger_changes_during_the_read(item, monkeypatch):
    ready(item, defects=3)
    original_count = item.n
    begun, release, runs, original = threading.Event(), threading.Event(), [], sheets.figures

    def counted(*args, **kw):
        runs.append(len(runs))
        begun.set()
        assert release.wait(30)
        item.add("OK", candidate=True)  # the ledger has changed before the next one asks
        return original(*args, **kw)

    monkeypatch.setattr(sheets, "figures", counted)
    with ThreadPoolExecutor(5) as pool:
        asked = [pool.submit(sheets.computed, item.project)]
        assert begun.wait(30)
        asked += [pool.submit(sheets.computed, item.project) for _ in range(4)]
        time.sleep(.3)
        release.set()
        results = [one.result(60) for one in asked]
        assert all(result == results[0] for result in results)
        assert results[0].selection.records == original_count + 1
    assert len(runs) == 1


def test_a_kept_preview_is_computed_again_after_a_minute(item, monkeypatch):
    """Some stops of a pass change no file that the kept result is compared by."""
    item.add("NG")
    settle_files()
    runs, original = [], sheets.figures
    monkeypatch.setattr(sheets, "figures", lambda *args, **kw: runs.append(1) or original(*args, **kw))
    item.preview(), item.preview()
    assert len(runs) == 1
    for seconds, expected in ((sheets.OLDEST - 30, 1), (sheets.OLDEST + 1, 2)):
        with sheets._guard:
            (key, (stamp, _, kept)), = [(k, v) for k, v in sheets._shared.items()
                                        if k[0] == str(store.v2_dir(item.project))]
            assert stamp is not None
            sheets._shared[key] = stamp, time.monotonic() - seconds, kept
        item.preview()
        assert len(runs) == expected, seconds


def test_a_failed_computation_is_not_kept(item, monkeypatch):
    item.add("NG")
    settle_files()
    original = sheets.figures
    monkeypatch.setattr(sheets, "figures", lambda *args, **kw: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        sheets.computed(item.project)
    monkeypatch.setattr(sheets, "figures", original)
    assert item.preview()["photos"]["total"] == 1


# ---------------------------------------------------------------- records that cannot be read

def rewrite(item, record, body):
    with ledger.connection(store.v2_dir(item.project)) as db:
        assert db.execute("update mes.decisions set body=? where id=?", (body, record["decisionId"])).rowcount == 1


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("damage", [
    lambda record: json.dumps(record)[:-1] + ",}",                               # no JSON, but SQLite can index it
    lambda record: "[1]",                                                        # no record
    lambda record: json.dumps(dict(record, time="yesterday")),
    lambda record: json.dumps(dict(record, receivedAt=1e300)),
    lambda record: json.dumps(dict(record, overrideHistory=dict(decision="OK"))),
    lambda record: json.dumps(dict(record, fieldAssignment="line")),
    lambda record: json.dumps(dict(record, photoHash=["a"])),
    lambda record: json.dumps(dict(record, initialReasons=["record_damaged"], modelId="unknown", humanVerdict=None,
                                   verdict="재검", overrideHistory=[]))],        # what the server put in its place
    ids=["no-json", "no-record", "no-time", "no-arrival", "no-history", "no-assignment", "no-photo", "replaced"])
def test_a_record_that_cannot_be_read_holds_the_sheet_by_name_and_everything_else_is_counted(item, damage):
    """It could be a missed defect of this model. No period leaves it out, and the page and the document still come."""
    ready(item)
    before = item.preview()
    assert before["conclusion"] == "expandable"
    record, = item.add("OK", candidate=True, name="odd.png")
    rewrite(item, record, damage(record))
    sheet = item.preview()
    assert sheet["holds"] == [dict(code="unreadable_records", count=1)] and sheet["conclusion"] == "hold"
    assert (sheet["photos"], sheet["misses"], sheet["load"]) == (before["photos"], before["misses"], before["load"])
    today = datetime.now(timezone.utc).astimezone().date().isoformat()
    assert "unreadable_records" in codes(item.preview(firstDay=today, lastDay=today))
    made = item.create()
    _, _, outside = sheets.load(item.project, store.read_state(item.project), made["id"])
    row, = outside
    assert (row["kind"], row["decisionId"]) == ("unreadable", record["decisionId"])
    html, _, xml = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{made['id']}/reports"))
    assert row["name"] in ("odd.png", record["decisionId"]) and row["name"] in html and row["name"] in xml


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("truth", ["OK", "NG"])
@pytest.mark.parametrize("odd", [
    "line", [], {}, dict(config="line", wouldPass=True), dict(config={}, key="model", excluded=True),
    dict(config={}, key=["model"], bundle="b"), dict(config={}, key="[]", rejected=True),
    dict(config={"percent": 100}, key={"model": "model"}, bundle="b"),
    dict(stream="held", bundle="b", group=None, excluded=False, wouldPass=False)],
    ids=["text", "list", "empty", "config", "key-no-json", "key-no-text", "key-no-model", "key-object", "no-key-or-config"])
def test_a_sample_assignment_nobody_can_interpret_is_not_a_missing_one(item, odd, truth):
    """``field_evidence.assigned`` answers both with an empty one. A reject with a damaged one would else be a caught
    defect, and a good one a good part, while the assignment may say that the model would have passed the photo, or that
    it is excluded. Once a person decided again the record is written without it and counts."""
    ready(item)
    before = item.preview()
    assert before["conclusion"] == "expandable"
    record, = item.add(truth, name="odd.png")
    counted = item.preview()
    group = {"OK": "good", "NG": "defect"}[truth]
    assert counted["photos"][group] == before["photos"][group] + 1 and codes(counted) == []

    rewrite(item, record, json.dumps(dict(record, fieldAssignment=odd)))
    sheet = item.preview()
    assert sheet["holds"] == [dict(code="unreadable_records", count=1)] and sheet["conclusion"] == "hold"
    assert (sheet["photos"], sheet["misses"], sheet["load"]) == (before["photos"], before["misses"], before["load"])
    made = item.create()
    _, _, (row,) = sheets.load(item.project, store.read_state(item.project), made["id"])
    assert (row["kind"], row["name"], row["decisionId"]) == ("unreadable", "odd.png", record["decisionId"])

    with ledger.connection(store.v2_dir(item.project)) as db:
        ledger.save(db, record)  # a fresh decision has no damaged assignment
    again = item.preview()
    assert again["photos"] == counted["photos"] and again["conclusion"] == "expandable"


@pytest.mark.usefixtures("opened_release")
def test_a_sample_assignment_of_the_usual_form_is_read(item):
    ready(item)
    before = item.preview()["photos"]
    record, = item.add("NG")
    from backend.api.v2 import field_evidence
    from backend.tests.test_field_evidence import config

    with ledger.connection(store.v2_dir(item.project)) as db:
        assignment = field_evidence.assign(db, config("model"), record["photoHash"], "part", "run", None, False, True)
    rewrite(item, record, json.dumps(dict(record, fieldAssignment=assignment)))
    sheet = item.preview()
    assert codes(sheet) == ["missed_defects"] and sheet["photos"]["total"] == before["total"] + 1


@pytest.mark.usefixtures("opened_release")
def test_a_damaged_record_that_was_decided_again_is_no_evidence_and_not_passed_over(item):
    """Nobody knows what the model had said: a reject is named as one that cannot be judged again."""
    ready(item)
    record, = item.add("NG", modelId="unknown", initialReasons=["record_damaged"], modelVerdict=None, modelWouldPass=None,
                       score=None, prediction=None, policy=None)
    sheet = item.preview()
    assert codes(sheet) == [] and sheet["photos"]["unjudged"] == 1
    assert (sheet["misses"]["unanswered"], sheet["misses"]["defectiveParts"]) == (1, 97)


@pytest.mark.usefixtures("opened_release")
def test_a_number_that_json_does_not_know_is_no_damage(item):
    ready(item)
    record, = item.add("NG", candidate=True, name="odd.png")
    rewrite(item, record, json.dumps(dict(record, inputStats=dict(mean=float("nan")))))
    sheet = item.preview()
    assert codes(sheet) == ["missed_defects"] and sheet["misses"]["missedParts"] == 1


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("truth,group", [("NG", "conflicting"), ("OK", "unconfirmed")])
def test_a_history_with_an_entry_nobody_can_read_is_no_favourable_evidence(item, truth, group):
    """The entry could have been anything: ``opinions`` reads it as a dispute that never ends, and the pass is none at
    any exit. The sheet holds until somebody decides the photo again."""
    ready(item)
    before = item.preview()["photos"]
    run = item.deleted_run("e" * 32)
    entry = dict(at=item.clock.isoformat(), actor="inspector", decision=truth, revision=1, pid=1,
                 act=dict(kind="decide", verdict=truth))
    item.add(truth, source="run", runId=run, rowId=1, decisionId=run + "-1", overrideHistory=["?", entry])
    after = item.preview()
    assert after["photos"] == dict(before, total=before["total"] + 1, **{group: before[group] + 1})
    assert codes(after) == [group]


def test_an_inspection_that_cannot_be_opened_does_not_stop_the_reading_of_the_others(item, monkeypatch):
    import sqlite3
    from backend.api.v2 import inspection
    wanted = []

    def folder(project, entry):
        path = inspection.home(project) / entry["runId"]
        path.mkdir(parents=True, exist_ok=True)
        return path

    def pixels(root, rows):
        wanted.append(root.name)
        if root.name == "a" * 32:
            raise sqlite3.DatabaseError("file is not a database")
        return {row["photoHash"]: "shown:" + row["photoHash"] for row in rows}

    monkeypatch.setattr(evaluation_newness, "_run_folder", folder)
    monkeypatch.setattr(evaluation_newness, "_run_pixels", pixels)
    entries = [dict(runId=run * 32, rowId=1, photoHash=run * 64) for run in "ab"]
    evaluation_newness._catch_up(item.project, entries, {})
    stored = evaluation_newness.stored(item.project)
    assert wanted == ["a" * 32, "b" * 32]
    assert stored == {"b" * 64: (None, "shown:" + "b" * 64)}
    assert evaluation_newness.unopened(item.project) == {"a" * 64}  # looked for again, never stored as read


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("damage", [
    lambda file: file.write_bytes(b"no database"), lambda file: file.unlink()], ids=["damaged", "gone"])
def test_an_earlier_photo_whose_inspection_cannot_be_opened_holds_until_it_was_read(item, damage):
    """Its picture is not known, so a later photo in another file may be the same one. Neither the period nor deleting
    the inspection ends that; reading it does."""
    import sqlite3
    from contextlib import closing
    from backend.api.v2 import inspection
    earlier, run = saved(70), "f" * 32
    file = inspection.home(item.project) / run / "run.sqlite"
    file.parent.mkdir(parents=True)
    with closing(sqlite3.connect(file)) as db, db:
        db.execute("create table evidence(pid integer primary key, details text)")
        db.execute("insert into evidence values(1,?)", (
            json.dumps(dict(pixels=evaluation_newness.identities(earlier)[1])),))
    whole = file.read_bytes()
    ready(item)
    before = item.preview()
    assert before["conclusion"] == "expandable"

    item.add("NG", source="run", runId=run, rowId=1, decisionId=run + "-1", name="earlier.png", pixels=False,
             photoHash=hashlib.sha256(earlier).hexdigest(), time=(datetime.now(timezone.utc) - timedelta(days=11)).isoformat())
    damage(file)
    keep(item, saved(70, format="BMP"), "NG")

    def look(**period):
        with sheets._guard:
            sheets._shared.clear()  # a kept preview is up to a minute old
        return item.preview(**period)

    today = datetime.now(timezone.utc).astimezone().date().isoformat()
    for sheet in (look(), look(), look(firstDay=(item.clock - timedelta(days=2)).date().isoformat(), lastDay=today)):
        assert sheet["holds"] == [dict(code="unopened_inspections", count=1)] and sheet["conclusion"] == "hold"
        assert (sheet["evidence"]["parts"], sheet["newness"]["compared"]) == (0, 0)  # the copy adds to no evidence
    made = item.create()
    _, _, outside = sheets.load(item.project, store.read_state(item.project), made["id"])
    assert [(row["kind"], row["name"]) for row in outside] == [("unopened", "earlier.png")]
    html, _, xml = files(item.api, item.api.post(f"{item.base}/evaluation-sheets/{made['id']}/reports"))
    assert "earlier.png" in html and "earlier.png" in xml

    item.deleted_run(run)
    assert codes(look()) == ["unopened_inspections"]

    file.write_bytes(whole)
    sheet = look()
    assert sheet["conclusion"] == "expandable" and sheet["photos"]["before_fixed"] == 1
    assert sheet["misses"]["defectiveParts"] == sheet["evidence"]["parts"] == 97
    assert item.api.get(f"{item.base}/evaluation-sheets/{made['id']}").json()["conclusion"] == "hold"


@pytest.mark.usefixtures("opened_release")
def test_a_later_photo_whose_inspection_cannot_be_opened_is_only_not_compared(item):
    """Nothing new rests on it, so it holds nothing; it is still looked for again."""
    ready(item)
    data, run = saved(71), "f" * 32
    item.add("NG", source="run", runId=run, rowId=1, decisionId=run + "-1", pixels=False,
             photoHash=hashlib.sha256(data).hexdigest())
    sheet = item.preview()
    assert sheet["conclusion"] == "expandable" and sheet["newness"]["notCompared"] == 1
    assert (sheet["misses"]["defectiveParts"], sheet["evidence"]["parts"]) == (98, 97)
    assert hashlib.sha256(data).hexdigest() not in evaluation_newness.stored(item.project)


@pytest.mark.usefixtures("opened_release")
def test_unreadable_links_of_another_model_hold_the_sheet_by_name(item):
    ready(item)
    record, = item.add("NG", modelId="earlier", name="link.png")
    assert item.preview()["conclusion"] == "expandable"
    rewrite(item, record, json.dumps(dict(record, fieldAssignment="broken")))
    made = item.create()
    assert made["conclusion"] == "hold" and "unreadable_records" in codes(made)
    _, _, (row,) = sheets.load(item.project, store.read_state(item.project), made["id"])
    assert (row["name"], row["decisionId"]) == ("link.png", record["decisionId"])


@pytest.mark.parametrize("failure", ["busy", "full"])
def test_the_pixel_store_can_skip_a_photo_without_stopping_inspection(item, monkeypatch, failure):
    from contextlib import closing
    path = store.v2_dir(item.project) / evaluation_newness.FILE
    connect = sqlite3.connect
    calls = []

    def opened(file, *args, **kwargs):
        if file == path:
            calls.append(kwargs.get("timeout"))
            if failure == "full":
                raise sqlite3.OperationalError("database or disk is full")
        return connect(file, *args, **kwargs)

    with closing(connect(path)) as busy, monkeypatch.context() as patch:
        if failure == "busy":
            busy.execute("begin exclusive")
        patch.setattr(sqlite3, "connect", opened)
        assert "one.png" in _inspect(item.api, item.pid, [("one.png", _image(10))])
        assert calls == [0]
    assert not evaluation_newness.stored(item.project)


@pytest.mark.usefixtures("opened_release")
def test_restore_reopens_the_stored_sheet_with_the_same_digest_and_pixel_evidence(item, tmp_path):
    from backend.api.routes_project import _load_project_unfenced

    model = Path(item.project["models_dir"]) / "model"
    model.mkdir(parents=True, exist_ok=True)
    (model / "stub.bin").write_bytes(b"fixture")
    ready(item)
    made = item.create()
    relative = Path(sheets.FOLDER) / f"{made['id']}.json"
    digest = hashlib.sha256((store.v2_dir(item.project) / relative).read_bytes()).hexdigest()
    pixels = evaluation_newness.stored(item.project)
    assert pixels
    project_dir = Path(item.project["project_dir"])
    archive, target = tmp_path / "sheet.tar.gz", tmp_path / "restored"
    team_restore.backup(project_dir.parents[1], archive)
    team_restore.restore(target, archive)

    restored = _load_project_unfenced(target / "projects" / project_dir.name)
    state = store.read_state(restored)
    sheet, rows, _ = sheets.load(restored, state, made["id"])
    assert sheet.id == made["id"] and len(rows) == made["photos"]["total"]
    assert hashlib.sha256((store.v2_dir(restored) / relative).read_bytes()).hexdigest() == digest
    assert evaluation_newness.stored(restored) == pixels
