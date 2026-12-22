import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { expect, it } from 'vitest';
import { ApiProvider, type Api, type Project } from '../../api';
import type { DriftWatch } from '../../api/generated';
import { DriftWatchCard } from './DriftWatch';

const at = '2026-12-20T10:00:00Z';
const later = '2026-12-20T11:00:00Z';
const status: DriftWatch = {
  modelId: 'm',
  state: 'held',
  level: 2,
  recovered: false,
  hold: {
    holdId: 'one',
    placedAt: at,
    measures: ['brightness'],
    level: 2,
    photos: 200,
    passes: { photos: 0, unavailable: 0 },
    recheck: { actor: '두번째', at: later, photos: 3 },
  },
  measures: [],
  photos: 200,
  window: 200,
  required: 100,
  windowFrom: at,
  windowTo: later,
  changedAt: at,
  since: at,
  settings: { holdAt: 'severe' },
  history: [
    { event: 'rechecked', at, actor: '첫번째', photos: 2 },
    { event: 'rechecked', at: later, actor: '두번째', photos: 1 },
  ],
  canManage: true,
  chart: null,
  reference: null,
};

const client = new QueryClient();
client.setQueryData(['driftWatch', 'p'], status);
const html = renderToStaticMarkup(
  <StaticRouter location="/p/p/operate">
    <ApiProvider api={{ field: {} } as Api}>
      <QueryClientProvider client={client}>
        <DriftWatchCard project={{ id: 'p' } as Project} />
      </QueryClientProvider>
    </ApiProvider>
  </StaticRouter>,
);

it.fails('T10 두 담당자가 보낸 누적 장수를 마지막 담당자가 모두 보냈다고 표시하지 않는다', () => {
  expect(html).not.toMatch(/두번째 계정이 [^<]*3장을 재검으로 보냈습니다/);
});
