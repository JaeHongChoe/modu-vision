import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import type * as ReactModule from 'react';
import type { ModelListItem } from './api/training';
import { listedFigures } from './domain/training';
import { trendPoints } from './domain/trends';
import { ComparisonView } from './screens/train/ComparisonView';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { beforeAll, describe, expect, it, vi } from 'vitest';
import { emptyDraft, loadDraft, saveDraft } from './domain/reading';
import { toServer, useDraft, type DraftSync } from './screens/reading/useDraft';
import { ApiError, ApiProvider, type Api, type InspectionRun, type Project } from './api';
import { Http } from './api/http/client';
import { createHttpSetup } from './api/http/setupHttp';
import { PendingNotice } from './screens/operation/PartialTrends';
import { DecisionRecords } from './screens/admin/DecisionsPanel';
import { CopyReportCard } from './screens/admin/CopyReportCard';
import { RunsTable } from './screens/inspection/RunsTable';
import { DriftWatchCard } from './screens/operation/DriftWatch';
import type { DriftWatch, ModelUse } from './api/generated';
import { routingForecastKey } from './api/routingForecast';
import { resultBasis } from './domain/resultBasis';
import { ApplyBar } from './screens/result/ApplyBar';
import { DecisionStrip } from './screens/result/DecisionStrip';

// 준비와 응답 확인은 fails 밖에 둔다. 화면을 만들지 못하면 시험 파일 자체가 실패한다.
const unknown: ModelUse = {
  code: 'too_few',
  name: '평가 미측정',
  sentence: '판단할 수 없습니다. 현재 기준의 평가 수를 확인할 수 없습니다.',
  action: '평가 기록을 확인하십시오.',
  step: 'records',
  good: null,
  goodPassed: null,
  defects: null,
  missed: null,
  review: null,
  noGoodPass: false,
  rangeOnly: true,
  bound: null,
  wrongClasses: [],
  noPassLine: false,
  cells: null,
  missUpper95: null,
  short: [],
  shortLabel: null,
};
const clean: ModelUse = {
  ...unknown,
  code: 'usable',
  name: '평가 통과',
  step: 'inspect',
  sentence: '현재 기준으로 평가에서 놓친 불량이 없습니다.',
  action: '검사에서 합격 후보를 확인하십시오.',
  rangeOnly: false,
  good: 5,
  goodPassed: 5,
  defects: 10,
  missed: 0,
  review: 0,
  cells: {
    goodPassed: 5,
    goodReview: 0,
    goodRejected: 0,
    defectPassed: 0,
    defectReview: 0,
    defectRejected: 10,
  },
};

function card(use: ModelUse, task = 'goodbad', total = 15) {
  const project = {
    id: 'p',
    task,
    latestModelId: 'm',
    activeModelId: null,
    normalLabel: '양품',
    access: { actions: ['read', 'operate'], canDesignate: false },
  } as unknown as Project;
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(['project', 'p'], project);
  client.setQueryData(['models', 'p'], { items: [{ id: 'm', metrics: {} }], activeModelId: null });
  client.setQueryData(routingForecastKey('p', 'm'), { modelId: 'm', held: true, modelUse: use });
  return renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={{ capabilities: { inspection: true } } as unknown as Api}>
        <QueryClientProvider client={client}>
          <DecisionStrip
            project={project}
            verdict="held"
            missed={null}
            basis={resultBasis({ split: 'test', total })}
            actions={<ApplyBar projectId="p" />}
          />
        </QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
}

describe('모델 결과', () => {
  // model_use.from_evaluation은 시험에서 놓침이 없어도 검증에서 놓친 수를 따로 돌려준다.
  const validation = card(
    {
      ...clean,
      code: 'misses',
      name: '불량 놓침',
      missed: 1,
      step: 'misses',
      sentence: '검증 사진에서 확인한 결과입니다. 불량 1장을 놓쳤습니다.',
      action: '놓친 불량 사진을 확인하십시오.',
      cells: { ...clean.cells!, defectPassed: 1, defectRejected: 9 },
    },
    'anomaly',
    24,
  );
  expect(validation).toContain('검증 사진에서 확인한 결과');
  expect(validation).toContain('불량 10장');
  it('검증 15장을 센 표에 시험 24장을 붙이지 않는다', () => {
    expect(validation.match(/<caption.*?<\/caption>/s)?.[0]).not.toContain('시험 사진 24장');
  });

  const grouped = card({
    ...clean,
    missUpper95: 45.1,
    bound:
      '불량 10장 중 합격으로 본 사진은 없습니다. 독립 불량 5건으로 계산하면 놓치는 비율은 최대 45.1%일 수 있습니다(95% 신뢰).',
  });
  expect(grouped).toContain('45.1%');
  it('불량 사진 10장을 5건으로 묶어 계산한 상한 옆에 5건이 보인다', () => {
    expect(grouped).toContain('5건');
  });

  const missing = card(unknown);
  expect(missing).toContain(unknown.action);
  const changed = card({
    ...unknown,
    sentence: '저장된 평가는 현재 모델과 다른 파일로 진행했습니다.',
    action: '다시 평가하십시오.',
    step: 'evaluate',
  });
  expect(changed).toContain('다시 평가하십시오.');
  const primary = (html: string) =>
    html.match(/class="[^"]*btn[^"]*primary[^"]*"[^>]*>([^<]*)/)?.[1];
  expect(primary(card(clean))).toBe('폴더 검사 시작');
  it('평가 기록 확인이나 재평가를 권할 때 폴더 검사를 첫 행동으로 내세우지 않는다', () => {
    expect([primary(missing), primary(changed)]).not.toContain('폴더 검사 시작');
  });

  const needs = card({
    ...clean,
    noPassLine: true,
    step: 'photos',
    shortLabel: '긁힘',
    sentence: '평가에서 불량을 양품으로 본 사진이 없습니다.',
    action: '‘긁힘’ 사진이 2장입니다. 사진을 추가한 뒤 다시 학습하십시오.',
  });
  expect(needs).toContain('긁힘');
  it('합격 기준 없는 평가 통과 모델도 서버가 사진 추가를 권하면 그 단추가 먼저 나온다', () => {
    expect(primary(needs)).toContain('사진 추가');
  });
});

// 서버 렌더링에서는 실행되지 않는 초안 훅의 효과만 모아 직접 열고 닫는다.
// 실제 저장 형식과 저장소 키, 충돌 처리, 상태 전이는 제품 코드를 쓴다.
const probe = vi.hoisted(() => ({
  running: false,
  effects: [] as (() => void | (() => void))[],
  values: [] as unknown[],
}));
vi.mock('react', async (load) => {
  const react = await load<typeof ReactModule>();
  return {
    ...react,
    useEffect(effect: () => void, deps?: unknown[]) {
      if (probe.running) probe.effects.push(effect);
      else react.useEffect(effect, deps);
    },
    useState(initial: unknown) {
      if (!probe.running) return react.useState(initial);
      const i = probe.values.length;
      probe.values.push(typeof initial === 'function' ? initial() : initial);
      return [
        probe.values[i],
        (v: unknown) => {
          probe.values[i] = typeof v === 'function' ? v(probe.values[i]) : v;
        },
      ];
    },
  };
});

async function localEdit(full: boolean) {
  const contents = new Map<string, string>();
  let refused = false;
  const storage = {
    getItem: (key: string) => contents.get(key) ?? null,
    setItem(key: string, value: string) {
      if (refused) throw new Error('QuotaExceededError');
      contents.set(key, value);
    },
  };
  const original = {
    ...emptyDraft(),
    referencePhotoId: 'photo',
    automatic: true,
    regions: [{ id: 'first', rule: {}, box: null }],
  };
  saveDraft('p', original, storage);
  const getRegionDraft = vi
    .fn()
    .mockRejectedValueOnce(new Error('503'))
    .mockResolvedValue({ draft: toServer(original), revision: 'r1' });
  const api = { site: { getRegionDraft } } as unknown as Api;
  let update!: ReturnType<typeof useDraft>[1];
  function Capture() {
    probe.running = true;
    try {
      [, update] = useDraft('p');
    } finally {
      probe.running = false;
    }
    return null;
  }
  async function open() {
    probe.effects.length = probe.values.length = 0;
    renderToStaticMarkup(
      <ApiProvider api={api}>
        <Capture />
      </ApiProvider>,
    );
    const close = probe.effects.map((effect) => effect());
    await new Promise((resolve) => setTimeout(resolve, 0));
    return () => close.forEach((cleanup) => cleanup?.());
  }
  vi.stubGlobal('localStorage', storage);
  vi.stubGlobal('window', {
    addEventListener() {},
    removeEventListener() {},
    clearTimeout,
    setTimeout,
  });
  try {
    const leave = await open();
    refused = full;
    update({ regions: [...original.regions, { id: 'second', rule: {}, box: null }] });
    const sync = probe.values.find((v) => (v as DraftSync)?.state) as DraftSync;
    expect(sync).toBeDefined();
    leave();
    const before = loadDraft('p', storage).regions.length;
    refused = false;
    const leaveAgain = await open();
    leaveAgain();
    expect(getRegionDraft).toHaveBeenCalledTimes(2);
    return { sync, before, after: [...contents.values()].join(' ') };
  } finally {
    vi.unstubAllGlobals();
  }
}

describe('사진 · 문자 읽기', () => {
  let saved: Awaited<ReturnType<typeof localEdit>>;
  let full: typeof saved;
  beforeAll(async () => {
    saved = await localEdit(false);
    full = await localEdit(true);
    expect(saved.before).toBe(2);
    expect(full.before).toBe(1);
  });
  it.fails('서버 조회가 실패해 브라우저에 저장한 둘째 영역이 다시 열어도 남는다', () => {
    expect(saved.after).toContain('second');
  });
  it.fails('브라우저도 쓰기를 거부하면 저장됐다는 시각을 붙이지 않는다', () => {
    expect(full.sync.state === 'local' && !!full.sync.at).toBe(false);
  });
});

function cache() {
  return new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retryOnMount: false, retry: false } },
  });
}

function page(client: QueryClient, body: React.ReactNode) {
  const api = { field: {}, site: {} } as unknown as Api;
  return renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={api}>
        <QueryClientProvider client={client}>{body}</QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
}

describe('관리 · 검사 사본', () => {
  const requests: string[] = [];
  beforeAll(async () => {
    // 서로 다른 두 등록이 차례로 같은 이름을 쓴다. 지우기는 실행하지 않고 전송 내용을 비교한다.
    for (const output of ['첫째', '둘째']) {
      const item = {
        folderId: '등록 ' + output,
        name: '출력',
        output,
        checkedAt: 100,
        days: 1,
        question: { count: 20, total: 22, serverTime: 100, newestAt: 90, until: 80 },
      };
      const api = createHttpSetup(
        new Http({
          fetch: async (url, init) => {
            if (init?.method === 'POST') requests.push(String(url) + String(init.body));
            return new Response(JSON.stringify({ items: [item] }));
          },
        }),
      );
      const reports = await api.getCopyReports();
      const client = cache();
      client.setQueryData(['copyReports'], reports);
      const html = page(client, <CopyReportCard team={false} />);
      expect(html).toContain(output);
      expect(html).toContain('사본 지우기');
      const seen = reports.items[0]!;
      await api.confirmCopyRemoval('', {
        folderId: seen.folderId,
        name: seen.name,
        count: seen.question!.count,
        until: seen.question!.until,
      });
    }
    expect(requests).toHaveLength(2);
  });
  it('이름과 장수가 같아도 다른 출력 폴더의 사본 삭제 승인은 구별된다', () => {
    expect(requests[0]).not.toBe(requests[1]);
  });

  const client = cache();
  client.setQueryData(['copyReports'], {
    items: [
      {
        folderId: '등록 첫째',
        name: '출력',
        output: '첫째',
        checkedAt: null,
        days: 0,
        removed: 0,
        removedTotal: 0,
        left: {},
      },
    ],
  });
  const unchecked = page(client, <CopyReportCard team={false} />);
  expect(unchecked).toContain('아직 점검하지 않음');
  it('처음 점검하기 전에는 남긴 사본이 없다고 단정하지 않는다', () => {
    expect(unchecked).not.toMatch(/남긴 사본<\/th>\s*<td>없음/);
  });
});

async function unavailable(client: QueryClient, queryKey: unknown[]) {
  await client.prefetchQuery({
    queryKey,
    queryFn: async () => {
      throw new ApiError('http-503', '일시적으로 조회할 수 없습니다.');
    },
  });
  expect(client.getQueryState(queryKey)?.status).toBe('error');
}

describe('검사와 운영', () => {
  const run = {
    id: 'r',
    mode: 'inspection',
    state: 'running',
    watch: { folder: '입력' },
    total: 1,
    processed: 1,
    counts: { NG: 1 },
    reviewCount: 0,
  } as unknown as InspectionRun;
  const table = <RunsTable projectId="p" runs={[run]} unreadable={[]} />;
  let failed: string;
  let daily: string;
  let missingCount: string;
  let uploads: string;
  beforeAll(async () => {
    const client = cache();
    const key = ['operations-status', 'p'];
    await unavailable(client, key);
    failed = page(client, table);
    client.setQueryData(key, { watches: [{ id: 'r', inputStopped: true }] });
    expect(page(client, table)).toContain('사진 없음');
    client.setQueryData(key, { watches: [{ id: 'r', inputStopped: false }] });
    expect(page(client, table)).toContain('받는 중');

    const watch: DriftWatch = {
      modelId: 'm',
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
    client.setQueryData(['driftWatch', 'p'], watch);
    await unavailable(client, ['drift', 'p', 7]);
    daily = page(client, <DriftWatchCard project={{ id: 'p' } as Project} />);
    expect(daily).toContain('최근 사진 200장');
    const byInput = { ...watch, input: 'folder:one', inputName: '입력' };
    const body = <DriftWatchCard project={{ id: 'p' } as Project} />;
    client.setQueryData(['driftWatch', 'p'], { ...byInput, unscored: 3 });
    expect(page(client, body)).toContain('판정하지 못한 사진 3장');
    client.setQueryData(['driftWatch', 'p'], byInput);
    missingCount = page(client, body);
    client.setQueryData(['driftWatch', 'p'], { ...byInput, input: 'run', unscored: 0 });
    uploads = page(client, body);
  });
  it('실시간 입력이 끊겼는지 조회하지 못하면 받는 중이라고 하지 않는다', () => {
    expect(failed).not.toContain('받는 중');
    expect(failed).toContain('수신 미확인');
  });
  it('최근 사진 비교가 정상이더라도 7일 변화 감지 조회 실패는 따로 알린다', () => {
    expect(daily).toMatch(/조회할 수 없|확인하지 못|읽지 못|불러오지 못|다시 시도|확인할 수 없/);
  });

  it('입력이 올린 사진 하나이고 빠진 사진이 없으면 그 말을 덧붙이지 않는다', () => {
    expect(uploads).toContain('최근 사진 200장');
    expect(uploads).not.toContain('비교한 결과입니다');
    expect(uploads).not.toContain('판정하지 못한 사진');
  });

  it('입력별로 판정하지 못한 장수를 받지 않았으면 0장으로 쓰지 않는다', () => {
    expect(missingCount).not.toContain('판정하지 못한 사진 0장');
  });
  const day = {
    day: '2026-12-01',
    total: 30,
    passed: 19,
    failed: 1,
    pending: 10,
    routed: 10,
    yieldRate: null,
    reviewRate: 1 / 3,
  };
  const points = trendPoints([day], 'day');
  expect(points).toHaveLength(1);
  it('대기 중 합격 후보 수를 모르면 서버가 비워 둔 일 수율을 95%로 그리지 않는다', () => {
    expect(points[0]!.yieldRate).toBeNull();
  });
});

describe('모델 목록과 비교', () => {
  const row = { metrics: { test: { total: 100, missed: 1, falseRejects: 1 } } };
  const detailed = listedFigures({
    ...row,
    modelUse: { defects: 5, good: 95, missed: 1 },
  } as ModelListItem);
  const older = listedFigures(row as ModelListItem);
  expect(detailed?.missedOf).toBe(5);
  expect(older?.missed).toBe(1);
  it('불량 수가 없는 행에서 놓친 불량의 분모를 전체 장수로 바꾸지 않는다', () => {
    expect(older!.missedOf).not.toBe(100);
  });

  const base = { falseRejects: 1, review: 2, wrong: null, msPerPhoto: null, sizeBytes: 1 };
  const models = [
    { ...base, modelId: 'a', missed: null },
    { ...base, modelId: 'b', missed: 1 },
  ];
  const html = page(
    cache(),
    <ComparisonView
      project={{ id: 'p', task: 'location' } as Project}
      comparison={{
        models,
        photoIdsHash: 'same',
        total: 15,
        split: 'test',
        splitDigest: 'same',
        usedForSelection: false,
        usedForPassPolicy: false,
      }}
      activeModelId={null}
      items={[]}
      catalogue={undefined}
      onDesignate={() => {}}
      onReady={() => {}}
      onClose={() => {}}
    />,
  );
  expect(html).toContain('놓친 불량');
  it('놓침이 미측정인 모델을 0장으로 가장 적다고 추천하지 않는다', () => {
    expect(html).not.toContain('0장으로 가장 적습니다');
  });
});

describe('관리 설명서', () => {
  const manual = readFileSync(
    resolve(import.meta.dirname, '../../docs/manual/administrator.md'),
    'utf8',
  );
  const section = manual.split('## 4. 라인 키와 장비 연결')[1]?.split('## 5.')[0];
  expect(section).toContain('이번 버전은 라인 연동을 제공하지 않습니다');
  it('라인 연동이 닫힌 버전의 설명서에서 없는 키 발급 단추를 누르라고 하지 않는다', () => {
    expect(section).not.toMatch(/키 발급.을 누릅니다/);
  });
});

describe('대기 중인 합격 후보와 결정 이력', () => {
  // review_counts.rates: 합격 72장, 불합격 8장, 확인 대기 20장 중 합격 후보 2장.
  const totals = {
    total: 100,
    passed: 72,
    failed: 8,
    pending: 20,
    candidates: 2,
    routed: 22,
    yieldRate: 72 / 82,
    yieldHigh: 74 / 82,
    reviewRate: 0.22,
  };
  const note = renderToStaticMarkup(
    <PendingNotice
      data={{
        totals,
        timeZone: 'UTC',
        start: '2026-12-01',
        end: '2026-12-01',
        activeModelId: 'm',
        days: [],
        pareto: [],
        failedPhotos: 8,
        hold: null,
      }}
    />,
  );
  expect(note).toContain('20.0%');
  it('합격 후보 2장을 넣어 수율 범위를 낼 때 확정된 사진만 셌다고 하지 않는다', () => {
    expect(note).not.toContain('확정된 사진만으로 계산');
    expect(note).toContain('확정된 사진 80장과 확인을 기다리는 합격 후보 2장으로 계산한 범위');
  });

  const client = cache();
  const timeZone = 'UTC';
  client.setQueryData(['operation-day', 'p'], { day: '2026-12-01', timeZone, legacy: false });
  const items = ['a', 'b'].map((decisionId, i) => ({
    decisionId,
    time: '2026-12-01T10:0' + i + ':00Z',
    name: '표면.png',
    source: 'run',
    verdict: 'NG',
    reasons: [],
    overrideHistory: [{ decision: 'NG' }],
  }));
  client.setQueryData(['decisions', 'p', { timeZone, newestFirst: true, limit: 50 }], {
    items,
    nextCursor: null,
  });
  const records = page(client, <DecisionRecords projectId="p" />);
  const labels = [...records.matchAll(/aria-label="([^"]*표면\.png[^"]*)"/g)].map((m) => m[1]);
  expect(labels).toHaveLength(2);
  it('같은 파일을 두 번 검사해 같은 판정을 확정해도 이력 단추의 읽는 이름이 다르다', () => {
    expect(labels[0]).not.toEqual(labels[1]);
  });
});
