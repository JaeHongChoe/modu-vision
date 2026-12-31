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
    proof.write_text("", encoding="utf-8")
    env = {"GPU_LANE_PROVIDERS": str(proof)}
    check = ["-m", "backend.inspection_device", "probe", "--data", str(args.data), "--print-device"]
    started = time.monotonic()
    answer = subprocess.check_output([sys.executable, *check], text=True, cwd=args.install, encoding="utf-8", errors="replace").strip()
    print("PROBE", answer, round(time.monotonic() - started, 2), flush=True)
    if not answer.startswith("cuda:"):
        raise RuntimeError("CUDA probe failed")
    with gate.server(args, log=name, extra=env) as origin:
        api = gate.client(args, origin)
        for family in ("quick", "detection", "anomaly"):
            made = json.loads((args.results / f"train-{family}.json").read_text(encoding="utf-8"))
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
        files = {line.split()[-1] for line in Path(f"/proc/{args.server_pid}/maps").read_text(encoding="utf-8").splitlines()
                 if "/libcudnn" in line or "/libcublas" in line}
        assert any("/libcudnn" in p for p in files) and any("/libcublasLt.so.13" in p for p in files)
        libraries = {Path(p).name: [Path(p).stat().st_dev, Path(p).stat().st_ino] for p in files}
        (args.results / (name + "-maps.json")).write_text(json.dumps(libraries, indent=2), encoding="utf-8")
        print("LIBRARIES", sorted(libraries), flush=True)
    if name == "path-control":
        original = json.loads((args.results / "clean-maps.json").read_text(encoding="utf-8"))
        assert original == libraries, (original, libraries)


def failed_device(args):
    # nvidia-smi still answers. Ask the installer and server about a nonexistent logical index.
    env = {"MODU_PATCH_ORT_DEVICE": "cuda:999"}
    where = args.install.parent / "bad-device"
    where.mkdir(exist_ok=True)
    result = subprocess.run(["deploy/install-runtime", "gpu"], cwd=args.install,
                            env=dict(os.environ, MV_DATA=str(where), **env),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=True, encoding="utf-8", errors="replace")
    record = json.loads((where / "state/inspection-device.json").read_text(encoding="utf-8"))
    print(result.stdout[-800:])
    assert record["device"] == "cpu" and record["reason"] == "provider_failed"
    assert result.stdout.strip().endswith(record["message"] + "\n" + record["fix"])
    with gate.server(args, log="bad-device", extra=env) as origin:
        api = gate.client(args, origin)
        made = json.loads((args.results / "train-quick.json").read_text(encoding="utf-8"))
        model = made["base"] + "/models/" + made["model"]
        shown = api.v2("GET", model + "/acceleration")["inspection"]
        print("FALLBACK", shown)
        assert shown["device"] == "cpu" and shown["reason"] == "provider_failed" and shown["fix"]


def upgrade(args, action):
    # The upgrade command runs the incoming comparison tool against both installed versions.
    script = Path("backend/upgrade_comparison.py").resolve()
    before = args.results / "upgrade-before.json"
    state = args.data / "state/inspection-device.json"
    original = state.read_bytes() if state.is_file() else None
    hooks = args.results / "threads"
    hooks.mkdir(exist_ok=True)
    (hooks / "sitecustomize.py").write_bytes(Path(__file__).with_name("gpu_threads.py").read_bytes())
    env = dict(os.environ, MV_COMPARE_PHOTOS="10", MV_DATA=str(args.data), MV_DEVICE="cuda",
               MODU_SERVICE_ENV="/dev/null", PYTHONPATH=os.pathsep.join(map(str, [args.install, hooks])))
    owners = sorted(p.name for p in (args.install / ".team-backend/lib").glob("python*/site-packages/nvidia_cudnn*.dist-info"))
    print("OWNERS", owners, flush=True)
    assert len(owners) == (2 if action == "capture" else 1)
    target = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, encoding="utf-8", errors="replace").strip()
    extra = [target] if action == "capture" else []
    answer = subprocess.run([sys.executable, str(script), action, str(args.data), *extra, str(before)],
                            env=env, cwd=args.install)
    assert (state.read_bytes() if state.is_file() else None) == original
    if action == "capture":
        result = json.loads(before.read_text(encoding="utf-8"))
        devices = [result["device"]]
    else:
        latest = max((args.data / "backups/upgrades").glob("*.json"))
        result = json.loads(latest.read_text(encoding="utf-8"))
        devices = [result["deviceBefore"], result["deviceAfter"]]
    print("COMPARISON", devices, len(result["models"]), flush=True)
    assert all(d and d.startswith("cuda:") for d in devices)
    answer.check_returncode()


def torch_patch(args):
    # Replay the synthetic patch recipe with the backend interpreter instead of the normal anomaly interpreter.
    made = json.loads((args.results / "train-patch.json").read_text(encoding="utf-8"))
    path = next(args.data.rglob(f"{made['model']}/getitune-input.json"))
    recipe = json.loads(path.read_text(encoding="utf-8"))
    recipe["advanced"]["epochs"] = 1
    work = args.results / "torch-patch"
    work.mkdir(exist_ok=True)
    config = work / path.name
    config.write_text(json.dumps(recipe), encoding="utf-8")
    env = dict(os.environ, MODU_ANOMALY_WEIGHTS=str(args.data / "weights/resnet18.a1.safetensors"))
    subprocess.run([sys.executable, "-I", "backend/engine/patch_classifier_fit.py", str(config)],
                   cwd=args.install, env=env, check=True)
    meta = json.loads((work / "model_meta.json").read_text(encoding="utf-8"))
    assert meta["device"].startswith("cuda:") and (work / "patch.onnx").stat().st_size > 0
    print("PATCH", meta["device"], meta["recipe"])


if __name__ == "__main__":
    if sys.argv[1] == "failed-device":
        failed_device(settings())
    elif sys.argv[1] in ("capture", "compare"):
        upgrade(settings(), sys.argv[1])
    elif sys.argv[1] == "torch-patch":
        torch_patch(settings())
    else:
        check(settings(), sys.argv[1])
