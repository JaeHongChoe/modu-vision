from backend.api.v2 import model_description
from backend.tests.model_fixture import write_model


def test_training_files_are_readable(tmp_path):
    for kind in ("classification", "frozen_classifier", "patch", "detection", "segmentation", "anomaly",
                 "image_enhancement", "text_reading"):
        root = tmp_path / kind
        meta = write_model(root, kind)
        project = dict(models_dir=tmp_path, task=meta.get("task", "anomaly"))
        name = "patchcore-input.json" if kind == "anomaly" else "model_meta.json"
        meta.pop("paths", None)  # The public readers omit training paths.
        assert model_description.file(root / name, required=True) == meta
        assert model_description.require(project, kind) == ({} if kind == "text_reading" else meta)
