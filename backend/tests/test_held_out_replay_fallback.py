"""A held-out result that cannot be replayed never reads as fewer misses than its stored record (RF-1).

When a classification model has a validation score record but its held-out rows cannot be
recomputed, the stored evaluation stands on the result screen, the model list and in the
designation review. The review also asks for a written reason and says in one sentence how many
held-out rows could not be matched. Automatic pass rules do not change.
"""
import pytest

from backend.api.v2 import classification_assessment, evaluation_orientation, store
from backend.tests.evaluation_record import with_measured_files
from backend.tests.test_api_v2 import create, server  # noqa: F401
from backend.tests.test_v2_evaluation_charts import MODEL, PIDS, seed_classifier, seeded  # noqa: F401

CLASSES = ["NG", "OK"]
VALIDATION = [("OK", "OK", .99), ("NG", "NG", .9), ("NG", "NG", .85), ("NG", "NG", .8)]
# Held-out cohort: two of three defects classified as good.
MISSED = [("OK", "OK", .88), ("NG", "OK", .53), ("NG", "OK", .94), ("NG", "NG", .9)]
MISSED_MATRIX = [[1, 2], [0, 1]]
CLEAN = [("OK", "OK", .88), ("NG", "NG", .93), ("NG", "NG", .94), ("NG", "NG", .9)]
CLEAN_MATRIX = [[3, 0], [0, 1]]


def _evaluation(rows, cells):
    # A real evaluation records that it read every photo upright.
    return dict({evaluation_orientation.READ: True}, split="test", total=len(rows),
                correct=sum(t == p for t, p, _ in rows), usedForSelection=False,
                confusion=dict(labels=CLASSES, cells=[list(r) for r in cells]),
                predictionRows=[dict(photoId=PIDS[10 + i], name=f"test-{i}.png", truth=t, prediction=p, confidence=c)
                                for i, (t, p, c) in enumerate(rows)])


def _break(entry, reason):
    """Damage the held-out record in one way. Returns the rows that cannot be matched."""
    evaluation = entry["evaluation"]
    rows = evaluation["predictionRows"]
    if reason == "missing_photo":
        rows[1]["photoId"] = None
        return 1
    if reason == "missing_confidence":
        rows[0]["confidence"] = None
        return 1
    if reason == "duplicate_photo":
        rows[2]["photoId"] = rows[1]["photoId"]
        return 1
    if reason == "confusion_mismatch":
        # The rows say one more defect was rejected than the recorded matrix.
        rows[1]["prediction"] = "NG"
        return len(rows)
    if reason == "fixed_results_mismatch":
        entry["frozenResults"] = dict(modelId=MODEL, split="test", total=len(rows), correct=0, mistakes=[],
                                      confusion=dict(labels=CLASSES, cells=[[0, 3], [0, 1]]))
        return len(rows)
    assert reason == "used_for_selection"
    evaluation["usedForSelection"] = True
    return len(rows)


REASONS = ["missing_photo", "missing_confidence", "duplicate_photo", "confusion_mismatch",
           "fixed_results_mismatch", "used_for_selection"]


@pytest.mark.parametrize("reason", REASONS)
def test_replay_names_why_and_how_many_rows_could_not_be_matched(reason):
    entry = dict(evaluation=_evaluation(MISSED, MISSED_MATRIX))
    assert classification_assessment.replay(entry, CLASSES) == (list(MISSED), None)
    unmatched = _break(entry, reason)
    scores, problem = classification_assessment.replay(entry, CLASSES)
    assert scores is None and classification_assessment.test_rows(entry, CLASSES) is None
    assert problem == dict(reason=reason, rows=len(MISSED), unmatched=unmatched)
    # No held-out record at all is not a failed replay.
    assert classification_assessment.replay(dict(evaluation=dict(split="val")), CLASSES) == (None, None)


def _seed(api, project_of, name, rows, cells, reason):
    pid = create(api, name, "classification")
    project = project_of(pid)
    seed_classifier(project, {"classes": CLASSES, "passGate": {"cutoff": .8739, "normalClass": "OK"}}, VALIDATION)
    with store.transaction(project) as state:
        entry = state["jobs"][MODEL]
        entry["splitCounts"] = dict(train=12, val=4, test=4)
        entry["evaluation"] = _evaluation(rows, cells)
        unmatched = _break(entry, reason)
    with_measured_files(project, MODEL)
    return pid, f"/api/v2/projects/{pid}", f"/api/v2/projects/{pid}/models/{MODEL}", unmatched


def _stored_missed(reason):
    # The fixed results are what the stored record shows when they exist.
    return 3 if reason == "fixed_results_mismatch" else 2


@pytest.mark.parametrize("reason", REASONS)
def test_stored_held_out_miss_stands_on_every_surface(seeded, reason):
    _, api, project_of = seeded
    pid, base, path, unmatched = _seed(api, project_of, "시험 기록 대조 " + reason, MISSED, MISSED_MATRIX, reason)
    stored = _stored_missed(reason)

    result = api.get(path + "/results").json()
    assert result["evaluationFacts"]["split"] == "test" and result["evaluationFacts"]["missed"] == stored

    listing = api.get(base + "/models").json()["items"][0]["metrics"]
    assert listing["test"]["missed"] == stored and listing["test"]["notRecomputed"] == unmatched
    assert (listing["val"] or {}).get("notRecomputed") is None

    dialog = api.get(path + "/designation-preview").json()
    assert dialog["candidateTest"]["missed"] == stored
    assert dialog["candidateHeldOut"] == dict(reason=reason, rows=len(MISSED), unmatched=unmatched)
    assert dialog["reasonRequired"] and dialog["warning"] == "missed_defects"
    # Automatic pass rules are unchanged: an unconfirmed held-out record never opens it.
    assert dialog["passCriterion"]["rule"] == "held"

    refused = api.put(path + "/active", json={})
    assert refused.status_code == 422 and refused.json()["code"] == "reason_required"
    api.put(path + "/active", json={"reason": "시험 사진 기록을 다시 확인합니다."}).raise_for_status()


@pytest.mark.parametrize("reason", ["missing_photo", "used_for_selection"])
def test_a_held_out_result_that_could_not_be_recomputed_asks_for_a_reason(seeded, reason):
    _, api, project_of = seeded
    pid, base, path, unmatched = _seed(api, project_of, "다시 계산하지 못한 시험 " + reason, CLEAN, CLEAN_MATRIX, reason)

    dialog = api.get(path + "/designation-preview").json()
    assert dialog["candidateTest"]["missed"] == 0
    assert dialog["warning"] == "held_out_not_recomputed" and dialog["reasonRequired"]
    assert dialog["passCriterion"]["rule"] == "held"
    listing = api.get(base + "/models").json()["items"][0]["metrics"]
    assert listing["test"]["missed"] == 0 and listing["test"]["notRecomputed"] == unmatched

    refused = api.put(path + "/active", json={})
    assert refused.status_code == 422
    sentence = f"시험 사진 4장 중 {unmatched}장의 기록을 대조하지 못해 시험 결과를 다시 계산하지 못했고 저장된 결과로 판단했습니다."
    assert refused.json()["message"] == sentence + " 지정 사유를 적으십시오."
    api.put(path + "/active", json={"reason": "시험 사진 기록을 확인했습니다."}).raise_for_status()


def test_a_replayed_held_out_result_needs_no_extra_reason(seeded):
    _, api, project_of = seeded
    pid = create(api, "다시 계산한 시험", "classification")
    project = project_of(pid)
    seed_classifier(project, {"classes": CLASSES, "passGate": {"cutoff": .8739, "normalClass": "OK"}}, VALIDATION)
    with store.transaction(project) as state:
        state["jobs"][MODEL]["splitCounts"] = dict(train=12, val=4, test=4)
        state["jobs"][MODEL]["evaluation"] = _evaluation(CLEAN, CLEAN_MATRIX)
    with_measured_files(project, MODEL)
    path = f"/api/v2/projects/{pid}/models/{MODEL}"
    dialog = api.get(path + "/designation-preview").json()
    assert dialog.get("candidateHeldOut") is None and dialog["warning"] is None and not dialog["reasonRequired"]
    listing = api.get(f"/api/v2/projects/{pid}/models").json()["items"][0]["metrics"]
    assert listing["test"].get("notRecomputed") is None
