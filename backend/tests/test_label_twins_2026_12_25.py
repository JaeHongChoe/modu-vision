"""An old project can have two labels whose names only look the same. A name that the history knows exactly for one of them
is that label's, before any other spelling is compared: the good label never takes the class of its twin by a name alone."""
import itertools
import json
import random
import unicodedata
from pathlib import Path

from backend.tests.test_api_v2 import seen
import pytest

from backend.api.v2 import designation, label_names, store, verdict
from backend.tests.stored_answers import classified
from backend.tests.evaluation_record import with_measured_files
from backend.tests.test_api_v2 import folder_drop, move_photos, photos, png, relabel, server, wait  # noqa: F401
from backend.tests.test_crosscheck_verdict import DESIGNATED, project_of

GOOD, TWIN, CRACK = "양품", unicodedata.normalize("NFD", "양품"), "균열"
MODEL = "job_twins"
START = (["양품"], (9, 100))


@pytest.fixture
def twins(server):  # noqa: F811
    """The approved label and a defect label of the same look. The model called seven of the twin's photos good."""
    app, client = server
    pid = client.post("/api/v2/projects", json=dict(name="닮은 이름표")).json()["id"]
    base = f"/api/v2/projects/{pid}"
    files, data = folder_drop(labels=("a", "b", CRACK), per_label=2)
    job = client.post(base + "/imports", files=files, data=data).raise_for_status().json()
    assert wait(client, pid, job["id"])["state"] == "done"
    project = project_of(app, pid)
    with store.transaction(project) as state:
        for photo in state["photos"].values():
            photo["label"] = dict(a=GOOD, b=TWIN).get(photo["label"], photo["label"])
        state.update(labels=[GOOD, TWIN, CRACK], normal_label=GOOD, normal_aliases=[], explicit_roles=True)
        state.pop("labelRenames", None)
        store.add_job(state, MODEL, "training", last_state="done")
        state["jobs"][MODEL]["frozenResults"] = dict(
            classified([GOOD, TWIN, CRACK], [[50, 0, 0], [7, 40, 3], [2, 0, 48]]), readUpright=True)
        state.update(activeModelId=MODEL, designationHistory=[dict(DESIGNATED, modelId=MODEL)])
    root = Path(project["models_dir"]) / MODEL
    root.mkdir(parents=True)
    (root / "model_meta.json").write_text(json.dumps(dict(classes=[GOOD, TWIN, CRACK])), encoding="utf-8")
    with_measured_files(project, MODEL)
    return client, pid, base, project


def read(project):
    """The good classes of the model, and what it missed of how many defects."""
    state = store.read_state(project)
    facts = designation.stored_pass_facts(project, state, MODEL)
    return sorted(verdict.project_normal_classes([GOOD, TWIN, CRACK], state)), (facts["missed"], facts["defects"])


def rename(client, base, old, new):
    return client.patch(base + "/labels", params=dict(label=old), json=dict(name=new))


def delete(client, base, label):
    return client.delete(base + "/labels", params=dict(label=label))


def empty(client, pid, label):
    move_photos(client, pid, [row["id"] for row in photos(client, pid)["items"] if row["label"] == label], CRACK).raise_for_status()


def refused(reply, code="label_name_used"):
    assert (reply.status_code, reply.json()["code"]) == (409, code), reply.text
    return reply.json()


@pytest.mark.parametrize("way", [[], ["정상"], ["정상", "합격"]], ids=["directly", "by another name", "by two names"])
def test_the_good_label_never_takes_the_name_of_its_twin(twins, way):
    client, _, base, project = twins
    assert read(project) == START
    rename(client, base, TWIN, "x").raise_for_status()
    now = GOOD
    for name in way:
        rename(client, base, now, name).raise_for_status()
        now = name

    refused(rename(client, base, now, TWIN))

    assert read(project) == START
    rename(client, base, "x", TWIN).raise_for_status() if way else None  # The twin takes its own name back.
    assert read(project) == START


@pytest.mark.parametrize("renamed", [False, True])
def test_nor_after_the_twin_was_deleted(twins, renamed):
    client, pid, base, project = twins
    if renamed:
        for label, name in ((TWIN, "x"), (GOOD, "정상"), ("x", TWIN), ("정상", GOOD)):
            assert rename(client, base, label, name).status_code == (409 if label == "정상" else 200)
        rename(client, base, TWIN, "x").raise_for_status()
        rename(client, base, "정상", GOOD).raise_for_status()
        delete_as = "x"
    else:
        delete_as = TWIN
    empty(client, pid, delete_as)
    delete(client, base, delete_as).raise_for_status()
    assert read(project) == START

    refused(rename(client, base, GOOD, TWIN))
    rename(client, base, GOOD, "정상").raise_for_status()
    refused(rename(client, base, "정상", TWIN))
    client.patch(base, headers=seen(client, base), json=dict(normalLabel="정상")).raise_for_status()  # Approved again: its own earlier names only.

    assert store.normal_names(store.read_state(project)) == ["정상", GOOD]
    assert read(project) == START
    rename(client, base, "정상", GOOD).raise_for_status()


def test_a_label_takes_its_own_name_back_in_another_spelling(twins):
    """No twin here: the label that is called 금 now was Crack."""
    client, _, base, project = twins
    for old, new in ((CRACK, "Crack"), ("Crack", "금"), ("금", "CRACK"), ("CRACK", "금"), ("금", CRACK)):
        rename(client, base, old, new).raise_for_status()
        assert read(project) == START


@pytest.mark.parametrize("path", ["/photos/reindex-preview", "/photos/reindex"])
def test_a_folder_with_the_name_of_the_twin_is_not_the_good_one(twins, path):
    client, pid, base, project = twins
    rename(client, base, TWIN, "x").raise_for_status()
    before = photos(client, pid)["counts"]["labels"]
    folder = store.photos_dir(project) / TWIN
    folder.mkdir()
    (folder / "new.png").write_bytes(png(dot=900))

    reply = refused(client.post(base + path), "label_source_name_used")

    assert reply["details"]["names"] == [dict(name=TWIN, label="x")]
    assert reply["message"] == (f"사진 폴더 ‘{TWIN}’은(는) 이름표 ‘x’의 이전 이름이므로 ‘x’(으)로 바꾼 뒤 재색인을 다시 선택하십시오.")
    assert photos(client, pid)["counts"]["labels"] == before
    folder.rename(store.photos_dir(project) / "x")
    assert client.post(base + path).status_code == 200


def test_nor_is_a_folder_of_an_import(twins):
    client, pid, base, project = twins
    rename(client, base, TWIN, "x").raise_for_status()
    before = photos(client, pid)["counts"]["labels"]

    def deliver(*labels):
        files, data = folder_drop(labels=labels, per_label=1, offset=900)
        return client.post(base + "/imports", files=files, data=data)

    reply = refused(deliver(TWIN), "label_source_name_used")
    assert reply["details"]["names"] == [dict(name=TWIN, label="x")]
    refused(deliver(GOOD, TWIN), "label_source_name_used")
    assert photos(client, pid)["counts"]["labels"] == before and read(project) == START
    for name in (GOOD, "x"):
        assert wait(client, pid, deliver(name).raise_for_status().json()["id"])["state"] == "done"
    assert photos(client, pid)["counts"]["labels"] == {name: n + (name in (GOOD, "x")) for name, n in before.items()}


def test_an_excluded_photo_of_a_deleted_twin_does_not_return_as_a_good_one(twins):
    client, pid, base, project = twins
    of_twin = [row["id"] for row in photos(client, pid)["items"] if row["label"] == TWIN]
    client.post(base + "/photos/exclude", json=dict(ids=of_twin)).raise_for_status()
    delete(client, base, TWIN).raise_for_status()

    denied = client.post(base + "/photos/restore", json=dict(ids=of_twin))
    refused(denied, "label_source_name_used")
    assert TWIN in denied.json()["message"]
    state = store.read_state(project)
    assert set(of_twin).isdisjoint(state["photos"]) and store.normal_label(state) == GOOD
    assert client.get(base + "/photos/excluded").json()["total"] == len(of_twin)


def test_a_deleted_good_label_keeps_its_name_when_the_twin_takes_its_last_one(twins):
    """The acts of the examiner's sequence 34, in their order. The deleted label is the approved one here."""
    client, pid, base, project = twins

    def typed(name):
        photo = photos(client, pid)["items"][0]
        relabel(client, pid, photo, name).raise_for_status()

    def delivered(name, offset):
        files, data = folder_drop(labels=(name,), per_label=1, offset=offset)
        assert wait(client, pid, client.post(base + "/imports", files=files, data=data).raise_for_status().json()["id"])["state"] == "done"

    refused(rename(client, base, GOOD, TWIN), "label_exists")
    typed(unicodedata.normalize("NFD", "정상"))
    rename(client, base, GOOD, "x").raise_for_status()
    empty(client, pid, "x")
    delete(client, base, "x").raise_for_status()
    delivered("Fine", 700)
    rename(client, base, TWIN, "x").raise_for_status()  # The twin has the last name of the deleted label now.
    delivered("새것", 800)

    refused(rename(client, base, "x", GOOD))

    client.patch(base, headers=seen(client, base), json=dict(normalLabel="x", unsettledMisses=0)).raise_for_status()
    state = store.read_state(project)
    assert verdict.project_normal_classes([GOOD, TWIN, CRACK], state) == {TWIN}  # Approved now: its own name, not the other.


@pytest.mark.parametrize("seed", range(24))
def test_no_sequence_of_acts_changes_a_role_by_a_name_alone(twins, seed):
    """Sixteen random acts. After each the good classes of the model are the names that the approved label itself had. One of
    the acts gives the last name of a deleted label to another label, which then asks for an earlier name of the deleted."""
    client, pid, base, project = twins
    rng = random.Random(seed)
    now, had, good, fresh, last = {0: GOOD, 1: TWIN, 2: CRACK}, {0: {GOOD}, 1: {TWIN}, 2: {CRACK}}, 0, itertools.count(3), {}
    pool = [GOOD, TWIN, "정상", unicodedata.normalize("NFD", "정상"), "x", "Fine", "fine"]
    done = []

    def renamed(who, name):
        reply = rename(client, base, now[who], name)
        if reply.status_code == 200:
            now[who] = name
            had[who].add(name)
            for other in [k for k in last if last[k] == name]:
                last.pop(other)  # Another label is called this now, so a new label of this name is not the deleted one.
        return reply

    def emptied(who):
        state = store.read_state(project)
        if ids := [photo for photo, row in state["photos"].items() if row["label"] == now[who]]:
            move_photos(client, pid, ids, now[2])

    acts = ["rename"] * 5 + ["delete", "create", "good", "empty", "retire", "reuse", "reuse"]
    for _ in range(16):
        act, who, name = rng.choice(acts), rng.choice(list(now)), rng.choice(pool)
        reply = None
        if act == "rename":
            reply = renamed(who, name)
        elif act == "reuse":
            if free := [k for k in last if last[k] not in now.values()]:
                other = rng.choice(free)
                reply = renamed(who, last[other])
                if reply.status_code == 200:  # Five of the 24 seeds come here.
                    for known in had[other] & {GOOD, TWIN}:  # The model knows these for the deleted label.
                        assert rename(client, base, now[who], known).status_code == 409, done
        elif act == "empty" and who != 2:
            emptied(who)
        elif act in ("delete", "retire") and who != 2:
            if act == "retire":  # As a person does it: another name first, then its photos away.
                renamed(who, name)
                emptied(who)
            reply = delete(client, base, now[who])
            if reply.status_code == 200:
                last[who] = now.pop(who)
                good = None if good == who else good
        elif act == "create":
            reply = client.post(base + "/labels", json=dict(name=name))
            if reply.status_code == 201:
                back = [*(k for k in reversed(last) if last[k] == name), *(k for k in reversed(last) if store.same_label(last[k], name))]
                who = back[0] if back else next(fresh)
                last.pop(who, None)
                now[who] = name
                had.setdefault(who, set()).add(name)
        elif act == "good":
            reply = client.patch(base, headers=seen(client, base), json=dict(normalLabel=now[who]))
            if reply.status_code == 409 and reply.json()["code"] == "good_label_waiting":
                reply = client.patch(base, headers=seen(client, base), json=dict(normalLabel=now[who], unsettledMisses=reply.json()["details"]["unsettledMisses"]))
            good = who if reply.status_code == 200 else good
        done.append((act, who, name, reply is not None and reply.status_code))
        state = store.read_state(project)
        assert set(store.all_labels(state)) == set(now.values()), done
        expected = {name for name in (GOOD, TWIN, CRACK) if good is not None and name in had[good]}
        assert verdict.project_normal_classes([GOOD, TWIN, CRACK], state) == expected, (good, done)


def test_the_log_of_a_project_without_twins_reads_as_before():
    state = dict(labels=["Fine", "금"], photos={}, labelRenames=[["fine", None], [None, "Fine"], ["균열", "금"]], normal_label="Fine")
    assert label_names.names_of(state, "Fine") == ["Fine", "fine"] and label_names.names_of(state, "금") == ["금", "균열"]
    assert label_names.folded(state, "FINE") == "Fine" and label_names.folded(state, "새것") == "새것"
