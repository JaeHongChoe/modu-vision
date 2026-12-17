import numpy as np
import pytest

from pretrain import data, manifest


def make_sampler(**kwargs):
    rng = np.random.default_rng(0)
    sources = np.repeat([0, 1], [900, 100])
    groups = np.concatenate([rng.integers(0, 5, 900), 100 + rng.integers(0, 50, 100)])
    params = dict(weights={"big": 1.0, "small": 1.0}, cap=20, epoch_images=200, seed=1)
    params.update(kwargs)
    return data.MixtureSampler(sources, groups, ["big", "small"], **params), sources, groups


def test_order_is_deterministic_and_seeded():
    a, _, _ = make_sampler()
    b, _, _ = make_sampler()
    c, _, _ = make_sampler(seed=2)
    assert np.array_equal(a.order(0), b.order(0))
    assert np.array_equal(a.order(3), b.order(3))
    assert not np.array_equal(a.order(0), a.order(1))
    assert not np.array_equal(a.order(0), c.order(0))


def test_source_weights_hold_even_when_one_source_dominates():
    sampler, sources, _ = make_sampler()
    order = sampler.order(0)
    assert len(order) == 200
    # 900 rows in "big" and 100 in "small", equal weights: half the epoch from each
    assert (sources[order] == 0).sum() == 100
    assert (sources[order] == 1).sum() == 100


def test_group_cap_limits_images_per_group_per_pass():
    sampler, sources, groups = make_sampler(weights={"big": 1.0, "small": 0.0}, cap=7, epoch_images=35)
    order = sampler.order(0)
    _, counts = np.unique(groups[order], return_counts=True)
    assert counts.max() <= 7  # five groups x cap 7 = 35 images: every group exactly at the cap
    assert len(np.unique(order)) == len(order)


def test_small_source_is_repeated_in_full_passes():
    sampler, sources, groups = make_sampler(weights={"big": 0.0, "small": 1.0}, cap=0, epoch_images=250)
    order = sampler.order(0)
    _, counts = np.unique(order, return_counts=True)
    assert counts.min() == 2 and counts.max() == 3  # 2 full passes of 100 + 50 more


def test_shard_locality_reorders_but_keeps_selection():
    rng = np.random.default_rng(0)
    shards = rng.integers(0, 20, 1000).astype(np.int32)
    offsets = rng.integers(0, 10**6, 1000)
    plain, _, _ = make_sampler()
    local, _, _ = make_sampler(shards=shards, offsets=offsets, locality=4)
    assert sorted(plain.order(0)) == sorted(local.order(0))
    order = local.order(0)
    # each shard is read forward
    for s in np.unique(shards[order]):
        member_offsets = offsets[order[shards[order] == s]]
        assert np.all(np.diff(member_offsets) >= 0)


def test_rank_batches_partition_the_epoch():
    sampler, _, _ = make_sampler()
    seen = []
    for rank in range(2):
        for batch in data.RankBatches(sampler, 0, 10, rank, 2):
            seen += [p for _, p, _ in batch]
    assert sorted(seen) == list(range(200))
    resumed = [b for b in data.RankBatches(sampler, 0, 10, 1, 2, start=4)]
    full = [b for b in data.RankBatches(sampler, 0, 10, 1, 2)]
    assert resumed == full[4:]


def test_capped_crops_never_shrink_more_than_allowed():
    rng = np.random.default_rng(0)
    for _ in range(200):
        x0, y0, x1, y1 = data.sample_box(rng, 3000, 2000, 224, (0.25, 1.0), 2.0, "capped")
        assert x1 - x0 <= 448 + 1e-6 and y1 - y0 <= 448 + 1e-6
        assert 0 <= x0 and x1 <= 3000 and 0 <= y0 and y1 <= 2000
    x0, y0, x1, y1 = data.sample_box(rng, 3000, 2000, 224, (0.25, 1.0), 2.0, "tile")
    assert (x1 - x0, y1 - y0) == (224, 224)
    whole = [data.sample_box(rng, 3000, 2000, 224, (0.9, 1.0), 2.0, "whole") for _ in range(20)]
    assert max(b[2] - b[0] for b in whole) > 2000  # the standard crop shrinks a lot


def test_patch_targets_mark_boxes():
    target = data.patch_targets([[28, 28, 42, 42]], (0, 0, 56, 56), 56, 14, (1.0, 1.0))
    assert target.shape == (4, 4) and target.sum() == 1 and target[2, 2] == 1
    assert (data.patch_targets(None, (0, 0, 56, 56), 56, 14, (1, 1)) == -1).all()
    assert data.patch_targets([], (0, 0, 56, 56), 56, 14, (1, 1)).sum() == 0
    # boxes are given in original pixels; a 2x downscaled stored image halves them
    half = data.patch_targets([[56, 56, 84, 84]], (0, 0, 56, 56), 56, 14, (0.5, 0.5))
    assert half[2, 2] == 1 and half.sum() == 1


def test_dataset_samples_are_reproducible_and_independent_of_workers(synthetic):
    from pretrain import config
    root, path = synthetic
    cfg = config.load(None, [f"data.manifest={path}"])
    cfg["crops"].update(global_size=56, local_size=28, local_count=2)
    m = manifest.load(path, forbidden_sources=())
    reader = data.build_reader(m, {**cfg["data"], "image_root": str(root)})
    ds = data.MultiCropDataset(m, reader, cfg["crops"], cfg["objective"], 14, seed=5, label_tasks=("phenomenon",),
                               use_dense=True)
    a, b = ds[(0, 3, 7)], ds[(0, 3, 7)]
    assert all(np.array_equal(a[k], b[k]) for k in ("global", "local", "mask", "dense"))
    assert not np.array_equal(ds[(1, 3, 7)]["global"], a["global"])
    sampler = data.build_sampler(m, {**cfg["data"], "epoch_images": 16, "group_cap": 0}, 5, reader)
    zero = [x["global"] for x in data.loader(ds, data.RankBatches(sampler, 0, 4, 0, 1), workers=0)]
    two = [x["global"] for x in data.loader(ds, data.RankBatches(sampler, 0, 4, 0, 1), workers=2)]
    assert all(np.array_equal(x, y) for x, y in zip(zero, two))


def test_manifest_refuses_benchmark_sources(tmp_path):
    rows = [{"id": "1", "source": "visa", "path": "a.jpg", "licence": "A", "group": "", "split": "train"}]
    manifest.write(tmp_path / "m.tsv", rows)
    with pytest.raises(ValueError, match="evaluation benchmark"):
        manifest.load(tmp_path / "m.tsv", forbidden_sources=("visa",))
    rows[0]["path"] = "/abs/a.jpg"
    manifest.write(tmp_path / "m.tsv", rows)
    with pytest.raises(ValueError, match="relative"):
        manifest.load(tmp_path / "m.tsv")


@pytest.mark.parametrize("orientation", range(1, 9))
def test_oriented_pixels_do_not_serialize_metadata(orientation, monkeypatch):
    from PIL import Image, ImageOps

    im = Image.fromarray(np.arange(15, dtype=np.uint8).reshape(3, 5))
    im.getexif()[274] = orientation
    im.info["exif"] = im.getexif().tobytes()
    expected = ImageOps.exif_transpose(im).convert("RGB")

    def reject_metadata_write(self):
        raise TypeError("malformed rational tag")

    monkeypatch.setattr(Image.Exif, "tobytes", reject_metadata_write)
    actual = data.oriented_rgb(im)
    assert actual.size == expected.size
    assert actual.tobytes() == expected.tobytes()
