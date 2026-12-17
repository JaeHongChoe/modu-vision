"""Export a checkpoint's teacher backbone as a hash-pinned timm safetensors file plus a model card.

The file has exactly the keys and shapes of the published timm checkpoint for the same
architecture, so the product's engines load it the way they load the original
(``timm.create_model(name, pretrained=True, pretrained_cfg_overlay={"file": path})`` after
checking the SHA-256). Outputs::

    backbone.safetensors   weights (metadata: arch, run, checkpoint)
    backbone.sha256        "<sha256>  backbone.safetensors"
    backbone.json          arch, timm overrides, sha256, provenance
    model-card.md / .json  data by licence class and source, training settings, evaluation results
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch

from . import manifest as manifest_io
from . import models
from .registry import read_jsonl


def latest_checkpoint(run: Path) -> Path:
    found = sorted(p for p in (run / "checkpoints").glob("ckpt-*") if (p / "complete.json").exists())
    if not found:
        raise SystemExit(f"{run} has no complete checkpoint")
    return found[-1]


def export(run: str | Path, out: str | Path, checkpoint: str | None = None, which: str = "teacher") -> dict:
    from safetensors.torch import save_file
    run, out = Path(run), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    ckpt = run / "checkpoints" / checkpoint if checkpoint else latest_checkpoint(run)
    config = json.loads((run / "config.json").read_text(encoding="utf-8"))
    state = torch.load(ckpt / "state.pt", map_location="cpu", weights_only=False)[which]
    weights = {k[len("backbone."):]: v.contiguous() for k, v in state.items() if k.startswith("backbone.")}
    reference = models.build_backbone({**config["model"], "init_weights": None, "init_sha256": None})
    expected = reference.state_dict()
    if set(expected) != set(weights) or any(expected[k].shape != weights[k].shape for k in expected):
        raise SystemExit("exported keys or shapes differ from the timm architecture")
    path = out / "backbone.safetensors"
    save_file(weights, str(path), metadata={"arch": config["model"]["arch"], "run": run.name, "checkpoint": ckpt.name,
                                            "which": which})
    digest = manifest_io.sha256_file(path)
    (out / "backbone.sha256").write_text(f"{digest}  backbone.safetensors\n", encoding="utf-8")
    arch = models.structures.EXPORT_ARCH.get(config["model"].get("arm"), config["model"]["arch"])
    meta = {"arch": arch, "overrides": config["model"].get("overrides") or {}, "sha256": digest,
            "run": run.name, "checkpoint": ckpt.name, "which": which,
            "arm": config["model"].get("arm", "A0"),
            "initial_weights_sha256": config["model"].get("init_sha256")}
    (out / "backbone.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    card = model_card(run, ckpt, meta)
    (out / "model-card.json").write_text(json.dumps(card, indent=1, default=str), encoding="utf-8")
    (out / "model-card.md").write_text(render_card(card), encoding="utf-8")
    return meta


def model_card(run: Path, ckpt: Path, meta: dict) -> dict:
    config = json.loads((run / "config.json").read_text(encoding="utf-8"))
    sessions = json.loads((run / "run.json").read_text(encoding="utf-8"))["sessions"]
    data = json.loads((run / "data.json").read_text(encoding="utf-8"))
    selection = read_jsonl(run / "selection.jsonl")
    complete = json.loads((ckpt / "complete.json").read_text(encoding="utf-8"))
    seen_by_licence, seen_by_source = {}, {}
    for epoch in selection:
        for licence, count in epoch["by_licence"].items():
            seen_by_licence[licence] = seen_by_licence.get(licence, 0) + count
        for source, entry in epoch["by_source"].items():
            seen_by_source[source] = seen_by_source.get(source, 0) + entry["images"]
    licences = set(seen_by_licence) or set(data["eligible"]["by_licence"])
    evaluations = {}
    for path in sorted((run / "eval").glob("*.json")):
        try:
            evaluations[path.stem] = _summarise(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, KeyError):
            continue
    first = sessions[0]
    dinov3 = "dinov3" in config["model"]["arch"]
    return {
        "weights": meta,
        "public_weights_eligible": not dinov3 and licences == {"A"},
        "licence_note": ("Derived from DINOv3 weights under the DINOv3 licence. Trained on internal data. "
                         "Internal use only. Publication and product bundling require owner licence review." if dinov3 else
                         "Trained only on licence class A data." if licences == {"A"} else
                         "Includes data outside licence class A (" + ", ".join(sorted(licences - {"A"})) +
                         "): internal use only unless every data owner agrees."),
        "data": {"eligible_rows": data["eligible"], "images_drawn_by_licence": seen_by_licence,
                 "images_drawn_by_source": seen_by_source, "epochs_recorded": len(selection),
                 "label_vocabularies": data.get("vocabularies", {})},
        "training": {"objective": config["objective"], "optim": config["optim"], "crops": config["crops"],
                     "train": {k: config["train"][k] for k in ("epochs", "batch_per_device", "accumulate", "precision")},
                     "model": {k: config["model"][k] for k in ("arch", "drop_path", "freeze_layers")},
                     "seed": config["seed"], "steps_completed": complete["step"],
                     "effective_batch": first.get("effective_batch"), "world_size": first.get("world_size"),
                     "total_steps_planned": first.get("total_steps")},
        "provenance": {"git": first.get("git"), "manifest_sha256": first.get("manifest_sha256"),
                       "shard_index_sha256": first.get("shard_index_sha256"),
                       "shard_checksums_digest": first.get("shard_checksums_digest"),
                       "environment": first.get("environment"), "sessions": len(sessions)},
        "evaluation": evaluations,
    }


def _summarise(result: dict) -> dict:
    if "adapted_is_better" in result:
        return {"adapted_is_better": result["adapted_is_better"], "checks": result["checks"]}
    out = {}
    for label, entry in result["backbones"].items():
        if "paired_vs_baseline" in entry:
            out[label] = {b: {"candidate": v["linear"]["candidate"], "baseline": v["linear"]["baseline"],
                              "gain": v["linear"]["mean"]} for b, v in entry["paired_vs_baseline"].items()}
        elif "difference_vs_baseline" in entry:
            out[label] = {"mean_image_auroc": entry["mean_image_auroc"], "mean_pixel_auroc": entry["mean_pixel_auroc"],
                          **{f"diff_{k}": v for k, v in entry["difference_vs_baseline"].items()}}
        elif "mean_image_auroc" in entry:
            out[label] = {"mean_image_auroc": entry["mean_image_auroc"], "mean_pixel_auroc": entry["mean_pixel_auroc"]}
    return out


def render_card(card: dict) -> str:
    w, d, t = card["weights"], card["data"], card["training"]
    lines = [f"# Model card: {w['arch']} adapted backbone", "",
             f"- File: `backbone.safetensors`, SHA-256 `{w['sha256']}`",
             f"- Starting weights SHA-256: `{w['initial_weights_sha256']}`",
             f"- Run `{w['run']}`, checkpoint `{w['checkpoint']}` ({w['which']}), steps {t['steps_completed']}",
             f"- Public-weights eligible: **{'yes' if card['public_weights_eligible'] else 'no'}**. {card['licence_note']}",
             "", "## Data", "", "| Licence class | Eligible rows | Images drawn in training |", "| --- | ---: | ---: |"]
    for licence in sorted(set(d["eligible_rows"]["by_licence"]) | set(d["images_drawn_by_licence"])):
        lines.append(f"| {licence} | {d['eligible_rows']['by_licence'].get(licence, 0):,} | "
                     f"{d['images_drawn_by_licence'].get(licence, 0):,} |")
    lines += ["", "| Source | Licence | Eligible rows | Groups | Images drawn |", "| --- | --- | ---: | ---: | ---: |"]
    for source, entry in sorted(d["eligible_rows"]["by_source"].items()):
        lines.append(f"| {source} | {', '.join(entry['licence'])} | {entry['rows']:,} | {entry['groups']:,} | "
                     f"{d['images_drawn_by_source'].get(source, 0):,} |")
    o = t["objective"]
    lines += ["", "## Training", "",
              f"- Objectives (weights): self-distillation {o['dino_weight']}, masked patches {o['ibot_weight']}, "
              f"record labels {o['weak_weight']}, defect regions {o['dense_weight']}, anchor {o['anchor_weight']}",
              f"- Epochs {t['train']['epochs']}, effective batch {t['effective_batch']}, world size {t['world_size']}, "
              f"precision {t['train']['precision']}, seed {t['seed']}",
              f"- Base learning rate {t['optim']['base_lr']} per 256, layer decay {t['optim']['layer_decay']}, "
              f"frozen layers {t['model']['freeze_layers']}, EMA {t['optim']['ema']}",
              f"- Crops: global {t['crops']['global_count']}x{t['crops']['global_size']}, local "
              f"{t['crops']['local_count']}x{t['crops']['local_size']}, mode {t['crops']['mode']}, "
              f"max downscale {t['crops']['max_downscale']}",
              "", "## Provenance", "",
              f"- Git commit `{(card['provenance']['git'] or {}).get('commit')}` "
              f"(uncommitted changes: {(card['provenance']['git'] or {}).get('dirty')})",
              f"- Manifest SHA-256 `{card['provenance']['manifest_sha256']}`",
              f"- Shard index SHA-256 `{card['provenance']['shard_index_sha256']}`",
              "", "## Evaluation", ""]
    if not card["evaluation"]:
        lines.append("No evaluation results were found in the run's eval/ folder.")
    for name, summary in card["evaluation"].items():
        lines.append(f"- `{name}`: `{json.dumps(summary, sort_keys=True)}`")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--run", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--checkpoint", default=None)
    parser.add_argument("--which", default="teacher", choices=("teacher", "student"))
    args = parser.parse_args(argv)
    print(json.dumps(export(args.run, args.out, args.checkpoint, args.which), indent=1))


if __name__ == "__main__":
    main()
