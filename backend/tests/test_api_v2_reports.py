import csv
import hashlib
import io
import json
from pathlib import Path
import time
import uuid
import zipfile

import pytest

from backend.api.v2 import inspection, lifecycle, routes, store
from backend.engine.job_store import ledger
from backend.tests.test_api_v2 import create, png, server, installed_optional_task_engines
from backend.tests.test_api_v2_lifecycle import routes_project


def context(server, task="classification"):
    app, api = server
    pid = create(api, "보고서 <검증>", task=task)
    project = next(project for path in Path(app.state.project_dir).iterdir()
                   if store.is_v2_project(path) and (project := routes_project(path))["id"] == pid)
    return api, project, f"/api/v2/projects/{pid}"


def files(api, response, expected_missed=None, expected_csv=None, expected_class_errors=None):
    assert response.status_code == 202, response.text
    accepted = response.json()
    assert accepted["state"] == "accepted"
    prefix = str(response.request.url).split("/projects/")[1].split("/")[0]
    status_url = f"/api/v2/projects/{prefix}/report-jobs/{accepted['id']}"
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        response = api.get(status_url)
        assert response.status_code == 200, response.text
        state = response.json()
        if state["state"] not in ("accepted", "running"):
            break
        time.sleep(.03)
    assert state["state"] == "completed", state
    if state["kind"] == "model":
        download = api.get(state["downloadUrls"]["csv"])
        download.raise_for_status()
        rows = list(csv.DictReader(io.StringIO(download.content.decode("utf-8-sig"))))
        if expected_csv is not None:
            assert rows == expected_csv
        else:
            assert len(rows) == 1 and "놓친 불량" in rows[0]
        if expected_missed is not None:
            assert rows[0]["놓친 불량"] == str(expected_missed)
        if expected_class_errors is not None:
            assert rows[0]["불량을 양품으로 오분류"] == str(expected_class_errors)
            assert list(rows[0]).index("불량을 양품으로 오분류") < list(rows[0]).index("놓친 불량")
    html = api.get(state["downloadUrls"]["html"])
    xlsx = api.get(state["downloadUrls"]["xlsx"])
    assert html.status_code == xlsx.status_code == 200
    with zipfile.ZipFile(io.BytesIO(xlsx.content)) as bundle:
        assert bundle.testzip() is None
        workbook = bundle.read("xl/workbook.xml").decode()
        sheets = [bundle.read(name).decode() for name in bundle.namelist() if name.startswith("xl/worksheets/")]
    return html.text, workbook, "".join(sheets)


def test_workbook_fits_its_columns_and_keeps_review_counts_and_numeric_cells(tmp_path):
    from xml.etree import ElementTree as ET
    from backend.api.v2 import report_files, report_sample
    from backend.api.v2.report_tables import Table

    tables = report_sample.inspection_tables()
    tables.append(Table("빈 기록", ("번호", "내용"), []))
    tables.append(Table("점수 대조", ("번호", "사진", "이상 점수", "판정"), [
        [1, "=사진", .8913456, "재검"], [2, "긴 이름" * 50, .5, "합격"],
    ]))
    path = tmp_path / "report.xlsx"
    report_files.write_xlsx(path, tables)
    ns = {"s": report_files.SPREADSHEET_NS}
    with zipfile.ZipFile(path) as bundle:
        assert bundle.testzip() is None
        styles = ET.fromstring(bundle.read("xl/styles.xml"))
        assert styles.find('.//s:alignment[@wrapText="1"]', ns) is not None
        workbook = ET.fromstring(bundle.read("xl/workbook.xml"))
        names = workbook.findall("s:definedNames/s:definedName", ns)
        assert len(names) == len(tables)+1 and all(n.text.endswith("!$1:$1") for n in names)
        summary = ET.fromstring(bundle.read("xl/worksheets/sheet1.xml"))
        columns = summary.findall("s:cols/s:col", ns)
        assert float(columns[0].get("width")) >= 35 and float(columns[1].get("width")) >= 55
        values = list(summary.itertext())
        assert any("합격 " in text and "재검 176장" in text and "불합격 " in text for text in values)
        last = ET.fromstring(bundle.read(f"xl/worksheets/sheet{len(tables)+1}.xml"))
        blank = ET.fromstring(bundle.read(f"xl/worksheets/sheet{len(tables)}.xml"))
        assert "해당 기록이 없습니다." in blank.find("s:headerFooter/s:oddHeader", ns).text
        assert len(blank.findall("s:sheetData/s:row", ns)) == 1
        assert last.find("s:pageSetup", ns).get("fitToWidth") == "1"
        assert last.find("s:sheetPr/s:pageSetUpPr", ns).get("fitToPage") == "1"
        assert last.find("s:autoFilter", ns).get("ref") == "A1:D3"
        assert last.find("s:sheetViews/s:sheetView/s:pane", ns).get("state") == "frozen"
        header, short, long = last.findall("s:sheetData/s:row", ns)
        assert float(long.get("ht")) > float(short.get("ht"))
        assert header[0].get("s") != short[0].get("s")
        assert short[1].get("t") == "inlineStr" and last.find(".//s:f", ns) is None
        assert short[2].get("s") != short[1].get("s")
        assert float(short[2].find("s:v", ns).text) == .8913456


@pytest.mark.parametrize("sorting", [False, True])
def test_live_reports_preserve_every_policy_and_the_model_for_each_photo(server, sorting, monkeypatch):
    monkeypatch.setenv("MV_TIMEZONE", "Asia/Seoul")
    api, project, prefix = context(server)
    jid = uuid.uuid4().hex
    root = inspection.home(project) / jid
    root.mkdir(parents=True)
    specs = [
        dict(mode="sorting" if sorting else "inspection", modelId="job_" + number, modelDisplayName=name,
             createdAt="2026-12-02T00:00:00Z", watch=dict(folder="촬영"), folder="촬영",
             policy=dict(reviewThreshold=threshold, normalLabel=None if sorting else "정상",
                         automaticPassSuspended=True, defectThreshold=threshold))
        for name, number, threshold in [
            ("처음 기준", "abc123", .56), ("교대 직후", "fed321", .67), ("최종 기준", "fed321", .89)
        ]
    ]
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(specs[-1]),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        inspection.watch_schema(db)
        for i, (old, new) in enumerate(zip(specs, specs[1:]), 1):
            db.execute("insert into watch_models(last_photo,at,previous_spec,model) values(2,?,?,?)",
                       (f"2026-12-02T00:00:0{i}Z", json.dumps(old), new["modelId"]))
        for pid in range(1, 5):
            decision = None if sorting or pid != 3 else "NG"
            value = dict(verdict=None if sorting else "OK", prediction="정상")
            db.execute("insert into photos values(?,?,?,?,null,null)", (pid, f"{pid}.png", json.dumps(value), decision))
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                      project["project_dir"], "inspection", specs[0], job_id=jid)
    book.transition(jid, ref.revision, "complete")
    html, workbook, sheets = files(api, api.post(prefix + f"/inspections/{jid}/reports",
                                               headers={"X-Modu-Timezone": "Asia/Seoul"}))
    assert "검사 기준 변경 기록" in workbook and "구간별 판정 기준" in workbook
    for doc in (html, sheets):
        for field in ("마지막 구간", "검사 기준 변경 기록", "2026-12-02 09:00:01", "2026-12-02 09:00:02",
                      "처음 기준", "교대 직후", "최종 기준", "1~2번", "3~4번", "접수 없음",
                      "56%", "67%", "89%", "abc123", "fed321"):
            assert field in doc, field
        assert "검사를 접수할 때의 운영 모델" not in doc
        assert "접수 시점의 기준입니다" not in doc and "검사 접수 때 저장한 값" not in doc
    assert "영역 검토 · 영역 변경 이력 — 해당 기록이 없습니다." in html
    assert "<h2>영역 변경 이력</h2>" not in html
    assert "영역 검토" in workbook and "영역 변경 이력" in workbook
    assert ("<h2>판정 변경 이력</h2>" in html) == (not sorting)
    decisions = html.split("<h2>사진별 판정</h2>")[1].split("</table>")[0]
    by_file = [row for row in decisions.split("</tr>") if ".png" in row]
    assert len(by_file) == 4
    if not sorting:
        assert "3.png" in by_file[0]  # A corrected miss is printed first, but retains its original interval.
    rows = list(csv.DictReader(io.StringIO(b"".join(inspection.csv_chunks(root)).decode("utf-8-sig"))))
    assert len(rows) == 4
    for pid, row in enumerate(rows, 1):
        interval, number, name = ("1", "abc123", "처음 기준") if pid <= 2 else ("3", "fed321", "최종 기준")
        printed, = [r for r in by_file if f">{pid}.png<" in r]
        assert f"<td>{interval}</td><td>{number}</td>" in printed
        assert [row["구간"], row["모델 번호"], row["모델 이름"]] == [interval, number, name]


@pytest.mark.parametrize("trial", [False, True])
def test_inspection_report_refuses_active_and_exports_overrides(server, trial):
    api, project, prefix = context(server)
    run_id, model_id = uuid.uuid4().hex, uuid.uuid4().hex
    root = inspection.home(project) / run_id
    root.mkdir(parents=True)
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(modelId=model_id, trial=trial, policy={"normalLabel":"정상"})),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("insert into photos values(1,'먼저.png',?,'OK','운영자','2026-12-02T01:00:00Z')",
                   (json.dumps(dict(verdict="REVIEW", reason="field_confirmation", prediction="defect")),))
        db.execute("insert into photos values(2,'=위험.png',?,'NG','검토자','2026-12-02T02:00:00Z')",
                   (json.dumps(dict(verdict="OK", prediction="normal", passCriterion=dict(rule="legacy_allowance"))),))
        db.execute("create table decisions(pid integer,revision integer,event text,previous text,decision text,actor text,at text)")
        db.execute("insert into decisions values(2,1,'review','OK','NG','검토자','2026-12-02T02:00:00Z')")
    (root / "2").write_bytes(png())
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                      project["project_dir"], "inspection", {}, job_id=run_id)
    endpoint = prefix + f"/inspections/{run_id}/reports"
    assert api.post(endpoint).json()["code"] == "inspection_active"
    book.transition(run_id, ref.revision, "complete")
    html, workbook, sheets = files(api, api.post(endpoint))
    assert "보고서 &lt;검증&gt;" in html
    assert ">시험 사진<" not in html and ">시험 사진<" not in sheets
    assert "모델 시험 사진" in html and "모델 시험 사진" in sheets
    assert ('class="sign-table"' in html) is not trial
    assert ("성명·서명·일자" in sheets) is not trial
    assert html.index("=위험.png") < html.index("먼저.png")
    assert "data:image/jpeg;base64," in html
    assert "판정 변경 이력" in workbook and "검토자" in sheets
    decisions, audit = html.split("<h2>사진 번호별 검토 이력과 자동 합격 근거</h2>")
    assert "=위험.png" in decisions and "기존 명시적 허용 유지" in audit
    assert "사진 번호별 검토 이력과 자동 합격 근거" not in workbook
    assert "=위험.png" in sheets and "<f>" not in sheets
    rows = list(csv.DictReader(io.StringIO(b"".join(inspection.csv_chunks(root)).decode("utf-8-sig"))))
    mark = "비운영 검사 · 현장 판정 아님"
    assert all(row.get("검사 구분", "") == (mark if trial else "") for row in rows)
    if trial:
        assert "<title>비운영 검사 보고서 · 현장 판정 아님</title>" in html
        assert '현장 검사 보고서' not in html and '현장 검사 보고서' not in sheets
        assert mark in html.split("</style>")[0] and html.count(mark) >= len(workbook.split("<sheet ")) - 2
        assert "검사 구분" in sheets and sheets.count(mark) >= 8
    else:
        assert "<title>현장 검사 보고서</title>" in html
        assert mark not in html and mark not in sheets
    assert rows[0]["자동 판정"] == "재검" and rows[0]["수정 판정"] == "합격"
    assert rows[1]["자동 합격 기준"] == "기존 명시적 허용 유지"
    assert "기존 명시적 허용 유지" in html and "기존 명시적 허용 유지" in sheets
    assert rows[0]["사유"] == "현장 검증을 위해 사람이 판정을 확인합니다."
    reviewed, = (key for key in rows[0] if key.startswith("검토 시각("))
    assert len(rows[0][reviewed]) == 16 and "UTC" not in rows[0][reviewed]
    assert api.get(prefix + f"/report-jobs/{run_id}").status_code == 404


@pytest.mark.parametrize("sorting", [False, True])
def test_inspection_report_links_second_checks_only_to_their_decision_revision(server, monkeypatch, sorting):
    monkeypatch.setenv("MV_TIMEZONE", "UTC")
    api, project, prefix = context(server)
    jid, model = uuid.uuid4().hex, uuid.uuid4().hex
    root = inspection.home(project) / jid
    root.mkdir(parents=True)
    spec = dict(modelId=model, createdAt="2026-12-02T00:00:00Z", policy={"normalLabel": "정상"})
    if sorting:
        spec.update(mode="sorting", classes=["OK", "NG"])
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(spec),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("create table decisions(pid integer,revision integer,event text,previous text,decision text,actor text,at text)")
        db.execute("insert into photos values(1,'가.png',?,'NG','첫검사자','2026-12-02T01:10:00Z')",
                   (json.dumps(dict(verdict="REVIEW", prediction="OK")),))
        db.execute("insert into decisions values(1,1,'decision',null,'OK','첫검사자','2026-12-02T01:00:00Z')")
        db.execute("insert into decisions values(1,2,'undo','OK',null,'둘째검사자','2026-12-02T01:05:00Z')")
        db.execute("insert into decisions values(1,3,'decision',null,'NG','첫검사자','2026-12-02T01:10:00Z')")

    def check(rev, value, action, who, at, run=jid):
        # J2 (fx-verdict-6, 118fc10ac): an agreement is stored with the value agreed with; one without a verdict of
        # its own is no agreement. The agreements here are stored as the product stores them now.
        key = f"second/inspection/{run}-1/{rev}"
        return key, dict(kind="second", id=key, item=key, source="inspection", run=run, photoId="1",
                         decision=value, firstReviewer="첫검사자", who=who, action=action,
                         at=f"2026-12-02T{at}:00Z", note="내부 메모", **(dict(verdict=value) if action == "agree" else {}))

    with store.transaction(project) as state:
        state["secondCheckPercent"] = 100
        state["reviewResults"] = dict([
            check(1, "OK", "disagree", "둘째검사자", "01:05"),
            check(3, "NG", "agree", "재확인자", "02:14"),
            check(2, None, "agree", "잘못된계정", "03:00"),
            check(4, "NG", "agree", "잘못된계정", "04:00"),
            check(1, "OK", "agree", "다른검사자", "05:00", uuid.uuid4().hex),
        ])
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                      project["project_dir"], "inspection", {}, job_id=jid)
    book.transition(jid, ref.revision, "complete")
    record = type(book).record

    def completed(self, identifier):
        row = record(self, identifier)
        if identifier == jid:
            row["updated_ns"] = 1796169600 * 10**9  # inspection ended before the human checks
        return row

    monkeypatch.setattr(type(book), "record", completed)
    response = api.post(prefix + f"/inspections/{jid}/reports", headers={"X-Modu-Timezone": "UTC"})
    html, workbook, sheets = files(api, response)
    assert "두 사람 확인 이력" in workbook
    summary, details = html.split('<main class="detail"')
    for data in (summary, sheets):
        assert "2026-12-02 00:00 ~ 2026-12-02 02:14" in data
        assert "동의 1건 · 다른 의견 1건" in data and "대조 불가 2건" in data
        assert "현재 판정의 두 사람 확인" in data and "대상 1장 중 대기 0장" in data
        assert "첫검사자" in data and "둘째검사자" in data and "재확인자" in data
    for data in (html, sheets):
        assert "내부 메모" not in data and "잘못된계정" not in data and "다른검사자" not in data
    disposition = details.split("<h2>사진별 판정</h2>")[1].split("</table>")[0]
    assert "두 사람 확인" in disposition and "<td>동의</td>" in disposition
    assert "다른 의견" not in disposition
    assert ">두 사람 확인<" in sheets and ">동의<" in sheets
    checks = details.split("<h2>두 사람 확인 이력</h2>")[1].split("</table>")[0]
    assert checks.count("<tr>") == 3
    for rev, decision, who, action in [(1, "분류 · OK" if sorting else "합격", "둘째검사자", "다른 의견"),
                                       (3, "분류 · NG" if sorting else "불합격", "재확인자", "동의")]:
        assert f"<td>1</td><td>{rev}</td><td>{decision}</td><td>첫검사자</td><td>{who}</td><td>{action}</td>" in checks
    assert checks.count("<td>기록 없음</td>") == 2  # opinions stored before their condition was


@pytest.mark.parametrize("trial", [False, True])
def test_sorting_inspection_reports_count_categories_without_inventing_defect_verdicts(server, trial):
    api, project, prefix = context(server)
    run_id = uuid.uuid4().hex
    root = inspection.home(project) / run_id
    root.mkdir(parents=True)
    spec = dict(modelId=uuid.uuid4().hex, mode="sorting", trial=trial,
                policy=dict(reviewThreshold=.6, passCriterion=dict(rule="held")))
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(spec),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("create table decisions(pid integer,revision integer,event text,previous text,decision text,actor text,at text)")
        db.execute("create table decision_notes(pid integer,revision integer,reason text)")
        for pid, (result, decision) in enumerate([
            (dict(verdict=None, prediction="REVIEW"), None),
            (dict(verdict="REVIEW", prediction="원형"), "NG"),
            (dict(verdict="REVIEW", prediction="원형"), None),
            (dict(verdict="REVIEW", reason="unreadable"), "NG"),
            (None, None),
        ], 1):
            db.execute("insert into photos values(?,?,?,?,null,null)",
                       (pid, str(pid) + ".png", json.dumps(result) if result else None, decision))
            if decision:
                db.execute("insert into decisions values(?,1,'review',null,?,null,null)", (pid, decision))
        db.execute("insert into decision_notes values(4,1,'다시 촬영')")
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                      project["project_dir"], "inspection", {}, job_id=run_id)
    book.transition(run_id, ref.revision, "complete")
    html, _, sheets = files(api, api.post(prefix + f"/inspections/{run_id}/reports"))
    for document in (html, sheets):
        for word in ("확인 대기", "자동 분류 1장 · 사람 확정 1장", "자동 판정 재검 3장 / 처리 4장",
                     "75.0%", "분류 · REVIEW", "분류 · NG", "불합격 마감", "확신도 60% 미만이면 재검"):
            assert word in document
        for word in ("양품/불량 분류", "합격 후보 재검", "놓친 불량 정정", "과검출 정정", "자동 합격 상태"):
            assert word not in document
    assert "사진 번호별 검토 이력</h2>" in html
    assert 'k-label">미처리</p><p class="k-value">1장' in html
    assert 'k-label">종류 분류 완료</p><p class="k-value">2장' in html
    assert ("비운영 검사 · 현장 판정 아님" in sheets) is trial
    rows = list(csv.DictReader(io.StringIO(b"".join(inspection.csv_chunks(root)).decode("utf-8-sig"))))
    assert rows[0]["모델 분류"] == "REVIEW"
    assert rows[0]["자동 판정"] == rows[0]["현재 판정"] == "분류 · REVIEW"
    assert rows[1]["수정 판정"] == rows[1]["현재 판정"] == "분류 · NG"
    assert rows[1]["자동 판정"] == rows[2]["현재 판정"] == "재검"
    assert rows[3]["수정 판정"] == rows[3]["현재 판정"] == "불합격"


def sorted_photos(project, model_id, entries):
    """The photos of ``entries`` were the validation photos of this training, beside one photo that it learned from."""
    from backend.api.v2 import model_manifests
    from backend.tests.evaluation_record import with_compared_inputs
    with store.transaction(project) as state:
        for i, (pid, label, split) in enumerate([*((row["photoId"], row["truth"], "val") for row in entries), ("learned", "A", "train")]):
            data = png(dot=700 + i)
            photo = dict(file=f"{pid}.png", name=pid, label=label, split=split, width=64, height=64, added_at=1000. + i,
                         revision=1, sha256=hashlib.sha256(data).hexdigest())
            path = store.photo_path(project, photo)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            state["photos"][pid] = photo
        state["labels"] = ["A", "B"]
        state["jobs"][model_id]["manifestDigest"] = digest = model_manifests.freeze(project, state, {})
    with_compared_inputs(project, model_id)
    return digest


def relabelled(project, pid, label):
    with store.transaction(project) as state:
        state["photos"][pid].update(label=label, revision=2)


SORTED = [
    dict(photoId="1", name="1", truth="A", prediction="A", confidence=.6),
    dict(photoId="2", name="2", truth="A", prediction="B", confidence=.5999),
    dict(photoId="3", name="3", truth="B", prediction="A", confidence=.8),
    dict(photoId="4", name="4", truth="B", prediction="B", confidence=.75),
]


@pytest.mark.parametrize("complete,cutoff", [(True, .6), (False, .6), (True, .9)])
def test_sorting_report_separates_prediction_quality_from_review_workload(server, monkeypatch, complete, cutoff):
    from backend.api.v2 import model_manifests
    api, project, prefix = context(server)
    model_id = uuid.uuid4().hex
    entries = SORTED
    matrix = {"labels": ["A", "B"], "cells": [[1, 1], [1, 1]]}
    result = dict(split="val", total=4, correct=2, confusion=matrix, stale=True, mistakes=entries[1:3])
    with store.transaction(project) as state:
        store.add_job(state, model_id, "training", last_state="done", splitCounts={"train": 8, "val": 4})
    digest = sorted_photos(project, model_id, entries)
    relabelled(project, "learned", "B")   # No photo of the evaluation: its figures stand, beside the word about the change.
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    entry = dict(manifestDigest=digest, evaluation={"predictionRows": entries, "readUpright": True} if complete else {})
    monkeypatch.setattr(model_manifests, "model_state", lambda *_: {"jobs": {model_id: entry}, "photos": {}})
    monkeypatch.setattr(routes, "model_results", lambda *_: result)
    monkeypatch.setattr(inspection, "freeze_policy", lambda *_: {
        "mode": "sorting", "policy": {"reviewThreshold": cutoff}, "policyState": {"review_threshold": cutoff}
    })
    all_review = cutoff == .9
    summary = {"집계 구분": "검증", "평가 사진": "4", "맞게 분류": "2", "다르게 분류": "2",
               "재검 예상": "4" if all_review else "1" if complete else "",
               "자동 분류 예상": "0" if all_review else "3" if complete else "",
               "자동 분류 중 오류": "1" if complete and not all_review else "", "재검 기준": f"확신도 {cutoff:.0%} 미만이면 재검"}
    html, workbook, sheets = files(api, api.post(prefix + f"/models/{model_id}/reports"), expected_csv=[summary])
    assert "종류별 집계" in workbook and "사진별 결과" in workbook
    for document in (html, sheets):
        for word in ("맞게 분류", "다르게 분류", "재검 예상", "자동 분류 중 오류", "모델 선택", "바뀌었습니다"):
            assert word in document
        for word in ("놓친 불량", "자동 합격", "양품 이름표", "불량 종류별", "위치 수", "과검출"):
            assert word not in document
    assert 'k-label">학습 당시 이름표 · 다르게 분류</p><p class="k-value">2장' in html   # stale
    if all_review:
        assert 'k-label">학습 당시 이름표 · 재검 예상</p><p class="k-value">4장' in html
        assert "자동 분류 대상 없음" in html
    else:
        assert ('k-label">학습 당시 이름표 · 재검 예상</p><p class="k-value">1장' in html) is complete
    assert ('k-label">학습 당시 이름표 · 재검 예상</p><p class="k-value">미측정' in html) is not complete
    assert ("59.99%" in sheets) is complete


def test_sorting_report_of_an_earlier_evaluation_names_the_change_and_no_missed_defect(server, monkeypatch):
    from backend.api.v2 import model_manifests
    api, project, prefix = context(server)
    model_id = uuid.uuid4().hex
    result = dict(split="val", total=4, correct=2, stale=True, mistakes=SORTED[1:3],
                  confusion={"labels": ["A", "B"], "cells": [[1, 1], [1, 1]]})
    with store.transaction(project) as state:
        store.add_job(state, model_id, "training", last_state="done", splitCounts={"train": 1, "val": 4})
    digest = sorted_photos(project, model_id, SORTED)
    relabelled(project, "1", "B")
    entry = dict(manifestDigest=digest, evaluation={"predictionRows": SORTED, "readUpright": True})
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    monkeypatch.setattr(model_manifests, "model_state", lambda *_: {"jobs": {model_id: entry}, "photos": {}})
    monkeypatch.setattr(routes, "model_results", lambda *_: result)
    monkeypatch.setattr(inspection, "freeze_policy", lambda *_: {
        "mode": "sorting", "policy": {"reviewThreshold": .6}, "policyState": {"review_threshold": .6}})
    reason = "평가한 뒤 사진 1장의 이름표가 바뀌었습니다."

    html, workbook, sheets = files(api, api.post(prefix + f"/models/{model_id}/reports"), expected_csv=[{
        "평가 사진": "4", "다르게 분류": "다시 평가 필요", "재검 예상": "다시 평가 필요",
        "다시 평가 필요": reason + " 다시 평가할 시험 사진이 없으므로 다시 학습하십시오."}])

    for document in (html, sheets):
        for word in (reason, "정답과 같게 분류한 사진", "종류 분류"):
            assert word in document
        for word in ("놓친 불량", "자동 합격", "양품 이름표", "불량 종류별", "과검출"):
            assert word not in document
    assert "이전 평가 기록 · 현재 검사 성능 아님" in html and "이전 평가 기록 · 현재 검사 성능 아님" in workbook
    for name in ("다르게 분류", "재검 예상"):
        assert f'k-label">{name}</p><p class="k-value">다시 평가 필요' in html


@pytest.mark.parametrize("deleted", [False, True])
@pytest.mark.parametrize("split,total,selected,shared", [
    ("test", 20, False, True),    # enough photos that did not choose the model
    ("test", 19, False, False),   # fewer than 20 photos
    ("val", 40, False, False),    # the photos that chose the model
    ("test", 40, True, False),    # test photos that also chose the model
    (None, 40, False, False),     # nothing says which photos these were
])
def test_sorting_report_prints_a_share_only_for_enough_photos_that_did_not_choose_the_model(
        server, monkeypatch, deleted, split, total, selected, shared):
    from backend.api.v2 import model_manifests
    api, project, prefix = context(server)
    model_id = uuid.uuid4().hex
    result = dict(split=split, usedForSelection=selected, total=total, correct=total - 1, stale=True,
                  confusion={"labels": ["A", "B"], "cells": [[total - 2, 1], [0, 1]]})
    with store.transaction(project) as state:
        state["variant"] = "kinds"
        store.add_job(state, model_id, "training", last_state="done", splitCounts={"train": 8, "test": total},
                      **(dict(deletedAt="2026-12-02T00:00:00Z", resultSummary=result) if deleted else {}))
    if not deleted:
        monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
        monkeypatch.setattr(model_manifests, "model_state", lambda *_: {
            "jobs": {model_id: dict(manifestDigest="digest", evaluation={})}, "photos": {}})
        monkeypatch.setattr(routes, "model_results", lambda *_: result)
        monkeypatch.setattr(inspection, "freeze_policy", lambda *_: {
            "mode": "sorting", "policy": {"reviewThreshold": .6}, "policyState": {"review_threshold": .6}})
    response = api.post(prefix + f"/models/{model_id}/reports")
    row = {"집계 구분": {"test": "시험", "val": "검증"}.get(split, "기록 없음"), "평가 사진": str(total)}
    html, _, sheets = files(api, response, expected_csv=Contains(row))
    share = f"{(total - 1) / total:.1%}"
    for document in (html, sheets):
        assert ("일치율" in document) is shared and (share in document) is shared
        assert (f"{total}장 중 {total - 1}장 일치" in document) is not shared


class Contains(dict):
    """A CSV of one row that has at least these cells."""
    def __eq__(self, rows):
        return len(rows) == 1 and self.items() <= rows[0].items()


@pytest.mark.parametrize("decision,agreed,expected", [
    ("NG", False, "불합격으로 확정 · 두 사람 확인 대기"),
    ("NG", True, "처리 완료"),
])
def test_signed_report_does_not_call_a_reject_finished_while_its_second_person_is_awaited(
        server, decision, agreed, expected):
    api, project, prefix = context(server)
    jid, model = uuid.uuid4().hex, uuid.uuid4().hex
    root = inspection.home(project) / jid
    root.mkdir(parents=True)
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(
            modelId=model, createdAt="2026-12-02T00:00:00Z", policy={"normalLabel": "정상"})),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("create table decisions(pid integer,revision integer,event text,previous text,decision text,actor text,at text)")
        db.execute("insert into photos values(1,'가.png',?,?,'첫검사자','2026-12-02T01:00:00Z')",
                   (json.dumps(dict(verdict="REVIEW", prediction="정상")), decision))
        db.execute("insert into decisions values(1,1,'decision',null,?,'첫검사자','2026-12-02T01:00:00Z')", (decision,))
    key = f"second/inspection/{jid}-1/1"
    with store.transaction(project) as state:
        state["secondCheckPercent"] = 100
        state["reviewResults"] = {key: dict(
            kind="second", id=key, item=key, source="inspection", run=jid, photoId="1", decision=decision,
            firstReviewer="첫검사자", who="재확인자", action="agree", verdict=decision,   # J2: stored with the value agreed with
            at="2026-12-02T02:00:00Z")} if agreed else {}
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                      project["project_dir"], "inspection", {}, job_id=jid)
    book.transition(jid, ref.revision, "complete")
    html, _, sheets = files(api, api.post(prefix + f"/inspections/{jid}/reports"))
    rows = html.split("<h2>사진별 판정</h2>")[1].split("</table>")[0]
    assert "<td>불합격</td>" in rows and f"<td>{expected}</td>" in rows
    assert ("처리 완료" in rows) is agreed and expected in sheets


def test_model_report_retained_summary_and_disk_refusal(server, monkeypatch):
    api, project, prefix = context(server)
    model_id = uuid.uuid4().hex
    with store.transaction(project) as state:
        store.add_job(state, model_id, "training", created_by="학습자", reviewedBy=["검토자"],
                      deletedAt="2026-12-02T00:00:00Z", splitCounts={"train":8,"val":2,"test":4},
                      resultSummary={"split":"test","total":4,"confusion":{"labels":["정상","결함"],"cells":[[2,0],[1,1]]}})
    assert api.get(prefix + f"/models/{model_id}/results").json()["modelId"] == model_id
    endpoint = prefix + f"/models/{model_id}/reports"
    with monkeypatch.context() as disk:
        disk.setattr(lifecycle, "capacity", lambda _: (100, 1, 2))
        rejected = api.post(endpoint)
        assert rejected.status_code == 507 and rejected.json()["code"] == "disk_nearly_full"
    html, workbook, sheets = files(api, api.post(endpoint), expected_missed=1)
    assert "학습·모델 선택과 분리된 시험 사진" in html
    assert "학습자" in html and "검토자" in html
    assert "불량 종류별 집계" in workbook and "맞게 분류" in sheets
    # The type name is the screen's (a classification project without the good/defect variant is 종류 분류)
    assert " · 종류 분류 · " in html
    # Times are rendered as wall-clock values; the zone is named beside the two times of the first page and once behind
    # it, in its own row (this server runs in UTC).
    assert html.count("UTC") == 3 and "<td>시각 표시 시간대</td><td>UTC</td>" in html
    assert model_id not in html


def test_report_busy_and_orphaned_report_refuse_download(server, monkeypatch):
    from backend.api.v2 import reports

    api, project, prefix = context(server)
    model = uuid.uuid4().hex
    with store.transaction(project) as state:
        store.add_job(state, model, "training", deletedAt="2026-12-02T00:00:00Z", resultSummary={"total":0})
    monkeypatch.setattr(reports, "WORKERS", 0)
    assert api.post(prefix + f"/models/{model}/reports").json()["code"] == "report_busy"
    book = ledger()
    orphan = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                         project["project_dir"], "v2_report", dict(kind="model", targetId=model))
    url = prefix + "/report-jobs/" + orphan.id
    assert api.get(url).json()["state"] == "interrupted"
    assert api.get(url + "/html").json()["code"] == "report_not_ready"
    other = create(api, "other reports")
    assert api.get(f"/api/v2/projects/{other}/report-jobs/" + orphan.id).status_code == 404


@pytest.mark.parametrize(("task", "key", "column"), [
    ("detection", "boxes", "검출 박스 수"), ("segmentation", "regions", "분할 영역 수"),
])
def test_inspection_spatial_counts_are_recorded_not_inferred_from_verdict(server, task, key, column):
    api, project, prefix = context(server, task)
    jid = uuid.uuid4().hex
    root = inspection.home(project) / jid
    root.mkdir(parents=True)
    spec = dict(modelId=uuid.uuid4().hex, task=task, policy={"reviewThreshold": .6})
    pair = [{"confidence": .81}, {"confidence": .43}]
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(spec),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        db.execute("create table evidence(pid integer primary key,details text)")
        for pid, value in enumerate([
            {"verdict": "REVIEW", key: []},
            {"verdict": "NG", key: pair},
            {"verdict": "REVIEW", key: pair, "truncated": True, "reason": "box_limit"},
            {"verdict": "REVIEW"},
            {"verdict": "REVIEW", key: [], "processingError": "engine_error"},
            {"verdict": "REVIEW", key: pair, "fieldAssignment": {"stream": "audit"}, "confidence": .81},
            {"verdict": "NG", key: pair},
            None,
        ], 1):
            db.execute("insert into photos values(?,?,?,null,null,null)",
                       (pid, f"{pid}.png", json.dumps(value) if value else None))
        db.execute("insert into evidence values(7,?)", (json.dumps(dict(modelInputIssue=True, needsReview=True)),))
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                      project["project_dir"], "inspection", spec, job_id=jid)
    book.transition(jid, ref.revision, "complete")
    html, _, sheets = files(api, api.post(prefix + f"/inspections/{jid}/reports"))
    decisions = html.split("<h2>사진별 판정</h2>")[1].split("</table>")[0]
    assert column in decisions and column in sheets and "모델 분류" not in decisions
    rows = list(csv.DictReader(io.StringIO(api.get(prefix + f"/inspections/{jid}/results.csv").content.decode("utf-8-sig"))))
    assert len(rows) == 7  # CSV exports processed rows only. The printed report also shows the interruption.
    assert list(rows[0])[:5] == ["번호", "사진", "모델 분류", "확신도", "점수"]
    assert list(rows[0])[12:14] == [column, "당시 판정"]
    assert list(rows[0])[-1].startswith("검토 시각(")
    for i, count in enumerate(["0", "2", "일부 2개", "확인 불가", "확인 불가", "표본 확인", "확인 불가", "미처리"], 1):
        assert f">{i}.png</td><td>{count}</td>" in decisions
        if i <= len(rows):
            assert rows[i - 1][column] == count
    assert "일부 2개" in sheets and "확인 불가" in sheets and "표본 확인" in sheets
    assert rows[5]["확신도"] == ""


def test_blind_audit_hides_class_confidence_and_score_in_all_inspection_exports(server):
    api, project, prefix = context(server)
    jid = uuid.uuid4().hex
    root = inspection.home(project) / jid
    root.mkdir(parents=True)
    spec = dict(modelId=uuid.uuid4().hex, task="classification", policy={"normalLabel": "정상"})
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(spec),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        for i, stream in enumerate(("held", "audit"), 1):
            value = dict(verdict="REVIEW", prediction="대조용" if i == 1 else "숨긴결과", confidence=.81239,
                         fieldAssignment=dict(stream=stream), reason="audit_sample" if i == 2 else "pass_candidate_held")
            db.execute("insert into photos values(?,?,?,null,null,null)", (i, f"{i}.png", json.dumps(value)))
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=project["id"], actor_id="test", mode="local"),
                      project["project_dir"], "inspection", spec, job_id=jid)
    book.transition(jid, ref.revision, "complete")
    html, _, sheets = files(api, api.post(prefix + f"/inspections/{jid}/reports"))
    for document in (html, sheets):
        assert "숨긴결과" not in document and "대조용" in document and "표본 확인" in document
    rows = list(csv.DictReader(io.StringIO(api.get(prefix + f"/inspections/{jid}/results.csv").content.decode("utf-8-sig"))))
    assert rows[0]["모델 분류"] == "대조용" and rows[0]["확신도"] == "0.81239"
    assert rows[1]["모델 분류"] == "표본 확인" and rows[1]["확신도"] == ""
    assert rows[1]["자동 판정"] == "재검" and rows[1]["현재 판정"] == "재검"


def test_anomaly_receipt_recovers_recorded_edge_and_keeps_blind_scores_hidden(server):
    app, api = server
    pid = create(api, "이상 점수 대조", task="anomaly")
    from backend.tests.test_operating_model import _project
    project = _project(app, pid)
    run_id = uuid.uuid4().hex
    root = inspection.home(project) / run_id
    root.mkdir(parents=True)
    policy = dict(normalLabel="good", reviewThreshold=.42, defectThreshold=None, automaticPassSuspended=True)
    with inspection.connection(root) as db:
        db.execute("create table run(spec text)")
        db.execute("insert into run values(?)", (json.dumps(dict(modelId=uuid.uuid4().hex, policy=policy)),))
        db.execute("create table photos(id integer primary key,name text,result text,decision text,reviewer text,reviewedAt text)")
        for i, (score, stream) in enumerate(((.63, "held"), (.32159, "audit")), 1):
            data = dict(score=score, passThreshold=.42, failThreshold=.96, fieldAssignment=dict(stream=stream),
                        verdict="REVIEW", reason="audit_sample" if stream == "audit" else "miss_bound_exceeded")
            db.execute("insert into photos values(?,?,?,null,null,null)", (i, f"{i}.png", json.dumps(data)))
    book = ledger()
    ref = book.submit(dict(workspace_id="local", project_id=pid, actor_id="test", mode="local"),
                      project["project_dir"], "inspection", {}, job_id=run_id)
    book.transition(run_id, ref.revision, "complete")
    html, _, sheets = files(api, api.post(f"/api/v2/projects/{pid}/inspections/{run_id}/reports"))
    assert '<td style="white-space:nowrap">0.63</td>' in html
    for doc in (html, sheets):
        assert "합격 후보 0.42 미만" in doc and "불합격 후보 0.96 이상" in doc
        assert "이상 점수" in doc and "0.63" in doc and "good" not in doc
        assert "표본 확인" in doc and "0.32159" not in doc
        assert "확인 대기" in doc
    rows = list(csv.DictReader(io.StringIO(b"".join(inspection.csv_chunks(root)).decode("utf-8-sig"))))
    assert rows[0]["점수"] == "0.63" and rows[1]["점수"] == ""
    assert "0.32159" not in str(rows[1])


def test_anomaly_receipt_recovers_only_its_own_interval_threshold(tmp_path):
    from backend.api.v2.report_tables import InspectionPeriods, recover_anomaly_thresholds

    with inspection.connection(tmp_path) as db:
        inspection.watch_schema(db)
        db.execute("create table photos(id integer primary key, result text)")
        for i, cutoff in enumerate((.94, None), 1):
            earlier = dict(modelId=str(i), policy=dict(reviewThreshold=.3, defectThreshold=None))
            db.execute("insert into watch_models(last_photo,previous_spec) values(?,?)", (i, json.dumps(earlier)))
            db.execute("insert into photos values(?,?)", (i, json.dumps(dict(failThreshold=cutoff))))
        latest = dict(modelId="3", watch={"folder": "촬영"}, policy=dict(reviewThreshold=.6))
        periods = InspectionPeriods(db, latest, None)
        recover_anomaly_thresholds(db, periods)
        first, second, empty = periods.specs
        assert first["policy"]["defectThreshold"] == .94
        assert second["policy"]["defectThreshold"] is None
        assert "defectThreshold" not in empty["policy"]


def test_anomaly_report_no_reject_is_different_from_a_missing_legacy_threshold():
    from backend.api.v2.report_cover import thresholds

    assert "자동 불합격 기준 없음" in thresholds(dict(reviewThreshold=.8, defectThreshold=None), "anomaly")
    assert "불합격 기준 기록 없음" in thresholds(dict(reviewThreshold=.8), "anomaly")


def test_legacy_anomaly_report_preserves_missing_operating_verdict():
    from backend.api.v2.report_tables import rows_for_model

    result = {"photos": [{"split": "test", "label": "defect", "name": "part.png", "score": 0.7}]}
    rows, known = rows_for_model({"task": "anomaly"}, "legacy", result, {}, {}, {})
    assert rows[0]["score"] == 0.7 and rows[0]["truth"] == "defect"
    assert rows[0]["verdict"] is None and not known


@pytest.mark.parametrize("task", ["text_reading", "image_enhancement"])
def test_native_model_reports_export_computed_measures(server, installed_optional_task_engines, monkeypatch, task):
    from backend.tests.test_operating_model import _project

    app, api = server
    pid = create(api, task=task)
    project = _project(app, pid)
    mid = "job_reports"
    (Path(project["models_dir"]) / mid).mkdir(parents=True)
    if task == "text_reading":
        flags = {"ocr": True}
        sample = dict(crops=5, characters=20, edits=1, exact=4, characterAccuracy=.95, wholeStringAccuracy=.8)
        result = dict(metrics={"after": {"all": sample}})
        expected = [{"집계 구분": "학습 후 전체", "문자 영역": "5", "정답 문자": "20", "문자 편집 거리": "1",
                     "완전히 일치한 문자열": "4",
                     "문자 정확도": "0.95", "문자열 정확도": "0.8"}]
    else:
        flags = {"enhancementFit": True}
        before = dict(psnrDb=20, ssim=.8, laplacianVariance=35)
        after = dict(psnrDb=24, ssim=.9, laplacianVariance=42)
        result = dict(restorationMetrics={"test": dict(total=8, before=before, after=after)},
                      trainingOptions=dict(degradation={"light": .65}))
        expected = [
            {"집계 구분": "시험", "사진": "8", "복원 단계": phase, "PSNR (dB)": str(metrics["psnrDb"]),
             "SSIM": str(metrics["ssim"]), "선명도": str(metrics["laplacianVariance"])}
            for phase, metrics in (("복원 전", before), ("복원 후", after))
        ]
    with store.transaction(project) as state:
        store.add_job(state, mid, "training", last_state="done", displayName="현장 평가 모형",
                      frozenResults=dict(result, task=task), **flags)
    monkeypatch.setattr(routes, "_model", lambda *args, **kwargs: {})
    html, workbook, sheets = files(api, api.post(f"/api/v2/projects/{pid}/models/{mid}/reports"),
                                   expected_csv=expected)
    assert "현장 평가 모형" in html and "현장 평가 모형" in sheets
    assert "모델 평가 집계" in workbook
    assert "놓친 불량" not in html and "놓친 불량" not in sheets
    if task == "image_enhancement":
        assert html.count("합성 열화") >= 2 and sheets.count("합성 열화") >= 2
        for view in (html, sheets):
            assert "시험 사진 쌍" in view and "0.9000" in view and "90.0" not in view
            assert "운영 모델" not in view and "자동 합격" not in view


@pytest.mark.parametrize("stored", [None, [], ["test", "test"], ["val", "test", "val"]])
def test_restoration_csv_from_stored_pairs(tmp_path, stored):
    from backend.api.v2 import enhancement, report_files, report_tables

    model = "복원 모형"
    directory = tmp_path / model
    from backend.tests.model_fixture import write_model
    write_model(directory, "image_enhancement")
    rows = []
    for i, split in enumerate(stored or []):
        rows.append(dict(split=split, before=dict(psnrDb=i, ssim=i/10, laplacianVariance=i*3),
                         after=dict(psnrDb=i+1, ssim=(i+1)/10, laplacianVariance=(i+1)*3)))
    if stored is not None:
        (directory / "evaluations.json").write_text(json.dumps(rows))
    result = enhancement.results({"models_dir": str(tmp_path)}, model)
    path = tmp_path / (model + ".csv")
    report_files.write_evaluation_csv(path, [report_tables.restoration_summary(result)])
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        headers, *actual = csv.reader(stream)
    assert headers == ["집계 구분", "사진", "복원 단계", "PSNR (dB)", "SSIM", "선명도"]
    expected = []
    for split, label in [("val", "검증"), ("test", "시험")]:
        indices = [i for i, row in enumerate(rows) if row["split"] == split]
        if indices:
            for shift, stage in enumerate(["복원 전", "복원 후"]):
                mean = sum(indices)/len(indices) + shift
                expected.append([label, str(len(indices)), stage, mean, mean/10, mean*3])
    if not expected:
        assert actual == [["미측정", "", "", "", "", ""]]
    else:
        assert len(actual) == len(expected)
        for row, reference in zip(actual, expected):
            assert row[:3] == reference[:3]
            assert list(map(float, row[3:])) == pytest.approx(reference[3:])


@pytest.mark.parametrize("metrics", [None, "legacy", "paired"])
def test_reading_csv_preserves_measured_zero_and_absent_fields(tmp_path, metrics):
    from backend.api.v2 import report_files, report_tables

    saved = {}
    expected = [["미측정", "", "", "", "", "", ""]]
    if metrics:
        # Two reference strings, three characters each. One substitution before tuning.
        truth = ["가나다", "라마바"]
        saved = {"before": {"all": dict(crops=2, characters=6, edits=1, exact=1)}}
        expected = [["학습 전 전체", "2", "6", "1", "1", "", ""]]
        if metrics == "paired":
            for key, predictions, label in [("before", ["가나무", "라마바"], "학습 전 전체"),
                                            ("after", truth, "학습 후 전체")]:
                count = sum(len(s) for s in truth)
                errors = sum(a != b for a, b in zip("".join(truth), "".join(predictions)))
                exact = sum(a == b for a, b in zip(truth, predictions))
                saved[key] = {"all": dict(crops=2, characters=count, edits=errors, exact=exact,
                                          characterAccuracy=1-errors/count, wholeStringAccuracy=exact/2)}
            expected = [["학습 전 전체", "2", "6", "1", "1", str(5/6), "0.5"],
                        ["학습 후 전체", "2", "6", "0", "2", "1.0", "1.0"]]
    path = tmp_path / "문자 읽기.csv"
    report_files.write_evaluation_csv(path, [report_tables.reading_summary({"metrics": saved})])
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        header, *rows = csv.reader(stream)
    assert header == ["집계 구분", "문자 영역", "정답 문자", "문자 편집 거리",
                      "완전히 일치한 문자열", "문자 정확도", "문자열 정확도"]
    assert rows == expected
