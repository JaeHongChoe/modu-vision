"""A stored result that nobody can read is unknown, never "no misses" (R222)."""
import json
from pathlib import Path

import pytest

from backend.api.v2 import designation, missed_evidence, store
from backend.tests.evaluation_record import measured_files
from backend.tests.model_fixture import write_model
from backend.tests.test_api_v2 import photos, server  # noqa: F401
from backend.tests.test_crosscheck_labelask_2026_12_22 import evaluate  # noqa: F401
from backend.tests.test_label_requests import missed  # noqa: F401
from backend.tests.test_stored_misses_2026_12_24 import MODEL, change_good, criterion, numbers
from backend.tests.test_team_server import team  # noqa: F401

RESULTS = ("evaluation", "frozenResults")
MANY = 400


@pytest.fixture
def judged(missed, evaluate):  # noqa: F811
    """An operating model without a stored result. ``write`` gives it one, which no record has read before."""
    _, client, pid, base, project, _ = missed
    bad = [photo["id"] for photo in photos(client, pid)["items"] if photo["label"] == "NG"]
    root = Path(project["models_dir"]) / MODEL
    root.mkdir()
    write_model(root, classes=["NG", "OK"])
    with store.transaction(project) as state:
        store.add_job(state, MODEL, "training", last_state="done")
        state["activeModelId"] = MODEL
    return client, base, project, bad


def rows_of(entry, keys=("mistakes", "predictionRows")):
    return [(entry[result], key) for result in RESULTS for key in keys if key in entry[result]]


def rows(change):
    """The two photos that the model passed: their rows are damaged wherever they are stored."""
    def damage(entry, passed):
        for result, key in rows_of(entry):
            result[key] = [change(row) if row["photoId"] in passed else row for row in result[key]]
    return damage


def whole_list(entry, passed):
    for result, key in rows_of(entry):
        result[key] = 7


DAMAGE = {
    "a row": (rows(lambda row: None), "training"),
    "a row without its answer": (rows(lambda row: {k: v for k, v in row.items() if k != "truth"}), "training"),
    "a row without the answer of the model": (rows(lambda row: dict(row, prediction=None)), "training"),
    "the list of rows": (whole_list, "training"),
    "a later evaluation": (lambda entry, passed: entry.update(evaluations=[dict(id="later", metrics=dict(photos=[5]))]), "reevaluation"),
    "a stored comparison": (lambda entry, passed: entry.update(comparisonScores=dict(key=dict(models=[dict(photos=[5])]))), "comparison"),
}


def write(project, bad, damage=None, *, misses=True):
    """The model passed two of the four defects and was right about 400 good photos. Damaged before anybody read it."""
    calls = [(pid, "NG", "OK" if misses and pid in bad[:2] else "NG") for pid in bad] + [(f"ok-{i}", "OK", "OK") for i in range(MANY)]
    listed = [dict(photoId=pid, name=f"{pid}.png", truth=t, prediction=p, confidence=.99) for pid, t, p in calls]
    wrong = [dict(row, photo=dict(id=row["photoId"])) for row in listed if row["truth"] != row["prediction"]]
    cells = [[MANY, 0], [2, 2] if misses else [0, 4]]
    result = dict(split="test", readUpright=True, total=len(listed), confusion=dict(labels=["OK", "NG"], cells=cells), mistakes=wrong)
    with store.edit_job(project, MODEL) as entry:
        entry.update(measured_files(Path(project["models_dir"]) / MODEL))
        entry.update(evaluation=dict(result, predictionRows=listed), frozenResults=dict(result, modelId=MODEL, correct=len(listed) - len(wrong)))
        if damage:
            damage(entry, bad[:2])


@pytest.mark.parametrize("kind", ["nothing", *DAMAGE])
def test_the_criterion_is_never_met_on_a_result_that_cannot_be_read(judged, kind):
    client, base, project, bad = judged
    write(project, bad, DAMAGE.get(kind, (None,))[0])
    change_good(client, base, "NG")
    found = criterion(project)
    assert found["rule"] == "held"
    if kind == "nothing":  # The misses under the other class stay misses.
        assert numbers(found["facts"])[:2] == (MANY + 2, 2)
        return
    assert found["facts"] is None
    state = store.read_state(project)
    shown = designation.operating_criterion(project, state, MODEL)
    assert (shown["rule"], shown["facts"], shown["reason"]) == ("held", None, designation.UNREAD_RESULTS)


@pytest.mark.parametrize("kind", ["nothing", *DAMAGE])
def test_the_choice_of_the_operating_model_asks_why(judged, kind):
    client, base, project, bad = judged
    write(project, bad, DAMAGE.get(kind, (None,))[0], misses=False)
    with store.transaction(project) as state:
        state["activeModelId"] = None
    reply = client.get(f"{base}/models/{MODEL}/designation-preview")
    assert reply.status_code == 200, reply.text
    preview = reply.json()
    body = dict(expectedActiveModelId=None)
    if kind == "nothing":
        assert numbers(preview["candidate"]) == (4, 0, 0) and not preview["candidateUnread"]
        assert preview["warning"] != "results_unreadable"
        return
    unknown = ("candidate", "candidateTest", "candidateTraining", "candidatePhotos", "candidateHeldOut")
    assert [preview.get(key) for key in unknown] == [None] * 5 and preview["candidateUnread"]
    assert preview["warning"] == "results_unreadable" and preview["reasonRequired"]
    refused = client.put(f"{base}/models/{MODEL}/active", json=body)
    assert (refused.status_code, refused.json()["code"], refused.json()["message"]) == (
        422, "reason_required", designation.UNREAD_RESULTS + " 지정 사유를 적으십시오.")
    chosen = client.put(f"{base}/models/{MODEL}/active", json=dict(body, reason="평가를 다시 하기 전까지 재검만 사용합니다."))
    assert chosen.status_code == 200, chosen.text
    entry = store.metadata(project)[0][designation.HISTORY][-1]
    assert (entry["warning"], entry["validation"], entry["passCriterion"]["rule"]) == ("results_unreadable", None, "held")


@pytest.mark.parametrize("kind", ["nothing", *DAMAGE])
def test_the_result_page_shows_what_can_be_read_and_says_what_cannot(judged, kind):
    client, base, project, bad = judged
    damage, part = DAMAGE.get(kind, (None, None))
    write(project, bad, damage)
    for query in ("", "?includeCurrentLabels=true"):
        reply = client.get(f"{base}/models/{MODEL}/results{query}")
        assert reply.status_code == 200, reply.text
        page = reply.json()
        assert page["confusion"]["cells"] == [[MANY, 0], [2, 2]]
        assert page.get("unreadResults") == (part and [part])
        assert len(page["mistakes"]) == (0 if part == "training" else 2)
        if kind == "nothing":
            assert numbers(page["evaluationFacts"]) == (4, 2, 0)
        else:
            assert page["evaluationFacts"] is None
    listed = next(model for model in client.get(base + "/models").json()["items"] if model["id"] == MODEL)
    assert (listed["metrics"].get("test") or {}).get("missed") == (2 if kind == "nothing" else None)


def test_the_other_rows_of_a_damaged_list_stay_on_the_page(judged):
    client, base, project, bad = judged
    write(project, bad, lambda entry, passed: [result.update({key: [None, *result[key][1:]]}) for result, key in rows_of(entry)])
    page = client.get(f"{base}/models/{MODEL}/results").json()
    assert [row["photoId"] for row in page["mistakes"]] == [bad[1]] and page["unreadResults"] == ["training"]


@pytest.mark.parametrize("task,entry,expected", [
    ("classification", dict(frozenResults=dict(mistakes=[dict(photoId="p", truth="NG", prediction="OK")])), []),
    ("classification", dict(frozenResults=dict(mistakes=[dict(photoId="p", truth="", prediction="OK")])), ["training"]),
    ("classification", dict(evaluation=dict(predictionRows=[dict(photoId="p", prediction="OK")])), ["training"]),
    ("classification", dict(evaluations=5), ["reevaluation"]),
    ("anomaly", dict(frozenResults=dict(photos=[dict(photoId="p", label="good", verdictAtThreshold="OK")])), []),
    ("anomaly", dict(frozenResults=dict(photos=[dict(photoId="p", verdictAtThreshold="OK")])), ["training"]),
    ("segmentation", dict(frozenResults=dict(photos=[dict(photoId="p", defective=False)])), []),
    ("segmentation", dict(frozenResults=dict(photos=[dict(photoId="p")])), ["training"]),
    ("detection", dict(frozenResults=dict(photos=[dict(photoId="p")], mistakes=[dict(photoId="p", missed=[])])), []),
    ("detection", dict(frozenResults=dict(mistakes=[7]), comparisonScores=[1]), ["training", "comparison"]),
    ("text_reading", dict(frozenResults=dict(mistakes=[7])), []),
])
def test_what_counts_as_not_read(tmp_path, task, entry, expected):
    project = dict(project_dir=str(tmp_path), models_dir=str(tmp_path), task=task)
    assert missed_evidence.unreadable(project, MODEL, dict(entry, kind="training")) == expected


def test_the_own_file_of_a_detector_that_cannot_be_read_holds_it(tmp_path):
    project = dict(project_dir=str(tmp_path), models_dir=str(tmp_path), task="detection")
    (tmp_path / MODEL).mkdir()
    path = tmp_path / MODEL / missed_evidence.DETECTION_FILES[0]
    for text, expected in ((json.dumps(dict(mistakes=[])), []), ("{", ["training"]), ("{}", ["training"])):
        path.write_text(text, encoding="utf-8")
        assert missed_evidence.unreadable(project, MODEL, dict(kind="training")) == expected
        facts = dict(defects=40, missed=0)
        assert missed_evidence.keep_misses(project, {}, MODEL, dict(kind="training"), facts) == (None if expected else facts)
