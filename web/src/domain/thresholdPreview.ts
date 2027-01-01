import { domainFraction, FULL_DOMAIN, type ScoreDomain } from './scoreAxis';
import type {
  OutcomeCounts,
  PreviewPhoto,
  SweepPoint,
  ThresholdPreview,
} from '../api/evaluationCharts';
import type { ReviewCounts } from './reviewCount';

/**
 * 판정 기준 미리 보기의 순수 계산.
 * 화면에 보이는 숫자는 서버가 기준값마다 계산한 값(sweep)을 그대로 쓴다. 여기서는 사진마다의 판정
 * (어느 사진이 놓친 불량인지, 분포의 어느 칸이 어느 판정인지)을 서버 verdict.py와 같은 규칙으로 다시 계산한다.
 * 같은 규칙인지는 thresholdPreview.test.ts가 서버 숫자와 맞대어 확인한다.
 */

export type Outcome = 'pass' | 'review' | 'fail';

const isScore = (v: number | null | undefined): v is number =>
  typeof v === 'number' && Number.isFinite(v);

/** 정상으로 판정한 사진인가 (분류). 검출은 늘 false */
export function judgedNormal(p: ThresholdPreview, photo: PreviewPhoto): boolean {
  return (
    p.task === 'classification' &&
    photo.predicted !== null &&
    p.normalLabels.includes(photo.predicted)
  );
}

/** 불량으로 판정한 쪽(분류)의 기준. 학습 기준 모델은 고정값, 저장한 기준은 같은 값, 지금 값은 서버가 준 값 */
export function defectThresholdAt(p: ThresholdPreview, t: number): number {
  if (p.defectThreshold !== null) return p.defectThreshold;
  if (t === p.currentThreshold && p.currentDefectThreshold !== null)
    return p.currentDefectThreshold;
  return t;
}

/** 검출: 이 점수 아래는 합격, 이 점수와 기준 사이는 재검 (verdict.detection_verdict) */
export function reviewFloor(t: number): number {
  return Math.max(0.3, t - 0.2);
}

/** 놓친 불량을 서버가 세지 않았으면 null이다. 0으로 쓰지 않는다. */
export type PreviewCounts = Omit<OutcomeCounts, 'missed'> & { missed: number | null };

/**
 * 이 기준에서 모델이 합격 후보로 보는 수. 놓친 불량은 언제나 서버가 센 수다.
 * 자동 합격을 열지 않는 버전의 서버는 opened를 비우고 놓친 불량(passCandidateDefects)과 보류 뒤의 수만 보낸다.
 * 보류는 합격 후보만 재검으로 옮기므로 과검출과 전체 장수는 그대로 쓰고, 재검에서 합격 후보만 뺀다.
 */
export function modelCounts(p: ThresholdPreview, t: number): PreviewCounts {
  const point = pointAt(p, t);
  const own = countOutcomes(p, t, false);
  if (!point) return { ...own, missed: null };
  if (point.opened) return point.opened;
  const { held } = point;
  const missed = point.passCandidateDefects ?? null;
  const reviewGood = held.reviewGood - (own.good - own.rejected - own.reviewGood);
  const reviewDefect = held.reviewDefect - (missed ?? 0);
  return { ...held, missed, reviewGood, reviewDefect, review: reviewGood + reviewDefect };
}

/**
 * 이 기준에서 사람이 확인할 사진과 그 두 부분 (V47): 재검은 모델이 확신하지 못한 사진, 나머지는 보류한 합격 후보다.
 * 놓친 불량을 서버가 세지 않았으면 두 부분을 모른다. 전체를 재검이라고 하지 않는다.
 */
export function previewWork(p: ThresholdPreview, t: number): ReviewCounts {
  const point = pointAt(p, t);
  const { review } = point?.held ?? countOutcomes(p, t, true);
  const own = modelCounts(p, t);
  if (point && own.missed === null) return { review };
  return { review, modelReview: own.review, heldPasses: review - own.review };
}

/**
 * 합격 기준이 없는 모델은 양품으로 본 불량을 확신도와 관계없이 모두 놓친 것으로 센다 (서버 verdict.called_good_counts).
 * 그런 모델인지는 서버가 말한다(noPassLine). 수를 맞추어 짐작하지 않는다.
 */
export const countsCalledGood = (p: ThresholdPreview): boolean =>
  p.task === 'classification' && p.noPassLine === true;

/** 사진마다의 모델 판단. 놓친 불량으로 보이는 사진이 서버가 센 수와 같은 규칙을 따른다. */
export function modelOutcome(p: ThresholdPreview, t: number): (photo: PreviewPhoto) => Outcome {
  const all = countsCalledGood(p);
  return (photo) =>
    all && photo.defective && judgedNormal(p, photo) ? 'pass' : photoOutcome(p, photo, t, false);
}

/** 한도를 넘긴 사진도 재검으로 보내는 수에는 포함한다. 이 사진을 0건 놓침의 근거로 쓰지 않는다. */
export function measuredPreview(p: ThresholdPreview, t: number, counts: PreviewCounts) {
  const floor = Math.min(t, reviewFloor(t));
  const limited =
    p.task === 'detection'
      ? p.photos.filter((row) => isScore(row.overflow) && row.overflow >= floor).length
      : 0;
  const missed = counts.defects && (!limited || counts.missed) ? counts.missed : null;
  const rejected = counts.good && (!limited || counts.rejected) ? counts.rejected : null;
  const passedGood = counts.good ? counts.good - counts.rejected - counts.reviewGood : null;
  return { limited, missed, rejected, passedGood };
}

/** 사진 한 장의 판정. held면 합격이 모두 재검으로 간다 (자동 합격 보류) */
export function photoOutcome(
  p: ThresholdPreview,
  photo: PreviewPhoto,
  t: number,
  held: boolean,
): Outcome {
  let outcome: Outcome;
  if (p.task === 'detection') {
    const s = photo.score;
    if (!isScore(s)) outcome = 'pass';
    else if (s >= t) outcome = 'fail';
    else if (s >= reviewFloor(t)) outcome = 'review';
    else outcome = 'pass';
    const floor = Math.min(t, reviewFloor(t));
    if (isScore(photo.overflow) && photo.overflow >= floor) outcome = 'review';
  } else {
    const normal = judgedNormal(p, photo);
    const cutoff = normal ? t : defectThresholdAt(p, t);
    const c = photo.score;
    if (photo.predicted && !normal && c === null) outcome = 'fail';
    else if (!isScore(c) || !photo.predicted || c < 0 || c > 1 || c < cutoff) outcome = 'review';
    else outcome = normal ? 'pass' : 'fail';
  }
  if (outcome === 'fail' && p.automaticRejectHeld) return 'review';
  return held && outcome === 'pass' ? 'review' : outcome;
}

/** 서버 OutcomeCounts와 같은 모양으로 센다 */
export function countOutcomes(
  p: ThresholdPreview,
  t: number,
  held: boolean,
  photos: readonly PreviewPhoto[] = p.photos,
): OutcomeCounts {
  const c: OutcomeCounts = {
    total: photos.length,
    good: 0,
    defects: 0,
    missed: 0,
    rejected: 0,
    review: 0,
    reviewGood: 0,
    reviewDefect: 0,
  };
  for (const photo of photos) {
    const o = photoOutcome(p, photo, t, held);
    if (photo.defective) c.defects += 1;
    else c.good += 1;
    if (photo.defective && o === 'pass') c.missed += 1;
    if (!photo.defective && o === 'fail') c.rejected += 1;
    if (o === 'review') {
      c.review += 1;
      if (photo.defective) c.reviewDefect += 1;
      else c.reviewGood += 1;
    }
  }
  return c;
}

export type Cell = { defective: boolean; outcome: Outcome };

/** 실제(양품·불량) × 판정(합격·재검·불합격) 칸의 사진 */
export function outcomeCells(
  p: ThresholdPreview,
  t: number,
  held: boolean,
): Record<'good' | 'defect', Record<Outcome, PreviewPhoto[]>> {
  const empty = (): Record<Outcome, PreviewPhoto[]> => ({ pass: [], review: [], fail: [] });
  const cells = { good: empty(), defect: empty() };
  const judge = held ? (x: PreviewPhoto) => photoOutcome(p, x, t, true) : modelOutcome(p, t);
  for (const photo of p.photos)
    cells[photo.defective ? 'defect' : 'good'][judge(photo)].push(photo);
  return cells;
}

/** 기준값 목록(서버 sweep 순서, 오름차순)에서 이 값의 자리. 정확히 없으면 가장 가까운 자리 */
export function sweepIndex(sweep: readonly SweepPoint[], t: number): number {
  let best = 0;
  sweep.forEach((s, i) => {
    if (Math.abs(s.threshold - t) < Math.abs((sweep[best]?.threshold ?? 0) - t)) best = i;
  });
  return best;
}

export function pointAt(p: ThresholdPreview, t: number): SweepPoint | undefined {
  return p.sweep.find((s) => s.threshold === t) ?? p.sweep[sweepIndex(p.sweep, t)];
}

/** 그림에 보이는 점수 구간에서 고를 수 있는 기준값 (오름차순, 중복 없음) */
export function selectableThresholds(sweep: readonly SweepPoint[], domain: ScoreDomain): number[] {
  const inside = sweep.map((s) => s.threshold).filter((v) => v >= domain.from && v <= domain.to);
  return [...new Set(inside)].sort((a, b) => a - b);
}

/** 막대를 놓은 점수에서 가장 가까운, 고를 수 있는 기준값 */
export function nearestThreshold(values: readonly number[], score: number): number | undefined {
  return values.length
    ? values.reduce((a, b) => (Math.abs(b - score) < Math.abs(a - score) ? b : a))
    : undefined;
}

/**
 * 기준 막대의 키 이동. 막대는 그림과 같은 점수 축 위에서 움직이므로, 화살표는 고를 수 있는 다음 값으로,
 * Page Up·Down은 보이는 구간의 10%만큼 옮긴다. 고를 값이 없으면 지금 값, 다루지 않는 키면 undefined.
 */
export function thresholdByKey(
  values: readonly number[],
  t: number,
  key: string,
  domain: ScoreDomain,
): number | undefined {
  const above = values.find((v) => v > t) ?? t;
  const below = values.findLast((v) => v < t) ?? t;
  const page = (domain.to - domain.from) / 10;
  switch (key) {
    case 'ArrowRight':
    case 'ArrowUp':
      return above;
    case 'ArrowLeft':
    case 'ArrowDown':
      return below;
    case 'PageUp':
      return Math.max(above, nearestThreshold(values, t + page) ?? t);
    case 'PageDown':
      return Math.min(below, nearestThreshold(values, t - page) ?? t);
    case 'Home':
      return values[0] ?? t;
    case 'End':
      return values.at(-1) ?? t;
    default:
      return undefined;
  }
}

/** t가 ref보다 엄격하거나 같은가 (합격이 더 어려워지는 쪽) */
export function stricterOrEqual(p: ThresholdPreview, t: number, ref: number): boolean {
  return p.stricter === 'higher' ? t >= ref : t <= ref;
}

export type SaveBlock =
  NonNullable<ThresholdPreview['fixedReason']> | 'permission' | 'same' | 'looser' | 'more_missed';

/**
 * 이 값으로 저장할 수 있는가. 이 화면은 합격을 쉽게 만드는 저장을 하지 않는다:
 * 지금보다 느슨한 쪽, 놓친 불량이 늘어나는 값, 서버가 프로젝트 기준을 쓰지 않는 모델은 막는다.
 */
export function saveBlock(p: ThresholdPreview, t: number, canManage: boolean): SaveBlock | null {
  if (p.fixedReason) return p.fixedReason;
  if (!p.adjustable) return 'training_cutoff';
  if (!canManage) return 'permission';
  if (t === p.currentThreshold) return 'same';
  if (!stricterOrEqual(p, t, p.currentThreshold)) return 'looser';
  const now = pointAt(p, p.currentThreshold);
  const next = pointAt(p, t);
  if (
    !now ||
    !next ||
    next.passCandidateDefects > now.passCandidateDefects ||
    (now.testPassCandidateDefects != null &&
      (next.testPassCandidateDefects == null ||
        next.testDefects !== now.testDefects ||
        next.testPassCandidateDefects > now.testPassCandidateDefects))
  )
    return 'more_missed';
  return null;
}

/** 프로젝트 기준을 지우고 서버 기본값으로 돌아가도 되는가 (기본값이 지금보다 엄격하거나 같을 때만) */
export function canReset(p: ThresholdPreview, canManage: boolean): boolean {
  if (p.source !== 'project') return false;
  const block = saveBlock(p, p.selectedThreshold, canManage);
  return block === null || block === 'same';
}

/** 판단 요약이 보이는 놓친 불량, 양품으로 오분류한 불량, 위치를 찾지 못한 불량 사진의 수 */
export interface DecidedMisses {
  missed?: number | null;
  misclassifiedDefects?: number | null;
  missedLocations?: number | null;
}

/**
 * 결과 화면에서 판정 기준 카드를 접어도 되는가.
 * 검증과 시험 모두에서 불량으로 재서 놓친 불량이 없고, 기준이 처음 정한 값 그대로이며, 자동 합격이 보류되지 않았을 때만 접는다.
 * 하나라도 어긋나거나 재지 못했으면(점수 없음, 시험 없음, 시험 불량 0장) 펼친다. 한계는 접힌 카드 안에 숨기지 않는다.
 * decided는 같은 화면의 판단 요약이 쓰는 평가(시험이 있으면 시험, 없으면 검증)의 수다.
 */
export function canFoldPreview(p: ThresholdPreview, decided: DecidedMisses): boolean {
  if (p.automaticPassHeld || p.photos.some((photo) => !isScore(photo.score))) return false;
  if (!p.photos.some((photo) => photo.defective)) return false;
  const now = pointAt(p, p.currentThreshold);
  const measured = measuredPreview(p, p.currentThreshold, modelCounts(p, p.currentThreshold));
  if (measured.missed !== 0 || measured.limited > 0) return false;
  // 자동 합격을 열지 않는 버전의 서버는 test를 비우고 합격 후보가 되는 불량의 수만 보낸다.
  const missed = now?.test?.missed ?? now?.testPassCandidateDefects;
  if (!(now?.test?.defects ?? now?.testDefects) || missed == null || missed > 0) return false;
  if (decided.missed !== 0) return false;
  if ((decided.misclassifiedDefects ?? 0) > 0 || (decided.missedLocations ?? 0) > 0) return false;
  if (p.photos.some((photo) => photo.defective && judgedNormal(p, photo))) return false;
  if (p.source === 'project' || p.source === 'calibration') return false;
  if (p.currentThreshold !== p.selectedThreshold) return false;
  return !p.fixedReason && !p.automaticRejectHeld;
}

/* ---------- 분포 칸 ---------- */

export const BIN_COUNT = 50;

/**
 * 점수를 구간(기본 0~1)의 50칸으로 나눈 자리. 점수가 없으면 null, 구간 아래이면 -1.
 * 0~1 구간이면 2%씩이다.
 */
export function binOf(score: number | null, domain: ScoreDomain = FULL_DOMAIN): number | null {
  if (!isScore(score)) return null;
  if (score < domain.from - 1e-12) return -1;
  const f = domainFraction(domain, Math.min(1, Math.max(0, score)));
  return Math.min(BIN_COUNT - 1, Math.floor(f * BIN_COUNT + 1e-9));
}

export interface HistogramBin {
  good: PreviewPhoto[];
  /** 지금 기준에서 합격으로 처리되는 불량 (놓친 불량) */
  missed: PreviewPhoto[];
  /** 그 밖의 불량 (재검·불합격) */
  caught: PreviewPhoto[];
}

export interface HistogramLane {
  key: 'normal' | 'defect' | 'all';
  bins: HistogramBin[];
  /** 상한이 경계일 때 폭이 없는 100% 지점을 마지막 구간과 분리한다. */
  exact?: HistogramBin;
  /** 점수가 없는 사진 (검출: 박스 없음) */
  none: HistogramBin;
  /** 확대한 구간보다 점수가 낮은 사진 (0~1 전체를 그리면 늘 비어 있다) */
  below: HistogramBin;
}

const emptyBin = (): HistogramBin => ({ good: [], missed: [], caught: [] });

/** 분류는 정상으로 판정한 사진과 불량으로 판정한 사진의 두 줄, 검출은 한 줄. 칸은 domain을 50칸으로 나눈다 */
export function histogramLanes(
  p: ThresholdPreview,
  t: number,
  domain: ScoreDomain = FULL_DOMAIN,
): HistogramLane[] {
  // 손잡이를 움직여도 막대 위치가 바뀌지 않도록 처음부터 분리한다.
  const hasExact = p.photos.some((row) => row.score === 1);
  const make = (key: HistogramLane['key']): HistogramLane => ({
    key,
    bins: Array.from({ length: BIN_COUNT }, emptyBin),
    none: emptyBin(),
    below: emptyBin(),
    exact: hasExact ? emptyBin() : undefined,
  });
  const lanes = p.task === 'classification' ? [make('normal'), make('defect')] : [make('all')];
  const judge = modelOutcome(p, t);
  for (const photo of p.photos) {
    const lane = p.task === 'classification' && !judgedNormal(p, photo) ? lanes[1]! : lanes[0]!;
    const index = binOf(photo.score, domain);
    const bin =
      photo.score === 1 && lane.exact
        ? lane.exact
        : index === null
          ? lane.none
          : index < 0
            ? lane.below
            : lane.bins[index]!;
    // 놓친 불량은 보류와 관계없이 모델 판단으로 표시한다 (보류가 풀리면 합격되는 불량)
    if (!photo.defective) bin.good.push(photo);
    else if (judge(photo) === 'pass') bin.missed.push(photo);
    else bin.caught.push(photo);
  }
  return lanes;
}

/** 줄마다 판정 구간 [from, to) — 그림의 바탕색 */
export function laneZones(
  p: ThresholdPreview,
  lane: HistogramLane['key'],
  t: number,
): { from: number; to: number; outcome: Outcome }[] {
  if (lane === 'normal')
    return [
      { from: 0, to: t, outcome: 'review' },
      { from: t, to: 1, outcome: 'pass' },
    ];
  if (lane === 'defect') {
    if (p.automaticRejectHeld) return [{ from: 0, to: 1, outcome: 'review' }];
    const d = defectThresholdAt(p, t);
    return [
      { from: 0, to: d, outcome: 'review' },
      { from: d, to: 1, outcome: 'fail' },
    ];
  }
  const floor = Math.min(t, reviewFloor(t));
  const zones: { from: number; to: number; outcome: Outcome }[] = [
    { from: 0, to: floor, outcome: 'pass' },
    { from: floor, to: t, outcome: 'review' },
    { from: t, to: 1, outcome: 'fail' },
  ];
  return zones.filter((z) => z.to > z.from || z.outcome === 'fail');
}

/**
 * 0.7201 → "0.7201", 0.7 → "0.70" (기준값은 소수 둘째 자리 이상으로 쓴다).
 * 1보다 작은 값은 "1.00"으로 반올림하지 않는다: 0.99996 → "0.99996".
 */
export function formatThreshold(t: number): string {
  let digits = 4;
  let fixed = t.toFixed(digits);
  while (t < 1 && Number(fixed) >= 1 && digits < 6) {
    digits += 1;
    fixed = (Math.floor(t * 10 ** digits) / 10 ** digits).toFixed(digits);
  }
  const s = fixed.replace(/0+$/, '');
  const [whole, frac = ''] = s.split('.');
  return `${whole}.${frac.padEnd(2, '0')}`;
}
