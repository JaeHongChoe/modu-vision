"""Checks across the December 29 merges. Only the observed wrong answer is an expected failure."""
import hashlib
import json
import unicodedata

import pytest

from backend.api.v2 import designation, store, verdict
from backend.engine.getitune_runtime import Classifier
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import GOOD, MODEL, site  # noqa: F401


class UntrainedTwinMissed(AssertionError):
    pass


def _three_classes(place):
    from backend.api.v2 import model_manifests

    place.train(engine="frozen_classifier", recipe="frozen_resnet18", pretrained=True, targetReviewShare=.1,
                passGate=dict(cutoff=.91, normalClass=GOOD, trainingDefectGroups=44, allowedTrainingMisses=0,
                              trainingMissTarget=.05, cutoffMethod="above_every_training_defect"))
    # The training route copies the input orientation into the job as well as the manifest.
    with store.edit_job(place.project, MODEL) as entry:
        manifest = model_manifests.read(place.project, entry["manifestDigest"])
        assert manifest[model_manifests.PIXELS] == model_manifests.UPRIGHT
        entry[model_manifests.PIXELS] = manifest[model_manifests.PIXELS]


def _predict(place, monkeypatch, picture):
    monkeypatch.setattr(Classifier, "predict", lambda *_: (GOOD, 1.))
    reply = place.api.post(f"{place.base}/models/{MODEL}/predict", files=dict(file=("part.png", picture, "image/png")))
    answer = reply.raise_for_status().json()
    if answer["verdict"] == "OK":
        assert designation.operating_criterion(place.project, place.state(), MODEL)["rule"] == "stored_evaluation"
    return answer["verdict"]


@pytest.mark.usefixtures("opened_release")
def test_unlearned_defect_with_the_good_labels_other_spelling(site, monkeypatch):  # noqa: F811
    place = site(GOOD)
    _three_classes(place)
    assert _predict(place, monkeypatch, place.picture()) == "OK"
    twin = unicodedata.normalize("NFD", GOOD)
    assert GOOD != twin
    # An older catalogue has both spellings. Its fourth label first has a photo after training.
    picture, pid = place.picture(), "p_" + "f" * 32
    with store.transaction(place.project) as state:
        state["labels"].append(twin)
        photo = dict(file="extra.png", name="extra.png", label=None, split=None, width=64, height=64,
                     added_at=2000., revision=1, sha256=hashlib.sha256(picture).hexdigest())
        store.photo_path(place.project, photo).parent.mkdir(parents=True, exist_ok=True)
        store.photo_path(place.project, photo).write_bytes(picture)
        state["photos"][pid] = photo
    assert twin not in place.state()["photoLabels"]
    place.api.patch(f"{place.base}/photos/{pid}", json=dict(
        revision=1, label=twin, expectedNormal=False)).raise_for_status()
    state = place.state()
    assert twin in state["photoLabels"]
    assert state["activeModelId"] == MODEL and not state.get("normalLabelRequired")
    assert verdict.project_normal_classes([GOOD, twin], state) == {GOOD}
    answer = _predict(place, monkeypatch, picture)
    if answer == "OK" and designation.unlearned(place.project, state, MODEL) is None:
        raise UntrainedTwinMissed(answer)
    assert answer == "REVIEW"


class GoodBecameDefect(AssertionError):
    pass


@pytest.mark.usefixtures("opened_release")
def test_test_photo_relabelled_to_existing_twin(site, monkeypatch):  # noqa: F811
    from backend.api.v2 import model_manifests

    place = site(GOOD)
    twin = unicodedata.normalize("NFD", GOOD)
    with store.transaction(place.project) as state:
        state["labels"].append(twin)
    _three_classes(place)
    assert _predict(place, monkeypatch, place.picture()) == "OK"
    before = place.state()
    pid, row = next((pid, p) for pid, p in before["photos"].items() if p["label"] == GOOD and p["split"] == "test")
    assert model_manifests.input_change(before, before["jobs"][MODEL]) is None
    place.api.patch(f"{place.base}/photos/{pid}", json=dict(
        revision=row["revision"], label=twin, expectedNormal=False)).raise_for_status()
    after = place.state()
    assert after["photos"][pid]["label"] == twin
    assert verdict.project_normal_classes([GOOD, twin], after) == {GOOD}
    picture = store.photo_path(place.project, after["photos"][pid]).read_bytes()
    answer = _predict(place, monkeypatch, picture)
    if model_manifests.input_change(after, after["jobs"][MODEL]) is None and answer == "OK":
        raise GoodBecameDefect(answer)
    assert answer == "REVIEW"


class DamagedCountReopens(AssertionError):
    pass


@pytest.mark.usefixtures("opened_release")
def test_one_bit_in_kept_difference_count(site, monkeypatch):  # noqa: F811
    from backend.api.v2 import input_answers, model_manifests, photo_pages

    place = site(GOOD)
    _three_classes(place)
    assert _predict(place, monkeypatch, place.picture()) == "OK"
    before = place.state()
    digest = before["jobs"][MODEL]["manifestDigest"]
    pid, row = next((pid, p) for pid, p in before["photos"].items() if p["label"] == GOOD and p["split"] == "test")
    place.api.patch(f"{place.base}/photos/{pid}", json=dict(
        revision=row["revision"], label="균열")).raise_for_status()
    assert place.state()["evaluationInputs"][digest] == dict(change="labels", photos=1)
    picture = store.photo_path(place.project, place.state()["photos"][pid]).read_bytes()
    assert _predict(place, monkeypatch, picture) == "REVIEW"
    with photo_pages.connection(place.project) as db:
        raw, = db.execute("SELECT body FROM photo_answers WHERE name=?", (input_answers.BASE,)).fetchone()
        kept = json.loads(raw)
        assert kept["tallies"][digest]["tally"] == [0, 0, 0, 1]
        broken = raw.replace('"tally": [0, 0, 0, 1]', '"tally": [0, 0, 0, 0]', 1)
        assert sum(a != b for a, b in zip(raw, broken, strict=True)) == 1
        db.execute("UPDATE photo_answers SET body=? WHERE name=?", (broken, input_answers.BASE))
    other = place.scratches()[0]["id"]
    with store.transaction(place.project, few=True) as state:
        state["photos"][other]["revision"] += 1
    saved = place.state()
    assert saved["photos"][pid]["label"] == "균열"
    answer = _predict(place, monkeypatch, picture)
    full = dict(saved)
    with photo_pages.connection(place.project) as db:
        model_manifests.compare_inputs(place.project, full, db)
    assert full["evaluationInputs"][digest] == dict(change="labels", photos=1)
    if model_manifests.input_change(saved, saved["jobs"][MODEL]) is None and answer == "OK":
        raise DamagedCountReopens(answer)
    assert answer == "REVIEW"


class OldProjectAddress(AssertionError):
    pass


def test_creation_key_after_deletion_reuses_the_old_address(tmp_path):
    from backend.tests.test_one_press_one_thing_2026_12_29 import client

    api = client(tmp_path / "projects")
    path = "/api/v2/projects"
    headers = {"Idempotency-Key": "project-1"}
    first = api.post(path, headers=headers, json=dict(name="첫 검사")).raise_for_status().json()
    old = f"{path}/{first['id']}"
    assert api.delete(old).raise_for_status().json()["complete"]
    again = api.post(path, headers=headers, json=dict(name="다음 검사"))
    if again.status_code in (409, 410):
        return
    second = again.raise_for_status().json()
    assert second["name"] == "다음 검사"
    if first["id"] != second["id"]:
        return
    current = api.get(old)
    if current.status_code == 503 and current.json().get("code") == "project_file_unavailable":
        locations = api.app.state.context_registry.registered_folders(first["id"])
        assert len(locations) == 2 and sum(path.exists() for path in locations) == 1
        raise OldProjectAddress((first["id"], second["id"], current.status_code))
    assert current.raise_for_status().json()["name"] == "다음 검사"


class DeletedProjectReturns(AssertionError):
    pass


def test_delayed_project_retry_after_removal(tmp_path):
    from backend.tests.test_one_press_one_thing_2026_12_29 import client

    api = client(tmp_path / "projects")
    path = "/api/v2/projects"
    post = dict(headers={"Idempotency-Key": "project-2"}, json=dict(name="첫 검사"))
    first = api.post(path, **post).raise_for_status().json()
    old = f"{path}/{first['id']}"
    api.post(old + "/labels", json=dict(name="삭제 전")).raise_for_status()
    assert api.delete(old).raise_for_status().json()["complete"]
    replay = api.post(path, **post)
    if replay.status_code in (404, 409, 410):
        return
    assert replay.raise_for_status().json()["id"] == first["id"]
    late = api.post(old + "/labels", json=dict(name="옛 화면"))
    if late.is_success:
        current = api.get(old).raise_for_status().json()
        assert current["labels"] == ["옛 화면"]
        raise DeletedProjectReturns(first["id"])


class DeletedReferenceReturns(AssertionError):
    pass


def test_delayed_reference_retry_after_removal(site):  # noqa: F811
    place = site(GOOD)
    root = place.base + "/defect-book"
    body = dict(photoId=place.scratches()[0]["id"], kind="defect", caption="기준")

    def send():
        return place.api.post(root + "/classes/references", params=dict(cls="긁힘"),
                              headers={"Idempotency-Key": "reference-1"}, json=body)

    def refs(book):
        return [r["id"] for c in book["classes"] for r in c["references"]]

    original, = refs(send().raise_for_status().json())
    assert send().raise_for_status().json()["idempotentReplay"]
    assert not refs(place.api.delete(root + "/references/" + original).raise_for_status().json())
    retry = send()
    if retry.is_success:
        now = refs(place.api.get(root).raise_for_status().json())
        if now and original not in now:
            raise DeletedReferenceReturns(now)
    else:
        assert retry.status_code in (404, 409, 410)


class OtherPersonsImport(AssertionError):
    pass


def test_import_numbers_are_per_person(tmp_path):
    from backend.tests.label_save_sequences import Site
    from backend.tests.test_api_v2 import folder_drop

    place = Site(tmp_path, "classification", 3)

    def send(api, offset):
        files, data = folder_drop(per_label=1, offset=offset)
        return api.post(place.base + "/imports", files=files, data=data, headers={"Idempotency-Key": "drop-1"})

    first = send(place.api, 110).raise_for_status().json()
    assert send(place.api, 110).raise_for_status().json()["id"] == first["id"]
    second = send(place.member, 120)
    if second.status_code == 409 and second.json()["code"] == "idempotency_conflict":
        raise OtherPersonsImport(first["id"])
    assert second.raise_for_status().json()["id"] != first["id"]


def test_locked_run_is_not_a_permanent_refusal(tmp_path):
    import sqlite3
    from contextlib import closing

    from backend.api.v2 import decision_records, pass_stops, record_recovery

    project = dict(id="p", project_dir=str(tmp_path))
    directory = store.v2_dir(project)
    run = "b" * 32
    root = directory / "inspections" / run
    root.mkdir(parents=True)
    with closing(sqlite3.connect(root / "run.sqlite")) as writer, decision_records.connection(directory) as ledger:
        writer.execute("CREATE TABLE photos(id INTEGER PRIMARY KEY)")
        writer.commit()
        assert pass_stops.Stops(project, {}, ledger).inspection(run) is None
        writer.execute("BEGIN EXCLUSIVE")
        during = pass_stops.Stops(project, {}, ledger)
        assert during.inspection(run) == record_recovery.UNAVAILABLE
        writer.rollback()
        assert not during.asked_again({}, ledger)
        assert pass_stops.Stops(project, {}, ledger).inspection(run) is None


def test_return_keeps_the_catalogue_separate_from_linked_originals(tmp_path):
    import io
    import os
    import sqlite3
    from contextlib import closing

    from backend import upgrade_return

    data = tmp_path / "data"
    project = data / "projects" / "sample"
    (project / "v2").mkdir(parents=True)
    path = project / "v2" / "catalog.sqlite"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE meta(id INTEGER PRIMARY KEY, body TEXT)")
        db.execute("INSERT INTO meta VALUES(1, '{}')")
    original = project / "image.png"
    from backend.tests.test_api_v2 import png
    original.write_bytes(png())
    os.link(original, project / "train.png")
    upgrade_return.refuse_foreign(data)
    kept = data / upgrade_return.KEPT / "data"
    kept.mkdir(parents=True)
    upgrade_return._keep_tree(data / "projects", kept / "projects", data, io.StringIO())
    upgrade_return.refuse_foreign(data, kept)
    assert original.samefile(kept / original.relative_to(data))
    assert not path.samefile(kept / path.relative_to(data))
    assert path.read_bytes() == (kept / path.relative_to(data)).read_bytes()
