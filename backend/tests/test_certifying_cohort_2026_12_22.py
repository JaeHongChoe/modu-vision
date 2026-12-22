"""Only photos that chose nothing may open automatic pass, for every task, and the reason is written out if none did."""
import json

import pytest
from PIL import Image

from backend.api.v2 import designation, localization_gate, report_cover, routes, routing_forecast, store
from backend.engine import checkpoint_paths
from backend.engine.getitune_detection import Detector
from backend.tests.test_getitune_journey import daemon  # noqa: F401

VALIDATION_ONLY = ("저장 평가가 모델 선택에 쓴 검증 사진으로 측정되어 자동 합격 근거로 인정되지 않습니다. "
                   "시험 분할을 두고 다시 학습해 주십시오.")
REEVALUATED = ("이름표를 고친 뒤 다시 평가한 결과는 자동 합격의 저장 평가 근거로 쓰지 않습니다. "
               "새로 학습하면 다시 판단합니다.")
STATE = dict(activeModelId="m", photos={})


def stored(tmp_path, monkeypatch, task, result, **entry):
    """The criterion of a designated model whose saved result is ``result``."""
    folder = tmp_path / "m"
    folder.mkdir(exist_ok=True)
    monkeypatch.setattr(checkpoint_paths, "trusted_job_dir", lambda *_, **__: folder)
    monkeypatch.setattr(store, "job_entry", lambda *_: dict(kind="training", frozenResults=result, **entry))
    monkeypatch.setattr(designation.inspection_region, "pass_context", lambda *_: {})
    from backend.api.v2 import exception_policy
    monkeypatch.setattr(exception_policy, "describe", lambda *_: {})
    project = dict(id="p", task=task, models_dir=str(tmp_path), project_dir=str(tmp_path))
    return designation.operating_criterion(project, STATE, "m")


def anomaly_rows(val, test, missed_val=0, missed_test=0):
    rows = [dict(photoId=f"g{i}", split=split, label="good", score=.1, verdictAtThreshold="OK")
            for split in ("val", "test") for i in range(5)]
    for split, count, missed in (("val", val, missed_val), ("test", test, missed_test)):
        rows += [dict(photoId=f"{split}{i}", split=split, label="defect", score=.1 if i < missed else .9,
                      verdictAtThreshold="OK" if i < missed else "NG") for i in range(count)]
    return dict(photos=rows)


def mask_rows(val, test, missed_val=0, missed_test=0):
    rows = []
    for split, count, missed in (("val", val, missed_val), ("test", test, missed_test)):
        for i in range(count):
            hit = i >= missed
            rows.append(dict(photoId=f"{split}{i}", split=split, defective=True, score=.9 if hit else 0,
                             verdictAtThreshold="NG" if hit else "OK",
                             perClass={"pit": dict(found=int(hit), missed=int(not hit), intersection=1, union=1)}))
    return dict(photos=rows, threshold=.5, splitCounts=dict(val=val, test=test))


@pytest.mark.parametrize("task,rows", [("anomaly", anomaly_rows), ("segmentation", mask_rows)])
def test_the_test_photos_certify_and_the_reason_names_them_and_their_number(tmp_path, monkeypatch, task, rows):
    short = stored(tmp_path, monkeypatch, task, rows(30, 29))
    assert short["rule"] == "held"
    assert short["certification"]["notice"] == "독립 시험 불량 29장 (최소 30장)"
    met = stored(tmp_path, monkeypatch, task, rows(30, 30))
    assert met["rule"] == "stored_evaluation" and met["certification"] == dict(met=True, cohort="test", reason=None, notice=None)
    assert met["facts"]["split"] == "test" and met["facts"]["defects"] == 30


@pytest.mark.parametrize("task,rows", [("anomaly", anomaly_rows), ("segmentation", mask_rows)])
def test_validation_photos_never_certify_however_many_there_are(tmp_path, monkeypatch, task, rows):
    result = rows(500, 0)
    result["photos"] = [row for row in result["photos"] if row["split"] == "val"]
    held = stored(tmp_path, monkeypatch, task, result)
    assert held["rule"] == "held" and held["certification"]["reason"] == "validation_only"
    assert held["certification"]["notice"] == VALIDATION_ONLY
    # The measured figures stay readable.
    assert held["facts"]["split"] == "val" and held["facts"]["defects"] == 500
    if task == "anomaly":
        only_good = stored(tmp_path, monkeypatch, task, rows(500, 0))
        assert only_good["rule"] == "held" and only_good["certification"]["notice"] == "독립 시험 불량 0장 (최소 30장)"


@pytest.mark.parametrize("task,rows", [("anomaly", anomaly_rows), ("segmentation", mask_rows)])
def test_a_miss_in_either_cohort_keeps_the_pass_closed(tmp_path, monkeypatch, task, rows):
    in_test = stored(tmp_path, monkeypatch, task, rows(40, 40, missed_test=1))
    assert in_test["rule"] == "held" and "독립 시험 불량 40장 중 놓친 불량 1장" == in_test["certification"]["notice"]
    in_validation = stored(tmp_path, monkeypatch, task, rows(40, 40, missed_val=1))
    assert in_validation["rule"] == "held" and in_validation["facts"]["selectionMissed"] == 1
    assert "검증 사진 중 놓친 불량 1장" in in_validation["certification"]["notice"]


@pytest.mark.parametrize("split,rule", [("val", "held"), ("test", "stored_evaluation")])
def test_detection_and_classification_follow_the_same_rule(tmp_path, monkeypatch, split, rule):
    boxes = dict(split=split, usedForSelection=split == "val", defectivePhotos=60, photosWithMatchedDefect=60, totalPhotos=80,
                 passEvidence=dict(falsePasses=0), validationPolicy=dict(counts=dict(rejected=0, total=80)),
                 perClass={"pit": dict(found=60, missed=0, false=0)})
    names = dict(split=split, usedForSelection=split == "val", confusion=dict(labels=["OK", "NG"], cells=[[20, 0], [0, 60]]))
    for task, result in (("detection", boxes), ("classification", names)):
        criterion = stored(tmp_path, monkeypatch, task, result)
        assert criterion["rule"] == rule, task
        assert (criterion["certification"]["notice"] == VALIDATION_ONLY) == (split == "val")


def test_a_reevaluation_says_why_it_does_not_count(tmp_path, monkeypatch):
    criterion = stored(tmp_path, monkeypatch, "anomaly", anomaly_rows(40, 40), evaluations=[dict(at=1)])
    assert criterion["rule"] == "held" and criterion["certification"]["notice"] == REEVALUATED
    assert report_cover.stored_line(criterion) == REEVALUATED


def test_the_report_cover_reads_the_same_answer(tmp_path, monkeypatch):
    rows = [row for row in anomaly_rows(60, 0)["photos"] if row["split"] == "val"]
    criterion = stored(tmp_path, monkeypatch, "anomaly", dict(photos=rows))
    assert report_cover.stored_line(criterion).endswith(VALIDATION_ONLY)
    assert report_cover.stored_bar(criterion).segments == []


# ---------------------------------------------------------------- the detector is measured on photos it never saw

def detector(tmp_path, with_test):
    """Every validation defect is found; the first test defect is not."""
    root = tmp_path / "v2" / "model"
    root.mkdir(parents=True, exist_ok=True)
    rows = []
    for split, shade in (("train", 10), ("val", 20), ("test", 30)):
        for i in range(40):
            path = tmp_path / "v2" / f"{split}{i}.png"
            Image.new("RGB", (16, 16), (shade, i, 0)).save(path)
            rows.append([str(path), [[1, 1, 9, 9, 0]] if i < 35 else [], split, f"{split}{i}", f"{split}{i}.png"])
    recipe = dict(rows=[r for r in rows if r[2] != "test"])
    if with_test:
        recipe["heldOutRows"] = [r for r in rows if r[2] == "test"]
    (root / "getitune-input.json").write_text(json.dumps(recipe), encoding="utf-8")
    made = object.__new__(Detector)
    made.project, made.root, made.meta = {"project_dir": tmp_path}, root, {"classes": ["pit"], "confidence": .5}

    def predict(image):
        shade, index, _ = image.convert("RGB").getpixel((0, 0))
        found = index < 35 and (shade, index) != (30, 0)
        return [dict(cls="pit", x=1, y=1, w=8, h=8, confidence=.9)] if found else []

    made.predict = predict
    return made


def shown(monkeypatch, evaluation):
    monkeypatch.setattr(localization_gate, "policy", lambda *_: dict(reviewAllNormal=False))
    return routes._detection_results(dict(task="detection"), "m", {}, evaluation)


def test_the_stored_detection_evaluation_is_measured_on_the_test_photos(tmp_path, monkeypatch):
    evaluation = detector(tmp_path, True).saved_evaluation()
    assert evaluation["split"] == "test" and evaluation["usedForSelection"] is False
    assert {m["photoId"] for m in evaluation["mistakes"]} == {"test0"}
    assert evaluation["totalPhotos"] == 40 and evaluation["perClass"]["pit"]["missed"] == 1
    # What chose the model stays available for rankings and cutoff previews, and is validation only.
    chosen = localization_gate.validation_part(evaluation)
    assert chosen["split"] == "val" and chosen["perClass"]["pit"] == dict(found=35, missed=0, false=0)
    assert len(evaluation["validationScores"]) == 40 and all(s for d, s, _ in evaluation["validationScores"] if d)
    result = shown(monkeypatch, evaluation)
    assert result["split"] == result["validationPolicy"]["split"] == "test"
    facts = designation.summarize(dict(task="detection"), {}, result)
    assert facts["split"] == "test" and facts["defects"] == 35 and facts["missed"] == 1


def test_a_detector_without_test_photos_cannot_certify(tmp_path, monkeypatch):
    evaluation = detector(tmp_path, False).saved_evaluation()
    assert evaluation["split"] == "val" and evaluation["usedForSelection"] is True
    facts = designation.summarize(dict(task="detection"), {}, shown(monkeypatch, evaluation))
    assert facts["defects"] == 35 and not designation.has_misses(facts)
    assert designation.certification(facts, 30)["reason"] == "validation_only"
    assert designation.pass_criterion(dict(activeModelId="m"), "m", facts)["rule"] == "held"


def test_the_fitting_process_receives_no_test_photo(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from backend.engine import getitune_adapter

    source = tmp_path / "source"
    for split in ("train", "val", "test"):
        (source / "images" / split).mkdir(parents=True)
        (source / f"annotations_{split}.json").write_text(json.dumps(dict(
            images=[dict(id=1, file_name=f"{split}.png", width=8, height=8, photoId=split, originalName=split,
                         snapshotDigest=split)],
            annotations=[dict(id=1, image_id=1, category_id=1, bbox=[1, 1, 4, 4])], categories=[dict(id=1, name="pit")])))
    output = tmp_path / "out"
    output.mkdir()

    class Stop(Exception):
        pass

    def stop(*_):
        raise Stop

    with pytest.raises(Stop):
        getitune_adapter.train(dict(
            output_dir=str(output), dataset_path=str(source), task="detection", preset="fast", device="cpu",
            config_overrides=dict(epochs=1, batch_size=1, pretrained=False)), SimpleNamespace(on_training_start=stop), None)
    recipe = json.loads((output / "getitune-input.json").read_text(encoding="utf-8"))
    assert {row[2] for row in recipe["rows"]} == {"train", "val"}
    assert [row[3] for row in recipe["heldOutRows"]] == ["test"]


def test_segmentation_shows_the_test_photos_when_it_has_some():
    rows = mask_rows(10, 10, missed_val=0, missed_test=2)["photos"]
    recall = localization_gate.validation_recall("segmentation", dict(photos=rows), localization_gate.segmentation_counts(rows))
    assert recall["photo"] == dict(hit=8, total=10, rate=.8)
    facts = designation.summarize(dict(task="segmentation"), {}, dict(photos=rows, validationRecall=recall))
    assert facts["split"] == "test" and facts["missed"] == 2


def test_the_forecast_reads_the_same_answer():
    facts = dict(split="val", defects=90, missed=0)
    assert designation.certification(facts, 30)["met"] is False
    assert "certification" in routing_forecast.StoredEvidence.model_fields


def test_a_one_button_detection_training_stores_what_it_measured_on_its_test_photos(daemon):
    """One real, tiny training: 32 reviewed photos get a test part and the stored evaluation uses it.

    On the CPU by default. MODU_V2_DETECTION_GPU_SMOKE=1 takes the one free GPU named in CUDA_VISIBLE_DEVICES."""
    import io
    import os
    from pathlib import Path

    from backend.tests.test_api_v2 import create, wait

    if not Path(os.environ.get("MODU_GETITUNE_PYTHON", "")).is_file():
        pytest.skip("MODU_GETITUNE_PYTHON is not configured with the isolated GetiTune interpreter")
    api, _ = daemon(device="cuda:0" if os.environ.get("MODU_V2_DETECTION_GPU_SMOKE") == "1" else "cpu")
    pid = create(api, "시험 사진을 둔 검출 학습", "detection")
    base = f"/api/v2/projects/{pid}"
    files = []
    for i in range(32):
        buf = io.BytesIO()
        Image.new("RGB", (121, 101 + i), (100 + i, 0, 130)).save(buf, "PNG")
        files.append(("files", (f"{i}.png", buf.getvalue(), "image/png")))
    api.post(base + "/labels", json={"name": "pit"}).raise_for_status()
    assert wait(api, pid, api.post(base + "/imports", files=files).json()["id"])["state"] == "done"
    for i, p in enumerate(api.get(base + "/photos", params=dict(limit=60)).json()["items"]):
        api.put(base + "/photos/" + p["id"] + "/annotation", json=dict(
            revision=0, reviewed=True, boxes=[dict(id="one", cls="pit", x=45, y=30, w=30, h=20)] if i % 4 else [])
                ).raise_for_status()
    started = api.post(base + "/training", json={"speed": "fast", "confirmations": ["pretrained_required"]})
    assert started.status_code == 202, started.text
    job = wait(api, pid, started.json()["id"], timeout=300, while_moving=True)
    assert job["state"] == "done", job
    used = {p["id"]: p["split"] for p in api.get(base + "/photos", params=dict(limit=60)).json()["items"]}
    test = {photo for photo, side in used.items() if side == "test"}
    assert len(test) >= 4 and set(used.values()) == {"train", "val", "test"}
    results = api.get(f"{base}/models/{job['modelId']}/results").json()
    assert results["split"] == "test" and results["usedForSelection"] is False and results["totalPhotos"] == len(test)
    assert {m["photoId"] for m in results["mistakes"]} <= test
    forecast = api.get(f"{base}/models/{job['modelId']}/routing-forecast").json()
    assert forecast["stored"]["certification"]["cohort"] == "test" and forecast["stored"]["met"] is False
