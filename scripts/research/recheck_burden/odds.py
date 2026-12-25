"""What the evidence rules cost, computed exactly from the product's own sequential bound. No data needed.

  python scripts/research/recheck_burden/odds.py
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "backend/api/v2"))
import sequential_gate as gate  # noqa: E402


def opened_by(rate, target, horizon):
    """P(the field condition has been met at least once) after n confirmed separate defects, for a true miss rate."""
    alive, done, out = {0: 1.}, 0., [0.]
    for n in range(1, horizon + 1):
        after = {}
        for misses, p in alive.items():
            for m, q in ((misses, p * (1 - rate)), (misses + 1, p * rate)):
                if q:
                    after[m] = after.get(m, 0.) + q
        alive = {}
        for m, p in after.items():
            if gate.needed(m, n, target) == 0:
                done += p
            else:
                alive[m] = p
        out.append(done)
    return out


if __name__ == "__main__":
    print("target | separate confirmed defects needed after 0, 1, 2, 3 misses | fixed sample, 0 misses")
    for target in (.10, .05, .03, .02, .01, .005, .001):
        print(f"{target:.1%}", [n + m for m in range(4) for n in [gate.needed(m, m, target)]],
              math.ceil(math.log(.05) / math.log1p(-target)), sep=" | ")
    print("\ntrue miss rate | P(field condition met by 97, 150, 200, 300, 500 defects) at the 5% target")
    for rate in (0, .001, .005, .01, .02, .03, .05, .10):
        p = opened_by(rate, .05, 500)
        print(f"{rate:.1%}", [f"{p[n]:.0%}" for n in (97, 150, 200, 300, 500)], sep=" | ")
    print("\nshare of defects the model calls good | P(stored rule met) with 30, 60, 90, 150 defects in the split")
    for rate in (.001, .005, .01, .02, .05, .10):
        print(f"{rate:.1%}", [f"{(1 - rate) ** n:.0%}" for n in (30, 60, 90, 150)], sep=" | ")
    print("\n0 misses among n separate defects -> one-sided 95% bound, sequential and fixed sample")
    for n in (10, 30, 59, 97, 150, 200, 300, 500, 1000):
        print(n, f"{gate.upper95(0, n):.2%}", f"{1 - .05 ** (1 / n):.2%}", sep=" | ")
