"""A detector measured at another criterion than its own: which files made the measurement, and does the project know it?

The evaluation at the model's own threshold is one of the files of the model. The one at another threshold is not, so for
the operating model it is evidence only when the project record names it (``model_binding``)."""
import json
from pathlib import Path

import pytest

from backend.api.v2 import localization_gate, model_binding, store, stored_results
from backend.engine import model_files
from backend.engine.getitune_detection import OTHER_EVALUATION, OWN_EVALUATION, Detector
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_certifying_cohort_2026_12_22 import detector
from backend.tests.test_operating_model import _project

MODEL = "job_measured"


@pytest.fixture
def project(server, monkeypatch):
    app, api = server
    project = _project(app, create(api, "기준별 측정", "detection"))
    made = detector(Path(project["project_dir"]), True, missed=0, score=.7)
    made.root = made.root.rename(made.root.with_name(MODEL))
    (made.root / "detector.onnx").write_bytes(b"fixture")
    (made.root / "model_meta.json").write_text(json.dumps(made.meta))
    monkeypatch.setattr(Detector, "predict", lambda self, image, minimum_score=0: made.predict(image))
    project = dict(project, models_dir=str(made.root.parent))
    with store.transaction(project) as state:
        store.add_job(state, MODEL, "training", last_state="done")
        state["activeModelId"] = MODEL
    return project


def folder(project):
    return Path(project["models_dir"]) / MODEL


def recorded(project, cutoff=.4):
    return Detector(project, MODEL).recorded_evaluation(cutoff)


def edit(project, **values):
    path = folder(project) / OTHER_EVALUATION
    path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), **values)), encoding="utf-8")


def replace_measurement(project):
    """A different but internally consistent result. Only its comparison with the designation can rule it out."""
    saved = stored_results.file(project, MODEL, OTHER_EVALUATION)
    extra = [next(row for row in saved["testScores"] if row[0])] * 64
    edit(project, defectivePhotos=99, photosWithMatchedDefect=99, totalPhotos=104,
         testScores=saved["testScores"] + extra, perClass=dict(pit=dict(found=99, missed=0, false=0)))
    assert stored_results.file(project, MODEL, OTHER_EVALUATION)["defectivePhotos"] == 99


@pytest.mark.parametrize("values", [dict(defectivePhotos=99, photosWithMatchedDefect=99), dict(defectivePhotos=99)])
def test_damaged_measurement_is_not_replaced_by_a_new_one(project, values):
    model_binding.load(project, MODEL)
    detector = Detector(project, MODEL)
    detector.saved_evaluation(.4)
    edit(project, **values)
    with pytest.raises(stored_results.Unread):
        recorded(project)
    with pytest.raises(stored_results.Unread):
        detector.saved_evaluation(.4)
    assert json.loads((folder(project) / OTHER_EVALUATION).read_text(encoding="utf-8"))["defectivePhotos"] == 99


def test_a_measurement_of_the_operating_model_counts_only_as_the_project_recorded_it(project):
    files = model_binding.load(project, MODEL)
    assert recorded(project) is None
    Detector(project, MODEL).saved_evaluation(.4)
    assert recorded(project)["defectivePhotos"] == 35
    with model_files.using(files):  # while a photo is judged as well
        assert recorded(project)["defectivePhotos"] == 35
    assert model_binding.load(project, MODEL).digest == files.digest  # it is no change of the model

    replace_measurement(project)
    assert recorded(project) is None
    # Opening the result measures again instead of showing the edited figures.
    assert Detector(project, MODEL).saved_evaluation(.4)["defectivePhotos"] == 35
    assert recorded(project)["defectivePhotos"] == 35


def test_a_designation_takes_over_what_was_measured_before_it(project):
    Detector(project, MODEL).saved_evaluation(.4)
    current = model_binding.identity(project, MODEL)
    with store.transaction(project) as state:
        model_binding.record(state, MODEL, current, "designation")
    assert recorded(project)["defectivePhotos"] == 35
    replace_measurement(project)
    assert recorded(project) is None
    # Other model files bring nothing along.
    (folder(project) / "detector.onnx").write_bytes(b"another model")
    assert "measurement" not in model_binding.identity(project, MODEL)


def test_a_changed_operating_model_is_measured_once_for_the_screen_and_never_for_evidence(project, monkeypatch):
    model_binding.load(project, MODEL)
    (folder(project) / "orientation.onnx").write_bytes(b"added")
    with pytest.raises(model_binding.Changed):
        model_binding.load(project, MODEL)
    assert Detector(project, MODEL).saved_evaluation(.4)["defectivePhotos"] == 35
    monkeypatch.setattr(Detector, "evaluate", lambda *_: pytest.fail("measured again"))
    assert Detector(project, MODEL).saved_evaluation(.4)["defectivePhotos"] == 35
    assert recorded(project) is None


def test_the_measurement_speaks_for_every_file_that_judges_and_for_no_other(project):
    Detector(project, MODEL).saved_evaluation()
    made = Detector(project, MODEL).identity()
    assert json.loads((folder(project) / OWN_EVALUATION).read_text(encoding="utf-8"))["measuredWith"] == made
    (folder(project) / "last.pth").write_bytes(b"checkpoint")
    assert Detector(project, MODEL).identity() == made and Detector(project, MODEL).unchanged()
    for name in ("orientation.onnx", "enhancement.onnx"):
        (folder(project) / name).write_bytes(b"added")
        assert Detector(project, MODEL).identity() != made and not Detector(project, MODEL).unchanged()
        (folder(project) / name).unlink()
    assert Detector(project, MODEL).unchanged()


def test_the_validation_photos_hold_the_operating_detector_at_another_threshold_too(project, monkeypatch):
    def evaluate(self, cutoff=None):
        good, bad = dict(pit=dict(found=30, missed=0, false=0)), dict(pit=dict(found=0, missed=30, false=0))
        return dict(split="test", inclusiveCutoff=True, confidenceThreshold=cutoff, countsComplete=True, perClass=good,
                    testScores=[], validationScores=[], validation=dict(split="val", countsComplete=True, perClass=bad))

    files = model_binding.load(project, MODEL)
    monkeypatch.setattr(Detector, "evaluate", evaluate)
    with model_files.using(files):
        saved = Detector(project, MODEL).saved_evaluation(.4)
        assert not localization_gate.sufficient_localization(localization_gate.weaker_counts(saved))
        assert saved == Detector(project, MODEL).saved_evaluation(.4)
