"""New photos, repeated files and untouched placeholders must stay distinct across preview/apply."""

import io

import pytest
from PIL import Image

from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_api_v2_label_exchange import upload
from backend.tests.test_v2_label_import_matching import coco


def originals(api, root, entries):
    result = api.post(root + "/imports", files=[("files", (name, data)) for name, data in entries],
                      data={"relativePaths": [name for name, _ in entries]})
    assert result.status_code == 202, result.text
    return api.get(root + "/photos").json()["items"]


@pytest.mark.parametrize("task", ["classification", "detection", "segmentation"])
def test_skip_ignores_existing_and_each_ambiguous_copy_without_inflating_label_counts(server, task):  # noqa: F811
    _, api = server
    project = create(api, "중복 건너뛰기", task)
    root = f"/api/v2/projects/{project}"
    originals(api, root, [("initial.png", png(dot=1))])
    photos = [(f"{i}.png", png(dot=dot)) for i, dot in enumerate((1, 2, 2, 3, 4))]
    # Only one of the two identical photos has a mark. Never pick a winner based on input order.
    entries = [*photos, ("labels.json", coco(["0.png", "2.png", "3.png"]))]
    options = dict(format="coco", reviewed=True, duplicatePolicy="skip")
    report = upload(api, project, entries, **options).json()["preview"]
    assert report["photos"] == 5 and report["matchedPhotos"] == 3
    assert report["duplicatePhotos"] == ["0.png", "1.png", "2.png"]
    assert report["eligiblePhotos"] == 2 and report["eligibleMatches"] == 1
    assert report["reviewedPhotos"] == 1 and report["emptyLabels"] == ["4.png"]
    assert report["labelsPerClass"] == {"scratch": 1}
    assert report["sourceLabelsPerClass"] == {"scratch": 3}
    assert report["canAttach"], "0.png is in the project without a label: attaching would label it"
    body = dict(options, previewToken=report["previewToken"])
    apply = root + "/label-imports/apply"
    assert api.post(apply, json=dict(body, duplicatePolicy="add")).json()["code"] == "preview_changed"
    done = api.post(apply, json=body)
    assert done.status_code == 200, done.text
    assert done.json()["job"]["import"]["added"] == 2
    assert {p["name"] for p in api.get(root + "/photos").json()["items"]} == {"initial.png", "3.png", "4.png"}
    again = upload(api, project, entries, **options).json()["preview"]
    assert again["eligiblePhotos"] == 0 and again["eligibleMatches"] == 0
    assert api.post(apply, json=dict(options, previewToken=again["previewToken"])).status_code == 409
    assert len(api.get(root + "/photos").json()["items"]) == 3
    add = dict(options, duplicatePolicy="add")
    include = upload(api, project, entries, **add).json()["preview"]
    assert include["eligiblePhotos"] == 5 and include["eligibleMatches"] == 3
    assert api.post(apply, json=dict(add, previewToken=include["previewToken"])).json()["job"]["import"]["added"] == 5


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_attach_matches_pristine_originals_without_new_files_or_replacing_existing_labels(server, task):  # noqa: F811
    _, api = server
    project = create(api, "기존 사진에 이름표", task)
    root = f"/api/v2/projects/{project}"
    photos = [("a.png", png()), ("b.png", png(dot=1))]
    before = originals(api, root, photos)
    entries = [*photos, ("labels.json", coco(["a.png", "b.png"]))]
    options = dict(format="coco", reviewed=True, duplicatePolicy="skip")
    initial = upload(api, project, entries, **options).json()["preview"]
    assert initial["canAttach"] and initial["eligiblePhotos"] == 0
    options.update(duplicatePolicy="attach")
    report = upload(api, project, entries, **options).json()["preview"]
    assert report["canAttach"] and report["eligiblePhotos"] == report["reviewedPhotos"] == 2
    assert report["sourceFingerprint"] == initial["sourceFingerprint"]
    assert report["previewToken"] != initial["previewToken"]
    response = api.post(root + "/label-imports/apply", json=dict(options, previewToken=report["previewToken"]))
    assert response.status_code == 200, response.text
    job = response.json()["job"]
    assert job["import"]["added"] == 0 and job["keptPhotoIds"] == []
    assert api.get(root + "/jobs/" + job["id"]).json()["state"] == "done"
    after = api.get(root + "/photos").json()["items"]
    assert len(after) == 2 and {p["id"] for p in after} == {p["id"] for p in before}
    assert all(p["reviewed"] and p["revision"] == 1 and p["labelSource"] == "coco" for p in after)
    if task == "segmentation":
        for photo in after:
            assert photo["maskClasses"] == ["scratch"]
            with Image.open(io.BytesIO(api.get(photo["maskUrl"]).content)) as mask:
                assert mask.getpixel((4, 4)) == 1 and mask.getpixel((25, 15)) == 0
                assert mask.getbbox() == (4, 4, 25, 15)
    else:
        assert all([b["cls"] for b in p["boxes"]] == ["scratch"] for p in after)
    assert not upload(api, project, entries, **dict(options, duplicatePolicy="skip")).json()["preview"]["canAttach"]
    # A second time every photo keeps what it has, and there is nothing left to import.
    again = upload(api, project, entries, **options).json()["preview"]
    assert again["attachedPhotos"] == again["newPhotos"] == 0 and len(again["keptConfirmed"]) == 2
    refused = api.post(root + "/label-imports/apply", json=dict(options, previewToken=again["previewToken"]))
    assert refused.status_code == 409 and refused.json()["code"] == "duplicates_only"


def test_attach_goes_by_the_content_and_refuses_what_changed_since_the_preview(server):  # noqa: F811
    _, api = server
    project = create(api, "이름표 충돌 방지", "detection")
    root = f"/api/v2/projects/{project}"
    photos = [("a.png", png()), ("b.png", png(dot=1))]
    a, b = originals(api, root, photos)
    options = dict(format="coco", reviewed=False, duplicatePolicy="attach")
    meta = ("labels.json", coco(["a.png", "b.png"]))
    # (photos with labels for the ones that are there, new photos, photos left out): never by the name alone.
    for entries, counts in [
        ([*photos, ("labels.json", coco(["a.png"]))], (1, 0, 0)),
        ([("a.png", png(dot=1)), ("b.png", png()), meta], (2, 0, 0)),
        ([("a.png", png()), ("b.png", png()), meta], (1, 0, 1)),
        ([("a.png", png()), ("b.png", png(dot=2)), meta], (1, 1, 0)),
    ]:
        report = upload(api, project, entries, **options).json()["preview"]
        assert (report["attachedPhotos"], report["newPhotos"], len(report["repeatedPhotos"])) == counts
    report = upload(api, project, [*photos, meta], **options).json()["preview"]
    changed = api.put(root + "/photos/" + b["id"] + "/annotation", json=dict(revision=0, boxes=[], reviewed=True))
    assert changed.status_code == 200, changed.text
    apply = api.post(root + "/label-imports/apply", json=dict(options, previewToken=report["previewToken"]))
    assert apply.status_code == 409 and apply.json()["code"] == "preview_changed"
    after = {p["id"]: p for p in api.get(root + "/photos").json()["items"]}
    assert len(after) == 2
    assert after[b["id"]]["reviewed"] and after[b["id"]]["revision"] == 1
    assert after[a["id"]]["revision"] == 0 and not after[a["id"]]["boxes"]


def test_attachment_respects_ownership_claims_pending_proposals_holdouts_and_bytes(tmp_path):
    from types import SimpleNamespace

    from backend.api.v2 import label_pairing, review_claims, store

    project = dict(project_dir=str(tmp_path), task="detection")
    store.init_project(project)
    original = store.photos_dir(project) / "a.png"
    original.write_bytes(png())
    digest = store.sha256_file(original)
    actor = dict(username="작업자", id="u", administrator=False)
    request = SimpleNamespace(state=SimpleNamespace(team_actor=actor))
    photo = dict(file="a.png", name="a.png", sha256=digest, addedById="u", width=64, height=64, revision=0, reviewed=False)

    def refusal(record=photo, **extra):
        state = dict(projectRoles={"u": "labeller"}, photos={"p": record}, **extra)
        return label_pairing.refusal(request, project, state, "p")

    assert refusal() is None
    # A photo of the test part can get its label, as by hand: the part stays.
    assert refusal(dict(photo, split="test")) is None
    assert refusal(dict(photo, addedById="v")) == "not_yours"
    assert refusal(dict(photo, smartProposal={"id": "draft"})) == "proposal"
    assert refusal(expertFlags={"p": {}}) == "expert"
    assert refusal(fieldHoldout={digest: {}}) == "holdout"
    claim = dict(owner="동료", at=review_claims.utc_now().isoformat())
    assert refusal(reviewClaims={"photo/p": claim}) == "claimed"
    assert refusal(reviewClaims={"proposal/p": claim}) == "claimed"
    original.write_bytes(png(dot=42))
    assert refusal() == "unreadable"
