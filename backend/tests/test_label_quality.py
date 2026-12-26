"""Blind second labels, per-class agreement, rejection reasons, labeller workload and the defect book."""
import io

import pytest
from PIL import Image

from backend.api.routes_project import _load_project_unfenced
from backend.api.v2 import label_quality as lq
from backend.api.v2 import store
from backend.tests.test_api_v2 import anomaly_engine_installed, png, wait
from backend.tests.test_team_server import login, team


def photo_bytes(width, height):
    out = io.BytesIO()
    Image.new("RGB", (width, height), (90, 90, 90)).save(out, "PNG")
    return out.getvalue()


def setup(app, client, task, labels=(), size=(200, 100)):
    admin = login(client, "admin")
    with anomaly_engine_installed():   # a new anomaly project asks for its engine, which these tests never start
        project = client.post("/api/v2/projects", headers=admin, json={"name": "라벨 품질", "task": task}).json()
    path = "/api/v2/projects/" + project["id"]
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(path + "/access/assignment", headers=admin, json={"userId": uid, "role": "labeller"}).raise_for_status()
    client.put(path + "/review/settings", headers=admin, json={"secondCheckPercent": 100}).raise_for_status()
    for name in labels:
        client.post(path + "/labels", headers=admin, json={"name": name}).raise_for_status()
    job = client.post(path + "/imports", headers=admin, files={"files": ("part.png", photo_bytes(*size))})
    assert job.status_code in (200, 202), job.text
    if job.status_code == 202:
        assert wait(client, project["id"], job.json()["id"])["state"] == "done"
    photo, = client.get(path + "/photos").json()["items"]
    return path, photo


def second_item(client, path, headers):
    second, = [i for i in client.get(path + "/review").json()["items"] if i["kind"] == "second"]
    client.post(path + "/review/actions", headers=headers, json={"item": second["id"], "action": "claim"}).raise_for_status()
    return second


def test_agreement_functions_are_strict_per_class():
    a = [dict(cls="scratch", x=0, y=0, w=10, h=10), dict(cls="dent", x=50, y=50, w=10, h=10)]
    b = [dict(cls="scratch", x=1, y=0, w=10, h=10), dict(cls="scratch", x=80, y=0, w=5, h=5)]
    rows = {r["cls"]: r for r in lq.box_agreement(a, b)}
    assert rows["scratch"]["matched"] == 1 and rows["scratch"]["missedByFirst"] == 1
    assert rows["scratch"]["score"] == pytest.approx((90 / 110) / 2, abs=1e-4)
    assert rows["dent"] == dict(cls="dent", unit="box", first=1, second=0, matched=0, score=0.0,
                                missedByFirst=0, missedBySecond=1)
    assert lq.box_agreement([], []) == []
    assert lq.summarize([], 0.5) == dict(overall=1.0, missedByFirst=0, below=False)
    assert lq.summarize(lq.box_agreement(a, a), 0.5)["below"] is False
    assert lq.summarize(list(rows.values()), 0.5)["below"] is True
    # Boxes that barely touch are two different defects, not a poor match.
    far = lq.box_agreement([dict(cls="c", x=0, y=0, w=10, h=10)], [dict(cls="c", x=9.5, y=0, w=10, h=10)])
    assert far[0]["matched"] == 0 and far[0]["missedByFirst"] == 1
    assert lq.label_agreement("NG", "NG")[0]["score"] == 1.0
    mismatch = {r["cls"]: r for r in lq.label_agreement("OK", "NG")}
    assert mismatch["NG"]["missedByFirst"] == 1 and mismatch["OK"]["missedBySecond"] == 1


def test_detection_blind_second_label_and_rejection(team):
    app, client = team
    path, photo = setup(app, client, "detection", labels=("scratch", "dent"))
    member = login(client, "member")
    box = dict(id="a", cls="scratch", x=10, y=10, w=40, h=20)
    client.put(path + "/photos/" + photo["id"] + "/annotation", headers=member,
               json=dict(revision=0, reviewed=True, boxes=[box])).raise_for_status()
    admin = login(client, "admin")
    item = [i for i in client.get(path + "/review").json()["items"] if i["kind"] == "second"][0]["id"]
    check = path + "/review/label-check"
    assert client.get(check, params={"item": item}).json()["code"] == "claim_required"
    second_item(client, path, admin)
    blind = client.get(check, params={"item": item}).json()
    assert blind["supported"] and blind["classes"] == ["scratch", "dent"] and "result" not in blind
    assert blind["photo"]["width"] == 200 and blind["photo"]["previewUrl"].endswith("/preview")
    actions = path + "/review/actions"
    refused = client.post(actions, headers=admin, json={"item": item, "action": "agree"})
    assert refused.status_code == 409 and refused.json()["code"] == "independent_label_required"
    assert client.post(check, headers=admin, json={"item": item, "boxes": [
        dict(cls="unknown", x=1, y=1, w=2, h=2)]}).status_code == 422
    assert client.post(check, headers=admin, json={"item": item, "boxes": [
        dict(cls="scratch", x=190, y=1, w=20, h=2)]}).status_code == 422
    result = client.post(check, headers=admin, json={"item": item, "boxes": [
        dict(cls="scratch", x=12, y=10, w=40, h=20), dict(cls="dent", x=150, y=60, w=10, h=10)]}).json()["result"]
    assert result["firstBoxes"] == [dict(cls="scratch", x=10, y=10, w=40, h=20)]
    classes = {r["cls"]: r for r in result["classes"]}
    assert classes["scratch"]["score"] == pytest.approx(760 / 840, abs=1e-4)
    assert classes["dent"]["missedByFirst"] == 1 and result["missedByFirst"] == 1 and result["below"]
    assert result["firstReviewer"] == "member" and result["secondReviewer"] == "admin"
    assert client.post(check, headers=admin, json={"item": item, "boxes": []}).json()["code"] == "already_submitted"
    assert client.post(actions, headers=admin, json={"item": item, "action": "agree"}).json()["code"] == \
        "agreement_note_required"
    assert client.post(actions, headers=admin, json={"item": item, "action": "disagree"}).json()["code"] == \
        "reject_reason_required"
    assert client.post(actions, headers=admin, json={"item": item, "action": "disagree", "reasons": ["other"]}
                       ).json()["code"] == "reject_note_required"
    client.post(actions, headers=admin, json={"item": item, "action": "disagree", "reasons": ["missed_defect"],
                                              "note": "오른쪽 아래 찍힘이 빠졌습니다."}).raise_for_status()
    saved = client.get(path + "/photos").json()["items"][0]
    assert saved["reviewed"] is False and saved["revision"] == 2
    disputed, = client.get(path + "/review/disagreements").json()["items"]
    assert disputed["reasons"] == ["missed_defect"]
    member = login(client, "member")
    relabel, = client.get(path + "/review").json()["items"]
    assert relabel["kind"] == "photo"
    assert relabel["rejection"]["reasons"] == ["missed_defect"] and relabel["rejection"]["by"] == "admin"
    assert client.get(path + "/label-quality").status_code == 403
    admin = login(client, "admin")
    stats = client.get(path + "/label-quality").json()
    assert (stats["comparisons"], stats["decided"], stats["rejected"]) == (1, 1, 1)
    assert stats["reasons"] == {"missed_defect": 1}
    assert [c["cls"] for c in stats["classes"]] == ["dent", "scratch"]
    people = {p["person"]: p for p in stats["people"]}
    assert people["member"]["rejectedReceived"] == 1 and people["member"]["meanAgreement"] == 0.0
    assert people["admin"]["secondChecks"] == 1 and people["admin"]["rejectedByThem"] == 1
    # The returned labeller still did the work: their last work is when they confirmed the photo,
    # which comes before the second check.
    assert people["member"]["confirmed"] == 0
    assert people["member"]["lastAt"] is not None
    assert people["member"]["lastAt"] <= people["admin"]["lastAt"]
    assert stats["recent"][0]["decision"] == "disagree"
    # Relabelling clears the rejection from the queue.
    member = login(client, "member")
    client.put(path + "/photos/" + photo["id"] + "/annotation", headers=member,
               json=dict(revision=2, reviewed=True, boxes=[box, dict(id="b", cls="dent", x=150, y=60, w=10, h=10)])
               ).raise_for_status()
    assert client.get(path + "/review").json()["items"] == []


def test_history_expiry_respects_current_revision_even_if_sampling_is_paused(monkeypatch):
    monkeypatch.setattr(lq, "KEEP", 1)
    state = {
        "secondCheckPercent": 0,
        "photos": {"a": {"revision": 2}, "b": {}, "c": {}},
        "labelAgreements": {
            "second/photo/a/1": {"photoId": "a"},
            "second/photo/a/2": {"photoId": "a"},
            "second/photo/b/0": {"photoId": "b"},
            "second/photo/removed/2": {"photoId": "removed"},
            "second/photo/c/0": {"photoId": "c"},
            "second/photo/latest/0": {"photoId": "latest"},
        },
        "reviewResults": {"second/photo/c/0": {"action": "agree"}},
    }
    lq.trim_agreement_history(state)
    assert list(state["labelAgreements"]) == ["second/photo/a/2", "second/photo/b/0", "second/photo/latest/0"]


def test_oldest_pending_label_survives_history_limit(team, monkeypatch):
    """A blind answer cannot be replaced after seeing the other person's label."""
    monkeypatch.setattr(lq, "KEEP", 1)
    app, client = team
    path, first = setup(app, client, "classification", labels=("OK", "NG"), size=(64, 64))
    admin = login(client, "admin")
    job = client.post(path + "/imports", headers=admin, files={"files": ("next.png", photo_bytes(72, 72))})
    job.raise_for_status()
    if job.status_code == 202:
        assert wait(client, path.rsplit("/", 1)[-1], job.json()["id"])["state"] == "done"
    second, = [p for p in client.get(path + "/photos").json()["items"] if p["id"] != first["id"]]
    member = login(client, "member")
    for photo in (first, second):
        client.patch(path + "/photos/" + photo["id"], headers=member,
                     json={"label": "NG", "revision": photo["revision"]}).raise_for_status()
    admin = login(client, "admin")
    actions = path + "/review/actions"
    check = path + "/review/label-check"
    queue = client.get(path + "/review").json()["items"]
    ids = {row["photoId"]: row["id"] for row in queue if row["kind"] == "second"}
    oldest, newest = ids[first["id"]], ids[second["id"]]
    for item, answer in ((oldest, "OK"), (newest, "NG")):
        client.post(actions, headers=admin, json={"item": item, "action": "claim"}).raise_for_status()
        client.post(check, headers=admin, json={"item": item, "label": answer}).raise_for_status()
    client.post(actions, headers=admin, json={"item": newest, "action": "agree"}).raise_for_status()
    estimate = path + "/training/estimate"
    assert client.get(estimate).json()["labelChecks"] == {"pending": 1, "below": 1}
    assert client.get(check, params={"item": oldest}).json()["result"]["secondLabel"] == "OK"
    replace = client.post(check, headers=admin, json={"item": oldest, "label": "NG"})
    assert replace.status_code == 409 and replace.json()["code"] == "already_submitted"
    agree = client.post(actions, headers=admin, json={"item": oldest, "action": "agree"})
    assert agree.status_code == 422 and agree.json()["code"] == "agreement_note_required"
    stats = client.get(path + "/label-quality").json()
    assert (stats["comparisons"], stats["decided"]) == (2, 1)
    client.post(actions, headers=admin, json={"item": oldest, "action": "disagree",
                                             "reasons": ["wrong_class"]}).raise_for_status()
    assert client.get(estimate).json()["labelChecks"] == {"pending": 0, "below": 0}
    assert [r["item"] for r in client.get(path + "/label-quality").json()["recent"]] == [newest]
    assert client.get(path + "/review/disagreements").json()["items"][0]["item"] == oldest


def test_classification_agreement_rules(team):
    app, client = team
    path, photo = setup(app, client, "classification", size=(64, 64))
    member = login(client, "member")
    client.patch(path + "/photos/" + photo["id"], headers=member,
                 json={"label": "NG", "revision": photo["revision"]}).raise_for_status()
    admin = login(client, "admin")
    client.post(path + "/labels", headers=admin, json={"name": "OK"}).raise_for_status()
    estimate = path + "/training/estimate"
    assert client.get(estimate).json()["labelChecks"] == {"pending": 1, "below": 0}
    queue = path + "/review"
    for mode in ("", "?summary=true"):
        second, = client.get(queue + mode).json()["items"]
        assert second["kind"] == "second" and second["source"] == "photo"
        assert "decision" not in second and second["firstReviewer"] == "member"
    item = second_item(client, path, admin)["id"]
    claimed, = client.get(queue + "?claimedOnly=true").json()["items"]
    assert claimed["id"] == item and "decision" not in claimed
    check = path + "/review/label-check"
    before = client.get(check, params={"item": item}).json()
    assert before["photo"]["originalUrl"] == path + "/photos/" + photo["id"] + "/original"
    assert "result" not in before
    assert client.get(before["photo"]["originalUrl"]).headers["content-type"] == "image/png"
    assert client.post(check, headers=admin, json={"item": item}).status_code == 422
    result = client.post(check, headers=admin, json={"item": item, "label": "OK"}).json()["result"]
    assert result["firstLabel"] == "NG" and result["secondLabel"] == "OK" and result["overall"] == 0.0
    assert client.get(estimate).json()["labelChecks"] == {"pending": 1, "below": 1}
    actions = path + "/review/actions"
    assert client.post(actions, headers=admin, json={"item": item, "action": "agree"}).status_code == 422
    client.post(actions, headers=admin, json={"item": item, "action": "disagree",
                                              "reasons": ["wrong_class", "definition_mismatch"]}).raise_for_status()
    saved, = client.get(path + "/photos").json()["items"]
    assert saved["label"] is None
    member = login(client, "member")
    relabel, = client.get(path + "/review").json()["items"]
    assert relabel["rejection"]["previousLabel"] == "NG"
    login(client, "admin")
    assert client.get(estimate).json()["labelChecks"] == {"pending": 0, "below": 0}


def test_training_check_count_tracks_current_revision_and_sampling():
    from types import SimpleNamespace
    from backend.api.v2.review_queue import training_label_checks

    actor = {"username": "first", "administrator": True}
    request = SimpleNamespace(state=SimpleNamespace(team_actor=actor))
    first = {"label": "NG", "reviewedBy": "first", "revision": 1}
    state = dict(secondCheckPercent=100, photos={
        "photo": first, "unreadable": dict(first, inputIssue="unsupported_depth"),
        "pending": dict(first, pendingLabel="NG"), "folder": {"label": "NG"},
    }, labelAgreements={"second/photo/photo/1": {"below": True}})
    assert training_label_checks(state, request)["labelChecks"] == {"pending": 1, "below": 1}
    first["revision"] = 2
    assert training_label_checks(state, request)["labelChecks"] == {"pending": 1, "below": 0}
    state["reviewResults"] = {"second/photo/photo/2": {"action": "agree"}}
    assert training_label_checks(state, request)["labelChecks"] == {"pending": 0, "below": 0}
    assert training_label_checks(state, SimpleNamespace(state=SimpleNamespace())) == {}
    state["secondCheckPercent"] = 0
    assert training_label_checks(state, request) == {}


def test_matching_label_agrees_without_note(team):
    app, client = team
    path, photo = setup(app, client, "classification", size=(64, 64))
    member = login(client, "member")
    client.patch(path + "/photos/" + photo["id"], headers=member,
                 json={"label": "NG", "revision": photo["revision"]}).raise_for_status()
    admin = login(client, "admin")
    item = second_item(client, path, admin)["id"]
    result = client.post(path + "/review/label-check", headers=admin, json={"item": item, "label": "NG"}).json()
    assert result["result"]["below"] is False and result["result"]["overall"] == 1.0
    client.post(path + "/review/actions", headers=admin, json={"item": item, "action": "agree"}).raise_for_status()
    assert client.get(path + "/photos").json()["items"][0]["label"] == "NG"
    stats = client.get(path + "/label-quality").json()
    assert stats["classes"] == [dict(cls="NG", comparisons=1, meanScore=1.0, below=0, missedByFirst=0,
                                     missedBySecond=0)]


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_agreement_uses_unrounded_overlap_before_requiring_a_note(team, task):
    from backend.api.routes_project import _load_project_unfenced
    from backend.api.v2 import store

    app, client = team
    path, photo = setup(app, client, task, labels=("spot",), size=(128, 128))
    member = login(client, "member")
    route = path + "/photos/" + photo["id"]
    if task == "detection":
        first = dict(boxes=[dict(id="a", cls="spot", x=0, y=0, w=101, h=101)])
        second = dict(boxes=[dict(cls="spot", x=6, y=6, w=68, h=75)])
        route += "/annotation"
    else:
        first = dict(strokes=[dict(kind="polygon", cls="spot", points=[[0, 0], [100, 0], [100, 100], [0, 100]])])
        second = dict(regions=[dict(cls="spot", points=[[6, 6], [73, 6], [73, 80], [6, 80]])])
        route += "/mask"
    client.put(route, headers=member, json=dict(first, revision=0, reviewed=True)).raise_for_status()
    admin = login(client, "admin")
    item = second_item(client, path, admin)["id"]
    check = path + "/review/label-check"
    submitted = client.post(check, headers=admin, json=dict(second, item=item)).json()["result"]
    assert submitted["overall"] == 5100 / 10201 and submitted["below"]
    assert submitted["classes"][0]["score"] == 5100 / 10201

    # Existing unfinished comparisons used to store the rounded value. Only use the
    # original submitted shapes or pixel counts, not the current threshold or photo.
    local = _load_project_unfenced(next(app.state.core.state.project_dir.glob("*-" + path.split("/")[-1])))
    with store.transaction(local) as state:
        legacy = state["labelAgreements"][item]
        legacy.pop("exactScores", None)
        legacy.update(overall=0.5, below=False)
        legacy["classes"][0]["score"] = 0.5
    client.put(path + "/label-quality/settings", headers=admin, json={"agreementThreshold": 0.4}).raise_for_status()
    restored = client.get(check, params={"item": item}).json()["result"]
    assert restored["overall"] == 5100 / 10201 and restored["threshold"] == 0.5 and restored["below"]
    assert client.get(path + "/training/estimate").json()["labelChecks"] == {"pending": 1, "below": 1}
    decision = {"item": item, "action": "agree"}
    refused = client.post(path + "/review/actions", headers=admin, json=decision)
    assert refused.status_code == 422 and refused.json()["code"] == "agreement_note_required"
    for stage in ("pending", "decided"):
        if stage == "decided":
            client.post(path + "/review/actions", headers=admin,
                        json=dict(decision, note="가운데와 주변의 자국이 이어져 있습니다.")).raise_for_status()
        stats = client.get(path + "/label-quality").json()
        assert stats["recent"][0]["threshold"] == 0.5 and stats["recent"][0]["below"]
        assert stats["threshold"] == 0.4 and stats["classes"][0]["below"] == 0
        assert stats["classes"][0]["meanScore"] == 5100 / 10201
        assert stats["people"][0]["meanAgreement"] == 5100 / 10201


def test_segmentation_pixel_agreement(team):
    app, client = team
    path, photo = setup(app, client, "segmentation", labels=("pit",), size=(40, 40))
    member = login(client, "member")
    stroke = dict(kind="polygon", cls="pit", points=[[0, 0], [19, 0], [19, 19], [0, 19]])
    client.put(path + "/photos/" + photo["id"] + "/mask", headers=member,
               json=dict(revision=0, reviewed=True, strokes=[stroke])).raise_for_status()
    admin = login(client, "admin")
    item = second_item(client, path, admin)["id"]
    check = path + "/review/label-check"
    assert client.post(check, headers=admin, json={"item": item, "regions": [
        dict(cls="pit", points=[[0, 0], [50, 0], [50, 9]])]}).status_code == 422
    result = client.post(check, headers=admin, json={"item": item, "regions": [
        dict(cls="pit", points=[[0, 0], [19, 0], [19, 9], [0, 9]])]}).json()["result"]
    row, = result["classes"]
    assert row["unit"] == "pixel" and row["first"] == 400 and row["second"] == 200 and row["matched"] == 200
    assert row["score"] == 0.5 and result["secondRegions"][0]["cls"] == "pit"


def test_threshold_setting_is_managed_and_audited(team):
    app, client = team
    path, _ = setup(app, client, "detection", labels=("scratch",))
    admin = login(client, "admin")
    assert client.get(path + "/label-quality").json()["threshold"] == 0.5
    assert client.put(path + "/label-quality/settings", headers=admin, json={"agreementThreshold": 0.1}
                      ).status_code == 422
    client.put(path + "/label-quality/settings", headers=admin, json={"agreementThreshold": 0.7}).raise_for_status()
    assert client.get(path + "/label-quality").json()["threshold"] == 0.7
    assert client.get(path + "/access").json()["history"][-1]["event"] == "label_agreement_threshold"
    member = login(client, "member")
    assert client.put(path + "/label-quality/settings", headers=member,
                      json={"agreementThreshold": 0.6}).status_code == 403


@pytest.mark.parametrize("task, cls, first, opposite", [
    ("classification", "silver", "good", "defect"),
    ("anomaly", "good", "defect", "good"),
])
def test_opposite_full_image_examples_do_not_change_the_book(team, task, cls, first, opposite, monkeypatch):
    app, client = team
    monkeypatch.setattr("backend.api.v2.task_availability.anomaly_installed", lambda: True)
    labels = ("silver", "gold") if task == "classification" else ()
    path, photo = setup(app, client, task, labels=labels)
    admin = login(client, "admin")
    book = path + "/defect-book"

    def add(name, kind):
        return client.post(book + f"/classes/{name}/references", headers=admin,
                           json={"photoId": photo["id"], "kind": kind})

    before = add(cls, first)
    before.raise_for_status()
    conflict = add(cls, opposite)
    assert conflict.status_code == 409 and conflict.json()["code"] == "contradictory_reference"
    assert client.get(book).json() == before.json()
    assert add(cls, "borderline").json()["version"] == 2
    other = "gold" if task == "classification" else "defect"
    assert add(other, opposite).json()["version"] == 3


def test_defect_book(team):
    app, client = team
    path, photo = setup(app, client, "detection", labels=("scratch", "dent"))
    admin = login(client, "admin")
    book = client.get(path + "/defect-book").json()
    assert book["version"] == 0 and [c["cls"] for c in book["classes"]] == ["scratch", "dent"]
    assert book["classes"][0]["references"] == [] and book["orphans"] == []
    edited = client.put(path + "/defect-book/classes/scratch", headers=admin, json={
        "definition": " 표면의 선 모양 흠 ", "criteria": "길이 0.5 mm 이상", "expectedVersion": 0}).json()
    assert edited["version"] == 1 and edited["classes"][0]["definition"] == "표면의 선 모양 흠"
    assert client.put(path + "/defect-book/classes/scratch", headers=admin, json={
        "definition": "x", "expectedVersion": 0}).json()["code"] == "defect_book_changed"
    assert client.put(path + "/defect-book/classes/missing", headers=admin, json={}).status_code == 404
    for kind in ("good", "defect", "borderline"):
        book = client.post(path + "/defect-book/classes/scratch/references", headers=admin,
                           json={"photoId": photo["id"], "kind": kind, "caption": kind}).json()
    refs = book["classes"][0]["references"]
    assert [r["kind"] for r in refs] == ["good", "defect", "borderline"] and book["version"] == 4
    assert refs[0]["sourceName"] == "part.png" and (refs[0]["width"], refs[0]["height"]) == (200, 100)
    image = client.get(refs[0]["imageUrl"])
    assert image.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(image.content)).size == (200, 100)
    assert client.get(path + "/defect-book/references/../../state").status_code == 404
    assert client.get(path + "/defect-book/references/" + "0" * 32).status_code == 404
    for _ in range(5):
        client.post(path + "/defect-book/classes/scratch/references", headers=admin,
                    json={"photoId": photo["id"], "kind": "good"}).raise_for_status()
    assert client.post(path + "/defect-book/classes/scratch/references", headers=admin,
                       json={"photoId": photo["id"], "kind": "good"}).json()["code"] == "too_many_references"
    member = login(client, "member")
    assert client.get(path + "/defect-book").json()["version"] == 9
    assert client.get(refs[1]["imageUrl"]).status_code == 200
    assert client.put(path + "/defect-book/classes/scratch", headers=member, json={}).status_code == 403
    assert client.delete(refs[0]["imageUrl"], headers=member).status_code == 403
    admin = login(client, "admin")
    left = client.delete(refs[0]["imageUrl"], headers=admin).json()
    assert len(left["classes"][0]["references"]) == 7 and client.get(refs[0]["imageUrl"]).status_code == 404
    assert client.get(path + "/access").json()["history"][-1]["event"] == "defect_book_reference_removed"
    # The definition follows a rename of its class. It is read under the present name and moved with the next change.
    assert client.delete(path + "/defect-book/classes/scratch", headers=admin).json()["code"] == "class_in_use"
    client.patch(path + "/labels/scratch", headers=admin, json={"name": "line"}).raise_for_status()
    book = client.get(path + "/defect-book").json()
    assert book["orphans"] == [] and [c["cls"] for c in book["classes"]] == ["line", "dent"]
    assert book["classes"][0] == dict(left["classes"][0], cls="line")
    assert client.delete(path + "/defect-book/classes/line", headers=admin).json()["code"] == "class_in_use"
    client.put(path + "/defect-book/classes/dent", headers=admin, json={"definition": "눌린 자국"}).raise_for_status()
    project = _load_project_unfenced(next(app.state.core.state.project_dir.glob("*-" + path.split("/")[-1])))
    assert list(store.read_state(project)["defectBook"]["classes"]) == ["line", "dent"]
    # One whose class no history knows stays an orphan until a manager removes it.
    with store.transaction(project) as state:
        entries = state["defectBook"]["classes"]
        entries["pit"] = entries.pop("line")
    book = client.get(path + "/defect-book").json()
    assert [c["cls"] for c in book["orphans"]] == ["pit"] and book["classes"][0]["references"] == []
    assert client.delete(path + "/defect-book/classes/pit", headers=admin).json()["orphans"] == []
    assert client.get(refs[1]["imageUrl"]).status_code == 404


def test_old_style_decisions_still_work_for_inspection_items(team):
    """Inspection second checks keep their plain agree or disagree without reasons."""
    app, client = team
    admin = login(client, "admin")
    project = client.post("/api/v2/projects", headers=admin, json={"name": "q", "task": "classification"}).json()
    path = "/api/v2/projects/" + project["id"]
    client.post(path + "/imports", headers=admin, files={"files": ("a.png", png())}).raise_for_status()
    assert client.post(path + "/review/actions", headers=admin, json={
        "item": "photo/x", "action": "agree", "reasons": ["bogus"]}).status_code == 422
