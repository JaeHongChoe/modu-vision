"""Separate single-photo receipts and ledger numbering on a populated database."""
import sqlite3

import pytest

from backend.api.v2 import decision_records, drift_gate, drift_watch, field_evidence, store
from backend.tests import drift_seed
from backend.tests.test_field_evidence import config, seed_catches


pytestmark = pytest.mark.skipif(not hasattr(drift_watch, "ordered"), reason="입력별 변화 감지 적용 전")


class Unsafe(AssertionError):
    pass


def miss(db, cfg, day, number):
    # Different parts, different photos and receipt IDs on different days.
    at = f"2026-01-{day:02}T00:00:00+00:00"
    digest = str(day) * 64
    assignment = field_evidence.assign(db, cfg, digest, number, "line", None, False, True, photo_score=.1)
    row = dict(source="api", modelId="m", decisionId=str(day), time=at, partId=number, photoHash=digest,
               modelVerdict="OK", verdict="불합격", reasons=["operator_decision"], humanVerdict="NG",
               fieldAssignment=assignment, overrideHistory=[
                   dict(at=at, previous=None, decision="NG", actor="first", revision=1)])
    decision_records.save(db, row)
    return row


def test_reused_number_changes_permission(tmp_path):
    cfg = dict(config(), percent=5)
    with decision_records.connection(tmp_path) as db:
        first = miss(db, cfg, 1, "7")
        second = miss(db, cfg, 4, "7")
        assert db.execute("select count(*) from mes.decisions").fetchone() == (2,)
        # Insert independent confirmed catches at exactly the one-miss boundary.
        catches = field_evidence.needed(1, 1, cfg["target"])
        seed_catches(db, cfg, catches, prefix="z")
        stored = field_evidence.read(db, cfg["key"])
        assert stored["caught"] == catches
    units = field_evidence.summarize([first, second])
    assert stored["missed"] == units["missed"]
    actual = field_evidence.permission(cfg, stored)
    reference = field_evidence.permission(cfg, dict(stored, missed=2))
    assert reference["reviewAllNormal"]
    if not actual["reviewAllNormal"]:
        raise Unsafe((stored["missed"], catches, cfg["target"], second["fieldAssignment"]["newBundle"]))
    assert stored["missed"] == 2


def test_distinct_assignments_are_merged_again(tmp_path):
    with decision_records.connection(tmp_path) as db:
        first = miss(db, config(), 1, "7")
        second = miss(db, config(), 4, "8")
    assert first["fieldAssignment"]["bundle"] != second["fieldAssignment"]["bundle"]
    assert field_evidence.summarize([first, second])["missed"] == 2
    # Isolate the recount, even if the original draw already had independent identities.
    second["partId"] = second["fieldAssignment"]["group"] = "7"
    if field_evidence.summarize([first, second])["missed"] != 2:
        raise Unsafe("독립 추첨 뒤 놓침 두 건이 유지되지 않음")


@pytest.mark.parametrize("gap", ["trigger_only", "concurrent_init"])
def test_order_initialization_is_repeatable(tmp_path, gap):
    with decision_records.connection(tmp_path) as db:
        db.execute("insert into mes.decisions values('a','1','{}')")
    if gap == "trigger_only":
        assert drift_watch.position(tmp_path) == 1
        with decision_records.connection(tmp_path) as db:
            db.execute("drop trigger mes.drift_order_record")
            db.execute("insert into mes.decisions values('b','2','{}')")

    with decision_records.connection(tmp_path) as db:
        class Interleave:
            def __getattr__(self, name):
                return getattr(db, name)

            def execute(self, statement, *args):
                if statement.lower() == "begin immediate":
                    # Another first reader completes after the trigger check, before the write lock.
                    assert drift_watch.position(tmp_path) == 1
                return db.execute(statement, *args)

        try:
            drift_watch.ordered(Interleave() if gap == "concurrent_init" else db, tmp_path)
        except sqlite3.IntegrityError as exc:
            if "UNIQUE constraint failed: drift_order.id" in str(exc):
                raise Unsafe(str(exc)) from exc
            raise
        assert db.execute("select seq,id from mes.drift_order order by seq").fetchall() == (
            [(1, "a"), (2, "b")] if gap == "trigger_only" else [(1, "a")])
        assert db.execute("select 1 from mes.sqlite_master where name='drift_order_record'").fetchone()


def test_off_bypasses_reference_and_input_only(real_watch):
    state = dict(activeModelId="m")
    assert drift_watch.unwatched(state, "m", "line") == drift_watch.NO_REFERENCE
    state[drift_watch.SETTINGS] = {"holdAt": "off"}
    assert drift_watch.unwatched(state, "m", "line") is None
    state[drift_watch.REFERENCE] = dict(modelId="m", score={"m": drift_watch.MIN_REFERENCE})
    state[drift_watch.SETTINGS] = {"holdAt": "severe"}
    assert drift_watch.unwatched(state, "m", "line") == drift_watch.COLLECTING
    state[drift_watch.SETTINGS] = {"holdAt": "off"}
    assert drift_watch.unwatched(state, "m", "line") is None
    drift_watch.place(state, "m")
    assert drift_watch.held(state, "m")
    assert field_evidence.permission(config(), field_evidence.empty())["reviewAllNormal"]


def test_window_requires_available_measures_but_not_absent_reference(real_watch, tmp_path):
    rows = [dict(modelVerdict="OK", modelWouldPass=True) for _ in range(200)]
    ref = dict(modelId="m", calls=dict(m=200, review=0, reject=0))
    result = drift_watch.assess(ref, rows, "classification")
    assert result["level"] == 0 and drift_watch.in_range(result)
    assert not drift_watch.in_range(drift_watch.assess(ref, rows[:-1], "classification"))
    ref_stats = dict(ref, inputs={drift_watch.FEATURES[0]: dict(m=200, range=[0, 1])})
    missing = drift_watch.assess(ref_stats, rows, "classification")
    assert missing["level"] == 0 and not drift_watch.in_range(missing)
    state = store.State(activeModelId="m", **{drift_watch.REFERENCE: ref})
    state.directory = tmp_path
    drift_seed.confirm_inputs(state, "m", "a")
    with sqlite3.connect(tmp_path / drift_gate.FILE) as db:
        db.execute("update confirmed set at='2000-01-01T00:00:00+00:00'")
    assert drift_watch.unwatched(state, "m", drift_watch.ANY_INPUT) is None
    assert drift_watch.unwatched(state, "m", "a") is None
    assert drift_watch.unwatched(state, "m", "b") == drift_watch.COLLECTING
