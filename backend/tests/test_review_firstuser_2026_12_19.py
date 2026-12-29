"""Independent review (2026-12-19) of the first-user range e22123650..50d2989df.

RF-1: when a classification model has a usable validation score record but its held-out
evaluation cannot be replayed row by row (for example a photo of the test cohort could no
longer be mapped to its photo number), the new score replay returns "no facts" for the
held-out cohort. Before the range the stored confusion matrix still reported the missed
defect, so the designation review required a written reason. After the range both the
held-out facts and the training-role guard read as empty, and the reason is no longer
required. See docs/rebuild/review-firstuser-2026-12-19.md.

The assessment reader is replaced by one that follows ``classification_assessment.read``
(same ``Assessment`` type, the real ``test_rows`` filter, the real counting rule) so the
reproduction does not need a trained network. Everything after it is product code.
"""
import pytest

from backend.api.v2 import classification_assessment, designation, training_options, verdict
from backend.tests.stored_answers import wrong_rows

CLASSES = ["NG", "OK"]
STATE = dict(normal_label="OK", explicit_roles=True, photos={}, jobs={})
# Validation cohort: four defects, four good photos, no class error.
VALIDATION = [("NG", "NG", .99)] * 4 + [("OK", "OK", .99)] * 4
TRAINED_ROLES = dict(normal_label="OK", explicit_roles=True, labels=CLASSES, photos={})


def _entry():
    """A held-out evaluation with one defect classified as good (confidence 95%).

    The photo numbers are missing, as the results route records them when the file of the
    training moment cannot be mapped back (``at_training.get(key)`` is None)."""
    rows = ([dict(photoId=None, name=f"ng-{i}.png", truth="NG", prediction="NG", confidence=.99) for i in range(3)]
            + [dict(photoId=None, name="ng-3.png", truth="NG", prediction="OK", confidence=.95)]
            + [dict(photoId=None, name=f"ok-{i}.png", truth="OK", prediction="OK", confidence=.99) for i in range(4)])
    evaluation = dict(split="test", usedForSelection=False, total=8, correct=7, predictionRows=rows,
                      mistakes=wrong_rows(CLASSES, [[3, 1], [0, 4]]), confusion=dict(labels=CLASSES, cells=[[3, 1], [0, 4]]))
    return dict(kind="training", last_state="done", evaluation=evaluation, manifestDigest="d" * 64)


def _assessment(project, state, model_id, entry, *, recorded_roles=None):
    """``classification_assessment.read`` for a model whose validation scores are recorded."""
    if recorded_roles is not None:
        state = dict(state, normal_label=recorded_roles.get("normal_label"))
    normal = verdict.project_normal_classes(CLASSES, state)
    held_out = classification_assessment.test_rows(entry, CLASSES)
    policy = dict(effectiveThreshold=.9, effectiveDefectThreshold=.6, reviewAllNormal=False,
                  counts=verdict.validation_counts(VALIDATION, normal, .9, .6))
    policy["testCounts"] = verdict.validation_counts(held_out, normal, .9, .6) if held_out else None
    return classification_assessment.Assessment(policy, normal, VALIDATION, held_out)


def project_folder(project):
    from pathlib import Path
    return Path(project["models_dir"]) / "m1"


@pytest.fixture
def project(tmp_path):
    return dict(id="p0000001", task="classification", models_dir=str(tmp_path))


def test_preconditions_the_stored_evaluation_records_one_missed_defect(project, monkeypatch):
    entry = _entry()
    # The held-out rows cannot be replayed (real filter).
    assert classification_assessment.test_rows(entry, CLASSES) is None
    # The stored confusion matrix alone reports the miss, as before the range.
    facts = designation.test_facts(project, STATE, entry["evaluation"])
    assert facts["missed"] == 1 and designation.has_misses(facts)
    # Without a score record the designation inputs keep it (the pre-range path).
    monkeypatch.setattr(classification_assessment, "read", lambda *a, **k: None)
    monkeypatch.setattr(training_options, "recorded_role_state", lambda *a: dict(TRAINED_ROLES))
    assert designation.has_misses(training_options.recorded_test_facts(project, project_folder(project), entry, STATE))
    assert designation.has_misses(designation.classification_training(project, STATE, "m1", entry)["evaluation"])
    # With a score record the validation cohort itself is clean.
    assessment = _assessment(project, STATE, "m1", entry)
    assert assessment.facts("val")["missed"] == 0 and assessment.facts("val")["misclassifiedDefects"] == 0
    assert assessment.facts("test") is None


def test_held_out_miss_is_kept_when_its_scores_cannot_be_replayed(project, monkeypatch):
    monkeypatch.setattr(classification_assessment, "read", _assessment)
    facts = training_options.recorded_test_facts(project, project_folder(project), _entry(), STATE)
    # Absence of replayable scores must not read as "no missed defect" (candidateTest in the preview).
    assert designation.has_misses(facts)


def test_training_role_guard_keeps_the_held_out_miss(project, monkeypatch):
    monkeypatch.setattr(classification_assessment, "read", _assessment)
    monkeypatch.setattr(training_options, "recorded_role_state", lambda *a: dict(TRAINED_ROLES))
    record = designation.classification_training(project, STATE, "m1", _entry())
    # _preview requires a reason when any of these reports a miss.
    assert (designation.has_misses(record.get("evaluation")) or record.get("validationMisclassifiedDefects")
            or record.get("validationMissed"))
