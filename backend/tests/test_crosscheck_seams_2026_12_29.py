"""Independent cross-check of the joined evaluation seams (44af4bc973) and restore seams (fd77c788b4).

Each case shows one finding of ``docs/rebuild/crosscheck-seams-2026-12-29.md`` and passes since that defect is repaired.
"""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sqlite3
import threading
from types import SimpleNamespace

import pytest

from backend.api.v2 import (
    decision_records,
    designation,
    evaluation_orientation as orientation,
    live_copies,
    notice_follow,
    record_recovery,
    report_tables,
    store,
)
from backend.engine.segmentation_runtime import assessment
from backend import team_restore, upgrade_changes, upgrade_return
from backend.tests import test_crosscheck_verdict as stand
from backend.tests import test_evaluation_orientation_2026_12_22 as earlier
from backend.tests import test_model_input_orientation_2026_12_22 as inputs
from backend.tests.evaluation_record import with_measured_files
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_crosscheck_merge_return_2026_12_29 import all_sent, sorting  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (fixtures)
    model_pass,
    stand_in,
    stored_evaluation_pass,
    terminal,
    upload,
)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_evaluation_orientation_2026_12_22 import prepared, started, verified  # noqa: F401  (fixture)
from backend.tests.test_evaluation_seams_2026_12_29 import (  # noqa: F401  (fixtures)
    inputs_known,
    kept_results_only,
    scores_known,
)
from backend.tests.test_restore_followup import (  # noqa: F401  (fixtures)
    client,
    decide,
    isolated,
    receiver,
    store_of,
    two_projects,
    until,
)
from backend.tests.test_restore_seams_2026_12_29 import (  # noqa: F401  (fixtures)
    PASS,
    REVIEW,
    backed_up,
    decided,
    held_names,
    percent,
    places,
    restored,
    settled,
)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_upgrade_changes_2026_12_23 import site  # noqa: F401  (fixture)
from backend.tests.test_v2_evaluation_charts import MODEL, seeded  # noqa: F401  (fixture)
from backend.tests.test_weak_model_no_pass_2026_12_25 import product  # noqa: F401  (fixture)


def _place_pass_copy(project, run, target, name="1-part.png"):
    passed = target / PASS
    passed.mkdir(parents=True, exist_ok=True)
    (passed / name).write_bytes(b"photo")
    place = target.stat()
    with decision_records.connection(store.v2_dir(project)) as db:
        live_copies.plan(
            db, run_id(run), str(target), [(1, name, "part.png", PASS)],
            snapshot="", output=f"{place.st_dev}:{place.st_ino}",
        )
        live_copies.published(db, run_id(run), "")
    return passed


@pytest.mark.usefixtures("opened_release")
def test_f1_already_examined_unknown_orientation_is_not_supposed_upright(
    prepared, scores_known, verified, stored_evaluation_pass, monkeypatch, tmp_path  # noqa: F811
):
    """A model already examined and settled as status='unknown' (photos beyond its split) must not be supposed upright
    while another background orientation check runs on the project."""
    api, project, base = prepared
    earlier.model_from_before(project)
    with_measured_files(project, MODEL)   # nothing but the orientation may hold the pass
    earlier.no_samples(project)
    assert started(project)[orientation.KEY]["status"] == "unaffected"
    assert orientation.stands(project, MODEL) and earlier.rule(project) == "stored_evaluation"

    stand._STORED_EVALUATION_PASSES["on"] = True
    stand_in(monkeypatch, model_pass)
    run = upload(api, base, ["part.png"], model=MODEL)
    terminal(api, run)
    assert stand.passed(api, run) == 1
    stand._STORED_EVALUATION_PASSES["on"] = False
    _place_pass_copy(project, run, tmp_path / "copies")

    # Replace the stored evaluation with one that claims 5 photos beyond the measured test split.
    more = len(earlier.TEST) + 5
    with store.edit_job(project, MODEL) as entry:
        entry["evaluation"].pop("predictionRows", None)
        entry["evaluation"].update(
            total=more,
            correct=more,
            evaluatedAt="2026-12-02T00:00:00",
            confusion=dict(labels=["NG", "OK"], cells=[[31, 0], [0, more - 31]]),
        )
    kept = started(project)[orientation.KEY]
    assert (kept["status"], kept["unread"]) == ("unknown", 5)
    assert not orientation.stands(project, MODEL)

    moves, real_queue = [], live_copies._queue

    def counted(db, copy, now, *args, **known):
        done = real_queue(db, copy, now, *args, **known)
        if done:
            moves.append((copy["pid"], now.label))
        return done

    monkeypatch.setattr(live_copies, "_queue", counted)
    entered, free = threading.Event(), threading.Event()
    monkeypatch.setattr(orientation, "check_project", lambda *_: (entered.set(), free.wait(60)))
    orientation.schedule(project)
    try:
        assert entered.wait(20)
        live_copies._compare_due(project)
        with orientation.but_for_the_check():
            assert not orientation.stands(project, MODEL)
        assert moves == [(1, REVIEW)]
    finally:
        free.set()
        assert orientation.idle(60)


@pytest.mark.usefixtures("opened_release")
def test_f2_restored_pass_copy_that_left_pass_folder_does_not_reenter_without_a_person(sorting):  # noqa: F811
    """After a pre-backup pass copy has moved out to the review folder on the restored server, lowering second-check
    must not move it back into the pass folder while no person has decided the photo since the restore."""
    live = sorting
    live.arrives("first.png", 1, 1)
    decided(live, "first.png", "NG")
    decided(live, "first.png", "OK")
    settled(live)
    until(lambda: places(live, "first.png") == [PASS])
    live.ends()
    backed_up(live)
    restored(live)
    percent(live.api, live.base, 100)
    settled(live)
    until(lambda: places(live, "first.png") == [REVIEW])
    percent(live.api, live.base, 0)
    settled(live)
    assert held_names(live) == ["first.png"]
    assert places(live, "first.png") == [REVIEW]


def test_f3_orientation_checks_the_stored_evaluation_that_opens_the_pass(prepared):  # noqa: F811
    """When entry['evaluation'] is upright validation results and entry['frozenResults'] holds turned test results,
    orientation checking must read frozenResults (the record that opens automatic pass) and hold the model."""
    _, project, _ = prepared
    inputs.fast_model_from_before(project, evaluation=earlier.TURNED_TEST)
    root = Path(project["models_dir"]) / MODEL
    (root / "classifier.onnx").unlink()
    (root / "best_model.pt").write_bytes(b"torch")
    (root / "model_meta.json").write_text(
        json.dumps(dict(classes=["NG", "OK"], passGate=dict(normalClass="OK", cutoff=.6))),
        encoding="utf-8",
    )
    with store.edit_job(project, MODEL) as entry:
        frozen = {key: value for key, value in entry["evaluation"].items() if key != "predictionRows"}
        entry["frozenResults"] = frozen
        entry["evaluation"] = dict(
            split="val",
            total=len(earlier.VALIDATION),
            correct=len(earlier.VALIDATION),
            usedForSelection=True,
            mistakes=[],
            evaluatedAt="2026-12-01T00:00:00",
            confusion=dict(labels=["NG", "OK"], cells=[[4, 0], [0, 3]]),
        )
    with_measured_files(project, MODEL)
    inputs_known(project)
    started(project)
    assert not orientation.stands(project, MODEL)
    assert earlier.rule(project) == "held"


@pytest.mark.parametrize("kind", ("validation_scores", "training_photos"))
def test_f4_photos_beyond_validation_or_training_part_are_unknown_and_hold(prepared, kind):  # noqa: F811
    """Extra validation scores or training photos beyond a non-empty frozen cohort must count as unread (unknown) and hold."""
    _, project, _ = prepared
    if kind == "validation_scores":
        earlier.model_from_before(project)
        scores_path = Path(project["models_dir"]) / MODEL / "validation_scores.json"
        scores = json.loads(scores_path.read_text(encoding="utf-8"))
        scores_path.write_text(json.dumps(scores + [["NG", "NG", .96]] * 5), encoding="utf-8")
        with store.edit_job(project, MODEL) as entry:
            entry["evaluation"][orientation.READ] = True
        with_measured_files(project, MODEL)
        inputs_known(project)
        kept = started(project)[orientation.KEY]
        assert (kept["status"], kept["unread"]) == ("unknown", 5)
    else:
        inputs.fast_model_from_before(project)
        inputs_known(project)
        with store.edit_job(project, MODEL) as entry:
            entry["splitCounts"]["train"] = 11
        kept = started(project)[orientation.KEY]
        assert (kept["training"]["status"], kept["training"]["unread"]) == ("unknown", 5)
    assert not orientation.stands(project, MODEL)
    assert earlier.rule(project) == "held"


def test_f5_segmentation_results_route_updates_pass_evidence_at_criterion_in_use(product):  # noqa: F811
    """When tightening reviewThreshold makes a validation defect a false pass, /results must expose the updated
    passEvidence.falsePasses rather than the old criterion's 0 (which causes the page to blame independent test)."""
    doors = product("segmentation", [.95] * 40)
    with store.edit_job(doors.project, MODEL) as entry:
        kept = entry["frozenResults"]
        val_row = next(row for row in kept["photos"] if row["split"] == "val" and row["defective"])
        val_row["score"] = .65
        val_row["foundRegions"] = [dict(area, confidence=.65) for area in val_row["foundRegions"]]
        kept.update(assessment(kept["photos"], .5))
        assert kept["passEvidence"]["falsePasses"] == 0
    doors.api.patch(doors.base, json={"reviewThreshold": .9}).raise_for_status()
    shown = doors.api.get(doors.model + "/results").raise_for_status().json()
    assert shown["evaluationFacts"]["missed"] == 0
    assert shown["passEvidence"]["allowAutomaticPass"] is False
    assert shown["passEvidence"]["falsePasses"] >= 1


def test_f6_segmentation_model_report_photo_rows_count_missed_locations_at_criterion_in_use(product):  # noqa: F811
    """The per-photo table in the model report must count missed locations at the criterion in use, agreeing with the
    summary table and class table (10 missed locations instead of 0)."""
    doors = product("segmentation", [.95] * 30 + [.8] * 10)
    with store.edit_job(doors.project, MODEL) as entry:
        kept = entry["frozenResults"]
        kept.update(assessment(kept["photos"], .5))
    doors.api.patch(doors.base, json={"reviewThreshold": .9}).raise_for_status()
    request = SimpleNamespace(
        app=doors.team.state.core,
        state=SimpleNamespace(scoped_project=doors.project),
        headers={},
        query_params={},
        path_params=dict(project_id=doors.project["id"]),
    )
    tables = report_tables.make_model(request, doors.project, MODEL, datetime.now(timezone.utc))
    summary_value, = (row[1] for row in tables[0].rows if row[0] == "위치를 찾지 못한 불량 사진")
    assert summary_value == 10
    evidence = next(table for table in tables if table.name == "사진별 결과")
    col = evidence.columns.index("찾지 못한 위치 수")
    assert sum(row[col] for row in evidence.rows) == 10


def test_f7_project_without_ledger_file_at_backup_never_reuses_delivery_numbers_after_restore(
    two_projects, tmp_path, receiver  # noqa: F811
):
    """A project that exists at backup time without a ledger file yet gets no restored_numbers floor; after restoring
    and registering the webhook, its reject notice reuses delivery ID 1 from the original server."""
    source, _, quiet, _ = two_projects
    for suffix in ("", "-wal", "-shm"):
        (store_of(source, quiet) / (decision_records.FILE + suffix)).unlink(missing_ok=True)
    assert not (store_of(source, quiet) / decision_records.FILE).exists()
    archive, root = tmp_path / "backup.tar.gz", tmp_path / "restored"
    team_restore.backup(source, archive)
    address = {"url": "https://receiver.test/mes"}
    with client(source) as api:
        assert api.put(f"/api/v2/projects/{quiet}/decision-webhook", json=address).status_code == 200
        for number in range(3):
            decide(source, quiet, f"after-{number}")
        all_sent(source, quiet)
    before = [number for number, _ in receiver]
    assert before
    team_restore.restore(root, archive)
    with client(root) as api:
        assert api.put(f"/api/v2/projects/{quiet}/decision-webhook", json=address).status_code == 200
        decide(root, quiet, "rejected-on-the-restored-server")
        all_sent(root, quiet)
    after = [number for number, _ in receiver[len(before):]]
    assert after and not (set(before) & set(after))


def test_f9_free_skip_does_not_go_backwards_on_13_digit_restored_numbers(tmp_path):
    """Because skip_key pads to 12 digits, 'run-skip-900000000000' sorts after 'run-skip-1770000000000' in SQL text order."""
    with decision_records.connection(tmp_path) as db:
        for identifier in ("run-skip-900000000000", "run-skip-900000000001", "run-skip-1770000000000"):
            db.execute("insert into mes.decisions(id,at,body) values(?,?,?)", (identifier, "2026-12-29T00:00:00+00:00", "{}"))
        nxt = record_recovery.free_skip(db, "run", 1_770_000_000_000)
    assert nxt > 1_770_000_000_000
    assert record_recovery.skip_key("run", nxt) != "run-skip-900000000001"


@pytest.mark.usefixtures("opened_release")   # the data folder has a line connection
@pytest.mark.parametrize("kind", ("unknown_subfolder", "wal_writes"))
def test_f8_upgrade_changes_names_unknown_store_in_subfolder_or_with_wal_writes(site, kind):  # noqa: F811
    """An unknown database in an unlisted subfolder or changed only in its -wal file must be named as unread."""
    data, checkout = site
    if kind == "unknown_subfolder":
        upgrade_return.mark(data, checkout, phase="opened")
        db_path = data / "sso" / "tokens.sqlite"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(db_path)) as db, db:
            db.execute("create table tokens(id text)")
            db.execute("insert into tokens values('t1')")
        rows = upgrade_changes.compare(data, data / upgrade_return.KEPT / "data")
        assert any(row["kind"] == "unread" and "tokens.sqlite" in (row.get("id") or "") for row in rows)
    else:
        extra = data / "extra.sqlite"
        with closing(sqlite3.connect(extra)) as db, db:
            db.execute("pragma journal_mode=WAL")
            db.execute("create table notes(x text)")
            db.execute("pragma wal_checkpoint(TRUNCATE)")
        upgrade_return.mark(data, checkout, phase="opened")
        kept_extra = data / upgrade_return.KEPT / "data" / "extra.sqlite"
        shutil.copy2(extra, kept_extra)
        assert kept_extra.is_file()
        conn = sqlite3.connect(extra)
        try:
            conn.execute("pragma journal_mode=WAL")
            conn.execute("insert into notes values('secret')")
            conn.commit()
            assert (data / "extra.sqlite-wal").stat().st_size > 0
            rows = upgrade_changes.compare(data, data / upgrade_return.KEPT / "data")
        finally:
            conn.close()
        assert any(row["kind"] == "unread" and "extra.sqlite" in (row.get("id") or "") for row in rows)
