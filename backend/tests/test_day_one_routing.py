"""Day-one routing: while automatic pass is held only pass candidates go to a person.

A photo the model rejects by the rule the model report uses stays a reject (a configurable share is still sampled for
a person), an uncertain photo goes to a person, and nothing turns a held pass into a pass. The parity tests compare
the model report's operating verdict with the inspection's verdict photo by photo for every inspection method.
"""
from __future__ import annotations

import io
import itertools
import json
import time
from pathlib import Path

import pytest
from PIL import Image

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import field_evidence as evidence
from backend.api.v2 import verdict
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import save_good_label, seen, create, png, server  # noqa: F401  (fixtures)
from backend.tests.test_field_evidence import config, confirm


def assign(db, cfg, ident, *, passed=False, rejected=False, group=None):
    assignment = evidence.assign(db, cfg, ident, group, "run", None, False, passed, photo_score=.9, rejected=rejected)
    number, = db.execute("select count(*)+1 from mes.decisions").fetchone()
    item = dict(decisionId=ident, time=ident, modelId="m", reasons=[], photoHash=ident, overrideHistory=[],
                fieldAssignment=assignment, runId="run", rowId=number)
    ledger.save(db, item)
    return item


def with_percent(cfg, percent):
    return dict(cfg, percent=percent)


# ---------------------------------------------------------------- streams and routing

def test_held_reject_stands_and_a_sample_goes_to_a_person(tmp_path):
    cfg = config(n=12)
    with ledger.connection(tmp_path) as db:
        none = [assign(db, with_percent(cfg, 0), f"a{i:03}", rejected=True) for i in range(40)]
        every = [assign(db, with_percent(cfg, 100), f"b{i:03}", rejected=True) for i in range(5)]
        some = [assign(db, with_percent(cfg, 5), f"c{i:03}", rejected=True) for i in range(400)]
    assert all(i["fieldAssignment"]["stream"] == "rejected" and not i["fieldAssignment"]["sampled"] for i in none)
    assert all(i["fieldAssignment"]["sampled"] for i in every)
    share = sum(i["fieldAssignment"]["sampled"] for i in some) / len(some)
    assert .01 < share < .10  # about 5 %
    routed = [evidence.route("NG", i["fieldAssignment"]) for i in none + every]
    assert [r["verdict"] for r in routed] == ["NG"] * 40 + ["REVIEW"] * 5
    assert {r.get("reason") for r in routed[40:]} == {"reject_sample"} and routed[-1]["sampleOf"] == "NG"


def test_the_same_photo_draws_the_same_way(tmp_path):
    cfg = with_percent(config(n=12), 50)
    with ledger.connection(tmp_path) as db:
        first = [assign(db, cfg, f"p{i:02}", rejected=True)["fieldAssignment"]["sampled"] for i in range(30)]
        again = [evidence.assign(db, cfg, f"p{i:02}", None, "run", None, False, False, rejected=True)["sampled"]
                 for i in range(30)]
    assert first == again and any(first) and not all(first)


def test_pass_candidates_stay_held_after_rejects(tmp_path):
    cfg = with_percent(config(n=12), 100)
    with ledger.connection(tmp_path) as db:
        for i in range(10):
            assign(db, cfg, f"r{i}", rejected=True)
        candidate = assign(db, cfg, "pass", passed=True)["fieldAssignment"]
    # A held-period reject does not open the gate: the candidate is held, not drawn as unsampled.
    assert candidate["stream"] == "held" and candidate["suspended"]
    assert evidence.route("REVIEW", candidate, held_good=True) == dict(
        verdict="REVIEW", heldModelGood=True, reason="pass_candidate_held")


@pytest.mark.usefixtures("opened_release")
def test_reinspection_explains_an_inherited_review_after_the_gate_opens(tmp_path):
    from backend.api.v2.decision_reasons import reason_message

    from backend.tests.test_field_evidence import seed_catches

    shared = config()
    cfg = with_percent(shared, 0)
    opened = cfg
    with ledger.connection(tmp_path) as db:
        before = assign(db, cfg, "before", passed=True, group="same")["fieldAssignment"]
        # Only independent field evidence opens the gate (a manager release no longer does), so open it that way.
        seed_catches(db, shared, 97)
        repeated = evidence.assign(db, opened, "before", None, "run", None, False, True)
        paired = evidence.assign(db, opened, "paired", "same", "run", None, False, True)
        fresh = evidence.assign(db, opened, "new", None, "run", None, False, True)
    assert evidence.route("OK", before)["reason"] == "pass_candidate_held"
    assert repeated["stream"] == "held" and not repeated["newBundle"] and not repeated["suspended"]
    assert not repeated["automaticPass"]
    assert evidence.route("OK", repeated) == dict(verdict="REVIEW", heldModelGood=False, reason="inherited_review")
    assert "같은 사진" in reason_message("inherited_review")
    # Another photo under the same number may be another part: it has a draw of its own (0% here).
    assert paired["stream"] == "unsampled" and not paired["newBundle"] and paired["automaticPass"]
    assert fresh["automaticPass"] and evidence.route("OK", fresh) is None


def test_nothing_turns_a_held_photo_into_a_pass():
    base = dict(wouldPass=True, reason="miss_bound_exceeded")
    for stream, suspended, sampled, model, held_good, would in itertools.product(
            ("held", "audit", "unsampled", "rejected"), (True,), (None, False, True), ("OK", "NG", "REVIEW", None),
            (True, False), (True, False)):
        assignment = dict(base, stream=stream, suspended=suspended, wouldPass=would,
                          **({} if sampled is None else {"sampled": sampled}))
        routed = evidence.route(model, assignment, held_good=held_good)
        final = (routed or {}).get("verdict", model)
        assert final != "OK", (stream, sampled, model, held_good, would)


def test_reasons_name_the_photo_not_the_policy():
    held = dict(stream="held", suspended=True, wouldPass=True, reason="miss_bound_exceeded")
    assert evidence.route("REVIEW", held)["reason"] == "pass_candidate_held"
    uncertain = dict(held, wouldPass=False)
    assert "reason" not in evidence.route("REVIEW", uncertain)  # the model's own reason is kept
    audit = dict(stream="audit", suspended=False, wouldPass=True, reason=None)
    assert evidence.route("OK", audit)["reason"] == "audit_sample"
    overdue = dict(held, reason="overdue_audit")
    assert evidence.route("REVIEW", overdue)["reason"] == "overdue_audit"
    opened = dict(stream="unsampled", suspended=False, wouldPass=True, reason=None)
    assert evidence.route("REVIEW", opened, held_good=True)["verdict"] == "OK"
    assert evidence.route("NG", opened) is None


def test_unconfirmed_rejects_neither_count_nor_wait_and_confirmed_ones_count(tmp_path):
    cfg = with_percent(config(n=12), 0)
    with ledger.connection(tmp_path) as db:
        rejects = [assign(db, cfg, f"r{i:02}", rejected=True, group=f"part-r{i}") for i in range(6)]
        later = assign(db, cfg, "z-pass", passed=True, group="part-z")
        confirm(db, later, "NG")
        assert evidence.read(db, cfg["key"])["missed"] == 1
        assert evidence.read(db, cfg["key"])["caught"] == 0
        for item in rejects[:3]:
            confirm(db, item, "NG")
        confirm(db, rejects[3], "OK")  # a wrong reject: noticed, not a miss
        totals = evidence.summarize(evidence.assignments(db, cfg["key"]))
        stored = evidence.read(db, cfg["key"])
    assert totals["caught"] == 3 and totals["missed"] == 1 and totals["waitingForReview"] is None
    assert (stored["caught"], stored["missed"]) == (totals["caught"], totals["missed"])


def test_an_unreviewed_pass_candidate_still_blocks_later_confirmed_rejects(tmp_path):
    cfg = with_percent(config(n=12), 0)
    with ledger.connection(tmp_path) as db:
        assign(db, cfg, "a-pass", passed=True, group="part-a")
        reject = assign(db, cfg, "b-reject", rejected=True, group="part-b")
        confirm(db, reject, "NG")
        totals = evidence.read(db, cfg["key"])
    assert totals["caught"] == 0 and totals["waitingForReview"] is not None


def test_report_rule_is_the_inspection_rule():
    for decision, held in itertools.product(("OK", "NG", "REVIEW", None), (True, False)):
        assert verdict.routed(decision, held) == ("REVIEW" if decision == "OK" and held else decision)


# ---------------------------------------------------------------- photo-by-photo parity

def _image(shade):
    return png(shade)


def _shade(image):
    return image.getpixel((5, 5))[0]  # png() marks pixel (0, 0)


class FakeClassifier:
    def __init__(self, root, outputs, cutoff=.998):
        self.root = root
        self.outputs = outputs
        self.metadata = {"classes": ["defect", "good"], "passGate": {"normalClass": "good", "cutoff": cutoff}}

    def predict(self, image):
        return self.outputs[_shade(image)]

    def validation_scores(self):
        return [["good", "good", .9999], ["defect", "defect", .99]]


class FakeDetector:
    def __init__(self, outputs, root):
        self.outputs, self.root, self.meta, self.overflow_score = outputs, root, {"confidence": .6}, None

    def predict(self, image, minimum_score=0.):
        score = self.outputs[_shade(image)]
        return [] if score is None or score < minimum_score else [
            dict(id="1", cls="scratch", x=1, y=1, w=4, h=4, confidence=score)]

    def evaluation_rows(self, cohort):
        assert cohort == "val"
        return json.loads((self.root / "getitune-input.json").read_text())

    def saved_evaluation(self, threshold=None):
        return {"perClass": {}, "validationScores": self.rows}


def _project(app, pid):
    from backend.tests.test_operating_model import _project as load
    return load(app, pid)


def _held_project(server, monkeypatch, task, percent=0, *, model_id="model"):  # noqa: F811
    from backend.api.v2 import inspection, model_manifests, store
    app, api = server
    pid = create(api, "판정 대조 " + task, task=task)
    project = _project(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, model_id, "training", last_state="done")
        state["fieldAuditPercent"] = percent
    from backend.tests.test_operating_model import mark_designated
    mark_designated(app.state.project_dir, pid, model_id)
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection.carry, "runtime_identity", lambda *args: "runtime")
    monkeypatch.setattr(model_manifests, "model_state", lambda *args: {"photos": {"t": {"sha256": "a" * 64}}})
    monkeypatch.setattr(inspection.designation, "stored_pass_facts", lambda *_: {"split": "test", "defects": 30, "missed": 0})
    return app, api, pid, _project(app, pid)


def _inspect(api, pid, photos):
    base = f"/api/v2/projects/{pid}"
    files = [("files", (name, data, "image/png")) for name, data in photos]
    started = api.post(base + "/models/model/inspections/upload", files=files)
    assert started.status_code == 202, started.text
    run = base + "/inspections/" + started.json()["id"]
    for _ in range(400):
        status = api.get(run).json()
        if status["state"] in ("completed", "needs_review", "failed", "aborted"):
            break
        time.sleep(.05)
    assert status["state"] in ("completed", "needs_review"), status
    rows = api.get(run + "/photos?limit=500").json()["items"]
    return {row["name"]: row for row in rows}


def _operating(row):
    """The inspection's verdict before the random reject sample (a sampled reject keeps sampleOf='NG')."""
    return row.get("sampleOf") or row["verdict"]


CLASSIFIED = {  # shade: (truth, (prediction, confidence))
    10: ("good", ("good", .9999)),     # pass candidate
    20: ("good", ("good", .99)),       # below the pass cutoff
    30: ("defect", ("defect", .9999)),  # confident reject
    40: ("defect", ("defect", .55)),   # below the reject cutoff
    50: ("defect", ("good", .9999)),   # a miss at the cutoff: still only a pass candidate
    60: ("good", ("defect", .91)),     # over-rejection
    70: ("good", ("good", .9996)),     # passes the training cutoff, not a stricter project cutoff
}


@pytest.mark.parametrize(("extra", "engine", "reason", "remedy"), [
    ("dent", "frozen_classifier", "more_than_two_labels", "fast_classifier"),
    (None, "getitune", "trained_from_nothing", "fast_classifier"),
])
def test_a_held_pass_of_a_model_without_a_cutoff_is_not_promised_a_pass(
        server, monkeypatch, tmp_path, extra, engine, reason, remedy):  # noqa: F811
    """The photo, its record, the table, the report and the forecast give the one answer (S478)."""
    from backend.api.v2 import decision_reasons, inspection
    import backend.engine.getitune_runtime as runtime_module
    app, api, pid, project = _held_project(server, monkeypatch, "classification")
    for name in ("good", "defect", *([extra] if extra else [])):
        api.post(f"/api/v2/projects/{pid}/labels", json={"name": name})
    assert save_good_label(api, f"/api/v2/projects/{pid}", "good").status_code == 200
    root = tmp_path / "model"
    root.mkdir()
    fake = FakeClassifier(root, {10: ("good", 1.), 20: ("good", .9999), 40: ("defect", .55)}, cutoff=None)
    fake.metadata.update(engine=engine, pretrained=False, classes=["defect", "good", *([extra] if extra else [])])
    monkeypatch.setattr(runtime_module, "classifier", lambda *args, **kwargs: fake)
    monkeypatch.setattr(inspection, "classifier", lambda *args, **kwargs: fake)
    rows = _inspect(api, pid, [(f"{shade}.png", _image(shade)) for shade in (10, 20, 40)])
    sentence = decision_reasons.NEVER_OPENS[reason]
    held, unsure = rows["10.png"], rows["40.png"]
    # The recorded code stays: the rules about held passes read it.
    assert held["reason"] == held["reasonCode"] == "pass_candidate_held"
    assert held["passHoldReason"] == reason and held["reasonMessage"] == sentence
    # Without a cutoff the threshold is 100%, so any other confidence is "low". What holds the photo is the model.
    assert rows["20.png"]["reason"] == "low_confidence" and rows["20.png"]["passHoldReason"] == reason
    assert rows["20.png"]["reasonMessage"] == sentence
    # A photo the model called a defect without being sure is the ordinary case.
    assert unsure["reason"] == "low_confidence" and unsure["passHoldReason"] is None
    assert unsure["reasonMessage"] == decision_reasons.MESSAGES["low_confidence"]
    base = f"/api/v2/projects/{pid}"
    run = base + "/inspections/" + api.get(base + "/inspections").json()["items"][0]["id"]
    policy = api.get(run).json()["policy"]
    assert (policy["noCutoffReason"], policy["cutoffRemedy"]) == (reason, remedy)
    assert sentence in api.get(run + "/results.csv").content.decode("utf-8-sig")
    record, = [r for r in api.get(base + "/decisions").json()["items"] if r["reasons"] == ["pass_candidate_held"]]
    assert record["reasonDetails"] == [dict(code="pass_candidate_held", message=sentence)]


@pytest.mark.parametrize("stricter", [None, .9998])
def test_classification_report_and_inspection_agree_photo_by_photo(server, monkeypatch, tmp_path, stricter):  # noqa: F811
    from backend.api.v2 import inspection, report_tables, store
    import backend.engine.getitune_runtime as runtime_module
    app, api, pid, project = _held_project(server, monkeypatch, "classification")
    for name in ("good", "defect"):
        api.post(f"/api/v2/projects/{pid}/labels", json={"name": name})
    patch = {"normalLabel": "good"} if stricter is None else {"normalLabel": "good", "reviewThreshold": stricter}
    assert api.patch(f"/api/v2/projects/{pid}", headers=seen(api, f"/api/v2/projects/{pid}"), json=patch).status_code == 200
    root = tmp_path / "model"
    root.mkdir()
    fake = FakeClassifier(root, {shade: out for shade, (_, out) in CLASSIFIED.items()})
    monkeypatch.setattr(runtime_module, "classifier", lambda *args, **kwargs: fake)
    monkeypatch.setattr(inspection, "classifier", lambda *args, **kwargs: fake)
    state = dict(store.metadata(project)[0], photos={})
    policy = inspection.run_policy(project, "model", state)
    assert policy["automaticPassSuspended"] and policy["defectThreshold"] == .6
    assert policy["reviewThreshold"] == (stricter or .998)
    entry = {"evaluation": {"predictionRows": [dict(name=f"{shade}.png", truth=truth, prediction=out[0], confidence=out[1])
                                               for shade, (truth, out) in CLASSIFIED.items()]}}
    report, known = report_tables.rows_for_model(project, "model", {}, entry, state, policy)
    assert known
    inspected = _inspect(api, pid, [(f"{shade}.png", _image(shade)) for shade in CLASSIFIED])
    assert {r["name"]: r["verdict"] for r in report} == {name: _operating(row) for name, row in inspected.items()}
    assert inspected["30.png"]["verdict"] == "NG" and inspected["60.png"]["verdict"] == "NG"
    stopped, known = report_tables.rows_for_model(project, "model", {}, entry, state,
                                                  dict(policy, automaticRejectHeld=True))
    assert known and all(r["verdict"] == "REVIEW" for r in stopped)
    assert [r["verdictAtThreshold"] for r in stopped] == [r["verdictAtThreshold"] for r in report]
    assert "자동 불합격 중지" in dict(report_tables.policy_rows(dict(policy, automaticRejectHeld=True),
                                                           str, "classification"))["판정 기준"]
    assert inspected["10.png"]["reason"] == "pass_candidate_held"
    assert inspected["20.png"]["reason"] == "low_confidence" and inspected["40.png"]["reason"] == "low_confidence"
    assert inspected["70.png"]["reason"] == ("low_confidence" if stricter else "pass_candidate_held")
    assert not any(row["verdict"] == "OK" for row in inspected.values())

    # Replaying today's policy still reads the original test photos and class names. The two normal
    # labels can exchange roles with no change to the confusion matrix or even the total review count.
    save_good_label(api, f"/api/v2/projects/{pid}", "defect").raise_for_status()
    live = dict(store.metadata(project)[0], photos={})
    current = inspection.run_policy(project, "model", live)
    assert current["normalLabel"] == "defect" and current["automaticPassSuspended"]
    replay, known = report_tables.rows_for_model(project, "model", {}, entry, state, current)
    assert known
    changed = _inspect(api, pid, [(f"{shade}.png", _image(shade)) for shade in CLASSIFIED])
    assert {r["name"]: r["verdict"] for r in replay} == {name: _operating(row) for name, row in changed.items()}
    assert all(r["defective"] == (r["truth"] != "defect") for r in replay)
    assert replay[0]["verdict"] == "NG" and replay[2]["verdict"] == "REVIEW"
    assert state["normal_label"] == "good" and entry["evaluation"]["predictionRows"][0]["truth"] == "good"
    unknown, known = report_tables.rows_for_model(project, "model", {}, entry, state,
                                                  dict(current, normalLabel="unknown"))
    assert not known and all(r["verdict"] is None and r["defective"] is None for r in unknown)


DETECTED = {11: (False, None), 21: (False, .2), 31: (True, .95), 41: (True, .5), 51: (True, .1), 61: (False, .7)}


def test_detection_report_and_inspection_agree_photo_by_photo(server, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import inspection, report_tables, store
    import backend.engine.getitune_detection as detection_module
    import backend.api.v2.localization_gate as gate
    app, api, pid, project = _held_project(server, monkeypatch, "detection")
    root = tmp_path / "detector"
    root.mkdir()
    detector = FakeDetector({shade: score for shade, (_, score) in DETECTED.items()}, root)
    detector.rows = [(defect, score, None) for defect, score in DETECTED.values()]
    (root / "getitune-input.json").write_text(json.dumps({"rows": [
        [f"{shade}.png", int(defect), "val", f"p{shade}", f"{shade}.png"] for shade, (defect, _) in DETECTED.items()]}))
    monkeypatch.setattr(detection_module, "Detector", lambda *args, **kwargs: detector)
    monkeypatch.setattr(inspection, "Detector", lambda *args, **kwargs: detector)
    monkeypatch.setattr(gate, "policy", lambda *args, **kwargs: {"reviewAllNormal": True})
    monkeypatch.setattr(gate, "current", lambda *args, **kwargs: dict(
        config("model", n=12), threshold=.6, reviewAllNormal=True, fieldConfig=config("model", n=12),
        reason="miss_bound_exceeded", verified=False, autoOkOverride=None))
    result = dict(validationPolicy=verdict.detection_validation_policy(detector.rows, None, suspend=True),
                  mistakes=[], totalPhotos=len(DETECTED))
    report = report_tables.detection_rows(project, "model", result)
    assert {r["name"]: r["score"] for r in report} == {
        f"{shade}.png": score for shade, (_, score) in DETECTED.items()
    }
    inspected = _inspect(api, pid, [(f"{shade}.png", _image(shade)) for shade in DETECTED])
    assert {r["name"]: r["verdict"] for r in report} == {name: _operating(row) for name, row in inspected.items()}
    assert inspected["31.png"]["verdict"] == inspected["61.png"]["verdict"] == "NG"
    assert inspected["41.png"]["verdict"] == "REVIEW" and not any(r["verdict"] == "OK" for r in inspected.values())


def _fake_predict(monkeypatch, outputs):
    from backend.api.v2 import inspection

    def predict(request, project, model_id, data, name, **kwargs):
        with Image.open(io.BytesIO(data)) as image:
            return dict(outputs[_shade(image.convert("RGB"))], modelId=model_id, name=name)
    monkeypatch.setattr(inspection.routes, "_predict", predict)
    # The faked prediction is the engine: the stand-in model has no folder that could be opened before the first photo.
    monkeypatch.setattr(inspection, "open_runtime", lambda *_: None)


def _fake_policy(monkeypatch, threshold):
    from backend.api.v2 import inspection
    cfg = config("model", n=12)
    monkeypatch.setattr(inspection, "run_policy", lambda project, model, state: dict(
        fieldConfig=cfg, reviewThreshold=threshold, automaticPassSuspended=True,
        passCriterion={"facts": {"split": "test", "defects": 30, "missed": 0}, "rule": "stored_evaluation", "minimumDefects": 30}))


SEGMENTED = {12: (False, 0.), 22: (False, .2), 32: (True, .9), 42: (True, .5), 52: (False, .65)}


def test_segmentation_forecast_and_report_replay_changed_cutoff_but_preserve_the_saved_assessment(server, monkeypatch):
    from backend.api.v2 import inspection, model_manifests, report_tables, routing_forecast
    from backend.engine.segmentation_runtime import assessment

    _, _, _, project = _held_project(server, monkeypatch, "segmentation")
    rows = [dict(split="val", name=f"{shade}.png", defective=defect, score=score, perClass={})
            for shade, (defect, score) in SEGMENTED.items()]
    frozen = assessment(rows, .6, suspend=False)
    monkeypatch.setattr(inspection.routes, "model_results", lambda *_: frozen)
    monkeypatch.setattr(model_manifests, "model_state", lambda *_: {
        "jobs": {"model": {"manifestDigest": "digest"}}, "photos": {}, "review_threshold": .6,
    })
    monkeypatch.setattr(inspection, "freeze_policy", lambda *_: {"policy": {
        "reviewThreshold": .8, "automaticPassSuspended": True,
    }})
    *_, policy, report, known = report_tables.model_rows(None, project, "model")
    assert known and policy["reviewThreshold"] == .8 and policy["automaticPassSuspended"]
    assert [r["verdict"] for r in report] == ["REVIEW", "REVIEW", "NG", "REVIEW", "REVIEW"]
    assert [r["verdictAtThreshold"] for r in report] == ["OK", "OK", "NG", "OK", "REVIEW"]
    assert frozen["threshold"] == .6 and rows[-1]["verdict"] == "NG"
    estimate = routing_forecast.forecast(None, project, "model")
    assert estimate["held"] and estimate["evaluation"]["review"] == 4
    assert estimate["evaluation"]["rejected"] == 1
    monkeypatch.setattr(inspection, "freeze_policy", lambda *_: {"policy": None})
    *_, report, known = report_tables.model_rows(None, project, "model")
    assert not known and all(r["verdict"] is None for r in report)


def test_segmentation_report_and_inspection_agree_photo_by_photo(server, monkeypatch):  # noqa: F811
    from backend.api.v2 import report_tables, store
    from backend.engine.segmentation_runtime import assessment, decision
    app, api, pid, project = _held_project(server, monkeypatch, "segmentation")
    threshold = .6
    rows = [dict(name=f"{shade}.png", split="val", defective=defect, score=score, perClass={})
            for shade, (defect, score) in SEGMENTED.items()]
    assessment(rows, threshold, suspend=True)
    report, known = report_tables.rows_for_model(project, "model", {"photos": rows, "split": "val"}, {}, {}, {})
    outputs = {}
    for shade, (_, score) in SEGMENTED.items():
        raw, decided = decision(score, threshold, {"allowAutomaticPass": False})
        outputs[shade] = dict(regions=[dict(confidence=score, cls="crack")] if score else [], threshold=threshold,
                              verdictAtThreshold=raw, verdict=decided)
    _fake_predict(monkeypatch, outputs)
    _fake_policy(monkeypatch, threshold)
    inspected = _inspect(api, pid, [(f"{shade}.png", _image(shade)) for shade in SEGMENTED])
    assert known and {r["name"]: r["verdict"] for r in report} == {n: _operating(r) for n, r in inspected.items()}
    assert inspected["32.png"]["verdict"] == inspected["52.png"]["verdict"] == "NG"


ANOMALY = {13: ("good", .1), 23: ("good", .5), 33: ("defect", .9), 43: ("defect", .3), 53: ("good", .8)}


def test_anomaly_report_and_inspection_agree_photo_by_photo(server, monkeypatch):  # noqa: F811
    from backend.api.v2 import anomaly, report_tables
    app, api, pid, project = _held_project(server, monkeypatch, "anomaly")
    facts = dict(policyVersion=2, failThreshold=.7, passThreshold=.4, threshold=.4, reason="miss_bound_exceeded",
                 autoOkOverride=None)
    rows = [dict(name=f"{shade}.png", split="val", label=label, score=score, verdict=anomaly.decision(score, facts))
            for shade, (label, score) in ANOMALY.items()]
    report, known = report_tables.rows_for_model(project, "model", {"photos": rows, "split": "val"}, {}, {}, {})
    _fake_predict(monkeypatch, {shade: dict(score=score, regions=[], threshold=facts["threshold"],
                                            verdict=anomaly.decision(score, facts))
                                for shade, (_, score) in ANOMALY.items()})
    _fake_policy(monkeypatch, facts["threshold"])
    inspected = _inspect(api, pid, [(f"{shade}.png", _image(shade)) for shade in ANOMALY])
    assert known and {r["name"]: r["verdict"] for r in report} == {n: _operating(r) for n, r in inspected.items()}
    assert inspected["33.png"]["verdict"] == inspected["53.png"]["verdict"] == "NG"
    assert inspected["13.png"]["reason"] == "pass_candidate_held"


@pytest.mark.parametrize("score,upper,reason,expected", [
    (.81, None, "miss_bound_exceeded", "anomaly_no_reject"),
    (.4, .8, "low_confidence", "anomaly_review_band"),
    (.8, .8, "reject_sample", "reject_sample"),
    (.2, None, "pass_candidate_held", "pass_candidate_held"),
    (.41, None, "audit_sample", "audit_sample"),
    (.41, .8, "inspection_region_changed", "inspection_region_changed"),
    (None, None, "processing_failed", "processing_failed"),
])
def test_anomaly_band_explains_photo_without_overwriting_stronger_reasons(score, upper, reason, expected):
    import json
    from backend.api.v2 import anomaly, decision_reasons, inspection

    result = dict(verdict="REVIEW", score=score, passThreshold=.4, failThreshold=upper, reason=reason)
    assert anomaly.review_reason(result) == expected
    assert inspection.values({"result": json.dumps(result), "decision": None})["reason"] == expected
    assert expected in decision_reasons.MESSAGES


def test_good_only_forecast_replays_live_policy_without_claiming_uncertain_load(server, monkeypatch):
    from backend.api.v2 import inspection, model_manifests, report_tables, routing_forecast

    _, _, _, project = _held_project(server, monkeypatch, "anomaly")
    frozen = {"split": "test", "threshold": .5, "photos": [
        dict(split="test", label="good", score=.1, verdict="OK", verdictAtThreshold="OK") for _ in range(7)
    ]}
    monkeypatch.setattr(inspection.routes, "model_results", lambda *_: frozen)
    monkeypatch.setattr(model_manifests, "model_state", lambda *_: {
        "jobs": {"model": {"manifestDigest": "digest"}}, "photos": {}, "review_threshold": .5,
    })
    monkeypatch.setattr(inspection.routes, "_anomaly_data", lambda *_: (None, None, dict(
        threshold=.4, passThreshold=.4, failThreshold=None, policyVersion=3,
        reason="miss_bound_exceeded", autoOkOverride=None,
    )))
    *_, policy, rows, known = report_tables.model_rows(None, project, "model")
    assert known and policy["reviewThreshold"] == .4 and policy["defectThreshold"] is None
    assert all(r["verdictAtThreshold"] == "OK" and r["verdict"] == "REVIEW" for r in rows)
    assert frozen["photos"][0]["verdict"] == "OK"
    estimate = routing_forecast.forecast(None, project, "model")
    assert estimate["held"]
    counts = estimate["evaluation"]
    assert counts["review"] == 7 and not counts["passed"]
    assert counts["personShareLow"] == counts["personShareHigh"] == counts["personShare"] == 1
    daily = estimate["daily"]
    assert daily["toPersonLow"] == daily["toPerson"] == daily["toPersonHigh"] == daily["photos"]


@pytest.mark.parametrize("held,expected", [
    (True, ["REVIEW", "REVIEW", "NG", "REVIEW"]), (False, ["OK", "REVIEW", "NG", "REVIEW"]),
])
def test_anomaly_report_replays_both_edges_and_processing_failures(held, expected):
    from backend.api.v2.report_tables import rows_for_model

    result = {"photos": [dict(split="test", label="good", score=x, verdict="OK") for x in (.39, .4, .8, None)]}
    policy = dict(reviewThreshold=.4, defectThreshold=.8, automaticPassSuspended=held)
    rows, known = rows_for_model({"task": "anomaly"}, "model", result, {}, {}, policy)
    assert known and [r["verdict"] for r in rows] == expected


def test_every_reject_is_sampled_at_one_hundred_percent(server, monkeypatch):  # noqa: F811
    from backend.api.v2 import anomaly
    app, api, pid, project = _held_project(server, monkeypatch, "anomaly", percent=100)
    facts = dict(policyVersion=2, failThreshold=.7, passThreshold=.4, threshold=.4, reason="miss_bound_exceeded",
                 autoOkOverride=None)
    _fake_predict(monkeypatch, {shade: dict(score=score, regions=[], threshold=.4, verdict=anomaly.decision(score, facts))
                                for shade, (_, score) in ANOMALY.items()})
    _fake_policy(monkeypatch, .4)
    inspected = _inspect(api, pid, [(f"{shade}.png", _image(shade)) for shade in ANOMALY])
    for name in ("33.png", "53.png"):
        assert inspected[name]["verdict"] == "REVIEW" and inspected[name]["reason"] == "reject_sample"
        assert inspected[name]["sampleOf"] == "NG"
        assert "100%" in inspected[name]["reasonMessage"]
        assert "무작위" not in inspected[name]["reasonMessage"]
    prefix = f"/api/v2/projects/{pid}"
    records = api.get(prefix + "/decisions").json()["items"]
    samples = [d for d in records if d["reasons"] == ["reject_sample"]]
    assert len(samples) == 2
    for record in samples:
        assert record["reasonDetails"][0]["message"] == inspected[record["name"]]["reasonMessage"]
    csv = api.get(prefix + "/decisions?format=csv").content.decode("utf-8-sig")
    assert inspected["33.png"]["reasonMessage"] in csv


@pytest.mark.parametrize("candidate,percent", [("OK", 0), ("NG", 100), ("NG", 0)])
def test_delete_preserves_pending_field_reviews_until_last_agreement(server, monkeypatch, candidate, percent):
    from backend.api.v2 import inspection, store

    _, api, pid, project = _held_project(server, monkeypatch, "anomaly", percent=percent)
    base = f"/api/v2/projects/{pid}"
    second = 0 if candidate == "NG" and percent == 0 else 100
    api.put(base + "/review/settings", json={"secondCheckPercent": second, "secondCheckBlind": False}).raise_for_status()
    _fake_predict(monkeypatch, {33: dict(score=.1 if candidate == "OK" else .9,
                                         regions=[], threshold=.4, verdict=candidate)})
    _fake_policy(monkeypatch, .4)
    row = _inspect(api, pid, [("part.png", _image(33))])["part.png"]
    run = row["previewUrl"].split("/photos/")[0]
    root = inspection.home(project) / run.rsplit("/", 1)[1]
    policy = api.get(run).json()["policyRevision"]
    api.post(run + "/archive").raise_for_status()

    def retained():
        refused = api.delete(run)
        assert refused.status_code == 409, refused.text
        assert refused.json()["code"] == "inspection_evidence_pending"
        assert root.is_dir()
        assert not api.get(run + "/archive").json()["deletedAt"]
        assert not any(event["action"] == "delete_inspection" for event in store.metadata(project)[0]["artifactAudit"])

    if candidate == "NG" and percent == 0:
        assert row["verdict"] == "NG"
        assert api.delete(run).json()["deletedAt"] and not root.exists()
        return
    def waiting(yes):
        archived, = api.get(base + "/inspections?archive=archived").json()["items"]
        assert archived["archivedAt"] and bool(archived.get("pendingFieldReview")) is yes
        home, = [p for p in api.get("/api/v2/home").json()["items"] if p["projectId"] == pid]
        assert home["awaitingReviewCount"] == int(yes)
        assert home["reviewRunId"] == (root.name if yes else None)
        if yes:
            assert home["nextAction"] == "review_inspection"

    assert row["verdict"] == "REVIEW"
    retained()
    waiting(True)
    second_person = inspection.actor
    monkeypatch.setattr(inspection, "actor", lambda request: "first")
    look(api, run, 1)
    api.post(run + "/photos/1/decision", json={"decision": candidate, "revision": 0,
                                               "policyRevision": policy}).raise_for_status()
    retained()
    waiting(False)
    item, = api.get(base + "/review?summary=true&kind=second&source=inspection").json()["items"]
    monkeypatch.setattr(inspection, "actor", second_person)
    look(api, run, 1)
    for action in ("claim", "agree"):
        api.post(base + "/review/actions", json={"item": item["id"], "action": action}).raise_for_status()
    assert api.delete(run).json()["deletedAt"] and not root.exists()


def test_second_opinion_releases_just_the_current_reject_for_evidence(server, monkeypatch):
    from backend.api.v2 import calibration, inspection, store

    _, api, pid, project = _held_project(server, monkeypatch, "anomaly", percent=100)
    base = f"/api/v2/projects/{pid}"
    api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).raise_for_status()
    _fake_predict(monkeypatch, {33: dict(score=.9, regions=[], threshold=.4, verdict="NG")})
    _fake_policy(monkeypatch, .4)
    row = _inspect(api, pid, [("part.png", _image(33))])["part.png"]
    run = row["previewUrl"].split("/photos/")[0]
    url = run + "/photos/1/decision"
    policy = api.get(run).json()["policyRevision"]
    monkeypatch.setattr(inspection, "actor", lambda request: "first")

    def check(caught):
        with ledger.connection(store.v2_dir(project)) as db:
            totals = evidence.read(db, config("model")["key"])
            assert totals["caught"] == caught
            assert calibration.sampled_rejects(db, "model", 0) == (caught, 0)

    def opinion(outcome):
        item, = api.get(base + "/review?summary=true&kind=second&source=inspection").json()["items"]
        for action in ("claim", outcome):
            api.post(base + "/review/actions", json={"item": item["id"], "action": action,
                                                    "note": "확인 결과"}).raise_for_status()

    for revision, choice in [(0, "agree"), (2, "disagree"), (4, "agree")]:
        api.post(url, json={"decision": "NG", "revision": revision, "policyRevision": policy}).raise_for_status()
        check(0)
        opinion(choice)
        check(int(choice == "agree"))
        if revision == 0:
            api.delete(url, params={"revision": 1, "policyRevision": policy}).raise_for_status()
            check(0)
    with ledger.connection(store.v2_dir(project)) as db:
        saved, = db.execute("select body from mes.decisions").fetchone()
        assert [r["revision"] for r in json.loads(saved)["overrideHistory"]] == list(range(1, 6))


def test_sampled_disagreement_marks_only_the_returned_revision(server, monkeypatch):  # noqa: F811
    from backend.api.v2 import inspection, store
    _, api, pid, project = _held_project(server, monkeypatch, "anomaly", percent=100)
    base = f"/api/v2/projects/{pid}"
    api.put(base + "/review/settings", json={"secondCheckPercent": 100, "secondCheckBlind": False}).raise_for_status()
    _fake_predict(monkeypatch, {33: dict(score=.9, regions=[], threshold=.4, verdict="NG")})
    _fake_policy(monkeypatch, .4)
    row = _inspect(api, pid, [("part.png", _image(33))])["part.png"]
    assert row["reason"] == "reject_sample" and not row.get("returnedForDisagreement")
    run = row["previewUrl"].split("/photos/")[0]
    url = run + "/photos/1/decision"
    policy = api.get(run).json()["policyRevision"]
    monkeypatch.setattr(inspection, "actor", lambda request: "first")
    api.post(url, json={"decision": "NG", "revision": 0, "policyRevision": policy}).raise_for_status()
    original, = [r for r in api.get(base + "/review").json()["items"] if r["kind"] == "second"]
    overview = base + "/review?summary=true&kind=second&source="
    result, = api.get(overview + "inspection").json()["items"]
    assert result["id"] == original["id"] and result["group"]["total"] == 1
    assert api.get(overview + "photo").json() == {"items": [], "counts": {}}
    note = "표면 반사를 확인하십시오."
    for action in ("claim", "disagree"):
        api.post(base + "/review/actions", json={"action": action, "item": original["id"], "note": note}).raise_for_status()
    assert api.get(run).json()["reviewCount"] == 1

    def returned(suffix):
        response = api.get(run + suffix)
        response.raise_for_status()
        assert note not in response.content.decode()
        item, = response.json()["items"]
        assert item["decision"] is None and item["decisionRevision"] == 2
        assert item["reason"] == "reject_sample"
        assert item["returnedForDisagreement"] is True

    returned("/rows?changedAfter=1")
    returned("/photos?current=true&verdict=REVIEW")
    # Older rows only have the second check in the project history.
    with inspection.connection(inspection.home(project) / run.rsplit("/", 1)[1]) as db:
        details = inspection.carry.read(db, 1)
        details.pop("disagreedRevision", None)
        inspection.carry.write(db, 1, details)
    returned("/photos")
    with store.transaction(project) as state:
        assert state["reviewResults"][original["id"]]["note"] == note
    api.post(url, json={"decision": "NG", "revision": 2, "policyRevision": policy}).raise_for_status()
    assert not api.get(run + "/rows").json()["items"][0].get("returnedForDisagreement")
    api.delete(url, params={"revision": 3, "policyRevision": policy}).raise_for_status()
    assert not api.get(run + "/rows").json()["items"][0].get("returnedForDisagreement")


def test_reason_uses_the_saved_sample_percentage_without_revealing_an_audit_verdict():
    from backend.api.v2.decision_reasons import reason_details
    for code in ("audit_sample", "reject_sample"):
        full, = reason_details([code], {"percent": 100})
        assert "100%" in full["message"] and "무작위" not in full["message"]
        if code == "audit_sample":
            assert "합격" not in full["message"] and "불량" not in full["message"]
        partial, = reason_details([code], {"percent": 99})
        assert "100%" not in partial["message"] and "무작위" in partial["message"]


# ---------------------------------------------------------------- stricter classification cutoff

def test_project_cutoff_only_tightens_the_training_cutoff():
    from backend.api.v2 import classification_gate as gate
    assert gate.stricter_cutoff(.998, None) == (.998, "training")
    assert gate.stricter_cutoff(.998, .95) == (.998, "training")  # never looser, even if saved for another model
    assert gate.stricter_cutoff(.998, .9995) == (.9995, "project")
    rows = [("good", "good", .9997), ("good", "good", .9999), ("defect", "good", .9997), ("defect", "defect", .99)]
    meta = {"classes": ["defect", "good"], "passGate": {"normalClass": "good", "cutoff": .998}}
    training = gate.policy(rows, {"good"}, meta, ["a", "b", "c", "d"], {}, "m")
    tightened = gate.policy(rows, {"good"}, meta, ["a", "b", "c", "d"], {"review_threshold": .9998}, "m")
    assert training["effectiveThreshold"] == .998 and tightened["effectiveThreshold"] == .9998
    assert tightened["selectedThreshold"] == .998 and tightened["thresholdSource"] == "project"
    # The miss evidence stays measured at the training cutoff.
    assert tightened["independentMisses"] == training["independentMisses"] == 1
    assert tightened["counts"]["missed"] == training["counts"]["missed"] == 0


def test_a_looser_cutoff_than_training_is_refused(server, monkeypatch, tmp_path):  # noqa: F811
    from backend.api.v2 import store
    import backend.engine.getitune_runtime as runtime_module
    app, api = server
    pid = create(api, "느슨한 기준")
    project = _project(app, pid)
    with store.transaction(project) as state:
        store.add_job(state, "model", "training", last_state="done")
    monkeypatch.setattr(runtime_module, "classifier", lambda *args, **kwargs: FakeClassifier(tmp_path, {}))
    refused = api.patch(f"/api/v2/projects/{pid}", json={"reviewThreshold": .9})
    assert refused.status_code == 422 and refused.json()["code"] == "looser_than_training"
    saved = api.patch(f"/api/v2/projects/{pid}", json={"reviewThreshold": .9995})
    assert saved.status_code == 200
    history = store.metadata(_project(app, pid))[0]["accessHistory"]
    assert history[-1]["field"] == "reviewThreshold" and history[-1]["value"] == .9995


# ---------------------------------------------------------------- forecast arithmetic

def test_forecast_counts_review_and_the_reject_sample():
    from backend.api.v2.routing_forecast import routed_counts
    rows = ([dict(verdict="REVIEW", defective=False)] * 30 + [dict(verdict="REVIEW", defective=True)] * 2
            + [dict(verdict="NG", defective=True)] * 18)
    held = routed_counts(rows, True, 5, "test")
    assert (held["review"], held["rejected"], held["rejectSample"]) == (32, 18, .9)
    assert held["toPerson"] == 32.9 and abs(held["personShare"] - 32.9 / 50) < 1e-9
    opened = routed_counts([dict(verdict="OK")] * 90 + [dict(verdict="NG")] * 10, False, 5)
    assert opened["toPerson"] == 5.0


def test_forecast_reject_sample_is_the_inspection_draw_photo_by_photo(server, monkeypatch, tmp_path):  # noqa: F811
    """The forecast counts exactly the rejects an inspection of the same photos sends to a person (V4)."""
    import hashlib
    from backend.api.v2 import inspection, report_tables, routing_forecast, store
    import backend.engine.getitune_runtime as runtime_module
    app, api, pid, project = _held_project(server, monkeypatch, "classification", percent=50)
    for name in ("good", "defect"):
        api.post(f"/api/v2/projects/{pid}/labels", json={"name": name})
    assert save_good_label(api, f"/api/v2/projects/{pid}", "good").status_code == 200
    shades = list(range(100, 140))
    outputs = {shade: ("defect", .9999) for shade in shades}
    root = tmp_path / "model"
    root.mkdir()
    fake = FakeClassifier(root, outputs)
    monkeypatch.setattr(runtime_module, "classifier", lambda *args, **kwargs: fake)
    monkeypatch.setattr(inspection, "classifier", lambda *args, **kwargs: fake)
    photos = {f"{shade}.png": _image(shade) for shade in shades}
    model_state = {"photos": {name: {"sha256": hashlib.sha256(data).hexdigest()} for name, data in photos.items()}}
    state = dict(store.metadata(project)[0], photos={})
    policy = inspection.run_policy(project, "model", state)
    assert policy["automaticPassSuspended"] and policy["fieldConfig"]["key"]
    entry = {"evaluation": {"predictionRows": [dict(name=name, photoId=name, truth="defect", prediction="defect",
                                                    confidence=.9999) for name in photos]}}
    labels = {"confusion": {"labels": ["defect", "good"]}}
    rows, known = report_tables.rows_for_model(project, "model", labels, entry, state, policy)
    assert known and all(row["verdict"] == "NG" for row in rows)
    counts = routing_forecast.routed_counts(rows, True, 50, "test",
                                            routing_forecast.reject_draw(policy, model_state, 50))
    inspected = _inspect(api, pid, list(photos.items()))
    sampled = {name for name, row in inspected.items() if row.get("reason") == "reject_sample"}
    assert counts["rejectSample"] == len(sampled) and 0 < len(sampled) < len(photos)
    draw = routing_forecast.reject_draw(policy, model_state, 50)
    assert {row["name"] for row in rows if draw(row)} == sampled
    # Without a pass rule the model id alone identifies the reject draw.
    draw = routing_forecast.reject_draw({}, model_state, 50, "model")
    bare = routing_forecast.routed_counts(rows, True, 50, "test", draw)
    assert bare["rejectSample"] == sum(evidence.reject_sampled("model", photo["sha256"], 50)
                                       for photo in model_state["photos"].values())



def test_forecast_never_proposes_shortcuts_past_an_unresolved_stop(monkeypatch, tmp_path):
    from backend.api.v2 import designation, field_evidence, report_tables, routing_forecast, store

    project = {"task": "detection", "project_dir": str(tmp_path)}
    monkeypatch.setattr(store, "job_entry", lambda _, model: dict(id=model, kind="training"))
    applied = {"automaticPassSuspended": True}
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: ({}, {}, None, applied, [], False))
    monkeypatch.setattr(store, "read_state", lambda *_: {})
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: None)
    monkeypatch.setattr(routing_forecast, "field_gate", lambda *_: {})
    assert routing_forecast.forecast(None, project, "model")["fastest"] == ["add_defects_and_retrain"]
    for reason in field_evidence.MODEL_STOPS:
        applied["fieldReason"] = reason
        estimate = routing_forecast.forecast(None, project, "model")
        assert estimate["fastest"] == []
        assert estimate["holdReason"] == reason
    # No evidence opens the pass of the rotated detector: nothing is proposed as a way there.
    applied["fieldReason"] = None
    monkeypatch.setattr(routing_forecast, "field_gate", lambda *_: {"reason": "rotated_pass_not_offered"})
    estimate = routing_forecast.RoutingForecast(**routing_forecast.forecast(None, project, "model"))
    assert estimate.held and estimate.holdReason == "rotated_pass_not_offered" and not estimate.fastest


def test_forecast_of_a_previous_model_requires_new_confirmation_and_respects_existing_stops(monkeypatch, tmp_path):
    from backend.api.v2 import designation, field_evidence, report_tables, routing_forecast, store

    project = {"task": "detection", "project_dir": str(tmp_path)}
    monkeypatch.setattr(store, "job_entry", lambda _, model: dict(id=model, kind="training"))
    applied = {"automaticPassSuspended": False}
    state = {"activeModelId": "new", "designationHistory": [{"modelId": "old"}, {"modelId": "new"}]}
    rows = [{"verdict": "OK", "defective": False}, {"verdict": "NG", "defective": True}]
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: ({}, {}, None, applied, rows, True))
    monkeypatch.setattr(store, "read_state", lambda *_: state)
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"split": "test", "defects": 50, "missed": 0})
    monkeypatch.setattr(routing_forecast, "field_gate", lambda *_: {})
    monkeypatch.setattr(routing_forecast, "daily_volume", lambda *_: None)
    monkeypatch.setattr("backend.api.v2.calibration.project_reject_hold", lambda *_: False)
    current = routing_forecast.forecast(None, project, "new")
    assert not current["held"] and current["evaluation"]["passed"] == 1
    for reason in (None, *field_evidence.MODEL_STOPS):
        applied["fieldReason"] = reason
        estimate = routing_forecast.forecast(None, project, "old")
        assert estimate["held"] and estimate["holdReason"] == (reason or field_evidence.REENTRY_REASON)
        assert estimate["evaluation"]["passed"] == 0 and estimate["evaluation"]["review"] == 1
        assert estimate["evaluation"]["rejected"] == 1
        assert estimate["fastest"] == []


@pytest.mark.parametrize("required, reason", [(False, "normal_label_changed"), (True, "normal_label_required")])
def test_forecast_cannot_propose_evidence_for_an_invalid_normal_role(monkeypatch, required, reason):
    from backend.api.v2 import designation, report_tables, routing_forecast, store

    monkeypatch.setattr(report_tables, "model_rows", lambda *_: ({}, {}, None, {}, [], False))
    monkeypatch.setattr(store, "read_state", lambda *_: {"normalLabelRequired": required})
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: {"split": "test", "defects": 24, "missed": 0})
    monkeypatch.setattr(routing_forecast, "labelled_defects", lambda *_: 200)
    monkeypatch.setattr(routing_forecast, "field_gate", lambda *_: {
        "reason": "normal_label_changed", "additionalZeroMissDefectsNeeded": 10})
    estimate = routing_forecast.RoutingForecast(**routing_forecast.forecast(None, {"task": "classification"}, "model"))
    assert estimate.held and estimate.holdReason == reason
    assert not estimate.fastest and estimate.defectPhotosToAdd is None
    assert estimate.stored is None and estimate.field is None and estimate.daily is None


def test_project_normal_role_never_falls_back_to_a_previous_model_class(server, monkeypatch):
    from backend.api.v2 import inspection, routes, store, designation, verdict
    import backend.engine.getitune_runtime as runtime

    model_id = "job_recorded"
    _, api, pid, project = _held_project(server, monkeypatch, "classification", model_id=model_id)
    base = f"/api/v2/projects/{pid}"
    for value in ("good", "defect", "new"):
        api.post(base + "/labels", json={"name": value}).raise_for_status()
    folder = Path(project["models_dir"]) / model_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "job_receipt.json").write_text(json.dumps({"status": "completed"}))
    fake = FakeClassifier(folder, {80: ("good", .9999)})
    # A folder reads the model's own catalogue even before loading the predictor.
    (folder / "model_meta.json").write_text(json.dumps(fake.metadata))
    monkeypatch.setattr(runtime, "classifier", lambda *a, **k: fake)
    monkeypatch.setattr(inspection, "classifier", lambda *a, **k: fake)
    save_good_label(api, base, "good").raise_for_status()
    approval = dict(expectedModelId=model_id, allowException=True, reason="최초 조건 확인",
                    expectedRevision=api.get(base + "/operations-status").json()["passCriterionRevision"],
                    confirmation="자동 합격 허용")
    # A manager exception can no longer be made for a classification model; one stored by an earlier version is
    # what a change of the normal role has to withdraw.
    refused = api.put(base + "/pass-criterion", json=approval)
    assert refused.status_code == 409 and refused.json()["code"] == "exception_miss_bound_exceeded"
    with store.transaction(project) as state:
        state["autoPassException"] = dict(enabled=True, modelId=model_id, reason="최초 조건 확인", ruleRevision=0)
    before = inspection.freeze_policy(project, model_id)
    assert before["mode"] == "inspection"
    assert not inspection.crossed_normal_role(store.metadata(project)[0], before)
    save_good_label(api, base, "new").raise_for_status()
    state = store.read_state(project)
    assert not state.get("autoPassException") and not state.get("autoOkOverride")
    assert state["passCriterionHistory"][-1]["allowException"] is False
    assert inspection.crossed_normal_role(state, before)
    assert not verdict.project_normal_classes(["good", "defect"], state, {"good": "normal"})
    assert routes._validation_policy(fake, state) is None
    # R367: the model has no good class now. It is no sorter: each photo goes to a person.
    asked = inspection.freeze_policy(project, model_id)
    assert asked["mode"] == "inspection" and asked["policy"]["automaticPassSuspended"] and not asked["policy"]["normalLabel"]
    assert api.get(base).json()["classificationMode"] == "inspection"
    rejected = api.put(base + "/pass-criterion", json=approval)
    assert rejected.status_code == 409 and rejected.json()["code"] == "exception_miss_bound_exceeded"
    # A real role switch must not be accepted as a renaming of the original good label.
    save_good_label(api, base, "defect").raise_for_status()
    switched = routes._field_policy(project, model_id, fake, store.read_state(project))
    assert switched["reviewAllNormal"] and switched["reason"] == "normal_label_changed"
    assert api.put(base + "/pass-criterion", json=approval).status_code == 409
    save_good_label(api, base, "good").raise_for_status()
    state = store.read_state(project)
    assert inspection.crossed_normal_role(state, before)
    assert designation.pass_criterion(state, model_id, None)["rule"] == "held"
    assert inspection.freeze_policy(project, model_id)["mode"] == "inspection"


def test_role_change_between_prediction_and_publication_holds_folder_and_line(server, monkeypatch, tmp_path):
    from backend.api.v2 import inspection, decision_records, line_inference, store
    import backend.engine.getitune_runtime as runtime

    _, api, pid, project = _held_project(server, monkeypatch, "classification")
    base = f"/api/v2/projects/{pid}"
    for value in ("good", "defect"):
        api.post(base + "/labels", json={"name": value}).raise_for_status()
    fake = FakeClassifier(tmp_path, {80: ("good", .9999)})
    monkeypatch.setattr(runtime, "classifier", lambda *a, **k: fake)
    monkeypatch.setattr(inspection, "classifier", lambda *a, **k: fake)
    save_good_label(api, base, "good").raise_for_status()
    admitted = store.metadata(project)[0]["normalRevision"]

    def change_during_prediction(*args, **kwargs):
        with store.transaction(project) as state:
            store.set_normal_label(state, "defect")
            store.set_normal_label(state, "good")
        return dict(prediction="good", confidence=.9999, verdict="OK")

    monkeypatch.setattr(inspection.routes, "_predict", change_during_prediction)
    photo = _inspect(api, pid, [("a.png", _image(80))])["a.png"]
    assert photo["verdict"] == "REVIEW" and photo["reason"] == "normal_label_changed"
    monkeypatch.setattr(decision_records, "save", lambda *a: None)
    for status in ("합격", "불합격"):
        item = dict(modelId="model", verdict=status, reasons=[], policy=None, decisionSourceRun="prior")
        line_inference.record_line(project, item, normal_revision=admitted,
                                   region_revision=None, wait_limit=None, deadline=None, answering=False)
        assert item["verdict"] == "재검" and item["reasons"] == ["normal_label_changed"]
        assert not item.get("decisionSourceRun") and not item.get("fieldAssignment")
