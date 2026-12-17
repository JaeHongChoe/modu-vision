"""Compare two anytime-valid likelihood-ratio gates on the same Bernoulli streams.

Each observation is an independent confirmed defect bundle. Shipping is tested
on the next independent defect before its outcome is observed. The shipment
metric is conditional on a defect, not defect prevalence among all shipments.
"""
import numpy as np


def compare(trials=4000, horizon=5000, target=.05, seed=20261204):
    rng = np.random.default_rng(seed)
    print("rate policy ever_open mean_first_unbounded_at_rates_0_to_2_otherwise_conditional shipped_miss shipped_defects")
    # Each strategy risks a different fraction of its wealth on a catch.
    # For miss rate >= target its expected multiplier is at most one.
    for rate in np.arange(13) / 100:
        opened = np.zeros((2, trials), dtype=bool)
        first = np.zeros_like(opened, dtype=int)
        shipped = np.zeros(2, dtype=int)
        missed = np.zeros(2, dtype=int)
        catches = np.zeros(trials, dtype=int)
        for n in range(1, horizon + 1):
            miss = rng.random(trials) < rate
            shipped += opened.sum(axis=1)
            missed += (opened & miss).sum(axis=1)
            catches += ~miss
            for i, fraction in enumerate((.20, .40)):
                log_wealth = ((n - catches) * np.log(fraction)
                              + catches * np.log1p((1 - fraction) * target / (1 - target)))
                opened[i] = log_wealth >= np.log(20)
                first[i, (first[i] == 0) & opened[i]] = n
        # At these three rates both log-wealth processes have positive drift.
        # Continue *every* censored trial so mean wait includes late openings.
        tail_rng = np.random.default_rng(seed + int(100 * rate))
        for i, fraction in enumerate((.20, .40)):
            opened_by_horizon = np.count_nonzero(first[i])
            if rate <= .02:
                pending = np.flatnonzero(first[i] == 0)
                n = horizon
                tail_catches = catches.copy()
                while pending.size:
                    n += 1
                    tail_catches[pending] += tail_rng.random(pending.size) >= rate
                    c = tail_catches[pending]
                    wealth = (n-c)*np.log(fraction) + c*np.log1p((1-fraction)*target/(1-target))
                    complete = wealth >= np.log(20)
                    first[i, pending[complete]] = n
                    pending = pending[~complete]
            times = first[i, first[i] > 0]
            print(f"{rate:.2f} {fraction:.2f} {opened_by_horizon/trials:.5f}",
                  f"{times.mean():.1f}" if len(times) else "-",
                  f"{missed[i]/shipped[i]:.5f}" if shipped[i] else "-", shipped[i])


if __name__ == "__main__":
    compare()
