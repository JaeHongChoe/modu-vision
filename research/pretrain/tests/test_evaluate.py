import json

import numpy as np

from pretrain import bench, evaluate


def synthetic_features(seed=0, n=600, classes=3, groups=60, noise=1.0):
    rng = np.random.default_rng(seed)
    y = rng.integers(0, classes, n)
    g = rng.integers(0, groups, n)
    centres = rng.normal(0, 1, (classes, 16))
    x = centres[y] + rng.normal(0, noise, (n, 16))
    return x.astype(np.float32), y, g


def test_probe_is_group_disjoint_and_paired():
    x, y, g = synthetic_features()
    a = evaluate.probe(x, y, g, seed=1, budgets=(10, 30, 1000), resamples=3)
    b = evaluate.probe(x, y, g, seed=1, budgets=(10, 30, 1000), resamples=3)
    assert a == b
    assert a["budgets"]["1000"]["available"] is False
    assert 0.5 < np.mean(a["full"]["linear"]) <= 1.0
    diff = evaluate.paired(a, b)
    assert diff["30"]["linear"]["mean"] == 0.0
    better = evaluate.probe(x * 0 + synthetic_features(noise=0.3)[0], y, g, seed=1, budgets=(10, 30), resamples=3)
    assert evaluate.paired(better, a)["30"]["linear"]["mean"] > 0


def test_decision_rule():
    def probe_result(gain30, gain100):
        return {"backbones": {"baseline": {}, "candidate0": {"paired_vs_baseline": {
            "30": {"linear": {"mean": gain30}}, "100": {"linear": {"mean": gain100}}}}}}

    def visa_result(image, pixel):
        return {"backbones": {"baseline": {}, "candidate0": {"difference_vs_baseline": {
            "mean_image_auroc": image, "mean_pixel_auroc": pixel}}}}

    good = evaluate.decide([probe_result(0.03, 0.02), probe_result(0.025, 0.02), probe_result(0.035, 0.03)],
                           [visa_result(-0.005, 0.0)])
    assert good["adapted_is_better"]
    one_seed_negative = evaluate.decide([probe_result(0.03, 0.02), probe_result(-0.001, 0.02),
                                         probe_result(0.035, 0.03)], [visa_result(0, 0)])
    assert not one_seed_negative["adapted_is_better"]
    forgot = evaluate.decide([probe_result(0.03, 0.02)] * 3, [visa_result(-0.02, 0.0)])
    assert not forgot["adapted_is_better"]
    too_few = evaluate.decide([probe_result(0.03, 0.02)] * 2, [visa_result(0, 0)])
    assert not too_few["checks"]["enough_seeds"]
    noisy = evaluate.decide([probe_result(0.001, 0.02), probe_result(0.05, 0.02), probe_result(0.002, 0.03)],
                            [visa_result(0, 0)])
    assert not noisy["adapted_is_better"]  # mean 0.018 does not exceed the seed spread 0.028
    json.dumps(good)


def test_sizing_arithmetic():
    result = bench.sizing({"h100": 1000}, {"none": 440_000}, datasets=(9_600_000,), gpus=(8,), scaling_efficiency=1.0)
    assert result["epoch_hours"]["h100|9600000|8"] == round(9_600_000 / 8000 / 3600, 2)
    assert result["storage_gb"]["none|9600000"] == 4224.0
