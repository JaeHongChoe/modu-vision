"""Matched reads at the original benchmark seeds, grouped by applied blur and rotation."""

import argparse
import random
from collections import defaultdict
import cv2
import numpy as np
from backend.engine import ocr_runtime as ocr
from scripts.rebuild.ocr_benchmark import sample


def run(assets):
    _, session, alphabet = ocr.load(assets)
    groups = defaultdict(lambda: [0, 0, 0])
    for i in range(48, 144):
        truth, data = sample(i)
        rng = random.Random(i)
        rng.randrange(100000, 999999)
        angle, blur = rng.uniform(-3, 3), rng.uniform(0.1, 1.15)
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        base = ocr.read_crop(image, session, alphabet, False)[0] == truth
        enhanced = ocr.read_crop(image, session, alphabet, True)[0] == truth
        for group, variant in [
            ("inverted", 255 - image),
            (
                "half-size",
                cv2.resize(image, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA),
            ),
        ]:
            row = groups[group]
            row[0] += 1
            row[1] += ocr.read_crop(variant, session, alphabet, False)[0] == truth
            row[2] += ocr.read_crop(variant, session, alphabet, True)[0] == truth
        for group in (
            ["print", "contrast", "dot", "engraved"][i % 4],
            "angle<1.5" if abs(angle) < 1.5 else "angle>=1.5",
            "blur<0.625" if blur < 0.625 else "blur>=0.625",
        ):
            row = groups[group]
            row[0] += 1
            row[1] += base
            row[2] += enhanced
    print(dict(groups))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("assets")
    run(p.parse_args().assets)
