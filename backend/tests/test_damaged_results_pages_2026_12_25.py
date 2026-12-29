"""One damaged stored result takes no page away: the lists answer, the whole model keeps its numbers, and the damaged one
says "unknown". For the four kinds of task, one damaged result beside one whole model."""
import json

import pytest

from backend.api.v2 import designation, missed_evidence, model_manifests, store
from backend.tests.stored_result_models import DEFECTS, FILES, HARMED, TASKS, WHOLE, harm, two  # noqa: F401
from backend.tests.test_api_v2 import server  # noqa: F401

SPLIT = dict(classification="test", detection="val", segmentation="val", anomaly="val")


def cut(name):
    return lambda entry, root: (root / name).write_bytes((root / name).read_bytes()[:200])


def rows(value):
    return lambda entry, root: entry["frozenResults"].update(photos=value)


def scores(entry, root):
    (root / "validation_scores.json").write_text("[5]")


DAMAGES = {
    "classification": dict(table=lambda entry, root: entry["frozenResults"]["confusion"].update(cells=7), scores=scores,
                           scores_cut=cut("validation_scores.json"), number=lambda entry, root: entry.update(frozenResults=5),
                           evaluation=lambda entry, root: entry.update(evaluation=5)),
    "detection": dict(file=cut(FILES["detection"]), list_file=lambda entry, root: (root / FILES["detection"]).write_text("[]"),
                      photos=rows([5]), number=lambda entry, root: entry.update(frozenResults=5)),
    "segmentation": dict(photos=rows([5]), file=cut(FILES["segmentation"]), number=lambda entry, root: entry.update(frozenResults=5)),
    "anomaly": dict(photos=rows([5]), file=cut(FILES["anomaly"]), number=lambda entry, root: entry.update(frozenResults=5)),
}
EVERY = [(task, name) for task in TASKS for name in DAMAGES[task]]


def listed(client, base, task):
    response = client.get(f"{base}/models")
    assert response.status_code == 200, response.text
    if any((item.get("evaluationRequired") or {}).get("checking") for item in response.json()["items"]):
        from backend.api.v2 import listed_files
        listed_files._reader.submit(lambda: None).result(timeout=10)
        response = client.get(f"{base}/models").raise_for_status()
    items = {item["id"]: item for item in response.json()["items"]}
    assert items.keys() == {WHOLE, HARMED}
    known = [(items[HARMED]["metrics"][split] or {}).get("missed") for split in ("test", "val")]
    return items[WHOLE]["metrics"], next((missed for missed in known if missed is not None), None)


def operate(project, model):
    with store.transaction(project) as state:
        state["activeModelId"] = model


@pytest.mark.parametrize("task,damage", EVERY)
def test_the_lists_answer_and_only_the_damaged_model_is_unknown(two, task, damage):  # noqa: F811
    client, base, project = two(task)
    before, missed = listed(client, base, task)
    assert missed is not None
    harm(project, DAMAGES[task][damage])

    after, missed = listed(client, base, task)

    assert after == before and missed is None
    assert missed_evidence.unreadable(project, HARMED, store.job_entry(project, HARMED)) == ["training"]


@pytest.mark.parametrize("task,damage", EVERY)
def test_every_project_is_shown_while_the_damaged_model_operates(two, task, damage):  # noqa: F811
    client, base, project = two(task)
    _, second, _ = two(task, name="온전한 프로젝트")
    ask = lambda: {item["id"]: item for item in client.get("/api/v2/projects").json()["items"]}  # noqa: E731
    operate(project, HARMED)
    before = ask()
    harm(project, DAMAGES[task][damage])

    for url in ("/api/v2/projects", "/api/v2/home", base, f"{base}/review/settings", f"{base}/operations-status",
                f"{base}/inspection-region"):
        assert client.get(url).status_code == 200, url
    after = ask()

    pid, other = base.rsplit("/", 1)[1], second.rsplit("/", 1)[1]
    assert {pid, other} <= after.keys() == before.keys() and after[other] == before[other]
    assert after[pid]["validationPolicy"]["reviewAllNormal"] is not False  # Held.
    criterion = designation.operating_criterion(project, store.read_state(project), HARMED)
    assert (criterion["rule"], criterion["facts"], criterion["reason"]) == ("held", None, designation.UNREAD_RESULTS)


@pytest.mark.parametrize("task,damage", EVERY)
@pytest.mark.parametrize("operating", [WHOLE, HARMED])
def test_a_choice_beside_a_damaged_result_can_be_seen_and_made(two, task, damage, operating):  # noqa: F811
    client, base, project = two(task)
    chosen = {WHOLE: HARMED, HARMED: WHOLE}[operating]
    whole = client.get(f"{base}/models/{chosen}/designation-preview").json()
    operate(project, operating)
    harm(project, DAMAGES[task][damage])

    preview = client.get(f"{base}/models/{chosen}/designation-preview")
    assert preview.status_code == 200, preview.text
    preview = preview.json()
    choose = lambda **reason: client.put(f"{base}/models/{chosen}/active",  # noqa: E731
                                         json=dict(expectedActiveModelId=operating, **reason))

    if chosen == HARMED:
        assert (preview["candidate"], preview["warning"], preview["reasonRequired"]) == (None, "results_unreadable", True)
        assert choose().json()["code"] == "reason_required"
    else:
        assert preview["candidate"] == whole["candidate"] and preview["currentUnread"] is True
    made = choose(reason="교체")
    assert made.status_code == 200, made.text


@pytest.mark.parametrize("task,damage", EVERY)
def test_the_page_of_the_damaged_model_gives_no_number(two, task, damage):  # noqa: F811
    client, base, project = two(task)
    harm(project, DAMAGES[task][damage])

    result = client.get(f"{base}/models/{HARMED}/results")

    if damage == "number":  # Nothing of it can be shown.
        assert (result.status_code, result.json()["code"]) == (409, "results_unreadable")
    else:
        assert result.status_code == 200, result.text
        result = result.json()
        assert result["unreadResults"] == ["training"] and result["evaluationFacts"] is None
        assert not result.get("validationRecall")
    assert client.get(f"{base}/models/{HARMED}/routing-forecast").status_code in (200, 409)


@pytest.mark.parametrize("task", TASKS)
def test_a_model_held_for_its_input_format_is_asked_too(two, task):  # noqa: F811
    """Its results page and its row of the list have branches of their own."""
    client, base, project = two(task)
    with store.edit_job(project, HARMED) as entry:
        entry["inputFormatBlocked"] = True
    facts = client.get(f"{base}/models/{HARMED}/results").json()["evaluationFacts"]
    # The count of a segmentation is derived from its cut-off, and nothing is derived for a held model.
    assert (facts and facts["missed"]) == (None if task == "segmentation" else 2)
    harm(project, lambda entry, root: entry["frozenResults"].update(photos=[5]))

    whole, missed = listed(client, base, task)
    result = client.get(f"{base}/models/{HARMED}/results")

    assert missed is None and whole[SPLIT[task]]["missed"] == 0
    assert result.status_code == 200, result.text
    assert result.json()["evaluationFacts"] is None and result.json()["unreadResults"] == ["training"]


@pytest.mark.parametrize("task", TASKS)
@pytest.mark.parametrize("threshold", [.4, .6])
def test_another_criterion_on_a_damaged_model_leaves_automatic_pass_held(two, task, threshold):  # noqa: F811
    client, base, project = two(task)
    operate(project, HARMED)
    harm(project, DAMAGES[task]["file" if task != "classification" else "scores"])

    saved = client.patch(base, json=dict(reviewThreshold=threshold))

    # A detector is evaluated under the new cut-off first, and the files of its photos are not here: the answer names the
    # photo, and nothing is saved. A lower cut-off makes a pass of a classifier easier, which no project change does.
    refused = 409 if task == "detection" else 422 if (task, threshold) == ("classification", .4) else 200
    assert saved.status_code == refused, saved.text
    assert refused != 422 or saved.json()["code"] == "looser_pass_rule"
    assert task != "detection" or saved.json()["code"] == "evaluation_input_missing" and "photo-0.png" in saved.text
    assert client.get(base).status_code == client.get("/api/v2/projects").status_code == 200
    assert designation.operating_criterion(project, store.read_state(project), HARMED)["rule"] == "held"


def later(project, entry, photos=()):
    """An evaluation repeated with the labels of today, as the server keeps it."""
    source = entry["manifestDigest"]
    digest = model_manifests.freeze(project, model_manifests.read(project, source)["state"], dict(evaluationOf=source))
    return dict(id="evaluation-1", modelId=HARMED, manifestDigest=digest, trainingManifestDigest=source,
                label="현재 기준으로 다시 평가", evaluatedAt=1., evaluatedBy="process-token", originalTotal=36, evaluated=36,
                excluded=0, exclusions={}, coverage=1., partial=False, rankingAllowed=True,
                metrics=dict(modelId=HARMED, total=36, missed=2, photos=list(photos)))


LATER = dict(
    all=lambda items: 5, item=lambda items: [*items, 5], metrics=lambda items: [*items, dict(items[0], id="e2", metrics=5)],
    rows=lambda items: [*items, dict(items[0], id="e2", metrics=dict(items[0]["metrics"], photos=[5]))],
    input=lambda items: [*items, {key: value for key, value in items[0].items() if key != "manifestDigest"}])


@pytest.mark.parametrize("damage", LATER)
@pytest.mark.parametrize("task", ["classification", "detection"])
def test_the_page_of_later_evaluations_shows_those_that_can_be_read(two, task, damage):  # noqa: F811
    client, base, project = two(task)
    harm(project, lambda entry, root: entry.update(evaluations=[later(project, entry)]))
    whole = client.get(f"{base}/models/{HARMED}/evaluations").json()
    assert [item["id"] for item in whole] == ["evaluation-1"]
    harm(project, lambda entry, root: entry.update(evaluations=LATER[damage](entry["evaluations"])))

    shown = client.get(f"{base}/models/{HARMED}/evaluations")

    assert shown.status_code == 200, shown.text
    assert shown.json() == ([] if damage == "all" else whole)
    assert client.get(f"{base}/models/{HARMED}/results").json()["unreadResults"] == ["reevaluation"]
    assert listed(client, base, task)[1] is None
    operate(project, HARMED)
    for url in ("/api/v2/projects", base, f"{base}/inspection-region"):
        assert client.get(url).status_code == 200, url


def test_a_later_evaluation_whose_misses_can_be_counted_keeps_its_line(two):  # noqa: F811
    client, base, project = two("classification")
    photos = [dict(photoId="p", missed=False, score="high")]
    harm(project, lambda entry, root: entry.update(evaluations=[later(project, entry, photos)]))

    item, = client.get(f"{base}/models/{HARMED}/evaluations").raise_for_status().json()

    assert (item["id"], item["metrics"]["missed"], item["metrics"].get("photos")) == ("evaluation-1", 2, None)
    assert "unreadResults" not in client.get(f"{base}/models/{HARMED}/results").raise_for_status().json()


@pytest.mark.parametrize("damage", LATER)
def test_deleting_another_model_ends_and_the_cleaning_runs(two, damage):  # noqa: F811
    client, base, project = two("classification")
    harm(project, lambda entry, root: entry.update(evaluations=[later(project, entry)]))
    kept = store.job_entry(project, HARMED)
    harm(project, lambda entry, root: entry.update(evaluations=LATER[damage](entry["evaluations"])))
    folder = store.v2_dir(project) / "manifests"
    stray = model_manifests.freeze(project, dict(store.read_state(project), labels=["NG", "OK", "남는 이름"]), {})
    operate(project, None)

    deleted = client.delete(f"{base}/models/{WHOLE}")

    assert deleted.status_code == 200, deleted.text
    assert store.job_entry(project, WHOLE)["deletedAt"]
    assert not (folder / stray).exists()  # The cleaning ran.
    assert (folder / kept["manifestDigest"]).is_dir() and (folder / kept["evaluations"][0]["manifestDigest"]).is_dir()
    assert not (store.v2_dir(project).parent / "models" / WHOLE).exists()
    photos = model_manifests.read(project, kept["manifestDigest"])["state"]["photos"].values()
    assert len(photos) > DEFECTS and all(model_manifests.object_path(project, photo["sha256"]).is_file() for photo in photos)


@pytest.mark.parametrize("task", TASKS)
def test_a_damaged_model_can_be_deleted(two, task):  # noqa: F811
    client, base, project = two(task)
    harm(project, DAMAGES[task]["number"])

    deleted = client.delete(f"{base}/models/{HARMED}")

    assert deleted.status_code == 200, deleted.text
    assert json.loads(json.dumps(store.job_entry(project, HARMED)["resultSummary"]))["resultUnavailable"] == "results_unreadable"
    assert client.get(f"{base}/models").status_code == 200


def test_a_whole_result_is_read_as_before(two):  # noqa: F811
    for task in TASKS:
        client, base, project = two(task, name=task)
        assert missed_evidence.unreadable(project, HARMED, store.job_entry(project, HARMED)) == []
        facts = client.get(f"{base}/models/{HARMED}/results").json()["evaluationFacts"]
        # A classifier passes at its own cut-off; the answers themselves are counted beside it.
        assert facts["misclassifiedDefects" if task == "classification" else "missed"] == 2
