"""Label import from other tools: pairing label records with photos by file name, and counting each problem once."""

import json

from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_api_v2_label_exchange import upload


def coco(names, size=(64, 64)):
    return json.dumps({
        "images": [dict(id=i, file_name=name, width=size[0], height=size[1]) for i, name in enumerate(names)],
        "categories": [dict(id=1, name="scratch")],
        "annotations": [dict(id=i, image_id=i, category_id=1, bbox=[4, 4, 20, 10]) for i in range(len(names))],
    }).encode()


def test_coco_written_on_another_disk_pairs_by_file_name_and_imports_boxes(server):  # noqa: F811
    _, api = server
    project = create(api, "다른 도구", "detection")
    photos = [(f"images/part_{i}.png", png(dot=i + 1)) for i in range(3)]
    names = ["/home/someone/export/part_0.png", "C:\\data\\set\\part_1.png", "other/dir/part_2.png"]
    entries = [*photos, ("annotations.json", coco(names))]
    preview = upload(api, project, entries, format="coco", reviewed=True)
    assert preview.status_code == 200, preview.text
    report = preview.json()["preview"]
    assert report["photos"] == 3 and report["matchedPhotos"] == 3
    assert report["labelsPerClass"] == {"scratch": 3}
    assert report["unmatchedFiles"] == [] and report["emptyLabels"] == []
    applied = upload(api, project, entries, format="coco", reviewed=True, previewToken=report["previewToken"])
    assert applied.json()["job"]["state"] == "done"
    items = api.get(f"/api/v2/projects/{project}/photos").json()["items"]
    assert len(items) == 3 and all(p["reviewed"] and p["boxes"] for p in items)


def test_unmatched_records_and_photos_are_each_counted_once(server):  # noqa: F811
    _, api = server
    project = create(api, "짝 없음", "detection")
    photos = [(f"images/a{i}.png", png(dot=i + 1)) for i in range(3)]
    entries = [*photos, ("annotations.json", coco([f"export/b{i}.png" for i in range(3)]))]
    report = upload(api, project, entries, format="coco", reviewed=True).json()["preview"]
    assert report["photos"] == 3 and report["matchedPhotos"] == 0
    assert report["labelsPerClass"] == {}
    # The three label records name photos that were not uploaded; the three photos have no label. Neither is doubled.
    assert report["unmatchedFiles"] == ["export/b0.png", "export/b1.png", "export/b2.png"]
    assert report["emptyLabels"] == ["images/a0.png", "images/a1.png", "images/a2.png"]


def test_a_name_shared_by_two_photos_is_not_guessed(server):  # noqa: F811
    _, api = server
    project = create(api, "같은 이름", "detection")
    entries = [("line1/a.png", png(dot=1)), ("line2/a.png", png(dot=2)), ("labels.json", coco(["elsewhere/a.png"]))]
    report = upload(api, project, entries, format="coco", reviewed=True).json()["preview"]
    assert report["matchedPhotos"] == 0
    assert report["unmatchedFiles"] == ["elsewhere/a.png"]


def test_yolo_label_in_an_unrelated_folder_pairs_with_the_one_photo_of_that_stem(server):  # noqa: F811
    _, api = server
    project = create(api, "욜로", "detection")
    entries = [("photos/a.png", png(dot=1)), ("photos/b.png", png(dot=2)), ("classes.txt", b"scratch"),
               ("exported/ann/a.txt", b"0 0.5 0.5 0.25 0.25\n"), ("exported/ann/zz.txt", b"0 0.5 0.5 0.25 0.25\n")]
    report = upload(api, project, entries, format="yolo", reviewed=False).json()["preview"]
    assert report["matchedPhotos"] == 1 and report["labelsPerClass"] == {"scratch": 1}
    assert report["unmatchedFiles"] == ["exported/ann/zz.txt"]
    assert report["emptyLabels"] == ["photos/b.png"]
