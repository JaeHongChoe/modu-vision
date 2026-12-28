"""Training memory, engine exits and inspection GPU visibility."""
from types import SimpleNamespace

import pytest

from backend import inspection_device


@pytest.mark.parametrize("selector", ["GPU-not-installed", "9", ""])
def test_unmatched_gpu_is_distinct_from_empty(monkeypatch, selector):
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", selector)
    monkeypatch.delenv("MODU_PATCH_ORT_DEVICE", raising=False)
    monkeypatch.delenv("MV_INSPECTION_DEVICE", raising=False)
    monkeypatch.setattr(inspection_device.subprocess, "run", lambda *a, **k: SimpleNamespace(
        stdout="0, GPU-a, Device A\n"))
    result = inspection_device.probe()
    assert result["device"] == "cpu"
    if selector:
        assert result["reason"] == "unknown_gpu"
        assert selector in result["message"] and "비어" not in result["message"]
        assert "nvidia-smi -L" in result["fix"]
    else:
        assert result["reason"] == "hidden" and "비어 있어" in result["message"]


@pytest.mark.parametrize("code", [-9, 137])
@pytest.mark.parametrize("before,after,free,seconds,evidence", [
    (None, None, 8000, 1, None),
    (3, 3, 8000, 1, None),
    (3, 4, 8000, 1, "oom_kill"),
    (None, 4, None, 1, None),
    (4, 3, 1024, 1, None),
    (None, None, 1023, 5, "1 GiB"),
    (3, 3, 1023, 6, None),
])
def test_engine_kill_needs_evidence(monkeypatch, code, before, after, free, seconds, evidence):
    from backend.engine import training_exit
    from backend.api.v2.training_history import explain

    now = 20
    monkeypatch.setattr(training_exit.time, "monotonic", lambda: now)
    events = iter([before, after])
    monkeypatch.setattr(training_exit, "oom_kills", lambda: next(events))
    monkeypatch.setattr(training_exit, "_counter", lambda *_: free * 1024 if free is not None else None)
    observation = training_exit.MemoryEvidence()
    now += seconds
    message = observation.failure(code)
    if evidence:
        assert evidence in message
        assert explain(message)["code"] == "out_of_memory"
    else:
        assert message == (f"학습 엔진이 서버에서 강제 종료되었습니다 (종료 코드 {code}). 원인을 알 수 없습니다. "
                           "자세한 내용은 학습 작업 폴더의 local_worker.log에 있습니다.")
        assert explain(message) == dict(code="worker_stopped", detail=message)


@pytest.mark.parametrize("group", ["/system.slice/example.service", "/", None])
def test_service_counter_is_optional(monkeypatch, group):
    from backend.engine import training_exit

    def read(path, **kwargs):
        if str(path) == "/proc/self/cgroup":
            return "0::" + (group or "/absent")
        if group and str(path) == "/sys/fs/cgroup" + group.rstrip("/") + "/memory.events":
            return "oom 7\noom_kill 3\n"
        raise FileNotFoundError()

    monkeypatch.setattr(training_exit.Path, "read_text", read)
    assert training_exit.oom_kills() == (3 if group else None)


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
@pytest.mark.parametrize("line,code", [("CUDA out of memory", -9),
                                      ("DefaultCPUAllocator: can't allocate memory", 1),
                                      ("CUDA error: out of memory", 137),
                                      ("SIGKILL", -9)])
def test_adapter_reads_engine_errors(monkeypatch, tmp_path, line, code, stream):
    import threading
    from contextlib import nullcontext
    from backend.engine import getitune_adapter as adapter, training_exit
    from backend.api.v2.training_history import explain

    monkeypatch.setattr(training_exit, "_counter", lambda *_: None)
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", "engine")
    monkeypatch.setattr(adapter, "ClassificationDataset", lambda *a, **kw: SimpleNamespace(samples=[], classes=[]))

    def start(*args, **kwargs):
        return nullcontext(SimpleNamespace(**{"stdout": [], "stderr": [], stream: [line]}, returncode=code,
                                           wait=lambda: code, poll=lambda: code))

    monkeypatch.setattr(adapter.subprocess, "Popen", start)
    options = dict(epochs=1, batch_size=4, pretrained=False)
    spec = dict(task="classification", preset="fast", device="cpu", config_overrides=options,
                dataset_path=str(tmp_path), output_dir=str(tmp_path))
    with pytest.raises(RuntimeError) as caught:
        adapter.train(spec, SimpleNamespace(on_training_start=lambda _: None), threading.Event())
    assert explain(str(caught.value))["code"] == ("worker_stopped" if line == "SIGKILL" else "out_of_memory")


def test_a_warning_between_a_mark_and_its_line_end_does_not_break_the_mark(monkeypatch, tmp_path, capfd):
    """An engine started with ``-u`` writes the text of a mark and its line end apart, and a data worker may warn between."""
    import subprocess
    import sys
    import threading
    from backend.engine import getitune_adapter as adapter

    engine = ("import os\nfor step in range(50):\n os.write(1, b'MODU_STEP [%d, 50, 0.5, 0]' % step)\n"
              " os.write(2, b'warning %d\\n' % step)\n os.write(1, b'\\n')\nos.write(2, b'the last words')\nraise SystemExit(3)")
    start = subprocess.Popen
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", "engine")
    monkeypatch.setattr(adapter, "ClassificationDataset", lambda *a, **kw: SimpleNamespace(samples=[], classes=[]))
    monkeypatch.setattr(adapter.subprocess, "Popen", lambda command, **options: start([sys.executable, "-c", engine], **options))
    steps = []
    callback = SimpleNamespace(on_training_start=lambda _: None, on_step_end=lambda *step: steps.append(step[0]))
    spec = dict(task="classification", preset="fast", device="cpu", dataset_path=str(tmp_path), output_dir=str(tmp_path),
                config_overrides=dict(epochs=1, batch_size=4, pretrained=False))
    with pytest.raises(RuntimeError, match="종료 코드 3"):
        adapter.train(spec, callback, threading.Event())
    assert steps == list(range(50))
    told = capfd.readouterr().err   # the engine's own words still reach the log of the training
    assert "warning 0\n" in told and "warning 49\n" in told and told.endswith("the last words")


# Larger of peak reserved and device process memory in MiB. Each pair is two full batches.
@pytest.mark.parametrize("model,size,batches,peaks", [
    ("efficientnet_b0", 128, (4, 16), (694, 1180)),
    ("efficientnet_b0", 224, (4, 16), (1004, 2560)),
    ("efficientnet_b0", 320, (4, 16), (1520, 4750)),
    ("efficientnet_b3", 128, (4, 16), (844, 1592)),
    ("efficientnet_b3", 224, (4, 16), (1296, 3464)),
    ("efficientnet_b3", 320, (4, 16), (2038, 6498)),
    ("frozen_resnet18", 256, (4, 8), (552, 584)),
    ("segnext_t", 256, (4, 8), (1146, 1710)),
    ("segnext_t", 512, (4, 8), (2944, 5216)),
    ("segnext_s", 256, (4, 8), (1482, 2278)),
    ("segnext_s", 512, (4, 8), (4084, 7258)),
])
def test_memory_bounds(model, size, batches, peaks):
    from backend.engine.dense_auto import training_memory_bytes

    for batch, peak in zip(batches, peaks):
        mib = training_memory_bytes(model, batch, size) / 1024**2
        assert peak <= mib <= peak * 2 + 1024


@pytest.mark.parametrize("gib", [8, 12, 16])
@pytest.mark.parametrize("task,model,size,batch", [
    ("classification", "efficientnet_b0", 224, 16),
    ("classification", "efficientnet_b3", 224, 16),
    ("classification", "frozen_resnet18", 256, 8),
    ("segmentation", "segnext_t", 512, 4),
    ("segmentation", "segnext_s", 512, 4),
    ("detection", "yolox_s", 640, 4),
    ("detection", "yolox_tiny", 640, 4),
])
def test_preflight_and_queue_admit_defaults(monkeypatch, tmp_path, gib, task, model, size, batch):
    from backend.api import routes_training
    from backend.api.v2 import training_options
    from backend.engine import gpu_pool, dense_auto
    from backend.engine.shared_scheduler import ResourceLeases

    for variable in ("MODU_GETITUNE_PYTHON", "MODU_ANOMALY_PYTHON"):
        monkeypatch.setenv(variable, "engine")
    free = gib * 1024**3
    monkeypatch.setattr(training_options.subprocess, "check_output", lambda *a, **k: str(free))
    training_options.check_memory(task, batch, size, "cuda:0", model)
    estimate = training_options.memory_estimate(task, batch, size, "cuda:0", model)
    assert estimate == dict(estimatedBytes=dense_auto.training_memory_bytes(model, batch, size),
                            availableBytes=free, limitBytes=free * 4 // 5, fits=True)
    if task == "detection":
        assert training_options.detection_memory_fits(model, size, "cuda:0")
    defaults = dict(batch_size=batch, input_size=size, getitune_device="cuda:0")
    if task == "detection":
        defaults.update(automatic_setting={"model": model})
    elif task == "classification":
        defaults.update(backbone=model)
    elif model == "segnext_s":
        defaults.update(advanced={"model": model})
    launch = dict(task=task, preset="fast", dataset_path="", output_dir="", source_dataset_path="",
                  dataset_fingerprint=None, warm_start=None, dataset_binding=None, config_overrides=defaults)
    manager = SimpleNamespace(_jobs={}, _local_waiting={}, _local_watcher=SimpleNamespace(is_alive=lambda: True))
    resources = {}
    ledger = SimpleNamespace(waiting_for_device=lambda spec, *_: resources.update(spec))
    routes_training.TrainingJobManager._wait_for_local_device_locked(manager, "job", ledger, 0, None, launch)
    assert resources["estimatedBytes"] == estimate["estimatedBytes"]
    monkeypatch.setattr(gpu_pool, "inventory", lambda _: [
        dict(index=0, logicalIndex=0, externalProcess=False, heldBy=[], freeMiB=gib * 1024, uuid="GPU-a")])
    monkeypatch.delenv("MODU_PATCH_ORT_DEVICE", raising=False)
    pool = ResourceLeases(tmp_path / "leases")
    assert gpu_pool.claim(pool, "job", resources)[0]["logicalIndex"] == 0


@pytest.mark.parametrize("task,largest", [("detection", "yolox_s"), ("classification", "efficientnet_b3"),
                                          ("segmentation", "segnext_s")])
def test_unknown_recipe_uses_largest_of_task(task, largest):
    from backend.engine.dense_auto import training_memory_bytes
    assert training_memory_bytes("unknown", 4, 512, task) == training_memory_bytes(largest, 4, 512)


def test_one_read_for_all_detection_choices_and_refusal(monkeypatch):
    from backend.api.v2 import training_device, training_options
    from backend.api.v2.errors import ApiV2Error

    free = 8 * 1024**3
    calls = []
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", "engine")

    def probe(command, **kwargs):
        calls.append(command)
        assert "mem_get_info(1)" in command[-1]
        return f"2\n{free}\n"

    monkeypatch.setattr(training_device.subprocess, "check_output", probe)
    with training_device.memory_snapshot("cuda:1"):
        assert training_device._probe("engine") == 2
        assert training_options.detection_memory_fits("yolox_s", 640, "cuda:1")
        assert not training_options.detection_memory_fits("yolox_s", 640, "cuda:1", 32)
        memory = training_options.memory_estimate("detection", 32, 640, "cuda:1", "yolox_s")
        assert not memory["fits"]
        with pytest.raises(ApiV2Error) as exc:
            training_options.check_memory("detection", 32, 640, "cuda:1", "yolox_s")
        for key in ("availableBytes", "estimatedBytes", "limitBytes"):
            assert f"{memory[key]:,}" in exc.value.message
        assert "입력 크기" in exc.value.message
    assert len(calls) == 1


@pytest.mark.parametrize("count", [1000, 4000, 20000])
def test_frozen_ram_follows_training_rows_and_is_checked_at_start(monkeypatch, count):
    import psutil
    from backend.api.v2 import training_device
    from backend.api.v2.errors import ApiV2Error
    from backend.engine import patchcore_budget

    state = dict(photos={n: dict(label="OK", split="train" if n < count else "val") for n in range(count + 100)})
    defaults = dict(frozen_backbone="resnet18")
    assert training_device.frozen_memory(state, {}) is None
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=16 * 1024**3))
    monkeypatch.setattr(patchcore_budget, "available_host_bytes", lambda free: free)
    memory = training_device.frozen_memory(state, defaults)
    assert memory["estimatedBytes"] == 1536 * 1024**2 + count * 7168 * 16
    assert memory["fits"]
    training_device.check_frozen_memory(state, defaults)
    monkeypatch.setattr(patchcore_budget, "available_host_bytes", lambda free: 64 * 1024**2)
    with pytest.raises(ApiV2Error) as exc:
        training_device.check_frozen_memory(state, defaults)
    assert "서버 메모리" in exc.value.message and "GPU" not in exc.value.message
    assert "67,108,864" in exc.value.message


def test_frozen_features_reuse_one_buffer_and_keep_the_last_short_batch(tmp_path, monkeypatch):
    import sys
    from pathlib import Path
    import numpy as np
    from PIL import Image
    import torch

    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "engine"))
    monkeypatch.setitem(sys.modules, "timm", SimpleNamespace())
    import runpy
    features = runpy.run_path(str(Path(__file__).parents[1] / "engine" / "frozen_features.py"))
    extract, MEAN, STD = features["extract"], features["MEAN"], features["STD"]

    buffers, paths = [], []
    for value in range(19):
        path = tmp_path / f"{value}.png"
        Image.new("RGB", (8, 8), (value, value, value)).save(path)
        paths.append(path)

    def model(images):
        buffers.append((images.data_ptr(), len(images)))
        # A view into the buffer must be copied before that buffer is reused.
        return images[:, :, 0, 0]

    values = extract(model, paths, "cpu")
    assert len({address for address, _ in buffers}) == 1
    assert [count for _, count in buffers] == [8, 8, 3]
    np.testing.assert_array_equal(values, (np.arange(19, dtype=np.float32)[:, None] / 255 - np.float32(MEAN)) / np.float32(STD))


def test_missing_worker_package():
    from backend.engine import training_exit
    from backend.api.v2 import training_history

    for name in ("anomalib", "getitune", "rfdetr", "torch"):
        evidence = training_exit.MemoryEvidence()
        evidence.read(f"ModuleNotFoundError: No module named '{name}'\n")
        failure = training_history.explain(evidence.failure(1))
        assert failure["code"] == "training_package_missing"
        assert name in failure["detail"]


def test_isolated_ocr_worker_names_only_missing_import():
    import sys
    import threading
    from backend.api.v2 import ocr_learning
    from backend.api.v2.errors import ApiV2Error

    with pytest.raises(ApiV2Error) as caught:
        ocr_learning.run_worker([sys.executable, "-I", "-c", "import absent_training_package"], threading.Event())
    assert caught.value.code == "training_package_missing"
    assert "absent_training_package" in caught.value.message and "Traceback" not in caught.value.message
