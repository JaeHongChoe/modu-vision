import importlib.util
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import timm
import torch

from pretrain import evaluate, export, models, train
from pretrain.registry import read_jsonl

ROOT = Path(__file__).resolve().parents[1]


def run(smoke_config, synthetic, run_dir, *overrides):
    root, manifest = synthetic
    args = ["--config", smoke_config, "--run-dir", str(run_dir), "--root", str(root),
            "--set", f"data.manifest={manifest}", "--set", f"train.drift_probe={manifest}", *sum((["--set", o] for o in overrides), [])]
    return train.main(args)


def final_state(run_dir):
    ckpt = train.checkpoints(Path(run_dir))[-1]
    return torch.load(ckpt / "state.pt", map_location="cpu", weights_only=False)


def assert_same(a, b, path=""):
    if isinstance(a, dict):
        assert set(a) == set(b), path
        for key in a:
            assert_same(a[key], b[key], f"{path}.{key}")
    elif isinstance(a, (list, tuple)):
        assert len(a) == len(b), path
        for i, (x, y) in enumerate(zip(a, b)):
            assert_same(x, y, f"{path}[{i}]")
    elif torch.is_tensor(a):
        assert torch.equal(a, b), path
    else:
        assert a == b, path


def test_smoke_run_writes_registry(smoke_config, synthetic, tmp_path):
    assert run(smoke_config, synthetic, tmp_path / "run") == 0
    run_dir = tmp_path / "run"
    metrics = read_jsonl(run_dir / "metrics.jsonl")
    steps = [m for m in metrics if "loss/total" in m]
    assert steps and all(torch.isfinite(torch.tensor(m["loss/total"])) for m in steps)
    for key in ("loss/dino", "loss/ibot", "loss/weak_phenomenon", "loss/weak_material", "loss/dense", "loss/anchor"):
        assert key in steps[-1]
    assert any("drift/teacher_cls_cos" in m for m in metrics)
    assert any(m.get("event") == "finished" for m in metrics)
    session = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))["sessions"][0]
    assert session["manifest_sha256"] and session["environment"]["packages"]["torch"]
    selection = read_jsonl(run_dir / "selection.jsonl")
    assert len(selection) == 2 and sum(selection[0]["by_licence"].values()) == 64
    data = json.loads((run_dir / "data.json").read_text(encoding="utf-8"))
    assert set(data["eligible"]["by_licence"]) == {"A", "P"}


def test_interrupted_run_resumes_exactly(smoke_config, synthetic, tmp_path):
    assert run(smoke_config, synthetic, tmp_path / "full", "train.max_steps=6") == 0
    assert run(smoke_config, synthetic, tmp_path / "split", "train.max_steps=4") == 0
    # resume with a different loader worker count: the data must not change
    assert run(smoke_config, synthetic, tmp_path / "split", "train.max_steps=6", "data.workers=2") == 0
    full, split = final_state(tmp_path / "full"), final_state(tmp_path / "split")
    assert full["step"] == split["step"] == 6
    for key in ("student", "teacher", "optimizer", "dino", "ibot", "epoch", "micro"):
        assert_same(full[key], split[key], key)
    resumed = [m for m in read_jsonl(tmp_path / "split" / "metrics.jsonl") if m.get("event") == "resumed"]
    assert resumed and resumed[0]["exact"]


def test_resume_refuses_a_changed_configuration(smoke_config, synthetic, tmp_path):
    assert run(smoke_config, synthetic, tmp_path / "r", "train.max_steps=3") == 0
    with pytest.raises(SystemExit, match="different configuration"):
        run(smoke_config, synthetic, tmp_path / "r", "train.max_steps=6", "optim.base_lr=0.1")


def test_export_loads_like_the_product(smoke_config, synthetic, tmp_path):
    assert run(smoke_config, synthetic, tmp_path / "run", "train.max_steps=3") == 0
    meta = export.export(tmp_path / "run", tmp_path / "out")
    path = tmp_path / "out" / "backbone.safetensors"
    assert meta["sha256"] == (tmp_path / "out" / "backbone.sha256").read_text(encoding="utf-8").split()[0]
    config = json.loads((tmp_path / "run" / "config.json").read_text(encoding="utf-8"))["model"]
    # the product's engines: timm.create_model(name, pretrained=True, pretrained_cfg_overlay={"file": ...})
    loaded = timm.create_model(config["arch"], pretrained=True, pretrained_cfg_overlay={"file": str(path)},
                               num_classes=0, dynamic_img_size=True, **config["overrides"]).eval()
    reference, _ = evaluate.load_backbone(f"ckpt:{train.checkpoints(tmp_path / 'run')[-1]}", config, torch.device("cpu"))
    x = torch.randn(2, 3, 56, 56)
    with torch.no_grad():
        assert torch.allclose(loaded.forward_features(x), reference.forward_features(x))
    card = json.loads((tmp_path / "out" / "model-card.json").read_text(encoding="utf-8"))
    assert card["public_weights_eligible"] is False  # synthetic source b is class P
    assert "| A |" in (tmp_path / "out" / "model-card.md").read_text(encoding="utf-8")


def test_class_a_only_run_is_marked_public(smoke_config, synthetic, tmp_path):
    assert run(smoke_config, synthetic, tmp_path / "a", "train.max_steps=2", 'data.licence_classes=["A"]') == 0
    export.export(tmp_path / "a", tmp_path / "out")
    card = json.loads((tmp_path / "out" / "model-card.json").read_text(encoding="utf-8"))
    assert card["public_weights_eligible"] is True
    assert set(card["data"]["images_drawn_by_licence"]) == {"A"}


def test_layer_decay_and_freezing(smoke_config):
    from pretrain import config, optim
    cfg = config.load(smoke_config, ["model.freeze_layers=2"])
    backbone = models.build_backbone(cfg["model"])
    models.freeze_early(backbone, 2)
    ids = models.layer_ids(backbone)
    assert ids["patch_embed.proj.weight"] == 0 and ids["blocks.0.attn.qkv.weight"] == 1 and ids["norm.weight"] == 3
    assert not backbone.blocks[0].attn.qkv.weight.requires_grad and backbone.blocks[1].attn.qkv.weight.requires_grad
    network = models.Network(backbone, cfg["objective"], {"phenomenon": 3, "material": 2})
    groups = optim.param_groups(network, cfg["optim"])
    scales = sorted({round(g["lr_scale"], 6) for g in groups})
    assert scales == [0.421875, 0.75, 1.0, 10.0]  # mask token (0.75**3), block 2, final norm, heads


def test_sigterm_saves_and_exits_resumably(smoke_config, synthetic, tmp_path):
    root, manifest = synthetic
    run_dir = tmp_path / "sig"
    command = [sys.executable, "-m", "pretrain.train", "--config", smoke_config, "--run-dir", str(run_dir),
               "--root", str(root), "--set", f"data.manifest={manifest}", "--set", "train.epochs=50",
               "--set", "train.checkpoint_every_steps=1000"]
    process = subprocess.Popen(command, cwd=ROOT)
    deadline = time.time() + 120
    while time.time() < deadline:
        if any("loss/total" in m for m in read_jsonl(run_dir / "metrics.jsonl")):
            break
        time.sleep(0.5)
    process.send_signal(signal.SIGTERM)
    assert process.wait(timeout=120) == train.EXIT_STOPPED
    events = [m for m in read_jsonl(run_dir / "metrics.jsonl") if m.get("event")]
    assert {"checkpoint", "stopped"} <= {e["event"] for e in events}
    assert events[-1]["reason"] == "signal"
    assert train.checkpoints(run_dir)


@pytest.mark.skipif(importlib.util.find_spec("torch.distributed.run") is None, reason="torchrun unavailable")
def test_two_process_distributed_run_on_cpu(smoke_config, synthetic, tmp_path):
    root, manifest = synthetic
    run_dir = tmp_path / "ddp"
    base = [sys.executable, "-m", "torch.distributed.run", "--standalone", "--nproc_per_node", "2",
            "-m", "pretrain.train", "--config", smoke_config, "--run-dir", str(run_dir), "--root", str(root),
            "--set", f"data.manifest={manifest}", "--set", "train.batch_per_device=4"]
    env = {**os.environ, "OMP_NUM_THREADS": "1"}
    env.pop("CUDA_VISIBLE_DEVICES", None)
    subprocess.run(base + ["--set", "train.max_steps=3"], cwd=ROOT, env=env, check=True, timeout=600)
    subprocess.run(base + ["--set", "train.max_steps=6"], cwd=ROOT, env=env, check=True, timeout=600)
    state = final_state(run_dir)
    assert state["step"] == 6 and state["world"] == 2
    assert (run_dir / "checkpoints" / train.checkpoints(run_dir)[-1].name / "rng-1.pt").exists()
    session = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))["sessions"][-1]
    assert session["world_size"] == 2 and session["resumed"]
