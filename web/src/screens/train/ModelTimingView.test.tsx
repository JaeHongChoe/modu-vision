import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import type { Api } from '../../api';
import { ApiProvider } from '../../api/context';
import { keys } from '../../api/hooks';
import { ReleaseValue } from '../../api/release';
import type { ModelTimingStatus } from '../../api/trainingInsight';
import { ModelTimingDetails } from './ModelTimingView';

const size = { width: 1280, height: 960 };
const status: ModelTimingStatus = {
  modelId: 'm',
  measuring: false,
  measurable: true,
  timing: {
    modelId: 'm',
    measuredAt: '2026-12-24T00:00:00Z',
    source: 'measurement',
    photos: 30,
    warmup: 2,
    medianMs: 38,
    p95Ms: 44.8,
    minMs: 36,
    maxMs: 47,
    meanMs: 39,
    device: { kind: 'cpu', name: null, provider: 'CPUExecutionProvider', threads: 8 },
    photoSize: size,
    photoSizesVary: false,
    smallestPhoto: size,
    largestPhoto: size,
  },
};

function show(line: boolean) {
  const client = new QueryClient();
  client.setQueryData(keys.modelTiming('p', 'm'), status);
  return renderToStaticMarkup(
    <MemoryRouter>
      <QueryClientProvider client={client}>
        <ApiProvider api={{ trainingInsight: {}, lineResponse: {} } as unknown as Api}>
          <ReleaseValue value={{ line, automaticPass: false }}>
            <ModelTimingDetails project={{ id: 'p' }} modelId="m" />
          </ReleaseValue>
        </ApiProvider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}

it('라인 연동을 제공하지 않으면 처리 시간에서 라인 화면으로 보내지 않는다', () => {
  const html = show(false);
  expect(html).toContain('이 값은 한 장씩 따로 잰 시간입니다.');
  expect(html).not.toContain('라인');
  expect(html).not.toContain('line-response');
});

it('라인 연동을 제공하면 라인 응답 시간을 볼 곳을 잇는다', () => {
  const html = show(true);
  expect(html).toContain('이 값은 한 장씩 따로 잰 시간입니다. 라인에서 요청이 겹칠 때');
  expect(html).toContain('href="/p/p/operate/line-response"');
});
