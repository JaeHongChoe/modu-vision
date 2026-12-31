import {
  environmentManager,
  QueryClient,
  QueryClientProvider,
  QueryObserver,
} from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { ApiProvider, type Api } from '../../api';
import { keys } from '../../api/hooks';
import { todayQuery } from '../../api/todayQuery';
import { ToastProvider } from '../../components/Toast';
import { formatSecondOfDay } from '../../domain/format';
import { StartScreen } from '../StartScreen';

vi.mock('react', async (original) => ({
  ...(await original<object>()),
  useSyncExternalStore: (_: unknown, read: () => unknown) => read(),
}));
vi.mock('@tanstack/react-query', async (original) => {
  type Options = { queryKey: readonly unknown[] };
  const lib = await original<{ useQuery: (opts: Options) => object }>();
  return {
    ...lib,
    useQuery: (options: Options) => ({
      ...lib.useQuery(options),
      isFetchedAfterMount: options.queryKey[0] !== 'review-queue',
    }),
  };
});
afterEach(() => {
  vi.useRealTimers();
});

async function afterTenSeconds() {
  vi.useFakeTimers();
  environmentManager.setIsServer(() => false);
  const client = new QueryClient();
  const readAt = new Date(Date.now() - 9000).toISOString();
  const api = {
    today: vi.fn(async () => ({
      groups: { p: [] },
      unavailable: {},
      readAt: { p: readAt },
    })),
  };
  const observer = new QueryObserver(client, todayQuery(api, ['p']));
  const close = observer.subscribe(() => {});
  try {
    await vi.advanceTimersByTimeAsync(0);
    expect(observer.getCurrentResult().data?.readAt?.p).toBe(readAt);
    await vi.advanceTimersByTimeAsync(2000);
    return (
      observer.getCurrentResult().data?.readAt?.p === readAt && api.today.mock.calls.length === 1
    );
  } finally {
    close();
    client.clear();
    environmentManager.setIsServer(() => typeof window === 'undefined');
  }
}

function pendingToday() {
  vi.useFakeTimers();
  const readAt = new Date(Date.now() - 3000).toISOString();
  const client = new QueryClient({
    defaultOptions: { queries: { refetchOnMount: false, retry: false } },
  });
  const projects = Array.from({ length: 1 }, (_, n) => ({
    id: String(n),
    name: `검사 ${n}`,
    task: 'goodbad',
    statusText: '상태',
    badge: { tone: 'ok', text: '' },
    resumeAt: 'result',
    photoCount: 40,
    access: { role: 'admin', actions: ['read', 'inspect', 'review', 'operate', 'manage'] },
  }));
  client.setQueryData(keys.projects, projects);
  client.setQueryData(['home'], {
    items: projects.map(({ id, name, access }) => ({
      projectId: id,
      name,
      access,
      nextAction: 'start_inspection',
      latestRun: null,
      reviewRunId: 'run',
      awaitingReviewCount: 17,
      readAt,
    })),
  });
  const api = {
    capabilities: { teamSettings: false },
    projectAccess: {},
    site: { getHome: vi.fn() },
  } as unknown as Api;
  const html = renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <ApiProvider api={api}>
        <MemoryRouter>
          <ToastProvider>
            <StartScreen />
          </ToastProvider>
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
  client.clear();
  return { html, time: formatSecondOfDay(readAt)! };
}

it('keeps both boundary inputs observable', async () => {
  await afterTenSeconds();
  const { html, time } = pendingToday();
  expect(time).toMatch(/^\d\d:\d\d:\d\d$/);
  expect(html).toContain('오늘');
});

it.fails(
  'HL14 refreshes or withdraws a nine-second-old Today answer before it turns eleven',
  async () => {
    expect(await afterTenSeconds()).toBe(false);
  },
);

it.fails('HL15 dates the inspection total while Today is still loading', () => {
  const { html, time } = pendingToday();
  expect(html.includes('재검 17장') && !html.includes(time)).toBe(false);
});
