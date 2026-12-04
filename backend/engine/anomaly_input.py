"""Select the field of view from training-photo geometry only."""
from statistics import median
from PIL import Image


def input_policy(paths, size, requested=None):
    ratios = []
    for path in paths:
        with Image.open(path) as image:
            ratios.append(max(image.size) / size)
    reduction = median(ratios)
    # With no annotated defects, use reduction as a proxy. At more than 8x
    # reduction a 16-pixel mark occupies less than two input pixels.
    if requested == "auto":
        requested = None
    mode = requested or ("combined" if reduction > 8 else "whole")
    return dict(inputMode=mode, medianReduction=reduction, reason="explicit" if requested else "training_geometry")
