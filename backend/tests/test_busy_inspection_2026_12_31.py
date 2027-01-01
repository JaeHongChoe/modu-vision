"""An inspection file that somebody writes just now (R797, R800): what does not wait for the writer, and what is left of a photo
that was asked meanwhile. How long a pass stands is in ``test_unreadable_files_2026_12_24``."""
import json
import re
import sqlite3
from dataclasses import replace

import pytest

from backend import release_gate
from backend.api.v2 import carried, decision_records, drift_watch, live_copies, pass_stops, record_recovery, store, unstarted
from backend.engine.job_state import ACTIVE
from backend.tests.test_carried_decisions import run_id
from backend.tests.test_copy_folders_follow_2026_12_23 import PASS, REVIEW
from backend.tests.test_crosscheck_paths import until
from backend.tests.test_crosscheck_verdict import allow_exception, stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401
from backend.tests.test_one_project_stops_no_start_2026_12_23 import plant  # noqa: F401  (fixture)
from backend.tests.test_record_recovery_2026_12_23 import answer
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_unreadable_files_2026_12_24 import being_written, by_hand, no_other_look, told  # noqa: F401
from backend.tests.test_waiting_pass_outputs_2026_12_22 import receiver  # noqa: F401


def stored(project, identifier):
    with decision_records.connection(store.v2_dir(project)) as db:
        return json.loads(db.execute("select body from mes.decisions where id=?", (identifier,)).fetchone()[0])


def asked(project, record):
    """(why it is no pass now, whether that is only a moment)"""
    with decision_records.connection(store.v2_dir(project)) as db:
        stops = pass_stops.Stops(project, store.metadata(project)[0], db)
        why = stops.reason(record)
        return why, stops.momentary(record, why)


def of(part):
    return run_id(part.run) + "-1"


# ---------------------------------------------------------------- what does not wait

OBJECTS = [condition.name for condition in pass_stops.CONDITIONS
           if (pass_stops.PHOTO, pass_stops.PERSON) in condition.asked_of and condition.name not in pass_stops.OF_THE_FILE]


@pytest.mark.parametrize("name", OBJECTS)
def test_what_ends_a_pass_without_its_file_does_not_wait_for_a_writer(plant, monkeypatch, name):  # noqa: F811
    odd = plant.odd
    record = stored(odd.project, of(odd))
    monkeypatch.setattr(pass_stops, "CONDITIONS", tuple(
        replace(condition, ask=lambda stops, given: "objects") if condition.name == name else condition
        for condition in pass_stops.CONDITIONS))
    with being_written(plant, monkeypatch):
        assert asked(odd.project, record) == ("objects", False)


def test_only_the_named_conditions_open_the_file_of_the_inspection(plant, monkeypatch):  # noqa: F811
    """Every other condition of a photo is asked while the file is being written. One that opened it would only meet the
    writer again."""
    odd, opened, connect = plant.odd, [], sqlite3.connect
    record = stored(odd.project, of(odd))
    name = f"{run_id(odd.run)}/run.sqlite"
    with being_written(plant, monkeypatch), \
            decision_records.connection(store.v2_dir(odd.project)) as db:
        stops = pass_stops.Stops(odd.project, store.metadata(odd.project)[0], db)
        assert stops.reason(record) == record_recovery.UNAVAILABLE
        given = stops._given(record, kept=False)
        # A context of its own: ``being_written`` replaced ``connect`` as well, and gives it back first.
        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", lambda path, *args, **kwargs: (
                opened.append(str(path)) if name in str(path) else None, connect(path, *args, **kwargs))[1])
            given = replace(given, judged=dict(createdAt="", task="classification", designationRevision=0, normalRevision=0,
                                               passRuleRevision=0, region=None))
            for condition in pass_stops.CONDITIONS:
                if (pass_stops.PHOTO, pass_stops.OWN) in condition.asked_of and condition.name not in pass_stops.OF_THE_FILE:
                    stops._asked(condition.ask, stops, given)
                    assert not opened, condition.name


def test_a_writer_that_comes_between_two_looks_at_the_file_ends_no_pass(plant, by_hand, monkeypatch):  # noqa: F811
    """The change mark could be read, and the photo itself could not any more."""
    odd = plant.odd
    record = stored(odd.project, of(odd))
    monkeypatch.setattr(carried, "follows", lambda *args, **kwargs: None)
    with being_written(plant, monkeypatch):
        assert asked(odd.project, record) == (record_recovery.UNAVAILABLE, True)
        by_hand.round()
        assert plant.folder(odd) == PASS


@pytest.mark.usefixtures("opened_release")
def test_a_silent_watch_does_not_end_the_wait_for_a_busy_file(plant, by_hand, monkeypatch):  # noqa: F811
    """BF1: two moments at once are one. The pass stands, and the looks that met the writer go on being counted."""
    odd = plant.odd
    record = stored(odd.project, of(odd))
    monkeypatch.setattr(pass_stops, "CONDITIONS", tuple(
        replace(condition, ask=lambda stops, given: drift_watch.FAILED) if condition.name == "rejected_elsewhere" else condition
        for condition in pass_stops.CONDITIONS))
    monkeypatch.setattr(drift_watch, "momentary", lambda state, code: code == drift_watch.FAILED)
    with being_written(plant, monkeypatch):
        assert asked(odd.project, record) == (record_recovery.UNAVAILABLE, True)
        assert [kept[1] for kept in known(odd.project).values()] == [1]


@pytest.mark.parametrize("opened", (True, False))
def test_an_old_record_without_what_judged_it_waits_as_well(plant, monkeypatch, opened):  # noqa: F811
    """What the model's own pass was judged by stands in the inspection alone. While that is written nobody can say more of it.
    That this release lets no such pass out needs no file."""
    odd = plant.odd
    record = dict(stored(odd.project, of(odd)), humanVerdict=None)
    record.pop("passBasis", None)
    allow_exception(plant.client, odd.base)
    monkeypatch.setattr(release_gate, "automatic_pass", lambda: opened)
    with being_written(plant, monkeypatch):
        assert asked(odd.project, record) == (
            (record_recovery.UNAVAILABLE, True) if opened else (release_gate.AUTOMATIC_PASS_CODE, False))


@pytest.mark.usefixtures("opened_release")
def test_a_line_pass_never_asks_the_file_of_an_inspection(reviewers, line, receiver, monkeypatch):  # noqa: F811
    """The notice of a line pass has two answers beside each other, that of a resend and that of the stops. Neither can be
    "the file of the inspection cannot be read", so a busy one keeps no line notice waiting."""
    project, connect, opened = reviewers[-1], sqlite3.connect, []
    assert not [one.name for one in pass_stops.CONDITIONS if one.name in pass_stops.OF_THE_FILE | {"ledger_agrees"}
                and any(source == pass_stops.LINE for source, _ in one.asked_of)]
    record = stored(project, "line-pass")
    assert record["source"] == "api"

    def busy(path, *args, **kwargs):
        if re.search(r"inspections/[^/]+/run\.sqlite", str(path)):
            opened.append(str(path))
            raise sqlite3.OperationalError("database is locked")
        return connect(path, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", busy)
    directory = store.v2_dir(project)
    said, other = decision_records._published(directory, record), decision_records._answered(directory, record)
    assert said["verdict"] == other["verdict"] == PASS and asked(project, record) == (None, False)
    assert not opened


# ---------------------------------------------------------------- what is left of a photo that was asked meanwhile

def known(project):
    return dict(unstarted._busy.get(str(store.v2_dir(project)), {}))


def met_once(plant, monkeypatch, by_hand):  # noqa: F811
    with being_written(plant, monkeypatch):
        by_hand.round()
    assert plant.folder(plant.odd) == PASS and list(known(plant.odd.project)) == [(run_id(plant.odd.run), 1)]


def test_a_limit_that_another_look_reached_ends_the_copy_in_the_next_round(plant, by_hand, monkeypatch):  # noqa: F811
    """The look for the notice was the last one before the limit. The copy does not wait for the turn of all others, and the
    photo leaves the list with the first look that finds the file free."""
    odd = plant.odd
    with being_written(plant, monkeypatch):
        by_hand.round()
        assert plant.folder(odd) == PASS and unstarted.busy_photos(odd.project) == [of(odd)]
        monkeypatch.setattr(unstarted, "BUSY_LOOKS", 1)
        monkeypatch.setattr(unstarted, "BUSY_SECONDS", 0)
        assert asked(odd.project, stored(odd.project, of(odd))) == (record_recovery.UNAVAILABLE, False)
        assert unstarted.busy_photos(odd.project) == [of(odd)] and live_copies._met_a_writer(odd.project)
    by_hand.gate.open = True
    until(lambda: plant.folder(odd) == PASS and not known(odd.project), 30)


def test_a_photo_that_a_person_rejected_is_not_looked_at_any_more(plant, told, by_hand, monkeypatch):  # noqa: F811
    odd = plant.odd
    with no_other_look(plant, monkeypatch):
        met_once(plant, monkeypatch, by_hand)
        answer(plant.client, odd.run, "NG").raise_for_status()
    until(lambda: not known(odd.project), 30)   # by the comparison of what the receiver holds


def test_a_photo_that_nobody_asks_about_is_forgotten(plant, by_hand, monkeypatch):  # noqa: F811
    """Neither a copy nor a receiver holds it any more. One that is still asked about stays, however long the round before
    is ago."""
    odd, key = plant.odd, str(store.v2_dir(plant.odd.project))
    met_once(plant, monkeypatch, by_hand)
    for kept in unstarted._busy[key].values():
        kept[0], kept[2] = kept[0] - 3600, kept[2] - 3600
    with being_written(plant, monkeypatch):
        live_copies._met_a_writer(odd.project)
    assert [kept[1] for kept in known(odd.project).values()] == [2]
    unstarted._busy[key] = {(run_id(odd.run), 1): unstarted.Met([0, 1, unstarted.time.monotonic() - unstarted.BUSY_FORGOTTEN - 1])}
    unstarted.forget_photos(odd.project)
    assert not known(odd.project)


def test_an_idle_project_keeps_no_photo(plant, by_hand, monkeypatch):  # noqa: F811
    """One photo that can be asked again, and a hundred whose records are gone: the next round of the loop
    leaves none."""
    odd, key = plant.odd, str(store.v2_dir(plant.odd.project))
    met_once(plant, monkeypatch, by_hand)
    unstarted._busy[key].update({("0" * 32, pid): unstarted.Met([0, 1, unstarted.time.monotonic()]) for pid in range(100)})
    assert len(known(odd.project)) == 101
    live_copies._met_a_writer(odd.project)
    assert not known(odd.project) and not unstarted.busy_photos(odd.project)


def test_a_deleted_inspection_leaves_no_photo_behind(plant, by_hand, monkeypatch):  # noqa: F811
    odd = plant.odd
    met_once(plant, monkeypatch, by_hand)
    archived = plant.client.post(odd.run + "/archive")
    assert archived.status_code < 300, archived.text
    gone = plant.client.delete(odd.run)
    assert gone.status_code == 200, gone.text
    by_hand.round()
    assert not known(odd.project)


def test_a_deleted_project_leaves_no_photo_behind(plant, by_hand, monkeypatch):  # noqa: F811
    odd, key = plant.odd, str(store.v2_dir(plant.odd.project))
    plant.client.post(odd.watch + "/cancel").raise_for_status()
    until(lambda: plant.client.get(odd.watch).json()["state"] not in ACTIVE, 30)
    met_once(plant, monkeypatch, by_hand)
    shown = plant.client.get(odd.base + "/removal-holds?includeProject=true").raise_for_status().json()
    gone = plant.client.delete(odd.base, params=dict(
        expectedName=shown["name"], expectedPhotos=shown["photos"], expectedModels=shown["models"], expectedExcluded=shown["excluded"],
        expectedHolds=json.dumps(shown["holds"]), expectedUndeliveredCorrections=json.dumps(shown["undeliveredCorrections"]),
        expectedCorrectionIds=json.dumps(shown["correctionIds"], separators=(",", ":"))))
    assert gone.status_code == 200, gone.text
    assert key not in unstarted._busy
