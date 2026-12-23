import { describe, expect, it, vi } from 'vitest';
import type { ApiError } from '../types';
import { createHttpApi } from './index';

const later = (ms: number) => new Promise((done) => setTimeout(done, ms));
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

/** 실제 서버처럼 상태와 그림을 합쳐 한 번에 한 건만 처리하고, 겹친 요청은 기다리지 않고 혼잡으로 답한다. */
function oneAtATime({ others = 0 } = {}) {
  let working = 0;
  let elsewhere = others;
  const pictures: string[] = [];
  const order: string[] = [];
  const fetchImpl = (async (input: RequestInfo | URL) => {
    const url = String(input);
    const picture = url.endsWith('.png');
    if (working > 0 || elsewhere-- > 0)
      return picture
        ? json(
            {
              code: 'explanation_unavailable',
              message: '다른 사진을 계산하는 중입니다.',
              details: { reasonCode: 'busy' },
            },
            422,
          )
        : json({ available: false, mapUrl: null, reasonCode: 'busy' });
    working += 1;
    try {
      await later(5);
    } finally {
      working -= 1;
    }
    if (picture) {
      pictures.push(url);
      return new Response(new Uint8Array([137, 80, 78, 71]), {
        headers: { 'Content-Type': 'image/png' },
      });
    }
    order.push(url);
    return json({ available: true, mapUrl: `${url}.png`, reasonCode: null });
  }) as typeof fetch;
  return { api: createHttpApi({ fetch: fetchImpl }), pictures, order };
}

const address = (i: number) => `/api/v2/projects/p/inspections/r/photos/${i}/explanation`;

describe('모델이 본 곳: 서버가 한 번에 한 장만 만드는 동안의 요청', () => {
  it('목록에서 여러 장을 함께 켜도 모든 사진의 지도를 받는다', async () => {
    const { api, pictures } = oneAtATime();
    const answers = await Promise.all(
      Array.from({ length: 12 }, (_, i) => api.explanation!(address(i))),
    );
    expect(answers.filter((a) => a.available)).toHaveLength(12);
    // 그림도 같은 자리를 쓰므로 화면이 따로 청하지 않고 상태와 함께 받아 둔다.
    expect(pictures).toHaveLength(12);
    expect(answers.every((a) => a.mapUrl?.startsWith('data:image/png'))).toBe(true);
  });

  it('다른 사람이 지도를 만드는 중이면 잠시 뒤 다시 청한다', async () => {
    const { api } = oneAtATime({ others: 2 });
    expect((await api.explanation!(address(1))).available).toBe(true);
  });

  it('닫은 사진의 요청은 보내지 않고, 기다리던 요청도 바로 그만둔다', async () => {
    const { api, order } = oneAtATime({ others: 1000 });
    const first = new AbortController();
    const queued = new AbortController();
    const kept = [
      api.explanation!(address(1), first.signal),
      api.explanation!(address(2), queued.signal),
    ].map((answer) => answer.catch((e: ApiError) => e.code));
    queued.abort();
    await later(10);
    first.abort();
    expect(await Promise.all(kept)).toEqual(['aborted', 'aborted']);
    expect(order).toEqual([]);
  });

  it('답하지 않는 요청은 한도에서 끝내고 이유를 알린다', async () => {
    vi.useFakeTimers();
    try {
      const signals: AbortSignal[] = [];
      const api = createHttpApi({
        fetch: ((_: RequestInfo | URL, init?: RequestInit) => {
          signals.push(init!.signal!);
          return new Promise<Response>(() => {});
        }) as typeof fetch,
      });
      const answer = api.explanation!(address(1)).catch((e: ApiError) => e.code);
      await vi.advanceTimersByTimeAsync(60_000);
      expect(await answer).toBe('timeout');
      expect(signals.map((s) => s.aborted)).toEqual([true]);
    } finally {
      vi.useRealTimers();
    }
  });
});
