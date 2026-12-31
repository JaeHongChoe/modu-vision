"""The backend test budget applies before collection and to training and inference in children."""
import os
import subprocess
import sys

import cv2
import onnxruntime as ort
import pytest
import torch

from backend.tests.test_inspection_throughput_equivalence import classifier_graph
from backend.tests.thread_limits import sitecustomize as pools


def test_native_pools_and_session_options():
    assert 0 < torch.get_num_threads() <= pools.LIMIT
    assert 0 < torch.get_num_interop_threads() <= pools.LIMIT
    assert 0 < cv2.getNumThreads() <= pools.LIMIT
    graph = classifier_graph()
    session = ort.InferenceSession(graph, providers=["CPUExecutionProvider"])
    assert session.get_session_options().intra_op_num_threads == pools.LIMIT
    explicit = ort.SessionOptions()
    explicit.intra_op_num_threads = 1
    explicit.inter_op_num_threads = pools.LIMIT + 1
    explicit.enable_mem_pattern = False
    session = ort.InferenceSession(graph, sess_options=explicit, providers=["CPUExecutionProvider"])
    options = session.get_session_options()
    assert options.intra_op_num_threads == 1 and options.inter_op_num_threads == pools.LIMIT
    assert not options.enable_mem_pattern


@pytest.mark.parametrize("isolated, dotted", [(False, False), (True, False), (True, True)])
def test_training_worker_cannot_reset_the_budget(tmp_path, isolated, dotted):
    # A stand-in engine next to a copy of the test bootstrap, with the adapter's -I -u invocation.
    probe = tmp_path / "engine" / "probe_fit.py"
    probe.parent.mkdir()
    probe.write_text("""
import os, sys, torch, onnxruntime as ort
assert sys.argv[0] == __file__ and sys.argv[1] == 'recipe'
assert sys.flags.isolated == int(sys.argv[2])
torch.set_num_threads(4)
limit = int(sys.argv[3])
assert torch.get_num_threads() <= limit and torch.get_num_interop_threads() <= limit
assert int(os.environ['OMP_THREAD_LIMIT']) <= limit
session = ort.InferenceSession(sys.argv[4], providers=['CPUExecutionProvider'])
assert session.get_session_options().intra_op_num_threads == limit
""", encoding="utf-8")
    graph = tmp_path / "image.onnx"
    graph.write_bytes(classifier_graph())
    if dotted:
        probe = probe.parent / ".." / "engine" / probe.name
    command = [sys.executable, str(probe), "recipe", str(int(isolated)), str(pools.LIMIT), str(graph)]
    if isolated:
        setup = tmp_path / "tests" / "thread_limits" / "sitecustomize.py"
        setup.parent.mkdir(parents=True)
        setup.write_bytes(pools.HERE.read_bytes())
        command[1:1] = ["-I", "-u"]
        # The parent worker imports the test setup from its own test tree.
        subprocess.run([sys.executable, "-I", "-c",
                        "import runpy, subprocess, sys; runpy.run_path(sys.argv[1]); subprocess.run(sys.argv[2:], check=True)",
                        str(setup), *command], check=True)
    else:
        subprocess.run(command, check=True)


def test_training_keeps_the_fixture_startup_hook_and_the_pool_limit(tmp_path):
    (tmp_path / "sitecustomize.py").write_text("import os; os.environ['FIXTURE_LOADED'] = 'yes'", encoding="utf-8")
    package = tmp_path / "backend"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "worker.py").write_text("""
import os, sys, cv2, torch
assert os.environ.get("FIXTURE_LOADED") == "yes"
torch.set_num_threads(4)
assert torch.get_num_threads() <= int(sys.argv[1])
assert cv2.getNumThreads() <= int(sys.argv[1])
""", encoding="utf-8")
    subprocess.run([sys.executable, "-m", "backend.worker", str(pools.LIMIT)], cwd=tmp_path,
                   env=dict(os.environ, PYTHONPATH=str(tmp_path)), check=True)
