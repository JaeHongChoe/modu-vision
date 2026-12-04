"""Measure first and repeated freeze on isolated, legacy-layout classification projects."""
import io
import json
import tempfile
import time
from pathlib import Path

from PIL import Image

from backend.api.v2 import model_manifests, routes, store


def measure(size):
    with tempfile.TemporaryDirectory() as folder:
        project = {"project_dir": folder, "task": "classification"}
        store.init_project(project)
        state = {"photos": {}, "jobs": {}}
        for label in ("OK", "NG"):
            (store.photos_dir(project) / label).mkdir()
        for i in range(size):
            image = Image.new("RGB", (96, 64), (i % 256, i // 256, 30))
            out = io.BytesIO()
            image.save(out, format="PNG")
            data = out.getvalue()
            p = dict(label=("OK", "NG")[i % 2], file=f"{i}.png", split="train",
                     sha256=model_manifests.digest_bytes(data))
            store.photo_path(project, p).write_bytes(data)
            state["photos"][str(i)] = p
        # Same generated photos and process. The original admission path verifies the
        # live source and writes its split. No engine job is submitted by this probe.
        baseline = time.perf_counter()
        routes.verify_files(project, state)
        store.write_split_manifest(project, state)
        before = time.perf_counter() - baseline
        cold = time.perf_counter()
        routes.verify_files(project, state)
        start = time.perf_counter()
        digest = model_manifests.freeze(project, state, {})
        first = time.perf_counter()
        source = model_manifests.directory(project, digest) / "photos"
        store.write_split_manifest(project, state, source)
        cold_elapsed = time.perf_counter() - cold
        warm = time.perf_counter()
        routes.verify_files(project, state)
        repeat_start = time.perf_counter()
        assert digest == model_manifests.freeze(project, state, {})
        repeat = time.perf_counter() - repeat_start
        store.write_split_manifest(project, state, source)
        warm_elapsed = time.perf_counter() - warm
        print(json.dumps(dict(count=size, firstSeconds=first-start, repeatSeconds=repeat,
                              baselineSeconds=before, coldPreparationSeconds=cold_elapsed,
                              warmPreparationSeconds=warm_elapsed,
                              originals=len(list((Path(folder)/"v2/originals").glob("*/*"))))), flush=True)


if __name__ == "__main__":
    for count in (5000, 20000, 50000):
        measure(count)
