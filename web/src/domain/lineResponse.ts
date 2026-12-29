import type { LineResponse, LineResponseCounts, LineResponseGap } from '../api/generated';

/** 제시간에 판정하지 못한 요청의 갈래. 모두 같은 분모(전체 요청)를 쓴다. */
export const MISSES = ['busy', 'timeout', 'late', 'limited', 'failed', 'resent'] as const;
export type Miss = (typeof MISSES)[number];

/** 가장 많은 갈래 하나. 다음 할 일을 이것으로 고른다. 모두 제시간이면 null */
export function mainMiss(t: Pick<LineResponseCounts, Miss>): Miss | null {
  return MISSES.reduce<Miss | null>(
    (most, name) => (t[name] > (most ? t[most] : 0) ? name : most),
    null,
  );
}

/** 기간의 모든 요청이 기록에 있는가. 아니면 전부 제시간이라고도, 비율도, 전체 수도 적지 않는다. */
export function complete(d: Pick<LineResponse, 'incomplete'>): boolean {
  return d.incomplete.length === 0;
}

/** 빠졌을 수 있는 구간을 사유별로 묶는다. 서버가 준 순서를 지킨다. */
export function gapsByReason(gaps: LineResponseGap[]) {
  const out = new Map<LineResponseGap['reason'], LineResponseGap[]>();
  for (const gap of gaps) out.set(gap.reason, [...(out.get(gap.reason) ?? []), gap]);
  return [...out];
}

/** 기한을 보내지 않은 요청에 가정할 기한 입력: 비우면 undefined(서버 기본값), 쓸 수 없는 값이면 null */
export function assumedOf(text: string): number | undefined | null {
  const t = text.trim();
  if (!t) return undefined;
  const v = Number(t);
  return /^\d{1,2}(\.\d{1,3})?$/.test(t) && v > 0 && v <= 60 ? v : null;
}

/** 1초 미만은 ms, 그 이상은 초로 적는다 */
export function durationMs(v: number): string {
  return v < 1000 ? `${Math.round(v)} ms` : `${(v / 1000).toFixed(2)}초`;
}

/** 측정한 요청 간격을 이어 가면 라인 키의 1분 한도를 넘는가. 측정하지 못했으면 말하지 않는다. */
export function overLimit(cycleMs: number | null, perMinute: number): boolean {
  return cycleMs !== null && cycleMs < 60_000 / perMinute;
}

/** 요청 간격. 0.1 ms 아래를 버려 한도(500 ms)보다 짧은 간격이 한도로 보이지 않게 한다. 한도와는 반올림하지 않은 값을 비교한다. */
export function cycleText(ms: number): string {
  return ms < 1000 ? `${Math.floor(10 * ms) / 10} ms` : durationMs(ms);
}

/** 그 간격이 이어질 때 1분의 요청 수. 0.1건 단위로 올려, 한도를 넘는 간격이 한도와 같은 수로 보이지 않게 한다. */
export function paceText(cycleMs: number): string {
  return (Math.ceil(600_000 / cycleMs - 1e-6) / 10).toLocaleString('ko-KR');
}
