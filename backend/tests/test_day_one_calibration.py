"""Day-one calibration: cut-offs fitted to confirmed line photos, applied with a reason, rolled back, and reject safety.

The governing rule: nothing here may let a defect pass. The reject side may move both ways (a reject is never a
pass); the pass side is only ever raised and automatic pass stays with the field evidence gate.
"""
from __future__ import annotations

import json
import sqlite3
import sys
import threading
import traceback
from contextlib import closing
from datetime import datetime, timedelta, timezone
from itertools import islice

import pytest

from backend.api.v2 import calibration as cal
from backend.api.v2 import decision_records as ledger
from backend.api.v2 import field_evidence as evidence
from backend.tests.evaluation_record import project_with_model
from backend.tests.test_api_v2 import save_good_label, create, png, server  # noqa: F401  (fixtures)
from backend.tests.test_day_one_routing import FakeClassifier, _held_project, _image, _inspect
from backend.tests.test_field_evidence import config, confirm, say


def row(truth, normal, score):
    return dict(truth=truth, normal=normal, score=score)


# ---------------------------------------------------------------- statistics

def test_bounds_are_exact_binomial():
    assert cal.upper95(0, 59) == pytest.approx(1 - .05 ** (1 / 59), abs=1e-6)
    assert cal.lower95(2, 2) == pytest.approx(.05 ** .5, abs=1e-6)
    assert cal.lower95(0, 10) == 0. and cal.lower95(0, 0) is None
    low, high = cal.interval95(83, 100)
    assert low < .83 < high and high - low < .2


# ---------------------------------------------------------------- reject side

def test_reject_cutoff_rises_above_good_photos_the_model_calls_defects():
    # The review's day one: good photos called defects at 0.6 to 0.95, real defects above 0.97.
    rows = ([row("OK", False, .6 + i * .01) for i in range(30)] + [row("NG", False, .97 + i * .001) for i in range(29)]
            + [row("OK", True, .99)] * 200)
    fit = cal.fit_reject(rows, .6, True)
    assert fit["automatic"] and fit["cutoff"] >= .88
    taken = [r for r in rows if not r["normal"] and r["score"] >= fit["cutoff"]]
    assert sum(r["truth"] == "OK" for r in taken) <= cal.OVERTURN_LIMIT * len(taken)


def test_reject_cutoff_may_move_down_when_confirmed_rejects_are_all_defects():
    rows = [row("NG", False, .52 + i * .01) for i in range(40)] + [row("OK", True, .99)] * 100
    fit = cal.fit_reject(rows, .6, True)
    assert fit["cutoff"] == cal.REJECT_FLOOR and fit["changed"]


def test_no_safe_reject_cutoff_holds_automatic_rejection():
    rows = [row("OK", False, 1.0)] * 6 + [row("NG", False, 1.0)] * 6
    fit = cal.fit_reject(rows, .6, True)
    assert fit == dict(cutoff=.6, automatic=False, changed=True, reason="no_safe_cutoff")


def test_reject_progress_counts_only_defect_predictions_at_or_above_half():
    # The progress card and rule are for this subset of the confirmed photos.
    rows = [row("NG", False, .5)] * 9 + [row("NG", False, .49999), row("NG", True, 1.)]
    assert cal.fit_reject(rows, .6, True)["reason"] == "too_few_reject_candidates"
    assert cal.fit_reject([*rows, row("NG", False, .5)], .6, True)["cutoff"] == .5


def test_too_few_reject_candidates_keep_the_reject_cutoff():
    rows = [row("OK", False, .9)] * 3 + [row("OK", True, .99)] * 200
    assert cal.fit_reject(rows, .6, True)["reason"] == "too_few_reject_candidates"


# ---------------------------------------------------------------- pass side

def test_pass_cutoff_is_only_raised():
    assert cal.fit_pass([row("OK", True, .9)] * 50, .998) == dict(
        cutoff=.998, changed=False, blocked=False, reason="no_defect_passes")
    raised = cal.fit_pass([row("NG", True, .9985), row("NG", True, .9)], .998)
    assert raised["cutoff"] == .9986 and raised["changed"]
    blocked = cal.fit_pass([row("NG", True, 1.0)], .998)
    assert blocked["blocked"] and blocked["cutoff"] == .998


@pytest.mark.parametrize("score", [.99995, .99996, .9999999999999999])
def test_pass_cutoff_can_still_exclude_a_defect_just_below_one(score):
    rows = [row("NG", True, score), row("OK", True, 1.)]
    raised = cal.fit_pass(rows, .998)
    assert raised == dict(cutoff=1., changed=True, blocked=False, reason="raised_above_defect")
    opened = cal.route(rows, pass_cutoff=raised["cutoff"], reject_cutoff=.6, held=False, reject_held=False, percent=0)
    assert opened["passed"] == 1 and opened["defectPassCandidates"] == 0 and opened["defectPassed"] == 0
    assert cal.fit_pass(rows, 1.)["changed"] is False


def test_route_never_passes_a_defect_while_held():
    rows = [row("NG", True, .9999), row("OK", True, .9999), row("OK", False, .9), row("NG", False, .99)]
    held = cal.route(rows, pass_cutoff=.998, reject_cutoff=.6, held=True, reject_held=False, percent=0)
    assert held["passed"] == held["defectPassed"] == 0 and held["defectPassCandidates"] == 1
    assert held["rejected"] == 2 and held["goodRejected"] == 1 and held["review"] == 2
    suspended = cal.route(rows, pass_cutoff=.998, reject_cutoff=.6, held=True, reject_held=True, percent=0)
    assert suspended["rejected"] == 0 and suspended["review"] == 4
    assert suspended["personShareLow"] == suspended["personShareHigh"] == 1.


def test_calibrated_cutoffs_reach_the_policy_and_never_loosen_the_pass_cutoff():
    from backend.api.v2 import classification_gate as gate
    rows = [("good", "good", .9997), ("defect", "defect", .7), ("good", "defect", .7)]
    meta = {"classes": ["defect", "good"], "passGate": {"normalClass": "good", "cutoff": .998}}
    state = {"calibrations": {"m": {"passCutoff": .9995, "rejectCutoff": .8, "automaticReject": True}}}
    facts = gate.policy(rows, {"good"}, meta, ["a", "b", "c"], state, "m")
    assert facts["effectiveThreshold"] == .9995 and facts["thresholdSource"] == "calibration"
    assert facts["effectiveDefectThreshold"] == .8 and facts["counts"]["rejected"] == 0
    looser = {"calibrations": {"m": {"passCutoff": .9, "rejectCutoff": .2}}}
    facts = gate.policy(rows, {"good"}, meta, ["a", "b", "c"], looser, "m")
    assert facts["effectiveThreshold"] == .998 and facts["effectiveDefectThreshold"] == .6
    other = gate.policy(rows, {"good"}, meta, ["a", "b", "c"], state, "another")
    assert other["effectiveThreshold"] == .998 and other["effectiveDefectThreshold"] == .6


# ---------------------------------------------------------------- reject safety

def _sampled_reject(db, cfg, ident):
    assignment = evidence.assign(db, dict(cfg, percent=100), ident, None, "run", None, False, False,
                                 photo_score=.9, rejected=True)
    number, = db.execute("select count(*)+1 from mes.decisions").fetchone()
    item = dict(decisionId=ident, time=ident, modelId="m", project="p", reasons=[], photoHash=ident,
                overrideHistory=[], fieldAssignment=assignment, runId="run", rowId=number)
    ledger.save(db, item)
    return item


def test_provisional_rejects_keep_early_stops_without_padding_the_sample(tmp_path):
    from backend.tests.test_field_evidence import _second_verdict

    state = {"secondCheckPercent": 100}
    with ledger.connection(tmp_path) as db:
        first = _sampled_reject(db, config(), "first-1")
        second = _sampled_reject(db, config(), "second-1")
        for item in (first, second):
            item["runId"] = item["decisionId"].split("-")[0]
            _second_verdict(db, item, state, "OK")
        assert cal.sampled_rejects(db, "m", 0) == (0, 0)
        assert cal.reject_hold(db, state, "m") == "reject_safety"
        stop = cal.safety_row(db, "m")
        assert stop["samples"] == stop["overturned"] == stop["pendingAtStop"] == 2
        assert cal.safety_view(stop, 0, 0)["samplesAtStop"] == 2
        evidence.sync_reviews(db, {})
        assert cal.sampled_rejects(db, "m", 0) == (2, 2)
        assert cal.safety_row(db, "m") == stop


def test_new_review_setting_recounts_rejects_without_diluting_a_stop(tmp_path):
    from backend.tests.test_field_evidence import _second_verdict

    with ledger.connection(tmp_path) as db:
        for i in range(9):
            item = _sampled_reject(db, config(), f"part{i}-1")
            item["runId"] = f"part{i}"
            _second_verdict(db, item, {}, "NG")
        for i in range(2):
            item = _sampled_reject(db, config(), f"line{i}")
            item.update(source="api", initialVerdict="재검")   # what the line was told first, as every line record says
            confirm(db, item, "OK")
        assert cal.sampled_rejects(db, "m", 0) == (11, 2)
        assert cal.reject_hold(db, {}, "m") is None
        state = {"secondCheckPercent": 100}
        evidence.sync_reviews(db, state)
        assert cal.sampled_rejects(db, "m", 0) == (2, 2)
        assert cal.reject_hold(db, state, "m") == "reject_safety"
        assert not cal.safety_row(db, "m").get("pendingAtStop")


def test_sampled_rejects_overturned_suspend_automatic_rejection_once_with_an_alert(tmp_path):
    cfg = config(n=12)
    with ledger.connection(tmp_path) as db:
        items = [_sampled_reject(db, cfg, f"r{i}") for i in range(4)]
        assert items[0]["fieldAssignment"]["rejected"] and items[0]["fieldAssignment"]["sampled"]
        confirm(db, items[0], "NG")
        confirm(db, items[1], "OK")
        assert cal.reject_hold(db, {}, "m") is None  # one overturn in two: bound 2.5%, not above 5%
        confirm(db, items[2], "OK")
        assert cal.reject_hold(db, {}, "m") == "reject_safety"  # two in three: bound 13.5%
        stored = cal.safety_row(db, "m")
        assert stored["samples"] == 3 and stored["overturned"] == 2 and stored["overturnLower95"] > cal.OVERTURN_LIMIT
        confirm(db, items[3], "OK")
        assert cal.safety_row(db, "m")["suspendedAt"] == stored["suspendedAt"]  # suspended once
        result = dict(verdict="NG", prediction="defect", confidence=.99)
        assert cal.hold_reject(result, db, {}, "m")
        assert result == dict(verdict="REVIEW", prediction="defect", confidence=.99, reason="reject_suspended",
                              sampleOf="NG", heldModelGood=False)
        passed = dict(verdict="OK")
        assert not cal.hold_reject(passed, db, {}, "m") and passed == dict(verdict="OK")


def test_suspension_mails_an_alert_when_recipients_are_set(tmp_path):
    from backend.api.v2 import alert_mail
    cfg = config(n=12)
    with ledger.connection(tmp_path) as db:
        alert_mail.schema(db)
        db.execute("insert into mes.mail_route values(1,'[\"qa@example.invalid\"]','admin','now')")
        items = [_sampled_reject(db, cfg, f"s{i}") for i in range(2)]
        for item in items:
            confirm(db, item, "OK")
        mails = [json.loads(body) for body, in db.execute("select body from mes.mail_outbox")]
    assert [m["type"] for m in mails] == ["reject_suspended"]
    assert mails[0]["samples"] == 2 and mails[0]["overturned"] == 2
    assert "reject_suspended" in alert_mail.MAIL_ALERTS and alert_mail.TITLES["reject_suspended"]


def test_a_calibration_hold_routes_every_reject_to_a_person(tmp_path):
    with ledger.connection(tmp_path) as db:
        state = {"calibrations": {"m": {"passCutoff": .998, "rejectCutoff": .6, "automaticReject": False}}}
        assert cal.reject_hold(db, state, "m") == "calibration"
        assert cal.reject_hold(db, state, "other") is None


# ---------------------------------------------------------------- end to end through the API

SHADES = {  # shade: (truth, (prediction, confidence))
    10: ("good", ("good", .9999)),
    60: ("good", ("defect", .75)),   # a good photo the model rejects at 0.6, not at the calibrated cut-off
    30: ("defect", ("defect", .99)),
}


def _seed_confirmed(project, model_id, goods_rejected=30, defects=30, goods=150):
    from backend.api.v2 import store
    now = datetime.now(timezone.utc)
    rows = ([("OK", "defect", .6 + i * .01) for i in range(goods_rejected)]
            + [("NG", "defect", .97 + i * .001) for i in range(defects)]
            + [("OK", "good", .99) for _ in range(goods)])
    with ledger.connection(store.v2_dir(project)) as db:
        for i, (truth, prediction, score) in enumerate(rows):
            at = (now - timedelta(minutes=len(rows) - i)).isoformat()
            ledger.save(db, say(dict(decisionId=f"seed-{i}", time=at, modelId=model_id, project=project["id"],
                                     reasons=[], photoHash=f"{i:064x}", modelVerdict="REVIEW", prediction=prediction, score=score), truth, at))
    return len(rows)


def _catalogue_labels(directory):
    """Observe the committed row without opening the catalogue through its repair path."""
    try:
        with closing(sqlite3.connect((directory / "catalog.sqlite").as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
            row = db.execute("SELECT body FROM meta WHERE id=1").fetchone()
            if row is None:
                return "no meta row"
            body = json.loads(row[0])
            return {key: body.get(key) for key in ("labels", "stateRevision")}
    except (sqlite3.Error, ValueError) as error:
        return str(error)


def _classifier_project(server, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import inspection, photo_pages, store
    import backend.engine.getitune_runtime as runtime_module
    app, api, pid, project = _held_project(server, monkeypatch, "classification")
    base = f"/api/v2/projects/{pid}"
    directory = store.v2_dir(project)
    events = []
    write = photo_pages.write_metadata

    def record(db, project, state, **kwargs):
        if store.v2_dir(project) == directory:
            # Include competing writers in this process, without printing paths or SQL.
            callers = [frame.f_code.co_name for frame, _ in islice(traceback.walk_stack(sys._getframe(1)), 7)]
            events.append(dict(writer=threading.get_ident(), via=callers, revision=state.get("stateRevision")))
        return write(db, project, state, **kwargs)

    with monkeypatch.context() as watch:
        watch.setattr(photo_pages, "write_metadata", record)
        for name in ("good", "defect"):
            made = api.post(f"{base}/labels", json={"name": name})
            events.append(dict(post=name, status=made.status_code,
                               answer=made.json().get("labels") if made.status_code == 201 else made.text,
                               catalogue=_catalogue_labels(directory)))
            assert made.status_code == 201, str(events)
        chosen = save_good_label(api, base, "good")
        if chosen.status_code != 200:
            events.append(dict(get_etag=chosen.request.headers.get("If-Match"), patch=chosen.status_code,
                               body=chosen.text, catalogue=_catalogue_labels(directory)))
            pytest.fail(str(events))
    root = tmp_path / "model"
    root.mkdir()
    fake = FakeClassifier(root, {shade: out for shade, (_, out) in SHADES.items()})
    monkeypatch.setattr(runtime_module, "classifier", lambda *args, **kwargs: fake)
    monkeypatch.setattr(inspection, "classifier", lambda *args, **kwargs: fake)
    return app, api, pid, project


def _approval(shown, reason):
    return dict(reason=reason, expected=shown["proposed"], expectedPreviewRevision=shown["previewRevision"])


def _rollback(shown, reason):
    return dict(reason=reason, expectedApplyId=shown["rollbackTargetId"])


@pytest.mark.usefixtures("opened_release")
def test_apply_and_roll_back_a_calibration_through_the_api(server, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import inspection, store
    app, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    base = f"/api/v2/projects/{pid}/models/model/calibration"
    empty = api.get(base).json()
    assert empty["available"] and not empty["ready"] and empty["confirmed"] == 0
    assert empty["current"] == dict(passCutoff=.998, rejectCutoff=.6, automaticReject=True)
    total = _seed_confirmed(project, "model")
    shown = api.get(base).json()
    assert shown["ready"] and shown["confirmed"] == total and shown["changed"] and shown["canApply"]
    assert shown["proposed"]["passCutoff"] == .998  # no confirmed defect would pass: never moved
    assert shown["proposed"]["rejectCutoff"] > .85 and shown["proposed"]["automaticReject"]
    before, after = shown["before"]["held"], shown["after"]["held"]
    assert before["goodRejected"] == 30 and after["goodRejected"] <= 2
    assert after["defectPassed"] == before["defectPassed"] == 0 and after["defectPassCandidates"] == 0
    assert after["personShare"] > before["personShare"]  # over-review is the price; it is stated
    # The new cut-offs were fitted on these photos: figures only, no 95% range. What runs today keeps its range.
    for gate in ("held", "opened"):
        assert shown["before"][gate]["personShareLow"] is not None and shown["before"][gate]["personShareHigh"] is not None
        assert shown["after"][gate]["personShareLow"] is None and shown["after"][gate]["personShareHigh"] is None
    assert shown["suggestRetrain"] and shown["retrainReason"] == "review_share"

    changed = dict(shown["proposed"], rejectCutoff=.7)
    refused = api.post(base, json=dict(_approval(shown, "첫 묶음"), expected=changed))
    assert refused.status_code == 409 and refused.json()["code"] == "calibration_changed"
    assert api.post(base, json=_approval(shown, "  ")).status_code == 422
    applied = api.post(base, json=_approval(shown, "첫 묶음 350장 확인"))
    assert applied.status_code == 200, applied.text
    assert applied.json()["current"] == shown["proposed"] and not applied.json()["changed"]
    state = store.metadata(project)[0]
    assert state["calibrations"]["model"]["rejectCutoff"] == shown["proposed"]["rejectCutoff"]
    policy = inspection.run_policy(project, "model", dict(state, photos={}))
    assert policy["defectThreshold"] == shown["proposed"]["rejectCutoff"]

    history = api.get(f"/api/v2/projects/{pid}/designations").json()["calibrationHistory"]
    assert history[0]["action"] == "apply" and history[0]["reason"] == "첫 묶음 350장 확인"
    assert history[0]["goodRejectedBefore"] == 30 and "previous" not in history[0]

    inspected = _inspect(api, pid, [(f"{shade}.png", _image(shade)) for shade in SHADES])
    assert inspected["60.png"]["verdict"] == "REVIEW" and inspected["30.png"]["verdict"] in ("NG", "REVIEW")
    assert inspected["30.png"].get("sampleOf", inspected["30.png"]["verdict"]) == "NG"
    assert not any(r["verdict"] == "OK" for r in inspected.values())

    assert api.post(base + "/rollback", json=dict(reason="")).status_code == 422
    rolled = api.post(base + "/rollback", json=dict(reason="현장 확인 후 되돌림", expectedApplyId=history[0]["id"]))
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()["current"]["rejectCutoff"] == .6
    history = api.get(f"/api/v2/projects/{pid}/designations").json()["calibrationHistory"]
    assert [h["action"] for h in history] == ["rollback", "apply"]
    assert history[0]["after"] == rolled.json()["current"] == empty["current"]
    assert api.post(base + "/rollback", json=dict(reason="두 번")).status_code == 409


@pytest.mark.usefixtures("opened_release")
def test_calibration_uses_only_confirmations_for_this_region_and_refuses_a_stale_screen(
        server, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import inspection_region, routing_forecast, store
    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    base = f"/api/v2/projects/{pid}"
    calibration = base + "/models/model/calibration"
    total = _seed_confirmed(project, "model")
    shown = api.get(calibration).json()
    assert shown["regionRevision"] == shown["excludedByRegion"] == 0
    assert shown["confirmed"] == total and shown["ready"]

    region = base + "/inspection-region"
    changed = api.put(region, json=dict(expectedRevision=0, exclude=[
        dict(kind="rect", points=[[0, 0], [.1, .1]], handling="mask", reason="고정물")]))
    assert changed.status_code == 200, changed.text
    state = store.metadata(project)[0]
    receipt = inspection_region.receipt(state)
    latest = api.get(calibration).json()
    assert latest["regionRevision"] == 1 and latest["excludedByRegion"] == total
    assert latest["confirmed"] == 0 and not latest["ready"] and latest["proposed"] is None
    gate = dict(normalLabel="good", effectiveThreshold=.99)
    assert routing_forecast.field_batch(project, "model", state, gate, 1) is None

    # A different region has enough data to offer the SAME numbers. Neither a stale browser
    # nor an older client without a revision may approve them. A repeated photo counts once.
    with ledger.connection(store.v2_dir(project)) as db:
        old = [json.loads(r[0]) for r in db.execute("select body from mes.decisions")]
        for item in old:
            ledger.save(db, dict(item, decisionId="new-" + item["decisionId"],
                                 policy={"inspectionRegion": receipt}))
    latest = api.get(calibration).json()
    assert latest["proposed"] == shown["proposed"]
    assert latest["confirmed"] == total and latest["excludedByRegion"] == 0
    # The area is hidden: no cut-off opens a pass, and more training would not either.
    assert latest["held"] and latest["after"]["opened"] == latest["after"]["held"]
    assert latest["after"]["opened"]["passed"] == 0 and latest.get("retrainReason") != "review_share"
    assert routing_forecast.field_batch(project, "model", state, gate, 1)["photos"] == total
    body = dict(reason="검사 영역 확인", expected=shown["proposed"])
    refusal = api.post(calibration, json=body)
    assert refusal.status_code == 409 and refusal.json()["code"] == "region_changed"
    current = dict(_approval(latest, "검사 영역 확인"), expectedRegionRevision=1)
    assert current["expected"] == body["expected"]
    applied = api.post(calibration, json=current)
    assert applied.status_code == 200, applied.text
    assert applied.json()["history"][0]["regionRevision"] == 1
    assert api.put(region, json=dict(expectedRevision=1, exclude=[])).status_code == 200
    restored = api.get(calibration).json()
    assert restored["regionRevision"] == 2 and restored["confirmed"] == 0
    assert restored["excludedByRegion"] == total and restored["current"] == shown["proposed"]
    undo = _rollback(restored, "복원")
    assert api.post(calibration + "/rollback", json=dict(undo, expectedRegionRevision=1)).status_code == 409
    rollback = api.post(calibration + "/rollback", json=dict(undo, expectedRegionRevision=2))
    assert rollback.status_code == 200 and rollback.json()["history"][0]["regionRevision"] == 2


def test_calibration_never_mixes_contradictory_receipts_and_field_assignments():
    key = json.dumps(["model", .9, "good", "prospective-v2", "current"])
    assert cal._same_region({}, {"key": key}, "current", True)
    assert not cal._same_region({}, {"key": key}, "different", True)
    assert not cal._same_region({"policy": {"inspectionRegion": {"digest": "older"}}},
                                {"key": key}, "current", True)
    assert not cal._same_region({}, {"key": "broken"}, "current", True)
    # Without a field unit: a record that kept its policy says where it was scored, one without it does not.
    from backend.api.v2.region_geometry import WHOLE_PHOTO as whole
    assert cal._same_region({"policy": {"reviewThreshold": .5}}, {}, whole, True)
    assert not cal._same_region({"policy": {"reviewThreshold": .5}}, {}, "current", True)
    assert not cal._same_region({"policy": {}}, {}, whole, True)
    assert cal._same_region({"policy": {}}, {}, whole, False)


def _pause_rejects(project):
    from backend.api.v2 import store
    with ledger.connection(store.v2_dir(project)) as db:
        cal.schema(db)
        db.execute("insert or replace into mes.reject_safety values(?,?)", ("model", json.dumps(dict(
            since=0., suspended=True, suspendedAt=datetime.now(timezone.utc).isoformat()))))


@pytest.mark.parametrize("flagged", [0, 9, 10])
@pytest.mark.usefixtures("opened_release")
def test_calibration_cannot_convert_a_safety_stop_to_a_reversible_hold(
        server, monkeypatch, tmp_path, flagged):  # noqa: F811
    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    base = f"/api/v2/projects/{pid}/models/model/calibration"
    _seed_confirmed(project, "model", goods_rejected=flagged, defects=0, goods=120)
    _pause_rejects(project)
    shown = api.get(base).json()
    assert shown["ready"] and shown["rejectSafety"]["suspended"]
    assert shown["current"]["automaticReject"] and not shown["proposed"]["automaticReject"]
    # Same cut-offs, same routing. Only the 95% range is left out of the fitted column.
    figures = {gate: dict(routed, personShareLow=None, personShareHigh=None) for gate, routed in shown["before"].items()}
    assert figures == shown["after"]
    assert not shown["changed"] and not shown["canApply"]
    refused = api.post(base, json=_approval(shown, "불합격을 다시 시작할 근거 없음"))
    assert refused.status_code == 409 and refused.json()["code"] == "calibration_unchanged"
    assert api.post(base + "/rollback", json=dict(reason="복원")).status_code == 409
    assert api.get(base).json()["rejectSafety"] == shown["rejectSafety"]


def test_pass_only_change_and_rollback_leave_sampled_rejects_suspended(server, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import store
    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    base = f"/api/v2/projects/{pid}/models/model/calibration"
    _seed_confirmed(project, "model", goods_rejected=0, defects=0, goods=120)
    _pause_rejects(project)
    at = datetime.now(timezone.utc).isoformat()
    with ledger.connection(store.v2_dir(project)) as db:
        ledger.save(db, dict(decisionId="passed-defect", time=at, modelId="model", project=pid, reasons=[],
                             photoHash="f" * 64, humanVerdict="NG", modelVerdict="REVIEW",
                             overrideHistory=[dict(at=at, decision="NG")], prediction="good", score=.999))
    shown = api.get(base).json()
    assert shown["canApply"] and shown["proposed"]["passCutoff"] > shown["current"]["passCutoff"]
    assert not shown["proposed"]["automaticReject"]
    changed = api.post(base, json=_approval(shown, "합격 후보만 조정")).json()
    assert changed["rejectSafety"]["suspended"]
    assert changed["history"][0]["rejectSafetyAction"] == "retain"
    assert not changed["rollbackRestoresStop"]
    rolled = api.post(base + "/rollback", json=_rollback(changed, "합격 후보 복원")).json()
    assert rolled["current"] == shown["current"] and rolled["rejectSafety"] == shown["rejectSafety"]
    assert rolled["history"][0]["rejectSafetyAction"] == "retain"


def test_pass_calibration_and_rollback_expire_a_stored_manager_approval_and_none_can_be_made(server, monkeypatch, tmp_path):
    # A classification project has no exception any more (a miss_bound_exceeded row is never passed by one), so
    # the approval is no longer made through the API. A project saved by an earlier version can still carry one:
    # a calibration or its rollback must turn that off, and no new one can be made around it.
    from backend.api.v2 import store
    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    path = f"/api/v2/projects/{pid}"
    base = path + "/models/model/calibration"
    _seed_confirmed(project, "model", goods_rejected=0, defects=0, goods=120)
    at = datetime.now(timezone.utc).isoformat()
    with ledger.connection(store.v2_dir(project)) as db:
        ledger.save(db, dict(decisionId="held-defect", time=at, modelId="model", project=pid, reasons=[],
                             photoHash="f" * 64, humanVerdict="NG", modelVerdict="REVIEW",
                             overrideHistory=[dict(at=at, decision="NG")], prediction="good", score=.999))

    def request():
        status = api.get(path + "/operations-status").json()
        current = status["passCriterion"]
        form = dict(expectedRuleRevision=current.get("ruleRevision", 0), expectedModelId="model",
                    expectedRevision=status["passCriterionRevision"], confirmation="자동 합격 예외 허용",
                    allowException=True, reason="확인한 합격 기준에서만 예외를 허용합니다.")
        answer = api.put(path + "/pass-criterion", json=form)
        assert answer.status_code == 409 and answer.json()["code"] == "exception_miss_bound_exceeded", answer.text
        assert current["exceptionAvailable"] is False

    def stored():
        with store.transaction(project) as state:
            state["autoPassException"] = dict(modelId="model", enabled=True, reason="이전 버전의 예외",
                                              writtenReason="이전 버전의 예외", actor="test", at=1.0,
                                              ruleRevision=state.get("passRuleRevision", 0))

    request()
    stored()
    shown = api.get(base).json()
    assert shown["proposed"]["passCutoff"] > shown["current"]["passCutoff"]
    api.post(base, json=_approval(shown, "합격 후보만 조정")).raise_for_status()
    assert not store.metadata(project)[0].get("autoPassException")
    request()
    stored()
    changed = api.get(base).json()
    api.post(base + "/rollback", json=_rollback(changed, "이전 기준 복원")).raise_for_status()
    saved = store.metadata(project)[0]
    assert not saved.get("autoPassException")
    assert [row["allowException"] for row in saved["passCriterionHistory"]] == [False, False]
    request()


def test_approval_rechecks_confirmations_and_suspension_even_when_cutoffs_match(server, monkeypatch, tmp_path):
    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    base = f"/api/v2/projects/{pid}/models/model/calibration"
    _seed_confirmed(project, "model")
    shown = api.get(base).json()
    body = dict(reason="기준 확인", expected=shown["proposed"])
    _pause_rejects(project)
    paused = api.get(base).json()
    assert shown["proposed"] == paused["proposed"]
    assert api.post(base, json=body).status_code == 409
    old = api.post(base, json=dict(body, expectedPreviewRevision=shown["previewRevision"]))
    assert old.status_code == 409 and old.json()["code"] == "calibration_changed"
    _seed_confirmed(project, "model", goods=151)
    fresh = api.get(base).json()
    assert fresh["confirmed"] == paused["confirmed"] + 1 and fresh["proposed"] == paused["proposed"]
    stale = api.post(base, json=dict(body, expectedPreviewRevision=paused["previewRevision"]))
    assert stale.status_code == 409 and stale.json()["code"] == "calibration_changed"
    assert api.get(base).json()["rejectSafety"]["suspended"]
    assert not fresh["history"]
    result = api.post(base, json=dict(body, expectedPreviewRevision=fresh["previewRevision"]))
    assert result.status_code == 200 and not result.json()["rejectSafety"]["suspended"]


def test_rollback_never_undoes_a_different_application_with_identical_cutoffs(server, monkeypatch, tmp_path):
    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    base = f"/api/v2/projects/{pid}/models/model/calibration"
    _seed_confirmed(project, "model")

    def apply():
        shown = api.get(base).json()
        body = _approval(shown, "기준 적용")
        return api.post(base, json=body).json()

    first = apply()
    rollback = _rollback(first, "첫 적용 되돌리기")
    assert api.post(base + "/rollback", json=rollback).status_code == 200
    second = apply()
    assert first["current"] == second["current"] and first["rollbackTargetId"] != second["rollbackTargetId"]
    assert api.post(base + "/rollback", json=dict(reason="이전 화면")).status_code == 409
    stale = api.post(base + "/rollback", json=rollback)
    assert stale.status_code == 409 and stale.json()["code"] == "calibration_changed"
    assert api.get(base).json()["history"] == second["history"]


def test_reject_fit_may_not_release_a_newer_safety_stop(server, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import store
    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    base = f"/api/v2/projects/{pid}/models/model/calibration"
    _seed_confirmed(project, "model")
    _pause_rejects(project)
    shown = api.get(base).json()
    reset = cal.reset_safety

    def suspend_again(*args, **kwargs):
        _pause_rejects(project)
        reset(*args, **kwargs)

    monkeypatch.setattr(cal, "reset_safety", suspend_again)
    fitted = api.post(base, json=_approval(shown, "불합격 기준 조정")).json()
    assert fitted["rejectSafety"]["suspended"]
    assert fitted["rejectSafety"]["suspendedAt"] != shown["rejectSafety"]["suspendedAt"]
    assert cal.project_reject_hold(project, store.metadata(project)[0], "model") == "reject_safety"


def test_rollback_to_a_suspended_setting_restores_its_stop(server, monkeypatch, tmp_path):  # noqa: F811
    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    base = f"/api/v2/projects/{pid}/models/model/calibration"
    _seed_confirmed(project, "model")
    _pause_rejects(project)
    shown = api.get(base).json()
    assert shown["canApply"] and shown["proposed"]["automaticReject"]
    fitted = api.post(base, json=_approval(shown, "불합격 후보 확인 후 조정")).json()
    assert not fitted["rejectSafety"]["suspended"]
    assert "previousSuspension" not in fitted["history"][0]
    assert fitted["history"][0]["rejectSafetyAction"] == "refit" and fitted["rollbackRestoresStop"]
    rolled = api.post(base + "/rollback", json=_rollback(fitted, "이전 기준으로 복원")).json()
    assert rolled["rejectSafety"] == shown["rejectSafety"]
    assert rolled["before"]["held"]["rejected"] == 0
    assert rolled["history"][0]["rejectSafetyAction"] == "restore" and not rolled["rollbackRestoresStop"]
    exposed = api.get(f"/api/v2/projects/{pid}/designations").json()["calibrationHistory"]
    assert [item["rejectSafetyAction"] for item in exposed] == ["restore", "refit"]
    for item in exposed:
        assert not {"previous", "previousSuspension", "refitRejects"}.intersection(item)


def test_rollback_restores_each_setting_once_and_keeps_a_safety_stop(server, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import store
    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    base = f"/api/v2/projects/{pid}/models/model/calibration"
    _seed_confirmed(project, "model")
    initial = api.get(base).json()
    first = api.post(base, json=_approval(initial, "첫 기준")).json()
    _seed_confirmed(project, "model", goods_rejected=12, goods=168)
    updated = api.get(base).json()
    assert updated["changed"]
    assert api.post(base, json=_approval(updated, "새 기준")).status_code == 200
    with ledger.connection(store.v2_dir(project)) as db:
        db.execute("update mes.reject_safety set body=?", (json.dumps(dict(since=0., suspended=True)),))
    for expected in (first, initial):
        target = api.get(base).json()["rollbackTargetId"]
        rolled = api.post(base + "/rollback", json=dict(reason="이전 기준 복원", expectedApplyId=target)).json()
        assert rolled["current"] == rolled["history"][0]["after"] == expected["current"]
        assert rolled["rejectSafety"]["suspended"] and rolled["before"]["held"]["rejected"] == 0
    assert not rolled["canRollback"]
    assert api.post(base + "/rollback", json=dict(reason="끝")).status_code == 409


@pytest.mark.usefixtures("opened_release")
def test_a_suspended_model_sends_rejects_to_review_in_inspection(server, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import store
    app, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    assert cal.project_reject_hold(project, store.metadata(project)[0], "model") is None
    with ledger.connection(store.v2_dir(project)) as db:
        cal.schema(db)
        db.execute("insert into mes.reject_safety values(?,?)", ("model", json.dumps(dict(
            since=0., suspended=True, suspendedAt="2026-12-13T00:00:00+00:00"))))
    _seed_confirmed(project, "model")
    view = api.get(f"/api/v2/projects/{pid}/models/model/calibration").json()
    assert view["current"]["automaticReject"] and view["rejectSafety"]["suspended"]
    for scenario in view["before"].values():
        assert scenario["rejected"] == scenario["goodRejected"] == 0
    assert view["before"]["held"]["personShare"] == 1
    assert view["after"]["held"]["rejected"] > 0
    from backend.api.v2 import routing_forecast
    gate = dict(normalLabel="good", effectiveThreshold=.998, reviewAllNormal=True)
    batch = routing_forecast.field_batch(project, "model", store.read_state(project), gate, 5)
    assert batch["goodRejected"] == 0 and batch["personShare"] == 1
    listed = api.get(f"/api/v2/projects/{pid}/reject-safety").json()["items"]
    assert [i["modelId"] for i in listed] == ["model"] and listed[0]["suspended"]
    inspected = _inspect(api, pid, [(f"{shade}.png", _image(shade)) for shade in SHADES])
    for name in ("30.png", "60.png"):
        assert inspected[name]["verdict"] == "REVIEW", inspected[name]
        assert inspected[name]["reason"] in ("reject_suspended", "reject_sample")
        if inspected[name]["reason"] == "reject_suspended":
            assert "자동 불합격" in inspected[name]["reasonMessage"] and "중지" in inspected[name]["reasonMessage"]
    assert not any(r["verdict"] in ("OK", "NG") for r in inspected.values())
    assert cal.project_reject_hold(project, store.metadata(project)[0], "model") == "reject_safety"
    home = next(p for p in api.get("/api/v2/home").json()["items"] if p["projectId"] == pid)
    assert home["automaticRejectHeld"] is True
    path = f"/api/v2/projects/{pid}/inspections"
    status = api.get(path).json()["items"][0]
    assert status["policy"]["automaticRejectHeld"] is True
    assert status["heldRejectReviewCount"] == sum(r.get("reason") == "reject_suspended" for r in inspected.values()) == 2
    cal.reset_safety(project, "model", 0.)
    assert cal.project_reject_hold(project, store.metadata(project)[0], "model") is None
    historical = api.get(path + "/" + status["id"]).json()
    assert historical["policy"]["automaticRejectHeld"] and historical["heldRejectReviewCount"] == 2


@pytest.mark.usefixtures("opened_release")
def test_sampling_alone_is_not_a_reason_to_retrain(server, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import store
    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    with store.transaction(project) as state:
        state["fieldAuditPercent"] = 100
    _seed_confirmed(project, "model", goods_rejected=0, goods=0, defects=20)
    with ledger.connection(store.v2_dir(project)) as db:
        for i in range(100):
            ledger.save(db, say(dict(decisionId=f"good-{i}", time=str(i), modelId="model", project=pid, reasons=[],
                                     photoHash=f"good-{i}", modelVerdict="REVIEW", prediction="good", score=1.),
                                "OK", "2026-01-01T00:00:00Z"))
    result = api.get(f"/api/v2/projects/{pid}/models/model/calibration").json()
    assert result["after"]["opened"]["personShare"] == 1
    assert result["after"]["opened"]["review"] == 0
    assert not result["suggestRetrain"] and result["retrainReason"] is None


@pytest.mark.parametrize("percent", [0, 5, 100])
@pytest.mark.parametrize("held", [False, True])
def test_review_interval_samples_only_the_automatic_share(held, percent):
    from backend.api.v2.routing_forecast import routed_counts
    fixed = dict(normal=True, truth="OK", score=.4)
    reject = dict(normal=False, truth="NG", score=.99)
    counts = cal.route([fixed] * 40 + [reject] * 10, pass_cutoff=.95, reject_cutoff=.6,
                       held=held, reject_held=False, percent=percent)
    forecast = routed_counts([dict(verdict="REVIEW")] * 40 + [dict(verdict="NG")] * 10, held, percent)
    lo, hi = cal.interval95(40, 50)
    for result in (counts, forecast):
        assert result["personShare"] == pytest.approx(.8 + .2 * percent / 100)
        assert result["personShareLow"] == pytest.approx(lo + (1 - lo) * percent / 100)
        assert result["personShareHigh"] == pytest.approx(hi + (1 - hi) * percent / 100)
        if percent == 100:
            assert result["personShareLow"] == result["personShareHigh"] == 1


def test_review_interval_counts_known_reject_draws_without_assuming_everyone_is_sampled():
    from backend.api.v2.routing_forecast import routed_counts
    rows = [dict(verdict="REVIEW")] * 40 + [dict(verdict="NG", selected=i < 3) for i in range(10)]
    drawn = routed_counts(rows, True, 25, sampled=lambda row: row["selected"])
    assert (drawn["personShareLow"], drawn["personShareHigh"]) == cal.interval95(43, 50)
    absent = routed_counts(rows, True, 100, sampled=lambda _: False)
    assert (absent["personShareLow"], absent["personShareHigh"]) == cal.interval95(40, 50)
    everyone = routed_counts(rows, True, 100, sampled=lambda _: True)
    assert everyone["personShareLow"] == everyone["personShareHigh"] == 1
    empty = routed_counts([], False, 100)
    assert empty["personShareLow"] is None and empty["personShareHigh"] is None


def test_forecast_states_a_range_and_unreviewed_good_rejects():
    from backend.api.v2.routing_forecast import routed_counts
    rows = [dict(verdict="REVIEW", defective=False)] * 40 + [dict(verdict="NG", defective=True)] * 10
    counts = routed_counts(rows, True, 5, "test")
    assert counts["personShareLow"] < counts["personShare"] < counts["personShareHigh"]
    assert counts["goodRejected"] == 0 and counts["goodRejectUpper95"] == pytest.approx(1 - .05 ** (1 / 40), abs=1e-6)


@pytest.mark.parametrize("hold", [None, "calibration", "reject_safety"])
def test_the_forecast_counts_no_reject_while_automatic_rejection_is_held(monkeypatch, tmp_path, hold):
    from backend.api.v2 import report_tables, routing_forecast
    rows = ([dict(verdict="REVIEW", defective=False)] * 36 + [dict(verdict="NG", defective=False)] * 2
            + [dict(verdict="NG", defective=True)] * 2)
    monkeypatch.setattr(report_tables, "model_rows",
                        lambda *_: (dict(split="test"), None, None, dict(automaticPassSuspended=True), rows, True))
    monkeypatch.setattr(routing_forecast, "daily_volume", lambda project: None)
    monkeypatch.setattr(routing_forecast.designation, "stored_pass_facts", lambda *_: dict(split="test", defects=1, missed=0))
    monkeypatch.setattr(routing_forecast, "field_gate", lambda *_: {})
    monkeypatch.setattr(cal, "project_reject_hold", lambda *_: hold)
    # the hold is applied before any task-specific part
    ev = routing_forecast.forecast(None, project_with_model(tmp_path, "m"), "m")["evaluation"]
    if hold is None:
        assert (ev["rejected"], ev["review"], ev["goodRejected"]) == (4, 36, 2)
    else:  # the result screen promises what inspection does: every reject goes to a person
        assert (ev["rejected"], ev["review"], ev["goodRejected"]) == (0, 40, 0)
        assert ev["personShare"] == 1.


def _confirm_duplicate(db, identifier, truth, arrived, checked, revision=1):
    ledger.save(db, say(dict(decisionId=identifier, modelId="model", time=arrived, photoHash="duplicate", name=f"검사 {identifier}.png",
                             modelVerdict="REVIEW", prediction="good", score=.999), truth, checked, revision))


def _reviewed_photo(db, *, at="2026-01-01T00:03:00Z", source="run"):
    said = dict(pid=1, event="decision", revision=1, previous=None, decision="NG", at=at, actor="first")
    history = [said, dict(said, event="undo", revision=2, previous="NG", decision=None), dict(said, revision=3)]
    if source == "api":   # an entry of a line record names no photo, and a decision has no ``event``
        history = [{key: value for key, value in entry.items() if key != "pid" and value != "decision"} for entry in history]
    ledger.save(db, dict(decisionId="run-1", time="2026-01-01T00:02:00Z", modelId="model",
                         source=source, runId="run", rowId=1, photoHash="duplicate", name="현장.png",
                         humanVerdict="NG", verdict="불합격", modelVerdict="REVIEW", prediction="defect", score=.95,
                         overrideHistory=history))


def _opinion(rev=3, **changes):
    # J2 (fx-verdict-6, 118fc10ac): an agreement is stored with the value agreed with; one without a verdict of its
    # own is no agreement. The agreement here is stored as the product stores it now.
    key = f"second/inspection/run-1/{rev}"
    check = dict(id=key, item=key, kind="second", source="inspection", action="agree", run="run",
                 photoId="1", firstReviewer="first", decision="NG", verdict="NG", who="second", at="2026-01-01T00:04:00Z")
    return {key: dict(check, **changes)}


@pytest.mark.parametrize("source", ["run", "watch"])
def test_fitting_requires_a_second_person_on_the_latest_revision(tmp_path, source):
    with ledger.connection(tmp_path) as db:
        _confirm_duplicate(db, "prior", "OK", "2026-01-01T00:00:00Z", "2026-01-01T00:01:00Z")
        _reviewed_photo(db, source=source)
        state = dict(secondCheckPercent=100)
        for opinions in ({}, _opinion(1), _opinion(who="first"), _opinion(action="disagree"),
                         _opinion(at="2026-01-01T00:02:00Z"), _opinion(decision="OK")):
            state["reviewResults"] = opinions
            # Do not fall back to a superseded human label when the last one is still under review.
            assert cal.confirmed_rows(db, "model", {"good"}, state) == ([], 0)
        for valid in ({}, dict(secondCheckPercent=100, reviewResults=_opinion())):
            rows, other = cal.confirmed_rows(db, "model", {"good"}, valid)
            assert not other and [r["truth"] for r in rows] == ["NG"]
        # A line API decision has no second-person run queue.
        _reviewed_photo(db, source="api")
        assert cal.confirmed_rows(db, "model", {"good"}, state)[0][0]["truth"] == "NG"


def test_calibration_excludes_pending_checks_without_revealing_scores_or_reusing_a_preview(server, monkeypatch, tmp_path):
    from backend.api.v2 import routing_forecast, store

    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    url = f"/api/v2/projects/{pid}/models/model/calibration"
    total = _seed_confirmed(project, "model")
    with store.transaction(project) as state:
        state.update(secondCheckPercent=100, reviewResults=_opinion(1))
    with ledger.connection(store.v2_dir(project)) as db:
        _reviewed_photo(db)
    shown = api.get(url).json()
    assert shown["confirmed"] == total and shown["excludedByReview"] == 1
    assert shown["confirmedRejectCandidates"] == 60 and shown["confirmedDefects"] == 30
    assert shown["before"]["held"]["photos"] == total
    gate = dict(normalLabel="good", effectiveThreshold=.998)
    assert routing_forecast.field_batch(project, "model", state, gate, 100)["photos"] == total
    with store.transaction(project) as state:
        state["reviewResults"].update(_opinion())
    updated = api.get(url).json()
    assert updated["confirmed"] == total + 1 and updated["excludedByReview"] == 0
    assert updated["confirmedRejectCandidates"] == 61 and updated["confirmedDefects"] == 31
    assert updated["proposed"] == shown["proposed"] and updated["previewRevision"] != shown["previewRevision"]
    assert api.post(url, json=_approval(shown, "확인 중에 두 번째 판정 도착")).status_code == 409
    assert routing_forecast.field_batch(project, "model", state, gate, 100)["photos"] == total + 1

    with ledger.connection(store.v2_dir(project)) as db:
        _confirm_duplicate(db, "tie", "OK", "2026-01-01T00:00:00Z", "2026-01-01T00:03:00Z")
    with store.transaction(project) as state:
        state["reviewResults"].clear()
    redacted = api.get(url).json()
    assert redacted["confirmed"] == total and not redacted["conflictDetails"] and not redacted["canApply"]
    with store.transaction(project) as state:
        state["reviewResults"].update(_opinion())
    conflict = api.get(url).json()
    assert conflict["conflictPhotos"] == 1 and len(conflict["conflictDetails"][0]) == 2


def test_copied_confirmation_without_source_column_cannot_fit_a_cutoff(tmp_path):
    at = "2026-01-01T00:01:00Z"
    with ledger.connection(tmp_path) as db:
        _confirm_duplicate(db, "direct", "NG", at, at)
        _confirm_duplicate(db, "copy", "OK", at, "2026-01-01T00:02:00Z")
        db.execute("""update mes.decisions set body=json_set(body,
            '$.carriedDecision', json_object('decision','OK','sourceRun','old')) where id='copy'""")
        rows, excluded = cal.confirmed_rows(db, "model", {"good"}, {})
        assert not excluded and [row["truth"] for row in rows] == ["NG"]


def test_copied_reject_does_not_dilute_sampled_overturns(tmp_path):
    with ledger.connection(tmp_path) as db:
        direct, copy = [_sampled_reject(db, config(), key) for key in ("a", "b")]
        confirm(db, direct, "OK")
        copy["carriedDecision"] = dict(sourceRun="old", decision="NG")
        confirm(db, copy, "NG")
        assert cal.sampled_rejects(db, "m", 0) == (1, 1)


def test_calibration_orders_confirmations_across_time_zones_and_pins_the_chosen_revision(tmp_path):
    import hashlib

    early, late = "2026-01-01T00:01:00Z", "2026-01-01T00:02:00Z"
    with ledger.connection(tmp_path) as db:
        _confirm_duplicate(db, "later-intake", "OK", late, "2026-01-01T09:03:00+09:00")
        _confirm_duplicate(db, "first-intake", "NG", early, "2026-01-01T00:03:00.000001Z")
        original = hashlib.sha256()
        rows, excluded = cal.confirmed_rows(db, "model", {"good"}, {}, revision=original)
        assert excluded == 0 and len(rows) == 1 and rows[0]["truth"] == "NG"
        _confirm_duplicate(db, "first-intake", "NG", early, "2026-01-01T00:04:00Z", 3)
        updated = hashlib.sha256()
        assert cal.confirmed_rows(db, "model", {"good"}, {}, revision=updated)[0][0]["truth"] == "NG"
        assert updated.digest() != original.digest()
        _confirm_duplicate(db, "later-intake", "OK", late, "2026-01-01T00:05:00Z", 2)
        assert cal.confirmed_rows(db, "model", {"good"}, {})[0][0]["truth"] == "OK"


@pytest.mark.parametrize("stamp", ["2026-01-01T09:04:00+09:00", None])
def test_ambiguous_duplicate_cannot_release_calibration(server, monkeypatch, tmp_path, stamp):
    from backend.api.v2 import store

    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    url = f"/api/v2/projects/{pid}/models/model/calibration"
    _seed_confirmed(project, "model")
    initial = api.get(url).json()
    first = "2026-01-01T00:01:00Z"
    # The one without a time is the reject: a good that does not say when it was given is no confirmation at all.
    dated, other = ("NG", "OK") if stamp else ("OK", "NG")
    with ledger.connection(store.v2_dir(project)) as db:
        _confirm_duplicate(db, "a", dated, first, "2026-01-01T00:04:00Z")
        _confirm_duplicate(db, "b", other, "2026-01-01T00:02:00Z", stamp)
    blocked = api.get(url).json()
    assert blocked["available"] and not blocked["ready"] and not blocked["canApply"]
    assert blocked["passReason"] == "conflicting_confirmations" and not blocked.get("proposed")
    assert blocked["conflictPhotos"] == 1
    first_conflict, = blocked["conflictDetails"]
    early, late = first_conflict
    assert early == dict(name="검사 a.png", verdict=dated, confirmedAt="2026-01-01T00:04:00+00:00",
                         prediction="good", score=.999, runId=None, rowId=None)
    assert late == dict(early, name="검사 b.png", verdict=other, confirmedAt=early["confirmedAt"] if stamp else None)
    assert api.post(url, json=_approval(initial, "확인 순서 불명")).status_code == 409
    assert not api.get(url).json()["history"]
    with ledger.connection(store.v2_dir(project)) as db:
        _confirm_duplicate(db, "b", "NG", first, "2026-01-01T00:07:00Z", 3)
    recovered = api.get(url).json()
    assert recovered["ready"] and recovered["confirmedDefects"] == initial["confirmedDefects"] + 1
    assert recovered["proposed"]["passCutoff"] == .9991
    assert recovered["conflictPhotos"] == 0 and not recovered["conflictDetails"]


@pytest.mark.parametrize("damage", [
    dict(policy="damaged"), dict(policy=[]), dict(policy=dict(inspectionRegion="damaged")),
    dict(policy=dict(inspectionRegion=[])), dict(policy=dict(inspectionRegion=dict(revision=1))),
    # Written into the database: the store is not asked to keep an assignment nobody can interpret.
    "'$.fieldAssignment',json_object('key','damaged')", "'$.fieldAssignment','damaged'",
    # Every version wrote the key and the settings into one (J3-12): an empty object is damaged, and not an older record.
    "'$.fieldAssignment',json_object()"], ids=str)
def test_a_reject_whose_region_cannot_be_read_stops_the_proposal_and_is_named(server, monkeypatch, tmp_path, damage):
    """Leaving it out would hide a defect above the present pass line from the fit."""
    from backend.api.v2 import routing_forecast, store

    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    url = f"/api/v2/projects/{pid}/models/model/calibration"
    total = _seed_confirmed(project, "model")
    initial = api.get(url).json()
    assert initial["proposed"]["passCutoff"] == initial["current"]["passCutoff"] < .999
    at = "2026-01-01T00:01:00Z"

    def confirmed(identifier, when, **kept):
        with ledger.connection(store.v2_dir(project)) as db:
            ledger.save(db, say(dict(decisionId=identifier, modelId="model", time=at, photoHash="escaped",
                                     name=f"검사 {identifier}.png", modelVerdict="REVIEW", prediction="good", score=.999,
                                     **kept), "NG", when))

    if isinstance(damage, dict):
        confirmed("a", at, **damage)
    else:
        confirmed("a", at)
        with ledger.connection(store.v2_dir(project)) as db:
            db.execute(f"update mes.decisions set body=json_set(body,{damage}) where id='a'")
    blocked = api.get(url).json()
    assert blocked["available"] and not blocked["ready"] and not blocked["canApply"] and not blocked.get("proposed")
    assert blocked["passReason"] == "conflicting_confirmations" and blocked["confirmed"] == total
    assert blocked["conflictPhotos"] == 1 and blocked["excludedByRegion"] == 0
    assert blocked["conflictDetails"] == [[dict(name="검사 a.png", verdict="NG", prediction="good", score=.999,
                                               confirmedAt="2026-01-01T00:01:00+00:00", runId=None, rowId=None)]]
    refused = api.post(url, json=_approval(initial, "읽을 수 없는 기록"))
    assert refused.status_code == 409 and not api.get(url).json()["history"]
    gate = dict(normalLabel="good", effectiveThreshold=.998)
    assert routing_forecast.field_batch(project, "model", store.read_state(project), gate, 0) is None
    # An earlier sound record does not speak for it. The photo inspected again and decided later does.
    confirmed("b", "2026-01-01T00:00:30Z")
    assert api.get(url).json()["conflictPhotos"] == 1
    confirmed("b", "2026-01-01T00:02:00Z")
    settled = api.get(url).json()
    assert settled["conflictPhotos"] == 0 and settled["confirmedDefects"] == initial["confirmedDefects"] + 1
    assert settled["proposed"]["passCutoff"] == .9991


@pytest.mark.parametrize("kept", [{}, dict(fieldAssignment=None)], ids=str)
def test_a_record_without_a_field_unit_is_older_and_not_damaged(tmp_path, kept):
    with ledger.connection(tmp_path) as db:
        ledger.save(db, say(dict(decisionId="a", modelId="model", time="2026-01-01T00:01:00Z", photoHash="a", name="a.png",
                                 modelVerdict="REVIEW", prediction="good", score=.9, **kept), "NG", "2026-01-01T00:01:00Z"))
        conflicts = set()
        rows, excluded = cal.confirmed_rows(db, "model", {"good"}, {}, conflicts=conflicts)
        assert [row["truth"] for row in rows] == ["NG"] and not excluded and not conflicts


@pytest.mark.parametrize("damage", ["'$.policy','damaged'", "'$.fieldAssignment',json_object('key','damaged')"])
def test_an_unreadable_region_waiting_for_a_second_person_blocks_without_showing_the_first_verdict(tmp_path, damage):
    with ledger.connection(tmp_path) as db:
        _reviewed_photo(db)
        db.execute(f"update mes.decisions set body=json_set(body,{damage})")
        for opinions, shown in (({}, {}), (_opinion(), {"duplicate": ["run-1"]})):
            conflicts, samples = set(), {}
            state = dict(secondCheckPercent=100, reviewResults=opinions)
            assert cal.confirmed_rows(db, "model", {"good"}, state, conflicts=conflicts, samples=samples) == ([], 0)
            assert conflicts == {"duplicate"} and samples == shown


@pytest.mark.parametrize("damage", ["'$.fieldAssignment',json_object('key','damaged')", "'$.fieldAssignment',json_object()"])
@pytest.mark.parametrize("percent", [0, 100])
@pytest.mark.parametrize("source", ["run", "api"])
def test_a_good_whose_field_unit_is_damaged_is_never_a_confirmation(tmp_path, source, percent, damage):
    """``awaits_second`` says that nobody's word is missing: that names the photo, and lets the good in nowhere."""
    at = "2026-01-01T00:03:00Z"
    with ledger.connection(tmp_path) as db:
        ledger.save(db, say(dict(decisionId="run-1", time=at, modelId="model", source=source, runId="run", rowId=1, name="a.png",
                                 photoHash="a", verdict="합격", initialVerdict="재검", modelVerdict="REVIEW", prediction="good", score=.95),
                            "OK", at))
        check = _opinion(1, decision="OK", verdict="OK")
        state = dict(secondCheckPercent=percent, reviewResults=check)
        assert [row["truth"] for row in cal.confirmed_rows(db, "model", {"good"}, state)[0]] == ["OK"]
        db.execute(f"update mes.decisions set body=json_set(body,{damage})")
        conflicts, samples = set(), {}
        assert cal.confirmed_rows(db, "model", {"good"}, state, conflicts=conflicts, samples=samples) == ([], 0)
        assert conflicts == {"a"} and samples == {"a": ["run-1"]}
        if source == "run" and percent:   # and the word that is missing as well keeps the photo unnamed
            samples.clear()
            assert cal.confirmed_rows(db, "model", {"good"}, dict(state, reviewResults={}), conflicts=conflicts, samples=samples)[0] == []
            assert samples == {}


def test_conflict_samples_are_bounded_and_point_only_to_available_runs(server, monkeypatch, tmp_path):
    from backend.api.v2 import store

    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    url = f"/api/v2/projects/{pid}/models/model/calibration"
    at = "2026-01-01T00:01:00Z"
    directory = store.v2_dir(project)
    run = "1" * 32
    root = directory / "inspections" / run
    root.mkdir(parents=True)
    (root / "run.sqlite").touch()
    with ledger.connection(directory) as db:
        for i in range(21):
            for j, score in enumerate([.6, .6, .7, .8]):
                ledger.save(db, say(dict(decisionId=f"{i:02}-{j}", modelId="model", time=at, photoHash=str(i),
                                         runId=run if not j else "..", rowId=j + 1, name=f"대상 {i}.png",
                                         modelVerdict="REVIEW", prediction="good", score=score), "OK", at))
    blocked = api.get(url).json()
    assert not blocked["ready"] and blocked["conflictPhotos"] == 21
    assert len(blocked["conflictDetails"]) == 20
    for a, b in blocked["conflictDetails"]:
        assert a["name"] == b["name"] and (a["score"], b["score"]) == (.6, .7)
        assert (a["runId"], a["rowId"]) == (run, "1")
        assert b["runId"] is None and b["rowId"] is None
    (root / "run.sqlite").unlink()
    assert not api.get(url).json()["conflictDetails"][0][0]["runId"]


@pytest.mark.parametrize("confirmed", [True, False])
def test_apply_binds_a_reconfirmation_but_tolerates_unreviewed_intake(server, monkeypatch, tmp_path, confirmed):
    from backend.api.v2 import store

    _, api, pid, project = _classifier_project(server, monkeypatch, tmp_path)
    url = f"/api/v2/projects/{pid}/models/model/calibration"
    _seed_confirmed(project, "model")
    shown = api.get(url).json()
    original = cal.proposal

    def concurrent(*args, **kwargs):
        result = original(*args, **kwargs)
        monkeypatch.setattr(cal, "proposal", original)
        with ledger.connection(store.v2_dir(project)) as db:
            item = json.loads(db.execute("select body from mes.decisions where id='seed-0'").fetchone()[0])
            if confirmed:
                at = datetime.now(timezone.utc).isoformat()
                say(item, "OK", at, revision=3)
            else:
                item.update(decisionId="intake", photoHash="intake", overrideHistory=[], humanVerdict=None)
            ledger.save(db, item)
        return result

    monkeypatch.setattr(cal, "proposal", concurrent)
    applied = api.post(url, json=_approval(shown, "사진과 기준 대조"))
    current = api.get(url).json()
    assert current["confirmed"] == shown["confirmed"]
    if confirmed:
        assert applied.status_code == 409 and applied.json()["code"] == "calibration_changed"
        assert not current["history"] and current["current"] == shown["current"]
        assert current["proposed"] == shown["proposed"] and current["previewRevision"] != shown["previewRevision"]
    else:
        assert applied.status_code == 200 and current["current"] == shown["proposed"]
        assert len(current["history"]) == 1
