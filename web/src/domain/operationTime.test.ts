import { describe, expect, it } from 'vitest';
import { operationBound, operationStamp } from './operationTime';

describe('서버의 검사 날짜', () => {
  it.each([
    ['Asia/Seoul', '2026-12-17', '2026-12-16T15:00:00.000Z', 24],
    ['UTC+05:45', '2026-12-17', '2026-12-16T18:15:00.000Z', 24],
    ['America/New_York', '2026-03-08', '2026-03-08T05:00:00.000Z', 23],
    ['America/New_York', '2026-11-01', '2026-11-01T04:00:00.000Z', 25],
    ['Pacific/Kiritimati', '2027-01-01', '2026-12-31T10:00:00.000Z', 24],
  ] as const)('%s의 %s에 속하는 양 끝과 직전 기록을 구분한다', (zone, day, first, hours) => {
    expect(operationBound(day, false, zone)).toBe(first);
    const after = new Date(Date.parse(first) + hours * 3_600_000);
    expect(operationBound(day, true, zone)).toBe(after.toISOString());
    expect(operationStamp(first, zone, true)).toBe(day + ' 00:00:00');
    expect(operationStamp(new Date(after.getTime() - 1).toISOString(), zone, true)).toBe(
      day + ' 23:59:59',
    );
    expect(operationStamp(after.toISOString(), zone)?.slice(0, 10)).not.toBe(day);
  });

  it('없는 날짜나 시간대를 브라우저의 날짜로 바꾸지 않는다', () => {
    expect(operationBound('2026-02-29', false, 'Asia/Seoul')).toBeUndefined();
    expect(operationBound(' 2026-12-17 ', false, 'UTC')).toBe('2026-12-17T00:00:00.000Z');
    expect(operationBound('2026-12-17', false, 'Unknown')).toBeUndefined();
    expect(operationStamp('2026-12-17T15:00:00Z', 'Unknown')).toBeNull();
    expect(operationStamp('invalid', 'Asia/Seoul')).toBeNull();
  });
});
