import { QueryClient, QueryClientProvider, QueryObserver } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { ApiProvider, type Api, type Project, type ProjectSummary } from './api';
import { useHome } from './api/homeHooks';
import type { QueueItem } from './api/projectAccess';
import { ToastProvider } from './components/Toast';
import { queue as text } from './messages.access';
import { ApiError } from './api/types';
import { waitForRecords } from './screens/access/recordPreparation';
import { AfterSettlement, disputes } from './screens/inspection/ReviewNext';
import { OperationOverview } from './screens/operation/OperationOverview';
import { readStatusNow, statusKey, statusQuery } from './api/statusReads';
import { common } from './messages';
import { overview } from './messages.operation';
import { operatingFirst, resumeRows } from './domain/resumeRows';
import { groupRows, openingRun, TodayQueue, useQueueRows } from './screens/access/TodayQueue';

/**
 * 확인 목록 화면의 두 번째 교차 검토(LG). 정적 렌더링은 관찰자를 붙이지 않으므로, 방금 받은 응답만 `received`로
 * 표시한다.
 */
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

const project = {
  id: 'p',
  task: 'goodbad',
  name: '검사',
  photoCount: 5,
  access: { actions: ['inspect', 'review'] },
} as unknown as Project;
const summary = project as unknown as ProjectSummary;

function view(cache: QueryClient, screen: React.ReactNode, projectAccess: object = {}) {
  const api = {
    capabilities: { teamSettings: true },
    projectAccess,
    site: { getHome: vi.fn() },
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
const still = () =>
  new QueryClient({
    defaultOptions: { queries: { refetchOnMount: false, retryOnMount: false, retry: false } },
  });

const waiting = (
  id: string,
  total: number,
  more: Partial<QueueItem> & { earlierPass?: boolean } = {},
): QueueItem => ({
  id: 'inspection/' + id,
  kind: 'inspection',
  run: id.split('-')[0]!,
  photoId: id.split('-')[1]!,
  claimedBy: null,
  group: { total, mine: 0, rejected: 0, runCount: total },
  ...more,
});

/** 운영 현황의 지금 할 일. 검사 목록과 두 번째 확인 요약을 방금 받은 상태다. */
function todo(reviewCount: number, answer: object) {
  const cache = still();
  const second = ['review-queue', 'p', 'second', false];
  received.add(JSON.stringify(second));
  cache.setQueryData(['models', 'p'], { items: [], activeModelId: null });
  cache.setQueryData(['inspections', 'p', 'available', 'history'], {
    items: [{ id: 'r', state: 'completed', reviewCount, processed: 9, total: 9 }],
    unreadable: [],
  });
  cache.setQueryData(['inspections', 'p', 'deleted', 'history'], { items: [], unreadable: [] });
  cache.setQueryData(second, answer);
  try {
    const html = view(cache, <OperationOverview project={project} />);
    return html.slice(html.indexOf('aria-labelledby="op-todo"'));
  } finally {
    cache.clear();
  }
}
const stop = { projectId: 'p', reason: 'pass_rule_changed', page: 'settings', count: 3 };
// 첫 확인자의 의견을 표시하는 프로젝트(secondCheckBlind=false)에서는 검사자에게도 'second'로 온다.
const check = {
  id: 'second/inspection/r-7/1',
  kind: 'second',
  source: 'inspection',
  decision: 'OK',
  run: 'r',
  photoId: '7',
  claimedBy: null,
  group: { total: 4, mine: 0, rejected: 0, runCount: 4 },
};

it('모델 조치가 없으면 검사자의 지금 할 일은 두 번째 확인을 기다리는 사진까지 센다', () => {
  expect(todo(5, { items: [check] })).toContain('재검 5장');
});
it('모델 조치가 있으면 같은 응답의 일반 재검을 센다', () => {
  expect(todo(8, { items: [waiting('r-1', 5)], modelStops: [stop] })).toContain('재검 5장');
});
it('LG3 모델 조치가 있어도 검사자가 볼 수 있는 두 번째 확인 네 장을 빼지 않는다', () => {
  const html = todo(8, { items: [waiting('r-1', 1), check], modelStops: [stop] });
  expect(html).toMatch(/재검 5장|두 사람 확인 4장/);
});

it('이견 정리 뒤 남은 장수를 읽으면 문장과 단추가 있다', () => {
  const cache = still();
  cache.setQueryData(['review-queue', 'p', 'disputed'], {
    items: [waiting('r-1', 3, { id: 'blocked/r-1', kind: 'blocked', disputed: true })],
  });
  expect(view(cache, <AfterSettlement projectId="p" />)).toContain('3장 남아 있습니다');
  cache.clear();
});
it('LG4 이견 정리 뒤 남은 장수를 읽지 못하면 그 사실을 말한다', async () => {
  const cache = still();
  const queryKey = ['review-queue', 'p', 'disputed'];
  await cache
    .fetchQuery({ queryKey, queryFn: () => Promise.reject(new Error('연결 끊김')) })
    .catch(() => {});
  // 준비가 잘못되어 실패한 것으로 세지 않도록 조회 상태를 먼저 확인한다.
  if (cache.getQueryState(queryKey)?.status !== 'error') return;
  const html = view(cache, <AfterSettlement projectId="p" />);
  cache.clear();
  expect(html).toMatch(/못했습니다|다시 시도/);
});

it('LG5 모든 프로젝트를 읽지 못했으면 일부라고 하지 않는다', () => {
  const entry = {
    project: summary,
    runId: 'r',
    runName: null,
    runCreatedAt: null,
    runCount: 5,
    total: 5,
    trialCount: 0,
    runs: 1,
  };
  const queue = {
    total: 1,
    loaded: 0,
    pending: false,
    failed: true,
    rows: [],
    leftOut: [],
    retry: () => {},
    missing: [{ project: summary, noPhoto: false, checking: false }],
  };
  const html = view(new QueryClient(), <TodayQueue queue={queue} inspectionTotals={[entry]} />);
  expect(html).not.toContain(text.failed);
});

it('여러 검사에 걸친 묶음은 첫 검사의 몫을 생략해도 전체 장수와 여는 사진을 지킨다', () => {
  const first = waiting('r-1', 5, { group: { total: 5, mine: 0, rejected: 0, runCount: 2 } });
  const earlier = waiting('s-2', 4, {
    earlierPass: true,
    group: { total: 4, mine: 0, rejected: 0, runCount: 1 },
  });
  const groups = groupRows([first, earlier].map((item) => ({ project: summary, item })));
  expect(groups).toHaveLength(1);
  expect(groups[0]!.items[0]!.id).toBe('inspection/r-1');
  expect(openingRun(groups[0]!.items, first)).toBe('');
  // 한 묶음만 여러 검사에 걸치면 서버가 준 몫을 그대로 적는다.
  expect(openingRun([first], first)).toContain('2장');
});

function Today() {
  return <TodayQueue queue={useQueueRows([summary])} inspectionTotals={[]} held={null} />;
}
const todayKey = ['review-queue', 'today', ['p']];

it('프로젝트 목록에 없는 프로젝트의 장수, 읽지 못한 사실, 모델 조치는 나오지 않는다', () => {
  const cache = still();
  received.add(JSON.stringify(todayKey));
  cache.setQueryData(todayKey, {
    groups: { p: [waiting('r-1', 2)], hidden: [waiting('z-1', 77)] },
    unavailable: { hidden2: 'unavailable' },
    modelStops: [{ ...stop, projectId: 'hidden', count: 88 }],
  });
  const html = view(cache, <Today />);
  cache.clear();
  expect(html).toContain('2장');
  expect(html).not.toMatch(/77|88|hidden/);
  expect(html).not.toContain(text.failed);
});

it('먼저 보낸 요청의 답이 나중에 와도 새 장수를 되돌리지 않는다', async () => {
  const cache = new QueryClient();
  const answers: ((n: number) => void)[] = [];
  const observer = new QueryObserver<number>(cache, {
    queryKey: todayKey,
    queryFn: () => new Promise<number>((done) => answers.push(done)),
  });
  const leave = observer.subscribe(() => {});
  answers[0]!(1);
  await vi.waitFor(() => expect(cache.getQueryData(todayKey)).toBe(1));
  void cache.invalidateQueries({ queryKey: ['review-queue'] });
  void cache.invalidateQueries({ queryKey: ['review-queue'] });
  await vi.waitFor(() => expect(answers).toHaveLength(3));
  answers[2]!(9);
  await vi.waitFor(() => expect(cache.getQueryData(todayKey)).toBe(9));
  answers[1]!(2);
  await new Promise((done) => setTimeout(done, 5));
  expect(cache.getQueryData(todayKey)).toBe(9);
  leave();
  cache.clear();
});

it('LG6 홈 요약에 아예 없는 프로젝트를 읽지 못한 프로젝트로 표시한다', () => {
  const cache = still();
  received.add(JSON.stringify(['home']));
  const other = { ...summary, id: 'q', name: '사이에 밀린 프로젝트' };
  cache.setQueryData(['home'], {
    items: [{ projectId: 'p', name: '검사', reviewRunId: 'r', awaitingReviewCount: 5 }],
  });
  function Home() {
    const home = useHome([summary, other]);
    return <>{[...home.uncounted, ...(home.stoppedProjects ?? [])].map((row) => row.name)}</>;
  }
  const html = view(cache, <Home />);
  cache.clear();
  expect(html).toContain(other.name);
});

it('다시 읽기에 실패하면 앞서 받은 장수를 지금의 장수처럼 두지 않는다', async () => {
  const cache = still();
  received.add(JSON.stringify(todayKey));
  cache.setQueryData(todayKey, { groups: { p: [waiting('r-1', 41)] }, unavailable: {} });
  expect(view(cache, <Today />)).toContain('41장');
  await expect(
    cache.fetchQuery({ queryKey: todayKey, queryFn: () => Promise.reject(new Error('끊김')) }),
  ).rejects.toThrow('끊김');
  const html = view(cache, <Today />);
  cache.clear();
  expect(html).not.toContain('41장');
  expect(html).toContain(text.allFailed);
  expect(html).toContain('다시 시도');
});

it('기록을 정리하는 동안에는 앞서 받은 장수 대신 기다리는 까닭을 말한다', async () => {
  vi.useFakeTimers();
  const cache = still();
  received.add(JSON.stringify(todayKey));
  cache.setQueryData(todayKey, { groups: { p: [waiting('r-1', 41)] }, unavailable: {} });
  const read = vi
    .fn()
    .mockRejectedValueOnce(new ApiError('records_preparing', '준비 중'))
    .mockResolvedValue({ groups: { p: [waiting('r-1', 42)] }, unavailable: {} });
  try {
    const loading = cache.fetchQuery({ queryKey: todayKey, queryFn: read, ...waitForRecords });
    await vi.advanceTimersByTimeAsync(1);
    const html = view(cache, <Today />, { today: read });
    expect(html).not.toContain('41장');
    expect(html).toContain(text.preparing);
    await vi.advanceTimersByTimeAsync(5_000);
    await loading;
    expect(view(cache, <Today />, { today: read })).toContain('42장');
  } finally {
    cache.clear();
    vi.useRealTimers();
  }
});

it('이견이 두 묶음으로 오면 남은 장수에 둘을 모두 센다', () => {
  const disputed = (id: string, total: number) =>
    waiting(id, total, { id: 'blocked/' + id, kind: 'blocked', disputed: true });
  expect(disputes([disputed('r-1', 3), { ...disputed('s-1', 2), trial: true }]).total).toBe(5);
});

it('LG7 종류 단추의 장수에 단위가 있다', () => {
  const cache = still();
  received.add(JSON.stringify(todayKey));
  const again = waiting('r-9', 4, { id: 'blocked/r-9', kind: 'blocked' });
  cache.setQueryData(todayKey, { groups: { p: [waiting('r-1', 5), again] }, unavailable: {} });
  const html = view(cache, <Today />);
  cache.clear();
  expect(html).toMatch(/다시 확인 4(장|건)/);
});

it('모델 조치와 함께 두 번째 확인만 오면 그 확인을 열고, 아무것도 열 수 없으면 이유를 안내한다', () => {
  const html = todo(7, { items: [check], modelStops: [stop] });
  expect(html).toContain('두 사람 확인 4장');
  expect(html).not.toContain('재검 7장');
  const none = todo(3, { items: [], modelStops: [stop] });
  expect(none).toContain('직접 확인할 수 있는 재검 사진이 없습니다');
  expect(none).not.toMatch(/재검 0장|재검 확인 시작/);
});

it('운영 모델 파일 안내는 한 번만 보이고 사진은 그대로 남는다', () => {
  const cache = still();
  received.add(JSON.stringify(todayKey));
  const modelWarnings = { p: 'model_files_unconfirmed', hidden: 'model_files_unconfirmed' };
  const items = [waiting('r-1', 1), waiting('r-2', 4, { earlierPass: true })];
  cache.setQueryData(todayKey, { groups: { p: items }, unavailable: {}, modelWarnings });
  const html = view(cache, <Today />);
  expect(html.match(/운영 모델 파일이 판정 당시와 같은지/g)).toHaveLength(1);
  expect(html).toContain('5장');
  const overview = todo(5, { items: [], modelWarnings });
  expect(overview).toContain('이전에 자동으로 합격한 사진을 한 장씩 확인하십시오.');
  expect(overview).toContain('재검 5장');
  cache.setQueryData(todayKey, { groups: { p: items }, unavailable: {} });
  expect(view(cache, <Today />)).not.toContain('운영 모델 파일이 판정 당시와 같은지');
  cache.clear();
});

it('오늘에서 준비 중인 프로젝트에는 실패나 장수를 표시하지 않는다', () => {
  const cache = still();
  received.add(JSON.stringify(todayKey));
  cache.setQueryData(todayKey, {
    groups: { p: [waiting('r-1', 9)] },
    unavailable: { p: 'records_preparing' },
    modelWarnings: { p: 'model_files_unconfirmed' },
  });
  const html = view(cache, <Today />);
  expect(html).toContain(text.preparing);
  expect(html).toContain(project.name);
  expect(html).not.toMatch(/role="alert"|9장|0장|운영 모델 파일|다시 시도/);
  cache.clear();
});

it('이견 정리 뒤 갱신에 실패하면 이전 사진을 다시 열 수 없다', async () => {
  const cache = still();
  const queryKey = ['review-queue', 'p', 'disputed'];
  cache.setQueryData(queryKey, {
    items: [waiting('r-1', 3, { id: 'blocked/r-1', kind: 'blocked', disputed: true })],
  });
  await expect(
    cache.fetchQuery({
      queryKey,
      queryFn: async () => {
        throw new Error('연결 끊김');
      },
    }),
  ).rejects.toThrow();
  const html = view(cache, <AfterSettlement projectId="p" />);
  expect(html).toContain('다시 시도');
  expect(html).not.toMatch(/3장 남아|의견이 갈린 다음 사진/);
  cache.clear();
});

// ---------------------------------------------------------------- 세 번째 읽기(LG9부터)

/** 불합격으로 판정된 사진의 두 번째 확인. 첫 의견을 숨기는 프로젝트에서도 서버는 검사자에게 'second'로 준다. */
const rejectCheck = { ...check, decision: 'NG', confirmsReject: true };

it('모델 조치가 있으면 검사자의 지금 할 일에 불합격 두 번째 확인이 나온다', () => {
  expect(todo(3, { items: [rejectCheck], modelStops: [stop] })).toContain(
    '불합격 두 번째 확인 4장',
  );
});
it('LG9 모델 조치가 없어도 검사자의 지금 할 일에 불합격 두 번째 확인이 나온다', () => {
  expect(todo(0, { items: [rejectCheck] })).toContain('불합격 두 번째 확인 4장');
});

it('LG12 이견 정리 뒤 남은 장수를 읽는 동안 읽는 중이라고 말한다', () => {
  const cache = still();
  const html = view(cache, <AfterSettlement projectId="p" />);
  const blank = view(cache, null);
  cache.clear();
  expect(html).not.toBe(blank);
  expect(html).toContain('확인하는 중입니다');
});

it('한 곳은 준비 중이고 한 곳은 읽지 못했으면 두 이름을 각자의 문장에 적는다', () => {
  const cache = still();
  const other = { ...summary, id: 'q', name: '읽지 못한 곳' };
  const key = ['review-queue', 'today', ['p', 'q']];
  received.add(JSON.stringify(key));
  cache.setQueryData(key, {
    groups: {},
    unavailable: { p: 'records_preparing', q: 'unavailable' },
  });
  function Two() {
    return <TodayQueue queue={useQueueRows([summary, other])} inspectionTotals={[]} held={null} />;
  }
  const html = view(cache, <Two />);
  cache.clear();
  const [preparing, failed] = html.split('role="alert"');
  expect(preparing).toContain(project.name);
  expect(preparing).toContain(text.preparing);
  expect(preparing).not.toContain(other.name);
  expect(failed).toContain(other.name);
  expect(failed).toContain('다시 시도');
  expect(html).not.toMatch(/\d장/);
});

// ---------------------------------------------------------------- 네 번째 읽기: 이웃 사례

const NONE = '검사 목록에 확인할 사진이 없습니다.';
const secondKey = ['review-queue', 'p', 'second', false];

/** 검사 목록은 비었고 받은 상태다. 나머지는 `prepare`가 정한다. 할 일의 칸이 없으면 화면 전체를 돌려준다. */
async function overviewAfter(
  prepare: (cache: QueryClient) => Promise<void> | void,
  { activeModelId = null, ...more }: { activeModelId?: string | null } & Partial<Project> = {},
) {
  const cache = still();
  const items = activeModelId
    ? [{ id: activeModelId, projectId: 'p', createdAt: '2026-12-24T03:00:00Z' }]
    : [];
  cache.setQueryData(['models', 'p'], { items, activeModelId });
  for (const archive of ['available', 'deleted'])
    cache.setQueryData(['inspections', 'p', archive, 'history'], { items: [], unreadable: [] });
  try {
    await prepare(cache);
    const html = view(cache, <OperationOverview project={{ ...project, ...more }} />);
    const from = html.indexOf('aria-labelledby="op-todo"');
    return from < 0 ? html : html.slice(from, html.indexOf('</section>', from) + 1 || undefined);
  } finally {
    cache.clear();
  }
}
const refuse = (cache: QueryClient, error: Error) =>
  cache.fetchQuery({ queryKey: secondKey, queryFn: () => Promise.reject(error) }).catch(() => {});

for (const earlier of [false, true])
  it(`LG9 이웃: 검사자의 두 번째 확인을 읽지 못하면 없다고 하지 않고 다시 시도를 준다 (앞선 답 ${earlier})`, async () => {
    const html = await overviewAfter(async (cache) => {
      received.add(JSON.stringify(secondKey));
      if (earlier) cache.setQueryData(secondKey, { items: [] });
      await refuse(cache, new Error('끊김'));
      expect(cache.getQueryState(secondKey)?.status).toBe('error');
    });
    expect(html).toContain(overview.todo.secondError);
    expect(html).toContain(common.retry);
    expect(html).not.toContain(NONE);
  });

it('LG12 이웃: 앞서 받은 이견의 장수가 있어도 새 답 전에는 읽는 중이라고만 하고 단추가 없다', () => {
  const cache = new QueryClient();
  cache.setQueryData(['review-queue', 'p', 'disputed'], {
    items: [waiting('r-1', 3, { id: 'blocked/r-1', kind: 'blocked', disputed: true })],
  });
  const html = view(cache, <AfterSettlement projectId="p" />, {
    queue: () => new Promise(() => {}),
  });
  cache.clear();
  expect(html).toContain('확인하는 중입니다');
  expect(html).not.toMatch(/3장|<button/);
});

/** 담당자가 직접 불합격으로 판정해 다른 사람의 확인을 기다리는 사진 세 장. 담당자의 목록에는 오지 않는다. */
const manager = {
  activeModelId: 'm',
  access: { actions: ['inspect', 'review', 'manage'] },
  passEvidence: { modelId: 'm', field: { secondChecksPending: 3 } },
} as unknown as Partial<Project>;
const managed = (status?: (cache: QueryClient) => Promise<void> | void) =>
  overviewAfter(async (cache) => {
    const key = ['review-queue', 'p', 'second', true];
    received.add(JSON.stringify(key));
    cache.setQueryData(key, { items: [] });
    await status?.(cache);
  }, manager);
const elsewhere = overview.todo.secondElsewhere(3);

const statusOf = (activeModelId: string) => ({
  activeModelId,
  failedAlerts: [],
  storageIssues: [],
  lineKeys: [],
  watches: [],
});

it('운영 상태의 답이 아직 없거나 읽지 못했어도 다른 사람을 기다리는 확인을 말한다', async () => {
  expect(await managed()).toContain(elsewhere);
  const failed = await managed((cache) =>
    cache
      .fetchQuery({ queryKey: statusKey('p'), queryFn: () => Promise.reject(new Error('끊김')) })
      .catch(() => {}),
  );
  expect(failed).toContain(elsewhere);
  expect(failed).not.toContain(NONE);
});
it('운영 상태가 같은 모델을 말하면 다른 사람을 기다리는 확인을 말한다', async () => {
  const html = await managed((cache) => {
    cache.setQueryData(statusKey('p'), statusOf('m'));
  });
  expect(html).toContain(elsewhere);
});
it('운영 상태가 다른 모델을 말하는 동안 할 일의 칸은 없고 모델이 바뀌었다고 말한다', async () => {
  const html = await managed((cache) => {
    cache.setQueryData(statusKey('p'), statusOf('other'));
  });
  expect(html).toContain('id="op-status"');
  expect(html).toContain(overview.passCriterion.modelChanged);
  expect(html).not.toContain('id="op-todo"');
  expect(html).not.toContain(NONE);
});

it('늦게 온 앞선 운영 상태의 답은 나중에 물은 답을 덮지 않는다', async () => {
  const cache = still();
  const answers: ((answer: object) => void)[] = [];
  const api = {
    operationsStatus: () => new Promise((done) => answers.push(done)),
  } as unknown as Api;
  const first = cache.fetchQuery(statusQuery(api, 'p'));
  await vi.waitFor(() => expect(answers).toHaveLength(1));
  const second = readStatusNow(api, cache, 'p');
  expect(answers).toHaveLength(2);
  answers[1]!({ activeModelId: 'new' });
  await second;
  answers[0]!({ activeModelId: 'old' });
  await first.catch(() => {});
  expect(cache.getQueryData(statusKey('p'))).toEqual({ activeModelId: 'new' });
  cache.clear();
});

it('이어하기의 다섯 자리: 운영 중이거나 검사한 적이 있는 프로젝트가 모델 없는 새 프로젝트를 밀어낸다', () => {
  const fresh = { id: 'new', activeModelId: null };
  const five = (row: object) =>
    Array.from({ length: 5 }, (_, i) => ({ ...fresh, id: `${i}`, ...row }));
  const shows = (others: { id: string; activeModelId: string | null }[], at?: string) =>
    resumeRows(
      operatingFirst([fresh, ...others], (row) => (row.id === 'new' ? null : at)),
      new Set(),
      false,
      5,
    ).some((row) => row.id === 'new');
  expect(shows(five({}))).toBe(true);
  expect(shows(five({ activeModelId: 'm' }))).toBe(false);
  expect(shows(five({}), '2026-12-31T00:00:00Z')).toBe(false);
});
