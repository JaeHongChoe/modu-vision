"""Fifth independent security review (docs/rebuild/review-security-fifth-2026-12-30.md).

Both findings are repaired. The second case also measures what another request has to wait.
"""
import io
import json
import threading
import time

from PIL import Image
import pytest

from backend.api.v2 import label_exchange, store
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import create, png, server  # noqa: F401
from backend.tests.test_api_v2_label_exchange import upload as import_labels
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, project_of, stand_in, terminal, upload
from backend.tests.test_team_server import login, team  # noqa: F401


class Unsafe(AssertionError):
    """The product did the unsafe thing. Nothing else may satisfy the expected failure."""


def require(condition, evidence):
    if not condition:
        raise Unsafe(evidence)


# S5-1: the refusal of a review action tells an inspector whether a colleague already passed the photo
def test_a_refused_review_action_does_not_tell_that_a_first_person_passed_the_photo(team, monkeypatch):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    stand_in(monkeypatch, held_pass)
    _, base, _ = goodbad(app.state.core, api, "거절의 말")
    assign(app, api, base)
    api.put(base + "/review/settings", json=dict(secondCheckPercent=100)).raise_for_status()
    run = upload(api, base, ["a.png", "b.png"])
    summary = terminal(api, run)
    decide(api, run, summary, 2, "OK", 0, override=False, visibleMs=900).raise_for_status()   # photo 1 waits for a first person
    api.headers.update(login(api, "member"))
    look(api, run, 1, 2)
    jid = run.rsplit("/", 1)[1]
    said = {1: [], 2: []}
    for photo, answers in said.items():
        for action in ("resolve", "agree", "disagree", "decide"):
            reply = api.post(base + "/review/actions", json=dict(item=f"inspection/{jid}-{photo}", action=action))
            assert 400 <= reply.status_code < 500, reply.text
            answers.append((action, reply.status_code, reply.json()["code"], reply.json()["message"]))
        # The same once the person has taken the photo.
        api.post(base + "/review/actions", json=dict(item=f"inspection/{jid}-{photo}", action="claim")).raise_for_status()
        for action in ("resolve", "agree", "disagree", "decide"):
            reply = api.post(base + "/review/actions", json=dict(item=f"inspection/{jid}-{photo}", action=action, verdict="NG"))
            answers.append((action, reply.status_code, reply.json()["code"], reply.json()["message"]))
    require(said[1] == said[2], f"nobody decided: {said[1]}; a first person passed it: {said[2]}")


# S5-2: the masks of one photo are drawn one by one, any number of them, while the project is locked
def test_the_masks_of_one_photo_do_not_keep_the_project_locked(server, monkeypatch):  # noqa: F811
    _, api = server
    project = create(api, "마스크 시간", "detection")
    side, masks = 1000, 3000   # small on purpose: the time is the pixels of the photo times the number of masks
    photo = io.BytesIO()
    Image.new("RGB", (side, side), (90, 120, 60)).save(photo, "PNG")
    raw = json.dumps(dict(
        images=[dict(id=1, file_name="part.png", width=side, height=side)], categories=[dict(id=1, name="scratch")],
        annotations=[dict(id=n, image_id=1, category_id=1, bbox=[0, 0, side, side],
                          segmentation=dict(size=[side, side], counts=[0, side * side])) for n in range(masks)])).encode()
    drawn, other, draw = [], {}, label_exchange.decode_rle

    def another_request():
        start = time.monotonic()
        other["status"] = api.get(f"/api/v2/projects/{project}").status_code   # what every screen of the project reads first
        other["seconds"], other["drawn"] = time.monotonic() - start, len(drawn)

    waiting = threading.Thread(target=another_request)

    def watched(*args):
        if not drawn:
            waiting.start()
        drawn.append(time.monotonic())
        return draw(*args)

    monkeypatch.setattr(label_exchange, "decode_rle", watched)
    reply = import_labels(api, project, [("part.png", photo.getvalue()), ("labels.json", raw)], format="coco", reviewed=False)
    if drawn:
        waiting.join(120)
    assert reply.status_code == 200, reply.text
    assert len(drawn) == masks and other["status"] == 200, other
    print(f"Draw {drawn[-1] - drawn[0]:.3f} s, GET {other['seconds']:.3f} s after {other['drawn']} masks")
    assert other["drawn"] < masks and other["seconds"] < 1, other


def marks(*photos):
    """One COCO file with any mix of masks and rectangles, in photo order."""
    files, images, rows = [], [], []
    for i, (name, kinds) in enumerate(photos):
        files.append((name, png(dot=i)))
        images.append(dict(id=i, file_name=name, width=64, height=64))
        for kind in kinds:
            row = dict(id=len(rows), image_id=i, category_id=1, bbox=[0, 0, 20, 20])
            if kind == "mask":
                row["segmentation"] = dict(size=[64, 64], counts=[0, 4096])
            rows.append(row)
    doc = dict(images=images, categories=[dict(id=1, name="scratch")], annotations=rows)
    return [*files, ("labels.json", json.dumps(doc).encode())]


def test_three_hundred_masks_on_a_twelve_megapixel_photo_are_accepted(server):
    _, api = server
    pid = create(api, "시험 사진의 마스크", "detection")
    photo = io.BytesIO()
    Image.new("RGB", (4000, 3000)).save(photo, "PNG")
    doc = dict(images=[dict(id=1, file_name="part.png", width=4000, height=3000)],
               categories=[dict(id=1, name="scratch")],
               annotations=[dict(id=i, image_id=1, category_id=1, segmentation=dict(
                   size=[3000, 4000], counts=[i * 3000, 50, 12_000_000 - i * 3000 - 50])) for i in range(300)])
    files = [("part.png", photo.getvalue()), ("labels.json", json.dumps(doc).encode())]
    reply = import_labels(api, pid, files, format="coco", reviewed=False)
    assert reply.status_code == 200, reply.text
    assert reply.json()["preview"]["labelsPerClass"] == {"scratch": 300}


@pytest.mark.parametrize("task,last", [("detection", "mask"), ("segmentation", "box")])
def test_mask_limit_is_per_photo_and_checked_before_the_first_drawing(server, monkeypatch, task, last):
    _, api = server
    pid = create(api, "마스크 합계 " + task, task)
    monkeypatch.setattr(label_exchange, "MASK_PIXELS_PER_PHOTO", 3 * 4096)
    options = dict(format="coco", reviewed=False)
    first = ("first.png", ["mask"] * 2)
    for n in (2, 3):
        files = marks(first, ("next.png", ["mask"] + [last] * (n - 1)))
        reply = import_labels(api, pid, files, **options)
        assert reply.status_code == 200, reply.text
        assert reply.json()["preview"]["labelsPerClass"] == {"scratch": 2 + n}

    def unexpected(*args, **kwargs):
        pytest.fail("Drew a mask before checking all photos")

    monkeypatch.setattr(label_exchange, "decode_rle", unexpected)
    monkeypatch.setattr(label_exchange.segmentation, "render", unexpected)
    files = marks(first, ("next.png", ["mask"] * 3 + [last]))
    refused = import_labels(api, pid, files, **options)
    assert refused.status_code == 422
    message = refused.json()["message"]
    assert "next.png" in message and "12,288" in message


@pytest.mark.parametrize("task,kind", [("detection", "mask"), ("segmentation", "mask"), ("segmentation", "box")])
def test_cancel_stops_drawing_inside_a_photo(server, monkeypatch, task, kind):
    _, api = server
    pid = create(api, "마스크 중지 " + task + kind, task)
    base = f"/api/v2/projects/{pid}"
    files = marks(("part.png", [kind] * 5))
    options = dict(format="coco", reviewed=False)
    token = import_labels(api, pid, files, **options).raise_for_status().json()["preview"]["previewToken"]
    jid = api.post(base + "/imports/reserve").raise_for_status().json()["id"]
    target, name = (label_exchange, "decode_rle") if kind == "mask" else (label_exchange.segmentation, "render")
    draw = getattr(target, name)
    drawn = []

    def cancel(*args, **kwargs):
        drawn.append(1)
        if len(drawn) == 1:
            reply = api.post(f"{base}/jobs/{jid}/cancel")
            assert reply.status_code == 202, reply.text
        return draw(*args, **kwargs)

    monkeypatch.setattr(target, name, cancel)
    stopped = api.post(base + "/label-imports/apply", json=dict(options, previewToken=token, jobId=jid))
    assert stopped.status_code == 409 and stopped.json()["code"] == "import_cancelled"
    assert len(drawn) == 1
    assert api.get(base + "/photos").json()["items"] == []


def test_an_edit_during_drawing_prevents_an_outdated_apply(server, monkeypatch):
    app, api = server
    pid = create(api, "마스크를 그리는 중 변경", "detection")
    project = project_of(app, pid)
    base = f"/api/v2/projects/{pid}"
    files = marks(("part.png", ["mask"]))
    options = dict(format="coco", reviewed=False)
    token = import_labels(api, pid, files, **options).raise_for_status().json()["preview"]["previewToken"]
    draw = label_exchange.decode_rle

    def edit(*args):
        with store.transaction(project) as state:
            state["labels"] = ["다른 종류"]
        return draw(*args)

    monkeypatch.setattr(label_exchange, "decode_rle", edit)
    changed = api.post(base + "/label-imports/apply", json=dict(options, previewToken=token))
    assert changed.status_code == 409 and changed.json()["code"] == "preview_changed"
    assert api.get(base + "/photos").json()["items"] == []
