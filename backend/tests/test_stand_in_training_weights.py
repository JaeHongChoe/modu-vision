"""The evaluation journeys must reach their stand-in worker even on a fresh installation."""
import json
from pathlib import Path

import pytest

from backend.api.v2 import training_options
from backend.tests.test_evaluation_proves_its_photos_2026_12_25 import trainings  # noqa: F401
from backend.tests import test_no_page_compares_photos_2026_12_25 as pages


@pytest.fixture(scope="module", autouse=True)
def empty_caches(tmp_path_factory):
    # Enclose the module-scoped trainings fixture so both sets of overrides are undone in order.
    empty = tmp_path_factory.mktemp("empty")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(empty))
        patch.setenv("TORCH_HOME", str(empty))
        yield empty


def test_the_worker_reaches_the_stand_in_without_installed_weights(empty_caches, trainings, monkeypatch):  # noqa: F811
    classifiers = ("efficientnet_b0", "efficientnet_b3")
    assert not any(map(training_options.available, classifiers))
    # trainings waits for the specific exit code of the stand-in, after the separate worker's check.
    project, job = trainings("classification", "no region")
    recipe = json.loads((Path(project["models_dir"]) / job / "getitune-input.json").read_bytes())
    assert recipe["advanced"]["model"] == "efficientnet_b0" and recipe["pretrained"]
    # The page tests make a second training with a masked region. Exercise that consumer too.
    with pages.on_the_pages(trainings, monkeypatch, "classification") as there:
        masked = json.loads((there.root / "getitune-input.json").read_bytes())
        assert masked["advanced"]["model"] == "efficientnet_b0" and masked["pretrained"]
        assert there.project["id"] != project["id"]
    assert all(map(training_options.available, classifiers))
    assert not list(empty_caches.iterdir())
