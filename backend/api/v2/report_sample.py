"""Sample reports built from synthetic numbers with the real report templates.

The web's fake adapter serves these documents so screens, browser tests and manual figures show the
same first page the server produces. Regenerate after changing the templates:

    python -m backend.api.v2.report_sample web/src/api/fake/sampleReport.ts
"""
from pathlib import Path
import sys
import tempfile

from . import report_cover as rc
from .report_files import write_html
from .report_tables import Table, Tables

PROJECT = "연습 프로젝트 · 부품 외관"
MODEL = "빠른 분류 · 2026-12-10 09:30 · 번호 d9a32e"
GENERATED = "2026-12-12 14:05"


def model_tables():
    goods = ["REVIEW"] * 58 + ["NG"] * 2
    defects = ["REVIEW"] * 3 + ["NG"] * 33
    criterion = dict(rule="stored_evaluation", minimumDefects=30, facts=dict(split="test", defects=36, missed=0))
    evidence = dict(status="held", reason="miss_bound_exceeded", independentDefects=41, independentMisses=0,
                    additionalZeroMissDefectsNeeded=56, missRateTarget=.05, missRateUpper95=.0705)
    first = rc.Chart(rc.MODEL_CHART, "사진 수 (장)", "장",
                     [rc.verdict_bar("양품 사진", goods, False), rc.verdict_bar("불량 사진", defects, True)],
                     legend=rc.legend(("합격", "pass"), ("재검", "review"), ("불합격", "fail"),
                                      ("놓친 불량 (합격)", "miss")),
                     note="불량 사진 막대의 진한 빨강이 합격으로 빠져나간 불량입니다.")
    cover = rc.Cover(
        title="모델 결과 보고서", document="RPT-0A1B2C3D4E", generated=GENERATED,
        kpis=[rc.Kpi("놓친 불량", "0장", "불량 사진 36장 중 · 자동 합격 보류 전 판정", "pass"),
              rc.Kpi("재검률", rc.percent(61, 96), rc.model_review_detail(61, 96), "review"),
              rc.Kpi("과검출", "2장", "양품을 불합격으로 판정한 사진", "muted"),
              rc.Kpi("평가 사진", "96장", "학습·모델 선택과 분리된 시험 사진", "muted")],
        facts=[["대상", f"{PROJECT} · 양품/불량 분류 · {MODEL}"],
               ["기간", f"모델 생성 2026-12-10 09:30 ~ 보고서 생성 {GENERATED}"],
               ["운영 모델", "이 모델이 현재 운영 모델입니다. 지정 품질 담당 (quality), 2026-12-10 10:12, 사유: 시험 사진에서 놓친 불량 없음."],
               ["판정 기준", rc.thresholds(dict(reviewThreshold=.42, defectThreshold=.42), "classification")],
               ["집계 근거", "학습·모델 선택과 분리된 시험 사진 96장 (학습 384 · 검증 96 · 시험 96장)"]],
        basis_status=rc.status_text("held"),
        basis=[["적용 규칙", rc.RULE_LABELS["stored_evaluation"]], ["저장 평가", rc.stored_line(criterion)],
               ["현장 확인", "확인한 불량 부품 41개 중 놓친 불량 0개 · 불량을 놓치는 비율 목표 5% · 놓칠 수 있는 비율의 상한(95% 신뢰) 7.1%"],
               ["보류 사유", rc.HELD_REASONS["miss_bound_exceeded"]]],
        charts=[first, rc.evidence_chart(criterion, evidence)], tone="review")
    info = Table("보고서 정보", ("항목", "내용"), [["프로젝트", PROJECT], ["모델", MODEL], ["보고서 생성 시각", GENERATED],
                                                ["재검 집계 범위", rc.MODEL_SCOPE]])
    counts = Table("불량 종류별 집계", ("종류", "항목", "값"), [["불량", "정답 사진", 36], ["불량", "맞게 분류", 36]])
    photos = Table("사진별 결과", ("사진", "정답", "모델 분류", "기준값 판정", rc.MODEL_DECISION, "찾지 못한 위치 수", "잘못 찾은 위치 수"),
                   [[f"part-{i:03d}.png", "불량", "불량", "불합격", "불합격", None, None] for i in range(1, 6)])
    tables = Tables([info, counts, photos])
    tables.cover = cover
    return tables


def inspection_tables():
    photos = ([dict(automatic="OK", final="OK", override=None)] * 140
              + [dict(automatic="REVIEW", final="OK", override="OK")] * 22
              + [dict(automatic="REVIEW", final="NG", override="NG")] * 9
              + [dict(automatic="REVIEW", final="REVIEW", override=None)] * 4
              + [dict(automatic="NG", final="NG", override="NG")] * 12
              + [dict(automatic="NG", final="OK", override="OK")] * 2
              + [dict(automatic="OK", final="NG", override="NG")] * 1)
    auto = [p["automatic"] for p in photos]
    final = [p["final"] for p in photos]
    cover = rc.Cover(
        title="현장 검사 보고서", document="RPT-5F6A7B8C9D", generated=GENERATED,
        kpis=[rc.Kpi("놓친 불량 정정", "1장", "자동 합격을 사람이 불합격으로 고친 사진", "fail"),
              rc.Kpi("재검률", rc.percent(35, 190), "자동 판정 재검 35장 / 처리 190장 · 확인 대기 4장", "review"),
              rc.Kpi("모델 판단과 다르게 합격", "2장", "모델이 불합격으로 본 사진을 사람이 합격으로 판정", "muted"),
              rc.Kpi("확인 없이 자동 합격", "140장", "사람이 보지 않은 사진의 불량 여부는 알 수 없습니다", "muted")],
        facts=[["대상", f"{PROJECT} · 양품/불량 분류 · 폴더 검사 · 2026-12-11 08:00 · 사진 190장"],
               ["기간", "2026-12-11 08:00 ~ 2026-12-11 17:42"],
               ["운영 모델", f"{MODEL} — 검사를 접수할 때의 운영 모델입니다."],
               ["합격 보류", "모델 판단대로였다면 놓쳤을 불량 3장"],
               ["모델 판단과 다르게 합격", "사진 번호 3, 4"],
               ["판정 기준", rc.thresholds(dict(reviewThreshold=.42, defectThreshold=.42), "classification")
                            + " (검사 접수 때 저장한 값)"],
               ["검토자", "검사 작업자 1 (inspector1), 검사 작업자 2 (inspector2)"]],
        basis_status=rc.status_text("open"),
        basis=[["적용 시점", "접수 시점의 기준입니다. 자동 합격과 표본 확인에는 각 사진을 판정할 당시의 설정을 적용합니다."],
               ["적용 규칙", rc.RULE_LABELS["stored_evaluation"]],
               ["저장 평가", rc.stored_line(dict(minimumDefects=30, facts=dict(split="test", defects=36, missed=0)))],
               ["현장 확인", "불량을 놓치는 비율 목표 충족"], ["불량을 놓치는 비율 목표", "5%"]],
        charts=[rc.Chart("자동 판정과 현재 판정의 구성", "사진 수 (장)", "장",
                         [rc.Bar(name, [(label, sum(v == key for v in values), tone)
                                        for key, label, tone in rc.VERDICT_SEGMENTS[:3]], text=f"{len(values)}장")
                          for name, values in (("자동 판정", auto), ("현재 판정", final))],
                         legend=rc.legend(("합격", "pass"), ("재검", "review"), ("불합격", "fail"))),
                rc.Chart("사람 확인 결과", "사진 수 (장)", "장",
                         [rc.Bar("확인 후 유지", [("자동 판정 유지", 12, "accent")]),
                          rc.Bar("놓친 불량 정정", [("자동 합격 → 불합격", 1, "miss")]),
                          rc.Bar("불합격 → 합격", [("자동 불합격 → 합격", 2, "muted")]),
                          rc.Bar("재검 → 합격", [("재검 → 합격", 22, "pass")]),
                          rc.Bar("재검 → 불합격", [("재검 → 불합격", 9, "fail")]),
                          rc.Bar("확인 대기", [("확인 대기", 4, "review")]),
                          rc.Bar("확인 없이 합격", [("확인 없이 자동 합격", 140, "none")])],
                         legend=rc.legend(("확인 후 유지", "accent"), ("놓친 불량 정정", "miss"),
                                          ("불합격 → 합격", "muted"), ("재검 → 합격", "pass"),
                                          ("재검 → 불합격", "fail"), ("확인 대기", "review"), ("확인 없이 합격", "none")),
                         note="자동 판정과 사람이 확정한 판정을 비교합니다. 전체 사진에 독립 정답은 없습니다.")],
        notes=["현장 검사에는 독립 정답이 없습니다. 놓친 불량 정정은 사람이 본 사진에서만 셀 수 있습니다.",
               "사람 확인 없이 자동 합격한 140장은 표본 확인 외에는 다시 보지 않았습니다."],
        tone="pass")
    info = Table("보고서 정보", ("항목", "내용"), [["프로젝트", PROJECT], ["검사 사진", 190], ["놓친 불량 정정", 1]])
    decisions = Table("사진별 판정", ("번호", "사진", "자동 판정", "현재 판정"),
                      [[1, "line-0001.png", "합격", "불합격"], [2, "line-0002.png", "재검", "합격"],
                       [3, "line-0003.png", "불합격", "합격"], [4, "line-0004.png", "불합격", "합격"]])
    tables = Tables([info, decisions])
    tables.cover = cover
    return tables


def document(title, tables):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "report.html"
        write_html(path, title, tables)
        return path.read_text(encoding="utf-8")


def typescript():
    parts = []
    for name, title, tables in (("SAMPLE_MODEL_REPORT_HTML", "모델 결과 보고서", model_tables()),
                                ("SAMPLE_INSPECTION_REPORT_HTML", "현장 검사 보고서", inspection_tables())):
        text = document(title, tables)
        if "`" in text or "${" in text or "\\" in text:
            raise ValueError("The sample report cannot be embedded in a template literal.")
        parts.append(f"export const {name} = String.raw`{text}`;\n")
    return ("// 생성 파일입니다. 직접 고치지 말고 다음으로 다시 만드십시오:\n"
            "//   python -m backend.api.v2.report_sample web/src/api/fake/sampleReport.ts\n"
            "// 서버의 보고서 서식에 합성 숫자를 넣은 견본입니다 (backend/api/v2/report_sample.py).\n"
            + "\n".join(parts))


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(typescript(), encoding="utf-8")
