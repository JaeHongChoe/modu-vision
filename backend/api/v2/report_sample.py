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
    work = dict(review=61, own=8, held=53)
    sent = rc.sent_name(work)
    first = rc.Chart(rc.MODEL_CHART, "사진 수 (장)", "장",
                     [rc.verdict_bar("양품 사진", goods, False, sent=sent), rc.verdict_bar("불량 사진", defects, True, sent=sent)],
                     legend=rc.legend(("합격", "pass"), (sent, "review"), ("불합격", "fail"),
                                      ("놓친 불량 (합격)", "miss")),
                     note="불량 사진 막대의 진한 빨강이 합격으로 빠져나간 불량입니다.")
    cover = rc.Cover(
        title="모델 결과 보고서", document="RPT-0A1B2C3D4E", generated=GENERATED,
        kpis=[rc.Kpi("놓친 불량", "0장", "불량 사진 36장 중 · 자동 합격 보류 전 판정", "pass"),
              rc.model_review_kpi(work, 96),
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
                                                ["집계 범위", rc.MODEL_SCOPE]])
    counts = Table("불량 종류별 집계", ("종류", "항목", "값"), [["불량", "정답 사진", 36], ["불량", "맞게 분류", 36]])
    photos = Table("사진별 결과", ("사진", "정답", "모델 분류", "기준값 판정", rc.MODEL_DECISION, "찾지 못한 위치 수", "잘못 찾은 위치 수"),
                   [[f"part-{i:03d}.png", "불량", "불량", "불합격", "불합격", None, None] for i in range(1, 6)])
    tables = Tables([info, counts, photos])
    tables.cover = cover
    return tables


def inspection_photos():
    """What this release records: the model rejects or asks, and every pass is a person's (synthetic)."""
    def photos(number, first, final, *, person=True, model=None):
        return [dict(automatic=model or first, first=first, final=final, override=final if person else None,
                     processed=True, heldMiss=model == "OK" and final == "NG", calledGood=model == "OK" and final == "NG")
                for _ in range(number)]

    rows = (photos(1, "REVIEW", "NG", model="OK") + photos(1, "REVIEW", "OK", model="OK") + photos(2, "NG", "OK")
            + photos(137, "REVIEW", "OK", model="OK") + photos(2, "REVIEW", "NG", model="OK")
            + photos(22, "REVIEW", "OK") + photos(9, "REVIEW", "NG") + photos(4, "REVIEW", "REVIEW", person=False)
            + photos(12, "NG", "NG"))
    return [dict(row, id=number) for number, row in enumerate(rows, 1)]


def inspection_tables():
    photos = inspection_photos()
    policy = dict(reviewThreshold=.42, defectThreshold=.42, missRateTarget=.05, automaticPassSuspended=True, verified=False,
                  fieldReason="miss_bound_exceeded",
                  passCriterion=dict(rule="stored_evaluation", minimumDefects=30, facts=dict(split="test", defects=36, missed=0)))
    cover = rc.inspection_cover(
        project=dict(name=PROJECT, task="classification"), entry=None, photos=photos, current={}, person=str,
        spec=dict(modelId="d9a32e", modelDisplayName=MODEL.rsplit(" · ", 1)[0], displayName="폴더 검사 · 2026-12-11 08:00",
                  policy=policy),
        reviewers=["검사 작업자 1 (inspector1)", "검사 작업자 2 (inspector2)"], started="2026-12-11 08:00",
        ended="2026-12-11 17:42", generated=GENERATED, document="RPT-5F6A7B8C9D", zone=None, title="현장 검사 보고서")
    cover.facts[0] = ["대상", f"{PROJECT} · 양품/불량 분류 · 폴더 검사 · 2026-12-11 08:00 · 사진 {len(photos)}장"]
    # The zone in a report is that of the server that makes it; the sample is the same on every machine.
    cover.facts[1] = ["기간", "2026-12-11 08:00 ~ 2026-12-11 17:42 (Asia/Seoul)"]
    words = dict(OK="합격", REVIEW="재검", NG="불합격")
    info = Table("보고서 정보", ("항목", "내용"), [["프로젝트", PROJECT], ["검사 사진", len(photos)],
                                                ["확인 대기", sum(row["final"] == "REVIEW" for row in photos)]])
    decisions = Table("사진별 판정", ("번호", "사진", "자동 판정", "현재 판정"),
                      [[row["id"], f"part-{row['id']:04d}.png", words[row["first"]], words[row["final"]]] for row in photos[:4]])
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
