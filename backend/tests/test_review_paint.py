import io

from PIL import Image

from backend.api.v2 import image_cache, inspection


def test_existing_anomaly_mask_only_paints_threshold_hits(tmp_path):
    root = tmp_path / "runs" / "one"
    root.mkdir(parents=True)
    Image.new("RGB", (64, 64), "gray").save(root / "1", "PNG")
    mask = Image.new("RGBA", (64, 64), (0, 150, 255, 80))
    mask.paste((255, 0, 0, 220), (32, 0, 64, 64))
    key = image_cache.save_mask(tmp_path, "test", mask)
    item = dict(id=1, modelId="test", heatmapUrl="/api/v2/heatmaps/" + key)
    picture = Image.open(io.BytesIO(inspection.render_image(root, item, 64, True, data=(root / str(item["id"])).read_bytes())))
    assert picture.getpixel((48, 20))[0] > 200
    assert abs(picture.getpixel((12, 20))[2] - 128) < 4
    assert image_cache.read_intact(image_cache.mask_path(tmp_path, "test", key), key)


def test_patch_only_paints_threshold_hits(tmp_path):
    Image.new("RGB", (64, 64), "gray").save(tmp_path / "1", "PNG")
    item = dict(id=1, threshold=0.5, scoreMap=[[0, 0, 32, 64, .4], [32, 0, 32, 64, .9]])
    picture = Image.open(io.BytesIO(inspection.render_image(tmp_path, item, 64, True, data=(tmp_path / str(item["id"])).read_bytes())))
    assert picture.getpixel((48, 20))[0] > 165
    assert abs(picture.getpixel((12, 20))[0] - 128) < 4


def test_segmentation_only_paints_regions_at_threshold(tmp_path):
    mask = Image.new("RGBA", (64, 64), (97, 53, 191, 155))
    regions = [dict(x=x, y=0, w=32, h=64, confidence=c) for x, c in [(0, .48), (32, .5)]]
    item = dict(overlayUrl="/mask", threshold=.5, regions=regions)
    layer = inspection.review_mask(mask, item, 64, 64)
    assert layer.getpixel((12, 20))[3] == 0
    assert layer.getpixel((48, 20))[3] == 155


def test_dense_only_paints_high_cells(tmp_path):
    import base64

    Image.new("RGB", (64, 64), "gray").save(tmp_path / "1", "PNG")
    grid = Image.new("L", (2, 2), 90)
    grid.putpixel((1, 0), 220)
    data = io.BytesIO()
    grid.save(data, "PNG")
    item = dict(id=1, threshold=.5, denseScoreMap=dict(png=base64.b64encode(data.getvalue()), cellSize=32))
    picture = Image.open(io.BytesIO(inspection.render_image(tmp_path, item, 64, True, data=(tmp_path / str(item["id"])).read_bytes())))
    assert picture.getpixel((48, 20))[0] > 165
    assert abs(picture.getpixel((12, 20))[0] - 128) < 4


def test_the_outlines_alone_hide_nothing(tmp_path):
    """The page takes this picture when it was not told the size of the photo and cannot draw the outlines itself."""
    Image.new("RGB", (64, 64), "gray").save(tmp_path / "1", "PNG")
    found = dict(x=32, y=8, w=24, h=48)
    for places in (dict(boxes=[found]), dict(regions=[dict(found, confidence=.9)]),
                   dict(candidates=[dict(x=32, y=8, width=24, height=48, peakScore=.9)])):
        item = dict(id=1, threshold=.5, scoreMap=[[32, 0, 32, 64, .9]], **places)
        lines = Image.open(io.BytesIO(inspection.render_image(tmp_path, item, 64, True, data=(tmp_path / str(item["id"])).read_bytes(), paint=False)))
        assert abs(lines.getpixel((44, 30))[0] - 128) < 4, places
        red, green, _ = lines.getpixel((33, 30))
        assert red > 200 and green < 80, places
        painted = Image.open(io.BytesIO(inspection.render_image(tmp_path, item, 64, True, data=(tmp_path / str(item["id"])).read_bytes())))
        assert painted.getpixel((44, 30))[0] > 165, places
