"""The report's signed first page: summary, two charts, automatic-pass basis, signature block, A4 print layout."""
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path
import re
from types import SimpleNamespace
import uuid
import zipfile
from zoneinfo import ZoneInfo

import pytest

from backend.api.v2 import display_names, inspection, report_cover as rc, report_sample, report_tables, store
from backend.engine.job_store import ledger
from backend.tests.test_api_v2 import png, server  # noqa: F401 - fixture
from backend.tests.test_api_v2_reports import context, files

REPO = Path(__file__).resolve().parents[2]
PROJECT = dict(name="표지 <시험>", task="classification")


def cover_part(html):
    return html[html.index('<section class="cover"'):html.index('<main class="detail"')]


def first_sheet(xlsx):
    with zipfile.ZipFile(io.BytesIO(xlsx)) as bundle:
        workbook = bundle.read("xl/workbook.xml").decode()
        return workbook, bundle.read("xl/worksheets/sheet1.xml").decode()


def test_deleted_model_report_starts_with_unsigned_summary_page(server):  # noqa: F811
    api, project, prefix = context(server)
    model_id = uuid.uuid4().hex
    with store.transaction(project) as state:
        store.add_job(state, model_id, "training", created_by="학습자", deletedAt="2026-12-02T00:00:00Z",
                      splitCounts={"train": 8, "val": 2, "test": 4},
                      resultSummary={"split": "test", "total": 4, "trainingOptions": {"model": "frozen_resnet18"},
                                     "confusion": {"labels": ["정상", "결함"], "cells": [[2, 0], [1, 1]]}})
    response = api.post(prefix + f"/models/{model_id}/reports")
    html, workbook, sheets = files(api, response, expected_missed=1)
    page = cover_part(html)
    assert html.index('<section class="cover"') < html.index("<h2>보고서 정보</h2>")
    for text in ("모델 결과 보고서", "요약", "대상", "기간", "운영 모델", "자동 합격 근거", "문서 번호", "RPT-", "사람이 확인할 사진", "놓친 불량"):
        assert text in page, text
    assert page.count('<svg class="chart"') == 2
    assert "정답 종류별 분류 결과" in page and "사진 수 (장)" in page
    # The headline missed count is the model's recorded one (the same number every screen shows), even when
    # operating verdicts cannot be measured; those are never written as zero.
    assert re.search(r'k-label">놓친 불량</p><p class="k-value">1장', page)
    assert re.search(r'k-label">사람이 확인할 사진</p><p class="k-value">미측정', page)
    assert "운영 모델이 아닙니다" in page and "보류" in page
    assert 'k-label">평가 사진</p><p class="k-value">4장' in page
    assert "삭제한 모델" in page and "모델 삭제 시각" in page
    assert "이 모델로 검사하면" not in page and "양품 이름표가 없어" not in page
    assert "이 모델로 검사하면" not in sheets and "모델 삭제 시각" in sheets
    assert "@page{size:A4" in html and "break-after:page" in html and "counter(pages)" in html
    assert "보고서 &lt;검증&gt;" in page and "<검증>" not in html
    assert model_id not in html
    assert f"번호 {model_id[:6]}" in page
    first, summary = first_sheet(api.get(f"{prefix}/report-jobs/{response.json()['id']}/xlsx").content)
    assert re.search(r'<sheet name="요약" sheetId="1"', first)
    assert "자동 합격 상태" in summary and "성명·서명·일자" not in summary
    assert "확인 및 승인" not in page and 'class="sign-table"' not in page
    assert f"번호 {model_id[:6]}" in summary
    assert "삭제한 모델" in summary and "4장" in summary
    assert "모델 번호와 삭제 시각을 대조" in page and "자동 합격 기준과 예외 허용" not in page
    assert "빠른 분류" in page and "빠른 분류" in summary
    assert "빠른 분류" in api.get(prefix + f"/models/{model_id}/results").json()["modelDisplayName"]
    assert "사진별 결과" not in workbook and "<h2>사진별 결과" not in html
    csv = api.get(f"{prefix}/report-jobs/{response.json()['id']}/csv").content.decode("utf-8-sig")
    assert "모델 번호,모델 삭제 시각,사용 제한" in csv and model_id[:6] in csv and "삭제한 모델" in csv


@pytest.mark.parametrize(("record", "count"), [
    ({"resultUnavailable": "not_found"}, "미측정"),
    ({"split": "test", "totalPhotos": 0}, "0장"),
    ({"split": "test", "totalPhotos": 10}, "10장"),
    ({"split": "test", "totalPhotos": 10,
      "evaluationFacts": {"total": 6, "split": "val", "defects": 5, "missed": 1, "overcalls": 0}}, "6장"),
])
def test_retained_model_does_not_recount_removed_photos(server, record, count):  # noqa: F811
    api, project, prefix = context(server, "detection")
    model_id = uuid.uuid4().hex
    with store.transaction(project) as state:
        store.add_job(state, model_id, "training", deletedAt="2026-12-02T00:00:00Z",
                      splitCounts={"train": 25, "test": 12}, resultSummary=record)
    html, workbook, sheets = files(api, api.post(prefix + f"/models/{model_id}/reports"))
    page = cover_part(html)
    assert f'k-label">평가 사진</p><p class="k-value">{count}' in page
    assert 'class="sign-table"' not in page and "성명·서명·일자" not in sheets
    assert "검증 미측정" in page and "시험 12장" in page
    assert "불량 종류별 집계" not in workbook and "사진별 결과" not in workbook
    assert "삭제한 모델" in sheets and "사진별 판정" in sheets
    if "evaluationFacts" in record:
        assert "모델 선택에도 사용한 검증 사진 6장" in page
        assert 'k-label">과검출</p><p class="k-value">0장' in page
        assert 'k-label">놓친 불량</p><p class="k-value">1장' in page
    else:
        assert 'k-label">과검출</p><p class="k-value">미측정' in page
        assert 'k-label">놓친 불량</p><p class="k-value">미측정' in page


def test_deleted_category_model_keeps_class_counts_instead_of_defect_verdicts(server, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    api, project, prefix = context(server)
    model_id = uuid.uuid4().hex
    with store.transaction(project) as state:
        state["variant"] = "kinds"
        store.add_job(state, model_id, "training", deletedAt="2026-12-02T00:00:00Z",
                      resultSummary={"modelId": model_id, "split": "test", "total": 4, "evaluationFacts": None,
                                     "confusion": {"labels": ["은색", "구리색"], "cells": [[2, 0], [1, 1]]}})
    api_target = prefix + f"/models/{model_id}/reports"
    response = api.post(api_target, headers={"x-modu-timezone": "Asia/Seoul"})
    summary = {"집계 구분": "시험", "평가 사진": "4", "맞게 분류": "3", "다르게 분류": "1",
               "모델 번호": model_id[:6], "모델 삭제 시각": "2026-12-02 09:00",
               "사용 제한": "삭제한 모델의 평가 기록입니다. 현재 검사나 출하 판정의 근거로 쓰지 마십시오."}
    html, workbook, sheets = files(api, response, expected_csv=[summary])
    assert 'k-label">맞게 분류</p><p class="k-value">3장' in cover_part(html)
    assert 'k-label">다르게 분류</p><p class="k-value">1장' in cover_part(html)
    assert "종류별 집계" in workbook and "은색" in sheets
    for phrase in ("불량 종류", "놓친 불량", "현재 기준으로 예상", "자동 합격 근거"):
        assert phrase not in html + sheets + workbook


@pytest.mark.usefixtures("opened_release")
def test_inspection_report_first_page_counts_corrections(server, monkeypatch):  # noqa: F811
    # The arithmetic of the page. Which passes may still leave is asked in test_one_verdict_at_every_exit.py; the
    # records written here by hand name a model the project does not have.
    monkeypatch.setattr(inspection, "handout_stops", lambda *_: {})
    nothing_held = SimpleNamespace(of=lambda _: {}, counted=lambda _: None, inside=lambda *_: {})
    api, project, prefix = context(server)
    run_id, model_id = uuid.uuid4().hex, uuid.uuid4().hex
    root = inspection.home(project) / run_id
    root.mkdir(parents=True)
    policy = {"normalLabel": "정상", "reviewThreshold": .4, "automaticPassSuspended": False,
              "passCriterion": {"rule": "stored_evaluation", "minimumDefects": 30, "facts": {"split": "test", "defects": 31, "missed": 0}}}
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(modelId=model_id, policy=policy,
                                                                mode="verdict", createdAt="2026-12-02T00:30:00+00:00")),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values(1,'a.png',?,'OK','process-token','2026-12-02T01:00:00Z')",
                   (json.dumps(dict(verdict="REVIEW", prediction="defect")),))
        db.execute("insert into photos values(2,'b.png',?,'NG','검토자','2026-12-02T02:00:00Z')",
                   (json.dumps(dict(verdict="OK", prediction="normal")),))
        db.execute("insert into photos values(3,'c.png',?,null,null,null)",
                   (json.dumps(dict(verdict="OK", prediction="normal")),))
        db.execute("insert into photos values(4,'d.png',?,null,null,null)",
                   (json.dumps(dict(verdict="REVIEW", prediction="defect")),))
        db.execute("create table decisions(pid integer,revision integer,event text,previous text,decision text,actor text,at text)")
        db.execute("insert into decisions values(1,1,'decision',null,'OK','process-token','2026-12-02T01:00:00Z')")
        db.execute("insert into decisions values(2,1,'decision',null,'NG','검토자','2026-12-02T02:00:00Z')")
    (root / "2").write_bytes(png())
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                      project["project_dir"], "inspection", {}, job_id=run_id)
    book.transition(run_id, ref.revision, "complete")
    html, workbook, sheets = files(api, api.post(prefix + f"/inspections/{run_id}/reports"))
    page = cover_part(html)
    kpi = dict(re.findall(r'k-label">([^<]+)</p><p class="k-value">([^<]+)</p>', page))
    assert kpi == {"놓친 불량 정정": "1장", "재검률": "50.0%", "모델 판단과 다르게 합격": "0장", "확인 없이 자동 합격": "1장"}
    assert "자동 판정 재검 2장 / 처리 4장 · 확인 대기 1장" in page
    assert "자동 판정 재검 2장 / 처리 4장 · 확인 대기 1장" in sheets
    # The photo a person settled still counts as sent to review, and no longer as waiting.
    text = re.sub(r"(<[^>]+>\s*)+", "|", html)
    assert "|처음 재검|2|확인 대기|1|" in text and "현재 재검" not in text
    # The live count is kept in SQL beside the settle paths; it must stay the report's 확인 대기.
    assert inspection.status(root, project=project, held_passes=nothing_held)["reviewCount"] == 1
    with inspection.connection(root) as db:
        db.execute("update photos set result=? where id=4", (json.dumps(dict(verdict="NG")),))
        db.commit()
    counted = inspection.status(root, project=project, detail=True, held_passes=nothing_held)
    assert counted["uncheckedRejects"] == dict(first=4, count=1)
    assert "미처리 1장" not in page
    assert f"번호 {model_id[:6]}" in page and f"번호 {model_id[:6]}" in sheets
    assert "None" not in page
    assert "각 사진을 판정할 당시의 설정" in page and "끝까지 적용" not in page
    assert "확인 대기" in html and "확인 대기" in sheets
    assert "해당 기록이 없습니다." in html
    assert "2026-12-02" in page and "~" in page
    assert "허용 — 모델이 합격으로 본 사진을" in page and "저장 평가 기준 충족" in page
    assert "비교 불량 사진 31장 중 놓친 불량 0장 · 기준: 최소 30장, 놓친 불량 0장" in page
    assert page.count('<svg class="chart"') == 2
    assert 'aria-label="놓친 불량 정정: 1장"' in page or 'aria-label="놓친 불량 정정: 자동 합격 → 불합격 1장"' in page
    assert "재검 → 합격" in page and "확인 없이 합격" in page
    assert "독립 정답이 없습니다" in page
    # 단일 사용자 토큰은 화면과 같이 현장 사용자로 적는다 (내부 식별자를 서명 문서에 쓰지 않는다)
    assert "현장 사용자" in page and "process-token" not in html
    assert "요약" in workbook and "놓친 불량 정정" in sheets


@pytest.mark.parametrize(("processed", "rate"), [(0, "미측정"), (1, "100.0%")])
def test_stopped_inspection_reports_review_among_processed_photos(server, processed, rate):  # noqa: F811
    api, project, prefix = context(server)
    run_id = uuid.uuid4().hex
    root = inspection.home(project) / run_id
    root.mkdir(parents=True)
    spec = dict(modelId=uuid.uuid4().hex, createdAt="2026-12-02T00:30:00+00:00",
                policy={"normalLabel": "정상", "reviewThreshold": .4}, trial=True)
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(spec),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        for i in range(3):
            result = json.dumps(dict(verdict="REVIEW", prediction="defect")) if i < processed else None
            db.execute("insert into photos values(?,?,?,null,null,null)", (i + 1, f"{i}.png", result))
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                      project["project_dir"], "inspection", {}, job_id=run_id)
    book.transition(run_id, ref.revision, "abort")
    html, _, sheets = files(api, api.post(prefix + f"/inspections/{run_id}/reports"))
    page = cover_part(html)
    assert f'k-label">재검률</p><p class="k-value">{rate}</p>' in page
    assert "재검률" in sheets and rate in sheets
    for words in (f"자동 판정 재검 {processed}장 / 처리 {processed}장", f"확인 대기 {processed}장",
                  f"미처리 {3 - processed}장", "다시 검사하십시오"):
        assert words in page and words in sheets, words
    assert f"<td>미처리</td><td>미처리</td><td>{3 - processed}</td>" in html
    assert "재검 미처리" not in page


def test_report_percent_does_not_round_nonzero_risk_to_none():
    assert rc.percent(1, 3600) == "0.1% 미만"
    assert rc.percent(3599, 3600) == "99.9% 초과"
    assert rc.percent(0, 3600) == "0.0%"
    assert rc.percent(3600, 3600) == "100.0%"
    assert rc.percent(0, 0) == "미측정"


def test_inspection_cover_names_the_run_in_the_site_time_zone(server, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    """The saved run name carries the server's local time. On the signed page it must not disagree with the period."""
    api, project, prefix = context(server)
    run_id, model_id = uuid.uuid4().hex, uuid.uuid4().hex
    root = inspection.home(project) / run_id
    root.mkdir(parents=True)
    spec = dict(modelId=model_id, folder="라인 입고", mode="inspection", createdAt="2026-12-02T00:30:00+00:00",
                policy={"normalLabel": "정상", "reviewThreshold": .4})
    trained = "2026-12-01T23:14:45Z"
    spec["policy"]["modelCreatedAt"] = trained
    spec["modelDisplayName"] = "빠른 분류 · " + display_names.local_timestamp(trained)
    spec["displayName"] = "폴더 검사 · 라인 입고 · 2026-12-02 00:30"  # as saved by a server whose clock is UTC
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(spec),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values(1,'a.png',?,'OK','검토자','2026-12-02T01:00:00Z')",
                   (json.dumps(dict(verdict="REVIEW", prediction="defect")),))
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                      project["project_dir"], "inspection", {}, job_id=run_id)
    book.transition(run_id, ref.revision, "complete")
    html, _, sheets = files(api, api.post(prefix + f"/inspections/{run_id}/reports",
                                          headers={"X-Modu-Timezone": "Asia/Seoul"}))
    page = cover_part(html)
    assert "폴더 검사 · 라인 입고 · 2026-12-02 09:30" in page
    assert "2026-12-02 09:30 ~ " in page  # the period starts at the same minute the name states
    assert "00:30" not in page
    assert "폴더 검사 · 라인 입고 · 2026-12-02 09:30" in sheets
    assert "빠른 분류 · 2026-12-02 08:14" in page
    assert sheets.count("빠른 분류 · 2026-12-02 08:14") >= 2
    revisions = set()
    for zone, when in (("Asia/Seoul", "2026-12-02 08:14"), ("UTC", "2026-12-01 23:14")):
        monkeypatch.setenv("MV_TIMEZONE", zone)
        headers = {"X-Modu-Timezone": "Europe/Berlin"}
        detail = api.get(prefix + f"/inspections/{run_id}", headers=headers).json()
        listed, = api.get(prefix + "/inspections", headers=headers).json()["items"]
        assert detail["modelDisplayName"] == listed["modelDisplayName"] == "빠른 분류 · " + when
        revisions.add(detail["policyRevision"])
    assert len(revisions) == 1
    with inspection.connection(root) as db:
        assert json.loads(db.execute("select spec from run").fetchone()[0]) == spec
    # Without a reader's zone the saved name is kept as it is.
    html, _, _ = files(api, api.post(prefix + f"/inspections/{run_id}/reports"))
    assert spec["displayName"] in cover_part(html) or display_names.run_name(spec) in cover_part(html)


def test_inspection_model_rename_keeps_both_names_and_pending_receipt_time(monkeypatch):
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    trained = datetime(2026, 12, 1, 23, 14, tzinfo=timezone.utc)
    old = "빠른 분류 · " + display_names.local_timestamp(trained)
    saved = dict(modelDisplayName=old, policy=None)
    entry = dict(created_at=trained.timestamp(), displayName="새 이름")
    zone = ZoneInfo("Asia/Seoul")
    localized = "빠른 분류 · 2026-12-02 08:14"
    assert display_names.inspection_model_name(saved, zone, entry) == localized
    assert display_names.inspection_model_name(saved, None, entry) == old
    custom = "기준 변경 전 · " + display_names.local_timestamp(trained)
    assert display_names.inspection_model_name(dict(saved, modelDisplayName=custom), zone, entry) == custom
    monkeypatch.setattr(report_tables, "model_reference", lambda *a, **kw: "새 이름")
    info = report_tables.header(PROJECT, "job_abcdef12", entry, trained, lambda _: None, zone,
                                inspection_spec=saved)
    rows = dict(info.rows)
    assert rows["모델"] == localized and rows["현재 모델 이름"] == "새 이름"
    assert rows["모델 번호"] == "abcdef" and rows["모델 생성 시각"] == "2026-12-02 08:14"
    assert rows["시각 표시 시간대"] == "Asia/Seoul"


def test_chart_svg_escapes_labels_and_keeps_axis_for_empty_data():
    chart = rc.Chart("<표>", "사진 수 (장)", "장", [rc.Bar("<a>&", []), rc.Bar("b", [("합격", 0, "pass")])])
    svg = rc.chart_svg(chart, 1)
    assert "<a>&" not in svg and "&lt;a&gt;&amp;" in svg
    assert 'class="axis-title"' in svg and ">사진 수 (장)</text>" in svg
    assert svg.count('tabindex="0"') == 2 and svg.count("<title>") == 2
    assert 'class="tick"' in svg and ">0</text>" in svg


@pytest.mark.usefixtures("opened_release")
def test_evidence_chart_marks_the_requirement_and_shows_misses():
    chart = rc.evidence_chart({"minimumDefects": 30, "facts": {"split": "test", "defects": 15, "missed": 1}},
                              {"independentDefects": 50, "independentMisses": 0, "additionalZeroMissDefectsNeeded": 47})
    svg = rc.chart_svg(chart, 2)
    assert chart.note == ("저장 평가는 불량 사진, 현장 확인은 불량 부품으로 셉니다. "
                          "자동 합격 여부는 위의 근거와 예외 허용 여부를 확인하십시오.")
    assert chart.percent_axis and svg.count('class="mark"') == 2
    assert "15 / 30장 · 놓침 1" in svg and "50 / 97개" in svg
    assert 'class="s-miss"' in svg
    unknown = rc.chart_svg(rc.evidence_chart(None, {}), 3)
    assert unknown.count("기록 없음") >= 2 and 'class="mark"' not in unknown


@pytest.mark.usefixtures("opened_release")
def test_evidence_chart_keeps_readings_clear_of_the_reference_mark():
    for defects, misses in [(24, 0), (30, 0), (100, 4)]:
        chart = rc.evidence_chart({"minimumDefects": 30, "facts": {"defects": defects, "missed": misses}}, {})
        svg = rc.chart_svg(chart, 1)
        marker = re.search(r'<line x1="([\d.]+)"[^>]+class="mark"', svg)
        label = re.search(r'<text x="([\d.]+)"[^>]+class="value"', svg)
        assert float(label[1]) > float(marker[1]) + 3
        assert float(label[1]) + len(chart.bars[0].text) * 6.5 <= 360


def test_displayed_readings_preserve_threshold_crossings_and_measured_zero():
    from backend.api.v2.report_sorting import photo_confidence
    for score, expected in [(None, None), (.99999988, "99.99% 초과"), (1, "100%"), (0, "0%"),
                            (.0000001, "0.01% 미만"), (.599999, "60% 미만"), (.399999, "40% 미만"),
                            (.5999, "59.99%"), (.618712, "약 61.87%")]:
        assert photo_confidence(score, .6) == expected


@pytest.mark.usefixtures("opened_release")
def test_evidence_chart_keeps_the_actual_minimum_after_it_is_met():
    from backend.api.v2.sequential_gate import needed
    for misses in (0, 2):
        target, defects = .05, 194
        minimum = misses + needed(misses, misses, target)
        evidence = dict(independentDefects=defects, independentMisses=misses, missRateTarget=target,
                        additionalZeroMissDefectsNeeded=needed(misses, defects, target))
        chart = rc.evidence_chart(dict(minimumDefects=30, facts=dict(split="test", defects=79, missed=0)), evidence)
        assert minimum < defects and chart.bars[1].scale == minimum
        svg = rc.chart_svg(chart, 1)
        assert f"194 / {minimum}개" in svg
        assert ">300%</text>" in svg and 'class="mark"' in svg
    legacy = rc.field_bar(dict(independentDefects=194, independentMisses=0, additionalZeroMissDefectsNeeded=0))
    assert legacy.scale is None and "194 / 194" not in legacy.text


@pytest.mark.parametrize(("task", "expected"), [
    ("classification", ("양품 확신도 100% 이상", "불량 확신도 60% 이상")),
    ("detection", ("박스", "40% 미만", "60% 이상", "그 사이는 재검")),
    ("segmentation", ("영역", "40% 미만", "60% 이상", "그 사이는 재검")),
])
def test_signed_and_detailed_policy_use_named_cutoffs_and_units(task, expected):
    from backend.api.v2.report_tables import policy_rows
    policy = dict(reviewThreshold=1. if task == "classification" else .6, defectThreshold=.6)
    for text in (rc.thresholds(policy, task), str(policy_rows(policy, str, task))):
        for fragment in expected:
            assert fragment in text
        assert "판정 기준값" not in text


@pytest.fixture
def named(monkeypatch):
    monkeypatch.setattr(display_names, "model_reference", lambda *a, **k: "빠른 분류 · 번호 abc123")


def model_cover(rows, *, policy=None, evidence=None, active=True, known=True):
    return rc.model_cover(
        project=PROJECT, model_id="m1", entry={"created_at": 1765000000}, result={"operatingEvidence": evidence or {}},
        rows=rows, policy=policy or {}, policy_known=known, sources="학습·모델 선택과 분리된 시험 사진",
        generated="2026-12-12 10:00", document="RPT-X", person=lambda a: a or "",
        zone=None, current={"activeModelId": "m1" if active else "other"}, title="모델 결과 보고서")


@pytest.mark.parametrize(("split", "selection", "label"), [
    ("val", False, "검증"), ("test", True, "검증"), ("test", False, "시험"), (None, False, "평가"),
])
def test_trial_chart_names_the_evaluation_split(named, monkeypatch, split, selection, label):
    from datetime import datetime, timezone
    from backend.api.v2 import report_tables as tables

    result = {"split": split, "usedForSelection": selection}
    rows = [dict(name="a.png", truth="NG", defective=True, verdict="NG", verdictAtThreshold="NG")]
    policy = {"trainingNotice": "운영 검사에 사용할 수 없습니다."}
    monkeypatch.setattr(tables, "model_rows", lambda *a: (result, {}, {}, policy, rows, True))
    monkeypatch.setattr(tables, "report_person", lambda _: lambda actor: actor)
    monkeypatch.setattr(tables, "display_zone", lambda _: timezone.utc)
    monkeypatch.setattr(tables, "model_reference", display_names.model_reference)
    monkeypatch.setattr(tables.store, "metadata", lambda _: ({}, None))
    report = tables.make_model(None, dict(PROJECT, task="detection"), "m1", datetime.now(timezone.utc))
    caption = f"{label} 사진의 정답별 판정 · 비운영 검사"
    assert caption in rc.html(report.cover)
    assert any(row[0].startswith(caption) for row in report.cover.rows())
    assert "비운영 검사 결과" in report[-1].columns
    assert "운영 판정" not in report[-1].columns


@pytest.mark.parametrize("complete", [True, False])
def test_anomaly_report_separates_test_overcalls_from_rejected_good_photos(named, monkeypatch, tmp_path, complete):
    from datetime import datetime, timezone
    from zipfile import ZipFile
    from backend.api.v2 import report_files, report_tables as tables

    low, high = .8859336376190186, .9500728249549866
    policy = dict(reviewThreshold=low, defectThreshold=high, automaticPassSuspended=True)
    rows = [
        dict(name="a.png", truth="good", defective=False, score=low, verdict="REVIEW", verdictAtThreshold="NG"),
        dict(name="b.png", truth="good", defective=False, score=.8, verdict="REVIEW", verdictAtThreshold="OK"),
        dict(name="c.png", truth="defect", defective=True, score=high, verdict="NG", verdictAtThreshold="NG"),
    ]
    if not complete:
        rows[0].update(score=None, verdictAtThreshold=None)
    result = dict(split="test", threshold=low, evaluationFacts=dict(total=3, split="test", defects=1, missed=0))
    entry = dict(splitCounts=dict(test=3))
    monkeypatch.setattr(tables, "model_rows", lambda *a: (result, {}, entry, policy, rows, True))
    monkeypatch.setattr(tables, "report_person", lambda _: lambda actor: actor)
    monkeypatch.setattr(tables, "display_zone", lambda _: timezone.utc)
    monkeypatch.setattr(tables, "model_reference", display_names.model_reference)
    monkeypatch.setattr(tables.store, "metadata", lambda _: ({}, None))
    report = tables.make_model(None, dict(PROJECT, task="anomaly"), "m1", datetime.now(timezone.utc))
    kpi = next(k for k in report.cover.kpis if k.label == "과검출")
    assert kpi.value == ("1장" if complete else "미측정")
    assert "불합격 판정 0장" in kpi.detail
    info = dict(report[0].rows)
    assert info["과검출 (시험 기준 이상인 양품)"] == (1 if complete else "미측정")
    assert info["운영 판정에서 불합격한 양품"] == 0
    report_files.write_html(tmp_path / "a.html", report.cover.title, report)
    report_files.write_xlsx(tmp_path / "a.xlsx", report)
    with ZipFile(tmp_path / "a.xlsx") as workbook:
        sheets = "".join(workbook.read(k).decode() for k in workbook.namelist() if k.startswith("xl/worksheets/"))
    for doc in ((tmp_path / "a.html").read_text(encoding="utf-8"), sheets):
        assert f"합격 후보 {low} 미만" in doc and f"불합격 후보 {high} 이상" in doc
        assert f"이상 점수 {low} 이상" in doc and "불합격 판정 0장" in doc
        assert "사람이 확인할 사진 2장(재검 1 + 보류한 합격 후보 1) / 평가 3장 · 현장 표본 확인 전" in doc
        assert "정답별 운영 판정 구성 · 표본 확인 전" in doc
        assert "운영 판정 (표본 확인 전)" in doc
    # The bars by truth count the same two photos under the name of the sum, never 재검 beside a line that separates them (V54).
    named = {name: sum(n for bar in report.cover.charts[0].bars for word, n, _ in bar.segments if word == name)
             for name in ("재검", "사람이 확인할 사진")}
    assert named == {"재검": 0, "사람이 확인할 사진": 2}
    assert [name for name, tone in report.cover.charts[0].legend if tone == "review"] == ["사람이 확인할 사진"]
    assert rc.sent_name(dict(review=2, own=2, held=0)) == "재검"
    assert rc.sent_name() == rc.sent_name(dict(review=2, own=None, held=None)) == "사람이 확인할 사진"
    for doc in ((tmp_path / "a.html").read_text(encoding="utf-8"), sheets):
        assert "현장에서 표본으로 확인하는 합격·불합격 후보는 사람이 확인할 사진에 포함하지 않습니다." in doc
        assert doc.count(str(high)) >= 3  # cover, detailed rules and a photo at the upper edge


def test_partial_box_counts_are_unmeasured_on_cover_and_spreadsheet(named, monkeypatch):
    from datetime import datetime, timezone
    from backend.api.v2 import report_tables as tables

    result = dict(split="val", countsComplete=False, truncatedPhotos=1,
                  evaluationFacts=dict(total=2, split="val", defects=1, missed=0, overcalls=0))
    rows = [dict(name="a.png", truth="NG", defective=True, verdict="REVIEW", verdictAtThreshold="REVIEW", truncated=True),
            dict(name="b.png", truth="OK", defective=False, verdict="REVIEW", verdictAtThreshold="OK")]
    policy = {"automaticPassSuspended": True}
    monkeypatch.setattr(tables, "model_rows", lambda *a: (result, {}, {}, policy, rows, True))
    monkeypatch.setattr(tables, "report_person", lambda _: lambda actor: actor)
    monkeypatch.setattr(tables, "display_zone", lambda _: timezone.utc)
    monkeypatch.setattr(tables, "model_reference", display_names.model_reference)
    monkeypatch.setattr(tables.store, "metadata", lambda _: ({}, None))
    report = tables.make_model(None, dict(PROJECT, task="detection"), "m1", datetime.now(timezone.utc))
    assert "박스 수 한도" in rc.html(report.cover)
    kpi = {k.label: k.value for k in report.cover.kpis}
    assert kpi["놓친 불량"] == kpi["과검출"] == "미측정"
    assert kpi["사람이 확인할 사진"] == "100.0%"
    assert "놓친 불량 (합격) 0장" not in str(report.cover.rows())
    assert "놓친 불량 (합격)" in str(rc.verdict_bar("불량 사진", ["OK", "REVIEW"], True, limited=True))
    info = dict(report[0].rows)
    assert info["놓친 불량"] == info["과검출 (양품을 불합격으로 판정)"] == "미측정"
    assert "박스 수 한도" in info["집계 제한"]
    assert "남은 박스만 집계" in report[1].name
    assert report[-1].rows[0][-2:] == ["미측정", "미측정"]


def test_trial_and_region_limits_travel_with_report_rows(named, tmp_path):
    from backend.api.v2 import report_files, report_tables
    from backend.api.v2.display_names import TRIAL_NOTICE

    notice = "서버 실행 설정에서 사전 학습을 켠 뒤 승인된 파일로 다시 학습하십시오."
    changed = rc.changed_region(None, {"revision": 10, "include": [
        {"kind": "rect", "points": [[0., 0.], [.5, 1.]]}], "outside": "mask"}, True)
    assert "학습 당시 사진 전체" in changed and "판 10 · 가림 적용 (평가 전)" in changed
    for policy, active, expected in [
        ({"trainingNotice": notice}, False, notice),
        ({"regionNotice": changed, "regionMismatch": "held"}, True, changed),
    ]:
        cover = model_cover([], policy=policy, evidence={"status": "open"}, active=active)
        assert expected in rc.html(cover) and expected in dict(cover.rows()).values()
        if active:
            assert cover.basis_status.startswith("보류")
            assert "현재 검사 영역에서 다시 평가" in rc.html(cover)
        else:
            assert cover.trial and TRIAL_NOTICE in cover.basis_status
            tables = report_tables.Tables([report_tables.Table("정보", ("항목", "내용"), [["검사 구분", TRIAL_NOTICE]])])
            tables.cover = cover
            report_files.write_html(tmp_path / "trial.html", cover.title, tables)
            assert (tmp_path / "trial.html").read_text(encoding="utf-8").count(TRIAL_NOTICE) >= 3
            report_files.write_evaluation_csv(tmp_path / "trial.csv", tables)
            assert TRIAL_NOTICE in (tmp_path / "trial.csv").read_text(encoding="utf-8-sig")


@pytest.mark.parametrize("measured", [True, False])
def test_previous_region_never_becomes_a_green_zero_or_the_current_headline(named, measured):
    policy = {"regionMismatch": "evaluated" if measured else "held", "automaticRejectHeld": True,
              "automaticPassSuspended": True, "defectThreshold": .6, "reviewThreshold": 1.}
    if measured:
        policy.update(regionEvaluation=dict(evaluated=2, originalTotal=2, missed=1),
                      regionHold="inspection_region_missed")
    cover = model_cover([dict(defective=True, verdict="REVIEW", verdictAtThreshold="NG"),
                         dict(defective=False, verdict="REVIEW", verdictAtThreshold="OK")], policy=policy,
                        evidence={"independentDefects": 0, "independentMisses": 0, "missRateTarget": .05})
    page, summary = rc.html(cover), dict(cover.rows())
    for label in ("놓친 불량", "사람이 확인할 사진", "과검출", "평가 사진"):
        assert f"이전 영역 · {label}" in page and f"이전 영역 · {label}" in summary
        assert label not in summary
    assert cover.kpis[0].value == "0장" and cover.kpis[0].tone == "muted"
    assert "자동 불합격 중지" in summary["판정 기준"] and "자동 불합격 중지" in page
    assert "0개 · 놓친 불량 미측정 · 불량을 놓치는 비율 목표 5%" in summary["현장 확인"]
    if measured:
        assert "현재 영역" in summary["저장 평가"] and "기록이 없습니다" not in summary["저장 평가"]
        assert "다시 평가" in cover.charts[1].bars[0].text


@pytest.mark.usefixtures("opened_release")
def test_report_separates_fresh_parts_after_redesignation_from_all_field_evidence(named):
    reason = "redesignation_confirmation_required"
    fresh = dict(confirmedGood=0, caught=8, missed=0, additionalZeroMissDefectsNeeded=496)
    policy = dict(automaticPassSuspended=True, fieldReason=reason, reentryEvidence=fresh)
    evidence = dict(reason=reason, independentDefects=15, independentMisses=0, reentryEvidence=fresh)
    model = model_cover([], policy=policy, evidence=evidence)
    field = rc.inspection_cover(
        project=PROJECT, spec=dict(modelId="m1", policy=policy), entry={}, photos=[], reviewers=[],
        started="", ended="", generated="", document="", person=str, zone=None, current={}, title="현장 검사 보고서")
    for cover in (model, field):
        for text in (rc.html(cover), str(cover.rows())):
            assert "재지정 뒤 새 부품" in text
            assert "양품 0개 · 불량 8개 중 놓침 0개" in text
            assert "불량 496개" in text
            assert "불량을 놓치는 비율 목표 미충족" not in text
    assert "확인한 불량 부품 15개" in rc.html(model)
    assert "재지정 뒤 불량" in rc.html(model) and "8 / 504개" in rc.html(model)
    assert "다른 보류 조건" not in rc.html(model)
    empty = model_cover([], policy=policy, evidence=dict(evidence, reentryEvidence=dict(fresh, caught=0)))
    assert "불량 0개 · 놓침 미측정" in rc.html(empty) and "불량 0개 중 놓침 0개" not in rc.html(empty)
    good_pending = model_cover([], policy=policy, evidence=dict(
        evidence, reentryEvidence=dict(fresh, additionalZeroMissDefectsNeeded=0)))
    assert "양품 확인 필요" in rc.html(good_pending) and "8 / 8개" not in rc.html(good_pending)
    assert "재지정 뒤 새 부품" in rc.html(model_cover([], policy=policy, evidence={"reason": reason}))
    missed = model_cover([], policy=policy, evidence=dict(evidence, reentryEvidence=dict(fresh, missed=1)))
    assert "불량 9개 중 놓침 1개" in rc.html(missed) and "불량 496개" not in rc.html(missed)


def test_spreadsheet_distinguishes_saved_cutoff_from_missing_pass_evidence(named):
    cover = model_cover([], policy={"savedThreshold": .6, "reviewThreshold": .8})
    rows = cover.rows()
    assert [k for k, v in rows].count("저장 평가") == 1
    assert "60%" in dict(rows)["학습 당시 기준"] and "80%" in dict(rows)["판정 기준"]
    assert "자동 합격 기준에 쓸 평가 기록이 없습니다" in dict(rows)["저장 평가"]


def test_model_cover_counts_missed_defects_and_never_claims_pass_when_held(named):
    rows = ([dict(defective=True, verdict="OK")] * 2 + [dict(defective=True, verdict="NG")] * 8
            + [dict(defective=False, verdict="OK")] * 9 + [dict(defective=False, verdict="REVIEW")])
    criterion = {"rule": "stored_evaluation", "minimumDefects": 30, "facts": {"split": "test", "defects": 40, "missed": 0}}
    cover = model_cover(rows, policy={"automaticPassSuspended": True, "passCriterion": criterion},
                        evidence={"status": "open"})
    kpi = {k.label: k for k in cover.kpis}
    assert kpi["놓친 불량"].value == "2장" and kpi["놓친 불량"].tone == "fail"
    assert kpi["사람이 확인할 사진"].value == "5.0%"
    assert cover.basis_status.startswith("보류")
    page = rc.html(cover)
    assert "놓친 불량 (합격)" in page and "불량 사진: " in page
    assert cover.charts[0].bars[1].segments[0] == ("놓친 불량 (합격)", 2, "miss")
    inactive = model_cover(rows, policy={"automaticPassSuspended": False}, evidence={"status": "open"}, active=False)
    assert inactive.basis_status.startswith("보류")
    assert ["보류 사유", "운영 모델이 아닙니다. 이 모델로 검사하면 합격 후보를 모두 재검으로 보냅니다."] in inactive.basis
    opened = model_cover(rows, policy={"automaticPassSuspended": False, "passCriterion": criterion},
                         evidence={"status": "open", "independentDefects": 97, "independentMisses": 0,
                                   "additionalZeroMissDefectsNeeded": 0, "missRateTarget": .05, "missRateUpper95": .03})
    assert opened.basis_status.startswith("허용") and opened.tone == "pass"
    assert any("불량을 놓치는 비율 목표 5%" in value for _, value in opened.basis)
    unknown = model_cover(rows, known=False)
    assert {k.label: k.value for k in unknown.kpis}["놓친 불량"] == "미측정"


@pytest.mark.usefixtures("opened_release")
@pytest.mark.parametrize(("reason", "remedy", "opens"), [
    ("more_than_two_labels", None, "사진을 늘려도 합격 후보는 나오지 않습니다."),
    ("trained_from_nothing", "fast_classifier", "‘빠른 분류’ 모델로 다시 학습하십시오."),
    ("model_without_pass_cutoff", "fast_classifier", "‘빠른 분류’ 모델로 다시 학습하십시오."),
])
@pytest.mark.parametrize("installed", [True, False], ids=["file installed", "no file"])
def test_a_model_that_never_derives_a_cutoff_gets_its_reason_and_no_needed_number(
        named, monkeypatch, reason, remedy, opens, installed):
    from backend.api.v2 import training_options
    monkeypatch.setattr(training_options, "available", lambda model: installed)
    if remedy and not installed:  # as the result page: the advice cannot be followed before an administrator acts
        opens = f"{opens} {rc.FILE_FIRST}"
    rows = [dict(defective=True, verdict="NG")] * 6 + [dict(defective=False, verdict="REVIEW")] * 6
    criterion = {"rule": "held", "minimumDefects": 30, "facts": {"defects": 6, "missed": 0}}
    evidence = {"status": "held", "independentDefects": 6, "independentMisses": 0, "missRateTarget": .05}
    policy = {"automaticPassSuspended": True, "passCriterion": criterion}
    cover = model_cover(rows, policy=policy, evidence=dict(evidence, reason=reason, remedy=remedy))
    why = dict(cover.basis)["보류 사유"]
    assert why.startswith(rc.HELD_REASONS[reason]) and why.endswith(opens)
    page = rc.html(cover)
    assert "30장" not in page and "충족 정도" not in page and "현장 확인" not in dict(cover.basis)
    assert page.count('<svg class="chart"') == 1
    # Before the designation the same reason stands beside the one that ends with it.
    waiting = model_cover(rows, policy=policy, evidence=dict(evidence, reason=reason, remedy=remedy), active=False)
    assert dict(waiting.basis)["보류 사유"].startswith("운영 모델이 아닙니다.") and dict(waiting.basis)["보류 사유"].endswith(opens)
    # A model whose evidence can still open the pass keeps the number and the figure.
    counted = rc.html(model_cover(rows, policy=policy, evidence=dict(evidence, reason="miss_bound_exceeded")))
    assert "기준: 최소 30장" in counted and "충족 정도" in counted


@pytest.mark.parametrize("bound,expected", [
    (.02501, "2.6%"),
    (.025, "2.5%"),
    (.000042, "0.1%"),
    (1.0, "100.0%"),
    (None, None),
])
def test_signed_cover_rounds_field_upper_bound_up_like_the_evidence_screen(named, bound, expected):
    cover = model_cover([dict(defective=True, verdict="NG")],
                        evidence={"independentDefects": 194, "independentMisses": 0,
                                  "missRateTarget": .05, "missRateUpper95": bound})
    label = "놓칠 수 있는 비율의 상한(95% 신뢰수준)"
    field = dict(cover.basis)["현장 확인"]
    if expected is None:
        assert label not in field
    else:
        assert f"{label} {expected}" in field
    assert field in rc.html(cover)
    assert ["현장 확인", field] in cover.rows()


def test_closed_cover_asks_only_for_the_numbers_to_be_checked(named):
    from backend import release_gate

    page = rc.html(model_cover([dict(defective=False, verdict="REVIEW")], policy={"automaticPassSuspended": True}))
    assert '<p class="sign-note">서명자는 위 수치가 같은 문서 번호의 상세 기록과 일치함을 확인합니다.</p>' in page
    assert "자동 합격 기준과 예외 허용 여부" not in page and "자동 합격 여부는" not in page
    assert page.count(release_gate.AUTOMATIC_PASS_MESSAGE) == 1


def test_manager_exception_and_signed_statement_do_not_certify_the_target(named, opened_release):
    model = model_cover([dict(defective=False, verdict="OK")], policy={
        "automaticPassSuspended": False,
        "passCriterion": {"rule": "manager_exception", "reason": "시험 승인"},
    }, evidence={"status": "open"})
    page = rc.html(model)
    assert model.basis_status.startswith("예외 허용")
    assert "자동 합격 기준과 예외 허용 여부를 함께 확인하십시오. 자동 합격은 모든 불량의 검출을 보증하지 않습니다." in page
    assert "자동 합격 허용은 목표 기준을 충족" not in page
    designation = dict(modelId="m1", actor=None, at="2026-12-02T12:20:00Z", reason="직접 확인했습니다.")
    state = dict(activeModelId="m1", designationHistory=[designation])
    text, active = rc.operating_text(PROJECT, state, "m1", lambda _: "담당자", None)
    assert active and text.endswith("직접 확인했습니다.") and ".." not in text


def test_unobserved_class_is_not_a_successful_zero_on_signed_cover(named):
    good_only = model_cover([dict(defective=False, verdict="REVIEW")] * 7)
    assert good_only.kpis[0].value == "미측정" and good_only.kpis[0].tone != "pass"
    assert "불량 사진이 없" in good_only.kpis[0].detail
    assert good_only.kpis[1].value == "100.0%"
    assert model_cover([dict(defective=True, verdict="NG")]).kpis[2].value == "미측정"


def test_long_reasons_are_clipped_on_the_signed_page_only(named):
    reason = "가" * 400
    cover = model_cover([dict(defective=False, verdict="OK")],
                        policy={"autoOkOverride": {"writtenReason": reason, "actor": "담당"}})
    page = rc.html(cover)
    assert reason not in page and "(상세 기록 참조)" in page
    assert ["예외 사유", reason] in cover.rows()


def test_the_reason_of_a_hold_is_not_called_an_exception(named):
    """The signed page names why the automatic pass is held; an exception is only what a manager allowed in writing."""
    held = dict(rule="held", reason="변화 감지로 자동 합격을 보류했습니다.", minimumDefects=30, facts=None)
    assert rc.exception_rows({}, held, str) == [["보류 사유", held["reason"]]]
    assert rc.exception_rows({}, held, str, held=[held["reason"]]) == []            # the page has said it already
    allowed = dict(rule="manager_exception", reason="담당자가 승인했습니다.")
    assert rc.exception_rows({}, allowed, str) == [["예외 사유", allowed["reason"]]]
    names = [name for name, _ in report_tables.policy_rows(dict(passCriterion=held), str, "classification")]
    assert "자동 합격 보류 사유" in names and "자동 합격 예외 사유" not in names


def test_measure_cover_draws_two_before_after_charts(named):
    cover = rc.measure_cover(
        project=dict(name="문자", task="text_reading"), model_id="m", entry={}, generated="2026-12-12 10:00",
        document="RPT-Y", person=lambda a: a, zone=None, current={}, title="모델 결과 보고서",
        result={"metrics": {"before": {"all": {"characterAccuracy": .5, "wholeStringAccuracy": .25, "crops": 4}},
                            "after": {"all": {"characterAccuracy": .95, "wholeStringAccuracy": .75, "crops": 4,
                                              "edits": 1}}}})
    page = rc.html(cover)
    assert page.count('<svg class="chart"') == 2 and "학습 전" in page and "95.0%" in page


def test_restoration_cover_matches_screen_units_splits_and_input_source(named):
    val = dict(total=4, before={"psnrDb": 20.0217, "ssim": .671738}, after={"psnrDb": 23.4269, "ssim": .681549})
    test = dict(total=2, before={"psnrDb": 20.0406, "ssim": .670999}, after={"psnrDb": 23.4506, "ssim": .680472})
    def report(metrics, options):
        return rc.measure_cover(
            project=dict(name="사진 쌍", task="image_enhancement"), model_id="job_enhance_143259af", entry={},
            generated="2026-12-12 10:00", document="RPT-X", person=lambda a: a, zone=None, current={},
            title="모델 결과 보고서", result={"restorationMetrics": metrics, "trainingOptions": options})

    cover = report(dict(val=val, test=test), dict(epochs=1, degradation={"light": .8}))
    page = rc.html(cover)
    sheet = dict(cover.rows())
    for value in ("번호 143259", "합성 열화", "시험 사진 쌍", "23.45 dB", "0.6805", "검증 전", "시험 후"):
        assert value in page and value in str(sheet)
    for removed in ("운영 모델", "자동 합격", "복원…", "×100"):
        assert removed not in page and removed not in str(sheet)
    assert sheet["PSNR · 검증 후"] == "23.43 dB"
    assert sheet["SSIM · 검증 전"] == "0.6717"
    assert sheet["SSIM · 시험 후"] == "0.6805"
    actual = report(dict(val=val), dict(degradation=None))
    assert "실제 입력 사진" in rc.html(actual) and "검증 사진 쌍" in rc.html(actual)
    assert "시험 사진 쌍" not in rc.html(actual)
    unknown = rc.html(report({}, {}))
    assert "미측정" in unknown and "실제 입력 사진" not in unknown and "합성 열화" not in unknown
    test["before"]["ssim"] = -.1
    svg = rc.chart_svg(report(dict(test=test), {}).charts[1], 2)
    assert ">-1</text>" in svg and 'x="188.2"' in svg and ">-0.1000</text>" in svg


def test_sample_report_for_the_fake_adapter_is_current():
    path = REPO / "web/src/api/fake/sampleReport.ts"
    assert path.read_text(encoding="utf-8") == report_sample.typescript(), (
        "python -m backend.api.v2.report_sample web/src/api/fake/sampleReport.ts")


@pytest.mark.parametrize(("missed", "value", "tone"), [(1, "1장", "fail"), (None, "미측정", "muted")])
def test_original_geometry_with_corrected_labels_leads_with_the_reassessment(named, missed, value, tone):
    policy = dict(regionEvaluation=dict(evaluated=2, originalTotal=2, missed=missed),
                  regionHold="inspection_region_missed" if missed else "inspection_region_incomplete",
                  automaticPassSuspended=True)
    rows = [dict(defective=True, verdict="NG", verdictAtThreshold="NG"),
            dict(defective=False, verdict="REVIEW", verdictAtThreshold="OK")]
    cover = model_cover(rows, policy=policy, evidence={"status": "open"})
    assert cover.basis_status.startswith("보류")
    assert cover.kpis[0].value == value and cover.kpis[0].tone == tone
    assert not any(k.tone == "pass" for k in cover.kpis)
    assert dict(cover.rows())["재평가 · 놓친 불량"].startswith(value)
    assert "학습 당시 이름표" in cover.charts[0].title
    assert "학습 당시 0장" in rc.html(cover)


def test_current_photo_edits_and_original_scores_remain_distinct_in_model_exports(named, monkeypatch, tmp_path):
    import csv
    from datetime import datetime, timezone
    from backend.api.v2 import model_manifests, report_files, report_tables as tables
    from backend.tests.evaluation_record import project_with_model, with_compared_inputs

    project = dict(project_with_model(tmp_path / "project", "m1", "classification"), name=PROJECT["name"])
    photo = dict(file="a.png", name="a.png", label="양품", split="test", width=64, height=64, added_at=1000., revision=1,
                 sha256=hashlib.sha256(png()).hexdigest())
    store.photo_path(project, photo).parent.mkdir(parents=True, exist_ok=True)
    store.photo_path(project, photo).write_bytes(png())
    with store.transaction(project) as state:
        state["photos"]["p"] = photo
        state["jobs"]["m1"]["manifestDigest"] = digest = model_manifests.freeze(project, state, {})
    with_compared_inputs(project, "m1")
    rows = [dict(name="a.png", truth="양품", defective=False, verdict="REVIEW", verdictAtThreshold="OK")]
    result = dict(split="test", total=1, stale=False, evaluationFacts=dict(split="test", total=1, defects=1, missed=0))
    entry = dict(manifestDigest=digest)
    policy = dict(regionEvaluation=dict(evaluated=1, originalTotal=1, missed=1),
                  regionHold="inspection_region_missed", automaticPassSuspended=True)
    monkeypatch.setattr(tables, "model_rows", lambda *a: (result, {}, entry, policy, rows, True))
    monkeypatch.setattr(tables, "report_person", lambda _: lambda actor: actor)
    monkeypatch.setattr(tables, "display_zone", lambda _: timezone.utc)
    monkeypatch.setattr(tables, "model_reference", display_names.model_reference)

    def exported():
        report = tables.make_model(None, project, "m1", datetime.now(timezone.utc))
        csv_path = tmp_path / "evaluation.csv"
        report_files.write_evaluation_csv(csv_path, report)
        with csv_path.open(encoding="utf-8-sig") as stream:
            record, = csv.DictReader(stream)
        return report, dict(report[0].rows), record

    report, info, record = exported()
    assert info["데이터 변경"] == "없음"
    assert info["판정 집계 범위"] == "학습 당시 이름표"
    assert info["재평가 · 놓친 불량"] == 1
    assert "위치 수" not in " ".join(report[-1].columns)
    assert len(report[-1].columns) == len(report[-1].rows[0]) == 5
    assert report[-1].columns[1] == "학습 당시 정답"
    assert record["판정 집계 범위"] == "학습 당시 이름표"
    assert record["놓친 불량"] == "0" and record["재평가 · 놓친 불량"] == "1"
    assert "다시 평가 필요" not in record

    with store.transaction(project) as state:
        state["photos"]["p"].update(label="불량", revision=2)
    report, info, record = exported()
    reason = "평가한 뒤 사진 1장의 이름표가 바뀌었습니다."
    assert info["데이터 변경"] == "있음" and info["다시 평가 필요"].startswith(reason)
    assert info["놓친 불량"] == info["과검출"] == info["사람이 확인할 사진"] == "다시 평가 필요"
    assert record["놓친 불량"] == "다시 평가 필요" and record["다시 평가 필요"] == info["다시 평가 필요"]
    assert report[-1].name == "이전 평가 기록 · 현재 검사 성능 아님"   # The original scores, with their date.
    then = dict(report[-1].rows)
    assert (then["평가 사진"], then["불량 사진"], then["놓친 불량"], then["사용 제한"]) == (1, 1, 0, reason)


def test_held_passes_opposing_passes_and_trial_signature():
    def page(trial, *rows):
        return rc.inspection_cover(
            project=PROJECT, spec=dict(modelId="m1", trial=trial), entry={}, photos=list(rows), reviewers=[],
            started="", ended="", generated="", document="", person=str, zone=None, current={}, title="검사 보고서")

    held = dict(id=1, processed=True, first="REVIEW", automatic="OK", final="NG", override="NG", heldMiss=True)
    opposing = dict(id=7, processed=True, first="NG", automatic="NG", final="OK", override="OK")
    returned = dict(id=8, processed=True, first="OK", automatic="OK", final="REVIEW", override=None)
    report = page(False, held, opposing)
    for text in (rc.html(report), str(report.rows())):
        assert "모델 판단대로였다면 놓쳤을 불량 1장" in text and "자동 합격 없음" in text
        assert "모델 판단과 다르게 합격" in text and "사진 번호 7" in text and "과검출 정정" not in text
    initial, changes = report.charts
    assert initial.bars[0].segments[:2] == [("합격", 0, "pass"), ("재검", 1, "review")]
    assert ("불합격 → 합격", "muted") in changes.legend
    assert ("재검 → 불합격", "fail") in changes.legend
    sampled = page(False, held, dict(opposing, first="REVIEW"))
    assert sampled.kpis[2].value == "1장"  # still against the model, but routed to review
    assert {bar.label: bar.segments[0][1] for bar in sampled.charts[1].bars} == {
        "확인 후 유지": 0, "불합격 → 합격": 0, "재검 → 합격": 1, "재검 → 불합격": 1, "확인 대기": 0, "확인 없이 합격": 0}
    older = page(False, held, returned)
    assert older.kpis[0].value == "0장" and "놓쳤을 불량 1장" in rc.html(older)
    trial = page(True, held)
    for text in (rc.html(trial), str(trial.rows())):
        assert "서명" not in text and "확인 및 승인" not in text
