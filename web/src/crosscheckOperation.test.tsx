import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { ApiError, ApiProvider, keys, type Api } from './api';
import { line } from './messages.line';
import { keep } from './messages.serverCare';
import { DecisionsPanel } from './screens/admin/DecisionsPanel';
import { beforeAll, expect, test } from 'vitest';
import type { InspectionRun } from './api';
import { sortingCounts } from './domain/inspection';

test('B1 종류 분류에서 처리 완료 기록은 REVIEW라는 종류의 수에 넣지 않는다', () => {
  // 실제 REVIEW라는 종류 1장과 사진을 잃어 처리 완료로 닫은 기록 1건.
  const run: InspectionRun = {
    id: 'run',
    modelId: 'model',
    state: 'completed',
    createdAt: null,
    folder: '7',
    uploadedCount: null,
    policyRevision: '1',
    policy: null,
    mode: 'sorting',
    counts: { REVIEW: 2 },
    classes: ['REVIEW'],
    total: 2,
    processed: 2,
    reviewCount: 0,
    handledCount: 1,
  };
  expect(sortingCounts(run)).toEqual([['REVIEW', 1]]);
  expect(
    sortingCounts({ ...run, counts: { OK: 1, NG: 2, REVIEW: 1 }, closedFailureCount: 1 }),
  ).toEqual([
    ['OK', 1],
    ['NG', 1],
  ]);
});

test('B4 다음 예약 백업까지 포함한 삭제 수보다 작은 상한을 말하지 않는다', () => {
  // backup_rotation.beyond는 새 성공분을 맨 앞에 놓고 보관 개수만 남긴다.
  const previous = 7;
  const next = 3;
  const removed = previous + 1 - next;
  const warning = keep.fewer(previous, next);
  expect(warning).toContain('최근 예약 백업 3개');
  expect(warning).toContain('모두 7개');
  expect(keep.fewer(undefined, next)).toContain('확인할 수 없습니다');
  const limit = /최대 (\d+)개/.exec(warning);
  expect(!limit || Number(limit[1]) >= removed, warning).toBe(true);
});

let html: string;
beforeAll(async () => {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, retryOnMount: false } },
  });
  const api = {
    listProjects: async () => {
      throw new ApiError('http-503', '프로젝트 목록을 불러오지 못했습니다.');
    },
  } as unknown as Api;
  await client.prefetchQuery({ queryKey: keys.projects, queryFn: () => api.listProjects() });
  html = renderToStaticMarkup(
    <ApiProvider api={api}>
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <DecisionsPanel />
        </MemoryRouter>
      </QueryClientProvider>
    </ApiProvider>,
  );
  client.clear();
});

test('C1 프로젝트 조회 실패를 프로젝트 없음으로 알리지 않는다', () => {
  expect(html).not.toContain(line.decisions.noProjects);
  expect(html).toContain(line.keys.failed);
  expect(html).toContain('<button');
});
