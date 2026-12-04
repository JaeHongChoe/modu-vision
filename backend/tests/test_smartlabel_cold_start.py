"""Opt-in cold process regression with the installed SAM weights and runtime."""

import hashlib
import json
import os
from pathlib import Path
import subprocess

from PIL import Image
import pytest


@pytest.mark.parametrize("device", ["cpu", "cuda"])
def test_generated_defect_survives_fresh_engine_processes(tmp_path, device):
    python = os.getenv(f"MV_SAM_COLD_{device.upper()}_PYTHON")
    models = os.getenv("MV_SAM_COLD_MODELS")
    if not python or not models:
        pytest.skip("SAM cold-start engine and weights required")

    image = Image.new("RGB", (160, 96))
    pixels = []
    for y in range(image.height):
        for x in range(image.width):
            shade = (x * 7 + y * 11 + 13) % 12
            base = (150, 155, 157) if (x - 80)**2 + (y - 48)**2 < 1600 else (224, 225, 223)
            pixels.append((55, 43, 40) if 46 <= x < 86 and 34 <= y < 48 else
                          tuple(value + shade for value in base))
    image.putdata(pixels)
    path = tmp_path / "part.png"
    image.save(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    request = dict(path=str(path), digest=digest, size=[160, 96], coords=[[62.4, 40.32]], labels=[1])
    payload = json.dumps(request) + "\n" + json.dumps({**request, "path": str(tmp_path / "missing.png"),
                                                       "digest": "missing"}) + "\n"
    env = dict(os.environ, MODU_SMARTLABEL_DEVICE=device, MODU_SMARTLABEL_MODELS=models)
    env.pop("MODU_SMARTLABEL_CACHE", None)
    reference = None
    for attempt in range(24):
        result = subprocess.run(
            [python, "-m", "backend.engine.smartlabel.worker"],
            input=payload, capture_output=True, encoding="utf-8", check=True, timeout=120,
            env=env, cwd=Path(__file__).resolve().parents[2],
        )
        proposal, failure = map(json.loads, result.stdout.splitlines())
        assert proposal.get("tightBox") == [46, 34, 40, 14], (attempt, proposal, result.stderr)
        assert failure == {"error": "engine_failure"}
        assert 0.89 < proposal["score"] < 0.94
        mask = proposal["maskPng"]
        if reference is None:
            reference = mask
        assert mask == reference, (attempt, proposal["score"])


def test_worker_empty_mask_is_a_successful_empty_proposal():
    from types import SimpleNamespace

    import numpy as np

    from backend.engine.smartlabel.worker import calculate

    model = SimpleNamespace(cached=lambda *_: {}, predict=lambda *_: (np.zeros((4, 4), bool), 0.2))
    request = dict(path="unused.png", digest="cached", size=[4, 4], coords=[[1, 1]], labels=[1])
    assert calculate(model, request) == {"empty": True}
