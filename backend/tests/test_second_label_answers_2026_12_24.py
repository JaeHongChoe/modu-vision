"""An imported label is not a confirmation (S193), what the two-person check would wait for (S289), and the answer to a
question that comes back to the person who asked (S295)."""
import json

import pytest

from backend.api.v2 import store
from backend.tests.test_api_v2 import folder_drop, wait
from backend.tests.test_api_v2_reports import files as report_files
from backend.tests.test_crosscheck_verdict import project_of
from backend.tests.test_label_quality import setup
from backend.tests.test_label_requests import act, as_user, one
from backend.tests.test_team_server import login, team  # noqa: F401


def give(app, client, path, role):
    uid = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(path + "/access/assignment", json={"userId": uid, "role": role}).raise_for_status()


def imported_project(app, client):
    """Sixteen photos brought in by the admin with the confirmation ticked."""
    as_user(client, "admin")
    pid = client.post("/api/v2/projects", json={"name": "가져온 이름표", "task": "classification"}).json()["id"]
    path = "/api/v2/projects/" + pid
    parts, data = folder_drop()
    options = dict(format="folders", reviewed=True, duplicatePolicy="add")
    preview = client.post(path + "/label-imports", params={"options": json.dumps(options)}, files=parts, data=data)
    preview = preview.raise_for_status().json()["preview"]
    assert preview["reviewedPhotos"] == 16
    done = client.post(path + "/label-imports/apply", json=dict(options, previewToken=preview["previewToken"]))
    done.raise_for_status()
    return pid, path


def people(client, path):
    return {p["person"]: (p["confirmed"], p["imported"]) for p in client.get(path + "/label-quality").json()["people"]}


def test_an_import_with_the_confirmation_ticked_counts_apart_and_no_importer_is_a_reviewer(team):
    app, client = team
    core = app.state.core
    core.state.device_preference, core.state.v2_training_profile = "cpu", "smoke"
    pid, path = imported_project(app, client)
    assert people(client, path) == {"admin": (0, 16)}
    give(app, client, path, "labeller")
    # One of them is confirmed on the screen by somebody else, and one by the importer.
    first, second = client.get(path + "/photos").json()["items"][:2]
    for name, photo in (("member", first), ("admin", second)):
        as_user(client, name)
        client.patch(f"{path}/photos/{photo['id']}",
                     json={"label": photo["label"], "revision": photo["revision"]}).raise_for_status()
    as_user(client, "admin")
    assert people(client, path) == {"admin": (1, 14), "member": (1, 0)}

    model = client.post(path + "/training", json={"speed": "fast"})
    assert model.status_code == 202, model.text
    model = model.json()["id"]
    done = wait(client, pid, model, while_moving=True)
    assert done["state"] == "done", done
    html, _, sheets = report_files(client, client.post(f"{path}/models/{model}/reports"))
    for text in (html, sheets):
        assert "가져온 이름표" in text and "가져온 사람: admin" in text
    entry = store.read_state(project_of(core, pid))["jobs"][model]
    assert entry["reviewedBy"] == ["admin", "member"] and entry["importedBy"] == ["admin"]


def test_a_model_trained_on_imported_labels_alone_names_no_reviewer(team):
    app, client = team
    core = app.state.core
    core.state.device_preference, core.state.v2_training_profile = "cpu", "smoke"
    pid, path = imported_project(app, client)
    model = client.post(path + "/training", json={"speed": "fast"}).raise_for_status().json()["id"]
    assert wait(client, pid, model, while_moving=True)["state"] == "done"
    html, _, _ = report_files(client, client.post(f"{path}/models/{model}/reports"))
    assert "가져온 사람: admin" in html
    assert "학습 데이터 검토자</td><td>admin" not in html
    assert store.read_state(project_of(core, pid))["jobs"][model]["reviewedBy"] == []


def test_the_labels_that_would_wait_are_told_before_the_check_is_on(team):
    app, client = team
    _, path = imported_project(app, client)
    give(app, client, path, "labeller")
    photo = client.get(path + "/photos").json()["items"][0]
    client.patch(f"{path}/photos/{photo['id']}",
                 json={"label": photo["label"], "revision": photo["revision"]}).raise_for_status()
    assert not [i for i in client.get(path + "/review").json()["items"] if i["kind"] == "second"]
    assert client.get(path + "/label-quality/waiting").json() == {"labels": 16, "imported": 15}
    client.put(path + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    as_user(client, "member")
    queue = [i for i in client.get(path + "/review?limit=100").json()["items"] if i["kind"] == "second"]
    assert len(queue) == 16   # the number told before is the number that waits after
    act(client, path, queue[0]["id"], "claim").raise_for_status()
    label = next(p["label"] for p in client.get(path + "/photos").json()["items"] if p["id"] == queue[0]["photoId"])
    client.post(path + "/review/label-check", json={"item": queue[0]["id"], "label": label}).raise_for_status()
    act(client, path, queue[0]["id"], "agree").raise_for_status()
    as_user(client, "admin")
    assert client.get(path + "/label-quality/waiting").json()["labels"] == 15
    as_user(client, "member")
    assert client.get(path + "/label-quality/waiting").status_code == 403


def test_an_imported_label_has_no_first_confirmer_in_the_check_and_in_the_numbers(team):
    """The importer confirmed nothing: a second person who returns the label judges the file and not the importer."""
    app, client = team
    _, path = imported_project(app, client)
    give(app, client, path, "labeller")
    # One photo is confirmed on the screen by the importer: its check counts for them as before.
    seen = client.get(path + "/photos").json()["items"][0]
    client.patch(f"{path}/photos/{seen['id']}",
                 json={"label": seen["label"], "revision": seen["revision"]}).raise_for_status()
    client.put(path + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
    as_user(client, "member")
    queue = [i for i in client.get(path + "/review?limit=100").json()["items"] if i["kind"] == "second"]
    own, = [i for i in queue if not i.get("imported")]
    assert own["photoId"] == seen["id"]
    item = next(i for i in queue if i.get("imported"))
    assert item["firstReviewer"] == "admin"
    labels = {p["id"]: p["label"] for p in client.get(path + "/photos").json()["items"]}
    other = next(label for label in labels.values() if label != labels[item["photoId"]])

    act(client, path, item["id"], "claim").raise_for_status()
    check = path + "/review/label-check"
    result = client.post(check, json={"item": item["id"], "label": other}).raise_for_status().json()["result"]
    assert result["imported"] is True and result["firstReviewer"] == "admin"
    act(client, path, item["id"], "disagree", reasons=["wrong_class"]).raise_for_status()

    def numbers():
        told = client.get(path + "/label-quality").raise_for_status().json()
        row = next(p for p in told["people"] if p["person"] == "admin")
        return told, (row["checkedByOthers"], row["rejectedReceived"], row["meanAgreement"])

    as_user(client, "admin")
    told, row = numbers()
    assert row == (0, 0, None)
    # The photo went back and is no longer an imported label; the record still says that it was one.
    assert [(r["imported"], r["decision"]) for r in told["recent"]] == [(True, "disagree")]
    photo = next(p for p in client.get(path + "/photos").json()["items"] if p["id"] == item["photoId"])
    client.patch(f"{path}/photos/{photo['id']}",
                 json={"label": other, "revision": photo["revision"]}).raise_for_status()
    assert numbers()[1] == (0, 0, None)

    as_user(client, "member")
    act(client, path, own["id"], "claim").raise_for_status()
    result = client.post(check, json={"item": own["id"], "label": seen["label"]}).raise_for_status().json()["result"]
    assert result["imported"] is False
    act(client, path, own["id"], "agree").raise_for_status()
    as_user(client, "admin")
    assert numbers()[1] == (1, 0, 1.0)


# ------------------------------------------------------------------ a question and its answer (S295)


def questions(client, path, photo_id):
    return client.get(path + "/review/questions", params={"photoId": photo_id}).raise_for_status().json()


def answers(client, path):
    return client.get(path + "/review/questions/answers").raise_for_status().json()["items"]


@pytest.fixture
def asked(team):
    app, client = team
    path, photo = setup(app, client, "detection", labels=("scratch",))
    as_user(client, "member")
    client.post(path + "/review/flag", json={"photoId": photo["id"], "reason": "긁힘인지 모르겠습니다."}).raise_for_status()
    return app, client, path, photo


def test_the_answer_reaches_the_person_who_asked_with_who_and_when(asked):
    app, client, path, photo = asked
    told = questions(client, path, photo["id"])
    question, = told["items"]
    assert (question["state"], question["askedBy"], question["reason"]) == ("open", "member", "긁힘인지 모르겠습니다.")
    assert question["mine"] is True
    assert (told["width"], told["height"]) == (200, 100)
    assert answers(client, path) == []

    as_user(client, "admin")
    assert client.get(path + "/review/questions").json()["items"][0]["photoId"] == photo["id"]
    act(client, path, question["item"], "claim").raise_for_status()
    act(client, path, question["item"], "resolve", note="긁힘이 맞습니다. 표시하십시오.").raise_for_status()
    # The person who answered did not ask: nothing waits for them.
    assert answers(client, path) == []
    assert client.post(path + "/review/questions/read", json={"item": question["item"]}).status_code == 404

    as_user(client, "member")
    answer, = answers(client, path)
    assert (answer["answeredBy"], answer["answer"]) == ("admin", "긁힘이 맞습니다. 표시하십시오.")
    assert answer["askedAt"] == question["askedAt"] < answer["answeredAt"]
    assert answer["projectName"] == "라벨 품질" and answer["photoAvailable"] is True
    client.post(path + "/review/questions/read", json={"item": question["item"]}).raise_for_status()
    assert answers(client, path) == []
    # It stays with the photo.
    kept, = questions(client, path, photo["id"])["items"]
    assert kept["mine"] and kept["read"]
    assert (kept["state"], kept["answeredBy"], kept["answer"]) == ("answered", "admin", "긁힘이 맞습니다. 표시하십시오.")


def test_a_person_who_asked_and_lost_the_label_right_can_mark_the_answer_as_read(asked):
    app, client, path, photo = asked
    as_user(client, "admin")
    item = questions(client, path, photo["id"])["items"][0]["item"]
    act(client, path, item, "claim").raise_for_status()
    act(client, path, item, "resolve", note="긁힘이 맞습니다.").raise_for_status()
    give(app, client, path, "viewer")
    as_user(client, "member")
    assert client.post(path + "/review/flag", json={"photoId": photo["id"], "reason": "다시 묻습니다."}).status_code == 403
    assert [a["item"] for a in answers(client, path)] == [item]
    client.post(path + "/review/questions/read", json={"item": item}).raise_for_status()
    assert answers(client, path) == []


def test_answers_of_every_project_come_in_one_request_and_none_of_a_closed_one(asked):
    app, client, path, photo = asked
    question, = questions(client, path, photo["id"])["items"]
    as_user(client, "admin")
    act(client, path, question["item"], "claim").raise_for_status()
    act(client, path, question["item"], "resolve").raise_for_status()
    other = "/api/v2/projects/" + client.post("/api/v2/projects", json={"name": "다른 일", "task": "detection"}).json()["id"]
    give(app, client, other, "viewer")
    as_user(client, "member")
    answer, = answers(client, other)
    assert answer["projectId"] == path.rsplit("/", 1)[-1] and answer["answer"] == ""
    as_user(client, "admin")
    client.delete(f"{path}/photos/{photo['id']}").raise_for_status()
    as_user(client, "member")
    assert answers(client, other)[0]["photoAvailable"] is False
    as_user(client, "admin")
    give(app, client, path, None)
    member = next(u["id"] for u in app.state.accounts.users() if u["username"] == "member")
    client.put(path + "/access", json={"mode": "assigned", "losingAccess": [member]}).raise_for_status()
    as_user(client, "member")
    assert answers(client, other) == []


def test_an_unknown_photo_has_no_questions(asked):
    _, client, path, _ = asked
    assert client.get(path + "/review/questions", params={"photoId": "missing"}).status_code == 404
