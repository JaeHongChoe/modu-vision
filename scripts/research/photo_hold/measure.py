"""Can one photo say that it is unlike the photos a model was evaluated on? (docs/rebuild/photo-hold-design-2026-12-22.md)

For every product of a specification: some good photos are the stored reference and fix the scoring function, others
(the calibration photos, the place of a model's own evaluation photos) set the threshold and nothing else, and the rest
are in-range photos neither ever saw.
Unfamiliar photos are the good photos of every other product and altered copies of the product's own good photos.

Candidates, all "distance to the nearest reference photos, divided by what the reference photos show among themselves":

  stats    the drift watch's brightness, contrast and sharpness, for one photo
  layout   ``stats`` and a coarse picture: 8x8 mean colours and 8x8 cells of edge directions of a 128-pixel copy.
           No weights, the same for every model type. The product's own code (backend/api/v2/photo_check.py)
  resnet   whole-photo features of the frozen ResNet18 behind the product's fast classifier, before its last layer
  both     the larger of ``layout`` and ``resnet``

The threshold is the calibration score that at most ``--share`` of new in-range photos is expected to exceed
(the k-th largest of m, k = floor(share * (m + 1)), at least the largest). No number comes from a user.

To see what the hold would really stop, a good/defect classifier (the product's balanced logistic head on the same
frozen features) is trained for products with enough defects, and unfamiliar photos it would pass by itself are counted
with and without the check, next to the group watch as shipped (drift_watch.assess on a stream).

    python scripts/research/photo_hold/measure.py extract --spec SPEC.json --cache DIR
    python scripts/research/photo_hold/measure.py report  --spec SPEC.json --cache DIR --out RESULT.json
    python scripts/research/photo_hold/measure.py near    --spec SPEC.json --cache DIR
    python scripts/research/photo_hold/measure.py time    --spec SPEC.json

SPEC.json (never commit one with private paths):
    [{"label": "public-1", "family": "public", "good": ["/dir/*.JPG"], "defect": ["/dir2/*.JPG"], "limit": 700}, ...]
    "family" marks near products (other views, other variants); "group", optional, only joins rows of the report.

Only labels and counts are printed or written. The cache holds features of the photos: delete it afterwards. Processor
only, four threads. ``resnet`` needs the approved weights file of the fast classifier (MODU_ANOMALY_WEIGHTS).
"""
import argparse
import glob
import io
import json
import multiprocessing
import os
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[variable] = "1" if sys.argv[1:2] in (["report"], ["near"]) else "4"      # the report has four processes
os.environ["CUDA_VISIBLE_DEVICES"] = ""

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "backend" / "engine")]
from backend.api.v2.photo_check import (  # noqa: E402
    CHANGES, MIN_THRESHOLD, SELF_TEST_LIMIT, blur, cover, deviation, gain, layout, load, location, look, move, nearest,
    rank, scales, stats, unit)

cv2.setNumThreads(4)

PROBES = 60         # good photos per product that get altered copies; they are never reference or calibration
REFERENCE, CALIBRATION = 200, 100
METHODS = ("stats", "layout", "resnet", "both")


# ---------------------------------------------------------------- photos

def _rotate(pixels, degrees):
    h, w = pixels.shape[:2]
    return move(pixels, cv2.getRotationMatrix2D((w / 2, h / 2), degrees, 1))


ALTERATIONS = {
    "blur-mild": lambda p: blur(p, .005),
    "blur-strong": CHANGES["blur-strong"],
    "dark-mild": lambda p: gain(p, .8),
    "dark-strong": CHANGES["dark-strong"],
    "bright-strong": lambda p: gain(p, 1.5),
    "side-light": lambda p: gain(p, np.linspace(.6, 1.3, p.shape[1], dtype=np.float32)[None, :, None]),
    "shift-mild": lambda p: move(p, [[1, 0, .07 * p.shape[1]], [0, 1, 0]]),
    "shift-strong": CHANGES["shift-strong"],
    "rotate-15": lambda p: _rotate(p, 15),
    "rotate-90": lambda p: cv2.resize(np.ascontiguousarray(np.rot90(p)), p.shape[1::-1]),
    "cover-5%": lambda p: cover(p, .05),
    "cover-20%": CHANGES["cover-20%"],
}
# Two part numbers that are hard to tell apart: the left-hand version of a part, and the same part 5% smaller.
VARIANTS = {
    "mirrored": lambda p: np.ascontiguousarray(p[:, ::-1]),
    "5% smaller": lambda p: move(p, cv2.getRotationMatrix2D((p.shape[1] / 2, p.shape[0] / 2), 0, .95)),
}


# ---------------------------------------------------------------- descriptors

class Encoder:
    """The product's frozen ResNet18 features (frozen_features.Features), in batches."""
    def __init__(self):
        import torch
        from frozen_features import Features
        torch.set_num_threads(4)
        self.torch, self.model = torch, Features("resnet18").eval()

    def __call__(self, images):
        from frozen_features import MEAN, STD
        out = []
        for start in range(0, len(images), 16):
            batch = [((np.asarray(i.resize((256, 256), Image.Resampling.BILINEAR), dtype=np.float32) / 255
                       - np.float32(MEAN)) / np.float32(STD)).transpose(2, 0, 1) for i in images[start:start + 16]]
            with self.torch.inference_mode():
                out.append(self.model(self.torch.from_numpy(np.stack(batch))).numpy())
        return np.concatenate(out).astype(np.float32)


def check_stats(path):
    """The copied statistics are the product's own (same function on the same pixels)."""
    from backend.api.v2.drift import image_stats
    pixels, _ = load(path)
    data = io.BytesIO()
    Image.fromarray(pixels).save(data, "PNG")
    data.seek(0)
    ours, theirs = stats(Image.fromarray(pixels)), image_stats(data)
    assert np.allclose(ours, [theirs[k] for k in ("brightness", "contrast", "sharpness")]), (ours, theirs)


# ---------------------------------------------------------------- extract

def files(patterns):
    return sorted({p for pattern in patterns for p in glob.glob(pattern, recursive=True)})


def describe(pixels):
    image = Image.fromarray(pixels)
    return image, stats(image), *layout(image)


def described(path, changes, probe, good):
    """Everything about one photo but its ResNet features; None when it cannot be read."""
    try:
        pixels, size = load(path)
    except OSError:
        return None
    variants = [(None, pixels)] + [(name, change(pixels)) for name, change in changes.items() if probe]
    own = [(name, *describe(change(pixels))[1:]) for name, change in CHANGES.items()] if good else []
    return size, [(name, *describe(variant)) for name, variant in variants], own


def extract(products, cache, near=False, all_resnet=False, seed=20261222):
    changes = {**(CHANGES if near else ALTERATIONS), **VARIANTS}
    encoder, cache = Encoder(), Path(cache)
    cache.mkdir(parents=True, exist_ok=True)
    cv2.setNumThreads(1)                           # the photos themselves are the parallel work
    for product in products:
        target = cache / (product["label"] + ".npz")
        if target.exists():
            continue
        good, defect = files(product["good"]), files(product.get("defect", []))
        limit = product.get("limit", 700)
        if len(good) > limit:                      # an even subsample keeps the order of the photos
            good = [good[int(i * len(good) / limit)] for i in range(limit)]
        check_stats(good[0])
        probes = set(random.Random(seed).sample(range(len(good)), min(PROBES, len(good) // 4)))
        rows = [(p, "good", i) for i, p in enumerate(good)] + [(p, "defect", i) for i, p in enumerate(defect[:200])]
        out = dict(kind=[], index=[], pixels=[], stats=[], colour=[], edges=[], resnet=[])
        own = dict(index=[], change=[], stats=[], colour=[], edges=[])       # the four changes of every good photo
        started, lost, pending, encoded = time.monotonic(), 0, [], []
        with ThreadPoolExecutor(3) as pool:
            # In the order of ``rows``, and no further ahead of the encoder than one batch of them.
            for start in range(0, len(rows), 32):
                chunk = rows[start:start + 32]
                found = pool.map(lambda row: described(row[0], changes, row[1] == "good" and row[2] in probes,
                                                       row[1] == "good"), chunk)
                for (_, kind, index), one in zip(chunk, found):
                    if one is None:
                        lost += 1
                        continue
                    size, variants, changed = one
                    for name, image, *values in variants:
                        if all_resnet or name is None or name in VARIANTS:
                            pending.append(image)
                            encoded.append(len(out["kind"]))
                        for key, value in zip(("kind", "index", "pixels", "stats", "colour", "edges"),
                                              (name or kind, index, size, *values)):
                            out[key].append(value)
                    for values in changed:
                        for key, value in zip(own, (index, *values)):
                            own[key].append(value)
                if pending:
                    out["resnet"].append(encoder(pending))
                    pending = []
        features = np.concatenate(out["resnet"])
        out["resnet"] = np.full((len(out["kind"]), features.shape[1]), np.nan, dtype=np.float32)
        out["resnet"][encoded] = features
        partial = target.with_suffix(".part.npz")           # a run that is cut off leaves no half file behind
        np.savez(partial, probes=sorted(probes), **{k: np.asarray(v) for k, v in out.items()},
                 **{"own_" + k: np.asarray(v) for k, v in own.items()})
        partial.replace(target)
        print(f"{product['label']}: {len(rows) - lost} photos, {lost} unreadable, {len(out['kind'])} descriptors, "
              f"{time.monotonic() - started:.0f} s", flush=True)


# ---------------------------------------------------------------- the check of one photo

def nearest_wide(reference, squares, x, k=3):
    """``nearest`` for the 7168 ResNet values, in single precision: ten times faster, the same photos within 1e-4."""
    squared = np.einsum("ij,ij->i", x, x)[:, None] + squares[None] - 2 * (x @ reference.T)
    return np.sqrt(np.maximum(np.partition(squared, k - 1, axis=1)[:, :k], 0)).mean(1)


class Check:
    """Stored: the reference descriptors, one scale per part, all from the reference, and one threshold per method."""
    def __init__(self, reference, calibration, share=.01):
        assert share == .01            # the product's rank
        self.reference = {k: reference[k].astype("<f2") for k in ("colour", "edges")}
        self.centre, self.spread = location(reference["stats"])
        self.mean, self.sd = reference["resnet"].mean(0), reference["resnet"].std(0) + 1e-3
        self.reference["resnet"] = np.float32((reference["resnet"] - self.mean) / self.sd)
        self.squares = np.einsum("ij,ij->i", self.reference["resnet"], self.reference["resnet"])
        self.scale = dict(scales(reference["stats"], self.reference["colour"], self.reference["edges"]),
                          resnet=unit(nearest(self.reference["resnet"])))
        self.threshold = {m: float(np.sort(v)[-rank(len(v))]) for m, v in self.scores(calibration).items()}

    def parts(self, x):
        return dict(stats=deviation(x["stats"], self.centre, self.spread),
                    colour=nearest(self.reference["colour"], x["colour"]),
                    edges=nearest(self.reference["edges"], x["edges"]),
                    resnet=nearest_wide(self.reference["resnet"], self.squares,
                                        np.float32((x["resnet"] - self.mean) / self.sd)))

    def scores(self, x):
        p = {k: v / self.scale[k] for k, v in self.parts(x).items()}
        out = dict(stats=p["stats"], layout=np.maximum.reduce([p["stats"], p["colour"], p["edges"]]))
        if np.isfinite(x["resnet"]).all():         # else not extracted: no score, never "not over the threshold"
            out["resnet"], out["both"] = p["resnet"], np.maximum(out["layout"], p["resnet"])
        return out

    def over(self, x):
        return {m: v > self.threshold[m] for m, v in self.scores(x).items()}


KEYS = ("stats", "colour", "edges", "resnet", "pixels")


def take(data, rows):
    return {k: data[k][rows] for k in KEYS}


# ---------------------------------------------------------------- report

def split(data, rng, *, ordered, reference=REFERENCE, calibration=CALIBRATION):
    """(reference rows, calibration rows, in-range test rows). ``ordered``: the test photos are the last ones."""
    good = np.flatnonzero(data["kind"] == "good")
    probes = set(data["probes"].tolist())
    free = [r for r in good if data["index"][r] not in probes]
    share = min(1, .75 * len(free) / (reference + calibration))
    n, m = int(reference * share), int(calibration * share)
    if ordered:
        early, late = free[:int(len(free) * .75)], free[int(len(free) * .75):]
        early = list(rng.permutation(early))
        return early[:n], early[n:n + m], late
    free = list(rng.permutation(free))
    return free[:n], free[n:n + m], free[n + m:] + [r for r in good if data["index"][r] in probes]


def classifier(data, reference, calibration, rng):
    """P(good) of the product's logistic head, and the cutoff above which no calibration defect lies (at least .5)."""
    from scipy.special import expit
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    defect = rng.permutation(np.flatnonzero(data["kind"] == "defect"))
    if len(defect) < 30:
        return None
    half = len(defect) // 2
    x = np.concatenate([data["resnet"][reference], data["resnet"][defect[:half]]])
    y = np.r_[np.ones(len(reference)), np.zeros(half)]
    scaler = StandardScaler().fit(x)
    head = LogisticRegression(class_weight="balanced", max_iter=1000).fit(scaler.transform(x), y)

    def good(features):
        return expit(head.decision_function(scaler.transform(features)))
    return good, max(.5, float(good(data["resnet"][defect[half:]]).max()))


def group_watch(data, others, model, check, reference, calibration, test, rng, step=10):
    """One change of the part after 200 known photos, twice with the same model and the same photos in the same order:
    {label: dict(...)} with the photos the model passes by itself until something holds, of at most 200.

    ``today``: the shipped group watch, asked every ten photos. ``check``: each photo over the threshold held, and
    everything after five of the last twenty (from an empty window). ``together``: both."""
    from backend.api.v2 import drift_watch
    from backend.api.v2.drift_reference import FEATURES, from_rows, summary
    good, cutoff = model

    def rows(source, chosen):
        p = good(source["resnet"][chosen])
        return [dict(modelVerdict="OK" if v > cutoff else "NG" if v < .5 else "REVIEW", modelWouldPass=bool(v > cutoff),
                     defectScore=float(1 - v), inputStats=dict(zip(FEATURES, (*map(float, s), float(n)))))
                for v, s, n in zip(p, source["stats"][chosen], source["pixels"][chosen])]
    evaluation = [dict(defective=False, prediction="good", confidence=1 - r["defectScore"],
                       verdictAtThreshold=r["modelVerdict"]) for r in rows(data, calibration)]
    trained = rows(data, reference)
    inputs = {k: summary([r["inputStats"][k] for r in trained]) for k in FEATURES}
    stored = from_rows("classification", evaluation, dict(normalLabel="good"), inputs, model_id="m",
                       input_source="training")
    known, out = rows(data, rng.choice(test, 200)), {}
    for label, other in others.items():
        pool = np.flatnonzero(other["kind"] == "good")
        chosen = rng.choice(pool, 200, replace=len(pool) < 200)
        new, arrived, held = rows(other, chosen), 200, False
        for n in range(step, 201, step):
            window = (known + new[:n])[-drift_watch.WINDOW:]
            if drift_watch.assess(stored, window, "classification")["level"] == 2:
                arrived, held = n, True
                break
        passes = np.array([r["modelWouldPass"] for r in new])
        flags = check.over(take(other, chosen))["layout"]
        out[label] = dict(arrived=arrived, held=held, first=bool(flags[0]), today=int(passes[:arrived].sum()),
                          check=leaked(flags, passes)[0], together=leaked(flags[:arrived], passes[:arrived])[0])
    return out


def leaked(flags, passes, need=5, of=20):
    """Photos passed by the model alone when each photo over the threshold is held, and ``need`` such photos among the
    last ``of`` hold everything after them: (passed, stopped by the run rule)."""
    out = 0
    for i, (flag, passing) in enumerate(zip(flags, passes)):
        out += bool(passing and not flag)
        if flags[max(0, i + 1 - of):i + 1].sum() >= need:
            return out, True
    return out, False


def near(products, cache, share, seeds):
    """The hard case, each pair apart: products of one family, and two variants of the product itself. Counts photos
    over the threshold, and of those the model alone would pass, how many are over it."""
    data = {p["label"]: dict(np.load(Path(cache) / (p["label"] + ".npz"))) for p in products}
    family = {p["label"]: p.get("family", p["label"]) for p in products}
    print("| model of | photo of | stats | layout | resnet | layout, model would pass | runs held by 5 of 20 "
          "| passed: without, with the check and that rule | same photos: arrived until the group watch held, "
          "passed until then, passed with the check and that rule |\n"
          "|---|---|---:|---:|---:|---:|---:|---:|---:|")
    for label, own in data.items():
        streams = {o: take(d, np.flatnonzero(d["kind"] == "good")) for o, d in data.items()
                   if o != label and family[o] == family[label]}
        streams.update({name: take(own, np.flatnonzero(own["kind"] == name)) for name in VARIANTS})
        counts, watched = {o: Tally() for o in streams}, {}
        for seed in range(seeds):
            rng = np.random.default_rng(1000 + seed)
            reference, calibration, test = split(own, rng, ordered=False)
            check = Check(take(own, reference), take(own, calibration), share)
            model = classifier(own, reference, calibration, rng)
            counts.setdefault("in-range good", Tally())
            for other, x in {"in-range good": take(own, test), **streams}.items():
                flags, tally = check.over(x), counts[other]
                for method in ("stats", "layout", "resnet"):
                    tally.add(method, flags[method])
                if model:
                    passes, order = model[0](x["resnet"]) > model[1], rng.permutation(len(x["stats"]))[:200]
                    tally.add("passes", flags["layout"][passes])
                    out, stopped = leaked(flags["layout"][order], passes[order])
                    tally.add("held", [stopped])
                    a, b = tally.get("leaked", (0, 0))
                    tally["leaked"] = (a + out, b + int(passes[order].sum()))
            if model and seed == 0:
                watched = group_watch(own, {o: data[o] for o in streams if o in data}, model, check, reference,
                                      calibration, test, rng)
        for other, tally in counts.items():
            cells = [f"{a}/{b} ({a / b:.1%})" if b else "0/0" for a, b in
                     (tally.get(m, (0, 0)) for m in ("stats", "layout", "resnet", "passes"))]
            a, b = tally.get("held", (0, 0))
            after, before = tally.get("leaked", (0, 0))
            w = watched.get(other)
            print(f"| {label} | {other} | " + " | ".join(cells) + f" | {a}/{b} | {before}, {after} | "
                  + (f"{w['arrived'] if w['held'] else 'not held in 200'}, {w['today']}, {w['check']}" if w else "-")
                  + " |", flush=True)


class Tally(dict):
    def add(self, key, hits):
        hits = np.asarray(hits, dtype=bool)
        a, b = self.get(key, (0, 0))
        self[key] = (a + int(hits.sum()), b + len(hits))


def one_product(label):
    """Everything about the models of one product; (its results, its streams). ``SHARED`` is set before the fork."""
    data, family, share, seeds = SHARED
    own, runs = data[label], {m: {} for m in METHODS}
    tables, spread, watch, sizes = {m: Tally() for m in METHODS}, {m: [] for m in METHODS}, {}, {}
    worst, selftests = 0, []
    # Another view or product of the same family counts apart: it is the hard case.
    others = {o: d for o, d in data.items() if o != label}
    for seed in range(seeds):
        rng = np.random.default_rng(1000 + seed)
        for name, options in (("in-range", {}), ("in-range, later photos", dict(ordered=True)),
                              ("in-range, at most 30 calibration photos", dict(calibration=30))):
            rows = split(own, rng, **dict(dict(ordered=False), **options))
            sizes.setdefault(name, set()).add(tuple(map(len, rows)))
            if len(rows[1]) < MIN_THRESHOLD:          # the product refuses such a model
                continue
            flags = Check(take(own, rows[0]), take(own, rows[1]), share).over(take(own, rows[2]))
            for m in METHODS:
                tables[m].add(name, flags[m])
                if name == "in-range":
                    spread[m].append(float(flags[m].mean()))
        reference, calibration, test = split(own, rng, ordered=False)
        check = Check(take(own, reference), take(own, calibration), share)
        model = classifier(own, reference, calibration, rng)

        def run(kind, x, flags, passes):
            """One change of the stream: 200 photos (altered copies: all of them) in random order."""
            order = rng.permutation(len(x["stats"]))[:200]
            if passes is None:
                return
            for m in METHODS:
                out, stopped = leaked(flags[m][order], passes[order])
                a, b, c, d, e = runs[m].get(kind, (0, 0, 0, 0, 0))
                runs[m][kind] = (a + out, b + int(passes[order].sum()), c + stopped, d + 1, e + len(order))

        def count(kind, x):
            flags = check.over(x)
            seen = np.isfinite(x["resnet"]).all()
            passes = model[0](x["resnet"]) > model[1] if model and seen else None
            for m in flags:
                tables[m].add(kind, flags[m])
                if passes is not None:
                    tables[m].add(kind + " | model would pass", flags[m][passes])
            return kind, x, flags, passes
        known = count("in-range good", take(own, test))
        sizes.setdefault("model", set()).add((len(reference), len(calibration), len(test)))
        worst = max(worst, float(known[2]["layout"].mean()))
        # As the product makes it: the four changes of the threshold photos themselves.
        changed = np.isin(own["own_index"], own["index"][calibration])
        x = {k: own["own_" + k][changed] for k in ("stats", "colour", "edges")}
        flags = check.over(dict(x, resnet=np.zeros((len(x["stats"]), len(check.mean)))))["layout"]
        selftests.append((int(flags.sum()), len(flags)))
        count("in-range defect", take(own, np.flatnonzero(own["kind"] == "defect")))
        if model:
            run(*known)
        for name in ALTERATIONS:
            counted = count(name, take(own, np.flatnonzero(own["kind"] == name)))
            if model:
                run(*counted)
        for other, d in others.items():
            near = "same family" if family[other] == family[label] else "other family"
            counted = count("different part, " + near, take(d, np.flatnonzero(d["kind"] == "good")))
            if model:
                run(*counted)
            for m, flags in counted[2].items():
                tables[m].add("part " + other, flags)
        if model and seed == 0:
            watch = group_watch(own, others, model, check, reference, calibration, test, rng)
            watched_reliable = selftests[0][0] / selftests[0][1] >= SELF_TEST_LIMIT
    return dict(
        good=int((own["kind"] == "good").sum()), defect=int((own["kind"] == "defect").sum()),
        inRangeSpread={m: [min(v), max(v)] for m, v in spread.items()},
        sizes={k: sorted(v) for k, v in sizes.items()}, worstModel=worst, ownSelfTest=selftests,
        paired=dict(changes=watch, reliable=watched_reliable) if watch else None,
        tables={m: dict(t) for m, t in tables.items()}), runs


SHARED = None


def report(products, cache, out, share, seeds):
    global SHARED
    data = {p["label"]: dict(np.load(Path(cache) / (p["label"] + ".npz"))) for p in products}
    family = {p["label"]: p.get("family", p["label"]) for p in products}
    SHARED = data, family, share, seeds
    result = dict(share=share, seeds=seeds, products={}, pooled={})
    pooled, runs = {m: Tally() for m in METHODS}, {m: {} for m in METHODS}
    with multiprocessing.get_context("fork").Pool(4) as pool:
        for label, (product, streams) in zip(data, pool.imap(one_product, data)):
            result["products"][label] = product
            for m in METHODS:
                for key, (a, b) in product["tables"][m].items():
                    if not key.startswith("part "):
                        x, y = pooled[m].get(key, (0, 0))
                        pooled[m][key] = (x + a, y + b)
                for kind, counts in streams[m].items():
                    runs[m][kind] = tuple(map(sum, zip(runs[m].get(kind, (0, 0, 0, 0, 0)), counts)))
            print(label, product["inRangeSpread"]["layout"], flush=True)
    result.update(pooled={m: dict(t) for m, t in pooled.items()}, runs=runs)
    Path(out).write_text(json.dumps(result, indent=1), encoding="utf-8")
    kinds = [k for k in pooled["layout"] if not k.endswith("would pass")]
    print("\n| kind | " + " | ".join(METHODS) + " |\n|---|" + "---:|" * len(METHODS))
    for kind in kinds:
        for key in (kind, kind + " | model would pass"):
            if key in pooled["layout"]:
                print(f"| {key.replace(' | ', ', ')} | " + " | ".join(
                    f"{a}/{b} ({a / b:.1%})" if b else "0/0" if key in pooled[m] else "not measured"
                    for m in METHODS for a, b in [pooled[m].get(key, (0, 0))]) + " |")
    print("\nreference, threshold and new photos per split, highest share of new in-range photos over the threshold of one "
          "model, self test on the threshold photos of each split")
    for label, product in result["products"].items():
        print(label, product["sizes"], f"{product['worstModel']:.1%}",
              " ".join(f"{a}/{b}" for a, b in product["ownSelfTest"]))
    print("\nwith the check, and a hold once 5 of the last 20 photos are over the threshold\n\n"
          "| kind | photos sent | of these passed without the check | " + " | ".join(f"passed with {m} (runs held)" for m in METHODS)
          + " |\n|---|---:|---:|" + "---:|" * len(METHODS))
    for kind, (_, before, _, _, sent) in runs["layout"].items():
        print(f"| {kind} | {sent} | {before} | " + " | ".join("{0} ({2} of {3})".format(*runs[m][kind]) for m in METHODS) + " |")
    paired_report(result)
    grouped = {}
    for product in products:
        grouped.setdefault(product.get("group", family[product["label"]]), []).append(product["label"])
    by_product(result, grouped)


def paired_report(result):
    """Every change of the part once: the same model, the same photos in the same order, with and without the check."""
    rows = [(label, other, w, p["paired"]["reliable"]) for label, p in result["products"].items() if p["paired"]
            for other, w in p["paired"]["changes"].items()]
    for name, chosen in (("all models", rows), ("models that passed their self test", [r for r in rows if r[3]])):
        held = sorted(w["arrived"] for _, _, w, _ in chosen if w["held"])
        print(f"\n{name}: {len(chosen)} changes, held by the group watch {len(held)}, median photos to that hold "
              f"{held[len(held) // 2] if held else None}; first photo over the threshold "
              f"{sum(w['first'] for _, _, w, _ in chosen)}\n\n| | photos passed by the model alone | changes with at "
              "least one | most in one change |\n|---|---:|---:|---|")
        for key in ("today", "check", "together"):
            label, other, w, _ = max(chosen, key=lambda r: r[2][key])
            print(f"| {key} | {sum(r[2][key] for r in chosen)} | {sum(r[2][key] > 0 for r in chosen)} | "
                  f"{w[key]} ({label} <- {other}) |")
    print("\nmost with the check:", [(a, b, w["today"], w["check"]) for a, b, w, _ in
                                     sorted(rows, key=lambda r: -r[2]["check"])[:8]])


SELF_TEST = tuple(CHANGES)


def by_product(result, families):
    """Per kind of data, and per product: can the check tell for itself that it is blind? The self test is the share
    caught of four alterations of the product's own good photos, which a server could make without any other part."""
    def share(tables, keys):
        a, b = (sum(tables[k][i] for k in keys if k in tables) for i in (0, 1))
        return f"{a}/{b} ({a / b:.1%})" if b else "0/0"
    products = result["products"]
    for method in ("layout", "resnet"):
        kinds = [k for k in result["pooled"][method] if " | " not in k and "different part" not in k]
        print(f"\n{method} by kind of data\n\n| kind | " + " | ".join(families) + " |\n|---|" + "---:|" * len(families))
        for kind in [*kinds, "different part"]:
            cells = []
            for chosen in families.values():
                merged = {}
                for i, label in enumerate(chosen):
                    for key, counts in products[label]["tables"][method].items():
                        if key == kind or kind == "different part" and key.startswith("part "):
                            merged[f"{i} {key}"] = counts
                cells.append(share(merged, list(merged)))
            print(f"| {kind} | " + " | ".join(cells) + " |")
    print("\n| product | " + " | ".join(f"{m}: self test, different parts caught, parts caught less than half" for m in METHODS)
          + " |\n|---|" + "---|" * len(METHODS))
    for label, product in products.items():
        cells = []
        for method in METHODS:
            tables = product["tables"][method]
            parts = [k for k in tables if k.startswith("part ")]
            blind = sum(tables[k][0] < tables[k][1] / 2 for k in parts)
            cells.append(f"{share(tables, SELF_TEST)}, {share(tables, parts)}, {blind} of {len(parts)}")
        print(f"| {label} | " + " | ".join(cells) + " |")


# ---------------------------------------------------------------- cost of one photo

def cost(products):
    """Median milliseconds per photo on one thread each, from bytes in memory to the answer."""
    import torch
    from backend.api.v2.drift import image_stats
    encoder = Encoder()
    torch.set_num_threads(1)
    cv2.setNumThreads(1)
    rng = np.random.default_rng(1)
    reference = {k: rng.random((300, n), dtype=np.float32) for k, n in (("colour", 192), ("edges", 512), ("resnet", 7168))}
    for product in products:
        times = {k: [] for k in ("watch today", "whole look", "layout added", "layout distance", "resnet added")}
        for path in files(product["good"])[:20]:
            data = Path(path).read_bytes()

            def timed(key, call):
                start = time.perf_counter()
                value = call()
                times[key].append(1000 * (time.perf_counter() - start))
                return value
            timed("watch today", lambda: image_stats(io.BytesIO(data)))
            timed("whole look", lambda: look(data))          # what the product adds when nothing is shared
            with Image.open(io.BytesIO(data)) as image:      # the thumbnail the watch decodes anyway
                image.thumbnail((256, 256))
                small = image.convert("RGB")
            colour, edges = timed("layout added", lambda: layout(small))
            timed("layout distance", lambda: (nearest(reference["colour"], colour[None]), nearest(reference["edges"], edges[None])))
            timed("resnet added", lambda: nearest(reference["resnet"], encoder([small])))
        print(product["label"], {k: round(float(np.median(v)), 1) for k, v in times.items()}, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=("extract", "report", "near", "time"))
    parser.add_argument("--spec", required=True)
    parser.add_argument("--cache")
    parser.add_argument("--out")
    parser.add_argument("--share", type=float, default=.01)
    parser.add_argument("--near", action="store_true", help="extract only what the near step needs")
    parser.add_argument("--all-resnet", action="store_true",
                        help="ResNet features of the altered copies too (slow; without them those cells stay empty)")
    parser.add_argument("--seeds", type=int, default=5)
    args = parser.parse_args()
    products = json.loads(Path(args.spec).read_text(encoding="utf-8"))
    if args.step == "extract":
        extract(products, args.cache, args.near, args.all_resnet)
    elif args.step == "near":
        near(products, args.cache, args.share, args.seeds)
    elif args.step == "report":
        report(products, args.cache, args.out, args.share, args.seeds)
    else:
        cost(products)


if __name__ == "__main__":
    main()
