"""One definition per re-check number: the same photos give the same counts wherever they are shown."""
import pytest

from backend.api.v2 import (
    home_summary, operation_trends, pass_progress, pass_stops, review_counts, routes, routing_forecast, stored_results,
)
from backend.api.v2.errors import ApiV2Error
from backend.tests.test_api_v2 import server  # noqa: F401
from backend.tests.test_carried_decisions import trends
from backend.tests.test_crosscheck_resultcounts_2026_12_22 import report
from backend.tests.test_crosscheck_verdict import (
    allow_exception, decide, goodbad, held_pass, model_pass, stand_in, stored_evaluation_pass, terminal, upload,  # noqa: F401
)

# (verdict when inspected, verdict now, processed)
PHOTOS = [("REVIEW", "OK", True), ("REVIEW", "NG", True), ("REVIEW", "REVIEW", True), ("OK", "OK", True),
          ("OK", "NG", True), ("NG", "NG", True), (None, None, False)]
WORDS = {"OK": "합격", "NG": "불합격", "REVIEW": "재검", None: None}


def test_confirming_a_photo_lowers_waiting_and_never_the_number_sent():
    out = review_counts.inspected(PHOTOS)
    assert out == dict(photos=7, judged=6, unprocessed=1, sent=3, waiting=1, passed=2, rejected=3,
                       yieldRate=2 / 5, yieldHigh=2 / 5, reviewRate=3 / 6)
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


def test_the_yield_is_the_range_that_waiting_pass_candidates_leave_open():
    def shown(passed, failed, candidates, others=0):
        out = operation_trends.counts({"total": passed + failed + candidates + others, "pass": passed, "fail": failed,
                                       "pending": candidates + others, "routed": candidates + others, "held_open": candidates})
        assert out["candidates"] == candidates
        return out["yieldRate"], out["yieldHigh"]

    # One waiting photo among 10,000 does not take the yield of a month away.
    assert shown(9_700, 299, 1) == (.97, .9701)
    assert shown(90, 5, 5) == (.9, .95)          # five points: the widest range that is told
    assert shown(90, 4, 6) == (None, None)
    assert shown(0, 0, 3) == shown(0, 2, 2, 1) == (None, None)
    # A waiting photo that nobody saw as good is not in the range.
    assert shown(0, 2, 0, 3) == (0, 0) and shown(6, 11, 0, 1) == (6 / 17, 6 / 17)


def test_the_forecast_and_the_opened_estimate_count_with_one_function():
    assert routing_forecast.routed_counts is review_counts.routed_counts is pass_progress.routed_counts


@pytest.mark.usefixtures("opened_release")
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
    monkeypatch.setattr(review_counts, "settings", lambda *_: "unchanged")
    # The answer names what it was computed from: the settings of that same reading, and the newest evaluation by its time.
    monkeypatch.setattr(routes, "_policy_revision", lambda state: "revision of " + state)
    monkeypatch.setattr(stored_results, "row", lambda *_: dict(evaluations=[
        dict(id="newest", evaluatedAt=3), dict(id="older", evaluatedAt=1)]))
    assert review_counts.model_outlook(None, {}, "m") == dict(
        modelId="m", held=True, progress={"target": .05}, settingsRevision="revision of one reading", evaluationId="newest")
    monkeypatch.setattr(stored_results, "row", lambda *_: {})
    assert review_counts.model_outlook(None, {}, "m")["evaluationId"] is None
    assert seen_by == dict(state="one reading", held=True)


def test_a_first_pass_waits_for_its_second_person_and_a_first_reject_stands():
    # The one reading of the exits says what the verdict is now; the counts take it as it is.
    now = {word: pass_stops.current(word, True) for word in ("OK", "NG")}
    rows = [("REVIEW", now["OK"], True), ("REVIEW", now["NG"], True), ("OK", now["NG"], True), ("REVIEW", "OK", True)]
    out = review_counts.inspected(rows)
    assert (out["waiting"], out["passed"], out["rejected"], out["sent"]) == (1, 1, 2, 3)
    only = review_counts.inspected(rows[:1])
    assert (only["waiting"], only["passed"], only["yieldRate"]) == (1, 0, None)


def test_a_verdict_left_on_an_unprocessed_photo_is_in_no_count():
    before = review_counts.inspected(PHOTOS)
    after = review_counts.inspected(PHOTOS + [("REVIEW", "NG", False), (None, "OK", False), ("OK", "REVIEW", False)])
    assert after["unprocessed"] == before["unprocessed"] + 3
    assert all(after[k] == before[k] for k in ("judged", "sent", "waiting", "passed", "rejected", "yieldRate"))


def test_unknown_answers_are_neither_good_nor_defective():
    rows = [dict(verdict="REVIEW", defective=answer) for answer in (True, False, None)] + [dict(verdict="REVIEW")]
    out = review_counts.routed_counts(rows, True, 0)
    assert (out["review"], out["reviewDefects"], out["reviewGood"], out["reviewUnknown"], out["good"]) == (4, 1, 1, 2, 1)


def test_settings_that_change_while_an_answer_is_computed_start_it_again():
    moments, runs = iter(["a", "b", "b"]), []
    assert review_counts.at_one_moment(lambda: runs.append(1) or len(runs), lambda: next(moments)) == 2
    ever = iter(range(9))
    with pytest.raises(ApiV2Error) as error:
        review_counts.at_one_moment(lambda: None, lambda: next(ever))
    assert error.value.status == 503


@pytest.mark.usefixtures("opened_release")
def test_a_photo_held_at_its_inspection_was_sent_to_a_person_whatever_happens_later(server, monkeypatch):  # noqa: F811
    app, api = server
    _, base, project = goodbad(app, api, "검사할 때 보류한 사진")
    allow_exception(api, base)
    stand_in(monkeypatch, held_pass)
    first = upload(api, base, ["a.png"])
    decide(api, first, terminal(api, first), 1, "NG", 0).raise_for_status()
    # The model passes the same picture now; the earlier reject keeps it for a person.
    stand_in(monkeypatch, model_pass)
    run = upload(api, base, ["a.png"])
    summary = terminal(api, run)
    row = api.get(run + "/photos").json()["items"][0]
    assert row["needsReview"] and (row["verdict"], row["recordedVerdict"]) == ("REVIEW", "OK")

    def sent():
        return trends(api, base)["routed"], dict(report(app, project, run)[0].rows)["처음 재검"]

    assert sent() == (2, 1)
    decide(api, run, summary, 1, "NG", 0).raise_for_status()
    assert sent() == (2, 1)
    api.delete(run + "/photos/1/decision", params=dict(
        revision=1, policyRevision=summary["policyRevision"])).raise_for_status()
    assert sent() == (2, 1)


def test_the_home_counts_start_again_when_the_two_person_share_changes(server, monkeypatch):  # noqa: F811
    app, api = server
    pid, base, _ = goodbad(app, api, "오늘의 집계 시점")
    original, runs = home_summary.summarize, []

    def summarize(project, actor):
        answer = original(project, actor)
        runs.append(project["id"])
        if project["id"] == pid and runs.count(pid) == 1:
            api.put(base + "/review/settings", json={"secondCheckPercent": 100}).raise_for_status()
        return answer

    api.put(base + "/review/settings", json={"secondCheckPercent": 0}).raise_for_status()
    monkeypatch.setattr(home_summary, "summarize", summarize)
    api.get("/api/v2/home").raise_for_status()
    # The home answer also counts the projects of the tests before this one, once each and in any order.
    assert runs.count(pid) == 2 and all(runs.count(other) == 1 for other in set(runs) - {pid})


def keeps_changing(monkeypatch, busy):
    """The two-person settings of this project say something else at every reading while the first page counts it."""
    original, moments, read = review_counts.check_settings, iter(range(9999)), home_summary.store.metadata
    asked = {"id": None}

    def metadata(project):
        asked["id"] = project["id"]
        return read(project)

    monkeypatch.setattr(home_summary.store, "metadata", metadata)
    monkeypatch.setattr(review_counts, "check_settings", lambda state, run_id=None: (
        next(moments) if asked["id"] == busy and run_id is None else original(state, run_id)))


def test_a_project_that_keeps_changing_is_named_and_the_others_are_still_counted(server, monkeypatch):  # noqa: F811
    app, api = server
    busy, _, _ = goodbad(app, api, "설정이 바뀌는 프로젝트")
    quiet, _, _ = goodbad(app, api, "그대로인 프로젝트")
    keeps_changing(monkeypatch, busy)
    answer = api.get("/api/v2/home").raise_for_status().json()
    assert answer["uncounted"] == [dict(projectId=busy, name="설정이 바뀌는 프로젝트")]
    counted = [item["projectId"] for item in answer["items"]]
    assert quiet in counted and busy not in counted
    # Its settings are being saved: nobody is told that it is stopped or has to be restored.
    assert busy not in [stopped["projectId"] for stopped in answer["stoppedProjects"]]
    # A person without a role in the project is not told that it exists.
    monkeypatch.setattr(home_summary.access, "role", lambda *_: None)
    assert api.get("/api/v2/home").raise_for_status().json()["uncounted"] == []


def test_a_project_that_keeps_changing_keeps_its_place_on_the_page(server, monkeypatch):  # noqa: F811
    app, api = server
    made = [goodbad(app, api, name)[0] for name in ("앞의 프로젝트", "저장 중인 프로젝트", "뒤의 프로젝트")]
    listed = [item["projectId"] for item in api.get("/api/v2/home?limit=500").raise_for_status().json()["items"]]
    assert set(made) <= set(listed)
    keeps_changing(monkeypatch, made[1])
    for limit in (1, 2):
        given = []
        for offset in range(0, len(listed), limit):
            page = api.get("/api/v2/home", params=dict(limit=limit, offset=offset)).raise_for_status().json()
            places = [item["projectId"] for item in page["items"] + page["uncounted"]]
            assert sorted(places) == sorted(listed[offset:offset + limit])
            assert [item["projectId"] for item in page["uncounted"]] == [pid for pid in places if pid == made[1]]
            given += places
        assert sorted(given) == sorted(listed)   # each project once


def test_home_uses_a_place_even_when_the_summary_disappears(server, monkeypatch):  # noqa: F811
    app, api = server
    _, _, project = goodbad(app, api, "쪽 경계")
    projects = [dict(project, id=str(i)) for i in range(103)]
    monkeypatch.setattr(home_summary, "visible_projects", lambda request: iter(projects))
    from backend.api.v2 import carried
    monkeypatch.setattr(carried, "ready", lambda project: True)
    original = home_summary.summarize
    template = original(project)
    monkeypatch.setattr(home_summary, "summarize", lambda p, actor: (
        None if p["id"] == "7" else dict(template, projectId=p["id"])))
    first = api.get("/api/v2/home").raise_for_status().json()
    assert first["places"] == 100 and len(first["items"]) == 99
    last = api.get("/api/v2/home", params=dict(offset=first["places"])).raise_for_status().json()
    assert last["places"] == 3
    assert [row["projectId"] for row in first["items"] + last["items"]] == [str(i) for i in range(103) if i != 7]
