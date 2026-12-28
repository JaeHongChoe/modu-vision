from backend.api.v2 import anomaly, verdict


def test_good_only_risk_and_legacy_policy():
    rows = [dict(photoId=str(i), label="good", score=i/100, split="val") for i in range(100)]
    legacy = anomaly.assessment(rows, {}, "model")
    policy = anomaly.assessment(rows, {}, "model", .1)
    assert anomaly.decision(.01, legacy) == "REVIEW"
    assert policy["defectsVerified"] is False
    assert policy["validationOperatingCounts"]["reviewed"] == 10
    assert [anomaly.decision(s, policy) for s in (.01, .90, .99, None, float("nan"))] == [
        "OK", "REVIEW", "REVIEW", "REVIEW", "REVIEW"]
    assert policy["independentParts"]["missRateUpper95"] is None


def test_failed_calibration_or_missed_independent_defect_never_passes():
    rows = [dict(photoId=str(i), label="good", score=i/100, split="val") for i in range(30)]
    for extra in ([dict(photoId="a", label="good", score=None, split="val")],
                  [dict(photoId="b", label="defect", score=.8, split="val"),
                   dict(photoId="c", label="defect", score=.01, split="test")]):
        assert anomaly.decision(.005, anomaly.assessment(rows+extra, {}, "m", .1)) == "REVIEW"


def test_classification_review_share_and_invalid_scores():
    rows = [["ok", "ok", .60 + i/100] for i in range(20)] + [["ng", "ok", .65]]
    policy = verdict.validation_policy(rows, {"ok"}, None, .5)
    assert policy["counts"]["missed"] == 0
    assert policy["counts"]["reviewGood"] == 10
    for score in [None, float("nan"), float("inf")]:
        assert verdict.verdict("ok", score, {"ok"}) == "REVIEW"


def test_release_bound_counts_parts_and_requires_59_independent_defects():
    from backend.api.v2.classification_gate import policy
    meta = {"classes": ["ok","ng"], "passGate": {"normalClass": "ok", "cutoff": .91}}
    rows = [["ng", "ng", .95]] * 59
    grouped = policy(rows, {"ok"}, meta, list(range(58))+[0], {"photoLabels": []}, "m")
    assert grouped["reviewAllNormal"] and grouped["additionalZeroMissDefectsNeeded"] == 1
    assert grouped["independentDefects"] == 58
    released = policy(rows, {"ok"}, meta, list(range(59)), {"photoLabels": []}, "m")
    assert not released["reviewAllNormal"] and released["missRateUpper95"] < .05
    assert released["validationRanking"][0]["reviewed"] == 59
    rows[0] = ["ng", "ok", .91]
    missed = policy(rows, {"ok"}, meta, list(range(59)), {"photoLabels": []}, "m")
    assert missed["reviewAllNormal"] and missed["independentMisses"] == 1
    assert missed["additionalZeroMissDefectsNeeded"] > 0


def test_no_override_releases_a_classification_candidate_even_with_matching_evidence():
    # A release written for exactly the evidence observed (same model, cutoff, counts and target) used to open
    # automatic pass; since the policy "a defect must never be missed" only a new evaluation or verified field
    # evidence does, so the record is ignored whatever it says.
    from backend.api.v2.classification_gate import policy
    meta = {"classes": ["ok","ng"], "passGate": {"normalClass": "ok", "cutoff": .9}}
    record = dict(enabled=True, modelId="m", threshold=.9, reason="miss_bound_exceeded",
                  missRateTarget=.05, independentDefects=1, independentMisses=0)
    rows = [["ng","ng",.99],["ng","ok",.99]]
    state = {"photoLabels": [], "autoOkOverride": record}
    for groups in (["part", None], ["part", "other"]):
        assert policy(rows, {"ok"}, meta, groups, state, "m")["reviewAllNormal"], groups


def test_new_anomaly_evidence_gate_uses_independent_parts_and_keeps_good_only_mode():
    val = [dict(photoId=str(i), label="good", score=i/100, split="val") for i in range(20)]
    val += [dict(photoId="cal", label="defect", score=.8, split="val")]
    held = [dict(photoId=f"d{i}", label="defect", score=.9, split="test") for i in range(59)]
    def check(rows):
        return anomaly.assessment(rows, {}, "m", .1, require_release=True)
    before = check(val+held[:8])
    assert before["reason"]=="miss_bound_exceeded" and before["independentDefects"]==8
    assert before["additionalZeroMissDefectsNeeded"]==51 and anomaly.decision(.01,before)=="REVIEW"
    assert before["validationRanking"][0]["defectsFound"]==1
    assert anomaly.decision(.01,check(val+held))=="OK"
    assert anomaly.decision(.01,check(val[:-1]))=="OK"
    duplicate = dict(held[-1], partId="cal")
    assert check(val+held[:-1]+[duplicate])["independentDefects"]==58
    hidden = dict(held[-1],photoId="another",partId="d0",score=.01)
    mixed = check(val+held+[hidden])
    assert mixed["independentParts"]["missedDefects"] == mixed["independentMisses"] == 1
    assert mixed["independentParts"]["missRateUpper95"] == mixed["missRateUpper95"]
    assert mixed["reason"]=="miss_bound_exceeded"
    assert anomaly.decision(.01,anomaly.assessment(val+held[:8], {}, "m", .1))=="OK"


def test_crossfit_cutoff_admits_no_training_defect():
    from backend.engine.pass_cutoff import training_cutoff
    scores = [.91]*100 + [1.]*8 + [.9927]*568
    normal = [True]*100+[False]*576
    result = training_cutoff(scores, normal, range(len(scores)), .1, .05)
    assert result["cutoff"] is None and result["allowedTrainingMisses"] == 0   # eight defects score at the top
    below = training_cutoff([min(s, .9999) for s in scores], normal, range(len(scores)), .1, .05)
    assert below["cutoff"] == 1. and below["trainingDefectGroups"] == 576
    small = training_cutoff(scores, normal, list(range(100)) + [100]*576, .1, .05)
    assert small["cutoffMethod"]=="above_every_training_defect" and small["cutoff"] is None


def test_live_operating_evidence_is_scoped_to_requested_model(monkeypatch, tmp_path):
    from backend.api.v2 import evaluation_orientation, routes
    from backend.api.v2.store import miss_rate_target as store_target
    from backend.engine import getitune_runtime
    target = {"missRateTarget": .05}
    monkeypatch.setattr(routes.store, "read_state", lambda project: target)
    monkeypatch.setattr(getitune_runtime, "classifier", lambda model_id, root: model_id)
    # These stand-in projects have no folder; which way round the evaluation read its photos is tested elsewhere.
    monkeypatch.setattr(evaluation_orientation, "stands", lambda project, model_id: True)
    def facts(model, state):
        assert model == "designated"
        return dict(independentDefects=12, independentMisses=0, missRateUpper95=.04,
                    reason=None if store_target(state) >= .04 else "miss_bound_exceeded")
    monkeypatch.setattr(routes, "_validation_policy", facts)
    monkeypatch.setattr(routes, "_anomaly_data", lambda project, model, state: (None, [], facts(model, state)))
    for task in ("classification", "anomaly"):
        project = dict(task=task, models_dir=tmp_path)
        assert routes._operating_evidence(project, "old", {})["status"] == "no_evidence"
        stored = {"missRateUpper95": .04}
        if task == "classification":
            stored = {"validationPolicy": stored}
        for value, status in ((.05, "open"), (.02, "held")):
            target["missRateTarget"] = value
            view = routes._operating_evidence(project, "designated", stored)
            assert (view["modelId"], view["caught"], view["missRateTarget"], view["status"]) == ("designated",12,value,status)


def test_reassigned_good_class_holds_pass_instead_of_requesting_more_defects():
    from backend.api.v2 import classification_gate, field_evidence
    meta = {"classes": ["a", "b"], "passGate": {"normalClass": "a", "cutoff": .95}}
    state = {"photoLabels": [], "activeModelId": "m", "autoPassException": {"enabled": True, "modelId": "m", "reason": "시험"}}
    rows = [["a", "a", .99]] * 80
    changed = classification_gate.policy(rows, {"b"}, meta, list(range(80)), state, "m")
    assert changed["reason"] == "normal_label_changed" and changed["reviewAllNormal"]
    assert changed["additionalZeroMissDefectsNeeded"] is None and changed["autoOkOverride"] is None
    assert field_evidence.configuration("m", changed, state) is None
    meta["passGate"]["cutoff"] = None
    matched = classification_gate.policy(rows, {"a"}, meta, list(range(80)), state, "m")
    assert matched["reason"] == "no_training_pass_cutoff" and matched["reviewAllNormal"]


def test_more_photos_are_the_advice_only_for_a_model_that_takes_its_cutoff_from_them():
    """An EfficientNet model never has a pass cutoff; one from nothing is told apart from one with a file (R161)."""
    from backend.api.v2 import classification_gate, field_evidence, report_cover, verdict
    rows, groups = [["a", "a", .99]] * 80, list(range(80))

    def reason(remedy=None, **meta):
        facts = classification_gate.policy(rows, {"a"}, {"classes": ["a", "b"], "passGate": {
            "normalClass": "a", "cutoff": None}, **meta}, groups, state, "m")
        assert facts["reviewAllNormal"] and facts["additionalZeroMissDefectsNeeded"] is None
        assert field_evidence.configuration("m", facts, {}) is None
        assert facts["reason"] in report_cover.HELD_REASONS
        assert facts["remedy"] == remedy
        return facts["reason"]

    state = {"photoLabels": [], "labels": ["a", "b"]}
    fast = "fast_classifier"
    assert reason(engine="frozen_classifier", pretrained=True) == "no_training_pass_cutoff"
    # The product fits a cutoff for two labels only, so with a third one photos are not what is missing (R224).
    assert reason(engine="frozen_classifier", pretrained=True, classes=["a", "b", "c"],
                  remedy=fast) == "more_than_two_labels"
    assert reason(engine="getitune", pretrained=False, remedy=fast) == "trained_from_nothing"
    assert reason(engine="getitune", pretrained=True, remedy=fast) == "model_without_pass_cutoff"
    # What the earlier model began with is not known here.
    assert reason(engine="getitune", pretrained=False,
                  trainingOptions={"warmStart": "job_1"}, remedy=fast) == "model_without_pass_cutoff"
    # With three labels no other training opens the pass either, and the labels are the reason for every model (S478).
    state = {"photoLabels": [], "labels": ["a", "b", "c"]}
    for pretrained in (False, True):
        assert reason(engine="getitune", pretrained=pretrained, classes=["a", "b", "c"]) == "more_than_two_labels"
    # The project has a third label since: a fast classifier would no longer derive a cutoff here.
    assert reason(engine="getitune", pretrained=False) == "trained_from_nothing"
    # It stays the reason when another label is the good one now; the forecast still learns that the role changed.
    changed = classification_gate.policy(rows, {"b"}, {"classes": ["a", "b", "c"], "passGate": {
        "normalClass": "a", "cutoff": None}}, groups, state, "m")
    assert changed["reason"] == "more_than_two_labels" and changed["normalLabelChanged"]
    assert verdict.NO_CUTOFF_FAMILY < verdict.NO_VALID_CUTOFF
