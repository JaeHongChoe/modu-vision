import pytest

from backend.engine.patchcore_budget import available_host_bytes, feature_budget


GIB = 1024**3


def recipe(**overrides):
    return {
        "device": "cuda:0",
        "inputMode": "whole",
        "backbone": "wide_resnet50_2.racm_in1k",
        "paths": range(810),
        "tileSize": 512,
        **overrides,
    }


def test_new_wide_whole_gpu_budget_and_explicit_smaller_setting():
    assert feature_budget(recipe(), 22 * GIB, 8 * GIB) == dict(
        bankLimit=8192, samplesPerView=512, candidateLimit=32768, featureBudget=2
    )
    assert feature_budget(recipe(advanced={"featureBudget": 1}), 22 * GIB, 8 * GIB) == dict(
        bankLimit=4096, samplesPerView=256, candidateLimit=16384, featureBudget=1
    )


@pytest.mark.parametrize(
    "overrides",
    [{"inputMode": "combined"}, {"inputMode": "tile"}, {"tileSize": 384}, {"backbone": "resnet18.a1_in1k"}],
)
def test_other_gpu_recipes_keep_original_limits(overrides):
    assert feature_budget(recipe(**overrides), 22 * GIB, 8 * GIB)["bankLimit"] == 4096


def test_serve_and_fit_memory_caps_and_cpu():
    for gpu, ram, limit in [(22, 1, 4096), (16, 8, 4096), (4, 8, 1024)]:
        assert feature_budget(recipe(), gpu * GIB, ram * GIB) == dict(
            bankLimit=limit, samplesPerView=256, candidateLimit=4 * limit, featureBudget=1
        )
    assert feature_budget(recipe(device="cpu"), 8 * GIB, 8 * GIB) == dict(
        bankLimit=1024, samplesPerView=64, candidateLimit=4096, featureBudget=1
    )


def test_serving_headroom_respects_parent_cgroup(tmp_path):
    root = tmp_path / "cgroup"
    leaf = root / "server" / "worker"
    leaf.mkdir(parents=True)
    info = tmp_path / "membership"
    info.write_text("0::/server/worker\n", encoding="utf-8")
    (leaf / "memory.max").write_text("max", encoding="utf-8")
    (leaf.parent / "memory.max").write_text(str(4 * GIB), encoding="utf-8")
    (leaf.parent / "memory.current").write_text(str(3 * GIB), encoding="utf-8")
    assert available_host_bytes(64 * GIB, info, root) == GIB
