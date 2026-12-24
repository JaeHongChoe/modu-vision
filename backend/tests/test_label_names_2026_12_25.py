"""One history says whose name it was: labels keep their earlier names, and nobody else takes one that a stored result,
a model or a kept record knows (R186)."""
import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from backend.api.v2 import designation, missed_evidence, moves, store, training_options
from backend.assistant.write_preview import LABEL_UNAVAILABLE, preview as write_preview
from backend.tests.test_api_v2 import folder_drop, move_photos, photos, relabel, server, wait  # noqa: F401
from backend.tests.test_crosscheck_verdict import (
    DESIGNATED, decide, goodbad, held_pass, project_of, stand_in, terminal, upload,
)

LABELS = ["양품", "균열", "오염"]
MODEL = "job_sample"
ADMIN = dict(id="u", username="admin", administrator=True)


def rename(client, base, old, new):
    return client.patch(base + "/labels", params=dict(label=old), json=dict(name=new))


def create(client, base, name):
    return client.post(base + "/labels", json=dict(name=name))


def refused(reply, name):
    assert reply.status_code == 409 and reply.json()["code"] == "label_name_used", reply.text
    assert reply.json()["message"] == f"이 프로젝트에서 다른 이름표가 쓰던 이름입니다: {name}. 다른 이름을 입력하십시오."


@pytest.fixture
def bare(server):  # noqa: F811
    """Three labels with two photos each. Nothing was trained."""
    app, client = server
    pid = client.post("/api/v2/projects", json=dict(name="이름표 이름")).json()["id"]
    base = f"/api/v2/projects/{pid}"
    files, data = folder_drop(labels=LABELS, per_label=2)
    job = client.post(base + "/imports", files=files, data=data).raise_for_status().json()
    assert wait(client, pid, job["id"])["state"] == "done"
    client.patch(base, json=dict(normalLabel="양품")).raise_for_status()
    return app, client, pid, base, project_of(app, pid)


@pytest.fixture
def measured(bare):
    """The operating model passed two of 30 photos with 균열."""
    app, client, pid, base, project = bare
    root = Path(project["models_dir"]) / MODEL
    root.mkdir(parents=True)
    (root / "model_meta.json").write_text(json.dumps(dict(classes=LABELS)), encoding="utf-8")
    with store.transaction(project) as state:
        store.add_job(state, MODEL, "training", last_state="done")
        state["jobs"][MODEL]["frozenResults"] = dict(split="test", total=160, confusion=dict(
            labels=LABELS, cells=[[100, 0, 0], [2, 28, 0], [0, 0, 30]]))
        state.update(activeModelId=MODEL, designationHistory=[dict(DESIGNATED, modelId=MODEL)])
    return bare


def facts(project):
    found = designation.stored_pass_facts(project, store.read_state(project), MODEL)
    return found["missed"], found["defects"]


def test_a_label_takes_back_its_own_earlier_name(measured):
    _, client, _, base, project = measured
    for old, new in (("균열", "금"), ("금", "크랙"), ("크랙", "균열"), ("양품", "정상"), ("정상", "합격"), ("합격", "양품")):
        rename(client, base, old, new).raise_for_status()
        assert facts(project) == (2, 60), (old, new)
    assert store.read_state(project)["normal_label"] == "양품"


def test_no_label_takes_the_known_name_of_another(measured):
    _, client, pid, base, project = measured
    rename(client, base, "균열", "금").raise_for_status()
    rename(client, base, "양품", "정상").raise_for_status()
    for old, new in (("정상", "균열"), ("오염", "균열"), ("금", "양품"), ("오염", "양품")):
        refused(rename(client, base, old, new), new)
    refused(create(client, base, "균열"), "균열")
    refused(create(client, base, "양품"), "양품")
    listed = photos(client, pid)["items"]
    refused(relabel(client, pid, listed[0], "균열"), "균열")
    refused(move_photos(client, pid, [listed[0]["id"]], "균열"), "균열")
    files, data = folder_drop(labels=("균열",), per_label=1, offset=900)
    reply = client.post(base + "/imports", files=files, data=data)
    if reply.status_code == 202:
        job = wait(client, pid, reply.json()["id"])
        assert job["state"] == "failed", job
    else:
        refused(reply, "균열")
    state = store.read_state(project)
    assert store.all_labels(state) == ["금", "오염", "정상"] and len(state["photos"]) == 6
    assert facts(project) == (2, 60)


def test_the_card_of_the_assistant_follows_the_same_rule(measured):
    app, client, pid, base, _ = measured
    rename(client, base, "균열", "금").raise_for_status()

    def card(name, **args):
        return write_preview(app, ADMIN, name, dict(project_id=pid, **args))["writeChange"]["lines"]

    for name, args in (("rename_label", dict(label="양품", body=dict(name="균열"))),
                       ("create_label", dict(body=dict(name="균열")))):
        with pytest.raises(HTTPException) as stopped:
            card(name, **args)
        assert stopped.value.status_code == 409 and stopped.value.detail == LABEL_UNAVAILABLE
    assert card("rename_label", label="금", body=dict(name="균열"))
    assert card("create_label", body=dict(name="긁힘"))


def test_a_project_of_an_earlier_version_has_no_free_known_name(measured):
    _, client, _, base, project = measured
    rename(client, base, "균열", "금").raise_for_status()
    rename(client, base, "양품", "정상").raise_for_status()
    with store.transaction(project) as state:
        del state["labelRenames"]  # Earlier versions kept the earlier names of the good label only.
    for old, new in (("정상", "균열"), ("금", "균열"), ("오염", "양품")):
        refused(rename(client, base, old, new), new)
    refused(create(client, base, "균열"), "균열")
    assert facts(project) == (2, 60)
    rename(client, base, "정상", "양품").raise_for_status()  # Its own list still says so.
    create(client, base, "긁힘").raise_for_status()
    assert facts(project) == (2, 60)


def test_a_recorded_miss_comes_back_under_a_name_that_no_history_explains(bare):
    """Renamed before renames were logged. The copy keeps the recorded defect; the name is given to nobody else."""
    app, client, pid, base, project = bare
    missed = next(p for p in photos(client, pid)["items"] if p["label"] == "균열")
    with store.transaction(project) as state:
        store.add_job(state, MODEL, "training", last_state="done")
        row = dict(photoId=missed["id"], truth="균열", prediction="양품")
        state["jobs"][MODEL]["frozenResults"] = dict(split="test", total=1, mistakes=[dict(row, photo=dict(id=missed["id"]))])
    picture = store.photo_path(project, store.read_state(project)["photos"][missed["id"]]).read_bytes()
    rename(client, base, "균열", "금").raise_for_status()
    with moves.journaled(project), store.transaction(project) as state:
        del state["labelRenames"]
        store.delete_photo(project, state, missed["id"])
    job = client.post(base + "/imports", files=[("files", ("copy.png", picture, "image/png"))],
                      data=dict(relativePaths=["data/양품/copy.png"])).raise_for_status().json()
    assert wait(client, pid, job["id"])["state"] == "done"
    copy = next(p for p in photos(client, pid)["items"] if p["name"] == "copy.png")
    assert copy["label"] == "균열"


def test_names_that_nothing_knows_stay_free(bare):
    _, client, _, base, project = bare
    for old, new in (("균열", "임시"), ("오염", "균열"), ("임시", "오염")):
        rename(client, base, old, new).raise_for_status()
    from backend.api.v2 import label_names
    # 오염 is a label again, and no longer an earlier name of 균열.
    assert label_names.history(store.read_state(project))[0] == {"균열": [], "오염": ["임시"]}
    rename(client, base, "오염", "얼룩").raise_for_status()
    create(client, base, "오염").raise_for_status()
    assert label_names.history(store.read_state(project))[0]["얼룩"] == ["임시"]


def test_a_deleted_label_comes_back_and_nobody_else_takes_its_name(measured):
    _, client, _, base, project = measured
    create(client, base, "긁힘").raise_for_status()
    with store.transaction(project) as state:
        state["jobs"][MODEL]["evaluation"] = dict(confusion=dict(labels=["긁힘"], cells=[[1]]))
    client.delete(base + "/labels", params=dict(label="긁힘")).raise_for_status()
    refused(rename(client, base, "양품", "긁힘"), "긁힘")
    create(client, base, "긁힘").raise_for_status()
    rename(client, base, "긁힘", "흠집").raise_for_status()
    refused(create(client, base, "긁힘"), "긁힘")


def test_the_role_that_comes_back_finds_every_earlier_name(measured):
    _, client, _, base, project = measured
    rename(client, base, "양품", "정상").raise_for_status()
    with store.transaction(project) as state:
        del state["labelRenames"]
        store.set_normal_label(state, "오염")
        assert store.normal_names(state) == ["오염"] and state["labelRenames"] == [["양품", "정상"]]
        store.set_normal_label(state, "정상")
        assert store.normal_names(state) == ["정상", "양품"]
    assert facts(project) == (2, 60)


def test_an_excluded_photo_returns_under_the_present_name(bare):
    _, client, pid, base, project = bare
    gone = [p["id"] for p in photos(client, pid)["items"] if p["label"] == "균열"]
    client.post(base + "/photos/exclude", json=dict(ids=gone)).raise_for_status()
    rename(client, base, "균열", "금").raise_for_status()
    refused(rename(client, base, "양품", "균열"), "균열")  # The excluded photos are a record that knows the name.
    restored = client.post(base + "/photos/restore", json=dict(ids=gone)).raise_for_status().json()
    state = store.read_state(project)
    assert {state["photos"][pid]["label"] for pid in gone} == {"금"} and "균열" not in store.all_labels(state), restored


def test_a_new_evaluation_after_a_rename_counts_the_class_under_its_old_name_as_right():
    state = dict(photos={}, labels=["양품", "금", "오염"], normal_label="양품", labelRenames=[["균열", "금"]])
    _, wrong = training_options.classification_comparison(state)
    assert not wrong("금", "균열") and wrong("금", "오염") and wrong("오염", "균열") and wrong("금", "양품")


def test_a_renamed_good_label_of_then_is_no_defect_of_the_record():
    state = dict(photos={}, labels=["정상", "금"], normal_label="금", normal_aliases=["균열"],
                 labelRenames=[["양품", "정상"], ["균열", "금"]])
    record = type("Record", (), dict(roles_known=True, good=("양품",), truth=dict(label="균열")))()
    project = dict(task="classification")
    assert not missed_evidence.shows_defect(project, state, record, dict(label="정상"))
    assert missed_evidence.shows_defect(project, dict(state, normal_label=None, normal_aliases=[]), record, dict(label="금"))


def test_a_result_in_another_form_does_not_stop_a_rename(measured):
    _, client, _, base, project = measured
    (Path(project["models_dir"]) / MODEL / "model_meta.json").write_text("{", encoding="utf-8")
    with store.transaction(project) as state:
        state["jobs"][MODEL]["evaluations"] = [None, 3, dict(metrics=dict(photos="x", perClass=[1, "파손"]))]
    refused(create(client, base, "파손"), "파손")
    rename(client, base, "오염", "얼룩").raise_for_status()


def test_a_defect_class_of_a_detector_keeps_its_name_too(server):  # noqa: F811
    app, client = server
    pid = client.post("/api/v2/projects", json=dict(name="위치", task="detection")).json()["id"]
    base = f"/api/v2/projects/{pid}"
    for name in ("긁힘", "찍힘"):
        create(client, base, name).raise_for_status()
    with store.transaction(project_of(app, pid)) as state:
        store.add_job(state, MODEL, "training", last_state="done")
        state["jobs"][MODEL]["evaluation"] = dict(perClass={"긁힘": dict(found=1), "찍힘": dict(found=0)})
    rename(client, base, "긁힘", "흠집").raise_for_status()
    refused(rename(client, base, "찍힘", "긁힘"), "긁힘")
    refused(create(client, base, "긁힘"), "긁힘")
    rename(client, base, "흠집", "긁힘").raise_for_status()


def test_an_excluded_miss_is_asked_for_under_the_present_name(bare):
    _, client, pid, base, project = bare
    missed = next(p for p in photos(client, pid)["items"] if p["label"] == "균열")
    with store.transaction(project) as state:
        store.add_job(state, "model", "training", last_state="done")
        state["jobs"]["model"]["frozenResults"] = dict(split="test", total=1, mistakes=[
            dict(photoId=missed["id"], photo=dict(id=missed["id"]), truth="균열", prediction="양품")])
    client.post(base + "/photos/exclude", json=dict(ids=[missed["id"]])).raise_for_status()
    rename(client, base, "균열", "금").raise_for_status()
    asked = client.patch(base, json=dict(normalLabel="금"))
    assert asked.status_code == 409 and asked.json()["details"]["unsettledMisses"] == 1, asked.text


def test_a_photo_sent_from_an_inspection_is_proposed_under_the_present_name(server, monkeypatch):  # noqa: F811
    app, client = server
    pid, base, _ = goodbad(app, client, "보낸 사진")
    stand_in(monkeypatch, held_pass)
    run = upload(client, base, ["part.png"])
    decide(client, run, terminal(client, run), 1, "NG", 0).raise_for_status()
    rename(client, base, "NG", "긁힘").raise_for_status()
    sent = client.post(base + "/field/candidates", json=dict(
        decisionId=run.rsplit("/", 1)[1] + "-1", decisionRevision=1))
    assert sent.status_code < 300 and sent.json()["proposedLabel"] == "긁힘", sent.text
