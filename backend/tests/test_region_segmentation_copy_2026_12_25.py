"""The copy of a segmentation input with a hidden region: the photos are painted, the drawn defects are not."""
import io
import json

import numpy as np
from PIL import Image

from backend.api.v2 import inspection_region, region_geometry as geometry

HIDDEN = dict(include=[{"kind": "rect", "points": [[0, 0], [0.5, 1]]}], outside="mask", outsideReason="배경", revision=1)


def image(mode, size, value):
    out = io.BytesIO()
    Image.new(mode, size, value).save(out, "PNG")
    return out.getvalue()


def test_the_drawn_defects_stay_as_they_are_in_the_copy(tmp_path):
    project = dict(project_dir=str(tmp_path), task="segmentation")
    source = tmp_path / "v2" / "model-input-segmentation-x"
    source.mkdir(parents=True)
    drawn = Image.new("L", (40, 40))
    drawn.paste(2, (4, 4, 12, 12))
    drawn.save(source / "p_1-mask.png")
    (source / "p_1.png").write_bytes(image("RGB", (40, 40), (200, 30, 30)))
    (source / "samples.json").write_text(json.dumps(dict(
        rows=[["p_1.png", "p_1-mask.png", "train", "p_1", "a.png"]], classes=["background", "a", "b"])),
        encoding="utf-8")
    state = dict(photos={}, inspectionRegion=HIDDEN)

    copy = inspection_region.training_source(project, state, source)
    with Image.open(copy / "p_1.png") as opened:
        pixels = np.asarray(opened.convert("RGB"))
    assert (pixels[:, 30] == list(geometry.FILL)).all() and (pixels[:, 5] == [200, 30, 30]).all()
    assert (copy / "p_1-mask.png").read_bytes() == (source / "p_1-mask.png").read_bytes()
    assert (copy / "samples.json").read_bytes() == (source / "samples.json").read_bytes()
    assert inspection_region.training_source(project, state, source) == copy


def test_the_overlays_of_a_masked_input_are_kept_for_the_project(tmp_path, monkeypatch):
    """They are asked for by the project's own folder; a masked input lies one level deeper than a plain one."""
    from threading import Event

    from backend.api.v2 import image_cache
    from backend.engine import segmentation_runtime

    folders = []
    monkeypatch.setattr(image_cache, "save_mask", lambda root, model, overlay: folders.append(root) or "0" * 64)
    monkeypatch.setattr(segmentation_runtime, "Segmenter", lambda root: type("Found", (), {"run": lambda self, im: (
        np.zeros((8, 8), np.uint8), np.ones((8, 8), np.float32))})())
    model = tmp_path / "models" / "job_1"
    model.mkdir(parents=True)
    (model / "segmenter.onnx").write_bytes(b"fixture")
    rows = []
    for number, folder in enumerate(("model-input-segmentation-x", "family-inputs/region-x")):
        place = tmp_path / "v2" / folder
        place.mkdir(parents=True)
        (place / "p.png").write_bytes(image("RGB", (8, 8), (20, 20, 20)))
        (place / "p-mask.png").write_bytes(image("L", (8, 8), 0))
        rows.append([str(place / "p.png"), str(place / "p-mask.png"), "val", f"p_{number}", "a.png"])
    segmentation_runtime.evaluate(model, dict(rows=rows, classes=["background", "a"]), Event())
    assert folders == [tmp_path / "v2"] * 2
