"""Progress toward automatic pass: the list names what holds the gate, counts are the gate's own, estimates refuse."""
from __future__ import annotations

import itertools
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import designation, drift_watch
from backend.api.v2 import field_evidence as evidence
from backend.api.v2 import pass_progress as progress
from backend.api.v2.sequential_gate import needed
from backend.tests.drift_seed import WATCH_OFF

NOW = datetime(2026, 12, 20, 9, tzinfo=timezone.utc)
PROJECT = {"task": "classification"}
MET = dict(split="test", defects=40, missed=0, misclassifiedDefects=0)


def config(state=None, reason="miss_bound_exceeded", **extra):
    return evidence.configuration("m", dict(independentDefects=0, independentMisses=0, missRateUpper95=None,
                                            threshold=.8, reason=reason, **extra), state or {"fieldAuditPercent": 100})


def gate_of(cfg, at=0., **field):
    counts = dict(evidence.empty(), **field)
    return dict(evidence.permission(cfg, counts, at=at), fieldConfig=cfg, fieldEvidence=counts, missRateTarget=cfg["target"])


def by_key(rows):
    return {row["key"]: row for row in rows}


def listed(monkeypatch, state, gate, *, applied=None, facts=MET, held=True, project=PROJECT):
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: facts)
    return progress.conditions(project, "m", state, applied or {}, gate, held)


# ---------------------------------------------------------------- the list and the gate agree

COMBINATIONS = list(itertools.product(
    (True, False),
    (MET, dict(MET, defects=29), dict(MET, missed=1), dict(MET, misclassifiedDefects=1),
     dict(MET, missedLocations=2), dict(MET, defects=0), None),
    (dict(caught=97), dict(caught=96), dict(caught=97, missed=1), dict(caught=200, missed=1),
     dict(caught=97, pendingDeadline=1., pendingSince=0.),
     dict(caught=97, missed=1, observedPassMiss=True, unmeasuredPassMiss=True)),
    ({}, dict(inputsKnown=False), dict(baseReason="no_independent_defect_check")),
    (None, "inspection_region_missed"), (False, True)))


@pytest.mark.usefixtures("opened_release")
def test_a_held_model_never_lists_every_condition_as_met(monkeypatch):
    """The dangerous error is a list that looks finished while photos are held, or the reverse. Compare it with the
    gates that decide, over every combination, and require that the cause has a name (never ``other``)."""
    seen = set()
    for active, facts, field, extra, region, drift in COMBINATIONS:
        state = {"photoLabels": [], "activeModelId": "m" if active else "x", "fieldAuditPercent": 100, **WATCH_OFF}
        if drift:
            state[drift_watch.HOLD] = {"modelId": "m"}
        cfg = dict(config(state), storedPassFacts=facts, **extra)
        cfg = dict(evidence.current_controls(cfg, state, stream=drift_watch.ANY_INPUT), **extra)
        gate = gate_of(cfg, at=10., **field)
        held = bool(gate["reviewAllNormal"] or region
                    or designation.pass_criterion(state, "m", facts)["rule"] == "held")
        rows, *_ = listed(monkeypatch, state, gate, applied={"regionHold": region}, facts=facts, held=held)
        case = (active, facts, field, extra, region, drift)
        assert any(row["state"] != "met" for row in rows) is held, case
        assert "other" not in by_key(rows), case
        seen.add(held)
    assert seen == {True, False}


def test_the_lock_of_the_release_is_named_when_every_other_condition_is_met(monkeypatch):
    state = {"photoLabels": [], "activeModelId": "m", "fieldAuditPercent": 100, **WATCH_OFF}
    now = evidence.current_controls(dict(config(state), storedPassFacts=MET), state, stream=drift_watch.ANY_INPUT)
    gate = gate_of(now, at=10., caught=97)
    assert gate["reviewAllNormal"] is True
    unmet = [row for row in listed(monkeypatch, state, gate)[0] if row["state"] != "met"]
    assert unmet == [dict(key="other", state="unmet", reason="automatic_pass_not_offered")]


def test_a_hold_the_list_cannot_name_is_still_shown(monkeypatch):
    state = {"activeModelId": "m", **WATCH_OFF}
    gate = gate_of(config(state), caught=97)
    rows, *_ = listed(monkeypatch, state, gate, applied={"fieldReason": "something_new"})
    assert rows[-1] == dict(key="other", state="unmet", reason="something_new")


# ---------------------------------------------------------------- required, has, remaining

def test_the_field_count_is_the_gates_and_a_miss_raises_it_without_a_reset(monkeypatch):
    state = {"photoLabels": [], "activeModelId": "m"}
    clean = by_key(listed(monkeypatch, state, gate_of(config(state), caught=20))[0])["field_defects"]
    assert (clean["required"], clean["has"], clean["remaining"], clean["unit"]) == (97, 20, 77, "part")
    rows, target, missed = listed(monkeypatch, state, gate_of(config(state), caught=20, missed=1))
    row = by_key(rows)["field_defects"]
    assert (target, missed, row["has"]) == (.05, 1, 21)  # the 20 catches stay counted
    assert row["required"] > 98 and row["remaining"] == needed(1, 21, .05)


def test_unmeasured_is_never_zero(monkeypatch):
    state = {"photoLabels": [], "activeModelId": "m"}
    for facts in (None, dict(MET, defects=0)):
        rows = by_key(listed(monkeypatch, state, gate_of(config(state)), facts=facts)[0])
        assert rows["stored_missed"]["state"] == "unmeasured" and rows["stored_missed"].get("has") is None
    assert rows["stored_defects"] == dict(key="stored_defects", state="unmet", unit="photo", required=30, has=0,
                                          remaining=30, reason=None)


def test_an_evaluation_whose_files_an_upgrade_noted_meets_no_condition(monkeypatch):
    state = {"photoLabels": [], "activeModelId": "m"}
    facts = designation.PassFacts(MET)
    for origin, shown in (("evaluation", "met"), ("upgrade", "unmeasured")):
        facts.files = SimpleNamespace(same=True, origin=origin)
        assert by_key(listed(monkeypatch, state, gate_of(config(state)), facts=facts)[0])["stored_defects"]["state"] == shown


def test_conditions_that_more_photos_cannot_meet_are_blocked(monkeypatch):
    state = {"photoLabels": [], "activeModelId": "m"}
    rows = by_key(listed(monkeypatch, state, gate_of(config(state), caught=97), facts=dict(MET, missed=2))[0])
    assert (rows["stored_missed"]["state"], rows["stored_missed"]["has"]) == ("blocked", 2)
    assert "remaining" not in rows["stored_missed"]
    stop = gate_of(config(state), caught=300, missed=1, observedPassMiss=True, unmeasuredPassMiss=True)
    assert by_key(listed(monkeypatch, state, stop)[0])["field_stop"]["state"] == "blocked"
    deleted = gate_of(config(state), caught=3, deletedReview=True)
    row = by_key(listed(monkeypatch, state, deleted)[0])["field_defects"]
    assert (row["state"], row["reason"]) == ("blocked", "deleted_review")
    for applied, reason in (({"patch": True}, "patch_model"), ({"trainingNotice": "…"}, "pretrained_required")):
        basis = by_key(listed(monkeypatch, state, gate_of(config(state)), applied=applied)[0])["training_basis"]
        assert (basis["state"], basis["reason"]) == ("blocked", reason)
    assert by_key(listed(monkeypatch, state, {})[0])["training_basis"]["reason"] == "no_field_gate"


def test_an_unconfirmed_earlier_photo_is_named(monkeypatch):
    state = {"photoLabels": [], "activeModelId": "m"}
    gate = gate_of(config(state), caught=3, waitingForReview={"runId": "r", "rowId": 1})
    row = by_key(listed(monkeypatch, state, gate)[0])["field_defects"]
    assert (row["state"], row["reason"], row["has"]) == ("waiting", "earlier_review", 3)


def test_a_model_designated_again_starts_its_own_count(monkeypatch):
    at = "2026-12-10T00:00:00+00:00"
    state = {"photoLabels": [], "activeModelId": "m", "designationHistory": [
        {"modelId": "m", "at": at}, {"modelId": "x", "at": at}, {"modelId": "m", "at": at, "previousModelId": "x"}]}
    cfg = config(state)
    assert cfg["reentryAt"]
    rows = by_key(listed(monkeypatch, state, gate_of(cfg, caught=200))[0])
    assert rows["field_defects"]["state"] == "met"
    assert (rows["reentry_defects"]["has"], rows["reentry_defects"]["remaining"]) == (0, 97)
    assert rows["reentry_good"]["remaining"] == 1
    # A former model that is not in use yet would start the same period.
    away = dict(state, activeModelId="x")
    rows = by_key(listed(monkeypatch, away, gate_of(config(away), caught=200))[0])
    assert rows["designated"]["state"] == "unmet" and rows["reentry_defects"]["remaining"] == 97


def test_a_changed_normal_label_is_named(monkeypatch):
    rows = by_key(listed(monkeypatch, {"activeModelId": "m"}, {"reason": "normal_label_changed"})[0])
    assert rows["normal_label"]["state"] == "unmet"
    assert rows["normal_label"]["reason"] == "normal_label_changed"
    required = by_key(listed(monkeypatch, {"normalLabelRequired": True}, {"reason": "normal_label_changed"})[0])
    assert required["normal_label"]["reason"] == "normal_label_required"


# ---------------------------------------------------------------- pace

def test_pace_extends_the_recent_rate_with_its_range():
    out = progress.pace(14, 14, 70, True, False)
    assert (out["status"], out["days"]) == ("estimate", 70)
    assert out["daysLow"] < 70 < out["daysHigh"]
    late = progress.pace(5, 14, 97, True, False)
    assert late["status"] == "estimate" and late["daysHigh"] is None  # past a year: no date is claimed


@pytest.mark.parametrize("args,status", [
    ((4, 14, 70, True, False), "not_enough"), ((50, 2.9, 70, True, False), "not_enough"),
    ((0, 0, 97, True, False), "not_enough"), ((50, 14, 70, False, False), "other_conditions"),
    ((50, 14, 70, True, True), "waiting"), ((50, 14, 0, False, False), "met")])
def test_pace_refuses_without_a_basis(args, status):
    out = progress.pace(*args)
    assert out["status"] == status and "days" not in out


def record(db, cfg, ident, *, days, verdict="NG", group=None, passed=False, excluded=False, received=None, **extra):
    at = (NOW - timedelta(days=days)).isoformat()
    a = dict(evidence.assign(db, cfg, ident, group, "run", None, excluded, passed, photo_score=.9),
             assignedAt=(NOW - timedelta(days=days)).timestamp())
    if received is not None:
        a.update(receivedAt=received, assignedAt=received)
    number, = db.execute("select count(*)+1 from mes.decisions").fetchone()
    said = dict(pid=number, revision=1, event="decision", decision=verdict, previous=None, actor="inspector", at=at)
    ledger.save(db, dict(decisionId=ident, time=at, modelId="m", reasons=[], photoHash=ident, runId="run", rowId=number,
                         humanVerdict=verdict, overrideHistory=[said] if verdict else [],
                         fieldAssignment=a, **extra))


def test_confirmed_parts_counts_parts_in_the_window_and_nothing_else(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        record(db, cfg, "old", days=30, group="part-old")
        for i in range(3):
            record(db, cfg, f"new{i}", days=2, group=f"part-{i}")
        record(db, cfg, "second-photo", days=1, group="part-0")  # the same part again
        record(db, cfg, "good", days=1, verdict="OK", group="part-good")
        record(db, cfg, "miss", days=1, group="part-miss", passed=True)
        record(db, cfg, "miss-view", days=1, group="part-miss")  # another view of a missed part is not a catch
        record(db, cfg, "training", days=1, group="part-train", excluded=True)
        record(db, cfg, "waiting", days=1, verdict=None, group="part-wait")
        record(db, cfg, "carried", days=1, group="part-carried", decisionSourceRun="other")
        record(db, cfg, "drift", days=1, group="part-drift", driftReviewHeld=True)
        since = (NOW - timedelta(days=14)).timestamp()
        parts, first = progress.confirmed_parts(db, cfg["key"], since)
        assert progress.confirmed_parts(db, "other key", since) == (0, None)
    assert parts == 3 and first == (NOW - timedelta(days=30)).timestamp()


# ---------------------------------------------------------------- after automatic pass opens

def rows_of(good_ok=90, good_review=6, defect_ng=9, defect_review=1, defect_ok=0):
    kinds = ((good_ok, "OK", False), (good_review, "REVIEW", False), (defect_ng, "NG", True),
             (defect_review, "REVIEW", True), (defect_ok, "OK", True))
    return [dict(verdict="REVIEW", verdictAtThreshold=v, defective=d, split="test") for n, v, d in kinds for _ in range(n)]


def opened(rows, *, known=True, reject_held=False, percent=5, facts=MET, basis=None, project=PROJECT, applied=None):
    items = [progress.fact("training_basis", basis, blocked=True),
             progress.count("stored_missed", 0, facts["missed"], "photo", limit=True)]
    return progress.opened(project, applied or {}, rows, known, reject_held, percent, items)


def test_the_load_after_opening_keeps_review_and_adds_the_sample():
    load, why = opened(rows_of())
    assert why is None and (load["photos"], load["passed"], load["rejected"], load["review"]) == (106, 90, 9, 7)
    assert load["sample"] == round(99 * .05, 1) and load["personShare"] == pytest.approx((7 + 99 * .05) / 106)
    assert load["personShareLow"] < load["personShare"] < load["personShareHigh"]
    # A stopped automatic reject stays stopped: those photos still go to people.
    assert opened(rows_of(), reject_held=True)[0]["review"] == 16


@pytest.mark.parametrize("kwargs,why", [
    (dict(rows=rows_of(defect_ok=1)), "evaluation_missed"),
    (dict(rows=rows_of(), facts=dict(MET, missed=1)), "evaluation_missed"),
    (dict(rows=rows_of(), basis="patch_model"), "cannot_open"),
    (dict(rows=rows_of(), known=False), "no_scores"), (dict(rows=[]), "no_scores"),
    (dict(rows=[*rows_of(), dict(verdictAtThreshold=None, defective=False)]), "no_scores"),
    (dict(rows=rows_of(good_ok=0, good_review=0)), "missing_good"),
    (dict(rows=rows_of(defect_ng=0, defect_review=0)), "missing_defect")])
def test_no_saving_is_shown_without_a_basis_or_next_to_a_miss(kwargs, why):
    assert opened(**kwargs) == (None, why)


def test_anomaly_scores_between_the_edges_still_go_to_people():
    applied = dict(reviewThreshold=.4, defectThreshold=.8)
    rows = [dict(score=s, defective=d, verdictAtThreshold=v, split="test")
            for s, d, v in ((.1, False, "OK"), (.5, False, "NG"), (.9, True, "NG"), (None, False, "NG"))]
    load, _ = opened(rows, project={"task": "anomaly"}, applied=applied)
    assert (load["passed"], load["rejected"], load["review"]) == (1, 1, 2)


@pytest.mark.usefixtures("opened_release")
def test_build_reports_nothing_to_estimate_once_open_and_nothing_for_sorting(monkeypatch):
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: MET)
    state = {"photoLabels": [], "activeModelId": "m", **WATCH_OFF}
    seen = dict(state=state, applied={}, gate=gate_of(config(state), caught=97), rows=rows_of(), known=True,
                rejectHeld=False, percent=5)
    out = progress.PassProgress(**progress.build(PROJECT, "m", seen, False))
    assert out.openedUnavailable == "already_open" and out.opened is None and out.pace is None
    assert all(row.state == "met" for row in out.conditions)
    assert progress.build(PROJECT, "m", dict(seen, applied={"mode": "sorting"}), True) is None
    assert json.loads(out.model_dump_json())["fieldBase"] == 97



def test_an_unreadable_sample_is_not_a_confirmed_part(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        record(db, cfg, "broken", days=5, group="broken")
        record(db, cfg, "whole", days=1, group="whole")
        db.execute("update mes.decisions set body=json_set(body,'$.fieldAssignment.config','damaged') where id='broken'")
        expected = (1, (NOW - timedelta(days=1)).timestamp())
        assert progress.confirmed_parts(db, cfg["key"], 0) == expected
        assert progress._confirmed_from_records(db, cfg["key"], 0) == expected


def test_kept_progress_matches_the_records_after_each_decision(tmp_path):
    from backend.api.v2 import field_tally
    from backend.tests.test_field_tally_2026_12_24 import decided, waiting

    cfg = config()
    key = cfg["key"]
    recent = NOW.isoformat()
    before = (NOW - timedelta(microseconds=1)).isoformat()
    since = NOW.timestamp()

    def defect(number, at=recent, **assigned):
        item = waiting(cfg, number)
        item["fieldAssignment"].update(assignedAt=number, **assigned)
        return decided(item, "NG", at)

    with ledger.connection(tmp_path) as db:
        def check(item, parts):
            ledger.save(db, item)
            for start in (0, since, since + .5):
                expected = progress._confirmed_from_records(db, key, start)
                # Exercise the kept query itself, so a silent fallback cannot pass this test.
                kept = field_tally.confirmed_parts(db, key, start)
                assert kept == expected
                assert progress.confirmed_parts(db, key, start, received=0) == expected
            assert progress.confirmed_parts(db, key, since, received=0) == (parts, 1)

        check(defect(1, before), 0)
        check(defect(2, bundle="unit-1"), 0)   # an earlier photo sets the time of the part
        check(defect(3), 1)
        check(defect(4, linkedBundles=["unit-3"]), 1)
        miss = defect(5, linkedBundles=["unit-4"], wouldPass=True, stream="unsampled")
        check(miss, 0)
        # Withdrawing the miss alone cannot make an unsampled view count for a catch.
        withdrawn = decided(miss, None, recent)
        check(withdrawn, 0)
        check(dict(withdrawn, fieldAssignment=dict(withdrawn["fieldAssignment"], stream="rejected")), 1)
        check(defect(5, linkedBundles=["unit-4"]), 1)
        for blocked in (dict(excluded=True), dict(filesUnproven=True), dict(stream="unsampled")):
            other = defect(5, linkedBundles=["unit-4"], **blocked)
            check(decided(other, "OK", recent), 0)
            check(defect(5, linkedBundles=["unit-4"]), 1)
        reject = defect(6, stream="rejected")
        check(reject, 2)
        check(decided(reject, None, recent), 1)
        second = defect(7, before, stream="audit")
        db.execute("insert into mes.field_checks values(?,?,null)", (second["decisionId"], key))
        check(second, 1)
        db.execute("update mes.field_checks set agreed_at=?", (recent,))
        check(second, 2)
        check(defect(8, filesUnproven=True), 2)
        check(defect(9, excluded=True), 2)
        link = defect(10, linkedBundles=["unit-3", "unit-7"])
        check(link, 1)
        # Even with an unreadable assignment the gate keeps these links and bars the unit.
        check(dict(link, fieldAssignment=dict(link["fieldAssignment"], config={})), 0)
        assert evidence._recount(db, key, None)["caught"] == 1  # only the old unit
        check(link, 1)
        change = defect(11, "not a date")
        check(change, 1)
        elsewhere = NOW.astimezone(timezone(timedelta(hours=9))).isoformat()
        check(decided(change, "NG", elsewhere), 1)   # a history with an entry nobody can date supplies nothing favourable
        change = defect(11, elsewhere)
        check(change, 2)
        check(decided(change, "OK", recent), 1)
        field_tally.drop(db, key)
        assert progress.confirmed_parts(db, key, since, received=0) == (1, 1)
        db.execute("drop table mes.field_tally_rows")
        assert progress.confirmed_parts(db, key, since, received=0) == (1, 1)


def test_kept_pace_uses_only_the_gate_sample_after_reentry(tmp_path):
    from backend.api.v2 import field_tally
    from backend.tests.test_field_tally_2026_12_24 import decided, waiting

    cfg = dict(config(), reentryAt=3)
    key = cfg["key"]
    with ledger.connection(tmp_path) as db:
        for n, expected in enumerate([0, 0, 1, 1, 1, 1, 1], 1):
            item = waiting(cfg, n)
            assignment = item["fieldAssignment"]
            assignment.update(assignedAt=n, receivedAt=n)
            if n == 4:
                assignment["linkedBundles"] = ["unit-1"]
            if n == 5:
                assignment["excluded"] = True
                assignment["linkedBundles"] = ["unit-4"]
            if n != 6:
                item = decided(item, "NG", NOW.isoformat())
            ledger.save(db, item)
            rows = list(evidence.assignments(db, key))
            assert evidence.summarize_reentry(rows, 3)["caught"] == expected
            assert field_tally.confirmed_parts(db, key, 3, 3) == (expected, 1)
            assert progress._confirmed_from_records(db, key, 3, 3) == (expected, 1)
