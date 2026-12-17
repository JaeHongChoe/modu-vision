import { expect, it } from 'vitest';
import { hasNewRound } from './useTestReceipt';
it('기존 회차와 새 회차가 한 표에 있을 때만 시도 횟수의 기준을 밝힌다', () => {
  const item = {
    deliveryId: 2,
    attempt: 1,
    attemptedAt: '2026-01-01T00:00:00Z',
    status: 204,
    error: null,
    type: 'reject_suspended',
  };
  const failed = { ...item, attempt: 10, status: 400, error: 'http_error' };
  const test = { ...item, deliveryId: 9, type: 'test' };
  expect(hasNewRound([failed, test, item])).toBe(false);
  expect(hasNewRound([item, test, failed])).toBe(true);
  expect(hasNewRound([test, item])).toBe(false);
  expect(hasNewRound([])).toBe(false);
});
