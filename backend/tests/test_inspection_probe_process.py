"""R505: the cuDNN dependency and the installed probe's failure boundary."""
import ctypes
from importlib import metadata
import os
from pathlib import Path
import signal
import sys
from types import SimpleNamespace

import pytest

from backend import inspection_device as device


@pytest.mark.parametrize("owner,missing", [("cu13", False), ("cu12", False), ("cu13", True)])
def test_load_cublas_before_ort(monkeypatch, tmp_path, owner, missing):
    calls = []
    site = tmp_path / "site-packages"
    directory = site / "nvidia/cu13/lib"
    directory.mkdir(parents=True)
    blas = directory / "libcublasLt.so.13"
    if not missing:
        blas.touch()
    for name in ("nvidia_cudnn_" + owner, "nvidia_cublas"):
        dist = site / (name + "-1.dist-info")
        dist.mkdir()
        (dist / "METADATA").write_text(f"Name: {name.replace('_', '-')}\nVersion: 1\n")
    # Ignore packages of the test host, even on a CUDA builder.
    def wheel(name):
        for dist in metadata.distributions(path=[str(site)]):
            if dist.name == name:
                return dist
        raise metadata.PackageNotFoundError(name)

    def load(name):
        calls.append(name)
        if not Path(name).is_file():
            raise OSError("missing")

    monkeypatch.setattr(metadata, "distribution", wheel)
    monkeypatch.setattr(ctypes, "CDLL", load)
    monkeypatch.setitem(sys.modules, "onnxruntime", SimpleNamespace(
        get_available_providers=lambda: ["CUDAExecutionProvider"],
        preload_dlls=lambda **kw: calls.append("ort")))
    device.preload()
    assert calls[-1] == "ort"
    if owner == "cu13":
        assert str(blas) in calls[:-1]
    else:
        assert calls == ["ort"]


@pytest.mark.parametrize("body,reason", [
    ("os.abort()", f"신호 {int(signal.SIGABRT)}"),
    ("time.sleep(60)", "시간 안에 끝나지 않았습니다"),
    ("print('not an answer')", "읽을 수 없"),
    ("print('{}')", "읽을 수 없"),
    ("sys.exit(7)", "종료 코드 7"),
], ids=["signal", "timeout", "text", "incomplete", "nonzero"])
def test_failed_probe_replaces_old_gpu_record(tmp_path, monkeypatch, capsys, body, reason):
    monkeypatch.setenv("MV_DATA", str(tmp_path))
    monkeypatch.delenv("MODU_PATCH_ORT_DEVICE", raising=False)
    monkeypatch.delenv("MV_INSPECTION_DEVICE", raising=False)
    from backend.tests.prepared_installation import prepare
    prepare(tmp_path)
    device.write(tmp_path, dict(device="cuda:0", reason="gpu"))
    pid_file = tmp_path / "child"
    code = f"""
import os, sys, time
from pathlib import Path
if os.name == 'posix':
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
Path({str(pid_file)!r}).write_text(str(os.getpid()))
print('earlier line', file=sys.stderr)
print('loader detail', file=sys.stderr, flush=True)
{body}
"""
    if body == "time.sleep(60)":
        monkeypatch.setattr(device, "PROBE_TIMEOUT", 1, raising=False)
    monkeypatch.setattr(device, "_PROBE_COMMAND", [sys.executable, "-c", code], raising=False)
    assert device.main(["probe", "--data", str(tmp_path), "--print-device"]) == 0
    out = capsys.readouterr()
    saved = device.read()
    assert saved["reason"] == "provider_failed"
    assert saved["device"] == out.out.strip() == "cpu"
    assert reason in saved["detail"] and saved["detail"].endswith("loader detail")
    assert len(saved["detail"].splitlines()) == 1 and "earlier line" not in saved["detail"]
    assert out.err.splitlines() == [saved["message"], saved["fix"]]
    assert saved["fix"] and saved["fix"] in device.fallback()["message"]
    assert device.fallback()["since"] == saved["cpuSince"] == saved["checkedAt"]
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text()), 0)
