import json
import os
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from backend.api.v2.errors import ApiV2Error
from backend.api.v2.training_options import Advanced, MODELS, resolve
from backend.engine.anomalib_recipes import RECIPES
from backend.tests.test_api_v2 import create, wait
from backend.tests.test_api_v2_patchcore import upload
from backend.tests.test_getitune_journey import daemon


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
    assert job["state"] == "done", job
    model = base + "/models/" + job["modelId"]
    assert api.get(model + "/results").json()["reason"] == "no_independent_defect_check"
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
