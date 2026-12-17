"""Full-resolution outline of flagged anomaly pixels (work package w1b-layout).

The colour heatmap is reduced to at most 2,560 px by nearest-neighbour sampling, which can drop a flagged area of
one or two pixels on a large photo. The outline must keep every flagged pixel's area visible at the score map's
own resolution, so a defect is never hidden by the reduced picture.
"""
import io

import numpy as np
from PIL import Image

from backend.api.v2 import anomaly_flagged, routes
from backend.tests.test_api_v2 import create, server  # noqa: F401  (fixture)


def test_outline_keeps_a_single_flagged_pixel_and_hollows_large_areas():
    scores = np.zeros((40, 60), np.float32)
    scores[7, 11] = 0.9  # one pixel
    scores[20:30, 30:45] = 0.8  # 10 x 15 area
    border, count = anomaly_flagged.outline(scores, 0.5)
    assert count == 1 + 150
    assert border[7, 11]
    assert border[20, 30] and border[29, 44] and border[25, 30] and border[20, 37]
    assert not border[25, 37]  # interior stays clear so the photo shows through
    assert border.sum() == 1 + 2 * 15 + 2 * 8
    assert not border[scores < 0.5].any()


def test_a_one_pixel_area_vanishes_from_a_reduced_heatmap_but_not_from_the_outline():
    def kept(length, size):  # source indices nearest-neighbour sampling keeps along one axis
        line = Image.fromarray(np.arange(length, dtype=np.int32)[None])
        return set(np.asarray(line.resize((size, 1), Image.Resampling.NEAREST))[0].tolist())

    x = next(i for i in range(2000, 2100) if i not in kept(5472, 2560))
    y = next(i for i in range(1000, 1100) if i not in kept(3648, 1707))
    scores = np.zeros((3648, 5472), np.float32)
    scores[y, x] = 1.0
    reduced = Image.fromarray(((scores >= 0.5) * 255).astype(np.uint8))
    reduced.thumbnail((2560, 2560), Image.Resampling.NEAREST)
    assert np.asarray(reduced).max() == 0  # what the capped heatmap loses
    data, count = anomaly_flagged.outline_png(scores, 0.5)
    image = Image.open(io.BytesIO(data))
    assert image.size == (5472, 3648) and image.mode == "P" and count == 1
    rgba = np.asarray(image.convert("RGBA"))
    assert tuple(rgba[y, x]) == (*anomaly_flagged.BORDER, 255)
    assert rgba[..., 3].sum() == 255  # everything else is transparent
    assert len(data) < 100_000


def test_route_serves_the_outline_at_score_resolution(server, monkeypatch, tmp_path):
    _, api = server
    project = create(api)
    good, empty, missing = ("p_" + c * 32 for c in "abc")
    scores = np.zeros((90, 120), np.float32)
    scores[10:14, 20:26] = 0.7
    np.save(tmp_path / f"{good}.scores.npy", scores, allow_pickle=False)
    rows = [{"photoId": good, "score": 0.7}, {"photoId": empty, "score": None}]
    facts = {"threshold": 0.5}
    monkeypatch.setattr(routes, "_model", lambda *a, **k: {})
    monkeypatch.setattr(routes, "_anomaly_data", lambda *a, **k: (tmp_path, rows, facts))
    base = f"/api/v2/projects/{project}/models/m1/heatmaps"

    response = api.get(base + f"/{good}/flagged.png")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-flagged-pixels"] == "24"
    assert response.headers["x-score-size"] == "120x90"
    image = Image.open(io.BytesIO(response.content))
    assert image.size == (120, 90)
    alpha = np.asarray(image.convert("RGBA"))[..., 3] > 0
    assert alpha[10, 20] and alpha[13, 25] and not alpha[11, 22] and alpha.sum() == 16

    etag = response.headers["etag"]
    assert api.get(base + f"/{good}/flagged.png", headers={"If-None-Match": etag}).status_code == 304
    facts["threshold"] = 0.75  # a changed threshold is a different picture
    again = api.get(base + f"/{good}/flagged.png", headers={"If-None-Match": etag})
    assert again.status_code == 200 and again.headers["x-flagged-pixels"] == "0"

    for bad in (empty, missing, "p_short"):
        assert api.get(base + f"/{bad}/flagged.png").status_code == 404
