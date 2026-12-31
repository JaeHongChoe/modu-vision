import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { ApiProvider, type Api, type ProjectSummary } from '../../api';
import { keys } from '../../api/hooks';
import { ToastProvider } from '../../components/Toast';
import { formatSecondOfDay } from '../../domain/format';
import { StartScreen } from '../StartScreen';

/** 이번에 읽지 못한 프로젝트: 조금 전에 읽은 내용 옆에 그 시각을 적는다. */
vi.mock('react', async (original) => ({
  ...(await original<object>()),
  useSyncExternalStore: (_: unknown, read: () => unknown) => read(),
}));
const received = vi.hoisted(() => new Set<string>());
vi.mock('@tanstack/react-query', async (original) => {
  type Options = { queryKey: readonly unknown[] };
  const lib = await original<{ useQuery: (opts: Options) => object }>();
  return {
    ...lib,
    useQuery: (options: Options) => {
      const result = lib.useQuery(options);
      return received.has(JSON.stringify(options.queryKey))
        ? { ...result, isFetchedAfterMount: true }
        : result;
    },
  };
});
afterEach(() => received.clear());

const LISTED = '2026-12-31T04:05:06.700000+00:00';
const COUNTED = '2026-12-31T04:05:09.100000+00:00';
const actions = ['read', 'inspect', 'review', 'operate', 'manage'];
const project = (id: string, more: object = {}) =>
  ({
    id,
    name: `이름 ${id}`,
    task: 'goodbad',
    statusText: '상태',
    badge: { tone: 'ok', text: '' },
    resumeAt: 'result',
    cover: null,
    photoCount: 40,
    access: { role: 'admin', actions },
    ...more,
  }) as unknown as ProjectSummary;
const counted = (id: string, more: object = {}) => ({
  projectId: id,
  name: `이름 ${id}`,
  access: { role: 'admin', actions },
  nextAction: 'start_inspection',
  latestRun: null,
  reviewRunId: null,
  awaitingReviewCount: 0,
  ...more,
});

function home(listed: ProjectSummary[], summary: object, today: object) {
  const cache = new QueryClient({
    defaultOptions: { queries: { refetchOnMount: false, retryOnMount: false, retry: false } },
  });
  const set = (key: readonly unknown[], value: unknown) => {
    received.add(JSON.stringify(key));
    cache.setQueryData(key, value);
  };
  set(keys.projects, listed);
  set(['home'], summary);
  set(['review-queue', 'today', listed.map((p) => p.id)], today);
  const api = {
    capabilities: { teamSettings: true },
    projectAccess: {},
    site: { getHome: vi.fn() },
  } as unknown as Api;
  const html = renderToStaticMarkup(
    <QueryClientProvider client={cache}>
      <ApiProvider api={api}>
        <MemoryRouter>
          <ToastProvider>
            <StartScreen />
          </ToastProvider>
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
  cache.clear();
  return html;
}
const groups = { p: [], q: [] };

it('조금 전에 읽은 프로젝트의 줄과 확인 목록에만 읽은 시각이 있다', () => {
  const html = home(
    [project('p', { readAt: LISTED }), project('q')],
    { items: [counted('p', { readAt: COUNTED }), counted('q')] },
    { groups, unavailable: {}, readAt: { p: COUNTED } },
  );
  // 한 줄에 목록과 요약이 함께 있으면 먼저 읽은 시각을 적는다.
  const time = formatSecondOfDay(LISTED)!;
  expect(time).toMatch(/^\d\d:\d\d:\d\d$/);
  expect(html).toContain(`<span class="small muted" data-read-at="p">${time}에 읽은 내용</span>`);
  expect(html).toContain(
    `지금 내용을 아직 읽지 못해 ${formatSecondOfDay(COUNTED)}에 읽은 내용을 표시합니다.`,
  );
  // 시간이 모자랐거나 기록을 정리하는 중일 때도 나오는 문장이다.
  expect(html).not.toContain('저장하고 있어');
  expect(html).toMatch(new RegExp(`aria-label="[^"]*이름 p[^"]*${time}에 읽은 내용`));
  expect(html).not.toContain('data-read-at="q"');
  expect(html.match(/data-read-at="p"/g)).toHaveLength(2);
});

it('지금 읽은 답에는 시각이 없고, 확인하지 못했다고 적지 않는다', () => {
  const html = home(
    [project('p'), project('q')],
    { items: [counted('p', { readAt: null }), counted('q')] },
    { groups, unavailable: {} },
  );
  expect(html).toContain('이름 p');
  expect(html).not.toContain('읽은 내용');
  expect(html).not.toContain('확인하지 못했습니다');
});
