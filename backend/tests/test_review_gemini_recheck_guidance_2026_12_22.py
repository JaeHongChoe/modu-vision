"""Independent calculation and contract checks for the re-check guidance review.

Each test reproduced a discrepancy documented in ``docs/rebuild/review-gemini-recheck-guidance-2026-12-22.md``
and was marked as an expected failure until the module and the design changed. The lines that spelled out the old
rule (43,500 parts, two counts under one name, a mean outside its range, a view that lost the count) now call the new
rule; the assertion that failed is unchanged in each.
"""
from datetime import datetime, timedelta, timezone

from backend.api.v2 import decision_records as ledger
from backend.api.v2 import evidence_outlook as outlook
from backend.api.v2 import field_evidence, routes


def _config():
    return field_evidence.configuration(
        "m",
        dict(independentDefects=0, independentMisses=0, missRateUpper95=None,
             threshold=0.5, reason="miss_bound_exceeded"),
        {"fieldAuditPercent": 100},
    )


def _timestamp(offset_minutes):
    return (datetime.now(timezone.utc) - timedelta(days=10) + timedelta(minutes=offset_minutes)).isoformat()


def _save_decision(db, cfg, decision_id, *, group, scope, would_pass, human_verdict, at, visual):
    # Direct SQL insert keeps the 5,000-part F3 scenario fast while storing the exact
    # fieldAssignment schema read by field_evidence.assignments/read/permission.
    bundle = f"b-{decision_id}"
    assignment = dict(
        key=cfg["key"],
        config=cfg,
        bundle=bundle,
        group=group,
        scope=scope,
        visual=visual,
        linkedBundles=[],
        assignedAt=1_700_000_000.0,
        receivedAt=1_700_000_000.0,
        auditDeadline=None,
        approximate=False,
        photoScore=0.9 if would_pass else 0.1,
        seed="00" * 32,
        draw="00" * 8,
        stream="held",
        excluded=False,
        wouldPass=would_pass,
        suspended=True,
        reason="miss_bound_exceeded",
        reentryEvidence=None,
        passAuthority="held",
        automaticPass=False,
        percent=100,
        newBundle=True,
        rejected=False,
    )
    number = int(decision_id.rpartition("-")[2]) + 1
    history = [dict(event="decision", pid=number, revision=1, previous=None, actor="first", at=at,
                    decision=human_verdict)] if human_verdict is not None else []
    body = dict(
        decisionId=decision_id,
        time=at,
        modelId="m",
        reasons=[],
        photoHash=f"h-{decision_id}",
        humanVerdict=human_verdict,
        overrideHistory=history,
        fieldAssignment=assignment,
        runId=scope,
        rowId=number,
    )
    ledger.save(db, body)


def test_f3_g2_unreviewed_uploads_inflate_parts_to_inspect(tmp_path):
    cfg = _config()
    with ledger.connection(tmp_path) as db:
        with db:
            for i in range(200):
                defective = i < 10
                _save_decision(
                    db,
                    cfg,
                    f"r1-{i:04d}",
                    group=f"p-{i:04d}",
                    scope="run-1",
                    would_pass=not defective,
                    human_verdict="NG" if defective else "OK",
                    at=_timestamp(i),
                    visual=f"{i:016x}",
                )
            for i in range(4800):
                _save_decision(
                    db,
                    cfg,
                    f"r2-{i:04d}",
                    group=f"q-{i:04d}",
                    scope="run-2",
                    would_pass=True,
                    human_verdict=None,
                    at=_timestamp(200 + i),
                    visual=f"{10000 + i:016x}",
                )
        summary = field_evidence.read(db, cfg["key"])
        assert summary["waitingForReview"] is None
        gate = dict(field_evidence.permission(cfg, summary), fieldConfig=cfg, fieldEvidence=summary)
        remaining = gate["additionalZeroMissDefectsNeeded"]
        assert remaining == 87

        rows = list(field_evidence.assignments(db, cfg["key"]))
        assert len(set(field_evidence.unified_bundles(rows).values())) == 5000
        seen = outlook.settled(rows)
        assert (seen.defects, seen.parts, seen.passed) == (10, 200, 200)

        plan = outlook.parts_to_inspect(remaining, outlook.observed(seen.defects, seen.passed), 1)
        # True reviewed rate is 10 / 200 = 5%, so expected remaining parts is 1,740.
        assert plan.expected == 1740


def test_f6_g2_caught_formula_contradicts_g1_field_count_after_a_miss(tmp_path):
    cfg = _config()
    with ledger.connection(tmp_path) as db:
        with db:
            for i in range(40):
                missed = i < 2
                _save_decision(
                    db,
                    cfg,
                    f"m-{i:03d}",
                    group=f"mp-{i:03d}",
                    scope="run-miss",
                    would_pass=True,
                    human_verdict="NG" if missed else "OK",
                    at=_timestamp(i),
                    visual=f"{i:016x}",
                )
        summary = field_evidence.read(db, cfg["key"])
        gate = dict(field_evidence.permission(cfg, summary), fieldConfig=cfg, fieldEvidence=summary)
        g1_c = outlook.field_count(gate)
        seen = outlook.settled(field_evidence.assignments(db, cfg["key"]))
        g2_c = seen.defects
        assert (g1_c, seen.passed) == (2, 40)
        rate = outlook.observed(g2_c, seen.passed)
        assert g2_c == g1_c and rate is not None


def test_f6_parts_to_inspect_expectation_exceeds_upper_bound_at_high_defect_rate():
    result = outlook.parts_to_inspect(1, 0.98, 1)
    assert result.low <= result.expected <= result.high


def test_f7_grouping_zero_confirmed_defects_returns_none_unknown_instead_of_zero():
    group = outlook.grouping([], field=0)
    assert group is not None and (group.photos, group.parts, group.field) == (0, 0, 0)


def test_f8_field_count_returns_none_on_operating_evidence_view_used_by_report_and_ui():
    cfg = dict(_config(), validationDefects=35, validationMisses=0)
    summary = dict(field_evidence.empty(), caught=12, missed=0, confirmedGood=50)
    gate = dict(field_evidence.permission(cfg, summary), fieldConfig=cfg, fieldEvidence=summary)
    assert outlook.field_count(gate) == 12

    # ``routes._evidence_view`` drops the gate's own facts. The answer that carries the count is written before that.
    view = dict(routes._evidence_view("m", gate, 0.05), **outlook.field_view(gate))
    assert "fieldConfig" not in view
    assert outlook.field_count(view) == 12
