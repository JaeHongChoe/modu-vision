"""Category-only inspection records. A class name is data even when it looks like a verdict."""
from collections import Counter
from decimal import Decimal

from . import report_first_page
from .report_cover import Bar, Chart, Cover, Kpi, class_bars, legend, model_facts, percent, scoped_kpis


SCOPE = "사진을 종류별로 분류합니다. 합격과 불합격은 판정하지 않습니다."


def valid_score(value):
    return type(value) in (int, float) and 0 <= value <= 1


def confidence(value):
    if not valid_score(value):
        return None
    digits = format(Decimal(str(value)) * 100, "f")
    if "." in digits:
        digits = digits.rstrip("0").rstrip(".")
    return digits + "%"


def photo_confidence(value, cutoff=None):
    """Round readings, never the rule. Do not round a near miss onto a decision boundary."""
    if not valid_score(value):
        return None
    rounded = round(value, 4)
    if rounded == value:
        return confidence(value)
    if rounded == 1:
        return "99.99% 초과"
    if rounded == 0:
        return "0.01% 미만"
    if valid_score(cutoff):
        for edge in (cutoff, min(cutoff, max(.3, round(cutoff - .2, 12)))):
            if value < edge <= rounded:
                return confidence(edge) + " 미만"
            if rounded < edge <= value:
                return confidence(edge) + " 이상"
    return "약 " + confidence(rounded)


def threshold(policy):
    cutoff = confidence((policy or {}).get("reviewThreshold"))
    return f"확신도 {cutoff} 미만이면 재검" if cutoff else "재검 기준 기록 없음"


def category(name):
    return f"분류 · {name}" if name is not None else None


def inspection_outcome(value, blocked, failed):
    """Represent model review, human confirmation and an unprocessed photo separately."""
    sent = value.get("verdict") == "REVIEW" or failed
    decision = value.get("decision")
    prediction = value.get("prediction")
    automatic = "재검" if sent else category(prediction)
    if blocked or (sent and decision is None):
        status, final = "확인 대기", "재검"
    elif failed and decision == "NG":
        status, final = "불합격 마감", "불합격"
    elif decision is not None:
        status, final = "사람 확정", category(decision)
    elif automatic:
        status, final = "자동 분류", automatic
    else:
        status, final = "미처리", None
    return dict(automatic=automatic, final=final, status=status, sent=sent,
                name=(decision or prediction) if status in ("자동 분류", "사람 확정") else None)


def category_bars(counts, tone="accent"):
    """Keep the whole population, grouping only the tail on the signed page."""
    ranked = counts.most_common()
    if len(ranked) > 6:
        ranked = ranked[:5] + [(f"그 외 {len(ranked) - 5:,}종", sum(n for _, n in ranked[5:]))]
    return [Bar(name, [("사진", count, tone)]) for name, count in ranked]


def inspection_cover(*, spec, photos, facts, title, document, generated):
    total = len(photos)
    counts = Counter(p["status"] for p in photos)
    classes = Counter(p["name"] for p in photos if p["name"] is not None)
    sent = sum(p["sent"] for p in photos)
    processed = total - counts["미처리"]
    kpis = [
        Kpi("종류 분류 완료", f"{sum(classes.values()):,}장",
            f"자동 분류 {counts['자동 분류']:,}장 · 사람 확정 {counts['사람 확정']:,}장", "muted"),
        Kpi("재검률", percent(sent, processed), f"자동 판정 재검 {sent:,}장 / 처리 {processed:,}장", "review"),
        Kpi("확인 대기", f"{counts['확인 대기']:,}장", "사람이 아직 확정하지 않은 사진", "review" if counts["확인 대기"] else "muted"),
        Kpi("미처리", f"{counts['미처리']:,}장", f"접수 {total:,}장 중 결과가 없는 사진", "muted"),
    ]
    basis = [["재검", "확신도가 낮거나 처리에 실패한 사진은 사람이 확인합니다."],
             ["처리 실패", f"사유를 적어 불합격으로 마감한 사진 {counts['불합격 마감']:,}장"]]
    states = [("자동 분류", "accent"), ("사람 확정", "accent"), ("확인 대기", "review"),
              ("불합격 마감", "fail"), ("미처리", "none")]
    first = Chart("현재 처리 상태", "사진 수 (장)", "장",
                  [Bar(name, [(name, counts[name], tone)]) for name, tone in states])
    second = Chart("분류를 마친 사진의 종류", "사진 수 (장)", "장",
                   category_bars(classes) or [Bar("분류 완료", [], text="없음")],
                   note="확인 대기, 불합격 마감, 미처리 사진은 제외합니다. 모든 종류는 상세 기록에서 확인하십시오.")
    notes = ["종류별 장수는 일치율이나 불량 수를 뜻하지 않습니다. 이 검사에는 독립 정답이 없습니다."]
    if spec.get("trial"):
        notes.insert(0, "시험 결과로 부품의 출하 여부를 결정하지 마십시오.")
    return Cover(title=title, document=document, generated=generated, kpis=kpis, facts=facts,
                 basis_status=SCOPE, basis=basis, charts=[first, second], notes=notes,
                 trial=bool(spec.get("trial")), sorting=True)


def photos(value):
    return "미측정" if value is None else f"{value:,}장"


def classification_counts(result, total):
    matrix = result.get("confusion") or {}
    cells = matrix.get("cells") or []
    correct = result.get("correct")
    if cells and sum(map(sum, cells)) == total:
        correct = sum(row[i] for i, row in enumerate(cells))
    if not total or correct is None or not 0 <= correct <= total:
        correct = None
    wrong = total - correct if correct is not None else None
    return correct, wrong


FEW_PHOTOS = 20
"""Fewer evaluation photos than this are told as counts only, as on the result screen (resultOutcome.ts)."""


def match_share(result, correct, total):
    """The share of photos classified as their answer, or None when it may not be printed: too few photos, photos
    that also chose the model, or a record that does not say which photos were evaluated."""
    from .report_cover import retained_scope
    if (not total or correct is None or total < FEW_PHOTOS or result.get("usedForSelection")
            or retained_scope(result)[0] != "test"):
        return None
    return percent(correct, total)


def match_counts(correct, total):
    return "미측정" if not total or correct is None else f"{total:,}장 중 {correct:,}장 일치"


def retained_model(info, sources, **context):
    """Without a saved defect count, a class name alone cannot establish a pass or a reject."""
    from .report_cover import retained_cover, retained_scope
    from .report_tables import SPLITS, Table, Tables, class_counts

    result = context["result"]
    split, total = retained_scope(result)
    correct, wrong = classification_counts(result, total)
    summary = Table("모델 평가 집계", ("집계 구분", "평가 사진", "맞게 분류", "다르게 분류"))
    summary.rows.append([SPLITS.get(split, "기록 없음"), total, correct, wrong])
    counts = class_counts("classification", result, [])
    counts.name = "종류별 집계"
    tables = Tables([info, summary, counts] if counts.rows else [info, summary])
    tables.cover = retained_cover(**context, sources=sources, categories=(correct, wrong))
    return tables


def make_model(info, rows, policy, sources, *, project, model_id, entry, result, generated, document,
               person, zone, current, title):
    """Show all classification errors and the subset a person would not see under the current cutoff."""
    from .report_tables import SPLITS, Table, Tables, class_counts
    threshold_text = threshold(policy)
    cutoff = policy.get("reviewThreshold")
    cells = (result.get("confusion") or {}).get("cells") or []
    total = result.get("total")
    correct, wrong = classification_counts(result, total)
    share = match_share(result, correct, total)
    full = total and len(rows) == total
    comparable = full and all(r.get("truth") and r.get("prediction") for r in rows)
    measured = comparable and valid_score(cutoff) and all(valid_score(r.get("confidence")) for r in rows)
    review = automatic = escaped = None
    if measured:
        auto_rows = [r for r in rows if r["confidence"] >= cutoff]
        automatic = len(auto_rows)
        review = total - automatic
        if automatic:
            escaped = sum(r["truth"] != r["prediction"] for r in auto_rows)
    summary = Table("모델 평가 집계", ("집계 구분", "평가 사진", "맞게 분류", "다르게 분류", "재검 예상",
                                  "자동 분류 예상", "자동 분류 중 오류", "재검 기준"))
    summary.rows.append([SPLITS.get(result.get("split"), "기록 없음"), total, correct, wrong, review,
                         automatic, escaped, threshold_text])
    info.rows.extend([["분류 방식", SCOPE], ["재검 기준", threshold_text]])
    if cells:
        counts = class_counts("classification", result, rows)
        counts.name = "종류별 집계"
    else:
        counts = Table("종류별 집계", ("종류", "정답 사진", "맞게 분류", "다르게 분류"))
        if comparable:
            totals = Counter(r["truth"] for r in rows)
            matches = Counter(r["truth"] for r in rows if r["truth"] == r["prediction"])
            counts.rows.extend([name, n, matches[name], n - matches[name]] for name, n in totals.items())
        else:
            counts.rows.append(["미측정", None, None, None])
    evidence = Table("사진별 결과", ("사진", "정답", "모델 분류", "확신도", "분류 결과", "예상 처리"))
    for row in sorted(rows, key=lambda r: r.get("truth") == r.get("prediction")):
        truth, prediction = row.get("truth"), row.get("prediction")
        match = ("맞게 분류" if truth == prediction else "다르게 분류") if truth and prediction else "미측정"
        score = row.get("confidence")
        routing = "미측정"
        if prediction and valid_score(score) and valid_score(cutoff):
            routing = "재검" if score < cutoff else "자동 분류"
        evidence.rows.append([row["name"], truth, prediction, photo_confidence(score, cutoff), match, routing])
    tables = Tables([info, summary, counts, evidence])
    kpis = [
        Kpi("평가 사진", photos(total), sources),
        Kpi("맞게 분류", photos(correct), f"일치율 {share}" if share else match_counts(correct, total)),
        Kpi("다르게 분류", photos(wrong), "모델 분류와 정답이 다른 사진", "fail" if wrong else "muted"),
        Kpi("재검 예상", photos(review), threshold_text if measured else "사진별 확신도 또는 재검 기준 부족", "review"),
    ]
    facts, _ = model_facts(project, model_id, entry, current, person, zone, generated, sources, total,
                           ["재검 기준", threshold_text + " (보고서 생성 시점)"], sorting=True)
    if policy.get("regionNotice"):
        facts.append(["검사 영역", policy["regionNotice"]])
    basis = [["자동 분류 예상", photos(automatic)],
             ["자동 분류 중 오류", "자동 분류 대상 없음" if automatic == 0 else photos(escaped)]]
    note = "막대 옆은 맞게 분류한 장수 / 정답 사진 수입니다." if cells else ""
    if len(cells) > 6:
        note += " 처음 6종만 표시합니다."
    first = Chart("정답 종류별 분류 결과", "사진 수 (장)", "장", class_bars(result),
                  legend=legend(("맞게 분류", "accent"), ("다르게 분류", "fail")),
                  note=note)
    groups = [("자동 분류", automatic, "accent"), ("재검", review, "review")]
    bars = [Bar(name, [(name, n, tone)]) for name, n, tone in groups] if measured else [Bar("예상 처리", [], "미측정")]
    second = Chart("현재 기준으로 예상한 처리", "사진 수 (장)", "장", bars,
                   note="평가 사진에 현재 기준을 적용한 결과입니다. 현장 사진의 구성에 따라 달라질 수 있습니다.")
    notes = []
    if not measured:
        notes.append("모든 평가 사진의 확신도와 기준이 있어야 자동 분류와 재검 장수를 계산할 수 있습니다.")
    if not full:
        notes.append("사진별 결과에는 기록이 남은 사진만 나옵니다.")
    if result.get("stale"):
        notes.append("평가 뒤 학습 데이터가 바뀌었습니다. 최신 데이터로 다시 평가한 결과가 아닙니다.")
    if result.get("usedForSelection") or result.get("split") == "val":
        notes.append("모델 선택에도 쓴 검증 사진의 수치이므로 실제보다 좋게 보일 수 있습니다.")
    tables.cover = Cover(title=title, document=document, generated=generated, kpis=scoped_kpis(kpis, policy), facts=facts,
                         basis_status=SCOPE, basis=basis, charts=[first, second], notes=notes, sorting=True)
    report_first_page.of_training_time(tables.cover, result.get("sinceTraining"))
    return tables
