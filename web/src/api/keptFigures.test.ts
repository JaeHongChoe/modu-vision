import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { homeQuery } from './homeHooks';
import { askAgainIn, isOver, keptUntil } from './keptFigures';
import { notInTime, preparingRecords, waitForRecords } from './recordPreparation';
import { ApiError, type Api } from './types';

// 조회 라이브러리는 창이 없으면 서버로 보고 간격마다 다시 묻지 않는다. 불러오기 전에 창을 둔다.
vi.hoisted(() => {
  (globalThis as { window?: unknown }).window = globalThis;
});
beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});
const at = (ms: number) => new Date(Date.now() + ms).toISOString();

it('기한은 읽은 때부터 10초이고, 시계가 다르면 받은 때부터 10초다', () => {
  const now = Date.now();
  expect(keptUntil(at(-9000), now)).toBe(now + 1000);
  expect(keptUntil(at(-12_000), now)).toBe(now - 2000); // 오는 데 오래 걸린 답
  expect(keptUntil(at(-60_000), now)).toBe(now + 10_000);
  expect(keptUntil(at(60_000), now)).toBe(now + 10_000);
  expect(isOver(at(-12_000), now)).toBe(true);
  expect(isOver(undefined, now)).toBe(false);
});

it('기한에 앞서 묻고, 그보다 짧은 보통의 간격은 그대로 둔다', () => {
  const now = Date.now();
  expect(askAgainIn(30_000, [undefined, null], now)).toBe(30_000);
  expect(askAgainIn(30_000, [at(-3000), at(-5000)], now)).toBe(3000);
  expect(askAgainIn(2000, [at(-3000)], now)).toBe(2000);
  expect(askAgainIn(30_000, [at(-9900)], now)).toBe(1000);
});

it('첫 화면의 요약도 조금 전에 읽은 수의 기한에 앞서 다시 묻는다', async () => {
  const answers = [{ items: [{ readAt: at(-5000) }] }, { items: [{ readAt: null }] }];
  const getHome = vi.fn(async () => answers[Math.min(getHome.mock.calls.length, 2) - 1]);
  const client = new QueryClient();
  const page = new QueryObserver(client, homeQuery({ getHome } as unknown as Api['site']));
  const close = page.subscribe(() => {});
  await vi.advanceTimersByTimeAsync(2900);
  expect(getHome).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(200);
  expect(getHome).toHaveBeenCalledTimes(2);
  await vi.advanceTimersByTimeAsync(14_000);
  expect(getHome).toHaveBeenCalledTimes(2); // 지금의 수이면 보통의 간격이다.
  close();
  client.clear();
});

it('시간이 모자란 답도 다시 묻고, 기록을 정리한다고 하지 않는다', () => {
  const late = new ApiError('page_not_in_time', '서버의 문장');
  const preparing = new ApiError('records_preparing', '서버의 문장');
  expect([late, preparing].map((error) => waitForRecords.retry(1, error))).toEqual([true, true]);
  expect([late, preparing].map(notInTime)).toEqual([true, false]);
  expect(preparingRecords(new ApiError('unreachable', ''))).toBe(false);
});
