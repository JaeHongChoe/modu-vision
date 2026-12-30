"""Materialize reproducible line crops with separate seed ranges for training and evaluation."""

import json
import sys
from pathlib import Path
from scripts.rebuild.ocr_benchmark import sample

root = Path(sys.argv[1])
root.mkdir(exist_ok=True)
rows = []
for split, start, amount in [("train", 2000, 256), ("test", 10000, 192)]:
    for i in range(start, start + amount):
        text, data = sample(i)
        path = root / f"{i}.png"
        path.write_bytes(data)
        rows.append(
            dict(
                path=str(path),
                style=["print", "contrast", "dot", "engraved"][i % 4],
                text=text,
                split=split,
                policyVersion=3,  # A reader made now. No rule: the texts are free.
            )
        )
(root / "samples.json").write_text(json.dumps(rows), encoding="utf-8")
