"""Measure model and complete private worker round trips on one registered-size photo."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from statistics import median
from PIL import Image, ImageOps


def run(path, repeats):
    from backend.engine.smartlabel.model import Segmenter

    if os.getenv("MODU_SMARTLABEL_DEVICE") == "cuda":
        import onnxruntime

        onnxruntime.preload_dlls(directory="")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source)
    model = Segmenter(
        os.environ["MODU_SMARTLABEL_MODELS"],
        os.getenv("MODU_SMARTLABEL_DEVICE") == "cuda",
    )
    center = [image.width // 2, image.height // 2]
    embed_times = []
    click_times = []
    for i in range(repeats):
        t = time.perf_counter()
        feature = model.embedding((digest, i), image)
        embed_times.append(1000 * (time.perf_counter() - t))
        t = time.perf_counter()
        model.predict(feature, image.size, [center], [1])
        click_times.append(1000 * (time.perf_counter() - t))
    del model
    req = dict(
        path=str(path), digest=digest, size=image.size, coords=[center], labels=[1]
    )
    with subprocess.Popen(
        [sys.executable, "-u", "-m", "backend.engine.smartlabel.worker"],
        text=True,
        encoding="utf-8",
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as proc:

        def send(data):
            proc.stdin.write(json.dumps(data) + "\n")
            proc.stdin.flush()
            response = json.loads(proc.stdout.readline())
            if "error" in response:
                raise ValueError(response["error"])

        try:
            send(dict(req, embed=True))
            times = []
            for i in range(repeats):
                t = time.perf_counter()
                send(req)
                times.append(1000 * (time.perf_counter() - t))
        finally:
            proc.stdin.close()
    return dict(
        size=image.size,
        repeats=repeats,
        embedMs=median(embed_times),
        clickMs=median(click_times),
        workerRoundtripMs=median(times),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("image", type=Path)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    print(json.dumps(run(args.image, args.repeats)))
