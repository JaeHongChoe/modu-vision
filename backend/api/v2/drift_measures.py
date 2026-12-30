"""Standard, explainable comparisons of a window of recent photos with a stored reference.

Pure functions without third-party dependencies, so the same numbers can be recomputed by hand:

- ``psi``: population stability index over bins cut at the reference quantiles (effect size).
- ``ks_2samp``: two-sample Kolmogorov-Smirnov statistic and its asymptotic p-value (significance).
- ``range_test``: the share of recent values outside the reference's central range. Under no change the
  count follows a beta-binomial law (the reference range is itself an estimate), which gives an exact tail.
- ``rate_test``: an upper control limit on a rate (review or reject share) against a reference proportion
  estimated from a finite cohort, again with the beta-binomial tail.
"""
from bisect import bisect_left, bisect_right
from math import exp, isfinite, lgamma, log, sqrt


def clean(values):
    return sorted(float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool) and isfinite(v))


def quantile(ordered, q):
    """Linear interpolation between order statistics (type 7, as numpy's default)."""
    if not ordered:
        return None
    position = (len(ordered) - 1) * q
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def compact(ordered, size=500):
    """At most ``size`` evenly spaced quantiles of a sorted sample; keeps the empirical distribution's shape."""
    if len(ordered) <= size:
        return list(ordered)
    return [quantile(ordered, i / (size - 1)) for i in range(size)]


def edges(ordered, bins=10):
    """Interior cut points at the reference deciles. Ties collapse to fewer bins."""
    cuts = []
    for i in range(1, bins):
        value = quantile(ordered, i / bins)
        if value is not None and (not cuts or value > cuts[-1]):
            cuts.append(value)
    return cuts


def counts(values, cuts):
    """Counts per bin: (-inf, c0], (c0, c1], ..., (c_last, inf)."""
    out = [0] * (len(cuts) + 1)
    for value in values:
        out[bisect_left(cuts, value)] += 1
    return out


def psi(reference_counts, current_counts):
    """Population stability index with a half-count added to every bin (no empty-bin infinities)."""
    k = len(reference_counts)
    m, n = sum(reference_counts), sum(current_counts)
    if not m or not n or k < 2:
        return None
    total = 0.
    for r, c in zip(reference_counts, current_counts, strict=True):
        p = (r + .5) / (m + .5 * k)
        q = (c + .5) / (n + .5 * k)
        total += (q - p) * log(q / p)
    return total


def _kolmogorov(lam):
    """P(K > lam) for the Kolmogorov distribution."""
    if lam < 1e-3:
        return 1.
    total, sign = 0., 1.
    for j in range(1, 101):
        term = sign * 2 * exp(-2 * j * j * lam * lam)
        total += term
        if abs(term) < 1e-12:
            break
        sign = -sign
    return min(max(total, 0.), 1.)


def ks_2samp(reference, current, reference_size=None):
    """(D, p) of the two-sample Kolmogorov-Smirnov test; p uses the Stephens small-sample correction.

    Ties are handled by evaluating both empirical distributions after each distinct value, which makes the
    test conservative for discrete scores (fewer false alarms, never more). ``reference_size`` is the size of
    the cohort a compacted reference (``compact``) stands for."""
    a, b = clean(reference), clean(current)
    if not a or not b:
        return None, None
    d = 0.
    for value in set(a) | set(b):
        d = max(d, abs(bisect_right(a, value) / len(a) - bisect_right(b, value) / len(b)))
    m = max(len(a), reference_size or 0)
    en = sqrt(m * len(b) / (m + len(b)))
    return d, _kolmogorov((en + .12 + .11 / en) * d)


def _log_beta(a, b):
    return lgamma(a) + lgamma(b) - lgamma(a + b)


def betabinom_sf(x, n, a, b):
    """P(X >= x) for X ~ BetaBinomial(n, a, b); sums the shorter side."""
    if x <= 0:
        return 1.
    if x > n:
        return 0.
    log_norm = _log_beta(a, b)
    log_n = lgamma(n + 1)

    def pmf(k):
        return exp(log_n - lgamma(k + 1) - lgamma(n - k + 1) + _log_beta(k + a, n - k + b) - log_norm)
    if x <= n - x:
        total = 1. - sum(pmf(k) for k in range(x))
    else:
        total = sum(pmf(k) for k in range(x, n + 1))
    return min(max(total, 0.), 1.)


def range_reference(ordered, share=.02):
    """The central range of a reference sample: the k-th smallest and k-th largest values, k = share/2 of m.

    Under no change, the probability that a new value falls outside is Beta(2k, m - 2k + 1) distributed."""
    m = len(ordered)
    if not m:
        return None
    k = max(1, int(m * share / 2))
    if 2 * k >= m:
        return None
    return dict(m=m, k=k, lo=ordered[k - 1], hi=ordered[m - k])


def range_test(reference, values):
    """Recent values outside the reference range: counts, share and the exact tail under no change."""
    n = len(values)
    below = sum(v < reference["lo"] for v in values)
    above = sum(v > reference["hi"] for v in values)
    outside = below + above
    m, k = reference["m"], reference["k"]
    return dict(n=n, below=below, above=above, outside=outside, share=outside / n if n else None,
                expected=2 * k / (m + 1), p=betabinom_sf(outside, n, 2 * k, m - 2 * k + 1) if n else None)


def rate_test(reference_count, reference_total, count, n):
    """Upper control limit on a rate: P(X >= count) when the window rate equals the reference cohort's.

    The reference proportion carries its own uncertainty (Jeffreys prior on the cohort), so a small cohort
    widens the limit instead of producing false alarms."""
    if not reference_total or not n:
        return None
    a, b = reference_count + .5, reference_total - reference_count + .5
    return dict(n=n, count=count, rate=count / n, reference=reference_count / reference_total,
                p=betabinom_sf(count, n, a, b))


def change_index(reference_counts, bins, tail=50, slack=8.):
    """The earliest position from which a sequence of bin numbers (oldest first; None: not measured) plausibly
    follows its own last ``tail`` values rather than the reference.

    Each value adds the log likelihood ratio of the two; the sum over everything from a position on is largest
    where the change began. Every position within ``slack`` of the largest sum is as good as that one, and the
    earliest of them is returned (rather a few photos too many than one too few). None when the evidence for a
    change is too weak (below three times ``slack``) to say where it began."""
    seen = [b for b in bins if b is not None]
    k, m, recent = len(reference_counts), sum(reference_counts), seen[-tail:]
    if not m or not recent or k < 2:
        return None
    gain = [log((recent.count(b) + .5) / (len(recent) + .5 * k) * (m + .5 * k) / (reference_counts[b] + .5))
            for b in range(k)]
    total, sums = 0., []
    for b in reversed(bins):
        total += 0. if b is None else gain[b]
        sums.append(total)
    top = max(sums)
    if top <= 3 * slack:
        return None
    return min(len(bins) - 1 - i for i, value in enumerate(sums) if value >= top - slack)
