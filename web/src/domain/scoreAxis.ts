/**
 * 점수 분포 그림의 축: 운영 구간 확대, 눈금, 퍼센트 표기.
 *
 * 분류 모델의 확신도는 대부분 0.99~1.00에 몰린다. 0~1 축에 2%씩 50칸을 그리면 거의 모든 사진이
 * 마지막 칸 하나에 들어가고 기준값(예: 0.9976)이 막대 오른쪽 끝에 붙는다. 그래서 기준값들과
 * 사진의 절반 이상이 들어가는 가장 좁은 "운영 구간"을 골라 그 구간을 50칸으로 나눠 그린다.
 * 구간 아래의 사진은 왼쪽의 "구간 아래" 칸 하나에 모은다(사진이 그림에서 사라지지 않는다).
 */

export interface ScoreDomain {
  from: number;
  to: number;
}

export const FULL_DOMAIN: ScoreDomain = { from: 0, to: 1 };

/** 확대할 때 쓰는 구간의 아래 끝 후보 (위 끝은 늘 1) */
const FLOORS = [0.9, 0.95, 0.98, 0.99, 0.995, 0.998, 0.999, 0.9995, 0.9998, 0.9999];

const finite = (v: number | null | undefined): v is number =>
  typeof v === 'number' && Number.isFinite(v);

/**
 * 운영 구간. 기준값들(marks)이 구간 안쪽(왼쪽 끝에서 구간 폭의 10% 이상 떨어진 곳)에 있고
 * 점수가 있는 사진의 절반 이상이 구간 안에 드는 가장 좁은 [floor, 1]을 고른다.
 * 그런 구간이 0.9보다 넓으면(점수가 고르게 퍼져 있으면) 확대하지 않고 null을 준다.
 */
export function focusDomain(
  scores: readonly (number | null | undefined)[],
  marks: readonly (number | null | undefined)[],
  selectable?: readonly number[],
): ScoreDomain | null {
  const s = scores.filter(finite);
  if (s.length === 0) return null;
  const m = marks.filter(finite);
  let best: ScoreDomain | null = null;
  for (const floor of FLOORS) {
    const margin = (1 - floor) * 0.1;
    if (m.some((v) => v < floor + margin || v > 1)) break;
    // 고를 수 있는 값이 하나뿐이면 기준 막대가 움직이지 않는다.
    if (selectable && new Set(selectable.filter((v) => v >= floor && v <= 1)).size < 2) break;
    const inside = s.filter((v) => v >= floor).length;
    if (inside * 2 < s.length) break;
    best = { from: floor, to: 1 };
  }
  return best;
}

/** 0~1 점수의 이 구간 안 자리 (0~1). 구간 밖은 끝에 붙인다 */
export function domainFraction(d: ScoreDomain, v: number): number {
  const span = d.to - d.from;
  if (span <= 0) return 0;
  return Math.min(1, Math.max(0, (v - d.from) / span));
}

/** 구간 폭에 맞는 눈금 간격 (0~1 단위). 눈금이 대략 5~11개가 되게 한다 */
export function tickStep(d: ScoreDomain): number {
  const span = d.to - d.from;
  const raw = span / 10;
  const pow = 10 ** Math.floor(Math.log10(raw));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * pow >= raw - 1e-12) return m * pow;
  return 10 * pow;
}

/** 눈금 값 (0~1 단위, 오름차순, 양 끝 포함) */
export function ticks(d: ScoreDomain): number[] {
  const step = tickStep(d);
  const out: number[] = [];
  const first = Math.ceil(d.from / step - 1e-9);
  for (let i = first; i * step <= d.to + 1e-9; i++) out.push(round12(i * step));
  return out;
}

const round12 = (v: number) => Math.round(v * 1e12) / 1e12;

/** 눈금을 퍼센트로 쓸 때의 소수 자리 (간격 0.1%면 1자리) */
export function tickDecimals(d: ScoreDomain): number {
  const stepPct = tickStep(d) * 100;
  if (stepPct >= 1 - 1e-9) return 0;
  return Math.min(4, Math.ceil(-Math.log10(stepPct) - 1e-9));
}

/**
 * 0~1 값을 퍼센트 숫자로 쓴다. 소수 자리는 decimals 이상이며, 1보다 작은 값은 절대 "100"이 되지 않게
 * 반올림해서 100이 되면 자리를 늘린다(0.9996 → "99.96", 0.99996 → "99.996"). 정확히 1이면 "100".
 */
export function percentText(v: number, decimals = 0): string {
  if (!Number.isFinite(v)) return '—';
  if (v >= 1) return '100';
  if (v <= 0) return '0';
  for (let d = Math.max(0, decimals); d <= 6; d++) {
    const scale = 10 ** d;
    const rounded = Math.round(v * 100 * scale) / scale;
    if (rounded < 100) return rounded.toFixed(d);
  }
  return (Math.floor(v * 1e8) / 1e6).toFixed(6);
}

/** 기준값의 퍼센트: 기준값 표기(소수 넷째 자리까지)와 같은 정밀도로 쓴다. 0.9976 → "99.76" */
export function thresholdPercent(t: number, formatted: string): string {
  const frac = formatted.split('.')[1]?.length ?? 0;
  return percentText(t, Math.max(0, frac - 2));
}
