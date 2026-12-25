"""Prototype the options for a smaller re-check on cached features, once, on the fixed held-out batches.

Written before any held-out result of these options was looked at. For every unit of plan.py:
  pool  70% fits the classifier exactly as the product does (its own coefficients, 3-fold 3-fold temperature and
        the training cutoff of that day), 30%, 30% stays unused by the fit and split into the two halves the stored rule reads
  a     confirmed by a person: field evidence, one distinct part per photo, the product's own sequential bound
  b     held out; read once, at the end, for the reported numbers
Options, all fixed in advance (nothing is chosen on b):
  resnet18   the product's default features                 dinov2_s  the product's other frozen features
  both       pass only when both models put the photo above their own cutoff; reject as the default model does
  hardest    resnet18, cutoff at the hardest training defect whatever the number of defects (never allows a training miss)
Stored rule: "product" = 30 defects in one half, none called good; "pass-line" = 30 in one half, none above the cutoff;
"none" = field evidence alone. The gate opens only if the stored rule and the field condition both hold after batch a.
Every result is also printed for "gate already open", to separate what the score allows from what the evidence allows.

  python scripts/research/recheck_burden/prototype.py --plans DIR --features DIR --out FILE [--lanes 4]
"""
import argparse
import json
import os
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend/engine"))
sys.path.append(str(ROOT / "backend/api/v2"))   # sequential_gate alone; the package itself needs the web framework
warnings.filterwarnings("ignore")
TARGET, REVIEW_SHARE, REJECT, AUDIT, FLOOR = .05, .10, .60, .05, 30
CURVE = (20, 40, 160, 420)          # labelled defects used for training, with every good photo of the pool
CURVE_SEEDS, SEEDS = 3, 5


def former_cutoff(scores, good):
    """The product's training cutoff up to 2026-12-22, kept so that the published tables can be reproduced: from 119
    training defects on it let some of them pass, as long as their 95% bound stayed within half the target."""
    from scipy.stats import beta
    worst, budget = np.sort(scores[~good])[::-1], TARGET / 2
    allowed = max((k for k in range(len(worst)) if beta.ppf(.95, k + 1, len(worst) - k) <= budget), default=0)
    line = max(.60, float(np.sort(scores[good])[int(good.sum() * REVIEW_SHARE)]), round(float(worst[allowed]) + .0001, 4))
    return line if line <= 1 else 1.01


def product_fit(x, good):
    """frozen_classifier_fit.fit on features: temperature and cutoff from 3-fold training scores, then one final fit."""
    from scipy.optimize import minimize_scalar
    from scipy.special import logsumexp
    from sklearn.model_selection import StratifiedKFold
    from frozen_classifier_fit import coefficients
    y = np.where(good, 1, 0)   # classes in name order: defect, good
    logits = np.zeros((len(y), 2))
    for train, hold in StratifiedKFold(min(3, *np.bincount(y)), shuffle=True, random_state=42).split(x, y):
        w, bias = coefficients(x[train], y[train])
        logits[hold] = x[hold] @ w.T + bias

    def loss(t):
        scaled = logits * np.exp(-t)
        return (logsumexp(scaled, axis=1) - scaled[np.arange(len(y)), y]).mean()
    temperature = float(np.exp(minimize_scalar(loss, bounds=(-3, 3), method="bounded").x))
    w, bias = coefficients(x, y)

    def score(z):
        scaled = z / temperature
        return np.round(np.exp(scaled[:, 1] - logsumexp(scaled, axis=1)), 4)
    cross = score(logits)
    cutoff = former_cutoff(cross, y == 1)
    strict = max(cutoff, round(float(cross[y == 0].max()) + .0001, 4))
    return (lambda z: score(z @ w.T + bias)), cutoff, strict


def half(good, rng, share):
    """Stratified draw of ``share`` of the rows."""
    pick = np.zeros(len(good), bool)
    for side in (True, False):
        rows = rng.permutation(np.flatnonzero(good == side))
        pick[rows[:round(len(rows) * share)]] = True
    return pick


def routed(passes, score, good):
    rejects = ~passes & (1 - score >= REJECT)
    review = ~passes & ~rejects
    return dict(good=int(good.sum()), defects=int((~good).sum()), goodPassed=int((passes & good).sum()),
                goodReview=int((review & good).sum()), goodRejected=int((rejects & good).sum()),
                missed=int((passes & ~good).sum()), defectReview=int((review & ~good).sum()),
                defectRejected=int((rejects & ~good).sum()),
                audit=round(AUDIT * float((passes | rejects).sum()), 1))


def one(job):
    from sequential_gate import needed
    unit, seed, curve = job
    parts = UNITS[unit]
    rng = np.random.default_rng([20261222, seed])
    good = {k: np.array(v["good"], bool) for k, v in parts.items()}
    fit_rows = half(good["pool"], rng, .70)
    rest = np.flatnonzero(~fit_rows)
    first = half(good["pool"][rest], rng, .5)
    halves = (rest[first], rest[~first])

    def models(rows):
        out = {}
        for key in ("resnet18", "dinov2_s"):
            score, cutoff, strict = product_fit(parts["pool"][key][rows], good["pool"][rows])
            scores = {k: score(v[key]) for k, v in parts.items() if len(v["good"])}
            out[key] = (scores, {k: s >= cutoff for k, s in scores.items()}, cutoff)
            if key == "resnet18":
                out["hardest"] = (scores, {k: s >= strict for k, s in scores.items()}, strict)
        r, d = out["resnet18"], out["dinov2_s"]
        out["both"] = (r[0], {k: r[1][k] & d[1][k] for k in r[1]}, None)
        return out
    if curve:
        learning = []
        every = np.flatnonzero(good["pool"])
        bad = rng.permutation(np.flatnonzero(~good["pool"]))
        for n in (c for c in CURVE if c <= len(bad)):
            for option, (scores, passes, _) in models(np.sort(np.r_[every, bad[:n]])).items():
                learning.append(dict(unit=unit, seed=seed, option=option, defects=n,
                                     b=routed(passes["b"], scores["b"], good["b"])))
        return [], learning
    rows = []
    for option, (scores, passes, cutoff) in models(np.flatnonzero(fit_rows)).items():
        evaluation = [dict(defects=int((~good["pool"][h]).sum()), missed=int((passes["pool"][h] & ~good["pool"][h]).sum()),
                           calledGood=int(((scores["pool"][h] >= .5) & ~good["pool"][h]).sum())) for h in halves]
        facts = max(evaluation, key=lambda e: e["defects"])
        stored = {"product": facts["defects"] >= FLOOR and not facts["missed"] and not facts["calledGood"],
                  "pass-line": facts["defects"] >= FLOOR and not facts["missed"], "none": True}
        n = m = 0
        if len(good["a"]):
            n, m = int((~good["a"]).sum()), int((passes["a"] & ~good["a"]).sum())
        lacking = needed(m, n, TARGET)
        rows.append(dict(unit=unit, seed=seed, option=option, cutoff=cutoff, fitDefects=int((~good["pool"][fit_rows]).sum()),
                         stored=stored, facts=facts, field=dict(defects=n, missed=m, needed=lacking), fieldMet=lacking == 0,
                         b=routed(passes["b"], scores["b"], good["b"])))
    return rows, []


def load(plans, features, units=None):
    cached = {"resnet18": {}, "dinov2_s": {}}
    for shard in sorted(features.glob("features-*.npz")):
        data = np.load(shard)
        for key, rows in cached.items():
            rows.update(zip(data["sha"].tolist(), data[key], strict=True))
    for plan in sorted(plans.glob("*.json")):
        if units is not None and plan.stem not in units:
            continue
        body = json.loads(plan.read_text(encoding="utf-8"))
        parts = {name: dict(good=[r[1] == "good" for r in rows],
                            **{key: np.array([cached[key][r[2]] for r in rows], np.float64) for key in cached})
                 for name, rows in body["parts"].items()}
        yield body["unit"], parts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plans", type=Path, required=True)
    parser.add_argument("--features", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--lanes", type=int, default=4)
    args = parser.parse_args()
    UNITS = dict(load(args.plans, args.features))   # the workers inherit it
    # Main results of seed 0 first, then the learning curves, then the other seeds; saved as they arrive.
    curves = [u for u in UNITS if u == "pcb-ind" or u.endswith("pooled") or u.startswith("visa-")]
    jobs = ([(u, 0, False) for u in UNITS] + [(u, s, True) for s in range(CURVE_SEEDS) for u in curves]
            + [(u, s, False) for s in range(1, SEEDS) for u in UNITS])
    results, learning = [], []
    with ProcessPoolExecutor(args.lanes, mp_context=get_context("fork")) as pool:
        for done, (rows, curve) in enumerate(pool.map(one, jobs), 1):
            results += rows
            learning += curve
            args.out.write_text(json.dumps(dict(done=done, jobs=len(jobs), results=results, learning=learning)), encoding="utf-8")
            print(done, "of", len(jobs), jobs[done - 1], flush=True)
