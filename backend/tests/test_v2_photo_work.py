"""Photo-screen filters and bulk work (docs/manual/data-organize.md): label state, added date, people, server-side
label columns, assignment, and exclude / restore / permanent deletion. All names are synthetic."""
from __future__ import annotations

import io
import time
from pathlib import Path

import pytest
from PIL import Image

from backend.tests.test_api_v2 import create, imported, photos, server, wait  # noqa: F401  (fixture)
from backend.tests.test_team_server import login, team  # noqa: F401  (fixture)
from backend.tests.test_v2_photo_organize import base, scoped, search


@pytest.fixture
def project(server):
    _, api = server
    pid = create(api, "작업")
    imported(api, pid)  # OK-0..7, NG-0..7
    return pid


def names(api, pid):
    return {p["name"]: p for p in photos(api, pid, limit=500)["items"]}


def page(api, pid, **body):
    response = api.post(base(pid) + "/photo-search", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_filtered_edits_check_the_reviewed_photos_even_when_the_count_stays_the_same(server, project):
    _, api = server
    path = base(project)
    first, second, third = search(api, project)["ids"][:3]
    condition = {"tags": ["작업 대상"]}

    def mark(ids, add):
        api.post(path + "/photo-organize/apply", json={
            "selection": {"ids": ids}, "addTags" if add else "removeTags": condition["tags"],
        }).raise_for_status()

    mark([first, second], True)
    board = page(api, project, filter=condition, limit=0, bins=True)
    editor = page(api, project, filter=condition, limit=0, withIds=True)
    assert board["ids"] is None and board["matched"] == editor["matched"] == 2
    assert board["selectionRevision"] == editor["selectionRevision"]
    preview = {"filter": condition, "selectionRevision": board["selectionRevision"]}
    assert api.post(path + "/photo-organize/summary", json={"selection": preview}).json()["photos"] == 2
    mark([second], False)
    mark([third], True)
    for route, body in [
        ("/photo-organize/summary", {"selection": preview}),
        ("/photo-organize/apply", {"selection": preview, "addTags": ["변경"]}),
        ("/photos/exclude", preview),
    ]:
        response = api.post(path + route, json=body)
        assert response.status_code == 409 and response.json()["code"] == "selection_changed", response.text
    assert search(api, project, tags=["변경"])["matched"] == 0
    assert api.get(path + "/photos/excluded").json()["total"] == 0
    current = page(api, project, filter=condition, limit=0, withIds=True)
    assert current["matched"] == 2 and current["selectionRevision"] != preview["selectionRevision"]
    selection = {"filter": condition, "selectionRevision": current["selectionRevision"]}
    api.post(path + "/photo-organize/apply", json={"selection": selection, "addTags": ["변경"]}).raise_for_status()
    assert set(search(api, project, tags=["변경"])["ids"]) == {first, third}
    assert set(api.post(path + "/photos/exclude", json=selection).json()["excluded"]) == {first, third}
    assert second in search(api, project)["ids"]


def test_filtered_exclusion_requires_a_selection_revision_and_preserves_explicit_id_limits(server, project, monkeypatch):
    from backend.api.v2 import photo_work

    _, api = server
    path = base(project) + "/photos/exclude"
    found = page(api, project, filter={}, limit=0, bins=True)
    assert api.post(path, json={"filter": {}}).status_code == 422
    selection = {"filter": {}, "selectionRevision": found["selectionRevision"]}
    assert api.post(path, json={**selection, "ids": search(api, project)["ids"]}).status_code == 422
    changed = {"ids": search(api, project)["ids"][:1], "selectionRevision": found["selectionRevision"]}
    assert api.post(path, json=changed).status_code == 409
    monkeypatch.setattr(photo_work, "MAX_IDS", 15)
    assert api.post(path, json=selection).status_code == 422
    assert search(api, project)["matched"] == 16


def test_label_state_added_date_and_reviewer_filters(server, project):
    _, api = server
    found = names(api, project)
    moved = [found[f"OK-{i}.png"]["id"] for i in range(3)]
    api.post(base(project) + "/photos/move", json={"ids": moved, "label": None,
             "revisions": {pid: found[name]["revision"] for name, pid in
                           ((f"OK-{i}.png", found[f"OK-{i}.png"]["id"]) for i in range(3))}}).raise_for_status()
    assert search(api, project, labelState="unlabeled")["ids"] == sorted(moved, key=lambda i: moved.index(i))
    assert search(api, project, labelState="labeled")["matched"] == 13
    refused = api.post(base(project) + "/photo-search", json={"filter": {"labelState": "marked"}})
    assert refused.status_code == 422 and refused.json()["code"] == "invalid_filter"

    now = time.time()
    assert search(api, project, addedFrom=now - 3600)["matched"] == 16
    assert search(api, project, addedTo=now - 3600)["matched"] == 0
    assert search(api, project, addedFrom=now + 3600)["matched"] == 0

    # Moving a photo (also to no label) records who confirmed it; the single-user installation records the local
    # operator. Folder imports record nobody.
    relabel = found["NG-0.png"]["id"]
    api.post(base(project) + "/photos/move", json={"ids": [relabel], "label": "OK",
             "revisions": {relabel: found["NG-0.png"]["revision"]}}).raise_for_status()
    assert set(search(api, project, reviewer="process-token")["ids"]) == {*moved, relabel}
    facets = api.get(base(project) + "/photo-facets").json()
    assert facets["labelStates"] == {"unlabeled": 3, "labeled": 13}
    assert facets["reviewers"] == [{"value": "process-token", "name": "현장 사용자", "count": 4}]
    assert facets["added"]["first"] <= facets["added"]["last"] <= now
    assert facets["assignees"] == [] and facets["unassigned"] == 16 and facets["checkers"] == []


def test_board_columns_page_on_the_server(server, project):
    _, api = server
    found = names(api, project)
    api.post(base(project) + "/photo-organize/apply", json={
        "selection": {"ids": [found[f"{k}-{i}.png"]["id"] for k in ("OK", "NG") for i in range(5)]},
        "addTags": ["표시"]}).raise_for_status()
    counted = page(api, project, filter={"tags": ["표시"]}, limit=0, bins=True)
    assert counted["matched"] == 10 and counted["binCounts"] == {"OK": 5, "NG": 5} and counted["items"] == []
    first = page(api, project, filter={"tags": ["표시"]}, bin="OK", limit=2)
    assert [i["label"] for i in first["items"]] == ["OK", "OK"] and first["nextCursor"]
    rest = page(api, project, filter={"tags": ["표시"]}, bin="OK", limit=10, cursor=first["nextCursor"])
    assert len(rest["items"]) == 3 and rest["nextCursor"] is None
    ids = page(api, project, filter={"tags": ["표시"]}, bin="NG", limit=0, withIds=True)
    assert ids["matched"] == 5 and len(ids["ids"]) == 5 and set(ids["labels"]) == {"NG"}
    assert page(api, project, filter={}, bin="", limit=0, bins=True)["binCounts"] == {"OK": 8, "NG": 8}
    assert page(api, project, filter={}, bin="", limit=5)["items"] == []


def test_photo_name_order_precedes_pagination_and_matches_filtered_selection(server, project):
    from backend.api.v2 import photo_pages

    app, api = server
    root = base(project)
    # All files in one folder drop can have the same arrival time. Deliberately make the stored
    # arrival order the reverse of the label's file order so sorting just the current page fails.
    with photo_pages.connection(scoped(app, project)) as db:
        ordered = db.execute("SELECT id FROM photos ORDER BY filename,id").fetchall()
        for i, (pid,) in enumerate(ordered):
            db.execute("UPDATE photos SET added=? WHERE id=?", (-i, pid))
    expected = [k for k, in ordered]
    assert [r["id"] for r in photos(api, project)["items"]] == expected[::-1]
    chunk = photos(api, project, limit=3, order="name")
    cursor = chunk["nextCursor"]
    assert cursor.startswith("name:p_") and ".png" not in cursor
    items = list(chunk["items"])
    while chunk["nextCursor"]:
        chunk = photos(api, project, limit=3, order="name", cursor=chunk["nextCursor"])
        items.extend(chunk["items"])
    assert [row["id"] for row in items] == expected
    assert [row["name"] for row in items] == sorted(names(api, project), key=str.casefold)
    assert [r["id"] for r in photos(api, project, limit=3, order="name", cursor="6")["items"]] == expected[6:9]
    for label in ("OK", "NG"):
        members = [row["id"] for row in items if row["label"] == label]
        assert [row["id"] for row in photos(api, project, label=label, order="name")["items"]] == members
        body = dict(filter={"q": "-"}, order="name", bin=label, limit=3)
        first = page(api, project, withIds=True, **body)
        rows = list(first["items"])
        part = first
        while part["nextCursor"]:
            part = page(api, project, cursor=part["nextCursor"], **body)
            rows.extend(part["items"])
        assert [r["id"] for r in rows] == first["ids"] == members
        assert first["labels"] == [label] * len(members)
        assert first["selectionRevision"] == page(api, project, withIds=True, bin=label)["selectionRevision"]
    for args in ({"cursor": cursor}, {"order": "name", "cursor": "name:p_" + "0" * 32},
                 {"order": "name", "cursor": "name:invalid"}, {"order": "unsupported"}):
        assert api.get(root + "/photos", params=args).status_code == 422
        assert api.post(root + "/photo-search", json=args).status_code == 422


def test_exclude_restore_and_purge_keep_the_photo_whole(server, project):
    app, api = server
    from backend.api.v2 import store

    found = names(api, project)
    ok = [found[f"OK-{i}.png"] for i in range(2)]
    ids = [p["id"] for p in ok]
    api.post(base(project) + "/photo-organize/apply", json={"selection": {"ids": ids}, "addTags": ["다시 볼 것"]})
    before = store.read_state(scoped(app, project))["photos"]
    folder = Path(scoped(app, project)["project_dir"])

    response = api.post(base(project) + "/photos/exclude", json={"ids": ids})
    assert response.status_code == 200, response.text and response.json() == {"excluded": ids}
    listing = photos(api, project, limit=500)
    assert listing["counts"]["total"] == 14 and listing["counts"]["labels"] == {"OK": 6, "NG": 8}
    assert not set(ids) & {p["id"] for p in listing["items"]}
    assert search(api, project, tags=["다시 볼 것"])["matched"] == 0
    excluded = api.get(base(project) + "/photos/excluded").json()
    assert excluded["total"] == 2 and {i["id"] for i in excluded["items"]} == set(ids)
    assert all(i["label"] == "OK" and i["canRestore"] and i["excludedBy"] == "현장 사용자" for i in excluded["items"])
    thumb = api.get(excluded["items"][0]["thumbnailUrl"])
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"
    assert len(list((folder / "v2" / "excluded").iterdir())) == 2
    # Excluded photos are not in the project: the single-photo routes do not find them.
    assert api.patch(base(project) + f"/photos/{ids[0]}", json={"label": "NG"}).status_code == 404

    restored = api.post(base(project) + "/photos/restore", json={"ids": ids}).json()
    assert restored == {"restored": ids, "labelsAdded": []}
    after = store.read_state(scoped(app, project))["photos"]
    for pid in ids:
        same = {k: v for k, v in after[pid].items() if k not in ("revision", "file", "storageFolder")}
        assert same == {k: v for k, v in before[pid].items() if k not in ("revision", "file", "storageFolder")}
        assert store.photo_path(scoped(app, project), after[pid]).is_file()
    assert search(api, project, tags=["다시 볼 것"])["matched"] == 2
    assert api.get(base(project) + "/photos/excluded").json()["total"] == 0
    assert api.post(base(project) + "/photos/restore", json={"ids": ids}).status_code == 404

    # A label deleted while its photos were excluded is listed again: the photos come back with their label.
    ng = [p["id"] for name, p in found.items() if name.startswith("NG-")]
    api.post(base(project) + "/photos/exclude", json={"ids": ng}).raise_for_status()
    assert photos(api, project, limit=500)["counts"]["labels"] == {"OK": 8, "NG": 0}  # listed while empty
    api.delete(base(project) + "/labels/NG").raise_for_status()
    back = api.post(base(project) + "/photos/restore", json={"ids": ng[:3]}).json()
    assert back["labelsAdded"] == ["NG"]
    assert {p["label"] for p in photos(api, project, limit=500)["items"] if p["id"] in ng[:3]} == {"NG"}

    purged = api.post(base(project) + "/photos/excluded/delete", json={"ids": ng[3:]})
    assert purged.status_code == 200 and purged.json() == {"deleted": ng[3:]}
    assert api.get(base(project) + "/photos/excluded").json()["total"] == 0
    assert not list((folder / "v2" / "excluded").iterdir())


def test_exclusion_refusals_change_nothing(server, project):
    _, api = server
    found = names(api, project)
    one = found["OK-0.png"]["id"]
    assert api.post(base(project) + "/photos/exclude", json={"ids": [one, "p_" + "0" * 32]}).status_code == 404
    assert api.post(base(project) + "/photos/exclude", json={"ids": []}).status_code == 422
    assert photos(api, project, limit=500)["counts"]["total"] == 16
    assert api.post(base(project) + "/photos/excluded/delete", json={"ids": [one]}).status_code == 404
    # Assignment needs a team installation.
    refused = api.post(base(project) + "/photo-organize/assign", json={"selection": {"ids": [one]}, "person": "x"})
    assert refused.status_code in (409, 422)
    assert api.get(base(project) + "/photo-organize/people").json()["code"] == "team_required"


def test_excluded_copy_keeps_the_name_seen_in_the_editor(server):
    from backend.tests.test_api_v2 import png

    _, api = server
    pid = create(api, "중복 사진", "detection")
    path = base(pid)
    for _ in range(2):
        ticket = api.post(path + "/imports", files=[("files", ("part.png", png(), "image/png"))]).json()
        assert wait(api, pid, ticket["id"])["state"] == "done"
    copy = next(row for row in photos(api, pid)["items"] if row.get("duplicateOf"))
    assert copy["name"] == "part-2.png"
    selection = {"ids": [copy["id"]], "revisions": {copy["id"]: copy["revision"]}}
    api.post(path + "/photos/exclude", json=selection).raise_for_status()
    [excluded] = api.get(path + "/photos/excluded").json()["items"]
    assert (excluded["id"], excluded["name"]) == (copy["id"], copy["name"])


@pytest.mark.parametrize("logged", [True, False], ids=["logged", "before the log"])
def test_detection_states_and_restore_with_a_removed_class(server, logged):
    from backend.api.v2 import store
    app, api = server
    pid = create(api, "위치", "detection")
    path = base(pid)
    files = []
    for i in range(4):
        buf = io.BytesIO()
        Image.new("RGB", (64, 48), (40 * i, 90, 90)).save(buf, "PNG")
        files.append(("files", (f"d{i}.png", buf.getvalue(), "image/png")))
    assert wait(api, pid, api.post(path + "/imports", files=files).json()["id"])["state"] == "done"
    api.post(path + "/labels", json={"name": "scratch"}).raise_for_status()
    items = {p["name"]: p for p in photos(api, pid)["items"]}
    box = dict(id="a", cls="scratch", x=2, y=2, w=10, h=10)
    api.put(path + f"/photos/{items['d0.png']['id']}/annotation",
            json=dict(revision=0, reviewed=True, boxes=[box])).raise_for_status()
    api.put(path + f"/photos/{items['d1.png']['id']}/annotation",
            json=dict(revision=0, reviewed=True, boxes=[])).raise_for_status()
    assert search(api, pid, labelState="unreviewed")["matched"] == 2
    assert search(api, pid, labelState="reviewed")["matched"] == 2
    assert search(api, pid, labelState="marked")["ids"] == [items["d0.png"]["id"]]
    assert search(api, pid, labelState="empty")["ids"] == [items["d1.png"]["id"]]
    facets = api.get(path + "/photo-facets").json()
    assert facets["labelStates"] == {"unreviewed": 2, "reviewed": 2, "marked": 1, "empty": 1}

    marked = items["d0.png"]["id"]
    api.post(path + "/photos/exclude", json={"ids": [marked]}).raise_for_status()
    api.delete(path + "/labels/scratch").raise_for_status()
    if not logged:
        with store.transaction(scoped(app, pid)) as state:
            state.pop("labelRenames", None)
    back = api.post(path + "/photos/restore", json={"ids": [marked]}).raise_for_status().json()
    assert back["labelsAdded"] == ["scratch"]
    again = {p["id"]: p for p in photos(api, pid)["items"]}[marked]
    assert again["reviewed"] is True and again["boxes"][0]["cls"] == "scratch" and again["name"] == "d0.png"


def test_assignment_undo_is_atomic_and_bound_to_the_last_assignment(team):
    app, client = team
    admin = login(client, "admin")
    pid = client.post("/api/v2/projects", headers=admin,
                      json={"name": "사진 담당 교대", "task": "classification"}).json()["id"]
    path = base(pid)
    endpoint = path + "/photo-organize/assign"
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")

    def role(value):
        client.put(path + "/access/assignment", headers=admin, json={"userId": uid, "role": value}).raise_for_status()

    role("manager")
    files = []
    for i in range(4):
        buf = io.BytesIO()
        Image.new("RGB", (32, 32), (i * 30, 10, 11)).save(buf, "PNG")
        files.append(("files", (f"part-{i}.png", buf.getvalue(), "image/png")))
    upload = client.post(path + "/imports", headers=admin, files=files)
    assert wait(client, pid, upload.json()["id"])["state"] == "done"
    ids = sorted(p["id"] for p in client.get(path + "/photos").json()["items"])
    assert len(ids) == 4

    def assign(chosen, person):
        result = client.post(endpoint, params={"prepareUndo": True}, headers=admin,
                             json={"selection": {"ids": chosen}, "person": person})
        result.raise_for_status()
        return result.json()

    def undo(batch, headers, status=200):
        result = client.post(endpoint, headers=headers, json={"undoRevision": batch["undoRevision"]})
        assert result.status_code == status, result.text
        if status == 409:
            assert result.json()["code"] == "assignment_changed"

    def owned(person):
        answer = client.post(path + "/photo-search", headers=admin,
                             json={"filter": {"assignee": person}, "withIds": True, "limit": 0})
        return sorted(answer.json()["ids"])

    selection = dict(ids=ids[:2])
    def seen():
        return client.post(path + "/photo-organize/summary", headers=admin,
                           json=dict(selection=selection)).json()["assignmentCounts"].get("member", 0)
    def guarded(n):
        return client.post(endpoint, headers=admin, json=dict(selection=selection, person="admin", expectedAssigned=n))

    before = seen()
    initial = assign(ids[:1], "member")
    assert guarded(before).status_code == 409
    assert owned("member") == ids[:1] and not owned("admin")
    assign(ids[:1], "member")
    undo(initial, admin)
    assign(ids[:1], "member")
    assert guarded(seen()).status_code == 200 and owned("admin") == ids[:2]
    assign(ids[:2], None)
    assign(ids[:1], "member")
    batch = assign(ids[:3], "admin")
    assert batch["previous"] == [{"person": "member", "ids": ids[:1]}, {"person": None, "ids": ids[1:3]}]
    assign(ids[3:], "member")  # An unrelated handoff must not cancel this operation.
    undo(batch, admin)
    assert owned("member") == [ids[0], ids[3]] and owned("admin") == []
    undo(batch, admin, 409)

    batch = assign(ids[:3], "admin")
    assign(ids[1:2], "member")
    undo(batch, admin, 409)
    assert owned("admin") == [ids[0], ids[2]] and owned("member") == [ids[1], ids[3]]
    assign(ids[1:2], "admin")  # Same owner again, different assignment.
    undo(batch, admin, 409)

    batch = assign(ids[:3], None)
    undo(batch, login(client, "member"), 409)
    admin = login(client, "admin")
    assert not owned("admin")
    undo(batch, admin)
    assert owned("admin") == ids[:3]
    assert assign(ids[:3], "admin") == {"photos": 3, "previous": []}
    batch = assign(ids[2:], None)
    role("viewer")
    undo(batch, login(client, "member"), 403)
    admin = login(client, "admin")
    undo(batch, admin, 409)  # One previous assignee can no longer label. Restore nobody.
    assert owned("admin") == ids[:2] and not owned("member")
    role("manager")
    client.post(path + "/photos/exclude", json={"ids": ids[3:]}, headers=admin).raise_for_status()
    undo(batch, admin, 409)
    assert owned("admin") == ids[:2]


def test_team_assignment_people_filters_and_rights(team):
    app, client = team
    admin = login(client, "admin")
    pid = client.post("/api/v2/projects", headers=admin, json={"name": "맡기기", "task": "classification"}).json()["id"]
    path = base(pid)
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(path + "/access/assignment", headers=admin, json={"userId": uid, "role": "labeller"}).raise_for_status()
    files, paths = [], []
    for i in range(6):
        buf = io.BytesIO()
        Image.new("RGB", (32, 32), (i * 30, 10, 10)).save(buf, "PNG")
        files.append(("files", (f"a{i}.png", buf.getvalue(), "image/png")))
        paths.append(f"{('OK', 'NG')[i % 2]}/a{i}.png")
    job = client.post(path + "/imports", headers=admin, files=files, data={"relativePaths": paths})
    assert wait(client, pid, job.json()["id"])["state"] == "done"
    ids = [p["id"] for p in client.get(path + "/photos").json()["items"]]

    people = client.get(path + "/photo-organize/people").json()["people"]
    assert {p["value"] for p in people} == {"admin", "member"}
    assert client.post(path + "/photo-organize/assign", headers=admin,
                       json={"selection": {"ids": ids}, "person": "nobody"}).status_code == 422
    first = client.post(path + "/photo-organize/assign", headers=admin,
                        json={"selection": {"ids": ids[:4]}, "person": "member"}).json()
    assert first == {"photos": 4, "previous": [{"person": None, "ids": sorted(ids[:4])}]}
    second = client.post(path + "/photo-organize/assign", headers=admin,
                         json={"selection": {"filter": {"assignee": "member"}}, "person": "admin"}).json()
    assert second["previous"] == [{"person": "member", "ids": sorted(ids[:4])}]
    facets = client.get(path + "/photo-facets").json()
    assert facets["assignees"] == [{"value": "admin", "name": "admin", "count": 4}] and facets["unassigned"] == 2
    found = client.post(path + "/photo-search", headers=admin,
                        json={"filter": {"unassigned": True}, "withIds": True, "limit": 0})
    assert set(found.json()["ids"]) == set(ids[4:])
    preview = {"filter": {"unassigned": True}, "selectionRevision": found.json()["selectionRevision"]}
    client.post(path + "/photo-organize/assign", headers=admin,
                json={"selection": {"ids": ids[4:5]}, "person": "member"}).raise_for_status()
    stale = client.post(path + "/photo-organize/assign", headers=admin,
                        json={"selection": preview, "person": "admin"})
    assert stale.status_code == 409 and stale.json()["code"] == "selection_changed"
    assert client.get(path + "/photo-facets").json()["unassigned"] == 1
    client.post(path + "/photo-organize/assign", headers=admin,
                json={"selection": {"ids": ids[4:5]}, "person": None}).raise_for_status()

    member = login(client, "member")
    # A labeller works on assigned photos but does not hand out work, and removes only photos they added.
    assert client.post(path + "/photo-organize/assign", headers=member,
                       json={"selection": {"ids": ids[:1]}, "person": "member"}).status_code == 403
    refused = client.post(path + "/photos/exclude", headers=member, json={"ids": ids[:1]})
    assert refused.status_code == 403
    assert client.post(path + "/photos/exclude", headers=member, json=preview).status_code == 403
    assert client.get(path + "/photo-facets").json()["total"] == 6
    admin = login(client, "admin")  # the test client keeps one session cookie at a time
    assert client.post(path + "/photos/exclude", headers=admin, json={"ids": ids[:1]}).status_code == 200
    member = login(client, "member")
    assert client.post(path + "/photos/excluded/delete", headers=member, json={"ids": ids[:1]}).status_code == 403
    listed = client.get(path + "/photos/excluded").json()["items"]
    assert listed[0]["excludedBy"] == "admin" and listed[0]["canRestore"] is False
    admin = login(client, "admin")
    # The assignment comes back with the photo.
    client.post(path + "/photos/restore", headers=admin, json={"ids": ids[:1]}).raise_for_status()
    back = client.post(path + "/photo-search", headers=admin,
                       json={"filter": {"assignee": "admin"}, "withIds": True, "limit": 0})
    assert ids[0] in back.json()["ids"]
