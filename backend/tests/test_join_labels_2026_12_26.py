"""The same label, frozen input and review rules apply on both sides of a label change."""
import json

import httpx
import pytest

from backend.api.v2 import (
    approval_revision, automatic_training, designation, inspection_region, missed_evidence, model_manifests,
    photo_pages, store, training_options, verdict,
)
from backend.tests.test_api_v2 import move_photos, photos
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import CRACK, DOORS, GOOD, OLD, SCRATCH, said, site  # noqa: F401
from backend.tests.test_label_requests import ask, missed, team  # noqa: F401
from backend.tests.test_missed_evidence import confirm, freeze


def test_an_assistant_card_can_read_an_unmigrated_miss_without_preserving_an_original(missed, monkeypatch):
    _, _, _, _, project, row = missed
    state = store.read_state(project)
    # A catalogue before the first migration. The card gets an in-memory catalogue.
    store.state_file(project).write_text(json.dumps(state), encoding="utf-8")
    (store.v2_dir(project) / "catalog.sqlite").rename(store.v2_dir(project) / "saved.sqlite")
    monkeypatch.setattr(model_manifests, "preserve", lambda *_: pytest.fail("preview copied an original"))
    with approval_revision.scope("ask_label_confirmation", {}, preview=True):
        read = store.preview_state(project)
        assert missed_evidence.load(project, read).of(row["id"], read["photos"][row["id"]])
    assert not (store.v2_dir(project) / "catalog.sqlite").exists()


def test_a_frozen_region_survives_when_the_only_test_photo_is_a_carried_miss(missed):
    _, api, _, base, project, row = missed
    freeze(project)
    api.delete(base + "/photos/" + row["id"]).raise_for_status()
    state = store.read_state(project)
    carried = missed_evidence.left_out(project, state)
    assert carried[row["id"]]["split"] == "test"
    for photo in state["photos"].values():
        photo["split"] = "val"
    region = dict(include=[dict(kind="rect", points=[[0, 0], [.5, 1]])], outside="mask", exclude=[])
    state[inspection_region.KEY] = region
    state["photos"].update(carried)
    digest = model_manifests.freeze(project, state, {})
    source = model_manifests.directory(project, digest) / "photos"
    frozen = model_manifests.read(project, digest)["state"]
    assert inspection_region.training_state(frozen)[inspection_region.KEY] == region
    assert missed_evidence.flag(frozen["photos"][row["id"]], "carried")
    selected = automatic_training.evaluation_rows(project, dict(manifestDigest=digest, frozenSource=str(source)))
    assert len(selected) == len(state["photos"]) - 1 and all(split == "val" for _, _, split in selected)


@pytest.mark.parametrize("classes", [["불량"], ["Fine", "정상", "불량"]])
def test_a_cached_reevaluation_without_one_good_class_sends_a_recorded_miss_to_review(tmp_path, monkeypatch, classes):
    from backend.engine import getitune_runtime

    project = dict(task="classification", models_dir=str(tmp_path))
    row = dict(photoId="p", truth="불량", prediction=classes[0], confidence=.99)
    result = dict(split="test", readUpright=True, predictionRows=[row], confusion=dict(labels=classes))
    state = dict(normal_label="정상", normal_aliases=["Fine"], labels=["정상", "불량"],
                 photos={"p": dict(label="불량", split="test", recordedMiss={"carried": True})},
                 jobs={"m": dict(evaluation=result)})
    monkeypatch.setattr(inspection_region, "same_as_training", lambda *_: True)
    monkeypatch.setattr(getitune_runtime, "classifier", lambda *_: None)
    # The names above are today's, as in routes._reevaluate. A comparison uses the frozen training names.
    score, = training_options._score(None, project, ["m"], "test", state)["models"]
    call, = score["photos"]
    assert score["review"] == 1 and call["verdict"] == call["modelVerdict"] == "REVIEW"
    assert score["missed"] is None and call["missed"] is None and score["foreignGood"] is True


def assert_defect(state, name, *remaining):
    assert store.normal_label(state) == "정상" and store.normal_names(state) == ["정상", *remaining]
    normal = verdict.project_normal_classes(["Fine", "정상"], state)
    assert verdict.one_good_class(state, normal) and verdict.verdict("Fine", .99, normal) == "NG"
    assert any(p["label"] == name for p in state["photos"].values())


@pytest.mark.parametrize("name", ["Fine", "FINE"])
def test_new_copy_cannot_restore_a_recorded_defect_under_a_good_alias(missed, name):
    _, api, pid, base, project, row = missed
    photo = store.read_state(project)["photos"][row["id"]]
    data = store.photo_path(project, photo).read_bytes()
    api.delete(base + "/photos/" + row["id"]).raise_for_status()
    # A result made before the catalogue kept the rename history.
    with store.transaction(project) as state:
        state.update(normal_label="정상", normal_aliases=["Fine"], labels=["정상", "NG"])
    with photo_pages.connection(project) as db:
        truth, = db.execute("select body from missed_truths").fetchone()
        db.execute("drop trigger missed_truths_update")
        db.execute("update missed_truths set body=?", (json.dumps(dict(json.loads(truth), label=name)),))
    sent = api.post(base + "/imports", files={"files": ("copy.png", data)}, data={"label": "정상"})
    assert (sent.status_code, sent.json()["code"]) == (409, "label_name_used"), sent.text
    assert name in sent.json()["message"]
    state = store.read_state(project)
    assert store.normal_names(state) == ["정상", "Fine"] and row["id"] not in state["photos"]
    assert missed_evidence.load(project, state).unsettled()


@pytest.mark.parametrize("withdraw", [True, False])
def test_a_request_can_only_use_a_label_in_the_catalogue_and_never_restores_an_alias(missed, withdraw):
    app, api, pid, base, project, _ = missed
    for old, new in [("OK", "Fine"), ("Fine", "정상")]:
        api.patch(base + "/labels", params=dict(label=old), json=dict(name=new)).raise_for_status()
    row = next(p for p in photos(api, pid)["items"] if p["label"] == "정상")
    proposal = dict(kind="label", label="FINE")
    assert ask(api, base, row, proposal).json()["code"] == "label_missing"
    denied = api.post(base + "/labels", json=dict(name="Fine"))
    assert (denied.status_code, denied.json()["code"]) == (409, "label_name_used")
    with store.transaction(project) as state:  # A project left by an earlier version.
        state["labels"].append("Fine")
    assert designation.migrate(project)
    request, = ask(api, base, row, proposal).raise_for_status().json()["items"]
    if withdraw:
        api.post(f"{base}/label-requests/{request['id']}/withdraw", json={}).raise_for_status()
        assert store.read_state(project)["photos"][row["id"]]["label"] == "정상"
        assert store.normal_names(store.read_state(project)) == ["정상", "OK"]
    else:
        confirm(app, api, base, request)
        assert_defect(store.read_state(project), "Fine", "OK")


@pytest.mark.parametrize("name", ["Fine", "FINE"])
@pytest.mark.parametrize("mode", ["new", "attach", "pending"])
def test_exchange_refuses_an_earlier_name_before_it_becomes_a_defect(site, monkeypatch, name, mode):
    from backend.tests.test_v2_label_io_round_trip import add_photos, apply, preview

    place = site(OLD)
    place.rename(OLD, GOOD)
    project = place.project["id"]
    data = place.picture()
    if mode != "new":
        add_photos(place.api, project, [("copy.png", data)])
    entries = [(f"{name}/copy.png", data)]
    options = dict(format="folders", reviewed=mode != "pending", mapping={name: name})
    before = place.state()
    report = preview(place.api, project, entries, **options)
    denied = apply(place.api, project, options, report)
    assert denied.status_code == 409 and denied.json()["code"] in ("label_name_used", "label_source_name_used"), denied.text
    assert name in denied.json()["message"] and place.state()["photos"] == before["photos"]
    assert store.normal_names(place.state()) == [GOOD, OLD]
    assert (report["newPhotos"], report["attachedPhotos"]) == ((1, 0) if mode == "new" else (0, 1))
    if mode == "pending":
        with store.transaction(place.project) as state:
            pid, = [pid for pid, photo in state["photos"].items() if not photo.get("label")]
            state["photos"][pid]["pendingLabel"] = name
        answer = place.api.patch(f"{place.base}/photos/{pid}", json=dict(
            label=name, revision=place.state()["photos"][pid].get("revision", 0)))
        assert (answer.status_code, answer.json()["code"]) == (409, "label_name_used")
        assert place.state()["photos"][pid]["pendingLabel"] == name
    with store.transaction(place.project) as state:
        for photo in state["photos"].values():
            if photo.get("label") == SCRATCH:
                photo.update(storageFolder=store.photo_folder(photo), label=name)
    assert designation.migrate(place.project)
    assert_defect(place.state(), name)
    place.train()
    assert said(place, monkeypatch, name) == {name: dict.fromkeys(DOORS, "NG")}


@pytest.mark.parametrize("name", ["Fine", "FINE"])
def test_a_board_undo_cannot_reinstate_the_old_good_role(site, monkeypatch, name):
    place = site(OLD)
    place.rename(OLD, GOOD)
    with pytest.raises(httpx.HTTPStatusError) as error:
        place.move(name)
    assert error.value.response.json()["code"] == "label_name_used"
    with store.transaction(place.project) as state:
        for photo in state["photos"].values():
            if photo["label"] == SCRATCH:
                photo.update(storageFolder=store.photo_folder(photo), label=name)
    assert designation.migrate(place.project)
    assert_defect(place.state(), name)
    ids = [pid for pid, photo in place.state()["photos"].items() if photo["label"] == name]
    move_photos(place.api, place.project["id"], ids, CRACK).raise_for_status()
    revisions = {pid: place.state()["photos"][pid]["revision"] for pid in ids}
    answer = place.api.post(place.base + "/photos/move/undo", json=dict(revisions=revisions)).raise_for_status().json()
    assert not answer["changedSince"] and len(answer["items"]) == len(ids)
    assert_defect(place.state(), name)
    place.train()
    assert said(place, monkeypatch, name) == {name: dict.fromkeys(DOORS, "NG")}


def test_a_deleted_good_label_is_not_an_undo_target(site):
    place = site(OLD)
    ids = [pid for pid, photo in place.state()["photos"].items() if photo["label"] == OLD]
    move_photos(place.api, place.project["id"], ids, CRACK).raise_for_status()
    revisions = {pid: place.state()["photos"][pid]["revision"] for pid in ids}
    place.api.delete(place.base + "/labels", params=dict(label=OLD)).raise_for_status()
    answer = place.api.post(place.base + "/photos/move/undo", json=dict(revisions=revisions)).raise_for_status().json()
    assert set(answer["changedSince"]) == set(ids) and not answer["items"]
    assert store.normal_label(place.state()) is None and OLD not in store.all_labels(place.state())


def test_comparison_counts_a_carried_miss_equally_from_saved_and_fresh_answers(site, monkeypatch):
    from pathlib import Path
    from shutil import copytree
    from types import SimpleNamespace

    from PIL import Image

    from backend.engine.getitune_runtime import Classifier
    from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import MODEL

    place = site(GOOD)
    place.train(passGate=None)
    project, state = place.project, place.state()
    fresh = "job_fresh_answers"
    root = Path(project["models_dir"])
    copytree(root / MODEL, root / fresh)
    # The old defect name is good now. Only the recorded miss distinguishes it from a good photo.
    pid = next(key for key, photo in state["photos"].items() if photo["label"] == GOOD)
    state["photos"][pid]["recordedMiss"] = dict(carried=True, count=1, reason="removed")
    digest = model_manifests.freeze(project, state, {})
    with store.transaction(project) as live:
        saved = live["jobs"][MODEL]
        saved["manifestDigest"] = digest
        store.add_job(live, fresh, "training", last_state="done", manifestDigest=digest,
                      splitCounts=saved["splitCounts"])

    truth, seen = {}, []
    for photo in state["photos"].values():
        with Image.open(store.photo_path(project, photo)) as image:
            truth[image.convert("RGB").tobytes()] = photo["label"]

    def predict(self, image):
        seen.append(truth[image.convert("RGB").tobytes()])
        return seen[-1], .99

    monkeypatch.setattr(Classifier, "predict", predict)
    request = SimpleNamespace(app=place.api.app.state.core, state=SimpleNamespace(), headers={})
    result = training_options.compare(request, project, [MODEL, fresh])
    assert len(seen) == len(truth) == 50  # Only the second model had to answer.
    assert next(p for p in result["photos"] if p["id"] == pid)["defective"] is True
    kept, now = result["models"]
    passes = sum(label == GOOD for label in truth.values())   # each is confirmed by a person while passes are held
    assert passes
    counts = ("total", "missed", "falseRejects", "flaggedGood", "review", "wrong")
    assert [kept[k] for k in counts] == [now[k] for k in counts] == [50, 1, 0, 0, passes, 1]
    for score in (kept, now):
        assert (score["modelReview"], score["heldPasses"], score["recordedReview"]) == (0, passes, 0)
        assert [call["photoId"] for call in score["photos"] if call["missed"]] == [pid]


@pytest.mark.parametrize("first", [" ", "member ", 7, "admin"])
def test_second_check_is_offered_only_when_the_answer_counts(team, first):
    from backend.api.v2 import review_claims
    from backend.tests.test_api_v2 import imported
    from backend.tests.test_crosscheck_verdict import goodbad
    from backend.tests.test_label_requests import as_user, give_role

    app, api = team
    as_user(api, "admin")
    pid, base, project = goodbad(app.state.core, api, "둘째")
    imported(api, pid, per_label=2)
    give_role(app, api, base, "labeller")
    with store.transaction(project) as state:
        state["secondCheckPercent"] = 100
        for photo in state["photos"].values():
            photo["reviewedBy"] = first
    as_user(api, "member")
    rows = api.get(base + "/review").raise_for_status().json()["items"]
    answer = dict(who="member", action="agree", verdict="NG", decision="NG")
    counts = review_claims.consents(answer, first)
    assert counts == (first == "admin")
    assert sum(row["kind"] == "second" for row in rows) == (4 if counts else 0)
