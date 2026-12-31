"""The drift watch beside what the joined branch built: every project starts by itself, one record that cannot be read
stops no look, and a watch that says nothing for a moment changes nothing that was given."""
import dataclasses
import json
import sqlite3
import tarfile
import threading
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import release_gate, team_restore
from backend.api.v2 import carried, decision_records as ledger, drift, drift_gate, drift_watch as watch, field_evidence, live_copies
from backend.api.v2 import inspection, line_answers, line_inference, notice_follow, pass_stops, store, unstarted, verdicts
from backend.tests import drift_seed
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REVIEW, a_round_of_the_loop, floor  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import (  # noqa: F401  (stored_evaluation_pass: autouse fixture)
    allow_exception, decide, model_pass, stand_in, stored_evaluation_pass,
)
from backend.tests.test_drift_gate import reason, watched
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_line_prerequisites_2026_12_22 import own_pass, recorded  # noqa: F401  (own_pass: fixture)
from backend.tests.test_notice_follow_2026_12_23 import (  # noqa: F401  (line: fixture)
    OWN, a_defect_was_missed, announced, drain, line, line_pass, many, rejected_elsewhere, the_only_sender, told,
)
from backend.tests.test_team_server import team  # noqa: F401  (fixture of ``floor``)
from backend.tests.test_unreadable_files_2026_12_24 import WAYS, a_folder
from backend.tests.test_waiting_pass_outputs_2026_12_22 import Receiver

TICK = watch.tick   # the shipped one: ``model_copy`` puts it out of work


# ---------------------------------------------------------------- the start, and every round after it

@pytest.fixture
def server(tmp_path):
    """Startup checks every project in the folder, including any damaged ledgers left by earlier cases."""
    from backend.main import create_app

    app = create_app(project_dir=str(tmp_path / "projects"))
    app.state.device_preference = "cpu"
    app.state.v2_training_profile = "smoke"
    api = TestClient(app, headers={"X-Vision-Token": app.state.api_token})
    try:
        yield app, api  # The startup cases enter the lifespan themselves, after preparing their projects.
    finally:
        api.close()


@pytest.mark.usefixtures("real_watch")
@pytest.mark.parametrize("raises", ("its records", "its settings", "its project file"))
def test_a_project_that_raises_at_the_start_closes_only_its_own_inputs(server, monkeypatch, caplog, raises):
    """The service is started for real with two projects whose inputs were open."""
    app, api = server
    (odd, odd_directory), (other, other_directory) = watched(app, api, 31), watched(app, api, 32)
    shipped, broken = watch.evaluate_inputs, [True]
    settings, manifest = odd_directory / "catalog.sqlite", odd_directory.parent / "project.json"
    kept = manifest.read_bytes()
    with closing(sqlite3.connect(settings)) as db:
        body, = db.execute("select body from meta").fetchone()

    def evaluate(project, state):
        if broken and project["id"] == odd["id"]:
            raise RuntimeError("something nobody thought of")
        return shipped(project, state)

    def written(text):
        with closing(sqlite3.connect(settings)) as db, db:
            for kind, name in db.execute("""select type,name from sqlite_master where tbl_name='meta' and sql is not null
                                            and type in ('trigger','index')""").fetchall():
                db.execute(f'drop {kind} "{name}"')
            db.execute("update meta set body=?", (text,))

    if raises == "its records":
        monkeypatch.setattr(watch, "evaluate_inputs", evaluate)
    elif raises == "its settings":
        written("{")
    else:
        manifest.write_bytes(b"{")
    drift_seed.restart(monkeypatch)
    began = time.monotonic()
    with api:
        assert time.monotonic() - began < watch.START_WAIT      # nobody waits for the project that raised
        until(lambda: reason(other) is None, 10)
        named = [r for r in caplog.records if "drift watch cannot look at" in r.getMessage()]
        assert [odd_directory.parent.name in r.getMessage() for r in named] == [True] and named[0].exc_info
        if raises == "its settings":
            written(body)
        assert reason(odd) in watch.UNWATCHED
        assert api.get(f"/api/v2/projects/{other['id']}/drift/watch").json()["passHold"] is None
        if raises == "its records":
            shown = api.get(f"/api/v2/projects/{odd['id']}/drift/watch").raise_for_status().json()
            assert (shown["state"], shown["issues"], shown["passHold"]) == ("incomplete", ["calculation"], watch.FAILED)
            assert api.get(f"/api/v2/projects/{odd['id']}/operations-status").status_code == 200
        broken.clear()
        manifest.write_bytes(kept)
        until(lambda: reason(odd) is None, 15)      # looked at again by itself: no restart is needed


@pytest.mark.usefixtures("real_watch")
def test_a_project_nobody_decided_in_gets_no_store_of_the_watch(server):
    from backend.tests.test_api_v2 import create
    from backend.tests.test_operating_model import _project

    app, api = server
    project = _project(app, create(api, "빈 프로젝트", "anomaly"))
    directory = store.v2_dir(project)
    watch.tick(directory, force=True)
    assert not (directory / ledger.FILE).exists() and not (directory / drift_gate.FILE).exists()


@pytest.mark.usefixtures("real_watch")
def test_every_page_asks_the_watch_with_settings_that_know_their_project(server, monkeypatch):
    """A plain copy of the settings finds no store of the watch, and a page would say that a watched input is closed."""
    app, api = server
    project, directory = watched(app, api, 37)
    asked, shipped = [], watch.unwatched

    def unwatched(state, *args, **more):
        asked.append(getattr(state, "directory", None))
        return shipped(state, *args, **more)

    monkeypatch.setattr(watch, "unwatched", unwatched)
    base = f"/api/v2/projects/{project['id']}"
    for url in ("/api/v2/home", base + "/models", base + "/drift/watch", base + "/operations-status",
                base + "/review/settings/raise?percent=100", base + "/review/settings/raise?percent=0"):
        assert api.get(url).status_code == 200, url
    assert asked and set(asked) == {directory}


# ---------------------------------------------------------------- one record that cannot be read

def _damage(directory, *bodies, after=0):
    """The newest records (``after`` so many) become ``bodies``, as damage leaves them while the server runs. Returns
    their ids."""
    with ledger.connection(directory) as db:
        ids = [row[0] for row in db.execute("select id from mes.decisions order by rowid desc limit ? offset ?",
                                         (len(bodies), after))]
        for identifier, body in zip(ids, bodies):
            if callable(body):
                body = body(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])
            db.execute("update mes.decisions set body=? where id=?", (body, identifier))
    return ids


def _odd(**fields):
    return lambda body: json.dumps({**json.loads(body), **fields})


def BROKEN(body):
    """No JSON any more, under the ledger's own indexes: a trailing comma, which only SQLite reads (3.42 and later)."""
    if sqlite3.sqlite_version_info < (3, 42, 0):
        pytest.skip("This SQLite version rejects trailing commas at write time")
    return body[:-1] + ",}"


ODD = (BROKEN, "[]", _odd(time=7), _odd(fieldAssignment="x"), _odd(inputStats=[1]))


@pytest.mark.usefixtures("real_watch")
def test_records_that_cannot_be_read_are_named_and_the_others_are_looked_at(server, caplog):
    project, directory = watched(*server, 33)
    ids = _damage(directory, *ODD)
    for _ in range(2):
        watch.tick(directory, force=True)
    assert reason(project) is None      # five of 200 are no gap
    _, _, results = watch.evaluate_inputs(project, store.read_state(project))
    assert (results["run"]["unscored"], results["run"]["photos"], watch.issues(results["run"])) == (5, 195, [])
    named = [r.getMessage() for r in caplog.records if "cannot read the decision record" in r.getMessage()]
    assert sorted(named) == sorted(f"The drift watch cannot read the decision record {i}; it counts as a photo without a judgement"
                                   for i in ids)
    # Not in the day's figures: the two that are no record. One with a value that cannot be read counts as a re-check on the
    # day its row has in the ledger (``stored_values.record``), and the day has no mean because of it (status "unknown").
    day = _day(project, directory)
    assert day["volume"] == 198 and day["inputs"]["brightness"]["mean"] is None
    _damage(directory, _odd(verdict=7), _odd(decisionId=[1]), after=len(ODD))
    assert _day(project, directory)["volume"] == 198
    assert server[1].get(f"/api/v2/projects/{project['id']}/drift?days=90").status_code == 200


def _day(project, directory):
    """The daily report's figures of the day of the seeded records."""
    zone = drift.server_zone()
    with ledger.connection(directory) as db:
        first, = db.execute("select min(at) from mes.decisions").fetchone()
        rows = drift.day_rows(db, datetime.fromisoformat(first).astimezone(zone).date(), "active", directory, {}, zone,
                              store.read_state(project))
    return drift.summarize(drift._dated(rows), None, drift.Thresholds())


@pytest.mark.usefixtures("real_watch")
def test_many_records_that_cannot_be_read_confirm_no_input(server):
    project, directory = watched(*server, 34)
    _damage(directory, *([BROKEN] * 12))
    _, _, results = watch.evaluate_inputs(project, store.read_state(project))
    assert watch.issues(results["run"])[0] == "unscored" and not watch.in_range(results["run"])


@pytest.mark.usefixtures("real_watch")
def test_a_ledger_of_an_earlier_version_with_a_damaged_record_is_numbered(server):
    _, directory = watched(*server, 35)
    ids = _damage(directory, BROKEN)
    with ledger.connection(directory) as db:
        db.execute("drop table mes.drift_order")
    assert watch.position(directory) == 200
    with ledger.connection(directory) as db:
        assert db.execute("select model from mes.drift_order where id=?", ids).fetchone() == (None,)


@pytest.mark.usefixtures("real_watch")
def test_an_earlier_pass_that_cannot_be_read_is_counted_and_not_sent(server):
    app, api = server
    project, directory = watched(app, api, 36)
    with ledger.connection(directory) as db:
        ids = [row[0] for row in db.execute("select id from mes.decisions order by rowid desc limit 3")]
        for identifier in ids:
            db.execute("update mes.decisions set body=json_set(body,'$.verdict','합격') where id=?", (identifier,))
    _damage(directory, _odd(lineKey="x"))
    with store.transaction(project) as state:
        watch.place(state, "active", level=2, measures=["brightness"], inputs=[dict(
            key="run", name=None, measures=["brightness"], startedAt=None, startedSeq=1, estimated=False)])
    found = watch.earlier_passes(project, store.metadata(project)[0])
    assert [row["decisionId"] for row, _ in found] == ids and not found[0][1]
    assert api.get(f"/api/v2/projects/{project['id']}/drift/watch").json()["hold"]["passes"]["photos"] == 0
    assert api.get(f"/api/v2/projects/{project['id']}/drift/watch/passes").json()["total"] == 0   # no inspection of theirs is there


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("way", WAYS)
def test_an_inspection_that_does_not_open_keeps_no_earlier_pass_from_the_list(floor, model_copy, way):  # noqa: F811
    """It is named, its passes cannot be sent for now, and every other one is listed and sent."""
    part, project, page = model_copy, floor.project, floor.base + "/drift/watch"
    other = run_id(floor.inspected("other.png")[0])
    watch.position(store.v2_dir(project))
    with ledger.connection(store.v2_dir(project)) as db:
        inputs = {row[0] for row in db.execute("select json_extract(body,'$.intake.input') from mes.decisions where "
                                               "json_extract(body,'$.verdict')='합격'")}
    with store.transaction(project) as state:
        held = watch.place(state, "model", level=2, measures=["brightness"], inputs=[dict(
            key=key, name=None, measures=["brightness"], startedAt=None, startedSeq=1, estimated=False) for key in inputs])
    listed = {row["decisionId"]: able for row, able in watch.earlier_passes(project, store.metadata(project)[0])}
    assert len(listed) > 1 and all(listed.values())
    back = way(inspection.home(project) / other / "run.sqlite")
    try:
        found = {row["decisionId"]: able for row, able in watch.earlier_passes(project, store.metadata(project)[0])}
        assert found == {name: not name.startswith(other) for name in listed} and not all(found.values())
        assert unstarted.waited_for(project, other) or other in unstarted.unreadable_inspections(project)
        counted = floor.api.get(page).raise_for_status().json()["hold"]["passes"]
        assert counted == dict(photos=sum(found.values()), unavailable=len(found) - sum(found.values()))
        assert floor.api.get(page + "/passes").raise_for_status().json()["total"] == counted["photos"]
        sent = floor.api.post(page + "/recheck", json=dict(holdId=held["holdId"])).raise_for_status().json()
        assert sent["hold"]["recheck"]["photos"] == counted["photos"]
        assert floor.said(part) == REVIEW
    finally:
        back()


# ---------------------------------------------------------------- a moment without an answer

def _age(project, seconds):
    """The last look at this project was that long ago."""
    with closing(sqlite3.connect(store.v2_dir(project) / drift_gate.FILE)) as db, db:
        assert db.execute("update look set at=?,failed=0,run=?", (time.monotonic() - seconds, drift_gate.RUN)).rowcount


@pytest.fixture
def model_copy(floor, monkeypatch):  # noqa: F811
    """A pass of the model whose copy is in the pass folder, and no look but the ones a test makes."""
    monkeypatch.setattr(watch, "tick", lambda *args, **kwargs: None)
    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    part = floor.copied("watch")
    assert floor.files(part.run) == [(part.pid, PASS)]
    return part


@pytest.mark.usefixtures("opened_release")
def test_a_silent_watch_moves_no_file_for_a_moment_and_every_file_when_it_lasts(floor, model_copy):  # noqa: F811
    """The rule of settings that cannot be read: one round can be a moment, from the second in a row it is none."""
    part, project = model_copy, floor.project
    _age(project, drift_gate.STALL + 5)
    assert floor.said(part) == REVIEW       # whoever asks now gets the strict answer
    a_round_of_the_loop(project)
    assert floor.files(part.run) == [(part.pid, PASS)]
    a_round_of_the_loop(project)
    assert floor.said(part) == REVIEW and floor.files(part.run) == [(part.pid, REVIEW)]
    _age(project, -3600)
    a_round_of_the_loop(project)
    assert floor.said(part) == PASS and floor.files(part.run) == [(part.pid, PASS)]
    _age(project, drift_gate.STALL + 5)     # another moment is counted from its own beginning
    a_round_of_the_loop(project)
    assert floor.files(part.run) == [(part.pid, PASS)]


@pytest.mark.usefixtures("opened_release")
def test_a_look_that_keeps_raising_is_no_moment_behind_a_link_either(floor, model_copy, monkeypatch, tmp_path):  # noqa: F811
    """Every failed look notes a new time of its own, and the store of a project is known by its real path while the
    service was started with a data folder that is a link."""
    part = model_copy
    link = tmp_path / "data"
    link.symlink_to(Path(floor.project["project_dir"]).parent, target_is_directory=True)
    project = dict(floor.project, project_dir=str(link / Path(floor.project["project_dir"]).name))
    directory = Path(project["project_dir"]) / "v2"     # as the service lists it (``watch.dispatch``)
    assert directory != directory.resolve() == store.v2_dir(project)

    def raises(*args):
        raise RuntimeError("something nobody thought of")

    monkeypatch.setattr(watch, "evaluate_inputs", raises)

    def look_and_round():
        with pytest.raises(RuntimeError):
            TICK(directory, force=True)
        state = store.metadata(project)[0]
        assert watch.unwatched(state, "model", "run") == watch.FAILED
        assert not watch.momentary(state, watch.COLLECTING)     # an answer of the watch, however short its silence is
        a_round_of_the_loop(project)
        return watch.momentary(state, watch.FAILED)

    assert look_and_round() and floor.files(part.run) == [(part.pid, PASS)]
    assert not look_and_round() and floor.files(part.run) == [(part.pid, REVIEW)]


@pytest.mark.usefixtures("opened_release")
def test_a_moment_of_the_watch_is_one_while_the_photo_orientations_are_checked_too(floor, model_copy, monkeypatch):  # noqa: F811
    """The comparison asks with other questions then (``live_copies._now``: ``but``). About the watch they answer the same."""
    from backend.api.v2 import evaluation_orientation

    part, project = model_copy, floor.project
    monkeypatch.setattr(evaluation_orientation, "checking", lambda *_: True)
    _age(project, drift_gate.STALL + 5)
    a_round_of_the_loop(project)
    assert watch.momentary(store.metadata(project)[0], watch.FAILED) and floor.files(part.run) == [(part.pid, PASS)]
    a_round_of_the_loop(project)
    assert not watch.momentary(store.metadata(project)[0], watch.FAILED) and floor.files(part.run) == [(part.pid, REVIEW)]


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("earlier", (0, 1))
def test_a_silent_watch_does_not_keep_a_file_that_a_person_rejected_elsewhere(floor, model_copy, monkeypatch, earlier):  # noqa: F811
    """``earlier``: a file of a version that kept no list. It returns by no comparison, and leaves by every one."""
    part, project = model_copy, floor.project
    with ledger.connection(store.v2_dir(project)) as db:
        assert db.execute("update mes.copy_files set earlier=?", (earlier,)).rowcount == 1
    run, summary = floor.inspected("again.png")
    _age(project, drift_gate.STALL + 5)
    with monkeypatch.context() as patch:    # the loop alone finds it, as for a reject that queued no move
        patch.setattr(live_copies, "take_back", lambda *args, **kwargs: False)
        floor.say(SimpleNamespace(run=run, id=run_id(run), summary=summary, pid=1), "NG", floor.other)
        assert carried.idle(30)
    assert floor.files(part.run) == [(part.pid, PASS)]
    _age(project, drift_gate.STALL + 5)
    a_round_of_the_loop(project)            # the first round of the silence
    assert watch.momentary(store.metadata(project)[0], watch.FAILED)
    assert floor.files(part.run) == [(part.pid, REVIEW)]


@pytest.mark.usefixtures("opened_release")
def test_a_change_found_at_the_last_moment_keeps_the_file_out_of_the_pass_folder(floor, model_copy, monkeypatch):  # noqa: F811
    """The file was moved out for a while and could return: the watch stores what it found right before the rename."""
    part, project = model_copy, floor.project
    _age(project, drift_gate.STALL + 5)
    a_round_of_the_loop(project)
    a_round_of_the_loop(project)
    assert floor.files(part.run) == [(part.pid, REVIEW)]
    _age(project, -3600)
    shut, found = drift_gate.Commit.shut, []

    def closes_first(self, question):
        if self.db is None and not found:
            found.append(1)
            drift_seed.found(project)
        return shut(self, question)

    monkeypatch.setattr(drift_gate.Commit, "shut", closes_first)
    a_round_of_the_loop(project)
    live_copies.settle(project, wait=None, join=True)
    assert found and floor.said(part) == REVIEW and floor.files(part.run) == [(part.pid, REVIEW)]


@pytest.mark.usefixtures("opened_release")
def test_a_live_copy_is_no_pass_while_the_watch_does_not_answer_the_last_check(floor, monkeypatch):  # noqa: F811
    """The store of the watch does not answer when the copy is about to become visible: nothing appears in the pass folder.
    The photo is sorted again, and only an answer lets the pass out."""
    stand_in(monkeypatch, model_pass)
    assert allow_exception(floor.api, floor.base).status_code == 200
    shut, asked = drift_gate.Commit.shut, []

    def silent_at_first(self, question):
        folders = [path for path in floor.out.glob(f"**/{PASS}/*") if path.is_file()]
        asked.append(len(folders))
        return True if len(asked) == 1 else shut(self, question)

    monkeypatch.setattr(drift_gate.Commit, "shut", silent_at_first)
    part = floor.copied("watch")
    assert len(asked) > 1 and not any(asked[:2]) and floor.files(part.run) == [(part.pid, PASS)]


def test_a_backup_takes_the_store_of_the_watch_between_two_of_its_writes(tmp_path):
    """The watch writes while a backup reads: its journal comes and goes, and is no file of the backup."""
    directory = tmp_path / "site" / "projects" / "one" / "v2"
    directory.mkdir(parents=True)
    drift_gate.fail(directory, drift_gate.number(directory), "stored")
    stored = drift_gate.read(directory)
    with closing(sqlite3.connect(directory / drift_gate.FILE, isolation_level=None)) as writer:
        writer.execute("begin immediate")
        writer.execute("update look set model='not stored yet'")
        journal = directory / (drift_gate.FILE + "-journal")
        assert journal.is_file()
        with tarfile.open(tmp_path / "backup.tar", "w") as tar:
            withheld, *_ = team_restore._archive_tree(tar, tmp_path / "site", tmp_path, "staged-", ([], []))
        writer.execute("rollback")
    with tarfile.open(tmp_path / "backup.tar") as tar:
        names = [Path(name).name for name in tar.getnames()]
        tar.extractall(tmp_path / "restored", filter="data")
    assert drift_gate.FILE in names and journal.name not in names and withheld == []
    restored = drift_gate.read(tmp_path / "restored" / "projects" / "one" / "v2")
    assert restored == stored and restored["look"]["model"] == "stored"


def silent(case, *, answers=False):
    """The watch of the case says nothing, or answers again. No look but this one is made."""
    case.monkeypatch.setattr(watch, "tick", lambda *args, **kwargs: None)
    _age(case.project, -3600 if answers else drift_gate.STALL + 5)


def no_slow_round(case):
    """Only what was noted, and the comparison of a change, can find a record (``notice_follow.follow``)."""
    case.monkeypatch.setattr(notice_follow, "ROLL", 0)


@pytest.mark.usefixtures("opened_release")
def test_the_receiver_is_told_of_a_silent_watch_only_when_it_lasts(reviewers, line, monkeypatch):  # noqa: F811
    case = OWN(reviewers, line, monkeypatch)
    before = announced(case)
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)
    silent(case)
    drain(case)
    watch.silence_round(case.project)
    drain(case)
    assert told(case, before) == []
    watch.silence_round(case.project)
    drain(case)
    assert told(case, before) == [REVIEW]
    silent(case, answers=True)
    watch.silence_round(case.project)
    drain(case)
    assert told(case, before) == [REVIEW, PASS]


@pytest.mark.usefixtures("opened_release")
def test_a_silent_watch_does_not_hide_a_persons_reject_from_the_receiver(reviewers, line, monkeypatch):  # noqa: F811
    case = OWN(reviewers, line, monkeypatch)
    before = announced(case)
    no_slow_round(case)
    silent(case)
    rejected_elsewhere(case)
    silent(case)
    assert watch.momentary(store.metadata(case.project)[0], watch.FAILED)
    drain(case)
    assert told(case, before) == [REVIEW]


@pytest.mark.usefixtures("opened_release")
def test_a_silent_watch_excuses_no_line_pass_that_a_person_rejected_elsewhere(own_pass):  # noqa: F811
    """A line record is asked like a photo: the watch stands first in the list of questions, and a person's reject of the
    same picture does not wait until the silence is over."""
    other, run, summary, project, send = own_pass
    answer = send("silent").raise_for_status().json()
    record = recorded(project, answer)
    assert record["source"] == "api" and record["verdict"] == PASS
    _age(project, drift_gate.STALL + 5)

    def asked():
        with ledger.connection(store.v2_dir(project)) as db:
            stops = pass_stops.Stops(project, store.metadata(project)[0], db)
            return stops.reason(record), stops.momentary(record, watch.FAILED), stops.momentary(record, watch.COLLECTING)

    assert asked() == (watch.FAILED, True, False)
    decide(other, run, summary, 1, "NG", 0).raise_for_status()
    _age(project, drift_gate.STALL + 5)
    said, momentary, _ = asked()
    assert said and not momentary


def behind(moment, source):
    """The conditions that stand after this one in the list and are asked of a pass the model gave of its own."""
    asked = [one.name for one in pass_stops.CONDITIONS if (source, pass_stops.OWN) in one.asked_of]
    return asked[asked.index(moment) + 1:]


# (which condition has only a moment, of which kind of record). The evidence is counted for photos alone.
MOMENTS = {("change_watch", pass_stops.PHOTO): OWN, ("change_watch", pass_stops.LINE): line_pass, ("field_evidence", pass_stops.PHOTO): OWN}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("moment,source", MOMENTS)
def test_a_moment_hides_no_condition_behind_it(reviewers, line, monkeypatch, moment, source):  # noqa: F811
    """BF1: the conditions are asked in the order of a list. One that cannot answer just now ends no pass, and what stands
    behind it was not asked at all until it could."""
    case, shipped = MOMENTS[moment, source](reviewers, line, monkeypatch), pass_stops.CONDITIONS
    with ledger.connection(case.receiver.directory) as db:
        record = json.loads(db.execute("select body from mes.decisions where id=?", (case.record_id,)).fetchone()[0])
    if moment == "change_watch":
        silent(case)
    names = behind(moment, source)
    assert names and {"rejected_elsewhere", "release"} <= set(names)
    for objecting in (None, *names):
        def ask(one):
            if one.name == objecting:
                return dataclasses.replace(one, ask=lambda stops, given: "objects")
            if one.name == moment == "field_evidence":
                return dataclasses.replace(one, ask=lambda stops, given: field_evidence.CHECK_RUNNING)
            return one
        monkeypatch.setattr(pass_stops, "CONDITIONS", tuple(map(ask, shipped)))
        with ledger.connection(case.receiver.directory) as db:
            stops = pass_stops.Stops(case.project, store.metadata(case.project)[0], db)
            why = stops.reason(record)
            said = why, stops.momentary(record, why)
        waits = watch.FAILED if moment == "change_watch" else field_evidence.CHECK_RUNNING
        assert said == (("objects", False) if objecting else (waits, True)), objecting


@pytest.mark.usefixtures("opened_release")
def test_a_release_closed_while_the_watch_is_silent_ends_the_pass_in_that_turn(floor, model_copy, monkeypatch):  # noqa: F811
    """BF1: the copy and the receiver both, with the ground of the release. The second silent round changes nothing more."""
    part, project = model_copy, floor.project
    case = SimpleNamespace(receiver=Receiver(monkeypatch, project), record_id=run_id(part.run) + "-1")
    ledger.announce(case.receiver.directory, case.record_id)
    before = announced(case)
    monkeypatch.setattr(notice_follow, "ROLL_SECONDS", 0)
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    _age(project, drift_gate.STALL + 5)
    a_round_of_the_loop(project)
    assert watch.momentary(store.metadata(project)[0], watch.FAILED)   # the first silent round
    drain(case)
    assert floor.files(part.run) == [(part.pid, REVIEW)] and told(case, before) == [REVIEW]
    assert case.receiver.sent[-1]["reasons"] == [release_gate.AUTOMATIC_PASS_CODE]
    a_round_of_the_loop(project)
    drain(case)
    assert not watch.momentary(store.metadata(project)[0], watch.FAILED)
    assert floor.files(part.run) == [(part.pid, REVIEW)] and told(case, before) == [REVIEW]


def person(decision, act="decision"):
    return dict(revision=1, act=act, decision=decision, reviewer="another", at="2026-12-31T00:00:00+00:00")


# Every ground by which the line's present answer (``line_inference.current_answer``) is no pass while the record says one.
OTHER_GROUNDS = {
    "the first answer was a reject": dict(initialVerdict="불합격", initialReasons=["low_confidence"], overrideHistory=[person("OK")]),
    "nobody knows the first answer": dict(overrideHistory=[person("OK")]),
    "a person rejected it": dict(initialVerdict=PASS, initialReasons=[], overrideHistory=[person("NG")]),
    "it is not proven which part it shows": {verdicts.CAPTURE_FIELD: True},
    "a value that nobody can read": dict(reasons={"code": "OK"}),
}


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("ground", OTHER_GROUNDS)
@pytest.mark.parametrize("heard", ("nothing", "the pass"))
def test_a_silent_watch_holds_no_answer_that_is_no_pass_for_another_reason(reviewers, line, monkeypatch, ground, heard):  # noqa: F811
    """R813: the first four are stored on the record by the answer itself, so the watch is not asked any more and the notice only
    gets its next number. A value that nobody can read ends the pass before the watch is asked."""
    case = line_pass(reviewers, line, monkeypatch)
    directory, before = case.receiver.directory, announced(case) if heard == "the pass" else 0
    silent(case)
    with the_only_sender(case), ledger.connection(directory) as db:
        db.execute("delete from mes.outbox")
        body = json.loads(db.execute("select body from mes.decisions where id='line-pass'").fetchone()[0])
        db.execute("update mes.decisions set body=? where id='line-pass'",
                   (json.dumps(dict(body, **OTHER_GROUNDS[ground]), ensure_ascii=False),))
    assert watch.momentary(store.metadata(case.project)[0], watch.FAILED)
    ledger.announce(directory, "line-pass")
    drain(case)
    with ledger.connection(directory) as db:
        assert db.execute("select id,held,body from mes.outbox").fetchall() == []   # none waits for a later turn
    said = [notice for notice in case.receiver.sent if notice.get("decisionId") == "line-pass"][before:]
    assert len(said) == 1 and said[0]["verdict"] != PASS and watch.FAILED not in said[0]["reasons"], said


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("heard", ("nothing", "the pass"))
def test_an_answer_with_a_reason_of_its_own_does_not_wait_for_the_watch(reviewers, line, monkeypatch, heard):  # noqa: F811
    """R813: the answer says no pass and the record still says one. No record that was tried comes to this: the answer stores
    what it found, or the record is unreadable for the stops as well. So the first answer is made unknown here."""
    case = line_pass(reviewers, line, monkeypatch)
    before = announced(case) if heard == "the pass" else 0
    silent(case)
    monkeypatch.setattr(line_answers, "first_answer", lambda item: None)
    ledger.announce(case.receiver.directory, "line-pass")
    drain(case)
    said = [notice for notice in case.receiver.sent if notice.get("decisionId") == "line-pass"][before:]
    assert [(notice["verdict"], notice["reasons"]) for notice in said] == [(REVIEW, [line_inference.STOP_UNCONFIRMED])]


@pytest.mark.usefixtures("opened_release")
def test_an_answer_that_only_misses_the_watch_waits_with_it(reviewers, line, monkeypatch):  # noqa: F811
    """No answer of a resend says so today. If one does, a moment of the watch corrects nothing there either."""
    case = line_pass(reviewers, line, monkeypatch)
    before = announced(case)
    silent(case)
    monkeypatch.setattr(line_inference, "current_answer", lambda project, first, **_: dict(
        first, verdict=REVIEW, reasons=[watch.FAILED], reasonDetails=[]))
    ledger.announce(case.receiver.directory, "line-pass")
    drain(case)
    assert told(case, before) == []


@pytest.mark.usefixtures("opened_release")
def test_a_line_pass_waits_for_a_silent_watch(reviewers, line, monkeypatch):  # noqa: F811
    case = line_pass(reviewers, line, monkeypatch)
    silent(case)
    drain(case)
    assert told(case) == [] and watch.momentary(store.metadata(case.project)[0], watch.FAILED)
    silent(case, answers=True)
    with ledger.connection(case.receiver.directory) as db:
        assert db.execute("update mes.outbox set due=0 where held>0").rowcount == 1
    drain(case)
    assert told(case) == [PASS]


def left(case):
    """What the comparison has still to do: how many noted pictures, and the change it is at."""
    with ledger.connection(case.receiver.directory) as db:
        return (db.execute("select count(*) from mes.notice_look").fetchone()[0],
                db.execute("select change from mes.notice_place").fetchone()[0])


def noted(case):
    with ledger.connection(case.receiver.directory) as db:
        db.execute("insert or ignore into mes.notice_look select pixels from mes.notice_told where id=?", (case.record_id,))


@pytest.mark.usefixtures("opened_release")
def test_what_waits_for_a_file_to_open_stays_to_be_compared(reviewers, line, monkeypatch):  # noqa: F811
    """An inspection file that does not open is waited for one round (``unstarted.waited_for``): the noted picture and the
    changed setting wait with it, and the receiver hears of it when the round is over."""
    case = OWN(reviewers, line, monkeypatch)
    before = announced(case)
    no_slow_round(case)
    back = a_folder(case.root / "run.sqlite")
    try:
        cannot = unstarted.does_not_open(case.root)
        unstarted.inspection_unreadable(case.project, case.root.name, cannot)
        noted(case)
        case.settings(autoPassMinimumDefects=20)
        for _ in range(3):
            drain(case)
        assert told(case, before) == [] and left(case)[0] == 1 and left(case)[1]
        unstarted._unreadable(case.project, case.root.name, cannot, unstarted._now())
        drain(case)
        assert told(case, before) == [REVIEW] and left(case) == (0, None)
    finally:
        back()


def seen_only_with_the_watch(monkeypatch):
    """What the conditions behind the watch say shows only when the watch answers again (``shows.set()``). While it shows, it
    ends a pass although the watch is silent (BF1)."""
    shows, shipped = threading.Event(), pass_stops.CONDITIONS
    behind = [one.name for one in shipped].index("change_watch") + 1
    monkeypatch.setattr(pass_stops, "CONDITIONS", (*shipped[:behind], *(
        dataclasses.replace(one, ask=lambda stops, given, ask=one.ask: ask(stops, given) if shows.is_set() else None)
        for one in shipped[behind:])))
    return shows


@pytest.mark.usefixtures("opened_release")
def test_what_changed_while_the_watch_is_silent_is_told_at_once_when_it_ends_the_pass(reviewers, line, monkeypatch):  # noqa: F811
    """BF1: the evidence stands behind the watch in the list. It does not wait for it."""
    case = OWN(reviewers, line, monkeypatch)
    before = announced(case)
    no_slow_round(case)
    silent(case)
    a_defect_was_missed(case)
    case.settings(autoPassMinimumDefects=40)
    noted(case)
    drain(case)
    assert told(case, before) == [REVIEW] and left(case) == (0, None)
    silent(case, answers=True)
    drain(case)
    assert told(case, before) == [REVIEW]


@pytest.mark.usefixtures("opened_release")
def test_what_changed_while_the_watch_was_silent_is_told_when_it_answers(reviewers, line, monkeypatch):  # noqa: F811
    """A changed setting and a noted picture stay to be compared: nothing but the watch could be asked meanwhile."""
    case, shows = OWN(reviewers, line, monkeypatch), seen_only_with_the_watch(monkeypatch)
    before = announced(case)
    no_slow_round(case)
    silent(case)
    a_defect_was_missed(case)
    case.settings(autoPassMinimumDefects=40)
    noted(case)
    for _ in range(3):
        drain(case)
    assert told(case, before) == [] and left(case)[0] == 1 and left(case)[1]
    shows.set()
    silent(case, answers=True)
    drain(case)
    assert told(case, before) == [REVIEW] and left(case) == (0, None)


@pytest.mark.usefixtures("opened_release")
def test_the_comparison_of_a_change_goes_on_from_the_first_record_that_waited(reviewers, line, monkeypatch):  # noqa: F811
    """Several steps of records: those of a person are told at once, and the change ends with the whole number."""
    case, shows = OWN(reviewers, line, monkeypatch), seen_only_with_the_watch(monkeypatch)
    announced(case)
    ids = many(case, 9)
    no_slow_round(case)
    monkeypatch.setattr(notice_follow, "STEP", 2)
    silent(case)
    a_defect_was_missed(case)
    case.settings(autoPassMinimumDefects=40)
    start = len(case.receiver.sent)
    drain(case)
    assert not case.receiver.sent[start:]
    shows.set()
    silent(case, answers=True)
    drain(case)
    said = [notice["decisionId"] for notice in case.receiver.sent[start:] if notice.get("decisionId")]
    assert sorted(said) == sorted(ids)
