import type { AnomalyCounts, AnomalyPhoto, AnomalyResults } from '../api/anomaly';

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

/** 0: 놓친 불량(불량을 합격으로), 1: 과검출(양품을 불량으로), 2: 맞게 판정한 사진 */
export function anomalyReviewOrder(photo: AnomalyPhoto): 0 | 1 | 2 {
  if (photo.label === 'defect' && photo.verdictAtThreshold === 'OK') return 0;
  if (photo.label === 'good' && photo.verdictAtThreshold !== 'OK') return 1;
  return 2;
}

export type AnomalyGroupKind = 'missed' | 'falseAlarm' | 'correct';

export interface AnomalyGroup {
  kind: AnomalyGroupKind;
  items: AnomalyPhoto[];
}

/**
 * 결과 사진 묶음: 놓친 불량 → 과검출 → 맞게 판정한 사진.
 * 묶음 안에서는 시험 사진을 검증(기준 설정) 사진보다 먼저, 그다음 기준에서 먼 순서(가장 틀린 것)로 놓는다.
 */
export function groupAnomalyPhotos(photos: readonly AnomalyPhoto[], threshold: number) {
  const kinds: AnomalyGroupKind[] = ['missed', 'falseAlarm', 'correct'];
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

/**
 * 점수를 보여 줄 자릿수. 이상 점수는 0~1이지만 사진끼리 차이가 작아(예: 0.956~0.966)
 * 소수 셋째 자리에서 갈리는 일이 많다. 점수 폭이 좁으면 넷째 자리까지 보인다.
 */
export function scoreDigits(scores: readonly number[]): 3 | 4 {
  const valid = scores.filter(isValidScore);
  if (valid.length < 2) return 3;
  return Math.max(...valid) - Math.min(...valid) < 0.05 ? 4 : 3;
}

export const formatScore = (score: number, digits: number): string => score.toFixed(digits);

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
  const values = [...scores.filter(isValidScore), ...thresholds.filter(isValidScore)];
  if (values.length === 0) return { min: 0, max: 1, step: 0.001 };
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const pad = Math.max((hi - lo) * 0.15, 0.002);
  const digits = hi - lo < 0.05 ? 4 : 3;
  const unit = 10 ** -digits;
  const min = Math.max(0, Math.floor((lo - pad) / unit) * unit);
  const max = Math.min(1, Math.ceil((hi + pad) / unit) * unit);
  return { min: round(min, digits), max: round(max, digits), step: unit };
}

const round = (n: number, digits: number) => Number(n.toFixed(digits));

/**
 * 시험 불량으로 말할 수 있는 것. 부품 단위 집계와 서버가 계산한 단측 95% 상한을 평이한 경우로 나눈다.
 * - none: 시험에 불량이 없어 놓치는 비율을 확인하지 못함
 * - unbounded: 시험 수가 너무 적어 상한이 100%에 가까움 (말할 수 있는 것이 없음)
 * - caught / missed: 상한을 백분율 정수로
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
  const upper = Math.ceil(parts.missRateUpper95 * 100);
  if (upper >= 95) return { kind: 'unbounded', parts: n, missed: k };
  return k === 0
    ? { kind: 'caught', parts: n, upper }
    : { kind: 'missed', parts: n, missed: k, upper };
}
