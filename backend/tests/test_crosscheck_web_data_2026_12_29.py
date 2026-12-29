"""Photo and label page contracts."""
import json
import os
import time

import pytest

from backend.tests.test_api_v2 import create, imported, photos, png, server  # noqa: F401
from backend.tests.test_api_v2_label_exchange import upload
from backend.tests.test_v2_photo_organize import csv_upload, search


def exchange(api, pid, entries, **options):
    preview = upload(api, pid, entries, reviewed=True, **options)
    if preview.status_code == 422:
        return None
    assert preview.status_code == 200, preview.text
    report = preview.json()["preview"]
    apply = upload(api, pid, entries, reviewed=True, previewToken=report["previewToken"], **options)
    if apply.status_code == 422:
        return None
    assert apply.status_code == 200, apply.text
    return photos(api, pid)["items"]


def test_voc_crossed_names(server):
    _, api = server
    pid = create(api, "교차한 사진 이름", "detection")
    entries = [
        ("a.png", png()), ("b.png", png(dot=5)),
        ("a.xml", b"<annotation><filename>b.png</filename><object><name>scratch</name>"
         b"<bndbox><xmin>1</xmin><ymin>2</ymin><xmax>20</xmax><ymax>30</ymax></bndbox></object></annotation>"),
        ("b.xml", b"<annotation><filename>a.png</filename></annotation>"),
    ]
    response = upload(api, pid, entries, format="voc", reviewed=True, reviewEmpty=True, mapping={"scratch": "긁힘"})
    assert response.status_code == 422
    assert all(name in response.json()["message"] for name in ("a.xml", "a.png", "b.png"))
    assert not photos(api, pid)["items"]
    for xml in ("b.xml", "old.xml"):
        pid = create(api, xml, "detection")
        assert exchange(api, pid, [entries[1], (xml, entries[2][1].replace(b"b.png", b"old.png") if xml == "b.xml" else entries[2][1])], format="voc", mapping={"scratch": "긁힘"})


@pytest.mark.parametrize(("xml", "inner", "other", "expected"), [
    ("ann/0001.xml", "0007.png", False, "unmatched"),
    ("ann/0001.xml", None, False, "paired"),
    ("ann/0001.xml", "0007.png", True, "conflict"),
    ("images_b/0001.xml", "0007.png", False, "paired"),
])
def test_voc_folder_and_inner_name(server, xml, inner, other, expected):
    _, api = server
    pid = create(api, "이름과 위치", "detection")
    filename = f"<filename>{inner}</filename>" if inner else ""
    record = (f"<annotation>{filename}<object><name>scratch</name><bndbox>"
              "<xmin>1</xmin><ymin>2</ymin><xmax>20</xmax><ymax>30</ymax></bndbox></object></annotation>")
    entries = [("images_b/0001.png", png()), (xml, record.encode())]
    if other:
        entries.append(("images_b/0007.png", png(dot=5)))
    options = dict(format="voc", reviewed=True, reviewEmpty=True, mapping={"scratch": "긁힘"})
    response = upload(api, pid, entries, **options)
    if expected == "conflict":
        assert response.status_code == 422
        assert all(name in response.json()["message"] for name in (xml, "0001.png", "0007.png"))
        assert not photos(api, pid)["items"]
        return
    assert response.status_code == 200, response.text
    preview = response.json()["preview"]
    paired = expected == "paired"
    assert preview["unmatchedFiles"] == ([] if paired else [xml])
    assert preview["matchedPhotos"] == preview["reviewedPhotos"] == int(paired)
    result = upload(api, pid, entries, **options, previewToken=preview["previewToken"])
    assert result.status_code == 200, result.text
    photo, = photos(api, pid)["items"]
    assert bool(photo.get("boxes")) is paired and bool(photo.get("reviewed")) is paired


def test_coco_repeated_category_id(server):
    _, api = server
    pid = create(api, "중복 번호", "detection")
    doc = dict(images=[dict(id=1, file_name="a.png", width=64, height=64)],
               categories=[dict(id=1, name="crack"), dict(id=1, name="dust")],
               annotations=[dict(id=1, image_id=1, category_id=1, bbox=[1, 2, 20, 30])])
    def preview():
        return upload(api, pid, [("a.png", png()), ("a.json", json.dumps(doc).encode())],
                      format="coco", reviewed=True, mapping={"dust": "먼지"})

    result = preview()
    assert result.status_code == 422
    assert all(word in result.json()["message"] for word in ("1", "crack", "dust"))
    assert not photos(api, pid)["items"]
    doc["categories"][0]["name"] = "dust"
    assert preview().status_code == 200


@pytest.mark.parametrize("fmt", ["yolo", "yolo_obb"])
@pytest.mark.parametrize("second", ["1", "'01'"])
def test_yaml_category_conflict(server, fmt, second):
    _, api = server
    pid = create(api, "번호", "detection")
    entries = [("a.png", png()), ("data.yaml", f"names: {{1: crack, {second}: dust}}".encode())]
    response = upload(api, pid, entries, format=fmt, reviewed=True)
    assert response.status_code == 422
    assert all(word in response.json()["message"] for word in ("1", "crack", "dust"))


def test_csv_new_match(server):
    _, api = server
    pid = create(api, "미리보기 뒤 추가")
    imported(api, pid, labels=("A",), per_label=1)
    text = "파일,태그\nA-0.png,처음\nB-0.png,나중\n"
    before = csv_upload(api, pid, text).json()
    assert before["matched"] == 1 and before["problems"][0]["reason"] == "not_found"
    imported(api, pid, labels=("B",), per_label=1, offset=5)
    assert len(photos(api, pid)["items"]) == 2
    result = csv_upload(api, pid, text, apply_=True, token=before["previewToken"])
    assert result.status_code == 409 and result.json()["code"] == "csv_preview_changed"
    assert search(api, pid, tags=["나중"])["matched"] == 0
    assert search(api, pid, tags=["처음"])["matched"] == 0


@pytest.mark.parametrize("task", ["anomaly", "classification", "detection", "segmentation"])
def test_group_key_stale_write(server, task):
    _, api = server
    pid = create(api, "부품 묶음", task)
    imported(api, pid, labels=("good", "defect"), per_label=6)
    row = photos(api, pid)["items"][0]
    path = f"/api/v2/projects/{pid}/photos/{row['id']}"
    first = api.patch(path, json={"groupKey": "앞", "expectedGroupKey": None, "revision": row.get("revision", 0)})
    assert first.status_code == 200 and first.json()["photo"]["groupKey"] == "앞", first.text
    second = api.patch(path, json={"groupKey": "뒤", "expectedGroupKey": None, "revision": row.get("revision", 0)})
    now = next(p for p in photos(api, pid)["items"] if p["id"] == row["id"])
    assert second.status_code == 409 and now["groupKey"] == "앞"
    assert second.json()["details"]["groupKey"] == "앞"
    assert now.get("revision", 0) == row.get("revision", 0)
    assert api.patch(path, json={"groupKey": "뒤"}).status_code == 200
    assert api.patch(path, json={"groupKey": None, "expectedGroupKey": "뒤"}).status_code == 200


def test_csv_tag_limit(server):
    _, api = server
    pid = create(api, "태그 한도")
    imported(api, pid, labels=("A",), per_label=1)
    text = "파일,태그\nA-0.png," + ";".join(str(n) for n in range(51)) + "\n"
    preview = csv_upload(api, pid, text)
    assert preview.status_code == 200
    assert preview.json()["matched"] == 0
    assert preview.json()["problems"][0]["reason"] == "too_many_tags"
    first = text.replace(";49;50", "")
    token = csv_upload(api, pid, first).json()["previewToken"]
    assert csv_upload(api, pid, first, apply_=True, token=token).status_code == 200
    extra = "파일,태그\nA-0.png,49;0\nA-0.png,50\nA-0.png,49\n"
    result = csv_upload(api, pid, extra).json()
    assert result["matched"] == 2 and result["matchedPhotos"] == 1
    assert result["problems"] == [{"name": "A-0.png", "line": 3, "reason": "too_many_tags"}]
    assert csv_upload(api, pid, extra.replace("49", "51"), apply_=True, token=result["previewToken"]).status_code == 409
    assert csv_upload(api, pid, extra, apply_=True, token=result["previewToken"]).status_code == 200


def test_csv_ten_thousand_rows(server):
    _, api = server
    pid = create(api, "긴 파일")
    imported(api, pid, labels=("A",), per_label=1)
    text = "파일,카메라,태그\n" + "".join(f"A-0.png,{i},표시\n" for i in range(10000))
    load = os.getloadavg()[0]
    start = time.perf_counter()
    preview = csv_upload(api, pid, text).json()
    assert preview["matched"] == 10000 and preview["matchedPhotos"] == 1
    assert csv_upload(api, pid, text, apply_=True, token=preview["previewToken"]).status_code == 200
    elapsed = time.perf_counter() - start
    print(f"CSV 10000 preview + apply: {elapsed:.3f}s load={load}")
    assert elapsed < 3


def test_rotated_web_boxes_pass_server_validation():
    """Exercise the web geometry against the real server validators at both extreme aspect ratios."""
    import subprocess
    from pathlib import Path

    from backend.api.v2 import detection

    domain = Path(__file__).resolve().parents[2] / "web/src/domain"
    source = (domain / "rotated.ts").read_text(encoding="utf-8")
    program = source.replace("from './boxes'", "from './boxes.ts'") + """
let seed = 1234;
const random = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 2**32;
for (const [width,height] of [[1024,768],[100000,100],[100,100000]]) {
  const size = {width,height};
  for (let i=0; i<500; i++) {
    const r = {cx: i%2 ? 0 : width, cy: i%3 ? height : 0,
      width: 2 + width*random(), height: 2 + height*random(), angle:0, direction:true};
    const rotated = setAngle(r, [89.9999, -90.0001, 0.00051][i] ?? random()*720-360, size);
    console.log(JSON.stringify([size, {id:'1', cls:'A', rotated, ...serverEnvelope(rotated,size)}]));
  }
}
"""
    result = subprocess.run(["node", "--input-type=module-typescript", "-"], input=program, cwd=domain,
                            text=True, capture_output=True, timeout=30, check=True)
    cases = result.stdout.splitlines()
    assert len(cases) == 1500
    for line in cases:
        size, raw = json.loads(line)
        detection.validate_boxes(size, [detection.Box.model_validate(raw)], {"A"})
