"""R188: what the photos hold decides which of them train and which measure, not the ids they got at the upload."""
import hashlib
import random

import pytest

from backend.api.v2 import anomaly, detection, store
from backend.tests.test_api_v2 import create, folder_drop, photos as listed, server, wait  # noqa: F401


def drawn(salt, **labels):
    """The same pictures each time, under new ids and in another order."""
    rows = [dict(sha256=hashlib.sha256(f"{label} {n}".encode()).hexdigest(), label=label, file=f"{n}.png", split=None,
                 groupKey=f"{label} {n // 2}" if n < 6 else None)
            for label, count in labels.items() for n in range(count)]
    random.Random(salt).shuffle(rows)
    return {store.new_photo_id(): row for row in rows}


def sides(photos):
    return {photo["sha256"]: photo["split"] for photo in photos.values()}


def classified(photos):
    assert store.assign_splits({"photos": photos})


def compared(photos):
    for pid, split in anomaly.partitions(photos).items():
        photos[pid]["split"] = split


def marked(photos, *, masks):
    for photo in photos.values():
        defect = photo["label"] == "defect"
        photo.update(boxes=[dict(cls="긁힘")] * defect, defectPixels=dict(긁힘=9) if defect else {})
    detection.assign_splits(sorted(photos.items()), masks=masks)


def chosen(photos):
    from backend.api.v2.training_options import apply_split
    apply_split(dict(task="classification"), dict(photos=photos, jobs={}), (60, 20, 20), 7)


@pytest.mark.parametrize("divide", [
    classified, compared, lambda photos: marked(photos, masks=False), lambda photos: marked(photos, masks=True), chosen,
], ids=["classification", "anomaly", "detection", "segmentation", "chosen-ratios"])
def test_the_same_photos_are_divided_the_same_way(divide):
    found = []
    for salt in range(5):
        photos = drawn(salt, good=41, defect=17)
        divide(photos)
        found.append(sides(photos))
    assert set(found[0].values()) >= {"train", "val"}
    assert all(other == found[0] for other in found)


def test_a_photo_keeps_its_place_when_others_arrive():
    photos = drawn(1, good=41, defect=17)
    classified(photos)
    before = sides(photos)
    photos.update({pid: dict(photo, sha256=photo["sha256"][::-1], groupKey=None) for pid, photo in drawn(2, good=30).items()})
    classified(photos)
    after = sides(photos)
    assert None not in after.values() and {digest: after[digest] for digest in before} == before


def test_two_uploads_in_another_order_are_divided_the_same_way(server):  # noqa: F811
    _, api = server
    files, data = folder_drop(per_label=24)
    found = []
    for salt in range(3):
        project, order = create(api, name=f"같은 사진 {salt}"), list(range(len(files)))
        random.Random(salt).shuffle(order)
        job = api.post(f"/api/v2/projects/{project}/imports", files=[files[n] for n in order],
                       data=dict(relativePaths=[data["relativePaths"][n] for n in order])).raise_for_status().json()
        assert wait(api, project, job["id"])["state"] == "done"
        page = listed(api, project, limit=100)["items"]
        assert len(page) == len(files)
        found.append({(row["label"], row["name"]): row["split"] for row in page})
    assert set(found[0].values()) == {"train", "val", "test"}
    assert found[1] == found[0] and found[2] == found[0]
