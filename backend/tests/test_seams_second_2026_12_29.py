"""The second repair of the orientation check and of the restore (docs/rebuild/seams-second-2026-12-29.md)."""
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3

import pytest

from backend import restore_notices, team_restore, upgrade_changes, upgrade_return
from backend.api.v2 import carried, decision_records, evaluation_orientation as orientation, ledger_mark, live_copies, record_recovery, store, watch
from backend.engine.segmentation_runtime import assessment
from backend.tests import test_crosscheck_verdict as stand
from backend.tests import test_evaluation_orientation_2026_12_22 as earlier
from backend.tests.evaluation_record import with_measured_files
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import a_drift_hold, a_round_of_the_loop, another_operating_model, ends_at
from backend.tests.test_crosscheck_merge_return_2026_12_29 import sorting  # noqa: F401
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_evaluation_orientation_2026_12_22 import prepared, started, verified  # noqa: F401
from backend.tests.test_evaluation_seams_2026_12_29 import fast_model, inputs_known, kept_results_only, scores_known  # noqa: F401
from backend.tests.test_restore_followup import client, isolated, receiver, store_of, two_projects, until  # noqa: F401
from backend.tests.test_restore_seams_2026_12_29 import (  # noqa: F401
    PASS, REVIEW, at, backed_up, copied, decided, held_names, percent, places, restored, saved, settled,
)
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.test_upgrade_changes_2026_12_23 import FOLDER, site, table  # noqa: F401
from backend.tests.test_v2_evaluation_charts import MODEL, seeded  # noqa: F401
from backend.tests.test_weak_model_no_pass_2026_12_25 import product  # noqa: F401

# ---------------------------------------------------------------- a model with several stored results

KEPT = ("frozenResults", "resultSummary")


def on_validation(**said):
    """Another evaluation of the same model, of its validation photos."""
    return dict(dict(split="val", total=len(earlier.VALIDATION), correct=len(earlier.VALIDATION), usedForSelection=True,
                     mistakes=[], evaluatedAt="2026-12-01T00:00:00",
                     confusion=dict(labels=["NG", "OK"], cells=[[4, 0], [0, 3]])), **said)


def also(project, key, **evaluation):
    """What was ``evaluation`` lies under ``key``, without its rows, and ``evaluation`` is of the validation photos."""
    with store.edit_job(project, MODEL) as entry:
        entry[key] = {name: value for name, value in entry["evaluation"].items() if name != "predictionRows"}
        entry["evaluation"] = on_validation(**evaluation)
    with_measured_files(project, MODEL)
    inputs_known(project)


def more(result, count):
    """The same result, of so many good photos more than its part holds."""
    cells = [list(row) for row in result["confusion"]["cells"]]
    cells[1][1] += count
    return dict(result, total=result["total"] + count, correct=result["correct"] + count,
                confusion=dict(result["confusion"], cells=cells))


@pytest.mark.parametrize("key", KEPT)
def test_turned_photos_of_any_stored_result_hold_the_model(prepared, scores_known, key):  # noqa: F811
    _, project, _ = prepared
    fast_model(project, evaluation=earlier.TURNED_TEST)
    also(project, key)
    kept = started(project)[orientation.KEY]
    assert (kept["status"], kept["photos"], kept["unread"]) == ("affected", 2, 0)
    assert set(kept["looked"]) == {"evaluation", key}
    assert not orientation.stands(project, MODEL) and earlier.rule(project) == "held"


@pytest.mark.parametrize("key", KEPT)
def test_a_new_upright_evaluation_does_not_speak_for_an_older_result(prepared, scores_known, key):  # noqa: F811
    """``evaluation`` was measured by a version that turns photos upright. The result beside it is an older one."""
    _, project, _ = prepared
    fast_model(project)
    also(project, key, **{orientation.READ: True})
    with store.edit_job(project, MODEL) as entry:
        entry.pop(orientation.KEY, None)
        entry[key] = more(entry[key], 5)
    kept = started(project)[orientation.KEY]
    assert (kept["status"], kept["unread"]) == ("unknown", 5) and not orientation.stands(project, MODEL)


def test_the_figures_that_the_result_page_copied_are_no_other_measurement(prepared, scores_known):  # noqa: F811
    _, project, _ = prepared
    fast_model(project)
    with store.edit_job(project, MODEL) as entry:
        entry["evaluation"][orientation.READ] = True
        entry["frozenResults"] = {key: entry["evaluation"][key] for key in orientation.SAME}
    kept = started(project)[orientation.KEY]
    assert set(kept["looked"]) == {"evaluation"} and orientation.stands(project, MODEL)


@pytest.mark.parametrize("key", KEPT)
def test_a_record_that_names_less_than_is_stored_is_asked_again(prepared, scores_known, key):  # noqa: F811
    _, project, _ = prepared
    fast_model(project, evaluation=earlier.TURNED_TEST)
    also(project, key)
    before = dict(status="unaffected", photos=0, unread=0)
    with store.edit_job(project, MODEL) as entry:
        entry[orientation.KEY] = dict(before, evaluatedAt="2026-12-01T00:00:00", checkedAt="2026-12-24T00:00:00", training=before)
    assert not orientation.stands(project, MODEL)
    assert started(project)[orientation.KEY]["status"] == "affected"


def test_a_result_that_came_after_the_check_is_asked_too(prepared, scores_known):  # noqa: F811
    _, project, _ = prepared
    fast_model(project)
    started(project)
    assert orientation.stands(project, MODEL)
    also(project, "resultSummary")
    assert not orientation.stands(project, MODEL)
    assert started(project)[orientation.KEY]["status"] == "unaffected" and orientation.stands(project, MODEL)


# ---------------------------------------------------------------- photos beyond a part

def test_two_results_of_one_part_measured_the_same_unnamed_photos(prepared, scores_known):  # noqa: F811
    _, project, _ = prepared
    kept_results_only(project)
    with store.edit_job(project, MODEL) as entry:
        entry["resultSummary"], entry["frozenResults"] = more(entry["frozenResults"], 3), more(entry["frozenResults"], 5)
    kept = started(project)[orientation.KEY]
    assert (kept["status"], kept["unread"]) == ("unknown", 5) and set(kept["looked"]) == set(KEPT)


def test_photos_beyond_every_part_are_counted_together_and_said(prepared):  # noqa: F811
    _, project, _ = prepared
    fast_model(project)
    path = Path(project["models_dir"]) / MODEL / "validation_scores.json"
    path.write_text(json.dumps(json.loads(path.read_text()) + [["NG", "NG", .96]] * 4))
    with store.edit_job(project, MODEL) as entry:
        entry["evaluation"].pop("predictionRows")
        entry["evaluation"] = more(entry["evaluation"], 3)
        entry["splitCounts"]["train"] += 2
    with_measured_files(project, MODEL)
    inputs_known(project)
    kept = started(project)[orientation.KEY]
    assert (kept["status"], kept["unread"]) == ("unknown", 7)
    assert (kept["training"]["status"], kept["training"]["unread"]) == ("unknown", 2)
    assert "7장" in orientation.sentence(orientation.required(project, MODEL))
    assert "2장" in orientation.training_sentence(orientation.training(project, MODEL))


# ---------------------------------------------------------------- what a finished check answered

@pytest.mark.parametrize("part", ("evaluation", "training"))
def test_an_unknown_answer_holds_while_another_model_is_examined(prepared, part, monkeypatch):  # noqa: F811
    _, project, _ = prepared
    fast_model(project)
    with orientation.but_for_the_check():
        assert orientation.stands(project, MODEL), "nobody has examined it"
    with store.edit_job(project, MODEL) as entry:
        if part == "training":
            entry["splitCounts"]["train"] += 5
        else:
            entry["evaluation"].pop("predictionRows")
            entry["evaluation"] = more(entry["evaluation"], 5)
    kept = started(project)[orientation.KEY]
    assert (kept if part == "evaluation" else kept["training"])["status"] == "unknown"
    monkeypatch.setattr(orientation, "checking", lambda *_: True)
    with orientation.but_for_the_check():
        assert not orientation.stands(project, MODEL)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("answered", (True, False), ids=("its check has answered", "its check has still to answer"))
def test_the_pass_copy_of_an_examined_model_leaves_while_another_model_is_examined(
        prepared, verified, monkeypatch, tmp_path, answered):  # noqa: F811
    """Nothing but the answer about the training photos holds this pass. The copy of a model that nobody has examined stays."""
    api, project, base = prepared
    fast_model(project)
    earlier.no_samples(project)
    started(project)
    stand.stand_in(monkeypatch, stand.model_pass)
    run = stand.upload(api, base, ["part.png"], model=MODEL)
    stand.terminal(api, run)
    assert stand.passed(api, run) == 1
    passed = tmp_path / "copies" / PASS
    passed.mkdir(parents=True)
    (passed / "1-part.png").write_bytes(b"photo")
    place, moves, queue = passed.parent.stat(), [], live_copies._queue
    with decision_records.connection(store.v2_dir(project)) as db:
        live_copies.plan(db, run_id(run), str(passed.parent), [(1, "1-part.png", "part.png", PASS)], snapshot="",
                         output=f"{place.st_dev}:{place.st_ino}")
        live_copies.published(db, run_id(run), "")
    with store.edit_job(project, MODEL) as entry:
        entry["splitCounts"]["train"] += 5
        entry.pop(orientation.KEY)
    if answered:
        assert started(project)[orientation.KEY]["training"]["status"] == "unknown"

    def counted(db, copy, now, *args, **known):
        done = queue(db, copy, now, *args, **known)
        moves.extend([(copy["pid"], now.label)] * bool(done))
        return done

    monkeypatch.setattr(live_copies, "_queue", counted)
    monkeypatch.setattr(orientation, "checking", lambda *_: True)
    live_copies._compare_due(project)
    assert moves == [(1, REVIEW)] * answered


# ---------------------------------------------------------------- a copy that left the pass folder after the restore

def looked(live):
    a_round_of_the_loop(live.project)
    settled(live)


def lies(live, *folders):
    """Wait until the copies lie there. What a request left in the queue is carried out by the loop of the server."""
    def there():
        looked(live)
        return places(live, "first.png") == list(folders)

    until(there)


def passed_before_the_restore(live, *, by_a_person):
    live.arrives("first.png", 1, 1)
    until(lambda: places(live, "first.png") == [PASS])   # the watch has made its copy
    if by_a_person:
        decided(live, "first.png", "NG")
        decided(live, "first.png", "OK")
    lies(live, PASS)
    live.ends()


def back(live, *, count=1):
    """The reason is gone. Nobody has decided the photo on this server."""
    looked(live)
    assert places(live, "first.png") == [REVIEW] * count
    _restart(live.project)
    looked(live)
    assert places(live, "first.png") == [REVIEW] * count


def _no_hold(live):
    with store.transaction(live.project) as state:
        state.pop("driftHold")


def _first_model_again(live):
    live.api.put(live.base + "/models/model/active", json=dict(reason="모델 되돌림")).raise_for_status()


WAYS = {   # what takes the copy of a pass out, and what ends that
    "a changed setting": (True, lambda live: percent(live.api, live.base, 100), lambda live: percent(live.api, live.base, 0)),
    "a changed pass line": (False, lambda live: stand._STORED_EVALUATION_PASSES.update(on=False),
                            lambda live: stand._STORED_EVALUATION_PASSES.update(on=True)),
    "a hold": (False, lambda live: a_drift_hold(live), _no_hold),
    "a model that ends": (False, another_operating_model, _first_model_again),
}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("way", WAYS)
def test_a_copy_that_left_the_pass_folder_on_this_server_comes_back_for_a_person_only(sorting, way):  # noqa: F811
    live, (by_a_person, ends, stands_again) = sorting, WAYS[way]
    passed_before_the_restore(live, by_a_person=by_a_person)
    copied(live)   # a sorted copy beside the one of the live inspection
    backed_up(live)
    restored(live)
    looked(live)
    assert places(live, "first.png") == [PASS] * 2, "what lay there may stay"
    ends(live)
    lies(live, REVIEW, REVIEW)
    stands_again(live)
    back(live, count=2)
    decided(live, "first.png", "NG")
    decided(live, "first.png", "OK")
    lies(live, PASS, PASS)


@pytest.mark.usefixtures("opened_release")
def test_a_stop_between_the_move_and_its_record_does_not_bring_the_copy_back(sorting, monkeypatch):  # noqa: F811
    live = sorting
    passed_before_the_restore(live, by_a_person=True)
    backed_up(live)
    restored(live)
    with monkeypatch.context() as patch:
        ends_at(patch, "the file is renamed, nothing is recorded")
        percent(live.api, live.base, 100)
        live_copies.settle(live.project, wait=None, join=True)
        assert places(live, "first.png") == [REVIEW]
    percent(live.api, live.base, 0)
    back(live)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("upgrade", (False, True))
def test_a_server_that_an_earlier_version_restored_keeps_out_what_it_moved_out(sorting, upgrade):  # noqa: F811
    live = sorting
    passed_before_the_restore(live, by_a_person=True)
    backed_up(live)
    restored(live)
    with decision_records.connection(live.receiver.directory) as db:
        listed = db.execute("select id,snapshot from mes.restored_copies").fetchall()
        for name in ("moved", "listed"):
            db.execute(f"drop trigger if exists mes.restored_copy_{name}")
    assert listed
    percent(live.api, live.base, 100)
    lies(live, REVIEW)
    with decision_records.connection(live.receiver.directory) as db:   # as that version left it
        for name in ("moved", "listed"):
            db.execute(f"drop trigger if exists mes.restored_copy_{name}")
        db.executemany("insert or ignore into mes.restored_copies values(?,?)", listed)
    decision_records.forget(live.receiver.directory)   # the first start of this version
    _restart(live.project, upgrade=upgrade)
    percent(live.api, live.base, 0)
    back(live)


# ---------------------------------------------------------------- the numbers of a project without a ledger

def bare(root, name="line-1", **files):
    """A project that nobody has judged anything in: no ledger."""
    v2 = root / "projects" / name / "v2"
    v2.mkdir(parents=True)
    (v2 / "state.json").write_text("{}")
    for file, text in files.items():
        (v2 / file).write_text(text)
    return v2 / decision_records.FILE


def numbers(ledger):
    with closing(sqlite3.connect(ledger)) as db:
        return (dict(db.execute("select name,last from restored_numbers")), db.execute("select floor from restored_revision").fetchone()[0])


@pytest.mark.parametrize("queues", (None, ()), ids=("no ledger", "a ledger without a queue"))
def test_the_previous_release_counts_on_above_the_numbers_after_a_return(tmp_path, at, queues):  # noqa: F811
    """It knows the ledger and not the kept numbers, and makes its queue when the first address comes."""
    root = tmp_path / "data"
    ledger = bare(root) if queues is None else saved(root, queues=queues) / "projects/line-1/v2" / decision_records.FILE
    now = at(0)
    restore_notices.apply(root)
    kept, revision = numbers(ledger)
    assert set(kept) == set(restore_notices.DELIVERIES) and min(*kept.values(), revision) >= now + restore_notices.AHEAD
    with closing(sqlite3.connect(ledger)) as db, db:
        for name in restore_notices.DELIVERIES:
            db.execute(f"create table if not exists {name}(id integer primary key autoincrement, body text)")
            assert db.execute(f"insert into {name}(body) values('{{}}')").lastrowid > kept[name]


def test_a_second_restore_gives_a_project_without_a_ledger_higher_numbers(tmp_path, at):  # noqa: F811
    root = tmp_path / "data"
    ledger = bare(root)
    at(0)
    restore_notices.apply(root)
    first, revision = numbers(ledger)
    at(1)
    restore_notices.apply(root)
    second, higher = numbers(ledger)
    assert all(first[name] < second[name] for name in first) and revision < higher


def test_a_folder_that_is_no_project_and_a_damaged_one_get_no_ledger(tmp_path):
    root = tmp_path / "data"
    named = {name: bare(root, name) for name in ("line-1", "line-damaged", ".deleted-1-2")}
    (root / "projects/flowcharts").mkdir()
    restore_notices.apply(root, dict.fromkeys(["line-damaged"], dict(refuse=False, why="손상")))
    assert [name for name, ledger in named.items() if ledger.exists()] == ["line-1"]
    assert not [path for path in root.rglob("*") if path.name.endswith(".new")]
    assert not (root / decision_records.FILE).exists() and not list((root / "projects/flowcharts").iterdir())


def test_the_numbers_stay_after_a_start_and_no_ledger_is_called_lost(two_projects, tmp_path):  # noqa: F811
    source, _, quiet, _ = two_projects
    ledger = store_of(source, quiet) / decision_records.FILE
    for path in (*(ledger.with_name(ledger.name + suffix) for suffix in ("", "-wal", "-shm")),
                 ledger.with_name(ledger_mark.FILE)):
        path.unlink(missing_ok=True)
    archive, root = tmp_path / "backup.tar.gz", tmp_path / "restored"
    team_restore.backup(source, archive)
    team_restore.restore(root, archive)
    directory = store_of(root, quiet)
    before = numbers(directory / decision_records.FILE)
    for _ in range(2):
        with client(root) as api:
            shown = api.get(f"/api/v2/projects/{quiet}/operations-status").raise_for_status().json()
            assert not shown.get("ledgerLoss") and "loss" not in ledger_mark.read(directory)
        assert numbers(directory / decision_records.FILE) == before
        decision_records.forget(directory)
    with decision_records.connection(directory) as db:
        last = dict(db.execute("select name,seq from mes.sqlite_sequence"))
        assert all(last[name] >= number for name, number in before[0].items())


@pytest.mark.parametrize("opened", (False, True))
def test_the_first_start_after_a_restore_does_not_compare_a_project_that_nobody_judged_in(
        two_projects, tmp_path, monkeypatch, opened):  # noqa: F811
    """The service waits a moment for the comparison, and the project answers nothing (503) while it goes on."""
    source, _, quiet, _ = two_projects
    ledger = store_of(source, quiet) / decision_records.FILE
    for path in (*(ledger.with_name(ledger.name + suffix) for suffix in ("", "-wal", "-shm")),
                 ledger.with_name(ledger_mark.FILE)):
        path.unlink(missing_ok=True)
    archive, root = tmp_path / "backup.tar.gz", tmp_path / "restored"
    team_restore.backup(source, archive)
    team_restore.restore(root, archive)
    directory, asked = store_of(root, quiet), []
    project = dict(id=quiet, task="classification", project_dir=str(directory.parent), models_dir=str(directory.parent / "models"))
    carried.rebuild(project, progress=lambda *numbers: asked.append(numbers))
    assert not asked
    if opened:   # another process of the server than the one that compares: it knows nothing of the comparison
        monkeypatch.setattr(carried, "_empty", set())
    with decision_records.connection(directory) as db:   # who opens it completes it
        version = db.execute("select version from mes.carry_index").fetchone()
        assert version == (None if opened else (carried.VERSION,))
    carried.rebuild(project, progress=lambda *numbers: asked.append(numbers))
    assert not asked


def test_a_ledger_that_was_lost_before_the_backup_is_still_called_lost(tmp_path):
    root = tmp_path / "data"
    ledger = bare(root, **{ledger_mark.FILE: json.dumps(dict(address=True))})
    restore_notices.apply(root)
    with decision_records.connection(ledger.parent) as db:
        assert db.execute("select count(*) from mes.decisions").fetchone() == (0,)
    assert ledger_mark.read(ledger.parent)["loss"]["hadAddress"] is True


def test_a_return_gives_every_project_its_numbers(site):  # noqa: F811
    data, checkout = site
    for root in (data, data / upgrade_return.KEPT / "data"):
        bare(root, "bare-1")
    upgrade_return.mark(data, checkout, phase="opened")
    upgrade_return.put_back(data, checkout, upgrade_return.loss_digest(upgrade_return.losses(data)))
    kept, revision = numbers(data / "projects/bare-1/v2" / decision_records.FILE)
    assert set(kept) == set(restore_notices.DELIVERIES) and revision


# ---------------------------------------------------------------- a segmentation at the pass line in use

def test_the_answer_of_the_result_page_counts_at_the_pass_line_in_use(product):  # noqa: F811
    doors = product("segmentation", [.95] * 30 + [.8] * 10)
    with store.edit_job(doors.project, MODEL) as entry:
        kept = entry["frozenResults"]
        kept.update(assessment(kept["photos"], .5))
    for line, missed in ((.5, 0), (.9, 10), (.8, 0)):
        doors.api.patch(doors.base, json={"reviewThreshold": line}).raise_for_status()
        shown = doors.api.get(doors.model + "/results").raise_for_status().json()
        (sums,) = shown["perClass"].values()
        assert (sums["found"], sums["missed"]) == (40 - missed, missed) and shown["evaluationFacts"]["missedLocations"] == missed
        assert shown["validationRecall"]["object"]["hit"] == 40 - missed
        assert shown["threshold"] == .5, "the photos stay as the training left them"


def test_the_photo_rows_of_a_report_keep_a_miss_that_was_written_down():
    """Two areas in one photo: one stays below the line in use, one was missed when it was measured."""
    from backend.api.v2 import report_tables

    def area(sure):
        return dict(cls="pit", confidence=sure)
    row = dict(photoId="a", name="a.png", split="test", defective=True, score=.95, verdictAtThreshold="NG",
               foundRegions=[area(.95), area(.6)], missedRegions=[dict(cls="pit")], falseRegions=[],
               perClass={"pit": dict(found=2, missed=1, false=0)})
    result = dict(split="test", threshold=.5, photos=[row], perClass={"pit": dict(found=2, missed=1, false=0)})
    for line, missed in ((.5, 1), (.9, 2)):
        (told,), known = report_tables.rows_for_model(
            dict(task="segmentation"), None, result, {}, {}, dict(reviewThreshold=line, automaticPassSuspended=False))
        assert known and (told["missedObjects"], told["verdict"]) == (missed, "NG")


# ---------------------------------------------------------------- the numbers of skipped photos

def test_the_next_skip_number_lies_above_the_highest_of_its_own_inspection(tmp_path):
    with decision_records.connection(tmp_path) as db:
        for run, number in (("run", 7), ("run", 999_999_999_999), ("run", 1_770_000_000_000), ("run-2", 1_880_000_000_000)):
            db.execute("insert into mes.decisions(id,at,body) values(?,?,?)", (record_recovery.skip_key(run, number), "x", "{}"))
        assert record_recovery.free_skip(db, "run", 7) == 1_770_000_000_001
        assert record_recovery.free_skip(db, "run", 8) == 8


def test_a_photo_skipped_after_a_restore_gets_the_highest_number_and_the_true_count(tmp_path):
    """The inspection file came back older than the record, which knows three skipped photos: the numbers go on above the
    highest (as text the one with 12 digits is), and the count is theirs."""
    first, root = 1_770_000_000_000, tmp_path / "run"
    with decision_records.connection(tmp_path) as db:
        db.execute("create table snapshots(pid integer primary key, digest text, receivedAt real)")
        db.execute("create table arrivals(name text primary key, signature text, done integer)")
        watch._ensure_frames(db)
        watch._ensure_publications(db)
        db.execute("insert into snapshots values(1,'same',1)")
        db.execute("insert into mes.restored_runs values('run',?)", (first,))

        def record(number, *_):
            db.execute("insert into mes.decisions(id,at,body) values(?,?,?)", (record_recovery.skip_key("run", number), "x", "{}"))

        for number in (900_000_000_000, first, first + 1):
            record(number)
        for ahead in (2, 3):
            assert watch._frame(root, db, "again.png", "same", 1.0, 2.0, record)
            assert db.execute("select max(id) from watch_skips").fetchone() == (first + ahead,)
            assert watch.duplicate_frames(db)["skipped"] == ahead + 2


# ---------------------------------------------------------------- the databases that a return would change

def compared(data):
    rows = upgrade_changes.compare(data, data / upgrade_return.KEPT / "data")
    return {row["id"] for row in rows if row["kind"] == upgrade_changes.UNREAD}


def made(root, name):
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    table(name, "create table t as select 1")(root)


@pytest.mark.parametrize("name", (
    "a/b/c/deep.sqlite3", "state/auth/tokens.db", ".hidden/x.sqlite", "projects/flowcharts.sqlite",
    f"projects/{FOLDER}/grants/grants.sqlite", f"projects/{FOLDER}/v2/inspections/r9/passes.sqlite",
    f"projects/{FOLDER}/v2/line-originals/deeper/index.sqlite"))
def test_an_unknown_database_is_named_wherever_it_lies(site, name):  # noqa: F811
    data, _ = site
    before = compared(data)
    made(data, name)
    assert compared(data) - before == {name}
    kept = data / upgrade_return.KEPT / "data"
    (kept / name).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(data / name, kept / name)
    assert compared(data) == before, "a return changes nothing in it"
    (data / name).unlink()
    assert compared(data) - before == {name}, "it comes back with a return"


def test_known_databases_and_folders_without_data_are_not_named(site):  # noqa: F811
    data, _ = site
    before = compared(data)
    for folder, names in upgrade_changes.STORES.items():
        for name in names.split():
            path = f"{folder.replace('{}', FOLDER).replace('*', 'r9')}/{name}".strip("/")
            if not (data / path).exists():
                made(data, path)
    for folder in ("cache/x", "tmp", "backups/upgrades", "thumbs", ".after-upgrade-20260101T000000Z", "state/venv/lib", "weights/node_modules/m",
                   "projects/.deleted-1-2/v2"):
        made(data, f"{folder}/other.sqlite")
    (data / "projects" / FOLDER / "Thumbs.db").write_bytes(b"pictures")
    assert compared(data) == before


def test_a_log_that_holds_nothing_new_is_no_difference(site):  # noqa: F811
    data, _ = site
    path, other = data / "extra.sqlite", data / upgrade_return.KEPT / "data/extra.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.execute("pragma journal_mode=wal")
        db.execute("create table notes(x)")
        db.commit()
        db.execute("pragma wal_checkpoint(full)")   # the file has it all, and the log keeps its pages
        shutil.copyfile(path, other)
        assert path.with_name("extra.sqlite-wal").stat().st_size
        assert "extra.sqlite" not in compared(data)
        db.execute("insert into notes values(1)")
        db.commit()
        assert "extra.sqlite" in compared(data)
