"""Tests that kill deliberate single faults the existing suite let through.

Each test names the fault it guards against. All of them pass on the current code; each one fails when the
named comparison, guard or default is broken. See docs/rebuild/crosscheck-mutation-2026-12-17.md.
"""
import itertools
import json

import pytest

from backend.api.v2 import anomaly, classification_gate, sequential_gate, verdict
from backend.api.v2 import decision_records as ledger
from backend.api.v2 import field_evidence as evidence
from backend.tests.drift_seed import WATCH_OFF
from backend.tests.evaluation_record import measured_files
from backend.tests.test_api_v2 import server  # noqa: F401  (fixture)
from backend.tests.test_team_server import team  # noqa: F401  (fixture)
from backend.tests.whole_records import drawn

# The stops of a model's own pass and the pass path of the line are the subject; the product releases neither yet.
pytestmark = pytest.mark.usefixtures("line_passes", "opened_release")


def test_detection_box_exactly_at_the_review_floor_goes_to_review():
    # Fault: `confidence >= floor` weakened to `>`; a box scored exactly at the floor then passed as OK.
    # The floor values are chosen so the subtraction is exact in binary floating point.
    assert verdict.detection_verdict([{"confidence": .3}], .5) == "REVIEW"
    assert verdict.detection_verdict([{"confidence": .3}], .45) == "REVIEW"
    assert verdict.detection_verdict([{"confidence": .2999}], .5) == "OK"
    # The stored evidence agrees: a defect scored at the floor is reviewed, not missed.
    assert verdict.detection_pass_evidence([.3], .5)["falsePasses"] == 0
    assert verdict.detection_pass_evidence([.2999], .5)["falsePasses"] == 1


def test_a_false_pass_scored_exactly_at_the_default_cutoff_raises_the_cutoff():
    # Fault: `score >= default` weakened to `>`; a defect the model called normal at exactly 0.6 was not seen as
    # a false pass, the cutoff stayed at 0.6 and that defect passed.
    rows = [["ok", "ok", .7 + i / 100] for i in range(10)] + [["ng", "ok", .6]]
    policy = verdict.validation_policy(rows, {"ok"}, None)
    assert policy["selectedThreshold"] == .6001
    assert policy["reason"] == "reduce_validation_misses"
    assert policy["counts"]["missed"] == 0 and policy["counts"]["reviewDefect"] == 1
    assert verdict.verdict("ok", .6, {"ok"}, policy["effectiveThreshold"]) == "REVIEW"


def test_anomaly_report_verdict_at_the_threshold_matches_the_inspection_rule():
    # Fault: `score >= threshold` weakened to `>`; the validation counts and the report's verdict at the threshold
    # then called a score exactly at the threshold a pass while inspection rejects it.
    assert anomaly.verdict(.5, .5) == "NG"
    assert anomaly.score_decision(.5, .5, .5, suspended=False) == "NG"
    assert anomaly.verdict(.4999, .5) == "OK"
    counts = anomaly.counts([dict(label="defect", score=.5), dict(label="good", score=.5)], .5)
    assert counts["missedDefects"] == 0 and counts["flaggedGood"] == 1


def test_an_out_of_range_anomaly_score_is_never_a_pass():
    # Fault: valid_score keeps only the type check; a negative or -inf score from a broken model then fell below
    # the pass cutoff and passed (NaN happened to stay in review only because every comparison with it is false).
    for score in (-.01, float("-inf"), 1.01, float("inf"), float("nan")):
        assert anomaly.valid_score(score) is False
        assert anomaly.score_decision(score, .3, .7, suspended=False) == "REVIEW"
        assert anomaly.verdict(score, .5) == "REVIEW"


def test_a_defect_group_with_a_failed_prediction_is_not_counted_as_caught():
    # Fault: the failed groups were not removed; a part whose second photo could not be scored counted as a caught
    # defect, and the 59th such group opened automatic pass on 58 parts of real evidence.
    meta = {"passGate": {"normalClass": "ok", "cutoff": .5}, "classes": ["ok", "ng"]}
    rows, groups = [], []
    for i in range(58):
        rows.append(("ng", "ng", .9))
        groups.append(f"part-{i}")
    rows += [("ng", "ng", .9), ("ng", None, None)]
    groups += ["part-partial", "part-partial"]
    result = classification_gate.policy(rows, {"ok"}, meta, groups, {"photoLabels": []}, "model-a")
    assert result["independentDefects"] == 58
    assert result["reason"] == "miss_bound_exceeded" and result["reviewAllNormal"] is True


def _binary_gate(normal, rows, groups):
    meta = {"passGate": {"normalClass": "ok", "cutoff": .5}, "classes": ["ok", "ok-b", "ng"]}
    return classification_gate.policy(rows, normal, meta, groups, {"photoLabels": []}, "model-a")


def test_no_independent_defect_group_keeps_automatic_pass_closed():
    # Fault: `bound is None` read as "no evidence against"; with only good photos the bound is undefined and
    # automatic pass opened without a single independent defect.
    result = _binary_gate({"ok"}, [("ok", "ok", .9)] * 30, [f"good-{i}" for i in range(30)])
    assert result["independentDefects"] == 0 and result["missRateUpper95"] is None
    assert result["reason"] == "miss_bound_exceeded" and result["reviewAllNormal"] is True


def test_a_second_normal_class_withholds_the_binary_training_cutoff():
    # Fault: the role check dropped `len(normal) == 1`; a cutoff trained for one normal class kept opening
    # automatic pass after a second class was also called normal.
    rows = [("ng", "ng", .9)] * 60
    groups = [f"part-{i}" for i in range(60)]
    assert _binary_gate({"ok"}, rows, groups)["reason"] is None
    result = _binary_gate({"ok", "ok-b"}, rows, groups)
    assert result["reason"] == "normal_label_changed" and result["reviewAllNormal"] is True
    assert result["selectedThreshold"] == 1.


def test_sequential_extra_defects_needed_reach_the_target_exactly():
    # Fault: needed() subtracted all defects instead of the caught ones; after a miss the screen asked for fewer
    # zero-miss defects than the bound requires. The zero-miss anchor also pins the 95% evidence level.
    target = .05
    assert sequential_gate.needed(0, 0, target) == 97
    assert sequential_gate.upper95(0, 97) <= target < sequential_gate.upper95(0, 96)
    for misses, defects in ((1, 10), (2, 40), (3, 150)):
        extra = sequential_gate.needed(misses, defects, target)
        assert extra > 0
        assert sequential_gate.upper95(misses, defects + extra) <= target
        assert sequential_gate.upper95(misses, defects + extra - 1) > target


def _field_config(state, model="m"):
    facts = dict(independentDefects=12, independentMisses=0, missRateUpper95=None, threshold=.8,
                 reason="miss_bound_exceeded")
    return evidence.configuration(model, facts, dict(state, fieldAuditPercent=100))


def test_field_evidence_of_a_model_that_is_no_longer_designated_never_authorizes_a_pass():
    # Fault: the designation mismatch was ignored; a recipe frozen for model m kept its verified field evidence
    # after another model was designated, so photos inspected with m could still pass automatically.
    designated = _field_config(dict(activeModelId="m"))
    enough = dict(evidence.empty(), caught=97)
    assert evidence.permission(evidence.current_controls(designated, dict(activeModelId="m", **WATCH_OFF),
                                                         enforce_designation=True, stream="run"), enough)["verified"]
    moved = evidence.current_controls(designated, dict(activeModelId="other"), enforce_designation=True, stream="run")
    gate = evidence.permission(moved, enough)
    assert gate["reason"] == "model_not_designated"
    assert gate["reviewAllNormal"] and not gate["verified"] and not gate["autoOkOverride"]


def test_no_signed_override_authorizes_anything_whatever_its_reason_or_evidence():
    # Fault (original): the signature comparison was dropped; any enabled override (another model, cutoff or evidence
    # count) released automatic pass. Policy since: no override or manager exception opens a held row of any reason,
    # so an exactly matching one does not either, and a frozen run recipe that still carries one gains nothing.
    cfg = _field_config(dict(activeModelId="m"))
    signed = dict(enabled=True, modelId="m", threshold=cfg["cutoff"], reason="miss_bound_exceeded",
                  independentDefects=0, independentMisses=0, missRateTarget=cfg["target"])
    gate = evidence.permission(dict(cfg, override=signed), evidence.empty())
    assert gate["autoOkOverride"] is None and gate["reviewAllNormal"] and gate["reason"] == "miss_bound_exceeded"
    for reason in ("scratch_initialization", "no_independent_defect_check", "independent_defect_missed"):
        facts = dict(independentDefects=12, independentMisses=0, missRateUpper95=None, threshold=.8, reason=reason,
                     onlyGoodCalibration=reason == "no_independent_defect_check")
        held = evidence.configuration("m", facts, dict(activeModelId="m", fieldAuditPercent=100))
        matching = dict(signed, reason=reason, independentDefects=0)
        for change in (dict(), dict(modelId="other"), dict(threshold=held["cutoff"] - .1), dict(missRateTarget=.2)):
            gate = evidence.permission(dict(held, override=dict(matching, **change), managerException=matching),
                                       evidence.empty())
            assert gate["autoOkOverride"] is None and gate["reviewAllNormal"], (reason, change)


def test_a_miss_outside_the_audit_sample_cannot_be_outgrown_by_later_catches():
    # Fault: `not auditMissed` dropped from the stop rule; a pass miss found outside the random sample has no
    # denominator, yet enough later catches cleared the stop and automatic pass resumed.
    now = 1_000_000.
    outside = dict(observedPassMiss=True, missed=1, caught=500, auditMissed=False)
    assert evidence.stop_reason([outside], .05, now) == "unmeasured_pass_miss"
    assert evidence.stop_reason([dict(outside, auditMissed=True)], .05, now) is None
    assert evidence.stop_reason([dict(outside, auditMissed=True, caught=10)], .05, now) == "confirmed_pass_miss"


OPEN_GATE = dict(reviewAllNormal=False, verified=True, reason=None, autoOkOverride=None, reentryEvidence=None)


def test_a_photo_received_before_redesignation_is_held_even_when_the_new_period_is_open(tmp_path, monkeypatch):
    # Fault: the arrival check against reentryAt was dropped; a photo already in flight at redesignation was drawn
    # into the new period's stream and, with automatic pass open, passed without a person.
    monkeypatch.setattr(evidence, "permission", lambda config, field, **_: dict(OPEN_GATE))
    cfg = dict(_field_config(dict(activeModelId="m")), percent=0, reentryAt=1_000.)
    with ledger.connection(tmp_path) as db:
        late = evidence.assign(db, cfg, "a" * 64, "part-1", "run", None, False, True, received_at=999.)
        fresh = evidence.assign(db, cfg, "b" * 64, "part-2", "run", None, False, True, received_at=1_001.)
    assert late["stream"] == "held" and late["automaticPass"] is False
    assert evidence.route("OK", late)["verdict"] == "REVIEW"
    assert fresh["stream"] == "unsampled" and fresh["automaticPass"] is True


def test_photos_scored_by_a_model_that_is_not_designated_never_count_as_its_field_evidence(tmp_path):
    # Fault: `excluded |= designationMismatch` was dropped; reviews of photos a non-designated model scored were
    # counted as that model's independent field evidence.
    cfg = _field_config(dict(activeModelId="m"))
    moved = evidence.current_controls(cfg, dict(activeModelId="other"), enforce_designation=True, stream="run")
    with ledger.connection(tmp_path) as db:
        assert evidence.assign(db, moved, "c" * 64, "part-3", "run", None, False, True)["excluded"] is True
        assert evidence.assign(db, cfg, "d" * 64, "part-4", "run", None, False, True)["excluded"] is False


def test_truncated_or_unknown_class_results_are_not_valid_field_scores():
    # Faults: the truncation check and the known-class check were dropped from score_valid; a detection list cut
    # off at the box limit, or a class the model does not have, then entered the field sample as a scored photo.
    detection = {"task": "detection"}
    assert evidence.score_valid({"boxes": [{"confidence": .9}]}, detection)
    assert not evidence.score_valid({"boxes": [{"confidence": .9}], "truncated": True}, detection)
    classification = {"task": "classification", "classes": ["ok", "ng"]}
    assert evidence.score_valid({"prediction": "ok", "confidence": .9}, classification)
    assert not evidence.score_valid({"prediction": "renamed", "confidence": .9}, classification)


def test_a_stored_manager_exception_is_not_even_read_into_the_controls():
    # Fault (original): the `enabled` check was dropped from current_controls; an exception the manager had switched
    # off kept authorizing automatic pass. Policy since: no stored release is read at all, enabled or not.
    release = dict(modelId="m", enabled=True, reason="서면 예외 확인", ruleRevision=0)
    for stored in (release, dict(release, enabled=False)):
        state = dict(activeModelId="m", autoPassException=stored, autoOkOverride=stored)
        controls = evidence.current_controls(_field_config(state), state, stream="run")
        assert "managerException" not in controls and not controls.get("override")
        gate = evidence.permission(controls, evidence.empty())
        assert gate["autoOkOverride"] is None and gate["reviewAllNormal"] and gate["reason"] == "miss_bound_exceeded"


def _evidence_row(stream, verdict=None, *, photo, would_pass=False, automatic=False):
    assignment = dict(bundle="unit-7", group="part-7", stream=stream, key='["m"]', config=dict(modelId="m"), excluded=False,
                      wouldPass=would_pass, automaticPass=automatic, approximate=False, photoScore=.9, assignedAt=0)
    return dict(fieldAssignment=assignment, photoHash=photo, rowId=1, humanVerdict=verdict, overrideHistory=[dict(
        pid=1, event="decision", revision=1, previous=None, decision=verdict, actor="first", at="2026-12-17T00:00:00Z")] if verdict else [])


def test_a_part_that_also_passed_unsampled_is_not_counted_as_a_caught_defect():
    # Fault: the "unsampled" exclusion was dropped; a part confirmed defective in the held stream counted as a
    # catch although another photo of the same part had already passed without a person.
    held = _evidence_row("held", "NG", photo="p1")
    assert evidence.summarize([held])["caught"] == 1
    passed = _evidence_row("unsampled", photo="p2", would_pass=True, automatic=True)
    totals = evidence.summarize([held, passed])
    assert totals["caught"] == 0


def test_pass_criterion_never_reads_a_stored_exception_or_override():
    # Faults (original): the written-reason check and the override's model check were dropped from pass_criterion; a
    # blank exception, or an override recorded for another model, opened automatic pass for the operating model.
    # Policy since: no stored release is read, so a well-formed one opens nothing either. Only the stored evaluation does.
    from backend.api.v2 import designation

    exception = dict(modelId="m", enabled=True, reason="서면 예외 확인", ruleRevision=0)
    override = dict(modelId="m", enabled=True, writtenReason="서면 예외 확인", ruleRevision=0)
    for state in (dict(photoLabels=[], activeModelId="m", autoPassException=exception), dict(photoLabels=[], activeModelId="m", autoOkOverride=override),
                  dict(photoLabels=[], activeModelId="m", autoPassException=dict(exception, reason="")),
                  dict(photoLabels=[], activeModelId="m", autoOkOverride=dict(override, modelId="other")),
                  dict(photoLabels=[], activeModelId="m", legacyUnverifiedPass="m", goodOnlyStartingMode="pass_while_unverified")):
        criterion = designation.pass_criterion(state, "m", None)
        assert criterion["rule"] == "held" and criterion["exceptionEnabled"] is False, state
    stored = dict(split="test", defects=30, missed=0)
    assert designation.pass_criterion(dict(photoLabels=[], activeModelId="m", **WATCH_OFF), "m", stored)["rule"] == "stored_evaluation"
    assert designation.pass_criterion(dict(photoLabels=[], activeModelId="m", **WATCH_OFF), "m", dict(stored, missed=1))["rule"] == "held"


def _anomaly_rows(split, defects, *, unscored=0):
    rows = [dict(photoId=f"{split}-g{i}", split=split, label="good", score=.1, verdictAtThreshold="OK")
            for i in range(10)]
    rows += [dict(photoId=f"{split}-d{i}", split=split, label="defect", score=.9, verdictAtThreshold="NG")
             for i in range(defects)]
    rows += [dict(photoId=f"{split}-u{i}", split=split, label="defect", score=None, verdictAtThreshold=None)
             for i in range(unscored)]
    return rows


def test_an_unscored_anomaly_defect_makes_the_stored_evaluation_unknown():
    # Fault: the unscored-defect guard was dropped; a defect photo the model never scored vanished from the
    # count, leaving a zero-miss evaluation that could satisfy the automatic-pass minimum.
    from backend.api.v2 import designation

    project = {"task": "anomaly"}
    complete = designation.summarize(project, {}, {"photos": _anomaly_rows("val", 60)})
    assert complete["defects"] == 60 and complete["missed"] == 0
    assert designation.summarize(project, {}, {"photos": _anomaly_rows("val", 60, unscored=1)}) is None


def test_an_unmeasured_held_out_defect_keeps_the_stored_evaluation_unknown(tmp_path, monkeypatch):
    # Fault: the "known but unmeasured test defect" guard was dropped; the validation cohort alone then stood in
    # as zero-miss stored evidence although a held-out defect was never scored.
    from backend.api.v2 import designation, store, training_options
    from backend.engine import checkpoint_paths

    saved = {"photos": _anomaly_rows("val", 60)}
    monkeypatch.setattr(checkpoint_paths, "trusted_job_dir", lambda *a, **k: tmp_path)
    entry = measured_files(tmp_path / "m")
    monkeypatch.setattr(store, "job_entry", lambda project, model_id: entry)
    monkeypatch.setattr(training_options, "_saved_results", lambda project, folder, entry: saved)
    project = {"task": "anomaly", "models_dir": str(tmp_path)}
    assert designation.stored_pass_facts(project, {"photos": {}}, "m")["defects"] == 60
    saved["photos"] = saved["photos"] + _anomaly_rows("test", 0, unscored=1)
    assert designation.stored_pass_facts(project, {"photos": {}}, "m") is None


def test_the_operating_evidence_view_reports_a_held_pass_criterion_as_held():
    # Fault: describe_field_policy dropped the pass-criterion hold; the result and operation screens then showed
    # automatic pass open (allowAutomaticPass) while inspection was holding every pass for the stored minimum.
    from backend.api.v2 import designation

    open_field = dict(reason=None, reviewAllNormal=False, autoOkOverride=None, verified=True,
                      additionalZeroMissDefectsNeeded=0)
    shown = designation.describe_field_policy(open_field, {"rule": "held"})
    assert shown["reason"] == "stored_evaluation_required"
    assert shown["reviewAllNormal"] is True and shown["verified"] is False
    kept = designation.describe_field_policy(open_field, {"rule": "stored_evaluation"})
    assert kept["reason"] is None and kept["reviewAllNormal"] is False and kept["verified"] is True

def test_designation_refuses_when_the_operating_model_changes_during_its_preview(server, monkeypatch):  # noqa: F811
    # Fault: the write no longer compared the operating model with the one the preview was computed for; a
    # designation decided against model A overwrote a change another manager made while the preview ran.
    from backend.api.v2 import designation, store
    from backend.tests.test_operating_model import _designate, _project, _train_pair

    app, api, pid, first, second = _train_pair(server)
    assert _designate(api, pid, first, expected=None).status_code == 200
    original = designation._preview

    def withdrawn_meanwhile(*args):
        result = original(*args)
        with store.transaction(_project(app, pid)) as state:
            state["activeModelId"] = None
        return result

    monkeypatch.setattr(designation, "_preview", withdrawn_meanwhile)
    refused = _designate(api, pid, second)
    assert refused.status_code == 409 and refused.json()["code"] == "designation_changed"
    assert api.get(f"/api/v2/projects/{pid}").json()["activeModelId"] is None


@pytest.mark.parametrize("setting,code", [("normal", "designation_changed"), ("region", "region_changed")])
def test_designation_refuses_when_a_setting_changes_between_two_readings_of_its_preview(  # noqa: F811
        server, monkeypatch, setting, code):
    # The first reading of a model evaluates it, so the preview is read twice. The second reading took over whatever
    # another manager had set in between, and the comparison under the lock then found nothing changed.
    from backend.api.v2 import designation, store
    from backend.tests.test_operating_model import _designate, _project, _train_pair

    app, api, pid, first, second = _train_pair(server)
    assert _designate(api, pid, first, expected=None).status_code == 200
    original, readings = designation._preview, []

    def changed_after_the_first_reading(*args):
        result = original(*args)
        readings.append(1)
        if len(readings) == 1 and setting == "normal":
            with store.transaction(_project(app, pid)) as state:
                store.set_normal_label(state, "원형")
        elif len(readings) == 1:
            api.put(f"/api/v2/projects/{pid}/inspection-region", json=dict(expectedRevision=0, exclude=[
                dict(kind="rect", points=[[0.75, 0.75], [1, 1]], handling="review")])).raise_for_status()
        return result

    monkeypatch.setattr(designation, "_preview", changed_after_the_first_reading)
    refused = _designate(api, pid, second)
    assert refused.status_code == 409 and refused.json()["code"] == code
    assert len(readings) == 2
    assert api.get(f"/api/v2/projects/{pid}").json()["activeModelId"] == first


def test_a_pass_during_the_reentry_period_is_held_even_without_a_field_policy(server, monkeypatch, tmp_path):  # noqa: F811
    # Fault: the inspection's last hold for "field rule or re-entry, but no field assignment" was dropped; after a
    # redesignation a model without a field policy passed photos automatically during its re-entry period.
    from backend.api.v2 import designation
    from backend.tests.test_hold_reasons_across_paths import _inspect, _prepare

    app, api, pid, project = _prepare(server, monkeypatch, tmp_path, False, False)
    (tmp_path / "open").mkdir()
    (tmp_path / "reentry").mkdir()
    assert _inspect(app, api, pid, project, "upload", tmp_path / "open", monkeypatch) == ("합격", None)
    monkeypatch.setattr(designation, "reentry_at", lambda *_: 1.)
    verdict, reason = _inspect(app, api, pid, project, "upload", tmp_path / "reentry", monkeypatch)
    assert verdict == "재검" and reason == evidence.REENTRY_REASON


def test_an_override_revoked_while_a_run_is_scoring_holds_the_pass(server, monkeypatch, tmp_path):  # noqa: F811
    # Fault: the in-run comparison with the saved override was dropped; a photo scored after a manager revoked the
    # override the run started with still passed on that override.
    from backend.api.v2 import inspection, store
    from backend.tests.test_hold_reasons_across_paths import _inspect, _prepare

    app, api, pid, project = _prepare(server, monkeypatch, tmp_path, False, False)
    granted = dict(modelId="job_hold_reasons", enabled=True, writtenReason="서면 예외 확인", ruleRevision=0)
    with store.transaction(project) as state:
        state["autoOkOverride"] = granted

    def revoke_then_pass(*_, policy_state=None, **__):
        # Only this project's scoring call revokes: background timing work left by an earlier test that trained
        # models can call the same patched function with its own project's state.
        if (policy_state or {}).get("autoOkOverride") == granted:
            with store.transaction(project) as state:
                state["autoOkOverride"] = dict(granted, enabled=False)
        return dict(verdict="OK", boxes=[])

    monkeypatch.setattr(inspection.routes, "_predict", revoke_then_pass)
    verdict, reason = _inspect(app, api, pid, project, "upload", tmp_path, monkeypatch)
    assert verdict == "재검" and reason == "automatic_pass_override_revoked"


def test_a_failed_photo_is_never_emitted_with_an_old_pass_decision():
    # Fault: the read projection kept a stored accept on a photo that could not be processed; older ledgers that
    # recorded such an accept then showed the part as passed.
    import json

    from backend.api.v2 import inspection

    row = dict(id=1, name="part.png", decision="OK", reviewer="검사자", reviewedAt="2026-12-17T00:00:00+00:00",
               result=json.dumps(dict(verdict="OK", processingError="processing_failed")))
    item = inspection.values(row)
    assert item["verdict"] == "REVIEW"
    assert item["decision"] is None and item["reviewer"] is None and item["reviewedAt"] is None
    rejected = inspection.values(dict(row, decision="NG"))
    assert rejected["decision"] == "NG"


def test_a_trial_run_never_passes_a_photo(server, monkeypatch, tmp_path):  # noqa: F811
    # Fault: the trial-run hold was dropped; a trial inspection with a model that is not designated passed photos
    # automatically, because the designation and pass-criterion holds both skip trial runs on purpose.
    import time

    from pathlib import Path

    from backend.api.v2 import inspection, store
    from backend.tests.test_api_v2 import png
    from backend.tests.test_hold_reasons_across_paths import _prepare

    app, api, pid, project = _prepare(server, monkeypatch, tmp_path, False, False)
    other = "job_trial_candidate"
    (Path(project["models_dir"]) / other).mkdir(parents=True)
    with store.transaction(project) as state:
        store.add_job(state, other, "training", last_state="done")
    base = f"/api/v2/projects/{pid}"
    response = api.post(base + f"/models/{other}/inspections/upload", files={"files": ("part.png", png())})
    response.raise_for_status()
    assert response.json()["trial"] is True
    run = base + "/inspections/" + response.json()["id"]
    deadline = time.monotonic() + 15
    while not (rows := api.get(run + "/photos").json()["items"]):
        assert time.monotonic() < deadline, api.get(run).json()
        time.sleep(.05)
    assert inspection.LABEL[rows[0]["verdict"]] == "재검" and rows[0]["reason"] == "trial_run"


def test_redesignating_the_same_model_during_a_run_counts_as_a_designation_change():
    # Fault: crossed_designation compared only the model id; after A -> B -> A a run admitted under the first
    # designation of A kept its admission and skipped the holds of the new designation.
    from backend.api.v2 import designation, inspection

    history = [dict(modelId="A", at="2026-12-17T01:00:00"), dict(modelId="B", at="2026-12-17T02:00:00"),
               dict(modelId="A", at="2026-12-17T03:00:00")]
    state = {"activeModelId": "A", designation.HISTORY: history}
    assert inspection.crossed_designation(state, dict(modelId="A", designationRevision=1)) is True
    assert inspection.crossed_designation(state, dict(modelId="A", designationRevision=3)) is False


def test_region_decisions_from_a_trial_run_are_not_carried_into_an_operating_inspection():
    # Fault: region decisions were carried even when the evidence was not usable (trial versus operating run);
    # a region a person dismissed during a trial then stayed dismissed in the operating inspection.
    from backend.api.v2 import inspection_evidence

    prior = dict(trial=True, fingerprint="same", needsReview=False, sourceRun=None,
                 regions=[dict(evidenceHash="h1", decision="dismiss")])
    current = dict(trial=False, fingerprint="same", regions=[dict(evidenceHash="h1", decision=None)])
    inspection_evidence.inherit(current, (prior, None), "trial-run")
    assert current["regions"][0]["decision"] is None
    same_use = dict(current, trial=True, regions=[dict(evidenceHash="h1", decision=None)])
    inspection_evidence.inherit(same_use, (prior, None), "trial-run")
    assert same_use["regions"][0]["decision"] == "dismiss"


def test_a_run_admitted_under_another_inspection_region_is_held(monkeypatch):
    # Fault: run_held answered "not held" when the run's frozen region differed from the current one; once the
    # model was approved for the new region, photos of a run started under the old region passed automatically.
    from backend.api.v2 import inspection_region

    monkeypatch.setattr(inspection_region, "held", lambda *_: False)
    old = dict(revision=1, include=[dict(kind="rect", points=[[.1, .1], [.5, .5]])])
    new = dict(revision=2, include=[dict(kind="rect", points=[[.1, .1], [.9, .9]])])
    project = {"task": "detection"}
    recipe = {"modelId": "m", "policyState": {inspection_region.KEY: old}}
    assert inspection_region.run_held(project, recipe, {inspection_region.KEY: old}) is False
    assert inspection_region.run_held(project, recipe, {inspection_region.KEY: new}) is True


def test_a_symlinked_model_file_has_no_runtime_identity(tmp_path):
    # Fault: the symlink refusal was dropped from runtime_identity; a model folder whose weights are a link to a
    # file elsewhere then produced a carry identity, so a later swap of the target could reuse earlier decisions.
    from backend.api.v2 import inspection_evidence

    real = tmp_path / "real"
    real.mkdir()
    (real / "model.onnx").write_bytes(b"weights")
    assert inspection_evidence.runtime_identity(real) is not None
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / "model.onnx").symlink_to(real / "model.onnx")
    assert inspection_evidence.runtime_identity(linked) is None


def _region_rows(flags):
    return [dict(photoId="a", modelVerdict="OK", score=.9, prediction="good", missed=flags[0]),
            dict(photoId="b", modelVerdict="NG", score=.9, prediction="bad", missed=flags[1])]


def test_a_region_reevaluation_must_agree_with_the_frozen_answers_on_every_miss():
    # Faults: the per-photo miss flags and the miss total were no longer compared with the frozen answers; a
    # stored total of zero then released the region hold although the answers showed a passed defect.
    from types import SimpleNamespace

    from backend.api.v2 import inspection_region

    project = {"task": "classification"}
    item = dict(evaluated=2, originalTotal=2)
    answers = SimpleNamespace(defective={"a"}, task="classification", ids={"a", "b"}, good={"good"})

    def scored(missed, flags):
        metrics = dict(missed=missed, total=2, photos=_region_rows(flags))
        return inspection_region._scored(project, item, metrics, answers)

    assert scored(1, (True, False)) is True
    assert scored(0, (True, False)) is False      # total hides the miss the rows and answers show
    assert scored(1, (False, True)) is False      # the miss is flagged on the wrong photo


BASELINE = dict(brightness=100., sharpness=10., pixels=1000.)


_drift_ids = itertools.count(1)


def _drift_row(model, human, *, score=.9, brightness=100.):
    return dict(decisionId=f"d{next(_drift_ids)}", source="api", project="p", verdict={"OK": "합격", "NG": "불합격"}.get(
        model, "재검"), modelVerdict=model, humanVerdict=human, score=score,
        inputStats=dict(brightness=brightness, sharpness=10., pixels=1000.))


def test_drift_pass_to_fail_rate_counts_only_model_passes_and_keeps_unscored_misses():
    # Faults: the denominator took review photos too (diluting the rate of passed defects), and a passed defect
    # without a stored score was dropped from the numerator.
    from backend.api.v2 import drift

    rows = ([_drift_row("OK", "OK") for _ in range(10)] + [_drift_row("OK", "NG", score=None)]
            + [_drift_row("REVIEW", "OK") for _ in range(10)])
    summary = drift.summarize(rows, BASELINE, drift.Thresholds())
    assert summary["passReviewed"] == 11 and summary["passToFail"] == 1
    assert summary["passToFailRate"] == 1 / 11
    assert "passToFailRate" in [a["metric"] for a in summary["alerts"]]


def test_drift_alerts_just_above_the_limit_and_for_inputs_that_drift_downwards():
    # Faults: alerts fired only at 1.5 times the limit (a review rate of 25% against 20% stayed quiet), and an
    # input that got darker (a negative change) never alerted because the absolute value was dropped.
    from backend.api.v2 import drift

    rows = [_drift_row("OK", "OK") for _ in range(15)] + [_drift_row("REVIEW", "OK") for _ in range(5)]
    summary = drift.summarize(rows, BASELINE, drift.Thresholds())
    assert summary["reviewRate"] == .25
    assert [a["metric"] for a in summary["alerts"]] == ["reviewRate"]
    darker = [dict(r, inputStats=dict(r["inputStats"], brightness=50.)) for r in rows]
    metrics = [a["metric"] for a in drift.summarize(darker, BASELINE, drift.Thresholds())["alerts"]]
    assert "brightness" in metrics


def test_drift_day_without_reviewed_passes_is_unknown_and_limits_stay_within_range():
    # Faults: a day with no reviewed model passes was reported within thresholds although its pass-to-fail rate
    # is unknown, and a review-rate limit above 100% (which can never alert) was accepted.
    import pytest
    from pydantic import ValidationError

    from backend.api.v2 import drift

    rows = [_drift_row("NG", "NG") for _ in range(5)] + [_drift_row("REVIEW", "NG")]
    summary = drift.summarize(rows, BASELINE, drift.Thresholds(reviewRate=.5))
    assert summary["passToFailRate"] is None and summary["alerts"] == []
    assert summary["status"] == "unknown"
    with pytest.raises(ValidationError):
        drift.Thresholds(reviewRate=1.5)


def test_relaxing_the_criterion_is_refused_while_the_model_is_stopped(monkeypatch):
    # Fault: check_approval no longer asked field_evidence whether the model is stopped; an exception or a lower
    # minimum could then be approved during a confirmed-miss stop (the screen hides the controls, the API did not).
    import pytest

    from backend.api.v2 import inspection_region
    from backend.api.v2.errors import ApiV2Error

    monkeypatch.setattr(inspection_region, "pass_context", lambda *_: {})
    monkeypatch.setattr(evidence, "model_stop", lambda *_: None)
    inspection_region.check_approval({"task": "detection"}, "m", {}, 0)
    monkeypatch.setattr(evidence, "model_stop", lambda *_: "confirmed_pass_miss")
    with pytest.raises(ApiV2Error) as refused:
        inspection_region.check_approval({"task": "detection"}, "m", {}, 0)
    assert refused.value.status == 409 and refused.value.code == "limitation_changed"


def test_carry_evidence_needs_a_runtime_identity_and_covers_the_policy_state():
    # Faults: a fingerprint was made without a runtime identity (so decisions carried across unknown model files),
    # and the frozen policy state (cutoff, region, roles) was left out of it (so decisions carried across a change).
    from backend.api.v2 import inspection_evidence
    from backend.tests.test_api_v2 import png

    spec = dict(modelId="m", policyState={"review_threshold": .6}, policy={}, mode="classification",
                classes=["ok", "ng"])
    result = dict(verdict="OK", prediction="ok", confidence=.9)
    data = png()
    assert inspection_evidence.evidence(data, spec, result, None)["fingerprint"] is None
    first = inspection_evidence.evidence(data, spec, result, "runtime")["fingerprint"]
    stricter = dict(spec, policyState={"review_threshold": .8})
    assert first and inspection_evidence.evidence(data, stricter, result, "runtime")["fingerprint"] != first


def test_an_approval_given_under_an_earlier_pass_rule_no_longer_counts():
    # Fault: approval() ignored the pass-rule revision; an approval granted before the pass rule was changed kept
    # counting under the new rule. (A release is never returned at all: the revision rule is checked on another key.)
    from backend.api.v2 import designation, inspection_region

    granted = dict(modelId="m", enabled=True, reason="서면 예외 확인", ruleRevision=1)
    changed = {"photoLabels": [], "activeModelId": "m", "passRuleRevision": 2, "regionOk": granted, "autoPassException": granted}
    assert inspection_region.approval(changed, "regionOk") is None
    same = dict(changed, passRuleRevision=1)
    assert inspection_region.approval(same, "regionOk") == granted
    for state in (changed, same):
        assert inspection_region.approval(state, "autoPassException") is None
        assert designation.pass_criterion(state, "m", dict(split="test", defects=0, missed=0))["rule"] == "held"


def test_a_confirmed_defect_scored_exactly_at_the_pass_cutoff_raises_it():
    # Fault: calibration looked only for confirmed defects scored above the pass cut-off; a defect scored exactly
    # at the cut-off (still a pass candidate) left the cut-off where it was.
    from backend.api.v2 import calibration

    out = calibration.fit_pass([dict(truth="NG", normal=True, score=.6)], .6)
    assert out["changed"] is True and out["cutoff"] > .6
    assert calibration.fit_pass([dict(truth="NG", normal=True, score=.59)], .6)["changed"] is False


def test_a_photo_the_model_was_trained_or_evaluated_on_is_not_a_calibration_confirmation(tmp_path):
    # Fault: the confirmation filter no longer skipped photos marked as excluded from field evidence; photos the
    # model had already seen counted towards the cut-off fit and its minimum count.
    from backend.api.v2 import calibration

    with ledger.connection(tmp_path) as db:
        for name in ("field", "training"):
            ledger.save(db, dict(decisionId=name, modelId="model", time="2026-01-01T00:01:00Z", photoHash=name,
                                 name=f"{name}.png", humanVerdict="NG", modelVerdict="REVIEW", prediction="good",
                                 score=.9, overrideHistory=[dict(at="2026-01-01T00:02:00Z", decision="NG", revision=1)]))
        db.execute("""update mes.decisions set body=json_set(body, '$.fieldAssignment', json(?)) where id='training'""",
                   (json.dumps(drawn(key='["model"]', config=dict(model="model"), excluded=True)),))
        rows, _ = calibration.confirmed_rows(db, "model", {"good"}, {})
    assert len(rows) == 1 and rows[0]["truth"] == "NG"


def _line(app, pid, project, model, data, key=None):
    from io import BytesIO

    from fastapi import Request, UploadFile

    from backend.api.v2 import line_inference

    request = Request(dict(type="http", app=app, path_params={"project_id": pid}))
    request.state.scoped_project = project
    request.state.line_key_id = "fixture"
    row = line_inference.infer(pid, model, request, UploadFile(BytesIO(data), filename="part.png"), 30, key, None, None)
    return row["verdict"], row["reasons"][0]


def test_a_line_pass_is_held_when_the_policy_does_not_say_automatic_pass_is_open(server, monkeypatch, tmp_path):  # noqa: F811
    # Fault: the line accepted a pass unless the policy said "suspended" explicitly; a policy that could not
    # state whether automatic pass was open (no value) let the line pass the photo.
    from backend.api.v2 import localization_gate
    from backend.tests.test_api_v2 import png
    from backend.tests.test_hold_reasons_across_paths import MODEL, _prepare

    app, api, pid, project = _prepare(server, monkeypatch, tmp_path, False, False)
    assert _line(app, pid, project, MODEL, png()) == ("합격", "OK")
    monkeypatch.setattr(localization_gate, "current", lambda *_: dict(threshold=.5, reviewAllNormal=None))
    assert _line(app, pid, project, MODEL, png()) == ("재검", "pass_candidate_held")


def test_a_line_pass_is_held_when_the_override_is_revoked_while_scoring(server, monkeypatch, tmp_path):  # noqa: F811
    # Fault: the line no longer compared the override it was scored under with the saved one; a photo scored
    # after a manager revoked the override still passed on it.
    from backend.api.v2 import inspection, store
    from backend.tests.test_api_v2 import png
    from backend.tests.test_hold_reasons_across_paths import MODEL, _prepare

    app, api, pid, project = _prepare(server, monkeypatch, tmp_path, False, False)
    granted = dict(modelId=MODEL, enabled=True, writtenReason="서면 예외 확인", ruleRevision=0)
    with store.transaction(project) as state:
        state["autoOkOverride"] = granted

    def revoke_then_pass(*_, policy_state=None, **__):
        # Only this project's scoring call revokes: background timing work left by an earlier test that trained
        # models can call the same patched function with its own project's state.
        if (policy_state or {}).get("autoOkOverride") == granted:
            with store.transaction(project) as state:
                state["autoOkOverride"] = dict(granted, enabled=False)
        return dict(verdict="OK", boxes=[])

    monkeypatch.setattr(inspection.routes, "_predict", revoke_then_pass)
    assert _line(app, pid, project, MODEL, png()) == ("재검", "pass_candidate_held")


def test_a_line_photo_a_person_rejected_is_never_passed_when_its_evidence_changed(server, monkeypatch, tmp_path):  # noqa: F811
    # Fault: the line ignored "the earlier decision cannot be carried" and kept the model's verdict; the same part
    # a person had rejected in an earlier inspection passed automatically once the model scored it as good.
    import time

    from backend.api.v2 import inspection
    from backend.tests.test_api_v2 import png
    from backend.tests.test_hold_reasons_across_paths import MODEL, _prepare

    app, api, pid, project = _prepare(server, monkeypatch, tmp_path, False, False)
    base = f"/api/v2/projects/{pid}"
    monkeypatch.setattr(inspection.routes, "_predict", lambda *_, **__: dict(verdict="REVIEW", boxes=[]))
    response = api.post(base + f"/models/{MODEL}/inspections/upload", files={"files": ("part.png", png())})
    response.raise_for_status()
    run = base + "/inspections/" + response.json()["id"]
    deadline = time.monotonic() + 15
    while not (rows := api.get(run + "/photos").json()["items"]):
        assert time.monotonic() < deadline, api.get(run).json()
        time.sleep(.05)
    api.post(run + f"/photos/{rows[0]['id']}/decision", json={"decision": "NG"}).raise_for_status()
    monkeypatch.setattr(inspection.routes, "_predict", lambda *_, **__: dict(verdict="OK", boxes=[]))
    verdict, reason = _line(app, pid, project, MODEL, png())
    assert verdict != "합격"
    assert (verdict, reason) in {("재검", "changed_evidence"), ("불합격", "operator_decision")}


def test_a_line_pass_whose_score_cannot_count_as_field_evidence_is_held_under_a_field_rule(server, monkeypatch, tmp_path):  # noqa: F811
    # Fault: the line's hold for "field rule, but no field assignment" was dropped; under a field rule a pass whose
    # score could not be used as field evidence (here a cut-off list of boxes) passed without any field draw.
    from backend.api.v2 import inspection, localization_gate
    from backend.tests.test_api_v2 import png
    from backend.tests.test_hold_reasons_across_paths import MODEL, _prepare

    app, api, pid, project = _prepare(server, monkeypatch, tmp_path, False, False)
    assert _line(app, pid, project, MODEL, png()) == ("합격", "OK")
    monkeypatch.setattr(localization_gate, "current", lambda *_: dict(
        threshold=.5, reviewAllNormal=False, reason=None, verified=True, fieldConfig={"modelId": MODEL}))
    monkeypatch.setattr(inspection.routes, "_predict", lambda *_, **__: dict(verdict="OK", boxes=[], truncated=True))
    assert _line(app, pid, project, MODEL, png()) == ("재검", "pass_candidate_held")


def test_a_replayed_line_pass_of_a_model_no_longer_designated_is_refused(server, monkeypatch, tmp_path):  # noqa: F811
    # Fault: a repeated line request (same request key) returned the stored pass without checking that its model
    # is still the operating model; after the model was replaced the client received the old pass again.
    # The resend is answered re-check with the reason (2026-12-22: HTTP 200, no error for a request that is in order).
    from backend.tests.test_api_v2 import png
    from backend.tests.test_hold_reasons_across_paths import _prepare
    from backend.tests.test_operating_model import mark_designated

    app, api, pid, project = _prepare(server, monkeypatch, tmp_path, False, False)
    assert _line(app, pid, project, "operating", png(), "repeat-1") == ("합격", "OK")
    assert _line(app, pid, project, "operating", png(), "repeat-1") == ("합격", "OK")
    mark_designated(app.state.project_dir, pid, "job_replacement")
    assert _line(app, pid, project, "operating", png(), "repeat-1") == ("재검", "model_not_designated")


def test_a_line_audit_sample_is_reviewed_even_when_an_earlier_decision_exists(server, monkeypatch):  # noqa: F811
    # Fault: the line kept a carried decision on a photo drawn for the field audit; the audit draw then never
    # reached a person, so a miss among sampled passes could not be found.
    import hashlib

    from backend.api.v2 import line_inference
    from backend.tests.test_api_v2 import create, png
    from backend.tests.test_api_v2_lifecycle import routes_project

    app, api = server
    pid = create(api)
    project = routes_project(next(app.state.project_dir.glob(f"*-{pid}")))
    drawn = dict(stream="audit", suspended=False, reason=None, passAuthority="verified", wouldPass=True,
                 sampled=True, newBundle=True)
    monkeypatch.setattr(evidence, "excluded_inputs", lambda *_: (set(), set(), True))
    monkeypatch.setattr(evidence, "current_controls", lambda config, state, **_: dict(config))
    monkeypatch.setattr(evidence, "sync_reviews", lambda *_: None)
    monkeypatch.setattr(evidence, "assign", lambda *_, **__: dict(drawn))
    monkeypatch.setattr(ledger, "save", lambda *_: None)  # the stored record is not what this test checks
    data = png(7)
    item = dict(decisionId="a", source="api", project=pid, time="2026-02-01T00:00:00+00:00", modelId="m",
                modelVersion=None, policyVersion=None, name="part.png", photoHash=hashlib.sha256(data).hexdigest(),
                overrideHistory=[], policy={"fieldConfig": {"modelId": "m"}}, regions=[], reasons=["operator_decision"],
                verdict="합격", fieldScoreValid=True, wouldPass=True, modelVerdict="OK", decisionSourceRun="old",
                carriedDecision={"decision": "OK", "sourceRun": "old"}, regionDecisions=[])
    line_inference.record_line(project, item, data=data,
                               region_revision=None, wait_limit=None, deadline=None, answering=False)
    assert item["verdict"] == "재검" and item["reasons"] == ["audit_sample"]
    assert item["decisionSourceRun"] is None and item["carriedDecision"] is None
    assert item["fieldAssignment"]["automaticPass"] is False


def test_a_line_photo_scored_across_a_redesignation_of_the_same_model_goes_to_a_person(server, monkeypatch, tmp_path):  # noqa: F811
    # Fault: the line no longer compared the designation it admitted the photo under with the one in force at the
    # decision; a redesignation made while the photo was scored (same model, so no re-entry period) went unnoticed.
    from datetime import datetime, timezone

    from backend.api.v2 import designation, line_inference, store
    from backend.tests.test_api_v2 import png
    from backend.tests.test_hold_reasons_across_paths import MODEL, _prepare

    app, api, pid, project = _prepare(server, monkeypatch, tmp_path, False, False)
    original = line_inference.evaluate

    def redesignated_meanwhile(*args, **kwargs):
        item = original(*args, **kwargs)
        assert item["verdict"] == "합격"
        with store.transaction(project) as state:
            state[designation.HISTORY] = [*designation.history(state), dict(
                id="again", at=datetime.now(timezone.utc).isoformat(), actor="test", origin="designation",
                modelId=MODEL, previousModelId=MODEL)]
        return item

    monkeypatch.setattr(line_inference, "evaluate", redesignated_meanwhile)
    assert _line(app, pid, project, MODEL, png()) == ("재검", "model_not_designated")


def _tiff_rgb16():
    import struct

    entries = [(256, 3, 1, 1), (257, 3, 1, 1), (258, 3, 3, 134), (259, 3, 1, 1), (262, 3, 1, 2), (273, 4, 1, 140),
               (277, 3, 1, 3), (278, 3, 1, 1), (279, 4, 1, 6), (284, 3, 1, 1)]
    ifd = struct.pack("<H", len(entries)) + b"".join(
        struct.pack("<HHIHH", tag, kind, count, value, 0) if kind == 3 and count == 1
        else struct.pack("<HHII", tag, kind, count, value) for tag, kind, count, value in entries)
    raw = b"II*\x00" + struct.pack("<I", 8) + ifd + struct.pack("<I", 0)
    assert len(raw) == 134
    return raw + struct.pack("<HHH", 16, 16, 16) + struct.pack("<HHH", 0x5555, 0x5555, 0x5555)


def test_a_sixteen_bit_colour_tiff_is_refused_before_it_is_read_as_eight_bit_rgb():
    # Fault: the TIFF depth check allowed 16 bits per sample; a 16-bit colour TIFF is opened as plain RGB and loses
    # its low bits on load, so the model would score an image other than the one the camera produced.
    import io

    import pytest
    from PIL import Image

    from backend.api.v2.errors import ApiV2Error
    from backend.api.v2.original_input import require_original_bytes

    raw = _tiff_rgb16()
    with Image.open(io.BytesIO(raw)) as image:
        assert image.format == "TIFF" and image.mode == "RGB"
    with pytest.raises(ApiV2Error) as refused:
        require_original_bytes(raw)
    assert refused.value.code == "unsupported_depth"


def test_a_camera_preview_file_with_an_unlisted_extra_frame_is_not_one_photo():
    # Fault: the MPO check no longer required one index entry per frame; a file with an extra, unlisted frame was
    # treated as one photo with previews, although that frame may show something other than the scored image.
    from backend.api.v2 import photo_format

    class Mpo:
        format = "MPO"
        n_frames = 3
        mpinfo = {0xB002: [dict(Attribute=dict(MPType="Baseline MP Primary Image")),
                           dict(Attribute=dict(MPType="Large Thumbnail (VGA Equivalent)"))]}

    assert photo_format.camera_previews(Mpo()) is False
    Mpo.n_frames = 2
    assert photo_format.camera_previews(Mpo()) is True


def test_a_folder_pass_whose_score_cannot_count_as_field_evidence_is_held_under_a_field_rule(server, monkeypatch, tmp_path):  # noqa: F811
    # Fault: the folder and watch inspection gave a field draw to a pass whose score cannot be used as field
    # evidence (here a cut-off list of boxes); in an open project the unsampled draw then passed the photo.
    from backend.api.v2 import inspection, localization_gate
    from backend.tests.test_hold_reasons_across_paths import MODEL, _inspect, _prepare

    app, api, pid, project = _prepare(server, monkeypatch, tmp_path, False, False)
    monkeypatch.setattr(localization_gate, "current", lambda *_: dict(
        threshold=.5, reviewAllNormal=False, reason=None, verified=True, fieldConfig={"modelId": MODEL, "key": rule}))
    # An open project: any photo that does receive a field draw is an unsampled automatic pass.
    rule = f'["{MODEL}"]'
    monkeypatch.setattr(evidence, "permission", lambda *_: dict(reviewAllNormal=False, reason=None, verified=True))
    open_draw = drawn(key=rule, config=dict(key=rule, modelId=MODEL), stream="unsampled", suspended=False, reason=None, passAuthority="verified", wouldPass=True,
                     sampled=False, newBundle=True)
    monkeypatch.setattr(evidence, "excluded_inputs", lambda *_: (set(), set(), True))
    monkeypatch.setattr(evidence, "current_controls", lambda config, state, **_: dict(config))
    monkeypatch.setattr(evidence, "sync_reviews", lambda *_: None)
    monkeypatch.setattr(evidence, "assign", lambda *_, **__: dict(open_draw))
    monkeypatch.setattr(evidence, "refresh", lambda *_, **__: None)
    (tmp_path / "usable").mkdir()
    (tmp_path / "unusable").mkdir()
    assert _inspect(app, api, pid, project, "upload", tmp_path / "usable", monkeypatch) == ("합격", None)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *_, **__: dict(verdict="OK", boxes=[], truncated=True))
    assert _inspect(app, api, pid, project, "upload", tmp_path / "unusable", monkeypatch) == ("재검", "pass_candidate_held")


def test_a_single_unreadable_legacy_photo_stops_training():
    # Fault: the training guard started counting at two; one stored photo whose original cannot be read in full
    # (for example a 16-bit scan saved before the input checks) could still be trained on.
    import pytest

    from backend.api.v2 import legacy_inputs
    from backend.api.v2.errors import ApiV2Error

    legacy_inputs.training_guard(0)
    with pytest.raises(ApiV2Error) as refused:
        legacy_inputs.training_guard(1)
    assert refused.value.status == 422 and refused.value.code == "legacy_photo_format"


def test_an_empty_detection_is_held_while_localization_evidence_is_unverified(tmp_path, monkeypatch):
    # Fault: the detection prediction dropped the "no box found, but localization is not verified" hold; folder,
    # watch and upload inspections then passed a photo in which an unproven detector simply found nothing.
    from backend.api.v2 import localization_gate, routes
    from backend.tests.test_api_v2 import png

    class Detector:
        meta = {}
        overflow_score = None

        def predict(self, image, minimum_score=0):
            return []

        def saved_evaluation(self, threshold):
            return {}

    monkeypatch.setattr(routes, "_model", lambda *_, **__: {})
    monkeypatch.setattr(localization_gate, "detection_counts", lambda saved: {})
    project = dict(task="detection", models_dir=str(tmp_path))
    for unverified, expected in ((False, ("OK", None)), (True, ("REVIEW", "unverified_empty_detection"))):
        monkeypatch.setattr(localization_gate, "policy", lambda *_, held=unverified: dict(reviewAllNormal=held))
        result = routes._predict_model(None, project, "m", png(), "part.png", policy_state={}, runtime=Detector())
        assert (result["verdict"], result["reason"]) == expected


def test_a_photo_scored_after_a_learned_enhancement_never_passes_automatically(tmp_path, monkeypatch):
    # Fault: the hold for learned image enhancement was dropped; a restoration network can remove a fine defect
    # from the image the model scores, and folder or upload inspections then passed it automatically.
    import json

    from backend.api.v2 import routes
    from backend.api.v2.enhancement_options import EnhancementRecipe
    from backend.tests.model_fixture import write_model

    spec = EnhancementRecipe(name="화질 개선", method="realesrnet").resolved()
    write_model(tmp_path / "m", "detection", enhancement=spec)
    monkeypatch.setattr(routes, "require_original_bytes", lambda data: None)
    monkeypatch.setattr(routes, "require_model_kind", lambda *_, **__: dict(enhancement=spec))
    monkeypatch.setattr(routes.inspection_region, "prepare", lambda project, data, state: (data, None))
    monkeypatch.setattr(routes.inspection_region, "finish", lambda result, region: result)
    monkeypatch.setattr(routes, "_predict_model", lambda *_, **__: dict(verdict="OK"))
    project = dict(task="detection", models_dir=str(tmp_path))
    result = routes._predict(None, project, "m", b"photo", "part.png", policy_state={})
    assert result["verdict"] == "REVIEW" and result["reason"] == "learned_enhancement_requires_review"


def test_a_line_recheck_claimed_while_a_confirmation_waits_cannot_be_confirmed_over_the_claimant(team, monkeypatch):  # noqa: F811
    # Fault: the line confirmation no longer re-checked the claim under the project lock. The access check runs
    # earlier on an unlocked snapshot, so a reviewer who claimed the photo in between was overwritten.
    import hashlib
    from datetime import datetime, timezone

    from backend.api.v2 import line_inference, routes, store
    from backend.tests.test_api_v2 import png
    from backend.tests.test_api_v2_lifecycle import routes_project
    from backend.tests.test_team_server import login

    app, api = team
    admin = login(api, "admin")
    pid = api.post("/api/v2/projects", headers=admin, json={"name": "라인 배정", "task": "classification"}).json()["id"]
    project = routes_project(next(app.state.core.state.project_dir.glob(f"*-{pid}")))
    base = "/api/v2/projects/" + pid
    member_id = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    assert api.put(base + "/access/assignment", headers=admin, json={"userId": member_id, "role": "inspector"}).is_success
    data = png(7)
    line_inference.record_line(project, dict(
        decisionId="a", source="api", project=pid, time="2025-02-01T00:00:00+00:00", modelId="m", modelVersion=None,
        policyVersion=None, name="part.png", photoHash=hashlib.sha256(data).hexdigest(), overrideHistory=[], policy={},
        regions=[], reasons=["low_confidence"], verdict="재검", fieldScoreValid=True, modelVerdict="REVIEW"), data=data,
                               region_revision=None, wait_limit=None, deadline=None, answering=False)
    path = base + "/line-decisions/a/confirmation"
    resolve = routes._project

    def claimed_in_between(request):
        found = resolve(request)
        if request.url.path == path and request.method == "PUT":
            # The member claims the photo after the access check passed and before the confirmation is written.
            with store.transaction(found) as state:
                state.setdefault("reviewClaims", {}).setdefault(
                    "line/a", {"owner": "member", "at": datetime.now(timezone.utc).isoformat()})
        return found

    monkeypatch.setattr(routes, "_project", claimed_in_between)
    held = api.put(path, headers=admin, json={"revision": 0, "verdict": "OK"})
    assert held.status_code == 409 and held.json()["code"] == "claimed", held.text
    member = login(api, "member")
    confirmed = api.put(path, headers=member, json={"revision": 0, "verdict": "NG"})
    assert confirmed.is_success, confirmed.text
    assert confirmed.json()["verdict"] == "불합격"
    assert [(h["actor"], h["decision"]) for h in confirmed.json()["overrideHistory"]] == [("member", "NG")]


def test_calibration_for_a_model_that_is_not_operating_is_never_ready_to_apply(tmp_path, monkeypatch):
    # Fault: the calibration preview no longer stopped at a model that is not the operating model; a fit for a
    # replaced model was reported ready, with proposed cut-offs shown as if they would change the line.
    from types import SimpleNamespace

    from backend.api.v2 import calibration, store

    rows = [dict(truth="OK", normal=True, score=.9)] * 95 + [dict(truth="NG", normal=False, score=.95)] * 10
    monkeypatch.setattr(calibration, "_gate", lambda *_: (SimpleNamespace(metadata=dict(classes=["good", "bad"])),
                                                          dict(effectiveThreshold=.6, reviewAllNormal=False)))
    monkeypatch.setattr(calibration, "confirmed_rows", lambda *_, **__: (rows, 0))
    monkeypatch.setattr(calibration, "_safety", lambda *_: dict(suspended=False))
    monkeypatch.setattr(store, "v2_dir", lambda project: tmp_path)
    with ledger.connection(tmp_path):
        pass
    project = dict(task="classification")
    replaced = calibration.proposal(project, "m", dict(activeModelId="other"))
    assert replaced["unavailableReason"] == "not_designated"
    assert replaced["ready"] is False and replaced["canApply"] is False and "proposed" not in replaced
    operating = calibration.proposal(project, "m", dict(activeModelId="m"))
    assert operating["ready"] is True and "unavailableReason" not in operating and "proposed" in operating


def test_drift_alerts_are_sent_only_for_the_operating_model(tmp_path, monkeypatch, caplog):
    # Fault: the alert loop no longer skipped a model that is not the operating model; a day still marked for a
    # replaced model raised an alert as if the line itself were drifting.
    import json

    from backend.api.v2 import drift

    directory = tmp_path / "v2"
    directory.mkdir()
    (tmp_path / "project.json").write_text(json.dumps(dict(id="p", task="classification")), encoding="utf-8")
    done = dict(kind="training", last_state="done", driftBaseline=BASELINE)
    monkeypatch.setattr(drift, "model_state", lambda project: dict(
        activeModelId="new", designationHistory=[], jobs=dict(new=done, old=done)))
    rows = [_drift_row("OK", "OK") for _ in range(15)] + [_drift_row("REVIEW", "OK") for _ in range(5)]
    monkeypatch.setenv("TZ", "UTC")
    for row in rows:
        row["time"] = "2026-12-01T12:00:00+00:00"
    monkeypatch.setattr(drift, "day_rows", lambda *_: rows)

    def queued(model):
        with ledger.connection(directory) as db:
            db.execute("insert or replace into mes.hook(id, url, secret) values(1, 'http://127.0.0.1:9/hook', 's')")
            db.execute("delete from mes.outbox")
            db.execute("insert into mes.drift_dirty values('2026-12-01', ?)", (model,))
        drift.queue_alerts(directory)
        with ledger.connection(directory) as db:
            left = db.execute("select count(*) from mes.drift_dirty").fetchone()[0]
            return [json.loads(body)["metric"] for body, in db.execute("select body from mes.outbox")], left

    assert queued("old") == ([], 0)
    # No time means no day. Missing timestamps must not strand the queue or
    # dilute an alert for the valid rows beside them.
    valid = rows.copy()
    rows[:] = [_drift_row("REVIEW", "OK"), dict(_drift_row("REVIEW", "OK"), time=None)]
    assert queued("new") == ([], 0)
    assert "Drift excluded 2 decision records without a time" in caplog.text
    rows[:] = valid + [_drift_row("OK", "OK") for _ in range(10)]
    assert queued("new") == (["reviewRate"], 0)
    assert queued("new") == ([], 0)


def test_a_photo_assigned_while_automatic_pass_is_stopped_is_never_recorded_as_an_automatic_pass(tmp_path, monkeypatch):
    # Fault: the stop was dropped from the recorded automaticPass flag; after a stop, an unsampled pass candidate
    # of a stream that had been open was recorded as an automatic pass. Callers recompute the flag today, so
    # this is the assignment's own guarantee.
    cfg = dict(_field_config(dict(activeModelId="m")), percent=0)
    gate = dict(OPEN_GATE)
    monkeypatch.setattr(evidence, "permission", lambda config, field, **_: dict(gate))
    with ledger.connection(tmp_path) as db:
        opened = evidence.assign(db, cfg, "e" * 64, "part-5", "run", None, False, True)
        gate.update(reviewAllNormal=True, verified=False, reason="confirmed_pass_miss")
        stopped = evidence.assign(db, cfg, "f" * 64, "part-6", "run", None, False, True)
    assert opened["stream"] == "unsampled" and opened["automaticPass"] is True
    assert stopped["stream"] == "unsampled" and stopped["suspended"] is True and stopped["automaticPass"] is False


def test_a_pass_candidate_is_never_put_in_the_reject_stream(tmp_path, monkeypatch):
    # Fault: `not would_pass` was dropped from the reject stream rule; while automatic pass was held, a photo the
    # model would pass but also flagged was filed as a stood reject instead of going to a person.
    monkeypatch.setattr(evidence, "permission", lambda config, field, **_: dict(
        OPEN_GATE, reviewAllNormal=True, verified=False, reason="miss_bound_exceeded"))
    cfg = dict(_field_config(dict(activeModelId="m")), percent=0)
    with ledger.connection(tmp_path) as db:
        candidate = evidence.assign(db, cfg, "1" * 64, "part-7", "run", None, False, True, rejected=True)
        reject = evidence.assign(db, cfg, "2" * 64, "part-8", "run", None, False, False, rejected=True)
    assert candidate["stream"] != evidence.REJECTED_STREAM and candidate["rejected"] is False
    assert reject["stream"] == evidence.REJECTED_STREAM and reject["rejected"] is True


def test_stored_miss_counts_outside_zero_to_the_defect_count_are_not_evaluation_facts():
    # Fault: the range check on the miss count was dropped; a stored evaluation with a negative miss count or more
    # misses than defects was used as validation evidence.
    from backend.api.v2 import designation

    assert designation._counts(10, 0, 0)["missed"] == 0
    assert designation._counts(10, 10, 0)["missed"] == 10
    assert designation._counts(10, -1, 0) is None
    assert designation._counts(10, 11, 0) is None


def test_a_detection_result_cut_at_the_box_limit_goes_to_a_person(tmp_path, monkeypatch):
    # Fault: the box-limit hold was dropped; a result truncated at the box limit took the verdict of the boxes
    # that happened to be kept instead of going to a person with the reason box_limit.
    from backend.api.v2 import localization_gate, routes
    from backend.tests.test_api_v2 import png

    class Detector:
        meta = {}
        overflow_score = .7

        def predict(self, image, minimum_score=0):
            return [dict(id="1", cls="scratch", x=1, y=1, w=4, h=4, confidence=.95)]

        def saved_evaluation(self, threshold):
            return {}

    monkeypatch.setattr(routes, "_model", lambda *_, **__: {})
    monkeypatch.setattr(localization_gate, "policy", lambda *_: dict(reviewAllNormal=False))
    project = dict(task="detection", models_dir=str(tmp_path))
    result = routes._predict_model(None, project, "m", png(), "part.png", policy_state={}, runtime=Detector())
    assert (result["verdict"], result["reason"]) == ("REVIEW", "box_limit")


def test_a_second_opinion_recorded_for_another_photo_does_not_count():
    # Fault: the photo comparison was dropped from the second-opinion match; the record key also names the photo
    # today, so this is the matcher's own guarantee against a record whose photo disagrees with its key.
    from backend.api.v2 import review_claims

    key = "second/inspection/run-5/1"
    row = dict(event="decision", decision="OK", actor="first", pid=5, at="2026-12-01T00:00:00+00:00")
    # The agreement carries the value agreed with, as ``review_queue.review_action`` stores it (J2, 2026-12-23).
    check = dict(who="second", action="agree", kind="second", source="inspection", id=key, item=key, run="run",
                 photoId="5", decision="OK", verdict="OK", firstReviewer="first", at="2026-12-01T00:05:00+00:00")
    assert review_claims.second_check_matches(check, key, "run", row) is True
    assert review_claims.second_check_matches(dict(check, photoId="6"), key, "run", row) is False


def test_any_sixteen_bit_grey_image_is_refused_by_its_mode_alone():
    # Fault: only modes "I" and "F" were refused; 16-bit grey modes ("I;16" and its byte orders) passed the mode
    # check. TIFF and PNG files are also caught by their own header checks, so test the mode check directly.
    from PIL import Image

    from backend.api.v2 import photo_format

    for mode in ("I;16", "I;16B", "I;16L", "I", "F"):
        assert photo_format.representation_error(Image.new(mode, (2, 2))) == "unsupported_depth", mode
    assert photo_format.representation_error(Image.new("L", (2, 2))) is None


def test_a_photo_held_because_another_model_was_designated_carries_no_pass_criterion(server, monkeypatch, tmp_path):  # noqa: F811
    # Fault: the in-run check "this run's model is no longer the operating model" was dropped. The later
    # designation-crossing hold still sends the photo to a person, but the pass criterion of the replaced model
    # was evaluated and recorded on the row (and exported as its pass rule), as if it had decided the photo.
    from pathlib import Path

    from backend.api.v2 import inspection, store
    from backend.tests.test_hold_reasons_across_paths import _inspect, _prepare

    app, api, pid, project = _prepare(server, monkeypatch, tmp_path, False, False)
    (Path(project["models_dir"]) / "job_replacement").mkdir(parents=True)
    with store.transaction(project) as state:
        store.add_job(state, "job_replacement", "training", last_state="done")
    seen = []

    def replaced_while_scoring(*args, **__):
        # Only this project's scoring call: background timing work of an earlier test may call the same function.
        if args[1].get("id") == project["id"]:
            with store.transaction(project) as state:
                state["activeModelId"] = "job_replacement"
            seen.append(True)
        return dict(verdict="OK", boxes=[])

    monkeypatch.setattr(inspection.routes, "_predict", replaced_while_scoring)
    assert _inspect(app, api, pid, project, "upload", tmp_path, monkeypatch) == ("재검", "model_not_designated")
    run, = [r for r in api.get(f"/api/v2/projects/{pid}/inspections").json()["items"]]
    row, = api.get(f"/api/v2/projects/{pid}/inspections/{run['id']}/photos").json()["items"]
    assert seen and row.get("passCriterion") is None, row
