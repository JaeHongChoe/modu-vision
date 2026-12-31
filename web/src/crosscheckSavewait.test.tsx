import { afterEach, expect, it, vi } from 'vitest';
import { ApiError } from './api/types';
import { creationRequests } from './api/useOnePress';
import { REREAD_LIMIT_MS } from './domain/within';

afterEach(() => {
  vi.useRealTimers();
});

it.fails('SV1 같은 번호로 직접 다시 시작한 요청에도 기다림의 끝이 있다', async () => {
  vi.useFakeTimers();
  const send = creationRequests();
  const keys: string[] = [];
  const start = () =>
    send('검사가', '/start', {}, async (key) => {
      keys.push(key);
      if (keys.length <= 4) throw new ApiError('unreachable', '');
      return new Promise<void>(() => undefined);
    }).catch((error: ApiError) => error.code);
  const first = start();
  await vi.advanceTimersByTimeAsync(10_000);
  const before = await first;
  let result = 'pending';
  void start().then((code) => {
    result = code ?? 'ok';
  });
  await vi.advanceTimersByTimeAsync(10_001 + 4 * REREAD_LIMIT_MS);
  expect({ before, same: new Set(keys).size, result }).toEqual({
    before: 'outcome_unknown',
    same: 1,
    result: 'outcome_unknown',
  });
});
