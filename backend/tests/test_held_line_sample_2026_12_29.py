"""A line pass whose sample assignment says nothing any more is held at every exit. Somebody is asked about it, and the answer
of the person who had passed it before ends that like anybody else's (R81)."""
import json

import pytest

from backend.api.v2 import decision_reasons, decision_records, operation_trends, store, waiting_records
from backend.tests.photo_shown import keep_line_photo, look_line
from backend.tests.test_api_v2 import png
from backend.tests.test_carried_decisions import ledger, trends
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (autouse fixture)
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import line, reviewers  # noqa: F401  (fixtures)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.test_unmatched_records_2026_12_23 import PASS, REVIEW, line_record, waits_unmatched, without_its_key

pytestmark = pytest.mark.usefixtures("opened_release")

LINE = "line-pass"


def waiting(person, base):
    """The record in the review list of this person, and the numbers that say how many line records wait."""
    answer = person.get(base + "/review", params=dict(limit=500)).raise_for_status().json()
    summary = person.get(base + "/review", params=dict(summary=True)).raise_for_status().json()
    listed = [item for item in answer["items"] if item["id"] == "line/" + LINE]
    counted = [sum(said["counts"].get(kind, 0) for kind in ("line", "lineWithoutPhoto")) for said in (answer, summary)]
    assert counted == [len(listed)] * 2, (answer["counts"], summary["counts"])
    return listed


def overview(project):
    """What the overview calls open line reviews, read from the index as ``operation-trends`` does."""
    with decision_records.connection(store.v2_dir(project)) as db:
        while not operation_trends._fill_lookup(db):
            pass
        return db.execute("select count(*) from mes.trend_line_reviews where id=?", (LINE,)).fetchone()[0]


@pytest.mark.parametrize("photo", (True, False), ids=("photo kept", "no photo"))
def test_the_held_pass_is_in_the_list_with_what_happened(reviewers, line, photo):  # noqa: F811
    api, other, base, project = reviewers
    percent(api, base, 0)
    if photo:
        keep_line_photo(project, LINE, png(dot=0))
    assert not waiting(api, base) and overview(project) == 0
    without_its_key(project)
    for _ in range(2):
        assert waits_unmatched(api, base)
        for person in (api, other):
            item, = waiting(person, base)
            assert (item["reason"], item["reasonText"]) == ("record_unmatched", decision_reasons.LINE_SAMPLE_UNREADABLE), item
            assert bool(item.get("originalUrl")) is photo
        assert overview(project) == 1
        _restart(project, upgrade=True, service=True)


def test_the_list_finds_it_by_the_index_and_the_index_of_an_earlier_version_is_made_anew(reviewers, line, monkeypatch):  # noqa: F811
    api, _, base, project = reviewers
    percent(api, base, 0)
    without_its_key(project)
    assert waiting(api, base) and overview(project) == 1
    with decision_records.connection(store.v2_dir(project)) as db:
        assert waiting_records.ready(db)
        assert db.execute("select kind from mes.trend_waiting where id=?", (LINE,)).fetchall() == [(waiting_records.LINE,)]
        # What the version before left: no row for the held pass, and the number of its conditions.
        db.execute("delete from mes.trend_waiting where id=?", (LINE,))
        db.execute("delete from mes.trend_line_reviews where id=?", (LINE,))
        db.execute("update mes.trend_lookup_fill set id=4")
    decision_records.forget(store.v2_dir(project))   # the new version opens the ledger for the first time
    # A read cannot upgrade an earlier index. The background opens it for writing.
    refused = api.get(base + "/review")
    assert (refused.status_code, refused.json()["code"]) == (503, "records_preparing"), refused.text
    with monkeypatch.context() as preparing:
        preparing.setattr(operation_trends, "FILL_SECONDS", 0)
        summary = api.get(base + "/review", params=dict(summary=True))
        assert (summary.status_code, summary.json().get("code")) == (503, "records_preparing"), summary.text
    assert overview(project) == 1   # makes it anew, as the background work of the service does
    assert waiting(api, base)
    with decision_records.connection(store.v2_dir(project)) as db:
        assert waiting_records.ready(db)
        assert db.execute("select 1 from mes.trend_waiting where id=? and kind=?", (LINE, waiting_records.LINE)).fetchone()


@pytest.mark.parametrize("who", ("the same person", "somebody else"))
def test_the_same_answer_ends_the_hold_of_a_kept_photo(reviewers, line, who):  # noqa: F811
    api, other, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    keep_line_photo(project, LINE, png(dot=0))
    look_line(api, base, LINE)
    api.put(url, json=dict(revision=0, verdict="OK")).raise_for_status()
    again = api.put(url, json=dict(revision=1, verdict="OK"))
    assert again.status_code == 409 and not waiting(api, base)   # nothing is held: said already
    without_its_key(project)
    assert waits_unmatched(api, base) and waiting(api, base)
    person = api if who == "the same person" else other
    look_line(person, base, LINE)
    answer = person.put(url, json=dict(revision=1, verdict="OK")).raise_for_status().json()
    assert answer["verdict"] == PASS and ledger(api, base)[LINE]["verdict"] == PASS
    assert not waiting(api, base) and overview(project) == 0
    assert line_record(project)["fieldAssignment"] is None
    assert person.put(url, json=dict(revision=2, verdict="OK")).status_code == 409


def test_that_answer_needs_the_photo_and_a_second_person_like_any_pass(reviewers, line):  # noqa: F811
    api, other, base, project = reviewers
    url, _ = line
    percent(api, base, 0)
    keep_line_photo(project, LINE, png(dot=0))
    without_its_key(project)
    unseen = other.put(url, json=dict(revision=0, verdict="OK"))
    assert (unseen.status_code, unseen.json()["code"]) == (422, "photo_not_shown")
    percent(api, base, 100)
    look_line(api, base, LINE)
    assert api.put(url, json=dict(revision=0, verdict="OK")).raise_for_status().json()["verdict"] == REVIEW
    assert ledger(api, base)[LINE]["verdict"] == REVIEW and waiting(other, base) and not waiting(api, base)
    look_line(other, base, LINE)
    other.put(url, json=dict(revision=1, verdict="OK")).raise_for_status()
    assert ledger(api, base)[LINE]["verdict"] == PASS and not waiting(other, base)
