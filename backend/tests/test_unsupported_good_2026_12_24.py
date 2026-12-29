"""A person's good whose own record does not support it is no favourable evidence anywhere (J5-8), with the two-person check on
and off; a reject counts whatever became of its history. (``test_history_entries_2026_12_24`` asks the count of a rule for
every value of every key.)"""
from copy import deepcopy

import pytest

from backend.api.v2 import calibration, decision_records, field_evidence, field_learning, store
from backend.tests.test_crosscheck_join_recheck_4_2026_12_24 import write
from backend.tests.test_crosscheck_verdict import stored_evaluation_pass  # noqa: F401
from backend.tests.test_crosscheck_verdict_round5_2026_12_22 import percent
from backend.tests.test_crosscheck_verdict_round6_2026_12_22 import _restart
from backend.tests.test_crosscheck_verdict_second_2026_12_19 import reviewers  # noqa: F401
from backend.tests.test_field_evidence import config, say
from backend.tests.test_history_entries_2026_12_24 import counts_as_evidence, sample_of
from backend.tests.test_record_recovery_2026_12_23 import book, key, stored
from backend.tests.test_settled_agreement_2026_12_23 import inspected, plant  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401


def damaged(record):
    row = deepcopy(record)
    row["overrideHistory"][-1]["revision"] = -1
    return row


def kept(plant, record):  # noqa: F811
    with book(plant.project) as db:
        return field_evidence.read(db, sample_of(record))


@pytest.mark.parametrize("check", [100, 0])
def test_the_stored_count_of_a_rule_follows_at_the_next_start(plant, check):  # noqa: F811
    counts_as_evidence(plant)
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    percent(plant.manager, plant.base, check)
    record = stored(plant.project, key(run))
    _restart(plant.project, service=True)
    assert kept(plant, record)["confirmedGood"] == 1
    write(plant.project, run, damaged(record))
    _restart(plant.project, service=True)
    assert kept(plant, record)["confirmedGood"] == 0


@pytest.mark.parametrize("check", [100, 0])
def test_a_reject_counts_whatever_became_of_its_history(plant, check):  # noqa: F811
    counts_as_evidence(plant)
    percent(plant.manager, plant.base, 0)
    run = inspected(plant, ("first", "NG"))
    percent(plant.manager, plant.base, check)
    record = stored(plant.project, key(run))

    def counts(row):
        write(plant.project, run, row)
        with book(plant.project) as db:
            rows = [item for item in field_evidence.assignments(db, sample_of(record)) if item["decisionId"] == key(run)]
            found = field_evidence.summarize(rows)
        return found["caught"], found["missed"], found["confirmedGood"]

    before = counts(record)
    assert sum(before[:2]) == 1 and before[2] == 0, before
    assert counts(damaged(record)) == before


@pytest.mark.parametrize("check", [100, 0])
def test_a_frozen_evaluation_photo_is_no_truth_any_more(plant, check):  # noqa: F811
    percent(plant.manager, plant.base, 100)
    run = inspected(plant, ("first", "OK"), ("second", "OK"))
    percent(plant.manager, plant.base, check)
    plant.monkeypatch.setattr(field_learning, "_available", lambda *args: True)
    state = dict(store.metadata(plant.project)[0], fieldHoldout={"a" * 64: dict(
        decisionId=key(run), decision="OK", trial=False, sorting=False, modelDecision=None)})
    record = stored(plant.project, key(run))
    summary = field_learning.holdout_summary(plant.project, state)
    assert (summary["byDecision"], summary["unverified"]) == ({"OK": 1}, 0)
    write(plant.project, run, damaged(record))
    summary = field_learning.holdout_summary(plant.project, state)
    assert (summary["byDecision"], summary["unverified"]) == ({}, 1)


@pytest.mark.parametrize("source", ["api", "run", "watch"])
def test_a_calibration_takes_no_such_good_from_a_photo_or_a_line(tmp_path, source):
    row = say(dict(decisionId="run-1", runId="run", rowId=1, time="2026-01-01T00:02:00Z", modelId="model", source=source,
                   photoHash="picture", name="part.png", verdict="합격", modelVerdict="NG", prediction="good", score=.95,
                   initialVerdict="재검"), "OK", "2026-01-01T00:03:00Z")
    with decision_records.connection(tmp_path) as db:
        row["fieldAssignment"] = field_evidence.assign(db, dict(config("model"), percent=100), "picture", None, "run", None, False, False,
                                                       photo_score=.95, rejected=True)
        for item, confirmed, counted in ((row, 1, ((1, 1), (0, 0))), (damaged(row), 0, ((0, 0), (1, 1)))):
            decision_records.save(db, item)
            unverified = set()
            rows, _ = calibration.confirmed_rows(db, "model", {"good"}, {}, unverified=unverified)
            assert (len(rows), len(unverified)) == (confirmed, 1 - confirmed)
            assert calibration._reject_counts(db, "model", 0) == counted


@pytest.mark.parametrize("who", ["the model", "a person"])
def test_a_photo_that_could_not_be_processed_and_was_closed_as_a_reject_holds_nothing_else(reviewers, monkeypatch, who, request):  # noqa: F811
    """It has no picture and never had one, so its reject is about no other picture: a fresh photo is a pass in the list and the
    file of its inspection, in the ledger, in the search and in the sums, also after a start that compares everything again.
    The one limit is its file name: the latest decision on a name was a reject, so the next photo of that name is held."""
    from backend.tests.test_crosscheck_verdict import allow_exception, decide, held_pass, model_pass, stand_in, terminal
    from backend.tests.test_unreadable_evidence_2026_12_23 import inspect, words

    if who == "the model":
        request.getfixturevalue("opened_release")
    api, other, base, project = reviewers
    percent(api, base, 0)

    def unreadable(name):
        raise ValueError("unreadable")

    stand_in(monkeypatch, unreadable)
    sent = api.post(base + "/models/model/inspections/upload",
                    files=[("files", ("broken.png", b"no picture", "image/png"))]).raise_for_status().json()
    closed = base + "/inspections/" + sent["id"]
    decide(other, closed, terminal(api, closed), 1, "NG", 0, closureReason="다시 촬영합니다.").raise_for_status()
    assert stored(project, key(closed))["verdict"] == "불합격"
    stand_in(monkeypatch, model_pass if who == "the model" else held_pass)
    if who == "the model":
        allow_exception(api, base).raise_for_status()
    for count, upgrade in enumerate((False, True), 1):
        _restart(project, upgrade=upgrade, service=True)
        with book(project) as db:
            assert not db.execute("select count(*) from mes.unlinked_words").fetchone()[0]
        fresh, summary = inspect(api, base, (f"fresh-{count}.png", 100 + 40 * count))
        if who == "a person":
            decide(other, fresh, summary, 1, "OK", 0).raise_for_status()
        assert words(api, base, fresh) == ["합격"]
        found = api.get(base + "/decision-search", params=dict(verdict="합격")).raise_for_status().json()["items"]
        assert len(found) == count and all(item["verdict"] == "합격" for item in found)
        assert api.get(fresh).json()["counts"].get("OK", 0) == 1
    if who == "the model":
        same_name, _ = inspect(api, base, ("broken.png", 220), ("fresh-3.png", 240))
        assert words(api, base, same_name) == ["재검", "합격"]
        found = api.get(base + "/decision-search", params=dict(verdict="합격")).raise_for_status().json()["items"]
        assert sorted(item["name"] for item in found) == ["fresh-1.png", "fresh-2.png", "fresh-3.png"]
        assert api.get(same_name).json()["counts"].get("OK", 0) == 1
