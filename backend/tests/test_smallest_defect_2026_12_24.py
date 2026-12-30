"""The size of the smallest defect of a project: what counts as labelled, who may state one, and which one is used."""
from __future__ import annotations

import base64
from contextlib import closing
import io
import sqlite3

from PIL import Image, ImageDraw
import pytest

from backend.api.v2 import smallest_defect, store
from backend.tests.test_api_v2 import create, server  # noqa: F401  (fixture)
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)


def picture(size, shade=0):
    out = io.BytesIO()
    Image.new("RGB", size, (90, 120, shade)).save(out, "PNG")
    return out.getvalue()


def project(api, task, sizes, label="scratch"):
    base = "/api/v2/projects/" + create(api, "가장 작은 불량", task)
    for number, size in enumerate(sizes):
        api.post(base + "/imports", files={"files": (f"{number}.png", picture(size, number))}).raise_for_status()
    if task != "classification":
        api.post(base + "/labels", json={"name": label}).raise_for_status()
    return base, {row["name"]: row["id"] for row in api.get(base + "/photos").json()["items"]}


def ask(api, base):
    return api.get(base + "/smallest-defect").raise_for_status().json()


def boxes(api, base, photo, *sizes, reviewed=True):
    revision = next(row for row in api.get(base + "/photos").json()["items"] if row["id"] == photo).get("revision", 0)
    body = [dict(id=str(i), cls="scratch", x=2, y=2, w=w, h=h) for i, (w, h) in enumerate(sizes)]
    api.put(f"{base}/photos/{photo}/annotation",
            json=dict(revision=revision, reviewed=reviewed, boxes=body)).raise_for_status()


def paint(api, base, photo, size, *shapes, reviewed=True, classes=("scratch",)):
    """A shape may name its class as a fifth value: 1, the first one, or 2."""
    revision = next(row for row in api.get(base + "/photos").json()["items"] if row["id"] == photo).get("revision", 0)
    mask = Image.new("L", size)
    for shape in shapes:
        ImageDraw.Draw(mask).rectangle(shape[:4], fill=shape[4] if len(shape) > 4 else 1)
    out = io.BytesIO()
    mask.save(out, "PNG")
    answer = api.put(f"{base}/photos/{photo}/mask", json=dict(
        revision=revision, reviewed=reviewed, maskClasses=list(classes), pngBase64=base64.b64encode(out.getvalue()).decode()))
    assert answer.status_code == 200, answer.text


def test_the_short_side_of_the_smallest_confirmed_box_counts_in_the_pixels_of_its_own_photo(server):  # noqa: F811
    _, api = server
    base, ids = project(api, "detection", [(400, 300), (100, 80), (200, 200)])
    assert ask(api, base) == dict(pixels=None, labelled=None, stated=None, complete=True, canEdit=True)
    boxes(api, base, ids["0.png"], (40, 12), (9, 60))
    boxes(api, base, ids["1.png"], (30, 11))       # a smaller photo: nothing is scaled between them
    boxes(api, base, ids["2.png"], (3, 3), reviewed=False)   # nobody confirmed it
    found = ask(api, base)
    assert found["labelled"] == dict(pixels=9, photoId=ids["0.png"], photoName="0.png") and found["pixels"] == 9


def test_a_turned_box_counts_with_its_own_short_side():
    turned = dict(x=0, y=0, w=50, h=50, rotated=dict(cx=25, cy=25, width=68, height=4, angle=45))
    assert smallest_defect.box_side(turned) == 4
    assert smallest_defect.box_side(dict(x=0, y=0, w=50, h=7, rotated=None)) == 7


def test_the_largest_region_of_a_mask_counts_and_of_these_the_smallest_photo(server):  # noqa: F811
    app, api = server
    base, ids = project(api, "segmentation", [(200, 100), (120, 90), (120, 90)])
    paint(api, base, ids["0.png"], (200, 100), (10, 10, 39, 29), (100, 50, 100, 50))   # 30 x 20 and a crumb of 1 pixel
    paint(api, base, ids["1.png"], (120, 90), (5, 5, 10, 60))                          # 6 x 56
    paint(api, base, ids["2.png"], (120, 90), (5, 5, 6, 6), reviewed=False)
    assert ask(api, base)["labelled"] == dict(pixels=6, photoId=ids["1.png"], photoName="1.png")
    # A changed mask is measured again, one that was not changed is read from the file; a damaged file is made again.
    smallest_defect._answers.clear()
    paint(api, base, ids["1.png"], (120, 90), (5, 5, 44, 60))
    smallest_defect._answers.clear()
    assert ask(api, base)["labelled"]["pixels"] == 20
    (store.v2_dir(project_of(app, base.rsplit("/", 1)[1])) / smallest_defect.FILE).write_bytes(b"no database" * 500)
    smallest_defect._answers.clear()
    assert ask(api, base)["labelled"]["pixels"] == 20


def side(size, *shapes):
    """Of a mask with these rectangles: (left, top, width, height, class)."""
    mask = Image.new("L", size)
    for x, y, w, h, value in shapes:
        ImageDraw.Draw(mask).rectangle((x, y, x + w - 1, y + h - 1), fill=value)
    out = io.BytesIO()
    mask.save(out, "PNG")
    return smallest_defect.mask_side(base64.b64encode(out.getvalue()))


def test_each_class_of_a_mask_counts_with_its_largest_region():
    stain, scratch = (10, 10, 60, 50, 1), (100, 10, 40, 4, 2)
    assert side((200, 100), stain, scratch) == 4                         # a small one beside a large one of another class
    assert side((200, 100), stain, (70, 10, 5, 50, 2)) == 5              # they touch: still two regions
    assert side((200, 100), stain, (100, 10, 40, 4, 1)) == 50            # of the same class: not measured, the card says so
    assert side((200, 100), stain, (100, 10, 1, 1, 1), (110, 10, 2, 2, 1)) == 50          # crumbs of the painted edge
    assert side((200, 100), stain, (100, 10, 2, 9, 2)) == 50             # a class that is only a crumb does not count
    assert side((200, 100), stain, (100, 10, 3, 9, 2)) == 3              # the limit itself counts
    assert side((200, 100), (5, 5, 2, 30, 1)) == 2                       # the only region of the photo
    assert side((200, 100), (5, 5, 2, 30, 1), (20, 5, 1, 9, 2)) == 2     # none reaches the limit: the largest one
    assert side((200, 100)) is None


def test_sizes_of_the_old_rule_are_measured_again(server):  # noqa: F811
    app, api = server
    base, ids = project(api, "segmentation", [(200, 100)])
    api.post(base + "/labels", json={"name": "stain"}).raise_for_status()
    paint(api, base, ids["0.png"], (200, 100), (10, 10, 69, 59, 1), (100, 10, 139, 13, 2), classes=("stain", "scratch"))
    revision = next(iter(api.get(base + "/photos").json()["items"]))["revision"]
    file = store.v2_dir(project_of(app, base.rsplit("/", 1)[1])) / smallest_defect.FILE
    file.unlink(missing_ok=True)
    with closing(sqlite3.connect(file)) as db, db:
        db.execute("create table sizes(photo text primary key, revision integer, side real) without rowid")
        db.execute("insert into sizes values(?,?,50)", (ids["0.png"], revision))   # all classes as one: the stain
    smallest_defect._answers.clear()
    assert ask(api, base)["labelled"] == dict(pixels=4, photoId=ids["0.png"], photoName="0.png")
    with closing(sqlite3.connect(file)) as db:
        assert db.execute("select name from sqlite_master where type='table'").fetchall() == [(smallest_defect.SIZES,)]
        assert db.execute(f"select photo, revision, side from {smallest_defect.SIZES}").fetchall() == [
            (ids["0.png"], revision, 4)]


def test_masks_that_take_too_long_are_measured_by_the_next_question(server, monkeypatch):  # noqa: F811
    _, api = server
    base, ids = project(api, "segmentation", [(60, 60)] * 3)
    for number, name in enumerate(ids):
        paint(api, base, ids[name], (60, 60), (5, 5, 30 - 5 * number, 50))
    clock = iter(range(0, 10_000, 1))
    monkeypatch.setattr(smallest_defect.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(smallest_defect, "BUDGET", 2)
    smallest_defect._answers.clear()
    first = ask(api, base)
    assert first["complete"] is False
    for _ in range(3):
        last = ask(api, base)
    assert last["complete"] is True and last["labelled"]["pixels"] == 16


def test_whole_photo_labels_have_no_size_and_the_smaller_of_two_known_sizes_counts(server):  # noqa: F811
    _, api = server
    base, _ = project(api, "classification", [(100, 100)])
    assert ask(api, base)["pixels"] is None
    api.put(base + "/smallest-defect", json={"pixels": 4}).raise_for_status()
    assert ask(api, base) == dict(pixels=4, labelled=None, stated=4, complete=True, canEdit=True)

    base, ids = project(api, "detection", [(400, 300)])
    boxes(api, base, ids["0.png"], (9, 60))
    for stated, used in ((4, 4), (20, 9), (None, 9)):
        told = api.put(base + "/smallest-defect", json={"pixels": stated}).raise_for_status().json()
        assert (told["stated"], told["pixels"], told["labelled"]["pixels"]) == (stated, used, 9)
        assert ask(api, base) == told
    for wrong in (0, -1, 10_001, 2.5, "x"):
        assert api.put(base + "/smallest-defect", json={"pixels": wrong}).status_code == 422
    assert api.put(base + "/smallest-defect", json={}).status_code == 422


def member_with(team, role):  # noqa: F811
    app, api = team
    api.headers.update(login(api, "admin"))
    base = "/api/v2/projects/" + create(api, "크기를 정하는 사람")
    if role:
        member = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
        api.put(base + "/access/assignment", json=dict(userId=member, role=role)).raise_for_status()
    api.put(base + "/smallest-defect", json={"pixels": 12}).raise_for_status()
    api.headers.update(login(api, "member"))
    return app, api, base


@pytest.mark.parametrize("role", ["viewer", "inspector", "labeller", None])   # None: nothing assigned, a team member
def test_a_role_that_may_not_change_the_review_settings_reads_the_size_and_cannot_state_one(team, role):  # noqa: F811
    _, api, base = member_with(team, role)
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 100}).status_code == 403
    refused = api.put(base + "/smallest-defect", json={"pixels": 3})
    assert refused.status_code == 403 and refused.json()["code"] == "forbidden", refused.text
    assert api.put(base + "/smallest-defect", json={"pixels": None}).status_code == 403
    assert ask(api, base) == dict(pixels=12, labelled=None, stated=12, complete=True, canEdit=False)


def test_a_manager_of_the_project_states_the_size_and_the_change_is_kept_with_their_name(team):  # noqa: F811
    app, api, base = member_with(team, "manager")
    assert api.put(base + "/review/settings", json={"secondCheckPercent": 100}).status_code == 200
    assert api.put(base + "/smallest-defect", json={"pixels": 3}).raise_for_status().json()["canEdit"] is True
    state = store.metadata(project_of(app.state.core, base.rsplit("/", 1)[1]))[0]
    last = state["accessHistory"][-1]
    assert (last["event"], last["actor"], last["previous"], last["current"]) == ("smallest_defect_pixels", "member", 12, 3)


def test_somebody_without_access_to_the_project_reads_no_size(team):  # noqa: F811
    app, api, base = member_with(team, None)
    api.headers.update(login(api, "admin"))
    member = next(user["id"] for user in app.state.accounts.users() if user["username"] == "member")
    api.put(base + "/access", json={"mode": "assigned", "losingAccess": [member]}).raise_for_status()
    api.headers.update(login(api, "member"))
    assert api.get(base + "/smallest-defect").status_code == 404
    assert api.put(base + "/smallest-defect", json={"pixels": 3}).status_code == 404
