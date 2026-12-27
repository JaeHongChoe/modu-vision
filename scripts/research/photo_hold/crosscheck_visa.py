"""Read only public VisA normal photos. Reproduce layout splits without running the classifier."""
import hashlib
import random
import sys
from pathlib import Path

import measure as m
import numpy as np


def read(root, seen):
    paths = sorted(p for p in root.glob("Data/Images/Normal/*") if p.suffix.lower() in {".jpg", ".png", ".jpeg"})
    if len(paths) > 700:
        paths = [paths[int(i * len(paths) / 700)] for i in range(700)]
    n = len(paths)
    probes = random.Random(20261222).sample(range(n), min(60, n // 4))
    features, altered = [], []
    for path in paths:
        pixels, _ = m.load(path)
        seen.add((pixels.shape, hashlib.sha256(pixels).digest()))
        features.append(m.describe(pixels)[1:])
        altered.extend(m.describe(m.ALTERATIONS[k](pixels))[1:] for k in m.SELF_TEST)

    def arrays(rows):
        # Check also evaluates resnet. Its values cannot affect the layout score.
        return dict(zip(("stats", "colour", "edges"), map(np.asarray, zip(*rows))),
                    pixels=np.zeros(len(rows)), resnet=np.zeros((len(rows), 1), dtype=np.float32))

    print(root.name, n, flush=True)
    return dict(arrays(features), kind=np.repeat("good", n), index=np.arange(n), probes=np.array(probes)), arrays(altered)


def run(directory):
    seen = set()
    data = {p.name: read(p, seen) for p in sorted(directory.iterdir()) if (p / "Data/Images/Normal").is_dir()}
    print("products, photos, distinct reduced pixels", len(data), sum(len(x["kind"]) for x, _ in data.values()), len(seen))
    pooled = m.Tally()
    for label, (own, variants) in data.items():
        tally = m.Tally()
        for seed in range(1000, 1005):
            rng = np.random.default_rng(seed)
            for key, options in [("random", {}), ("later", {"ordered": True}), ("small", {"calibration": 30}), ("repeat", {})]:
                a, b, c = m.split(own, rng, **{"ordered": False, **options})
                assert not (set(a) & set(b) or set(b) & set(c) or set(a) & set(c))
                assert not set(own["probes"]).intersection(a + b)
                check = m.Check(m.take(own, a), m.take(own, b), .01)
                flags = check.over(m.take(own, c))["layout"]
                pooled.add(key, flags)
                tally.add(key, flags)
                if key == "later" and seed == 1000:
                    print(label, "sizes", len(a), len(b), len(c), "start", c[0])
            for name, indices in [("probe", own["probes"]), ("cal", b)]:
                rows = (np.asarray(indices)[:, None] * 4 + np.arange(4)).ravel()
                tally.add(name, check.over(m.take(variants, rows))["layout"])
            for other, (x, _) in data.items():
                if other != label:
                    flags = check.over(x)["layout"]
                    tally.add(other, flags)
                    pooled.add("other", flags)
        print(label, tally, flush=True)
    print("pooled", pooled)


if __name__ == "__main__":
    run(Path(sys.argv[1]))
