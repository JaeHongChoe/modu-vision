"""Internal-only CUDA benchmark. Deduplicate bytes before selecting held-out photos."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import threading
from PIL import Image, ImageDraw
from backend.engine.getitune_adapter import train


def main(root, tile=None, overlap=None, epochs=8):
    root.mkdir()
    dataset = root / "source"
    dataset.mkdir()
    seen = {}
    folder = Path(os.environ["MV_DATA"]) / "datasets/private-a/labelme"
    for sidecar in sorted(folder.rglob("*.json")):
        data = json.loads(sidecar.read_text(encoding="utf-8-sig"))
        if "shapes" not in data:
            continue
        image = sidecar.with_suffix(Path(data["imagePath"]).suffix)
        if image.is_file():
            seen.setdefault(
                hashlib.sha256(image.read_bytes()).hexdigest(), (image, data)
            )
    rows = []
    classes = ["background", "Bow", "Crack"]
    for i, (digest, (image, data)) in enumerate(sorted(seen.items())):
        mask = Image.new("L", (data["imageWidth"], data["imageHeight"]))
        draw = ImageDraw.Draw(mask)
        for shape in data["shapes"]:
            draw.polygon(
                [tuple(p) for p in shape["points"]], classes.index(shape["label"])
            )
        dest = dataset / (digest + ".png")
        mask.save(dest)
        split = "test" if i % 10 == 0 else "val" if i % 10 == 1 else "train"
        rows.append([str(image), str(dest), split, digest, image.name])
    (dataset / "samples.json").write_text(
        json.dumps(dict(rows=rows, classes=classes)), encoding="utf-8"
    )

    class Callbacks:
        def on_training_start(self, *args):
            print(args, flush=True)

        def on_step_end(self, *args):
            pass

    print(
        train(
            dict(
                output_dir=str(root),
                task="segmentation",
                dataset_path=str(dataset),
                device="cuda:0",
                preset="fast",
                config_overrides=dict(epochs=epochs, batch_size=4, advanced=(
                    dict(tileSize=tile, tileOverlap=overlap) if tile else {})),
            ),
            Callbacks(),
            threading.Event(),
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--tile", type=int)
    parser.add_argument("--overlap", type=int, default=128)
    parser.add_argument("--epochs", type=int, default=8)
    args = parser.parse_args()
    main(args.root, args.tile, args.overlap, args.epochs)
