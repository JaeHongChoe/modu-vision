"""One definition per re-check number: the same photos give the same counts wherever they are shown."""
from backend.api.v2 import operation_trends, pass_progress, review_counts, routing_forecast

# (verdict when inspected, verdict now, processed)
PHOTOS = [("REVIEW", "OK", True), ("REVIEW", "NG", True), ("REVIEW", "REVIEW", True), ("OK", "OK", True),
          ("OK", "NG", True), ("NG", "NG", True), (None, None, False)]
WORDS = {"OK": "합격", "NG": "불합격", "REVIEW": "재검", None: None}


def test_confirming_a_photo_lowers_waiting_and_never_the_number_sent():
    out = review_counts.inspected(PHOTOS)
    assert out == dict(photos=7, judged=6, unprocessed=1, sent=3, waiting=1, passed=2, rejected=3,
                       yieldRate=2 / 5, reviewRate=3 / 6)
    settled = review_counts.inspected([(a, "NG" if b == "REVIEW" else b, c) for a, b, c in PHOTOS])
    assert (settled["sent"], settled["reviewRate"], settled["waiting"]) == (3, 3 / 6, 0)


def test_an_unprocessed_photo_is_no_pass_and_leaves_every_other_number_alone():
    counted = review_counts.inspected(PHOTOS[:-1])
    more = review_counts.inspected(PHOTOS + [(None, None, False)] * 5)
    assert more["unprocessed"] == 6 and more["photos"] == 12
    assert {k: v for k, v in more.items() if k not in ("photos", "unprocessed")} == \
        {k: v for k, v in counted.items() if k not in ("photos", "unprocessed")}


def test_nothing_inspected_or_confirmed_is_not_zero_percent():
    assert review_counts.inspected([])["reviewRate"] is None
    waiting = review_counts.inspected([("REVIEW", "REVIEW", True)])
    assert waiting["yieldRate"] is None and waiting["reviewRate"] == 1


def test_ledger_words_and_inspection_codes_count_alike_and_items_add_up():
    assert review_counts.inspected((WORDS[a], WORDS[b], c) for a, b, c in PHOTOS) == review_counts.inspected(PHOTOS)
    parts = [review_counts.inspected(PHOTOS[:3]), review_counts.inspected(PHOTOS[3:])]
    whole = review_counts.inspected(PHOTOS)
    for key in ("photos", "judged", "unprocessed", "sent", "waiting", "passed", "rejected"):
        assert sum(p[key] for p in parts) == whole[key], key


def test_trends_use_the_same_rates():
    out = review_counts.inspected(PHOTOS)
    shown = operation_trends.counts({"total": out["judged"], "pass": out["passed"], "fail": out["rejected"],
                                     "pending": out["waiting"], "routed": out["sent"]})
    assert (shown["yieldRate"], shown["reviewRate"]) == (out["yieldRate"], out["reviewRate"])


def test_the_forecast_and_the_opened_estimate_count_with_one_function():
    assert routing_forecast.routed_counts is review_counts.routed_counts is pass_progress.routed_counts


def test_the_outlook_joins_the_forecast_with_progress_from_the_same_reading(monkeypatch):
    seen_by = {}

    def forecast(request, project, model_id, seen):
        seen["state"] = "one reading"
        return dict(modelId=model_id, held=True)

    monkeypatch.setattr(routing_forecast, "forecast", forecast)
    def build(project, model_id, seen, held):
        seen_by.update(seen, held=held)
        return {"target": .05}

    monkeypatch.setattr(pass_progress, "build", build)
    assert review_counts.model_outlook(None, {}, "m") == dict(modelId="m", held=True, progress={"target": .05})
    assert seen_by == dict(state="one reading", held=True)
