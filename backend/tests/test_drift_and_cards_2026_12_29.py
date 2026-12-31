"""Where the change watch and the approval cards meet: what a card may promise while an input is closed, and settings that
are asked with a change must still find what the watch stored about the project."""
import sqlite3
from contextlib import closing

import pytest

from backend.api.v2 import (
    carried, decision_records as ledger, drift_gate, drift_watch as watch, field_evidence, field_reviews, held_now,
    notice_follow, pass_holds, pass_releases, pass_stops, photo_pages, read_form, record_recovery, review_claims, store,
)
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_assistant_approval_door_2026_12_24 import no_card
from backend.tests.test_card_ends_no_model_hold_2026_12_29 import ASK, held  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_drift_round3_2026_12_22 import line, place
from backend.tests.test_crosscheck_verdict import goodbad
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import SCRATCH, site  # noqa: F401  (fixture)
from backend.tests.test_edge_labels_2026_12_27 import confirmed_line  # noqa: F401  (fixture)
from backend.tests.test_field_evidence import config
from backend.tests.test_inspection_carry import held_worker
from backend.tests.test_operating_model import _project, seed_approved_dense_fixture, stand_in_weights
from backend.tests.test_review_claude_drift_2026_12_22 import earn, records, release
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)

watched = pytest.mark.usefixtures("real_watch", "line_passes")


def forget(project):
    """The watch no longer vouches for any input: a full window of photos has to come first."""
    with closing(sqlite3.connect(store.v2_dir(project) / drift_gate.FILE)) as db, db:
        db.execute("delete from confirmed")


def asked(project, record, **how):
    state = store.metadata(project)[0]
    with ledger.connection(store.v2_dir(project)) as db:
        return pass_stops.Stops(project, state, db, **how).reason(record)


def freed(project):
    """What would count as passed if the reject whose photo nobody can name were gone."""
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("insert or replace into mes.unlinked_words values('lost',null,null,'other.png','unreadable','2026-12-01T00:00:00+00:00')")
        db.commit()
        return pass_releases.released(project, db, lambda: db.execute("delete from mes.unlinked_words"))["lines"]


@pytest.mark.usefixtures("opened_release")
@watched
def test_no_card_rests_on_an_input_that_waits_for_photos(team, monkeypatch):  # noqa: F811
    """The input is closed until enough photos came. That ends by itself, so nobody can say that the act frees nothing."""
    api, base, project, streams, send = line(team, monkeypatch)
    assert send().json()["verdict"] == "합격"
    record, = (row for row in records(project) if row.get("name") == "first.png")
    passes = freed(project)
    assert passes and asked(project, record) == record_recovery.UNLINKED
    forget(project)
    with pytest.raises(ApiV2Error) as refused:
        freed(project)
    assert refused.value.code == pass_releases.UNSURE
    earn(project, streams[0])
    assert freed(project) == passes
    # A hold lasts, and still holds the pass from before when it is over: the act frees nothing, also while the input
    # waits for its photos again.
    place(project)
    assert freed(project) == 0
    api.headers.update(login(api, "admin"))
    release(api, base + "/drift/watch")
    assert freed(project) == 0
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("delete from mes.unlinked_words")
    assert asked(project, record) == watch.COLLECTING          # what a person is shown: what closes the input now
    assert asked(project, record, lasting=True) == field_evidence.DRIFT_HOLD


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("tool", ["patch_photo", "bulk_move"])
def test_a_closed_input_does_not_hide_that_an_act_ends_a_hold_of_the_model(held, monkeypatch, tool):  # noqa: F811
    row = held.place.scratches()[0]
    held.new_label(row)
    monkeypatch.setattr(watch, "unwatched", lambda state, *args, **more: watch.hold_level(state) and watch.COLLECTING)
    step = held.step(tool, row, label=SCRATCH)
    assert pass_holds.ends_hold(held.project, tool, {key: value for key, value in step[1][1].items() if key != "project_id"}) is True
    assert "운영 모델의 합격 보류가 끝나" in no_card(held.session, held.pid, ASK, *step, screen="data", photos=[row["id"]])


@pytest.mark.usefixtures("opened_release")
def test_settings_that_are_asked_with_a_change_find_the_store_of_the_watch(server, monkeypatch):  # noqa: F811
    """A plain copy of the settings finds none, and every pass would wait for photos that have come long ago."""
    app, api = server
    project = goodbad(app, api, "설정")[2]
    there = store.v2_dir(project)
    state = store.metadata(project)[0]
    assert state.directory == there
    held = held_now.read(project, state)
    held.persons["a" * 32 + "-1"] = held_now.Hold("deleted_inspection_reject", frozenset())
    settings = held.settings(state)
    assert settings.directory == there and settings[review_claims.HELD_PASSES]
    with store.transaction(project) as fresh:
        assert fresh.directory == there
    monkeypatch.setattr(photo_pages, "repaired", lambda *args: False)     # an older catalogue is read in a private copy
    assert store.preview_state(project).directory == there
    with read_form.reading():
        assert store.read_state(project).directory == there
        assert store.metadata(project)[0].directory == there


def follows(project):
    """Does the count of the field say that it follows the settings of now?"""
    with ledger.connection(store.v2_dir(project)) as db:
        return field_reviews.is_current(db, store.metadata(project)[0])


def test_the_count_of_a_new_ledger_follows_the_settings_from_its_first_record(server):  # noqa: F811
    app, api = server
    project = goodbad(app, api, "첫 기록")[2]
    carried.ensure(project)
    assert not (store.v2_dir(project) / ledger.FILE).exists()
    assert follows(project)


def test_a_reading_beside_an_older_count_writes_nothing_and_is_answered(server, monkeypatch, tmp_path):  # noqa: F811
    """A ledger of an earlier version, before the background has counted it once: neither a card nor a designation is
    refused for it, and the designation counts first."""
    _, api = server
    _, _, _, directory, _ = held_worker(server, monkeypatch, config("a"))
    pid = directory.parent.name.rsplit("-", 1)[-1]
    project = _project(server[0], pid)
    with store.transaction(project) as state:
        store.add_job(state, "a", "training", last_state="done")
    stand_in_weights(project, "a")
    seed_approved_dense_fixture(project, "a", tmp_path / "test-weights", monkeypatch)
    monkeypatch.setattr(notice_follow, "follow", lambda *args, **more: None)
    with ledger.connection(directory) as db:
        db.execute("delete from mes.field_review_state")
        db.commit()
    with read_form.reading():
        assert field_evidence.model_stop(project, "a", store.metadata(project)[0]) is None
    assert not follows(project)
    changed = api.put(f"/api/v2/projects/{pid}/models/a/active", json={"reason": "운영 확인"})
    assert changed.status_code == 200, changed.text
    assert follows(project)
