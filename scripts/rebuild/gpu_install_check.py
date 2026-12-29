"""Verify actual post-run providers and the loaded CUDA libraries, including after upgrade."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import gpu_set as gate
from gpu_exercises import settings


def check(args, name):
    proof = args.results / (name + "-providers.txt")
    proof.write_text("")
    env = {"GPU_LANE_PROVIDERS": str(proof)}
    check = ["-m", "backend.inspection_device", "probe", "--data", str(args.data), "--print-device"]
    started = time.monotonic()
    answer = subprocess.check_output([sys.executable, *check], text=True, cwd=args.install).strip()
    print("PROBE", answer, round(time.monotonic() - started, 2), flush=True)
    if not answer.startswith("cuda:"):
        raise RuntimeError("CUDA probe failed")
    with gate.server(args, log=name, extra=env) as origin:
        api = gate.client(args, origin)
        for family in ("quick", "detection", "anomaly"):
            made = json.loads((args.results / f"train-{family}.json").read_text())
            base = made["base"]
            model = base + "/models/" + made["model"]
            device = api.v2("GET", model + "/acceleration")["inspection"]
            assert device["device"].startswith("cuda:"), device
            start = proof.stat().st_size
            photo = args.photos / "judge/p0141.png"
            run = api.v2("POST", model + "/inspections/upload", files=[
                ("files", (photo.name, photo.read_bytes(), "image/png"))])["id"]
            path = f"{base}/inspections/{run}"
            api.wait(path, ("completed", "needs_review"), every=.25)
            row, = api.v2("GET", path + "/photos")["items"]
            providers = {line.split()[1] for line in proof.read_bytes()[start:].decode().splitlines()
                         if line.split()[0] == str(args.server_pid)}
            print("PROVIDERS", family, providers, row["verdict"], flush=True)
            assert providers == {"CUDAExecutionProvider"} and not row.get("processingError")
        files = {line.split()[-1] for line in Path(f"/proc/{args.server_pid}/maps").read_text().splitlines()
                 if "/libcudnn" in line or "/libcublas" in line}
        assert any("/libcudnn" in p for p in files) and any("/libcublasLt.so.13" in p for p in files)
        libraries = {Path(p).name: [Path(p).stat().st_dev, Path(p).stat().st_ino] for p in files}
        (args.results / (name + "-maps.json")).write_text(json.dumps(libraries, indent=2))
        print("LIBRARIES", sorted(libraries), flush=True)
    if name == "path-control":
        original = json.loads((args.results / "clean-maps.json").read_text())
        assert original == libraries, (original, libraries)


def torch_patch(args):
    # Replay the synthetic patch recipe with the backend interpreter instead of the normal anomaly interpreter.
    made = json.loads((args.results / "train-patch.json").read_text())
    path = next(args.data.rglob(f"{made['model']}/getitune-input.json"))
    recipe = json.loads(path.read_text())
    recipe["advanced"]["epochs"] = 1
    work = args.results / "torch-patch"
    work.mkdir(exist_ok=True)
    config = work / path.name
    config.write_text(json.dumps(recipe))
    env = dict(os.environ, MODU_ANOMALY_WEIGHTS=str(args.data / "weights/resnet18.a1.safetensors"))
    subprocess.run([sys.executable, "-I", "backend/engine/patch_classifier_fit.py", str(config)],
                   cwd=args.install, env=env, check=True)
    meta = json.loads((work / "model_meta.json").read_text())
    assert meta["device"].startswith("cuda:") and (work / "patch.onnx").stat().st_size > 0
    print("PATCH", meta["device"], meta["recipe"])


if __name__ == "__main__":
    if sys.argv[1] == "torch-patch":
        torch_patch(settings())
    else:
        check(settings(), sys.argv[1])
