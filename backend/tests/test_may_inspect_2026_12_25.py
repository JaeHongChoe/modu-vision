"""A model that may not inspect does not become the operating model (R225).

A measurement trained a detection model on 160 photos: it located a defect in 16 of 43 validation photos that hold one.
Its result page said not to inspect with it and both start screens refused, and the designation was accepted.
``localization_gate.inspection_refusal`` is the one answer now.
"""
import json
from pathlib import Path

import pytest

from backend.api.v2 import designation, home_summary, localization_gate, store
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_v2_evaluation_charts import MODEL, seeded  # noqa: F401

DENSE = ["detection", "segmentation"]
REPOSITORY = Path(__file__).parents[2]


def detection(photos, objects, **more):
    """``photos``, ``objects``: how many were located, of how many. The rest of the record is of no weight here."""
    (hit, total), (found, marked) = photos, objects
    return dict(split="val", usedForSelection=True, perClass={"scratch": dict(found=found, missed=marked - found, false=0)},
                mistakes=[dict(photoId=f"p{i}", name=f"p{i}.png", missed=[dict(cls="scratch")], false=[])
                          for i in range(marked - found)],
                boxLimit=100, truncatedPhotos=0, countsComplete=True, defectivePhotos=total,
                photosWithMatchedDefect=hit, totalPhotos=total + 5, inclusiveCutoff=True, confidenceThreshold=.5,
                defaultThreshold=.5, iouThreshold=.5, evaluatedAt="2026-12-25T00:00:00+00:00",
                validationScores=[[True, .9, None]] * total + [[False, None, None]] * 5,
                passEvidence=dict(falsePasses=0)) | more


def segmentation(photos, objects):
    (hit, total), (found, marked) = photos, objects
    rows = [dict(photoId=f"d{i}", name=f"d{i}.png", split="val", defective=True, score=.9, verdictAtThreshold="NG",
                 verdict="NG", perClass={"scratch": dict(found=int(i < hit), missed=int(i >= hit), false=0)})
            for i in range(total)]
    rows[0]["perClass"]["scratch"]["found"] += found - hit
    rows[-1]["perClass"]["scratch"]["missed"] += marked - found - (total - hit)
    rows += [dict(photoId=f"g{i}", name=f"g{i}.png", split="val", defective=False, score=.1, verdictAtThreshold="OK",
                  verdict="REVIEW", perClass={"scratch": dict(found=0, missed=0, false=0)}) for i in range(5)]
    return dict(split="val", threshold=.5, perClass={"scratch": dict(found=found, missed=marked - found, false=0)},
                passEvidence=dict(falsePasses=0), photos=rows)


RESULT = dict(detection=detection, segmentation=segmentation)
MEASURED = (16, 43), (21, 51)
ENOUGH = (31, 43), (36, 51)


@pytest.fixture
def model(seeded, monkeypatch):  # noqa: F811
    """``model(task, photos, objects)``: a finished model with that evaluation, and with an approved pretrained file."""
    app, api, project_of = seeded
    for module in (designation, home_summary):
        monkeypatch.setattr(module, "needs_pretrained_file", lambda *_: False)

    def build(task, *located, **more):
        pid = create(api, "불량 위치", task)
        project = project_of(pid)
        result = RESULT[task](*located, **more)
        root = Path(project["models_dir"]) / MODEL
        root.mkdir(parents=True)
        (root / "weights.bin").write_bytes(b"a model file")
        (root / "model_meta.json").write_text(json.dumps(dict(
            classes=["scratch"], confidence=.5, pretrainedWeights=dict(used=True, reason=None))))
        name, saved = (("detection_evaluation.json", result) if task == "detection"
                       else ("segmentation-results.json", result["photos"]))
        (root / name).write_text(json.dumps(saved))
        with store.transaction(project) as state:
            store.add_job(state, MODEL, "training", last_state="done", frozenResults=dict(result, modelId=MODEL),
                          splitCounts=dict(val=result.get("totalPhotos") or len(result["photos"]), test=0))
        return api, project, f"/api/v2/projects/{pid}"
    return build


def told(api, base):
    """What every page of the product reads about the model."""
    path = f"{base}/models/{MODEL}"
    listed, = api.get(base + "/models").raise_for_status().json()["items"]
    return [api.get(path + "/results").raise_for_status().json()["inspectionRefusal"], listed["inspectionRefusal"],
            api.get(path + "/designation-preview").raise_for_status().json()["inspectionRefusal"]]


@pytest.mark.parametrize("task", DENSE)
def test_the_measured_model_is_not_designated(model, task):
    api, project, base = model(task, *MEASURED)
    refusal, *others = told(api, base)
    assert refusal["reason"] == "few_photos" and others == [refusal, refusal]
    assert home_summary.should_retrain(project, MODEL)
    before = store.metadata(project)[0]
    refused = api.put(f"{base}/models/{MODEL}/active", json={"reason": "현장에서 써 보려고 함"})
    assert refused.status_code == 409 and refused.json()["code"] == "model_may_not_inspect"
    assert refused.json()["message"].startswith(refusal["message"])
    assert refused.json()["details"] == {"reason": "few_photos"}
    after = store.metadata(project)[0]
    assert after.get("activeModelId") is None and designation.history(after) == designation.history(before)


@pytest.mark.parametrize("task", DENSE)
def test_a_model_that_may_inspect_is_designated_with_a_reason_for_its_misses(model, task):
    api, project, base = model(task, *ENOUGH)
    assert told(api, base) == [None, None, None] and not home_summary.should_retrain(project, MODEL)
    path = f"{base}/models/{MODEL}/active"
    assert api.put(path, json={}).json()["code"] == "reason_required"
    api.put(path, json={"reason": "놓친 위치를 확인함"}).raise_for_status()
    assert store.metadata(project)[0]["activeModelId"] == MODEL


@pytest.mark.parametrize("task", DENSE)
def test_a_return_to_such_a_model_is_refused_as_well(model, task):
    """It was the operating model under an earlier version. It stays in the history, and nobody goes back to it."""
    api, project, base = model(task, *MEASURED)
    with store.transaction(project) as state:
        state["designationHistory"] = [dict(id="1", at="2026-12-01T00:00:00+00:00", actor="local", origin="designation",
                                            modelId=MODEL, previousModelId=None)]
    assert api.put(f"{base}/models/{MODEL}/active", json={"reason": "되돌림"}).json()["code"] == "model_may_not_inspect"


@pytest.mark.parametrize("task", DENSE)
def test_a_missing_approval_of_the_pretrained_file_is_told_first(model, task, monkeypatch):
    api, _, base = model(task, *MEASURED)
    monkeypatch.setattr(designation, "needs_pretrained_file", lambda *_: True)
    assert api.put(f"{base}/models/{MODEL}/active", json={"reason": "시험"}).json()["code"] == "pretrained_required"


@pytest.mark.parametrize("task", DENSE)
@pytest.mark.parametrize("photos, objects, reason", [
    ((0, 30), (0, 30), "few_located"),
    ((29, 30), (30, 300), "few_located"),   # 10 % of the marked defects
    ((29, 30), (31, 300), None),
    ((6, 10), (6, 10), "few_photos"),
    ((7, 10), (7, 10), None),               # 70 % of the photos
])
def test_the_rule(task, photos, objects, reason):
    refusal = localization_gate.inspection_refusal(task, RESULT[task](photos, objects))
    assert (refusal and refusal["reason"]) == reason


def test_a_detection_at_the_box_limit_is_refused(model):
    api, _, base = model("detection", *ENOUGH, countsComplete=False, truncatedPhotos=3)
    assert {refusal["reason"] for refusal in told(api, base)} == {"box_limit"}
    refused = api.put(f"{base}/models/{MODEL}/active", json={"reason": "시험"}).json()
    assert refused["code"] == "model_may_not_inspect" and "박스 수가 한도를 넘은" in refused["message"]


@pytest.mark.parametrize("task, result", [
    ("classification", detection(*MEASURED)),
    ("anomaly", detection(*MEASURED)),
    ("detection", dict(detection(*MEASURED), family="patch")),
    ("detection", detection((0, 0), (0, 0))),             # nothing to locate
    ("detection", {}),
    ("detection", None),
    ("segmentation", dict(photos=[])),
    ("segmentation", dict(photos=[dict(split="val")])),   # a row that cannot be read is no finding
])
def test_what_gives_no_refusal(task, result):
    assert localization_gate.inspection_refusal(task, result) is None


def test_an_earlier_record_without_the_photo_rows_is_read_by_its_summary():
    summary = dict(photo=dict(hit=16, total=43, rate=16 / 43), object=dict(hit=21, total=51, rate=21 / 51))
    assert localization_gate.inspection_refusal("segmentation", dict(validationRecall=summary))["reason"] == "few_photos"


def test_the_list_answers_for_the_threshold_in_force(model):
    """The pages that only read saved files say nothing about a threshold that nobody evaluated."""
    _, project, _ = model("detection", *MEASURED)
    asked = lambda threshold: localization_gate.recorded_refusal(project, MODEL, dict(review_threshold=threshold))
    assert asked(None)["reason"] == asked(.5)["reason"] == "few_photos" and asked(.3) is None
    override = Path(project["models_dir"]) / MODEL / "detection_evaluation_override.json"
    override.write_text(json.dumps(detection(*ENOUGH, confidenceThreshold=.3)))
    assert asked(.3) is None and asked(.5)["reason"] == "few_photos"


def test_the_sentence_is_the_one_of_the_result_page():
    page = (REPOSITORY / "web/src/messages.result2.ts").read_text(encoding="utf-8")
    dialog = (REPOSITORY / "web/src/messages.operation.ts").read_text(encoding="utf-8")
    for message in localization_gate.REFUSALS.values():
        verdict, why = message.split(". ", 1)
        assert f"'{verdict}'" in page and f"'{why}'" in page
    assert f"'{designation.NOT_DESIGNATED}'" in dialog


@pytest.mark.parametrize("task", DENSE)
def test_unreadable_evaluation_advises_review_and_holds_passes(model, monkeypatch, task):
    api, project, base = model(task, *ENOUGH)
    read = Path.read_bytes
    def unavailable(path, *args, **kwargs):
        if path.name in ("segmentation-results.json", "detection_evaluation.json"):
            raise OSError("unavailable")
        return read(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_bytes", unavailable)
    state = store.read_state(project)
    assert home_summary.model_action(project, state, MODEL, MODEL, MODEL) == "review_model"
    listed, = api.get(base + "/models").raise_for_status().json()["items"]
    assert listed["inspectionRefusal"]["reason"] == "evaluation_unreadable"
    assert not listed.get("modelUse")
    config = dict(key=json.dumps([MODEL, .5, None, "spatial-v2"]))
    assert localization_gate.with_refusal(project, config)["baseReason"] == localization_gate.MISSING
