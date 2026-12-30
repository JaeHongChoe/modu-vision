import type * as ReactModule from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { ApiProvider, keys, type Api, type InspectionRun, type Project } from './api';
import { createFakeApi } from './api/fake';
import type { DriftDay, DriftWatch } from './api/generated';
import { DriftScreen } from './screens/field/DriftScreen';
import { RunsTable } from './screens/inspection/RunsTable';
import { RunView } from './screens/inspection/RunView';
import { DriftWatchCard } from './screens/operation/DriftWatch';
import { OperationOverview } from './screens/operation/OperationOverview';

vi.mock('react', async (load) => {
  const react = await load<typeof ReactModule>();
  return {
    ...react,
    useSyncExternalStore: <T,>(
      _subscribe: (onStoreChange: () => void) => () => void,
      getSnapshot: () => T,
      getServerSnapshot?: () => T,
    ) => (getServerSnapshot ? getServerSnapshot() : getSnapshot()),
  };
});

function cache() {
  return new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retryOnMount: false, retry: false } },
  });
}

function render(client: QueryClient, api: Api, body: React.ReactNode, path = '/') {
  return renderToStaticMarkup(
    <MemoryRouter initialEntries={[path]}>
      <ApiProvider api={api}>
        <QueryClientProvider client={client}>{body}</QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
}

const watch = {
  folder: 'cam1',
  publication: 'settled',
  copyTo: null,
} as unknown as NonNullable<InspectionRun['watch']>;

const liveRun: InspectionRun = {
  id: 'run-1',
  modelId: 'm',
  mode: 'inspection',
  classes: ['OK', 'NG'],
  state: 'running',
  total: 4,
  processed: 1,
  counts: { OK: 1 },
  reviewCount: 0,
  createdAt: '2026-12-26T01:00:00+00:00',
  folder: null,
  uploadedCount: 4,
  policyRevision: 'p'.repeat(64),
  policy: null,
  watch,
};

const baseWatch: DriftWatch = {
  modelId: 'm-old',
  state: 'normal',
  level: 0,
  recovered: false,
  hold: null,
  history: [],
  photos: 200,
  window: 200,
  required: 100,
  windowFrom: null,
  windowTo: null,
  since: null,
  changedAt: null,
  settings: { holdAt: 'severe' },
  canManage: false,
  measures: [],
  chart: null,
  reference: null,
};

const emptyDay = (day: string): DriftDay => ({
  day,
  status: 'unknown',
  volume: 0,
  otherModels: 0,
  verdictMix: {},
  reviewRate: null,
  reviewed: 0,
  overrideRate: null,
  passToFailRate: null,
  passToFail: 0,
  failToPass: 0,
  scores: null,
  inputs: {},
  alerts: [],
});

describe('운영 화면이 모르는 상태와 두 화면의 같은 질문에 답하는 방법', () => {
  const api = Object.assign(createFakeApi(), { inspectionCsvUrl: () => '/results.csv' });
  const teamProject = {
    id: 'p1',
    name: '예',
    task: 'goodbad',
    classes: ['OK', 'NG'],
    normalLabel: 'OK',
    access: {
      role: 'team',
      actions: ['read', 'label', 'export', 'inspect', 'operate', 'review'],
      canDesignate: false,
    },
  } as unknown as Project;
  const qc = cache();
  qc.setQueryData(keys.inspection('p1', 'run-1'), liveRun);
  for (const word of ['REVIEW', 'NG', 'OK']) {
    for (const order of ['id', 'defect']) {
      qc.setQueryData([...keys.inspectionRows('p1', 'run-1', word), order, true], {
        pages: [{ items: [], nextCursor: null, total: 0 }],
        pageParams: [0],
      });
    }
  }
  qc.setQueryData(['operations-status', 'p1'], {
    watches: [{ id: 'run-1', inputStopped: true, expectedIntervalSeconds: 600 }],
  });

  const tableHtml = render(qc, api, <RunsTable projectId="p1" runs={[liveRun]} unreadable={[]} />);
  const runHtml = render(qc, api, <RunView project={teamProject} runId="run-1" />);
  expect(tableHtml).toContain('사진 없음');

  it('R651: 사진이 끊긴 실시간 검사를 팀 기본 역할의 검사 상세 화면은 검사하는 중이라고 하지 않는다', () => {
    expect(runHtml).toContain('사진 없음');
    expect(runHtml).toContain('예상 간격(600초) 안에 사진을 접수하지 못했습니다.');
    expect(runHtml).not.toContain('실시간으로 검사하는 중입니다');
  });

  it('R651: 새 사진이 오는지 읽지 못한 실시간 검사는 모른다고 하고, 들어올 때만 검사하는 중이라고 한다', async () => {
    const key = ['operations-status', 'p1'];
    const view = () => render(qc, api, <RunView project={teamProject} runId="run-1" />);
    qc.removeQueries({ queryKey: key });
    expect(view()).toContain('실시간 검사: 수신 확인 중');
    await qc
      .fetchQuery({ queryKey: key, queryFn: () => Promise.reject(new Error('끊김')) })
      .catch(() => undefined);
    const unread = view();
    expect(unread).toContain('실시간 검사: 수신 미확인');
    expect(unread).toContain('새 사진이 오는지 확인하지 못했습니다');
    expect(unread).not.toContain('실시간으로 검사하는 중입니다');
    qc.setQueryData(key, { watches: [{ id: 'run-1', inputStopped: false }] });
    expect(view()).toContain('실시간으로 검사하는 중입니다');
  });

  const emptyReport = {
    generatedAt: '2026-12-30T00:00:00Z',
    timeZone: 'Asia/Seoul',
    activeModelId: 'm',
    since: '2026-11-01',
    thresholds: { reviewRate: 0.2, passToFailRate: 0.02, inputRelativeChange: 0.25, revision: 0 },
    days: [emptyDay('2026-12-29'), emptyDay('2026-12-30')],
  };

  const changedClient = cache();
  changedClient.setQueryData(['driftWatch', 'p'], baseWatch);
  const waitingApi = {
    field: {
      watch: () => new Promise(() => {}),
      drift: () => new Promise(() => {}),
    },
    site: {},
  } as unknown as Api;
  const driftHtml = render(
    changedClient,
    waitingApi,
    <DriftWatchCard project={{ id: 'p', activeModelId: 'm-new' } as Project} />,
  );

  it('R654: 7일 집계가 아직 안 왔고 운영 모델이 바뀐 상태에서도 정상과 할 일이 없다고 말하지 않는다', () => {
    expect(driftHtml).not.toContain('할 일이 없습니다.');
    expect(driftHtml).toContain('운영 모델이 바뀌어 상태를 다시 확인하고 있습니다.');
  });

  it('R654: 운영 모델이 같아도 7일 집계를 읽기 전에는 정상이라고 하지 않고, 읽은 뒤에 말한다', () => {
    const client = cache();
    client.setQueryData(['driftWatch', 'p'], baseWatch);
    const card = () =>
      render(
        client,
        waitingApi,
        <DriftWatchCard project={{ id: 'p', activeModelId: 'm-old' } as Project} />,
      );
    expect(card()).not.toContain('할 일이 없습니다.');
    expect(card()).not.toContain('최근 사진 200장');
    client.setQueryData(['drift', 'p', 7], { ...emptyReport, activeModelId: 'm-old' });
    expect(card()).toContain('할 일이 없습니다.');
    expect(card()).toContain('최근 사진 200장');
  });

  it('R654: 변화 감지 화면도 이전 운영 모델의 정상을 새 운영 모델의 상태로 말하지 않는다', () => {
    const client = cache();
    client.setQueryData(['project', 'p'], { id: 'p', name: '점검', activeModelId: 'm-new' });
    client.setQueryData(['driftWatch', 'p'], baseWatch);
    client.setQueryData(['drift', 'p', 30], {
      ...emptyReport,
      activeModelId: 'm-new',
      days: [emptyDay('2026-12-29'), { ...emptyDay('2026-12-30'), volume: 5 }],
    });
    const html = render(client, waitingApi, <DriftScreen id="p" />);
    expect(html).toContain('운영 모델이 바뀌어 상태를 다시 확인하고 있습니다.');
    expect(html).not.toContain('최근 사진 200장');
  });
  it('R604: 자동 합격을 보류한 날이 있으면 뒤집은 0장 옆에서 보류한 후보의 불량을 세는 곳을 말한다', () => {
    const screen = (held: boolean) => {
      const client = cache();
      client.setQueryData(['project', 'p'], { id: 'p', name: '점검', activeModelId: 'm-old' });
      client.setQueryData(['driftWatch', 'p'], baseWatch);
      client.setQueryData(['drift', 'p', 30], {
        ...emptyReport,
        activeModelId: 'm-old',
        days: [
          {
            ...emptyDay('2026-12-30'),
            volume: 5,
            verdictMix: { OK: 2, REVIEW: 3 },
            reviewRate: 0.6,
            reviewJudged: !held,
            reviewed: 5,
          },
        ],
      });
      return render(client, waitingApi, <DriftScreen id="p" />);
    };
    const beside = '사진은 0장입니다. 보류한 합격 후보에서 찾은 불량은 운영 추이에서 셉니다.';
    expect(screen(true)).toContain(beside);
    expect(screen(false)).toContain('사진은 0장입니다.');
    expect(screen(false)).not.toContain(beside);
  });

  const heldWatch: DriftWatch = {
    ...baseWatch,
    modelId: 'm',
    state: 'held',
    level: 2,
  };
  const driftClient = cache();
  driftClient.setQueryData(['project', 'p'], { id: 'p', name: '점검', activeModelId: 'm' });
  driftClient.setQueryData(['driftWatch', 'p'], heldWatch);
  driftClient.setQueryData(['drift', 'p', 7], emptyReport);
  driftClient.setQueryData(['drift', 'p', 30], emptyReport);
  const driftApi = {
    field: {
      watch: () => Promise.resolve(heldWatch),
      drift: () => Promise.resolve(emptyReport),
    },
    site: {},
  } as unknown as Api;
  const cardHtml = render(
    driftClient,
    driftApi,
    <DriftWatchCard project={{ id: 'p', activeModelId: 'm' } as Project} />,
  );
  const screenHtml = render(driftClient, driftApi, <DriftScreen id="p" />);
  expect(cardHtml).toContain('자동 합격 보류');
  expect(screenHtml).toContain('최근 30일 동안 검사한 기록이 없습니다');

  it('R655: 최근 30일 검사가 없더라도 변화 감지 화면이 현황의 자동 합격 보류를 숨기지 않는다', () => {
    expect(screenHtml).toContain('자동 합격 보류');
  });

  const day = {
    start: '2026-12-23T15:00:00Z',
    end: '2026-12-24T15:00:00Z',
    now: '2026-12-24T03:00:00Z',
    day: '2026-12-24',
    timeZone: 'Asia/Seoul',
    legacy: false,
  };
  const sortClient = cache();
  sortClient.setQueryData(['operation-day', 'p1'], day);
  sortClient.setQueryData(keys.models('p1'), {
    items: [{ id: 'm1', projectId: 'p1', createdAt: day.now }],
    activeModelId: 'm1',
  });
  sortClient.setQueryData(['operations-status', 'p1'], {
    activeModelId: 'm1',
    passCriterion: { minimumDefects: 30, rule: 'held' },
    failedAlerts: [],
    backgroundFailures: [],
    storageIssues: [],
    lineKeys: [],
    watches: [],
  });
  sortClient.setQueryData(['decisions', 'p1', 'today', day.start, day.end, day.timeZone], {
    counts: {
      inspected: 0,
      pass: 0,
      fail: 0,
      sorted: 0,
      waiting: 0,
      confirmed: 0,
      trial: 0,
      lineLast: null,
      lastByRun: new Map(),
      unreadable: [],
      unreadableLines: [],
      unreadableFailed: [],
    },
    day: day.day,
    timeZone: day.timeZone,
    legacy: false,
    capped: false,
    excluded: false,
    read: 0,
  });
  const kindsProject = {
    id: 'p1',
    name: '분류',
    task: 'kinds',
    latestModelId: 'm1',
    activeModelId: 'm1',
  } as unknown as Project;
  const overviewHtml = render(
    sortClient,
    { site: {}, capabilities: {} } as unknown as Api,
    <OperationOverview project={kindsProject} />,
    '/p/p1/operate',
  );
  expect(overviewHtml).toContain('종류 분류에는 자동 합격 기준을 적용하지 않습니다.');

  it('R658: 양품 이름표 없는 종류 분류 현황이 상태 카드에서는 합격 후보 확인을 말하지 않는다', () => {
    expect(overviewHtml).not.toContain('합격 후보는 사람이 확인합니다.');
  });
});
