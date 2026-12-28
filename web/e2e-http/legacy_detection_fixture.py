"""Give synthetic detectors the validation-only record kept by earlier ordinary trainings."""
import json
from pathlib import Path
import sys

from backend.engine import model_files
from backend.engine.getitune_detection import INPUT, OWN_EVALUATION

from .evaluation_charts_fixture import project_of
from .evaluation_fixture import record_files


def validation_only(project, model):
    root = Path(project["models_dir"]) / model
    recipe = json.loads((root / INPUT).read_text(encoding="utf-8"))
    saved = json.loads((root / OWN_EVALUATION).read_text(encoding="utf-8"))
    assert saved["split"] == "test" and len(recipe.pop("heldOutRows")) == len(saved["testScores"]) == 8
    assert saved["validation"]["split"] == "val"
    (root / INPUT).write_text(json.dumps(recipe), encoding="utf-8")
    # Before test photos were measured, only the validation counts and scores were saved.
    validation = {key: saved[key] for key in ("validationScores", "inclusiveCutoff", "confidenceThreshold",
                                               "defaultThreshold", "iouThreshold", "boxLimit", "evaluatedAt")}
    validation.update(saved["validation"], mistakes=[])
    (root / model_files.MEASURED).unlink(missing_ok=True)
    with model_files.measuring(root, OWN_EVALUATION) as written:
        (root / OWN_EVALUATION).write_text(json.dumps(validation), encoding="utf-8")
        written()
    record_files(project, model)


if __name__ == "__main__":
    project = project_of(sys.argv[1], sys.argv[2])
    for model in sys.argv[3:]:
        validation_only(project, model)
