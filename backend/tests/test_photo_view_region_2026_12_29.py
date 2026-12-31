"""The page that shows one photo draws the edge of the inspection region this photo was judged with (S129).

The server gives the shapes in 0..1 of the upright photo, beside the upright size: what was in force when the photo was
admitted, never the region of today, and nothing of what somebody wrote about it."""
import io
import sqlite3
from contextlib import closing

import pytest
from PIL import Image

from backend.api.v2 import inspection, photo_tiles, routes
from backend.tests.test_api_v2 import create, server  # noqa: F401  (fixture)
from backend.tests.test_inspection_region import finished, put

INSIDE = dict(kind="rect", points=[[.5, 0], [.1, .8]])   # drawn from the right to the left
NOTCH = dict(kind="polygon", points=[[.2, .2], [.4, .2], [.3, .4]], handling="review", name="지그", reason="고정 지그")


def turned(width=120, height=80):
    """Stored lying, shown upright: EXIF orientation 6."""
    out, exif = io.BytesIO(), Image.Exif()
    exif[0x0112] = 6
    Image.new("RGB", (width, height), (90, 90, 90)).save(out, "JPEG", exif=exif)
    return out.getvalue()


def inspected(api, monkeypatch, base, files=1):
    monkeypatch.setattr(inspection.routes, "_model", lambda *_, **__: None)
    monkeypatch.setattr(routes, "require_model_kind", lambda *_, **__: {})
    monkeypatch.setattr(routes, "_predict_model", lambda request, project, model_id, data, name, **_: dict(
        modelId=model_id, name=name, prediction="NG", confidence=.99, verdict="NG", threshold=.5, width=80, height=120,
        boxes=[dict(cls="defect", x=20, y=20, w=8, h=8, confidence=.9)]))
    sent = api.post(base + "/models/test/inspections/upload",
                    files=[("files", (f"{n}.jpg", turned(), "image/jpeg")) for n in range(files)])
    assert sent.status_code == 202, sent.text
    run = base + "/inspections/" + sent.json()["id"]
    assert finished(api, run)["state"] == "completed"
    return run


def test_the_view_gives_the_region_of_the_admission_on_the_upright_photo(server, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api, "검사 영역의 경계")
    assert put(api, base, 0, include=[INSIDE], exclude=[NOTCH]).status_code == 200
    run = inspected(api, monkeypatch, base, 2)
    before = dict(include=[dict(kind="rect", points=[[.1, 0], [.5, .8]])],
                  exclude=[dict(kind="polygon", points=NOTCH["points"])])
    reads = []
    recipe = inspection.photo_recipe
    monkeypatch.setattr(inspection, "photo_recipe", lambda *args: reads.append(args[2]) or recipe(*args))
    api.get(run + "/photos")
    reads.clear()
    first = api.get(run + "/photos/1/view")
    assert first.status_code == 200, first.text
    assert (first.json()["width"], first.json()["height"]) == (80, 120)
    assert first.json()["region"] == before
    # The settings of today are another matter, and the second photo of the run reads nothing again.
    assert put(api, base, 1).status_code == 200
    assert api.get(run + "/photos/2/view").json()["region"] == before
    assert reads == [1]


def test_a_photo_without_a_region_says_so(server, monkeypatch):
    _, api = server
    base = "/api/v2/projects/" + create(api, "사진 전체 검사")
    run = inspected(api, monkeypatch, base)
    assert api.get(run + "/photos/1/view").json()["region"] is None
    # A region that is not the one the result names is not drawn in its place.
    assert api.get(run + "/photos").status_code == 200
    root = next(key[0] for key in photo_tiles._predictions if key[0].name == run.rsplit("/", 1)[1])
    assert photo_tiles._region(root, dict(id=1, inspectionRegion=dict(digest="0" * 64))) is None


@pytest.mark.parametrize("settings", ["{", "[]", None])
def test_a_photo_is_shown_when_nobody_can_read_the_settings_of_its_inspection(server, monkeypatch, settings):
    _, api = server
    base = "/api/v2/projects/" + create(api, "읽을 수 없는 검사 설정")
    assert put(api, base, 0, include=[INSIDE]).status_code == 200
    run = inspected(api, monkeypatch, base)
    assert api.get(run + "/photos").status_code == 200
    root = next(key[0] for key in photo_tiles._predictions if key[0].name == run.rsplit("/", 1)[1])
    with closing(sqlite3.connect(root / "run.sqlite")) as db, db:
        db.execute("update run set spec=?", (settings,))
    shown = api.get(run + "/photos/1/view")
    assert shown.status_code == 200, shown.text
    assert (shown.json()["width"], shown.json()["region"]) == (80, None)
