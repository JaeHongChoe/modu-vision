"""Delivery instructions should describe the candidate boundary actually used."""

import re

from backend.api.v2 import packages, verdict


def test_package_review_floor_does_not_turn_review_into_pass_candidate():
    threshold = verdict.detection_threshold({}, 0.60009983)
    confidence = 0.4000999
    decision = verdict.detection_verdict([{"confidence": confidence}], threshold)
    if decision != "REVIEW":
        raise RuntimeError("Expected a score inside the review band")
    guide = packages.readme(
        {"task": "detection"},
        {"task": "detection", "policy": {"suspendOK": True, "threshold": threshold}},
        [],
    )
    match = re.search(r"확신도가 ([\d.e+-]+) 이상인 박스가 없으면 합격 후보", guide)
    assert match
    assert confidence >= float(match[1]), (decision, confidence, match[0])


def test_written_cutoffs_and_floors_ignore_subtraction_noise():
    from backend.api.v2.rule_limit import rule_limit

    for pct in range(30, 101):
        cutoff = pct / 100
        floor = max(0.3, cutoff - 0.2)
        for relation in ("이상", "미만"):
            for value, expected in ((cutoff, pct), (floor, max(30, pct - 20))):
                assert rule_limit(value, relation) == str(expected / 100)
                assert rule_limit(value, relation, percent=True) == f"{expected}%"
    assert rule_limit(0.40009983, "미만", percent=True) == "40.0099%"
    assert rule_limit(0.40009983, "이상", percent=True) == "40.01%"


def test_reading_package_holds_only_the_final_pass(tmp_path, monkeypatch):
    import json
    import zipfile
    from pathlib import Path
    from backend.api.v2 import ocr_family
    from backend.engine import ocr_runtime

    monkeypatch.setattr(ocr_family, "assets", lambda: tmp_path)
    monkeypatch.setattr(ocr_family, "read", lambda *_: {"provider": "CPUExecutionProvider"})
    monkeypatch.setattr(ocr_family.store, "job_entry", lambda *_: {})
    monkeypatch.setattr(ocr_family, "model_reference", lambda *_: "문자")
    monkeypatch.setattr(ocr_runtime, "load", lambda *_: None)
    monkeypatch.setattr(ocr_runtime, "files", lambda *_: [])
    path = Path(ocr_family.package({}, "job_ocr_123456").path)
    try:
        with zipfile.ZipFile(path) as bundle:
            recipe = json.loads(bundle.read("recipe.json"))
            assert recipe["suspendOK"] is True
            assert "automatic_pass_not_offered" in bundle.read("README.txt").decode()
            bundle.extract("predict.py", tmp_path)
    finally:
        path.unlink()
    module = {"__name__": "standalone"}
    exec((tmp_path / "predict.py").read_text(), module)
    finish = module["without_a_final_pass"]
    result = dict(verdict="OK", readings=[dict(verdict="OK", text="A")], reason=None)
    assert finish(result, recipe) == dict(result, verdict="REVIEW", reason="automatic_pass_not_offered")
    assert result["verdict"] == "OK"
    for other in [dict(result, verdict="NG"), dict(result, verdict="REVIEW", reason="ocr_engine_error")]:
        assert finish(other, recipe) == other
