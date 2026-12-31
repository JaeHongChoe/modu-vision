"""What a full access history may lose: ordinary notes, never a change of role or of a setting."""
from types import SimpleNamespace

import pytest

from backend.api.v2 import access

REQUEST = SimpleNamespace(state=SimpleNamespace(team_actor={"username": "manager"}))
MAP, RELEASE, TAKEOVER = access.ORDINARY_EVENTS


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(access, "HISTORY_LIMIT", 6)


def written(*events):
    state = {}
    for number, event in enumerate(events):
        access.audit(state, REQUEST, event, number=number)
    return [(entry["event"], entry["number"]) for entry in state["accessHistory"]]


@pytest.mark.parametrize("kept", ["assign", "change_mode", "change_default_role", "transfer_ownership",
                                  "second_check_percent", "field_settings", "an_event_of_a_later_version"])
@pytest.mark.parametrize("ordinary", access.ORDINARY_EVENTS)
def test_no_number_of_ordinary_entries_pushes_out_a_change(kept, ordinary):
    history = written(kept, *[ordinary] * 20, kept, *[ordinary] * 20)
    assert [entry for entry in history if entry[0] == kept] == [(kept, 0), (kept, 21)]
    assert history[-4:] == [(ordinary, n) for n in range(38, 42)] and len(history) == 6


def test_map_notes_go_before_the_review_assignments():
    assert written(RELEASE, TAKEOVER, *[MAP] * 20) == [(RELEASE, 0), (TAKEOVER, 1)] + [(MAP, n) for n in range(18, 22)]
    assert written(*[RELEASE] * 4, *[TAKEOVER] * 6) == [(TAKEOVER, n) for n in range(4, 10)]


def test_a_history_full_of_changes_keeps_them_all_and_the_entry_just_written():
    history = written(*["assign"] * 9, MAP)
    assert history == [("assign", n) for n in range(9)] + [(MAP, 9)]


def test_a_history_below_the_limit_loses_nothing():
    assert len(written(MAP, "assign", MAP, RELEASE, MAP, TAKEOVER)) == 6
