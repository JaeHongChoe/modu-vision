"""What the server says of a model whose evaluation was made again, and of test photos that are not those of the training
(docs/rebuild/result-facts-2026-12-30.md). The five good and five defective photos are those of the second reader's cases."""
from copy import deepcopy
from datetime import datetime, timezone

import pytest

from backend.api.v2 import (
    display_names, evaluation_charts, evaluation_orientation, inspection_region, model_manifests, model_use, report_tables,
    response_models, review_counts, routes, routing_forecast, store, stored_results, training_options,
)
from backend.tests.test_api_v2_report_cover import PROJECT, named  # noqa: F401
from backend.tests.test_crosscheck_resultpage_2026_12_30 import retest, source  # noqa: F401

DAY = "2026-12-30T00:00:00+00:00"


def as_stored_before(entry):
    """The evaluation as the version before this one kept it: the passes stand, and no row says whether its photo is good."""
    metrics = entry["evaluations"][0]["metrics"]
    for call in metrics["photos"]:
        call.pop("defective", None)
        if call["modelVerdict"] == "OK":
            call["verdict"] = "OK"
    metrics.update(review=0)
    return metrics


def answered(monkeypatch, source, suspended, latest=True, rows=()):  # noqa: F811
    """The forecast of the same model with another rule in force, or without an evaluation made again."""
    project, state, entry, _ = source
    metrics = entry["evaluations"][0]["metrics"]
    now = dict(id="r", evaluated=10, evaluatedAt=DAY, originalTotal=10, metrics=metrics)
    result = dict(split="test", **(dict(currentEvaluation=now) if latest else {}))
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: (
        result, state, entry, dict(automaticPassSuspended=suspended), list(rows), bool(rows)))
    return routing_forecast.told(routing_forecast.forecast(None, project, "m"))


def report(monkeypatch, source, suspended):  # noqa: F811
    _, _, entry, _ = source
    now = dict(id="r", evaluated=10, evaluatedAt=DAY, originalTotal=10, metrics=entry["evaluations"][0]["metrics"])
    result = dict(split="test", total=10, currentEvaluation=now)
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: (
        result, {}, dict(evaluations=entry["evaluations"]), dict(automaticPassSuspended=suspended), [], True))
    monkeypatch.setattr(report_tables, "report_person", lambda _: lambda actor: actor)
    monkeypatch.setattr(report_tables, "display_zone", lambda _: timezone.utc)
    monkeypatch.setattr(report_tables, "model_reference", display_names.model_reference)
    monkeypatch.setattr(report_tables.store, "metadata", lambda _: ({}, None))
    tables = report_tables.make_model(None, dict(PROJECT, task="classification"), "m1", datetime.now(timezone.utc))
    rows = dict(tuple(row) for row in tables[0].rows)
    # The total has its own name; where nothing is held, every photo that goes to a person is a re-check of the model.
    name = next(name for name in ("사람이 확인할 사진", "재검") if name in rows)
    kpi = next(kpi for kpi in tables.cover.kpis if kpi.label == name)
    return name, rows[name], kpi.value


def test_the_cover_of_the_report_counts_the_passes_that_a_person_confirms(named, monkeypatch, source, retest):  # noqa: F811
    assert report(monkeypatch, source, True) == ("사람이 확인할 사진", 5, "5장")
    as_stored_before(source[2])
    assert report(monkeypatch, source, True) == ("사람이 확인할 사진", 5, "5장")


def test_an_evaluation_stored_before_is_forecast_with_the_rule_in_force(monkeypatch, source, retest):  # noqa: F811
    as_stored_before(source[2])
    out = answered(monkeypatch, source, True)
    ev = out["evaluation"]
    assert (ev["passed"], ev["review"], ev["rejected"], ev["toPerson"], out["daily"]["toPerson"]) == (0, 5, 5, 5.5, 550)


def test_an_open_pass_keeps_its_numbers(named, monkeypatch, opened_release, source, retest):  # noqa: F811
    """Where the rule in force lets the model pass, nothing about these numbers changes."""
    ev = answered(monkeypatch, source, False)["evaluation"]
    assert (ev["passed"], ev["review"], ev["rejected"], ev["toPerson"]) == (5, 0, 5, .5)
    assert report(monkeypatch, source, False) == ("재검", 0, "0장")
    scores = source[2]["evaluations"][0]["metrics"]
    assert scores["review"] == 0 and review_counts.held_scores(scores) is scores
    # A model that is held for a reason of its own passes nothing, in that release as well.
    ev = answered(monkeypatch, source, True)["evaluation"]
    assert (ev["passed"], ev["review"]) == (0, 5)


def test_an_evaluation_that_was_not_made_again_keeps_its_numbers(monkeypatch, source, retest):  # noqa: F811
    """Its rows come with the operating verdict (report_tables.model_rows)."""
    monkeypatch.setattr(evaluation_orientation, "required", lambda *_, **__: None)
    rows = [dict(photoId=str(i), verdict="REVIEW" if i < 5 else "NG", verdictAtThreshold="OK" if i < 5 else "NG",
                 defective=i >= 5, split="test") for i in range(10)]
    ev = answered(monkeypatch, source, True, latest=False, rows=rows)["evaluation"]
    assert (ev["passed"], ev["review"], ev["good"], ev["toPerson"]) == (0, 5, 5, 5.5)


def test_every_other_place_tells_the_same_re_checks(source, retest):  # noqa: F811
    """The line of the result page, the list and the record of evaluations read these sums."""
    project, state, entry, _ = source
    before = model_use.retested(project, state, "m", dict(metrics=entry["evaluations"][0]["metrics"]))
    assert entry["evaluations"][0]["metrics"]["review"] == 5   # one that is made now
    metrics = as_stored_before(entry)
    kept = deepcopy(metrics)
    told = review_counts.held_scores(metrics)
    assert (told["review"], told["recordedReview"]) == (5, 0) and metrics == kept
    assert inspection_region.history_record(dict(task="text_reading"), dict(metrics=metrics))["metrics"]["review"] == 5
    assert model_use.retested(project, state, "m", dict(metrics=told)) == before
    # Without the calls nobody knows how many of the photos were passes.
    assert review_counts.held_scores(dict(metrics, photos=None))["review"] is None


def test_the_card_of_an_older_evaluation_does_not_change(source, retest):  # noqa: F811
    """It has no ``modelReview``: the photos the model was not sure of are those it counted, not the passes held now."""
    project, state, entry, _ = source
    metrics = as_stored_before(entry)
    metrics.pop("modelReview")
    told = review_counts.held_scores(metrics)
    assert (model_use.retested(project, state, "m", dict(metrics=told))
            == model_use.retested(project, state, "m", dict(metrics=metrics)))


def chart(source, rows):  # noqa: F811
    project, state, entry, model = source
    model.validation_scores = lambda: rows
    return evaluation_charts._classification(project, "m", entry, state, None)[0]


def test_no_threshold_hides_a_miss_of_a_model_without_a_pass_line(source):  # noqa: F811
    """R730: one defect called good at 55 %, the review threshold at 60 %. Moving the threshold finds no defect."""
    preview = chart(source, [("bad", "good", .55)])
    assert {step["passCandidateDefects"] for step in preview["sweep"]} == {1} and len(preview["sweep"]) > 100
    assert {step["opened"]["missed"] for step in preview["sweep"]} == {1}
    assert preview["zeroMissThreshold"] is None
    assert preview["noPassLine"] and not preview["adjustable"] and preview["currentThreshold"] == .6


def test_the_test_photos_are_counted_by_the_same_rule_at_every_threshold(source, monkeypatch):  # noqa: F811
    monkeypatch.setattr(model_manifests, "test_photo_ids", lambda *_: {"other"})   # those of the training
    preview = chart(source, [("bad", "bad", .99)])
    assert {(step["testDefects"], step["testPassCandidateDefects"]) for step in preview["sweep"]} == {(1, 1)}


def test_a_threshold_changes_nothing_for_a_model_without_a_pass_line(source):  # noqa: F811
    """What people have to confirm and what is missed is the same at every position."""
    preview = chart(source, [("bad", "good", .55), ("bad", "good", .97), ("bad", "bad", .7), ("bad", "bad", .5),
                             ("good", "good", .5), ("good", "good", .99), ("good", "bad", .9)])
    first = preview["sweep"][0]
    assert all((step["held"], step["passCandidateDefects"]) == (first["held"], 2) for step in preview["sweep"])
    assert (first["held"]["review"], first["held"]["rejected"]) == (5, 1)


def test_a_model_with_a_pass_line_still_counts_by_its_threshold(source):  # noqa: F811
    source[3].metadata["passGate"]["cutoff"] = .8
    (source[3].root / "validation-groups.json").write_text("[0]")
    preview = chart(source, [("bad", "good", .85)])
    missed = {step["threshold"]: step["passCandidateDefects"] for step in preview["sweep"]}
    assert not preview["noPassLine"] and (missed[.8], missed[.85], missed[.86]) == (1, 1, 0)
    assert preview["zeroMissThreshold"] == .86


def test_a_line_for_another_good_class_is_no_line(source):  # noqa: F811
    """K22: the good class of the project is no longer the one that the line of the model was made for."""
    source[3].metadata["passGate"].update(normalClass="bad", cutoff=.8)
    (source[3].root / "validation-groups.json").write_text("[0]")
    preview = chart(source, [("bad", "good", .85)])
    assert preview["noPassLine"] and preview["fixedReason"] == "normal_label_changed" and not preview["adjustable"]
    assert {step["passCandidateDefects"] for step in preview["sweep"]} == {1}
    assert preview["zeroMissThreshold"] is None and preview["currentThreshold"] == .6


def test_an_unknown_answer_is_not_the_absence_of_good_photos():
    """P4: only where every photo is known can the test photos be said to hold no good one."""
    unknown = [dict(verdict="REVIEW"), dict(verdict="NG", defective=None)]
    out = review_counts.routed_counts(unknown, True, 0)
    assert (out["good"], out["goodRejected"], out["goodRejectUpper95"], out["reviewUnknown"]) == (None, None, None, 1)
    known = [dict(verdict="NG", defective=True)] * 2
    assert review_counts.routed_counts(known, True, 0)["good"] == 0
    assert review_counts.routed_counts(unknown + known, True, 0)["good"] is None


def test_an_evaluation_stored_before_reads_its_answers_from_its_own_photos(monkeypatch, source, retest):  # noqa: F811
    project, state, entry, _ = source
    metrics = as_stored_before(entry)
    assert answered(monkeypatch, source, True)["evaluation"]["good"] is None   # nothing says it
    entry["evaluations"][0]["manifestDigest"] = "later"
    asked = []

    def frozen(folder, digest):
        asked.append(digest)
        return None, 0, inspection_region.evaluation_answers("classification", state, "training")
    monkeypatch.setattr(inspection_region, "_manifest_region", frozen)
    ev = answered(monkeypatch, source, True)["evaluation"]
    assert set(asked) == {"later"} and "defective" not in metrics["photos"][0]
    assert (ev["good"], ev["reviewGood"], ev["reviewUnknown"], ev["goodRejected"]) == (5, 5, 0, 0)
    metrics["goods"] = 4   # the photos frozen with it do not give its sums: nobody knows which is right
    assert answered(monkeypatch, source, True)["evaluation"]["good"] is None


@pytest.mark.parametrize("task, photo, defective", [
    ("classification", dict(label="good"), False), ("classification", dict(label="bad"), True),
    ("classification", dict(label=None), None), ("classification", dict(label="good", recordedMiss=dict(reason=None)), True),
    ("anomaly", dict(label="good"), False), ("anomaly", dict(label="defect"), True),
    ("detection", dict(boxes=[]), False), ("detection", dict(boxes=[{}]), True),
    ("segmentation", dict(defectPixels=0), False), ("segmentation", dict(defectPixels=4), True)])
def test_every_call_of_a_new_evaluation_says_what_its_photo_is(task, photo, defective):
    call, = training_options.with_answers(task, dict(a=photo), [dict(photoId="a")], {"good"})
    assert call == dict(photoId="a", defective=defective)


def test_without_a_good_label_no_photo_is_good_or_defective():
    call, = training_options.with_answers("classification", dict(a=dict(label="x")), [dict(photoId="a")], set())
    assert call["defective"] is None


def test_the_chart_says_why_it_gives_no_figure_of_the_test_photos(source):  # noqa: F811
    """P2: the reason of the designation, with its numbers. The page has a sentence for it."""
    preview = chart(source, [("bad", "bad", .99)])
    assert preview["testUnavailable"] == dict(reason="manifest_mismatch", rows=1, unmatched=1)
    assert all(step["test"] is None and "testDefects" not in step for step in preview["sweep"])
    evaluation_charts.ThresholdPreview.model_validate(dict(preview, automaticPassHeld=True))


def test_the_chart_gives_the_figures_of_the_right_test_photos(source, monkeypatch):  # noqa: F811
    monkeypatch.setattr(model_manifests, "test_photo_ids", lambda *_: {"other"})
    preview = chart(source, [("bad", "bad", .99)])
    assert preview["testUnavailable"] is None and preview["sweep"][60]["testPassCandidateDefects"] == 1


class Shown:
    def add(self, photo_id, name):
        return photo_id


def test_no_photo_is_shown_behind_the_table_of_other_test_photos(source, monkeypatch):  # noqa: F811
    project, _, entry, _ = source
    assert evaluation_charts._confusion(project, entry, Shown()) is None
    monkeypatch.setattr(model_manifests, "test_photo_ids", lambda *_: {"other"})
    assert evaluation_charts._confusion(project, entry, Shown())["cells"][1][0] == dict(count=1, photoIds=["other"])


@pytest.fixture
def compared(monkeypatch, source, retest):  # noqa: F811
    """The comparison of the same model with its evaluation made again: ``compared(stored)``, ``stored`` is a kept one."""
    project, state, entry, _ = source
    for pid, photo in state["photos"].items():
        photo["sha256"] = pid
    monkeypatch.setattr(routes, "_model", lambda *_, **__: None)
    monkeypatch.setattr(store, "job_entry", lambda *_: entry)
    monkeypatch.setattr(model_manifests, "model_state", lambda *_: deepcopy(state))
    monkeypatch.setattr(inspection_region, "live", lambda *_: state)
    monkeypatch.setattr(training_options.model_files, "digest_of", lambda *_: "")

    def answer(stored=None, split=None):
        if stored:
            monkeypatch.setattr(training_options, "_score", lambda *_, **__: deepcopy(stored))
        out = training_options.compare(None, project, ["m"], split)
        response_models.ComparedModel.model_validate(out["models"][0])
        return out["models"][0]
    return answer


def work(score):
    return tuple(score.get(key) for key in ("review", "modelReview", "heldPasses", "recordedReview"))


def test_a_comparison_counts_the_same_work_as_the_result_page(source, compared):  # noqa: F811
    """R739: the passes that a person confirms while this release opens no automatic pass."""
    page = source[2]["evaluations"][0]["metrics"]
    score = compared()
    assert work(score) == (5, 0, 5, 0)
    assert (score["review"], score["modelReview"]) == (page["review"], page["modelReview"])
    assert [call["verdict"] for call in score["photos"]] == [call["verdict"] for call in page["photos"]]
    assert {call["modelVerdict"] for call in score["photos"]} == {"OK", "NG"}


def test_a_comparison_in_an_open_release_keeps_its_numbers(opened_release, compared):
    score = compared()
    assert work(score) == (0, 0, 0, None)
    assert {call["verdict"] for call in score["photos"]} == {"OK", "NG"}


def kept(**calls):
    """A comparison as an earlier version stored it: the calls do not say what their photo is."""
    kinds = dict(passed=("OK", "OK"), unsure=("REVIEW", "REVIEW"), rejected=("NG", "NG"))
    photos = [dict(photoId=str(i), verdict=verdict, modelVerdict=raw, missed=False, prediction="bad" if raw == "NG" else "good")
              for i, (verdict, raw) in enumerate(kinds[kind] for kind, number in calls.items() for _ in range(number))]
    return dict(split="test", total=len(photos), models=[dict(
        modelId="m", total=len(photos), photos=photos, missed=0, falseRejects=0, wrong=0, review=calls["unsure"])])


def test_a_comparison_stored_before_is_told_with_the_hold(compared):
    stored = kept(passed=5, unsure=2, rejected=3)
    assert work(compared(stored)) == (7, 2, 5, 2)
    assert "defective" not in stored["models"][0]["photos"][0] and stored["models"][0]["review"] == 2


def test_the_hold_does_not_change_which_candidate_is_better(compared):
    """More rejected and less passed looks like less work while every pass is held. The model's own figure still tells."""
    a, b = compared(kept(passed=2, unsure=3, rejected=5)), compared(kept(passed=5, unsure=2, rejected=3))
    assert a["review"] < b["review"] and a["modelReview"] > b["modelReview"]
    assert (a["modelReview"], b["modelReview"]) == (a["recordedReview"], b["recordedReview"]) == (3, 2)


def test_the_figures_that_rank_a_search_are_left_alone(source, compared):  # noqa: F811
    for photo in source[1]["photos"].values():
        photo["split"] = "val"
    score = compared(kept(passed=5, unsure=2, rejected=3), "val")
    assert score["review"] == 2 and "recordedReview" not in score and "heldPasses" in score


def test_a_photo_without_an_answer_is_work_and_leaves_the_parts_out(compared):
    stored = kept(passed=5, unsure=2, rejected=2)
    score = stored["models"][0]
    score["photos"].append(dict(photoId="9", verdict="REVIEW", modelVerdict=None, missed=None))
    score.update(total=10, failed=1, missed=None, review=3)
    assert work(compared(stored)) == (8, None, None, 3)
