import io
import json
import zipfile

import pytest

from backend.tests.folder_admin import admin_client
from backend.tests.test_api_v2 import create, png, server


def upload(api, project, entries, **options):
    return api.post(f"/api/v2/projects/{project}/label-imports",
                    params={"options": json.dumps(options)},
                    files=[("files", (path.rsplit("/", 1)[-1], data)) for path, data in entries],
                    data={"relativePaths": [path for path, _ in entries]})


@pytest.mark.parametrize(("spec","task","sidecar","expected"), [
    ("yolo", "detection", [("data.yaml", b"names: [scratch]"), ("labels/a.txt", b"0 0.5 0.5 0.5 0.5\n")], "boxes"),
    ("voc", "detection", [("images/a.xml", b"<annotation><object><name>scratch</name><bndbox><xmin>1</xmin><ymin>2</ymin><xmax>20</xmax><ymax>30</ymax></bndbox></object></annotation>")], "boxes"),
    ("folders", "classification", [], "pendingLabel"),
    ("coco", "segmentation", [("a.json", json.dumps({
        "images":[dict(id=1,file_name="images/a.png",width=64,height=64)],
        "annotations":[dict(image_id=1,category_id=1,segmentation=dict(size=[64,64],counts=[64,8,4024]))],
        "categories":[dict(id=1,name="scratch")]
    }).encode())], "maskClasses"),
])
def test_preview_apply_and_export(server,spec,task,sidecar,expected):
    _, api = server
    project = create(api, spec, task)
    root = f"/api/v2/projects/{project}"
    path = "scratch/a.png" if spec == "folders" else "images/a.png"
    entries = [(path,png()), *sidecar]
    options = dict(format=spec, reviewed=False, mapping={"scratch":"흠집"})
    preview = upload(api,project,entries,**options)
    assert preview.status_code == 200, preview.text
    report = preview.json()["preview"]
    assert report["labelsPerClass"] == {"흠집": 1}
    assert api.get(root+"/photos").json()["items"] == []
    assert upload(api,project,entries,**options,previewToken="old").json()["code"] == "preview_changed"
    applied = upload(api,project,entries,**options,previewToken=report["previewToken"])
    assert applied.status_code == 200, applied.text
    assert applied.json()["job"]["state"] == "done"
    photo, = api.get(root+"/photos").json()["items"]
    assert photo["labelSource"] == spec and photo["reviewed"] is False and photo[expected]
    for export in ("coco","yolo"):
        answer = api.get(root+f"/label-exports/{export}")
        with zipfile.ZipFile(io.BytesIO(answer.content)) as archive:
            assert json.loads(archive.read("photos.json"))[0]["photoId"] == photo["id"]
            if task == "segmentation" and export == "coco":
                assert json.loads(archive.read("annotations.json"))["annotations"][0]["segmentation"]["counts"] == [64,8,4024]


def test_preview_paths_cancel_and_bounds(server):
    _,api = server
    project = create(api,"refusals","detection")
    root = f"/api/v2/projects/{project}"
    assert upload(api,project,[("../a.png",png())],format="folders",reviewed=True).json()["code"] == "invalid_path"
    jid = api.post(root+"/imports/reserve").json()["id"]
    assert api.post(root+f"/jobs/{jid}/cancel").json()["state"] == "stopped"
    assert upload(api,project,[("a.png",png())],format="folders",reviewed=True,jobId=jid).json()["code"] == "import_cancelled"
    result = upload(api,project,[("a.png",png()),("classes.txt",b"scratch"),("a.txt",b"0 -1 -1 1 1")],format="yolo",reviewed=True)
    assert result.json()["preview"]["boxesOutsideImage"] == ["a.png"]


def test_preview_collisions_only_compare_saved_project_labels(server):
    _, api = server
    project = create(api, "이름표 충돌")
    entries = [("scratch/a.png", png()), ("scratch/b.png", png(dot=3))]
    # As copies: a photo that is there already keeps its label, and then no name would be compared.
    options = dict(format="folders", reviewed=True, mapping={"scratch": "흠집"}, duplicatePolicy="add")
    preview = upload(api, project, entries, **options).json()["preview"]
    assert preview["classCollisions"] == {}
    assert upload(api, project, entries, **options, previewToken=preview["previewToken"]).status_code == 200
    preview = upload(api, project, entries, **options).json()["preview"]
    assert preview["classCollisions"] == {"scratch": "흠집"}
    # The original name is already in the project, but this input no longer maps to it.
    renamed = [("흠집/c.png", png(dot=7))]
    for target in (None, "표면" * 50):
        options["mapping"] = {"흠집": target}
        preview = upload(api, project, renamed, **options).json()["preview"]
        assert preview["classCollisions"] == {}
        assert preview["labelsPerClass"] == ({} if target is None else {target: 1})
    options["mapping"] = {"흠집": "표면" * 50 + "부"}
    assert upload(api, project, renamed, **options).json()["code"] == "invalid_label"


def test_staged_upload_scope_options_expiry_and_retry(server, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from backend.api.v2 import label_exchange

    _, api = server
    pid = create(api, "staged")
    other = create(api, "other")
    base = f"/api/v2/projects/{pid}"
    options = dict(format="folders", reviewed=False)
    entries = [("scratch/a.png", png())]
    preview = upload(api, pid, entries, **options).json()["preview"]
    body = dict(options, previewToken=preview["previewToken"])
    url = base + "/label-imports/apply"
    assert api.post(f"/api/v2/projects/{other}/label-imports/apply", json=body).json()["code"] == "preview_expired"
    assert upload(api, other, entries, **body).json()["code"] == "preview_changed"
    assert api.post(url, json=dict(body, mapping={"scratch": "new"})).json()["code"] == "preview_changed"
    assert api.post(url, json=dict(body, previewToken="../fake")).status_code == 422
    with monkeypatch.context() as patch:
        patch.setattr(label_exchange, "STAGE_SECONDS", 0)
        assert api.post(url, json=body).json()["code"] == "preview_expired"
    assert api.get(base + "/photos").json()["items"] == []
    assert upload(api, pid, entries, **options).json()["preview"] == preview
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(lambda _: api.post(url, json=body), range(2)))
    assert sorted(r.status_code for r in results) == [200, 409]
    assert next(r for r in results if r.status_code == 409).json()["code"] == "preview_expired"
    assert len(api.get(base + "/photos").json()["items"]) == 1


def test_repreview_shares_only_the_same_source_with_independent_expiry(server, monkeypatch):
    import os
    from pathlib import Path
    from backend.api.v2 import label_exchange

    app, api = server
    pid = create(api, "repeat-preview")
    base = f"/api/v2/projects/{pid}"
    entries = [("scratch/a.png", png())]
    # Leave room for one original and its path, but never two originals.
    monkeypatch.setattr(label_exchange, "STAGE_BYTES", len(entries[0][1]) + 64)
    options = dict(format="folders", reviewed=False)
    initial = upload(api, pid, entries, **options).json()["preview"]
    checked = dict(options, reviewed=True)
    second = upload(api, pid, entries, **checked).json()["preview"]
    assert second["previewToken"] != initial["previewToken"]
    assert second["sourceFingerprint"] == initial["sourceFingerprint"]
    staged, = Path(app.state.project_dir).glob(f"*-{pid}/v2/label-staging/*")
    for proof in staged.glob("review-*"):
        os.utime(proof, (1, 1))
    renamed = dict(checked, mapping={"scratch": "흠집"})
    report = upload(api, pid, entries, **renamed).json()["preview"]
    assert report["labelsPerClass"] == {"흠집": 1}
    assert report["previewToken"] != second["previewToken"]
    assert report["reviewedPhotos"] == 1
    assert len(list(staged.glob("review-*"))) == 1
    for different in [[("scratch/a.png", png(dot=3))], [("scratch/b.png", png())]]:
        rejected = upload(api, pid, different, **renamed)
        assert rejected.status_code == 413 and rejected.json()["code"] == "label_staging_full"
    url = base + "/label-imports/apply"
    assert api.post(url, json=dict(checked, previewToken=second["previewToken"])).json()["code"] == "preview_expired"
    assert api.post(url, json=dict(checked, previewToken=report["previewToken"])).json()["code"] == "preview_changed"
    assert api.get(base + "/photos").json()["items"] == []
    assert api.post(url, json=dict(renamed, previewToken=report["previewToken"])).status_code == 200
    assert api.get(base + "/photos").json()["items"][0]["label"] == "흠집"
    assert not staged.exists()


def test_label_upload_and_folder_limits(server, tmp_path, monkeypatch):
    from backend.api.v2 import routes

    _, api = server
    pid = create(api, "limits")
    url = f"/api/v2/projects/{pid}/label-imports/folder"
    folder = tmp_path / "registered"
    folder.mkdir()
    config = tmp_path / "folders.json"
    config.write_text(json.dumps({"input": {"inbox": str(folder)}}), encoding="utf-8")
    monkeypatch.setenv("MODU_INSPECTION_FOLDERS", str(config))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(folder))
    monkeypatch.setattr(routes, "MAX_FILE_BYTES", 12)
    options = dict(format="folders", reviewed=False)
    assert upload(api, pid, [("scratch/a.png", png())], **options).json()["code"] == "invalid_labels"
    (tmp_path / "outside.png").write_bytes(png())
    (folder / "link.png").symlink_to(tmp_path / "outside.png")
    no_photos = api.post(url, json=dict(options, folder="inbox"))
    assert no_photos.status_code == 200 and no_photos.json()["preview"]["photos"] == 0
    (folder / "a.png").write_bytes(png())
    over = api.post(url, json=dict(options, folder="inbox")).json()
    assert over["code"] == "invalid_labels"
    assert over["details"] == {"relativePath": "a.png", "reason": "file_too_large"}
    assert api.post(url, json=dict(options, folder="../registered")).status_code == 404


def test_folder_preview_and_apply_follow_the_administrator_registry(server, tmp_path, monkeypatch):
    _, api = server
    pid = create(api, "registered")
    base = f"/api/v2/projects/{pid}"
    registry = "/api/v2/server/inspection-folders"
    url = base + "/label-imports/folder"
    source = tmp_path / "입력"
    photo = source / "표면" / "흠집" / "part.png"
    photo.parent.mkdir(parents=True)
    photo.write_bytes(png())
    (source / "link.png").symlink_to(photo)
    (source / "link").symlink_to(photo.parent, target_is_directory=True)
    (source / ".hidden.png").write_bytes(png(dot=4))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(tmp_path))
    added = admin_client(api.app).post(registry, json={"name": "원본", "input": str(source)})
    assert added.status_code == 201
    item = registry + "/" + added.json()["id"]
    assert "원본" in api.get(base + "/inspection-folders").json()["input"]
    options = dict(folder="원본", format="folders", reviewed=True)
    response = api.post(url, json=options)
    assert response.status_code == 200
    preview = response.json()["preview"]
    assert preview["photos"] == 1
    apply = dict(options, previewToken=preview["previewToken"])
    photo.write_bytes(png(dot=5))
    assert api.post(url, json=apply).json()["code"] == "preview_changed"
    assert api.get(base + "/photos").json()["items"] == []
    photo.write_bytes(png())
    assert api.post(url, json=apply).json()["job"]["import"]["added"] == 1
    assert admin_client(api.app).patch(item, json={"name": "다른 이름"}).is_success
    assert api.post(url, json=options).status_code == 404
    renamed = dict(options, folder="다른 이름")
    assert api.post(url, json=renamed).json()["preview"]["photos"] == 1
    moved = tmp_path / "교체"
    source.rename(moved)
    source.symlink_to(moved, target_is_directory=True)
    assert api.post(url, json=renamed).json()["code"] == "folder_symlink"
    assert admin_client(api.app).delete(item).status_code == 204
    assert api.post(url, json=renamed).status_code == 404


def test_labelme_image_path_cannot_escape_in_either_import(server):
    _, api = server
    pid = create(api, "LabelMe paths", "segmentation")
    sidecar = json.dumps(dict(imagePath="../part.png", imageWidth=64, imageHeight=64, shapes=[])).encode()
    entries = [("part.png", png()), ("part.json", sidecar)]
    response = upload(api, pid, entries, format="labelme", reviewed=False)
    assert response.status_code == 422 and response.json()["code"] == "invalid_labelme"
    response = api.post(f"/api/v2/projects/{pid}/imports",
                        files=[("files", (name, data)) for name, data in entries])
    assert response.status_code == 422 and response.json()["code"] == "invalid_labelme"

@pytest.mark.parametrize("task,format", [
    ("classification", "coco"), ("classification", "yolo"),
    ("detection", "coco"), ("detection", "yolo"), ("detection", "labelme"),
    ("segmentation", "coco"), ("segmentation", "yolo"), ("segmentation", "labelme"),
])
def test_punctuation_and_korean_survive_export_and_reimport(server, task, format):
    _, api = server
    label = "코팅/흠집 (A+) #1"
    first = create(api, "original", task)
    base = f"/api/v2/projects/{first}"
    api.post(base + "/labels", json={"name": "처음/이름"}).raise_for_status()
    api.patch(base + "/labels", params={"label": "처음/이름"}, json={"name": label}).raise_for_status()
    bad = api.post(base + "/labels", json={"name": "불량\t1"})
    assert bad.status_code == 422 and bad.json()["code"] == "invalid_label"
    assert bad.json()["details"] == {"label": "불량\t1"}

    image = png()
    entries = [("images/a.png", image), ("annotations.json", json.dumps({
        "images": [dict(id=1, file_name="images/a.png", width=64, height=64)],
        "categories": [dict(id=0, name=label)],
        "annotations": [dict(image_id=1, category_id=0, **({} if task == "classification" else {"bbox": [4, 4, 12, 12]}))],
    }).encode())]
    report = upload(api, first, entries, format="coco", reviewed=True).json()["preview"]
    upload(api, first, entries, format="coco", reviewed=True, previewToken=report["previewToken"]).raise_for_status()
    response = api.get(base + f"/label-exports/{format}")
    response.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        document = json.loads(archive.read("photos.json"))
        assert document[0]["file_name"].startswith("images/")
        assert all(label not in name for name in archive.namelist())
        entries = [(document[0]["file_name"], image)]
        entries += [(name, archive.read(name)) for name in archive.namelist()]
    second = create(api, "round trip", task)
    report = upload(api, second, entries, format=format, reviewed=True).json()["preview"]
    assert report["labelsPerClass"] == {label: 1}
    upload(api, second, entries, format=format, reviewed=True, previewToken=report["previewToken"]).raise_for_status()
    photo, = api.get(f"/api/v2/projects/{second}/photos").json()["items"]
    assert photo["reviewed"]
    if task == "classification":
        assert photo["label"] == label
    elif task == "detection":
        assert photo["boxes"][0]["cls"] == label
    else:
        assert photo["maskClasses"] == [label]

def test_partial_boxes_clip_and_remain_reviewed(server):
    _, api = server
    project = create(api, "clipped boxes", "detection")
    entries = [
        ("images/a.png", png()), ("images/b.png", png(dot=3)),
        ("classes.txt", "박스/모서리 +#".encode()),
        ("labels/a.txt", b"0 0 0.5 0.5 0.5\n0 0.5 1 0.5 0.5"),
        ("labels/b.txt", b"0 -1 0.5 0.5 0.5\n0 0.5 0.5 0.0 0.5"),
    ]
    options = dict(format="yolo", reviewed=True)
    preview = upload(api, project, entries, **options).json()["preview"]
    assert (preview["boxesClipped"], preview["clippedFiles"]) == (2, ["images/a.png"])
    assert (preview["boxesDropped"], preview["boxesOutsideImage"]) == (2, ["images/b.png"])
    upload(api, project, entries, **options, previewToken=preview["previewToken"]).raise_for_status()
    photos = {p["name"]: p for p in api.get(f"/api/v2/projects/{project}/photos").json()["items"]}
    assert photos["a.png"]["reviewed"] and not photos["b.png"]["reviewed"]
    assert [tuple(b[k] for k in ("x", "y", "w", "h")) for b in photos["a.png"]["boxes"]] == [
        (0, 16, 16, 32), (16, 48, 32, 16),
    ]


@pytest.mark.parametrize("task", ["detection", "segmentation", "classification"])
def test_skipping_a_defect_cannot_confirm_a_clean_photo(server, task):
    _, api = server
    project = create(api, "건너뛴 이름표", task)
    entries = [(f"{i}.png", png(dot=3+i)) for i in range(4)]
    entries.append(("annotations.json", json.dumps({
        "images": [dict(id=i, file_name=f"{i}.png", width=64, height=64) for i in range(3)],
        "categories": [dict(id=0, name="얼룩"), dict(id=1, name="흠집")],
        "annotations": [
            dict(image_id=0, category_id=0, bbox=[5, 8, 14, 12]),
            dict(image_id=1, category_id=0, bbox=[5, 8, 14, 12]),
            dict(image_id=1, category_id=1, bbox=[32, 4, 12, 12]),
        ],
    }).encode()))
    options = dict(format="coco", reviewed=True, mapping={"얼룩": None}, reviewEmpty=True)
    preview = upload(api, project, entries, **options).json()["preview"]
    assert preview["labelsPerClass"] == {"흠집": 1}
    upload(api, project, entries, **options, previewToken=preview["previewToken"]).raise_for_status()
    photos = {p["name"]: p for p in api.get(f"/api/v2/projects/{project}/photos").json()["items"]}
    assert len(photos) == 4
    assert not photos["0.png"]["reviewed"]
    assert not photos["3.png"]["reviewed"]
    if task == "classification":
        # 한 사진에 두 이름표가 있으면 하나를 골라 분류할 수 있다.
        assert photos["1.png"]["label"] == "흠집"
        assert photos["1.png"]["reviewed"] and not photos["2.png"]["reviewed"]
    else:
        # 일부 표시만 남긴 사진도 다시 검수한다. 명시적인 빈 정답과 구분한다.
        assert not photos["1.png"]["reviewed"]
        assert photos["2.png"]["reviewed"]
        if task == "segmentation":
            from PIL import Image

            with Image.open(io.BytesIO(api.get(photos["1.png"]["maskUrl"]).content)) as mask:
                assert mask.getpixel((8, 10)) == 0
                assert mask.getpixel((36, 8)) == 1
            assert photos["1.png"]["maskClasses"] == ["흠집"]
        else:
            assert [b["cls"] for b in photos["1.png"]["boxes"]] == ["흠집"]


@pytest.mark.parametrize("task", ["detection", "segmentation"])
@pytest.mark.parametrize("review_empty", [False, True])
def test_preview_counts_only_reviewable_photos_and_binds_empty_record_choice(server, task, review_empty):
    _, api = server
    project = create(api, "확인한 이름표 수", task)
    entries = [(f"{i}.png", png(dot=1+i)) for i in range(6)]
    entries.append(("annotations.json", json.dumps({
        "images": [dict(id=i, file_name=f"{i}.png", width=64, height=64) for i in range(5)],
        "categories": [dict(id=0, name="얼룩"), dict(id=1, name="흠집")],
        "annotations": [
            dict(image_id=0, category_id=0, bbox=[5, 8, 14, 12]),
            dict(image_id=1, category_id=1, bbox=[3, 9, 12, 12]),
            dict(image_id=2, category_id=1, bbox=[66, 4, 12, 12]),
            dict(image_id=3, category_id=1),
        ],
    }).encode()))
    options = dict(format="coco", reviewed=True, mapping={"얼룩": None})
    if review_empty:
        options["reviewEmpty"] = True
    response = upload(api, project, entries, **options)
    assert response.status_code == 200, response.text
    preview = response.json()["preview"]
    assert preview["matchedPhotos"] == 5
    assert preview["reviewedPhotos"] == 1 + int(review_empty)
    assert preview["emptyRecords"] == ["4.png"]
    assert preview["omittedPhotos"] == ["0.png"]
    url = f"/api/v2/projects/{project}/label-imports/apply"
    body = dict(options, previewToken=preview["previewToken"])
    wrong = api.post(url, json=dict(body, reviewEmpty=not review_empty))
    assert wrong.status_code == 409 and wrong.json()["code"] == "preview_changed"
    response = api.post(url, json=body)
    assert response.status_code == 200 and response.json()["preview"] == preview
    photos = api.get(f"/api/v2/projects/{project}/photos").json()["items"]
    reviewed = {p["name"] for p in photos if p["reviewed"]}
    assert reviewed == ({"1.png", "4.png"} if review_empty else {"1.png"})
    assert len(photos) == 6


@pytest.mark.parametrize("format,root", [("voc", "annotation"), ("voc", "annotations"), ("yolo", "annotations")])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_a_label_xml_with_a_document_type_is_refused(server, format, root, encoding):
    _, api = server
    project = create(api, "문서 형식", "detection")
    raw = f'<?xml version="1.0" encoding="{encoding}"?><!DOCTYPE {root} [<!ENTITY a "x">]><{root}><version>&a;</version></{root}>'
    files = [("part.png", png(dot=1)), ("part.xml", raw.encode(encoding))]
    if format == "yolo":
        files.append(("classes.txt", b"scratch\n"))
    reply = upload(api, project, files, format=format, reviewed=False)
    if (format, encoding) == ("yolo", "utf-16"):
        # Not read as XML at all in this format: listed as a file without a photo's label.
        assert reply.status_code == 200 and "part.xml" in reply.json()["preview"]["unmatchedFiles"], reply.text
    else:
        assert reply.status_code == 422 and reply.json()["code"] == "invalid_labels", reply.text


@pytest.mark.parametrize("names", [
    "a: &a {0: x}\nb: {<<: [*a, *a]}\nnames: [scratch]", "a: &a [scratch]\nnames: *a", "a: {0: x}\nnames: {<<: {0: scratch}}",
], ids=["merged", "named twice", "merged without a name"])
def test_a_class_list_that_refers_to_itself_is_not_read(server, names):
    """Merged keys copy what they name once more: some hundred bytes can stand for gigabytes."""
    _, api = server
    project = create(api, "종류 목록", "detection")
    entries = [("images/a.png", png()), ("labels/a.txt", b"0 0.5 0.5 0.5 0.5\n")]
    refused = upload(api, project, [*entries, ("data.yaml", names.encode())], format="yolo", reviewed=False)
    assert refused.status_code == 422 and "참조" in refused.json()["message"], refused.text
    assert refused.json()["details"]["relativePath"] == "data.yaml"
    plain = upload(api, project, [*entries, ("data.yaml", b"names: &all {0: scratch}")], format="yolo", reviewed=False)
    assert plain.json()["preview"]["labelsPerClass"] == {"scratch": 1}


@pytest.mark.parametrize("name", ["data.yaml", "classes.txt"])
def test_a_class_list_is_short(server, name):
    _, api = server
    project = create(api, "긴 종류 목록", "detection")
    listed = "\n".join(f"kind-{n}" for n in range(30_000))
    entries = [("images/a.png", png()), ("labels/a.txt", b"0 0.5 0.5 0.5 0.5\n"),
               (name, listed.encode() if name == "classes.txt" else ("names:\n" + listed.replace("kind", "- kind")).encode())]
    refused = upload(api, project, entries, format="yolo", reviewed=False)
    assert refused.status_code == 422 and "256 KiB" in refused.json()["message"], refused.text


def test_a_mask_is_found_and_drawn_from_its_runs():
    import numpy as np
    from itertools import groupby
    from backend.api.v2.label_exchange import decode_rle, rle_box
    from backend.engine.oriented_geometry import mask_box

    rng = np.random.default_rng(7)
    seen = set()
    for number in range(400):
        w, h = (int(n) for n in rng.integers(1, 9, 2))
        mask = (rng.random((h, w)) < rng.choice([0, .05, .3, .9, 1])).astype(np.uint8)
        counts = [len(list(run)) for _, run in groupby(mask.ravel(order="F"))]
        value = dict(size=[h, w], counts=[0, *counts] if mask[0, 0] else counts)
        yy, xx = mask.nonzero()
        if not len(xx):
            assert rle_box(value, (w, h)) is None
            continue
        box = [xx.min(), yy.min(), xx.max() - xx.min() + 1, yy.max() - yy.min() + 1]
        assert rle_box(value, (w, h)) == box
        left, marked = decode_rle(value, (w, h))
        assert (left, *marked.shape) == (box[0], h, box[2])
        whole = np.zeros_like(mask)
        whole[:, left:left + marked.shape[1]] = marked
        assert (whole == mask).all()
        assert mask_box(marked, left) == mask_box(mask)
        seen.add((bool(mask[0, 0]), bool(mask[-1, -1]), box[2] < w))
    assert len(seen) == 7   # it begins with a marked pixel, ends with one, leaves columns out: all that can be together


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_the_masks_of_a_photo_are_drawn_one_after_the_other(server, task):
    """A mask is some characters of the file and a byte for every pixel of the photo as soon as it is drawn."""
    import tracemalloc
    from PIL import Image

    _, api = server
    project = create(api, "마스크 여러 개", task)
    side, stream = 1000, io.BytesIO()
    Image.new("RGB", (side, side), "white").save(stream, "PNG")
    marks = [dict(image_id=1, category_id=1, segmentation=dict(size=[side, side], counts=[n, side * side - n]))
             for n in range(100)]
    document = dict(images=[dict(id=1, file_name="a.png", width=side, height=side)], annotations=marks,
                    categories=[dict(id=1, name="scratch")])
    tracemalloc.start()
    try:
        reply = upload(api, project, [("a.png", stream.getvalue()), ("a.json", json.dumps(document).encode())],
                       format="coco", reviewed=False)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert reply.json()["preview"]["labelsPerClass"] == {"scratch": 100}, reply.text
    assert peak < 30 * side * side, f"{peak:,} bytes for 100 masks of {side * side:,} pixels"
