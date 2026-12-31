/**
 * 결과 확인의 평가 그래프: 점수 분포, 판정 기준 미리 보기, 누르는 혼동 행렬.
 * 용어는 messages.ts 머리말의 용어집을 따른다 (놓친 불량 / 과검출 / 재검 / 합격 / 불합격 / 확신도 / 검증 사진).
 */
import type { SweepPoint } from './api/evaluationCharts';
import { shareText } from './domain/resultDecision';
import type { Outcome, SaveBlock } from './domain/thresholdPreview';
import { scorePercentText } from './domain/thresholdText';
import { num } from './domain/num';
import { release } from './messages.release';
import { reviewNote, reviewText, reviewWords, type ReviewCounts } from './domain/reviewCount';

export const labelRequired = '사진과 이름표에서 양품 이름표를 먼저 지정하십시오.';
const notLearned = '이 모델의 학습 기록에 현재 양품 이름표가 없어 모든 사진을 사람이 확인합니다.';
export const labelChanged = `${notLearned} 현재 양품 이름표로 다시 학습하십시오.`;
/** 읽기만 하는 사람에게: 시키지 않고 담당자가 할 일을 말한다 (V7) */
export const labelRequiredRead = '담당자가 사진과 이름표에서 양품 이름표를 먼저 지정해야 합니다.';
export const labelChangedRead = `${notLearned} 담당자가 현재 양품 이름표로 다시 학습해야 합니다.`;

const changeScope =
  '새 판정 기준은 다음 접수부터 적용합니다. 새 판정 기준의 현장 근거는 처음부터 다시 모읍니다. 이미 접수해 판정 중인 사진의 합격 후보는 재검으로 넘어갑니다.';

/** 수만 받으면 두 부분을 모르는 전체다 */
const workText = (work: ReviewCounts | number) =>
  reviewText(typeof work === 'number' ? { review: work } : work);

export const evalCharts = {
  title: '판정 기준과 점수 분포',
  previousTitle: '학습 당시 검사 영역의 판정 기준과 점수 분포',
  previousNote:
    '이전 검사 영역의 검증 점수로 계산했습니다. 현재 영역에서 놓칠 불량이나 재검 수를 나타내지 않습니다.',
  previousSave:
    '저장한 판정 기준은 다음 접수부터 적용합니다. 현재 검사 영역에서 다시 평가한 결과를 먼저 확인하십시오.',
  previousPhotos: '학습 당시 검사 영역의 검증 사진',
  normalLabels: (names: readonly string[]) =>
    `양품으로 계산한 이름표 · ${names.map((name) => `‘${name}’`).join(', ')}`,
  rejectHeld: '자동 불합격이 중지되어 불합격 후보는 모두 재검에 포함했습니다.',
  rejectName: (v: string) => `불합격 기준 ${v}`,
  rejectCutoff: (v: string) =>
    `불합격 기준 ${v}는 불량으로 분류한 사진에만 적용하며, 아래 판정 기준과 별개입니다.`,
  unmeasured: '미측정',
  noGood: '검증 양품 없음',
  noDefectPhotos: '검증 불량 없음',
  limit: '박스 수 한도 초과',
  overLimit: (n: number) =>
    `검증 사진 ${num(n)}장에서 박스 수가 한도를 넘어 재검에 포함했습니다. 놓친 불량과 과검출은 판정할 수 있었던 사진에서 확인한 수만 표시합니다.`,
  minimum: (value: string) => `최소 ${value}`,
  noDefects: '검증 불량이 없어 놓친 불량은 측정할 수 없습니다.',
  lead: (total: number, good: number, defects: number) =>
    `검증 사진 ${num(total)}장(양품 ${num(good)}장, 불량 ${num(defects)}장)의 점수 분포입니다. 판정 기준을 옮기면 판정이 달라집니다. 여기서 ${reviewWords.all}에는 현장에서 표본으로 확인하려고 합격·불합격 후보 중 따로 뽑는 사진이 포함되지 않습니다.`,
  direction: {
    higher:
      '분류 모델은 양품으로 판정한 사진의 확신도가 판정 기준 이상일 때만 합격 후보로 봅니다. 분류가 맞아도 확신도가 낮으면 재검합니다.',
    lower:
      '검출 모델은 박스의 확신도가 판정 기준 이상이면 불합격, 그 아래 일정 구간은 재검입니다. 판정 기준을 내리면 합격 조건이 엄격해집니다.',
  },
  loading: '점수 분포를 불러오는 중…',
  loadFailed: '점수 분포를 불러오지 못했습니다. 화면을 새로 고친 뒤 다시 시도하십시오.',
  unavailable: {
    no_normal_label: labelRequired,
    normal_label_changed: labelChanged,
    no_validation_scores:
      '이 모델에는 검증 사진의 점수 기록이 없어 점수 분포를 그릴 수 없습니다. 다시 학습하면 기록됩니다.',
    results_unreadable:
      '저장된 평가에 읽을 수 없는 부분이 있어 점수 분포와 판정 기준의 결과를 표시할 수 없습니다.',
    evaluation_not_upright: '다시 평가가 필요해 기준별 수치를 표시하지 않습니다.',
    unsupported_model: '이 모델 형식은 점수 분포를 제공하지 않습니다.',
    unsupported_task: '점수 분포는 분류와 불량 위치 검출 모델에서 볼 수 있습니다.',
  } as Record<string, string>,

  /* 그림 */
  xLabel: {
    classification: '모델 확신도 (%)',
    detection: '가장 높은 박스의 확신도 (%)',
  },
  yLabel: '사진 수 (장)',
  lanes: {
    normal: '양품으로 판정한 사진',
    defect: '불량으로 판정한 사진',
    all: '검증 사진',
  },
  noneLabel: { classification: '점수 없음', detection: '박스 없음' },
  zones: { pass: '합격 후보', review: '재검', fail: '불합격' } as Record<Outcome, string>,
  zoneHeld: '합격 후보 (사람이 확인)',
  endpoint: '정확히 100%',
  endpointHeld: '합격 후보',
  upperBin: (from: string) => `${from}% 이상 100% 미만`,
  thresholdTag: (v: string) => `기준 ${v}`,
  savedTag: '저장된 판정 기준',
  legend: {
    good: '실제 양품',
    caught: '실제 불량 (재검·불합격으로 잡음)',
    missed: '놓친 불량 (합격 후보)',
    saved: '저장된 판정 기준',
  },
  chartSummary: (lane: string, total: number, missed: string, threshold: string) =>
    `${lane} ${num(total)}장의 점수 분포. 판정 기준 ${threshold}에서 놓친 불량 ${missed}.`,
  chartKeys: '화살표 키로 칸을 옮기고 Enter 키로 그 칸의 사진을 엽니다.',
  binRange: (from: number, to: number) => `${from}~${to}%`,
  binNone: (label: string) => label,
  binLines: {
    good: (n: number) => `실제 양품 ${num(n)}장`,
    caught: (n: number) => `잡은 불량 ${num(n)}장`,
    missed: (n: number) => `놓친 불량 ${num(n)}장`,
    empty: '사진 없음',
    open: 'Enter 또는 누르면 사진을 엽니다.',
  },
  dragHandle: '끌어서 판정 기준을 옮깁니다',

  /* 숫자 */
  tiles: {
    missed: '놓친 불량',
    rejected: '과검출',
    review: reviewWords.own,
    /** 자동 합격을 열지 않는 버전에서는 보류한 합격 후보를 더한 전체다 */
    work: reviewWords.all,
    passed: '합격 후보 양품',
  },
  /** partial: 장수가 최솟값이면 비율은 말하지 않는다 */
  tileOf: (n: number, of: number, what: string, partial = false) =>
    partial ? `${what} ${num(of)}장` : `${what} ${num(of)}장 중 ${shareText(n, of)}`,
  tileMissed: (n: number, of: number) => `검증 불량 ${num(of)}장 중 ${shareText(n, of)}`,
  tileReviewSplit: (good: number, defect: number) => `양품 ${num(good)}장 · 불량 ${num(defect)}장`,
  delta: (d: number) =>
    d === 0
      ? '저장된 판정 기준과 같음'
      : `저장된 판정 기준보다 ${d > 0 ? '+' : '−'}${Math.abs(d)}장`,
  tileOpen: (what: string, n: number) => `${what} ${num(n)}장 사진 보기`,
  photoCount: (n: number) => `${num(n)}장`,

  /**
   * partial: 읽을 수 없거나 판정하지 못한 사진이 있어 장수가 최솟값이다. 이때 비율은 말하지 않는다.
   * offered: 자동 합격을 제공하는 버전인가
   */
  missedCost: (
    missed: number,
    defects: number,
    partial = false,
    offered = false,
    /** 합격 기준이 없는 모델: 양품으로 본 사진은 합격 후보가 아니며 모두 사람이 확인한다 */
    called = false,
  ) =>
    `검증 불량 ${num(defects)}장 중 ${partial ? `최소 ${num(missed)}장` : `${num(missed)}장(${shareText(missed, defects)})`}입니다. ${called ? '모델이 양품으로 본 사진은 모두 사람이 확인합니다.' : offered ? '자동 합격으로 처리한 합격 후보는 사람이 확인하지 않습니다.' : '합격 후보는 사람이 확인합니다.'} 현장에서는 놓치는 비율이 달라질 수 있습니다.`,
  missedCostTitle: (n: number, partial = false, called = false) =>
    called
      ? `모델이 불량 ${num(n)}장을 양품으로 보았습니다.`
      : `이 기준에서 불량 ${partial ? '최소 ' : ''}${num(n)}장이 합격 후보가 됩니다.`,
  missedListTitle: '합격 후보가 되는 불량 사진',
  noMissed: '이 기준에서는 검증 불량을 모두 재검이나 불합격으로 보냅니다.',
  noMissedPartial:
    '저장된 평가의 일부를 읽을 수 없어 이 기준에서 놓치는 불량이 없는지 확인할 수 없습니다.',
  validationBasis: (total: number, defects: number) =>
    `검증 사진 ${num(total)}장 중 불량 ${num(defects)}장으로 확인합니다.`,
  /** 시험 사진이 학습 때 나눈 사진과 맞지 않으면 어느 기준에서도 시험의 수를 말하지 않는다 */
  testUnavailable: (rows: number, unmatched: number, reason: string) =>
    reason === 'used_for_selection'
      ? '시험 사진을 모델 선택에 사용하여 이 기준의 시험 결과를 계산하지 않습니다.'
      : `시험 사진 ${num(rows)}장 중 ${num(unmatched)}장의 기록을 대조하지 못해 이 기준의 시험 결과를 계산하지 못했습니다. 다시 평가하십시오.`,
  testImpact: (now?: SweepPoint, previous?: SweepPoint, offered = false) => {
    const counts = now?.test;
    const defects = counts?.defects ?? now?.testDefects;
    const missed = counts?.missed ?? now?.testPassCandidateDefects;
    if (defects == null || missed == null)
      return '따로 둔 시험 사진의 판정 기록이 없어 놓친 불량은 미측정입니다.';
    const basis = counts ? `시험 사진 ${num(counts.total)}장` : '시험 사진';
    if (!defects) return `${basis}에 불량이 없어 놓친 불량은 미측정입니다.`;
    const earlier = previous?.test?.missed ?? previous?.testPassCandidateDefects;
    const before =
      earlier != null && earlier !== missed ? ` (저장된 판정 기준에서는 ${num(earlier)}장)` : '';
    const impact = `불량 ${num(defects)}장 중 ${num(missed)}장이 합격 후보입니다${before}.`;
    return (
      `${basis} · ${impact}` +
      (counts
        ? ` 재검 ${num(counts.review)}장 · 과검출 ${counts.good ? num(counts.rejected) + '장' : '미측정'}.`
        : '') +
      (missed
        ? offered
          ? ' 자동 합격으로 처리하면 불량이 통과할 수 있습니다.'
          : ' 합격 후보는 사람이 확인합니다.'
        : ' 현장에서도 놓치지 않는다는 뜻은 아닙니다.')
    );
  },
  /**
   * 누가 기록하는가 (V51). 불합격은 모델이 바로 기록하고 합격 후보는 사람을 기다린다. cutoff는 불합격에 쓰는 기준의 이름,
   * null이면 자동 불합격이 중지된 모델이다.
   */
  recorded: (cutoff: string | null = '판정 기준', boxes = false, called = false) =>
    `${
      cutoff === null
        ? '자동 불합격이 중지되어 불합격 후보도 사람이 확인하며'
        : `${boxes ? '박스의 확신도가' : '불량으로 판정한 사진은 확신도가'} ${cutoff} 이상이면 ${boxes ? '그 사진은 ' : ''}확인 표본을 제외하고 모델이 바로 불합격으로 기록하지만`
    }, ${called ? '모델이 양품으로 본 사진은 모두' : '합격 후보는'} 사람이 확인할 때까지 기다립니다.`,
  heldNote: (
    review: ReviewCounts | number,
    total: number,
    recorded: string = evalCharts.recorded(),
  ): string =>
    `지금은 자동 합격이 보류되어 있습니다. ${recorded} 검증 사진 ${num(total)}장 중 이 기준에서 ${workText(review)}입니다. 아래 네 항목은 자동 합격을 허용한다고 가정한 미리 보기입니다.`,
  /** 자동 합격을 열지 않는 버전 */
  lockNote: (
    review: ReviewCounts | number,
    total: number,
    recorded: string = evalCharts.recorded(),
  ): string =>
    `${release.automaticPass} ${recorded} 검증 사진 ${num(total)}장 중 이 기준에서 ${workText(review)}입니다.`,
  tileReviewAll: (work: ReviewCounts, total: number) =>
    [`검증 사진 ${num(total)}장 중`, reviewNote(work, null)].filter(Boolean).join(' · '),

  /* 실제 × 판정 표 */
  matrix: {
    limited:
      '박스 한도를 넘긴 사진은 재검에 포함합니다. 합격 후보인 불량이 0장이어도 놓침을 모두 확인한 것은 아닙니다.',
    caption: '실제 상태와 이 기준의 모델 판정 (검증 사진)',
    corner: '실제 \\ 판정',
    good: '양품',
    defect: '불량',
    total: '합계',
    missedTag: '놓친 불량',
    rejectedTag: '과검출',
    cellAria: (truth: string, outcome: string, n: number) =>
      `실제 ${truth}, 판정 ${outcome} ${num(n)}장 사진 보기`,
  },

  /** 접은 카드의 제목. 저장된 기준의 값이며 카드 안에서 움직여 보는 값이 아니다. 놓친 불량의 수는 맨 위 카드에만 있다. */
  foldTitle: (cutoff: string, check: boolean) =>
    `판정 기준과 점수 분포 · 저장된 기준 ${cutoff}${check ? ' · 확인할 점 있음' : ''}`,

  /* 조절과 저장 */
  control: {
    label: '판정 기준',
    value: (v: string) => `판정 기준 ${v}`,
    saved: (v: string) => `저장된 판정 기준 ${v}`,
    savedCalibration: (v: string) => `첫날 기준 맞춤에서 정한 판정 기준 ${v}`,
    savedTraining: (v: string) => `학습 때 정한 판정 기준 ${v}`,
    server: (v: string) => `자동 판정 기준 ${v}`,
    jumpSaved: '저장된 판정 기준',
    jumpLimited: '박스 수 한도를 넘은 사진을 재검하는 경계',
    jumpZero: '검증 경계',
    boundary:
      '검증 경계는 선택할 수 있는 판정 기준 중 검증 불량이 합격 후보가 되지 않는 가장 느슨한 값입니다. 시험 사진은 이 값을 고를 때 쓰지 않습니다.',
    jumpServer: '자동 판정 기준',
    /** 합격 기준이 없는 모델 */
    noLine:
      '합격 기준이 없는 모델입니다. 판정 기준을 옮겨도 놓친 불량과 재검 장수가 달라지지 않아 옮기거나 저장하지 않습니다.',
    zeroNone: '모든 판정 기준에서 검증 불량이 합격 후보가 됩니다.',
    stepDown: '판정 기준 한 단계 내리기',
    stepUp: '판정 기준 한 단계 올리기',
  },
  save: '판정 기준 저장…',
  saving: '저장 중…',
  reset: '자동 판정 기준으로 되돌리기',
  resetLooser: '자동 판정 기준은 저장된 판정 기준보다 합격이 쉬워 이 화면에서 적용할 수 없습니다.',
  saved: '판정 기준을 저장했습니다. 새 기준의 저장 평가와 현장 근거를 결과 확인에서 확인하십시오.',
  savedBeforeWarning: '판정 기준을 저장했습니다.',
  resetDone: '자동 판정 기준으로 되돌렸습니다.',
  saveFailed: '판정 기준을 저장하지 못했습니다.',
  blocked: {
    training_cutoff:
      '이 모델은 학습할 때 판정 기준을 정하지 못해 합격 후보를 모두 재검으로 보냅니다. 다른 판정 기준은 미리 보기로만 볼 수 있고, 다시 학습해 판정 기준을 정한 뒤에 더 엄격한 기준을 저장할 수 있습니다.',
    normal_label_changed: labelChanged,
    review_all_normal:
      '양품 판정을 모두 재검으로 보내는 중입니다(검증에서 확신도 100%로 합격된 불량이 있거나 확인할 양품 비율이 100%입니다). 이 상태에서는 판정 기준을 저장하지 않습니다.',
    permission: '판정 기준은 프로젝트 담당자나 관리자만 저장할 수 있습니다.',
    same: '저장된 판정 기준과 같은 값입니다.',
    looser:
      '저장된 판정 기준보다 합격이 쉬워지는 값은 이 화면에서 저장할 수 없습니다. 놓친 불량이 늘어날 수 있습니다.',
    more_missed: '놓친 불량이 늘어나는 값은 저장할 수 없습니다.',
  } as Record<SaveBlock, string>,
  confirmTitle: '판정 기준 저장',
  confirmBody: (
    from: string,
    to: string,
    missed: [string, string],
    rejected: [string, string],
    work: [ReviewCounts, ReviewCounts],
    offered = false,
  ) =>
    `판정 기준을 ${from}에서 ${to}로 바꿉니다. ${offered ? '자동 합격을 가정한 ' : ''}검증 결과는 놓친 불량 ${missed[0]} → ${missed[1]}, 과검출 ${rejected[0]} → ${rejected[1]}, ${reviewText(work[0])} → ${reviewText(work[1])}입니다. ${changeScope}`,
  confirm: '저장',
  confirmReset: (from: string, to: string) =>
    `판정 기준을 ${from}에서 자동 판정 기준 ${to}로 되돌립니다. 지금보다 합격이 쉬워지지 않습니다. ${changeScope}`,

  /* 사진 크게 보기 */
  caption: {
    preview: (title: string, value: string, held: boolean) =>
      `판정 기준 ${value} 미리 보기${held ? ' · 자동 합격 보류 중' : ''} · ${title}`,
    truth: (defective: boolean, label: string | null) =>
      `실제 ${label ?? (defective ? '불량' : '양품')}`,
    predicted: (label: string) => `모델 판정 ${label}`,
    score: (task: 'classification' | 'detection', v: number | null) =>
      v === null
        ? task === 'detection'
          ? '박스 없음'
          : '확신도 없음'
        : `${task === 'detection' ? '최고 박스 확신도' : '확신도'} ${scorePercentText(v)}`,
    outcome: (o: Outcome, called = false) =>
      called && o === 'pass' ? '모델이 양품으로 봄' : `이 기준에서 ${evalCharts.zones[o]}`,
    unavailable: '이 사진은 학습 후 지워졌거나 열 수 없습니다.',
  },

  /* 혼동 행렬 */
  confusionHint: '칸을 누르면 그 사진이 열립니다.',
  confusionCellAria: (truth: string, predicted: string, n: number) =>
    `정답 ${truth}, 모델 판정 ${predicted} ${num(n)}장 사진 보기`,
  confusionCaption: (truth: string, predicted: string) => `정답 ${truth} → 모델 판정 ${predicted}`,
} as const;
