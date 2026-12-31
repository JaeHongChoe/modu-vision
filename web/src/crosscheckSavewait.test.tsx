import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { createHttpApi } from './api/http';
import { ApiError } from './api/types';
import { creationRequests } from './api/useOnePress';
import { REREAD_LIMIT_MS } from './domain/within';

afterEach(() => {
  vi.useRealTimers();
});

it('SV1 같은 번호로 직접 다시 시작한 요청에도 기다림의 끝이 있다', async () => {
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

describe('SV10 사람이 시작을 다시 누른 뒤 연결이 거듭 끊길 때', () => {
  let atLimit: string[];
  beforeAll(async () => {
    vi.useFakeTimers();
    try {
      const send = creationRequests();
      const codes: string[] = [];
      const start = () =>
        send('검사가', '/start', {}, async () => {
          throw new ApiError('unreachable', '');
        }).catch((error: ApiError) => codes.push(error.code));
      const first = start();
      await vi.advanceTimersByTimeAsync(10_000);
      await first;
      const retry = start();
      await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS);
      atLimit = [...codes];
      await vi.advanceTimersByTimeAsync(10_000);
      await retry;
      expect(codes).toEqual(['outcome_unknown', 'outcome_unknown']);
    } finally {
      vi.useRealTimers();
    }
  });
  it.fails('다시 누른 뒤에는 한도 안에 확인을 마친다', () => {
    expect(atLimit).toEqual(['outcome_unknown', 'outcome_unknown']);
  });
});

describe('SV16 두 번째 묶음의 답을 잃고 처음부터 이어서 보낼 때', () => {
  let finished = false;
  beforeAll(async () => {
    vi.useFakeTimers();
    try {
      let again = false;
      let replayed = false;
      const fetch: typeof globalThis.fetch = async (input, init) => {
        const path = String(input);
        if (path.endsWith('/photos/counts')) return Response.json({ counts: { unlabeled: 0 } });
        if (path.endsWith('/reserve')) return Response.json({ id: 'reserved' });
        if (path.includes('/imports?')) {
          const key = new Headers(init?.headers).get('Idempotency-Key');
          if (key === 'two.0') {
            if (!again) return Response.json({ id: 'stored' });
            replayed = true;
            return new Promise<Response>(() => undefined);
          }
          throw new TypeError('network');
        }
        if (path.endsWith('/jobs/stored'))
          return Response.json({ state: 'done', import: { added: 1 }, receivedPaths: ['a.png'] });
        if (again) return Response.json({ state: 'queued', stage: 'waiting' });
        throw new TypeError('network');
      };
      const api = createHttpApi({ fetch, pollMs: 1, uploadBatch: { files: 1 } });
      const input = {
        files: ['a.png', 'b.png'].map((name) => new File(['x'], name, { type: 'image/png' })),
        idempotencyKey: 'two',
      };
      const first = api.importPhotos('p', input);
      await vi.advanceTimersByTimeAsync(5_000);
      expect(await first).toMatchObject({ added: 1, retryOriginal: true });
      again = true;
      void api.importPhotos('p', input).then(
        () => {
          finished = true;
        },
        () => {
          finished = true;
        },
      );
      await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS + 100);
      expect(replayed).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });
  it.fails('이미 저장한 첫 묶음의 재전송도 전송이 멎으면 한도 안에 끝난다', () => {
    expect(finished).toBe(true);
  });
});
