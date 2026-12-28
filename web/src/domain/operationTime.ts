import type { OperationDay } from '../api/generated';
import { clock, wallText } from './clock';
import { siteDay, siteZone } from './siteTime';

/** 가짜 서버와 날짜 API가 없는 이전 버전 전용. 현행 서버의 날짜와 섞지 않는다. 날짜는 현장 시간대에서 나눈다. */
export function browserDay(now = new Date()): OperationDay {
  const timeZone = siteZone();
  const day = siteDay(now);
  return {
    timeZone,
    day,
    start: operationBound(day, false, timeZone)!,
    end: operationBound(day, true, timeZone)!,
    now: now.toISOString(),
  };
}

export function operationStamp(iso: string | null | undefined, zone: string, seconds = false) {
  if (!iso || !Number.isFinite(Date.parse(iso))) return null;
  try {
    return wallText(zone, Date.parse(iso), seconds);
  } catch {
    return null;
  }
}

/** 서버 날짜의 첫 순간. 종료일은 다음 날의 첫 순간까지로 한다. 자정이 없는 날에도 24시간을 더하지 않는다. */
export function operationBound(text: string, end: boolean, zone: string): string | undefined {
  text = text.trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text) || text.startsWith('0000-')) return;
  const utc = new Date(text + 'T00:00:00Z');
  if (!Number.isFinite(utc.getTime()) || !utc.toISOString().startsWith(text)) return;
  if (end) utc.setUTCDate(utc.getUTCDate() + 1);
  const target = utc.toISOString().slice(0, 10);
  let lo = utc.getTime() / 60_000 - 1440,
    hi = lo + 2880;
  try {
    const stamp = clock(zone);
    while (lo < hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (stamp(mid * 60_000).slice(0, 10) < target) lo = mid + 1;
      else hi = mid;
    }
    if (stamp(lo * 60_000).startsWith(target)) return new Date(lo * 60_000).toISOString();
  } catch {
    // 지원하지 않는 시간대로 필터를 넓혀 조회하지 않는다.
    return;
  }
}
