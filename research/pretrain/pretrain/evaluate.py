"""Evaluation harness: every candidate is compared with the unmodified starting backbone under identical probes.

Commands
    probe    frozen features on a labelled manifest split: group-disjoint 5-fold linear probe and
             k-NN, plus a label-efficiency curve (images per class) with fixed resamples. Splits and
             resamples depend only on the seed and the labels, never on the backbone, so the
             candidate-minus-baseline differences are paired.
    visa     nearest-neighbour patch anomaly detection on VisA (image and pixel AUROC), as a
             forgetting and transfer check.
    watch    probe every checkpoint of a run on the training-derived ``dev`` split (during training).
    decide   apply the preregistered rule of docs/research/pretraining-pipeline.md to probe and VisA results.

Backbone specs: ``timm:PATH:SHA256`` (published timm weights, the baseline), ``init:RUN_DIR`` (a run's
starting backbone rebuilt from its config), ``ckpt:DIR`` (teacher of a training checkpoint), ``export:PATH``
(an exported file; its .sha256 sidecar is checked).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import time
import warnings
from pathlib import Path

import numpy as np
import torch
from torch.nn import functional as F
from PIL import Image

from . import config as config_io
from . import manifest as manifest_io
from . import models
from .data import MEAN, STD, oriented_rgb

Image.MAX_IMAGE_PIXELS = 400_000_000
BUDGETS = (10, 30, 100, 300, 1000)
DECODE_THREADS = 4


# --------------------------------------------------------------------------- backbones
def load_backbone(spec: str, model_cfg: dict, device) -> tuple[torch.nn.Module, dict]:
    kind, _, rest = spec.partition(":")
    cfg = {**model_cfg, "init_weights": None, "init_sha256": None, "drop_path": 0.0, "grad_checkpointing": False}
    if kind == "timm":
        path, _, sha = rest.rpartition(":")
        cfg.update(init_weights=path, init_sha256=sha)
        backbone = models.build_backbone(cfg)
        identity = {"kind": "timm", "sha256": sha}
    elif kind == "ckpt":
        directory = Path(rest)
        run_config = json.loads((directory.parent.parent / "config.json").read_text(encoding="utf-8"))
        cfg = {**run_config["model"], "init_weights": None, "init_sha256": None, "drop_path": 0.0,
               "grad_checkpointing": False}
        backbone = models.build_backbone(cfg)
        state = torch.load(directory / "state.pt", map_location="cpu", weights_only=False)["teacher"]
        backbone.load_state_dict({k[len("backbone."):]: v for k, v in state.items() if k.startswith("backbone.")})
        identity = {"kind": "ckpt", "checkpoint": directory.name, "run": directory.parent.parent.name,
                    "sha256": manifest_io.sha256_file(directory / "state.pt")}
    elif kind == "init":
        # the starting backbone of a run, rebuilt exactly as the trainer built it
        run_config = json.loads((Path(rest) / "config.json").read_text(encoding="utf-8"))
        torch.manual_seed(run_config["seed"])
        backbone = models.build_backbone({**run_config["model"], "drop_path": 0.0, "grad_checkpointing": False})
        identity = {"kind": "init", "run": Path(rest).name, "sha256": run_config["model"].get("init_sha256"),
                    "seed": run_config["seed"]}
    elif kind == "export":
        from safetensors.torch import load_file
        path = Path(rest)
        expected = path.with_suffix(".sha256").read_text(encoding="utf-8").split()[0]
        actual = manifest_io.sha256_file(path)
        if actual != expected:
            raise ValueError(f"{path}: sha256 {actual} does not match its sidecar")
        meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        cfg = {**cfg, "arch": meta["arch"], "arm": meta.get("arm", "A0"), "overrides": meta.get("overrides", {})}
        backbone = models.build_backbone(cfg)
        backbone.load_state_dict(load_file(str(path)))
        identity = {"kind": "export", "sha256": actual}
    else:
        raise ValueError(f"unknown backbone spec {spec!r}")
    return backbone.to(device).eval(), identity


def preprocess(image: Image.Image, edge: int) -> np.ndarray:
    pixels = np.asarray(image.convert("RGB").resize((edge, edge), Image.Resampling.BICUBIC), dtype=np.float32) / 255
    return ((pixels - MEAN) / STD).transpose(2, 0, 1)


def read_image(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return oriented_rgb(image)


@torch.inference_mode()
def extract(backbone, paths: list[Path], edge: int, pooling: str, device, batch: int = 32, patches: bool = False):
    """Global features per image (pooling: cls | patch_mean | cls_patch_mean) or patch grids."""
    from concurrent.futures import ThreadPoolExecutor
    out = []
    dtype = torch.bfloat16 if device.type == "cuda" else torch.float32
    pool = ThreadPoolExecutor(DECODE_THREADS)  # decoding releases the GIL; order is preserved
    for start in range(0, len(paths), batch):
        array = np.stack(list(pool.map(lambda p: preprocess(read_image(p), edge), paths[start:start + batch])))
        x = torch.from_numpy(array).to(device)
        with torch.autocast(device.type, dtype=dtype, enabled=device.type == "cuda"):
            cls, tokens = models.tokens(backbone, x)
        cls, tokens = cls.float(), tokens.float()
        if patches:
            out.append(tokens.cpu())
            continue
        mean = tokens.mean(1)
        feature = {"cls": cls, "patch_mean": mean, "cls_patch_mean": torch.cat([cls, mean], 1)}[pooling]
        out.append(feature.cpu())
    return torch.cat(out).numpy() if not patches else torch.cat(out)


# --------------------------------------------------------------------------- probes
def group_folds(y: np.ndarray, groups: np.ndarray, seed: int, folds: int = 5):
    from sklearn.model_selection import StratifiedGroupKFold
    classes = np.unique(y)
    for offset in range(200):
        splits = list(StratifiedGroupKFold(folds, shuffle=True, random_state=seed + offset).split(y, y, groups))
        if all(np.array_equal(np.unique(y[test]), classes) for _, test in splits):
            for train, test in splits:
                assert not set(groups[train]) & set(groups[test]), "group leakage"
            return splits, seed + offset
    raise ValueError("cannot build group-disjoint folds that cover every class")


def macro_recall(y, prediction, classes) -> float:
    recalls = [(prediction[y == c] == c).mean() for c in range(classes) if (y == c).any()]
    return float(np.mean(recalls))


def linear(x, train, test, labels):
    from sklearn.exceptions import ConvergenceWarning
    from sklearn.linear_model import LogisticRegression
    model = LogisticRegression(C=1.0, class_weight="balanced", max_iter=1000, tol=1e-4)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ConvergenceWarning)
        model.fit(x[train], labels)
    return model.predict(x[test])


def knn(x, train, test, labels, classes, k=15):
    xt = torch.from_numpy(x)
    similarity = xt[test] @ xt[train].T
    top = similarity.topk(min(k, len(train)), dim=1).indices
    votes = torch.zeros(len(test), classes)
    votes.scatter_add_(1, torch.from_numpy(labels)[top], torch.ones(top.shape))
    return votes.argmax(1).numpy()


def probe(x: np.ndarray, y: np.ndarray, groups: np.ndarray, seed: int = 0, budgets=BUDGETS, resamples: int = 5,
          k: int = 15) -> dict:
    """Macro recall of linear and k-NN probes: all training labels and per-class budgets."""
    x = x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)
    x = np.ascontiguousarray(x, dtype=np.float32)
    classes = int(y.max()) + 1
    splits, used_seed = group_folds(y, groups, seed)
    result = {"folds_seed": used_seed, "classes": classes, "images": int(len(y)), "groups": int(len(np.unique(groups))),
              "full": {"linear": [], "knn": []}, "budgets": {}}
    for fold, (train, test) in enumerate(splits):
        labels = y[train]
        result["full"]["linear"].append(macro_recall(y[test], linear(x, train, test, labels), classes))
        result["full"]["knn"].append(macro_recall(y[test], knn(x, train, test, labels, classes, k), classes))
        pools = [train[labels == c] for c in range(classes)]
        for budget in budgets:
            entry = result["budgets"].setdefault(str(budget), {"linear": [], "knn": [], "available": True})
            if min(len(p) for p in pools) < budget:
                entry["available"] = False
                continue
            for resample in range(resamples):
                rng = np.random.default_rng([seed, fold, resample, budget])
                chosen = np.concatenate([rng.choice(p, budget, replace=False) for p in pools])
                entry["linear"].append(macro_recall(y[test], linear(x, chosen, test, y[chosen]), classes))
                entry["knn"].append(macro_recall(y[test], knn(x, chosen, test, y[chosen], classes, k), classes))
    return result


def paired(candidate: dict, baseline: dict) -> dict:
    out = {}
    for budget, entry in candidate["budgets"].items():
        if not entry["available"]:
            continue
        out[budget] = {}
        for clf in ("linear", "knn"):
            diff = np.array(entry[clf]) - np.array(baseline["budgets"][budget][clf])
            out[budget][clf] = {"mean": float(diff.mean()), "sd": float(diff.std(ddof=1)) if len(diff) > 1 else 0.0,
                                "candidate": float(np.mean(entry[clf])), "baseline": float(np.mean(baseline["budgets"][budget][clf]))}
    for clf in ("linear", "knn"):
        diff = np.array(candidate["full"][clf]) - np.array(baseline["full"][clf])
        out.setdefault("full", {})[clf] = {"mean": float(diff.mean()), "sd": float(diff.std(ddof=1)),
                                           "candidate": float(np.mean(candidate["full"][clf])),
                                           "baseline": float(np.mean(baseline["full"][clf]))}
    return out


def labelled_rows(manifest_path, split, task, roots):
    rows = [r for r in manifest_io.read_rows(manifest_path) if r["split"] == split and r.get(task)]
    names = sorted({r[task] for r in rows})
    code = {n: i for i, n in enumerate(names)}
    paths = [Path(roots.get(r["source"], roots.get("*"))) / r["path"] for r in rows]
    group_code = {}
    groups = np.array([group_code.setdefault(r["group"] or r["id"], len(group_code)) for r in rows])
    return paths, np.array([code[r[task]] for r in rows]), groups, names


def cached_features(cache_dir: Path, identity: dict, key: dict, compute):
    digest = hashlib.sha256(json.dumps({**identity, **key}, sort_keys=True).encode()).hexdigest()[:20]
    path = cache_dir / f"features-{digest}.npy"
    if path.exists():
        return np.load(path)
    features = compute()
    cache_dir.mkdir(parents=True, exist_ok=True)
    np.save(path, features)
    return features


def run_probe(args, model_cfg, device) -> dict:
    roots = _roots(args.root)
    paths, y, groups, names = labelled_rows(args.manifest, args.split, args.task, roots)
    budgets = tuple(int(b) for b in args.budgets.split(","))
    manifest_sha = manifest_io.sha256_file(args.manifest)
    results = {"settings": {"manifest_sha256": manifest_sha, "split": args.split, "task": args.task, "classes": names,
                            "edge": args.edge, "pooling": args.pooling, "seed": args.seed, "resamples": args.resamples,
                            "k": args.k, "budgets": budgets}, "backbones": {}}
    for label, spec in [("baseline", args.baseline)] + [(f"candidate{i}", s) for i, s in enumerate(args.candidate)]:
        backbone, identity = load_backbone(spec, model_cfg, device)
        started = time.monotonic()
        x = cached_features(Path(args.cache), identity,
                            {"manifest": manifest_sha, "split": args.split, "task": args.task, "edge": args.edge,
                             "pooling": args.pooling},
                            lambda: extract(backbone, paths, args.edge, args.pooling, device))
        result = probe(x, y, groups, args.seed, budgets, args.resamples, args.k)
        result.update(identity=identity, seconds=round(time.monotonic() - started, 1))
        results["backbones"][label] = result
        del backbone
    for label, result in results["backbones"].items():
        if label != "baseline":
            result["paired_vs_baseline"] = paired(result, results["backbones"]["baseline"])
    return results


# --------------------------------------------------------------------------- VisA anomaly check
def gaussian_blur(maps: torch.Tensor, sigma: float = 4.0) -> torch.Tensor:
    radius = int(3 * sigma)
    kernel = torch.exp(-torch.arange(-radius, radius + 1, dtype=torch.float32) ** 2 / (2 * sigma ** 2))
    kernel = (kernel / kernel.sum()).to(maps.device)
    x = maps[:, None]
    x = F.conv2d(F.pad(x, (radius, radius, 0, 0), mode="reflect"), kernel.view(1, 1, 1, -1))
    x = F.conv2d(F.pad(x, (0, 0, radius, radius), mode="reflect"), kernel.view(1, 1, -1, 1))
    return x[:, 0]


def visa_category(backbone, root: Path, category: str, rows: list[dict], edge: int, device, bank_max: int,
                  eval_size: int = 256, max_train: int | None = None, max_test: int | None = None, seed: int = 0):
    from sklearn.metrics import roc_auc_score
    train = [r for r in rows if r["object"] == category and r["split"] == "train" and r["label"] == "normal"]
    test = [r for r in rows if r["object"] == category and r["split"] == "test"]
    rng = np.random.default_rng([seed, 3])
    if max_train and len(train) > max_train:
        train = [train[i] for i in sorted(rng.choice(len(train), max_train, replace=False))]
    if max_test and len(test) > max_test:
        normal = [r for r in test if r["label"] == "normal"]
        anomalous = [r for r in test if r["label"] != "normal"]
        half = max_test // 2
        test = normal[:half] + anomalous[:max_test - min(half, len(normal))]
    bank = extract(backbone, [root / r["image"] for r in train], edge, "", device, patches=True)
    bank = F.normalize(bank.flatten(0, 1), dim=-1)
    if len(bank) > bank_max:
        bank = bank[torch.from_numpy(rng.choice(len(bank), bank_max, replace=False))]
    bank = bank.to(device).half() if device.type == "cuda" else bank
    image_scores, pixel_scores, pixel_labels, image_labels = [], [], [], []
    grid = None
    for start in range(0, len(test), 16):
        chunk = test[start:start + 16]
        tokens = F.normalize(extract(backbone, [root / r["image"] for r in chunk], edge, "", device, patches=True), dim=-1)
        b, n, c = tokens.shape
        grid = int(round(n ** 0.5))
        query = tokens.flatten(0, 1).to(device).to(bank.dtype)
        nearest = torch.cat([(query[i:i + 4096] @ bank.T).max(1).values for i in range(0, len(query), 4096)])
        distance = (1 - nearest.float()).view(b, grid, grid)
        top = max(1, int(0.01 * n))
        image_scores += distance.flatten(1).topk(top, dim=1).values.mean(1).cpu().tolist()
        maps = gaussian_blur(F.interpolate(distance[:, None], size=(eval_size, eval_size), mode="bilinear",
                                           align_corners=False)[:, 0])
        for r, m in zip(chunk, maps.cpu().numpy()):
            image_labels.append(int(r["label"] != "normal"))
            if r.get("mask"):
                with Image.open(root / r["mask"]) as mask_image:
                    mask = np.asarray(mask_image.convert("L").resize((eval_size, eval_size), Image.Resampling.NEAREST)) > 0
            else:
                mask = np.zeros((eval_size, eval_size), bool)
            pixel_scores.append(m.astype(np.float32).ravel())
            pixel_labels.append(mask.ravel())
    return {"image_auroc": float(roc_auc_score(image_labels, image_scores)),
            "pixel_auroc": float(roc_auc_score(np.concatenate(pixel_labels), np.concatenate(pixel_scores))),
            "train": len(train), "test": len(test), "grid": grid}


def run_visa(args, model_cfg, device) -> dict:
    root = Path(args.visa_root)
    with open(root / "split_csv" / "1cls.csv", newline="") as stream:
        rows = list(csv.DictReader(stream))
    categories = sorted({r["object"] for r in rows}) if args.categories == "all" else args.categories.split(",")
    results = {"settings": {"edge": args.edge, "bank_max": args.bank_max, "max_train": args.max_train,
                            "max_test": args.max_test, "categories": categories, "seed": args.seed}, "backbones": {}}
    for label, spec in [("baseline", args.baseline)] + [(f"candidate{i}", s) for i, s in enumerate(args.candidate)]:
        backbone, identity = load_backbone(spec, model_cfg, device)
        per = {}
        for category in categories:
            per[category] = visa_category(backbone, root, category, rows, args.edge, device, args.bank_max,
                                          max_train=args.max_train, max_test=args.max_test, seed=args.seed)
        results["backbones"][label] = {"identity": identity, "categories": per,
                                       "mean_image_auroc": float(np.mean([v["image_auroc"] for v in per.values()])),
                                       "mean_pixel_auroc": float(np.mean([v["pixel_auroc"] for v in per.values()]))}
    base = results["backbones"]["baseline"]
    for label, result in results["backbones"].items():
        if label != "baseline":
            result["difference_vs_baseline"] = {key: result[key] - base[key]
                                                for key in ("mean_image_auroc", "mean_pixel_auroc")}
    return results


# --------------------------------------------------------------------------- preregistered rule
RULE = {"budgets": ("30", "100"), "classifier": "linear", "minimum_mean_gain": 0.01, "visa_tolerance": 0.01,
        "minimum_seeds": 3}


def decide(probe_results: list[dict], visa_results: list[dict], rule: dict = RULE) -> dict:
    """Adapted is better only if every condition holds; see the design document for the reasoning."""
    gains = {b: [] for b in rule["budgets"]}
    for result in probe_results:
        for label, entry in result["backbones"].items():
            if label == "baseline":
                continue
            for budget in rule["budgets"]:
                measured = entry["paired_vs_baseline"].get(budget)
                if measured is None:  # budget larger than the smallest class: the rule cannot pass
                    gains[budget].append(float("nan"))
                else:
                    gains[budget].append(measured[rule["classifier"]]["mean"])
    checks = {}
    seeds = len(next(iter(gains.values())))
    checks["enough_seeds"] = seeds >= rule["minimum_seeds"]
    for budget, values in gains.items():
        values = np.array(values)
        checks[f"budget_{budget}_measured"] = bool(len(values) and np.isfinite(values).all())
        spread = float(values.std(ddof=1)) if len(values) > 1 else float("inf")
        checks[f"budget_{budget}_every_seed_positive"] = bool(len(values) and (values > 0).all())
        checks[f"budget_{budget}_mean_at_least_minimum"] = bool(len(values) and values.mean() >= rule["minimum_mean_gain"])
        checks[f"budget_{budget}_mean_beyond_seed_spread"] = bool(len(values) and values.mean() > spread)
    for result in visa_results:
        for label, entry in result["backbones"].items():
            if label == "baseline":
                continue
            for key, value in entry["difference_vs_baseline"].items():
                name = f"visa_{key}_no_loss_beyond_tolerance"
                checks[name] = checks.get(name, True) and value >= -rule["visa_tolerance"]
    if not visa_results:
        checks["visa_evaluated"] = False
    return {"rule": rule, "gains": {b: list(map(float, v)) for b, v in gains.items()}, "checks": checks,
            "adapted_is_better": all(checks.values())}


# --------------------------------------------------------------------------- watch (during training)
def watch(args, device) -> list[dict]:
    """Probe each new checkpoint of a run on the training-derived dev split (never on the benchmark)."""
    run = Path(args.run)
    config = json.loads((run / "config.json").read_text(encoding="utf-8"))
    out_dir = run / "eval"
    out_dir.mkdir(exist_ok=True)
    done = []
    for checkpoint in sorted((run / "checkpoints").glob("ckpt-*")):
        target = out_dir / f"dev-{checkpoint.name}.json"
        if target.exists() or not (checkpoint / "complete.json").exists():
            continue
        args.candidate = [f"ckpt:{checkpoint}"]
        result = run_probe(args, config["model"], device)
        target.write_text(json.dumps(result, indent=1), encoding="utf-8")
        done.append({"checkpoint": checkpoint.name,
                     **{b: v["linear"]["mean"] for b, v in result["backbones"]["candidate0"]["paired_vs_baseline"].items()}})
    return done


def _roots(values) -> dict:
    roots = {}
    for value in values or []:
        key, sep, path = value.partition("=")
        roots[key if sep else "*"] = path if sep else value
    return roots


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p):
        p.add_argument("--baseline", required=True, help="timm:PATH:SHA256 of the unmodified starting backbone")
        p.add_argument("--candidate", action="append", default=[])
        p.add_argument("--config", default=None, help="run config for arch/overrides of a timm: baseline")
        p.add_argument("--set", action="append", default=[])
        p.add_argument("--edge", type=int, default=224)
        p.add_argument("--seed", type=int, default=0)
        p.add_argument("--device", default="auto")
        p.add_argument("--out", required=True)

    for name in ("probe", "watch"):
        p = sub.add_parser(name)
        common(p)
        if name == "watch":
            p.add_argument("--run", required=True)
        p.add_argument("--manifest", required=True)
        p.add_argument("--split", default="benchmark" if name == "probe" else "dev")
        p.add_argument("--task", default="phenomenon")
        p.add_argument("--root", action="append", default=[])
        p.add_argument("--pooling", default="patch_mean", choices=("cls", "patch_mean", "cls_patch_mean"))
        p.add_argument("--budgets", default=",".join(map(str, BUDGETS)))
        p.add_argument("--resamples", type=int, default=5)
        p.add_argument("--k", type=int, default=15)
        p.add_argument("--cache", default="feature-cache")
    p = sub.add_parser("visa")
    common(p)
    p.add_argument("--visa-root", required=True)
    p.add_argument("--categories", default="all")
    p.add_argument("--bank-max", type=int, default=200000)
    p.add_argument("--max-train", type=int, default=None)
    p.add_argument("--max-test", type=int, default=None)
    d = sub.add_parser("decide")
    d.add_argument("--probe", nargs="+", required=True, help="one probe result per training seed")
    d.add_argument("--visa", nargs="*", default=[])
    d.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if args.command == "decide":
        verdict = decide([json.loads(Path(p).read_text(encoding="utf-8")) for p in args.probe],
                         [json.loads(Path(p).read_text(encoding="utf-8")) for p in args.visa])
        Path(args.out).write_text(json.dumps(verdict, indent=1), encoding="utf-8")
        print(json.dumps(verdict["checks"], indent=1), "\nadapted_is_better:", verdict["adapted_is_better"])
        return
    device = torch.device("cuda" if args.device != "cpu" and torch.cuda.is_available() else "cpu")
    model_cfg = config_io.load(args.config, args.set)["model"]
    if args.command == "probe":
        result = run_probe(args, model_cfg, device)
    elif args.command == "visa":
        result = run_visa(args, model_cfg, device)
    else:
        result = watch(args, device)
    Path(args.out).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result if args.command == "watch" else
                     {k: v.get("paired_vs_baseline", v.get("difference_vs_baseline", v.get("mean_image_auroc")))
                      for k, v in result["backbones"].items()}, indent=1)[:4000])


if __name__ == "__main__":
    main()
