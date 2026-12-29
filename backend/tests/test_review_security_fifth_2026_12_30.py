"""Fifth independent security review (docs/rebuild/review-security-fifth-2026-12-30.md).

Every test here reproduces one finding and is a strict expected failure until it is repaired, as S5-1 is.
``Unsafe`` is raised only by the last statement of a test, which states the safe behaviour, so that another error is not taken
for the finding.
"""
import io
import json
import threading
import time

from PIL import Image
import pytest

from backend.api.v2 import label_exchange
from backend.tests.photo_shown import look
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_api_v2_label_exchange import upload as import_labels
from backend.tests.test_crosscheck_review_guard_2026_12_20 import assign
from backend.tests.test_crosscheck_verdict import decide, goodbad, held_pass, stand_in, terminal, upload
from backend.tests.test_team_server import login, team  # noqa: F401


class Unsafe(AssertionError):
    """The product did the unsafe thing. Nothing else may satisfy the expected failure."""


def require(condition, evidence):
    if not condition:
        raise Unsafe(evidence)


def finding(number):
    return pytest.mark.xfail(strict=True, raises=Unsafe, reason=number)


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
@finding("S5-2")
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
    assert reply.status_code in (200, 413, 422), reply.text
    if drawn:
        waiting.join(120)
        assert other["status"] == 200, other
    require(not drawn or other["drawn"] < masks,
            f"{len(raw):,} bytes of masks were drawn for {drawn[-1] - drawn[0]:.1f} s; another request of the project "
            f"was answered after {other['seconds']:.1f} s" if drawn else "")
