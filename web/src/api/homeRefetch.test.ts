import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { afterEach, expect, it, vi } from 'vitest';
import { homeQuery } from './homeHooks';
import type { Api } from './types';

// 조회 라이브러리는 창이 없으면 서버로 보고 간격마다 다시 묻지 않는다. 불러오기 전에 창을 둔다.
vi.hoisted(() => {
  (globalThis as { window?: unknown }).window = globalThis;
});

afterEach(() => {
  vi.useRealTimers();
});

it('asks for the first page once at a time, however long the answer takes', async () => {
  vi.useFakeTimers();
  const asked: { signal: AbortSignal; answer: (value: unknown) => void }[] = [];
  const site = {
    getHome: (signal: AbortSignal) =>
      new Promise((answer) => {
        asked.push({ signal, answer });
      }),
  } as unknown as Api['site'];
  const client = new QueryClient();
  const page = new QueryObserver(client, homeQuery(site));
  const close = page.subscribe(() => {});
  const running = () => asked.filter((one) => !one.signal.aborted).length;

  await vi.advanceTimersByTimeAsync(0);
  expect(asked).toHaveLength(1);
  asked[0]!.answer({ items: [] });
  await vi.advanceTimersByTimeAsync(15_000);
  expect(asked).toHaveLength(2); // 간격마다 다시 묻는다.

  await vi.advanceTimersByTimeAsync(300_000); // 답이 간격 스무 번보다 오래 걸린다.
  expect(asked).toHaveLength(2);
  expect(asked[1]!.signal.aborted).toBe(false);

  // 저장한 뒤에는 새 답이 필요하다. 앞의 조회를 닫고 묻는다.
  void client.invalidateQueries({ queryKey: ['home'] });
  await vi.advanceTimersByTimeAsync(0);
  expect(asked).toHaveLength(3);
  expect(asked[1]!.signal.aborted).toBe(true);

  close(); // 화면을 닫으면 남은 조회도 닫는다.
  expect(asked[2]!.signal.aborted).toBe(true);
  expect(running() - 1).toBe(0); // 답을 받은 첫 조회만 닫히지 않은 채 끝났다.
  client.clear();
});
