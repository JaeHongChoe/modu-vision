import ast
import inspect
import json
import math
import re
import subprocess
import sys
import textwrap
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import get_args

import pytest

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import evidence_outlook as outlook
from backend.api.v2 import (anomaly, classification_gate, decision_reasons, designation, display_names, drift_watch,
                            field_evidence, inspection_region, localization_gate, report_cover, report_tables, routes,
                            routing_forecast, sequential_gate, store)
from backend.tests.test_field_evidence import say

DESIGN = Path(__file__).resolve().parents[2] / "docs/rebuild/design-recheck-guidance-2026-12-22.md"
ODDS = Path(__file__).resolve().parents[2] / "scripts/research/recheck_burden/odds.py"
TARGETS = (.05, .03, .02, .01, .005)
WAITS = outlook.evidence_state(outlook.BLIND_ROLE, accounts=3, blind_accounts=1, waiting=12)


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


def test_the_bound_the_guidance_states_for_97_127_and_158():
    # The sentence of the design's page one, with one part fewer as its counter-example.
    assert [f"{outlook.needed_defects(.05, misses).upper95:.2%}" for misses in range(3)] == ["4.97%", "4.99%", "4.98%"]
    assert [f"{sequential_gate.upper95(misses, total - 1):.2%}" for misses, total in ((0, 97), (1, 127), (2, 158))] == [
        "5.02%", "5.03%", "5.01%"]


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("misses", (0, 1, 2, 3))
def test_the_bound_is_the_one_the_gate_shows_at_that_count(target, misses):
    known = outlook.needed_defects(target, misses)
    field = dict(field_evidence.empty(), caught=known.defects - misses, missed=misses)
    assert known.upper95 == field_evidence.permission(dict(config(), target=target), field)["missRateUpper95"]
    # Never zero: the number does not say that no defective part can pass.
    assert 0 < known.upper95 <= target < sequential_gate.upper95(misses, known.defects - 1)


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("misses", (0, 1, 2, 3))
def test_the_gate_itself_opens_at_exactly_that_count(target, misses):
    cfg = dict(config(), target=target)
    total = needed(target, misses)
    for defects, enough in ((total, True), (total - 1, False)):
        field = dict(field_evidence.empty(), caught=defects - misses, missed=misses)
        assert field_evidence.permission(cfg, field)["verified"] is enough


def test_the_catches_needed_are_the_ruled_ones():
    # 97, 126 and 156 catches with no, one and two misses: the smallest C with 0.4^M x (0.98/0.95)^C >= 20.
    assert [outlook.needed_defects(.05, misses).catches for misses in range(3)] == [97, 126, 156]
    for misses in range(3):
        known = outlook.needed_defects(.05, misses)
        assert known.defects == known.catches + misses and "received_while_held" in known.assumes
        assert .4**misses * (.98 / .95)**known.catches >= 20 > .4**misses * (.98 / .95)**(known.catches - 1)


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
    # A changing defect rate is not detected; that it stays the same is one of the conditions.
    assert set(results[2].assumes) == {"fixed_defect_rate", "fixed_confirmed_share", "separate_parts", "no_exclusion",
                                       "no_duplicate", "no_miss", "live_inspections_only", "one_photo_is_one_part",
                                       "received_while_held"}
    assert all("one_photo_is_one_part" in result.assumes for result in results)
    # No line answer, no folder inspected once and no uploaded photo is an automatic pass in this release.
    assert "live_inspections_only" in results[0].assumes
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


def test_nothing_confirmed_is_zero_and_not_unknown():
    first_day = outlook.grouping([], 0)
    assert (*sizes(first_day), first_day.field) == (0, 0, 0, 0)
    assert outlook.grouping([]).field is None     # the photos are known to be none; the gate's count was not given


@pytest.mark.parametrize("confirmed", (None, [("a", None)], [("a", "x"), ("b", "")], [("a", " ")], [(None, "x")],
                                       [("a", 3)], [("a", "x"), ("a", "y")]))
def test_grouping_is_not_known_without_every_part_key(confirmed):
    assert outlook.grouping(confirmed) is None


def photo(db, cfg, name, day, truth="NG", *, scope="r", group=None, visual="0" * 16, excluded=False, would_pass=False,
          held=True, rejected=False, photo_hash=None, source="watch"):
    """One photo that arrived on ``day``. ``truth``: what a person confirmed, or None while it waits."""
    at = NOW - timedelta(days=30 - day)
    assignment = field_evidence.assign(db, dict(cfg, **({} if held else {"driftHeld": True})), photo_hash or name, group,
                                       scope, visual, excluded, would_pass, received_at=at.timestamp(), rejected=rejected)
    number, = db.execute("select count(*)+1 from mes.decisions").fetchone()
    item = dict(decisionId=name, time=at.isoformat(), modelId="m", reasons=[], photoHash=photo_hash or name,
                humanVerdict=truth, overrideHistory=[], fieldAssignment=assignment, runId=scope, rowId=number, source=source,
                verdict={"OK": "합격", "NG": "불합격"}.get(truth, "불합격" if rejected else "재검"))
    ledger.save(db, say(item, truth, at.isoformat()) if truth else item)   # a good counts only by a whole entry


NOW = datetime.now(timezone.utc)


def photos(db, cfg, scope, count, *, day=1, folders=False):
    """Defects confirmed in one inspection (or on the line). All look the same; ``folders``: one subfolder per part."""
    for i in range(count):
        name = f"{scope}-{day}-{i:03}"
        photo(db, cfg, name, day + i / 1440, scope=scope, group=name if folders else None)


def facts(db, cfg):
    field = field_evidence.read(db, cfg["key"])
    return dict(field_evidence.permission(cfg, field), fieldConfig=cfg, fieldEvidence=field)


def counted(db, cfg):
    return outlook.grouping(outlook.confirmed_defects(field_evidence.assignments(db, cfg["key"])),
                            outlook.field_count(facts(db, cfg)))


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


def test_the_same_picture_decided_in_two_inspections_is_two_photos_and_one_part(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        for run in ("r1", "r2"):
            photo(db, cfg, run, 1, scope=run, photo_hash="same picture")
        group = counted(db, cfg)
    assert (*sizes(group), group.field) == (2, 1, 2, 1)


def test_an_unconfirmed_reject_joins_the_parts_the_gate_joins(tmp_path):
    """The gate counts nothing for such a reject, and links photos into parts by it. Grouping has to do the same, or it
    shows two parts where the gate counts one."""
    cfg = config()
    with ledger.connection(tmp_path) as db:
        photo(db, cfg, "a", 1, group="1", visual=None)
        photo(db, cfg, "b", 1.1, group="2", visual=None)
        photo(db, cfg, "reject", 1.2, None, group="1", photo_hash="b", visual=None, rejected=True)
        rows = list(field_evidence.assignments(db, cfg["key"]))
        assert len(set(field_evidence.unified_bundles(rows).values())) == 1
        group = counted(db, cfg)
        assert group.parts == group.field == field_evidence.read(db, cfg["key"])["caught"] == 1


def inspected(db, cfg, total, every, *, first=1., last=11., scope="done", **options):
    """``total`` parts, every so many defective, over some days. Good parts are pass candidates."""
    for i in range(total):
        bad = i % every == 0
        photo(db, cfg, f"{scope}-{i:04}", first + (last - first) * i / max(1, total - 1), "NG" if bad else "OK",
              scope=scope, group=f"{scope}-{i}", visual=f"{i:016x}", would_pass=not bad, **options)


def seen(db, cfg):
    return outlook.settled(field_evidence.assignments(db, cfg["key"]))


def test_new_photos_that_wait_do_not_change_the_plan(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        inspected(db, cfg, 200, 20)
        before, plan = seen(db, cfg), outlook.plan(facts(db, cfg), seen(db, cfg), WAITS)
        assert (before.defects, before.parts, before.passed) == (10, 200, 200) and before.days == pytest.approx(10)
        assert plan.expected == 1740
        for i in range(300):
            photo(db, cfg, f"new-{i}", 12 + i / 1440, None, scope="new", group=f"new-{i}", visual=None, would_pass=True)
        assert seen(db, cfg) == before and outlook.plan(facts(db, cfg), seen(db, cfg), WAITS) == plan


def test_nothing_after_the_first_waiting_part_enters_the_rate(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        inspected(db, cfg, 100, 10)
        before = seen(db, cfg)
        photo(db, cfg, "waits", 12, None, group="waits", visual=None, would_pass=True)
        inspected(db, cfg, 50, 5, first=13., last=20., scope="later")
        assert field_evidence.read(db, cfg["key"])["waitingForReview"]["decisionId"] == "waits"
        assert seen(db, cfg) == before and before.defects == field_evidence.read(db, cfg["key"])["caught"] == 10


@pytest.mark.parametrize("options", ({}, dict(held=False), dict(excluded=True)))
def test_the_days_end_at_the_first_waiting_part_whatever_comes_last(tmp_path, options):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        inspected(db, cfg, 20, 4, last=2.)
        photo(db, cfg, "waits", 3, None, group="waits", visual=None, would_pass=True)
        photo(db, cfg, "last", 25, group="last", visual=None, **options)
        now = seen(db, cfg)
        assert (now.defects, now.parts) == (5, 20) and now.days == pytest.approx(1)
        assert outlook.plan(facts(db, cfg), now, WAITS) == outlook.NoPlan(why="too_little_record")


@pytest.mark.parametrize("options", (dict(excluded=True), dict(held=False)))
def test_a_part_the_gate_keeps_out_is_in_neither_number(tmp_path, options):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        inspected(db, cfg, 40, 10)
        inspected(db, cfg, 20, 2, first=12., last=13., scope="out", **options)
        now = seen(db, cfg)
        assert (now.defects, now.parts) == (4, 40)
        assert now.defects == field_evidence.read(db, cfg["key"])["caught"]


def test_a_reject_nobody_confirmed_passed_by_without_becoming_evidence(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        inspected(db, cfg, 100, 10)
        for i in range(25):
            photo(db, cfg, f"reject-{i}", 10 + i / 100, None, group=f"reject-{i}", visual=None, rejected=True)
        now = seen(db, cfg)
        assert (now.defects, now.parts, now.passed, now.unconfirmed) == (10, 100, 125, 25)
        # They are parts that pass by, so leaving them out would promise too few.
        assert outlook.plan(facts(db, cfg), now, WAITS).expected == 87 * 125 / 10 + .5


def test_a_pass_that_waits_for_its_second_person_ends_the_record(tmp_path):
    """C3: such a pass is no pass yet, so the part is not settled. What comes after it enters no rate."""
    cfg = config()
    with ledger.connection(tmp_path) as db:
        inspected(db, cfg, 100, 10)
        before = seen(db, cfg)
        photo(db, cfg, "one good", 12, "OK", group="one good", visual=None, would_pass=True)
        inspected(db, cfg, 50, 5, first=13., last=20., scope="later")
        assert (seen(db, cfg).defects, seen(db, cfg).parts) == (20, 151)
        db.execute("insert into mes.field_checks values(?,?,null)", ("one good", cfg["key"]))
        assert seen(db, cfg) == before
        db.execute("update mes.field_checks set agreed_at=?", (NOW.isoformat(),))
        assert seen(db, cfg).parts == 151


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="R238: settled counts a good its record does not support as "
                   "finished, while the gate waits for that part. Nothing calls evidence_outlook.py today; its owner changes it "
                   "before it is wired")
def test_a_good_its_record_does_not_support_ends_the_record(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        inspected(db, cfg, 100, 10)
        before = seen(db, cfg)
        photo(db, cfg, "unsupported", 12, "OK", group="unsupported", visual=None, would_pass=True)
        item = json.loads(db.execute("select body from mes.decisions where id='unsupported'").fetchone()[0])
        del item["overrideHistory"][0]["revision"]
        ledger.save(db, item)
        photo(db, cfg, "later", 13, group="later", visual=None)
        if (field_evidence.read(db, cfg["key"])["waitingForReview"] or {}).get("decisionId") != "unsupported":
            raise RuntimeError("the gate does not wait for this part, so the case says nothing")
        assert seen(db, cfg) == before


def test_the_plan_after_a_miss_uses_the_defects_the_first_figure_names(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        inspected(db, cfg, 100, 20)
        photo(db, cfg, "missed", 11.5, "NG", group="missed", visual=None, would_pass=True)
        gate, now = facts(db, cfg), seen(db, cfg)
        assert gate["independentMisses"] == 1 and outlook.field_count(gate) == now.defects == 6 and now.parts == 101
        assert outlook.plan(gate, now, WAITS).expected == 2037     # 121 more defects at 6 in 101


def gate_with(**changes):
    cfg = config()
    field = dict(field_evidence.empty(), caught=10)
    return dict(field_evidence.permission(cfg, field), fieldConfig=cfg, fieldEvidence=field) | changes


def record(defects=10, parts=200, passed=200, days=10.):
    return outlook.Settled(defects=defects, parts=parts, passed=passed, unconfirmed=passed - parts, days=days)


@pytest.mark.parametrize("defects,days,why", ((0, 10., "no_defect_yet"), (1, 10., "too_little_record"),
                                              (4, 10., "too_little_record"), (5, 2.99, "too_little_record"),
                                              (5, 3., None), (400, 2., "too_little_record")))
def test_no_plan_from_fewer_than_five_defects_or_three_days(defects, days, why):
    plan = outlook.plan(gate_with(), record(defects, 1000, 1000, days), WAITS)
    assert isinstance(plan, outlook.Parts) if why is None else plan == outlook.NoPlan(why=why)


@pytest.mark.parametrize("changes,why", (
    (dict(reason="no_training_pass_cutoff"), "no_pass_line"), (dict(reason="trained_from_nothing"), "no_pass_line"),
    (dict(reason="model_without_pass_cutoff"), "no_pass_line"), (dict(reason="more_than_two_labels"), "no_pass_line"),
    (dict(fieldConfig=None, fieldEvidence=None), "not_tracked"),
    (dict(reason="unverifiable_inputs"), "unverifiable_inputs"), (dict(reason="confirmed_pass_miss"), "stopped_by_miss"),
    (dict(reason="overdue_audit"), "stopped"), (dict(reason="unmeasured_pass_miss"), "stopped"), (dict(additionalZeroMissDefectsNeeded=None), "other_condition"),
    (dict(additionalZeroMissDefectsNeeded=0), "enough")))
def test_the_plan_names_what_stands_in_its_way(changes, why):
    assert outlook.plan(gate_with(**changes), record(), WAITS) == outlook.NoPlan(why=why)


NONE = outlook.evidence_state(outlook.NO_SOURCE)


@pytest.mark.parametrize("source,facts,state,waiting", (
    ("none", {}, "not_in_this_version", None),
    ("none", dict(accounts=1), "not_in_this_version", None),        # the version says it for every installation
    ("blind_role", dict(accounts=0, blind_accounts=0, waiting=9), "one_account", None),     # without login
    ("blind_role", dict(accounts=1, blind_accounts=1, waiting=9), "one_account", None),
    ("blind_role", dict(accounts=2, blind_accounts=0, waiting=9), "no_blind_account", None),
    ("blind_role", dict(accounts=2, blind_accounts=1, waiting=9), "photos_wait", 9),
    ("blind_role", dict(accounts=2, blind_accounts=1, waiting=0), "nothing_waits", 0),
    ("blind_role", dict(accounts=2, blind_accounts=1), "waiting_not_known", None),
    ("blind_role", dict(accounts=2, blind_accounts=1, waiting=-1), "waiting_not_known", None),
    ("blind_role", dict(accounts=2), "source_not_known", None),
    ("blind_role", dict(blind_accounts=1, waiting=9), "source_not_known", None),
    ("blind_role", dict(accounts=True, blind_accounts=1, waiting=9), "source_not_known", None),
    (None, dict(accounts=2, blind_accounts=1, waiting=9), "source_not_known", None),
    ("everybody", dict(accounts=2, blind_accounts=1, waiting=9), "source_not_known", None)))
def test_who_can_add_evidence_has_one_state(source, facts, state, waiting):
    known = outlook.evidence_state(source, **facts)
    assert known == outlook.Evidence(state=state, waiting=waiting)
    assert "{" not in known.sentence() and "None" not in known.sentence()
    # Only a state in which evidence can grow has a plan; a state in which nothing opens has no yield but 0%.
    plan = outlook.plan(gate_with(), record(), known)
    assert isinstance(plan, outlook.Parts) if state in outlook.CAN_GROW else plan == outlook.NoPlan(why=state)
    result = outlook.first_pass_yield(sampling(5), opened(test_photos((40, 55, 5))), known)
    assert result == outlook.NoPlan(why=state) if state in outlook.CANNOT_OPEN else isinstance(result, outlook.FirstPass)


def test_every_state_of_the_evidence_is_worded_once_and_waits_show_their_number():
    assert set(outlook.CAN_GROW) | set(outlook.CANNOT_OPEN) | {"no_blind_account"} == set(outlook.EVIDENCE_FROM)
    assert not set(outlook.CAN_GROW) & set(outlook.CANNOT_OPEN)
    assert outlook.evidence_state("blind_role", accounts=2, blind_accounts=1, waiting=1234).sentence().startswith(
        "근거를 기다리는 사진: 1,234장. ")
    assert "직행률은 0%" in NONE.sentence()


def test_a_caller_that_does_not_say_who_can_add_evidence_gets_no_number():
    for missing in (None, "blind_role", outlook.Evidence(state="anything")):
        assert outlook.plan(gate_with(), record(), missing) == outlook.NoPlan(why="source_not_known")
        assert outlook.first_pass_yield(sampling(5), opened(test_photos((40, 55, 5))), missing) == (
            outlook.NoPlan(why="source_not_known"))


def test_a_model_that_can_never_count_says_so_before_the_version_does():
    assert outlook.plan(no_pass_line(), record(), NONE) == outlook.NoPlan(why="no_pass_line")


def test_after_an_opening_the_forecast_says_that_every_candidate_goes_to_a_person_again():
    first, again = (outlook.plan(gate_with(), replace(record(), opened=opened), WAITS) for opened in (False, True))
    assert again.assumes == (*first.assumes, outlook.HELD_AGAIN) and spread(again) == spread(first)
    assert "received_while_held" in first.assumes


@pytest.mark.usefixtures("opened_release")
def test_the_record_itself_shows_that_automatic_pass_had_been_allowed(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        inspected(db, cfg, 97, 1, scope="held")
        assert not seen(db, cfg).opened and not facts(db, cfg)["reviewAllNormal"]
        photo(db, cfg, "allowed", 12, "OK", group="allowed", visual=None)
        assert seen(db, cfg).opened


@pytest.mark.usefixtures("opened_release")
def test_the_rate_follows_a_gate_that_counts_only_live_photos_received_while_held(tmp_path, monkeypatch):
    """``settled`` asks the gate, so it needs no change of its own when the gate takes the rule over."""
    cfg = config()
    with ledger.connection(tmp_path) as db:
        inspected(db, cfg, 97, 1, scope="held")
        for i in range(20):
            photo(db, cfg, f"allowed-{i}", 12 + i / 100, "NG", group=f"allowed-{i}", visual=None)
        rows = list(field_evidence.assignments(db, cfg["key"]))
    today = field_evidence.summarize
    assert outlook.settled(rows).defects == 117
    monkeypatch.setattr(field_evidence, "summarize", lambda rows, **options: today(
        [row for row in rows if row["fieldAssignment"].get("suspended") is not False], **options))
    ruled = outlook.settled(rows)
    assert (ruled.defects, ruled.parts, ruled.passed, ruled.opened) == (97, 97, 97, True)


@pytest.mark.parametrize("received,shown", ((100, 100), (97, 97), (96, None), (None, None), (-1, None), (100., None),
                                            (True, None), ("100", None)))
def test_the_catches_are_shown_among_the_parts_received(received, shown):
    gate = gate_with(independentDefects=98, independentMisses=1)
    known = outlook.caught_among(gate, received)
    assert (known.catches, known.misses, known.received) == (97, 1, shown)
    # Text only: it changes no answer and names no limit.
    assert outlook.caught_among(no_pass_line(), received) is None


def test_no_catches_are_shown_when_they_are_not_known():
    for gate in (None, {}, gate_with(independentMisses=None), gate_with(independentDefects=1, independentMisses=2)):
        assert outlook.caught_among(gate, 100) is None


OWNER = ("field_evidence.py does not follow the ruling yet; its owner changes it (design-recheck-guidance-2026-12-22.md, "
         "wiring)")


@pytest.mark.xfail(strict=True, reason="a defect confirmed in a one-time folder inspection still counts: " + OWNER)
def test_a_defect_confirmed_in_a_one_time_folder_adds_no_catch(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        photo(db, cfg, "live", 1, group="live", visual=None)
        photo(db, cfg, "folder", 2, group="folder", visual=None, source="run")
        assert field_evidence.read(db, cfg["key"])["caught"] == 1


def test_a_defect_missed_in_a_one_time_folder_counts_at_once(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        photo(db, cfg, "folder", 2, group="folder", visual=None, source="run", would_pass=True)
        assert field_evidence.read(db, cfg["key"])["missed"] == 1


@pytest.mark.xfail(strict=True, reason="a one-time folder photo that waits still holds later evidence back: " + OWNER)
def test_a_one_time_folder_photo_that_waits_holds_nothing_back(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        photo(db, cfg, "folder", 1, None, group="folder", visual=None, source="run", would_pass=True)
        photo(db, cfg, "live", 2, group="live", visual=None)
        assert field_evidence.read(db, cfg["key"])["caught"] == 1


@pytest.mark.xfail(strict=True, reason="a photo received while automatic pass was allowed still counts: " + OWNER)
def test_a_photo_received_while_automatic_pass_was_allowed_adds_no_catch(tmp_path):
    cfg = config()
    with ledger.connection(tmp_path) as db:
        inspected(db, cfg, 97, 1, scope="held")
        assert not facts(db, cfg)["reviewAllNormal"]
        photo(db, cfg, "allowed", 12, "NG", group="allowed", visual=None)
        assert field_evidence.read(db, cfg["key"])["caught"] == 97


@pytest.mark.xfail(strict=True, reason="the evidence summary does not carry the parts received yet: " + OWNER)
def test_the_evidence_summary_carries_the_parts_received():
    assert outlook.RECEIVED in field_evidence.empty()


def test_no_plan_without_a_record_or_beyond_a_billion_parts():
    assert outlook.plan(gate_with(), None, WAITS) == outlook.NoPlan(why="not_recorded")
    assert outlook.plan(gate_with(), record(5, 10_000_000, 10_000_000), WAITS).expected == 174_000_000
    assert outlook.plan(gate_with(additionalZeroMissDefectsNeeded=8044), record(5, 10_000_000, 10_000_000), WAITS) \
        == outlook.NoPlan(why="too_many_parts")


def test_the_mean_lies_in_its_range_for_every_input():
    for defects in (1, 2, 3, 97, 8044):
        for rate in (1., .999, .98, .9, .75, .6, .5, .31, .05, .001):
            for share in (1., .97, .4):
                parts = outlook.parts_to_inspect(defects, rate, share)
                assert defects <= parts.low <= parts.expected <= parts.high, (defects, rate, share)
                # The number is the mean, rounded up: never below it and never a whole part above.
                assert -1e-6 <= parts.expected - defects / (rate * share) < 1
    assert spread(outlook.parts_to_inspect(1, .6, 1))[1] == 2      # the mean is 1.67


@pytest.mark.parametrize("defects,rate", ((10_000_000, 1e-9), (10_000_000, .01), (10_000_000, .5), (8044, 8.1e-6),
                                          (1_000_000, .001), (1, 1e-9)))
def test_no_input_makes_the_answer_slow(defects, rate):
    begun = time.monotonic()
    parts = outlook.parts_to_inspect(defects, rate, 1)
    assert time.monotonic() - begun < 5
    assert (parts is None) == (defects / rate > outlook.LONGEST)


def no_pass_line():
    """The facts of a model whose training gave no pass line, with seven independent validation defects."""
    meta = {"classes": ["ok", "ng"], "passGate": {"normalClass": "ok", "cutoff": None}}
    rows = [("ok", "ok", .99)] * 20 + [("ng", "ng", .99)] * 7
    facts = classification_gate.policy(rows, {"ok"}, meta, list(range(27)), {"photoLabels": []}, "m")
    assert facts["reason"] == "no_training_pass_cutoff" and facts["independentDefects"] == 7
    return facts


def test_validation_defects_are_not_taken_for_field_evidence():
    assert outlook.field_count(no_pass_line()) is None
    assert outlook.not_counted(no_pass_line()) == "no_pass_line"


@pytest.mark.parametrize("gate,why", (
    (None, "not_recorded"), ({}, "not_recorded"), ({"independentDefects": 7}, "not_tracked"),
    (gate_with(reason="normal_label_changed"), "normal_label_changed"),
    (gate_with(fieldConfig=None, fieldEvidence=None), "not_tracked"),
    (gate_with(reason="unverifiable_inputs"), "unverifiable_inputs"),
    # Another reason may stand in front of it. The count is no better for that.
    (gate_with(reason="model_not_designated", fieldConfig=dict(config(), inputsKnown=False)), "unverifiable_inputs"),
    (gate_with(fieldEvidence=dict(field_evidence.empty(), deletedReview=True)), "deleted_review"),
    (gate_with(fieldEvidence=None), "not_recorded"), (gate_with(independentDefects=None), "not_recorded")))
def test_an_unknown_field_count_has_a_name_and_is_never_zero(gate, why):
    assert outlook.not_counted(gate) == why and outlook.field_count(gate) is None
    assert outlook.field_view(gate) == {outlook.VIEW: {"defects": None, "reason": why}}
    assert outlook.field_count(outlook.field_view(gate)) is None


def test_the_gate_itself_marks_inputs_it_cannot_verify():
    cfg = dict(config(), inputsKnown=False)
    field = field_evidence.empty()
    gate = dict(field_evidence.permission(cfg, field), fieldConfig=cfg, fieldEvidence=field)
    assert gate["independentDefects"] == 0 and outlook.not_counted(gate) == "unverifiable_inputs"


def test_a_first_day_and_a_stopped_model_have_a_count():
    assert outlook.field_count(gate_with(independentDefects=0)) == 0
    assert outlook.field_count(gate_with(reason="confirmed_pass_miss", additionalZeroMissDefectsNeeded=None)) == 10
    # An answer that lost the gate's facts says so instead of guessing.
    view = routes._evidence_view("m", gate_with(), .05)
    assert outlook.field_count(view) is None and outlook.not_counted(view) == "not_recorded"


def codes(function, sources):
    """Every reason a part of the gate can give, read from its code: what it returns or assigns under ``reason``.

    A value that is neither a text nor one of the named ``sources`` fails here, so a new way to close automatic pass
    cannot slip past the list of sentences."""
    module = sys.modules[function.__module__]
    found = set()

    def read(node):
        if isinstance(node, ast.Constant):
            if node.value is not None:
                found.add(node.value)
        elif isinstance(node, ast.IfExp):
            read(node.body)
            read(node.orelse)
        elif isinstance(node, ast.BoolOp):
            for value in node.values:
                read(value)
        elif isinstance(node, ast.Name) and isinstance(getattr(module, node.id, None), str):
            found.add(getattr(module, node.id))
        elif not (isinstance(node, ast.Name) and node.id in ("reason", "stop")):
            text = ast.unparse(node)
            assert text in sources, f"{function.__name__}: where does {text} get its reasons from?"
            found.update(sources[text])
    for node in ast.walk(ast.parse(textwrap.dedent(inspect.getsource(function)))):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if ast.unparse(target) in ("reason", "facts['reason']"):
                    read(node.value)
        elif isinstance(node, ast.keyword) and node.arg == "reason":
            read(node.value)
        elif isinstance(node, ast.Return) and function in (field_evidence.stop_reason,
                                                           classification_gate.missing_cutoff_reason):
            read(node.value)
    return found


def test_every_reason_of_the_gate_has_a_sentence():
    region = set(get_args(inspection_region.RegionHold))
    missing = {"missing": codes(classification_gate.missing_cutoff_reason, {})}
    policies = set().union(*(codes(policy, missing) for policy in (
        localization_gate.policy, classification_gate.policy, anomaly.assessment)))
    gate = codes(field_evidence.permission, {"config['baseReason']": policies,
                                             "config['watchHeld']": getattr(drift_watch, "UNWATCHED", ())})
    returned = gate | codes(field_evidence.stop_reason, {}) | region | codes(
        designation.describe_field_policy, {"criterion['regionHold']": region})
    # The reading above finds the reasons known to exist; an empty result would prove nothing.
    assert {"miss_bound_exceeded", "drift_hold", "overdue_audit", "unmeasured_pass_miss", "stored_evaluation_required",
            "no_training_pass_cutoff", "scratch_initialization", "inspection_region_changed", "trained_from_nothing",
            "model_without_pass_cutoff", "more_than_two_labels", "calibration_processing_failed",
            "model_not_designated"} <= returned
    assert returned - set(outlook.CLOSED_BECAUSE) == set()


def test_the_reason_and_sentence_of_the_line_are_its_owners():
    owner = pytest.importorskip("backend.api.v2.line_answers", reason="the standing stop of the line is not merged yet")
    assert outlook.CLOSED_BECAUSE[owner.PASS_NOT_RELEASED] == decision_reasons.MESSAGES[owner.PASS_NOT_RELEASED]


def test_the_design_lists_the_same_sentences():
    listed = dict(re.findall(r"^\| `([a-z_]+)` \| `([^`]+)` \| [^|]+ \|$", DESIGN.read_text(encoding="utf-8"), re.M))
    assert {code: listed.get(code) for code in outlook.CLOSED_BECAUSE} == outlook.CLOSED_BECAUSE
    for sentence in outlook.CLOSED_BECAUSE.values():
        assert sentence.endswith("니다.") and "열립" not in sentence and "열린" not in sentence


def test_the_design_words_every_state_of_the_evidence_as_the_module_does():
    text = DESIGN.read_text(encoding="utf-8")
    listed = dict(re.findall(r"^\| `([a-z_]+)` \| [^|]+ \| `([^`]+)` \|$", text.split("\n## G11.")[1], re.M))
    assert listed == outlook.EVIDENCE_FROM
    # The rule for counting parts stands with the three counts, the forecast, the progress and the yield.
    for part in ("G1", "G2", "G6", "G8", "G10"):
        assert outlook.ONE_PHOTO_ONE_PART in text.split(f"\n## {part}.")[1].split("\n## ")[0], part
    assert outlook.ONE_PHOTO_ONE_PART in text.split("\n## ")[1]


def test_the_design_never_advises_to_confirm_folder_defects_for_automatic_pass():
    text = DESIGN.read_text(encoding="utf-8")
    advice = re.search(r"`routing.fastest.confirm_defects`의 첫 문장은 다음으로 바꿉니다: `([^`]+)`", text)[1]
    assert advice.startswith("운영 모델로 지정한 뒤 실시간 검사로 받은 사진에서") and "모델이 놓친 불량만 셉니다" in advice
    assert "폴더 검사와 실시간 검사의" not in text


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


@pytest.mark.xfail(strict=True, reason="report_cover.model_cover writes the validation defects of a model without a pass "
                                       "line into its row for the field (design-recheck-guidance-2026-12-22.md, G4)")
def test_the_cover_row_shows_no_field_evidence_without_a_pass_line(monkeypatch):
    monkeypatch.setattr(display_names, "model_reference", lambda *_, **__: "m")
    evidence = dict(routes._evidence_view("m", no_pass_line(), .05), **outlook.field_view(no_pass_line()))
    cover = report_cover.model_cover(
        project=dict(name="p", task="classification"), model_id="m", entry={"created_at": 1765000000},
        result=dict(operatingEvidence=evidence), rows=[], policy={}, policy_known=True, sources="", generated="",
        document="", person=lambda actor: actor or "", zone=None, current={"activeModelId": "m"}, title="t")
    assert "7개" not in dict(cover.basis)["현장 확인"]


@pytest.mark.xfail(strict=True, reason="routes._evidence_view does not carry the field count yet; it is added when the "
                                       "design is wired (design-recheck-guidance-2026-12-22.md, G1)")
def test_the_answer_of_the_product_carries_the_field_count():
    assert outlook.field_count(routes._evidence_view("m", gate_with(), .05)) == 10


def test_photos(good=(0, 60, 0), defects=(0, 10, 30)):
    """Evaluation rows by (pass, re-check, reject) for good and for defective photos."""
    return [dict(verdict=verdict, defective=defective, split="test") for counts, defective in ((good, False), (defects, True))
            for number, verdict in zip(counts, ("OK", "REVIEW", "NG")) for _ in range(number)]


test_photos.__test__ = False


def opened(rows, percent=5, split="test"):
    """The counts the product itself gives for automatic pass allowed."""
    return routing_forecast.routed_counts(rows, False, percent, split)


def sampling(percent, **changes):
    gate = gate_with(**changes)
    return dict(gate, fieldConfig=dict(gate["fieldConfig"], percent=percent))


@pytest.mark.parametrize("percent", (1, 5, 33, 100))
@pytest.mark.parametrize("good,defects", (((50, 40, 10), (0, 10, 30)), ((1, 0, 0), (0, 0, 1)), ((0, 60, 0), (0, 10, 30)),
                                          ((97, 1, 2), (0, 3, 0)), ((7, 11, 13), (0, 17, 19))))
def test_yield_recheck_reject_and_sample_add_up_to_all_parts(percent, good, defects):
    counts = opened(test_photos(good, defects), percent)
    result = outlook.first_pass_yield(sampling(percent), counts, WAITS)
    parts = sum(good) + sum(defects)
    assert result.passed + result.review + result.rejected + result.sampled == pytest.approx(result.parts) == parts
    # The same answer of the product: whoever is not a first pass or a reject goes to a person.
    assert result.review + result.sampled == pytest.approx(counts["toPerson"], abs=.051)
    assert 1 - counts["personShare"] == pytest.approx((result.passed + result.rejected) / parts)
    # Numerator and denominators, counted here from the photos.
    assert result.passed == pytest.approx(good[0] * (100 - percent) / 100)
    assert result.ofAll.value == pytest.approx(result.passed / parts) and result.good == sum(good)
    assert result.ofGood.value == pytest.approx(result.passed / sum(good))
    for share in (result.ofAll, result.ofGood):
        assert 0 <= share.low <= share.value <= share.high <= 1


def test_the_yield_of_an_example_the_design_words():
    result = outlook.first_pass_yield(sampling(5), opened(test_photos((40, 55, 5), (0, 10, 30))), WAITS)
    assert (result.parts, result.good, result.passed, result.percent) == (140, 100, 38, 5)
    words = [(round(100 * share.value), math.floor(100 * share.low), math.ceil(100 * share.high))
             for share in (result.ofAll, result.ofGood)]
    assert words == [(27, 20, 35), (38, 28, 48)]
    assert "전체 기준 27%(95% 범위 20~35%), 양품 기준 38%(95% 범위 28~48%)" in DESIGN.read_text(encoding="utf-8")
    assert {"automatic_pass_allowed", "photos_like_the_test_photos", "same_share_of_defects",
            "live_inspections_only"} <= set(result.assumes)


def test_no_candidate_is_a_yield_of_zero_with_a_range():
    result = outlook.first_pass_yield(sampling(5), opened(test_photos((0, 60, 0), (0, 10, 30))), WAITS)
    assert result.passed == result.ofAll.value == result.ofGood.low == 0 < result.ofAll.high < result.ofGood.high < .1


@pytest.mark.parametrize("stored,percent,passed", ((0, 5, 38), (1, 100, 0), (20, 100, 0), (100, 100, 0), ("?", 100, 0)))
def test_no_part_is_a_first_pass_while_every_pass_needs_a_second_person(stored, percent, passed):
    """C3: the check is off or covers every pass. An earlier version's share is read as every pass."""
    controls = field_evidence.current_controls(config(), dict(fieldAuditPercent=5, secondCheckPercent=stored))
    assert controls["percent"] == percent
    result = outlook.first_pass_yield(gate_with(fieldConfig=controls), opened(test_photos((40, 55, 5)), percent), WAITS)
    assert result.passed == passed and (result.ofAll.high == 0) == (result.ofGood.high == 0) == (passed == 0)


def test_while_automatic_pass_is_held_no_part_leaves_without_a_person():
    # What "0% now" rests on: the inspection's own routing leaves no pass while automatic pass is held.
    gate = gate_with()
    assert gate["reviewAllNormal"]
    for stream in ("held", "audit", "unsampled"):
        assignment = dict(stream=stream, suspended=True, reason=gate["reason"], wouldPass=True)
        assert field_evidence.route("OK", assignment, held_good=True)["verdict"] == "REVIEW"


@pytest.mark.parametrize("gate,counts,why", (
    (None, {}, "not_recorded"),
    (dict(reason="unverifiable_inputs"), {}, "unverifiable_inputs"),
    (dict(reason="unmeasured_pass_miss"), {}, "unmeasured_pass_miss"),
    ({}, None, "not_recorded"),
    ({}, dict(split="val"), "no_test_photos"),
    ({}, dict(split=None), "no_test_photos"),
    ({}, dict(good=(0, 0, 0)), "missing_good"),
    ({}, dict(defects=(0, 0, 0)), "missing_defect"),
    ({}, dict(defects=(1, 10, 30)), "evaluation_missed"),
))
def test_no_yield_without_test_photos_a_pass_line_or_a_clean_evaluation(gate, counts, why):
    gate = None if gate is None else sampling(5, **gate)
    if counts is not None:
        split = counts.get("split", "test")
        counts = opened(test_photos(**{"good": (40, 55, 5), **{k: v for k, v in counts.items() if k != "split"}}), split=split)
    assert outlook.first_pass_yield(gate, counts, WAITS) == outlook.NoPlan(why=why)


def test_no_yield_without_a_pass_line_and_the_reason_of_the_caller_is_kept():
    counts = opened(test_photos((40, 55, 5)))
    assert outlook.first_pass_yield(no_pass_line(), counts, WAITS) == outlook.NoPlan(why="no_pass_line")
    assert outlook.first_pass_yield(sampling(5), None, WAITS, "cannot_open") == outlook.NoPlan(why="cannot_open")


def test_no_yield_from_counts_of_another_sample_or_of_the_held_state():
    rows = test_photos((40, 55, 5))
    for counts in (opened(rows, 20),                                        # another percent than the gate's
                   routing_forecast.routed_counts(rows, True, 5, "test"),   # rejects sampled, pass candidates not
                   dict(opened(rows), review=1), dict(opened(rows), passed=None), dict(split="test")):
        assert outlook.first_pass_yield(sampling(5), counts, WAITS) == outlook.NoPlan(why="not_recorded")


def test_the_routes_come_from_the_gate_as_soon_as_it_names_them():
    assert outlook.passing_routes(gate_with()) == outlook.PASS_ROUTES == ("live",)
    assert outlook.passing_routes(gate_with(passRoutes=["live", "line"])) == ("live", "line")
    for unreadable in (None, "live", [1], []):
        assert outlook.passing_routes(gate_with(passRoutes=unreadable)) == ()
        assert outlook.first_pass_yield(dict(sampling(5), passRoutes=unreadable), opened(test_photos((40, 55, 5))), WAITS) == (
            outlook.NoPlan(why="no_route"))


@pytest.mark.xfail(strict=True, reason="the gate does not name the routes that may pass yet; the cut-down change watch comes "
                                       "first (design-recheck-guidance-2026-12-22.md, routes)")
def test_the_gates_answer_names_the_routes_that_may_pass():
    assert "passRoutes" in field_evidence.permission(config(), field_evidence.empty())


@pytest.mark.xfail(strict=True, reason="the forecast does not carry the expected first-pass yield yet; it is added when the "
                                       "design is wired (design-recheck-guidance-2026-12-22.md, G10)")
def test_the_forecast_carries_the_expected_first_pass_yield():
    assert "firstPassYield" in routing_forecast.RoutingForecast.model_fields
