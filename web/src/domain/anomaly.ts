import { anomaly as M } from '../messages';
import { upperPercent } from './passEvidence';
import type {
  AnomalyCounts,
  AnomalyPhoto,
  AnomalyResults,
  AnomalyThresholds,
  AnomalyPrediction,
} from '../api/anomaly';

/** 시험 결과가 3판이면 독립 불량 확인에 쓴 합격 후보 기준을 고정한다. 운영 정책은 이전 모델도 3판일 수 있다. */
export const fixedAnomalyThreshold = (results: AnomalyResults) =>
  results.policyVersion === 3 && results.onlyGoodCalibration !== true;

/** 합격 후보 경계는 미만, 불합격 경계는 이상이다. 반올림 전에 구간을 확인한다. */
export function anomalyBand(p: AnomalyThresholds & { score: number; threshold: number }) {
  const pass = p.passThreshold ?? p.threshold;
  const fail = p.failThreshold === undefined ? p.threshold : p.failThreshold;
  const band = fail !== null && p.score >= fail ? 'fail' : p.score < pass ? 'pass' : 'review';
  return { pass, fail, band } as const;
}

/** 단일 사진은 시험용 이진 구분이 아니라 운영 판정과 같은 두 경계를 사용한다. */
export function judgmentSentence(p: AnomalyPrediction, fmt: (n: number) => string) {
  if (p.processingError || p.score === null) return M.processingFailed;
  if (p.threshold === null) return M.judgeNoThreshold;
  const score = fmt(p.score);
  const { pass, fail, band } = anomalyBand({ ...p, score: p.score, threshold: p.threshold });
  const rounded = [pass, fail].some(
    (bound) => bound !== null && p.score !== bound && score === fmt(bound),
  );
  let reason;
  if (p.verdict === 'NG') reason = M.judgeNg(score, fmt(fail ?? p.threshold));
  else if (p.verdict === 'OK') reason = M.judgeOk(score, fmt(pass));
  else if (band === 'pass') reason = M.judgeReview(score, fmt(pass));
  else if (fail === null) reason = M.judgeNoReject(score, fmt(pass));
  else reason = M.judgeBetween(score, fmt(pass), fmt(fail));
  return rounded ? `${reason} ${M.judgeRounded}` : reason;
}

/** Preview only. Match the server's inclusive boundary and count failed photos as REVIEW. */
export function previewAnomalyCounts(
  photos: readonly AnomalyPhoto[],
  split: AnomalyPhoto['split'],
  threshold: number,
): AnomalyCounts {
  const counts = { good: 0, defects: 0, flaggedGood: 0, missedDefects: 0, processingFailures: 0 };
  for (const photo of photos) {
    if (photo.split !== split) continue;
    const { score } = photo;
    const valid = isValidScore(score);
    const isOk = valid && score < threshold;
    if (!valid) counts.processingFailures += 1;
    if (photo.label === 'good') {
      counts.good += 1;
      if (!isOk) counts.flaggedGood += 1;
    } else {
      counts.defects += 1;
      if (isOk) counts.missedDefects += 1;
    }
  }
  return counts;
}

const isValidScore = (score: number | null): score is number =>
  score !== null && Number.isFinite(score) && score >= 0 && score <= 1;

/**
 * 담당자가 정한 기준을 지웠을 때 서버가 쓰는 합격 후보 기준 (backend/api/v2/anomaly.py assessment와 같은 계산).
 * 경계가 하나인 이전 모델은 검증에서 정한 값이다. 계산할 근거가 결과에 없으면 null: 모르는 값을 지어내지 않는다.
 */
export function automaticPassThreshold(
  facts: AnomalyResults & { targetReviewShare?: number | null },
): number | null {
  if (facts.failThreshold === undefined) return facts.calibration.threshold;
  const share = facts.targetReviewShare;
  if (share == null) return null;
  const scores = (label: AnomalyPhoto['label']) =>
    facts.photos
      .filter((p) => p.split === 'val' && p.label === label)
      .map((p) => p.score)
      .filter(isValidScore)
      .sort((a, b) => a - b);
  const good = scores('good');
  const cut = good[Math.min(good.length - 1, Math.floor((1 - share) * good.length))] ?? 0;
  return Math.min(cut, scores('defect')[0] ?? cut);
}

/** 기준을 from에서 to로 올리면 새로 합격 후보가 되는 저장된 사진 (점수가 기준 미만이면 합격 후보) */
export function addedPassPhotos(photos: readonly AnomalyPhoto[], from: number, to: number) {
  const added = photos.filter((p) => isValidScore(p.score) && p.score >= from && p.score < to);
  return {
    total: photos.length,
    photos: added.length,
    defects: added.filter((p) => p.label === 'defect').length,
  };
}

/** 점수 없는 사진을 잡아낸 불량이나 과검출된 양품에 더하지 않는다. */
export function scoredAnomalyCounts(counts: AnomalyCounts, photos: readonly AnomalyPhoto[]) {
  if (!counts.processingFailures) return counts;
  let missingGood = 0;
  let missingDefect = 0;
  for (const p of photos) {
    if (p.split !== 'test' || isValidScore(p.score)) continue;
    if (p.label === 'good') missingGood++;
    else missingDefect++;
  }
  return {
    ...counts,
    good: counts.good - missingGood,
    defects: counts.defects - missingDefect,
    flaggedGood: counts.flaggedGood - missingGood,
  };
}

/** 0: 놓친 불량(불량을 합격으로), 1: 과검출(양품을 불량으로), 2: 점수 없음, 3: 맞게 판정한 사진 */
export function anomalyReviewOrder(photo: AnomalyPhoto): 0 | 1 | 2 | 3 {
  if (!isValidScore(photo.score)) return 2;
  if (photo.label === 'defect' && photo.verdictAtThreshold === 'OK') return 0;
  if (photo.label === 'good' && photo.verdictAtThreshold !== 'OK') return 1;
  return 3;
}

export type AnomalyGroupKind = 'missed' | 'falseAlarm' | 'failed' | 'correct';

export interface AnomalyGroup {
  kind: AnomalyGroupKind;
  items: AnomalyPhoto[];
}

/**
 * 결과 사진 묶음: 놓친 불량 → 과검출 → 점수 없음 → 맞게 판정한 사진.
 * 묶음 안에서는 시험 사진을 검증(기준 설정) 사진보다 먼저, 그다음 기준에서 먼 순서(가장 틀린 것)로 놓는다.
 */
export function groupAnomalyPhotos(photos: readonly AnomalyPhoto[], threshold: number) {
  const kinds: AnomalyGroupKind[] = ['missed', 'falseAlarm', 'failed', 'correct'];
  const groups: AnomalyGroup[] = kinds.map((kind) => ({ kind, items: [] }));
  for (const p of photos) groups[anomalyReviewOrder(p)]?.items.push(p);
  const distance = (p: AnomalyPhoto) =>
    isValidScore(p.score) ? Math.abs(p.score - threshold) : Number.POSITIVE_INFINITY;
  for (const g of groups)
    g.items.sort(
      (a, b) =>
        Number(a.split === 'val') - Number(b.split === 'val') ||
        (g.kind === 'correct' ? 0 : distance(b) - distance(a)) ||
        a.name.localeCompare(b.name),
    );
  return groups.filter((g) => g.items.length > 0);
}

/** 사진이 많아도 점수 전체를 함수의 인수로 넘기지 않는다. */
function scoreRange(scores: readonly number[]) {
  let lo = Infinity;
  let hi = -Infinity;
  let count = 0;
  for (const score of scores) {
    if (!isValidScore(score)) continue;
    lo = Math.min(lo, score);
    hi = Math.max(hi, score);
    count++;
  }
  return { lo, hi, count };
}

/** 점수 폭이 좁거나 사진과 경계가 반올림 때문에 같아 보이면 넷째 자리까지 표시한다. */
export function scoreDigits(
  scores: readonly number[],
  thresholds: readonly (number | null | undefined)[] = [],
): 3 | 4 {
  const { lo, hi, count } = scoreRange(scores);
  if (count >= 2 && hi - lo < 0.05) return 4;
  for (const threshold of thresholds) {
    if (!isValidThreshold(threshold)) continue;
    const shown = formatScore(threshold, 3);
    if (
      scores.some(
        (s) =>
          isValidScore(s) &&
          s !== threshold &&
          Math.abs(s - threshold) <= 0.001 &&
          formatScore(s, 3) === shown,
      )
    )
      return 4;
  }
  return 3;
}

export const formatScore = (score: number, digits: number): string => score.toFixed(digits);

/** 반올림한 표기가 같을 때만 원래 점수와 경계의 관계를 함께 읽는다. */
export function scoreRelation(score: number | null, threshold: number, fmt: (n: number) => string) {
  if (!isValidScore(score) || fmt(score) !== fmt(threshold)) return '';
  return score === threshold ? M.scoreEqual : score < threshold ? M.scoreBelow : M.scoreAbove;
}

/** 나란히 설명하는 두 경계가 반올림 때문에 같은 값으로 보이지 않게 한다. */
export function thresholdFormatter(digits: number, thresholds: (number | null | undefined)[]) {
  const values = new Set(thresholds.filter(isValidThreshold));
  for (let precision = digits; precision <= 16; precision++) {
    const fmt = (score: number) => formatScore(score, precision);
    if (new Set([...values].map(fmt)).size === values.size) return fmt;
  }
  return String;
}

function isValidThreshold(value: number | null | undefined): value is number {
  return value != null && isValidScore(value);
}

export interface ThresholdRange {
  min: number;
  max: number;
  step: number;
}

/**
 * 기준 막대의 범위: 0~1 전체가 아니라 실제 점수와 지금 기준이 놓인 구간만 넓혀 보인다.
 * 그래야 막대를 조금 움직여도 미리 보기가 바뀐다.
 */
export function thresholdRange(scores: readonly number[], ...thresholds: number[]): ThresholdRange {
  const { lo, hi, count } = scoreRange([...scores, ...thresholds]);
  if (count === 0) return { min: 0, max: 1, step: 0.001 };
  const pad = Math.max((hi - lo) * 0.15, 0.002);
  const digits = hi - lo < 0.05 ? 4 : 3;
  const unit = 10 ** -digits;
  const min = Math.max(0, Math.floor((lo - pad) / unit) * unit);
  const max = Math.min(1, Math.ceil((hi + pad) / unit) * unit);
  return { min: round(min, digits), max: round(max, digits), step: unit };
}

const round = (n: number, digits: number) => Number(n.toFixed(digits));

/** 0~1의 유효한 기준에 막대 한 칸(0.001 또는 0.0001)을 더한다. 입력한 더 작은 자릿수도 보존한다. */
export function moveThreshold(draft: string, step: number, direction: 1 | -1): string {
  // 긴 입력과 지수 표기는 숫자로 한 번 정규화하여 계산 자릿수를 제한한다.
  const source = /^(?:0?\.\d{1,24}|[01])$/.test(draft) ? draft : String(Number(draft));
  const [mantissa = '', exponent = '0'] = source.split('e-');
  const [units = '', fraction = ''] = mantissa.split('.');
  const places = fraction.length + Number(exponent);
  const digits = Math.round(-Math.log10(step));
  const scale = Math.max(places, digits);
  const base = BigInt(units + fraction) * 10n ** BigInt(scale - places);
  const next = base + BigInt(direction) * 10n ** BigInt(scale - digits);
  if (next <= 0n) return '0';
  if (next >= 10n ** BigInt(scale)) return '1';
  return '0.' + next.toString().padStart(scale, '0');
}

/**
 * 시험 불량으로 말할 수 있는 것. 부품 단위 집계와 서버가 계산한 단측 95% 상한을 평이한 경우로 나눈다.
 * - none: 시험에 불량이 없어 놓치는 비율을 확인하지 못함
 * - unbounded: 시험 수가 너무 적어 상한이 100%에 가까움 (말할 수 있는 것이 없음)
 * - caught / missed: 상한을 백분율 소수 첫째 자리까지 올림
 */
export type MissStatement =
  | { kind: 'none' }
  | { kind: 'unbounded'; parts: number; missed: number }
  | { kind: 'caught'; parts: number; upper: number }
  | { kind: 'missed'; parts: number; missed: number; upper: number };

export function missStatement(parts: AnomalyResults['independentParts']): MissStatement {
  const n = parts.defects;
  const k = parts.missedDefects;
  if (n === 0 || parts.missRateUpper95 === null) return { kind: 'none' };
  const upper = upperPercent(parts.missRateUpper95);
  if (upper >= 95) return { kind: 'unbounded', parts: n, missed: k };
  return k === 0
    ? { kind: 'caught', parts: n, upper }
    : { kind: 'missed', parts: n, missed: k, upper };
}
