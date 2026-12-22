import {
  QueryClient,
  QueryClientProvider,
  QueryObserver,
  type QueryObserverOptions,
} from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { ApiProvider, type Api, type Explanation } from '../api';
import { mapStartsOn } from '../domain/explanation';
import { ExplanationLayer, useExplanation } from './HeatmapOverlay';

const probe = process.env.ROUND3_RAW ? it : it.fails;

probe('R15 같은 행에서 껐다 켜면 가림 여부가 도착하기 전까지 이전 그림을 숨긴다', async () => {
  const client = new QueryClient();
  const url = '/api/v2/projects/p/inspections/r/photos/2/explanation';
  const png = 'data:image/png;base64,AQ==';
  let resolve!: (answer: Explanation) => void;
  const delayed = new Promise<Explanation>((done) => {
    resolve = done;
  });
  let calls = 0;
  const api = {
    explanation: async () => (++calls === 1 ? { available: true, mapUrl: png } : delayed),
  } as unknown as Api;
  function Photo({ on }: { on: boolean }) {
    const state = useExplanation(url, on, 0);
    const src = on && state.data?.available && state.data.mapUrl;
    return src ? <ExplanationLayer src={src} opacity={60} /> : null;
  }
  const render = (on: boolean) =>
    renderToStaticMarkup(
      <QueryClientProvider client={client}>
        <ApiProvider api={api}>
          <Photo on={on} />
        </ApiProvider>
      </QueryClientProvider>,
    );
  render(true);
  const query = client.getQueryCache().find({ queryKey: ['explanation', url, 0] })!;
  const options = query.options as QueryObserverOptions<Explanation>;
  const observer = new QueryObserver(client, options);
  const leave = observer.subscribe(() => {});
  try {
    await observer.refetch();
    expect(render(true)).toContain(png);
    observer.setOptions({ ...options, enabled: false });
    expect(render(false)).not.toContain(png);
    // 같은 사진의 다른 행에서 첫 판정이 끝났습니다. 이 행의 판정 번호는 바뀌지 않습니다.
    observer.setOptions({ ...options, enabled: true });
    const waiting = render(true);
    resolve({ available: false, reasonCode: 'second_check' });
    await delayed;
    await new Promise((done) => setTimeout(done, 0));
    expect(calls).toBe(2);
    expect(render(true)).not.toContain(png);
    expect(waiting).not.toContain(png);
  } finally {
    leave();
    client.clear();
  }
});

probe('R16 종류 분류로 바꾼 뒤에도 저장 당시 양품으로 답한 사진은 꺼 둔다', () => {
  expect(mapStartsOn('양품', [null], true, true)).toBe(false);
});

probe('R18 사진을 닫지 않고 표시만 껐을 때도 진행 중인 요청을 취소한다', async () => {
  const client = new QueryClient();
  const url = '/api/v2/projects/p/inspections/r/photos/3/explanation';
  let started!: AbortSignal;
  const api = {
    explanation: (_url: string, signal: AbortSignal) => {
      started = signal;
      return new Promise<Explanation>(() => {});
    },
  } as unknown as Api;
  function Photo() {
    useExplanation(url, true, 0);
    return null;
  }
  renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <ApiProvider api={api}>
        <Photo />
      </ApiProvider>
    </QueryClientProvider>,
  );
  const query = client.getQueryCache().find({ queryKey: ['explanation', url, 0] })!;
  const options = query.options as QueryObserverOptions<Explanation>;
  const observer = new QueryObserver(client, options);
  const leave = observer.subscribe(() => {});
  try {
    observer.setOptions({ ...options, enabled: false });
    await Promise.resolve();
    expect(started.aborted).toBe(true);
  } finally {
    leave();
    client.clear();
  }
});

it('X8 상태를 받은 뒤 그림 전송만 멈춰도 다음 사진을 요청한다', async () => {
  const { createHttpApi } = await import('../api/http');
  const { vi } = await import('vitest');
  vi.useFakeTimers();
  try {
    const calls: string[] = [];
    const api = createHttpApi({
      fetch: async (input) => {
        calls.push(String(input));
        if (String(input).endsWith('.png')) return new Promise<Response>(() => {});
        return String(input).endsWith('/a')
          ? Response.json({ available: true, mapUrl: '/a.png' })
          : Response.json({ available: false, reasonCode: 'second_check' });
      },
    });
    const first = api.explanation!('/a').catch((error: { code: string }) => error.code);
    const second = api.explanation!('/b');
    await vi.advanceTimersByTimeAsync(41_000);
    expect(await first).toBe('timeout');
    expect((await second).reasonCode).toBe('second_check');
    expect(calls).toHaveLength(3);
  } finally {
    vi.useRealTimers();
  }
});
