import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type * as React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';
import { ApiProvider, keys } from '../../api';
import { createFakeApi } from '../../api/fake';
import { REQUEST_PAGE, type LabelRequestView } from '../../api/labelRequests';
import { LabelRequestList } from './LabelRequestList';
import { PhotoLabelRequest, requestsKey } from './LabelRequest';

// Reproduce the final page reached after repeated clicks on "더 보기".
vi.mock('react', async (importOriginal) => {
  const react = await importOriginal<typeof React>();
  return {
    ...react,
    useState: (value: unknown) => react.useState(value === 50 ? 500 : value),
  };
});

const pending = (i: number): LabelRequestView => ({
  id: String(i),
  photoId: 'p' + i,
  photoName: 'p' + i + '.png',
  photoAvailable: true,
  revision: 1,
  original: { label: '흠집', reviewed: true, classes: {} },
  proposal: { kind: 'label', label: '양품' },
  reason: '조명 반사',
  missed: true,
  requestedBy: '가',
  requestedAt: '2026-12-22T01:00:00Z',
  state: 'open',
  mine: true,
  canWithdraw: true,
});

function render(list: boolean) {
  const cache = new QueryClient();
  const page = {
    total: 501,
    totals: { open: 501, confirmed: 0, kept: 0, withdrawn: 0, outdated: 0 },
    items: Array.from({ length: REQUEST_PAGE }, (_, index) => pending(index)),
    unreadable: [],
  };
  cache.setQueryData(keys.project('p'), { id: 'p', task: 'goodbad' });
  cache.setQueryData([...requestsKey('p'), 'all'], page);
  cache.setQueryData([...requestsKey('p'), 'page', 500], page);
  cache.setQueryData([...requestsKey('p'), 'photo', 'p500'], { request: pending(500) });
  return renderToStaticMarkup(
    <ApiProvider api={createFakeApi()}>
      <QueryClientProvider client={cache}>
        {list ? (
          <LabelRequestList projectId="p" />
        ) : (
          <PhotoLabelRequest projectId="p" photoId="p500" />
        )}
      </QueryClientProvider>
    </ApiProvider>,
  );
}

it('확인 요청이 501건이면 마지막 한 건까지 읽을 수 있어야 한다', () => {
  const html = render(true);
  expect(html.includes('더 보기') || html.includes('p500.png')).toBe(true);
});

it('첫 500건에 없는 확인 대기 사진도 중복 요청을 안내하지 않는다', () => {
  expect(render(false)).not.toContain('>이름표 확인 요청</button>');
});

it('첫 500건은 실제로 목록에 표시된다', () => {
  expect(render(true)).toContain('p499.png');
  expect(render(false)).toContain('label-request-slot');
});
