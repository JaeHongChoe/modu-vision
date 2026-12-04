import numpy as np
from PIL import Image

from backend.engine.class_activation import class_map, tint


def test_class_map_selects_class_and_keeps_spatial_axes():
    maps = np.array([[[[0, 0], [0, 255]], [[0, 255], [0, 0]]]], dtype=np.uint8)
    grid = class_map(maps, 1, 2)
    assert grid.tolist() == [[0, 255], [0, 0]]
    original = Image.new("RGB", (64, 48), (40, 40, 40))
    overlay = tint(original, grid)
    assert original.getpixel((63, 0)) == (40, 40, 40)
    assert overlay.getpixel((63, 0))[0] > 100
    assert overlay.getpixel((0, 47)) == original.getpixel((0, 47))


def test_constant_and_invalid_maps_are_unavailable():
    assert class_map(np.full((1, 2, 3, 3), 255), 0, 2) is None
    assert class_map(np.zeros((1, 3, 3)), 0, 2) is None
    assert class_map(np.full((1, 2, 3, 3), np.nan), 0, 2) is None


def test_explanation_requires_model_owned_by_project(server):
    from backend.tests.test_api_v2 import create

    _, api = server
    project = create(api)
    route = f"/api/v2/projects/{project}/models/job_missing/explanations"
    for endpoint in ("/photos/p_missing", "/uploads/" + "0" * 64):
        response = api.get(route + endpoint)
        assert response.status_code == 404
        assert response.json()["code"] == "not_found"


from backend.tests.test_api_v2 import server  # noqa: E402,F401
