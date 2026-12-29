"""What decides a pass after three merges. The first cases are those of ``docs/rebuild/crosscheck-merge-proof-2026-12-29.md``;
the others belong to its repair."""
import hashlib
import io
import json
from pathlib import Path

import pytest
from PIL import Image

from backend.api.v2 import designation, duplicate_labels, evidence_units, model_manifests, report_cover, store
from backend.engine.getitune_runtime import Classifier
from backend.tests.evaluation_record import measured_files
from backend.tests.stored_result_models import DEFECTS, HARMED, WHOLE, two  # noqa: F401
from backend.tests.test_api_v2 import png, server  # noqa: F401
from backend.tests.test_earlier_good_name_by_a_photo_2026_12_26 import OLD, SCRATCH, site  # noqa: F401
from backend.tests.test_line_prerequisites_2026_12_22 import infer, line_key

TASKS = ("classification", "detection", "segmentation")


def learned_photo(project, task, **extra):
    """One defect that the model learned from, beside its test photos, and the training record that says so."""
    data = png(dot=60)
    pid = f"p_{999:032x}"
    with store.transaction(project) as state:
        photo = dict(next(iter(state["photos"].values())), file="learned.png", name="learned.png", split="train",
                     sha256=hashlib.sha256(data).hexdigest(), added_at=900., **extra)
        path = store.photo_path(project, photo)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        state["photos"][pid] = photo
    freeze_again(project)
    return pid


def freeze_again(project):
    with store.transaction(project) as state:
        state["jobs"][WHOLE]["manifestDigest"] = model_manifests.freeze(project, state, {})
        state["frozenTrainingSplits"] = {p["sha256"]: p["split"] for p in state["photos"].values()}


def criterion(project):
    state = store.read_state(project)
    return designation.model_criterion(project, state, WHOLE, designation.stored_pass_facts(project, state, WHOLE))


def trained(two, task, **extra):  # noqa: F811
    client, base, project = two(task, frozen=False, with_test=task != "classification")
    learned = learned_photo(project, task, **extra)
    client.get(f"{base}/models/{WHOLE}/results").raise_for_status()
    return client, base, project, learned


def test_photo(project):
    return next(pid for pid, p in store.read_state(project)["photos"].items() if p["split"] == "test")


test_photo.__test__ = False


@pytest.mark.parametrize("task", TASKS)
def test_the_stand_in_opens_the_pass(two, task):  # noqa: F811
    _, _, project, _ = trained(two, task)
    now = criterion(project)
    assert now["rule"] == "stored_evaluation" and now["facts"]["defects"] == DEFECTS, now


@pytest.mark.parametrize("task", TASKS)
def test_a_part_key_that_ties_a_test_photo_to_a_learned_one_ends_its_evidence(two, task):  # noqa: F811
    client, base, project, learned = trained(two, task)
    for pid in (learned, test_photo(project)):
        client.patch(f"{base}/photos/{pid}", json=dict(groupKey="part-1")).raise_for_status()
    now = criterion(project)
    assert now["rule"] != "stored_evaluation", now["certification"]


@pytest.mark.parametrize("task", TASKS)
def test_thirty_photos_of_one_part_are_not_thirty_defects(two, task):  # noqa: F811
    client, base, project = two(task, frozen=False, with_test=task != "classification")
    with store.transaction(project) as state:
        for photo in [p for p in state["photos"].values() if p["split"] == "test"][:DEFECTS]:
            photo["groupKey"] = "part-1"
    freeze_again(project)
    client.get(f"{base}/models/{WHOLE}/results").raise_for_status()
    now = criterion(project)
    assert now["rule"] != "stored_evaluation", now["certification"]


def test_a_defect_missed_in_validation_closes_a_classifier_too(two):  # noqa: F811
    client, base, project, _ = trained(two, "classification")
    root = Path(project["models_dir"]) / WHOLE
    rows = json.loads((root / "validation_scores.json").read_text())
    truth, _, _ = rows[0]
    assert truth == "NG"
    rows[0] = [truth, "OK", .99]
    text = json.dumps(rows)
    (root / "validation_scores.json").write_text(text)
    (root / "validation-scores-upright.json").write_text(json.dumps(dict(sha256=hashlib.sha256(text.encode()).hexdigest())))
    with store.edit_job(project, WHOLE) as entry:
        entry.update(measured_files(root))
    with store.transaction(project) as state:
        state["review_threshold"] = .6
    now = criterion(project)
    assert now["facts"]["defects"] == DEFECTS   # the test photos are as good as before
    assert now["rule"] != "stored_evaluation", now["certification"]


# ---------------------------------------------------------------- the repair

def key(client, base, value, *photos):
    for pid in photos:
        client.patch(f"{base}/photos/{pid}", json=dict(groupKey=value)).raise_for_status()


def tests_of(project, defect=True):
    photos = store.read_state(project)["photos"]
    return [pid for pid, p in photos.items() if p["split"] == "test"][:DEFECTS if defect else None]


tests_of.__test__ = False


def forecast(client, base):
    """The stored evidence and its condition. The stand-in of the classifier has no record of its good label: no evidence there."""
    shown = client.get(f"{base}/models/{WHOLE}/routing-forecast").raise_for_status().json()
    return shown["stored"], next(row for row in shown["progress"]["conditions"] if row["key"] == "stored_defects")


@pytest.mark.usefixtures("opened_release")   # how much evidence is still needed is told only then
@pytest.mark.parametrize("task", TASKS)
def test_a_project_without_a_part_key_keeps_every_number(two, task):  # noqa: F811
    client, base, project, _ = trained(two, task)
    now = criterion(project)
    assert now["certification"] == dict(met=True, cohort="test", reason=None, notice=None)
    assert not {"units", "leftOut", "leftOutNames"} & now["facts"].keys()
    assert store.metadata(project)[0][evidence_units.KEY][
        store.job_entry(project, WHOLE)["manifestDigest"]] == dict(groups=[], names=[])
    stored, condition = forecast(client, base)
    assert (condition["state"], condition["unit"], condition["has"]) == ("met", "photo", DEFECTS)
    if stored:
        assert (stored["defects"], stored["needed"], stored["units"], stored["leftOut"]) == (DEFECTS, 0, None, None)


@pytest.mark.usefixtures("opened_release")   # how much evidence is still needed is told only then
@pytest.mark.parametrize("task", TASKS)
def test_the_left_out_photo_is_named_and_a_key_that_is_taken_away_gives_it_back(two, task):  # noqa: F811
    client, base, project, learned = trained(two, task)
    tested = test_photo(project)
    before = criterion(project)
    key(client, base, "part-1", learned, tested)
    now = criterion(project)
    left = "학습하거나 모델을 선택할 때 쓴 사진과 같은 부품이거나 같은 사진인 시험 불량 1장(photo-0.png)은 독립 시험 불량으로 세지 않았습니다."
    assert (now["facts"]["defects"], now["facts"]["units"], now["facts"]["leftOut"]) == (DEFECTS, DEFECTS - 1, 1)
    assert now["certification"]["reason"] == "too_few" and now["certification"]["basis"] == left
    assert now["certification"]["notice"].startswith("독립 시험 불량은 29장이며 최소 30장이 필요합니다. ")
    assert left in report_cover.stored_line(now)
    stored, condition = forecast(client, base)
    assert (condition["state"], condition["unit"], condition["has"], condition["remaining"]) == ("unmet", "part", 29, 1)
    if stored:
        assert (stored["defects"], stored["units"], stored["leftOut"], stored["needed"], stored["met"]) == (30, 29, 1, 1, False)
    found = client.post(f"{base}/photo-search", json=dict(filter=dict(leftOut=WHOLE), withIds=True)).raise_for_status().json()
    assert found["matched"] == 1 and tested in json.dumps(found)
    key(client, base, None, tested)
    assert criterion(project) == before


@pytest.mark.parametrize("task", ["detection", "segmentation"])
def test_a_tie_with_a_validation_photo_counts_as_well(two, task):  # noqa: F811
    client, base, project, _ = trained(two, task)
    chosen = next(pid for pid, p in store.read_state(project)["photos"].items() if p["split"] == "val")
    key(client, base, "part-1", chosen, test_photo(project))
    now = criterion(project)
    assert now["rule"] == "held" and now["facts"]["leftOut"] == 1


def test_a_photo_that_became_a_defect_after_the_training_is_left_out_too(two):  # noqa: F811
    client, base, project, learned = trained(two, "classification")
    good = tests_of(project, defect=False)[DEFECTS]
    key(client, base, "part-1", learned, good)
    digest = store.job_entry(project, WHOLE)["manifestDigest"]
    assert store.metadata(project)[0][evidence_units.KEY][digest]["groups"] == []
    with store.transaction(project) as state:
        state["photos"][good]["label"] = "NG"
    group, = store.metadata(project)[0][evidence_units.KEY][digest]["groups"]
    assert group["photos"] == [good] and group["out"]


@pytest.mark.parametrize("task", TASKS)
def test_the_same_picture_under_two_names_is_found_after_an_update(two, task):  # noqa: F811
    client, base, project = two(task, frozen=False, with_test=task != "classification")
    tested = test_photo(project)
    state = store.read_state(project)
    with Image.open(store.photo_path(project, state["photos"][tested])) as image:
        again = io.BytesIO()
        image.save(again, format="PNG", compress_level=0)
    with store.transaction(project) as state:
        photo = dict(state["photos"][tested], file="again.png", name="again.png", split="train", added_at=900.,
                     sha256=hashlib.sha256(again.getvalue()).hexdigest())
        store.photo_path(project, photo).write_bytes(again.getvalue())
        state["photos"][f"p_{998:032x}"] = photo
        assert photo["sha256"] != state["photos"][tested]["sha256"]
    freeze_again(project)
    client.get(f"{base}/models/{WHOLE}/results").raise_for_status()
    assert criterion(project)["rule"] == "stored_evaluation"
    assert duplicate_labels.fill_pixel_hashes(project)
    now = criterion(project)
    assert now["rule"] == "held" and now["facts"]["leftOutNames"] == ["photo-0.png"]


@pytest.mark.parametrize("how", ["excluded", "deleted", "purged"])
def test_a_tie_outlives_the_photo_it_hangs_on(two, how):  # noqa: F811
    client, base, project, learned = trained(two, "segmentation")
    key(client, base, "part-1", learned, test_photo(project))
    if how == "deleted":
        client.delete(f"{base}/photos/{learned}").raise_for_status()
    else:
        client.post(f"{base}/photos/exclude", json=dict(ids=[learned])).raise_for_status()
        if how == "purged":
            client.post(f"{base}/photos/excluded/delete", json=dict(ids=[learned])).raise_for_status()
    assert learned not in store.read_state(project)["photos"]
    for _ in range(2):   # and the next write of the photos keeps it
        assert criterion(project)["facts"]["leftOut"] == 1
        with store.transaction(project):
            pass
    if how == "excluded":
        client.post(f"{base}/photos/restore", json=dict(ids=[learned])).raise_for_status()
        assert criterion(project)["facts"]["leftOut"] == 1
        key(client, base, None, learned)
        assert criterion(project)["rule"] == "stored_evaluation"


@pytest.mark.parametrize("task", ["segmentation", "detection"])
def test_a_unit_with_one_stopped_and_one_missed_photo_is_a_miss(two, task):  # noqa: F811
    client, base, project = two(task, with_test=True)
    with store.transaction(project) as state:
        state["activeModelId"] = HARMED   # it missed the first two defects of the test photos
    tests = tests_of(project)
    key(client, base, "part-1", tests[1], tests[2])
    state = store.read_state(project)
    now = designation.model_criterion(project, state, HARMED, designation.stored_pass_facts(project, state, HARMED))
    assert (now["facts"]["missed"], now["facts"]["units"]) == (2, DEFECTS - 1)
    assert now["rule"] == "held" and now["certification"]["reason"] == "missed"
    assert now["certification"]["notice"] == "독립 시험 불량 30장 중 놓친 불량 2장"


def test_a_miss_on_a_photo_that_is_left_out_still_closes(two):  # noqa: F811
    client, base, project = two("segmentation", with_test=True)
    learned = learned_photo(project, "segmentation")
    with store.transaction(project) as state:
        state["activeModelId"] = HARMED
        state["jobs"][HARMED]["manifestDigest"] = state["jobs"][WHOLE]["manifestDigest"]
    key(client, base, "part-1", learned, *tests_of(project)[:2])
    state = store.read_state(project)
    now = designation.model_criterion(project, state, HARMED, designation.stored_pass_facts(project, state, HARMED))
    assert (now["facts"]["leftOut"], now["facts"]["missed"], now["facts"]["units"]) == (2, 2, DEFECTS - 2)
    assert now["certification"]["reason"] == "missed"


@pytest.mark.usefixtures("opened_release")   # how much evidence is still needed is told only then
def test_the_sentence_names_photos_and_parts(two):  # noqa: F811
    client, base, project, _ = trained(two, "classification")
    key(client, base, "part-1", *tests_of(project))
    now = criterion(project)
    assert now["certification"]["notice"] == (
        "독립 시험 불량은 30장이며 같은 부품을 한 번씩 세면 1건입니다. 최소 30건이 필요합니다. "
        "시험 사진은 앞으로 추가해 이름표를 확인한 사진으로 채웁니다. "
        "서로 다른 부품의 시험 불량이 30건 이상 모인 뒤 새로 학습해 주십시오.")
    assert report_cover.stored_bar(now).text == "독립 불량 1 / 30건"


@pytest.mark.parametrize("line", [None, .55])
def test_the_validation_miss_follows_the_pass_line(two, line):  # noqa: F811
    client, base, project, _ = trained(two, "classification")
    root = Path(project["models_dir"]) / WHOLE
    rows = json.loads((root / "validation_scores.json").read_text())
    rows[0] = [rows[0][0], "OK", .8]
    text = json.dumps(rows)
    (root / "validation_scores.json").write_text(text)
    (root / "validation-scores-upright.json").write_text(json.dumps(dict(sha256=hashlib.sha256(text.encode()).hexdigest())))
    if line:
        meta = json.loads((root / "model_meta.json").read_text())
        (root / "model_meta.json").write_text(json.dumps(dict(meta, passGate=dict(cutoff=line, normalClass="OK"))))
    with store.edit_job(project, WHOLE) as entry:
        entry.update(measured_files(root))

    def at(threshold):
        with store.transaction(project) as state:
            state["review_threshold"] = threshold
        return criterion(project)
    closed = at(.6)
    assert closed["facts"]["selectionMissed"] == 1 and closed["certification"]["reason"] == "missed"
    assert closed["certification"]["notice"] == "모델 선택에 쓴 검증 사진 중 놓친 불량 1장"
    assert at(.9)["rule"] == "stored_evaluation"
    assert at(.6)["rule"] == "held"


@pytest.mark.usefixtures("opened_release")
def test_a_key_that_was_refused_stays_refused_after_the_label_is_gone(site, monkeypatch, line_passes):  # noqa: F811
    place = site(OLD)
    place.train()
    monkeypatch.setattr(Classifier, "predict", lambda *_: (OLD, .99))
    api, base = place.api, place.base
    line, picture = line_key(api, base, "검사"), place.picture()
    api.post(base + "/labels", json=dict(name="찍힘")).raise_for_status()

    def ask(request, data):
        answer = infer(api, base, line, data, request=request).raise_for_status().json()
        return answer["verdict"], answer["reasons"]
    assert ask("first", picture)[0] == "합격"
    place.move("찍힘")
    refused = ("재검", ["label_added_after_training"])
    assert ask("first", picture) == refused
    with store.transaction(place.project) as state:
        for photo in state["photos"].values():
            if photo["label"] == "찍힘":
                photo["label"] = SCRATCH
        state["labels"] = [name for name in state["labels"] if name != "찍힘"]
    assert ask("first", picture) == refused
    assert ask("new", place.picture())[0] == "합격"
