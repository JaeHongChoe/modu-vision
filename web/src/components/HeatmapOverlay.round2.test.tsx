import {
  QueryClient,
  QueryClientProvider,
  QueryObserver,
  type QueryObserverOptions,
} from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ApiProvider, type Explanation } from '../api';
import { createHttpApi } from '../api/http';
import { ExplanationControls, ExplanationLayer, useExplanation } from './HeatmapOverlay';

const address = (project: string) =>
  `/api/v2/projects/${project}/inspections/r/photos/1/explanation`;
const unavailable = (reasonCode: string) => Response.json({ available: false, reasonCode });
const available = (url: string) =>
  Response.json({ available: true, target: '흠집', mapUrl: url + '.png' });

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

/** 실제 훅이 등록한 옵션을 그대로 구독한다. 구독 해제는 화면을 떠나는 시점이다. */
function screen(fetch: typeof globalThis.fetch) {
  const api = createHttpApi({ fetch });
  const client = new QueryClient();
  function Photo({ url }: { url: string }) {
    const state = useExplanation(url, true);
    const src = state.data?.available && state.data.mapUrl;
    return (
      <>
        {src && <ExplanationLayer src={src} opacity={60} />}
        <ExplanationControls
          on
          onChange={() => {}}
          opacity={60}
          onOpacity={() => {}}
          state={state}
        />
      </>
    );
  }
  const render = (url: string) =>
    renderToStaticMarkup(
      <QueryClientProvider client={client}>
        <ApiProvider api={api}>
          <Photo url={url} />
        </ApiProvider>
      </QueryClientProvider>,
    );
  const open = (url: string) => {
    render(url);
    const query = client.getQueryCache().find({ queryKey: ['explanation', url] })!;
    const observer = new QueryObserver(client, query.options as QueryObserverOptions<Explanation>);
    return observer.subscribe(() => {});
  };
  return { open, render, client };
}

it('X6 두 번째 확인이 끝나고 같은 주소를 다시 열면 지도를 받는다', async () => {
  let pending = true;
  const view = screen(async (input) => {
    if (pending) return unavailable('second_check');
    return String(input).endsWith('.png')
      ? new Response(new Uint8Array([1]))
      : available(String(input));
  });
  const close = view.open(address('a'));
  await vi.advanceTimersByTimeAsync(1);
  close();
  pending = false;
  const leave = view.open(address('a'));
  await vi.advanceTimersByTimeAsync(1);
  const html = view.render(address('a'));
  leave();
  expect(html).toContain('모델의 답 ‘흠집’');
});

it('X7 프로젝트를 떠나면 대기 중인 사진과 혼잡 재시도를 취소한다', async () => {
  const calls: string[] = [];
  const view = screen(async (input) => {
    calls.push(String(input));
    return unavailable(String(input) === address('a') ? 'busy' : 'no_evidence');
  });
  const first = view.open(address('a'));
  const queued = view.open(address('a').replace('/1/', '/2/'));
  await vi.advanceTimersByTimeAsync(1);
  first();
  queued();
  const leave = view.open(address('b'));
  await vi.advanceTimersByTimeAsync(6000);
  leave();
  expect(calls).toEqual([address('a'), address('b')]);
});

it('X8 한 요청이 응답하지 않아도 다음 사진을 볼 수 있다', async () => {
  const calls: string[] = [];
  let release!: (r: Response) => void;
  const stuck = new Promise<Response>((resolve) => {
    release = resolve;
  });
  const view = screen(async (input) => {
    calls.push(String(input));
    return String(input) === address('a') ? stuck : unavailable('no_evidence');
  });
  const first = view.open(address('a'));
  const second = view.open(address('b'));
  await vi.advanceTimersByTimeAsync(120_000);
  const beforeRelease = calls.slice();
  release(unavailable('failed'));
  await vi.advanceTimersByTimeAsync(1);
  first();
  second();
  expect(beforeRelease).toContain(address('b'));
});

it('두 탭은 각각 12회에서 혼잡 재시도를 멈추고 서버 오류 다음 요청도 처리한다', async () => {
  const calls: string[] = [];
  const other: string[] = [];
  const fetch = (calls: string[]) => async (input: RequestInfo | URL) => {
    calls.push(String(input));
    if (String(input) === address('b')) return Response.json({}, { status: 500 });
    return unavailable(String(input) === address('a') ? 'busy' : 'no_evidence');
  };
  const tab = screen(fetch(calls));
  const close = [
    tab.open(address('a')),
    screen(fetch(other)).open(address('a')),
    tab.open(address('c')),
    tab.open(address('b')),
  ];
  await vi.advanceTimersByTimeAsync(60_000);
  close.forEach((leave) => leave());
  expect(calls).toEqual([...Array(12).fill(address('a')), address('b'), address('c')]);
  expect(other).toEqual(Array(12).fill(address('a')));
});

it('여러 이름표 중 어떤 답의 지도인지와 사진 전체를 볼 이유를 표시한다', async () => {
  const view = screen(async (input) =>
    String(input).endsWith('.png') ? new Response(new Uint8Array([1])) : available(String(input)),
  );
  const leave = view.open(address('a'));
  await vi.advanceTimersByTimeAsync(1);
  const html = view.render(address('a'));
  leave();
  expect(html).toContain('explanation-layer');
  expect(html).toContain('모델의 답 ‘흠집’');
  expect(html).toContain('사진 전체를 확인하십시오');
});

it('X9 다시 읽기에 실패한 뒤에도 지도가 보이면 어느 답의 근거인지 알린다', async () => {
  let failed = false;
  const view = screen(async (input) => {
    if (failed) return Response.json({}, { status: 500 });
    return String(input).endsWith('.png')
      ? new Response(new Uint8Array([1]))
      : available(String(input));
  });
  const leave = view.open(address('a'));
  await vi.advanceTimersByTimeAsync(1);
  failed = true;
  await view.client.invalidateQueries();
  const html = view.render(address('a'));
  leave();
  expect(!html.includes('explanation-layer') || html.includes('모델의 답 ‘흠집’')).toBe(true);
});

it('X11 첫 판정 전의 행을 다시 열 때 저장된 그림으로 가림을 건너뛰지 않는다', async () => {
  let pending = false;
  const view = screen(async (input) => {
    if (pending) return unavailable('second_check');
    return String(input).endsWith('.png')
      ? new Response(new Uint8Array([1]))
      : available(String(input));
  });
  const url = address('a');
  const close = view.open(url);
  await vi.advanceTimersByTimeAsync(1);
  const first = view.render(url);
  close();
  // 다른 탭에서 첫 확정이 끝났지만 이 탭은 아직 새 목록을 받지 못했습니다.
  pending = true;
  const leave = view.open(url);
  await vi.advanceTimersByTimeAsync(1);
  const second = view.render(url);
  leave();
  expect(first.includes('data:image/png') && second.includes('data:image/png')).toBe(false);
});
