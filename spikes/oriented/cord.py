"""External zero-shot whole-receipt check with the CORD v2 publisher's word quadrilaterals."""
import io
import json
from pathlib import Path
import sys

import pyarrow.parquet as parquet
from PIL import Image

from backend.engine.oriented_geometry import minimum_box


def prepare(source, out):
    rows, annotations = [], {}
    for batch in parquet.ParquetFile(source).iter_batches(batch_size=1):
        sample = batch.to_pylist()[0]
        truth = json.loads(sample["ground_truth"])
        name = str(out/f"receipt-{len(rows):03}.png")
        with Image.open(io.BytesIO(sample["image"]["bytes"])) as im:
            im.convert("RGB").save(name)
        boxes = []
        for line in truth["valid_line"]:
            for word in line["words"]:
                quad = word["quad"]
                points = [(quad[f"x{i}"],quad[f"y{i}"]) for i in (1,2,3,4)]
                try:
                    r = minimum_box(points)
                except ValueError:
                    continue
                boxes.append(dict(category_id=1,rotated=r.model_dump()))
        annotations[name] = boxes
        rows.append([name,[],"test",len(rows),name])
        if len(rows)==32:
            break
    (out/"getitune-input.json").write_text(json.dumps(dict(rows=rows,orientedLabels=annotations,
                                                           classes=["word"])),encoding="utf-8")


if __name__=="__main__":
    prepare(*map(Path,sys.argv[1:]))
