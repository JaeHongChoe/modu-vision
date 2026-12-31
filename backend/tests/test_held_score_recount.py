"""Recount a project even when the upgrade has no operating model to compare."""
import json
import sqlite3

import pytest

from backend import upgrade_comparison as comparison
from backend.api.v2 import decision_records as ledger, evidence_outlook as outlook, field_evidence as evidence
from backend.tests.test_field_evidence import config, confirm, inspect, seed_catches


def project(data, name):
    directory = data / "projects" / name / "v2"
    directory.mkdir(parents=True)
    (directory.parent / "project.json").write_text(json.dumps(dict(id=name, name=name)), encoding="utf-8")
    return directory


def previous(directory, monkeypatch, *, missing=False):
    """Store the count of the earlier release. Change only its rule for the unit's eligibility."""
    cfg = dict(config(), target=.5, baseReason="calibration_processing_failed")
    word = evidence.word
    needed = evidence.needed(0, 0, cfg["target"])
    with ledger.connection(directory) as db, monkeypatch.context() as patch:
        patch.setattr(evidence, "word", lambda row: dict(word(row), barred=False))
        seed_catches(db, cfg, needed)
        confirm(db, inspect(db, cfg, "good", group="last", passed=True, score=.1), "OK")
        counts = evidence.read(db, cfg["key"])
        assert (counts["confirmedGood"], counts["caught"]) == (1, needed)
        if missing:
            db.execute("delete from mes.decisions where id='good'")
        db.execute("delete from mes.field_repairs where name=?", (evidence.RECOUNT_REASON,))
        db.execute("drop table mes.field_credit_recounts")
    ledger._sure.clear()
    return cfg, needed


def test_recount_and_receipt_roll_back_together(tmp_path, monkeypatch):
    cfg, needed = previous(tmp_path, monkeypatch)
    with sqlite3.connect(tmp_path / ledger.FILE) as disk:
        disk.execute("create table field_credit_recounts(reason text primary key, confirmed_good integer, caught integer)")
        disk.execute("""create trigger cut_off before insert on field_credit_recounts
                        begin select raise(abort, 'cut off'); end""")
    with pytest.raises(sqlite3.IntegrityError, match="cut off"), ledger.connection(tmp_path):
        pytest.fail("the receipt was not written")
    with sqlite3.connect(tmp_path / ledger.FILE) as disk:
        assert disk.execute("select * from field_credit_recounts").fetchall() == []
        assert disk.execute("select * from field_recounts").fetchall() == []
        assert not disk.execute("select 1 from field_repairs where name=?", (evidence.RECOUNT_REASON,)).fetchone()
        assert json.loads(disk.execute("select body from field_summary").fetchone()[0])["caught"] == needed
        disk.execute("drop trigger cut_off")
    with ledger.connection(tmp_path) as db:
        assert evidence.removed_credits(db) == (1, needed)
        assert evidence.read(db, cfg["key"])["caught"] == 0


def test_the_recount_advances_within_a_single_rule_and_keeps_its_receipt(tmp_path, monkeypatch):
    from backend.api.v2 import evidence_check, field_tally

    cfg, needed = previous(tmp_path, monkeypatch)
    monkeypatch.setattr(evidence_check, "large", lambda db: True)
    monkeypatch.setattr(field_tally, "PROGRESS_EVERY", 1)
    seen = []

    def progress(done, total):
        seen.append((done, total, evidence.recount_message()))

    with evidence.together(progress=progress), ledger.connection(tmp_path) as db:
        assert evidence.removed_credits(db) == (1, needed)
        assert evidence.read(db, cfg["key"])["caught"] == 0
    assert any(0 < done < total for done, total, _ in seen), seen
    assert any("판정 기록" in message for _, _, message in seen)
    assert any("부품 묶음" in message for _, _, message in seen)
    assert all("집계 기준" in message for _, _, message in seen)


def test_a_failed_report_leaves_the_removal_for_the_retry(tmp_path, monkeypatch):
    previous(project(tmp_path, "기록"), monkeypatch)
    before = dict(models=[], blocks=[], capturedAt="then", device=None)
    facts = comparison.compare(tmp_path, before)

    def interrupted(*args):
        raise OSError("interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(comparison, "write_json", interrupted)
        with pytest.raises(OSError, match="interrupted"):
            comparison.finish(tmp_path, "a" * 40, facts)
    assert comparison.compare(tmp_path, before)["notices"] == facts["notices"] != []


def test_new_side_recounts_once_and_reports_each_project_without_an_operating_model(tmp_path, monkeypatch, capsys):
    from backend.api.v2 import upgrade_comparisons

    intact, partial, lost = [project(tmp_path, name) for name in ("기록", "일부", "전체")]
    cfg, needed = previous(intact, monkeypatch)
    previous(partial, monkeypatch, missing=True)
    before = dict(models=[], blocks=[], capturedAt="then", device=None)
    # Losing a real ledger leaves its receipt. A new project has neither.
    previous(lost, monkeypatch)
    (lost / ledger.FILE).unlink()
    for attempt in range(2):
        ledger._sure.clear()
        facts = comparison.compare(tmp_path, before)
        assert capsys.readouterr().out.splitlines().count("기록 · 판정 기록을 다시 집계하고 있습니다.") == 1 - attempt
        assert comparison.finish(tmp_path, "a" * 40, facts) == 0
        report = comparison.recent(tmp_path)[0]
        lines = comparison.summary(report)
        assert upgrade_comparisons._report(tmp_path, report).notices == report["notices"]
        notice = (f"기록 · 점수 보정이 적용되지 않아 보류한 판정을 다시 집계해 확인한 양품 1개와 "
                  f"검출한 불량 {needed}개를 현장 근거에서 제외했습니다. 놓친 불량은 계속 집계합니다.")
        assert lines.count(notice) == report["notices"].count(notice) == 1 - attempt
        for name in ("일부", "전체"):
            assert f"{name} · 판정 기록이 부족해 현장 근거에서 제외한 양품과 불량 수를 알 수 없습니다. 판정 기록과 백업을 확인하십시오." in lines
        assert not (lost / ledger.FILE).exists()
        with ledger.connection(partial) as db:
            assert evidence.removed_credits(db) == (None, None)
        with ledger.connection(intact) as db:
            assert evidence.removed_credits(db) == (1, needed)
            assert db.execute("select count(*) from mes.field_recounts").fetchone() == (1,)
            assert db.execute("select count(*) from mes.field_credit_recounts").fetchone() == (1,)
            totals = evidence.read(db, cfg["key"])
            assert totals["confirmedGood"] == totals["caught"] == 0


@pytest.mark.parametrize("opened", [False, True])
def test_held_scores_neither_prove_a_model_nor_open_a_gate_or_reduce_the_outlook(tmp_path, monkeypatch, request, opened):
    if opened:
        request.getfixturevalue("opened_release")
    cfg, needed = previous(tmp_path, monkeypatch)
    # Calibration later works under the same model and cutoff. Its old held photos must still give no credit.
    cfg = dict(cfg, baseReason="miss_bound_exceeded")
    with ledger.connection(tmp_path) as db:
        totals = evidence.read(db, cfg["key"])
        gate = dict(evidence.permission(cfg, totals), fieldConfig=cfg, fieldEvidence=totals)
        rows = list(evidence.assignments(db, cfg["key"]))
    assert not gate["verified"] and gate["reviewAllNormal"]
    assert evidence.authority(gate) == "held"
    assert gate["additionalZeroMissDefectsNeeded"] == needed
    assert outlook.field_count(gate) == 0 and outlook.caught_among(gate).catches == 0
    settled = outlook.settled(rows)
    assert settled.defects == 0
    plan = outlook.plan(gate, settled, outlook.Evidence(state="nothing_waits"))
    assert plan.why == ("no_defect_yet" if opened else "not_in_this_version")
    fresh = evidence.summarize_reentry(rows, 1)
    assert fresh["confirmedGood"] == fresh["caught"] == 0
    gate = evidence.permission(dict(cfg, reentryAt=1), dict(totals, reentryEvidence=fresh))
    assert gate["reason"] == evidence.REENTRY_REASON and gate["reviewAllNormal"]


def test_a_new_inspection_report_cannot_call_the_old_credits_proof(tmp_path, monkeypatch, opened_release):
    from backend.api.v2 import report_cover, routes

    cfg, needed = previous(tmp_path, monkeypatch)
    cfg = dict(cfg, baseReason="miss_bound_exceeded")
    with ledger.connection(tmp_path) as db:
        gate = evidence.permission(cfg, evidence.read(db, cfg["key"]))
    view = routes._evidence_view("m", gate, cfg["target"])
    assert view["status"] == "held" and view["caughtParts"] == 0
    assert view["additionalZeroMissDefectsNeeded"] == needed and not view["verified"]
    policy = dict(automaticPassSuspended=gate["reviewAllNormal"], verified=gate["verified"], fieldReason=gate["reason"])
    cover = report_cover.inspection_cover(
        project=dict(task="anomaly", name="검사"), spec=dict(modelId="m", policy=policy), entry={}, photos=[],
        reviewers=[], started="", ended="", generated="", document="", person=str, zone=None, current={}, title="검사 보고서")
    assert "현장 확인" in dict(cover.basis)
    assert "불량을 놓치는 비율 목표 충족" not in str(cover.basis)
    assert cover.basis_status == report_cover.status_text("held")


def test_an_unreadable_ledger_has_no_number_and_a_busy_one_still_stops_the_report(tmp_path, monkeypatch):
    directory = project(tmp_path, "기록")
    (directory / ledger.FILE).write_bytes(b"not a database" * 30)
    assert list(comparison.recount_notices(tmp_path)) == [
        "기록 · 판정 기록이 부족해 현장 근거에서 제외한 양품과 불량 수를 알 수 없습니다. 판정 기록과 백업을 확인하십시오."]

    (directory / ledger.FILE).unlink()
    with sqlite3.connect(directory / ledger.FILE) as disk:
        disk.execute("create table decisions(id text)")
    assert "알 수 없습니다" in next(comparison.recount_notices(tmp_path))
    with sqlite3.connect(directory / ledger.FILE) as disk:
        assert list(disk.execute("select name from sqlite_master")) == [("decisions",)]
        disk.execute("alter table decisions add column at text")
        disk.execute("alter table decisions add column body text")

    def busy(_):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(ledger, "connection", busy)
    with pytest.raises(comparison.RecordsBusy, match="다시 시도"):
        list(comparison.recount_notices(tmp_path))
