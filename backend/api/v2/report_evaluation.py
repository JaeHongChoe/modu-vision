"""The signed document of a stored evaluation sheet (evaluation_sheets.py). Every figure comes from the stored
sheet, never from the records as they are today."""
from __future__ import annotations

import math
from decimal import Decimal

from . import pass_stops
from .report_cover import Bar, Chart, Cover, Kpi, percent
from .report_first_page import in_zone
from .report_tables import Table, Tables, document_number, report_person
from .display_names import display_zone, local_timestamp, shown_zone, zone_label

TITLE = "품목 평가표"
CONCLUSION = {"hold": "확대 보류", "expandable": "확대 가능"}
FIXED_BY = {"designation": "운영 모델 지정", "threshold": "판정 기준 변경", "normal_label": "양품 이름표 변경",
            "region": "검사 영역 변경", "enhancement": "전처리 변경", "criterion_change": "다른 기준으로 한 마지막 검사",
            "unknown": "지정 시각 기록 없음"}
OUTDATED = {"rules": "이전 집계 방법으로 작성", "restore": "복원 전 작성"}
OUTDATED_NOTE = {
    "rules": "이전 집계 방법으로 만든 평가표입니다. 지금의 결론이 아닙니다. 새 평가표를 만드십시오.",
    "restore": "백업에서 복원하기 전에 만든 평가표입니다. 지금의 결론이 아닙니다. 복원한 상태를 확인하고 새 평가표를 만드십시오."}
GROUPS = (
    ("defect", "불량으로 확인", "놓친 불량의 분모입니다."),
    ("good", "양품으로 확인", ""),
    ("unconfirmed", "사람 확인 전", "양품도 불량도 아닙니다. 남아 있으면 확대를 보류합니다."),
    ("conflicting", "판정이 엇갈림", "같은 사진에 합격과 불합격이 함께 있습니다."),
    ("undetermined", "합격 후보 여부 미확인", "모델이 합격 후보로 보았는지 기록에서 확인할 수 없습니다."),
    ("unjudged", "모델이 판정하지 못함", "시간 초과나 읽지 못한 사진입니다. 불량을 찾아낸 근거로 세지 않습니다."),
    ("training", "제외 · 학습·검증·기준 설정에 쓴 사진", "새 사진이 아닙니다."),
    ("before_fixed", "제외 · 기준 고정 전에 검사한 사진·부품", "새 사진이 아닙니다."),
    ("linked", "제외 · 위 부품을 찍은 다른 사진", "새 부품이 아닙니다."),
    ("missed_part", "제외 · 놓친 부품을 찍은 다른 사진", "같은 부품의 다른 사진을 놓쳤으므로 찾아낸 불량으로 세지 않습니다."),
    ("opposed", "제외 · 이견을 정리한 사진", "담당자가 판정을 정리했지만 다른 의견이 남아 있습니다. 찾아낸 불량이나 확정한 양품으로 세지 않습니다."),
    ("repeated", "제외 · 이전 판정을 이어받은 사진", "이 검사에서 사람이 새로 확인하지 않았습니다."),
    ("ineligible", "제외 · 검사 때 근거에서 빠진 사진", "입력, 운영 모델, 사진이 어느 부품인지 가운데 하나를 확인할 수 없던 사진입니다."),
    ("unidentified", "사진 대조 불가", "사진 기록이 없어 새 사진인지 확인할 수 없습니다."),
)
MODEL = {"pass": "합격 후보", "reject": "불합격 후보", "review": "재검", "none": "판정하지 못함"}


def upper_percent(value):
    """An upper bound is rounded up, so the document never states less risk than was computed."""
    return "계산 불가" if value is None else f"{math.ceil(value * 1000 - 1e-9) / 10:.1f}%"


def target_percent(value):
    """The target with the digits it was entered with. Rounding could state a looser one."""
    return f"{value * 100:.10g}%"


def half_up(value, digits=0):
    """Rounded as people round, a half always up, by the arithmetic of the page (``halfUp`` in messages.evaluation.ts):
    ``round`` sends 62.5 to 62."""
    scale = 10 ** digits
    whole = math.floor(value * scale + 0.5)
    return whole / scale if digits else whole


def duration(seconds):
    if seconds is None:
        return "미측정"
    short = half_up(seconds, 1)
    if short < 60:
        return f"{short:g}초"
    whole = half_up(seconds)
    hours, minutes, rest = whole // 3600, whole % 3600 // 60, whole % 60
    if hours:
        return f"{hours:,}시간 {minutes}분"
    return f"{minutes}분 {rest}초"


def hours_text(value):
    return "미측정" if value is None else f"{half_up(value, 1):,.1f}".removesuffix(".0") + "시간"


def waiting_text(sheet):
    """Different photos and records of the ledger are two counts: one photo may have been inspected twice."""
    rejected = f"자동 불합격 {sheet.waitingRejected:,}장 포함 · " if getattr(sheet, "waitingRejected", None) else ""
    return (f"{rejected}서로 다른 사진 {sheet.photos.total:,}장 중 · 검사 기록 {sheet.selection.records:,}건 중 "
            f"확인 대기 {sheet.load.waiting:,}건")


def deleted_text(photos):
    """What is said beside ‘양품으로 확인’ when some of it can be opened in no inspection any more."""
    if not photos.goodInDeletedRuns:
        return ""
    return (f"양품으로 확인 {photos.good:,}장 가운데 {photos.goodInDeletedRuns:,}장은 삭제한 검사에만 기록이 있어 "
            "검사 화면에서 다시 열 수 없습니다.")


def hold_text(hold, sheet):
    n = f"{hold.count:,}" if hold.count is not None else ""
    capacity = sheet.load.capacity
    return {
        "missed_defects": f"불량 부품 {sheet.misses.defectiveParts:,}개 중 {n}개를 모델이 합격 후보로 보았습니다.",
        "missed_elsewhere": f"위 집계 밖의 기록에서도 모델이 합격 후보로 본 불량 사진 {n}장을 확인했습니다.",
        "unresolved_risk": f"불합격 의견이 있었지만 확정되지 않은 합격 후보 사진이 {n}장 있습니다.",
        "restore_unconfirmed": "백업에서 복원한 상태를 프로젝트 담당자가 아직 확인하지 않았습니다.",
        "unreadable_records": f"내용을 읽을 수 없는 판정 기록이 {n}건 있습니다. 놓친 불량이 들어 있을 수 있습니다.",
        "unopened_inspections": (f"기준 고정 전에 검사한 사진 {n}장의 검사 파일을 열 수 없습니다. 뒤에 검사한 사진이 같은 사진인지 확인할 수 "
                                 "없어 새 근거로 세지 않습니다."),
        "comparing": f"보관한 사진 {n}장을 아직 대조하지 못했습니다.",
        "uncompared_defects": (f"사진을 대조할 수 없는 불량 부품을 빼면 근거가 부족합니다. 불량 부품 {n}개를 더 확인하고 "
                               "하나도 놓치지 않아야 합니다."),
        "no_photos": "모델과 기준을 고정한 뒤 검사한 사진이 없습니다.",
        "inputs_unverified": "학습과 기준 설정에 쓰지 않은 새 사진인지 저장 기록으로 확인할 수 없습니다.",
        "unconfirmed": f"사람 확인이 끝나지 않은 사진이 {n}장 있습니다.",
        "conflicting": f"같은 사진의 판정이 엇갈린 사진이 {n}장 있습니다.",
        "undetermined": f"합격 후보 여부를 확인할 수 없는 사진이 {n}장 있습니다.",
        "insufficient_defects": f"근거가 부족합니다. 불량 부품 {n}개를 더 확인하고 하나도 놓치지 않아야 합니다.",
        "safety_stop": "이 모델의 자동 합격을 멈춘 사유가 남아 있습니다.",
        "limit_unset": "교대당 재검 한도를 정하지 않았습니다.",
        "load_unobserved": f"검사 기록이 한 교대({capacity.shiftHours}시간)보다 짧아 교대당 재검 장수를 확인할 수 없습니다.",
        "load_over_limit": f"한 교대의 처음 재검이 최대 {n}장으로 한도 {capacity.reviewsPerShift or 0:,}장을 넘었습니다.",
    }[hold.code]


def rule_text(sheet):
    e = sheet.evidence
    return (f"확인한 불량 부품 수로 놓칠 수 있는 비율의 상한(95% 신뢰)을 계산해 목표 {target_percent(e.target)} 이하일 때만 근거가 "
            f"충분하다고 봅니다. 하나도 놓치지 않아도 불량 부품 {e.requiredParts:,}개가 필요합니다.")


def parts_text(sheet):
    """The defective parts with and without the photos that carry no part number."""
    m = sheet.misses
    return (f"부품 번호로 확인한 불량 부품 {m.numberedParts:,}개 · 번호가 없는 불량 사진 {m.unnumberedPhotos:,}장까지 "
            f"한 개씩 세면 {m.allParts:,}개")


def miss_units_text(sheet):
    """Misses are counted per photo and per record, caught defects per part. Every number says which."""
    m = sheet.misses
    records = "판정 기록 수는 기록 없음" if m.missedRecords is None else f"판정 기록 {m.missedRecords:,}건"
    return (f"놓친 불량 사진 {m.missedPhotos + m.elsewhere:,}장({records}) · 찾아낸 불량 부품 "
            f"{m.defectiveParts - m.missedParts:,}개. 놓친 불량은 부품 번호가 같아도 합치지 않습니다.")


def counted(value, unit="장"):
    return "기록 없음" if value is None else f"{value:,}{unit}"


def statement_text(sheet, person, stamp):
    """The project's statement as it stood when the sheet was made, whether or not a photo depended on it."""
    said, photos = sheet.statement, sheet.misses.unnumberedPhotos
    if said is None:
        return f"확인 없음. 번호가 없는 불량 사진 {photos:,}장은 근거로 세지 않음" if photos else "확인 없음 (해당 사진 없음)"
    return f"부품 하나에 한 장씩 찍은 사진임을 확인함 · {person(said.by)} · {stamp(said.at)}"


def pixels_text(sheet):
    n = sheet.newness
    return (f"사진 {n.compared:,}장을 학습·검증·기준 설정 사진 {n.knownPhotos:,}장 중 화소 값이 있는 {n.knownWithPixels:,}장과 대조 · "
            f"대조하지 못한 사진 {n.notCompared:,}장 · 다시 저장한 사진 {n.copies:,}장 제외")


def earlier_text(sheet):
    n = sheet.newness
    if n.earlierPhotos is None:
        return "기록 없음"
    return f"기준 고정 전에 검사한 사진 {n.earlierPhotos:,}장 중 화소 값이 있는 {n.earlierWithPixels:,}장과 대조"


def evidence_text(sheet):
    """How many of the defective parts carry the upper bound."""
    m, e = sheet.misses, sheet.evidence
    if e.parts is None or e.parts == m.defectiveParts:
        return f"불량 부품 {m.defectiveParts:,}개"
    return f"불량 부품 {m.defectiveParts:,}개 중 사진을 대조한 {e.parts:,}개"


def gap_text(restore, stamp):
    """One restore the selection reaches back over."""
    if not restore.restoredAt:
        return "백업에서 복원한 기록을 읽을 수 없습니다. 백업 시각부터 복원 시각까지의 판정은 이 자료에 없습니다."
    times = f"백업 {stamp(restore.backupAt) if restore.backupAt else '시각 기록 없음'}, 복원 {stamp(restore.restoredAt)}"
    return f"백업 시각부터 복원 시각까지의 판정은 이 자료에 없습니다({times})."


def restore_text(restore, person, stamp):
    if restore.confirmedAt:
        return f"담당자 확인 · {person(restore.confirmedBy)} · {stamp(restore.confirmedAt)}"
    return "담당자 확인 없음"


def limits(sheet, stamp=str):
    """What the sheet cannot establish, in the order a reader should weigh it. The screen says the same."""
    m, n = sheet.misses, sheet.newness
    if not m.unnumberedPhotos:
        unnumbered = "불량 부품은 부품 번호나 묶음 이름으로 셌습니다. 번호를 잘못 붙였으면 부품 수도 틀립니다."
    elif m.unnumberedCounted:
        unnumbered = (f"부품 번호가 없는 불량 사진 {m.unnumberedPhotos:,}장은 프로젝트 담당자의 확인에 따라 한 장을 한 부품으로 셌습니다. "
                      "같은 부품이 섞여 있으면 근거가 실제보다 많아 보입니다.")
    else:
        unnumbered = (f"부품 번호가 없는 불량 사진 {m.unnumberedPhotos:,}장은 서로 다른 부품인지 알 수 없어 근거로 세지 않았습니다. "
                      "놓친 사진은 번호가 없어도 셉니다.")
    unseen = f" 사진 {n.notCompared:,}장은 화소를 대조하지 못했습니다." if n.notCompared else ""
    line = ["라인에서 받은 사진의 부품 번호가 촬영 신호로 매긴 번호이면, 신호가 두 번 들어온 부품 하나를 부품 두 개로 셉니다."]
    lost = [f"현재 기준으로 다시 판정하지 못한 불량 {m.unanswered or 0:,}장은 찾아낸 불량으로 세지 않았습니다. 지금 기준에서 놓치는지는 알 수 없습니다."]
    return [
        *(gap_text(restore, stamp) for restore in sheet.restores),
        "사람이 모델의 결과를 본 뒤 판정했을 수 있습니다. 모델의 의견을 따른 판정이 있으면 놓친 불량이 실제보다 적게 나옵니다.",
        unnumbered,
        "새 사진인지는 파일과 부품 번호로 확인하고, 화소 값이 있는 사진은 화소로도 확인했습니다. 다시 압축하거나 크기를 바꾼 사진과 번호 없이 다시 찍은 학습 부품은 "
        "새 사진으로 보입니다." + unseen,
        *(lost if m.unanswered else []),
        *(line if sheet.selection.lineRecords != 0 else []),
    ]


def cutoff(value, anomaly=False):
    if value is None:
        return "없음"
    return str(value) if anomaly else f"{(Decimal(str(value)) * 100).normalize():f}%"


def make(request, project, identifier, generated, job_id):
    from . import evaluation_sheets, store
    sheet, rows, outside = evaluation_sheets.load(project, store.metadata(project)[0], identifier)
    # As stored, in one zone: the zone of the calendar days the sheet was selected by.
    zone = display_zone(request)
    person = report_person(request)
    stamp = lambda value: local_timestamp(value, zone, seconds=True)  # noqa: E731
    m, p, load, took, e = sheet.misses, sheet.photos, sheet.load, sheet.reviewTime, sheet.evidence
    s, basis = sheet.selection, sheet.basis
    held = sheet.conclusion == "hold"
    waiting = p.unconfirmed if sheet.waitingPhotos is None else sheet.waitingPhotos
    conclusion = CONCLUSION[sheet.conclusion]
    if sheet.outdated:
        conclusion = f"{OUTDATED[sheet.outdated]} · 당시 결론 {conclusion}"
    chosen = "기준 고정 뒤 검사한 사진 전부" if s.kind == "all" else f"{s.firstDay} ~ {s.lastDay} 검사"
    limit = load.capacity
    limit_text = "미설정" if limit.reviewsPerShift is None else f"{limit.shiftHours}시간에 {limit.reviewsPerShift:,}장"
    peak = "한도를 정하지 않아 계산하지 않음" if load.peakShift is None else f"{load.peakShift:,}장"
    bound = "불량 부품이 없어 계산 불가" if e.upper95 is None else upper_percent(e.upper95)
    kpis = [
        Kpi("놓친 불량 부품", f"{m.missedParts:,}개" if m.defectiveParts else "미측정",
            f"불량 부품 {m.defectiveParts:,}개 중 합격 후보 · 상한 {bound}", "fail" if m.missedParts or m.elsewhere else "muted"),
        Kpi("사람 확인 전 사진", f"{waiting:,}장", waiting_text(sheet), "review" if waiting else "muted"),
        Kpi("총 재검 시간", duration(took.seconds), f"사람이 확인한 재검 기록 {took.reviewed:,}건 중 {took.measured:,}건의 측정값", "muted"),
        Kpi("처음 재검", f"{load.sent:,}건", f"재검률 {percent(load.sent, load.records)} · 판정한 검사 기록 {load.records:,}건 중 · 교대당 한도 {limit_text}",
            "review" if load.sent else "muted"),
    ]
    region = "사진 전체" if basis.criterion.regionRevision is None else f"검사 영역 {basis.criterion.regionRevision}판"
    anomaly = project["task"] == "anomaly"
    facts = [["프로젝트", project["name"]], ["평가표 번호", sheet.number],
             ["운영 모델", f"{basis.modelName or '학습 모델'} · {basis.modelNumber}"],
             ["판정 기준", f"합격 {cutoff(basis.criterion.passThreshold, anomaly)} · "
                        f"불합격 {cutoff(basis.criterion.rejectThreshold, anomaly)} · {region} · {basis.criterion.version}"],
             ["기준 고정", f"{stamp(basis.fixedAt)} ({FIXED_BY[basis.fixedBy]})"],
             ["사진 선택", f"{chosen} · {stamp(s.start)} ~ {stamp(s.end)}"],
             ["번호 없는 사진", statement_text(sheet, person, stamp)],
             ["작성", f"{person(sheet.createdBy)} · {stamp(sheet.createdAt)}"]]
    reasons = [["현재 결론 아님", OUTDATED_NOTE[sheet.outdated]]] if sheet.outdated else []
    reasons += [[f"보류 사유 {i}", hold_text(h, sheet)] for i, h in enumerate(sheet.holds, 1)]
    charts = [
        Chart("검사 사진의 확인 상태", "사진 수 (장)", "장",
              [Bar(name, [(name, getattr(p, key), tone)], text=f"{getattr(p, key):,}장") for key, name, tone in (
                  ("defect", "불량 확인", "accent"), ("good", "양품 확인", "accent"), ("unconfirmed", "확인 전", "review"))]
              + [Bar("그 밖·제외", [("그 밖·제외", p.total - p.defect - p.good - p.unconfirmed, "none")],
                     text=f"{p.total - p.defect - p.good - p.unconfirmed:,}장")],
              note="모든 구분과 이유는 상세 기록의 ‘사진 구분’에서 확인하십시오."),
        Chart("불량 부품 근거", "부품 수 (개)", "개",
              [Bar("확인한 불량", [("찾아낸 불량", m.defectiveParts - m.missedParts, "accent"),
                              ("놓친 불량", m.missedParts, "miss")], text=f"{m.defectiveParts:,}개"),
               Bar("필요한 불량", [("필요", e.requiredParts, "none")], text=f"{e.requiredParts:,}개")],
              note="‘필요한 불량’은 하나도 놓치지 않았을 때 목표를 확인하는 데 필요한 부품 수입니다."),
    ]
    known_limits = limits(sheet, stamp)
    notes = [rule_text(sheet), parts_text(sheet) + ".", *([miss_units_text(sheet)] if m.missedParts or m.elsewhere else []),
             *(f"한계: {text}" for text in known_limits),
             "이 문서는 작성한 때의 기록입니다. 뒤에 바뀐 판정은 들어 있지 않으며 모델 설정이나 자동 합격을 바꾸지 않습니다."]
    if deleted_text(p):
        notes.append(deleted_text(p))
    if s.outsideRecords:
        notes.append(f"고른 기간 밖에 같은 모델과 기준의 검사 기록 {s.outsideRecords:,}건이 있습니다(사람 확인 전 {s.outsideUnconfirmed:,}건).")
    cover = Cover(title=TITLE, document=document_number(job_id), generated=in_zone(local_timestamp(generated, zone), zone), kpis=kpis,
                  facts=facts, basis_status=conclusion,
                  basis=reasons or [["확인한 조건", "놓친 불량이 없고, 근거와 교대당 재검 장수가 정한 기준을 충족했습니다."]],
                  charts=charts, notes=notes, tone="fail" if held or sheet.outdated else "pass", evaluation=True)
    summary = Table("평가 결과", ("항목", "내용"), [
        ["결론", conclusion], *reasons,
        ["불량 부품", f"{m.defectiveParts:,}개 (사진 {m.defectivePhotos:,}장)"],
        ["합격 후보가 된 불량 부품", f"{m.missedParts:,}개 (사진 {m.missedPhotos:,}장)" if m.defectiveParts else "미측정"],
        ["번호로 확인한 불량 부품", f"{m.numberedParts:,}개"],
        ["부품 번호가 없는 불량 사진", f"{m.unnumberedPhotos:,}장 ({'한 장을 한 부품으로 셈' if m.unnumberedCounted else '근거로 세지 않음'})"
         if m.unnumberedPhotos else "0장"],
        ["번호 없는 사진까지 센 불량 부품", f"{m.allParts:,}개"],
        ["집계 밖의 놓친 불량 사진", f"{m.elsewhere:,}장"],
        ["놓친 불량을 센 단위", miss_units_text(sheet)],
        ["확정되지 않은 합격 후보", counted(m.risks)], ["현재 기준으로 다시 판정하지 못한 불량", counted(m.unanswered)],
        ["놓칠 수 있는 비율의 상한 (95% 신뢰)", bound], ["상한을 계산한 부품", evidence_text(sheet)], ["목표", target_percent(e.target)], ["근거 규칙", rule_text(sheet)],
        ["판정한 검사 기록", f"{load.records:,}건"], ["처음 재검", f"{load.sent:,}건"],
        ["재검률", percent(load.sent, load.records)], ["확인 대기", f"{load.waiting:,}건"],
        ["교대당 재검 한도", limit_text], ["한 교대 동안 가장 많은 처음 재검", peak],
        ["그 시간의 시작", stamp(load.peakStart) if load.peakStart else None],
        ["기록한 시간 폭", hours_text(load.observedHours)],
        ["총 재검 시간", f"{duration(took.seconds)} (사람이 확인한 재검 기록 {took.reviewed:,}건 중 {took.measured:,}건 측정)"],
        ["재검 한 장의 중앙값", duration(took.medianSeconds)],
        ["중복으로 건너뛴 입력", f"{s.skipped:,}장"],
        ["기간 밖 검사", f"검사 기록 {s.outsideRecords:,}건 (사람 확인 전 {s.outsideUnconfirmed:,}건)"],
        ["새 사진 확인", "저장 기록으로 확인함" if sheet.inputsVerified else "확인할 수 없음"],
        ["화소 대조", pixels_text(sheet)], ["고정 전 사진 대조", earlier_text(sheet)],
        *([f"백업 복원 {i}", f"{gap_text(r, stamp)} {restore_text(r, person, stamp)}"]
          for i, r in enumerate(sheet.restores, 1)),
    ])
    limit_table = Table("이 평가표의 한계", ("번호", "내용"), [[i, text] for i, text in enumerate(known_limits, 1)])
    record = Table("작성 근거", ("항목", "내용"), [
        *facts, ["기록을 읽은 때", stamp(sheet.countedAt or sheet.createdAt)],
        ["모델 생성 시각", stamp(basis.modelCreatedAt)], ["모델 번호 전체", basis.modelId],
        ["양품 이름표", basis.criterion.normalLabel], ["사진 묶음 대조 값 (SHA-256)", s.photoSet],
        ["날짜 구분 시간대", s.timeZone], ["시각 표시 시간대", zone_label(shown_zone(zone))]])
    groups = Table("사진 구분", ("구분", "사진 수", "설명"),
                   [[name, "기록 없음" if getattr(p, key) is None else getattr(p, key), deleted_text(p) if key == "good" else note]
                    for key, name, note in GROUPS] + [["합계", p.total, "서로 다른 사진의 수입니다."]])
    names = {key: name for key, name, _ in GROUPS}
    word = {"OK": "합격", "NG": "불합격"}

    def table(title, wanted):
        chosen = [(i, r) for i, r in enumerate(rows, 1) if wanted(r)]
        held = any(r.get("held") for _, r in chosen)
        return Table(title, ("사진", "부품", "부품 번호", "접수 시각", "모델", "사람", "구분", "번호",
                             *([pass_stops.HEADING] if held else [])),
                     [[r["name"], r["part"], r["partId"], stamp(r["time"]), MODEL[r["model"]],
                       word.get(r["person"]), names[r["category"]], i,
                       *([(pass_stops.shown(r.get("held")) or {}).get("message")] if held else [])] for i, r in chosen])

    missed = table("놓친 불량 사진", lambda r: r["category"] == "defect" and r["passCandidate"])
    kinds = {"miss": "놓친 불량", "risk": "확정되지 않은 합격 후보", "unanswered": "현재 기준으로 다시 판정하지 못한 불량",
             "unreadable": "내용을 읽을 수 없는 판정 기록", "unopened": "검사 파일을 열 수 없어 대조하지 못한 사진"}
    others = Table("집계 밖의 놓친 불량과 미확정 사진", ("사진", "구분", "부품 번호", "접수 시각", "번호"),
                   [[r["name"], kinds[r["kind"]], r["partId"], stamp(r["time"]), i] for i, r in enumerate(outside, 1)])
    tables, full = (Tables([summary, limit_table, record, groups, missed, others, *more]) for more in ([], [table("사진 목록", lambda r: True)]))
    tables.cover = full.cover = cover
    return tables, full
