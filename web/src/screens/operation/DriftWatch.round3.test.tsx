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
    { event: 'rechecked', at: later, actor: '두번째', photos: 1, unsent: 4, interrupted: true },
    { event: 'restarted', at: later, cause: 'restored', backupAt: at },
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

it('T10 두 담당자가 보낸 누적 장수를 마지막 담당자가 모두 보냈다고 표시하지 않는다', () => {
  expect(html).not.toMatch(/두번째 계정이 [^<]*3장을 재검으로 보냈습니다/);
});

it('T9 T10 보류 기록은 실행마다 보낸 장수와 보내지 못한 장수, 중단을 따로 적는다', () => {
  expect(html).toContain('첫번째 계정이 보류하기 전의 자동 합격 2장을 재검으로 보냄<');
  expect(html).toContain(
    '두번째 계정이 보류하기 전의 자동 합격 1장을 재검으로 보냄 (삭제했거나 파일을 열 수 없는 검사의 사진 4장은 보내지 못함) (도중에 중단됨)',
  );
  expect(html).toContain('이 보류에서 재검으로 보낸 합격은 모두 3장입니다.');
});

it('T16 백업에서 복원해 처음부터 다시 확인하는 까닭과 백업의 시각을 적는다', () => {
  expect(html).toMatch(/백업에서 복원 \([^)]+의 백업\): 모든 입력을 처음부터 다시 확인/);
});
