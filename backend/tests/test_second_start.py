"""One job, two independent starts when a scratch classifier could not keep a round."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading

from PIL import Image
import pytest

from backend.api.v2 import progress_estimate, routes, training_curves
from backend.engine import getitune_adapter as adapter
from backend.engine.training_status import _StatusWriter, _TrainingStatusCallback


def training(tmp_path, **advanced):
    source = tmp_path / "photos"
    for split, count in (("train", 12), ("val", 4)):
        for name, colour in (("OK", (110, 130, 60)), ("NG", (200, 60, 50))):
            folder = source / split / name
            folder.mkdir(parents=True, exist_ok=True)
            for i in range(count):
                Image.new("RGB", (64, 64), colour).save(folder / f"{i}.png")
    root = tmp_path / "job"
    root.mkdir()
    spec = dict(task="classification", preset="precision", output_dir=str(root), dataset_path=str(source),
                device="cpu", config_overrides=dict(advanced=advanced, normal_classes=["OK"], epochs=30,
                                                    batch_size=4, pretrained=False, validation_only=True))
    return root, spec, _TrainingStatusCallback(_StatusWriter(root, "job")), threading.Event()


@pytest.mark.parametrize("code", [23, 25])
def test_only_one_more_start_and_the_same_failure(tmp_path, monkeypatch, code):
    root, spec, callback, cancelled = training(tmp_path, pretrained=False, seed=2147483647)
    spec["config_overrides"]["pretrained"] = code == 25
    calls = []
    launch = subprocess.Popen
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", sys.executable)

    def start(command, **kwargs):
        calls.append(json.loads(Path(command[4]).read_text()))
        assert len(calls) <= 2
        return launch([sys.executable, "-c", f"raise SystemExit({code})"], **kwargs)

    monkeypatch.setattr(adapter.subprocess, "Popen", start)
    with pytest.raises(RuntimeError, match=f"종료 코드 {code}"):
        adapter.train(spec, callback, cancelled)
    assert len(calls) == 2
    first, second = calls
    assert second.pop("firstSeed") == first["advanced"]["seed"]
    assert second["advanced"].pop("seed") == 0
    first["advanced"].pop("seed")
    assert first == second
    assert not (root / "model_meta.json").exists()


def test_no_second_start_after_cancel_or_with_weights(tmp_path, monkeypatch):
    from backend.api.v2 import training_options

    # The simulated pretrained run reaches the engine even on a server without any model files.
    monkeypatch.setattr(training_options, "available", lambda model: model == "efficientnet_b0")
    launch = subprocess.Popen
    monkeypatch.setenv("MODU_GETITUNE_PYTHON", sys.executable)
    calls = []

    def start(command, **kwargs):
        calls.append(command)
        if stop:
            (root / "local_cancel.json").write_text("{}")
        return launch([sys.executable, "-c", f"raise SystemExit({code})"], **kwargs)

    monkeypatch.setattr(adapter.subprocess, "Popen", start)
    for code, stop, options in [(23, True, {}), (24, False, {"pretrained": True}),
                                (24, False, {"warmStart": "job_other"}), (1, False, {})]:
        root, spec, callback, cancelled = training(tmp_path / str(len(calls)), **options)
        count = len(calls)
        if stop:
            assert adapter.train(spec, callback, cancelled) == {"status": "aborted"}
        else:
            with pytest.raises(RuntimeError, match=f"종료 코드 {code}"):
                adapter.train(spec, callback, cancelled)
        assert len(calls) == count + 1


def test_progress_counts_both_starts_but_the_curve_uses_the_last_one(tmp_path, monkeypatch):
    project = dict(id="p", project_dir=str(tmp_path), models_dir=str(tmp_path))
    writer = _StatusWriter(tmp_path, "job")
    callback = _TrainingStatusCallback(writer)
    writer.update(status="running")
    monkeypatch.setattr(routes, "_engine", lambda *a, **k: json.loads(writer.path.read_text()))

    def read():
        training_curves.observe(project, "job", json.loads(writer.path.read_text()))
        return routes._training_view(None, project, "job")

    callback.on_training_start(dict(epochs=5, scratchStart=1))
    for epoch in range(5):
        callback.on_step_end(0, 1, 9, epoch)
        callback.on_epoch_end(epoch, 5, 9, None, .01, {})
    first = read()
    assert first["stage"] == "training"
    assert progress_estimate.training(first, history_seconds=70)["remainingSeconds"] is None
    callback.on_training_start(dict(epochs=5, scratchStart=2))
    again = read()
    assert again["engineStage"] == "scratch_second" and again["stage"] == "training"
    assert again["epoch"] == first["epoch"] == 5
    assert progress_estimate.fraction_of(again) >= progress_estimate.fraction_of(first)
    callback.on_step_end(0, 2, .5, 0)
    assert progress_estimate.fraction_of(read()) == .55
    callback.on_epoch_end(0, 5, .5, None, .01, {})
    writer.update(status="completed")
    assert read()["epoch"] == 6
    training_curves.observe(project, "job", {"loss_history": [{"epoch": 3, "train_loss": 9}]})
    curve = training_curves.read(project, "job")
    assert curve["totalEpochs"] == 5
    assert [(r["epoch"], r["train_loss"]) for r in curve["epochs"]] == [(1, .5)]


@pytest.mark.skipif(not os.getenv("MODU_GETITUNE_PYTHON"), reason="isolated training interpreter required")
def test_real_second_start_replays_from_the_recorded_seed(tmp_path, monkeypatch):
    options = dict(inputSize=128, learningRate=.01, patience=30, seed=6, splitRatios=[.6, .2, .2])
    root, spec, callback, cancelled = training(tmp_path, **options)
    launch = subprocess.Popen
    calls = []

    def start(command, **kwargs):
        # Freeze only the first fit. The engine still measures every validation and decides whether to keep it.
        if isinstance(command, list) and any(str(arg).endswith("getitune_fit.py") for arg in command):
            recipe = json.loads(Path(command[4]).read_text())
            calls.append(recipe)
            if len(calls) == 1:
                path = root / "frozen-rate.json"
                path.write_text(json.dumps({**recipe, "advanced": dict(options, learningRate=0.0)}))
                command = [*command[:4], str(path), *command[5:]]
        return launch(command, **kwargs)

    monkeypatch.setattr(adapter.subprocess, "Popen", start)
    assert adapter.train(spec, callback, cancelled)["status"] == "completed"
    assert len(calls) == 2 and calls[0]["rows"] == calls[1]["rows"]
    assert {row[2] for row in calls[1]["rows"]} == {"train", "val"}
    saved = json.loads((root / "model_meta.json").read_text())["trainingOptions"]
    assert (saved["startNumber"], saved["firstSeed"], saved["seed"]) == (2, 6, 7)
    replay, spec, callback, cancelled = training(tmp_path / "repeat", **dict(options, seed=saved["seed"]))
    assert adapter.train(spec, callback, cancelled)["status"] == "completed"
    assert len(calls) == 3
    assert (root / "training.safetensors").read_bytes() == (replay / "training.safetensors").read_bytes()
