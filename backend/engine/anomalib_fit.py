"""Offline training and ONNX export in the isolated anomalib interpreter."""

import argparse
from contextlib import chdir
from itertools import batched
import json
import os
from importlib.metadata import version
import threading
from pathlib import Path
import random
import shutil
import sys
from tempfile import TemporaryDirectory

import numpy as np
import torch
from torch import nn
from safetensors.torch import load_file

sys.path.insert(0, str(Path(__file__).resolve().parent))
if __name__ == "__main__":
    import stay_offline
    stay_offline.install()
from anomalib_recipes import RECIPES, verify_weights
from dense_backbones import BACKBONES
from native_threads import allowed_threads
from patchcore_tiles import tiles


def verified_path(filename, checksum):
    path = Path(os.environ["MODU_ANOMALY_WEIGHTS"]).with_name(filename)
    return verify_weights(path, checksum)


def init_model(method, size):
    layers = ["layer1", "layer2", "layer3"]
    shape = (size, size)
    if method.startswith(("dinomaly", "anomalydino")):
        from anomalib.models.image.dinomaly.torch_model import DinomalyModel
        spec = RECIPES["anomalib_" + method]
        path = Path(os.environ["MODU_ANOMALY_WEIGHTS"]).with_name(spec.filename).resolve()
        with TemporaryDirectory() as tmp, chdir(tmp):
            folder = Path("pre_trained")
            folder.mkdir()
            # The upstream loader fetches missing files. Give it a private verified
            # copy so replacement of the operator file cannot reopen that path.
            local_file = folder / spec.filename
            shutil.copyfile(path, local_file)
            verify_weights(local_file, spec.sha256)
            if method.startswith("anomalydino"):
                from anomalib.models.image.dinomaly.components import load
                from dino_neighbours import DinoNeighbours
                model = DinoNeighbours(load(spec.backbone))
            else:
                model = DinomalyModel(encoder_name=spec.backbone)
        return model, None

    _, filename, checksum = BACKBONES["patch_resnet18"]
    state = load_file(str(verified_path(filename, checksum)))
    if method == "padim":
        from anomalib.models.image.padim.torch_model import PadimModel
        model = PadimModel(backbone="resnet18", layers=layers, pre_trained=False, n_features=32)
        extractor = model.feature_extractor.feature_extractor
        loss = None
    elif method == "fastflow":
        from anomalib.models.image.fastflow.torch_model import FastflowModel
        from anomalib.models.image.fastflow.loss import FastflowLoss
        model = FastflowModel(input_size=shape, backbone="resnet18", pre_trained=False)
        extractor = model.feature_extractor
        loss = FastflowLoss()
    elif method == "reverse_distillation":
        from anomalib.models.image.reverse_distillation.torch_model import ReverseDistillationModel
        from anomalib.models.image.reverse_distillation.anomaly_map import AnomalyMapGenerationMode
        from anomalib.models.image.reverse_distillation.loss import ReverseDistillationLoss
        model = ReverseDistillationModel("resnet18", shape, layers, AnomalyMapGenerationMode.ADD, pre_trained=False)
        extractor = model.encoder.feature_extractor
        loss = ReverseDistillationLoss()
    elif method == "stfpm":
        from anomalib.models.components import TimmFeatureExtractor
        from anomalib.models.image.stfpm.torch_model import STFPMModel
        from anomalib.models.image.stfpm.anomaly_map import AnomalyMapGenerator
        from anomalib.models.image.stfpm.loss import STFPMLoss

        class OfflineSTFPM(STFPMModel):
            def __init__(self):
                nn.Module.__init__(self)
                self.tiler = None
                self.backbone = "resnet18"
                self.teacher_model = TimmFeatureExtractor(self.backbone, layers, pre_trained=False)
                self.teacher_model.requires_grad_(False)
                self.student_model = TimmFeatureExtractor(self.backbone, layers, pre_trained=False, requires_grad=True)
                self.anomaly_map_generator = AnomalyMapGenerator()
        model = OfflineSTFPM()
        extractor = model.teacher_model.feature_extractor
        loss = STFPMLoss()
    else:
        raise ValueError(f"Unsupported anomaly method: {method}")
    extractor.load_state_dict({key: state[key] for key in extractor.state_dict()})
    return model, loss


class ScoreMap(nn.Module):
    def __init__(self, model, method):
        super().__init__()
        self.model = model
        self.method = method

    def forward(self, batch):
        if self.method.startswith("anomalydino"):
            return self.model(batch)
        if self.method.startswith("dinomaly"):
            # The ViT requires multiples of the patch size (14).
            x = nn.functional.interpolate(batch, size=(252, 252), mode="bilinear", align_corners=False)
            grid = self.model(x).anomaly_map
            return nn.functional.interpolate(grid, size=batch.shape[-2:], mode="bilinear", align_corners=False)
        grid = self.model(batch).anomaly_map
        # Anomalib FastFlow returns negative normality probabilities.
        return 1 + grid if self.method == "fastflow" else grid


def fit(recipe, method, folder):
    seed = recipe.get("advanced", {}).get("seed", recipe.get("seed", 42))
    rng = random.Random(seed)
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.set_num_threads(allowed_threads(int(os.environ.get("OMP_NUM_THREADS", 2))))
    size = recipe["tileSize"]
    paths = recipe["paths"]
    from anomaly_input import input_policy
    if not paths or method == "padim" and len(paths) < 2:
        raise ValueError("PaDiM에는 학습 양품이 두 장 이상, 다른 방법에는 한 장 이상 필요합니다.")
    recipe.update(input_policy(paths, size, recipe.get("inputMode")))
    model, loss_fn = init_model(method, size)
    device = recipe["device"]
    model = model.to(device).train()
    epochs = recipe.get("epochs", 8)
    if method == "stfpm":
        model.teacher_model.eval()
        opt = torch.optim.SGD(model.student_model.parameters(), lr=.4, momentum=.9, weight_decay=.001)
    elif method.startswith("anomalydino"):
        model.eval()
        model.build_bank(paths, size, recipe, rng)
        epochs = 0
        recipe.update(bankPatches=len(model.bank), encoderSize=448)
    elif method == "padim":
        epochs = 1
    else:
        opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=.001)
    steps = 0
    for epoch in range(epochs):
        sample = rng.sample(paths, min(len(paths), 128))
        for group in batched(sample, 4):
            buffers = []
            for path in group:
                mode = recipe["inputMode"]
                if mode == "combined":
                    mode = rng.choice(("whole", "tile"))
                _, tile = next(tiles(path, size, recipe["overlap"], sample_rng=rng, mode=mode))
                buffers.append(tile)
            batch = torch.from_numpy(np.stack(buffers)).contiguous().to(device)
            if method == "padim":
                with torch.no_grad():
                    model(batch)
                continue
            if method.startswith("dinomaly"):
                batch = nn.functional.interpolate(batch, size=(252, 252), mode="bilinear", align_corners=False)
                loss = model(batch, global_step=steps)
            else:
                loss = loss_fn(*model(batch))
            if not torch.isfinite(loss):
                raise ValueError("Non-finite training loss")
            opt.zero_grad()
            loss.backward()
            opt.step()
            steps += 1
        print("MODU_STEP " + json.dumps([epoch, recipe.get("epochs", 1), 0., epoch]), flush=True)
    if method == "padim":
        model.fit()
    mapped = ScoreMap(model, method).eval()
    sample = torch.zeros((1, 3, size, size), device=device)
    with torch.inference_mode():
        torch.onnx.export(mapped, sample, folder / "patchcore.onnx", opset_version=17, dynamo=False)
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = allowed_threads(int(os.environ.get("OMP_NUM_THREADS", 2)))
    session = ort.InferenceSession(str(folder / "patchcore.onnx"), options, providers=["CPUExecutionProvider"])
    # Compare graph implementations on the same CPU precision. CUDA convolution
    # may use TF32 and introduce device arithmetic differences on real inputs.
    mapped.cpu()
    _, tile = next(tiles(paths[0], size, recipe["overlap"], mode=recipe["inputMode"]))
    for probe in (sample.cpu(), torch.from_numpy(tile[None]).contiguous()):
        with torch.inference_mode():
            ref = mapped(probe).cpu().numpy()
        observed = session.run(None, {session.get_inputs()[0].name: probe.cpu().numpy()})[0]
        if observed.shape != (1, 1, size, size) or not np.isfinite(observed).all():
            raise ValueError("Invalid native anomaly map after ONNX export")
        np.testing.assert_allclose(observed, ref, atol=.001, rtol=.001, equal_nan=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("recipe", type=Path)
    parser.add_argument("--owned", action="store_true")
    parser.add_argument("method", nargs="?", choices=[spec.method for spec in RECIPES.values()])
    args = parser.parse_args()
    if args.owned:
        def stop_on_owner_exit():
            os.read(0, 1)
            os._exit(1)
        threading.Thread(target=stop_on_owner_exit, daemon=True).start()
    recipe = json.loads(args.recipe.read_text(encoding="utf-8"))
    choice = RECIPES["anomalib_" + (args.method or recipe["anomalyMethod"])]
    fit(recipe, choice.method, args.recipe.parent)
    recipe.update(anomalibVersion=version("anomalib"), weightsSha256=choice.sha256,
                  trainingOptions=dict(model="anomalib_" + choice.method, pretrained=True,
                                       inputMode=recipe["inputMode"], inputSize=recipe["tileSize"], epochs=recipe["epochs"],
                                       seed=recipe.get("advanced", {}).get("seed", 42)))
    if choice.method.startswith(("dinomaly", "anomalydino")):
        recipe.update(weightFile=choice.filename, weightSource=choice.weight_source, weightLicence="Apache-2.0",
                      encoderSize=recipe.get("encoderSize", 252))
        recipe["trainingOptions"].update(backbone=choice.backbone, encoderSize=recipe["encoderSize"])
        if "bankPatches" in recipe:
            recipe["trainingOptions"].update(bankPatches=recipe["bankPatches"], epochs=0)
    args.recipe.write_text(json.dumps(recipe, ensure_ascii=False), encoding="utf-8")
