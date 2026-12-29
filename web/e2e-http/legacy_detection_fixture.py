"""Give synthetic detectors the validation-only record kept by earlier ordinary trainings."""
import json
from pathlib import Path
import sys

from backend.api.v2 import store
from backend.engine import model_files
from backend.engine.getitune_detection import Detector, INPUT, OWN_EVALUATION

from .evaluation_charts_fixture import project_of
from .evaluation_fixture import record_files


def validation_only(project, model):
    root = Path(project["models_dir"]) / model
    recipe = json.loads((root / INPUT).read_text(encoding="utf-8"))
    saved = json.loads((root / OWN_EVALUATION).read_text(encoding="utf-8"))
    held = recipe.pop("heldOutRows")
    assert saved["split"] == "test" and len(held) == len(saved["testScores"]) == 8
    assert saved["validation"]["split"] == "val"
    (root / INPUT).write_text(json.dumps(recipe), encoding="utf-8")
    # The validation scores alone cannot reconstruct the boxes a detector missed.
    # Measure the validation rows again so their mistakes and per-class counts agree.
    validation = Detector(project, model).evaluate()
    assert validation["split"] == "val" and validation["totalPhotos"] == 8
    with model_files.measuring(root, OWN_EVALUATION) as written:
        (root / OWN_EVALUATION).write_text(json.dumps(validation), encoding="utf-8")
        written()
    # The first look above also froze the modern test result in the job row.
    # Start this earlier fixture before its first look, with only its validation file.
    with store.edit_job(project, model) as entry:
        frozen = entry.pop("frozenResults", None)
        assert frozen is None or frozen["split"] == "test"
    record_files(project, model)


if __name__ == "__main__":
    project = project_of(sys.argv[1], sys.argv[2])
    for model in sys.argv[3:]:
        validation_only(project, model)
