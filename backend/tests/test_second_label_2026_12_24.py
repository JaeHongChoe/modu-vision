"""The second person for a label: nothing is confirmed unseen, and nothing that was found is lost."""
import base64
import io

import numpy as np
import pytest
from PIL import Image

from backend.api.v2 import label_quality as lq
from backend.api.v2 import label_requests, moves, store
from backend.tests.test_api_v2 import imported
from backend.tests.test_crosscheck_verdict import goodbad, project_of
from backend.tests.test_label_quality import photo_bytes, second_item, setup
from backend.tests.test_label_requests import act, as_user, ask, marked, one
from backend.tests.test_team_server import login, team  # noqa: F401

NOTE = "사진을 확대하여 확인했습니다."


def stored(app, path):
    project = project_of(app.state.core, path.rsplit("/", 1)[-1])
    return project, store.read_state(project)


def queue(client, path):
    return client.get(path + "/review").raise_for_status().json()["items"]


def square(x, y, size, cls="scratch"):
    return dict(cls=cls, points=[[x, y], [x + size - 1, y], [x + size - 1, y + size - 1], [x, y + size - 1]])


def label(client, headers, path, photo, task, marks):
    url = f"{path}/photos/{photo['id']}"
    if task == "detection":
        body = dict(boxes=[dict(m, id=f"b{i}") for i, m in enumerate(marks)])
        url += "/annotation"
    else:
        body = dict(strokes=[dict(m, kind="polygon") for m in marks], base="empty")
        url += "/mask"
    client.put(url, headers=headers, json=dict(body, revision=photo["revision"], reviewed=True)).raise_for_status()


def compared(team, task, first, second, size=(200, 100), labels=("scratch", "dent")):
    """The member's label, my own marks beside it, and the item that waits for my decision."""
    app, client = team
    path, photo = setup(app, client, task, labels=labels, size=size)
    label(client, login(client, "member"), path, photo, task, first)
    client.headers.update(login(client, "admin"))
    item = second_item(client, path, None)["id"]
    reply = client.post(path + "/review/label-check", json={
        "item": item, ("boxes" if task == "detection" else "regions"): second})
    return app, client, path, photo["id"], item, reply.raise_for_status().json()["result"]


def agree(client, path, item, answer, **extra):
    return client.post(path + "/review/label-check/agree", json=dict(dict(item=item, extraMarks=answer, note=NOTE), **extra))


# ---------------------------------------------------------------- a rejected label (S284)


def test_a_rejected_label_of_a_photo_from_a_server_folder_returns_to_its_first_person(team, tmp_path_factory, monkeypatch):
    app, client = team
    path, _ = setup(app, client, "classification", size=(64, 64))
    admin = login(client, "admin")
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(path + "/access/assignment", headers=admin, json={"userId": member, "role": "manager"}).raise_for_status()
    # Outside the data folder of the server: a folder that overlaps with it is refused.
    files = tmp_path_factory.mktemp("files")
    received = files / "received"
    source = received / "scratch"
    source.mkdir(parents=True)
    (source / "sorted.png").write_bytes(photo_bytes(72, 72))
    monkeypatch.setenv("MODU_INSPECTION_ROOTS", str(files))
    added = client.post("/api/v2/server/inspection-folders", headers=admin, json={"name": "입고", "input": str(received)})
    assert added.status_code == 201, added.text
    headers = login(client, "member")
    options = dict(folder="입고", format="folders", reviewed=True)
    preview = client.post(path + "/label-imports/folder", headers=headers, json=options).raise_for_status().json()["preview"]
    done = client.post(path + "/label-imports/folder", headers=headers, json=dict(options, previewToken=preview["previewToken"]))
    assert done.json()["job"]["import"]["added"] == 1, done.text
    photo, = [p for p in client.get(path + "/photos").json()["items"] if p["name"] == "sorted.png"]
    assert photo["label"] == "scratch" and photo["reviewed"] is True and photo["labelSource"] == "folders"

    as_user(client, "admin")
    item = second_item(client, path, None)["id"]
    client.post(path + "/labels", json={"name": "정상"}).raise_for_status()
    client.post(path + "/review/label-check", json={"item": item, "label": "정상"}).raise_for_status()
    act(client, path, item, "disagree", reasons=["wrong_class"], note="반사광입니다.").raise_for_status()
    assert_returned(app, client, path, photo["id"], "scratch")
    # The label given again is confirmed as before and waits for a second person again.
    as_user(client, "member")
    client.patch(f"{path}/photos/{photo['id']}", json={
        "label": "정상", "revision": one(client, path, photo["id"])["revision"]}).raise_for_status()
    assert one(client, path, photo["id"])["reviewed"] is True
    as_user(client, "admin")
    assert [i["kind"] for i in queue(client, path) if i["photoId"] == photo["id"]] == ["second"]


def assert_returned(app, client, path, photo_id, previous):
    _, state = stored(app, path)
    photo = state["photos"][photo_id]
    assert photo["label"] is None and not photo.get("reviewed", False)
    # Nobody is asked to confirm a photo without a label: neither the person who rejected it nor the first one.
    for name in ("admin", "member"):
        as_user(client, name)
        waiting, = [i for i in queue(client, path) if i["photoId"] == photo_id]
        assert waiting["kind"] == "photo", (name, waiting)
        rejection = waiting["rejection"]
        assert rejection["reasons"] == ["wrong_class"] and rejection["note"] == "반사광입니다."
        assert (rejection["previousLabel"], rejection["by"]) == (previous, "admin")


@pytest.mark.parametrize("source", [None, "folders"])
def test_a_rejected_label_of_an_anomaly_photo_returns_to_its_first_person(team, source):
    app, client = team
    path, photo = setup(app, client, "anomaly", size=(64, 64))
    project, _ = stored(app, path)
    if source:
        with store.transaction(project) as state:
            state["photos"][photo["id"]].update(labelSource=source, reviewed=False)
    as_user(client, "member")
    client.patch(f"{path}/photos/{photo['id']}", json={
        "label": "defect", "revision": one(client, path, photo["id"]).get("revision", 0)}).raise_for_status()
    as_user(client, "admin")
    item = second_item(client, path, None)["id"]
    client.post(path + "/review/label-check", json={"item": item, "label": "good"}).raise_for_status()
    act(client, path, item, "disagree", reasons=["wrong_class"], note="반사광입니다.").raise_for_status()
    assert_returned(app, client, path, photo["id"], "defect")


def test_nobody_agrees_with_a_photo_without_a_label(team):
    """The label went after the second person had taken the check and given theirs, as a rejection of old leaves it."""
    app, client = team
    path, photo = setup(app, client, "classification", labels=("scratch", "정상"), size=(64, 64))
    as_user(client, "member")
    client.patch(f"{path}/photos/{photo['id']}", json={"label": "scratch", "revision": 0}).raise_for_status()
    as_user(client, "admin")
    item = second_item(client, path, None)["id"]
    client.post(path + "/review/label-check", json={"item": item, "label": "정상"}).raise_for_status()
    project, _ = stored(app, path)
    with store.project_lock(project), moves.journaled(project), store.transaction(project) as state:
        store.move_photo(project, state, photo["id"], None)
        state["photos"][photo["id"]]["reviewed"] = True
    refused = act(client, path, item, "agree", note=NOTE)
    assert refused.status_code == 404 and refused.json()["code"] == "not_found"
    waiting, = [i for i in client.get(path + "/review").json()["items"] if i.get("photoId") == photo["id"]]
    assert waiting["kind"] == "photo"


def test_a_photo_rejected_before_this_rule_returns_to_its_first_person(team):
    app, client = team
    path, photo = setup(app, client, "classification", labels=("scratch", "정상"), size=(64, 64))
    as_user(client, "member")
    client.patch(f"{path}/photos/{photo['id']}", json={"label": "scratch", "revision": 0}).raise_for_status()
    project, _ = stored(app, path)
    with store.project_lock(project), moves.journaled(project), store.transaction(project) as state:
        store.move_photo(project, state, photo["id"], None)
        state["photos"][photo["id"]]["reviewed"] = True
    for name in ("admin", "member"):
        as_user(client, name)
        rows = [i for i in client.get(path + "/review").json()["items"] if i.get("photoId") == photo["id"]]
        assert [i["kind"] for i in rows] == ["photo"], name
    # Nobody counts it as confirmed: not the number told before the check is on, the person's own or a request.
    as_user(client, "admin")
    assert client.get(path + "/label-quality/waiting").json() == {"labels": 0, "imported": 0}
    assert sum(p["confirmed"] for p in client.get(path + "/label-quality").json()["people"]) == 0
    now = client.get(path + "/photos").json()["items"][0]
    asked = client.post(path + "/label-requests", json={
        "photos": [{"photoId": photo["id"], "revision": now["revision"]}],
        "proposal": {"kind": "label", "label": "정상"}, "reason": "조명 반사로 보임"})
    assert asked.status_code == 409 and asked.json()["code"] == "label_unconfirmed"
    check = client.get(f"{path}/label-requests/photo/{photo['id']}").json()
    assert (check["unconfirmed"], check["current"]["reviewed"]) == (True, False)
    as_user(client, "member")
    # The claim to label it again outlives the next stored change of the project.
    act(client, path, rows[0]["id"], "claim").raise_for_status()
    client.post(path + "/labels", json={"name": "dent"}).raise_for_status()
    kept = [i for i in client.get(path + "/review").json()["items"] if i.get("photoId") == photo["id"]]
    assert kept[0]["claimedBy"] == "member"


# ---------------------------------------------------------------- a defect only the second person found (S288)


BOX = dict(cls="scratch", x=10, y=10, w=40, h=20)
MINE = dict(cls="dent", x=150, y=60, w=12, h=12)


def test_an_agreement_adds_my_box_with_me_as_its_author(team):
    app, client, path, pid, item, result = compared(team, "detection", [BOX], [BOX, MINE])
    assert result["secondOnly"] == [1] and result["missedByFirst"] == 1
    # The ordinary agreement names what is missing and stores nothing, with a note and without one.
    assert act(client, path, item, "agree").json()["code"] == "agreement_note_required"
    refused = act(client, path, item, "agree", note=NOTE)
    assert refused.status_code == 422 and refused.json()["code"] == "second_marks_unanswered"
    # Nor does an answer that the ordinary route does not know pass for one.
    assert act(client, path, item, "agree", note=NOTE, extraMarks="add").json()["code"] == "second_marks_unanswered"
    assert agree(client, path, item, "add", note="").json()["code"] == "agreement_note_required"
    assert agree(client, path, item, "later").status_code == 422
    _, state = stored(app, path)
    assert len(state["photos"][pid]["boxes"]) == 1 and item not in state.get("reviewResults", {})

    reply = agree(client, path, item, "add")
    assert reply.status_code == 200 and reply.json() == {"item": item}, reply.text
    _, state = stored(app, path)
    photo = state["photos"][pid]
    kept, added = photo["boxes"]
    assert {k: kept[k] for k in BOX} == BOX and kept["id"] == "b0"
    assert {k: added[k] for k in MINE} == MINE and added["createdBy"] == "admin" and added["id"] not in ("b0", "")
    assert photo["reviewed"] and photo["reviewedBy"] == "admin" and photo["revision"] == 2
    assert state["reviewResults"][item]["extraMarks"] == "add" and state["reviewResults"][item]["who"] == "admin"
    recent, = client.get(path + "/label-quality").json()["recent"]
    assert (recent["decision"], recent["extraMarks"], recent["secondOnly"]) == ("agree", "add", 1)
    assert recent["photoAvailable"] is True
    # Nothing is confirmed unseen: the changed label waits for a different person, not for the one who drew in it.
    assert not queue(client, path)
    as_user(client, "member")
    again, = queue(client, path)
    assert again["kind"] == "second" and again["firstReviewer"] == "admin"


def test_an_agreement_says_that_my_mark_was_wrong(team):
    app, client, path, pid, item, _ = compared(team, "detection", [BOX], [BOX, MINE])
    agree(client, path, item, "wrong").raise_for_status()
    _, state = stored(app, path)
    photo = state["photos"][pid]
    assert len(photo["boxes"]) == 1 and photo["revision"] == 1 and photo["reviewedBy"] == "member"
    assert state["reviewResults"][item]["extraMarks"] == "wrong"
    recent, = client.get(path + "/label-quality").json()["recent"]
    assert (recent["decision"], recent["extraMarks"], recent["note"]) == ("agree", "wrong", NOTE)


def test_there_is_nothing_to_answer_when_the_label_has_all_my_marks(team):
    _, client, path, _, item, result = compared(team, "detection", [BOX, MINE], [BOX])
    assert result["secondOnly"] == [] and result["below"] and result["missedByFirst"] == 0
    refused = agree(client, path, item, "add")
    assert refused.status_code == 409 and refused.json()["code"] == "no_second_marks"
    assert agree(client, path, "photo/x", "add").status_code == 404
    act(client, path, item, "agree", note=NOTE).raise_for_status()


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_my_marks_are_not_added_to_a_label_that_changed_meanwhile(team, task):
    first = BOX if task == "detection" else square(10, 10, 30)
    mine = MINE if task == "detection" else square(120, 40, 12)
    moved = dict(BOX, x=BOX["x"] + 4) if task == "detection" else square(14, 10, 30)
    app, client, path, pid, item, result = compared(team, task, [first], [first, mine])
    assert result["secondOnly"] == [1]
    # The first person saves the label again after my marks were handed in, as an earlier page or a lapsed claim allows.
    client.post(path + "/review/actions", json={"item": item, "action": "release"}).raise_for_status()
    label(client, login(client, "member"), path, one(client, path, pid), task, [moved])
    before = stored(app, path)[1]["photos"][pid]
    as_user(client, "admin")
    refused = agree(client, path, item, "add")
    assert refused.status_code in (404, 409), refused.text
    after = stored(app, path)[1]
    assert after["photos"][pid] == before and item not in after.get("reviewResults", {})


def test_only_the_person_who_took_the_check_can_answer(team):
    _, client, path, _, item, _ = compared(team, "detection", [BOX], [MINE])
    client.post(path + "/review/actions", json={"item": item, "action": "release"}).raise_for_status()
    assert agree(client, path, item, "add").status_code == 409
    as_user(client, "member")
    assert agree(client, path, item, "add").status_code in (404, 409)


def test_an_agreement_paints_my_area_and_keeps_every_pixel_of_the_first_person(team):
    first, mine = square(10, 10, 30), square(120, 40, 12)
    app, client, path, pid, item, result = compared(team, "segmentation", [first], [square(12, 12, 30), mine])
    # The small area is a defect of its own although the class overlaps elsewhere.
    assert result["secondOnly"] == [1] and result["missedByFirst"] == 1 and result["classes"][0]["missedBySecond"] == 0
    _, state = stored(app, path)
    before = lq.first_mask(state["photos"][pid])[0]
    assert act(client, path, item, "agree", note=NOTE).json()["code"] == "second_marks_unanswered"
    agree(client, path, item, "add").raise_for_status()
    _, state = stored(app, path)
    photo = state["photos"][pid]
    after, palette = lq.first_mask(photo)
    assert palette == ["scratch"] and photo["defectPixels"] == {"scratch": int((after > 0).sum())}
    assert (after[before > 0] == before[before > 0]).all()
    assert int((after > 0).sum() - (before > 0).sum()) == 144 and after[45, 125] == 1
    assert photo["reviewedBy"] == "admin" and photo["revision"] == 2 and photo["reviewed"]
    decision = state["reviewResults"][item]
    assert (decision["extraMarks"], decision["who"]) == ("add", "admin")
    assert state["labelAgreements"][item]["secondReviewer"] == "admin"


def test_an_area_on_a_different_kind_is_not_painted_over_the_first_person(team):
    app, client, path, pid, item, result = compared(
        team, "segmentation", [square(10, 10, 30)], [square(12, 12, 20, "dent")])
    assert result["secondOnly"] == [0] and result["classes"][1]["missedBySecond"] == 1
    refused = agree(client, path, item, "add")
    assert refused.status_code == 409 and refused.json()["code"] == "marks_overlap"
    _, state = stored(app, path)
    assert state["photos"][pid]["defectPixels"] == {"scratch": 900} and state["photos"][pid]["revision"] == 1
    assert item not in state.get("reviewResults", {})
    act(client, path, item, "disagree", reasons=["wrong_class"]).raise_for_status()


def test_each_area_is_compared_by_itself():
    pixels = np.zeros((100, 200), dtype=bool)
    pixels[10:40, 10:40] = pixels[50:54, 100:104] = True
    # My one region covers the large area; the small one of the first person is missing in my marks.
    assert lq.separate_marks(pixels, [square(12, 12, 30)]) == (1, [])
    assert lq.separate_marks(pixels, [square(12, 12, 30), square(101, 51, 8)]) == (0, [])
    assert lq.separate_marks(pixels, [square(150, 80, 6)]) == (2, [0])
    # Areas that only touch at an edge are two defects.
    assert lq.separate_marks(pixels, [square(39, 10, 30)]) == (2, [0])
    assert lq.unmatched_boxes([BOX], [MINE, BOX, dict(BOX, x=100)]) == [0, 2]


def test_a_comparison_stored_before_this_rule_asks_the_same_question(team):
    app, client, path, _, item, _ = compared(
        team, "segmentation", [square(10, 10, 30)], [square(12, 12, 30), square(120, 40, 12)])
    project, _ = stored(app, path)
    with store.transaction(project) as state:
        del state["labelAgreements"][item]["secondOnly"]
        state["labelAgreements"][item]["classes"][0]["missedByFirst"] = 0
        state["labelAgreements"][item]["missedByFirst"] = 0
    shown = client.get(path + "/review/label-check", params={"item": item}).json()["result"]
    assert shown["secondOnly"] == [1] and shown["missedByFirst"] == 1 and shown["below"]
    assert act(client, path, item, "agree", note=NOTE).json()["code"] == "second_marks_unanswered"


def test_marks_are_not_added_while_a_request_to_correct_them_is_open(team):
    app, client, path, pid, item, _ = compared(team, "detection", [BOX], [BOX, MINE])
    asked = ask(client, path, one(client, path, pid), dict(kind="revise"))
    assert asked.status_code == 201, asked.text
    refused = agree(client, path, item, "add")
    assert refused.status_code == 409 and refused.json()["code"] == "label_request_open"
    _, state = stored(app, path)
    assert len(state["photos"][pid]["boxes"]) == 1


# ---------------------------------------------------------------- a request that deletes marks (S286)


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_a_change_that_deletes_marks_needs_a_reason(team, task):
    app, client = team
    _, base, project, pid = marked(app, client, task)
    request, = ask(client, base, one(client, base, pid), dict(kind="no_defect")).json()["items"]
    assert request["original"]["marks"] == 1
    item = "correction/" + request["id"]
    as_user(client, "member")
    act(client, base, item, "claim").raise_for_status()
    before = store.read_state(project)["photos"][pid]
    for note in ("", "  ", "네"):
        refused = act(client, base, item, "agree", note=note)
        assert refused.status_code == 422 and refused.json()["code"] == "correction_reason_required", refused.text
        assert refused.json()["details"] == {"deletedMarks": 1}
        assert store.read_state(project)["photos"][pid] == before
    act(client, base, item, "agree", note=NOTE).raise_for_status()
    photo = store.read_state(project)["photos"][pid]
    assert not photo.get("boxes") and not photo.get("defectPixels") and photo["reviewedBy"] == "member"
    listed, = client.get(base + "/label-requests").json()["items"]
    assert listed["state"] == "confirmed" and listed["note"] == NOTE


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_corrected_marks_that_leave_a_place_need_a_reason(team, task):
    app, client = team
    _, base, _, pid = marked(app, client, task)
    request, = ask(client, base, one(client, base, pid), dict(kind="revise")).json()["items"]
    item = "correction/" + request["id"]
    as_user(client, "member")
    act(client, base, item, "claim").raise_for_status()

    def save(x, y):
        photo = one(client, base, pid)
        mark = dict(cls="scratch", x=x, y=y, w=40, h=20) if task == "detection" else dict(
            cls="scratch", points=[[x, y], [x + 40, y], [x + 40, y + 30]])
        label(client, {}, base, photo, task, [mark])

    save(120, 50)
    refused = act(client, base, item, "agree")
    assert refused.status_code == 422 and refused.json()["code"] == "correction_reason_required"
    # A mark that was only moved a little is still the same defect.
    save(14, 12)
    act(client, base, item, "agree").raise_for_status()


@pytest.mark.parametrize("task,defect,good,other", [
    ("classification", "NG", "OK", "찍힘"), ("anomaly", "defect", "good", None)])
def test_the_good_label_in_place_of_a_defect_needs_a_reason_like_a_deleted_mark(team, task, defect, good, other):
    app, client = team
    as_user(client, "admin")
    if task == "classification":
        pid, base, project = goodbad(app.state.core, client, "양품으로 변경")
        client.post(base + "/labels", json={"name": other}).raise_for_status()
        photo, second = [dict(p) for p in _two_photos(client, base, pid)]
    else:
        base, photo = setup(app, client, task)
        as_user(client, "admin")
        project, second = project_of(app.state.core, base.rsplit("/", 1)[-1]), None
        client.patch(f"{base}/photos/{photo['id']}",
                     json={"label": defect, "revision": photo["revision"]}).raise_for_status()
        photo = one(client, base, photo["id"])
    assert photo["label"] == defect
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(base + "/access/assignment", json={"userId": uid, "role": "labeller"}).raise_for_status()

    def requested(row, label):
        as_user(client, "admin")
        request, = ask(client, base, one(client, base, row["id"]), dict(kind="label", label=label)).json()["items"]
        as_user(client, "member")
        act(client, base, "correction/" + request["id"], "claim").raise_for_status()
        return "correction/" + request["id"]

    item = requested(photo, good)
    before = store.read_state(project)["photos"][photo["id"]]
    for note in ("", "  ", "네"):
        refused = act(client, base, item, "agree", note=note)
        assert refused.status_code == 422 and refused.json()["code"] == "correction_reason_required", refused.text
        assert store.read_state(project)["photos"][photo["id"]] == before
    act(client, base, item, "agree", note=NOTE).raise_for_status()
    assert store.read_state(project)["photos"][photo["id"]]["label"] == good
    # The other way, and from one kind of defect to another, no defect goes.
    act(client, base, requested(photo, defect), "agree").raise_for_status()
    if other:
        act(client, base, requested(second, other), "agree").raise_for_status()
        assert store.read_state(project)["photos"][second["id"]]["label"] == other


def _two_photos(client, base, pid):
    imported(client, pid, per_label=4)
    return [p for p in client.get(base + "/photos", params={"limit": 200}).json()["items"] if p["label"] == "NG"][:2]


def test_areas_are_counted_as_deleted_only_when_nothing_of_them_is_left():
    def mask(*areas):
        pixels = np.zeros((60, 60), dtype=np.uint8)
        for x, y, size, value in areas:
            pixels[y:y + size, x:x + size] = value
        out = io.BytesIO()
        Image.fromarray(pixels).save(out, "PNG")
        return dict(maskPng=base64.b64encode(out.getvalue()).decode("ascii"), maskClasses=["a", "b"])

    two = mask((5, 5, 20, 1), (40, 40, 6, 1))
    assert lq.deleted_marks("segmentation", two, {}) == 2
    assert lq.deleted_marks("segmentation", two, mask((5, 5, 20, 1))) == 1
    # A smaller mark inside the old one, or another kind at the same place, still shows the defect.
    assert lq.deleted_marks("segmentation", two, mask((12, 12, 3, 2), (41, 41, 6, 2))) == 0
    assert lq.deleted_marks("detection", dict(boxes=[BOX, MINE]), dict(boxes=[dict(BOX, cls="dent")])) == 1
    assert lq.deleted_marks("classification", dict(label="a"), {}) == 0
    assert label_requests.MIN_REASON == 2
