"""Isolated LibreYOLO RF-DETR OBB training worker."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import threading

from PIL import Image
import yaml

if __package__:
    from .oriented_geometry import RotatedBox
    from .training_recipes import RFDETR_OBB_WEIGHTS
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from oriented_geometry import RotatedBox
    from training_recipes import RFDETR_OBB_WEIGHTS

if __name__ == "__main__":
    import stay_offline
    stay_offline.install()

WEIGHTS_SHA256 = RFDETR_OBB_WEIGHTS[1]


def prepare(recipe, directory):
    for split in ("train", "val"):
        for kind in ("images", "labels"):
            (directory / kind / split).mkdir(parents=True, exist_ok=True)
    for index, (name, horizontal, split, *_) in enumerate(recipe["rows"]):
        if split not in ("train", "val"):
            continue
        source = Path(name)
        annotations = recipe["orientedLabels"][name]
        if len(annotations) != len(horizontal):
            raise ValueError(f"Missing rotated labels for {source.name}")
        with Image.open(source) as picture:
            width, height = picture.size
        output = directory / "images" / split / f"{index}{source.suffix}"
        if not output.exists():
            os.symlink(source.resolve(), output)
        lines = []
        for ann in annotations:
            corners = RotatedBox.model_validate(ann["rotated"]).corners() / [width, height]
            values = " ".join(f"{v:.8f}" for v in corners.flat)
            lines.append(f"{ann['category_id'] - 1} {values}\n")
        (directory / "labels" / split / f"{index}.txt").write_text("".join(lines), encoding="utf-8")
    data = directory / "dataset.yaml"
    data.write_text(yaml.safe_dump(dict(path=str(directory.resolve()), train="images/train",
                                        val="images/val", names=recipe["classes"])), encoding="utf-8")
    return data


def verify_weights(path):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != WEIGHTS_SHA256:
            raise ValueError("Unexpected initialization checkpoint")


def record(cfg, num_select):
    """What the model says about itself. ``fit`` starts only from the file with this digest (``verify_weights``)."""
    return dict(engine="rfdetr_obb", family="oriented", recipe="rfdetr_nano_obb", task="detection",
                input_size=[384, 384], classes=cfg["classes"], score_floor=.01, confidence=.5,
                pretrained=True, pretrained_source="https://huggingface.co/LibreYOLO/LibreRFDETRn-obb",
                initialWeightsSha256=WEIGHTS_SHA256,
                numSelect=num_select, trainingOptions=cfg["advanced"])


class TrainingProgress:
    def on_train_epoch_end(self, event):
        print("MODU_STEP " + json.dumps([0, 1, event.train_loss, event.epoch - 1]), flush=True)
        print("MODU_EPOCH " + json.dumps(dict(epoch=event.epoch, trainLoss=event.train_loss, metrics={})), flush=True)


def fit(path, work):
    from libreyolo import LibreYOLO

    cfg = json.loads(path.read_text(encoding="utf-8"))
    weights = Path(os.environ["MODU_RFDETR_OBB_WEIGHTS"]).resolve()
    verify_weights(weights)
    data = prepare(cfg, work)
    os.chdir(work)
    model = LibreYOLO(str(weights))
    model.train(data=str(data), epochs=cfg["epochs"], batch_size=cfg["batch"], imgsz=384,
                workers=0, device="cuda:0" if cfg["device"].startswith("cuda") else "cpu",
                callbacks=[TrainingProgress()], output_dir=str(work / "fit"))
    selected = LibreYOLO(str(work / "fit/weights/best.pt"))
    graph = selected.export(format="onnx", imgsz=384)
    shutil.copyfile(graph, path.parent / "detector.onnx")
    meta = record(cfg, int(selected.model.num_select))
    summary = json.loads((work / "fit/summary.json").read_text(encoding="utf-8"))
    meta["trainingOptions"].update(epochsRun=summary["completed_epochs"],
                                   checkpointSelection=dict(metric="mAP50-95", epoch=summary["best_epoch"]))
    if any(a["rotated"].get("direction") is not None for name, _, split, *_ in cfg["rows"]
           if split == "train" for a in cfg["orientedLabels"][name]):
        from oriented_fit import fit_head
        fit_head(path.parent, cfg)
        meta["directionHead"] = True
    (path.parent / "model_meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    if "--owned" in sys.argv:
        def stop_on_owner_exit():
            os.read(0, 1)
            os._exit(1)
        threading.Thread(target=stop_on_owner_exit, daemon=True).start()
    path = Path(sys.argv[1]).resolve()
    with TemporaryDirectory(dir=path.parent) as folder:
        fit(path, Path(folder))
