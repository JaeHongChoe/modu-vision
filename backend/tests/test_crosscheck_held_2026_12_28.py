"""Independent cross-check of the held-file, lost-ledger, edge-rule and unreadable-model changes (2026-12-28).

The service compares restored inspection files at startup.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import unicodedata
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

import pytest

from backend.api.v2 import (
    carried, decision_records, inspection, ledger_mark, line_answers, line_inference, live_copies,
    photo_pages, record_wait, store, unstarted,
)
from backend.engine.getitune_runtime import Classifier
from backend.tests import drift_seed
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import photo, run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS
from backend.tests.test_crosscheck_paths import shade, until
from backend.tests.test_crosscheck_verdict import (  # noqa: F401
    decide, model_pass, stand_in, stored_evaluation_pass, terminal, upload,
)
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import (  # noqa: F401
    CRACK, MODEL, OLD, SCRATCH, site,
)
from backend.tests.test_edge_labels_2026_12_27 import confirmed_line  # noqa: F401  (fixture)
from backend.tests.test_held_files_2026_12_27 import held
from backend.tests.test_line_prerequisites_2026_12_22 import infer, line_key, own_pass  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


def _checkpoint(db_path: Path) -> bytes:
    with closing(sqlite3.connect(db_path)) as db:
        db.execute("pragma wal_checkpoint(truncate)")
    return db_path.read_bytes()


def _replace_atomically(target: Path, data: bytes) -> None:
    for sidecar in (target.with_name(target.name + "-wal"), target.with_name(target.name + "-shm")):
        sidecar.unlink(missing_ok=True)
    tmp = target.with_name(target.name + ".restore-tmp")
    tmp.write_bytes(data)
    os.replace(tmp, target)


@pytest.mark.usefixtures("opened_release")
def test_f1_restart_finds_older_inspection_copy_with_reject(reviewers, own_pass, tmp_path_factory, monkeypatch):  # noqa: F811
    api, other, base, project = reviewers
    _, run1, summary1, _, send = own_pass
    data = png(dot=0)
    place = tmp_path_factory.mktemp("f1-folders")
    out_dir = place / "out"
    out_dir.mkdir()
    config = place / "folders.json"
    config.write_text(json.dumps({"input": {}, "output": {"sorted": str(out_dir)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(out_dir))

    # 1. A person rejects photo 1 in run1; snapshot that finished inspection file.
    decide(other, run1, summary1, 1, "NG", 0).raise_for_status()
    assert carried.idle(30)
    run1_file = inspection.home(project) / run_id(run1) / "run.sqlite"
    older_bytes = _checkpoint(run1_file)
    # 2. The person changes their decision to OK so mes.photo_decisions no longer holds the reject.
    decide(other, run1, summary1, 1, "OK", 1, override=True).raise_for_status()
    assert carried.idle(30)
    # 3. Restore the older copy of run1/run.sqlite before service startup (change_mark disagrees with ledger).
    _replace_atomically(run1_file, older_bytes)
    with closing(sqlite3.connect(run1_file.resolve().as_uri() + "?mode=ro", uri=True)) as rdb:
        run_mark = rdb.execute("select mark from change_mark").fetchone()[0]
    with decision_records.connection(store.v2_dir(project)) as db:
        noted = db.execute("select mark from mes.carry_runs where run=?", (run_id(run1),)).fetchone()[0]
    assert run_mark != noted, f"precondition: restored run1 mark must differ from ledger ({run_mark} vs {noted})"

    _restart(project, service=True)
    # Without opening run1's page first, send the exact same picture through the line and a new folder inspection.
    line_answer = send("after-restore").raise_for_status().json()
    sent = api.post(base + "/models/model/inspections/upload",
                    files=[("files", ("same.png", data, "image/png"))]).raise_for_status().json()["id"]
    run2 = f"{base}/inspections/{sent}"
    terminal(api, run2)
    row2 = photo(api, run2)
    copied = api.post(run2 + "/copy", json={"folder": "sorted"})
    passed_files = [
        path for path in out_dir.rglob("*")
        if path.is_file() and path.parent.name == PASS
    ]

    assert line_answer["verdict"] != PASS and row2["verdict"] != "OK" and not passed_files, (
        line_answer["verdict"], row2["verdict"], copied.status_code, copied.text, passed_files,
    )


@pytest.mark.usefixtures("opened_release")
def test_f2_empty_ledger_without_marker_starts_and_passes(reviewers, own_pass):  # noqa: F811
    api, _, base, project = reviewers
    _, _, _, _, send = own_pass
    folder = store.v2_dir(project)
    ledger_file = folder / decision_records.FILE
    mark_file = folder / ledger_mark.FILE
    assert ledger_file.is_file()

    # Simulate a lost marker (or earlier failed marker write) paired with a truncated 0-byte ledger at startup.
    mark_file.unlink(missing_ok=True)
    for sidecar in (ledger_file.with_name(ledger_file.name + "-wal"), ledger_file.with_name(ledger_file.name + "-shm")):
        sidecar.unlink(missing_ok=True)
    ledger_file.unlink()
    ledger_file.write_bytes(b"")

    decision_records.forget(folder)
    carried.begin_again(project)
    assert not inspection.start_project(api.app.state.core, folder.parent)
    status = api.get(base + "/operations-status").raise_for_status().json()
    assert status["stopped"]["message"] == unstarted.LEDGER
    assert ledger_file.stat().st_size == 0
    ledger_file.unlink()
    unstarted.look_at_ledger(folder)
    assert unstarted.start_again(api.app.state.core, folder.parent)
    status = api.get(base + "/operations-status").raise_for_status().json()
    assert status["ledgerLoss"]["hadAddress"] is True


def test_f6_held_live_watch_vanishes_from_operations_status(reviewers, tmp_path_factory, monkeypatch):  # noqa: F811
    api, _, base, project = reviewers
    place = tmp_path_factory.mktemp("f6-folders")
    inbox = place / "cam"
    inbox.mkdir()
    config = place / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(inbox)}, "output": {}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(inbox))
    monkeypatch.setattr(inspection, "load_watch_model", lambda request, project, recipe: object())
    monkeypatch.setattr(record_wait, "READ_SECONDS", 0.2)

    started = api.post(base + "/models/model/inspections/watch", json={"folder": "cam", "quietSeconds": 0.1})
    wid = started.raise_for_status().json()["id"]
    run = f"{base}/inspections/{wid}"
    try:
        until(lambda: len(api.get(base + "/operations-status").raise_for_status().json()["watches"]) == 1, 30)
        run_file = inspection.home(project) / wid / "run.sqlite"
        with held(run_file):
            resp = api.get(base + "/operations-status")
    finally:
        api.post(run + "/cancel")
        until(lambda: not inspection._workers, 30)

    assert resp.status_code == 503 and resp.json()["code"] == "record_file_in_use"


def test_watch_alerts_keep_a_held_input_and_follow_the_healthy_one(reviewers, monkeypatch):
    from backend.api.v2 import operations_status as ops

    api, _, base, project = reviewers
    directory = store.v2_dir(project)
    ids = [str(i) * 32 for i in (1, 2, 3)]
    for wid in ids:
        root = inspection.home(project) / wid
        root.mkdir(parents=True)
        (root / "run.sqlite").touch()

    def read(project, root, active, default, now, settings=None):
        if root.name == ids[0]:
            raise sqlite3.OperationalError("database is locked")
        if root.name == ids[1]:
            raise sqlite3.DatabaseError("file is not a database")
        return ops.input_status(root.name, active, active, 1, 1, 10, "running", now=now)

    monkeypatch.setattr(ops, "_watch_source", read)
    monkeypatch.setattr(ops.alert_retries, "webhook_enabled", lambda db: True)
    with decision_records.connection(directory) as db:
        db.execute("insert into mes.input_stopped values('watch',?,?)", (ids[0], "prior"))
        db.execute("insert into mes.mail_route(id,recipients) values(1,'[]')")
        db.execute("insert into mes.mail_active values('watch',?,?)", (ids[0], "prior"))
    ops.queue_alerts(project)
    with decision_records.connection(directory) as db:
        assert ops._stopped(db)["watch", ids[0]] == "prior"
        assert ("watch", ids[2]) in ops._stopped(db)
        mail = dict(db.execute("select id,last_photo from mes.mail_active where kind='watch'"))
        assert mail[ids[0]] == "prior" and ids[2] in mail
    (inspection.home(project) / ids[0] / "run.sqlite").unlink()
    status = api.get(base + "/operations-status").raise_for_status().json()
    assert status["stopped"]["inspections"] == [ids[1]]
    assert [item["id"] for item in status["watches"]] == [ids[2]]


def test_f7_waiting_watch_lifts_hold_early_and_never_judges_photo(reviewers, tmp_path_factory, monkeypatch):  # noqa: F811
    api, _, base, project = reviewers
    place = tmp_path_factory.mktemp("f7-folders")
    inbox = place / "cam"
    inbox.mkdir()
    config = place / "folders.json"
    config.write_text(json.dumps({"input": {"cam": str(inbox)}, "output": {}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(inbox))
    stand_in(monkeypatch, model_pass)
    monkeypatch.setattr(inspection, "load_watch_model", lambda request, project, recipe: object())
    monkeypatch.setattr(inspection, "STOP_RETRY_SECONDS", 0.15)
    monkeypatch.setattr(record_wait, "seconds", lambda directory, usual: min(usual, 0.2))

    started = api.post(base + "/models/model/inspections/watch", json={"folder": "cam", "quietSeconds": 0.1})
    wid = started.raise_for_status().json()["id"]
    run = f"{base}/inspections/{wid}"
    run_file = inspection.home(project) / wid / "run.sqlite"
    cat_file = store.v2_dir(project) / "catalog.sqlite"

    def said():
        """A page waits 0.2 s for a held record file here, and the worker of a slow machine holds one longer: the page
        is asked again, also when what it could not read in time are the repeats queued for this inspection."""
        answer = api.get(run)
        if answer.status_code == 503 and answer.json()["code"] in ("record_file_in_use", "decision_change_pending"):
            return {}
        return answer.raise_for_status().json()

    try:
        until(lambda: said().get("state") == "running", 30)
        with held(cat_file):
            with held(run_file):
                (inbox / "waited.png").write_bytes(png(dot=7))
                until(lambda: unstarted.waits(project, wid) is not None, 15)
            # Several retries with the catalogue still held must not stop the watch.
            time.sleep(0.8)
            (inbox / "second.png").write_bytes(png(dot=8))
        status = {}
        until(lambda: status.update(said()) or status.get("processed") == 2, 30)
    finally:
        api.post(run + "/cancel")
        until(lambda: not inspection._workers, 30)

    rows = api.get(run + "/photos").raise_for_status().json()["items"]
    assert sorted(row["name"] for row in rows) == ["second.png", "waited.png"]
    assert status.get("stopReason") is None and status.get("processed") == 2, (
        status.get("state"), status.get("stopReason"), status.get("processed"),
    )


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("repeat", [False, True])
def test_f3_handover_sends_pass_after_deadline_while_ledger_records_recheck(repeat, reviewers, own_pass, monkeypatch):  # noqa: F811
    api, _, base, project = reviewers
    _, _, _, _, _ = own_pass
    key = line_key(api, base, "라인")
    if repeat:
        prior = infer(api, base, key, png(dot=0), request="late-handover", timeoutSeconds=5).raise_for_status().json()
        assert prior["verdict"] == PASS
    base_now = time.monotonic()
    clock = Mock(wraps=time)
    clock.monotonic.return_value = base_now
    check = line_answers._gone

    async def expire_at_handover(receive):
        gone = await check(receive)
        clock.monotonic.return_value = base_now + 60
        return gone

    monkeypatch.setattr(line_inference, "time", clock)
    monkeypatch.setattr(line_answers, "time", clock)
    monkeypatch.setattr(line_answers, "_gone", expire_at_handover)

    resp = infer(api, base, key, png(dot=0), request="late-handover", timeoutSeconds=5).raise_for_status().json()
    with decision_records.connection(store.v2_dir(project)) as db:
        stored = json.loads(db.execute("select body from mes.decisions where id=?", (resp["decisionId"],)).fetchone()[0])
        pixels = db.execute("select pixels from mes.line_words where id=?", (resp["decisionId"],)).fetchone()
        assert pixels and pixels[0] == stored["photoPixels"] == line_inference._pixels(png(dot=0))

    assert (resp["verdict"], resp["reasons"]) == ("재검", ["timeout"])
    assert resp["reasonDetails"][0]["code"] == "timeout"
    if repeat:
        assert stored["passStopped"]["reason"] == "timeout"
    else:
        assert (stored["verdict"], stored["reasons"]) == ("재검", ["timeout"])
        assert stored["fieldAssignment"]["automaticPass"] is False and stored["fieldAssignment"]["passWithheld"]


@pytest.mark.usefixtures("opened_release", "line_passes", "real_watch")
def test_f4_confirmation_after_the_line_took_its_policy_is_too_late(site, monkeypatch):  # noqa: F811
    """Control the moment the watch first confirms the input instead of racing the service loop."""
    from backend.api.v2 import drift_watch

    monkeypatch.setattr(drift_watch, "tick", lambda *args, **kwargs: None)
    place = site(OLD)
    place.train()
    with store.transaction(place.project) as state:
        state[drift_watch.REFERENCE] = drift_seed.baseline(MODEL)
    key = line_key(place.api, place.base, "검사")
    stream = drift_watch.LINE + key["id"]

    def confirm_while_scoring(*_):
        state = store.metadata(place.project)[0]
        assert drift_watch.unwatched(state, MODEL, stream) == drift_watch.COLLECTING
        drift_seed.confirm_inputs(state, MODEL, stream)
        assert drift_watch.unwatched(state, MODEL, stream) is None
        return OLD, .99

    monkeypatch.setattr(Classifier, "predict", confirm_while_scoring)
    first = infer(place.api, place.base, key, place.picture(), request="first").raise_for_status().json()
    assert (first["verdict"], first["reasons"]) == ("재검", ["pass_candidate_held"])
    assert first["reasonDetails"][0]["message"]
    with decision_records.connection(store.v2_dir(place.project)) as db:
        record = json.loads(db.execute("select body from mes.decisions where id=?", (first["decisionId"],)).fetchone()[0])
    # The criterion is frozen before scoring. The field assignment uses the later confirmation.
    assert drift_watch.held_by_watch(record["policy"]["passCriterion"])
    assert not record["fieldAssignment"]["suspended"]
    monkeypatch.setattr(Classifier, "predict", lambda *_: (OLD, .99))
    assert infer(place.api, place.base, key, place.picture(), request="next").raise_for_status().json()["verdict"] == PASS


@pytest.mark.usefixtures("opened_release")
def test_f4_unlearned_defect_label_does_not_hold_line_resend_or_pass_copies(confirmed_line, monkeypatch, tmp_path_factory):  # noqa: F811
    place, key = confirmed_line
    api, base = place.api, place.base
    folders_place = tmp_path_factory.mktemp("f4-folders")
    out_dir = folders_place / "out"
    out_dir.mkdir()
    extra = folders_place / "extra"
    extra.mkdir()
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", f"{place.inbox}:{folders_place}")
    registered = api.post("/api/v2/server/inspection-folders", json=dict(name="sorted", input=str(extra), output=str(out_dir)))
    assert registered.status_code == 201, registered.text
    pic = place.picture()
    first = infer(api, base, key, pic, request="k-before").raise_for_status().json()
    assert first["verdict"] == PASS, first["reasons"]

    sent = api.post(f"{base}/models/{MODEL}/inspections/upload",
                    files=[("files", ("before.png", place.picture(), "image/png"))]).raise_for_status().json()["id"]
    run = f"{base}/inspections/{sent}"
    terminal(api, run)
    api.post(run + "/copy", json={"folder": "sorted"}).raise_for_status()
    assert any(path.is_file() and path.parent.name == PASS for path in out_dir.rglob("*"))

    from backend.api.v2 import notice_follow

    def mark():
        directory = store.v2_dir(place.project)
        with decision_records.connection(directory) as db:
            return notice_follow.settings_mark(directory, db)

    def current():
        with decision_records.connection(store.v2_dir(place.project)) as db:
            row = db.execute("select body from mes.decisions where id=?", (first["decisionId"],)).fetchone()
        return line_inference.automatic_pass_stop(place.project, store.metadata(place.project)[0], json.loads(row[0]))

    api.post(base + "/labels", json=dict(name="찍힘")).raise_for_status()
    before = mark()
    assert current() is None
    place.move("찍힘")
    reason = "label_added_after_training"
    assert mark() != before and current() == reason
    status = api.get(base + "/operations-status").raise_for_status().json()
    assert status["passCriterion"]["reason"] == reason and status["passCriterion"]["rule"] == "held"
    from backend.api.v2 import report_tables
    result = api.get(f"{base}/models/{MODEL}/results").raise_for_status().json()
    _, _, _, policy, rows, _ = report_tables.model_rows(None, place.project, MODEL, recorded_result=result)
    assert policy["fieldReason"] == reason and all(row["verdict"] != "OK" for row in rows)
    fresh = infer(api, base, key, place.picture(), request="k-after").raise_for_status().json()
    assert (fresh["verdict"], fresh["reasons"]) == ("재검", ["label_added_after_training"])

    resend = infer(api, base, key, pic, request="k-before").raise_for_status().json()
    # Request a fresh comparison, even if an earlier one is running, and finish all its moves.
    live_copies.settle(place.project, retry=True, start=True, wait=None)
    passed_files = [path for path in out_dir.rglob("*") if path.is_file() and path.parent.name == PASS]

    assert resend["verdict"] == "재검" and resend["reasons"] == [reason] and not passed_files, (
        resend["verdict"], resend.get("reasons"), passed_files,
    )
    # Control the next round ourselves. An automatic retry could otherwise return the copy first.
    monkeypatch.setattr(live_copies, "retry_waiting", lambda *_: 0)
    live_copies.settle(place.project, wait=None, join=True)
    with store.transaction(place.project) as state:
        for item in state["photos"].values():
            if item["label"] == "찍힘":
                item["label"] = SCRATCH
    # The settings are those of before, but the key that was refused stays refused. A new photo is judged by the state of today.
    assert mark() == before and current() == reason
    again = infer(api, base, key, pic, request="k-before").raise_for_status().json()
    assert (again["verdict"], again["reasons"]) == ("재검", [reason])
    assert infer(api, base, key, place.picture(), request="k-new").raise_for_status().json()["verdict"] == PASS
    # Reproduce the old assertion just before the rename. A request only waits REQUEST_SECONDS,
    # even with join=True. The worker is entitled to finish after that answer.
    entered, resume = threading.Event(), threading.Event()
    move = live_copies._into_pass_folder

    def paused(*args):
        entered.set()
        assert resume.wait(30)
        return move(*args)

    with monkeypatch.context() as patch:
        patch.setattr(live_copies, "_into_pass_folder", paused)
        try:
            assert live_copies.settle(place.project, retry=True, start=True, join=True) == 0
            assert entered.wait(30)
            assert not any(path.parent.name == PASS for path in out_dir.rglob("*") if path.is_file())
        finally:
            resume.set()
            live_copies.settle(place.project, wait=None, join=True)
    assert any(path.parent.name == PASS for path in out_dir.rglob("*") if path.is_file())

    # An explicit human decision still stands when the model loses permission again.
    decide(api, run, api.get(run).json(), 1, "OK", 0, override=True, visibleMs=600).raise_for_status()
    place.move("찍힘")
    assert current() == reason
    live_copies.settle(place.project, retry=True, start=True, wait=None)
    assert any(path.parent.name == PASS for path in out_dir.rglob("*") if path.is_file())


def test_f5_unreadable_ledger_mark_hides_and_erases_unconfirmed_ledger_loss(reviewers, monkeypatch):  # noqa: F811
    api, _, base, project = reviewers
    folder = store.v2_dir(project)
    with decision_records.connection(folder):
        pass
    (folder / decision_records.FILE).unlink()
    decision_records.forget(folder)
    _restart(project, service=True)

    loss = api.get(base + "/operations-status").raise_for_status().json().get("ledgerLoss")
    assert loss is not None, "precondition: lost ledger must record unconfirmed ledgerLoss"

    mark_path = folder / ledger_mark.FILE
    real_read_bytes = Path.read_bytes
    deny = [True]

    def maybe_deny(self):
        if deny and self == mark_path:
            raise PermissionError("held")
        return real_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", maybe_deny)
    during = api.get(base + "/operations-status").raise_for_status().json().get("ledgerLoss")
    assert not ledger_mark.address(folder, False)
    assert api.post(base + "/operations-status/ledger-loss/acknowledge", json=loss).status_code == 503
    deny.clear()
    after = api.get(base + "/operations-status").raise_for_status().json().get("ledgerLoss")
    disk_loss = json.loads(real_read_bytes(mark_path)).get("loss")

    assert during == after == loss
    assert disk_loss == {key: value for key, value in loss.items() if value is not None}
    mark_path.write_bytes(b"{")
    assert ledger_mark.address(folder, False)
    assert json.loads(mark_path.read_bytes())["loss"] == disk_loss


# The expectation was changed on 2026-12-30 by the coordinator's ruling: docs/rebuild/late-requests-second-2026-12-30.md, Q1.
@pytest.mark.usefixtures("opened_release")
def test_f8_decomposed_hangul_photo_label_triggers_false_unlearned_defect_hold(site, monkeypatch):  # noqa: F811
    place = site(OLD)
    place.train()
    monkeypatch.setattr(Classifier, "predict", lambda *_: (OLD, .99))
    model = f"{place.base}/models/{MODEL}"

    before = place.api.post(model + "/predict", files=dict(file=("part.png", place.picture(), "image/png"))).raise_for_status().json()
    assert before["verdict"] == "OK", before

    with store.transaction(place.project) as state:
        pid = next(key for key, item in state["photos"].items() if item.get("label") == CRACK)
        state["photos"][pid]["label"] = unicodedata.normalize("NFD", CRACK)

    after = place.api.post(model + "/predict", files=dict(file=("part.png", place.picture(), "image/png"))).raise_for_status().json()
    assert (after["verdict"], after.get("reason")) == ("REVIEW", "label_added_after_training")



def test_review_pace_reports_damaged_rows_once(reviewers):
    from backend.tests.test_review_pace_2026_12_20 import period

    api, _, base, project = reviewers
    with decision_records.connection(store.v2_dir(project)) as db:
        # Bypass the JSON expression indexes on this fixture connection only.
        db.create_function("json_extract", 2, lambda *_: None, deterministic=True)
        db.executemany("insert into mes.decisions values(?,?,?)",
                       [("broken", "", "{"), ("list", "", "[]"), ("bad-history", "", '{"overrideHistory":3}')])
    page = api.get(base + "/review-pace", params=period()).raise_for_status().json()
    assert page["unreadableRecords"] == 3 and page["items"] == []


def test_projects_names_the_same_damaged_catalogue_as_home(reviewers):
    api, _, _, project = reviewers
    (store.v2_dir(project) / "catalog.sqlite").write_bytes(b"broken" * 100)
    listed = api.get("/api/v2/projects").raise_for_status().json()
    home = api.get("/api/v2/home").raise_for_status().json()
    assert listed["stoppedProjects"] == home["stoppedProjects"]
    assert listed["stoppedProjects"][0]["projectId"] == project["id"]
