import json
import os
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from backend.api.v2.errors import ApiV2Error
from backend.api.v2.training_options import Advanced, MODELS, resolve
from backend.engine.anomalib_recipes import RECIPES
from backend.tests.evaluation_record import named_by_the_engine
from backend.tests.test_api_v2 import create, wait
from backend.tests.test_api_v2_patchcore import upload
from backend.tests.test_getitune_journey import daemon
from backend.tests.training_end import require_done


@pytest.mark.parametrize("choice", list(RECIPES))
def test_refuse_missing_weights(choice, tmp_path, monkeypatch):
    monkeypatch.setenv("MODU_ANOMALY_WEIGHTS", str(tmp_path / "missing.safetensors"))
    with pytest.raises(ApiV2Error):
        resolve("anomaly", Advanced(model=choice), {}, "cpu", enforce_memory=False)


def test_refuse_unverified_teacher_and_disabled_pretraining():
    assert MODELS["anomaly"][0] == "resnet18.a1_in1k"
    for opts in [Advanced(model="efficientad"), Advanced(model="anomalib_stfpm", pretrained=False)]:
        with pytest.raises(ApiV2Error):
            resolve("anomaly", opts, {}, "cpu", enforce_memory=False)


def test_padim_journey(daemon, tmp_path):
    if not all(Path(os.getenv(key, "")).is_file() for key in ("MODU_ANOMALY_PYTHON", "MODU_ANOMALY_WEIGHTS")):
        pytest.skip("Needs isolated anomalib and its ResNet-18 file")
    api, _ = daemon()
    project = create(api, "PaDiM 검사", "anomaly")
    base = f"/api/v2/projects/{project}"
    images = upload(api, project, 8)
    catalogue = api.get(base + "/training/catalogue").json()
    assert {r["model"] for r in catalogue["models"]} >= set(RECIPES)
    accepted = api.post(base + "/training", json={"advanced": {"model": "anomalib_padim"}})
    assert accepted.status_code == 202, accepted.text
    job = wait(api, project, accepted.json()["id"], timeout=360)
    require_done(job)
    model = base + "/models/" + job["modelId"]
    result = api.get(model + "/results").json()
    assert result["reason"] == "no_independent_defect_check"
    named_by_the_engine(tmp_path, job["modelId"], result)
    api.patch(base, json={"reviewThreshold": 1}).raise_for_status()
    prediction = api.post(model + "/predict", files={"file": images[0][1]}).json()
    assert prediction["verdict"] == "REVIEW", prediction
    package = api.get(model + "/package")
    package.raise_for_status()
    with ZipFile(BytesIO(package.content)) as archive:
        meta = json.loads(archive.read("metadata.json"))
        assert meta["engine"] == "anomalib/padim"
        assert meta["weightsSha256"] == RECIPES["anomalib_padim"].sha256


def test_tampered_backbone_is_refused(tmp_path):
    from backend.engine.anomalib_recipes import verify_weights
    spec = RECIPES["anomalib_dinomaly"]
    path = tmp_path / spec.filename
    path.write_bytes(b"unapproved replacement")
    with pytest.raises(ValueError, match="checksum"):
        verify_weights(path, spec.sha256)


@pytest.mark.parametrize("method,encoder_size", [
    ("anomalydino_s", "small"), ("anomalydino_b", "base"), ("dinomaly", "small"), ("dinomaly_b", "base"),
])
def test_dino_catalogue_uses_operator_checkpoint(method, encoder_size):
    recipe = RECIPES["anomalib_" + method]
    assert recipe.method == method
    assert recipe.backbone == f"dinov2reg_vit_{encoder_size}_14"
    assert recipe.weight_source.endswith("/" + recipe.filename)
    assert len(bytes.fromhex(recipe.sha256)) == 32
    assert recipe.epochs == (1 if method.startswith("anomalydino") else 8)


def test_dino_memory_matching_preserves_map_coordinates_and_uniform_fallback():
    torch = pytest.importorskip("torch")
    from backend.engine.dino_neighbours import DinoNeighbours

    tokens = torch.zeros(1, 1024, 2)
    tokens[:, :, 0] = 1
    assert DinoNeighbours.foreground(tokens).all()

    class Probe(DinoNeighbours):
        def patches(self, batch):
            return tokens

        @staticmethod
        def foreground(features):
            return torch.ones(features.shape[:2], dtype=torch.bool)

    model = Probe(torch.nn.Identity())
    model.bank = torch.tensor([[1., 0.]])
    photo = torch.zeros(1, 3, 32, 32)
    assert model(photo).count_nonzero() == 0
    tokens[0, 19] = torch.tensor([0., 1.])
    grid = model(photo)
    assert grid.shape == (1, 1, 32, 32)
    assert grid[0, 0, 0, 19] == 1
    assert grid.count_nonzero() == 1


def test_dino_rotations_only_augment_small_reference_sets():
    torch = pytest.importorskip("torch")
    from backend.engine.dino_neighbours import DinoNeighbours

    photo = torch.arange(64, dtype=torch.float32).reshape(1, 1, 8, 8)
    views = list(DinoNeighbours.views(photo, few_shot=True))
    assert len(views) == 8
    assert all(v.shape == photo.shape and torch.isfinite(v).all() for v in views)
    assert torch.equal(views[2], photo.rot90(1, (-2, -1)))
    assert len({v.contiguous().numpy().tobytes() for v in views}) == 8
    assert list(DinoNeighbours.views(photo, few_shot=False))[0] is photo
