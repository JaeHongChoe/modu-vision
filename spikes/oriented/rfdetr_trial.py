"""Fine-tune LibreRFDETRn-obb on an existing oriented detection split."""
import argparse
import json
from pathlib import Path

from backend.engine.rfdetr_fit import prepare, verify_weights


def main():
    from libreyolo import LibreYOLO
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("recipe", "directory", "weights"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--epochs", type=int, default=8)
    args = parser.parse_args()
    verify_weights(args.weights)
    data = prepare(json.loads(args.recipe.read_text(encoding="utf-8")), args.directory)
    model = LibreYOLO(str(args.weights))
    model.train(data=str(data), epochs=args.epochs, batch_size=4, imgsz=384, workers=0,
                device="cuda:0", output_dir=str(args.directory / "fit"))


if __name__ == "__main__":
    main()
