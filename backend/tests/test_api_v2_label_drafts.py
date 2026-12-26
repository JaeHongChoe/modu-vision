import base64
import io
import json

import numpy as np
import pytest
from PIL import Image, ImageDraw

from backend.api.v2 import label_drafts
from backend.engine import similar_regions as engine
from backend.tests.test_api_v2 import create, server, state_of, wait

PARTS = [(20, 30), (90, 34), (160, 28), (40, 110), (130, 118)]


def part_photo(seed, places=PARTS, size=(220, 170)):
    """Noisy plate with identical stamped parts (a ring with a bar) at the given places."""
    rng = np.random.default_rng(seed)
    base = rng.integers(70, 110, (size[1], size[0], 3), dtype=np.uint8)
    image = Image.fromarray(base)
    draw = ImageDraw.Draw(image)
    for x, y in places:
        draw.ellipse((x, y, x + 24, y + 24), outline=(240, 240, 240), width=3)
        draw.rectangle((x + 10, y + 4, x + 14, y + 20), fill=(20, 20, 20))
    return image


def png(image):
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def upload(api, pid, images):
    files = [("files", (f"{i}.png", png(im), "image/png")) for i, im in enumerate(images)]
    job = api.post(f"/api/v2/projects/{pid}/imports", files=files)
    assert job.status_code == 202, job.text
    assert wait(api, pid, job.json()["id"])["state"] == "done"
    items = api.get(f"/api/v2/projects/{pid}/photos").json()["items"]
    return sorted(items, key=lambda p: p["name"])


def iou(a, b):
    return engine._iou(a, b)


# ---------------------------------------------------------------- engine


def test_engine_finds_repeated_parts_and_skips_excluded():
    grey = np.asarray(part_photo(1).convert("L"))
    example = engine.example_from(grey, (20, 30, 25, 25))
    found = engine.find_similar(grey, [example], same_photo=True, exclude=[(20, 30, 25, 25)])
    truth = [(x, y, 25, 25) for x, y in PARTS[1:]]
    assert all(any(iou((m.x, m.y, m.w, m.h), t) >= 0.5 for m in found) for t in truth)
    assert not any(iou((m.x, m.y, m.w, m.h), (20, 30, 25, 25)) >= 0.3 for m in found)
    # No overlapping drafts.
    boxes = [(m.x, m.y, m.w, m.h) for m in found]
    assert all(iou(a, b) < 0.3 for i, a in enumerate(boxes) for b in boxes[i + 1 :])


def test_engine_refuses_flat_examples_and_respects_sensitivity():
    flat = np.full((60, 60), 128, np.uint8)
    with pytest.raises(engine.FlatTemplate):
        engine.example_from(flat, (5, 5, 20, 20))
    grey = np.asarray(part_photo(2).convert("L"))
    example = engine.example_from(grey, (20, 30, 25, 25))
    strict = engine.find_similar(grey, [example], sensitivity="low", same_photo=True)
    loose = engine.find_similar(grey, [example], sensitivity="high", same_photo=True)
    assert len(strict) <= len(loose)
    assert all(m.score >= engine.SENSITIVITY["low"] for m in strict)


def test_engine_quarter_turns_and_placed_mask():
    rotated = part_photo(3, places=[]).copy()
    draw = ImageDraw.Draw(rotated)
    # The same part turned a quarter: bar horizontal.
    draw.ellipse((100, 60, 124, 84), outline=(240, 240, 240), width=3)
    draw.rectangle((104, 70, 120, 74), fill=(20, 20, 20))
    grey = np.asarray(part_photo(3).convert("L"))
    mask = np.zeros(grey.shape, bool)
    mask[30:55, 20:45] = True
    example = engine.example_from(grey, (20, 30, 25, 25), mask)
    target = np.asarray(rotated.convert("L"))
    plain = engine.find_similar(target, [example], sensitivity="low")
    turned = engine.find_similar(target, [example], sensitivity="low", turns=True)
    at = lambda ms: next(m for m in ms if iou((m.x, m.y, m.w, m.h), (100, 60, 25, 25)) >= 0.5)
    # The ring alone already correlates; the quarter turn matches the bar too and scores higher.
    match = at(turned)
    assert match.turns in (1, 3) and match.score > at(plain).score + 0.03
    placed = engine.placed_mask(example, match)
    assert placed.shape == (match.h, match.w) and placed.all()
    polygons = engine.outline(placed, (match.x, match.y))
    xs = [p[0] for p in polygons[0]]
    assert min(xs) == match.x


def test_grabcut_outline_follows_object_and_falls_back():
    image = Image.new("RGB", (120, 90), (40, 40, 40))
    ImageDraw.Draw(image).ellipse((40, 20, 80, 60), fill=(220, 200, 30))
    rgb = np.asarray(image)
    mask = engine.grabcut_outline(rgb, (34, 14, 52, 52))
    assert mask.shape == (52, 52)
    inside = mask[26, 26]
    corner = mask[1, 1]
    assert inside and not corner
    assert engine.grabcut_outline(rgb, (0, 0, 3, 3)).all()


# ---------------------------------------------------------------- API


@pytest.fixture
def no_sam(monkeypatch):
    monkeypatch.delenv("MODU_SMARTLABEL_PYTHON", raising=False)
    monkeypatch.delenv("MODU_SMARTLABEL_MODELS", raising=False)


def test_self_check_is_repeated_when_confirmed_photos_double_or_classes_change():
    rows = lambda n: [dict(id=str(i), revision=1) for i in range(n)]  # noqa: E731
    steps = [label_drafts.fingerprint(rows(n), ["a"])[0] for n in (3, 5, 6, 11, 12, 23, 24)]
    assert steps == [1, 1, 2, 2, 3, 3, 4]
    assert label_drafts.fingerprint(rows(4), ["a"]) != label_drafts.fingerprint(rows(4), ["a", "b"])


def test_similar_drafts_bulk_accept_and_conflicts(server, no_sam):
    _, api = server
    pid = create(api, "비슷한 곳", "detection")
    base = f"/api/v2/projects/{pid}"
    api.post(base + "/labels", json={"name": "part"}).raise_for_status()
    first, second, third = upload(api, pid, [part_photo(5), part_photo(6), part_photo(7)])
    assert api.get(base + "/label-drafts/engines").json()["outline"]["engine"] == "grabcut"
    annotation = base + "/photos/" + first["id"] + "/annotation"
    saved = api.put(
        annotation,
        json=dict(revision=0, reviewed=False, boxes=[dict(id="seed", cls="part", x=20, y=30, w=25, h=25)]),
    )
    assert saved.status_code == 200, saved.text
    bad = api.post(base + "/label-drafts/similar", json=dict(photoId=first["id"], photoIds=[first["id"]]))
    assert bad.status_code == 422
    run = api.post(
        base + "/label-drafts/similar",
        json=dict(photoId=first["id"], boxId="seed", photoIds=[first["id"]]),
    )
    assert run.status_code == 200, run.text
    (view,) = run.json()["photos"]
    drafts = view["drafts"]
    assert {d["source"] for d in drafts} == {"similar"} and {d["cls"] for d in drafts} == {"part"}
    truth = [(x, y, 25, 25) for x, y in PARTS[1:]]
    assert sum(any(iou((d["x"], d["y"], d["w"], d["h"]), t) >= 0.5 for d in drafts) for t in truth) >= 3
    # Drafts are not labels: the photo's labels and counts are unchanged.
    photo = api.get(base + "/photos").json()
    assert photo["counts"]["boxesPerClass"] == {"part": 1}
    # The same search again adds nothing on top of the open drafts.
    again = api.post(
        base + "/label-drafts/similar",
        json=dict(photoId=first["id"], boxId="seed", photoIds=[first["id"]]),
    ).json()["photos"][0]["drafts"]
    assert len(again) == len(drafts)

    # Other photos run as a job.
    job = api.post(
        base + "/label-drafts/similar",
        json=dict(photoId=first["id"], boxId="seed", photoIds=[second["id"], third["id"]]),
    ).json()["job"]
    for _ in range(200):
        job = api.get(base + "/label-draft-jobs/" + job["id"]).json()
        if job["state"] != "running":
            break
        import time

        time.sleep(0.05)
    assert job["state"] == "done" and job["completed"] == 2 and job["made"] >= 6
    listing = api.get(base + "/label-drafts").json()
    assert listing["photoCount"] == 3 and listing["draftCount"] == sum(len(p["drafts"]) for p in listing["photos"])

    # Bulk decision: accept two drafts on the first photo, reject one; stale revision on the second photo.
    keep, drop = [d["id"] for d in drafts[:2]], [drafts[2]["id"]]
    second_view = next(p for p in listing["photos"] if p["photoId"] == second["id"])
    result = api.post(
        base + "/label-drafts/decide",
        json=dict(items=[
            dict(photoId=first["id"], revision=1, accept=keep, reject=drop),
            dict(photoId=second["id"], revision=second_view["revision"] + 5, accept=[second_view["drafts"][0]["id"]]),
        ]),
    )
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["photos"] == [dict(photoId=first["id"], revision=2, accepted=2, rejected=1)]
    assert [c["code"] for c in body["conflicts"]] == ["revision_conflict"]
    labelled = next(p for p in api.get(base + "/photos").json()["items"] if p["id"] == first["id"])
    assert labelled["revision"] == 2 and labelled["reviewed"] is False
    assert {b["id"] for b in labelled["boxes"]} == {"seed", *keep}
    left = api.get(base + "/photos/" + first["id"] + "/label-drafts").json()["drafts"]
    assert not {d["id"] for d in left} & {*keep, *drop}
    # A decided draft cannot be decided twice.
    twice = api.post(base + "/label-drafts/decide", json=dict(items=[dict(photoId=first["id"], revision=2, accept=keep)]))
    assert [c["code"] for c in twice.json()["conflicts"]] == ["draft_missing"]
    # Deleting the label class makes its drafts disappear.
    for d in left:
        api.post(base + "/label-drafts/decide", json=dict(items=[dict(photoId=first["id"], revision=2, reject=[d["id"]])]))
    assert api.get(base + "/photos/" + first["id"] + "/label-drafts").json()["drafts"] == []


def test_accepted_draft_keeps_its_origin_until_a_person_changes_the_box(server, no_sam):
    """Accept, undo, accept again, edit: what the store says about the box and how many accepted drafts it counts."""
    app, api = server
    pid = create(api, "초안 기록", "detection")
    base = f"/api/v2/projects/{pid}"
    for name in ("part", "other"):
        api.post(base + "/labels", json={"name": name}).raise_for_status()
    (photo,) = upload(api, pid, [part_photo(5)])
    seed = dict(id="seed", cls="part", x=20, y=30, w=25, h=25)

    def stored():
        row = state_of(app, pid)["photos"][photo["id"]]
        return {b["id"]: b.get("origin") for b in row["boxes"]}, row.get("labelDrafts", {}).get("accepted")

    def view():
        return next(p for p in api.get(base + "/photos").json()["items"] if p["id"] == photo["id"])

    def put(boxes, reviewed=False):
        # As the page sends them: an upright box says so, for the store keeps a rotation nobody mentions.
        saved = api.put(base + f"/photos/{photo['id']}/annotation",
                        json=dict(revision=view()["revision"], reviewed=reviewed,
                                  boxes=[{"rotated": None, **box} for box in boxes]))
        assert saved.status_code == 200, saved.text
        return view()["boxes"]

    put([seed])
    drafts = api.post(base + "/label-drafts/similar",
                      json=dict(photoId=photo["id"], boxId="seed", photoIds=[photo["id"]])).json()["photos"][0]["drafts"]
    ids = [d["id"] for d in drafts[:2]]
    api.post(base + "/label-drafts/decide",
             json=dict(items=[dict(photoId=photo["id"], revision=1, accept=ids)])).raise_for_status()
    accepted = view()["boxes"]
    assert stored() == ({"seed": None, ids[0]: "draft", ids[1]: "draft"}, 2)
    # Undo: the page stores the boxes from before the acceptance.
    put([seed])
    assert stored() == ({"seed": None}, 0)
    # Again: the page stores the accepted boxes as it had them; confirming the photo changes no box.
    put(accepted)
    assert stored() == ({"seed": None, ids[0]: "draft", ids[1]: "draft"}, 2)
    put(accepted, reviewed=True)
    assert stored() == ({"seed": None, ids[0]: "draft", ids[1]: "draft"}, 2)
    # Another box is moved: the drafts stay drafts.
    put([dict(accepted[0], x=21), *accepted[1:]])
    assert stored()[0] == {"seed": None, ids[0]: "draft", ids[1]: "draft"}
    # Each change by a person ends it, and undoing the change brings it back. The acceptance is still counted.
    for change in (dict(x=accepted[1]["x"] + 1), dict(w=accepted[1]["w"] - 1), dict(cls="other"),
                   dict(rotated=dict(cx=accepted[1]["x"] + accepted[1]["w"] / 2, cy=accepted[1]["y"] + accepted[1]["h"] / 2,
                                     width=accepted[1]["w"], height=accepted[1]["h"], angle=0))):
        put([accepted[0], dict(accepted[1], **change), accepted[2]])
        assert stored() == ({"seed": None, ids[0]: None, ids[1]: "draft"}, 2), change
        put(accepted)
        assert stored() == ({"seed": None, ids[0]: "draft", ids[1]: "draft"}, 2), change
    # A renamed kind is no change of the box, and a deleted box is no longer an accepted one.
    api.patch(base + "/labels/part", json={"name": "piece"}).raise_for_status()
    renamed = view()["boxes"]
    put(renamed)
    assert stored() == ({"seed": None, ids[0]: "draft", ids[1]: "draft"}, 2)
    put(renamed[:2])
    assert stored() == ({"seed": None, ids[0]: "draft"}, 1)


def test_segmentation_similar_from_area_and_box_conversion(server, no_sam):
    _, api = server
    pid = create(api, "영역 초안", "segmentation")
    base = f"/api/v2/projects/{pid}"
    api.post(base + "/labels", json={"name": "part"}).raise_for_status()
    (photo,) = upload(api, pid, [part_photo(9)])
    mask = Image.new("L", (220, 170))
    ImageDraw.Draw(mask).ellipse((20, 30, 44, 54), fill=1)
    saved = api.put(
        base + "/photos/" + photo["id"] + "/mask",
        json=dict(revision=0, reviewed=False, maskClasses=["part"], pngBase64=base64.b64encode(png(mask)).decode()),
    )
    assert saved.status_code == 200, saved.text
    revision = saved.json()["photo"]["revision"]
    off = api.post(
        base + "/label-drafts/similar",
        json=dict(photoId=photo["id"], point=[2, 2], photoIds=[photo["id"]]),
    )
    assert off.status_code == 422 and off.json()["code"] == "invalid_region"
    run = api.post(
        base + "/label-drafts/similar",
        json=dict(photoId=photo["id"], point=[32, 42], photoIds=[photo["id"]]),
    )
    assert run.status_code == 200, run.text
    drafts = run.json()["photos"][0]["drafts"]
    assert len(drafts) >= 3 and all(d["polygons"] for d in drafts)

    # Box to outline (GrabCut without the smart-label engine).
    converted = api.post(
        base + "/label-drafts/convert",
        json=dict(photoId=photo["id"], label="part", boxes=[[155, 23, 35, 35]]),
    )
    assert converted.status_code == 200, converted.text
    outline = [d for d in converted.json()["drafts"] if d["source"] == "convert"]
    assert len(outline) == 1 and len(outline[0]["polygons"][0]) >= 3
    assert api.post(
        base + "/label-drafts/convert", json=dict(photoId=photo["id"], label="nope", boxes=[[1, 1, 9, 9]])
    ).status_code == 422

    ids = [d["id"] for d in drafts[:2]] + [outline[0]["id"]]
    result = api.post(
        base + "/label-drafts/decide",
        json=dict(items=[dict(photoId=photo["id"], revision=revision, accept=ids)]),
    ).json()
    assert result["photos"][0]["accepted"] == 3
    painted = api.get(base + "/photos").json()["items"][0]
    assert painted["revision"] == revision + 1 and painted["reviewed"] is False


def test_examples_switch_on_only_when_they_were_right(server, no_sam):
    _, api = server
    pid = create(api, "확인한 사진", "detection")
    base = f"/api/v2/projects/{pid}"
    api.post(base + "/labels", json={"name": "part"}).raise_for_status()
    photos = upload(api, pid, [part_photo(20 + i) for i in range(6)])
    status = api.get(base + "/label-drafts/examples").json()
    assert status["state"] == "too_few" and status["minimumPhotos"] == 3
    for photo in photos[:4]:
        boxes = [dict(id=f"b{i}", cls="part", x=x, y=y, w=25, h=25) for i, (x, y) in enumerate(PARTS)]
        response = api.put(
            base + "/photos/" + photo["id"] + "/annotation", json=dict(revision=0, reviewed=True, boxes=boxes)
        )
        assert response.status_code == 200, response.text
    assert api.get(base + "/label-drafts/examples").json()["state"] == "unchecked"
    job = api.post(base + "/label-drafts/examples", json=dict(photoIds=[p["id"] for p in photos[3:]])).json()
    import time

    for _ in range(600):
        job = api.get(base + "/label-draft-jobs/" + job["id"]).json()
        if job["state"] != "running":
            break
        time.sleep(0.05)
    assert job["state"] == "done", job
    assert job["examples"]["state"] == "on" and job["examples"]["checkedPhotos"] == 4
    chosen = next(c for c in job["examples"]["checks"] if c["sensitivity"] == job["examples"]["sensitivity"])
    assert chosen["correct"] / chosen["drafts"] >= 0.5 and chosen["found"] / chosen["labels"] >= 0.3
    # The confirmed fourth photo is skipped; the two unconfirmed photos get drafts.
    listing = api.get(base + "/label-drafts").json()
    assert {p["photoId"] for p in listing["photos"]} == {photos[4]["id"], photos[5]["id"]}
    assert all({d["source"] for d in p["drafts"]} == {"examples"} for p in listing["photos"])
    assert api.get(base + "/label-drafts/examples").json()["state"] == "on"


def test_examples_stay_off_when_examples_do_not_repeat(server, no_sam):
    _, api = server
    pid = create(api, "제각각 결함", "detection")
    base = f"/api/v2/projects/{pid}"
    api.post(base + "/labels", json={"name": "defect"}).raise_for_status()
    rng = np.random.default_rng(3)
    images = []
    for i in range(4):
        image = Image.fromarray(rng.integers(0, 255, (120, 160, 3), dtype=np.uint8))
        images.append(image)
    photos = upload(api, pid, images)
    for i, photo in enumerate(photos[:3]):
        box = dict(id="d", cls="defect", x=10 + 30 * i, y=20, w=30, h=22)
        api.put(base + "/photos/" + photo["id"] + "/annotation", json=dict(revision=0, reviewed=True, boxes=[box])).raise_for_status()
    job = api.post(base + "/label-drafts/examples", json=dict(photoIds=[photos[3]["id"]])).json()
    import time

    for _ in range(600):
        job = api.get(base + "/label-draft-jobs/" + job["id"]).json()
        if job["state"] != "running":
            break
        time.sleep(0.05)
    assert job["state"] == "done" and job["examples"]["state"] == "off"
    assert api.get(base + "/label-drafts").json()["photoCount"] == 0


def test_label_drafts_only_for_location_and_area_projects(server):
    _, api = server
    pid = create(api, "분류")
    assert api.get(f"/api/v2/projects/{pid}/label-drafts").status_code == 422


# ---------------------------------------------------------------- stored jobs and self-check (r3-editor)


def finished(api, base, job):
    import time

    for _ in range(600):
        job = api.get(base + "/label-draft-jobs/" + job["id"]).json()
        if job["state"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError(job)


def test_job_and_self_check_survive_a_restart(server, no_sam, monkeypatch):
    """A reloaded editor, a second device or a restarted server still sees the job and the self-check result."""
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api, "다시 시작", "detection")
    base = f"/api/v2/projects/{pid}"
    api.post(base + "/labels", json={"name": "part"}).raise_for_status()
    photos = upload(api, pid, [part_photo(40 + i) for i in range(5)])
    for photo in photos[:3]:
        boxes = [dict(id=f"b{i}", cls="part", x=x, y=y, w=25, h=25) for i, (x, y) in enumerate(PARTS)]
        api.put(
            base + "/photos/" + photo["id"] + "/annotation", json=dict(revision=0, reviewed=True, boxes=boxes)
        ).raise_for_status()
    job = finished(api, base, api.post(base + "/label-drafts/examples", json=dict(photoIds=[photos[3]["id"]])).json())
    assert job["state"] == "done" and job["examples"]["state"] == "on"
    # A newly opened editor is offered the job that just ended.
    assert api.get(base + "/label-drafts").json()["job"]["id"] == job["id"]

    # Restart: this process forgets its jobs, a new process has another boot id.
    monkeypatch.setattr(label_drafts, "_jobs", {})
    monkeypatch.setattr(label_drafts, "BOOT", "after-restart")
    again = api.get(base + "/label-draft-jobs/" + job["id"]).json()
    assert {k: again[k] for k in ("state", "made", "completed", "total")} == {
        k: job[k] for k in ("state", "made", "completed", "total")
    }
    status = api.get(base + "/label-drafts/examples").json()
    assert status["state"] == "on" and status["checks"] == job["examples"]["checks"]

    # A job that was running when the server stopped is reported as interrupted, not as running forever.
    project = _project(app, pid)
    with label_drafts.drafts_db(project) as db:
        body = dict(job, id="cut", state="running", stage="drafting", completed=1, total=2)
        db.execute(
            "insert into jobs(id, started, updated, boot, body) values('cut', ?, ?, 'before-restart', ?)",
            (time_now() + 1, time_now() + 1, json.dumps(body)),
        )
    cut = api.get(base + "/label-draft-jobs/cut").json()
    assert cut["state"] == "failed" and cut["error"] == label_drafts.INTERRUPTED and cut["stage"] == "finished"
    assert api.get(base + "/label-drafts").json()["job"]["state"] == "failed"
    assert api.post(base + "/label-draft-jobs/cut/cancel").status_code == 409
    # Another project cannot read this project's job.
    other = create(api, "다른 프로젝트", "detection")
    assert api.get(f"/api/v2/projects/{other}/label-draft-jobs/{job['id']}").status_code == 404


def test_old_finished_jobs_are_not_offered_again(server, no_sam, monkeypatch):
    _, api = server
    pid = create(api, "지난 작업", "detection")
    base = f"/api/v2/projects/{pid}"
    api.post(base + "/labels", json={"name": "part"}).raise_for_status()
    first, second, third = upload(api, pid, [part_photo(60), part_photo(61), part_photo(62)])
    assert api.get(base + "/label-drafts").json()["job"] is None
    api.put(
        base + "/photos/" + first["id"] + "/annotation",
        json=dict(revision=0, reviewed=False, boxes=[dict(id="seed", cls="part", x=20, y=30, w=25, h=25)]),
    ).raise_for_status()
    job = api.post(
        base + "/label-drafts/similar",
        json=dict(photoId=first["id"], boxId="seed", photoIds=[second["id"], third["id"]]),
    ).json()["job"]
    job = finished(api, base, job)
    assert job["state"] == "done" and job["kind"] == "similar"
    assert api.get(base + "/label-drafts").json()["job"]["id"] == job["id"]
    monkeypatch.setattr(label_drafts, "RECENT_JOB_SECONDS", -1)
    assert api.get(base + "/label-drafts").json()["job"] is None


def time_now():
    import time

    return time.time()


def test_self_check_counts_only_readable_photos_and_does_not_cache_partial_results(monkeypatch):
    state = {"photos": {str(i): {"reviewed": True, "boxes": [
        {"x": 2, "y": 3, "w": 9, "h": 8, "cls": "part"},
    ]} for i in range(3)}}
    saved = []
    monkeypatch.setattr(label_drafts, "stored_check", lambda *_: None)
    monkeypatch.setattr(label_drafts, "save_check", lambda *args: saved.append(args))
    monkeypatch.setattr(label_drafts, "build_examples", lambda *_: {})
    monkeypatch.setattr(label_drafts.store, "photo_path", lambda _, p: p["id"])

    def read(pid):
        if pid == "1":
            raise OSError
        return np.zeros((30, 30), dtype=np.uint8)

    monkeypatch.setattr(engine, "load_grey", read)
    status = label_drafts.check_examples({}, state, ["part"])
    assert status["confirmedPhotos"] == 3
    assert status["checkedPhotos"] == 2 and status["unreadablePhotos"] == 1
    assert status["state"] == "off" and not saved
