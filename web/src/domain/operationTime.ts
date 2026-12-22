import type { OperationDay } from '../api/generated';
import { formatDay } from './format';
import { nextMidnight, startOfToday } from './operationToday';

/** 가짜 서버와 날짜 API가 없는 이전 버전 전용. 현행 서버의 날짜와 섞지 않는다. */
export function browserDay(now = new Date()): OperationDay {
  const start = startOfToday(now);
  return {
    timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    day: formatDay(now),
    start,
    end: nextMidnight(start),
    now: now.toISOString(),
  };
}

/** 날짜 이름은 서버의 시간대에서 읽는다. 지역 이름이 없는 서버는 고정 오프셋을 돌려준다. */
function clock(zone: string) {
  const fixed = /^UTC([+-])(\d{2}):(\d{2})$/.exec(zone);
  const shift = fixed
    ? (fixed[1] === '-' ? -1 : 1) * (Number(fixed[2]) * 60 + Number(fixed[3])) * 60_000
    : 0;
  const formatter = new Intl.DateTimeFormat('en-GB', {
    timeZone: fixed ? 'UTC' : zone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: 'h23',
  });
  return (instant: number) => {
    const parts = Object.fromEntries(
      formatter.formatToParts(instant + shift).map((p) => [p.type, p.value]),
    );
    return `${parts.year!.padStart(4, '0')}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`;
  };
}

export function operationStamp(iso: string | null | undefined, zone: string, seconds = false) {
  if (!iso || !Number.isFinite(Date.parse(iso))) return null;
  try {
    return clock(zone)(Date.parse(iso)).slice(0, seconds ? 19 : 16);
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
