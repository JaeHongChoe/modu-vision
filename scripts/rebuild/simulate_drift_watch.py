"""False-alarm and detection rates of the drift watch on synthetic production streams.

Each seed builds a reference the way designation does (drift_reference.from_rows: good and defective evaluation
photos with scores and calls, training-photo image statistics) and then feeds a stream of ledger-like rows. The
watch (drift_watch.assess) looks at the latest WINDOW photos every ``step`` photos, as the background loop does
when photos arrive. A null stream has no change; a shifted stream changes at photo ``pre``.

Reported per scenario: the share of streams that reached caution (level >= 1) and severe (level 2, automatic pass
held by default) at any look, and the median number of photos after the change until it did.

    python scripts/rebuild/simulate_drift_watch.py --seeds 500
"""
import argparse
import random
from statistics import median

from backend.api.v2 import drift_watch
from backend.api.v2.drift_reference import FEATURES, from_rows, summary

PIXELS = 1280 * 960
GOOD, DEFECT = (2., 8.), (8., 2.5)
PASS_BELOW, REJECT_FROM = .45, .70

# name: (good score beta, brightness shift, contrast factor, sharpness factor, pixels, defect share)
SCENARIOS = {
    "none": (GOOD, 0., 1., 1., PIXELS, .02),
    "lighting": ((2.6, 7.4), -20., .90, 1., PIXELS, .02),
    "lens_dirt": ((2.3, 7.7), 0., .85, .60, PIXELS, .02),
    "part_variant": ((3.5, 6.5), 0., 1., 1., PIXELS, .02),
    "camera_change": (GOOD, 0., 1., 1., 1920 * 1080, .02),
    "subtle_score": ((2.3, 7.7), 0., 1., 1., PIXELS, .02),
    "defect_surge": (GOOD, 0., 1., 1., PIXELS, .12),
}


def call(score):
    return "OK" if score < PASS_BELOW else "NG" if score >= REJECT_FROM else "REVIEW"


def image(rng, shift=0., contrast=1., sharp=1., pixels=PIXELS):
    return dict(brightness=rng.gauss(128 + shift, 6), contrast=rng.gauss(45, 3) * contrast,
                sharpness=rng.lognormvariate(5.3, .15) * sharp, pixels=pixels)


def reference(rng, good=100, defects=40, training=300):
    rows = [dict(defective=False, score=rng.betavariate(*GOOD)) for _ in range(good)]
    rows += [dict(defective=True, score=rng.betavariate(*DEFECT)) for _ in range(defects)]
    for row in rows:
        row["verdictAtThreshold"] = call(row["score"])
    stats = [image(rng) for _ in range(training)]
    inputs = {key: summary([s[key] for s in stats]) for key in FEATURES}
    return from_rows("anomaly", rows, {}, inputs, model_id="m", input_source="training")


def photo(rng, scenario):
    good, shift, contrast, sharp, pixels, share = SCENARIOS[scenario]
    score = rng.betavariate(*(DEFECT if rng.random() < share else good))
    verdict = call(score)
    return dict(modelId="m", defectScore=score, modelVerdict=verdict, modelWouldPass=verdict == "OK",
                inputStats=image(rng, shift, contrast, sharp, pixels))


def stream(seed, scenario, pre=400, post=400, step=10, good=100):
    """(first look at caution, first look at severe), in photos after the change; None when never."""
    rng = random.Random(seed)
    ref = reference(rng, good=good)
    rows = [photo(rng, "none") for _ in range(pre)] + [photo(rng, scenario) for _ in range(post)]
    caution = severe = None
    for end in range(drift_watch.MIN_WINDOW, len(rows) + 1, step):
        level = drift_watch.assess(ref, rows[max(0, end - drift_watch.WINDOW):end], "anomaly")["level"] or 0
        after = end - pre
        if level >= 1 and caution is None:
            caution = after
        if level >= 2 and severe is None:
            severe = after
            break
    return caution, severe


def rates(scenario, seeds, start=20261219, **options):
    results = [stream(start + i, scenario, **options) for i in range(seeds)]
    pre = options.get("pre", 400)

    def detected(i):
        # A null stream is all "before"; a look in the unshifted part counts as a false alarm for every scenario.
        return [r[i] for r in results if r[i] is not None and (scenario == "none" or r[i] > 0)]
    caution, severe = detected(0), detected(1)
    early = sum(r[0] is not None and r[0] <= 0 for r in results) if scenario != "none" else None
    return dict(scenario=scenario, seeds=seeds, caution=len(caution) / seeds, severe=len(severe) / seeds,
                cautionDelay=median(caution) if caution and scenario != "none" else None,
                severeDelay=median(severe) if severe and scenario != "none" else None,
                beforeChange=early, photos=pre + options.get("post", 400))



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=500)
    parser.add_argument("--pre", type=int, default=400)
    parser.add_argument("--post", type=int, default=400)
    parser.add_argument("--good", type=int, default=100, help="good evaluation photos in the reference")
    args = parser.parse_args()
    print("| 시나리오 | 흐름 | 주의 도달 | 보류 도달 | 주의까지 사진(중앙값) | 보류까지 사진(중앙값) |")
    print("|---|---:|---:|---:|---:|---:|")
    for name in SCENARIOS:
        r = rates(name, args.seeds, pre=args.pre, post=args.post, good=args.good)
        delay = lambda v: "-" if v is None else f"{v:.0f}"  # noqa: E731
        print(f"| {name} | {r['seeds']} | {r['caution']:.1%} | {r['severe']:.1%} | "
              f"{delay(r['cautionDelay'])} | {delay(r['severeDelay'])} |")


if __name__ == "__main__":
    main()
