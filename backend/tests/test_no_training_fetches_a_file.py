"""A training process opens no connection to another machine (stay_offline). The library looks for the pretrained file
itself, and downloads the one it does not find or finds damaged, whatever a look before the start had seen."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from backend.engine import getitune_adapter, stay_offline

ENGINE = Path(__file__).resolve().parents[1] / "engine"
PYTHON = os.environ.get("MODU_GETITUNE_PYTHON", "")
PROCESS = (f"import sys; sys.path.insert(0, {str(ENGINE)!r})\nimport stay_offline; stay_offline.install()\n")
# 192.0.2.0/24 and .invalid belong to nobody (RFC 5737, RFC 2606).
WAYS = {
    "urllib": "import urllib.request; urllib.request.urlopen('https://192.0.2.1/weights.pth')",
    "requests": "import requests; requests.get('https://weights.invalid/weights.pth')",
    "a proxy on this machine": "import requests; requests.get('http://192.0.2.1/weights.pth')",
    "torch.hub": "import torch; torch.hub.load_state_dict_from_url('https://weights.invalid/w.pth', sys.argv[1])",
    "the hub of the model names": "from huggingface_hub import hf_hub_download as get; get('timm/none', 'w', cache_dir=sys.argv[1])",
}


def run(code, *arguments, **environment):
    return subprocess.run([sys.executable, "-c", PROCESS + code, *map(str, arguments)], capture_output=True, text=True,
                          encoding="utf-8", timeout=100, env={**os.environ, "PYTHONIOENCODING": "utf-8", **environment})


@pytest.mark.parametrize("way", WAYS)
def test_no_way_of_the_libraries_leads_to_another_machine(tmp_path, way):
    # The hub's own switch is off: this wall is asked, not a setting of the machine that runs the tests.
    ended = run(WAYS[way], tmp_path, HTTP_PROXY="http://127.0.0.1:9", http_proxy="http://127.0.0.1:9", HF_HUB_OFFLINE="0")
    assert ended.returncode == 1 and stay_offline.MARK in ended.stdout.splitlines(), ended.stderr[-2000:]
    assert stay_offline.SENTENCE in ended.stderr
    assert not [path for path in tmp_path.rglob("*") if path.is_file() and path.stat().st_size]


def test_the_own_machine_stays_reachable_and_another_failure_is_not_called_a_missing_file():
    ended = run("import socket, urllib.request\n"
                "with socket.create_server(('127.0.0.1', 0)) as server:\n"
                "    socket.create_connection(('localhost', server.getsockname()[1]), timeout=20).close()\n"
                "try: urllib.request.urlopen('https://weights.invalid/version')\n"
                "except OSError: print('went on')\n"      # a library that asks for something it can do without
                "raise ValueError('another reason')")
    assert ended.stdout.split("\n")[0] == "went on" and "another reason" in ended.stderr
    assert ended.returncode == 1 and stay_offline.MARK not in ended.stdout


def test_a_file_in_the_folder_of_the_hub_is_still_found(tmp_path):
    """The hub asks its server first, also for a file it has. The older trainer reads its models from there."""
    kept = tmp_path / "models--timm--there"
    (kept / "refs").mkdir(parents=True)
    (kept / "refs/main").write_text("a" * 40)
    (kept / "snapshots" / ("a" * 40)).mkdir(parents=True)
    (kept / "snapshots" / ("a" * 40) / "w").write_bytes(b"weights")
    ended = run("from huggingface_hub import hf_hub_download as get; print(open(get('timm/there', 'w', cache_dir=sys.argv[1])).read())",
                tmp_path)
    assert (ended.returncode, ended.stdout.split()) == (0, ["weights"]), ended.stderr[-2000:]


def test_every_script_that_trains_refuses_before_it_loads_a_library():
    named = set(re.findall(r'"(\w+_fit\.py)"', (ENGINE / "getitune_adapter.py").read_text(encoding="utf-8")))
    assert len(named) == 6
    for name in named:
        text = (ENGINE / name).read_text(encoding="utf-8")
        at = text.index("stay_offline.install()")
        assert at < min(text.index(word) for word in ("timm", "getitune.engine", "import anomalib", "from anomalib.", "libreyolo",
                                                       "from dense_patch_fit", "from frozen_features") if word in text), name
    assert "stay_offline.install()" in (ENGINE.parent / "training_cli.py").read_text(encoding="utf-8")


@pytest.mark.parametrize("named", [True, False], ids=["named", "the one button"])
@pytest.mark.parametrize("model, name", [("efficientnet_b0", "분류 경량형"), ("efficientnet_b3", "분류 정밀형")])
def test_the_training_ends_with_the_sentence_that_names_the_model(tmp_path, monkeypatch, model, name, named):
    """The file was there at the start and went away until the library read it."""
    from backend.api.v2 import training_history, training_options

    # The last check succeeds. The engine's own offline guard is still needed after that.
    monkeypatch.setattr(training_options, "available", lambda name: name == model)

    start = subprocess.Popen
    monkeypatch.setattr(getitune_adapter, "ClassificationDataset", lambda *a, **k: SimpleNamespace(samples=[], classes=["NG", "OK"]))
    monkeypatch.setattr(getitune_adapter.subprocess, "Popen", lambda command, **options: start(
        [sys.executable, "-c", PROCESS + WAYS["urllib"]], **options))
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", "/unused")
    spec = dict(task="classification", preset="fast", dataset_path=str(tmp_path), output_dir=str(tmp_path), device="cpu",
                config_overrides=dict(engine="getitune", epochs=1, batch_size=8, pretrained=True, getitune_device="cpu",
                                      backbone=model, **({"advanced": dict(model=model, pretrained=True)} if named else {})))
    with pytest.raises(RuntimeError) as told:
        getitune_adapter.train(spec, SimpleNamespace(on_training_start=lambda info: None), SimpleNamespace(is_set=lambda: False))
    assert str(told.value) == f"‘{name}’ 모델의 사전 학습 파일이 없거나 손상되었습니다. 파일을 설치한 뒤 다시 학습하십시오."
    assert training_history.failure_code(str(told.value)) == "pretrained_missing"


@pytest.mark.parametrize("model", ["efficientnet_b0", "efficientnet_b3"])
@pytest.mark.parametrize("named", [False, True])
def test_disappearing_file_refuses_before_any_fetch(tmp_path, monkeypatch, model, named):
    from backend.api.v2 import training_options

    monkeypatch.setenv("MODU_GETITUNE_PYTHON", "/unused")
    monkeypatch.setenv("PRETRAINED_WEIGHTS_CACHE_DIR", str(tmp_path))
    monkeypatch.setenv("TORCH_HOME", str(tmp_path))
    folder = tmp_path if model == "efficientnet_b0" else tmp_path / "hub/checkpoints"
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / training_options.CACHE_FILES[model]
    file.write_bytes(b"present")
    assert training_options.available(model)
    attempts = []

    def would_fetch(*args, **kwargs):
        attempts.append(model)
        pytest.fail("a missing file reached the engine")

    monkeypatch.setattr(getitune_adapter, "_run_engine", would_fetch)
    monkeypatch.setattr(getitune_adapter, "ClassificationDataset", lambda *a, **k: SimpleNamespace(samples=[], classes=["NG", "OK"]))
    config = dict(engine="getitune", epochs=1, batch_size=8, pretrained=True, backbone=model)
    if named:
        config["advanced"] = dict(model=model, pretrained=True)
    spec = dict(task="classification", preset="fast", dataset_path=str(tmp_path), output_dir=str(tmp_path),
                device="cpu", config_overrides=config)
    with pytest.raises(RuntimeError) as refused:
        getitune_adapter.train(spec, SimpleNamespace(on_training_start=lambda info: file.unlink()), None)
    assert str(refused.value) == f"‘{training_options.DISPLAY_NAMES[model]}’ {stay_offline.SENTENCE}"
    assert attempts == []


@pytest.mark.skipif(not Path(PYTHON).is_file(), reason="Set MODU_GETITUNE_PYTHON to the separate GetiTune interpreter")
@pytest.mark.parametrize("content", [None, b"", b"<html>not a model</html>"], ids=["missing", "empty", "damaged"])
@pytest.mark.parametrize("model", ["efficientnet_b0", "efficientnet_b3"])
def test_the_engine_neither_fetches_nor_trains_from_nothing(tmp_path, model, content):
    from backend.api.v2.training_options import CACHE_FILES

    folder = tmp_path / ("cache" if model == "efficientnet_b0" else "torch/hub/checkpoints")
    folder.mkdir(parents=True)
    if content is not None:
        (folder / CACHE_FILES[model]).write_bytes(content)
    rows = []
    for n in range(12):
        path = tmp_path / f"{n}.png"
        Image.new("RGB", (64, 64), (200, 60, 50) if n % 2 else (110, 130, 60)).save(path)
        rows.append([str(path), ("OK", "NG")[n % 2], "train" if n < 8 else "val"])
    recipe = tmp_path / "getitune-input.json"
    recipe.write_text(json.dumps(dict(rows=rows, classes=["NG", "OK"], normal_classes=["OK"], batch=4, epochs=1, model=model,
                                      pretrained=True, device="cpu", preset="fast")), encoding="utf-8")
    ended = subprocess.run([PYTHON, "-I", "-u", str(ENGINE / "getitune_fit.py"), str(recipe)], capture_output=True, text=True,
                           encoding="utf-8", timeout=600, env={**os.environ, "PRETRAINED_WEIGHTS_CACHE_DIR": str(tmp_path / "cache"),
                                                               "TORCH_HOME": str(tmp_path / "torch")})
    assert ended.returncode == 1 and stay_offline.MARK in ended.stdout.splitlines(), ended.stdout[-2000:] + ended.stderr[-3000:]
    assert not (tmp_path / "classifier.onnx").exists()
    left = [path for path in folder.iterdir() if path.stat().st_size]
    assert [path.read_bytes() for path in left] == ([content] if content else [])
