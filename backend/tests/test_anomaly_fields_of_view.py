import numpy as np
import pytest
from PIL import Image
from backend.engine.patchcore_tiles import score_map, tiles
from backend.engine.anomaly_input import input_policy


def test_whole_and_combined_recover_original_coordinates(tmp_path):
    path = tmp_path / "source.png"
    photo = np.zeros((35, 73, 3), dtype=np.uint8)
    photo[12:25, 40:60] = 255
    Image.fromarray(photo).save(path)
    cfg = dict(tileSize=32, overlap=4)
    def forward(x):
        return x[:, :1].clip(0)
    whole = score_map(path, dict(cfg, inputMode="whole"), forward)
    native = score_map(path, cfg, forward)
    combined = score_map(path, dict(cfg, inputMode="combined"), forward)
    assert whole.shape == (35, 73)
    assert whole[18, 51] > whole[5, 5]
    np.testing.assert_allclose(combined, np.maximum(whole, native))
    assert len(list(tiles(path, 32, 4, mode="whole"))) == 1
    assert input_policy([path], 32)["inputMode"] == "whole"
    assert input_policy([path], 8)["inputMode"] == "combined"
    with pytest.raises(ValueError):
        score_map(path, dict(cfg, inputMode="whole"), lambda x: np.full((1, 1, 32, 32), np.nan))
