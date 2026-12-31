import pytest

from backend.api.v2.model_use import answer, from_evaluation


def counts(good=5, defects=5, missed=0, rejected=0, deferred=0, review=0):
    return dict(total=good+defects, good=good, defects=defects, missed=missed, rejected=rejected,
                reviewGood=deferred, review=review)


@pytest.mark.parametrize("task", ["classification", "anomaly", "detection", "segmentation"])
@pytest.mark.parametrize("good,defects,missed,expected", [
    (5, 5, 0, "usable"), (4, 5, 0, "too_few"), (5, 4, 0, "too_few"), (0, 7, 0, "too_few"),
    (5, 0, 0, "too_few"), (5, 5, 1, "misses"), (2, 3, 1, "misses"), (6, 4, 2, "not_usable"),
    (5, 5, 3, "not_usable"),
])
def test_own_calls(task, good, defects, missed, expected):
    result = dict(split="val", validationPolicy=dict(counts=counts(good, defects, missed),
                                                      heldCounts=counts(good, defects, 0, 0, good, good+missed)))
    rows = [dict(defective=i >= good, verdictAtThreshold="OK" if i < good+missed else "NG",
                 verdict="REVIEW", score=.1 if i < good+missed else .9) for i in range(good+defects)]
    policy = dict(automaticPassSuspended=True, reviewThreshold=.5, defectThreshold=.7)
    use = from_evaluation(dict(task=task), result, policy, rows, True)
    assert use["code"] == expected
    assert use["missed"] == (missed if defects else None)
    assert use["rangeOnly"] == (good < 5)
    assert use["goodPassed"] == good
    assert (use["split"], use["total"]) == ("val", good + defects)


@pytest.mark.parametrize("unknown", ["good", "defects", "missed", "reviewGood", "review", "rejected", "total"])
def test_missing_count(unknown):
    assert answer(dict(counts(), **{unknown: None}))["code"] == "too_few"


def test_all_review_and_no_pass():
    assert answer(counts(0, 6, review=6))["code"] == "not_usable"
    assert answer(counts(rejected=3, deferred=2, review=2))["noGoodPass"]
    assert answer(counts(rejected=5))["code"] == "not_usable"
    assert "샘플" in answer(counts(1, 1), sample=True)["action"]
    assert "28.4%" in answer(counts(defects=9))["bound"]
    assert "사전 학습" in answer(counts(1, 1), pretrained=True)["action"]


def test_hidden_and_changed():
    project = dict(task="classification")
    result = dict(split="val", validationPolicy=dict(counts=counts()))
    assert from_evaluation(project, dict(result, unreadResults=["training"]), {}, [], False)["code"] == "too_few"
    assert from_evaluation(project, result, dict(regionMismatch="held"), [], False) is None
    assert from_evaluation(project, result, dict(everyPhotoAsked="normal_label_changed"), [], False) is None


@pytest.mark.parametrize("split, other", [("test", "val"), ("val", "test")])
def test_only_the_evaluated_photos_speak_for_a_model(split, other):
    """Clean figures of the other part, or of an earlier count of the same one, never cover a miss that the evaluation records."""
    named = dict(test="testCounts", val="counts")
    facts = dict(split=split, defects=6, missed=1)
    for figures in ({named[other]: counts(9, 9)}, {named[split]: counts(6, 6)}, {named[split]: counts(6, 6), named[other]: counts(9, 9)}, {}):
        use = from_evaluation(dict(task="classification"), dict(split=split, evaluationFacts=facts, validationPolicy=figures), {}, [], False)
        assert (use["split"], use["missed"]) == (split, 1) and use["code"] != "usable", figures


@pytest.mark.parametrize("task", ["classification", "anomaly", "detection", "segmentation"])
@pytest.mark.parametrize("left_out", [dict(countsComplete=False), dict(unreadResults=["x"])])
def test_a_model_with_incomplete_counts_is_never_usable(task, left_out):
    """However clean the figures are that were counted."""
    rows = [dict(defective=i >= 6, verdictAtThreshold="NG" if i >= 6 else "OK", verdict="NG" if i >= 6 else "OK", score=.1 if i < 6 else .9)
            for i in range(12)]
    whole = dict(split="test", validationPolicy=dict(testCounts=counts(6, 6), counts=counts(6, 6)), evaluationFacts=dict(defects=6, missed=0))
    policy = dict(automaticPassSuspended=True, reviewThreshold=.5, defectThreshold=.7)
    assert from_evaluation(dict(task=task), whole, policy, rows, True)["code"] == "usable"
    use = from_evaluation(dict(task=task), dict(whole, **left_out), policy, rows, True)
    assert use["code"] == "too_few" and use["missed"] is None and use["total"] is None


@pytest.mark.parametrize("size,errors,wrong", [(4, 4, []), (5, 4, []), (5, 5, ["good"])])
def test_whole_class(size, errors, wrong):
    # One other good photo passes so the independent no-good-pass rule does not decide this case.
    matrix = dict(labels=["good", "other good", "reject"], cells=[[size-errors, 0, errors], [0, 1, 0], [1, 0, 5]])
    use = answer(counts(size + 1, 6, 1, rejected=errors), confusion=matrix)
    assert use["wrongClasses"] == wrong
    assert ("다시 학습" in use["action"]) == bool(wrong)
    # The rows of the confusion table and the table of the answer are two things.
    passed = size + 1 - errors
    assert use["cells"] == dict(defectPassed=1, defectReview=0, defectRejected=5, goodPassed=passed, goodReview=0,
                                goodRejected=errors)
    assert answer(counts(size + 1, 6, 1, rejected=errors))["cells"] == use["cells"]


def test_pretraining_and_partial_counts():
    policy = dict(counts=counts(), reason="trained_from_nothing", noPassLine=True)
    # A classifier without a file may be the operating model: its own figures say what it is worth.
    use = from_evaluation(dict(task="classification"), dict(split="val", validationPolicy=policy), {}, [], False)
    assert use == answer(counts(), no_line=True, split="val") and "사람이 확인합니다" in use["sentence"]
    unused = dict(used=False, reason="file_missing")   # the other record of the same fact says the same
    assert use == from_evaluation(dict(task="classification"), dict(split="val", validationPolicy=policy, pretrainedWeights=unused),
                                  {}, [], False)
    for result in (dict(validationPolicy=policy), dict(pretrainedWeights=unused)):
        use = from_evaluation(dict(task="detection"), result, {}, [], False)
        assert use["code"] == "not_usable" and "승인된 사전 학습 파일" in use["action"]
    assert answer(dict(missed=2))["code"] == "misses"
    assert answer(dict(missed=0))["bound"] is None


def test_segmentation_compares_validation_photos_at_current_threshold():
    photos = [dict(split="val", defective=i >= 5, score=.1, verdict="REVIEW") for i in range(10)]
    test = [dict(split="test", defective=i >= 5, verdictAtThreshold="NG" if i >= 5 else "OK") for i in range(10)]
    use = from_evaluation(dict(task="segmentation"), dict(photos=photos + test),
                          dict(reviewThreshold=.5, automaticPassSuspended=True), test, True)
    assert use["missed"] == 5
    assert use["code"] == "not_usable"
    assert "검증 사진" in use["sentence"]
    assert (use["split"], use["total"]) == ("val", 10) and sum(use["cells"].values()) == 10


def test_clean_validation_cannot_erase_test_misses_at_the_current_threshold():
    val = [dict(split="val", defective=i >= 5, score=.1 if i < 5 else .9) for i in range(10)]
    test = [dict(split="test", defective=i >= 5, score=.1) for i in range(12)]
    use = from_evaluation(dict(task="segmentation"), dict(photos=val + test),
                          dict(reviewThreshold=.5, automaticPassSuspended=True), val, True)
    assert use["missed"] == use["defects"] == 7
    assert use["code"] == "not_usable"
    assert "검증 사진" not in use["sentence"]
    assert (use["split"], use["total"]) == ("test", 12) and sum(use["cells"].values()) == 12


def test_the_table_holds_every_compared_photo_once():
    use = answer(dict(total=17, good=8, defects=9, missed=4, rejected=1, reviewGood=2, review=5))
    assert use["cells"] == dict(defectPassed=4, defectReview=3, defectRejected=2, goodPassed=5, goodReview=2, goodRejected=1)
    assert sum(use["cells"].values()) == 17
    assert answer(counts(6, 0))["cells"]["goodPassed"] == 6
    # A part that is unknown or does not fit leaves no table, never one that does not add up.
    for change in (dict(review=None), dict(rejected=None), dict(total=18), dict(review=1), dict(review=8), dict(missed=10)):
        got = answer(dict(dict(total=17, good=8, defects=9, missed=4, rejected=1, reviewGood=2, review=5), **change))
        assert got["cells"] is None, change


def test_the_bound_is_one_number_with_and_without_misses():
    clean = answer(counts(defects=9))
    assert clean["missUpper95"] == 28.4 and "28.4%" in clean["bound"]
    assert clean["missUnits"] == 9
    parts = answer(counts(defects=9), units=6)
    assert parts["missUpper95"] == 39.4 and "39.4%" in parts["bound"]
    assert parts["missUnits"] == 6
    missed = answer(counts(good=8, defects=9, missed=4))
    assert missed["bound"] is None and missed["missUpper95"] == 74.9
    assert missed["missUnits"] == 9
    # A missed photo is not assigned to a part.
    assert answer(counts(good=8, defects=9, missed=4), units=6)["missUpper95"] is None
    assert answer(counts(good=8, defects=9, missed=4), units=9)["missUpper95"] == 74.9
    # The percentage and what it was counted on come and go together.
    unknown = answer(counts(good=8, defects=9, missed=4), units=6)
    assert unknown["missUpper95"] is None and unknown["missUnits"] is None and answer({})["missUnits"] is None
    assert answer(counts(6, 0))["missUpper95"] is None and answer({})["missUpper95"] is None


@pytest.mark.parametrize("use,step,short", [
    (answer(counts(3, 6)), "photos", ["good"]),
    (answer(counts(3, 3)), "photos", ["defect", "good"]),
    (answer(counts(3, 3), sample=True), "inspect", ["defect", "good"]),
    (answer(counts(6, 6, 1)), "misses", []),
    (answer(counts(6, 6, 6)), "advanced", []),
    (answer(counts(6, 6)), "inspect", []),
    (answer({}), "records", []),
])
def test_the_step_and_the_short_class_come_with_the_sentence(use, step, short):
    assert (use["step"], use["short"], use["shortLabel"]) == (step, short, None)


def test_the_next_step_of_a_good_model_names_a_way_to_automatic_pass_only_where_there_is_one(monkeypatch):
    from backend import release_gate

    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", False)
    assert answer(counts(6, 6))["action"] == "검사에서 합격 후보를 확인하십시오."
    monkeypatch.setattr(release_gate, "AUTOMATIC_PASS", True)
    assert answer(counts(6, 6))["action"] == "자동 합격 조건을 확인하십시오."
