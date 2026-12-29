"""A reader that still uses column numbers must see every published value, including optional ones."""
import csv
import io
import sqlite3
from contextlib import nullcontext
from types import SimpleNamespace

from backend.api.v2 import decision_records, display_names, inspection, leaving, report_tables, review_claims, stored_values


def test_one_inspection_all_optional_columns(tmp_path, monkeypatch):
    with sqlite3.connect(tmp_path / "run.sqlite") as db:
        db.executescript("""
            CREATE TABLE photos(id, name, result, decision, reviewer, reviewedAt);
            INSERT INTO photos VALUES(1,'a.png','{"passCriterion":{},"inspectionRegion":{}}',
                                      'OK','검토자','2026-12-24T10:20:00+00:00');
            CREATE TABLE decisions(pid, revision);
            INSERT INTO decisions VALUES(1, 3);
            CREATE TABLE decision_actions(pid, revision, body);
            INSERT INTO decision_actions VALUES(1, 3, '{"partChecked":true}');
        """)
    stops = SimpleNamespace(heading="지금 합격으로 내보내지 않는 이유", state={}, unread=False)
    moment = SimpleNamespace(stops=stops, holds=lambda: True, ledger=None)
    monkeypatch.setattr(leaving, "moment", lambda *a, **kw: nullcontext(moment))
    monkeypatch.setattr(inspection, "handout_stops", lambda *a: {1: {"message": "기준 변경"}})
    monkeypatch.setattr(stored_values, "run_spec", lambda db: dict(trial=True, task="detection"))
    monkeypatch.setattr(inspection, "values", lambda row: dict(
        row, prediction="흠집", confidence=.96, score=.7, verdict="REVIEW", boxes=[{"id": 2}, {"id": 3}],
        passCriterion={"rule": "manager_exception", "reason": "시험"},
        inspectionRegion={"revision": 3}))
    monkeypatch.setattr(report_tables, "InspectionPeriods", lambda *a: SimpleNamespace(
        ends=[2], photo=lambda pid: [1, "m1", "기록 모델"]))
    monkeypatch.setattr(review_claims, "checking", lambda state: True)
    monkeypatch.setattr(review_claims, "inspection_check_outcomes", lambda *a: [(1, "agreed")])
    monkeypatch.setattr(review_claims, "photo_basis", lambda *a: "hidden")
    monkeypatch.setattr(decision_records, "photo_part_checks", lambda *a: {1: {"note": "직접 확인함"}})
    monkeypatch.setattr(decision_records, "ended_unmatched", lambda *a: set())
    text = b"".join(inspection.csv_chunks(tmp_path, project={})).decode("utf-8-sig")
    header, row = csv.reader(io.StringIO(text))
    assert header == [
        "번호", "사진", "모델 분류", "확신도", "점수", "자동 판정", "사유", "수정 판정", "검토자", "검토 시각",
        "현재 판정", "재검토 사유", "검사 구분", "자동 합격 기준", "자동 합격 예외 사유", "두 사람 확인",
        "구간", "모델 번호", "모델 이름", "검출 박스 수", "당시 판정", "첫 확인자의 이름과 의견 표시 여부",
        "부품 직접 확인", stops.heading, "판정 당시 검사 영역(현재: 사진 전체)", f"검토 시각({display_names.zone_label()})"]
    when = display_names.local_timestamp("2026-12-24T10:20:00+00:00")
    assert row == [
        "1", "a.png", "흠집", "0.96", "0.7", "재검", "", "재검", "검토자", when, "재검", "기준 변경",
        "비운영 검사 · 현장 판정 아님", "담당자 서면 예외 허용", "시험", "동의", "1", "m1", "기록 모델", "2",
        "합격", "표시하지 않음", "직접 확인함", "기준 변경", "판 3", when]
