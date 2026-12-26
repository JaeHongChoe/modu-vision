"""The board of a classification project: the order of the kinds, imported labels, and taking a label back."""
import json
import sqlite3

import pytest

from backend.api.v2 import label_undo, moves, photo_pages, routes, store
from backend.tests.test_api_v2 import create, imported, move_photos, photos, png, relabel, server  # noqa: F401
from backend.tests.test_api_v2_label_exchange import upload
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_label_requests import as_user, give_role, missed, one, team  # noqa: F401


def base(pid):
    return f"/api/v2/projects/{pid}"


def board(api, pid):
    reply = api.get(base(pid) + "/photos/counts")
    assert reply.status_code == 200, reply.text
    return reply.json()["counts"]


def order(api, pid):
    return board(api, pid)["labelOrder"]


def add(api, pid, *names):
    for name in names:
        reply = api.post(base(pid) + "/labels", json={"name": name})
        assert reply.status_code == 201, reply.text


def listing(api, pid):
    return {row["name"]: row for row in photos(api, pid, limit=500)["items"]}


def state_of(app, pid):
    return store.read_state(project_of(app, pid))


def with_imported_labels(api, pid, folders, start=0):
    entries = [(f"{folder}/{folder}-{i}.png", png(dot=start + 50 * n + i))
               for n, (folder, count) in enumerate(folders.items()) for i in range(count)]
    options = dict(format="folders", reviewed=False, mapping={name: name for name in folders})
    token = upload(api, pid, entries, **options).json()["preview"]["previewToken"]
    done = upload(api, pid, entries, **options, previewToken=token)
    assert done.status_code == 200 and done.json()["job"]["state"] == "done", done.text


def undo(api, pid, revisions):
    return api.post(base(pid) + "/photos/move/undo", json={"revisions": revisions})


def left_by(rows):
    """The revision a move leaves: one more than the one it was sent with."""
    return {row["id"]: row["revision"] + 1 for row in rows}


WATCHED = ("label", "split", "labelSource", "pendingLabel", "reviewed", "reviewedBy", "reviewedAt")


def facts(photo):
    return {key: photo.get(key) for key in WATCHED}


# ---------------------------------------------------------------- the order of the kinds

def test_a_kind_whose_name_sorts_first_goes_to_the_end_and_no_other_kind_moves(server):
    _, api = server
    pid = create(api, "순서")
    add(api, pid, "긁힘", "양품", "이물")
    assert order(api, pid) == ["긁힘", "양품", "이물"]
    add(api, pid, "기포", "가장자리")  # both sort before the others
    assert order(api, pid) == ["긁힘", "양품", "이물", "기포", "가장자리"]
    # The object of the counts has no order a reader may rely on; it is unchanged for other readers.
    assert board(api, pid)["labels"] == dict.fromkeys(["긁힘", "양품", "이물", "기포", "가장자리"], 0)


def test_a_kind_named_with_a_number_keeps_its_place(server):
    """A browser lists the keys 1, 2, 10 of an object before all others, so the order must come as a list."""
    _, api = server
    pid = create(api, "숫자 이름")
    add(api, pid, "양품", "10", "2")
    assert order(api, pid) == ["양품", "10", "2"]


def test_moves_renames_and_deletions_do_not_move_the_other_kinds(server):
    _, api = server
    pid = create(api, "이동")
    imported(api, pid, labels=("다", "나"), per_label=2)  # these kinds exist only through their photos
    first = order(api, pid)
    assert sorted(first) == ["나", "다"]
    add(api, pid, "가")
    assert order(api, pid) == [*first, "가"]
    rows = listing(api, pid)
    # The last kind becomes empty, the first one keeps its photos: neither changes its place.
    move_photos(api, pid, [rows[f"{first[1]}-{i}.png"]["id"] for i in range(2)], "가").raise_for_status()
    assert order(api, pid) == [*first, "가"]
    renamed = api.patch(base(pid) + "/labels", params={"label": first[0]}, json={"name": "하"})
    assert renamed.status_code == 200, renamed.text
    assert order(api, pid) == ["하", first[1], "가"]
    assert api.delete(base(pid) + "/labels", params={"label": first[1]}).status_code == 200
    assert order(api, pid) == ["하", "가"]
    add(api, pid, first[1])  # created again: it is a new kind
    assert order(api, pid) == ["하", "가", first[1]]


def test_a_project_from_an_earlier_version_keeps_the_order_its_board_showed(server):
    app, api = server
    pid = create(api, "이전 판")
    add(api, pid, "이물", "긁힘")
    path = store.v2_dir(project_of(app, pid)) / "catalog.sqlite"
    with sqlite3.connect(path) as db:  # as the earlier version left it: no table, counts in alphabetical order
        db.execute("DROP TABLE label_order")
        counts = json.loads(db.execute("SELECT counts FROM meta").fetchone()[0])
        counts["labels"] = dict(sorted(counts["labels"].items()))
        db.execute("UPDATE meta SET counts=?", (json.dumps(counts),))
    db.close()
    assert order(api, pid) == ["긁힘", "이물"]
    add(api, pid, "가루")
    assert order(api, pid) == ["긁힘", "이물", "가루"]


# ---------------------------------------------------------------- imported labels

def test_an_imported_label_is_delivered_with_the_photo_and_gone_after_a_label_was_given(server):
    _, api = server
    pid = create(api, "가져온 이름표")
    with_imported_labels(api, pid, {"긁힘": 3, "양품": 1})
    assert board(api, pid)["importedLabels"] == {"긁힘": 3, "양품": 1}
    rows = listing(api, pid)
    scratch = rows["긁힘-0.png"]
    assert (scratch["pendingLabel"], scratch["label"], scratch["reviewed"]) == ("긁힘", None, False)
    add(api, pid, "긁힘", "양품")
    move_photos(api, pid, [scratch["id"]], "긁힘").raise_for_status()
    relabel(api, pid, rows["긁힘-1.png"], "양품").raise_for_status()
    after = listing(api, pid)
    assert after["긁힘-0.png"]["label"] == "긁힘" and after["긁힘-0.png"]["reviewed"] is True
    assert not after["긁힘-0.png"].get("pendingLabel") and not after["긁힘-1.png"].get("pendingLabel")
    assert board(api, pid)["importedLabels"] == {"긁힘": 1, "양품": 1}


# ---------------------------------------------------------------- taking a label back

def test_a_large_move_is_taken_back_in_one_request_with_every_earlier_state(server):
    app, api = server
    pid = create(api, "큰 이동")
    with_imported_labels(api, pid, {"긁힘": 30})
    imported(api, pid, labels=("이물", "양품"), per_label=20, offset=1000)
    rows = listing(api, pid)
    relabel(api, pid, rows["이물-3.png"], "양품").raise_for_status()  # confirmed by a person, the others by nobody
    rows = listing(api, pid)
    chosen = [row for row in rows.values() if row["label"] != "양품"]
    assert len(chosen) == 49
    before = {row["id"]: facts(state_of(app, pid)["photos"][row["id"]]) for row in rows.values()}
    move_photos(api, pid, [row["id"] for row in chosen], "양품").raise_for_status()
    assert {row["label"] for row in listing(api, pid).values()} == {"양품"}

    reply = undo(api, pid, left_by(chosen))
    assert reply.status_code == 200, reply.text
    assert len(reply.json()["items"]) == 49 and reply.json()["changedSince"] == []
    state = state_of(app, pid)
    assert {photo_id: facts(photo) for photo_id, photo in state["photos"].items()} == before
    assert board(api, pid)["importedLabels"] == {"긁힘": 30}
    project = project_of(app, pid)
    assert all(store.photo_path(project, photo).is_file() for photo in state["photos"].values())
    assert not moves.journal(project).exists()
    # The same request again takes nothing back.
    again = undo(api, pid, left_by(chosen)).json()
    assert again["items"] == [] and len(again["changedSince"]) == 49


def test_a_photo_changed_since_keeps_its_label_and_is_named(server):
    _, api = server
    pid = create(api, "그 뒤의 변경")
    imported(api, pid, labels=("이물", "양품"), per_label=3)
    rows = [row for row in listing(api, pid).values() if row["label"] == "이물"]
    move_photos(api, pid, [row["id"] for row in rows], "양품").raise_for_status()
    changed = listing(api, pid)[rows[0]["name"]]
    relabel(api, pid, changed, None).raise_for_status()
    answer = undo(api, pid, left_by(rows)).json()
    assert answer["changedSince"] == [rows[0]["id"]] and len(answer["items"]) == 2
    now = listing(api, pid)
    assert now[rows[0]["name"]]["label"] is None and now[rows[1]["name"]]["label"] == "이물"


def test_labels_of_one_photo_are_taken_back_one_after_the_other(server):
    app, api = server
    pid = create(api, "차례로")
    with_imported_labels(api, pid, {"긁힘": 1})
    add(api, pid, "긁힘", "양품", "이물")
    row, = listing(api, pid).values()
    before = facts(state_of(app, pid)["photos"][row["id"]])
    relabel(api, pid, row, "양품").raise_for_status()
    relabel(api, pid, listing(api, pid)[row["name"]], "이물").raise_for_status()
    back = undo(api, pid, {row["id"]: row["revision"] + 2}).json()["items"][0]
    assert back["label"] == "양품" and back["revision"] == row["revision"] + 3
    # The client goes on with the revision of the answer.
    back = undo(api, pid, {row["id"]: back["revision"]}).json()["items"][0]
    assert back["label"] is None and back["pendingLabel"] == "긁힘" and back["reviewed"] is False
    assert facts(state_of(app, pid)["photos"][row["id"]]) == before


def test_a_kind_renamed_after_the_move_is_followed_and_a_deleted_one_is_not_brought_back(server):
    _, api = server
    pid = create(api, "이름 변경")
    add(api, pid, "양품")
    imported(api, pid, labels=("이물", "흠집"), per_label=1)
    rows = list(listing(api, pid).values())
    move_photos(api, pid, [row["id"] for row in rows], "양품").raise_for_status()
    assert api.patch(base(pid) + "/labels", params={"label": "이물"}, json={"name": "먼지"}).status_code == 200
    assert api.delete(base(pid) + "/labels", params={"label": "흠집"}).status_code == 200
    answer = undo(api, pid, left_by(rows)).json()
    assert [item["label"] for item in answer["items"]] == ["먼지"]
    assert answer["changedSince"] == [next(row["id"] for row in rows if row["label"] == "흠집")]


def test_a_failure_in_the_middle_leaves_every_photo_as_the_move_left_it(server, monkeypatch):
    app, api = server
    pid = create(api, "중단")
    imported(api, pid, labels=("이물", "양품"), per_label=6)
    rows = [row for row in listing(api, pid).values() if row["label"] == "이물"]
    move_photos(api, pid, [row["id"] for row in rows], "양품").raise_for_status()
    project = project_of(app, pid)
    moved = state_of(app, pid)["photos"]
    real, calls = label_undo.os.replace, []

    def stop(source, target):
        if not str(target).endswith(".json"):
            calls.append(target)
            if len(calls) == 4:
                raise OSError("disk")
        return real(source, target)

    monkeypatch.setattr(label_undo.os, "replace", stop)
    with pytest.raises(OSError):
        undo(api, pid, left_by(rows))
    monkeypatch.undo()
    now = state_of(app, pid)["photos"]
    assert now == moved and all(store.photo_path(project, photo).is_file() for photo in now.values())
    # Nothing was used up: the same request succeeds now.
    assert len(undo(api, pid, left_by(rows)).json()["items"]) == 6


def test_only_the_person_who_gave_the_label_takes_it_back_and_a_recorded_miss_stays_a_defect(missed):
    app, client, pid, path, project, photo = missed
    good = next(row for row in photos(client, pid)["items"] if row["label"] == "OK")
    client.patch(f"{path}/photos/{good['id']}", json=dict(label="NG", revision=good["revision"])).raise_for_status()
    as_user(client, "member")
    other = client.post(path + "/photos/move/undo", json={"revisions": {good["id"]: good["revision"] + 1}})
    assert other.status_code == 200 and other.json()["changedSince"] == [good["id"]]
    assert one(client, path, good["id"])["label"] == "NG"
    as_user(client, "admin")
    mine = client.post(path + "/photos/move/undo", json={"revisions": {good["id"]: good["revision"] + 1}})
    assert [item["label"] for item in mine.json()["items"]] == ["OK"]

    # A photo that was good, was made a defect, and is a recorded miss since: the undo may not make it good again.
    good = one(client, path, good["id"])
    client.patch(f"{path}/photos/{good['id']}", json=dict(label="NG", revision=good["revision"])).raise_for_status()
    with store.transaction(project) as state:
        rows = state["jobs"]["model"]["frozenResults"]["mistakes"]
        rows.append(dict(photo=dict(id=good["id"]), photoId=good["id"], truth="NG", prediction="OK"))
    refused = client.post(path + "/photos/move/undo", json={"revisions": {good["id"]: good["revision"] + 1}})
    assert refused.status_code == 409 and refused.json()["code"] == "label_confirmation_required", refused.text
    assert one(client, path, good["id"])["label"] == "NG"


def test_a_viewer_cannot_take_a_label_back(missed):
    app, client, _, path, _, photo = missed
    give_role(app, client, path, "viewer")
    as_user(client, "member")
    reply = client.post(path + "/photos/move/undo", json={"revisions": {photo["id"]: 1}})
    assert reply.status_code == 403, reply.text
