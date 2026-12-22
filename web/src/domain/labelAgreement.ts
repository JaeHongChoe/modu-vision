import type { Project } from '../api/types';
import { comparedPercent } from './drift';
import { scorePercentText } from './thresholdText';
import type { LabelAgreementView } from '../api/labelQuality';

/**
 * 두 사람 라벨의 종류별 일치 점수. 서버 backend/api/v2/label_quality.py와 같은 규칙이다 (가짜 어댑터와 시험이 쓴다).
 *
 * - 박스: 같은 종류끼리 IoU가 큰 쌍부터 한 번씩 짝을 짓고(IoU 0.1 미만은 다른 결함), 점수 = 짝의 IoU 합 ÷ (먼저 수 + 다시 수 − 짝 수).
 *   짝이 없는 박스는 0점으로 들어가므로 빠뜨린 결함과 더 그린 박스가 모두 점수를 낮춘다.
 * - 사진 이름표: 같으면 1, 다르면 두 이름표 모두 0.
 * - 사진 전체 점수는 가장 낮은 종류의 점수다. 한쪽에만 있는 결함이 하나라도 있으면 기준 미달로 본다.
 */

/** 분류와 이상 영역은 사진 전체에 하나의 이름표를 붙인다. */
export function wholeImageLabel(task: string | undefined): boolean {
  return task === 'classification' || task === 'anomaly';
}

/** 사진 이름표의 missedByFirst는 두 번째만 고른 이름표 수다. 양품도 한 건이므로 누락 방향은 별도로 판단한다. */
export function reviewDifference(
  result: Pick<LabelAgreementView, 'task' | 'missedByFirst' | 'firstLabel' | 'secondLabel'>,
  project?: Pick<Project, 'normalLabel' | 'legacyNormalLabels'>,
): 'first' | 'second' | 'labels' | null {
  if (!wholeImageLabel(result.task)) return result.missedByFirst > 0 ? 'first' : null;
  const { firstLabel: first, secondLabel: second } = result;
  if (first === second) return null;
  if (!first || !second) return 'labels';
  const normal =
    result.task === 'anomaly'
      ? ['good']
      : project?.normalLabel
        ? [project.normalLabel]
        : project?.legacyNormalLabels;
  if (!normal?.length || normal.includes(first) === normal.includes(second)) return 'labels';
  return normal.includes(first) ? 'first' : 'second';
}

export interface PlainBox {
  cls: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface ClassRow {
  cls: string;
  unit: 'photo' | 'box' | 'pixel';
  first: number;
  second: number;
  matched: number;
  score: number;
  missedByFirst: number;
  missedBySecond: number;
}

export const MATCH_MIN = 0.1;
export const DEFAULT_THRESHOLD = 0.5;

export function boxIou(a: PlainBox, b: PlainBox): number {
  const ix = Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x));
  const iy = Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
  const inter = ix * iy;
  const union = a.w * a.h + b.w * b.h - inter;
  return union > 0 ? inter / union : 0;
}

/** IoU가 큰 쌍부터 한 번씩 짝을 짓고 짝의 IoU를 돌려준다 */
export function matchBoxes(first: PlainBox[], second: PlainBox[]): number[] {
  const pairs: [number, number, number][] = [];
  first.forEach((a, i) => second.forEach((b, j) => pairs.push([boxIou(a, b), i, j])));
  pairs.sort((p, q) => q[0] - p[0] || p[1] - q[1] || p[2] - q[2]);
  const usedA = new Set<number>();
  const usedB = new Set<number>();
  const matched: number[] = [];
  for (const [iou, i, j] of pairs) {
    if (iou < MATCH_MIN) break;
    if (usedA.has(i) || usedB.has(j)) continue;
    usedA.add(i);
    usedB.add(j);
    matched.push(iou);
  }
  return matched;
}

export function boxAgreement(first: PlainBox[], second: PlainBox[]): ClassRow[] {
  const classes = [...new Set([...first, ...second].map((b) => b.cls))].sort();
  return classes.map((cls) => {
    const a = first.filter((b) => b.cls === cls);
    const b = second.filter((x) => x.cls === cls);
    const matched = matchBoxes(a, b);
    const total = a.length + b.length - matched.length;
    return {
      cls,
      unit: 'box',
      first: a.length,
      second: b.length,
      matched: matched.length,
      score: total ? matched.reduce((s, v) => s + v, 0) / total : 1,
      missedByFirst: b.length - matched.length,
      missedBySecond: a.length - matched.length,
    };
  });
}

export function labelAgreement(first: string | null, second: string | null): ClassRow[] {
  if (first === second)
    return first === null
      ? []
      : [
          {
            cls: first,
            unit: 'photo',
            first: 1,
            second: 1,
            matched: 1,
            score: 1,
            missedByFirst: 0,
            missedBySecond: 0,
          },
        ];
  return [first, second]
    .filter((c): c is string => c !== null)
    .sort()
    .map((cls) => ({
      cls,
      unit: 'photo',
      first: Number(first === cls),
      second: Number(second === cls),
      matched: 0,
      score: 0,
      missedByFirst: Number(second === cls),
      missedBySecond: Number(first === cls),
    }));
}

export function summarize(rows: ClassRow[], threshold: number) {
  const overall = rows.length ? Math.min(...rows.map((r) => r.score)) : 1;
  const missedByFirst = rows.reduce((s, r) => s + r.missedByFirst, 0);
  return {
    overall,
    missedByFirst,
    below: overall < threshold || missedByFirst > 0 || rows.some((r) => r.missedBySecond > 0),
  };
}

/** 한 종류의 줄이 기준 미달인가: 점수가 기준보다 낮거나 한쪽에만 있는 결함이 있다 */
export function rowBelow(row: ClassRow, threshold: number): boolean {
  return row.score < threshold || row.missedByFirst > 0 || row.missedBySecond > 0;
}

/** 일치 기준의 어느 쪽인지, 0%와 100%에 실제로 닿았는지를 보존합니다. */
export function scoreText(score: number, threshold?: number | null): string {
  if (!Number.isFinite(score) || score < 0.005 || score >= 0.995) return scorePercentText(score);
  if (threshold != null) return comparedPercent(score, threshold);
  return `${Math.round(score * 100)}%`;
}
