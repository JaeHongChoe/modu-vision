import re
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import evidence_outlook as outlook
from backend.api.v2 import (classification_gate, designation, field_evidence, report_cover, report_tables, routes,
                            routing_forecast, store)

ODDS = Path(__file__).resolve().parents[2] / "scripts/research/recheck_burden/odds.py"
TARGETS = (.05, .03, .02, .01, .005)


def config():
    return field_evidence.configuration("m", dict(independentDefects=0, independentMisses=0, missRateUpper95=None,
                                                  threshold=.8, reason="miss_bound_exceeded"), {"fieldAuditPercent": 100})


def needed(target, misses=0):
    return outlook.needed_defects(target, misses).defects


def spread(parts):
    return parts.low, parts.expected, parts.high


def test_the_studys_needed_counts():
    assert [needed(.05, misses) for misses in range(3)] == [97, 127, 158]
    # The table of the study for other targets, no miss: 5%, 2%, 1%, 0.5%, 0.1%.
    assert [needed(t) for t in (.05, .02, .01, .005, .001)] == [97, 247, 496, 996, 4990]


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("misses", (0, 1, 2, 3))
def test_the_gate_itself_opens_at_exactly_that_count(target, misses):
    cfg = dict(config(), target=target)
    total = needed(target, misses)
    for defects, enough in ((total, True), (total - 1, False)):
        field = dict(field_evidence.empty(), caught=defects - misses, missed=misses)
        assert field_evidence.permission(cfg, field)["verified"] is enough


def test_agrees_with_the_table_the_study_script_prints():
    if not ODDS.is_file():
        pytest.skip("scripts/research/recheck_burden/odds.py is not in this checkout yet")
    printed = subprocess.run([sys.executable, str(ODDS)], capture_output=True, text=True, check=True, timeout=120).stdout
    table = {float(target) / 100: [int(n) for n in counts.split(",")]
             for target, counts in re.findall(r"^([\d.]+)% \| \[([\d, ]+)\] \| \d+$", printed, re.M)}
    assert set(TARGETS) <= set(table)
    for target in TARGETS:
        assert table[target] == [needed(target, misses) for misses in range(4)]
    # The script also prints 10%. The product accepts no target looser than 5%, so there is no such count.
    assert table[.1] and outlook.needed_defects(.1) is None


@pytest.mark.parametrize("target", (None, 0, 0., -.05, 1, 1., .0001, .0500001, 5, float("nan"), float("inf"), "0.05", True))
def test_no_needed_count_for_a_target_the_product_does_not_accept(target):
    assert outlook.needed_defects(target) is None


@pytest.mark.parametrize("misses", (None, -1, 1.5, "1", True, float("nan"), 10**400))
def test_no_needed_count_for_impossible_misses(misses):
    assert outlook.needed_defects(.05, misses) is None


def test_the_studys_parts_to_inspect():
    # Every defect confirmed, then only the defects that came to re-check in three of its data sets.
    shares = (1, 15 / 32, 138 / 350, 27 / 400)
    table = {.05: [1940, 4139, 4921, 28741], .01: [9700, 20694, 24602, 143704], .005: [19400, 41387, 49203, 287408],
             .001: [97000, 206934, 246015, 1437038]}
    for rate, expected in table.items():
        assert [outlook.parts_to_inspect(97, rate, share).expected for share in shares] == expected


def test_the_answer_is_always_a_range_around_the_expectation():
    known = outlook.parts_to_inspect(97, .05, 1)
    assert known.low < known.expected == 1940 < known.high
    # The chance in the range, checked against the binomial it comes from: by ``high`` parts, 97 defects in 97.5%.
    from scipy.stats import binom
    assert binom.sf(96, known.high, .05) >= .975 > binom.sf(96, known.high - 1, .05)
    assert binom.sf(96, known.low, .05) >= .025 > binom.sf(96, known.low - 1, .05)
    # A rate seen in few parts is known less well than the same rate given as exact, and a longer record narrows it.
    few, many = (outlook.parts_to_inspect(97, outlook.observed(5 * n, 100 * n), 1) for n in (1, 100))
    assert few.expected == many.expected == 1940
    assert few.low < many.low < known.low and known.high < many.high < few.high
    # The uncertainty of the confirmed share widens it too.
    unsure = outlook.parts_to_inspect(97, .05, outlook.observed(15, 32))
    exact = outlook.parts_to_inspect(97, .05, 15 / 32)
    assert unsure.expected == exact.expected == 4139 and unsure.low < exact.low and exact.high < unsure.high


def test_every_part_defective_and_very_rare_defects_still_give_whole_numbers():
    assert spread(outlook.parts_to_inspect(97, 1, 1)) == (97, 97, 97)
    rare = outlook.parts_to_inspect(97, 1e-5, 1)
    assert rare.expected == 9_700_000 and rare.low < rare.expected < rare.high


@pytest.mark.parametrize("bad", (None, 0, 0., -.01, 1.01, 5, float("nan"), float("inf"), "0.01", True, 1e-12, (.1, .1, .1),
                                 outlook.Share(value=.1, low=.2, high=.3), outlook.Share(value=.1, low=0., high=.2),
                                 outlook.Share(value=.1, low=None, high=.2)))
def test_no_parts_without_a_usable_rate_or_share(bad):
    assert outlook.parts_to_inspect(97, bad, 1) is None
    assert outlook.parts_to_inspect(97, .01, bad) is None


@pytest.mark.parametrize("defects", (None, 0, -1, 97., "97", True, 10**400))
def test_no_parts_for_an_impossible_number_of_defects(defects):
    assert outlook.parts_to_inspect(defects, .05, 1) is None


@pytest.mark.parametrize("count,total", ((0, 100), (0, 0), (1, 0), (5, 4), (-1, 10), (None, 10), (1, None), (1., 10), (True, 10),
                                         (1, 10**400)))
def test_no_rate_is_observed_without_a_defect_or_a_record(count, total):
    assert outlook.observed(count, total) is None
    assert outlook.parts_to_inspect(97, outlook.observed(count, total), 1) is None


def test_every_number_comes_with_what_it_counts_and_assumes():
    results = (outlook.needed_defects(.05), outlook.observed(5, 100), outlook.parts_to_inspect(97, .05, 1),
               outlook.grouping([("a", "x")]))
    for result in results:
        shown = result.shown()
        assert shown["counts"] and shown["assumes"] and len(shown) > 2
        with pytest.raises(TypeError):
            iter(result)     # no unpacking into bare numbers
        with pytest.raises(ValueError):
            replace(result, assumes=())
        with pytest.raises(ValueError):
            replace(result, counts="")
    # Parts that pass by, not parts a person confirms, under every condition the expectation needs.
    assert results[2].counts == "parts_passing_inspection"
    assert set(results[2].assumes) == {"fixed_defect_rate", "fixed_confirmed_share", "separate_parts", "no_exclusion",
                                       "no_duplicate", "no_miss"}
    assert "minimum_of_this_sequential_method" in results[0].assumes


def sizes(group):
    return group.photos, group.parts, group.largest


def test_grouping_counts_photos_parts_and_the_largest_part():
    assert sizes(outlook.grouping((f"photo-{i}", "one") for i in range(25))) == (25, 1, 25)
    assert sizes(outlook.grouping((f"photo-{i}", f"part-{i}") for i in range(25))) == (25, 25, 1)
    assert sizes(outlook.grouping([("a", "x"), ("b", "x"), ("c", "y"), ("a", "x")])) == (3, 2, 2)


def test_the_field_count_is_never_worked_out_from_the_parts():
    pooled = [(f"photo-{i}", f"part-{i % 201}") for i in range(250)]
    assert outlook.grouping(pooled).field is None
    known = outlook.grouping(pooled, 7)     # a stopped project of the study
    assert (known.photos, known.parts, known.field) == (250, 201, 7)
    assert outlook.grouping(pooled, 0).field == 0
    for bad in (-1, 7., "7", True, None):
        assert outlook.grouping(pooled, bad).field is None


@pytest.mark.parametrize("confirmed", (None, [], [("a", None)], [("a", "x"), ("b", "")], [("a", " ")], [(None, "x")],
                                       [("a", 3)], [("a", "x"), ("a", "y")]))
def test_grouping_is_not_known_without_every_part_key(confirmed):
    assert outlook.grouping(confirmed) is None


def photos(db, cfg, scope, count, *, day=1, folders=False):
    """Defects confirmed in one inspection (or on the line). All look the same; ``folders``: one subfolder per part."""
    for i in range(count):
        name = f"{scope}-{day}-{i:03}"
        assignment = field_evidence.assign(db, cfg, name, name if folders else None, scope, "0" * 16, False, False)
        at = store_time(day, i)
        ledger.save(db, dict(decisionId=name, time=at, modelId="m", reasons=[], photoHash=name, humanVerdict="NG",
                             overrideHistory=[dict(at=at, decision="NG")], fieldAssignment=assignment, runId=scope, rowId=name))


def store_time(day, i):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(days=30 - day) + timedelta(minutes=i)).isoformat()


def counted(db, cfg):
    rows = list(field_evidence.assignments(db, cfg["key"]))
    part = field_evidence.unified_bundles(rows)
    gate = dict(field_evidence.permission(cfg, field := field_evidence.read(db, cfg["key"])), fieldConfig=cfg, fieldEvidence=field)
    return outlook.grouping(((row["photoHash"], part[row["fieldAssignment"]["bundle"]]) for row in rows), outlook.field_count(gate))


def test_the_count_shown_is_the_one_the_gate_uses(tmp_path):
    """Twenty-five look-alike defects: one part in one upload, one more per further upload, 25 in subfolders."""
    cfg = config()
    for name, scopes, folders, expected in (("upload", ["r1"], False, (25, 1, 25)), ("folders", ["r1"], True, (25, 25, 1)),
                                            ("four", ["r1", "r2", "r3", "r4"], False, (100, 4, 25))):
        (tmp_path / name).mkdir()
        with ledger.connection(tmp_path / name) as db:
            for scope in scopes:
                photos(db, cfg, scope, 25, folders=folders)
            group = counted(db, cfg)
            assert sizes(group) == expected and group.field == expected[1]
            caught = field_evidence.read(db, cfg["key"])["caught"]
            assert caught == expected[1]
            left = field_evidence.permission(cfg, field_evidence.read(db, cfg["key"]))["additionalZeroMissDefectsNeeded"]
            assert left == needed(store.DEFAULT_MISS_RATE_TARGET) - expected[1]


def no_pass_line():
    """The facts of a model whose training gave no pass line, with seven independent validation defects."""
    meta = {"classes": ["ok", "ng"], "passGate": {"normalClass": "ok", "cutoff": None}}
    rows = [("ok", "ok", .99)] * 20 + [("ng", "ng", .99)] * 7
    facts = classification_gate.policy(rows, {"ok"}, meta, list(range(27)), {}, "m")
    assert facts["reason"] == "no_training_pass_cutoff" and facts["independentDefects"] == 7
    return facts


def test_validation_defects_are_not_taken_for_field_evidence():
    assert outlook.field_count(no_pass_line()) is None
    for gate in (None, {}, {"independentDefects": 7}, {"independentDefects": 7, "fieldConfig": {"key": "k"}},
                 {"independentDefects": None, "fieldConfig": {"key": "k"}, "fieldEvidence": {}}):
        assert outlook.field_count(gate) is None


@pytest.mark.xfail(strict=True, reason="routing_forecast.forecast shows the validation defects of a model without a pass "
                                       "line as confirmed field evidence (design-recheck-guidance-2026-12-22.md, G4)")
def test_the_forecast_shows_no_field_evidence_without_a_pass_line(monkeypatch):
    applied = {"automaticPassSuspended": True}
    monkeypatch.setattr(report_tables, "model_rows", lambda *_: ({}, {}, None, applied, [], False))
    monkeypatch.setattr(store, "read_state", lambda *_: {})
    monkeypatch.setattr(designation, "stored_pass_facts", lambda *_: None)
    monkeypatch.setattr(routing_forecast, "labelled_defects", lambda *_: None)
    monkeypatch.setattr(routing_forecast, "field_batch", lambda *_: None)
    monkeypatch.setattr(routes, "_validation_policy", lambda *_: no_pass_line())
    monkeypatch.setattr(routing_forecast, "field_gate", lambda project, model, state: routes._field_policy(project, model, None, state))
    assert routing_forecast.forecast(None, {"task": "classification"}, "m").get("field") is None


@pytest.mark.xfail(strict=True, reason="report_cover.field_bar draws the validation defects of a model without a pass line "
                                       "as defects confirmed in the field (design-recheck-guidance-2026-12-22.md, G4)")
def test_the_report_shows_no_field_evidence_without_a_pass_line():
    bar = report_cover.field_bar(routes._evidence_view("m", no_pass_line(), .05))
    assert "7개" not in bar.text
