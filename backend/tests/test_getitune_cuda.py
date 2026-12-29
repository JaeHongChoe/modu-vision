"""Exercise the isolated engine on a real CUDA host, using a private live API."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from backend.tests.test_getitune_journey import daemon, unlearned_is_kept, test_real_classification_restart_predict_and_cancel as classification
from backend.tests.test_api_v2_detection import test_cpu_journey as detection


@pytest.fixture
def cuda_engine(monkeypatch):
    if sys.platform != "linux":
        pytest.skip("The live CUDA checks require the Linux development server")
    engine = os.environ.get("MODU_GETITUNE_CUDA_PYTHON") or os.environ.get("MODU_GETITUNE_PYTHON")
    if not engine or not Path(engine).is_file():
        pytest.skip("Set MODU_GETITUNE_CUDA_PYTHON to the CUDA engine interpreter")
    if subprocess.run([engine, "-I", "-c", "import torch, getitune; assert torch.cuda.is_available()"]).returncode:
        pytest.skip("GetiTune CUDA interpreter and a visible CUDA GPU are required")
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", engine)


@pytest.fixture
def one_card(monkeypatch):
    """Every card takes a training of its own, so only a server that sees one card lets the second project wait."""
    names = subprocess.check_output(["nvidia-smi", "--query-gpu=uuid", "--format=csv,noheader"], text=True).split()
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", (os.environ.get("CUDA_VISIBLE_DEVICES") or names[0]).split(",")[0].strip())


@pytest.mark.parametrize("journey", [classification, detection], ids=["classification", "detection"])
def test_cuda_journey(cuda_engine, daemon, tmp_path, journey, request):
    args = [request.getfixturevalue("unlearned_is_kept")] if journey is detection else []
    journey(*args, lambda: daemon("cuda"), tmp_path)
    metadata, = tmp_path.glob("projects/*/models/*/model_meta.json")
    model = json.loads(metadata.read_text())
    assert model["training_device"] == "cuda:0"
    assert model["visible_gpu_count"] == 1 and model["peak_reserved_bytes"] > 0


def test_cuda_cancel_releases_card_and_runs_queued_project(cuda_engine, one_card, daemon, tmp_path):
    import time
    from backend.tests.test_api_v2 import create, wait
    from backend.tests.learnable_photos import imported_learnable

    api, _ = daemon("cuda")
    ids = [create(api, f"queue-{i}") for i in range(2)]
    for project in ids:
        imported_learnable(api, project, per_label=24)

    def start(project, speed, **options):
        response = api.post(f"/api/v2/projects/{project}/training", json={"speed": speed, **options})
        assert response.status_code == 202, response.text
        return response.json()["id"]

    def allocations():
        rows = subprocess.check_output(["nvidia-smi", "--query-compute-apps=pid,gpu_uuid,used_memory",
                                       "--format=csv,noheader,nounits"], text=True).splitlines()
        return [line.split(", ") for line in rows]

    # Two classes of few photos train the quick classifier by default: one pass without steps, over in seconds.
    # EfficientNet reports its steps and runs long enough to be cancelled half way.
    active = start(ids[0], "precise", advanced={"model": "efficientnet_b0"})
    progress = wait(api, ids[0], active, condition=lambda job: job["stage"] == "training" and (job["step"] or 0) > 0)
    assert progress["state"] == "running" and progress["step"] > 0
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        owned = []
        for pid, gpu, mib in allocations():
            try:
                args = Path(f"/proc/{pid}/cmdline").read_bytes()
            except (FileNotFoundError, PermissionError):
                continue
            if active.encode() in args and b"getitune_fit.py" in args and int(mib) > 0:
                owned.append((pid, gpu, mib))
        if owned:
            break
        time.sleep(.25)
    assert len(owned) == 1
    print("Active GetiTune PID, GPU UUID and MiB:", owned)
    queued = start(ids[1], "fast")
    status = api.get(f"/api/v2/projects/{ids[1]}/jobs/{queued}").json()
    assert status["state"] == "queued", status
    api.post(f"/api/v2/projects/{ids[0]}/jobs/{active}/cancel").raise_for_status()
    stopped = wait(api, ids[0], active)
    assert stopped["state"] == "stopped" and stopped["cancel"]["reservationReleased"]
    assert all(pid != owned[0][0] for pid, _, _ in allocations())
    assert wait(api, ids[1], queued)["state"] == "done"


def test_cuda_request_with_hidden_devices_fails_before_admission(monkeypatch):
    from types import SimpleNamespace
    from backend.api.v2.errors import ApiV2Error
    from backend.api.v2.routes import _getitune_device

    engine = os.environ.get("MODU_GETITUNE_PYTHON")
    if not engine or not Path(engine).is_file():
        pytest.skip("Set MODU_GETITUNE_PYTHON to the isolated engine")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(device_preference="cuda")))
    with pytest.raises(ApiV2Error) as error:
        _getitune_device(request)
    assert error.value.status == 503 and error.value.code == "engine_unavailable"
    assert "CUDA_VISIBLE_DEVICES" not in error.value.message
    assert error.value.details == {"environmentVariables": ["MODU_GETITUNE_PYTHON", "CUDA_VISIBLE_DEVICES"]}
