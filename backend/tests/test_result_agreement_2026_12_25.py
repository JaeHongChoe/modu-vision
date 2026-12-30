"""A stored result whose parts do not tell the same is unknown, never a number (R262). A patch classification of an earlier
version stores no photo beside its rows: the frozen training input names them, and its misses are read like any other."""
import copy
import hashlib
import json

import pytest

from backend.tests.model_fixture import write_model
from backend.api.v2 import designation, missed_evidence, model_manifests, photo_pages, store
from backend.tests.stored_answers import classified, found_or_lost, lost_box
from backend.tests.stored_result_models import DEFECTS, FILES, GOOD, HARMED, WHOLE, harm, two  # noqa: F401
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_stored_misses_2026_12_24 import change_good


def unread(project):
    return missed_evidence.unreadable(project, HARMED, store.job_entry(project, HARMED))


def missed(client, base):
    facts = client.get(f"{base}/models/{HARMED}/results").raise_for_status().json()["evaluationFacts"]
    return facts and (facts["missed"], facts["defects"])


def by_the_stored_numbers(project):
    """Without the scores of its validation nothing is replayed: the pages show the stored evaluation."""
    folder = store.v2_dir(project).parent / "models" / HARMED
    (folder / "validation_scores.json").unlink(missing_ok=True)


def both(change):
    """The same damage in the evaluation and in the result frozen from it."""
    def damage(entry, root):
        for key in ("evaluation", "frozenResults"):
            change(entry[key])
    return damage


def no_miss_in_the_table(result):
    result.update(correct=result["total"])
    result["confusion"].update(cells=[[DEFECTS, 0], [0, GOOD]])


def nobody(result):
    for row in result["mistakes"]:
        row.pop("photoId", None)
        row.pop("photo", None)


# The four rows of the examiner: the table without the two misses, an empty or absent list, no photo, a class of its own.
CONTRADICTIONS = dict(
    table=no_miss_in_the_table, empty=lambda result: result.update(mistakes=[]), absent=lambda result: result.pop("mistakes"),
    photo=nobody, other_class=lambda result: [row.update(truth="긁힘") for row in result["mistakes"]])


@pytest.mark.parametrize("damage", CONTRADICTIONS)
@pytest.mark.parametrize("changed", [False, True], ids=["same good label", "another good label"])
def test_no_criterion_is_met_by_a_result_that_contradicts_itself(two, damage, changed):  # noqa: F811
    client, base, project = two("classification")
    by_the_stored_numbers(project)
    whole = copy.deepcopy(store.job_entry(project, HARMED))
    assert missed(client, base) == (2, DEFECTS)
    harm(project, both(CONTRADICTIONS[damage]))
    if changed:
        change_good(client, base, "NG")

    criterion = designation.operating_criterion(project, dict(store.read_state(project), activeModelId=HARMED), HARMED)

    assert unread(project) == ["training"] and missed(client, base) is None
    assert (criterion["rule"], criterion["facts"], criterion["reason"]) == ("held", None, designation.UNREAD_RESULTS)
    harm(project, lambda entry, root: entry.update(whole))  # Repaired: the number is back.
    assert unread(project) == [] and missed(client, base) == (2, GOOD + 2 if changed else DEFECTS)


@pytest.mark.parametrize("damage", CONTRADICTIONS)
def test_a_choice_of_a_result_that_contradicts_itself_asks_for_a_reason(two, damage):  # noqa: F811
    client, base, project = two("classification")
    by_the_stored_numbers(project)
    harm(project, both(CONTRADICTIONS[damage]))
    path = f"{base}/models/{HARMED}"

    preview = client.get(path + "/designation-preview").raise_for_status().json()
    asked = client.put(path + "/active", json=dict(expectedActiveModelId=WHOLE))

    assert (preview["candidate"], preview["warning"], preview["reasonRequired"]) == (None, "results_unreadable", True)
    assert (asked.status_code, asked.json()["code"]) == (422, "reason_required")


def in_file(name, change):
    def damage(entry, root):
        stored = json.loads((root / name).read_text(encoding="utf-8"))
        change(stored)
        (root / name).write_text(json.dumps(stored), encoding="utf-8")
    return damage


def frozen(change):
    return lambda entry, root: change(entry["frozenResults"])


OTHERS = [
    ("detection", "boxes", frozen(lambda r: r["perClass"]["scratch"].update(missed=0))),
    ("detection", "no list", frozen(lambda r: r.update(mistakes=[]))),
    ("detection", "photos", frozen(lambda r: r.update(photosWithMatchedDefect=r["defectivePhotos"] - 3))),
    ("detection", "no photo", frozen(lambda r: r["mistakes"][0].pop("photoId"))),
    ("detection", "file", in_file(FILES["detection"], lambda r: r.update(defectivePhotos=DEFECTS - 1))),
    ("segmentation", "regions", frozen(lambda r: r["photos"][0].update(missedRegions=[]))),
    ("segmentation", "verdict", frozen(lambda r: r["photos"][0].update(verdictAtThreshold="NG"))),
    ("segmentation", "totals", frozen(lambda r: r["perClass"]["scratch"].update(missed=0))),
    ("segmentation", "passes", frozen(lambda r: r["passEvidence"].update(falsePasses=0))),
    ("segmentation", "file", in_file(FILES["segmentation"], lambda rows: rows[0].update(defective=False))),
    ("anomaly", "verdict", frozen(lambda r: r["photos"][0].update(verdictAtThreshold="NG"))),
    ("anomaly", "counts", frozen(lambda r: r["calibrationAtThreshold"].update(missedDefects=1))),
    ("anomaly", "no photo", frozen(lambda r: r["photos"][0].pop("photoId"))),
]


@pytest.mark.parametrize("task,damage", [(task, damage) for task, _, damage in OTHERS], ids=[f"{t}-{n}" for t, n, _ in OTHERS])
def test_the_other_kinds_hold_their_facts_twice_too(two, task, damage):  # noqa: F811
    client, base, project = two(task)
    assert unread(project) == []
    harm(project, damage)

    assert unread(project) == ["training"] and missed(client, base) is None
    assert missed_evidence.unreadable(project, WHOLE, store.job_entry(project, WHOLE)) == []


def test_the_forms_of_the_tests_are_those_of_the_product():
    from backend.api.v2 import result_agreement
    for cells in ([[3, 1], [2, 4]], [[5, 0], [0, 0]]):
        result_agreement.check("classification", classified(["OK", "NG"], cells))
    result_agreement.check("classification", dict(split="val", total=2, correct=2, mistakes=[], confusion=None))
    result_agreement.check("detection", dict(defectivePhotos=1, photosWithMatchedDefect=0, mistakes=[lost_box("a")]))
    for lost in (False, True):
        result_agreement.check("segmentation", dict(photos=[dict(photoId="a", split="val", **found_or_lost(True, lost))]))


# ---------------------------------------------------------------- patch classification

SILENT = dict(prediction=None, confidence=None, score=None, verdict="REVIEW", verdictAtThreshold=None)


def patch_result(silent=0, *, photos=None):
    """What ``patch_family.results`` of an earlier version stored: 2 defects passed, no photo beside any row."""
    rows = []
    for i in range(DEFECTS + GOOD):
        bad, passed = i < DEFECTS, i < 2
        said = "OK" if passed or not bad else "NG"
        rows.append(dict(truth="NG" if bad else "OK", prediction=said, confidence=.9, name=f"photo-{i}.png", split="test",
                         candidates=[], defective=bad, score=.1 if said == "OK" else .9,
                         verdict="REVIEW" if said == "OK" else "NG", verdictAtThreshold=said, heatmapUrl=None))
    for i in range(silent):
        rows[2 + i].update(SILENT)
    count = lambda t, p: sum((row["truth"], row["prediction"]) == (t, p) for row in rows)  # noqa: E731
    cells = [[count(t, p) for p in ("NG", "OK")] for t in ("NG", "OK")]
    return dict(modelId=HARMED, task="classification", family="patch", split="test", threshold=.5, total=len(rows),
                correct=cells[0][0] + cells[1][1], confusion=dict(labels=["NG", "OK"], cells=cells), photos=rows,
                mistakes=[dict(row, photoId=None, summary=f"정답 {row['truth']}, 예측 {row['prediction']}")
                          for row in rows if row["truth"] != row["prediction"]],
                usedForSelection=False, passEvidence=dict(allowAutomaticPass=False), missed=0,
                falseRejects=0, review=sum(row["verdict"] == "REVIEW" for row in rows), suspendOK=True, stale=False)


@pytest.fixture
def patched(two):  # noqa: F811
    client, base, project = two("classification", frozen=False)
    root = store.v2_dir(project).parent / "models" / HARMED
    (root / "classifier.onnx").unlink()
    write_model(root, "patch")

    def keep(result):
        with store.edit_job(project, HARMED) as entry:
            entry.pop("evaluation", None)
            entry["frozenResults"] = result
        by_the_stored_numbers(project)
    return client, base, project, keep


def recorded(project):
    record = missed_evidence.load(project, store.read_state(project))
    return sorted(row["photo"] for item in record.unsettled() for row in item.active if row["model"] == HARMED)


def test_the_misses_of_an_earlier_patch_model_are_misses(patched):
    client, base, project, keep = patched
    keep(patch_result())

    assert unread(project) == [] and missed(client, base) == (2, DEFECTS)
    assert recorded(project) == [f"p_{i:032x}" for i in range(2)]
    shown = client.get(f"{base}/models/{HARMED}/results").json()
    assert [row["photoId"] for row in shown["mistakes"]] == recorded(project)

    change_good(client, base, "NG")
    assert missed(client, base) == (2, GOOD + 2)  # Under the new good label nobody else would count them.
    change_good(client, base, "OK")
    assert missed(client, base) == (2, DEFECTS)


def test_a_result_that_an_earlier_version_marked_as_read_is_read_again(patched, monkeypatch):
    client, base, project, keep = patched
    with monkeypatch.context() as earlier:
        earlier.setattr(missed_evidence, "_rows", lambda *_: iter(()))
        keep(patch_result())
        with photo_pages.connection(project) as db:
            body, = db.execute("SELECT body FROM jobs WHERE id=?", (HARMED,)).fetchone()
            _, good = db.execute("SELECT job, stamp FROM missed_scans WHERE job=?", (HARMED,)).fetchone()[1].split("|", 1)
            mark = hashlib.blake2b(body.encode(), digest_size=16).hexdigest() + "|" + good
            db.execute("UPDATE missed_scans SET stamp=?, live=0 WHERE job=?", (mark, HARMED))
            db.commit()

    missed_evidence.refresh(project, start=True)

    with photo_pages.connection(project) as db:
        assert db.execute("SELECT count(*) FROM missed_defects WHERE model=?", (HARMED,)).fetchone() == (2,)


def another_input(project, change):
    """The model was trained on another set of photos."""
    entry = store.job_entry(project, HARMED)
    state = copy.deepcopy(model_manifests.read(project, entry["manifestDigest"])["state"])
    change(state["photos"])
    with store.edit_job(project, HARMED) as entry:
        entry["manifestDigest"] = model_manifests.freeze(project, state, {})


@pytest.mark.parametrize("case", ["two photos", "no photo", "no input"])
def test_a_miss_whose_photo_the_frozen_input_does_not_name_is_unknown(patched, case):
    client, base, project, keep = patched
    first, third = f"p_{0:032x}", f"p_{2:032x}"
    if case == "two photos":
        another_input(project, lambda photos: photos[third].update(file=photos[first]["file"], storageFolder="another"))
    elif case == "no photo":
        another_input(project, lambda photos: photos.pop(first))
    keep(patch_result())
    if case == "no input":
        (model_manifests.directory(project, store.job_entry(project, HARMED)["manifestDigest"]) / "manifest.json").write_text("{")

    assert unread(project) == ["training"]
    listed = client.get(f"{base}/models").raise_for_status().json()["items"]
    assert (next(item for item in listed if item["id"] == HARMED)["metrics"]["test"] or {}).get("missed") is None


@pytest.mark.parametrize("change", [
    lambda r: r["photos"][0].update(prediction="NG"), lambda r: r["mistakes"].pop(), lambda r: r.update(missed=1),
    lambda r: r["photos"][5].update(truth="긁힘"), lambda r: r.pop("photos")], ids=["row", "list", "count", "class", "no rows"])
def test_the_rows_of_a_patch_result_are_compared_with_its_table(patched, change):
    _, _, project, keep = patched
    result = patch_result()
    change(result)
    keep(result)
    assert unread(project) == ["training"]


def test_a_photo_without_an_answer_is_no_miss_and_no_wrong_answer(patched):
    client, base, project, keep = patched
    keep(patch_result(silent=1))

    assert unread(project) == [] and missed(client, base) == (2, DEFECTS - 1)  # As before: counted by the table alone.
    assert len(recorded(project)) == 2


def another_total(result):
    result.update(total=result["total"] - 1, correct=result["correct"] - 1)


@pytest.mark.parametrize("silent,change", [
    (2, another_total),
    (1, lambda r: [row.update(verdict="OK") for row in (r["photos"][2], r["mistakes"][2])]),
    (1, lambda r: r.pop("family")),
    (1, lambda r: [row.update(score=.2) for row in (r["photos"][2], r["mistakes"][2])]),
], ids=["another number", "passed", "another family", "a score"])
def test_a_row_without_an_answer_in_another_form_stays_unknown(patched, silent, change):
    _, _, project, keep = patched
    result = patch_result(silent)
    change(result)
    keep(result)
    assert unread(project) == ["training"]
