"""What it takes to open automatic pass, in numbers a person can plan with. Display only.

Nothing here decides a verdict, reads a file or feeds the gate. ``None`` means "not known" and is shown as such:
every missing, zero or impossible input gives ``None``, never a number.

No result is a bare number. Each says what it ``counts`` and what it ``assumes``; ``shown()`` hands a caller all of it
together, so that a number does not reach a screen without its conditions.

* ``needed_defects``: asks the gate's own functions, ``sequential_gate.needed`` and ``upper95``, which
  ``field_evidence.permission`` calls. There is no second formula here.
* ``settled``: the parts people have finished, in the order in which the gate counts them, and the defective ones.
* ``parts_to_inspect``: how many parts pass by until that many defective ones have been met.
* ``plan``: that number for a project, or the name of what is missing. The one function a screen calls for it.
* ``first_pass_yield``: the parts that would leave as a pass with no person involved, of all parts and of good parts.
* ``passing_routes``: where a pass can be handed out now, as the gate answers it.
* ``evidence_state``: who can add field evidence in this release and project, and how many photos wait for them.
* ``caught_among``: the caught defects, next to the parts received in the same span.
* ``field_count``: the defects the product counts as field evidence, or None; ``not_counted`` names why.
* ``grouping``: confirmed photos, the parts they were joined into, and that field count, never merged into one.
* ``CLOSED_BECAUSE``, ``EVIDENCE_FROM``, ``ONE_PHOTO_ONE_PART``: the sentences that screens show, kept once.

The design that says where each number appears: docs/rebuild/design-recheck-guidance-2026-12-22.md.
"""
from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace

from backend import release_gate

from . import field_evidence, release_answers, store
from .sequential_gate import needed, upper95
from .verdict import NO_CUTOFF_FAMILY, NO_VALID_CUTOFF

STRICTEST_TARGET = .001
"""The strictest target the project settings accept (routes.py). The loosest is ``store.DEFAULT_MISS_RATE_TARGET``."""
MOST = 10_000_000
"""More confirmed parts or photos than this is an input error, not a plan."""
RAREST = 1e-9
"""Below one counted defect in a billion parts the answer is not a plan either."""
LONGEST = 1_000_000_000
"""Neither is an answer of more than a billion parts. The bound also keeps the calculation short for every input."""
VIEW = "fieldCount"
"""The field of an answer that carries ``field_view``."""
MIN_DEFECTS = 5
MIN_DAYS = 3
"""Below either, a record says too little about a rate. The same limits as the forecast of days (``pass_progress``)."""
ROUTES = "passRoutes"
"""The field that names the routes on which a pass can be handed out now. It is one joined answer, given after both the
watch gate and the line's stop have been asked. This module takes it as given and never derives it from one of them."""
PASS_ROUTES = ("live",)
"""The most that answer can hold in this release, used until it is there (``passing_routes``). A folder inspected once,
an uploaded photo and a line have none."""
RECEIVED = "receivedTargets"
"""The field of the evidence summary with the parts received in the span its counts cover (``caught_among``)."""
PASS_CONDITION = "_and_".join(PASS_ROUTES) + "_inspections_only"
HELD_AGAIN = "every_pass_candidate_goes_to_a_person_again"
"""The condition of a forecast made after automatic pass had been allowed and was held again."""
NEVER = "unmeasured_pass_miss"
"""The stop that no confirmation clears for this model: nothing is forecast for a time that cannot come."""

_REASONS = {
    "miss_bound_exceeded": "지금까지의 현장 근거로는 놓칠 수 있는 비율(95% 신뢰)이 목표 이내라고 확인할 수 없습니다.",
    "evidence_check_running": "표본 집계를 판정 기록과 대조하고 있습니다. 합격 후보는 재검으로 보냅니다.",
    "stored_evaluation_required": "모델 선택에 쓰지 않은 시험 사진으로 저장 평가 기준을 충족하지 못했습니다.",
    "redesignation_confirmation_required": "운영 모델을 다시 지정했으므로 그 뒤에 들어온 부품만으로 필요한 불량 수를 다시 "
                                           "채워야 하며, 놓친 불량이 없고 확정한 양품이 1개 이상 있어야 합니다.",
    "model_not_designated": "이 모델은 현재 운영 모델이 아닙니다.",
    "confirmed_pass_miss": "합격 후보에서 불량을 확인해 자동 합격을 중지했으며, 그 불량이 나온 검사 조건에서 놓칠 수 있는 "
                           "비율(95% 신뢰)이 목표 이내가 되어야 풀립니다.",
    "unmeasured_pass_miss": "현장 근거로 셀 수 없는 합격 후보에서 불량을 확인해 자동 합격을 중지했으며, 불량을 더 확정해도 "
                            "풀리지 않습니다.",
    "overdue_audit": "확인 기한을 넘긴 표본이 남아 있어 사람이 확인해야 합니다.",
    "unverifiable_inputs": "학습과 기준 설정에 쓴 사진을 확인할 수 없어 현장 근거가 맞는지 알 수 없습니다.",
    "drift_hold": "최근 사진이 평가 사진과 달라져 자동 합격을 보류했으며, 담당자가 원인을 확인하고 직접 해제해야 합니다.",
    "drift_no_reference": "변화 감지의 비교 기준이 없어 최근 사진이 달라졌는지 알 수 없습니다.",
    "drift_calculation_failed": "변화 감지가 최근 사진을 확인하지 못했습니다.",
    "drift_collecting": "변화 감지가 최근 사진 200장이 평가 사진과 같은 범위에 있는지 확인하고 있습니다.",
    "stop_unconfirmed": "변화 감지가 찾은 변화를 자동 합격 보류로 저장하고 있습니다.",
    "inspection_region_hidden": "가린 곳이 있어 자동 합격이 없습니다.",
    "inspection_region_changed": "검사 영역을 바꾼 뒤 현재 영역으로 다시 평가하지 않았습니다.",
    "inspection_region_normal_changed": "검사 영역을 평가한 뒤 양품 이름표가 바뀌어 다시 평가해야 합니다.",
    "inspection_region_incomplete": "현재 검사 영역에서 시험 사진 전체를 평가한 결과를 확인할 수 없습니다.",
    "inspection_region_missed": "현재 검사 영역으로 다시 평가했을 때 놓친 불량이 있습니다.",
    "insufficient_localization": "평가에서 위치를 찾은 불량이 전체의 10% 이하입니다.",
    "rotated_pass_not_offered": "회전 박스 모델에는 자동 합격을 제공하지 않으므로 합격 후보도 사람이 확인합니다.",
    "scratch_initialization": "승인된 사전 학습 파일로 학습한 모델이 아닙니다.",
    "no_training_pass_cutoff": "이 모델에는 합격 기준이 없어 어떤 사진도 합격 후보가 되지 않습니다.",
    "trained_from_nothing": "사전 학습 파일 없이 만든 모델이라 합격 기준이 없으며, 어떤 사진도 합격 후보가 되지 않습니다.",
    "model_without_pass_cutoff": "합격 기준을 정하지 않는 종류의 모델이라 어떤 사진도 합격 후보가 되지 않습니다.",
    "more_than_two_labels": "이전 버전에서 이름표 3개 이상으로 학습한 모델에는 합격 기준이 없어 어떤 사진도 합격 후보가 되지 않습니다.",
    "label_added_after_training": "학습에 없던 불량 이름표가 붙은 사진이 있어 자동 합격을 보류합니다.",
    "normal_label_changed": "학습할 때와 양품 이름표가 달라 이 모델의 판정 기준을 쓸 수 없습니다.",
    "independent_defect_missed": "시험 사진의 불량을 합격 후보로 보았습니다.",
    "calibration_defect_missed": "판정 기준을 정할 때 쓴 불량 사진을 합격 후보로 보았습니다.",
    "no_independent_defect_check": "점수를 확인한 시험 불량 사진이 없습니다.",
    "insufficient_good_score_variation": "양품 사진의 점수가 구분되지 않아 판정 기준을 정할 수 없습니다.",
    "calibration_processing_failed": "점수를 계산하지 못한 검증 사진이 있어 판정 기준을 확인할 수 없습니다.",
    "line_pass_not_released": "이번 버전의 라인 연동은 합격을 내보내지 않습니다. 합격 후보는 사람이 확인합니다.",
}


class _ReasonSentences(Mapping):
    """Choose the wording when a reader asks, even if the list was imported before the release opened."""

    def __iter__(self):
        return iter(_REASONS)

    def __len__(self):
        return len(_REASONS)

    def __getitem__(self, code):
        if release_answers.closed():
            if code == "inspection_region_hidden":
                return "가린 곳이 있습니다. 가린 곳의 불량은 모델이 볼 수 없습니다."
            if code == "rotated_pass_not_offered":
                return "회전 박스 모델의 합격 후보도 사람이 확인합니다."
        return _REASONS[code]


CLOSED_BECAUSE = _ReasonSentences()
"""Why automatic pass is closed now, by the reason the gate itself gives. Screens show this and keep no list of their
own. Some codes come from branches that are not merged yet. A test fails when the gate can return a code without one."""

ONE_PHOTO_ONE_PART = "사진 한 장을 부품 한 개로 셉니다. 같은 부품을 여러 번 촬영하면 서로 다른 부품으로 집계될 수 있습니다."
"""Shown wherever a count of parts is shown. The words for ``one_photo_is_one_part``."""

NO_SOURCE, BLIND_ROLE = "none", "blind_role"
"""The values of ``evidenceSource``. ``none``: this release takes no answer as favourable field evidence. ``blind_role``:
only an answer from an account with the project role for blind confirmation can count."""

EVIDENCE_FROM = {
    "not_in_this_version": release_gate.AUTOMATIC_PASS_MESSAGE,
    "one_account": "로그인 없이 쓰거나 계정이 하나뿐인 설치에서는 자동 합격이 보류된 상태로 유지됩니다. 합격 후보는 사람이 "
                   "확인합니다.",
    "no_blind_account": "현장 근거를 쌓으려면 ‘가림 확인’ 역할의 계정이 필요하며, 이 프로젝트에는 아직 없습니다. 프로젝트 "
                        "담당자나 서버 관리자가 지정할 수 있습니다. 이 계정은 프로젝트의 다른 화면을 열 수 없습니다.",
    "photos_wait": "근거를 기다리는 사진: {waiting}장. ‘가림 확인’ 역할의 계정이 접수한 순서대로 답해야 현장 근거로 셀 수 "
                   "있습니다. 다른 계정의 판정에서는 놓친 불량만 셉니다.",
    "nothing_waits": "근거를 기다리는 사진: 0장",
    "waiting_not_known": "근거를 기다리는 사진: 확인할 수 없음",
    "source_not_known": "현장 근거를 어느 계정의 답으로 세는지 확인할 수 없습니다.",
}
"""One sentence for every state of ``evidence_state``. The ruling behind them may still change; then only these change."""
CAN_GROW = ("photos_wait", "nothing_waits", "waiting_not_known")
"""The states in which field evidence can grow now, so that a forecast of it means something."""
CANNOT_OPEN = ("not_in_this_version", "one_account", "source_not_known")
"""The states in which automatic pass does not open, whatever people confirm."""


@dataclass(frozen=True, kw_only=True)
class Result:
    counts: str
    """What the number is a number of."""
    assumes: tuple[str, ...]
    """What has to hold for it. A screen words each code; it may not drop one."""

    def __post_init__(self):
        if not self.counts or not self.assumes:
            raise ValueError("a number needs what it counts and what it assumes")

    def shown(self):
        return asdict(self)


@dataclass(frozen=True, kw_only=True)
class Needed(Result):
    defects: int
    catches: int
    """``defects`` without the missed ones: what has to be caught in all."""
    upper95: float
    """The gate's bound of the share of defective parts that can pass, once that many are confirmed. Within the target,
    and never zero: a defective part can still pass."""
    counts: str = "defective_parts_confirmed_in_all"
    assumes: tuple[str, ...] = ("minimum_of_this_sequential_method", "separate_parts", "one_photo_is_one_part",
                                "no_further_miss", "received_while_held", PASS_CONDITION)


@dataclass(frozen=True, kw_only=True)
class Share(Result):
    value: float
    low: float
    high: float
    counts: str = "share_of_parts_on_record"
    assumes: tuple[str, ...] = ("separate_parts", "one_photo_is_one_part", "same_chance_for_every_part")


@dataclass(frozen=True, kw_only=True)
class Parts(Result):
    expected: int
    """The mean, rounded up to a whole part. Never outside ``low`` and ``high``."""
    low: int
    high: int
    counts: str = "parts_passing_inspection"
    """Not the parts a person confirms, and not a date."""
    assumes: tuple[str, ...] = ("fixed_defect_rate", "fixed_confirmed_share", "separate_parts", "one_photo_is_one_part",
                                "no_exclusion", "no_duplicate", "no_miss", "received_while_held", PASS_CONDITION)
    """``plan`` adds ``HELD_AGAIN`` when automatic pass had been allowed before."""


@dataclass(frozen=True, kw_only=True)
class Settled(Result):
    defects: int
    """Defective parts among ``parts``, caught or missed."""
    parts: int
    """Parts a person has settled and the gate may count, up to the first one that waits for a person."""
    passed: int
    """``parts`` and ``unconfirmed`` together."""
    unconfirmed: int
    """Parts between them that the system rejected by itself and nobody confirmed: they passed by without becoming
    evidence."""
    days: float
    """From the first to the last photo of them."""
    opened: bool = False
    """Automatic pass was allowed when one of the photos on record arrived."""
    counts: str = "parts_settled_in_arrival_order"
    assumes: tuple[str, ...] = ("separate_parts", "one_photo_is_one_part")


@dataclass(frozen=True, kw_only=True)
class Caught(Result):
    catches: int
    misses: int
    received: int | None
    """Parts received in the span of ``catches``, whatever became of them. None: not known. Shown as text beside the
    catches, so that 97 among 100 is visible. It is no gate and has no threshold."""
    counts: str = "caught_defects_among_the_parts_received_in_the_same_span"
    assumes: tuple[str, ...] = ("one_photo_is_one_part", "received_while_held", PASS_CONDITION)


@dataclass(frozen=True, kw_only=True)
class FirstPass(Result):
    """What becomes of ``parts`` inspected parts once automatic pass is allowed. The first four add up to ``parts``."""
    passed: float
    """They leave as a pass with no person involved. All of them are good parts of the evaluation."""
    review: float
    rejected: float
    """Rejected by the system, the sampled ones left out."""
    sampled: float
    """Pass candidates and rejects that the sample check sends to a person."""
    parts: int
    good: int
    percent: float
    """The sample check of the gate."""
    ofAll: Share
    ofGood: Share
    counts: str = "parts_that_leave_as_a_pass_with_no_person"
    assumes: tuple[str, ...] = ("automatic_pass_allowed", "photos_like_the_test_photos", "same_share_of_defects",
                                "one_photo_is_one_part", PASS_CONDITION)


@dataclass(frozen=True, kw_only=True)
class Grouping(Result):
    photos: int
    """Photo decisions in which a person confirmed a defect. The same picture decided in two inspections is two."""
    parts: int
    """Parts after photos of the same number, the same file or a like look were joined."""
    largest: int
    """Confirmed defect photos in the part that holds the most of them. Good photos in it are not counted here."""
    field: int | None
    """Defects the product counts as field evidence after exclusions, stops and open reviews. None: not known."""
    counts: str = "photos_then_joined_parts_then_field_evidence"
    assumes: tuple[str, ...] = ("one_photo_is_one_part", "like_photos_without_a_number_are_one_part",
                                "a_number_is_the_real_part_number")


def _count(value):
    return type(value) is int and 0 <= value <= MOST


def _share(value):
    """A share as a ``Share``, or None. A plain number is taken as exactly known."""
    if type(value) in (int, float):
        value = Share(value=value, low=value, high=value)
    if not isinstance(value, Share) or not all(
            type(v) in (int, float) and 0 < v <= 1 for v in (value.value, value.low, value.high)):
        return None
    return value if value.low <= value.value <= value.high else None


def needed_defects(target, misses=0):
    """Defective parts to confirm in all, the missed ones included, before the bound meets ``target``."""
    if type(target) is not float or not STRICTEST_TARGET <= target <= store.DEFAULT_MISS_RATE_TARGET or not _count(misses):
        return None
    catches = needed(misses, misses, target)
    return Needed(defects=misses + catches, catches=catches, upper95=upper95(misses, misses + catches))


def observed(count, total):
    """The share ``count`` of ``total`` with its exact 95% interval. None when nothing was found: no rate is known."""
    if not _count(count) or not _count(total) or not 0 < count <= total:
        return None
    from .calibration import interval95
    low, high = interval95(count, total)
    return Share(value=count / total, low=low, high=high)


def parts_to_inspect(defects, defect_rate, confirmed_share):
    """Parts that pass by until ``defects`` more defective parts have been met and confirmed.

    ``defect_rate``: share of inspected parts that are defective. ``confirmed_share``: share of those defects a person
    confirms; 1 when automatic rejects are confirmed too, less when only re-checks are. Each is a number or the result
    of ``observed``. A rate observed as counted defective parts per inspected part already holds both: pass 1 then.

    ``low`` and ``high`` join the uncertainty of the two shares with the chance in which part is defective (2.5% on
    either side). They are taken at the far ends together, so the range is wide on purpose; do not call it a 95% range.
    None when the wide end passes ``LONGEST``.
    """
    rate, share = _share(defect_rate), _share(confirmed_share)
    if not _count(defects) or not defects or rate is None or share is None or rate.low * share.low < RAREST \
            or defects / (rate.low * share.low) > LONGEST:
        return None
    from scipy.stats import nbinom

    def inspected(tail, p):
        return defects + int(nbinom.ppf(tail, defects, p))
    expected = math.ceil(defects / (rate.value * share.value) - 1e-9)
    # Where nearly every part is defective the rounded mean can lie one part beyond the quantile.
    return Parts(expected=expected, low=min(expected, inspected(.025, rate.high * share.high)),
                 high=max(expected, inspected(.975, rate.low * share.low)))


def not_counted(gate):
    """Why the defects a gate shows are no field count, or None when they are one. ``gate``: the facts of the gate.

    ``no_pass_line`` and ``normal_label_changed``: the facts then hold the defects of the validation photos.
    ``not_tracked``: a kind of model for which no field evidence is kept. ``unverifiable_inputs`` and
    ``deleted_review``: there is a number, but it cannot be trusted. ``not_recorded``: the facts are missing."""
    if not isinstance(gate, dict) or not gate:
        return "not_recorded"
    if gate.get("reason") in NO_VALID_CUTOFF:
        return "no_pass_line" if gate["reason"] in NO_CUTOFF_FAMILY | {"no_training_pass_cutoff"} else gate["reason"]
    config, evidence = gate.get("fieldConfig"), gate.get("fieldEvidence")
    if not config:
        return "not_recorded" if evidence else "not_tracked"
    if gate.get("reason") == "unverifiable_inputs" or config.get("inputsKnown") is False:
        return "unverifiable_inputs"
    if not isinstance(evidence, dict) or not _count(gate.get("independentDefects")):
        return "not_recorded"
    return "deleted_review" if evidence.get("deletedReview") else None


def field_view(gate):
    """What an answer has to carry about the field count, worked out before it drops the gate's own facts."""
    why = not_counted(gate)
    return {VIEW: dict(defects=None if why else gate["independentDefects"], reason=why)}


def field_count(gate):
    """Defects the product counts as field evidence, or None when that is not known; ``not_counted`` names why.

    ``gate``: the facts ``routes._field_policy`` returns, or an answer that carries ``field_view`` of them."""
    if isinstance(gate, dict) and isinstance(gate.get(VIEW), dict):
        count = gate[VIEW].get("defects")
        return count if _count(count) and gate[VIEW].get("reason") is None else None
    return None if not_counted(gate) else gate["independentDefects"]


def caught_among(gate, received=None):
    """The caught defects of the gate next to the parts ``received`` in the same span, or None when ``not_counted``.

    ``received``: ``RECEIVED`` of the evidence summary. A number that cannot be right is not known."""
    if not_counted(gate) or not _count(gate.get("independentMisses")):
        return None
    catches = gate["independentDefects"] - gate["independentMisses"]
    if catches < 0:
        return None
    return Caught(catches=catches, misses=gate["independentMisses"],
                  received=received if _count(received) and received >= catches else None)


@dataclass(frozen=True, kw_only=True)
class Evidence:
    """Who can add field evidence now. ``state`` is a key of ``EVIDENCE_FROM``."""
    state: str
    waiting: int | None = None
    """Photos that wait for an answer from an account with the role, in arrival order. None: not known."""

    def sentence(self):
        return EVIDENCE_FROM[self.state].format(waiting=f"{self.waiting:,}" if self.waiting is not None else "")


def evidence_state(evidenceSource, *, accounts=None, blind_accounts=None, waiting=None):
    """Who can add field evidence, as one ``Evidence``.

    ``evidenceSource``: ``NO_SOURCE`` or ``BLIND_ROLE``. ``accounts``: accounts that can sign in to the installation, 0
    without login. ``blind_accounts``: those with the role for blind confirmation in this project. ``waiting``: photos that
    wait for one of them. What is missing or impossible is not known; nothing is taken for granted from it."""
    if evidenceSource == NO_SOURCE:
        return Evidence(state="not_in_this_version")
    if evidenceSource != BLIND_ROLE or not _count(accounts):
        return Evidence(state="source_not_known")
    if accounts < 2:
        return Evidence(state="one_account")
    if not _count(blind_accounts):
        return Evidence(state="source_not_known")
    if not blind_accounts:
        return Evidence(state="no_blind_account")
    if not _count(waiting):
        return Evidence(state="waiting_not_known")
    return Evidence(state="photos_wait" if waiting else "nothing_waits", waiting=waiting)


def _state(evidence):
    return evidence.state if isinstance(evidence, Evidence) and evidence.state in EVIDENCE_FROM else "source_not_known"


def confirmed_defects(rows):
    """(decision, part) of every photo a person confirmed as defective. ``rows``: ``field_evidence.assignments``, all of
    them: an automatic reject nobody confirmed counts nothing, and still shows the gate which photos are of one part."""
    rows = list(rows)
    part = field_evidence.unified_bundles(rows)
    return [(row["decisionId"], part[row["fieldAssignment"]["bundle"]]) for row in rows
            if field_evidence.confirmed(row) and row["humanVerdict"] == "NG"]


def _as_catch(row):
    assignment = row["fieldAssignment"]
    seen = False if isinstance(assignment.get("wouldPass"), bool) else assignment.get("wouldPass")
    return dict(row, humanVerdict="NG", wouldPass=False, modelWouldPass=False, modelVerdict="NG",
                fieldAssignment=dict(assignment, wouldPass=seen))


def settled(rows):
    """How many parts people have finished, counted by the gate itself.

    The gate counts a caught defect only when nothing before it waits for a person and nothing keeps the part out. So
    the parts it would count, had every settled one been a caught defect, are the parts that can enter a rate.
    ``rows``: ``field_evidence.assignments``."""
    rows = list(rows)

    def caught(changed):
        return field_evidence.summarize(changed)["caught"]

    def finished(row):
        return bool(row.get("overrideHistory") and row.get("humanVerdict"))
    all_caught = [_as_catch(row) if finished(row) else row for row in rows]
    parts = caught(all_caught)
    defects = caught(_as_catch(row) if finished(row) and row["humanVerdict"] == "NG" else row for row in rows)

    def rejected(row):
        return (row["fieldAssignment"]["stream"] == field_evidence.REJECTED_STREAM and not finished(row)
                and row.get("decisionSourceRun") is None and row.get("carriedDecision") is None)
    passed = caught(_as_catch(dict(row, overrideHistory=[_confirmation(row.get("rowId"))]) if rejected(row) else row)
                    if finished(row) or rejected(row) else row for row in rows)
    passed = max(parts, passed)
    return Settled(defects=defects, parts=parts, passed=passed, unconfirmed=passed - parts, days=_days(all_caught),
                   opened=any(row["fieldAssignment"].get("suspended") is False for row in rows))


def _confirmation(photo=None):
    """The entry of a person who rejects, as the versions write it: any other one says nothing favorable
    (``field_evidence.word``). Nobody said it, so it names no person and no time."""
    return dict(event="decision", revision=1, pid=photo if type(photo) is int else 0, actor=None, at=None, previous=None,
                decision="NG", visibleMs=1000)


AFTER_ALL = dict(photoHash=None, humanVerdict="NG", modelVerdict="NG", overrideHistory=[_confirmation()],
                 fieldAssignment=dict(bundle="after every photo", group=None, linkedBundles=[], stream="held", config={},
                                      excluded=False, approximate=False, automaticPass=False, wouldPass=False,
                                      suspended=True), source="watch")
"""A caught defect behind every photo: the gate names the first waiting photo only when such a defect follows it."""


def _days(all_caught):
    """The time between the first and the last settled photo before the one the gate waits for."""
    waiting = (field_evidence.summarize([*all_caught, AFTER_ALL])["waitingForReview"] or {}).get("decisionId")
    times = []
    for row in all_caught:
        if waiting is not None and row.get("decisionId") == waiting:
            break
        at = row["fieldAssignment"].get("receivedAt", row["fieldAssignment"].get("assignedAt"))
        if at is not None and field_evidence.confirmed(row):
            times.append(at)
    return (max(times) - min(times)) / 86400 if times else 0.


@dataclass(frozen=True, kw_only=True)
class NoPlan:
    """No number is given, and ``why`` names what is missing."""
    why: str


def passing_routes(gate):
    """The routes on which a pass can be handed out now: ``ROUTES`` of the answer as it stands, and only until the answer
    has that field, this release's ``PASS_ROUTES``. An answer that cannot be read allows none."""
    if not isinstance(gate, dict) or ROUTES not in gate:
        return PASS_ROUTES
    named = gate[ROUTES]
    return tuple(named) if isinstance(named, (list, tuple)) and all(isinstance(name, str) for name in named) else ()


def _shares(counts, percent):
    """(passed, review, rejected, sampled) of the photos ``routed_counts`` routed with automatic pass allowed, or None
    when they are not such counts: every photo has one of the three verdicts, and the sample is ``percent`` of all
    that need no re-check."""
    names = ("photos", "good", "passed", "rejected", "review", "reviewGood", "goodRejected")
    if not isinstance(counts, dict) or not all(_count(counts.get(name)) for name in names) \
            or type(percent) not in (int, float) or not 0 <= percent <= 100:
        return None
    ok, ng, review, sample = counts["passed"], counts["rejected"], counts["review"], counts.get("rejectSample")
    sampled = (ok + ng) * percent / 100
    if ok + ng + review != counts["photos"] or type(sample) not in (int, float) or abs(sample - sampled) > .051:
        return None
    return ok * (1 - percent / 100), review, ng * (1 - percent / 100), sampled


def first_pass_yield(gate, counts, evidence, why=None):
    """The parts expected to leave as a pass with no person once automatic pass is allowed, or ``NoPlan``.

    ``gate``: the facts of the gate. ``counts``: ``routed_counts`` of the test photos with automatic pass allowed
    (``pass_progress.opened``). ``evidence``: ``evidence_state``. ``why``: the reason for which ``opened`` gave none,
    passed on.

    While automatic pass is not allowed the yield is 0% whatever this returns: no pass candidate leaves."""
    if release_answers.closed():
        return NoPlan(why="not_in_this_version")
    missing = not_counted(gate)
    if missing not in (None, "deleted_review"):     # that one leaves only the count of confirmed defects unknown
        return NoPlan(why=missing)
    if gate.get("reason") == NEVER:
        return NoPlan(why=NEVER)
    if _state(evidence) in CANNOT_OPEN:
        return NoPlan(why=_state(evidence))
    if not passing_routes(gate):
        return NoPlan(why="no_route")
    if not counts:
        return NoPlan(why=why or "not_recorded")
    if counts.get("split") != "test":
        return NoPlan(why="no_test_photos")
    percent = gate["fieldConfig"].get("percent")
    shares = _shares(counts, percent)
    if shares is None:
        return NoPlan(why="not_recorded")
    good, parts = counts["good"], counts["photos"]
    if not good or good == parts:
        return NoPlan(why="missing_good" if not good else "missing_defect")
    if good - counts["goodRejected"] - counts["reviewGood"] != counts["passed"]:
        return NoPlan(why="evaluation_missed")   # a pass candidate that is not known to be good
    from .calibration import interval95
    passed, review, rejected, sampled = shares

    def share(total):
        low, high = interval95(counts["passed"], total)
        keep = 1 - percent / 100
        return Share(value=passed / total, low=low * keep, high=high * keep)
    return FirstPass(passed=passed, review=review, rejected=rejected, sampled=sampled, parts=parts, good=good,
                     percent=percent, ofAll=share(parts), ofGood=share(good))


def plan(gate, seen, evidence):
    """Parts that pass inspection until the gate has the defects it still needs, or ``NoPlan`` with a reason.

    ``gate``: the facts of the gate. ``seen``: ``settled`` for the same rule. ``evidence``: ``evidence_state``.

    Only photos received while automatic pass is held can add evidence. So after it had been allowed and was held again,
    the answer carries ``HELD_AGAIN``: until the count is met every pass candidate goes to a person again. A miss is never
    forgotten, and no period starts with a fresh allowance."""
    if release_answers.closed():
        return NoPlan(why="not_in_this_version")
    why = not_counted(gate)
    if why:
        return NoPlan(why=why)
    if _state(evidence) not in CAN_GROW:
        return NoPlan(why=_state(evidence))
    if gate.get("reason") in field_evidence.MODEL_STOPS:
        return NoPlan(why="stopped_by_miss" if gate["reason"] == "confirmed_pass_miss" else "stopped")
    remaining = gate.get("additionalZeroMissDefectsNeeded")
    if remaining is None:
        return NoPlan(why="other_condition")
    if remaining == 0:
        return NoPlan(why="enough")
    if not isinstance(seen, Settled):
        return NoPlan(why="not_recorded")
    if not seen.defects:
        return NoPlan(why="no_defect_yet")
    if seen.defects < MIN_DEFECTS or seen.days < MIN_DAYS:
        return NoPlan(why="too_little_record")
    parts = parts_to_inspect(remaining, observed(seen.defects, seen.passed), 1)
    if parts is None:
        return NoPlan(why="too_many_parts")
    return replace(parts, assumes=(*parts.assumes, HELD_AGAIN)) if seen.opened else parts


def grouping(confirmed, field=None):
    """Confirmed defect photos next to the parts they were joined into and the field evidence they became.

    ``confirmed``: (decision, part key) for each photo (``confirmed_defects``). ``field``: the product's own count
    (``field_count``). It is never worked out from the parts: a stopped project joined 250 photos into 201 parts and
    counted 7. Nothing confirmed is 0 photos in 0 parts, and that is known.

    A photo without a part key, or with two, means the caller does not know how the photos were joined, so the answer
    is not known either."""
    if confirmed is None:
        return None
    part_of = {}
    for photo, part in confirmed:
        if (not all(isinstance(name, str) and name.strip() for name in (photo, part))
                or part_of.setdefault(photo, part) != part):
            return None
    sizes = Counter(part_of.values())
    return Grouping(photos=len(part_of), parts=len(sizes), largest=max(sizes.values(), default=0),
                    field=field if _count(field) else None)
