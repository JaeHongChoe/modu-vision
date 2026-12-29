"""Original-resolution views for the zooming photo viewer (wave 1, package 1-A).

The viewer asks for a reduced base picture, then for 1024 px tiles only where the operator zooms in.
Tiles must be exact crops of the upright original, outlines are drawn by the browser, and nothing may change
the stored photo or what the model sees.
"""
import hashlib
import io
import time

from PIL import Image

from backend.api.v2 import inspection, photo_tiles
from backend.tests.test_api_v2 import create, server, wait  # noqa: F401  (fixture)

W, H = 2600, 1500  # stored landscape; EXIF orientation 6 makes it 1500 × 2600 upright


def gradient(width=W, height=H):
    """Every pixel differs from its neighbours, so a misplaced crop is detected."""
    image = Image.new("RGB", (width, height))
    image.putdata([((x * 7) % 256, (y * 5) % 256, ((x + y) * 3) % 256)
                   for y in range(height) for x in range(width)])
    return image


def jpeg(image, orientation=None, quality=95):
    out = io.BytesIO()
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    image.save(out, "JPEG", quality=quality, subsampling=0, exif=exif)
    return out.getvalue()


def decode(data):
    image = Image.open(io.BytesIO(data))
    assert image.format == "JPEG"
    return image.convert("RGB")


def difference(a, b):
    """Mean absolute difference per channel (sampled)."""
    assert a.size == b.size, (a.size, b.size)
    pa, pb = a.tobytes(), b.tobytes()
    step = max(1, len(pa) // 200_000)
    step += step % 3 == 0  # sample all three channels, not one
    return sum(abs(pa[i] - pb[i]) for i in range(0, len(pa), step)) / len(range(0, len(pa), step))


def close(a, b, tolerance=12.0):
    """Same pixels up to JPEG round trips. A crop one tile off differs by far more (checked below)."""
    diff = difference(a, b)
    assert diff <= tolerance, diff


def finished(api, run):
    for _ in range(300):
        data = api.get(run).json()
        if data["state"] in ("completed", "aborted", "failed"):
            return data
        time.sleep(0.02)
    raise AssertionError(data)


def inspected(api, monkeypatch, data, boxes=()):
    base = "/api/v2/projects/" + create(api)
    monkeypatch.setattr(inspection.routes, "_model", lambda *args, **kwargs: None)
    monkeypatch.setattr(inspection.routes, "_predict", lambda *args, **kwargs: dict(
        prediction="NG", confidence=0.99, verdict="NG", boxes=list(boxes)))
    submission = api.post(base + "/models/test/inspections/upload",
                          files=[("files", ("big.jpg", data, "image/jpeg"))])
    assert submission.status_code == 202, submission.text
    run = base + "/inspections/" + submission.json()["id"]
    assert finished(api, run)["state"] == "completed"
    return run + "/photos/1"


def test_tile_pyramid_is_upright_exact_and_bounded(server, monkeypatch):
    _, api = server
    source = gradient()
    upright = source.transpose(Image.Transpose.ROTATE_270)  # what EXIF orientation 6 means
    assert upright.size == (H, W)
    photo = inspected(api, monkeypatch, jpeg(source, orientation=6))

    view = api.get(photo + "/view")
    assert view.status_code == 200, view.text
    assert view.json() == {"photoContent": hashlib.sha256(jpeg(source, orientation=6)).hexdigest(), "width": H, "height": W, "tileSize": 1024, "maxLevel": 2, "baseLongSide": 2048, "region": None}

    base = decode(api.get(photo + "/view/base.jpg").content)
    assert max(base.size) == 2048 and abs(base.width / base.height - H / W) < 0.01
    close(base, upright.resize(base.size, Image.Resampling.LANCZOS), tolerance=16)

    # Level 0: original pixels. The last column and row are clipped at the photo edge.
    t00 = decode(api.get(photo + "/view/0/0/0.jpg").content)
    exact = difference(t00, upright.crop((0, 0, 1024, 1024)))
    assert exact <= 12, exact
    assert difference(t00, upright.crop((3, 0, 1027, 1024))) > 2 * exact  # three pixels off is caught
    last = decode(api.get(photo + "/view/0/1/2.jpg").content)
    assert last.size == (H - 1024, W - 2048)
    close(last, upright.crop((1024, 2048, H, W)))
    # Level 1 halves the resolution: one tile covers 2048 original pixels (clipped to the 1500 px width).
    t1 = decode(api.get(photo + "/view/1/0/0.jpg").content)
    assert t1.size == (750, 1024)
    close(t1, upright.crop((0, 0, H, 2048)).reduce(2), tolerance=14)
    # The coarsest level is the whole photo in one tile.
    top = decode(api.get(photo + "/view/2/0/0.jpg").content)
    assert top.size == ((H + 3) // 4, (W + 3) // 4)

    for missing in ("/view/0/2/0.jpg", "/view/0/0/3.jpg", "/view/3/0/0.jpg"):
        assert api.get(photo + missing).status_code == 404, missing
    assert api.get(photo + "/view/-1/0/0.jpg").status_code == 422


def test_overlay_tiles_leave_box_outlines_to_the_browser(server, monkeypatch):
    _, api = server
    flat = Image.new("RGB", (1800, 1200), (90, 140, 200))
    box = {"cls": "scratch", "x": 100, "y": 100, "w": 300, "h": 200, "confidence": 0.9}
    photo = inspected(api, monkeypatch, jpeg(flat), boxes=[box])
    # The existing overlay picture paints the outline in red ...
    painted = decode(api.get(photo + "/image?overlay=true&size=2048").content)
    r, g, _ = painted.getpixel((100, 150))
    assert r > 150 and g < 100, (r, g)
    # ... the viewer's tiles and base do not, so the outline stays one screen pixel wide at any zoom.
    for path in ("/view/0/0/0.jpg?overlay=true", "/view/base.jpg?overlay=true"):
        tile = decode(api.get(photo + path).content)
        r, g, b = tile.getpixel((100, 150))
        assert abs(r - 90) < 12 and abs(b - 200) < 12, (path, (r, g, b))


def test_tiles_are_display_copies_and_never_touch_the_stored_photo(server, monkeypatch):
    from backend.tests.test_operating_model import _project

    app, api = server
    data = jpeg(gradient(1300, 1100))
    photo = inspected(api, monkeypatch, data)
    project_id = photo.split("/projects/", 1)[1].split("/", 1)[0]
    jid = photo.split("/inspections/", 1)[1].split("/", 1)[0]
    stored = inspection.home(_project(app, project_id)) / jid / "1"
    assert stored.read_bytes() == data
    for path in ("/view", "/view/base.jpg", "/view/0/0/0.jpg", "/view/0/1/1.jpg?overlay=true"):
        assert api.get(photo + path).status_code == 200, path
    assert stored.read_bytes() == data
    photo_tiles._rendered.clear()


def test_levels_cover_the_long_side_with_one_tile_at_the_top():
    assert photo_tiles.levels(1024, 800) == 0
    assert photo_tiles.levels(1025, 800) == 1
    assert photo_tiles.levels(5472, 3648) == 3
    assert photo_tiles.levels(8000, 6000) == 3


def test_full_resolution_project_photo(server):
    _, api = server
    project = create(api)
    base = f"/api/v2/projects/{project}"
    upright_jpeg = jpeg(gradient(2400, 1600))
    rotated = jpeg(gradient(2400, 1600), orientation=6)
    lossless = io.BytesIO()
    gradient(900, 700).save(lossless, "PNG")
    files = [("files", ("a.jpg", upright_jpeg, "image/jpeg")),
             ("files", ("b.jpg", rotated, "image/jpeg")),
             ("files", ("c.png", lossless.getvalue(), "image/png"))]
    response = api.post(base + "/imports", files=files,
                        data={"relativePaths": ["data/OK/a.jpg", "data/OK/b.jpg", "data/OK/c.png"]})
    assert response.status_code == 202, response.text
    assert wait(api, project, response.json()["id"])["state"] == "done"
    items = api.get(base + "/photos", params={"limit": 10}).json()["items"]
    by_name = {item["name"]: item["id"] for item in items}

    # An upright JPEG is served byte for byte: the viewer shows exactly the stored pixels.
    full = api.get(f"{base}/photos/{by_name['a.jpg']}/full.jpg")
    assert full.status_code == 200 and full.headers["content-type"] == "image/jpeg"
    assert full.content == upright_jpeg
    etag = full.headers["etag"]
    assert api.get(f"{base}/photos/{by_name['a.jpg']}/full.jpg",
                   headers={"if-none-match": etag}).status_code == 304
    # A rotated JPEG is turned upright at full size; a PNG becomes a full-size JPEG.
    turned = decode(api.get(f"{base}/photos/{by_name['b.jpg']}/full.jpg").content)
    assert turned.size == (1600, 2400)
    close(turned, gradient(2400, 1600).transpose(Image.Transpose.ROTATE_270))
    png = decode(api.get(f"{base}/photos/{by_name['c.png']}/full.jpg").content)
    assert png.size == (900, 700)
    close(png, gradient(900, 700))
    assert api.get(f"{base}/photos/ph_missing/full.jpg").status_code == 404


def test_view_reads_a_published_run_without_waiting_for_another_decision(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from backend.api.v2 import inspection

    project = {"project_dir": tmp_path}
    published, pending = "1" * 32, "2" * 32
    folder = inspection.home(project)
    for name in (published, "." + pending):
        (folder / name).mkdir(parents=True)
        (folder / name / "run.sqlite").touch()
    locks = []

    @contextmanager
    def writing(target):
        locks.append(target)
        yield

    class Registered:
        def get(self, jid):
            assert jid == pending and locks == [project]

    monkeypatch.setattr(inspection.store, "project_lock", writing)
    monkeypatch.setattr(inspection, "ledger", Registered)
    assert inspection.receipt(project, published) == folder / published
    assert not locks
    assert inspection.receipt(project, pending) == folder / pending
    assert locks == [project]


def test_listed_tiles_need_no_decision_read_and_keep_checks(server, monkeypatch):
    from backend.tests.test_operating_model import _project

    app, api = server
    source = Image.new("RGB", (160, 80), (130, 150, 170))
    photo = inspected(api, monkeypatch, jpeg(source))
    project = photo.split("/projects/", 1)[1].split("/", 1)[0]
    jid = photo.split("/inspections/", 1)[1].split("/", 1)[0]
    root = inspection.home(_project(app, project)) / jid
    with inspection.connection(root) as db:
        db.execute("insert into photos(id,name,result) values(2,'failed',?)", ('{"reason":"too_large","verdict":"REVIEW"}',))
    assert api.get(photo.rsplit("/", 1)[0]).status_code == 200
    # Hold an actual SQLite writer lock. Display must not contend with a disk sync.
    with inspection.connection(root) as db:
        db.execute("begin exclusive")
        assert api.get(photo + "/view").json()["width"] == 160
        close(decode(api.get(photo + "/view/base.jpg?overlay=true").content), source)
        close(decode(api.get(photo + "/image?size=256").content), source)
        assert api.get(photo[:-1] + "2/view").status_code == 422
    assert api.get(photo[:-1] + "3/view").status_code == 404
    # A replacement receipt never inherits a cached prediction.
    (root / "run.sqlite").rename(root / "old.sqlite")
    assert api.get(photo + "/view").status_code == 404
    with inspection.connection(root) as db:
        db.execute("create table photos(id, result)")
    assert api.get(photo + "/view").status_code == 404


def test_display_colour_and_old_cache(server, monkeypatch):
    from backend.api.v2 import image_cache

    _, api = server
    source = Image.new("RGB", (256, 256), (128, 128, 128))
    source.putpixel((128, 128), (210, 86, 128))
    data = io.BytesIO()
    source.save(data, "PNG")
    photo = inspected(api, monkeypatch, data.getvalue())
    project, jid = photo.split("/")[4:7:2]
    for path, suffix in (("base", "base"), ("0/0/0", "0-0-0")):
        old = f"inspection-view/{project}/{jid}/1-{suffix}-0"
        image_cache.cached(old, lambda: b"old")
        response = api.get(photo + f"/view/{path}.jpg")
        assert response.content != b"old"
        image = decode(response.content)
        assert image.getpixel((128, 128))[0] - image.getpixel((124, 128))[0] >= 40


def test_single_colour_pixel_survives_display_encoding():
    source = Image.new("RGB", (256, 256), (128, 128, 128))
    source.putpixel((128, 128), (210, 86, 128))
    image = decode(photo_tiles._jpeg(source))
    assert image.getpixel((128, 128))[0] - image.getpixel((124, 128))[0] >= 40
