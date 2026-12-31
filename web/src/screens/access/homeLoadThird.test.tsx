import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { ApiProvider, type Api } from '../../api';
import { keys } from '../../api/hooks';
import { ToastProvider } from '../../components/Toast';
import { StartScreen } from '../StartScreen';

vi.mock('react', async (original) => ({
  ...(await original<object>()),
  useSyncExternalStore: (_: unknown, read: () => unknown) => read(),
}));
vi.mock('@tanstack/react-query', async (original) => {
  const lib = await original<{ useQuery: (opts: object) => object }>();
  return {
    ...lib,
    useQuery: (options: object) => ({ ...lib.useQuery(options), isFetchedAfterMount: true }),
  };
});

function firstPage(later: number) {
  vi.useFakeTimers({ toFake: ['Date'] });
  const cache = new QueryClient();
  try {
    const readAt = new Date().toISOString();
    const access = { role: 'admin', actions: ['read', 'inspect', 'review', 'operate', 'manage'] };
    cache.setQueryData(keys.projects, [
      {
        id: 'p',
        name: '장수 확인',
        task: 'goodbad',
        statusText: '사진 37장',
        photoCount: 37,
        badge: { tone: 'ok', text: '' },
        resumeAt: 'photos',
        access,
        readAt,
      },
    ]);
    cache.setQueryData(['home'], {
      items: [
        { projectId: 'p', name: '장수 확인', nextAction: 'start_inspection', access, readAt },
      ],
    });
    cache.setQueryData(['review-queue', 'today', ['p']], {
      groups: { p: [] },
      unavailable: {},
      readAt: { p: readAt },
    });
    vi.setSystemTime(Date.now() + later);
    const api = {
      capabilities: { teamSettings: true },
      projectAccess: {},
      site: { getHome: vi.fn() },
    } as unknown as Api;
    return renderToStaticMarkup(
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
  } finally {
    cache.clear();
    vi.useRealTimers();
  }
}

it('shows the dated project count before expiry and warns on Today after expiry', () => {
  expect(firstPage(8000)).toContain('사진 37장');
  expect(firstPage(8000)).toContain('에 읽은 내용');
  expect(firstPage(10001)).toContain('읽은 지 10초가 지나');
});

it.fails('HL21 hides the project photo count when the other two readings expire', () => {
  expect(firstPage(10001)).not.toContain('사진 37장');
});
