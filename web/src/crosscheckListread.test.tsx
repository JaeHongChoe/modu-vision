import { QueryClient, QueryClientProvider, QueryObserver } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeAll, expect, it, vi } from 'vitest';
import { ApiProvider, type Api, type Project, type ProjectSummary } from './api';
import { useHome } from './api/homeHooks';
import { ApiError } from './api/types';
import { waitForRecords } from './screens/access/recordPreparation';
import { AfterSettlement } from './screens/inspection/ReviewNext';
import type { QueueItem } from './api/projectAccess';
import { ToastProvider } from './components/Toast';
import { readClaim, ReviewAssignment } from './screens/access/ReviewAssignment';
import { OperationOverview } from './screens/operation/OperationOverview';
import { settleDecision } from './api/hooks';
import { ModelHoldLine, TodayQueue, useQueueRows } from './screens/access/TodayQueue';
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
// Static rendering does not mount observers. Mark only the queue response just delivered.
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
    useMutation: ({ mutationFn, onSuccess }: { mutationFn: Advance; onSuccess?: Resolved }) => {
      if (onSuccess) resolved.push(onSuccess);
      mutations.push(mutationFn);
      return { isIdle: true, error: null };
    },
  };
});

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
    ['learning_check_failed', 'model', 'operate/model'],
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

async function projectOnTwoPages() {
  const { Http } = await import('./api/http/client');
  const { createHttpSite } = await import('./api/http/siteHttp');
  const old = { projectId: 'p', name: '검사', awaitingReviewCount: 0 };
  const first = Array.from({ length: 499 }, (_, i) => ({ projectId: 'x' + i }));
  // A new project at the front moves p across the offset boundary during the read.
  const pages = [
    { places: 500, items: [...first, old] },
    { places: 1, items: [], uncounted: [{ projectId: 'p', name: '검사' }] },
  ];
  const http = new Http({ fetch: async () => new Response(JSON.stringify(pages.shift())) });
  const answer = await createHttpSite(http, async () => 'm').getHome!();
  expect(pages).toHaveLength(0);
  return {
    counted: answer.items.some((p) => p.projectId === 'p'),
    unknown: answer.uncounted?.some((p) => p.projectId === 'p') ?? false,
  };
}

let combinedHome: Awaited<ReturnType<typeof projectOnTwoPages>>;
beforeAll(async () => {
  combinedHome = await projectOnTwoPages();
});
it('Y13 이후 쪽에서 미집계로 바뀐 프로젝트에 앞쪽의 0장을 쓰지 않는다', () => {
  expect(combinedHome).toEqual({ counted: false, unknown: true });
});

const project = {
  id: 'p',
  task: 'goodbad',
  name: '검사',
  photoCount: 5,
  access: { actions: ['inspect', 'review'] },
} as unknown as Project;

function view(cache: QueryClient, screen: React.ReactNode) {
  const api = {
    capabilities: { teamSettings: true },
    projectAccess: {},
    site: {},
  } as unknown as Api;
  return renderToStaticMarkup(
    <QueryClientProvider client={cache}>
      <ApiProvider api={api}>
        <MemoryRouter>
          <ToastProvider>{screen}</ToastProvider>
        </MemoryRouter>
      </ApiProvider>
    </QueryClientProvider>,
  );
}

function Today() {
  const queue = useQueueRows([project as unknown as ProjectSummary]);
  return <TodayQueue queue={queue} inspectionTotals={[]} held={null} />;
}

function today(items: unknown[], ...answers: object[]) {
  const cache = new QueryClient();
  const key = ['review-queue', 'today', ['p']];
  received.add(JSON.stringify(key));
  try {
    return answers.map((extra) => {
      cache.setQueryData(key, { groups: { p: items }, unavailable: {}, ...extra });
      return view(cache, <Today />);
    });
  } finally {
    received.clear();
    cache.clear();
  }
}

let mixedCounts: number[];
beforeAll(() => {
  // Same two summaries as test_today_separates_ordinary_and_earlier_pass_groups.
  const first = (id: number, total: number) => ({
    id: 'inspection/r-' + id,
    kind: 'inspection',
    run: 'r',
    photoId: String(id),
    claimedBy: null,
    group: { total, mine: 0, rejected: 0, runCount: total },
  });
  const html = today([first(1, 1), { ...first(2, 4), earlierPass: true }], {})[0]!;
  mixedCounts = [...html.matchAll(/class="st">(\d+)장/g)].map((m) => Number(m[1]));
  expect(mixedCounts.length).toBeGreaterThan(0);
});

it('Y17 오늘 같은 검사의 일반 재검 한 장과 이전 합격 네 장을 모두 센다', () => {
  expect(mixedCounts.reduce((sum, n) => sum + n, 0)).toBe(5);
});

it('오늘 최신 응답에 없는 모델 조치나 읽지 못한 프로젝트의 조치를 남기지 않는다', () => {
  const modelStops = [{ projectId: 'p', reason: 'pass_rule_changed', page: 'settings', count: 4 }];
  const link = '/p/p/settings#pass-targets';
  const [before, after, missing] = today(
    [],
    { modelStops },
    {},
    {
      modelStops,
      unavailable: { p: 'unavailable' },
    },
  );
  expect(before).toContain(link);
  expect(after).not.toContain(link);
  expect(missing).not.toContain(link);
});

let duringRefresh: string;
beforeAll(async () => {
  const cache = new QueryClient();
  const key = ['inspections', 'p', 'available', 'history'];
  const second = ['review-queue', 'p', 'second', false];
  const history = (reviewCount: number) => ({
    items: [{ id: 'r', state: 'completed', reviewCount, processed: 1, total: 1 }],
    unreadable: [],
  });
  cache.setQueryData(['models', 'p'], { items: [], activeModelId: null });
  cache.setQueryData(key, history(1));
  cache.setQueryData(['inspections', 'p', 'deleted', 'history'], { items: [], unreadable: [] });
  vi.useFakeTimers();
  try {
    settleDecision(cache, 'p', 'r', {
      id: 1,
      name: '1.png',
      verdict: 'REVIEW',
      decision: 'NG',
      decisionRevision: 1,
      reviewer: null,
      reviewedAt: '2026-12-01T00:01:00Z',
    });
    expect(cache.getQueryState(key)?.isInvalidated).toBe(true);
    let finish!: (value: ReturnType<typeof history>) => void;
    const response = new Promise<ReturnType<typeof history>>((resolve) => {
      finish = resolve;
    });
    const refresh = cache.fetchQuery({ queryKey: key, queryFn: () => response });
    cache.setQueryData(second, { items: [] });
    received.add(JSON.stringify(second));
    const render = () => view(cache, <OperationOverview project={project} />);
    expect(cache.getQueryState(key)?.fetchStatus).toBe('fetching');
    try {
      duringRefresh = render();
    } finally {
      finish(history(0));
      await refresh;
    }
    expect(render()).not.toContain('재검 1장 확인 시작');
    // In a release with automatic pass open, both summaries may carry a model action.
    const stop = { projectId: 'p', reason: 'pass_rule_changed', page: 'settings', count: 4 };
    cache.setQueryData(second, { items: [], modelStops: [stop] });
    expect(render()).toContain('/p/p/settings#pass-targets');
    cache.setQueryData(second, { items: [] });
    expect(render()).not.toContain('/p/p/settings#pass-targets');
  } finally {
    received.clear();
    cache.clear();
    vi.useRealTimers();
  }
});

it('Y18 저장 뒤 새 검사 목록을 기다리는 운영 현황에서 이전 한 장을 열지 않는다', () => {
  expect(duringRefresh).not.toContain('재검 1장 확인 시작');
});

it('오늘의 줄과 전체·종류 단추가 대표 사진 순서와 관계없이 같은 장수를 쓴다', () => {
  const first = {
    id: 'inspection/r-1',
    kind: 'inspection',
    run: 'r',
    claimedBy: 'me',
    group: { total: 1, mine: 1, rejected: 0, runCount: 1 },
  };
  const earlier = {
    ...first,
    id: 'inspection/r-2',
    earlierPass: true,
    group: { total: 4, mine: 2, rejected: 0, runCount: 4 },
  };
  const other = { id: 'blocked/r-9', kind: 'blocked', run: 'r', claimedBy: null };
  for (const items of [
    [first, earlier, other],
    [earlier, first, other],
  ]) {
    const html = today(items, {})[0]!;
    expect(html).toContain('전체 6');
    expect(html).toContain('재검 5');
    expect(html).toContain('다시 확인 1');
    expect(html).toContain('class="st">5장');
    expect(html).toContain('내가 맡음 3건');
    expect(html).not.toContain('장이 있는 검사부터');
  }
});

it('목록이 미확인이면 이전 검사의 합계를 대신 내보내지 않는다', () => {
  const p = project as unknown as ProjectSummary;
  const entry = {
    project: p,
    runId: 'r',
    runName: null,
    runCreatedAt: null,
    runCount: 5,
    total: 5,
    trialCount: 0,
    runs: 1,
  };
  const cache = new QueryClient();
  const queue = {
    total: 1,
    loaded: 0,
    pending: false,
    failed: true,
    rows: [],
    leftOut: [],
    retry: () => {},
    missing: [{ project: p, noPhoto: false, checking: false }],
  };
  try {
    const html = view(cache, <TodayQueue queue={queue} inspectionTotals={[entry]} />);
    expect(html).toContain('aria-labelledby="home-review"');
    expect(html).toContain('재검과 이름표 확인 목록을 불러오지 못했습니다.');
    expect(html).toContain('다시 시도');
    expect(html).not.toContain('5장');
    expect(html).not.toContain('0장');
    const pending = { ...queue, failed: false, missing: [], pending: true };
    expect(view(cache, <TodayQueue queue={pending} inspectionTotals={[entry]} />)).toContain('5장');
    expect(
      view(
        cache,
        <TodayQueue
          queue={pending}
          inspectionTotals={[entry]}
          uncounted={[{ projectId: p.id, name: p.name }]}
        />,
      ),
    ).not.toContain('5장');
  } finally {
    cache.clear();
  }
});

it('홈을 다시 읽다 실패해도 미집계가 남고 새 집계가 오면 장수를 갱신한다', async () => {
  const cache = new QueryClient({ defaultOptions: { queries: { refetchOnMount: false } } });
  const queryKey = ['home'];
  const api = { capabilities: {}, site: { getHome: vi.fn() } } as unknown as Api;
  const p = { projectId: project.id, name: project.name };
  const counted = { ...p, reviewRunId: 'r', awaitingReviewCount: 5 };
  function Home() {
    const state = useHome([project as unknown as ProjectSummary]);
    return (
      <>
        {state.uncounted.map((row) => row.name)}
        {state.entries.map((row) => row.total)}
      </>
    );
  }
  const render = () =>
    renderToStaticMarkup(
      <QueryClientProvider client={cache}>
        <ApiProvider api={api}>
          <Home />
        </ApiProvider>
      </QueryClientProvider>,
    );
  received.add(JSON.stringify(queryKey));
  try {
    cache.setQueryData(queryKey, { items: [counted] });
    expect(render()).toBe('5');
    cache.setQueryData(queryKey, { items: [counted], uncounted: [p] });
    expect(render()).toBe(p.name);
    await expect(
      cache.fetchQuery({
        queryKey,
        queryFn: async () => {
          throw new Error('중단');
        },
        retry: false,
      }),
    ).rejects.toThrow('중단');
    expect(render()).toBe(p.name);
    cache.setQueryData(queryKey, { items: [{ ...counted, awaitingReviewCount: 3 }] });
    expect(render()).toBe('3');
  } finally {
    received.clear();
    cache.clear();
  }
});
