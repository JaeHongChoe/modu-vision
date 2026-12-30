import { QueryClient, QueryClientProvider, QueryObserver } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeAll, expect, it, vi } from 'vitest';
import { ApiProvider, type Api } from './api';
import { ApiError } from './api/types';
import { waitForRecords } from './screens/access/recordPreparation';
import { AfterSettlement } from './screens/inspection/ReviewNext';
import type { QueueItem } from './api/projectAccess';
import { ToastProvider } from './components/Toast';
import { readClaim, ReviewAssignment } from './screens/access/ReviewAssignment';
import { ModelHoldLine } from './screens/access/TodayQueue';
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
const notice = vi.hoisted(() => vi.fn());
vi.mock('./components/Toast', async (original) => ({
  ...(await original<object>()),
  useToast: () => notice,
}));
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
    return { isIdle: true, error: null };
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
it('Y9 미리 읽은 뒤 더 앞선 불합격이 도착하면 현재 첫 사진을 맡고 연다', () => {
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

it('Y11 답을 저장했으면 맡기 재조회가 끝나기 전에도 오늘로 돌아간다', () => {
  expect(returnedWhileReading).toBe(true);
});

it('맡기 조회가 30초 안에 끝나지 않으면 조회 실패를 알린다', async () => {
  vi.useFakeTimers();
  try {
    const result = readClaim(new Promise<never>(() => {}));
    const failed = expect(result).rejects.toThrow('이 사진을 누가 맡았는지 확인하지 못했습니다.');
    await vi.advanceTimersByTimeAsync(30_000);
    await failed;
  } finally {
    vi.useRealTimers();
  }
});

it('세 조회를 모두 보류해도 답 저장을 마치고 오늘로 이동한다', async () => {
  const cache = new QueryClient();
  notice.mockClear();
  const assignment = { id: 'expert/2', kind: 'expert', photoId: '2', claimedBy: 'reviewer' };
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
  const started: string[] = [];
  let release!: () => void;
  const pending = new Promise<void>((done) => (release = done));
  const stop = [
    ['review-queue', 'p', 'label-claim', assignment.id],
    ['label-quality', 'p'],
    ['expert-questions', 'p', '2'],
  ].map((queryKey) =>
    new QueryObserver(cache, {
      queryKey,
      initialData: assignment,
      refetchOnMount: false,
      queryFn: async () => {
        started.push(queryKey[0]!);
        await pending;
        return null;
      },
    }).subscribe(() => {}),
  );
  try {
    const saved = resolved[0]!(null, { action: 'resolve' });
    await new Promise((done) => setTimeout(done, 0));
    expect(started).toEqual(['review-queue', 'label-quality', 'expert-questions']);
    expect(notice).toHaveBeenCalledWith(expect.stringContaining('답을 보냈습니다.'));
    expect(navigate).toHaveBeenCalledWith('/');
    await saved;
  } finally {
    release();
    stop.forEach((unsubscribe) => unsubscribe());
    cache.clear();
  }
});

it('한 장씩 확인에서 이견 정리 뒤 준비 중이면 같은 목록을 다시 읽고 다른 오류는 반복하지 않는다', async () => {
  vi.useFakeTimers();
  // 이미 연 화면의 갱신이다. 서버 렌더링이 새로 붙을 때 다시 읽기를 시작하지 않는다.
  const cache = new QueryClient({ defaultOptions: { queries: { refetchOnMount: false } } });
  const queryKey = ['review-queue', 'p', 'disputed'];
  cache.setQueryData(queryKey, { items: [] });
  const read = vi
    .fn()
    .mockRejectedValueOnce(new ApiError('records_preparing', '준비 중'))
    .mockResolvedValue({ items: [] });
  const api = {
    capabilities: { teamSettings: true },
    projectAccess: { queue: read },
  } as unknown as Api;
  const render = () =>
    renderToStaticMarkup(
      <QueryClientProvider client={cache}>
        <ApiProvider api={api}>
          <MemoryRouter>
            <AfterSettlement projectId="p" />
          </MemoryRouter>
        </ApiProvider>
      </QueryClientProvider>,
    );
  try {
    render();
    const loading = cache.fetchQuery({ queryKey, queryFn: read, ...waitForRecords });
    await vi.advanceTimersByTimeAsync(4_999);
    expect(read).toHaveBeenCalledTimes(1);
    const notice = render();
    await vi.advanceTimersByTimeAsync(1);
    await loading;
    expect(notice).toContain('이전 결정 기록을 정리하는 중입니다.');
    expect(notice).toContain('role="status"');
    expect(notice).not.toContain('alert');
    expect(read).toHaveBeenCalledTimes(2);
    expect(render()).not.toContain('정리하는 중입니다.');
    expect(waitForRecords.retry(0, new ApiError('forbidden', '거절'))).toBe(false);
  } finally {
    cache.clear();
    vi.useRealTimers();
  }
});

it('모델 보류 사유마다 조치할 화면 하나를 연결하고 모르는 사유도 장수를 알린다', () => {
  for (const [reason, page, path] of [
    ['model_not_designated', 'model', 'operate/model'],
    ['model_files_changed', 'model', 'operate/model'],
    ['model_files_unconfirmed', 'model', 'operate/model'],
    ['pass_rule_changed', 'settings', 'settings#pass-targets'],
    ['normal_label_required', 'settings', 'data#normal-label'],
    ['normal_label_changed', 'settings', 'data#normal-label'],
    ['inspection_region_changed', 'region', 'settings/region'],
    ['inspection_region_hidden', 'region', 'settings/region'],
    ['inspection_region_unreadable', 'region', 'settings/region'],
    ['pass_candidate_held', 'evidence', 'result#pass-evidence'],
    ['label_added_after_training', 'evidence', 'result#pass-evidence'],
    ['unrecognized', 'model', null],
  ] as const) {
    const row = renderToStaticMarkup(
      <MemoryRouter>
        <ModelHoldLine name="검사 예시" stop={{ projectId: 'p', reason, count: 17, page }} />
      </MemoryRouter>,
    );
    expect(row).toContain('검사 예시');
    expect(row).toContain('합격 17장 보류');
    if (path) {
      expect(row.match(/href=/g)).toHaveLength(1);
      expect(row).toContain('href="/p/p/' + path + '"');
      expect(row).not.toContain('담당자에게 확인하십시오');
    } else {
      expect(row).not.toContain('href=');
      expect(row).toContain('보류 사유와 조치 방법을 프로젝트 담당자에게 확인하십시오.');
    }
  }
});
