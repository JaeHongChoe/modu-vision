"""Training engine. Launch with torchrun on the GPUs named by CUDA_VISIBLE_DEVICES, or plain python on CPU.

    CUDA_VISIBLE_DEVICES=0,1 torchrun --standalone --nproc_per_node 2 -m pretrain.train \\
        --config configs/vits-ssl.json --run-dir RUNS/vits-ssl-seed0 --root private-d=DIR --root '*'=DIR

Rerunning the same command resumes from the newest complete checkpoint. SIGTERM (what schedulers
and torchrun send) and SIGINT save a checkpoint at the next optimiser step and exit with code 75;
SIGUSR1 saves a checkpoint and continues. The program never picks GPUs by itself: CUDA is used
only when CUDA_VISIBLE_DEVICES is set.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import json
import math
import os
import random
import shutil
import signal
import sys
import time
from pathlib import Path

import numpy as np
import torch
from torch import distributed as dist
from torch import nn

from . import config as config_io
from . import data as data_io
from . import manifest as manifest_io
from . import models, objectives, optim
from .registry import Registry

EXIT_STOPPED = 75
RESUME_IGNORED = (("train", "max_steps"), ("data", "workers"), ("data", "prefetch"), ("train", "log_every_steps"),
                  ("train", "checkpoint_every_steps"), ("train", "keep_checkpoints"), ("runs_root",))


class Flags:
    def __init__(self):
        self.stop = False
        self.checkpoint = False

    def install(self):
        def stop(signum, frame):
            self.stop = True

        def checkpoint(signum, frame):
            self.checkpoint = True
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        if hasattr(signal, "SIGUSR1"):
            signal.signal(signal.SIGUSR1, checkpoint)


def resume_digest(config: dict) -> str:
    trimmed = copy.deepcopy(config)
    for path in RESUME_IGNORED:
        node = trimmed
        for key in path[:-1]:
            node = node.get(key, {})
        node.pop(path[-1], None)
    return config_io.digest(trimmed)


def setup_device(train_cfg: dict):
    world = int(os.environ.get("WORLD_SIZE", "1"))
    rank = int(os.environ.get("RANK", "0"))
    local = int(os.environ.get("LOCAL_RANK", "0"))
    want = train_cfg["device"]
    visible = os.environ.get("CUDA_VISIBLE_DEVICES")
    if want == "cuda" and not visible:
        raise SystemExit("Set CUDA_VISIBLE_DEVICES to the GPUs this run may use; the trainer does not choose GPUs.")
    use_cuda = want != "cpu" and bool(visible) and torch.cuda.is_available()
    if use_cuda:
        if local >= torch.cuda.device_count():
            raise SystemExit(f"local rank {local} has no GPU among CUDA_VISIBLE_DEVICES={visible}")
        torch.cuda.set_device(local)
        device = torch.device("cuda", local)
    else:
        device = torch.device("cpu")
    if world > 1:
        dist.init_process_group("nccl" if use_cuda else "gloo")
    return device, rank, world


def barrier():
    if dist.is_initialized():
        dist.barrier()


def rng_state(device) -> dict:
    state = {"python": random.getstate(), "numpy": np.random.get_state(), "torch": torch.get_rng_state()}
    if device.type == "cuda":
        state["cuda"] = torch.cuda.get_rng_state(device)
    return state


def set_rng_state(state: dict, device) -> None:
    random.setstate(state["python"])
    np.random.set_state(state["numpy"])
    torch.set_rng_state(state["torch"])
    if device.type == "cuda" and "cuda" in state:
        torch.cuda.set_rng_state(state["cuda"], device)


def checkpoints(run_dir: Path) -> list[Path]:
    root = run_dir / "checkpoints"
    if not root.exists():
        return []
    return sorted(p for p in root.glob("ckpt-*") if p.is_dir() and (p / "complete.json").exists())


class Trainer:
    def __init__(self, config: dict, run_dir: Path, roots: dict | None = None):
        self.cfg = config
        self.run_dir = Path(run_dir)
        self.device, self.rank, self.world = setup_device(config["train"])
        self.registry = Registry(self.run_dir, self.rank)
        t, o = config["train"], config["objective"]
        self.precision = t["precision"] if self.device.type == "cuda" else "fp32"
        self.dtype = {"bf16": torch.bfloat16, "fp16": torch.float16, "fp32": torch.float32}[self.precision]
        seed = config["seed"]

        # ---- data
        d = config["data"]
        tasks = tuple(o["weak_tasks"]) if o["weak_weight"] > 0 else ()
        self.manifest = manifest_io.load(d["manifest"], splits=(d["split"],), licence_classes=d["licence_classes"],
                                         forbidden_sources=d["forbidden_sources"], label_tasks=tasks)
        if not len(self.manifest):
            raise SystemExit("no manifest rows match the split and licence filter")
        reader = data_io.build_reader(self.manifest, d, roots)
        self.sampler = data_io.build_sampler(self.manifest, d, seed, reader)

        # ---- model (identical initialisation on every rank, then rank-specific randomness)
        torch.manual_seed(seed)
        backbone = models.build_backbone(config["model"])
        models.freeze_early(backbone, config["model"]["freeze_layers"])
        self.patch = models.patch_size(backbone)
        classes = {task: len(self.manifest.vocabularies[task]) for task in tasks}
        student = models.Network(backbone, o, classes)
        self.teacher = copy.deepcopy(student).to(self.device).eval().requires_grad_(False)
        crops = dict(config["crops"])
        if getattr(backbone, "arm", "A0") == "A1":
            crops["dense_strides"] = [4, 8]
        self.dataset = data_io.MultiCropDataset(self.manifest, reader, crops, o, self.patch, seed,
                                                label_tasks=tasks, use_masks=o["ibot_weight"] > 0,
                                                use_dense=o["dense_weight"] > 0)
        self.original = None
        if o["anchor_weight"] > 0 or o["gram_weight"] > 0 or t["drift_probe"]:
            # the starting backbone exactly as initialised (published weights, or the random init in tests)
            self.original = copy.deepcopy(backbone).to(self.device).eval()
            self.original.requires_grad_(False)
        if self.world > 1 and self.device.type == "cuda":
            student = nn.SyncBatchNorm.convert_sync_batchnorm(student)
        self.student_module = student.to(self.device)
        if self.world > 1:
            self.student = nn.parallel.DistributedDataParallel(
                student, device_ids=[self.device.index] if self.device.type == "cuda" else None)
        else:
            self.student = student
        torch.manual_seed(seed * 1000 + self.rank + 1)

        self.dino = objectives.DistillationLoss(o["head_dim"], o["student_temp"], o["center_momentum"]).to(self.device)
        self.ibot = objectives.DistillationLoss(o["head_dim"], o["student_temp"], o["center_momentum"]).to(self.device)
        self.class_weights = {task: objectives.class_weights(self.manifest.labels[task], classes[task],
                                                             o["class_balance_beta"]) for task in tasks if classes[task]}
        self.optimizer = optim.build_optimizer(self.student_module, config["optim"])
        self.scaler = torch.amp.GradScaler(self.device.type, enabled=self.precision == "fp16")

        self.batch = t["batch_per_device"]
        self.effective_batch = self.batch * self.world * t["accumulate"]
        self.micro_per_epoch = (self.sampler.epoch_images // (self.batch * self.world)) // t["accumulate"] * t["accumulate"]
        self.steps_per_epoch = self.micro_per_epoch // t["accumulate"]
        if self.steps_per_epoch == 0:
            raise SystemExit("epoch is smaller than one effective batch")
        self.total_steps = self.steps_per_epoch * t["epochs"]
        self.schedule = optim.Schedule(config["optim"], o, self.effective_batch, self.total_steps)
        self.step = self.epoch = self.micro = 0
        self.flags = Flags()
        self.probe = None
        self.exact_resume = True

    # ------------------------------------------------------------------ checkpoints
    def save(self, reason: str) -> Path:
        root = self.run_dir / "checkpoints"
        name = f"ckpt-{self.step:08d}"
        tmp, final = root / f"{name}.tmp", root / name
        if self.rank == 0:
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
        barrier()
        torch.save(rng_state(self.device), tmp / f"rng-{self.rank}.pt")
        if self.rank == 0:
            torch.save({"student": self.student_module.state_dict(), "teacher": self.teacher.state_dict(),
                        "optimizer": self.optimizer.state_dict(), "scaler": self.scaler.state_dict(),
                        "dino": self.dino.state_dict(), "ibot": self.ibot.state_dict(),
                        "step": self.step, "epoch": self.epoch, "micro": self.micro, "world": self.world,
                        "vocabularies": self.manifest.vocabularies, "resume_digest": resume_digest(self.cfg)},
                       tmp / "state.pt")
        barrier()
        if self.rank == 0:
            (tmp / "complete.json").write_text(json.dumps({"step": self.step, "epoch": self.epoch, "micro": self.micro,
                                                           "reason": reason, "time": time.time()}), encoding="utf-8")
            if final.exists():
                shutil.rmtree(final)
            os.replace(tmp, final)
            kept = [p for p in checkpoints(self.run_dir)]
            for old in kept[:-self.cfg["train"]["keep_checkpoints"]]:
                shutil.rmtree(old, ignore_errors=True)
            self.registry.log(self.step, {"event": "checkpoint", "reason": reason, "path": final.name})
        barrier()
        return final

    def resume(self) -> bool:
        found = checkpoints(self.run_dir)
        if not found:
            return False
        path = found[-1]
        state = torch.load(path / "state.pt", map_location="cpu", weights_only=False)
        if state["resume_digest"] != resume_digest(self.cfg):
            raise SystemExit(f"{path} was written with a different configuration; use a new run directory")
        self.student_module.load_state_dict(state["student"])
        self.teacher.load_state_dict(state["teacher"])
        self.optimizer.load_state_dict(state["optimizer"])
        self.scaler.load_state_dict(state["scaler"])
        self.dino.load_state_dict(state["dino"])
        self.ibot.load_state_dict(state["ibot"])
        self.step, self.epoch, self.micro = state["step"], state["epoch"], state["micro"]
        rng_file = path / f"rng-{self.rank}.pt"
        if state["world"] == self.world and rng_file.exists():
            set_rng_state(torch.load(rng_file, map_location="cpu", weights_only=False), self.device)
        else:
            # Different world size: data order is unchanged (it does not depend on the world size) but
            # model-side randomness (drop path) is reseeded, so the continuation is not bit-identical.
            self.exact_resume = False
            torch.manual_seed(self.cfg["seed"] * 1000 + self.rank + 1 + self.step)
        if self.micro >= self.micro_per_epoch:
            self.epoch, self.micro = self.epoch + 1, 0
        self.registry.log(self.step, {"event": "resumed", "from": path.name, "exact": self.exact_resume})
        return True

    # ------------------------------------------------------------------ drift monitor
    def prepare_probe(self):
        t = self.cfg["train"]
        if not t["drift_probe"] or self.rank != 0:
            return
        probe = manifest_io.load(t["drift_probe"], splits=("probe", "dev", "train"),
                                 licence_classes=manifest_io.LICENCE_CLASSES, forbidden_sources=())
        count = min(t["drift_probe_count"], len(probe))
        reader = data_io.build_reader(probe, {**self.cfg["data"], "shard_index": None}, self.roots)
        size = self.cfg["crops"]["global_size"]
        crops = []
        for row in range(count):
            image, _ = reader.read(row)
            side = min(image.size)
            left, top = (image.width - side) // 2, (image.height - side) // 2
            pixels = np.asarray(image.resize((size, size), box=(left, top, left + side, top + side)),
                                dtype=np.float32) / 255.0
            crops.append(((pixels - data_io.MEAN) / data_io.STD).transpose(2, 0, 1))
        self.probe = torch.from_numpy(np.stack(crops)).to(self.device)
        with torch.no_grad(), self.autocast():
            self.probe_reference = models.tokens(self.original, self.probe)

    @torch.no_grad()
    def drift(self) -> dict:
        out = {}
        reference_cls, reference_patches = self.probe_reference
        with self.autocast():
            for name, net in (("teacher", self.teacher.backbone), ("student", self.student_module.backbone)):
                was_training = net.training
                net.eval()
                cls, patches = models.tokens(net, self.probe)
                net.train(was_training)
                c = nn.functional.cosine_similarity(cls.float(), reference_cls.float(), dim=-1)
                p = nn.functional.cosine_similarity(patches.float(), reference_patches.float(), dim=-1).mean(1)
                out.update({f"drift/{name}_cls_cos": c.mean().item(), f"drift/{name}_cls_cos_min": c.min().item(),
                            f"drift/{name}_patch_cos": p.mean().item()})
        return out

    # ------------------------------------------------------------------ one micro-batch
    def autocast(self):
        if self.precision == "fp32":
            return contextlib.nullcontext()
        return torch.autocast(self.device.type, dtype=self.dtype)

    def losses(self, batch: dict) -> dict:
        o = self.cfg["objective"]
        dev = self.device
        g = batch["global"].to(dev, non_blocking=True)
        b, views = g.shape[:2]
        g = g.transpose(0, 1).flatten(0, 1)                      # view-major: all images' view 0, then view 1
        mask = batch["mask"].to(dev).transpose(0, 1).flatten(0, 1)
        local = batch.get("local")
        local = local.to(dev, non_blocking=True).transpose(0, 1).flatten(0, 1) if local is not None else None
        use_ibot = o["ibot_weight"] > 0
        temp = self.schedule.teacher_temp(self.step)
        out = {}
        with self.autocast():
            with torch.no_grad():
                t_out = self.teacher(g, None, None, mask if use_ibot else None)
            s_out = self.student(g, local if o["dino_weight"] > 0 else None, mask if use_ibot else None)
            if self.original is not None and (o["anchor_weight"] > 0 or o["gram_weight"] > 0):
                with torch.no_grad():
                    reference = models.tokens(self.original, g)
        total = 0.0
        if o["dino_weight"] > 0:
            out["loss/dino"] = objectives.dino_loss(self.dino, s_out["dino_global"], s_out.get("dino_local"),
                                                    t_out["dino_global"], temp, views)
            self.dino.update_center(t_out["dino_global"])
            total = total + o["dino_weight"] * out["loss/dino"]
        if use_ibot:
            out["loss/ibot"] = objectives.ibot_loss(self.ibot, s_out["ibot"], t_out["ibot"], mask, temp)
            self.ibot.update_center(t_out["ibot"])  # collective: called on every rank, even with no masked patches
            total = total + o["ibot_weight"] * out["loss/ibot"]
        if o["weak_weight"] > 0:
            for task, logits in s_out["weak"].items():
                target = batch[task].to(dev).repeat(views)
                out[f"loss/weak_{task}"] = objectives.weak_loss(logits, target, self.class_weights[task],
                                                                o["label_smoothing"])
                total = total + o["weak_weight"] * out[f"loss/weak_{task}"] / len(s_out["weak"])
        if o["dense_weight"] > 0:
            target = batch["dense"].to(dev).transpose(0, 1).flatten(0, 1)
            out["loss/dense"] = objectives.dense_loss(s_out["dense"], target, mask)
            if "dense4" in s_out:
                terms = [out["loss/dense"]]
                for stride in (4, 8):
                    key = f"dense{stride}"
                    target = batch[key].to(dev).transpose(0, 1).flatten(0, 1)
                    grid = mask.reshape(len(mask), 1, g.shape[-2] // self.patch, g.shape[-1] // self.patch)
                    fine_mask = torch.nn.functional.interpolate(grid.float(), scale_factor=self.patch // stride)
                    terms.append(objectives.dense_loss(s_out[key], target, fine_mask.bool().flatten(1)))
                out["loss/dense"] = torch.stack(terms).mean()
            total = total + o["dense_weight"] * out["loss/dense"]
        if "balance" in s_out:
            out["loss/balance"] = s_out["balance"]
            total = total + 0.01 * s_out["balance"]
        if o["gram_weight"] > 0:
            out["loss/gram"] = objectives.gram_anchor(s_out["patches"], reference[1])
            total = total + o["gram_weight"] * out["loss/gram"]
        if o["anchor_weight"] > 0:
            out["loss/anchor"] = objectives.anchor_loss(s_out["cls"], s_out["patches"], *reference)
            total = total + o["anchor_weight"] * out["loss/anchor"]
        out["loss/total"] = total
        return out

    @torch.no_grad()
    def update_teacher(self, momentum: float):
        for t_param, s_param in zip(self.teacher.parameters(), self.student_module.parameters()):
            t_param.mul_(momentum).add_(s_param.detach(), alpha=1 - momentum)

    def agree(self, *values: bool) -> list[bool]:
        tensor = torch.tensor([float(v) for v in values], device=self.device)
        if dist.is_initialized():
            dist.all_reduce(tensor, op=dist.ReduceOp.MAX)
        return [bool(v) for v in tensor.tolist()]

    # ------------------------------------------------------------------ loop
    def run(self, roots: dict | None = None) -> int:
        self.roots = roots
        cfg, t = self.cfg, self.cfg["train"]
        resumed = self.resume()
        if not resumed:
            self.registry.write_json("data.json", {"eligible": self.manifest.counts(),
                                                   "vocabularies": self.manifest.vocabularies,
                                                   "class_counts": {task: np.bincount(codes[codes >= 0],
                                                                    minlength=len(self.manifest.vocabularies[task])).tolist()
                                                                    for task, codes in self.manifest.labels.items()}})
        shard_index = cfg["data"].get("shard_index")
        self.registry.start(cfg, {"world_size": self.world, "precision": self.precision, "device": str(self.device),
                                  "manifest_sha256": self.manifest.sha256,
                                  "shard_index_sha256": manifest_io.sha256_file(shard_index) if shard_index else None,
                                  "shard_checksums_digest": _shard_digest(shard_index),
                                  "effective_batch": self.effective_batch, "steps_per_epoch": self.steps_per_epoch,
                                  "total_steps": self.total_steps, "resumed": resumed, "exact_resume": self.exact_resume})
        self.prepare_probe()
        self.flags.install()
        self.student.train()
        window_start, window_steps = time.monotonic(), 0
        if self.device.type == "cuda":
            torch.cuda.reset_peak_memory_stats(self.device)
        params = [p for p in self.student_module.parameters() if p.requires_grad]
        max_steps = t["max_steps"]
        while self.epoch < t["epochs"]:
            if self.micro == 0:
                order = self.sampler.order(self.epoch)
                if self.rank == 0:
                    self.registry.append("selection.jsonl", {**self.sampler.last_stats, "images": int(len(order)),
                                                             "by_licence": _licence_counts(self.manifest, order)})
            batches = data_io.RankBatches(self.sampler, self.epoch, self.batch, self.rank, self.world, start=self.micro)
            loader = data_io.loader(self.dataset, batches, cfg["data"]["workers"], cfg["data"]["prefetch"],
                                    pin=self.device.type == "cuda")
            for batch in loader:
                if self.micro >= self.micro_per_epoch:
                    break
                boundary = (self.micro + 1) % t["accumulate"] == 0
                sync = contextlib.nullcontext() if boundary or self.world == 1 else self.student.no_sync()
                if hasattr(self.teacher.backbone, "sparse_fraction"):
                    fraction = min(1., self.step * self.effective_batch / 4096)
                    self.teacher.backbone.sparse_fraction.fill_(fraction)
                    self.student_module.backbone.sparse_fraction.fill_(fraction)
                with sync:
                    losses = self.losses(batch)
                    self.scaler.scale(losses["loss/total"] / t["accumulate"]).backward()
                self.micro += 1
                if not boundary:
                    continue
                lr = self.schedule.apply(self.optimizer, self.step)
                self.scaler.unscale_(self.optimizer)
                grad_norm = torch.nn.utils.clip_grad_norm_(params, cfg["optim"]["clip_grad"])
                self.scaler.step(self.optimizer)
                self.scaler.update()
                self.optimizer.zero_grad(set_to_none=True)
                momentum = self.schedule.momentum(self.step)
                self.update_teacher(momentum)
                self.step += 1
                window_steps += 1
                record = {}
                if self.step % t["log_every_steps"] == 0 or self.step == 1:
                    elapsed = time.monotonic() - window_start
                    record = {k: float(v.detach()) for k, v in losses.items()}
                    record.update({"lr": lr, "momentum": momentum, "teacher_temp": self.schedule.teacher_temp(self.step),
                                   "grad_norm": float(grad_norm), "epoch": self.epoch,
                                   "images_seen": self.step * self.effective_batch,
                                   "images_per_second": window_steps * self.effective_batch / max(elapsed, 1e-9)})
                    if self.device.type == "cuda":
                        record["max_memory_gib"] = torch.cuda.max_memory_allocated(self.device) / 2**30
                    window_start, window_steps = time.monotonic(), 0
                drift_stop = False
                if self.probe is not None and (self.step % t["drift_every_steps"] == 0 or self.step == 1):
                    drift = self.drift()
                    record.update(drift)
                    drift_stop = drift["drift/teacher_cls_cos"] < t["drift_floor"]
                if record:
                    self.registry.log(self.step, record)
                if not math.isfinite(float(losses["loss/total"].detach())):
                    self.registry.log(self.step, {"event": "non_finite_loss"})
                    raise SystemExit("loss is not finite; stopping without a checkpoint")
                stop, wanted, drifted = self.agree(self.flags.stop, self.flags.checkpoint, drift_stop)
                limit = max_steps is not None and self.step >= max_steps
                if stop or drifted or limit or wanted or self.step % t["checkpoint_every_steps"] == 0:
                    reason = "signal" if stop else "drift_floor" if drifted else "max_steps" if limit else \
                        "requested" if wanted else "periodic"
                    self.save(reason)
                    self.flags.checkpoint = False
                if stop or drifted:
                    self.registry.log(self.step, {"event": "stopped", "reason": "signal" if stop else "drift_floor"})
                    return EXIT_STOPPED
                if limit:
                    return 0
            self.epoch, self.micro = self.epoch + 1, 0
        found = checkpoints(self.run_dir)
        if not found or found[-1].name != f"ckpt-{self.step:08d}":
            self.save("final")
        self.registry.log(self.step, {"event": "finished"})
        return 0


def _licence_counts(manifest, order) -> dict:
    values, counts = np.unique(manifest.licence[order], return_counts=True)
    return {str(v): int(c) for v, c in zip(values, counts)}


def _shard_digest(index_path) -> str | None:
    if not index_path:
        return None
    index = json.loads(Path(index_path).read_text(encoding="utf-8"))
    return config_io.digest({s["name"]: s["sha256"] for s in index["shards"]})


def parse_roots(values) -> dict | None:
    if not values:
        return None
    roots = {}
    for value in values:
        key, sep, path = value.partition("=")
        roots[key if sep else "*"] = path if sep else value
    return roots


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Adapt a backbone (see docs/research/pretraining-pipeline.md)")
    parser.add_argument("--config", required=True)
    parser.add_argument("--set", action="append", default=[], help="dotted override, e.g. train.epochs=2")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--root", action="append", default=[], help="image root: DIR or SOURCE=DIR")
    args = parser.parse_args(argv)
    config = config_io.load(args.config, args.set)
    trainer = Trainer(config, Path(args.run_dir), parse_roots(args.root))
    try:
        code = trainer.run(parse_roots(args.root))
    finally:
        trainer.registry.close()
        if dist.is_initialized():
            dist.destroy_process_group()
    return code


if __name__ == "__main__":
    sys.exit(main())
