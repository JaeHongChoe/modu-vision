import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { afterEach, expect, it, vi } from 'vitest';
import type { TodayReview } from './projectAccess';
import { todayQuery } from './todayQuery';

// 조회 라이브러리는 창이 없으면 서버로 보고 간격마다 다시 묻지 않는다. 불러오기 전에 창을 둔다.
vi.hoisted(() => {
  (globalThis as { window?: unknown }).window = globalThis;
});

afterEach(() => {
  vi.useRealTimers();
});

it('has one request for the work of today open at a time', async () => {
  vi.useFakeTimers();
  const asked: { signal: AbortSignal; answered: boolean; answer: () => void }[] = [];
  const preparing: TodayReview = { groups: {}, unavailable: { p: 'records_preparing' } };
  const api = {
    today: (_: readonly string[], signal?: AbortSignal) =>
      new Promise<TodayReview>((resolve) => {
        const one = {
          signal: signal!,
          answered: false,
          answer: () => {
            one.answered = true;
            resolve(preparing);
          },
        };
        asked.push(one);
      }),
  };
  const open = () => asked.filter((one) => !one.answered && !one.signal.aborted).length;
  const client = new QueryClient();
  const page = new QueryObserver(client, todayQuery(api, ['p']));
  const close = page.subscribe(() => {});

  await vi.advanceTimersByTimeAsync(0);
  asked[0]!.answer();
  await vi.advanceTimersByTimeAsync(5_000);
  expect(asked).toHaveLength(2); // 준비하는 동안 5초마다 다시 묻는다.
  await vi.advanceTimersByTimeAsync(60_000); // 답이 간격 열두 번보다 오래 걸린다.
  expect(asked).toHaveLength(2);
  expect(open()).toBe(1);

  // 저장한 뒤에는 새 답이 필요하다. 앞의 요청을 닫고 묻는다.
  void client.invalidateQueries({ queryKey: ['review-queue'] });
  await vi.advanceTimersByTimeAsync(0);
  expect(asked).toHaveLength(3);
  expect(open()).toBe(1);

  close(); // 화면을 닫으면 남은 요청도 닫는다.
  expect(open()).toBe(0);
  client.clear();
});

it('시간이 모자란 프로젝트 한 곳도 5초 뒤에 다시 읽는다', async () => {
  vi.useFakeTimers();
  const today = vi.fn(async (): Promise<TodayReview> => ({
    groups: {},
    unavailable: { p: 'page_not_in_time' },
  }));
  const client = new QueryClient();
  const page = new QueryObserver(client, todayQuery({ today }, ['p']));
  const close = page.subscribe(() => {});
  await vi.advanceTimersByTimeAsync(4999);
  expect(today).toHaveBeenCalledTimes(1);
  await vi.advanceTimersByTimeAsync(1);
  expect(today).toHaveBeenCalledTimes(2);
  close();
  client.clear();
});
