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
from backend.tests.test_field_evidence import say
from backend.tests.test_history_entries_2026_12_24 import counts_as_evidence, sample_of
from backend.tests.test_record_recovery_2026_12_23 import book, key, stored
from backend.tests.test_settled_agreement_2026_12_23 import inspected, plant  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.whole_records import drawn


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
                   initialVerdict="재검", fieldAssignment=drawn(key='["model"]', config=dict(modelId="model"), rejected=True,
                                                              sampled=True, assignedAt=1)),
              "OK", "2026-01-01T00:03:00Z")
    with decision_records.connection(tmp_path) as db:
        for item, confirmed, counted in ((row, 1, ((1, 1), (0, 0))), (damaged(row), 0, ((0, 0), (1, 1)))):
            decision_records.save(db, item)
            unverified = set()
            rows, _ = calibration.confirmed_rows(db, "model", {"good"}, {}, unverified=unverified)
            assert (len(rows), len(unverified)) == (confirmed, 1 - confirmed)
            assert calibration._reject_counts(db, "model", 0) == counted
