import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import type { Api, Project } from '../../api';
import { ApiProvider } from '../../api/context';
import { keys } from '../../api/hooks';
import { overview as M } from '../../messages.operation';
import { todayFigures as T } from '../../messages.sfAdmin';
import { OperationOverview } from './OperationOverview';

// 저장 장치 안내는 브라우저 구독이 있어야 그려진다. 이 시험의 대상이 아니다.
vi.mock('../StorageReadNotice', () => ({ useStorageReadNotice: () => null }));

const DAY = {
  start: '2026-12-23T15:00:00Z',
  end: '2026-12-24T15:00:00Z',
  now: '2026-12-24T03:00:00Z',
  day: '2026-12-24',
  timeZone: 'Asia/Seoul',
  legacy: false,
};
const project = {
  id: 'p1',
  name: '점검',
  task: 'classification',
  latestModelId: 'm1',
  activeModelId: null,
} as unknown as Project;

/** 서버에서 읽은 값을 미리 넣고 한 번 그린다. 정적 렌더링은 요청을 보내지 않는다. */
function render({ active = null as string | null, trial = 0, inspected = 0 } = {}) {
  const cache = new QueryClient();
  cache.setQueryData(['operation-day', 'p1'], DAY);
  cache.setQueryData(keys.models('p1'), {
    items: [{ id: 'm1', projectId: 'p1', createdAt: DAY.now }],
    activeModelId: active,
  });
  cache.setQueryData(['operations-status', 'p1'], {
    activeModelId: active,
    failedAlerts: [],
    lineKeys: [],
    watches: [],
    lineCommissioning: { keyName: null, expiresAt: 1_798_000_000 },
  });
  cache.setQueryData(['decisions', 'p1', 'today', DAY.start, DAY.end, DAY.timeZone], {
    counts: {
      inspected,
      pass: inspected,
      fail: 0,
      sorted: 0,
      waiting: 0,
      confirmed: 0,
      trial,
      lineLast: null,
      lastByRun: new Map(),
    },
    day: DAY.day,
    timeZone: DAY.timeZone,
    legacy: false,
    capped: false,
    excluded: false,
    read: inspected + trial,
  });
  const api = { site: {}, capabilities: {} } as unknown as Api;
  return renderToStaticMarkup(
    <ApiProvider api={api}>
      <QueryClientProvider client={cache}>
        <StaticRouter location="/p/p1/operate">
          <OperationOverview project={{ ...project, activeModelId: active }} />
        </StaticRouter>
      </QueryClientProvider>
    </ApiProvider>,
  );
}

describe('운영 현황', () => {
  it('운영 모델이 없다는 안내가 다른 운영 알림보다 먼저 나옵니다', () => {
    const html = render();
    const missing = html.indexOf(M.noOperating.title);
    const other = html.indexOf(M.lineCommissioning.title);
    expect(missing).toBeGreaterThan(-1);
    expect(other).toBeGreaterThan(-1);
    expect(missing).toBeLessThan(other);
    expect(render({ active: 'm1' })).not.toContain(M.noOperating.title);
  });

  it('비운영 검사만 한 날은 운영 검사 0장과 비운영 검사 30장을 나란히 셉니다', () => {
    const html = render({ active: 'm1', trial: 30 });
    expect(html).toContain(
      `<div><b>0장</b><span>${T.operating}</span></div><div><b>30장</b><span>${T.trial}</span></div>`,
    );
    expect(html).toContain(T.apart);
    // 비운영 검사가 없으면 칸과 설명을 더하지 않는다.
    const plain = render({ active: 'm1', inspected: 3 });
    expect(plain).toContain(`<div><b>3장</b><span>${T.operating}</span></div>`);
    expect(plain).not.toContain(T.trial);
  });
});
