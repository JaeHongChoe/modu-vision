"""One-sided confidence sequence for independent defect-bundle miss indicators."""
import math

MISS_FACTOR = .4
LOG_THRESHOLD = math.log(20)


def upper95(misses, defects):
    if not defects:
        return None
    caught = defects - misses
    if not caught:
        return 1.
    # Invert f**misses * ((1-f*p)/(1-p))**caught = 20 for p.
    log_ratio = (LOG_THRESHOLD - misses * math.log(MISS_FACTOR)) / caught
    return -math.expm1(-log_ratio) / (1 - MISS_FACTOR * math.exp(-log_ratio))


def needed(misses, defects, target):
    gain = math.log1p((1 - MISS_FACTOR) * target / (1 - target))
    catches = math.ceil((LOG_THRESHOLD - misses * math.log(MISS_FACTOR)) / gain)
    return max(0, catches - (defects - misses))
