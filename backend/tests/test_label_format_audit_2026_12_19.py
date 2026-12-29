"""Audit of label import and export (docs/rebuild/label-format-audit-2026-12-19.md).

Round trips use synthetic images made here. LF-1..LF-3 were strict xfails until they were fixed.
The LF-1 and LF-2 bodies were changed on the coordinator's decision: look-alike spellings are listed and
must be mapped, not kept as two classes that look the same (docs/rebuild/label-format-audit-2026-12-19.md).

Paths this file exercises, listed before the cases:

- POST /api/v2/projects/{id}/label-imports (preview, then the same call with the preview token)
- POST /api/v2/projects/{id}/label-imports/apply (the staged apply the screen uses after preview)
- GET /api/v2/projects/{id}/label-exports/{format}
- POST /api/v2/projects/{id}/imports (photo import; a LabelMe sidecar is read on detection and segmentation)
- POST /api/v2/projects/{id}/photo-organize/csv (photo info, not a class label)

The registered-folder route POST .../label-imports/folder calls the same load_rows. This file does not
register a server folder. The screen that shows the preview is web/src/screens/data/LabelExchange.tsx.
"""
import io
import json
import unicodedata
import zipfile

import pytest
from PIL import Image

from backend.tests.test_api_v2 import create, png, server


def _post(api, project, entries, options):
    return api.post(
        f"/api/v2/projects/{project}/label-imports",
        params={"options": json.dumps(options)},
        files=[("files", (path.rsplit("/", 1)[-1], data)) for path, data in entries],
        data={"relativePaths": [path for path, _ in entries]},
    )


def _apply(api, project, entries, options):
    preview = _post(api, project, entries, options)
    assert preview.status_code == 200, preview.text
    body = preview.json()["preview"]
    applied = api.post(
        f"/api/v2/projects/{project}/label-imports/apply",
        json={**options, "previewToken": body["previewToken"]},
    )
    assert applied.status_code == 200, applied.text
    photos = api.get(f"/api/v2/projects/{project}/photos").json()["items"]
    return body, photos


def _export(api, project, fmt):
    answer = api.get(f"/api/v2/projects/{project}/label-exports/{fmt}")
    assert answer.status_code == 200, answer.text
    with zipfile.ZipFile(io.BytesIO(answer.content)) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    assert not any(name.startswith("images/") and not name.endswith(".json") for name in files)
    return files


def _round_trip(api, task, fmt, entries, images_by_original):
    project = create(api, f"{fmt} 왕복", task)
    preview, photos = _apply(api, project, entries, {"format": fmt, "reviewed": False, "mapping": {}})
    bundle = _export(api, project, fmt)
    manifest = json.loads(bundle["photos.json"])
    again = []
    for record in manifest:
        original = record["originalName"]
        image = images_by_original.get(original)
        if image is None:
            base = original.rsplit("/", 1)[-1]
            image = next(data for path, data in images_by_original.items() if path.rsplit("/", 1)[-1] == base)
        again.append((record["file_name"], image))
        stem = record["file_name"].rsplit("/", 1)[-1].rsplit(".", 1)[0]
        for name, data in bundle.items():
            if name == "photos.json":
                continue
            label_stem = name.rsplit("/", 1)[-1].rsplit(".", 1)[0]
            if label_stem == stem:
                again.append((name, data))
    shared = [item for item in bundle.items() if item[0] in ("data.yaml", "classes.txt", "annotations.json", "photos.json")]
    again.extend(shared)
    second, second_photos = _apply(api, create(api, f"{fmt} 재가져오기", task), again,
                                   {"format": fmt, "reviewed": False, "mapping": {}})
    return preview, photos, second, second_photos, bundle


def _jpeg(width, height, orientation):
    image = Image.new("RGB", (width, height), (40, 90, 30))
    image.putpixel((1, 2), (255, 0, 0))
    exif = image.getexif()
    exif[274] = orientation
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def _geometry(photo):
    boxes = []
    for box in photo.get("boxes") or []:
        row = {key: box[key] for key in ("cls", "x", "y", "w", "h")}
        if box.get("rotated"):
            row["rotated"] = {
                key: box["rotated"][key]
                for key in ("cx", "cy", "width", "height", "angle")
                if key in box["rotated"]
            }
            if "direction" in box["rotated"]:
                row["rotated"]["direction"] = box["rotated"]["direction"]
        boxes.append(row)
    return {
        "name": photo["name"],
        "width": photo["width"],
        "height": photo["height"],
        "label": photo.get("label") or photo.get("pendingLabel"),
        "boxes": boxes,
        "maskClasses": photo.get("maskClasses") or [],
    }


def _same_geometry(first, second):
    """Export renames each file, so compare the stored labels, not the file names."""
    def rows(photos):
        found = []
        for photo in photos:
            row = _geometry(photo)
            row.pop("name")
            found.append(row)
        return sorted(found, key=lambda row: json.dumps(row, sort_keys=True, default=str))

    left, right = rows(first), rows(second)
    assert len(left) == len(right)
    for before, after in zip(left, right):
        assert after["label"] == before["label"]
        assert after["maskClasses"] == before["maskClasses"]
        assert len(after["boxes"]) == len(before["boxes"])
        paired = sorted(zip(before["boxes"], after["boxes"]), key=lambda item: item[0]["cls"])
        for old, new in paired:
            assert new["cls"] == old["cls"]
            for key in ("x", "y", "w", "h"):
                assert abs(new[key] - old[key]) < 1, (old, new)
            if "rotated" in old:
                for key in ("cx", "cy", "width", "height", "angle"):
                    assert abs(new["rotated"][key] - old["rotated"][key]) < 1, (old, new)


def test_coco_boxes_and_polygons_round_trip(server):
    _, api = server
    image, empty = png(), png(dot=3)
    polygon = [10, 10, 40, 12, 38, 30, 12, 28]
    entries = [
        ("images/a.png", image),
        ("images/empty.png", empty),
        ("annotations.json", json.dumps({
            "images": [
                dict(id=1, file_name="images/a.png", width=64, height=64),
                dict(id=2, file_name="images/empty.png", width=64, height=64),
            ],
            "categories": [dict(id=1, name="긁힘"), dict(id=2, name="찍힘")],
            "annotations": [
                dict(image_id=1, category_id=1, bbox=[8, 8, 16, 12], segmentation=[]),
                dict(image_id=1, category_id=2, segmentation=[polygon]),
            ],
        }).encode()),
    ]
    preview, photos, second, second_photos, _ = _round_trip(
        api, "detection", "coco", entries, {"images/a.png": image, "images/empty.png": empty},
    )
    assert preview["labelsPerClass"] == {"긁힘": 1, "찍힘": 1}
    assert preview["emptyLabels"] == ["images/empty.png"]
    assert second["labelsPerClass"] == preview["labelsPerClass"]
    _same_geometry(photos, second_photos)


def test_yolo_boxes_and_polygons_round_trip(server):
    _, api = server
    image, empty = png(), png(dot=3)
    entries = [
        ("images/a.png", image),
        ("images/empty.png", empty),
        ("data.yaml", "names:\n- 긁힘\n- 찍힘\n".encode()),
        ("labels/a.txt", b"0 0.5 0.5 0.25 0.25\n1 0.25 0.25 0.46875 0.28125 0.59375 0.1875 0.59375 0.46875 0.1875 0.4375\n"),
        ("labels/empty.txt", b""),
    ]
    preview, photos, second, _, bundle = _round_trip(
        api, "detection", "yolo", entries, {"images/a.png": image, "images/empty.png": empty},
    )
    assert preview["labelsPerClass"] == {"긁힘": 1, "찍힘": 1}
    assert "images/empty.png" in preview["emptyLabels"]
    assert second["labelsPerClass"] == preview["labelsPerClass"]
    text = next(data for name, data in bundle.items() if name.endswith("a.txt"))
    assert b"0 0.5 0.5 0.25 0.25" in text
    assert any(not photo.get("boxes") for photo in photos)


def test_voc_boxes_import_and_have_no_export(server):
    _, api = server
    image, empty = png(), png(dot=3)
    voc_xml = (
        "<annotation><filename>a.png</filename><size><width>64</width><height>64</height></size>"
        "<object><name>긁힘</name><bndbox><xmin>9</xmin><ymin>9</ymin><xmax>24</xmax><ymax>20</ymax></bndbox></object>"
        "</annotation>"
    ).encode()
    project = create(api, "VOC 가져오기", "detection")
    preview, photos = _apply(
        api, project,
        [("images/a.png", image), ("images/empty.png", empty), ("Annotations/a.xml", voc_xml)],
        {"format": "voc", "reviewed": False, "mapping": {}},
    )
    assert preview["labelsPerClass"] == {"긁힘": 1}
    assert "images/empty.png" in preview["emptyLabels"]
    box = next(photo for photo in photos if photo["name"] == "a.png")["boxes"][0]
    assert (box["cls"], box["x"], box["y"], box["w"], box["h"]) == ("긁힘", 8, 8, 16, 12)
    assert api.get(f"/api/v2/projects/{project}/label-exports/voc").status_code == 422


def test_labelme_rectangles_and_polygons_round_trip(server):
    _, api = server
    image, empty = png(), png(dot=3)
    document = {
        "imagePath": "a.png", "imageWidth": 64, "imageHeight": 64,
        "shapes": [
            {"label": "긁힘", "shape_type": "rectangle", "points": [[8, 8], [24, 20]]},
            {"label": "찍힘", "shape_type": "polygon", "points": [[10, 10], [40, 12], [38, 30], [12, 28]]},
        ],
    }
    entries = [
        ("images/a.png", image),
        ("images/empty.png", empty),
        ("images/a.json", json.dumps(document).encode()),
        ("images/empty.json", json.dumps({**document, "imagePath": "empty.png", "shapes": []}).encode()),
    ]
    preview, photos, second, second_photos, _ = _round_trip(
        api, "detection", "labelme", entries, {"images/a.png": image, "images/empty.png": empty},
    )
    assert preview["labelsPerClass"] == {"긁힘": 1, "찍힘": 1}
    assert "images/empty.png" in preview["emptyLabels"]
    assert second["labelsPerClass"] == preview["labelsPerClass"]
    _same_geometry(photos, second_photos)


def test_yolo_oriented_boxes_round_trip(server):
    _, api = server
    image, empty = png(), png(dot=3)
    entries = [
        ("images/a.png", image),
        ("images/empty.png", empty),
        ("data.yaml", "names:\n- 긁힘\n".encode()),
        ("labels/a.txt", b"0 0.1875 0.28125 0.5625 0.28125 0.5625 0.40625 0.1875 0.40625\n"),
        ("labels/empty.txt", b""),
    ]
    preview, photos, second, second_photos, _ = _round_trip(
        api, "detection", "yolo_obb", entries, {"images/a.png": image, "images/empty.png": empty},
    )
    assert preview["labelsPerClass"] == {"긁힘": 1}
    rotated = next(photo for photo in photos if photo["name"] == "a.png")["boxes"][0]["rotated"]
    assert rotated["width"] >= rotated["height"]
    assert second["labelsPerClass"] == {"긁힘": 1}
    _same_geometry(photos, second_photos)


def test_dota_oriented_boxes_round_trip(server):
    _, api = server
    image, empty = png(), png(dot=3)
    entries = [
        ("images/a.png", image),
        ("images/empty.png", empty),
        ("labelTxt/a.txt", "12 18 36 18 36 26 12 26 긁힘 0\n".encode()),
        ("labelTxt/empty.txt", b""),
    ]
    preview, photos, second, second_photos, _ = _round_trip(
        api, "detection", "dota", entries, {"images/a.png": image, "images/empty.png": empty},
    )
    assert preview["labelsPerClass"] == {"긁힘": 1}
    assert "images/empty.png" in preview["emptyLabels"]
    assert second["labelsPerClass"] == {"긁힘": 1}
    _same_geometry(photos, second_photos)


def test_folder_classification_imports_and_has_no_export(server):
    _, api = server
    project = create(api, "폴더 분류", "classification")
    preview, photos = _apply(
        api, project,
        [("긁힘/a.png", png()), ("찍힘/b.png", png(dot=3))],
        {"format": "folders", "reviewed": False, "mapping": {}},
    )
    assert preview["labelsPerClass"] == {"긁힘": 1, "찍힘": 1}
    assert {photo.get("pendingLabel") for photo in photos} == {"긁힘", "찍힘"}
    assert api.get(f"/api/v2/projects/{project}/label-exports/folders").status_code == 422


def test_coco_rle_imports_and_exports_as_crowd(server):
    _, api = server
    image = png()
    entries = [
        ("images/a.png", image),
        ("annotations.json", json.dumps({
            "images": [dict(id=1, file_name="images/a.png", width=64, height=64)],
            "categories": [dict(id=1, name="긁힘")],
            "annotations": [dict(id=1, image_id=1, category_id=1, iscrowd=1,
                                 segmentation={"size": [64, 64], "counts": [0, 64, 4032]})],
        }).encode()),
    ]
    preview, photos, second, second_photos, bundle = _round_trip(
        api, "segmentation", "coco", entries, {"images/a.png": image},
    )
    assert preview["labelsPerClass"] == {"긁힘": 1}
    assert photos[0]["maskClasses"] == ["긁힘"]
    exported = json.loads(bundle["annotations.json"])
    assert exported["annotations"][0]["iscrowd"] == 1
    assert second["labelsPerClass"] == {"긁힘": 1}
    assert second_photos[0]["maskClasses"] == ["긁힘"]


def _stored_classes(api, project):
    return {box["cls"] for photo in api.get(f"/api/v2/projects/{project}/photos").json()["items"]
            for box in photo.get("boxes", [])}


def _refused_then_mapped(api, entries, options, merge, keep):
    """Apply without a mapping is refused; each explicit mapping stores exactly what it says."""
    project = create(api, "같게 보이는 이름표", "detection")
    preview = _post(api, project, entries, options)
    assert preview.status_code == 200, preview.text
    body = preview.json()["preview"]
    refused = _post(api, project, entries, {**options, "previewToken": body["previewToken"]})
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "label_spellings"
    assert refused.json()["message"].startswith("같게 보이는 이름표가 있어 가져오지 않았습니다.")
    assert api.get(f"/api/v2/projects/{project}/photos").json()["items"] == []
    stored = []
    for mapping in (merge, keep):
        target = create(api, "같게 보이는 이름표 매핑", "detection")
        mapped = {**options, "mapping": mapping}
        again = _post(api, target, entries, mapped)
        assert again.status_code == 200, again.text
        applied = _post(api, target, entries, {**mapped, "previewToken": again.json()["preview"]["previewToken"]})
        assert applied.status_code == 200, applied.text
        stored.append(_stored_classes(api, target))
    return body, stored


def test_class_names_that_differ_only_by_spaces_stay_distinct(server):
    _, api = server
    entries = [
        ("images/a.png", png()),
        ("images/b.png", png(dot=3)),
        ("data.yaml", "names:\n- 긁힘\n- '긁힘 '\n".encode()),
        ("labels/a.txt", b"0 0.5 0.5 0.2 0.2\n"),
        ("labels/b.txt", b"1 0.4 0.4 0.2 0.2\n"),
    ]
    options = {"format": "yolo", "reviewed": False, "mapping": {}}
    body, (merged, kept) = _refused_then_mapped(
        api, entries, options, merge={"긁힘 ": "긁힘"}, keep={"긁힘 ": "표면 긁힘"})
    # The file named two classes. The preview counts each spelling and lists both as look-alikes.
    assert body["sourceLabelsPerClass"] == {"긁힘": 1, "긁힘 ": 1}, body["sourceLabelsPerClass"]
    assert body["classCollisions"] == {"긁힘": "긁힘 ", "긁힘 ": "긁힘"}
    assert merged == {"긁힘"}
    assert kept == {"긁힘", "표면 긁힘"}


def test_class_names_that_differ_only_by_case_stay_distinct(server):
    _, api = server
    entries = [
        ("images/a.png", png()),
        ("images/b.png", png(dot=3)),
        ("classes.txt", b"Scratch\nscratch\n"),
        ("labels/a.txt", b"0 0.5 0.5 0.2 0.2\n"),
        ("labels/b.txt", b"1 0.4 0.4 0.2 0.2\n"),
    ]
    options = {"format": "yolo", "reviewed": False, "mapping": {}}
    body, (merged, kept) = _refused_then_mapped(
        api, entries, options, merge={"scratch": "Scratch"}, keep={"scratch": "표면"})
    assert body["sourceLabelsPerClass"] == {"Scratch": 1, "scratch": 1}, body["sourceLabelsPerClass"]
    assert body["classCollisions"] == {"Scratch": "scratch", "scratch": "Scratch"}
    assert merged == {"Scratch"}
    assert kept == {"Scratch", "표면"}


def test_label_import_refuses_exif_orientation_instead_of_moving_boxes(server):
    _, api = server
    project = create(api, "방향", "detection")
    entries = [
        ("images/a.jpg", _jpeg(80, 40, 6)),
        ("data.yaml", "names:\n- 긁힘\n".encode()),
        ("labels/a.txt", b"0 0.5 0.5 0.2 0.2\n"),
    ]
    preview = _post(api, project, entries, {"format": "yolo", "reviewed": False, "mapping": {}})
    assert preview.status_code == 422, preview.text
    assert preview.json()["code"] == "invalid_labels"
    assert preview.json()["details"]["relativePath"] == "images/a.jpg"
    assert api.get(f"/api/v2/projects/{project}/photos").json()["items"] == []


def test_folder_import_stores_the_upright_size_of_an_exif_photo(server):
    _, api = server
    project = create(api, "폴더 방향", "classification")
    body, photos = _apply(
        api, project,
        [("긁힘/a.jpg", _jpeg(80, 40, 6))],
        {"format": "folders", "reviewed": False, "mapping": {}},
    )
    assert body["labelsPerClass"] == {"긁힘": 1}
    photo = photos[0]
    assert (photo["width"], photo["height"], photo.get("pendingLabel")) == (40, 80, "긁힘")


def test_size_written_in_the_label_file_must_match_the_image(server):
    _, api = server
    project = create(api, "크기", "detection")
    doc = {
        "images": [dict(id=1, file_name="images/a.png", width=32, height=32)],
        "categories": [dict(id=1, name="긁힘")],
        "annotations": [dict(image_id=1, category_id=1, bbox=[1, 1, 4, 4])],
    }
    preview = _post(
        api, project,
        [("images/a.png", png()), ("annotations.json", json.dumps(doc).encode())],
        {"format": "coco", "reviewed": False, "mapping": {}},
    )
    assert preview.status_code == 422, preview.text
    assert preview.json()["code"] == "invalid_labels"
    assert api.get(f"/api/v2/projects/{project}/photos").json()["items"] == []


def test_boxes_outside_the_image_and_zero_area_boxes_are_not_stored(server):
    _, api = server
    project = create(api, "밖", "detection")
    entries = [
        ("images/a.png", png()),
        ("images/b.png", png(dot=3)),
        ("classes.txt", "긁힘".encode()),
        ("labels/a.txt", b"0 1.5 1.5 0.2 0.2\n"),
        ("labels/b.txt", b"0 0.5 0.5 0 0.2\n"),
    ]
    body, photos = _apply(api, project, entries, {"format": "yolo", "reviewed": False, "mapping": {}})
    assert set(body["boxesOutsideImage"]) == {"images/a.png", "images/b.png"}
    assert body["boxesDropped"] == 2
    assert body["labelsPerClass"] == {}
    assert all(not photo.get("boxes") for photo in photos)


def test_duplicate_image_names_in_different_folders_are_not_paired(server):
    _, api = server
    project = create(api, "같은 이름", "detection")
    entries = [
        ("lot-a/a.png", png()),
        ("lot-b/a.png", png(dot=3)),
        ("classes.txt", "긁힘".encode()),
        ("labels/a.txt", b"0 0.5 0.5 0.2 0.2\n"),
    ]
    preview = _post(api, project, entries, {"format": "yolo", "reviewed": False, "mapping": {}})
    assert preview.status_code == 200, preview.text
    body = preview.json()["preview"]
    assert body["matchedPhotos"] == 0
    assert body["labelsPerClass"] == {}
    assert "labels/a.txt" in body["unmatchedFiles"]


def test_korean_and_unicode_names_survive_import(server):
    _, api = server
    project = create(api, "한글", "detection")
    name = "표면/긁힘 (A+) #1"
    filename = "사진 가.png"
    entries = [
        (f"images/{filename}", png()),
        ("data.yaml", "names:\n- '표면/긁힘 (A+) #1'\n".encode()),
        ("labels/사진 가.txt", "0 0.5 0.5 0.2 0.2\n".encode()),
    ]
    body, photos = _apply(api, project, entries, {"format": "yolo", "reviewed": False, "mapping": {}})
    assert body["labelsPerClass"] == {name: 1}
    assert photos[0]["name"] == filename
    assert photos[0]["boxes"][0]["cls"] == name


def test_a_label_without_an_image_and_an_image_without_a_label_are_listed(server):
    _, api = server
    project = create(api, "짝", "detection")
    entries = [
        ("images/a.png", png()),
        ("images/b.png", png(dot=3)),
        ("classes.txt", "긁힘".encode()),
        ("labels/a.txt", b"0 0.5 0.5 0.2 0.2\n"),
        ("labels/missing.txt", b"0 0.5 0.5 0.2 0.2\n"),
    ]
    preview = _post(api, project, entries, {"format": "yolo", "reviewed": False, "mapping": {}})
    assert preview.status_code == 200, preview.text
    body = preview.json()["preview"]
    assert body["matchedPhotos"] == 1
    assert "images/b.png" in body["emptyLabels"]
    assert "labels/missing.txt" in body["unmatchedFiles"]


def test_a_label_file_over_the_per_file_limit_is_refused(server, monkeypatch):
    from backend.api.v2 import routes

    monkeypatch.setattr(routes, "MAX_FILE_BYTES", 32)
    _, api = server
    project = create(api, "큰 파일", "detection")
    entries = [
        ("images/a.png", png()),
        ("classes.txt", "긁힘".encode()),
        ("labels/a.txt", b"0 0.5 0.5 0.2 0.2\n" + b" " * 64),
    ]
    preview = _post(api, project, entries, {"format": "yolo", "reviewed": False, "mapping": {}})
    assert preview.status_code == 422, preview.text
    assert preview.json()["details"]["reason"] == "file_too_large"
    assert api.get(f"/api/v2/projects/{project}/photos").json()["items"] == []


def test_photo_info_csv_does_not_set_a_class(server):
    _, api = server
    project = create(api, "표", "classification")
    imported = api.post(
        f"/api/v2/projects/{project}/imports",
        files=[("files", ("a.png", png()))],
        data={"relativePaths": ["긁힘/a.png"]},
    )
    assert imported.status_code == 202, imported.text
    from backend.tests.test_api_v2 import wait

    assert wait(api, project, imported.json()["id"])["state"] == "done"
    table = "파일,분류\na.png,찍힘\n".encode()
    response = api.post(f"/api/v2/projects/{project}/photo-organize/csv", files={"file": ("classes.csv", table)})
    assert response.status_code == 422, response.text
    photo = api.get(f"/api/v2/projects/{project}/photos").json()["items"][0]
    assert photo.get("label") in (None, "긁힘")
    assert photo.get("pendingLabel") in (None, "긁힘")


def test_cvat_xml_is_not_a_supported_import(server):
    _, api = server
    project = create(api, "CVAT", "detection")
    cvat = """<?xml version="1.0"?><annotations><image name="a.png" width="64" height="64">
<box label="긁힘" xtl="8" ytl="8" xbr="24" ybr="20"/></image></annotations>""".encode()
    preview = _post(api, project, [("images/a.png", png()), ("annotations.xml", cvat)],
                    {"format": "voc", "reviewed": False, "mapping": {}})
    assert preview.status_code == 422, preview.text
    assert preview.json()["code"] == "invalid_labels"
    assert api.get(f"/api/v2/projects/{project}/photos").json()["items"] == []


def test_label_studio_json_is_not_stored_as_an_unlabeled_photo(server):
    _, api = server
    project = create(api, "Label Studio", "detection")
    studio = json.dumps([{
        "data": {"image": "a.png"},
        "annotations": [{"result": [{"value": {"x": 12.5, "y": 12.5, "width": 25, "height": 25,
                                               "rectanglelabels": ["긁힘"]},
                                     "type": "rectanglelabels"}]}],
    }]).encode()
    preview = _post(api, project, [("images/a.png", png()), ("export.json", studio)],
                    {"format": "coco", "reviewed": False, "mapping": {}})
    assert preview.status_code in (200, 422), preview.text
    if preview.status_code == 422:
        assert preview.json()["code"] == "invalid_labels"
        return
    body = preview.json()["preview"]
    assert body["labelsPerClass"] == {"긁힘": 1}, body
    assert "export.json" not in body["unmatchedFiles"]


REFUSAL = "이 형식은 지원하지 않습니다. 해당 도구에서 COCO 또는 YOLO로 내보낸 뒤 그 파일을 가져오십시오."
STUDIO = json.dumps([{
    "data": {"image": "a.png"},
    "annotations": [{"result": [{"value": {"x": 12.5, "y": 12.5, "width": 25, "height": 25,
                                           "rectanglelabels": ["긁힘"]},
                                 "type": "rectanglelabels"}]}],
}]).encode()
STUDIO_MIN = json.dumps([{
    "image": "/data/upload/1/a.png", "id": 1,
    "label": [{"x": 12.5, "y": 12.5, "width": 25, "height": 25, "rotation": 0,
               "rectanglelabels": ["긁힘"], "original_width": 64, "original_height": 64}],
}]).encode()
CVAT = """<?xml version="1.0"?><annotations><version>1.1</version><image id="0" name="a.png" width="64" height="64">
<box label="긁힘" xtl="8" ytl="8" xbr="24" ybr="20"/></image></annotations>""".encode()


@pytest.mark.parametrize("name,data", [("export.json", STUDIO), ("export-min.json", STUDIO_MIN), ("annotations.xml", CVAT)])
@pytest.mark.parametrize("fmt", ["coco", "voc", "yolo", "labelme", "dota"])
def test_label_studio_and_cvat_files_are_refused_in_one_sentence_for_every_format(server, fmt, name, data):
    _, api = server
    project = create(api, "지원하지 않는 형식", "detection")
    entries = [("images/a.png", png()), (name, data)]
    if fmt == "yolo":
        entries.append(("classes.txt", "긁힘\n".encode()))
    preview = _post(api, project, entries, {"format": fmt, "reviewed": False, "mapping": {}})
    assert preview.status_code == 422, preview.text
    assert preview.json()["code"] == "invalid_labels"
    assert preview.json()["message"] == REFUSAL
    assert preview.json()["details"]["reason"] == "unsupported_format"
    assert api.get(f"/api/v2/projects/{project}/photos").json()["items"] == []


def test_coco_labelme_and_voc_files_are_not_taken_for_label_studio_or_cvat(server):
    _, api = server
    project = create(api, "지원하는 형식", "detection")
    labelme = json.dumps({"imagePath": "a.png", "imageWidth": 64, "imageHeight": 64, "shapes": [
        {"label": "긁힘", "shape_type": "rectangle", "points": [[8, 8], [24, 20]]}]}).encode()
    preview = _post(api, project, [("images/a.png", png()), ("images/a.json", labelme)],
                    {"format": "labelme", "reviewed": False, "mapping": {}})
    assert preview.status_code == 200, preview.text
    assert preview.json()["preview"]["labelsPerClass"] == {"긁힘": 1}
    voc = """<annotation><filename>a.png</filename><size><width>64</width><height>64</height></size>
<object><name>긁힘</name><bndbox><xmin>9</xmin><ymin>9</ymin><xmax>24</xmax><ymax>20</ymax></bndbox></object>
</annotation>""".encode()
    preview = _post(api, project, [("images/a.png", png()), ("Annotations/a.xml", voc)],
                    {"format": "voc", "reviewed": False, "mapping": {}})
    assert preview.status_code == 200, preview.text
    assert preview.json()["preview"]["labelsPerClass"] == {"긁힘": 1}


def test_unicode_lookalike_class_names_stay_distinct_until_mapped(server):
    _, api = server
    composed = "긁힘"
    decomposed = unicodedata.normalize("NFD", composed)
    full, half = "찍힘Ａ", "찍힘A"
    assert composed != decomposed and full != half
    entries = [
        ("images/a.png", png()),
        ("images/b.png", png(dot=3)),
        ("images/c.png", png(dot=5)),
        ("images/d.png", png(dot=7)),
        ("classes.txt", "\n".join((composed, decomposed, full, half)).encode()),
        ("labels/a.txt", b"0 0.5 0.5 0.2 0.2\n"),
        ("labels/b.txt", b"1 0.4 0.4 0.2 0.2\n"),
        ("labels/c.txt", b"2 0.3 0.3 0.2 0.2\n"),
        ("labels/d.txt", b"3 0.6 0.6 0.2 0.2\n"),
    ]
    options = {"format": "yolo", "reviewed": False, "mapping": {}}
    body, (merged, kept) = _refused_then_mapped(
        api, entries, options,
        merge={decomposed: composed, full: half},
        keep={decomposed: "긁힘 자국", full: "찍힘 전각"})
    assert body["sourceLabelsPerClass"] == {composed: 1, decomposed: 1, full: 1, half: 1}
    assert body["classCollisions"] == {composed: decomposed, decomposed: composed, full: half, half: full}
    assert merged == {composed, half}
    assert kept == {composed, "긁힘 자국", half, "찍힘 전각"}


def test_a_lookalike_of_an_existing_class_must_be_mapped_but_the_same_name_joins_it(server):
    _, api = server
    project = create(api, "기존 이름표", "detection")
    _apply(api, project, [("images/a.png", png()), ("classes.txt", "Scratch\n".encode()),
                          ("labels/a.txt", b"0 0.5 0.5 0.2 0.2\n")],
           {"format": "yolo", "reviewed": False, "mapping": {}})
    entries = [("images/b.png", png(dot=3)), ("images/c.png", png(dot=5)),
               ("classes.txt", "Scratch\nＳｃｒａｔｃｈ \n".encode()),
               ("labels/b.txt", b"0 0.5 0.5 0.2 0.2\n"), ("labels/c.txt", b"1 0.4 0.4 0.2 0.2\n")]
    options = {"format": "yolo", "reviewed": False, "mapping": {}}
    preview = _post(api, project, entries, options)
    assert preview.status_code == 200, preview.text
    body = preview.json()["preview"]
    assert body["classCollisions"] == {"Scratch": "Scratch", "Ｓｃｒａｔｃｈ ": "Scratch"}
    refused = _post(api, project, entries, {**options, "previewToken": body["previewToken"]})
    assert refused.status_code == 422, refused.text
    assert "‘Ｓｃｒａｔｃｈ·’ 1개" in refused.json()["message"]
    mapped = {**options, "mapping": {"Ｓｃｒａｔｃｈ ": "Scratch"}}
    again = _post(api, project, entries, mapped).json()["preview"]
    assert again["classCollisions"] == {"Scratch": "Scratch", "Ｓｃｒａｔｃｈ ": "Scratch"}
    applied = _post(api, project, entries, {**mapped, "previewToken": again["previewToken"]})
    assert applied.status_code == 200, applied.text
    assert _stored_classes(api, project) == {"Scratch"}


def test_a_name_on_a_skipped_duplicate_photo_is_still_checked(server):
    _, api = server
    project = create(api, "중복 이름 검사", "detection")
    entries = [("images/a.png", png()), ("images/b.png", png()),
               ("classes.txt", "긁힘\a\n".encode()),
               ("labels/a.txt", b"0 0.5 0.5 0.2 0.2\n"), ("labels/b.txt", b"0 0.5 0.5 0.2 0.2\n")]
    preview = _post(api, project, entries, {"format": "yolo", "reviewed": False, "mapping": {}})
    assert preview.status_code == 422, preview.text
    assert preview.json()["code"] == "invalid_label"
