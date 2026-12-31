"""Isolated Anomalib PatchCore training and ONNX export."""

import hashlib
import json
import os
from pathlib import Path
import sys
import threading

if __name__ == "__main__" and "--owned" in sys.argv:

    def stop_on_owner_exit():
        os.read(0, 1)
        os._exit(1)

    threading.Thread(target=stop_on_owner_exit, daemon=True).start()

sys.path.insert(0, str(Path(__file__).resolve().parent))
if __name__ == "__main__":
    import stay_offline
    stay_offline.install()
from patchcore_tiles import tiles
from native_threads import allowed_threads
import torch
from anomalib.models.image.patchcore.torch_model import PatchcoreModel
from safetensors.torch import load_file

from dense_backbones import BACKBONES, WIDE_RESNET
WEIGHT_HASH = BACKBONES["patch_resnet18"][2]
PATCHCORE_WEIGHTS = {spec[0].split(".")[0]: spec for spec in
                     (BACKBONES["patch_resnet18"], BACKBONES["patch_resnet34"], WIDE_RESNET)}


class Map(torch.nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, batch):
        return self.model(batch).anomaly_map


def fit(
    paths,
    device,
    size,
    overlap,
    layers=("layer2", "layer3"),
    backbone="resnet18",
    grayscale=False,
    seed=42,
    *,
    samples_per_tile=2,
    bank_size=512,
    benchmark_weights=None,
    mode="tile",
    candidate_limit=8192,
):
    model = PatchcoreModel(
        layers=list(layers), backbone=backbone, pre_trained=False, num_neighbors=1
    )
    weights = Path(os.environ["MODU_ANOMALY_WEIGHTS"])
    if benchmark_weights is None:
        _, filename, expected = PATCHCORE_WEIGHTS[backbone]
        if backbone != "resnet18":
            weights = weights.with_name(filename)
    else:
        weights, expected = benchmark_weights
    with weights.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError("백본의 가중치 해시가 다릅니다.")
    extractor = model.feature_extractor.feature_extractor
    state = load_file(str(weights))
    extractor.load_state_dict({key: state[key] for key in extractor.state_dict()})
    model.to(device).train()
    model.feature_extractor.eval()
    rng = torch.Generator().manual_seed(seed)
    samples = []
    priorities = []
    stored = 0
    for index, path in enumerate(paths):
        for _, tile in tiles(path, size, overlap, grayscale, mode=mode):
            features = model(torch.from_numpy(tile[None]).to(device))
            model.embedding_store.clear()
            sample = features[torch.randperm(len(features), generator=rng)[:samples_per_tile]].cpu()
            samples.append(sample)
            priorities.append(torch.rand(len(sample), generator=rng))
            stored += len(sample)
            if stored >= candidate_limit * 2:
                keys, indices = torch.cat(priorities).topk(candidate_limit)
                samples = [torch.cat(samples)[indices]]
                priorities = [keys]
                stored = candidate_limit
        print("MODU_STEP " + json.dumps([index, len(paths), 0.0, 0]), flush=True)
    keys = torch.cat(priorities)
    selected = keys.topk(min(len(keys), candidate_limit)).indices
    candidates = torch.cat(samples)[selected].to(device)
    if len(candidates) <= bank_size:
        model.memory_bank = candidates
    else:
        model.embedding_store.append(candidates)
        model.subsample_embedding(bank_size / len(candidates))
    return Map(model).eval()


if __name__ == "__main__":
    path = Path(sys.argv[1])
    recipe = json.loads(path.read_text(encoding="utf-8"))
    from importlib.metadata import version
    if recipe.get("autoBackbone") and recipe["device"].startswith("cuda"):
        wide = Path(os.environ["MODU_ANOMALY_WEIGHTS"]).with_name(WIDE_RESNET[1])
        if wide.is_file() and torch.cuda.mem_get_info(0)[0] >= 6 * 1024**3:
            recipe["backbone"] = WIDE_RESNET[0]
    backbone = recipe["backbone"].split(".")[0]
    from anomaly_input import input_policy
    recipe.update(input_policy(recipe["paths"], recipe["tileSize"], recipe.get("inputMode")))
    if recipe.get("autoBackbone") and backbone == "wide_resnet50_2" and recipe["inputMode"] == "whole":
        recipe["geometryReferenceSize"] = recipe["tileSize"]
        recipe["tileSize"] = 512
    recipe.update(anomalibVersion=version("anomalib"), weightsSha256=PATCHCORE_WEIGHTS[backbone][2])
    recipe["trainingOptions"] = dict(model=recipe["backbone"],tileSize=recipe["tileSize"],overlap=recipe["overlap"],
                                     pretrained=True, **{k:v for k,v in recipe.get("advanced",{}).items()
                                                         if k not in ("model","pretrained","tileSize")})
    recipe.update(weightLicence="Apache-2.0", weightSource="https://huggingface.co/timm/" + recipe["backbone"])
    gpu = recipe["device"].startswith("cuda")
    import psutil
    free = torch.cuda.mem_get_info(0)[0] if gpu else psutil.virtual_memory().available
    from patchcore_budget import available_host_bytes, feature_budget
    host_free = available_host_bytes(psutil.virtual_memory().available)
    budget = feature_budget(recipe, free, host_free)
    bank = budget["bankLimit"]
    recipe.update(budget, freeBytesAtFit=free, hostAvailableBytesAtFit=host_free)
    recipe["trainingOptions"].update(inputMode=recipe["inputMode"], **budget)
    recipe["trainingOptions"].setdefault("seed",42)
    path.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
    device = "cuda:0" if recipe["device"].startswith("cuda") else "cpu"
    import numpy as np

    seed = recipe.get("advanced", {}).get("seed", 42)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(allowed_threads(4))
    with torch.no_grad():
        model = fit(recipe["paths"], device, recipe["tileSize"], recipe["overlap"], backbone=backbone, seed=seed,
                    samples_per_tile=recipe["samplesPerView"], bank_size=bank, candidate_limit=recipe["candidateLimit"], mode=recipe["inputMode"])
        batch = torch.zeros(1, 3, recipe["tileSize"], recipe["tileSize"], device=device)
        torch.onnx.export(
            model,
            batch,
            str(path.parent / "patchcore.onnx"),
            opset_version=17,
            dynamo=False,
        )
