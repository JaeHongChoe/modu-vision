from PIL import Image
import pytest

from backend.engine.inspection_tiles import clipped, detection_rows, windows
from backend.engine.getitune_portable import merge_tiles


def test_window_geometry():
    boxes = list(windows((193, 100), 100, 20))
    assert boxes == [(0, 0, 100, 100), (80, 0, 180, 100), (93, 0, 193, 100)]
    with pytest.raises(ValueError):
        list(windows((9000, 9000), 100, 20))


def test_clipping_fraction():
    assert clipped([[80, 0, 160, 20, 2]], (0, 0, 100, 80)) == ([[80, 0, 100, 20, 2]], False)
    assert clipped([[81, 0, 161, 20, 2]], (0, 0, 100, 80)) == ([], True)


def test_photo_split_preserved(tmp_path):
    rows = []
    for component, intensity in [('train', 32), ('val', 100)]:
        path = tmp_path / f'{component}.png'
        Image.new('L', (150, 100), intensity).save(path)
        rows.append((str(path), [], component))
    tiles = list(detection_rows(dict(rows=rows, tileSize=100, tileOverlap=25), tmp_path))
    assert [split for _, _, split in tiles] == ['train', 'val', 'val']
    for path, _, split in tiles:
        with Image.open(path) as image:
            assert image.getpixel((0, 0))[0] == (32 if split == 'train' else 100)


def test_border_union_respects_class():
    box = dict(cls='pit', x=70, y=20, w=30, h=10, confidence=.8)
    partial = dict(box, x=80, w=30, confidence=.7)
    first, second = (0, 0, 100, 100), (80, 0, 180, 100)
    merged = merge_tiles([(box, first), (partial, second), (dict(partial, cls='other'), second)], .65)
    assert [(p['cls'], p['x'], p['w']) for p in merged] == [('pit', 70, 40), ('other', 80, 30)]


def test_clipped_mask_uses_whole_region_area():
    import numpy as np
    from backend.engine.inspection_tiles import mask_regions, clipped_mask

    truth = np.zeros((8, 16), np.uint8)
    truth[2:4, 2:10] = 1
    truth[4:6, 2:6] = 2
    ids, areas = mask_regions(truth)
    crop = clipped_mask(truth[:, :3], (0, 0, 3, 8), ids, areas)
    assert crop[2, 2] == 255
    assert crop[4, 2] == 2
    assert crop[0, 0] == 0


def test_reject_resolved_source_and_digest_leaks(tmp_path):
    from backend.engine.inspection_tiles import check_splits

    first = tmp_path / "a.jpg"
    second = tmp_path / "b.jpg"
    first.touch()
    second.symlink_to(first)
    rows = [(str(first), [], "train"), (str(second), [], "val")]
    with pytest.raises(ValueError):
        check_splits(rows, {})
    second.unlink()
    second.touch()
    with pytest.raises(ValueError):
        check_splits(rows, {str(first): "duplicate", str(second): "duplicate"})


def test_prelabel_version_tracks_tile_geometry(tmp_path):
    from types import SimpleNamespace
    from backend.api.v2.prelabel import model_version

    (tmp_path / "detector.onnx").write_bytes(b"model")
    detector = SimpleNamespace(root=tmp_path, meta={})
    whole = model_version(detector)
    detector.meta.update(tileSize=640, tileOverlap=128, nms_iou=.65)
    tiled = model_version(detector)
    detector.meta["tileOverlap"] = 96
    assert len({whole, tiled, model_version(detector)}) == 3


def test_stitched_mask_uses_interior_view_at_both_seams():
    from types import SimpleNamespace
    import numpy as np
    from backend.engine.segmentation_geometry import run_mask

    foreground = np.full((8, 8), .9, dtype=np.float32)
    foreground[:, :1] = .05
    foreground[:, -1:] = .05

    class BorderBiasedSession:
        def get_inputs(self):
            return [SimpleNamespace(name="image")]

        def run(self, *_):
            return [np.stack((1 - foreground, foreground))[None]]

    meta = dict(input_size=[8, 8], tileSize=8, tileOverlap=4,
                mean=[0, 0, 0], std=[1, 1, 1])
    mask, scores = run_mask(BorderBiasedSession(), meta, Image.new("RGB", (12, 8)))
    assert mask[3].tolist() == [0] + [1]*10 + [0]
    assert scores[3, 4] == pytest.approx(.9)
    assert scores[3, 7] == pytest.approx(.9)


def test_engine_dataset_preserves_ignore_without_adding_a_model_class(tmp_path):
    import os
    from pathlib import Path
    import subprocess

    python = os.getenv("MODU_GETITUNE_PYTHON")
    if not python or not Path(python).is_file():
        pytest.skip("Requires the isolated GetiTune interpreter")
    image = tmp_path / "photo.png"
    truth = tmp_path / "truth.png"
    Image.new("RGB", (160, 80)).save(image)
    labels = Image.new("L", (160, 80))
    labels.paste(1, (10, 10, 30, 24))
    labels.paste(1, (96, 30, 116, 40))
    labels.save(truth)
    engine = Path(__file__).resolve().parents[1] / "engine"
    subprocess.run([python, "-I", "-c", """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from datumaro.experimental.fields import Subset
from segmentation_dataset import dataset
root = Path(sys.argv[2])
recipe = dict(classes=["background", "pit"], input_size=100, tileSize=100, tileOverlap=25,
              rows=[[str(root/"photo.png"), str(root/"truth.png"), "train", "sample", "photo"]])
data, count, weights = dataset(recipe, root, {"train": Subset.TRAINING})
assert count == 2
assert len(weights) == 2
assert (data[0].masks == 255).any()
assert (data[0].masks == 1).any()
""", str(engine), str(tmp_path)], check=True, timeout=90)


def test_fractional_mask_synthesis_attempts_at_least_one_eligible_training_tile(tmp_path):
    import os
    import subprocess
    from pathlib import Path

    python = os.getenv("MODU_GETITUNE_PYTHON")
    if not python or not Path(python).is_file():
        pytest.skip("Requires the isolated GetiTune interpreter")
    engine = Path(__file__).resolve().parents[1] / "engine"
    for name, color in (("train", 44), ("val", 112), ("donor", 180)):
        image = Image.new("RGB", (64, 64), (color,) * 3)
        mask = Image.new("L", (64, 64))
        if name == "donor":
            mask.paste(1, (20, 20, 33, 33))
            image.paste((20, 20, 20), (20, 20, 33, 33))
        image.save(tmp_path / f"{name}.png")
        mask.save(tmp_path / f"{name}-mask.png")
    subprocess.run([python, "-I", "-c", """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from datumaro.experimental.fields import Subset
from segmentation_dataset import dataset
root = Path(sys.argv[2])
subsets = {"train": Subset.TRAINING, "val": Subset.VALIDATION}
rows = [[str(root/f"{name}.png"), str(root/f"{name}-mask.png"), split, name, name]
        for name, split in (("donor", "train"), ("train", "train"), ("val", "val"), ("test", "test"))]
policy = dict(mode="mixed", targetClass="pit", pasteFraction=1., realFraction=1.,
              size=[12, 24], syntheticPerGood=.25, roiFraction=[.5, .5, 1., 1.])
recipe = dict(classes=["background", "pit"], task="segmentation", rows=rows,
              input_size=64, tileSize=64, advanced=dict(synthesis=policy, seed=472))
for seed in range(8):
    recipe["advanced"]["seed"] = seed
    data, count, weights = dataset(recipe, root, subsets)
    assert count == 3 and len(data) == 4 and len(weights) == 2
    counts = recipe["synthesisCounts"]
    assert counts["syntheticDefects"] == counts["pastedDefects"] == counts["goodPhotos"] == 1
    generated, = [row for row in data if Path(row.image).name.startswith("synthetic-")]
    assert generated.subset == Subset.TRAINING and Path(generated.image).name.startswith("synthetic-train-")
    assert generated.masks.any()
    assert not generated.masks[:, :32, :].any() and not generated.masks[:, :, :32].any()
policy.update(roiFraction=[0, 0, .01, .01])
try:
    dataset(recipe, root, subsets)
except ValueError as e:
    assert "관심 영역" in str(e)
else:
    raise AssertionError("Ineligible region allowed")
""", str(engine), str(tmp_path)], check=True, timeout=90)
