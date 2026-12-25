"""Keep what is needed to compute one run's fit a second time: the features, the model and its recipe.

The product's training process computes the features in memory and stores none. This extracts them again with the product's
own function, in its order, with its thread count, fits once more from the saved file, and says whether that gives the
same pass line, temperature and weights as the product's model. The photos of both streams follow, for a later second fit.

  $MODU_ANOMALY_PYTHON scripts/research/gate_open/keep.py RECIPE PLAN OUT-FOLDER [LIMIT]
"""
import hashlib
import json
import os
import platform
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "backend/engine"))
import numpy as np  # noqa: E402
import onnx  # noqa: E402
import scipy  # noqa: E402
import sklearn  # noqa: E402
import torch  # noqa: E402
import frozen_classifier_fit as product  # noqa: E402


def refit(x, recipe, folder):
    """The product's own fit() on the saved features, in a folder of its own."""
    folder.mkdir()
    (folder / "recipe.json").write_text(json.dumps(recipe), encoding="utf-8")
    kept, product.extract = product.extract, lambda *_: x
    try:
        product.fit(folder / "recipe.json")
    finally:
        product.extract = kept


def head(folder):
    """The two matrices after the encoder, and the recorded gate and temperature."""
    meta = json.loads((folder / "model_meta.json").read_text(encoding="utf-8"))
    tensors = {t.name: onnx.numpy_helper.to_array(t) for t in onnx.load(folder / "classifier.onnx").graph.initializer}
    return meta["passGate"], meta["trainingOptions"]["temperature"], [v for k, v in sorted(tensors.items()) if k.startswith("1.")]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def report(out, same, recipe):
    files = sorted(p for p in out.iterdir() if p.is_file())
    print(json.dumps(dict(
        files={p.name: dict(sha256=sha(p), bytes=p.stat().st_size) for p in files}, bytes=sum(p.stat().st_size for p in files),
        secondFitFromKeptFeaturesEqualsModel=same, backbone=recipe.get("frozenBackbone"),
        threads=dict(torch=torch.get_num_threads(), **{k: os.environ.get(k) for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS")}),
        versions=dict(python=platform.python_version(), torch=torch.__version__, numpy=np.__version__, scipy=scipy.__version__, sklearn=sklearn.__version__))))


def main():
    args, like = sys.argv[1:], None
    if "--like" in args:   # the kept folder of an earlier run on the same photos
        like = Path(args.pop(args.index("--like") + 1))
        args.remove("--like")
    recipe_path, plan_path, out = (Path(p) for p in args[:3])
    limit = int(args[3]) if len(args) > 3 else None
    recipe, plan = (json.loads(p.read_text(encoding="utf-8")) for p in (recipe_path, plan_path))
    out.mkdir(parents=True)
    for name in ("classifier.onnx", "model_meta.json"):
        shutil.copyfile(recipe_path.parent / name, out / name)
    shutil.copyfile(recipe_path, out / "recipe.json")
    if not recipe.get("frozenBackbone"):   # trained end to end: there are no features to keep
        return report(out, None, recipe)
    if like:
        (gate, t, w), (gate2, t2, w2) = head(out), head(like)
        photos = [sorted(Path(r[0]).name for r in json.loads((d / "recipe.json").read_text(encoding="utf-8"))["rows"] if r[2] == "train") for d in (out, like)]
        if gate == gate2 and t == t2 and photos[0] == photos[1] and all(np.array_equal(a, b) for a, b in zip(w, w2, strict=True)):
            return report(out, f"pass line, temperature and weights equal those kept for {like.name}", recipe)
    torch.set_num_threads(3)   # as frozen_classifier_fit.fit
    torch.manual_seed(recipe.get("advanced", {}).get("seed", 472))
    encoder = product.Features(recipe["frozenBackbone"]).eval()
    rows = sorted((p, recipe["classes"].index(label)) for p, label, split, *_ in recipe["rows"] if split == "train")
    x, y = product.extract(encoder, [p for p, _ in rows], "cpu"), np.array([i for _, i in rows])
    np.savez(out / "features-train.npz", x=x, y=y, sha=np.array([sha(p) for p, _ in rows]))
    refit(np.load(out / "features-train.npz")["x"], recipe, out / "again")
    (gate, t, w), (gate2, t2, w2) = head(out), head(out / "again")
    same = dict(passGate=gate == gate2, temperature=t == t2, weights=bool(w) and all(np.array_equal(a, b) for a, b in zip(w, w2, strict=True)),
                largestWeightDifference=max((float(np.abs(a - b).max()) for a, b in zip(w, w2, strict=True)), default=None))
    shutil.rmtree(out / "again")
    for part in ("field", "unseen"):
        chosen = plan["parts"][part][:limit]
        np.savez(out / f"features-{part}.npz", x=product.extract(encoder, [r[0] for r in chosen], "cpu"),
                 defect=np.array([r[1] == "defect" for r in chosen]), sha=np.array([r[2] for r in chosen]))
    report(out, same, recipe)


if __name__ == "__main__":
    main()
