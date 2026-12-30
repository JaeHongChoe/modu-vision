"""H4. A decision that is stored while an answer is being counted is in the whole of it or in nothing of it. The model passes a
photo, and the same picture waits in another inspection; it is rejected there between the two readings of the answer."""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone

import pytest

from backend.api.v2 import decision_records, drift_watch, held_now, store
from backend.tests import test_crosscheck_verdict as stand
from backend.tests import test_one_verdict_at_every_exit as exits
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)


def _get(case, path, **params):
    return case.api.get(path, params=params).raise_for_status().json()


def summary_of_the_day(case):
    now = datetime.now(timezone.utc)
    found = _get(case, case.base + "/decision-summary", start=(now - timedelta(hours=12)).isoformat(),
                 end=(now + timedelta(hours=12)).isoformat())
    return found["passed"], found["failed"], found["waiting"]


def list_of_inspections(case):
    counts = [run["counts"] for run in _get(case, case.base + "/inspections")["items"]]
    return tuple(sum(count.get(name, 0) for count in counts) for name in ("OK", "NG", "REVIEW"))


def change_watch(case):
    return _get(case, case.base + "/drift", days=2)["days"]


def trends(case):
    return exits.trends(case.api, case.base)


def first_page(case):
    """The photos to confirm in all inspections, and in the newest: with both readings mixed there was none at all."""
    item, = [item for item in _get(case, "/api/v2/home")["items"] if item["projectId"] == case.project["id"]]
    return item["awaitingReviewCount"], item["latestRun"]["reviewCount"]


@pytest.mark.parametrize("counted", (summary_of_the_day, first_page, list_of_inspections, change_watch, trends))
def test_a_reject_that_comes_in_between_is_in_all_of_the_answer_or_in_nothing(counted, reviewers, monkeypatch, opened_release):  # noqa: F811
    """The model's pass: its own record never changes, only the question what holds it. (The reject writes a person's pass anew.)"""
    case = exits.Case(reviewers, monkeypatch).automatic()
    stand._STORED_EVALUATION_PASSES["on"] = False
    exits.stand_in(monkeypatch, exits.held_pass)
    other = exits.upload(case.api, case.base, ["copy.png"])
    summary = exits.terminal(case.api, other)
    stand._STORED_EVALUATION_PASSES["on"] = True
    row, = _get(case, other + "/photos")["items"]
    before, read, asked, failed = counted(case), held_now.read, [], []

    def reject():
        try:
            stand.decide(case.other, other, summary, 1, "NG", row["decisionRevision"], override=True).raise_for_status()
        except BaseException as exc:
            failed.append(exc)

    def between(*args, **kwargs):
        found = read(*args, **kwargs)
        if not asked:
            asked.append(1)
            person = threading.Thread(target=reject)
            person.start()
            person.join(5)   # an answer in one transaction lets nobody store until it was read: then it is stored after it
            asked.append(person)
        return found

    with monkeypatch.context() as meanwhile:
        meanwhile.setattr(held_now, "read", between)
        found = counted(case)
        asked[1].join(60)
    assert not asked[1].is_alive() and not failed, failed
    after = counted(case)
    assert before != after
    assert found in (before, after), (before, found, after)


def test_an_answer_under_steady_change_is_refused_and_not_mixed(monkeypatch):
    held = iter([held_now.Held() for _ in range(6)])

    def read(*_, **__):
        found = next(held)
        found.persons = {object(): 1}
        return found

    monkeypatch.setattr(held_now, "read", read)
    monkeypatch.setattr(held_now.Moment, "_written", lambda self: object())
    with pytest.raises(held_now.ApiV2Error) as refused:
        held_now.at_one_moment(None, None, lambda moment: moment.held)
    assert refused.value.code == "settings_changing" and next(held, None) is None


@pytest.mark.parametrize("filled", [True, False], ids=["indexed", "the index is being filled"])
def test_the_watch_is_asked_of_the_same_reading(filled, reviewers, monkeypatch, opened_release):  # noqa: F811
    """H8. Also after that reading was closed, and when a look of the watch has read newer records since."""
    from backend.tests.test_sums_while_the_index_is_filled_2026_12_30 import index_being_filled

    case = exits.Case(reviewers, monkeypatch).automatic()
    if not filled:
        index_being_filled(case)
    state = store.metadata(case.project)[0]
    with decision_records.connection(store.v2_dir(case.project)) as db:
        body, = db.execute("select body from mes.decisions where id=?", (case.id,)).fetchone()
        asked = []
        monkeypatch.setattr(drift_watch, "ledger_state", lambda directory, db=None, real=drift_watch.ledger_state: (
            asked.append(db is None), real(directory, db))[1])
        held = held_now.read(case.project, state, ledger=db)
    row = json.loads(body)
    first = held.record(row)
    assert first == (None if filled else held_now.UNFILLED) and asked and not any(asked)
    look = drift_watch.drift_gate.read(store.v2_dir(case.project))["look"]
    seen = held.watch.stops.ledger
    assert seen.same(dict(look, seq=look["seq"] + 100)) and not seen.same(dict(look, ledger="other"))
    assert type(seen.now[1]) is int   # the number of a record, which another look may compare or keep
