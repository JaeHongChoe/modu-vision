import { expect, test, vi } from 'vitest';
import { clockInterval, diskRead, periodicRead } from './siteRefresh';

test('일광 절약 시간제가 시작된 현장의 다음 자정까지 서버 응답의 경과 시간을 뺀다', () => {
  const clock = { timeZone: 'America/New_York', now: '2026-03-09T03:59:50Z' };
  expect(clockInterval(clock, 1_000)).toBe(9_001);
  expect(clockInterval(clock, 11_000)).toBe(500);
  expect(clockInterval(undefined, 0)).toBe(60_000);
  expect(clockInterval({ ...clock, now: '2026-03-09T04:00:01Z' }, 0)).toBe(300_000);
});

test('전체 파일은 주기적으로 읽지 않고 10분보다 오래된 때에만 복귀 시 읽는다', () => {
  vi.useFakeTimers();
  try {
    const state = { dataUpdatedAt: Date.now() };
    expect(diskRead).not.toHaveProperty('refetchInterval');
    vi.advanceTimersByTime(600_000);
    expect(diskRead.refetchOnWindowFocus({ state })).toBe(false);
    vi.advanceTimersByTime(1);
    expect(diskRead.refetchOnWindowFocus({ state })).toBe(true);
    expect(periodicRead).toEqual({ refetchInterval: 300_000, refetchOnWindowFocus: 'always' });
  } finally {
    vi.useRealTimers();
  }
});
