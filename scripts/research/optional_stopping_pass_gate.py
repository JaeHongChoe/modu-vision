"""Optional stopping of the one-sided 95% miss-rate bound.

The gate recomputes the Clopper-Pearson upper bound as each independent
defect bundle is confirmed and opens automatic pass the first time that
bound is at most the target. This script reports how often that happens,
and the miss rate among bundles that actually ship on an automatic pass,
for fixed true miss rates.

Run from the repository root:

    python scripts/research/optional_stopping_pass_gate.py
"""
import math
import random

from scipy.stats import beta

TARGET = 0.05
CONFIDENCE = 0.95
RATES = (0.03, 0.05, 0.08, 0.12)
TRIALS = 4000
HORIZON = 5000
SEED = 20261204


def upper95(misses, defects):
    if not defects:
        return None
    if misses == defects:
        return 1.0
    return float(beta.ppf(CONFIDENCE, misses + 1, defects - misses))


# The gate only asks whether the bound is at most the target. The largest
# miss count that still passes, for each sample size, answers that exactly.
_OPEN_AT = []


def _open_limits(horizon):
    limits = []
    for defects in range(horizon + 1):
        allowed = -1
        for misses in range(defects + 1):
            bound = upper95(misses, defects)
            if bound is not None and bound <= TARGET:
                allowed = misses
            else:
                break
        limits.append(allowed)
    return limits


def fixed_sample(target=TARGET):
    """Smallest n with zero misses whose bound is at most the target."""
    return math.ceil(math.log(1 - CONFIDENCE) / math.log1p(-target))


def trial(rate, rng, horizon=HORIZON):
    misses = 0
    opened_at = None
    shipped = shipped_misses = 0
    open_misses = open_defects = 0
    for n in range(1, horizon + 1):
        miss = rng.random() < rate
        misses += miss
        open_now = misses <= _OPEN_AT[n]
        if opened_at is None and open_now:
            opened_at = n
            open_misses, open_defects = misses, n
        if opened_at is not None:
            shipped += 1
            shipped_misses += miss
            if not open_now:
                opened_at = None
    return shipped, shipped_misses, open_misses, open_defects


def main():
    global _OPEN_AT
    _OPEN_AT = _open_limits(HORIZON)
    rng = random.Random(SEED)
    fixed = fixed_sample()
    print(f"fixed zero-miss sample: {fixed}")
    print(f"trials: {TRIALS}  horizon: {HORIZON}  seed: {SEED}")
    print("rate  opened  at_open  ship_miss  inflation  mean_shipped")
    for rate in RATES:
        opened = 0
        shipped = shipped_misses = 0
        open_misses = open_defects = 0
        for _ in range(TRIALS):
            s, m, om, od = trial(rate, rng)
            shipped += s
            shipped_misses += m
            if s:
                opened += 1
                open_misses += om
                open_defects += od
        observed = shipped_misses / shipped if shipped else float("nan")
        at_open = open_misses / open_defects if open_defects else float("nan")
        print(
            f"{rate:.2f}  {opened / TRIALS:.4f}  {at_open:.4f}  {observed:.4f}  "
            f"{observed / rate:.3f}  {shipped / TRIALS:.1f}"
        )


if __name__ == "__main__":
    main()
