"""Exercise a chosen detector when the installation omits another optional engine."""
import pytest

from scripts.rebuild import team_demo_smoke as smoke


def test_optional_engine_does_not_block_selected_detector(monkeypatch):
    models = [dict(model=name, engineAvailable=installed, trainable=installed, pretrainedAvailable=False)
              for name, installed in (("yolox_tiny", True), ("rfdetr_nano_obb", False))]
    monkeypatch.setattr(smoke, "call", lambda *args, **kwargs: {"models": models, "default": "yolox_tiny"})

    class StartedPhotoPreparation(Exception):
        pass

    def prepare(index, task):
        assert (index, task) == (0, "detection")
        raise StartedPhotoPreparation

    monkeypatch.setattr(smoke, "image", prepare)
    with pytest.raises(StartedPhotoPreparation):
        smoke.exercise(None, "", "", "detection", "")
    with pytest.raises(AssertionError, match="rfdetr_nano_obb cannot train"):
        smoke.exercise(None, "", "", "detection", "rfdetr_nano_obb")
