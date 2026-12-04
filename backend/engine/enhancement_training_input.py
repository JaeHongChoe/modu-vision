"""Materialize derived training inputs without changing the original input manifest."""

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from PIL import Image

from .enhancement_assets import sha256
from .enhancement_runtime import Processor


def materialize(stack, root, recipe, options, cancelled):
    spec = options["enhancement"]
    graph = None
    if options.get("enhancement_graph"):
        graph = root / "enhancement.onnx"
        shutil.copyfile(options["enhancement_graph"], graph)
        if sha256(graph) != spec["graphSha256"]:
            raise ValueError("화질 개선 모델 파일이 학습 시작 시점과 다릅니다.")
    processor = Processor(spec, graph)
    work = Path(stack.enter_context(TemporaryDirectory(dir=root, prefix="enhanced-input-")))
    rows = []
    groups = {}
    for i, row in enumerate(recipe["rows"]):
        if cancelled.is_set():
            return None
        if row[2] == "test":
            continue
        destination = work / f"{i}.png"
        with Image.open(row[0]) as original:
            processor(original).save(destination, compress_level=1)
        rows.append([str(destination), *row[1:]])
        if recipe.get("groups"):
            groups[str(destination)] = recipe["groups"][row[0]]
    # The isolated engine derives its artifact directory from the manifest location.
    manifest = root / "enhanced-fit-input.json"
    stack.callback(manifest.unlink, missing_ok=True)
    manifest.write_text(json.dumps({**recipe, "rows": rows, "enhancement": spec, "groups": groups}, ensure_ascii=False),
                        encoding="utf-8")
    return manifest
