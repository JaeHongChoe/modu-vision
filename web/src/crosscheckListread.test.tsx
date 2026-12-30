import { QueryClient, QueryClientProvider, QueryObserver } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeAll, expect, it, vi } from 'vitest';
import { ApiProvider, type Api } from './api';
import type { QueueItem } from './api/projectAccess';
import { ToastProvider } from './components/Toast';
import { ReviewAssignment } from './screens/access/ReviewAssignment';
import { SecondInspectionCheck } from './screens/access/SecondInspectionCheck';

vi.mock('react', async (original) => ({
  ...(await original<object>()),
  useSyncExternalStore: (_: unknown, read: () => unknown) => read(),
}));

// Capture the panel's actual advance function (release, advance, save, undo).
type Advance = (choice: 'agree') => Promise<{ next: QueueItem | undefined }>;
type Resolved = (result: unknown, choice: { action: 'resolve' }) => Promise<void>;
const resolved = vi.hoisted(() => [] as Resolved[]);
const navigate = vi.hoisted(() => vi.fn());
vi.mock('react-router-dom', async (original) => ({
  ...(await original<object>()),
  useNavigate: () => navigate,
}));
const mutations = vi.hoisted(() => [] as Advance[]);
vi.mock('@tanstack/react-query', async (original) => ({
  ...(await original<object>()),
  useMutation: ({ mutationFn, onSuccess }: { mutationFn: Advance; onSuccess?: Resolved }) => {
    if (onSuccess) resolved.push(onSuccess);
    mutations.push(mutationFn);
    return {};
  },
}));

const check = (id: number): QueueItem => ({
  id: `second/inspection/r-${id}/1`,
  kind: 'second',
  source: 'inspection',
  confirmsReject: true,
  decision: 'NG',
  claimedBy: null,
  run: 'r',
  photoId: String(id),
});

async function advance(prefetched: boolean) {
  const cache = new QueryClient();
  const active = check(1);
  if (prefetched) {
    cache.setQueryData(['review-queue', 'p', 'check', true, false, 'ahead', active.id], {
      items: [check(2)],
    });
  }
  // A higher-ranked third photo now leads the same group. Both remain claimable.
  const claims: string[] = [];
  const api = {
    projectAccess: {
      queue: async () => ({ items: [check(3)] }),
      act: async (_: string, request: { item: string }) => claims.push(request.item),
    },
  } as unknown as Api;
  mutations.length = 0;
  renderToStaticMarkup(
    <QueryClientProvider client={cache}>
      <ApiProvider api={api}>
        <MemoryRouter>
          <ToastProvider>
            <SecondInspectionCheck projectId="p" item={active} />
          </ToastProvider>
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
  const { next } = await mutations[1]!('agree');
  cache.clear();
  return { claims, next: next?.id };
}

let warm: Awaited<ReturnType<typeof advance>>;
beforeAll(async () => {
  warm = await advance(true);
  expect([check(2).id, check(3).id]).toContain(warm.next);
  expect(warm.claims).toEqual([warm.next]);
});

const expected = { claims: [check(3).id], next: check(3).id };
it('새로 읽은 목록의 첫 불합격을 맡고 연다', async () => {
  expect(await advance(false)).toEqual(expected);
});
it.fails('Y9 미리 읽은 뒤 더 앞선 불합격이 도착하면 현재 첫 사진을 맡고 연다', () => {
  expect(warm).toEqual(expected);
});

// Keep a claim read active as it would be in a mounted assignment. Only its
// network reply is delayed. The answer has already been accepted.
let returnedWhileReading: boolean;
beforeAll(async () => {
  const cache = new QueryClient();
  const assignment = { id: 'expert/1', kind: 'expert', photoId: '1', claimedBy: 'reviewer' };
  const queryKey = ['review-queue', 'p', 'label-claim', assignment.id];
  const api = { capabilities: { teamSettings: true }, projectAccess: {} } as unknown as Api;
  resolved.length = 0;
  navigate.mockClear();
  renderToStaticMarkup(
    <QueryClientProvider client={cache}>
      <ApiProvider api={api}>
        <MemoryRouter initialEntries={[{ pathname: '/p', state: { assignment } }]}>
          <ToastProvider>
            <Routes>
              <Route path="/:projectId" element={<ReviewAssignment />} />
            </Routes>
          </ToastProvider>
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
  expect(resolved).toHaveLength(1);
  expect(cache.getQueryCache().find({ queryKey })).toBeDefined();
  let release!: () => void;
  const pending = new Promise<void>((done) => {
    release = done;
  });
  const observer = new QueryObserver(cache, {
    queryKey,
    initialData: assignment,
    refetchOnMount: false,
    queryFn: async () => {
      await pending;
      return null;
    },
  });
  const unsubscribe = observer.subscribe(() => {});
  const saved = resolved[0]!(null, { action: 'resolve' });
  await new Promise((done) => setTimeout(done, 0));
  returnedWhileReading = navigate.mock.calls.some(([path]) => path === '/');
  release();
  await saved;
  expect(navigate).toHaveBeenCalledWith('/');
  unsubscribe();
  cache.clear();
});

it.fails('Y11 답을 저장했으면 맡기 재조회가 끝나기 전에도 오늘로 돌아간다', () => {
  expect(returnedWhileReading).toBe(true);
});
