import { describe, expect, it } from 'vitest';
import {
  confidenceWord,
  formatClock,
  formatDay,
  formatEventTime,
  formatStamp,
  parseDay,
} from './format';
import { defaultProjectName } from './tasks';

describe('formatClock', () => {
  it('초를 mm:ss로 바꾼다', () => {
    expect(formatClock(0)).toBe('00:00');
    expect(formatClock(65.9)).toBe('01:05');
    expect(formatClock(-3)).toBe('00:00');
    expect(formatClock(600)).toBe('10:00');
  });
});

describe('confidenceWord', () => {
  it('90 이상 확실, 70 이상 다소 확실, 그 아래 불확실', () => {
    expect([95, 90, 89, 70, 69].map(confidenceWord)).toEqual([
      '확실',
      '확실',
      '다소 확실',
      '다소 확실',
      '불확실',
    ]);
  });
});

describe('defaultProjectName', () => {
  it('작업 이름에 월·일을 붙인다', () => {
    expect(defaultProjectName('goodbad', new Date(2026, 11, 1))).toBe('양품/불량 분류 12월 1일');
    expect(defaultProjectName('location', new Date(2026, 0, 9))).toBe('불량 위치 검출 1월 9일');
  });
});

describe('관리 화면의 날짜 형식', () => {
  it('yyyy-mm-dd만 읽고 없는 날짜는 거절한다', () => {
    expect(parseDay('2026-12-02')?.getDate()).toBe(2);
    expect(parseDay(' 2026-02-28 ')?.getMonth()).toBe(1);
    expect(parseDay('2026-02-30')).toBeNull();
    expect(parseDay('2026-02-29')).toBeNull();
    expect(parseDay('2024-02-29')?.getDate()).toBe(29);
    expect(parseDay('2024-2-29')).toBeNull();
    expect(parseDay('12/02/2026')).toBeNull();
    expect(parseDay('')).toBeNull();
  });
  it('같은 분의 작업을 초로 구분하고 필요할 때 브라우저 시간대를 붙인다', () => {
    const first = new Date(2026, 11, 2, 6, 1, 7, 190).toISOString();
    const second = new Date(2026, 11, 2, 6, 1, 28).toISOString();
    expect(formatEventTime(first)).toBe('2026-12-02 06:01:07');
    expect(formatEventTime(second, true)).toBe(
      '2026-12-02 06:01:28 (' + Intl.DateTimeFormat().resolvedOptions().timeZone + ')',
    );
    expect(formatEventTime(null, true)).toBeNull();
    expect(formatEventTime('확인 불가')).toBeNull();
  });
  it('시각을 yyyy-mm-dd HH:MM으로 쓴다', () => {
    const d = new Date(2026, 11, 2, 6, 1);
    expect(formatStamp(d.toISOString())).toBe('2026-12-02 06:01');
    expect(formatDay(d)).toBe('2026-12-02');
    expect(formatStamp(null)).toBeNull();
    expect(formatStamp('잘못된 값')).toBeNull();
  });
});
