/** 시간대 하나의 벽시계. 화면은 이 파일이 아니라 siteTime.ts(현장 시간대)나 operationTime.ts를 쓴다. */

const clocks = new Map<string, (instant: number) => string>();

/** 순간(ms) → 그 시간대의 "2026-12-24 06:08:00". 지역 이름이 없는 서버는 고정 오프셋(UTC+09:00)을 돌려준다. */
export function clock(zone: string): (instant: number) => string {
  const known = clocks.get(zone);
  if (known) return known;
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
  const read = (instant: number) => {
    const parts = Object.fromEntries(
      formatter.formatToParts(instant + shift).map((p) => [p.type, p.value]),
    );
    return `${parts.year!.padStart(4, '0')}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`;
  };
  clocks.set(zone, read);
  return read;
}

const pad2 = (n: number) => String(n).padStart(2, '0');

/** 파이썬의 timezone 표기와 같다: UTC, UTC+09:00 */
function offsetName(ms: number): string {
  const minutes = Math.abs(ms) / 60_000;
  if (!minutes) return 'UTC';
  return `UTC${ms < 0 ? '-' : '+'}${pad2(Math.floor(minutes / 60))}:${pad2(minutes % 60)}`;
}

/**
 * 사람이 읽는 시각 "2026-12-24 06:08". 일광 절약 시간이 끝나 두 번 있는 시각에만 오프셋을 붙인다:
 * "2026-10-25 02:30 (UTC+01:00)". 서버의 backend/site_time.py(text)와 같은 글자를 쓴다.
 */
export function wallText(zone: string, instant: number, seconds = false): string {
  const read = clock(zone);
  const wall = read(instant);
  const shown = wall.slice(0, seconds ? 19 : 16);
  const second = Math.floor(instant / 1000) * 1000;
  const offset = (at: number) => Date.parse(read(at).replace(' ', 'T') + 'Z') - at;
  const here = offset(second);
  // 앞뒤 세 시간 안에 오프셋이 바뀌고, 바뀐 오프셋으로 읽은 순간도 같은 시각이면 그 시각은 두 번 있다.
  const twice = [second - 10_800_000, second + 10_800_000].some((near) => {
    const other = offset(near);
    return other !== here && read(second + here - other) === wall;
  });
  return twice ? `${shown} (${offsetName(here)})` : shown;
}
