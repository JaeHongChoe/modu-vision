"""YOLOX trained without pretrained weights must start from the reference priors and keep its rate.

Regression for the detection positive control that found 0 of 7 objects with 100 false boxes:
GetiTune 0.4 left the class and objectness biases at 0 (score 0.25 on every anchor) and the
mAP-plateau scheduler cut the rate to 2e-9 while the model still scored mAP 0.
"""
import json
import os
import subprocess
from pathlib import Path

import pytest

ENGINE = os.environ.get("MODU_GETITUNE_PYTHON")
ROOT = Path(__file__).resolve().parents[2]

CHECK = r"""
import json, sys
from pathlib import Path
import torch
sys.argv = ["getitune_fit"]
sys.path.insert(0, "backend/engine")
import getitune, yaml
import getitune_fit as fit
from getitune.backend.lightning.models.detection.yolox import YOLOX

torch.manual_seed(0)
model = YOLOX(model_name="yolox_tiny", label_info=2, pretrained=False).eval()
image = torch.randn(1, 3, 416, 416)
with torch.no_grad():
    before = float(model.forward_for_tracing(image)[0][0, :, 4].max())
fit.initialize_yolox_priors(model.model.bbox_head)
with torch.no_grad():
    boxes = model.forward_for_tracing(image)[0][0]
recipe = yaml.safe_load((Path(getitune.__file__).parent / "recipe/detection/yolox_tiny.yaml").read_text())
node = recipe
for part in fit.SCRATCH_PATIENCE_KEY.split(".")[:-1]:
    node = node[part]
plain = dict(pretrained=False, epochs=37)
def own(name):
    # The rounds that the engine itself waits, where the automatic plan on a processor names none.
    def stops(part):
        if isinstance(part, dict):
            if "EarlyStop" in str(part.get("class_path")):
                yield part["init_args"]["patience"]
            part = list(part.values())
        for one in part if isinstance(part, list) else ():
            yield from stops(one)
    return list(stops(yaml.safe_load((Path(getitune.__file__).parent / "recipe" / name).read_text())))
print(json.dumps(dict(
    before=before, after=float(boxes[:, 4].max()), spread=float(boxes[:, 4].max() - boxes[:, 4].min()),
    keyResolves=fit.SCRATCH_PATIENCE_KEY.rsplit(".", 1)[1] in node,
    scratch=fit.scratch_detection_settings("yolox_tiny", True, plain, {}),
    pretrained=fit.scratch_detection_settings("yolox_tiny", True, dict(plain, pretrained=True), {}),
    warm=fit.scratch_detection_settings("yolox_tiny", True, plain, {"warmStart": "job_a"}),
    segmentation=fit.scratch_detection_settings("segnext_t", False, plain, {}),
    own={name: own(name) for name in ("detection/yolox_tiny.yaml", "detection/yolox_s.yaml", "detection/yolox_tiny_tile.yaml",
         "detection/yolox_s_tile.yaml", "classification/multi_class_cls/efficientnet_b0.yaml",
         "classification/multi_class_cls/efficientnet_b3.yaml")},
    waits=dict(
        scratch=fit.default_patience(True, False, dict(plain, patience=15), {}),
        pretrained=fit.default_patience(True, False, dict(plain, pretrained=True, patience=15), {}),
        pretrainedCpu=fit.default_patience(True, False, dict(plain, pretrained=True), {}),
        warm=fit.default_patience(True, False, plain, {"warmStart": "job_a"}),
        segmentation=fit.default_patience(False, True, dict(plain, denseDefaults=True), {}),
        classification=fit.default_patience(False, False, plain, {}),
    ),
)))
"""


@pytest.mark.skipif(not ENGINE or not Path(ENGINE).is_file(),
                    reason="Set MODU_GETITUNE_PYTHON to the separate GetiTune 0.4.0 interpreter")
def test_scratch_yolox_starts_at_reference_prior_and_keeps_its_rate():
    run = subprocess.run([ENGINE, "-c", CHECK], cwd=ROOT, capture_output=True, text=True, timeout=300,
                         env=dict(os.environ, CUDA_VISIBLE_DEVICES=""))
    assert run.returncode == 0, run.stderr[-2000:]
    result = json.loads(run.stdout.strip().splitlines()[-1])
    # Without the priors every anchor scores about sigmoid(0) * sigmoid(0) = 0.25.
    assert result["before"] > 0.2
    # Reference YOLOX: sigmoid(-4.595) ** 2 = 1e-4 before any training.
    assert result["after"] < 0.01
    assert result["keyResolves"]
    assert result["scratch"] == {"model.init_args.scheduler.init_args.main_scheduler_callable.init_args.patience": 37}
    assert result["pretrained"] == result["warm"] == result["segmentation"] == {}
    # What the settings page shows (training_options: 10 for a detector with its file, 5 for a classification) is what the engine
    # waits where nothing names a number.
    assert result["own"] == {name: [10 if name.startswith("detection") else 5] for name in result["own"]}
    # A detector from nothing waits through all its rounds; every other training keeps the number it had.
    assert result["waits"] == dict(scratch=37, pretrained=15, pretrainedCpu=None, warm=None, segmentation=15,
                                   classification=None)
