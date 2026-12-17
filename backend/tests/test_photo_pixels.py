"""Exact original pixel values for the viewer's readout (work package w1b-layout).

The viewer shows reduced or JPEG pictures, so the value readout must come from lossless blocks of the upright
original. A value one pixel off or taken from a re-encoded copy would mislead someone judging a faint defect.
"""
import io

from PIL import Image

from backend.api.v2 import photo_pixels
from backend.tests.test_api_v2 import create, server, wait  # noqa: F401  (fixture)
from backend.tests.test_photo_tiles import gradient, inspected, jpeg


def block(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/png"
    return Image.open(io.BytesIO(response.content))


def upload(api, base, files):
    response = api.post(base + "/imports", files=[("files", (n, d, t)) for n, d, t in files],
                        data={"relativePaths": [f"data/OK/{n}" for n, _, _ in files]})
    assert response.status_code == 202, response.text
    assert wait(api, base.rsplit("/", 1)[1], response.json()["id"])["state"] == "done"
    items = api.get(base + "/photos", params={"limit": 10}).json()["items"]
    return {item["name"]: item["id"] for item in items}


def test_project_photo_blocks_are_exact_upright_and_lossless(server):
    _, api = server
    photo_pixels._decoded.clear()
    project = create(api)
    base = f"/api/v2/projects/{project}"
    lossless = io.BytesIO()
    gradient(700, 600).save(lossless, "PNG")
    grey = io.BytesIO()
    Image.linear_gradient("L").resize((300, 280)).save(grey, "PNG")
    rotated = jpeg(gradient(640, 400), orientation=6)
    ids = upload(api, base, [("c.png", lossless.getvalue(), "image/png"),
                             ("g.png", grey.getvalue(), "image/png"),
                             ("r.jpg", rotated, "image/jpeg")])

    # A lossless original: every value is the stored value, at the right place, clipped at the edge.
    source = gradient(700, 600)
    first = api.get(f"{base}/photos/{ids['c.png']}/pixels/0/0.png")
    assert first.headers["x-pixel-format"] == "rgb"
    assert first.headers["x-pixel-size"] == "700x600"
    b00 = block(first)
    assert b00.mode == "RGB" and b00.size == (256, 256)
    assert b00.tobytes() == source.crop((0, 0, 256, 256)).tobytes()
    edge = block(api.get(f"{base}/photos/{ids['c.png']}/pixels/2/2.png"))
    assert edge.size == (700 - 512, 600 - 512)
    assert edge.getpixel((10, 20)) == source.getpixel((522, 532))
    assert api.get(f"{base}/photos/{ids['c.png']}/pixels/3/0.png").status_code == 404
    assert api.get(f"{base}/photos/{ids['c.png']}/pixels/-1/0.png").status_code == 422
    assert api.get(f"{base}/photos/ph_missing/pixels/0/0.png").status_code == 404

    # A grey photo is one channel: the readout shows one value, not three equal ones.
    g = api.get(f"{base}/photos/{ids['g.png']}/pixels/0/0.png")
    assert g.headers["x-pixel-format"] == "gray"
    gb = block(g)
    assert gb.mode == "L"
    expected = Image.linear_gradient("L").resize((300, 280))
    assert gb.getpixel((5, 200)) == expected.getpixel((5, 200))

    # EXIF orientation 6: the block is in the upright frame the viewer shows (and boxes use).
    r = api.get(f"{base}/photos/{ids['r.jpg']}/pixels/1/0.png")
    assert r.headers["x-pixel-size"] == "400x640"
    with Image.open(io.BytesIO(rotated)) as stored:
        upright = stored.transpose(Image.Transpose.ROTATE_270).convert("RGB")
    assert block(r).tobytes() == upright.crop((256, 0, 400, 256)).tobytes()

    # Cache validation: the browser may keep a block and ask again cheaply.
    etag = first.headers["etag"]
    again = api.get(f"{base}/photos/{ids['c.png']}/pixels/0/0.png", headers={"if-none-match": etag})
    assert again.status_code == 304


def test_inspection_photo_blocks_read_the_stored_input_not_the_overlay(server, monkeypatch):
    _, api = server
    photo_pixels._decoded.clear()
    flat = Image.new("RGB", (900, 500), (90, 140, 200))
    box = {"cls": "scratch", "x": 100, "y": 100, "w": 300, "h": 200, "confidence": 0.9}
    data = jpeg(flat)
    photo = inspected(api, monkeypatch, data, boxes=[box])
    response = api.get(photo + "/pixels/0/0.png")
    assert response.headers["x-pixel-size"] == "900x500"
    values = block(response)
    with Image.open(io.BytesIO(data)) as stored:
        expected = stored.convert("RGB").crop((0, 0, 256, 256))
    # The red outline the overlay picture paints is not in the values.
    assert values.tobytes() == expected.tobytes()
    assert api.get(photo + "/pixels/4/0.png").status_code == 404


def test_blocks_never_touch_the_stored_photo(server, monkeypatch):
    from backend.api.v2 import inspection
    from backend.tests.test_operating_model import _project

    app, api = server
    data = jpeg(gradient(600, 300))
    photo = inspected(api, monkeypatch, data)
    project_id = photo.split("/projects/", 1)[1].split("/", 1)[0]
    jid = photo.split("/inspections/", 1)[1].split("/", 1)[0]
    stored = inspection.home(_project(app, project_id)) / jid / "1"
    for path in ("/pixels/0/0.png", "/pixels/2/1.png"):
        assert api.get(photo + path).status_code == 200, path
    assert stored.read_bytes() == data
    photo_pixels._decoded.clear()


def test_upright_keeps_grey_as_one_channel(tmp_path):
    path = tmp_path / "g16.png"
    Image.new("I;16", (20, 10), 200).save(path)
    image, kind = photo_pixels.upright(path)
    assert kind == "gray" and image.mode == "L" and image.size == (20, 10)
    rgba = tmp_path / "a.png"
    Image.new("RGBA", (8, 8), (10, 20, 30, 128)).save(rgba)
    image, kind = photo_pixels.upright(rgba)
    assert kind == "rgb" and image.getpixel((0, 0)) == (10, 20, 30)
