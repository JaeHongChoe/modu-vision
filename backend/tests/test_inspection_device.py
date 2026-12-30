"""Inspection device choice: the GPU only after a real CUDA run that matched the CPU; otherwise a stated reason."""
import json
import sys
import types

import pytest

from backend import inspection_device as device
from backend.engine import gpu_pool


class FakeSession:
    def __init__(self, ort, providers):
        self.ort = ort
        first = providers[0][0] if isinstance(providers[0], tuple) else providers[0]
        self.cuda = first == "CUDAExecutionProvider" and ort.cuda_works

    def get_providers(self):
        return ["CUDAExecutionProvider", "CPUExecutionProvider"] if self.cuda else ["CPUExecutionProvider"]

    def run(self, _outputs, feed):
        import numpy as np
        value = np.full((1, 8), 2.0, dtype=np.float32)
        return [value + (self.ort.drift if self.cuda else 0)]


def fake_ort(monkeypatch, *, providers=("CUDAExecutionProvider", "CPUExecutionProvider"), cuda_works=True, drift=0.0):
    ort = types.ModuleType("onnxruntime")
    ort.__version__ = "1.26.0"
    ort.cuda_works, ort.drift = cuda_works, drift
    ort.preloaded = 0
    ort.get_available_providers = lambda: list(providers)

    def preload_dlls(**_):
        ort.preloaded += 1
    ort.preload_dlls = preload_dlls
    ort.InferenceSession = lambda _graph, providers: FakeSession(ort, providers)
    monkeypatch.setitem(sys.modules, "onnxruntime", ort)
    monkeypatch.setattr(device, "_graph", lambda: (b"graph", None))
    return ort


def gpus(monkeypatch, names):
    monkeypatch.setattr(device, "_visible_gpus", lambda: None if names is None else list(enumerate(names)))


@pytest.mark.parametrize("configured", [False, True])
def test_remapped_device_names_physical_gpu_without_rebinding_cuda(monkeypatch, configured):
    fake_ort(monkeypatch)
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "GPU-b")
    monkeypatch.setattr(device.subprocess, "run", lambda *_a, **_kw: types.SimpleNamespace(
        stdout="0, GPU-a, A\n1, GPU-b, B\n"))
    result = device.probe({"MODU_PATCH_ORT_DEVICE": "cuda:0"} if configured else {})
    assert result["device"] == "cuda:0" and result["gpuIndex"] == 0
    assert "GPU 1(B)" in result["message"] and "CUDA 번호는 0" in result["message"]


def test_gpu_is_chosen_after_a_matching_cuda_run(monkeypatch):
    ort = fake_ort(monkeypatch)
    gpus(monkeypatch, ["RTX A", "RTX B"])
    result = device.probe({})
    assert result["device"] == "cuda:1" and result["reason"] == "gpu"  # last GPU: training fills from the first
    assert ort.preloaded == 1
    assert "GPU 1(RTX B)" in result["message"] and result["fix"] is None


def test_silent_cpu_fallback_is_refused(monkeypatch):
    fake_ort(monkeypatch, cuda_works=False)
    gpus(monkeypatch, ["RTX A"])
    result = device.probe({})
    assert result["device"] == "cpu" and result["reason"] == "provider_failed"
    assert "CPU에서 실행합니다" in result["message"] and result["fix"]


def test_numerical_mismatch_keeps_the_cpu(monkeypatch):
    fake_ort(monkeypatch, drift=0.5)
    gpus(monkeypatch, ["RTX A"])
    assert device.probe({})["reason"] == "mismatch"


@pytest.mark.parametrize("names, environ, reason", [
    (None, {}, "no_gpu"),
    ([], {"CUDA_VISIBLE_DEVICES": ""}, "hidden"),
    (["RTX A"], {"MV_INSPECTION_DEVICE": "cpu"}, "disabled"),
    (["RTX A"], {"MODU_PATCH_ORT_DEVICE": "cpu"}, "disabled"),
    (["RTX A"], {"MODU_PATCH_ORT_DEVICE": "cuda:3"}, "provider_failed"),
])
def test_cpu_reasons(monkeypatch, names, environ, reason):
    fake_ort(monkeypatch)
    gpus(monkeypatch, names)
    result = device.probe(environ)
    assert (result["device"], result["reason"]) == ("cpu", reason)
    assert result["message"].endswith("실행합니다.") or "까닭" in result["message"]


def test_cpu_build_names_the_missing_runtime(monkeypatch):
    fake_ort(monkeypatch, providers=("CPUExecutionProvider",))
    gpus(monkeypatch, ["RTX A"])
    result = device.probe({})
    assert result["reason"] == "runtime_missing" and "deploy/install" in result["fix"]


def test_configured_gpu_is_respected_and_checked(monkeypatch):
    fake_ort(monkeypatch)
    gpus(monkeypatch, ["RTX A", "RTX B"])
    result = device.probe({"MODU_PATCH_ORT_DEVICE": "cuda:0"})
    assert result["device"] == "cuda:0" and result["reason"] == "configured"


def test_cli_writes_the_state_and_prints_the_device(monkeypatch, tmp_path, capsys):
    fake_ort(monkeypatch)
    gpus(monkeypatch, ["RTX A"])
    monkeypatch.delenv("MODU_PATCH_ORT_DEVICE", raising=False)
    monkeypatch.delenv("MV_INSPECTION_DEVICE", raising=False)
    monkeypatch.setattr(device, "_PROBE_COMMAND",
                        [sys.executable, "-c", f"print({json.dumps(device.probe())!r})"])
    from backend.tests.prepared_installation import prepare
    prepare(tmp_path)
    assert device.main(["probe", "--data", str(tmp_path), "--print-device"]) == 0
    out = capsys.readouterr()
    assert out.out.strip() == "cuda:0" and "GPU 0" in out.err
    saved = json.loads((tmp_path / "state" / device.STATE).read_text(encoding="utf-8"))
    assert saved["device"] == "cuda:0" and device.read(str(tmp_path))["reason"] == "gpu"
    assert (tmp_path / "state" / device.STATE).stat().st_mode & 0o077 == 0


def _inventory(monkeypatch, own_pid):
    rows = {"gpu": [["0", "GPU-a", "RTX", "24000", "20000"]], "compute-apps": [["GPU-a", str(own_pid)]]}
    monkeypatch.setattr(gpu_pool, "query", lambda kind, _fields: rows[kind])
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    return gpu_pool.inventory([])


def test_the_servers_own_inspection_sessions_are_not_an_outside_process(monkeypatch):
    import os
    assert _inventory(monkeypatch, os.getpid())[0]["externalProcess"] is False
    assert _inventory(monkeypatch, 1)[0]["externalProcess"] is True


def test_a_shared_inspection_gpu_stays_open_for_training(monkeypatch, tmp_path):
    from backend.engine.shared_scheduler import ResourceLeases

    monkeypatch.setattr(gpu_pool, "inventory", lambda leases: [dict(
        index=0, logicalIndex=0, uuid="0", freeMiB=20000, externalProcess=False,
        heldBy=[r["job_id"] for r in leases])])
    spec = dict(estimatedBytes=1024**3)
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cuda:0")
    monkeypatch.delenv("MODU_PATCH_ORT_SHARED", raising=False)
    assert gpu_pool.claim(ResourceLeases(tmp_path / "dedicated"), "job", spec)[1] == "no_free_gpu"
    monkeypatch.setenv("MODU_PATCH_ORT_SHARED", "1")
    assert gpu_pool.claim(ResourceLeases(tmp_path / "shared"), "job", spec)[0]["selector"] == "0"


@pytest.mark.parametrize("drift", [0.0002, float("nan")])
def test_probe_rejects_reduced_precision(monkeypatch, drift):
    fake_ort(monkeypatch, drift=drift)
    gpus(monkeypatch, ["RTX A"])
    assert device.probe({})["reason"] == "mismatch"


def test_continuing_fallback_and_recovery(tmp_path, monkeypatch):
    monkeypatch.setenv("MV_DATA", str(tmp_path))
    monkeypatch.delenv("MV_INSPECTION_DEVICE", raising=False)
    monkeypatch.delenv("MODU_PATCH_ORT_DEVICE", raising=False)
    cpu = dict(device="cpu", checkedAt="first", reason="no_gpu")
    from backend.tests.prepared_installation import prepare
    prepare(tmp_path)
    device.write(tmp_path, cpu)
    assert device.fallback() is None
    device.write(tmp_path, dict(device="cuda:0", reason="gpu"))
    device.write(tmp_path, cpu)
    device.write(tmp_path, dict(cpu, checkedAt="second"))
    assert device.fallback()["since"] == "first"
    assert device.FIX["no_gpu"] in device.fallback()["message"]
    monkeypatch.setenv("MV_INSPECTION_DEVICE", "cpu")
    assert device.fallback() is None
    monkeypatch.delenv("MV_INSPECTION_DEVICE")
    device.write(tmp_path, dict(device="cuda:0", reason="gpu"))
    assert device.fallback() is None
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cuda:0")
    monkeypatch.setattr(device, "_cpu_graphs", {})
    device.judged("one", ["CPUExecutionProvider"])
    first = device.fallback()
    device.judged("two", ["CUDAExecutionProvider"])
    device.judged("one", ["CPUExecutionProvider"])
    assert first and device.fallback() == first
    device.judged("one", ["CUDAExecutionProvider"])
    assert device.fallback() is None


def test_session_reports_the_provider_that_returned_the_answer(tmp_path, monkeypatch):
    from backend.engine import inspection_session
    ort = fake_ort(monkeypatch)
    monkeypatch.setenv("MODU_PATCH_ORT_DEVICE", "cuda:0")
    monkeypatch.delenv("MV_INSPECTION_DEVICE", raising=False)
    monkeypatch.setattr(device, "_cpu_graphs", {})
    engine = FakeSession(ort, ["CUDAExecutionProvider"])
    monkeypatch.setattr(inspection_session, "_reference", lambda *_: engine)
    session = inspection_session.session(tmp_path / "model.onnx")
    engine.cuda = False
    session.run(None, {})
    assert device.fallback()
    engine.cuda = True
    session.run(None, {})
    assert device.fallback() is None


def test_read_only_probe_needs_no_installation_and_never_writes(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MV_DATA", raising=False)
    monkeypatch.setattr(device, "checked_probe", lambda: dict(device="cuda:2", message="검사 장치를 확인했습니다."))
    monkeypatch.setattr(device, "write", lambda *_: pytest.fail("unexpected record"))
    assert device.main(["probe-read-only", "--print-device"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "cuda:2\n" and captured.err == "검사 장치를 확인했습니다.\n"
    with pytest.raises(SystemExit) as rejected:
        device.main(["probe-read-only", "--data", "missing"])
    assert rejected.value.code == 2 and not list(tmp_path.iterdir())
