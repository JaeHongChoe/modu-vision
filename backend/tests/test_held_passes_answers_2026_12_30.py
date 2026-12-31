"""What the comparison of the customer journey accepts of an installation whose model passed photos without a person until the
update to the release that offers no automatic pass.

``held_passes_answers.json`` holds parts of real answers of such an installation, from synthetic photos: the published version,
and the present one after the update (docs/rebuild/customer-life-2026-12-30.md, section 5)."""
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from backend.api.v2 import calibration, review_counts
from backend.tests.test_closed_release_answers_2026_12_30 import MODEL, PROJECT, comparison, must_refuse
from scripts.acceptance import customer_api

LINE = json.loads((Path(__file__).parent / "fixtures/held_passes_answers.json").read_text(encoding="utf-8"))
RUN = PROJECT + "/inspections/run4"
SEARCH = PROJECT + "/decision-search?q=.png"
SUMMARY = next(path for path in LINE["before"] if "/decision-summary?" in path)


@pytest.fixture
def held(tmp_path, monkeypatch, capsys):
    return comparison(LINE["before"], tmp_path, monkeypatch, capsys)


def first(items, **values):
    return next(item for item in items if all(item.get(key) == value for key, value in values.items()))


def test_the_photos_passed_before_the_update_wait_for_a_person_everywhere(held):
    passes = [row for path, body in LINE["before"].items() if path.endswith("/photos") for row in body["items"]
              if row["verdict"] == "OK" and not row["decision"]]
    assert len(passes) > 30   # else nothing is proved here
    for step in ("compare", "restore-1", "restore-2"):
        assert held(step, LINE["compare"]) == []


@pytest.mark.parametrize("path", [path for path in LINE["before"] if LINE["before"][path] != LINE["compare"][path]])
def test_an_answer_of_the_version_before_the_update_is_refused(held, path):
    answers = deepcopy(LINE["compare"])
    answers[path] = deepcopy(LINE["before"][path])
    must_refuse(held, answers)
    assert held("compare", LINE["compare"]) == []
    must_refuse(held, answers, step="restore-1")


HELD = {
    "one photo is still passed": (RUN + "/photos", lambda a: first(a["items"], recordedVerdict="OK").update(verdict="OK")),
    "a held photo without its reason": (RUN + "/photos", lambda a: first(a["items"], recordedVerdict="OK").update(reasonCode=None)),
    "another reason": (RUN + "/rows", lambda a: first(a["items"], recordedVerdict="OK").update(reasonMessage="다시 검사하십시오.")),
    "the verdict of the day is lost": (RUN + "/photos", lambda a: first(a["items"], recordedVerdict="OK").pop("recordedVerdict")),
    "nothing says why it may not leave": (RUN + "/rows", lambda a: first(a["items"], recordedVerdict="OK").update(handoutStop=None)),
    "a reject is held as well": (RUN + "/photos", lambda a: first(a["items"], verdict="NG").update(verdict="REVIEW")),
    "a list tells the old verdict": (SEARCH, lambda a: first(a["items"], recordedVerdict="합격").update(verdict="합격")),
    "a list lost the old verdict": (SEARCH, lambda a: first(a["items"], recordedVerdict="합격").update(recordedVerdict=None)),
    "one photo more is held": (RUN, lambda a: a["counts"].update(REVIEW=a["counts"]["REVIEW"] + 1)),
    "the waiting photos of an inspection": (RUN, lambda a: a.update(reviewCount=a["reviewCount"] - 1)),
    "a pass is counted twice": (PROJECT + "/inspections", lambda a: a["items"][0]["counts"].update(OK=1)),
    "a pass is in no number": (SUMMARY, lambda a: a.update(waiting=a["waiting"] - 1)),
    "a pass is still counted": (SUMMARY, lambda a: a.update(passed=a["passed"] + 1)),
    "a day lost a photo": (PROJECT + "/operation-trends", lambda a: a["days"][-1].update(pending=a["days"][-1]["pending"] - 1)),
    "the period lost a photo": (PROJECT + "/operation-trends", lambda a: a["totals"].update(passed=0)),
    "a yield while passes wait": (PROJECT + "/operation-trends", lambda a: a["totals"].update(yieldRate=.01)),
    "the candidates are not told": (PROJECT + "/operation-trends", lambda a: a["days"][-1].update(candidates=0)),
    "the report of the day": (PROJECT + "/drift", lambda a: a["days"][-1]["verdictMix"].update(재검=1)),
    "an alert appears": (PROJECT + "/drift", lambda a: a["days"][-1].update(status="alert")),
    "the rate of the model is set aside": (PROJECT + "/drift", lambda a: a["days"][-1].update(reviewJudged=False)),
    "a held photo is in no queue": (PROJECT + "/review", lambda a: a["items"].pop()),
    "a held photo is twice in the queue": (PROJECT + "/review", lambda a: a["items"].append(a["items"][-1])),
    "another photo is in the queue": (PROJECT + "/review", lambda a: a["items"][-1].update(photoName="other.png")),
    "the number of the queue": (PROJECT + "/review", lambda a: a["counts"].update(inspection=0)),
    "the start page says that passes are open": ("/home", lambda a: a["items"][0].update(automaticPassHeld=False)),
    "the start page counts less": ("/home", lambda a: a["items"][0].update(awaitingReviewCount=0)),
    "the start page leads elsewhere": ("/home", lambda a: a["items"][0].update(reviewRunId="run1")),
    "the start page tells an opening": ("/home", lambda a: a["items"][0].update(latestFieldNotice=dict(type="field_gate_opened"))),
    "the rule still opens": (MODEL + "/designation-preview", lambda a: a["passCriterion"].update(rule="stored_evaluation")),
    "the policy still opens": (PROJECT, lambda a: a["validationPolicy"].update(reviewAllNormal=False)),
    "the evidence still opens": (MODEL + "/results", lambda a: a["operatingEvidence"].update(status="open")),
    "the chart still opens": (MODEL + "/evaluation-charts", lambda a: a["preview"].update(automaticPassHeld=False)),
    "an opened forecast": (MODEL + "/calibration", lambda a: a["before"].update(opened=a["before"]["held"])),
    "no revision": (MODEL + "/calibration", lambda a: a.update(previewRevision=None)),
    "less work than there is": (MODEL + "/routing-forecast", lambda a: a["evaluation"].update(toPerson=a["evaluation"]["toPerson"] - 1)),
    "a part of a photo": (MODEL + "/routing-forecast", lambda a: a["evaluation"].update(rejectSample=1.5)),
    "a range that is too narrow": (MODEL + "/routing-forecast", lambda a: a["evaluation"].update(personShareHigh=.54)),
    "the work of a day": (MODEL + "/routing-forecast", lambda a: a["daily"].update(toPerson=a["daily"]["toPerson"] + 1)),
    "the confirmed photos": (MODEL + "/routing-forecast", lambda a: a["fieldBatch"].update(review=0)),
}


@pytest.mark.parametrize("path, spoil", HELD.values(), ids=HELD)
@pytest.mark.parametrize("step", ["compare", "restore-1"])
def test_any_other_word_about_the_held_passes_is_refused(held, step, path, spoil):
    assert held("compare", LINE["compare"]) == []
    answers = deepcopy(LINE["compare"])
    spoil(answers[path])
    assert answers[path] != LINE["compare"][path]
    must_refuse(held, answers, step=step)


def test_a_pass_whose_reject_was_taken_back_waits_with_its_own_reason(held):
    """The published history does not say what was taken back. The photo is decided again, and is no pass candidate."""
    path, row = next((path, row) for path, body in LINE["compare"].items() if path.endswith("/photos")
                     for row in body["items"] if row.get("returnedFor") == "legacy_history")
    assert first(LINE["before"][path]["items"], id=row["id"])["verdict"] == "OK"
    run = path.removesuffix("/photos")
    spoiled = [
        (path, lambda a: first(a["items"], id=row["id"]).update(needsReview=False)),
        (path, lambda a: first(a["items"], id=row["id"]).update(reasonMessage="합격입니다.")),
        (run, lambda a: a.update(needsReviewCount=0)),
        (run, lambda a: a.update(state="completed")),
        ("/home", lambda a: a["items"][0].update(needsReviewCount=0)),
        (PROJECT + "/review", lambda a: a["counts"].update(blocked=0)),
        (PROJECT + "/review", lambda a: first(a["items"], kind="blocked").update(reason="uncertain"))]
    for where, spoil in spoiled:
        answers = deepcopy(LINE["compare"])
        spoil(answers[where])
        must_refuse(held, answers)
    told = LINE["compare"][run + "/results.csv"]
    assert row["reasonMessage"] in told
    must_refuse(held, dict(LINE["compare"], **{run + "/results.csv": told.replace(row["reasonMessage"], "")}))


@pytest.mark.parametrize("path", [SEARCH + "&format=csv", SEARCH + "&format=jsonl", RUN + "/results.csv"])
def test_a_file_that_still_tells_the_pass_is_refused(held, path):
    assert "재검" in LINE["compare"][path]
    must_refuse(held, dict(LINE["compare"], **{path: LINE["compare"][path].replace("재검", "합격")}))


def test_a_photo_of_the_random_sample_keeps_the_answer_of_the_model_to_itself(held):
    path, row = next((path, row) for path, body in LINE["compare"].items() if path.endswith("/photos")
                     for row in body["items"] if row["reasonCode"] == "audit_sample")
    answers = deepcopy(LINE["compare"])
    first(answers[path]["items"], id=row["id"])["prediction"] = "양품"
    must_refuse(held, answers)


@pytest.mark.parametrize("passed, failed, candidates", [(0, 0, 0), (0, 0, 3), (2, 136, 39), (90, 5, 5), (90, 4, 5), (1, 0, 0)])
def test_the_yield_is_the_yield_of_the_product(passed, failed, candidates):
    said = customer_api.yields(passed, failed, candidates)
    rates = review_counts.rates(1, passed, failed, candidates, 0, candidates)
    assert said == dict(candidates=candidates, yieldRate=rates["yieldRate"], yieldHigh=rates["yieldHigh"])


@pytest.mark.parametrize("k, n", [(0, 6), (6, 6), (1, 6), (36, 68), (3, 106), (250, 500)])
def test_the_interval_is_the_interval_of_the_product(k, n):
    assert customer_api.interval95(k, n) == pytest.approx(calibration.interval95(k, n), rel=1e-9)


@pytest.mark.parametrize("passes", [0, 1])
def test_a_share_of_rechecks_that_only_the_hold_makes_is_no_alert(monkeypatch, passes):
    """``drift_days.summarize``: a day on which the model could pass nothing is not judged by its re-checks."""
    row = dict(verdict="REVIEW", decision=None, heldModelGood=True, fieldAssignment=dict(assignedAt=0))
    records = object.__new__(customer_api.Records)
    records.zone, records.runs = customer_api.timezone.utc, [dict(id="run1")]
    records.rows = dict(run1=[row, *[dict(row, verdict="OK")] * passes])
    alert = dict(metric="reviewRate")
    day = dict(day="1970-01-01", status="alert", alerts=[alert, dict(metric="brightness")], verdictMix={"합격": passes, "재검": 1})
    says = customer_api.days_say(customer_api.PROJECT + "/drift", dict(days=[day]), records)
    assert says["days", 0, "reviewJudged"] is bool(passes)
    assert says.get(("days", 0, "alerts")) == (None if passes else [dict(metric="brightness")])


DAILY = [PROJECT + name for name in ("/drift", "/operation-trends")]


def next_day(body):
    """The same answer asked after midnight: the first day has left, and one without a photo has come."""
    days = [*body["days"][1:], dict(deepcopy(body["days"][0]), day=str(date.fromisoformat(body["days"][-1]["day"]) + timedelta(1)))]
    return dict(body, days=days) | {key: str(date.fromisoformat(body[key]) + timedelta(1)) for key in ("start", "end") if key in body}


@pytest.fixture
def after_midnight(held, monkeypatch):
    today = date.fromisoformat(LINE["before"][DAILY[0]]["days"][-1]["day"]) + timedelta(1)
    monkeypatch.setattr(customer_api, "clock", lambda: datetime(today.year, today.month, today.day, 0, 5, tzinfo=timezone.utc))
    return held, dict(deepcopy(LINE["compare"]), **{path: deepcopy(next_day(LINE["compare"][path])) for path in DAILY})


def test_midnight_between_two_answers_is_no_difference(after_midnight):
    held, answers = after_midnight
    assert held("compare", LINE["compare"]) == []   # the update before midnight, the restore after it
    assert held("restore-1", answers) == []
    assert held("compare", answers) == []   # both after midnight
    assert held("restore-2", answers) == []


@pytest.mark.parametrize("path", DAILY)
@pytest.mark.parametrize("change", ["photos moved with the day", "a count", "a day is missing", "a day later", "it is not midnight yet"])
def test_midnight_excuses_nothing_else(after_midnight, monkeypatch, path, change):
    held, answers = after_midnight
    assert held("compare", answers) == []
    days = answers[path]["days"]
    if change == "photos moved with the day":
        days[-2], days[-1] = dict(days[-1], day=days[-2]["day"]), dict(days[-2], day=days[-1]["day"])
    elif change == "a count":
        key = "total" if "total" in days[-2] else "volume"
        days[-2][key] -= 1
    elif change == "a day is missing":
        days.pop(0)
    elif change == "a day later":
        answers[path] = next_day(answers[path])
    else:
        now = customer_api.clock()
        monkeypatch.setattr(customer_api, "clock", lambda: now - timedelta(hours=1))
    for step in ("compare", "restore-1"):
        must_refuse(held, answers, step=step)


@pytest.mark.parametrize("rejected, percent, drawn", [
    (34, 5, 1), (34, 0, 0), (34, 100, 34), (0, 0, 0), (0, 5, 0), (0, 100, 0), (1, 100, 1), (1, 50, 0)])
def test_the_work_after_the_hold_is_the_work_that_the_product_counts(rejected, percent, drawn):
    path = MODEL + "/routing-forecast"
    left, right = deepcopy(LINE["before"][path]), deepcopy(LINE["compare"][path])
    left["auditPercent"] = right["auditPercent"] = percent
    left["evaluation"].update(rejected=rejected, photos=34 + rejected)
    rows = [dict(verdict="REVIEW", defective=False)] * 34 + [dict(verdict="NG", defective=True, drawn=i < drawn) for i in range(rejected)]
    counts = review_counts.routed_counts(rows, True, percent, "test", lambda row: row["drawn"])
    right["evaluation"].update(rejectSample=counts["rejectSample"])
    calibrated = LINE["before"][MODEL + "/calibration"]
    says = customer_api.workload_says(left, right, None, calibrated)
    for key in ("review", "rejectSample", "toPerson", "personShare", "personShareLow", "personShareHigh"):
        assert says["evaluation", key] == pytest.approx(counts[key], abs=1e-9), key
    for wrong in {0: [1], 100: [rejected - 1]}.get(percent, []) if rejected else []:
        right["evaluation"].update(rejectSample=wrong)
        assert customer_api.workload_says(left, right, None, calibrated) is None


FORECAST = MODEL + "/routing-forecast"


def of_the_work(monkeypatch, before, after, card=None):
    """What the rules of the added fields say against. The published answers are ``before``, by their path."""
    monkeypatch.setattr(customer_api, "step", "compare", raising=False)
    monkeypatch.setattr(customer_api, "published", before.get)
    left = before[FORECAST]
    right = dict(left, evaluation=dict(left["evaluation"], **after), modelUse=card)
    group = customer_api.grouped("/api/v2" + FORECAST)
    return {place for place in customer_api.unnamed(group, "/api/v2" + FORECAST, left, right) if place.startswith(".evaluation.")}


def test_the_passes_of_the_published_version_are_the_held_passes(monkeypatch):
    before = {FORECAST: LINE["before"][FORECAST]}
    assert (before[FORECAST]["evaluation"]["passed"], before[FORECAST]["evaluation"]["review"]) == (34, 0)
    assert of_the_work(monkeypatch, before, dict(modelReview=0, heldPasses=34)) == set()
    for wrong in (dict(modelReview=34, heldPasses=0), dict(modelReview=1, heldPasses=33), dict(modelReview=0, heldPasses=33),
                  dict(modelReview=False, heldPasses=34), dict(modelReview=None, heldPasses=34), dict(modelReview=None, heldPasses=None)):
        assert of_the_work(monkeypatch, before, wrong), wrong


@pytest.fixture
def one_sum():
    """A model that the published version held: three good photos and a defect called good, one unsure, one reject."""
    photos = [dict(defective=False, predicted="OK", score=score) for score in (.9, .8, .7)] + [
        dict(defective=True, predicted="OK", score=.95), dict(defective=False, predicted="NG", score=.5), dict(defective=True, predicted="NG", score=.9)]
    chart = dict(preview=dict(normalLabels=["OK"], photos=photos, currentDefectThreshold=.6, sweep=[]))
    counts = product_counts(photos)
    policy = dict(reason="no_training_pass_cutoff", effectiveThreshold=1., counts=counts)
    evaluation = dict(split="val", photos=6, passed=0, rejected=1, review=5)
    return {MODEL + "/evaluation-charts": chart, MODEL + "/results": dict(validationPolicy=policy),
            FORECAST: dict(held=True, evaluation=evaluation)}


def product_counts(photos):
    from backend.api.v2 import verdict
    return verdict.validation_counts([("defect" if one["defective"] else "OK", one["predicted"], one["score"]) for one in photos],
                                     ["OK"], 1., .6, True)


def test_one_sum_of_the_published_version_is_divided_by_its_own_photos(monkeypatch, one_sum):
    assert of_the_work(monkeypatch, one_sum, dict(modelReview=1, heldPasses=4)) == set()
    for own in (0, 2, 5):
        assert of_the_work(monkeypatch, one_sum, dict(modelReview=own, heldPasses=5 - own)), own
    assert of_the_work(monkeypatch, one_sum, dict(modelReview=None, heldPasses=None))


def test_one_sum_of_a_test_is_divided_as_the_card_of_the_same_answer(monkeypatch, one_sum):
    one_sum[FORECAST]["evaluation"]["split"] = "test"
    card = dict(split="test", cells=dict(goodPassed=3, goodReview=1, goodRejected=0, defectPassed=1, defectReview=0, defectRejected=1))
    assert of_the_work(monkeypatch, one_sum, dict(modelReview=1, heldPasses=4), card) == set()
    assert of_the_work(monkeypatch, one_sum, dict(modelReview=2, heldPasses=3), card)
    # Nothing tells the parts: they are still no other sum than the published one, or not told at all.
    assert of_the_work(monkeypatch, one_sum, dict(modelReview=2, heldPasses=3)) == set()
    assert of_the_work(monkeypatch, one_sum, dict(modelReview=None, heldPasses=None)) == set()
    assert of_the_work(monkeypatch, one_sum, dict(modelReview=2, heldPasses=4))
