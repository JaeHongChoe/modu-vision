"""The numbers of an evaluation stored with a model keep its unsettled misses when the good label changes (R145)."""
import ast
from pathlib import Path
from types import SimpleNamespace

from backend.tests.test_api_v2 import seen
import pytest

from backend.api.v2 import (
    classification_assessment, designation, missed_evidence, model_manifests, report_tables, store,
)
from backend.tests.test_api_v2 import create, imported, photos, server  # noqa: F401
from backend.tests.test_crosscheck_labelask_2026_12_22 import evaluate, freeze  # noqa: F401
from backend.tests.test_label_requests import act, as_user, ask, missed, one  # noqa: F401
from backend.tests.test_team_server import team  # noqa: F401
from backend.tests.evaluation_record import measured_files
from backend.tests.test_v2_evaluation_charts import MODEL, seed_classifier, seeded  # noqa: F401

ROOT = Path(__file__).parents[1]


def change_good(client, base, label):
    """A manager makes the class good and, where the server asks for it, confirms the number of misses."""
    reply = client.patch(base, headers=seen(client, base), json=dict(normalLabel=label))
    if reply.status_code == 409:
        number = reply.json()["details"]["unsettledMisses"]
        reply = client.patch(base, headers=seen(client, base), json=dict(normalLabel=label, unsettledMisses=number))
    reply.raise_for_status()


def store_results(project, *cells, model=MODEL):
    """A complete evaluation of the model: ``(photo ids, truth, prediction)`` for each kind of answer."""
    rows = [dict(photoId=pid, name=f"{pid}.png", truth=truth, prediction=prediction, confidence=.99)
            for ids, truth, prediction in cells for pid in ids]
    labels = ["OK", "NG"]
    table = [[sum((row["truth"], row["prediction"]) == (t, p) for row in rows) for p in labels] for t in labels]
    result = dict(split="test", readUpright=True, total=len(rows), confusion=dict(labels=labels, cells=table))
    wrong = [dict(row, photo=dict(id=row["photoId"])) for row in rows if row["truth"] != row["prediction"]]
    with store.edit_job(project, model) as entry:
        entry.update(measured_files(Path(project["models_dir"]) / model))
        entry["evaluation"] = dict(result, predictionRows=rows, mistakes=wrong)
        entry["frozenResults"] = dict(result, modelId=model, correct=len(rows) - len(wrong), mistakes=wrong)


@pytest.fixture
def judged(missed, evaluate):  # noqa: F811
    """The model passed two of the four defects, and it was right about enough good photos for an automatic pass."""
    _, client, pid, base, project, _ = missed
    bad = [p["id"] for p in photos(client, pid)["items"] if p["label"] == "NG"]
    (Path(project["models_dir"]) / MODEL).mkdir()
    with store.transaction(project) as state:
        store.add_job(state, MODEL, "training", last_state="done")
        state["activeModelId"] = MODEL
    store_results(project, (bad[:2], "NG", "OK"), (bad[2:], "NG", "NG"),
                  ([f"ok-{i}" for i in range(designation.MINIMUM_FLOOR)], "OK", "OK"))
    return client, base, project, bad


def settle(client, base, photo_id, label):
    """Two people agree that the photo is good. Its label stays the same."""
    as_user(client, "admin")
    request, = ask(client, base, one(client, base, photo_id), dict(kind="label", label=label)).json()["items"]
    as_user(client, "member")
    item = "correction/" + request["id"]
    act(client, base, item, "claim").raise_for_status()
    act(client, base, item, "agree", note="확대해 보니 반사광입니다.").raise_for_status()
    as_user(client, "admin")


def numbers(facts):
    return tuple(facts[key] for key in ("defects", "missed", "overcalls"))


def criterion(project):
    state = store.read_state(project)
    return designation.pass_criterion(state, MODEL, designation.stored_pass_facts(project, state, MODEL))


def test_the_automatic_pass_stays_held_until_the_misses_are_settled(judged):
    """The other class has enough photos, all judged rightly: by class names alone the criterion would be met."""
    client, base, project, bad = judged
    many = designation.MINIMUM_FLOOR
    before = criterion(project)
    assert (before["rule"], numbers(before["facts"])) == ("held", (4, 2, 0))
    change_good(client, base, "NG")
    for left, photo_id in ((2, bad[0]), (1, bad[1])):
        held = criterion(project)
        assert (held["rule"], numbers(held["facts"])) == ("held", (many + left, left, 2 - left))
        settle(client, base, photo_id, "NG")
    met = criterion(project)
    assert (met["rule"], numbers(met["facts"])) == ("stored_evaluation", (many, 0, 2))


@pytest.mark.parametrize("false_alarm", [0, 1])
def test_the_result_page_says_the_same_in_its_numbers_and_in_its_groups(judged, false_alarm):
    client, base, project, bad = judged
    good = [f"ok-{i}" for i in range(5)]
    store_results(project, (bad[:2], "NG", "OK"), (bad[2:], "NG", "NG"),
                  (good[false_alarm:], "OK", "OK"), (good[:false_alarm], "OK", "NG"))
    freeze(project)  # the roles of the training are recorded with the model
    with store.transaction(project) as state:
        state["jobs"][MODEL]["manifestDigest"] = state["jobs"]["model"]["manifestDigest"]

    def page():
        result = client.get(f"{base}/models/{MODEL}/results").json()
        kinds = [row["kind"] for row in result["mistakes"]]
        assert result["evaluationFacts"]["missed"] == kinds.count("missed")
        assert result["evaluationFacts"]["overcalls"] == kinds.count("falseAlarm")
        return numbers(result["evaluationFacts"])

    assert page() == (4, 2, false_alarm)
    change_good(client, base, "NG")
    # The good photo that the model called defective is a missed defect now, as its label says today.
    assert page() == (5 + 2, 2 + false_alarm, 0)
    settle(client, base, bad[0], "NG")
    assert page() == (5 + 1, 1 + false_alarm, 1)
    settle(client, base, bad[1], "NG")
    assert page() == (5, false_alarm, 2)


def uncounted(total, earlier):
    """What the list says of a model whose evaluation does not stand. It names the earlier misses only when there were any."""
    return dict(total=total, correct=None, failed=None, **({"earlierMissed": earlier} if earlier else {}))


def assert_changed_good(listed, preview, result, total, earlier):
    for notice in (listed["evaluationRequired"], preview["candidateReevaluation"],
                   result["evaluationOrientation"], result["evaluationRequired"]):
        assert (notice["status"], notice["change"], notice["photos"]) == ("inputs", "good", 0)
    assert listed["metrics"][result["split"]] == uncounted(total, earlier)
    assert preview["candidate"] is preview["candidateTest"] is preview["candidateTraining"] is None
    assert preview["warning"] == "evaluation_not_upright" and preview["reasonRequired"] is True


def test_the_numbers_of_the_training_do_not_grow_with_a_later_good_label(judged):
    """Two good photos that the model called defective are misses once NG is good. The training did not count them."""
    client, base, project, bad = judged
    good = [f"ok-{i}" for i in range(5)]
    store_results(project, (bad[:2], "NG", "OK"), (bad[2:], "NG", "NG"), (good[2:], "OK", "OK"), (good[:2], "OK", "NG"))
    freeze(project)
    with store.transaction(project) as state:
        state["jobs"][MODEL]["manifestDigest"] = state["jobs"]["model"]["manifestDigest"]

    def shown():
        listed = next(model for model in client.get(base + "/models").json()["items"] if model["id"] == MODEL)
        preview = client.get(f"{base}/models/{MODEL}/designation-preview").json()
        return listed, preview, client.get(f"{base}/models/{MODEL}/results").json()

    listed, preview, page = shown()
    assert listed["metrics"]["test"]["missed"] == preview["candidateTraining"]["evaluation"]["missed"] == 2
    assert preview["candidate"]["missed"] == page["evaluationFacts"]["missed"] == 2
    change_good(client, base, "NG")
    listed, preview, page = shown()
    assert_changed_good(listed, preview, page, 9, earlier=2)
    assert page["evaluationFacts"]["missed"] == 4
    assert page["confusion"]["cells"] == [[3, 2], [2, 2]]


def test_the_model_list_and_the_designation_keep_the_misses_of_a_model_without_recorded_roles(judged):
    client, base, _, bad = judged

    def shown():
        model, = client.get(base + "/models").json()["items"]
        preview = client.get(f"{base}/models/{MODEL}/designation-preview").json()
        assert preview["candidate"] == preview["candidateTest"]
        return model["metrics"]["test"]["missed"], preview["candidate"]["missed"], preview["warning"]

    assert shown() == (2, 2, "missed_defects")
    change_good(client, base, "NG")
    assert shown() == (2, 2, "missed_defects")
    for photo_id in bad[:2]:
        settle(client, base, photo_id, "NG")
    assert shown() == (0, 0, None)


def test_numbers_without_an_unsettled_miss_are_returned_as_they_are(judged):
    client, base, project, bad = judged
    store_results(project, (bad, "NG", "NG"), (["ok-1"], "OK", "NG"), (["ok-2"], "OK", "OK"))
    for photo_id in bad[:2]:  # what the first evaluation recorded
        settle(client, base, photo_id, "OK")
    change_good(client, base, "NG")
    state, entry = store.read_state(project), store.job_entry(project, MODEL)
    facts = designation.summarize(project, state, entry["frozenResults"])
    assert missed_evidence.keep_misses(project, state, MODEL, entry, facts) is facts
    assert missed_evidence.keep_misses(project, state, MODEL, entry, None) is None


def test_the_misses_of_another_model_do_not_change_the_numbers(judged):
    client, base, project, bad = judged
    with store.transaction(project) as state:
        store.add_job(state, "other", "training", last_state="done")
    store_results(project, (bad, "NG", "NG"), (["ok-1"], "OK", "OK"), model="other")
    change_good(client, base, "NG")
    state, entry = store.read_state(project), store.job_entry(project, "other")
    facts = designation.summarize(project, state, entry["frozenResults"])
    assert missed_evidence.keep_misses(project, state, "other", entry, facts) is facts


@pytest.mark.parametrize("cutoff, overcalls", [(.6, 1), (1., 3)])
def test_only_what_was_counted_as_an_overcall_is_taken_from_them(judged, cutoff, overcalls):
    """A replay counts a good photo as an overcall only above its cut-off. Below it the photo went to review."""
    client, base, project, _ = judged
    change_good(client, base, "NG")
    state, entry = store.read_state(project), store.job_entry(project, MODEL)
    facts = dict(split="test", total=34, defects=30, missed=0, overcalls=3, misclassifiedDefects=0)
    replay = SimpleNamespace(policy=dict(effectiveDefectThreshold=cutoff))
    assert missed_evidence.keep_misses(project, state, MODEL, entry, facts, replay) == dict(
        facts, defects=32, missed=2, overcalls=overcalls, misclassifiedDefects=2)


def test_the_report_still_pairs_the_counts_of_one_assessment(judged, monkeypatch):
    client, base, project, _ = judged
    change_good(client, base, "NG")
    state, entry = store.read_state(project), store.job_entry(project, MODEL)
    raw = dict(split="test", total=34, defects=30, missed=0, overcalls=2, misclassifiedDefects=0)
    counts = dict(missed=0, defects=7)
    assessment = SimpleNamespace(policy=dict(counts=counts, effectiveDefectThreshold=.6),
                                 facts=lambda split: raw if split == "test" else dict(misclassifiedDefects=3))
    monkeypatch.setattr(classification_assessment, "read", lambda *args, **kwargs: assessment)
    facts = missed_evidence.keep_misses(project, state, MODEL, entry, raw, assessment)
    assert facts["missed"] == 2
    line = report_tables._classification_validation_line(project, MODEL, entry, state, facts, counts)
    assert line.startswith("불량을 양품으로 오분류 3장")


def test_every_view_of_a_replayed_evaluation_keeps_the_misses(seeded):  # noqa: F811
    """The scores of this model are stored, so its answers are replayed and not read from the confusion table."""
    _, client, project_of = seeded
    pid = create(client, "다시 계산한 평가", "classification")
    imported(client, pid, per_label=designation.MINIMUM_FLOOR)
    base, project = f"/api/v2/projects/{pid}", project_of(pid)
    client.patch(base, headers=seen(client, base), json=dict(normalLabel="OK")).raise_for_status()
    seed_classifier(project, dict(classes=["OK", "NG"], passGate=dict(normalClass="OK", cutoff=.6)),
                    [("OK", "OK", .99), ("NG", "NG", .98)] * 3)
    of = {label: [key for key, photo in store.read_state(project)["photos"].items() if photo["label"] == label]
          for label in ("OK", "NG")}
    with store.transaction(project) as state:
        for key in (*of["NG"][:3], *of["OK"]):   # the photos whose answers are stored are those of the test part
            state["photos"][key]["split"] = "test"
        for key in of["NG"][3:]:
            state["photos"][key]["split"] = "train"
        state["activeModelId"] = MODEL
        state["jobs"][MODEL]["manifestDigest"] = model_manifests.freeze(project, state, {})
    store_results(project, (of["NG"][:3], "NG", "OK"), (of["OK"], "OK", "OK"))
    path = f"{base}/models/{MODEL}"

    def shown(*, changed=False):
        result = client.get(path + "/results").json()
        facts = result["evaluationFacts"]
        preview = client.get(path + "/designation-preview").json()
        forecast = client.get(path + "/routing-forecast").json()
        listed, = client.get(base + "/models").json()["items"]
        # The expected work beside it, and the photo rows of the report, count the same photos as good.
        expected = forecast["evaluation"]
        if changed:
            # The old pass line cannot describe the workload of a different good class.
            assert expected is None and forecast["holdReason"] == "normal_label_changed" and forecast["stored"] is None
            assert_changed_good(listed, preview, result, 3 + designation.MINIMUM_FLOOR, earlier=3)
            assert criterion(project)["rule"] == "held" and criterion(project)["facts"] is None
            return facts["misclassifiedDefects"]
        else:
            assert (expected["good"], expected["goodRejected"]) == (facts["total"] - facts["defects"], 0)
        assert criterion(project)["rule"] == "held"
        return [facts["misclassifiedDefects"], preview["candidate"]["misclassifiedDefects"],
                preview["candidateTest"]["misclassifiedDefects"], listed["metrics"]["test"]["misclassifiedDefects"],
                forecast["stored"]["misclassifiedDefects"], criterion(project)["facts"]["misclassifiedDefects"]]

    assert shown() == [3] * 6
    change_good(client, base, "NG")
    assert shown(changed=True) == 3


# ---------------------------------------------------------------- every place that hands the stored numbers out

HANDS_OUT = {
    "keeps the unsettled misses in the numbers": """
        api/v2/designation.py:stored_pass_facts
        api/v2/report_tables.py:_classification_validation_line
        api/v2/routes.py:model_results
        api/v2/training_options.py:listed_metrics
        api/v2/training_options.py:recorded_summary
        api/v2/training_options.py:recorded_test_evidence""",
    "returns them to one of these": """
        api/v2/designation.py:_test_or_validation
        api/v2/designation.py:test_facts""",
    "reads them under the roles of the training, beside the numbers of today": """
        api/v2/designation.py:classification_training""",
}


def callers(matches):
    """``file:function`` for each outermost function in the server that has a call for which ``matches`` is true."""
    def walk(node, where, path):
        for child in ast.iter_child_nodes(node):
            name = where or getattr(child, "name", None)
            if isinstance(child, ast.Call) and matches(child.func, path):
                yield f"{path.relative_to(ROOT).as_posix()}:{name}"
            yield from walk(child, name, path)
    return {found for path in ROOT.rglob("*.py") if "tests" not in path.parts
            for found in walk(ast.parse(path.read_text(encoding="utf-8")), None, path)}


def reads_stored_numbers(call, path):
    name, owner = getattr(call, "id", getattr(call, "attr", None)), getattr(getattr(call, "value", None), "id", None)
    return (name == "test_facts" or name == "facts" and owner == "assessment"
            or name == "summarize" and (owner == "designation" or not owner and path.name in ("designation.py", "routes.py")))


def test_every_place_that_hands_out_the_stored_numbers_keeps_the_misses():
    assert callers(reads_stored_numbers) == {name for names in HANDS_OUT.values() for name in names.split()}
    kept = callers(lambda call, path: getattr(call, "id", getattr(call, "attr", None)) == "keep_misses")
    assert kept == set(HANDS_OUT["keeps the unsettled misses in the numbers"].split())
    # The rows and the groups of single photos ask the same record.
    asked = callers(lambda call, path: getattr(call, "id", getattr(call, "attr", None)) == "still_missed")
    assert asked == {"api/v2/missed_evidence.py:keep_misses", "api/v2/missed_evidence.py:mistake_kinds",
                     "api/v2/report_tables.py:rows_for_model"}
