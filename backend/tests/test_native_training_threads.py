"""A lower OpenMP ceiling must not leave the first training step waiting forever."""
import ast
import json
import os
from pathlib import Path
import subprocess

import pytest

ENGINE = Path(__file__).resolve().parents[1] / "engine"
PYTHON = os.getenv("MODU_GETITUNE_PYTHON")


@pytest.mark.parametrize("source,wanted", [
    ("anomalib_fit", 2), ("dense_patch_fit", 4), ("enhancement_train", 4),
    ("flow_package_runtime", 6), ("frozen_classifier_fit", 3), ("getitune_fit", 4),
    ("ocr_train", 2), ("openvino_runtime", 5), ("patchcore_fit", 4),
    ("worker_preflight", 4), ("training_cli", 1),
])
def test_native_thread_requests(monkeypatch, source, wanted):
    from backend.engine.native_threads import allowed_threads

    # The engines live in mutually isolated environments. Exercise each actual
    # setter argument without importing their optional dependencies into pytest.
    path = (ENGINE.parent if source == "training_cli" else ENGINE) / f"{source}.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    call, = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and ast.unparse(node.func) == "torch.set_num_threads"]
    argument = compile(ast.Expression(call.args[0]), str(path), "eval")

    def request():
        return eval(argument, dict(os=os, allowed_threads=allowed_threads,
                                   options={"cpu_threads": 6}, payload={"cpu_threads": 5}))

    monkeypatch.setattr(os, "cpu_count", lambda: 24)
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: set(range(24)), raising=False)
    monkeypatch.delenv("OMP_NUM_THREADS", raising=False)
    monkeypatch.delenv("OMP_THREAD_LIMIT", raising=False)
    assert request() == wanted
    monkeypatch.setenv("OMP_NUM_THREADS", "7")
    if source == "anomalib_fit":
        wanted = 7
    for limit in ("0", "-1", "invalid", "32"):
        monkeypatch.setenv("OMP_THREAD_LIMIT", limit)
        assert request() == wanted
    monkeypatch.setenv("OMP_THREAD_LIMIT", "2")
    assert request() == min(wanted, 2)
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: {7})
    assert request() == 1


def test_packaged_worker_keeps_the_ceiling(tmp_path, monkeypatch):
    from backend.engine.flow_package_runtime import _owned_runtime_environment

    monkeypatch.setenv("OMP_THREAD_LIMIT", "2")
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: {0, 1, 2}, raising=False)
    env = _owned_runtime_environment(tmp_path, {"cpu_threads": 6})
    assert env["OMP_THREAD_LIMIT"] == env["OMP_NUM_THREADS"] == env["MKL_NUM_THREADS"] == "2"


def test_without_affinity_api(monkeypatch):
    from backend.engine.native_threads import allowed_threads

    monkeypatch.delenv("OMP_THREAD_LIMIT", raising=False)
    monkeypatch.delattr(os, "sched_getaffinity", raising=False)
    monkeypatch.setattr(os, "cpu_count", lambda: 8)
    monkeypatch.setattr(os, "process_cpu_count", lambda: 3, raising=False)
    assert allowed_threads(4) == 3
    monkeypatch.delattr(os, "process_cpu_count")
    assert allowed_threads(4) == 4


@pytest.mark.skipif(not PYTHON or not Path(PYTHON).is_file(), reason="isolated training interpreter required")
def test_scratch_fit_respects_openmp_without_the_test_wrapper(tmp_path):
    from backend.tests.test_second_start import training

    # The learnable second start, from scratch. No pretrained files or downloads.
    root, spec, _, _ = training(tmp_path)
    photos = Path(spec["dataset_path"])
    rows = [[str(p), p.parent.name, p.parent.parent.name] for p in sorted(photos.glob("*/*/*.png"))]
    recipe = root / "input.json"
    recipe.write_text(json.dumps(dict(rows=rows, classes=["NG", "OK"], normal_classes=["OK"],
                                      device="cpu", preset="precision", batch=4, epochs=30, pretrained=False,
                                      validation_only=True, input_size=128,
                                      advanced=dict(inputSize=128, learningRate=.01, patience=30, seed=7))),
                      encoding="utf-8")
    # -I ignores PYTHONPATH. -c starts the real entry point without the pytest fit launcher.
    entry = """
import runpy, sys
assert sys.flags.isolated and not getattr(sys, '_backend_test_pools', False)
sys.argv.pop(0)
runpy.run_path(sys.argv[0], run_name='__main__')
"""
    command = [PYTHON, "-I", "-u", "-c", entry, str(ENGINE / "getitune_fit.py"), str(recipe)]
    output = root / "fit.log"
    with output.open("wb") as log, subprocess.Popen(
        command, env=dict(os.environ, OMP_THREAD_LIMIT="2", CUDA_VISIBLE_DEVICES=""), stdout=log, stderr=log,
    ) as fit:
        try:
            code = fit.wait(timeout=300)
        except subprocess.TimeoutExpired:
            fit.terminate()
            try:
                fit.wait(timeout=5)
            except subprocess.TimeoutExpired:
                fit.kill()
            pytest.fail("The isolated fit did not finish in 300 seconds")
    assert code == 0, output.read_text(errors="replace")[-2000:]
    assert (root / "classifier.onnx").is_file()
    assert json.loads((root / "model_meta.json").read_text())["trainingOptions"]["seed"] == 7
