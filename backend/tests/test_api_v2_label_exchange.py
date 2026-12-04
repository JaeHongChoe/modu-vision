import io
import json
import zipfile

import pytest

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
    options = dict(format="folders", reviewed=True, mapping={"scratch": "흠집"})
    preview = upload(api, project, entries, **options).json()["preview"]
    assert preview["classCollisions"] == {}
    assert upload(api, project, entries, **options, previewToken=preview["previewToken"]).status_code == 200
    preview = upload(api, project, entries, **options).json()["preview"]
    assert preview["classCollisions"] == {"scratch": "흠집"}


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
    monkeypatch.setattr(routes, "MAX_FILE_BYTES", 12)
    options = dict(format="folders", reviewed=False)
    assert upload(api, pid, [("scratch/a.png", png())], **options).json()["code"] == "invalid_labels"
    (tmp_path / "outside.png").write_bytes(png())
    (folder / "link.png").symlink_to(tmp_path / "outside.png")
    no_photos = api.post(url, json=dict(options, folder="inbox"))
    assert no_photos.status_code == 200 and no_photos.json()["preview"]["photos"] == 0
    (folder / "a.png").write_bytes(png())
    assert api.post(url, json=dict(options, folder="inbox")).json()["code"] == "invalid_labels"
    assert api.post(url, json=dict(options, folder="../registered")).status_code == 404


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
