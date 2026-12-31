"""Nothing proves which part the photo of such a line record shows. A person's good on it is nobody's good part and is
counted nowhere. A person's reject counts like any other: the photo shows a defect, whichever part it belongs to."""
import hashlib
import json

import pytest

from backend.api.v2 import calibration, decision_records as ledger, drift, field_evidence as field, operation_trends, opinions
from backend.tests.test_field_evidence import confirm, inspect, opened
from backend.tests.whole_records import drawn

AT = "2026-01-01T00:00:00+00:00"


def unproven(item):
    """The one line that says what such a record looks like today."""
    return dict(item, source="api", capture="unproven")


def row(model, human, **more):
    return dict(dict(decisionId="d", source="api", project="p", verdict="재검", modelVerdict=model, humanVerdict=human,
                     score=.9, inputStats=None), **more)


def watched(rows):
    day = drift.summarize(rows, None, drift.Thresholds())
    return {name: day[name] for name in ("reviewed", "overrideRate", "passReviewed", "passToFail", "passToFailRate", "failToPass")}


@pytest.mark.parametrize("model", ["OK", "NG", "REVIEW"])
def test_the_watch_does_not_count_a_good_and_counts_a_reject(model):
    proven = [row("OK", "OK"), row("OK", "NG"), row("NG", "OK"), row("REVIEW", "OK")]
    assert watched([*proven, unproven(row(model, "OK"))]) == watched(proven)
    assert watched([*proven, unproven(row(model, "NG"))]) == watched([*proven, row(model, "NG")]) != watched(proven)


def test_goods_that_prove_nothing_do_not_thin_the_alarm():
    rows = [row("OK", "NG"), *(row("OK", "OK") for _ in range(9))]
    limits = drift.Thresholds(passToFailRate=.05)
    alarm = [a["metric"] for a in drift.summarize(rows, None, limits)["alerts"]]
    assert "passToFailRate" in alarm
    more = drift.summarize([*rows, *(unproven(row("OK", "OK")) for _ in range(90))], None, limits)
    assert "passToFailRate" in [a["metric"] for a in more["alerts"]]


def said(human):
    """One decision as a line record keeps it."""
    return [dict(decision=human, previous=None, actor="a", revision=1, at=AT)]


def store_row(db, n, human, *, model="NG", prediction="bad", score=.9, mark=False, **assignment):
    given = drawn(**{**dict(key='["m"]', config=dict(modelId="m"), rejected=True, sampled=True, receivedAt=1.), **assignment})
    body = dict(decisionId=f"d{n}", source="api", modelId="m", humanVerdict=human, modelVerdict=model, prediction=prediction,
                score=score, photoHash=f"photo-{n}", time=AT, verdict="재검", initialVerdict="재검", fieldAssignment=given,
                overrideHistory=said(human))
    db.execute("insert into mes.decisions(id,at,body) values(?,?,?)",
               (f"d{n}", AT, json.dumps(unproven(body) if mark else body)))


def test_the_sample_of_automatic_rejects_counts_neither_a_good_nor_a_reject(tmp_path):
    """What a person found on a photo of another part says nothing certain about the reject of this one."""
    with ledger.connection(tmp_path) as db:
        store_row(db, 1, "NG")
        store_row(db, 2, "OK")
        assert calibration._reject_counts(db, "m", 0) == ((2, 1), (0, 0))
        store_row(db, 3, "OK", mark=True)
        store_row(db, 4, "OK", mark=True)
        db.execute("insert into mes.field_checks(check_id,rule) values('d4','[]')")   # still waits for the second person
        assert calibration._reject_counts(db, "m", 0) == ((2, 1), (0, 0))
        store_row(db, 5, "NG", mark=True)
        assert calibration._reject_counts(db, "m", 0) == ((2, 1), (0, 0))


def criterion(db):
    revision = hashlib.sha256()
    rows, _ = calibration.confirmed_rows(db, "m", {"good"}, {}, revision=revision)
    return sorted((r["truth"], r["normal"], r["score"]) for r in rows), revision.hexdigest()


def test_the_recommended_criterion_does_not_read_a_good_and_reads_a_reject(tmp_path):
    with ledger.connection(tmp_path) as db:
        for n in range(3):
            store_row(db, n, "OK", model="OK", prediction="good", score=.95)
        before = criterion(db)
        store_row(db, 10, "OK", model="OK", prediction="good", score=.97, mark=True)
        store_row(db, 11, "OK", model="NG", prediction="bad", score=.6, mark=True)
        assert criterion(db) == before
        store_row(db, 12, "NG", model="OK", prediction="good", score=.9, mark=True)
        rows, _ = criterion(db)
    assert ("NG", True, .9) in rows and len(rows) == 4


def test_a_reject_only_raises_the_pass_cutoff_and_can_lower_the_reject_cutoff():
    """What a reject does to the recommendation: nothing more is ever passed; more may be rejected without a person."""
    good = [dict(truth="OK", normal=True, score=.95)] * 10
    wrong = [dict(truth="OK", normal=False, score=.7)]
    defects = [dict(truth="NG", normal=False, score=.8)] * calibration.MIN_REJECT_CANDIDATES
    for score in (.5, .85, .99):
        found = dict(truth="NG", normal=True, score=score)
        assert calibration.fit_pass([*good, found], .8)["cutoff"] >= calibration.fit_pass(good, .8)["cutoff"]
    flagged = [*wrong, *defects]
    before = calibration.fit_reject(flagged, .9, True)["cutoff"]
    after = calibration.fit_reject([*flagged, *(dict(truth="NG", normal=False, score=.7) for _ in range(200))], .9, True)["cutoff"]
    assert after < before


@pytest.mark.parametrize("percent", [0, 100])
@pytest.mark.usefixtures("opened_release")
def test_the_evidence_of_a_gate_does_not_count_a_good_and_counts_a_reject(tmp_path, percent):
    names = "confirmedGood", "auditGood", "unsampledGood", "unsampledConfirmations"
    with ledger.connection(tmp_path) as db:
        cfg = dict(opened(db), percent=percent)
        before = field.read(db, cfg["key"])
        item = dict(unproven(inspect(db, cfg, "one", group="its own part", passed=True, score=.9)), initialVerdict="재검")
        confirm(db, item, "OK")
        after = field.read(db, cfg["key"])
        assert [after[n] for n in names] == [before[n] for n in names]
        assert (after["auditPending"], after["missed"]) == (before["auditPending"], before["missed"])
        confirm(db, item, "NG")
        assert field.read(db, cfg["key"])["missed"] == before["missed"] + 1


@pytest.mark.parametrize("human, counted", [("OK", (1, 0, 0, 1)), ("NG", (1, 0, 1, 0)), (None, (1, 0, 0, 1))])
def test_the_comparison_of_held_passes_does_not_count_a_good_and_counts_a_reject(tmp_path, human, counted):
    item = unproven(dict(decisionId="d", modelId="m", name="a.png", time=AT, verdict="불합격" if human == "NG" else "재검",
                         humanVerdict=human, modelVerdict="OK", modelWouldPass=True, initialVerdict="재검",
                         reasons=["pass_candidate_held"], fieldAssignment=drawn(key='["m"]', config=dict(modelId="m"), stream="held", wouldPass=True),
                         overrideHistory=said(human) if human else []))
    with ledger.connection(tmp_path) as db:
        operation_trends.record(db, item)
        totals = db.execute("select held,held_ok,held_ng,held_open from mes.trend_totals").fetchone()
        # A good on such a photo is an opinion and no verdict: the held pass is still open in the counts (one verdict
        # everywhere), and the opinion stays readable in the history.
        assert db.execute("select human from mes.trend_facts").fetchone() == ("NG" if human == "NG" else None,)
    assert opinions.undisputed_good_stands(item, opinions.kept(item)) is (human == "OK")
    assert totals == counted
