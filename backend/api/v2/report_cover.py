"""The first page of a report: the summary a customer's auditor reads and signs.

The page states the target, period, operating model, missed defects, review rate and the basis
for automatic passing, draws two charts as inline SVG, and ends with a signature block. Every
number comes from the same rows as the detailed tables that follow it. A value that was not
measured is written as such and never as zero, and nothing here changes a verdict.
"""
from dataclasses import dataclass, field
from html import escape
import math

from backend import release_gate

from .decision_reasons import MESSAGES
from . import release_answers, report_first_page, review_counts, stored_values

SPLIT_NAMES = {"train": "학습", "val": "검증", "test": "시험"}

PASS_STATUS = {
    "held": "보류 — 모델이 합격으로 본 사진도 사람이 확인합니다.",
    "open": "허용 — 현장 근거가 불량을 놓치는 비율 목표를 충족했습니다.",
    "manager_release": "예외 허용 — 담당자 승인으로 자동 합격을 허용했습니다. 근거와 예외 사유를 확인하십시오.",
    "unverified_pass": "불량 검증 없이 허용 — 양품만으로 학습한 모델에 담당자가 허용했습니다.",
    "no_evidence": "근거 기록 없음 — 합격 후보를 사람이 확인합니다.",
}
HELD_REASONS = {
    "scratch_initialization": "사전 학습 파일 없이 만든 모델입니다.",
    "rotated_pass_not_offered": "회전 박스 모델에는 자동 합격을 제공하지 않으므로 합격 후보도 사람이 확인합니다.",
    "insufficient_localization": "검증에서 불량 위치를 찾는 성능을 충분히 확인하지 못했습니다.",
    "miss_bound_exceeded": "현재 근거로는 불량을 놓칠 위험이 목표 이내라고 확인할 수 없습니다.",
    "independent_defect_missed": "따로 확인한 불량 중 합격으로 빠져나간 것이 있습니다.",
    "calibration_defect_missed": "판정 기준을 정한 사진에서 합격으로 빠져나간 불량이 있습니다.",
    "no_independent_defect_check": "학습과 따로 확인한 불량 사진이 없습니다.",
    "label_added_after_training": "학습에 없던 불량 이름표가 붙은 사진이 있어 자동 합격을 보류합니다. 새 불량 사진을 포함해 다시 학습하십시오.",
    "normal_label_changed": "학습 당시와 양품 이름표가 달라 판정 기준을 적용할 수 없습니다.",
    "normal_label_required": MESSAGES["normal_label_required"],
    "no_training_pass_cutoff": "학습 사진만으로 판정 기준을 정할 수 없습니다.",
    "trained_from_nothing": "사전 학습 파일 없이 만든 모델은 합격 기준을 정하지 못합니다.",
    "model_without_pass_cutoff": "합격 기준을 정하지 않는 종류의 모델입니다.",
    "more_than_two_labels": "이전 버전에서 이름표 3개 이상으로 학습한 모델에는 합격 기준이 없습니다.",
    "confirmed_pass_miss": "합격 후보에서 불량을 확인했습니다. 해당 검사 조건의 놓침 상한이 목표를 넘습니다.",
    "unmeasured_pass_miss": "통계에서 제외된 합격 후보에서 불량을 확인해 자동 합격을 보류했습니다.",
    "overdue_audit": "확인 기한을 넘긴 무작위 표본이 남아 있습니다.",
    "model_evidence_unavailable": "이 모델의 저장된 평가를 읽을 수 없습니다.",
    "unverifiable_inputs": "학습과 기준 설정에 사용한 사진의 해시를 확인할 수 없습니다.",
    "evidence_check_running": "표본 집계를 판정 기록과 대조하고 있습니다. 합격 후보는 재검으로 보냅니다.",
    "stored_evaluation_required": "저장 평가의 자동 합격 기준을 충족하지 못했습니다.",
    "drift_hold": "최근 사진이 평가 사진과 달라져 변화 감지가 자동 합격을 보류했습니다.",
    "drift_no_reference": "운영 모델에 변화 감지의 비교 기준이 없습니다.",
    "drift_calculation_failed": "변화 감지가 최근 사진을 확인하지 못했습니다.",
    "stop_unconfirmed": "변화 감지가 찾은 변화를 자동 합격 보류로 저장하는 중입니다.",
    "drift_collecting": "변화 감지가 최근 사진 200장이 평가 사진과 같은 범위에 있는지 확인하는 중입니다.",
    "model_not_designated": "운영 모델이 아닙니다.",
    release_gate.AUTOMATIC_PASS_CODE: release_gate.AUTOMATIC_PASS_MESSAGE,
}
# A model that never derives a pass cutoff: what would open the pass, by ``classification_gate.cutoff_remedy``.
CUTOFF_REMEDY = {
    "fast_classifier": "합격 후보를 보려면 ‘빠른 분류’ 모델로 다시 학습하십시오.",
    None: "사진을 늘려도 합격 후보는 나오지 않습니다.",
}
FILE_FIRST = "서버에 이 모델의 사전 학습 파일이 없으므로 관리자가 먼저 설치해야 합니다."
LEARNED = "학습 사진 방향"
CALLED_GOOD = "모델이 양품으로 보았으나 사람이 불합격으로 확정"
MODEL_CHART = "정답별 운영 판정 구성 · 표본 확인 전"
MODEL_DECISION = "운영 판정 (표본 확인 전)"
MODEL_SCOPE = f"현장에서 표본으로 확인하는 합격·불합격 후보는 {review_counts.NAMES['all']}에 포함하지 않습니다."
TONES = ("pass", "review", "fail", "miss", "none", "accent", "muted")
LONG_TEXT = 180


def model_review_kpi(work, total):
    """The share of the evaluation photos that go to a person, under the name of the total and with its parts."""
    return Kpi(review_counts.NAMES["all"], percent(work["review"], total),
               f"{review_counts.work_text(work)} / 평가 {total:,}장 · 현장 표본 확인 전", "review")


def photo_work(task, rows, policy):
    """The evaluation photos that go to a person at the rule in force, and what they consist of (``review_counts``)."""
    suspended = policy.get("automaticPassSuspended") is not False or bool(policy.get("automaticRejectHeld"))
    banded = task == "anomaly" and policy.get("reviewThreshold") is not None and "defectThreshold" in policy

    def own(row):
        if not banded:
            return row.get("verdictAtThreshold")
        from . import anomaly
        # The test cut-off that ``verdictAtThreshold`` tells has no band between pass and reject.
        return anomaly.score_decision(row.get("score"), policy["reviewThreshold"], policy["defectThreshold"], suspended=False)
    return review_counts.routed_work([(row["verdict"], own(row)) for row in rows], suspended)


def reentry_counts(fresh):
    """(good, caught, missed, needed). ``needed`` is None while this release opens no automatic pass."""
    keys = ("confirmedGood", "caught", "missed", release_answers.NEEDED)
    if release_answers.closed() and isinstance(fresh, dict):
        fresh = dict(fresh, **{release_answers.NEEDED: 0})
        return (*counts[:3], None) if (counts := _whole(fresh, keys)) else None
    return _whole(fresh, keys)


def _whole(fresh, keys):
    if isinstance(fresh, dict) and all(type(fresh.get(k)) is int and fresh[k] >= 0 for k in keys):
        return tuple(fresh[k] for k in keys)


def held_reason(reason, fresh):
    from .field_evidence import REENTRY_REASON

    if reason == "rotated_pass_not_offered":
        from .evidence_outlook import CLOSED_BECAUSE
        return CLOSED_BECAUSE[reason]
    if reason != REENTRY_REASON:
        return HELD_REASONS.get(reason)
    fallback = release_answers.said(
        "재지정 뒤 새 부품의 양품과 불량을 확인하고, 불량을 놓치지 않으면서 놓침 상한을 목표 이내로 낮춰야 합니다.",
        "재지정 뒤 확인한 새 부품만으로는 불량을 놓칠 위험이 목표 이내라고 확인할 수 없습니다.")
    counts = reentry_counts(fresh)
    if not counts:
        return fallback
    good, caught, missed, needed = counts
    performance = f"불량 {caught + missed:,}개 중 놓침 {missed:,}개" if caught + missed else "불량 0개 · 놓침 미측정"
    line = f"재지정 뒤 새 부품 · 양품 {good:,}개 · {performance}. "
    if missed:
        return line + "놓친 원인과 판정 기준을 확인하십시오."
    if needed is None:
        return line + fallback
    pending = []
    if not good:
        pending.append("양품 1개 이상")
    if needed:
        pending.append(f"놓침 없이 불량 {needed:,}개")
    return line + " · ".join(pending) + " 추가 확인이 필요합니다." if pending else fallback


def number(value):
    return "미측정" if value is None else f"{value:,}"


def percent(part, whole):
    if part is None or not whole:
        return "미측정"
    rendered = f"{part / whole * 100:.1f}%"
    if 0 < part < whole:
        if rendered == "0.0%":
            return "0.1% 미만"
        if rendered == "100.0%":
            return "99.9% 초과"
    return rendered


def clip(text, limit=LONG_TEXT):
    """Keep the signed page to one sheet. The full text stays in the detailed tables."""
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "… (상세 기록 참조)"


@dataclass
class Kpi:
    label: str
    value: str
    detail: str
    tone: str = "muted"


@dataclass
class Bar:
    """One horizontal bar: stacked segments of (name, count, tone), an optional mark and right-hand text."""
    label: str
    segments: list
    text: str = ""
    mark: float | None = None
    scale: float | None = None


@dataclass
class Chart:
    title: str
    axis: str
    unit: str
    bars: list
    note: str = ""
    legend: list = field(default_factory=list)
    percent_axis: bool = False
    similarity_axis: bool = False


@dataclass
class Cover:
    title: str
    document: str
    generated: str
    kpis: list
    facts: list
    basis_status: str
    basis: list
    charts: list
    notes: list = field(default_factory=list)
    tone: str = "muted"
    trial: bool = False
    sorting: bool = False
    restoration: bool = False
    deleted: bool = False
    evaluation: bool = False

    @property
    def signable(self):
        return not (self.trial or self.deleted)

    def rows(self):
        """The same page as label/value rows for the spreadsheet's first sheet."""
        rows = [["문서", self.title], ["문서 번호", self.document], ["생성 시각", self.generated]]
        rows += [[k.label, f"{k.value} ({k.detail})" if k.detail else k.value] for k in self.kpis]
        rows += [[label, value] for label, value in self.facts]
        subject = "분류 방식" if self.sorting else "평가 범위" if self.restoration else "결론" if self.evaluation else "자동 합격 상태"
        rows.append([subject, self.basis_status])
        rows += [[label, value] for label, value in self.basis]
        for chart in self.charts:
            for bar in chart.bars:
                parts = " · ".join(f"{name} {count:,}{chart.unit}" for name, count, _ in bar.segments)
                description = parts if not chart.percent_axis and len(bar.segments) > 1 else bar.text or parts
                if chart.percent_axis and bar.scale and bar.mark is not None:
                    description += " (확인 수 / 필요 수)"
                rows.append([f"{chart.title} · {bar.label}", description or "기록 없음"])
        rows += [["주의", note] for note in self.notes]
        if self.signable:
            rows += [[f"{role} (성명·서명·일자)", None] for role in ("작성", "검토", "승인")]
        return rows


def axis_scale(maximum, integer):
    """A peak and a tick count with round steps (1, 2, 5 × 10ⁿ; 2.5 too when fractions are allowed)."""
    maximum = maximum if maximum > 0 else 1
    rough = maximum / 5
    power = 10 ** math.floor(math.log10(rough))
    steps = (1, 2, 5, 10) if integer else (1, 2, 2.5, 5, 10)
    step = next(s * power for s in steps if s * power >= rough - 1e-12)
    if integer:
        step = max(1, round(step))
    count = max(1, math.ceil(maximum / step - 1e-9))
    return step * count, count


def chart_svg(chart, index):
    """Horizontal bars with a labelled axis. Each bar is focusable and carries a tooltip."""
    width, left, right = 360, 100, 296
    row_h, top = (30 if len(chart.bars) <= 3 else 23), 8
    height = top + row_h * len(chart.bars) + 34
    totals = [sum(c for _, c, _ in bar.segments) for bar in chart.bars]
    minimum = 0
    if chart.similarity_axis:
        # SSIM is not a percentage. Make room left of zero for an anticorrelated image.
        minimum = -1 if any(total < 0 for total in totals) else 0
        peak, ticks = 1, 4 if minimum else 5
    elif chart.percent_axis:
        # Keep evidence counts beyond both the bars and the 100% reference line.
        # Reserve more room when the count includes a separate miss count.
        for bar in chart.bars:
            if bar.scale and bar.text:
                space = sum(7 if c.isascii() else 11 for c in bar.text)
                right = max(left + 104, min(right, width - space - 10))
        shares = [100.0] + [t / bar.scale * 100 for t, bar in zip(totals, chart.bars) if bar.scale]
        peak, ticks = axis_scale(max(shares), True)
    else:
        integer = all(float(c).is_integer() for bar in chart.bars for _, c, _ in bar.segments)
        peak, ticks = axis_scale(max(totals + [0]), integer)
    span = right - left
    zero = left - span * minimum / (peak - minimum)
    out = [f'<svg class="chart" viewBox="0 0 {width} {height}" role="group" '
           f'aria-label="{escape(chart.title)}" xmlns="http://www.w3.org/2000/svg">',
           f'<defs><pattern id="h{index}-review" width="6" height="6" patternUnits="userSpaceOnUse">'
           f'<rect width="6" height="6" class="pb-review"/><path d="M-1 7 L7 -1 M-1 1 L1 -1 M5 7 L7 5" class="p-line"/>'
           f'</pattern><pattern id="h{index}-fail" width="5" height="5" patternUnits="userSpaceOnUse">'
           f'<rect width="5" height="5" class="pb-fail"/><path d="M0 0 L5 5 M5 0 L0 5" class="p-line"/></pattern></defs>']
    base = top + row_h * len(chart.bars)
    for i in range(ticks + 1):
        x = left + span * i / ticks
        value = minimum + (peak - minimum) * i / ticks
        label = f"{value:g}%" if chart.percent_axis else f"{value:,.0f}" if float(value).is_integer() else f"{value:,.1f}"
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{top - 2}" y2="{base}" class="grid"/>'
                   f'<text x="{x:.1f}" y="{base + 12}" class="tick" text-anchor="middle">{label}</text>')
    out.append(f'<line x1="{left}" x2="{right}" y1="{base}" y2="{base}" class="axis"/>'
               f'<text x="{(left + right) / 2:.1f}" y="{base + 27}" class="axis-title" text-anchor="middle">'
               f'{escape(chart.axis)}</text>')
    for row, bar in enumerate(chart.bars):
        y = top + row * row_h + 7
        total = totals[row]
        parts = " · ".join(f"{name} {count:,}{chart.unit}" for name, count, _ in bar.segments if count)
        described = f"{bar.label}: {bar.text or parts or '없음'}"
        label = bar.label if len(bar.label) <= 8 else bar.label[:7] + "…"
        out.append(f'<g class="bar" tabindex="0" role="img" aria-label="{escape(described)}">'
                   f'<title>{escape(described)}</title>'
                   f'<rect x="0" y="{y - 6}" width="{width}" height="{row_h}" class="hit"/>'
                   f'<text x="{left - 6}" y="{y + 11}" class="label" text-anchor="end">{escape(label)}</text>')
        x = zero
        for name, count, tone in bar.segments:
            if count == 0:
                continue
            share = count / bar.scale * 100 if chart.percent_axis and bar.scale else count
            w = max(1.5, span * abs(max(minimum, min(share, peak))) / (peak - minimum))
            if share < 0:
                x -= w
            fill = f' fill="url(#h{index}-{tone})"' if tone in ("review", "fail") else ""
            out.append(f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="16" class="s-{tone}"{fill}/>')
            x += w
        if total == 0:
            out.append(f'<rect x="{zero:g}" y="{y + 7}" width="2" height="2" class="s-none"/>')
        if bar.mark is not None:
            mx = left + span * min(bar.mark, peak) / peak
            out.append(f'<line x1="{mx:.1f}" x2="{mx:.1f}" y1="{y - 3}" y2="{y + 19}" class="mark"/>')
        value_x = right + 6 if chart.percent_axis and bar.scale else min(x + 4, right + 4)
        out.append(f'<text x="{value_x:.1f}" y="{y + 12}" class="value">'
                   f'{escape(bar.text or f"{total:,}{chart.unit}")}</text></g>')
    out.append("</svg>")
    return "".join(out)


def legend_html(chart):
    if not chart.legend:
        return ""
    items = "".join(f'<li><span class="sw c-{tone}" aria-hidden="true"></span>{escape(name)}</li>'
                    for name, tone in chart.legend)
    return f'<ul class="legend">{items}</ul>'


def html(cover):
    kpis = "".join(f'<div class="kpi t-{k.tone}"><p class="k-label">{escape(k.label)}</p>'
                   f'<p class="k-value">{escape(k.value)}</p><p class="k-detail">{escape(k.detail)}</p></div>'
                   for k in cover.kpis)
    facts = "".join(f"<dt>{escape(label)}</dt><dd>{escape(clip(value))}</dd>" for label, value in cover.facts)
    basis = "".join(f"<dt>{escape(label)}</dt><dd>{escape(clip(value))}</dd>" for label, value in cover.basis)
    figures = "".join(
        f'<figure class="figure"><figcaption><span class="f-no">그림 {i}.</span> {escape(chart.title)}</figcaption>'
        f'{legend_html(chart)}{chart_svg(chart, i)}'
        f'{f"<p class=f-note>{escape(chart.note)}</p>" if chart.note else ""}</figure>'
        for i, chart in enumerate(cover.charts, 1))
    notes = "".join(f"<li>{escape(note)}</li>" for note in cover.notes)
    basis_title = "분류 방식" if cover.sorting else "자동 합격 근거"
    sign_note = ""
    if cover.sorting:
        sign_note = "종류 분류 결과를 출하 판정에 사용하지 마십시오."
    elif release_gate.automatic_pass():
        sign_note = "자동 합격 기준과 예외 허용 여부를 함께 확인하십시오. 자동 합격은 모든 불량의 검출을 보증하지 않습니다."
    if cover.restoration:
        basis_title = "평가 범위"
        sign_note = "복원 사진은 파생 사진입니다. 검사 근거로는 원본을 보관하십시오."
    if cover.evaluation:
        basis_title = "확대 판단"
        sign_note = "‘확대 가능’은 정한 기준을 충족했다는 뜻이며 불량을 한 건도 놓치지 않는다는 보증이 아닙니다."
    signers = "".join(f'<tr><th scope="row">{role}</th><td></td><td></td><td></td><td></td></tr>'
                      for role in ("작성", "검토", "승인"))
    signature = '' if not cover.signable else (
        '<section class="sign" aria-labelledby="sign-title"><h2 id="sign-title">확인 및 승인</h2>'
        '<table class="sign-table"><thead><tr><th scope="col">구분</th><th scope="col">소속</th>'
        '<th scope="col">성명</th><th scope="col">서명</th><th scope="col">일자</th></tr></thead>'
        f'<tbody>{signers}</tbody></table>'
        '<p class="sign-note">서명자는 위 수치가 같은 문서 번호의 상세 기록과 일치함을 확인합니다.'
        f'{" " + sign_note if sign_note else ""}</p></section>'
    )
    if cover.deleted:
        signature = '<p class="sign-note">모델 번호와 삭제 시각을 대조하십시오. 삭제한 모델의 평가 기록을 출하 판정에 쓰지 마십시오.</p>'
    summary = '서명용 요약' if cover.signable else '요약'
    return (
        '<p class="screen-note">인쇄(Ctrl+P, macOS는 ⌘P)에서 A4와 ‘PDF로 저장’을 고르십시오. '
        f'첫 쪽은 {summary}, 다음 쪽부터 상세 기록입니다.</p>'
        '<section class="cover" aria-labelledby="cover-title">'
        '<header class="doc-head"><div>'
        f'<p class="eyebrow">모두비전 · {escape(cover.title)}</p>'
        f'<h1 id="cover-title">{escape(cover.title)}</h1></div>'
        f'<dl class="doc-id"><dt>문서 번호</dt><dd>{escape(cover.document)}</dd>'
        f'<dt>생성 시각</dt><dd>{escape(cover.generated)}</dd></dl></header>'
        f'<section class="kpis" aria-label="핵심 수치">{kpis}</section>'
        '<div class="cover-grid">'
        f'<section class="facts" aria-labelledby="facts-title"><h2 id="facts-title">요약</h2><dl>{facts}</dl></section>'
        f'<section class="basis t-{cover.tone}" aria-labelledby="basis-title"><h2 id="basis-title">{basis_title}</h2>'
        f'<p class="status">{escape(cover.basis_status)}</p><dl>{basis}</dl></section></div>'
        f'<section class="figures" aria-label="그래프">{figures}</section>'
        f'{f"<ul class=notes>{notes}</ul>" if notes else ""}'
        f'{signature}'
        '</section>'
    )


STYLE = """
:root{--bg:#fff;--surface:#f6f7f9;--text:#15181e;--text-2:#444a55;--text-3:#626976;--line:#c5c9d1;--line-soft:#e2e4e9;
--accent:#1d5fd0;--pass:#16794a;--pass-bg:#e5f4ec;--review:#8f5a07;--review-bg:#fdf1d9;--fail:#b42318;--fail-bg:#fce8e6;
--miss:#a21d24;--none:#9aa1ad;--muted:#626976;--pattern:rgba(255,255,255,.75);color-scheme:light}
@media screen and (prefers-color-scheme:dark){:root{--bg:#101216;--surface:#181b20;--text:#eceef2;--text-2:#b9bec8;
--text-3:#939aa7;--line:#414853;--line-soft:#2b3038;--accent:#5b9bff;--pass:#4cc38a;--pass-bg:#12301f;--review:#e0a53a;
--review-bg:#3a2b10;--fail:#f2766b;--fail-bg:#3a1a17;--miss:#ff8f86;--none:#6b7280;--muted:#939aa7;
--pattern:rgba(16,18,22,.7);color-scheme:dark}}
*{box-sizing:border-box}
body{margin:2rem auto;max-width:1150px;padding:0 1rem;background:var(--bg);color:var(--text);
font:14px/1.5 'Pretendard','Apple SD Gothic Neo','Malgun Gothic','Noto Sans KR','Noto Sans CJK KR',system-ui,sans-serif}
h1{font-size:1.6rem;margin:.1rem 0 0}h2{margin-top:1.6rem;font-size:1.15rem}
table{border-collapse:collapse;width:100%;margin:.6rem 0}
td,th{padding:.42rem;text-align:left;border:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}
th{background:var(--surface)}td img{width:auto;max-width:110px;max-height:82px;display:block;margin-top:.3rem}
.screen-note{margin:0 auto 1rem;padding:.6rem .8rem;border:1px solid var(--line);border-left:4px solid var(--accent);
background:var(--surface);color:var(--text-2);font-size:.9rem}
.cover{margin:0 auto 2rem;padding:0}
.doc-head{display:flex;justify-content:space-between;gap:1rem;align-items:flex-end;border-bottom:2px solid var(--text);
padding-bottom:.5rem}
.eyebrow{margin:0;color:var(--text-3);font-size:.8rem;letter-spacing:.02em}
.doc-id{display:grid;grid-template-columns:auto auto;gap:.1rem .6rem;margin:0;font-size:.8rem}
.doc-id dt{color:var(--text-3)}.doc-id dd{margin:0;font-variant-numeric:tabular-nums;text-align:right}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:.5rem;margin:.8rem 0}
@media print,screen and (min-width:761px){.kpis:has(>:nth-child(5)){grid-template-columns:repeat(5,minmax(0,1fr))}}
.kpi{border:1px solid var(--line);border-top:4px solid var(--muted);padding:.45rem .6rem;background:var(--bg)}
.kpi p{margin:0;word-break:keep-all;overflow-wrap:anywhere}.k-label{font-size:.78rem;color:var(--text-2);font-weight:600}
.k-value{font-size:1.45rem;font-weight:700;font-variant-numeric:tabular-nums;line-height:1.25}
.k-detail{font-size:.72rem;color:var(--text-3);line-height:1.35}
.t-pass{border-top-color:var(--pass)}.t-fail{border-top-color:var(--fail)}.t-review{border-top-color:var(--review)}
.t-fail .k-value{color:var(--fail)}
.cover-grid{display:grid;grid-template-columns:1.15fr 1fr;gap:.8rem}
.cover-grid h2,.sign h2{font-size:.95rem;margin:.2rem 0 .3rem;padding-bottom:.2rem;border-bottom:1px solid var(--line)}
.cover-grid dl{display:grid;grid-template-columns:minmax(5.6rem,max-content) minmax(0,1fr);word-break:keep-all;gap:.18rem .5rem;margin:0;font-size:.8rem}
.cover-grid dt{color:var(--text-3);font-weight:600}.cover-grid dd{margin:0;overflow-wrap:anywhere}
.basis{border:1px solid var(--line);border-left:4px solid var(--muted);padding:.4rem .6rem}
.basis.t-pass{border-left-color:var(--pass)}.basis.t-review{border-left-color:var(--review)}
.basis.t-fail{border-left-color:var(--fail)}
.basis .status{word-break:keep-all;overflow-wrap:anywhere;margin:.1rem 0 .4rem;font-weight:700;font-size:.85rem}
.figures{display:grid;grid-template-columns:1fr 1fr;gap:.8rem;margin-top:.7rem}
.figure{margin:0;border:1px solid var(--line-soft);padding:.4rem .5rem}
figcaption{font-size:.82rem;font-weight:700}.f-no{color:var(--text-3);font-weight:600}
.f-note{word-break:keep-all;margin:.1rem 0 0;font-size:.7rem;color:var(--text-3)}
.legend{display:flex;flex-wrap:wrap;gap:.15rem .7rem;list-style:none;margin:.25rem 0 0;padding:0;font-size:.72rem;
color:var(--text-2)}
.legend li{display:flex;align-items:center;gap:.25rem}
.sw{display:inline-block;width:.7rem;height:.7rem;border:1px solid var(--line)}
.sw.c-review{background:repeating-linear-gradient(135deg,var(--review) 0 2px,var(--review-bg) 2px 4px)}
.sw.c-fail{background:repeating-linear-gradient(45deg,var(--fail) 0 2px,var(--fail-bg) 2px 4px)}
.chart{display:block;width:100%;height:auto;overflow:visible}
.chart text{font-family:inherit;fill:var(--text-2)}.chart .label{font-size:11px;fill:var(--text)}
.chart .value{font-size:10.5px;font-weight:600;fill:var(--text);paint-order:stroke;stroke:var(--bg);stroke-width:2px}.chart .tick{font-size:9.5px;fill:var(--text-3)}
.chart .axis-title{font-size:10px;fill:var(--text-2)}
.chart .grid{stroke:var(--line-soft);stroke-width:1}.chart .axis{stroke:var(--line);stroke-width:1}
.chart .mark{stroke:var(--text);stroke-width:2}
.chart .hit{fill:transparent}.chart .bar:focus{outline:none}.chart .bar:focus .hit,.chart .bar:hover .hit{fill:var(--surface)}
.chart .bar:focus-visible .hit{stroke:var(--accent);stroke-width:1.5}
.s-pass{fill:var(--pass)}.s-miss{fill:var(--miss)}.s-none{fill:var(--none)}.s-accent{fill:var(--accent)}
.s-muted{fill:var(--muted)}.s-review{stroke:var(--review);stroke-width:.8}.s-fail{stroke:var(--fail);stroke-width:.8}
.pb-review{fill:var(--review-bg)}.pb-fail{fill:var(--fail-bg)}
.chart .p-line{stroke:var(--review);stroke-width:1.3}.chart pattern[id$=fail] .p-line{stroke:var(--fail)}
.c-pass{background:var(--pass)}.c-miss{background:var(--miss)}.c-none{background:var(--none)}
.c-accent{background:var(--accent)}.c-muted{background:var(--muted)}
.sw.c-mark{width:3px;height:.85rem;border:0;background:var(--text)}
.notes{margin:.5rem 0 0;padding-left:1.1rem;font-size:.72rem;color:var(--text-2)}
.sign{margin-top:.7rem}
.sign-table{margin:.2rem 0;table-layout:fixed}.sign-table th,.sign-table td{height:2.1rem;font-size:.78rem;padding:.25rem .4rem}
.sign-table thead th{height:auto;text-align:center}.sign-table th[scope=row]{width:3.4rem;text-align:center}
.sign-note{margin:.2rem 0 0;font-size:.7rem;color:var(--text-3)}
.detail-title{margin-top:2.5rem;padding-top:.6rem;border-top:2px solid var(--text);font-size:1.3rem}
@media screen{
.k-label,.doc-id,.cover-grid dl,.basis .status,figcaption{font-size:.9rem}
.k-detail,.legend,.f-note,.sign-note,.notes{font-size:.82rem}
}
@media screen and (max-width:760px){
.cover-grid,.figures{grid-template-columns:minmax(0,1fr)}
.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}
.doc-head{flex-wrap:wrap}
}
@page{size:A4;margin:12mm 12mm 14mm}
@media print{
:root{--bg:#fff;--surface:#f3f4f6;--text:#000;--text-2:#333;--text-3:#555;--line:#9aa1ad;--line-soft:#d6d9de;
--pass:#16794a;--pass-bg:#e5f4ec;--review:#8f5a07;--review-bg:#fdf1d9;--fail:#b42318;--fail-bg:#fce8e6;--miss:#a21d24;
--muted:#626976;color-scheme:light}
html,body{-webkit-print-color-adjust:exact;print-color-adjust:exact}
html{font-size:13.5px}.sign-table th,.sign-table td{height:2.8rem}.sign-table thead th{height:auto}
body{margin:0;padding:0 1px;max-width:none;font-size:9pt}
.screen-note{display:none}
.cover{max-width:none;margin:0;break-after:page;page-break-after:always}
.kpi,.figure,.basis,.sign{break-inside:avoid}
/* The two-person history and current inspection region can leave no room for the signatures.
   Keep all facts and the same type size on longer covers. */
.cover:has(.facts dt:nth-of-type(10)){
  .cover-grid{grid-template-columns:1.5fr 1fr}
  .cover-grid dl{gap:.1rem .45rem;line-height:1.3}
  .notes{line-height:1.3}
  .kpis{margin:.4rem 0}
  .figures,.sign{margin-top:.4rem}
  .sign-table tbody :is(th,td){height:2.25rem}
}
h2{break-after:avoid}thead{display:table-header-group}tr{break-inside:avoid}
.detail tbody tr:nth-last-child(-n+3):not(:last-child){break-after:avoid}
table{margin-bottom:.8rem}td,th{padding:.2rem}td img{max-height:64px}
.detail-title{margin-top:0;border-top:0}
}
"""


def footer_rule(document):
    """Page numbers on every printed page, with the document number for traceability."""
    text = f"문서 번호 {document} · ".replace("\\", "").replace('"', "")
    return ('@page{@bottom-center{content:"' + text + '" counter(page) " / " counter(pages);'
            'font-size:8pt;color:#555}}')


# ----- builders -------------------------------------------------------------------------------

VERDICT_SEGMENTS = (("OK", "합격", "pass"), ("REVIEW", "재검", "review"), ("NG", "불합격", "fail"),
                    (None, "판정 없음", "none"))
RULE_LABELS = {"stored_evaluation": "저장 평가 기준 충족", "manager_exception": "담당자 서면 예외 허용",
               "legacy_allowance": "기존 명시적 허용 유지", "held": "기준 미충족 · 합격 후보 재검"}


def legend(*pairs, present=None):
    return [(name, tone) for name, tone in pairs if present is None or tone in present]


def present_tones(bars):
    return {tone for bar in bars for _, count, tone in bar.segments if count}


def thresholds(policy, task=None):
    from .rule_limit import rule_limit
    from .report_sorting import confidence, valid_score
    cutoff = policy.get("reviewThreshold")
    if policy.get("patch"):
        return f"사진 점수 {cutoff} 이상이면 불합격" if cutoff is not None else "사진 점수 기준 기록 없음"
    if task == "anomaly":
        lower, upper = policy.get("reviewThreshold"), policy.get("defectThreshold")
        if not valid_score(lower):
            return "이상 점수 기준 기록 없음"
        if "defectThreshold" not in policy:
            reject = "불합격 기준 기록 없음"
        elif upper is None:
            reject = "자동 불합격 기준 없음"
        elif valid_score(upper):
            reject = f"불합격 후보 {upper} 이상"
        else:
            reject = "불합격 기준 기록 없음"
        return f"이상 점수 · 합격 후보 {lower} 미만 · {reject}"
    if task in ("detection", "segmentation"):
        part = "박스" if task == "detection" else "영역"
        if not confidence(cutoff):
            return f"{part} 확신도 기준 기록 없음"
        floor = min(cutoff, max(.3, cutoff - .2))
        band = " · 그 사이는 재검" if floor < cutoff else ""
        return (f"{part} 최고 확신도 · {rule_limit(floor, '미만', percent=True)} 미만 또는 {part} 없음은 합격 후보 · "
                f"{rule_limit(cutoff, '이상', percent=True)} 이상은 불합격 후보{band}")
    if task == "classification":
        good = rule_limit(cutoff, "이상", percent=True) if valid_score(cutoff) else None
        defect = policy.get("defectThreshold")
        bad = rule_limit(defect, "이상", percent=True) if valid_score(defect) else None
        if not good and not bad:
            return "확신도 기준 기록 없음"
        if policy.get("noPassLine") or isinstance(policy.get("noCutoffReason"), str):
            good = "합격 기준 없음 · 모델이 양품으로 본 사진은 모두 재검"
            return " · ".join([good, f"불량 확신도 {bad} 이상은 불합격 후보, 그 미만은 재검" if bad else "불량 기준 기록 없음",
                               *(["자동 불합격 중지 · 불합격 후보도 재검"] if policy.get("automaticRejectHeld") else [])])
        parts = [f"양품 확신도 {good} 이상은 합격 후보" if good else "양품 기준 기록 없음",
                 f"불량 확신도 {bad} 이상은 불합격 후보" if bad else "불량 기준 기록 없음"]
        if good and bad:
            parts.append("해당 기준 미만은 재검")
        if policy.get("automaticRejectHeld"):
            parts.append("자동 불합격 중지 · 불합격 후보도 재검")
        return " · ".join(parts)
    parts = []
    if policy.get("reviewThreshold") is not None:
        parts.append(f"판정 기준값 {policy['reviewThreshold']:.6g}" if isinstance(policy["reviewThreshold"], (int, float))
                     else f"판정 기준값 {policy['reviewThreshold']}")
    if isinstance(policy.get("defectThreshold"), (int, float)):
        parts.append(f"불량 판정 기준값 {policy['defectThreshold']:.6g}")
    if policy.get("normalLabel"):
        parts.append(f"양품 이름표 ‘{policy['normalLabel']}’")
    return " · ".join(parts) or "기록 없음"


def never_opens(reason, remedy):
    """The held reason with what would open the pass, or None for every reason that evidence can clear.

    Both are stored values. A remedy this version does not know, as a later one may have written, is no remedy here."""
    from .verdict import NO_CUTOFF_FAMILY
    if not isinstance(reason, str) or reason not in NO_CUTOFF_FAMILY:
        return None
    known = isinstance(remedy, str) and remedy in CUTOFF_REMEDY
    line = f"{HELD_REASONS[reason]} {CUTOFF_REMEDY[remedy if known else None]}"
    from .training_options import available
    return line if not known or available("resnet18.a1_in1k") else f"{line} {FILE_FIRST}"


def stored_line(criterion, *, counted=True):
    """``counted``: the needed number of defects stands beside the measured one. No number opens the pass of a model
    without a cutoff."""
    facts = (criterion or {}).get("facts")
    if facts is not None:
        facts = stored_values.evaluation(facts)
    minimum = (criterion or {}).get("minimumDefects") if counted and not release_answers.closed() else None
    answer = release_answers.public((criterion or {}).get("certification") or {})
    notice = answer.get("notice")
    if not counted and answer.get("reason") in ("validation_only", "too_few"):
        from . import designation
        # Additional test photos cannot give this model a pass cutoff.
        notice = designation.VALIDATION_ONLY.strip() if answer["reason"] == "validation_only" else None
    why = " ".join(text for text in (notice, answer.get("basis")) if text)
    if not facts:
        return why or "자동 합격 기준에 쓸 평가 기록이 없습니다."
    # Where the photos show fewer parts, the parts have to reach the minimum (``evidence_units``).
    least = f"최소 {minimum}장" if facts.get("units") is None else f"독립 불량 최소 {minimum}건"
    need = f" · 기준: {least}, 놓친 불량 0장" if minimum is not None else ""
    if stored_values.marks(facts):
        return "저장 평가 수치 기록 없음 · " + stored_values.MESSAGE
    line = f"비교 불량 사진 {facts['defects']:,}장 중 놓친 불량 {facts['missed']:,}장"
    if facts.get("misclassifiedDefects") is not None:
        line = f"불량을 양품으로 오분류 {facts['misclassifiedDefects']:,}장 · " + line
        if minimum is not None:
            need = f" · 기준: {least}, 불량을 양품으로 오분류 0장, 놓친 불량 0장"
    if facts.get("missedLocations") is not None:
        line += f" · 위치를 찾지 못한 불량 사진 {facts['missedLocations']:,}장"
    return line + need + (f" · {why}" if why else "")


def reason_word(criterion):
    """What the reason of a pass criterion is: a criterion that holds the automatic pass gives no exception."""
    return "보류 사유" if (criterion or {}).get("rule") == "held" else "예외 사유"


def exception_rows(policy, criterion, person, held=()):
    """``held``: the reasons of a hold that the page has named already."""
    rows = []
    override = policy.get("autoOkOverride") or {}
    if reason := override.get("writtenReason") or override.get("reason"):
        rows.append(["예외 사유", reason])
    elif (reason := (criterion or {}).get("reason")) and reason not in held:
        rows.append([reason_word(criterion), reason])
    if override.get("actor"):
        rows.append(["예외 승인자", person(override.get("actor"))])
    return rows


def lock_rows(basis):
    """The sentence of the release lock after every reason somebody can act on, once."""
    said = any(release_gate.AUTOMATIC_PASS_MESSAGE in str(value) for _, value in basis)
    return [["이번 버전", release_gate.AUTOMATIC_PASS_MESSAGE]] if release_answers.closed() and not said else []


def basis_tone(status):
    return {"held": "review", "no_evidence": "review", "open": "pass"}.get(status, "fail")


def stored_bar(criterion):
    facts = (criterion or {}).get("facts")
    if facts is not None:
        facts = stored_values.evaluation(facts)
    minimum = (criterion or {}).get("minimumDefects")
    if not facts or not minimum or stored_values.marks(facts):
        return Bar("저장 평가 불량", [], text="기록 없음")
    closed = release_answers.closed()
    if ((criterion or {}).get("certification") or {}).get("reason") == "validation_only":
        return Bar("저장 평가 불량", [], text="검증 사진으로 측정 · 근거 제외")
    if ((criterion or {}).get("certification") or {}).get("reason") == "other_criterion":
        return Bar("저장 평가 불량", [], text="기록 없음")
    defects, missed, units = facts["defects"], facts["missed"], facts.get("units")
    if closed:
        return confirmed_bar("저장 평가 불량", defects, missed, f"사진 {defects:,}장"
                             + (f" · 독립 불량 {units:,}건" if units is not None else ""))
    if units is not None:
        # Parts reach the minimum, and a missed photo is not divided among them: the sentence names it.
        return Bar("저장 평가 불량", [("막은 불량", 0 if missed else units, "pass")], mark=100.0, scale=minimum,
                   text=f"독립 불량 {units:,} / {minimum:,}건" + (f" · 놓친 사진 {missed:,}장" if missed else ""))
    return Bar("저장 평가 불량", [("놓친 불량", missed, "miss"), ("막은 불량", max(0, defects - missed), "pass")],
               text=f"{defects:,} / {minimum:,}장" + (f" · 놓침 {missed:,}" if missed else ""),
               mark=100.0, scale=minimum)


def confirmed_bar(label, defects, missed, text):
    """The defects somebody confirmed, as shares of themselves: no number that would have to be reached."""
    if not defects:
        return Bar(label, [], text=text)
    return Bar(label, [("놓친 불량", missed, "miss"), ("막은 불량", max(0, defects - missed), "pass")], scale=defects,
               text=text + (f" · 놓침 {missed:,}" if missed else ""))


def field_bar(evidence):
    from .field_evidence import REENTRY_REASON
    from .sequential_gate import needed as additional_needed

    if (evidence or {}).get("reason") == REENTRY_REASON:
        # A previous deployment may contribute to the overall bound, never to this new cohort.
        label = "재지정 뒤 불량"
        counts = reentry_counts(evidence.get("reentryEvidence"))
        if not counts:
            return Bar(label, [], text="새 부품 확인 필요")
        good, caught, missed, needed = counts
        if needed is None:
            return confirmed_bar(label, caught + missed, missed, f"부품 {caught + missed:,}개")
        if missed:
            return Bar(label, [], text=f"불량 {caught + missed:,}개 중 놓침 {missed:,}개")
        if not needed:
            return Bar(label, [], text=f"불량 {caught:,}개 · 양품 확인 필요" if not good else "새 부품 확인 필요")
        return Bar(label, [("막은 불량", caught, "pass")], mark=100.0, scale=caught + needed,
                   text=f"{caught:,} / {caught + needed:,}개")

    defects = (evidence or {}).get("independentDefects")
    if defects is None:
        return Bar("현장 확인 불량", [], text="기록 없음")
    missed = evidence.get("independentMisses")
    if missed is None:
        return Bar("현장 확인 불량", [], text=f"부품 {defects:,}개 · 놓친 불량 기록 없음")
    if release_answers.closed():
        return confirmed_bar("현장 확인 불량", defects, missed, f"부품 {defects:,}개")
    needed = evidence.get("additionalZeroMissDefectsNeeded")
    segments = [("놓친 불량", missed, "miss"), ("막은 불량", max(0, defects - missed), "pass")]
    if needed is None:
        return Bar("현장 확인 불량", [], text=f"부품 {defects:,}개 · 다른 보류 조건으로 필요 수 미표시")
    required = defects + needed
    if needed == 0:
        # The field gate reports the *remaining* count. Once the target has been
        # met, recover its minimum for this many observed misses from the same rule.
        target = evidence.get("missRateTarget")
        if not target or not 0 < target < 1:
            return Bar("현장 확인 불량", [], text=f"부품 {defects:,}개 · 필요 수 기록 없음")
        required = missed + additional_needed(missed, missed, target)
    return Bar("현장 확인 불량", segments, mark=100.0, scale=max(required, 1),
               text=f"{defects:,} / {required:,}개" + (f" · 놓침 {missed:,}" if missed else ""))


def evidence_chart(criterion, evidence, *, reevaluated=False):
    stored = Bar("저장 평가 불량", [], text="다시 평가 · 근거 제외") if reevaluated else stored_bar(criterion)
    bars = [stored, field_bar(evidence)]
    if release_answers.closed():
        return Chart("확인한 불량과 놓친 불량", "확인한 불량 중 비율 (%)", "", bars, percent_axis=True,
                     legend=legend(("막은 불량", "pass"), ("놓친 불량", "miss")),
                     note="저장 평가는 불량 사진, 현장 확인은 불량 부품으로 셉니다.")
    return Chart("자동 합격 근거의 충족 정도", "자동 합격에 필요한 수 대비 (%)", "", bars, percent_axis=True,
                 legend=legend(("막은 불량", "pass"), ("놓친 불량", "miss"), ("필요한 수 (100%)", "mark")),
                 note="저장 평가는 불량 사진, 현장 확인은 불량 부품으로 셉니다. 자동 합격 여부는 위의 근거와 예외 허용 여부를 확인하십시오.")


def region_label(region):
    from . import inspection_region
    rule = inspection_region.record(region)
    if not rule["revision"]:
        return "사진 전체"
    scope = "사진 전체" if rule["whole"] else "가림 적용" if rule["masked"] else "재검 영역 적용"
    return f"판 {rule['revision']} · {scope}"


def scored_region_label(stamp):
    """The region one photo was judged under. A photo judged on its whole keeps no stamp."""
    if stamp is None or stamp == {}:
        return "사진 전체"
    if not isinstance(stamp, dict):  # also an empty text or list: damaged, and not "nothing kept"
        return "확인 불가"
    return f"판 {stamp['revision']}" if stamp.get("revision") is not None else "영역 적용"


def outlived_region(spec, state):
    """What a reader must know when the passes of an inspection are none under the region in force."""
    from . import inspection_region
    now = region_label(state.get(inspection_region.KEY))
    history = release_answers.said(" 검사 당시의 자동 합격은 이 보고서에서 재검으로 표시하고, 당시 판정은 따로 적습니다.", "")
    if inspection_region.hidden(state):
        from .evidence_outlook import CLOSED_BECAUSE
        return f"{now} · {CLOSED_BECAUSE['inspection_region_hidden']}{history}"
    judged = (spec.get("policyState") or {}).get(inspection_region.KEY)
    if inspection_region.digest_of(judged) != inspection_region.digest_of(state.get(inspection_region.KEY)):
        return f"{now} · 검사 뒤 영역이 바뀌었습니다.{history}"
    return None


def changed_region(saved, live, held, summary=None, work=None):
    status = "평가 전" if held else "별도 평가 완료"
    if summary:
        status = f"별도 평가 {summary['evaluated']:,} / {summary['originalTotal']:,}장"
        for key, label in (("missed", "놓친 불량"), ("falseRejects", "과검출")):
            if summary.get(key) is not None:
                status += f" · {label} {summary[key]:,}장"
        if work and work["review"] is not None:
            status += f" · {review_counts.work_text(work)}"
    return (f"학습 당시 {region_label(saved)} → 현재 {region_label(live)} ({status}). "
            "이 보고서는 학습 당시 검사 영역의 점수를 사용합니다.")


def model_status(policy, evidence, active):
    if policy.get("trainingNotice"):
        return "held", policy["trainingNotice"]
    if policy.get("regionHold") == "inspection_region_hidden":
        return "held", "가린 곳이 있는 프로젝트라 합격 후보를 모두 재검으로 보냅니다."
    if policy.get("regionHold") == "inspection_region_normal_changed":
        return "held", "영역 평가 이후 양품 이름표가 바뀌었습니다. 현재 기준으로 다시 평가하십시오."
    if policy.get("regionHold") == "inspection_region_missed":
        return "held", "현재 검사 영역에서 불량을 놓쳤습니다. 놓친 사진의 이름표와 검사 영역을 확인하십시오."
    if policy.get("regionHold") == "inspection_region_incomplete":
        return "held", "현재 검사 영역에서 시험 사진 전체의 놓침 여부를 확인하지 못했습니다."
    if policy.get("regionMismatch") == "held":
        return "held", "현재 검사 영역에서 다시 평가하거나 다시 학습해야 합니다."
    if policy.get("everyPhotoAsked"):
        return "held", HELD_REASONS[policy["everyPhotoAsked"]]
    if not active:
        return "held", "운영 모델이 아닙니다. 이 모델로 검사하면 합격 후보를 모두 재검으로 보냅니다."
    status = (evidence or {}).get("status")
    if policy.get("automaticPassSuspended") is True:
        status = "held"
    elif policy.get("automaticPassSuspended") is False and (policy.get("autoOkOverride") or
             (stored_values.pass_criterion(policy) or {}).get("rule") == "manager_exception"):
        status = "manager_release"
    elif status in (None, "no_evidence"):
        status = {False: "open", True: "held"}.get(policy.get("automaticPassSuspended"), "no_evidence")
    return status, None


def status_text(status):
    return {"held": "보류 — 모델이 합격으로 본 사진도 사람이 확인합니다.",
            "open": "허용 — 모델이 합격으로 본 사진을 사람 확인 없이 합격으로 처리합니다. 무작위 표본 확인은 계속합니다.",
            "manager_release": PASS_STATUS["manager_release"], "unverified_pass": PASS_STATUS["unverified_pass"],
            "no_evidence": PASS_STATUS["no_evidence"]}[status]


def numbered(name, model_id):
    from .display_names import model_number
    number = model_number(model_id)
    name = name or "모델 이름 기록 없음"
    return f"{name} · 번호 {number}" if number else name


def operating_text(project, current, model_id, person, zone):
    from .display_names import local_timestamp, model_reference
    active = current.get("activeModelId")
    history = [h for h in current.get("designationHistory") or [] if h.get("modelId") == model_id]
    if active == model_id:
        text = "이 모델이 현재 운영 모델입니다."
        if history:
            last = history[-1]
            text += f" 지정 {person(last.get('actor')) or '기록 없음'}, {local_timestamp(last.get('at'), zone)}"
            if last.get("reason"):
                text += f", 사유: {last['reason']}"
            if not text.rstrip().endswith((".", "?", "!", "。", "！", "？")):
                text += "."
        return text, True
    if not active:
        return "운영 모델이 아닙니다. 지정된 운영 모델이 없습니다.", False
    try:
        name = model_reference(project, active, zone=zone)
    except Exception:  # noqa: BLE001 - a removed model still has an id to show
        name = "기록 없음"
    return f"운영 모델이 아닙니다. 현재 운영 모델은 {numbered(name, active)}입니다.", False


def sent_name(work=None):
    """What the bars by truth call the photos that go to a person: 재검 only where no held pass candidate is among them."""
    return review_counts.work_figure(work or review_counts.UNKNOWN)[0]


def verdict_bar(label, verdicts, defect_row, *, limited=False, sent=review_counts.NAMES["all"]):
    segments = []
    for key, name, tone in VERDICT_SEGMENTS:
        count = sum(v == key for v in verdicts)
        if defect_row and key == "OK" and (count or not limited):
            name, tone = "놓친 불량 (합격)", "miss"
        elif key == "REVIEW":
            name = sent
        segments.append((name, count, tone))
    return Bar(label, segments, text=f"{len(verdicts):,}장")


def model_facts(project, model_id, entry, current, person, zone, generated, sources, total, rule, *, sorting=False):
    from .display_names import local_timestamp, model_reference, task_title
    from datetime import datetime, timezone
    created = entry.get("created_at")
    created_text = local_timestamp(datetime.fromtimestamp(created, timezone.utc), zone) if created else "기록 없음"
    operating, active = operating_text(project, current, model_id, person, zone)
    splits = entry.get("splitCounts") or {}
    task = "종류 분류" if sorting else task_title(project)
    model = model_reference(project, model_id, entry=entry, zone=zone)
    scope = f"{sources} {number(total)}장" if total is not None else f"{sources} · 장수 미측정"
    if splits:
        parts = [f"{label} {number(splits.get(key))}장" if splits.get(key) is not None else f"{label} 미측정"
                 for key, label in SPLIT_NAMES.items()]
        scope += " (" + " · ".join(parts) + ")"
    facts = [
        ["대상", f"{project['name']} · {task} · {numbered(model, model_id)}"],
        ["기간", f"모델 생성 {created_text} ~ 보고서 생성 {generated}"],
        ["운영 모델", operating],
        rule,
        ["집계 근거", scope],
    ]
    return facts, active


def classification_kpis(kpis, facts):
    """Keep the raw count and the saved criterion together, on the same cohort."""
    errors = facts.get("misclassifiedDefects")
    if errors is None or not facts.get("defects"):
        return kpis
    detail = f"{SPLIT_NAMES.get(facts.get('split'), '평가')} 불량 사진 {facts['defects']:,}장 중 · 재검 포함"
    raw = Kpi("불량을 양품으로 오분류", f"{errors:,}장", detail, "fail" if errors else "muted")
    missed = kpis[0]
    if errors and facts.get("missed") == 0:
        missed = Kpi(missed.label, missed.value, "저장한 판정 기준에 따라 오분류한 불량을 모두 재검으로 보냅니다.", "review")
    return [raw, missed, *kpis[1:]]


def scoped_kpis(kpis, policy):
    """Keep the cohort attached to every figure, including the first sheet and the printed cover."""
    if policy.get("regionMismatch"):
        return [Kpi(f"이전 영역 · {k.label}", k.value, k.detail, "muted" if k.tone == "pass" else k.tone)
                for k in kpis]
    if evaluation := policy.get("regionEvaluation"):
        missed = evaluation.get("missed")
        measured = f"{missed:,}장" if missed is not None else "미측정"
        index = 1 if kpis[0].label == "불량을 양품으로 오분류" else 0
        detail = f"시험 사진 {evaluation['evaluated']:,} / {evaluation['originalTotal']:,}장 · 학습 당시 {kpis[index].value}"
        current = Kpi("재평가 · 놓친 불량", measured, detail, "fail" if missed else "muted")
        return [current if i == index else Kpi(f"학습 당시 이름표 · {k.label}", k.value, k.detail, k.tone)
                for i, k in enumerate(kpis)]
    return kpis


def anomaly_overcalls(result, entry, rows):
    """Count good photos at or above the saved test cutoff, independently of operating holds."""
    from .report_sorting import valid_score

    threshold = result.get("threshold")
    split = result.get("split") or "test"
    expected = (entry.get("splitCounts") or {}).get(split)
    facts = result.get("evaluationFacts") or {}
    if not valid_score(threshold) or not rows or expected is not None and expected != len(rows):
        return None
    if facts and (facts.get("split") != split or facts.get("total") != len(rows)):
        return None
    if any(type(r.get("defective")) is not bool for r in rows):
        return None
    goods = [r for r in rows if not r["defective"]]
    if not goods or (facts and facts.get("defects") != len(rows) - len(goods)):
        return None
    if any(not valid_score(r.get("score"))
           or r.get("verdictAtThreshold") != ("NG" if r["score"] >= threshold else "OK") for r in goods):
        return None
    count = sum(r["verdictAtThreshold"] == "NG" for r in goods)
    return count if facts.get("overcalls", count) == count else None


def deletion_facts(entry, zone):
    from .display_names import local_timestamp
    return [["모델 삭제 시각", local_timestamp(entry["deletedAt"], zone)],
            ["사용 제한", "삭제한 모델의 평가 기록입니다. 현재 검사나 출하 판정의 근거로 쓰지 마십시오."]]


def retained_scope(result):
    """Use the saved cohort, never the number of rows left after file removal or the training allocation."""
    facts = result.get("evaluationFacts") or {}
    split = result.get("split") or ("test" if result.get("independent") else None)
    source = facts.get("split") or split
    total = facts.get("total")
    if total is None and source == split:
        total = result.get("total")
        if total is None:
            total = result.get("totalPhotos")
    if type(total) is not int or total < 0:
        total = None
    return source, total


def retained_overcalls(result, limited):
    total = retained_scope(result)[1]
    recorded = result.get("evaluationFacts") or {}
    defects = recorded.get("defects")
    overcalls = recorded.get("overcalls")
    known = (not limited and type(defects) is int and total is not None and 0 <= defects < total
             and type(overcalls) is int and 0 <= overcalls <= total - defects)
    return overcalls if known else None


def retained_cover(project, model_id, entry, result, current, person, zone, generated, document, title, sources,
                   missed_value=None, missed_note=None, limited=False, *, categories=None):
    total = retained_scope(result)[1]
    count = "미측정" if total is None else f"{total:,}장"
    recorded = result.get("evaluationFacts") or {}
    defects = recorded.get("defects")
    overcalls = retained_overcalls(result, limited)
    if categories is not None:
        correct, wrong = categories
        from .report_sorting import match_counts, match_share, photos
        share = match_share(result, correct, total)
        kpis = [
            Kpi("평가 사진", count, sources),
            Kpi("맞게 분류", photos(correct), "모델 분류와 정답이 같은 사진"),
            Kpi("다르게 분류", photos(wrong), "모델 분류와 정답이 다른 사진", "fail" if wrong else "muted"),
            Kpi("일치율", share, "평가 사진 중 맞게 분류한 비율") if share else
            Kpi("정답과 일치", match_counts(correct, total), "비율은 시험 사진이 20장 이상일 때만 적습니다."),
        ]
    else:
        kpis = [
            Kpi("놓친 불량", missed_value, missed_note, "fail" if not limited and recorded.get("missed") else "muted"),
            Kpi(review_counts.NAMES["all"], "미측정", "삭제한 모델은 운영 판정 불가"),
            Kpi("과검출", f"{overcalls:,}장" if overcalls is not None else "미측정", "저장 평가에서 불량으로 본 양품"),
            Kpi("평가 사진", count, sources),
        ]
        kpis = classification_kpis(kpis, recorded)
    facts, _ = model_facts(project, model_id, entry, current, person, zone, generated, sources, total,
                           ["판정 기준", "삭제 전 저장한 평가입니다. 현재 기준으로 다시 계산하지 않습니다."])
    if categories is not None or result.get("confusion"):
        first = Chart("정답 종류별 분류 결과", "사진 수 (장)", "장", class_bars(result),
                      legend=legend(("맞게 분류", "accent"), ("다르게 분류", "fail")),
                      note="삭제 전에 저장한 정답 종류별 분류 결과입니다.")
    else:
        bars = []
        if not limited and defects is not None:
            bars.append(Bar("불량 사진", [("불량 사진", defects, "accent")], text=f"{defects:,}장"))
            if defects and recorded.get("missed") is not None:
                missed = recorded["missed"]
                bars.append(Bar("놓친 불량", [("놓친 불량", missed, "miss")], text=f"{missed:,}장"))
        first = Chart("저장 평가의 불량 사진", "사진 수 (장)", "장", bars or [Bar("불량 사진", [], text="미측정")],
                      note="놓친 불량은 불량 사진에 포함됩니다.")
    splits = entry.get("splitCounts") or {}
    assigned = [Bar(name, [(name, splits[key], "accent")], text=f"{splits[key]:,}장") if splits.get(key) is not None
                else Bar(name, [], text="기록 없음") for key, name in SPLIT_NAMES.items()]
    second = Chart("학습 당시 사진 배정", "사진 수 (장)", "장", assigned,
                   note="사진을 나눴을 때의 장수입니다. 실제 평가 장수와 다를 수 있습니다.")
    notes = []
    if "검증" in sources:
        notes.append("모델 선택에도 쓴 검증 사진의 수치이므로 실제보다 좋게 보일 수 있습니다.")
    if result.get("stale"):
        notes.append("저장한 평가 뒤에 학습 데이터가 바뀌었습니다.")
    cover = Cover(title=title, document=document, generated=generated, kpis=kpis, facts=facts,
                  basis_status="삭제한 모델 · 분류 기록" if categories is not None else "삭제한 모델 · 자동 합격 불가",
                  basis=deletion_facts(entry, zone), deleted=True, sorting=categories is not None,
                  charts=[first, second], notes=notes)
    return report_first_page.of_training_time(cover, result.get("sinceTraining"))


def evaluated_photos(result, rows):
    """How many photos the evaluation had: the card and the table say the same. The rows that can still be read of a
    damaged evaluation are not that number."""
    total = result.get("total", result.get("totalPhotos"))
    if total is None and "training" not in (result.get("unreadResults") or ()):
        total = len(rows)
    return total


def model_cover(*, project, model_id, entry, result, rows, policy, policy_known, sources, generated, document,
                person, zone, current, title, learned=None, evaluated=None):
    """``learned``: why this model passes nothing whatever its figures are, when its training photos are the reason.
    ``evaluated``: the photos behind the figures where their ``rows`` are not given."""
    total = len(rows) if evaluated is None else evaluated
    defects = [r for r in rows if r.get("defective") is True]
    goods = [r for r in rows if r.get("defective") is False]
    rejected = sum(r["verdict"] == "NG" for r in goods)
    known = policy_known and bool(defects or goods)
    # The headline count every screen shows: defective photos the model would pass (before the hold).
    facts = result.get("evaluationFacts") or {}
    from .localization_gate import incomplete
    limited = project.get("task") == "detection" and (incomplete(result) or any(r.get("truncated") for r in rows))
    if limited:
        known = False
        missed_value, missed_tone = "미측정", "review"
        missed_note = "박스 수 한도를 넘은 사진이 있어 평가를 완료하지 못했습니다."
    elif result.get("unreadResults"):
        known = False
        missed_value, missed_tone = "알 수 없음", "review"
        missed_note = "저장된 평가 결과에 읽을 수 없는 부분이 있습니다."
        policy_known = policy_known and "training" not in result["unreadResults"]  # The rows are not all.
    elif facts.get("defects") == 0 or (not facts and known and not defects):
        missed_value = "미측정"
        missed_note = "불량 사진이 없어 놓친 불량을 확인할 수 없습니다."
        missed_tone = "muted"
    elif facts:
        missed_value = f"{facts['missed']:,}장"
        missed_note = (f"{SPLIT_NAMES.get(facts.get('split'), '평가')} 불량 사진 {facts['defects']:,}장 중 · "
                       + ("모델이 양품으로 본 사진 · 합격 기준 없음" if policy.get("noPassLine") else
                          "저장 평가 기준 · 보류 전" if "savedNormalLabel" in policy
                          else "자동 합격 보류 전 판정"))
        missed_tone = "fail" if facts["missed"] else "pass"
    else:
        missed = sum(r.get("verdictAtThreshold", r["verdict"]) == "OK" for r in defects)
        missed_value = f"{missed:,}장" if known else "미측정"
        missed_note = (f"불량 사진 {len(defects):,}장 중 · 자동 합격 보류 전 판정" if known
                       else "판정을 계산할 근거가 부족합니다")
        missed_tone = ("fail" if missed else "pass") if known else "review"
    if entry.get("deletedAt"):
        return retained_cover(project, model_id, entry, result, current, person, zone, generated, document, title,
                              sources, missed_value, missed_note, limited)
    if result.get("unreadResults"):
        total = evaluated_photos(result, rows)
    overcall_value = f"{rejected:,}장" if known and goods else "미측정"
    overcall_note = "양품을 불합격으로 판정한 사진"
    if project.get("task") == "anomaly":
        count = anomaly_overcalls(result, entry, rows)
        overcall_note = f"시험 기준 이상인 양품 · 운영 불합격 판정 {overcall_value}"
        overcall_value = f"{count:,}장" if count is not None else "미측정"
    kpis = [
        Kpi("놓친 불량", missed_value, missed_note, missed_tone),
        model_review_kpi(photo_work(project.get("task"), rows, policy), total) if policy_known else
        Kpi(review_counts.NAMES["all"], "미측정", "판정 근거 부족", "review"),
        Kpi("과검출", overcall_value, overcall_note, "muted"),
        Kpi("평가 사진", f"{total:,}장" if total is not None else "알 수 없음", sources, "muted"),
    ]
    kpis = classification_kpis(kpis, facts)
    facts, active = model_facts(project, model_id, entry, current, person, zone, generated, sources, total,
                                ["판정 기준", thresholds(policy, project.get("task"))])
    if use := result.get("modelUse"):
        facts.insert(0, ["모델 평가", f"{use['sentence']} {use['action']}"])
        if use["bound"]:
            facts.insert(1, ["놓침 상한", use["bound"]])
    if "savedNormalLabel" in policy:
        trained = policy["savedNormalLabel"] or "지정 안 함"
        facts.insert(-1, ["양품 이름표", f"저장 평가 ‘{trained}’ · 운영 판정 ‘{policy['normalLabel']}’"])
    if "savedThreshold" in policy:
        from .report_sorting import confidence
        facts.insert(-1, ["학습 당시 기준", f"학습 당시 불합격 기준 {confidence(policy['savedThreshold'])} · "
                         "위 판정 기준은 보고서 생성 시점의 값입니다."])
    if policy.get("regionNotice"):
        facts.append(["검사 영역", policy["regionNotice"]])
    trial = bool(policy.get("trainingNotice"))
    evidence = result.get("operatingEvidence") or {}
    criterion = stored_values.pass_criterion(policy) or stored_values.pass_criterion(evidence)
    status, reason = model_status(policy, evidence, active)
    closed = never_opens(evidence.get("reason") or policy.get("fieldReason"), evidence.get("remedy"))
    basis = []
    if criterion and active:
        basis.append(["적용 규칙", RULE_LABELS.get(criterion.get("rule"), "기록 없음")])
    reevaluated = bool(entry.get("evaluations") or policy.get("regionEvaluation")) and not (criterion or {}).get("facts")
    from .designation import REEVALUATED
    stored = (REEVALUATED if entry.get("evaluations") and not (criterion or {}).get("facts") else
              "다시 평가한 결과만으로는 현재 영역의 자동 합격 기준을 충족할 수 없습니다."
              if reevaluated else stored_line(criterion, counted=not closed))
    basis.append(["저장 평가", stored])
    if evidence.get("independentDefects") is not None and not closed:
        target = evidence.get("missRateTarget")
        if evidence["independentDefects"] == 0:
            line = "확인한 불량 부품 0개 · 놓친 불량 미측정"
        elif evidence.get("missedRecords") is not None:
            missed = evidence["missedRecords"] + (evidence.get("missedRecordsOfOtherRules") or 0)
            line = f"막은 불량 부품 {evidence.get('caughtParts') or 0:,}개 · 놓친 불량 검사 기록 {missed:,}건"
            if unknown := evidence.get("missUnknownRecords"):
                line += f" · 놓쳤는지 확인할 수 없는 기록 {unknown:,}건"
        elif evidence.get("independentMisses") is None:
            line = f"확인한 불량 부품 {evidence['independentDefects']:,}개 · 놓친 불량 기록 없음"
        else:
            line = (f"확인한 불량 부품 {evidence['independentDefects']:,}개 중 놓친 불량 "
                    f"{evidence.get('independentMisses') or 0:,}개")
        if target is not None:
            line += f" · 불량을 놓치는 비율 목표 {target * 100:g}%"
        if evidence.get("missRateUpper95") is not None:
            # Match the conservative upper bound in the result and pass evidence panels.
            upper = math.ceil(evidence["missRateUpper95"] * 1000 - 1e-9) / 10
            line += f" · 놓칠 수 있는 비율의 상한(95% 신뢰수준) {upper:.1f}%"
        basis.append(["현장 확인", line])
    if status == "held":
        why = (" ".join(filter(None, (reason, learned, closed)))
               or (evidence.get("passLine") or {}).get("advice") or held_reason(evidence.get("reason") or policy.get("fieldReason"),
                              evidence.get("reentryEvidence") or policy.get("reentryEvidence"))
               or ("저장 평가 기준을 충족하지 못했습니다." if (criterion or {}).get("rule") == "held" else "근거가 부족합니다."))
        basis.append(["보류 사유", why])
    basis.extend(exception_rows(policy, criterion if active else None, person,
                                [value for name, value in basis if name == "보류 사유"]))
    basis.extend(lock_rows(basis))
    sent = sent_name(photo_work(project.get("task"), rows, policy) if policy_known else None)
    bars = [verdict_bar("양품 사진", [r["verdict"] for r in goods], False, sent=sent),
            verdict_bar("불량 사진", [r["verdict"] for r in defects], True, limited=limited, sent=sent)]
    if defects or goods:
        if policy.get("regionMismatch"):
            chart_title = "이전 검사 영역의 판정 구성" + (" · 비운영 검사" if trial else "")
        elif policy.get("regionEvaluation"):
            chart_title = "학습 당시 이름표별 판정 구성" + (" · 비운영 검사" if trial else "")
        elif trial:
            # A trial inspection is a deployment restriction, not evidence of a held-out test set.
            scope = "검증" if result.get("usedForSelection") else SPLIT_NAMES.get(result.get("split"), "평가")
            chart_title = f"{scope} 사진의 정답별 판정 · 비운영 검사"
        else:
            chart_title = MODEL_CHART
        first = Chart(chart_title, "사진 수 (장)", "장", bars,
                      legend=legend(("합격", "pass"), (sent, "review"), ("불합격", "fail"),
                                    ("놓친 불량 (합격)", "miss"), ("판정 없음", "none"),
                                    present={"pass", "review", "fail", "miss"} | present_tones(bars)),
                      note=("박스 수가 한도를 넘은 사진은 재검으로 집계합니다. 전체 놓친 불량은 미측정입니다." if limited
                            else "불량 사진 막대의 진한 빨강이 합격으로 빠져나간 불량입니다."))
    else:
        bars = class_bars(result)
        first = Chart("정답 종류별 분류 결과", "사진 수 (장)", "장", bars,
                      legend=legend(("맞게 분류", "accent"), ("다르게 분류", "fail")),
                      note=("양품 이름표가 학습 당시와 달라" if policy.get("everyPhotoAsked") == "normal_label_changed" else "양품 이름표가 없어")
                      + " 정답 종류별 분류 결과를 그렸습니다." if any(bar.segments for bar in bars) else "분류 결과 기록이 없습니다.")
    notes = [f"{LEARNED}: {learned}"] if learned else []
    if not policy_known:
        notes.append("양품 이름표 또는 사진별 판정 근거가 부족해 운영 판정 수를 미측정으로 표시했습니다.")
    if result.get("stale"):
        notes.append("평가 뒤 학습 데이터가 바뀌었습니다. 최신 데이터로 다시 평가한 결과가 아닙니다.")
    if "검증" in sources and "분리" not in sources:
        notes.append("모델 선택에도 쓴 검증 사진의 수치이므로 실제보다 좋게 보일 수 있습니다.")
    status_line = "비운영 검사 · 현장 판정 아님 — 운영 모델로 지정할 수 없습니다." if trial else status_text(status)
    cover = Cover(title=title, document=document, generated=generated, kpis=scoped_kpis(kpis, policy),
                  facts=facts, trial=trial, basis_status=status_line, basis=basis,
                  charts=[first] if closed else [first, evidence_chart(criterion, evidence, reevaluated=reevaluated)],
                  notes=notes, tone=basis_tone(status))
    return report_first_page.of_training_time(cover, result.get("sinceTraining"))


def class_bars(result):
    matrix = result.get("confusion") or {}
    bars = []
    for i, (name, cells) in enumerate(zip(matrix.get("labels") or [], matrix.get("cells") or [])):
        right = cells[i] if i < len(cells) else 0
        bars.append(Bar(str(name), [("맞게 분류", right, "accent"), ("다르게 분류", sum(cells) - right, "fail")],
                        text=f"{right:,} / {sum(cells):,}장"))
    return bars[:6] or [Bar("평가 사진", [], text="기록 없음")]


def opposing_passes(photos):
    return [p["id"] for p in photos if p["processed"] and p["automatic"] == "NG"
            and p["final"] == "OK" and p["override"] == "OK"]


def inspection_cover(*, project, spec, entry, photos, reviewers, started, ended, generated, document, person,
                     zone, current, title, switches=0, returned=None):
    """photos: dicts with automatic, first (what the inspection did with it), final, override (human decision or
    None) and processed. A photo without a result keeps no verdict here, not even one from an earlier inspection.
    ``returned``: how many passes of this inspection are re-check now, and how many other photos wait for a person again
    (``report_first_page.TakenBack``)."""
    from .display_names import inspection_model_name, model_reference, task_title
    total = len(photos)
    sorting = spec.get("mode") == "sorting"
    model_id = spec.get("modelId")
    model = inspection_model_name(spec, zone, entry)
    if not model:
        try:
            model = model_reference(project, model_id, entry=entry, zone=zone) if entry else "기록 없음"
        except Exception:  # noqa: BLE001 - the model may have been deleted since this run
            model = "기록 없음"
    model = numbered(model, model_id)
    if spec.get("trial"):
        title = "비운영 검사 보고서 · 현장 판정 아님"
        operating = f"{model} — 운영 모델이 아닙니다. 사람이 확정한 결과도 현장 판정이나 자동 합격 근거로 사용하지 마십시오."
    else:
        operating = model if switches else f"{model} — 검사를 접수할 때의 운영 모델입니다."
        if current.get("activeModelId") and current.get("activeModelId") != model_id:
            operating += " 지금은 다른 모델이 운영 모델입니다."
    # The saved name carries the server's local time; the period below is in the reader's zone, so name it there too.
    if spec.get("createdAt") and zone is not None:
        from .display_names import run_name
        source = run_name(spec, zone)
    else:
        source = spec.get("displayName") or ("실시간 검사" if spec.get("watch") else "사진 업로드 검사")
    task_name = "종류 분류" if sorting else task_title(project)
    scope = "마지막 구간 " if switches else ""
    intake = "" if switches else " (검사 접수 때 저장한 값)"
    facts = [
        ["대상", f"{project['name']} · {task_name} · {source} · 사진 {total:,}장"],
        ["기간", report_first_page.in_zone(f"{started or '기록 없음'} ~ {ended or '기록 없음'}", zone)],
        ["시험 모델" if spec.get("trial") else scope + "운영 모델", operating],
        [scope + "판정 기준", thresholds(spec.get("policy") or {}, project.get("task")) + intake],
        ["검토자", ", ".join(reviewers) or "없음"],
    ]
    if switches:
        facts.append(["검사 기준 변경", f"{switches:,}회 · 집계는 모든 구간을 포함합니다. 사진 번호별로 ‘검사 기준 변경 기록’을 확인하십시오."])
    if region := (spec.get("policyState") or {}).get("inspectionRegion"):
        facts.append([scope + "검사 영역", region_label(region)])
    policy = spec.get("policy") or {}
    if sorting:
        from . import report_sorting
        facts[3] = [scope + "재검 기준", report_sorting.threshold(policy) + intake]
        return report_sorting.inspection_cover(spec=spec, photos=photos, facts=facts, title=title,
                                               document=document, generated=generated)
    processed = sum(p["processed"] for p in photos)
    unprocessed = total - processed
    photos = [p if p["processed"] else dict(p, automatic=None, first=None, final=None, override=None) for p in photos]
    # Both charts follow the verdict at intake, as does the review rate. A held
    # candidate went to review even when the model itself said OK.
    auto = [p.get("first", p["automatic"]) for p in photos]
    final = [p["final"] for p in photos]
    auto_passes = [p for p in photos if p.get("first", p["automatic"]) == "OK"]
    misses = sum(p["final"] == "NG" for p in auto_passes)
    opposing = opposing_passes(photos)
    if not spec.get("trial"):
        held = sum(bool(p.get("heldMiss")) for p in photos)
        # What the table of the kinds shows as the good label turned to a reject. A signing person reads it here.
        called = sum(bool(p.get("calledGood")) for p in photos)
        without = isinstance(policy.get("noCutoffReason"), str)
        text = (f"합격 기준이 없는 모델이어서 합격 후보를 내지 않았습니다. {CALLED_GOOD} {called:,}장" if without else
                f"모델 판단대로였다면 놓쳤을 불량 {held:,}장")
        if called != held and not without:
            text += f" · {CALLED_GOOD} {called:,}장. 수가 다른 것은 합격 후보 기준에 못 미쳐 재검으로 보낸 사진과 표본 확인 때문입니다."
        facts.append(["합격 보류", text])
    if opposing:
        facts.append(["모델 판단과 다르게 합격", "사진 번호 " + ", ".join(map(str, opposing[:12]))
                      + (" 외 · 전체 번호는 ‘모델 판단과 다르게 합격한 사진’에서 확인하십시오." if len(opposing) > 12 else "")])
    counted = review_counts.inspected((p.get("first", p["automatic"]), p["final"], p["processed"]) for p in photos)
    sent, pending = counted["sent"], counted["waiting"]
    unseen = sum(p["final"] == "OK" and not p["override"] for p in auto_passes)
    kpis = [
        Kpi("놓친 불량 정정", f"{misses:,}장" if auto_passes else "자동 합격 없음", "자동 합격을 사람이 불합격으로 고친 사진", "fail" if misses else "muted"),
        Kpi("재검률", percent(sent, processed),
            f"자동 판정 재검 {sent:,}장 / 처리 {processed:,}장 · 확인 대기 {pending:,}장", "review"),
        Kpi("모델 판단과 다르게 합격", f"{len(opposing):,}장", "모델이 불합격으로 본 사진을 사람이 합격으로 판정", "muted"),
        Kpi("확인 없이 자동 합격", f"{unseen:,}장", "사람이 보지 않은 사진의 불량 여부는 알 수 없습니다", "muted"),
    ]
    criterion = stored_values.pass_criterion(policy)
    suspended = policy.get("automaticPassSuspended")
    status = "held" if spec.get("trial") or suspended is True else "open" if suspended is False else "no_evidence"
    if stored_values.marks(spec):
        status = "held"
    if status == "open" and (policy.get("autoOkOverride") or (criterion or {}).get("rule") == "manager_exception"):
        status = "manager_release"
    when = "마지막 구간을 시작할 때의 기준입니다." if switches else "접수 시점의 기준입니다."
    basis = [["적용 시점", when + " 자동 합격과 표본 확인에는 각 사진을 판정할 당시의 설정을 적용합니다."]]
    if stored_values.marks(spec):
        basis.append(["보류 사유", stored_values.MESSAGE])
    if criterion:
        basis.append(["적용 규칙", RULE_LABELS.get(criterion.get("rule"), "기록 없음")])
    closed = never_opens(policy.get("noCutoffReason"), policy.get("cutoffRemedy"))
    basis.append(["저장 평가", stored_line(criterion, counted=not closed)])
    if closed:
        basis.append(["보류 사유", closed])
    elif policy.get("noCutoffReason") == "no_training_pass_cutoff":
        basis.append(["보류 사유", HELD_REASONS["no_training_pass_cutoff"]])
    elif policy.get("verified") is not None or policy.get("fieldReason"):
        basis.append(["현장 확인", "불량을 놓치는 비율 목표 충족" if policy.get("verified") else
                      (held_reason(policy.get("fieldReason"), policy.get("reentryEvidence")) or "불량을 놓치는 비율 목표 미충족")])
    if policy.get("missRateTarget") is not None:
        basis.append(["불량을 놓치는 비율 목표", f"{policy['missRateTarget'] * 100:g}%"])
    basis.extend(exception_rows(policy, criterion, person))
    basis.extend(lock_rows(basis))
    first_bars = []
    for label, values in (("자동 판정", auto), ("현재 판정", final)):
        first_bars.append(Bar(label, [(name, sum(v == key for v in values), tone)
                                      for key, name, tone in VERDICT_SEGMENTS[:3]]
                              + [("미처리", sum(v not in ("OK", "NG", "REVIEW") for v in values), "none")],
                              text=f"{len(values):,}장"))
    held_review = [p for p, first in zip(photos, auto) if first == "REVIEW"]
    reversed_rejects = sum(first == "NG" and p["override"] == p["final"] == "OK"
                           for p, first in zip(photos, auto))
    second_bars = [
        Bar("확인 후 유지", [("자동 판정 유지", sum(bool(p["override"]) and p["override"] == first == p["final"]
                                              for p, first in zip(photos, auto)), "accent")]),
        *([Bar("놓친 불량 정정", [("자동 합격 → 불합격", misses, "miss")])] if auto_passes else []),
        Bar("불합격 → 합격", [("자동 불합격 → 합격", reversed_rejects, "muted")]),
        Bar("재검 → 합격", [("재검 → 합격", sum(p["final"] == "OK" for p in held_review), "pass")]),
        Bar("재검 → 불합격", [("재검 → 불합격", sum(p["final"] == "NG" for p in held_review), "fail")]),
        Bar("확인 대기", [("확인 대기", pending, "review")]),
        Bar("확인 없이 합격", [("확인 없이 자동 합격", unseen, "none")]),
    ]
    charts = [
        Chart("자동 판정과 현재 판정의 구성", "사진 수 (장)", "장", first_bars,
              legend=legend(("합격", "pass"), ("재검", "review"), ("불합격", "fail"), ("미처리", "none"))),
        Chart("사람 확인 결과", "사진 수 (장)", "장", second_bars,
              legend=[(bar.label, tone) for bar in second_bars for _, count, tone in bar.segments if count],
              note="자동 판정과 사람이 확정한 판정을 비교합니다. 전체 사진에 독립 정답은 없습니다."),
    ]
    notes = (["시험 결과로 부품의 출하 여부를 결정하지 마십시오. 이 검사에는 독립 정답이 없습니다."]
             if spec.get("trial") else ["현장 검사에는 독립 정답이 없습니다. 놓친 불량 정정은 사람이 본 사진에서만 셀 수 있습니다."])
    notes.append("‘현재 판정’은 이 보고서를 만든 시각의 판정입니다. 그 뒤에 바뀐 판정은 새로 만든 보고서에서 확인하십시오.")
    notes.extend(report_first_page.taken_back_notes(returned))
    if unprocessed:
        notes.insert(0, f"접수 {total:,}장 중 미처리 {unprocessed:,}장은 판정 결과가 없습니다. 원본을 다시 검사하십시오.")
    elif not total:
        notes.insert(0, "접수한 사진이 없어 판정 결과가 없습니다.")
    if unseen:
        notes.append(f"사람 확인 없이 자동 합격한 {unseen:,}장은 표본 확인 외에는 다시 보지 않았습니다.")
    return Cover(title=title, document=document, generated=generated, kpis=kpis, facts=facts,
                 basis_status=("마지막 구간 · " if switches else "") + status_text(status),
                 basis=basis, charts=charts, notes=notes, tone=basis_tone(status),
                 trial=bool(spec.get("trial")))


def restoration_input(result):
    options = result.get("trainingOptions") or {}
    if "degradation" not in options:
        return "기록 없음"
    recipe = options["degradation"]
    if recipe is None:
        return "실제 입력 사진과 기준 사진"
    labels = (("blurSigma", "흐림 σ"), ("noiseSigma", "잡음 σ"), ("light", "밝기 비율"), ("downscale", "축소 배율"))
    settings = [f"{name} {recipe[key]:g}" for key, name in labels if isinstance(recipe.get(key), (float, int))]
    return " · ".join(["기준 사진에 합성 열화 적용", *settings])


def measure_cover(*, project, model_id, entry, result, generated, document, person, zone, current, title):
    """Text reading and image restoration: no pass verdicts; before/after measures instead."""
    from .display_names import local_timestamp, model_reference, task_title
    from datetime import datetime, timezone
    created = entry.get("created_at")
    created_text = local_timestamp(datetime.fromtimestamp(created, timezone.utc), zone) if created else "기록 없음"
    model = model_reference(project, model_id, entry=entry, zone=zone)
    facts = [["대상", f"{project['name']} · {task_title(project)} · {numbered(model, model_id)}"],
             ["기간", f"모델 생성 {created_text} ~ 보고서 생성 {generated}"]]
    basis = [["판정", "이 검사 유형의 보고서는 측정값만 담습니다."]]
    pct = lambda v: None if v is None else v * 100  # noqa: E731
    if project["task"] == "text_reading":
        operating, _ = operating_text(project, current, model_id, person, zone)
        facts.append(["운영 모델", operating])
        metrics = result.get("metrics") or {}
        before, after = ((metrics.get(k) or {}).get("all") or {} for k in ("before", "after"))
        kpis = [Kpi("문자 정확도", fmt_pct(after.get("characterAccuracy")), "학습 후 전체", "muted"),
                Kpi("문자열 정확도", fmt_pct(after.get("wholeStringAccuracy")), "학습 후 완전히 일치", "muted"),
                Kpi("문자 영역", number(after.get("crops", before.get("crops"))), "평가한 문자 영역 수", "muted"),
                Kpi("편집 거리", number(after.get("edits")), "학습 후 고쳐야 할 문자 수", "muted")]
        charts = [paired("문자 정확도", "정확도 (%)", [("전체", pct(before.get("characterAccuracy")),
                                                     pct(after.get("characterAccuracy")))], "%", "학습"),
                  paired("문자열 정확도", "정확도 (%)", [("전체", pct(before.get("wholeStringAccuracy")),
                                                       pct(after.get("wholeStringAccuracy")))], "%", "학습")]
        facts.append(["집계 근거", "학습 전·후 같은 평가 문자 영역"])
        status = "사람 확인 — 문자 읽기 결과는 확신도가 낮으면 재검으로 보냅니다."
    else:
        metrics = result.get("restorationMetrics") or {}
        rows = [(name, metrics.get(split) or {}) for split, name in (("val", "검증"), ("test", "시험"))]
        rows = [(name, cohort) for name, cohort in rows if cohort]
        split, cohort = rows[-1] if rows else ("평가", {})
        after = cohort.get("after") or {}
        kpis = [Kpi("PSNR", f"{after['psnrDb']:.2f} dB" if after.get("psnrDb") is not None else "미측정",
                    f"{split} · 복원 후 · 높을수록 기준 사진에 가까움"),
                Kpi("SSIM", f"{after['ssim']:.4f}" if after.get("ssim") is not None else "미측정",
                    f"{split} · 복원 후 · 1에 가까울수록 구조가 같음"),
                Kpi(f"{split} 사진 쌍", number(cohort.get("total")), "복원 전후를 비교한 쌍의 수"),
                Kpi("선명도", f"{after['laplacianVariance']:.1f}" if after.get("laplacianVariance") is not None
                    else "미측정", f"{split} · 복원 후 라플라시안 분산")]
        charts = [paired("PSNR", "PSNR (dB)", [(name, (c.get("before") or {}).get("psnrDb"),
                                                 (c.get("after") or {}).get("psnrDb")) for name, c in rows],
                         " dB", "복원", digits=2),
                  paired("SSIM", "SSIM", [(name, (c.get("before") or {}).get("ssim"),
                                             (c.get("after") or {}).get("ssim")) for name, c in rows],
                         "", "복원", digits=4, similarity=True)]
        facts.append(["입력 방식", restoration_input(result)])
        facts.append(["집계 근거", " · ".join(f"{name} 사진 쌍 {number(c.get('total'))}개"
                                             for name, c in rows if c.get("total") is not None) or "미측정"])
        status = "사진 복원은 합격·불합격을 판정하지 않습니다."
        basis = [["비교 방법", "같은 사진 쌍에서 복원 전후의 사진을 각각 기준 사진과 비교합니다."],
                 ["해석", "선명도는 잡음이 늘어도 커집니다. 복원 수치만으로 검사 성능을 판단하지 마십시오."]]
    if entry.get("deletedAt"):
        status = "삭제한 모델 · 저장 평가만 확인할 수 있습니다."
        basis = deletion_facts(entry, zone) + basis
    return Cover(title=title, document=document, generated=generated, kpis=kpis, facts=facts,
                 basis_status=status, basis=basis, restoration=project["task"] == "image_enhancement",
                 deleted=bool(entry.get("deletedAt")),
                 charts=charts, tone="muted")


def fmt_pct(value):
    """A stored ratio (0 to 1) with the same guard as ``percent``: never "100.0%" while an error is left."""
    return percent(value, 1)


def paired(title, axis, rows, unit, stage, *, digits=1, similarity=False):
    bars = []
    for name, before, after in rows:
        for when, value, tone in (("전", before, "muted"), ("후", after, "accent")):
            label = f"{name} {when}" if stage == "복원" else f"{name} {stage} {when}"
            bars.append(Bar(label, [(f"{stage} {when}", value, tone)] if value is not None else [],
                            text="미측정" if value is None else percent(value, 100) if unit == "%"
                            else f"{value:.{digits}f}{unit}"))
    return Chart(title, axis, unit, bars or [Bar("평가", [], text="미측정")],
                 similarity_axis=similarity,
                 legend=legend((f"{stage} 전", "muted"), (f"{stage} 후", "accent")))
