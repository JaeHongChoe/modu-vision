"""Compare the installed inspection functions on a fixed faint-scratch set."""
import argparse
import gc
import hashlib
import io
import json
import os
from pathlib import Path
import random
import statistics
import subprocess
import sys
import time
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
SMALL = "quick,classifier,patch,detection,segmentation,oriented,rfdetr,anomaly"
# Bounds, both sets of models behind them, the control with TF32 and the versions they hold for.
BOUNDS = json.loads((HERE / "numeric_bounds.json").read_text(encoding="utf-8"))


def folder(name):
    return Path(os.environ[name]).resolve()


def numeric():
    path = folder("GPU_SET_RESULTS") / "numeric"
    path.mkdir(parents=True, exist_ok=True)
    return path


def load(name):
    return json.loads((numeric() / f"{name}.json").read_text(encoding="utf-8"))


def save(name, value):
    (numeric() / f"{name}.json").write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def versions():
    """What computes on the inspection GPU, asked from the libraries this process loaded: two packages of the
    installation write the same libcudnn.so.9, so the list of packages does not say which one is used. torch brings
    a CUDA runtime of its own into the process; only the one ONNX Runtime was built for counts."""
    import ctypes
    import onnxruntime
    from onnxruntime.capi.build_and_package_info import cuda_version
    install, found = folder("GPU_SET_INSTALL"), {}
    loaded = {line.split()[-1] for line in open("/proc/self/maps", encoding="utf-8", errors="replace") if ".so" in line}
    for path in sorted(loaded):
        if Path(path).name.startswith(f"libcudart.so.{cuda_version.split('.')[0]}"):
            number = ctypes.c_int()
            ctypes.CDLL(path).cudaRuntimeGetVersion(ctypes.byref(number))
            found.setdefault("cuda", []).append(f"{number.value // 1000}.{number.value // 10 % 100}")
        elif Path(path).name == "libcudnn.so.9":
            library = ctypes.CDLL(path)
            library.cudnnGetVersion.restype = ctypes.c_size_t
            number = library.cudnnGetVersion()
            found.setdefault("cudnn", []).append(f"{number // 10000}.{number // 100 % 100}.{number % 100}")
    index = os.environ.get("NUMERIC_GPU", "cuda:1").partition(":")[2]
    card = subprocess.run(["nvidia-smi", "-i", index, "--query-gpu=name,driver_version", "--format=csv,noheader"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip().split(", ")
    torch = [p.name.split("-")[1].removesuffix(".dist") for p in install.glob(".team-engine/lib/python*/site-packages/torch-*.dist-info")]
    return dict(gpu=card[0], driver=card[-1], cuda=" ".join(found.get("cuda", [])), cudnn=" ".join(found.get("cudnn", [])),
                onnxruntime=onnxruntime.__version__, torch=" ".join(torch))


def installed_versions():
    """The same for a stored result: loads the libraries as the product does, computes nothing."""
    sys.path.insert(0, str(folder("GPU_SET_INSTALL")))
    from backend.inspection_device import preload
    preload()
    return versions()


# ------------------------------------------------------------------ photos

def one_photo(index):
    import cv2
    sys.path.insert(0, str(HERE))
    import gpu_set
    contrast = 0 if index % 5 == 0 else round(random.Random(index).uniform(.5, 14), 2)
    image, truth = gpu_set.photo(10000 + index, contrast)
    name = f"h{index:04d}.png"
    cv2.imwrite(str(folder("NUMERIC_PHOTOS") / "judge" / name), image)
    return dict(name=name, contrast=contrast, truth=truth)


def photos(args):
    from concurrent.futures import ProcessPoolExecutor
    out = folder("NUMERIC_PHOTOS")
    (out / "judge").mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(one_photo, range(3000), chunksize=50))
    (out / "truth.json").write_text(json.dumps(rows, default=float), encoding="utf-8")
    print(len(rows), "photos,", sum(bool(r["truth"]) for r in rows), "with a defect")
    return 0


def truths():
    return {r["name"]: r for r in json.loads((folder("NUMERIC_PHOTOS") / "truth.json").read_text(encoding="utf-8"))}


# ------------------------------------------------------------------ the product's judging function

OPTIONS = {}  # provider options of this process; empty: exactly what the installation asks for


class Product:
    def __init__(self, device):
        os.environ["MODU_PATCH_ORT_DEVICE"] = "cpu" if device == "cpu" else os.environ.get("NUMERIC_GPU", "cuda:1")
        os.environ["MODU_PATCH_ORT_SHARED"] = "1"
        install = folder("GPU_SET_INSTALL")
        os.chdir(install)
        sys.path.insert(0, str(install))
        import onnxruntime as ort
        opened = ort.InferenceSession

        def session(source, options=None, providers=None, **kw):
            if options is None:  # as many threads as this process may use; more would only wait for each other
                options = ort.SessionOptions()
            options.intra_op_num_threads = min(4, len(os.sched_getaffinity(0)))
            providers = [(p[0], {**p[1], **OPTIONS}) if isinstance(p, tuple) and p[0].startswith("CUDA") else p
                         for p in providers or []]
            return opened(source, options, providers=providers, **kw)

        ort.InferenceSession = session
        from backend.api.v2 import model_timing, routes, store
        self.timing, self.routes, self.store = model_timing, routes, store
        # As in the original lane, receipt lookup belongs to the folder run, not every isolated inference.
        routes._model = lambda *a, **k: {}
        self.request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()), state=SimpleNamespace())

    def model(self, family):
        made = json.loads((folder("GPU_SET_RESULTS") / f"train-{family}{os.environ.get('TRAIN_SUFFIX', '')}.json").read_text(encoding="utf-8"))
        root = next(folder("GPU_SET_DATA").rglob(f"projects/*/models/{made['model']}"))
        return Model(self, json.loads((root.parent.parent / "project.json").read_text(encoding="utf-8")), root)


class Tap:
    """Passes everything to the session; keeps the last answer and the time inside the network."""

    def __init__(self, session):
        self.session, self.last, self.seconds = session, None, 0.

    def run(self, *args, **kw):
        begin = time.perf_counter()
        self.last = self.session.run(*args, **kw)
        self.seconds += time.perf_counter() - begin
        return self.last

    def __getattr__(self, name):
        return getattr(self.session, name)


class Model:
    """One model with a session of its own."""

    def __init__(self, product, project, root):
        self.product, self.project, self.root = product, project, root
        self.state = product.store.read_state(project)
        begin = time.perf_counter()
        self.runtime, self.tap = product.timing._runtime(project, root.name), None
        if project["task"] == "anomaly":
            from backend.engine import patchcore_runtime
            if not hasattr(patchcore_runtime, "_opened"):
                patchcore_runtime._opened = patchcore_runtime.session
            self.tap = Tap(patchcore_runtime._opened(root))
            patchcore_runtime.session = lambda *a, **k: self.tap
        elif hasattr(self.runtime, "session"):
            self.tap = Tap(self.runtime.session)
            self.runtime.session = self.tap
        self.open_seconds = time.perf_counter() - begin

    def judge(self, name, blob):
        p = self.product
        return p.routes._predict(p.request, self.project, self.root.name, blob, name, policy_state=self.state,
                                 runtime=self.runtime)

    def row(self, name, blob):
        """The verdict and the score before any rounding, beside the pass line (``line``) and the reject line."""
        r, task = self.judge(name, blob), self.project["task"]
        row = dict(verdict=r.get("verdict"), good=r.get("heldModelGood"), prediction=r.get("prediction"),
                   reason=r.get("reason"), error=r.get("processingError"))
        if task == "anomaly":
            row.update(s=r["score"], line=r.get("passThreshold"), fail=r.get("failThreshold"))
        elif type(self.runtime).__name__ == "Runtime":
            row.update(s=r["score"], line=r["threshold"])
        elif task == "classification":
            logits = np.asarray(self.tap.last[0][0], np.float64)
            normal = [str(c) for c in self.runtime.metadata["classes"]].index("양품")
            row.update(s=float(logits[1 - normal] - logits[normal]))  # margin of the defect class
            cutoff = (self.runtime.metadata.get("passGate") or {}).get("cutoff")
            if cutoff:  # the cutoff is compared with a probability of four decimals: the margin where that passes
                floor = min(cutoff, 1.) - .00005
                row.update(line=float(np.log((1 - floor) / floor)))
        elif task == "segmentation":
            row.update(s=float(np.asarray(self.tap.last[0][0])[1:].max()), line=.5)
        else:
            from PIL import Image
            boxes = self.runtime.predict(Image.open(io.BytesIO(blob)).convert("RGB"), minimum_score=.01)
            row.update(s=max((b["confidence"] for b in boxes), default=0.), line=min(r["threshold"], max(.3, r["threshold"] - .2)), fail=r["threshold"])
        return row


def passing(row_score, line):
    return row_score < line


def score(args):
    product = Product(args.device)
    from backend.engine import inspection_session
    source = Path(args.photos).resolve() if args.photos else folder("NUMERIC_PHOTOS") / "judge"
    files = sorted(p for p in source.iterdir() if p.suffix == ".png")
    chosen = load(args.names) if args.names else {}
    answer = dict(settings=dict(device=args.device, **OPTIONS), families={})
    for family in args.families.split(","):
        begin, model, rows = time.time(), product.model(family), {}
        some = [f for f in files if not args.names or f.name in set(chosen.get(family, ()))]
        if args.sample:
            some = some[:args.sample]
        if args.part:
            first, parts = map(int, args.part.split("/"))
            some = some[first::parts]
        for f in some[::-1] if args.order == "reverse" else some:
            if args.device == "tensorrt":
                with inspection_session.forced("tensorrt") as ledger:
                    rows[f.name] = model.row(f.name, f.read_bytes())
                if not any(key[0] == "run" and key[-1] == "tensorrt" for key in ledger):
                    raise RuntimeError(f"TensorRT was not used on {family} {f.name}")
            else:
                rows[f.name] = model.row(f.name, f.read_bytes())
            if rows[f.name]["error"] or not np.isfinite(rows[f.name]["s"]):
                raise ValueError(f"invalid score {family} {f.name}")
        providers = model.tap.get_providers() if model.tap else None
        if args.device == "gpu" and (not providers or providers[0] != "CUDAExecutionProvider"):
            raise SystemExit(f"{family} did not run on the GPU: {providers}")
        if args.device == "tensorrt":
            providers = ["TensorrtExecutionProvider (forced ledger)"]
        answer["families"][family] = rows
        print("SCORED", args.out, family, len(rows), f"{time.time() - begin:.0f} s", providers, flush=True)
        if args.device == "gpu":
            answer["settings"]["versions"] = versions()
        del model
        gc.collect()
    save(args.out, answer)
    return 0


def join(args):
    parts = [load(f"{args.out}-{i}") for i in range(int(args.part))]
    families = {f: dict(sorted(row for p in parts for row in p["families"][f].items())) for f in parts[0]["families"]}
    save(args.out, dict(parts[0], families=families))
    return 0


# ------------------------------------------------------------------ what the scores say

def lines(rows):
    return next((r["line"] for r in rows.values() if r.get("line") is not None), None)


def compare(args):
    known, a, b, changed, above, applies = truths(), load(args.a), load(args.b), 0, 0, True
    settings = {k: v for k, v in a["settings"].items() if k != "versions"}
    print("COMPARED", args.a, settings, "with", args.b, b["settings"])
    if args.bounds:
        now, source = a["settings"].get("versions"), "of the run"
        if not now:
            now, source = installed_versions(), "of the installation now; the stored result names none"
        applies = now == BOUNDS["versions"]
        print("  versions", source, json.dumps(now))
        if not applies:
            print("  THE BOUNDS DO NOT APPLY: they were measured with", json.dumps(BOUNDS["versions"]),
                  "- only a changed verdict or side fails")
    if set(a["families"]) != set(b["families"]) or not a["families"]:
        raise ValueError("missing family")
    for family in a["families"]:
        x, y = a["families"][family], b["families"].get(family, {})
        names = sorted(set(x) & set(y))
        if set(x) != set(known) or set(y) != set(known) or len(names) < 3000:
            raise ValueError(f"incomplete comparison for {family}")
        d, line = np.array([abs(x[n]["s"] - y[n]["s"]) for n in names]), lines(x)
        close = sorted(abs(x[n]["s"] - line) for n in names) if line is not None else []
        print("LINE", family, line, "nearest distance", min(close, default=None), "within .01", sum(v <= .01 for v in close))
        side = [n for n in names if line is not None and passing(x[n]["s"], line) != passing(y[n]["s"], line)]
        verdict = [n for n in names if any(x[n][k] != y[n][k] for k in ("verdict", "good", "prediction", "reason"))]
        changed += len(set(side) | set(verdict))
        print(f"  {family}: {len(names)} photos, largest {d.max():.3g} at {names[int(d.argmax())]}, 99.9 % {np.quantile(d, .999):.3g}, "
              f"median {np.median(d):.3g}, bit-identical {int((d == 0).sum())}, change side {len(side)}, change verdict {len(verdict)}")
        for n in sorted(set(side) | set(verdict)):
            what = "defect" if known.get(n, {}).get("truth") else "good" if n in known else "?"
            print("     ", n, what, "contrast", known.get(n, {}).get("contrast"), "line", line, args.a, x[n]["s"], x[n]["verdict"],
                  args.b, y[n]["s"], y[n]["verdict"], "side" if n in side else "verdict")
        if args.bounds:
            limit = BOUNDS["families"][family]
            value = float(d.max() if limit["statistic"] == "largest" else np.median(d))
            above += applies and value > limit["bound"]
            print(f"      {limit['statistic']} {value:.3g}, bound {limit['bound']:.2g}:",
                  "does not apply" if not applies else "ABOVE" if value > limit["bound"] else "kept")
    if args.bounds or a["settings"]["device"] == "tensorrt":
        print(f"NOT THE SAME: {changed} photos change verdict or side" if changed else "GPU AND CPU GIVE THE SAME VERDICTS")
        if above:
            print(f"STOP: {above} families are above their bound. The computing path has changed: explain it before the gate goes on.")
    return 1 if changed or above else 0



if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = dict(photos=photos, score=score, join=join, compare=compare)
    parser.add_argument("command", choices=commands)
    parser.add_argument("--device", choices=("gpu", "cpu", "tensorrt"), default="gpu")
    parser.add_argument("--families", default=SMALL)
    parser.add_argument("--sample", type=int)
    parser.add_argument("--bounds", action="store_true")
    for name in ("out", "names", "photos", "part", "a", "b", "order"):
        parser.add_argument("--" + name, default="")
    args = parser.parse_args()
    raise SystemExit(commands[args.command](args))
