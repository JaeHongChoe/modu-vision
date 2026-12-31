import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { onlineManager, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { ApiProvider, type Api, type Project } from '.';
import { useApplyCalibration } from './calibration';
import { beginRequest, extendRead, saysNothing, storeRead, storeWrite } from './cacheWrite';
import {
  useCancelInspection,
  useDecideInspection,
  useInspections,
  usePassTargets,
  useReevaluate,
  useRenameProject,
  useResolveWrongPhoto,
  useReviewThreshold,
  useSaveAnnotation,
  useSaveMask,
  useSaveFieldSettings,
  useSetActiveModel,
  useSetNormalLabel,
} from './hooks';
import { useDeleteModel, useArchiveActions, useSetRetention } from './lifecycleHooks';
import { useControlWatch } from './lineHooks';
import { queryDefaults } from './queryDefaults';
import { useSetInspectionRegion } from './regionHooks';
import { askRoutingForecast } from './routingForecast';
import type { RoutingForecast } from './generated';

// 정적으로 그리면 화면이 열린 뒤의 조회가 없다. 연 뒤에 목록을 받은 화면을 흉내 낼 때만 켠다.
const screen = vi.hoisted(() => ({ read: false }));
vi.mock('@tanstack/react-query', async (original) => {
  const lib = await original<{ useQuery: (options: object) => object }>();
  return {
    ...lib,
    useQuery: (options: object) => {
      const result = lib.useQuery(options);
      return screen.read ? { ...result, isFetchedAfterMount: true } : result;
    },
  };
});

const SRC = resolve(import.meta.dirname, '..');
const sources = (dir = ''): string[] =>
  readdirSync(join(SRC, dir), { withFileTypes: true }).flatMap((entry) => {
    const path = dir ? `${dir}/${entry.name}` : entry.name;
    if (entry.isDirectory()) return sources(path);
    return /\.tsx?$/.test(path) && !/\.(test|test-d)\.tsx?$/.test(path) ? [path] : [];
  });

/**
 * 한 길 밖에서 직접 넣어도 되는 곳의 하나뿐인 목록. 넣는 줄과 까닭을 함께 적는다. 이 창에만 있는 초안과 진행 표시만 여기에
 * 둔다: 서버에서 받아 남기는 답은 목록에 올리지 않고 cacheWrite로 넣는다.
 */
const LOCAL: Record<string, string[]> = {
  // 이 창에만 있는 초안과 진행 표시: 서버의 상태가 아니다
  'screens/access/DefectBook.tsx': ['setQueryData(draftKey'],
  'api/readingHooks.ts': [
    'setQueryData(mutationKey',
    'setQueryData<Edit | null>(mutationKey',
    'setQueryData<Edit | null>(mutationKey',
  ],
  'api/hooks.ts': [
    // 프로젝트 목록을 읽는 동안의 진행: 다 읽으면 버리는 앞부분이고, 읽는 요청이 스스로 알린다
    'setQueryData(previewKey',
    // 결과를 확인하지 못한 사진 작업의 안내: 이 창에만 있다
    'setQueryData<UnreadOutcome>(outcomeKey(projectId)',
    'setQueryData(queryKey, (now?: UnreadOutcome | null)',
    'setQueryData(keys.resultsChecking(projectId)',
    // 다시 평가하는 단계와 그 실패: 이 창이 누른 일의 진행이다
    'setQueryData(stateKey',
  ],
};

/** 한 길을 비켜 가는 말: 저장소에 바로 넣기, 조회의 상태를 바로 고치기, 차례를 적지 않는 조회와 저장의 훅 */
const PAST: [RegExp, string][] = [
  [
    /\bimport (?:type )?\{[^}]*\b(?:useQuery|useQueries|useInfiniteQuery|useMutation|useSuspense\w+|usePrefetch\w+)\b[^}]*\} from '@tanstack\/react-query'/,
    '도구의 훅',
  ],
  [
    /\bimport (?!type )\* as \w+ from '@tanstack\/|require\('@tanstack\/|import\('@tanstack\//,
    '도구 전체',
  ],
  [
    /(?<!dataTransfer)\.setData\(|\b(?:query|cache|state)\w*\.setState\(|\bhydrate\(/,
    '조회의 상태',
  ],
];
/** 도구의 훅에 처음 값으로 넣는 것도 넣는 일이다. 이 창에만 있는 값의 처음 상태만 둔다. */
const INITIAL: Record<string, string> = {
  'api/hooks.ts': 'initialData: false',
  'api/readingHooks.ts': 'initialData: null',
  'screens/operation/useReviewUpdates.ts': 'initialData: null',
};

/** 저장의 답을 넣는 자리의 수. 늘거나 줄면 보고서의 목록도 고친다. */
const WRITES: Record<string, number> = {
  'api/accelerationHooks.ts': 1,
  'api/alertMailHooks.ts': 1,
  'api/calibration.ts': 1,
  'api/enhancementHooks.ts': 2,
  'api/evaluationSheets.ts': 1,
  'api/gpuHooks.ts': 1,
  'api/hooks.ts': 28,
  'api/lifecycleHooks.ts': 2,
  'api/lineHooks.ts': 3,
  'api/lineOriginalsHooks.ts': 1,
  'api/prelabelHooks.ts': 4,
  'api/readingHooks.ts': 1,
  'api/regionHooks.ts': 1,
  'api/setupHooks.ts': 5,
  'api/smallestDefect.ts': 1,
  'api/trainingInsightHooks.ts': 1,
  'assistant/sync.ts': 1,
  'screens/access/DefectBook.tsx': 2,
  'screens/access/ProjectSettings.tsx': 2,
  'screens/access/SecondInspectionCheck.tsx': 1,
  'screens/access/SecondLabel.tsx': 1,
  'screens/data/AssistEditor.tsx': 1,
  'screens/data/DetectionEditor.tsx': 2,
  'screens/data/LabelDrafts.tsx': 1,
  'screens/data/SegmentationEditor.tsx': 2,
  'screens/operation/DriftWatch.tsx': 3,
};

describe('저장의 답은 한 길로만 조회 저장소에 들어간다 (V25, V31)', () => {
  it('다른 길로 값을 넣거나 react-query의 조회와 저장 훅을 바로 쓰는 파일이 없다', () => {
    const writes: Record<string, number> = {};
    const wrong: string[] = [];
    for (const path of sources()) {
      if (path === 'api/cacheWrite.ts') continue;
      const text = readFileSync(join(SRC, path), 'utf8');
      const direct = [...text.matchAll(/\.(setQuer(?:y|ies)Data\b[^\n]*(?:\n[^\n]*)?)/g)].map((m) =>
        m[1]!.replace(/\s+/g, ' ').replace(/\( /g, '('),
      );
      const listed = LOCAL[path] ?? [];
      if (direct.length !== listed.length || direct.some((d, i) => !d.startsWith(listed[i]!)))
        wrong.push(`${path}: ${direct.join(' / ')}`);
      for (const [past, what] of PAST) if (past.test(text)) wrong.push(`${path}: ${what}`);
      const initial = text.match(/\binitialData: \S+?(?=,)/g)?.join(' ');
      if (initial !== INITIAL[path]) wrong.push(`${path}: ${initial}`);
      const count = text.match(/\bstoreWrite(?:<[^(]*>)?\(/g)?.length ?? 0;
      if (count) writes[path] = count;
    }
    expect(wrong).toEqual([]);
    expect(writes).toEqual(WRITES);
  });
});

const NEW = 'new';
const project = (name: string, settingsRevision = name) =>
  ({ id: 'p', name, settingsRevision, models: [] }) as unknown as Project;
type Run = (input: never) => Promise<unknown>;
interface Kind {
  name: string;
  key: readonly unknown[];
  old: unknown;
  api: object;
  use: () => { mutateAsync: Run };
  input: unknown;
  /** 일부만 고치므로 앞의 값이 있어야 한다 */
  partial?: boolean;
}
const tell = { saved: () => {}, failed: () => {} };
const box = (id: string) => ({ revision: id === NEW ? 2 : 1, reviewed: false, boxes: [{ id }] });
const row = (decision: string | null) => ({
  id: 1,
  decision,
  decisionRevision: decision ? 2 : 1,
});

const kinds: Kind[] = [
  {
    name: '이름표 수정',
    key: ['results', 'p'],
    old: { wrong: ['old'] },
    api: { resolveWrongPhoto: async () => ({ wrong: [NEW] }) },
    use: () => useResolveWrongPhoto('p') as never,
    input: { wrongId: 'w', action: 'relabel' },
  },
  {
    name: '판정 확정',
    key: ['inspectionRows', 'p', 'r', 'claimed', 1],
    old: { items: [row(null)] },
    api: { decideInspection: async () => row(NEW) },
    use: () => useDecideInspection('p', 'r') as never,
    input: { rowId: 1, decision: '합격', guard: {} },
    partial: true,
  },
  {
    name: '목표와 표본 설정',
    key: ['project', 'p'],
    old: project('old'),
    api: { setPassTargets: async () => project(NEW) },
    use: () => usePassTargets('p', null) as never,
    input: {},
  },
  {
    name: '현장 근거 설정',
    key: ['fieldSettings', 'p'],
    old: { fieldAuditPercent: 5 },
    api: { setFieldSettings: async () => ({ fieldAuditPercent: NEW }) },
    use: () => useSaveFieldSettings('p') as never,
    input: {},
  },
  {
    name: '양품 이름표',
    key: ['project', 'p'],
    old: project('old'),
    api: { setNormalLabel: async () => project(NEW) },
    use: () => useSetNormalLabel('p') as never,
    input: { label: null, revision: null },
  },
  {
    name: '프로젝트 이름',
    key: ['project', 'p'],
    old: project('old'),
    api: { renameProject: async () => project(NEW) },
    use: () => useRenameProject() as never,
    input: { id: 'p', name: NEW, expectedName: 'old' },
  },
  {
    name: '검사 영역',
    key: ['inspectionRegion', 'p'],
    old: { revision: 'old' },
    api: { site: { setInspectionRegion: async () => ({ revision: NEW }) } },
    use: () => useSetInspectionRegion('p') as never,
    input: {},
  },
  {
    name: '판정 기준 보정',
    key: ['calibration', 'p', 'm'],
    old: { modelId: 'm', state: 'old' },
    api: { calibration: { applyCalibration: async () => ({ modelId: 'm', state: NEW }) } },
    use: () => useApplyCalibration('p', 'm') as never,
    input: {},
  },
  {
    name: '다시 평가',
    key: ['reevaluations', 'p', 'm'],
    old: [],
    api: { evaluations: { run: async () => ({ id: NEW }) } },
    use: () => useReevaluate('p', 'm') as never,
    input: undefined,
  },
  {
    name: '보관 기간',
    key: ['retention', 'p'],
    old: { days: 1 },
    api: { site: { setRetention: async () => ({ days: NEW }) } },
    use: () => useSetRetention('p') as never,
    input: { retention: {}, previous: null },
  },
  {
    name: '박스 저장',
    key: ['dataset', 'p'],
    old: { kind: 'detection', photos: [], annotations: { a: box('old') } },
    api: { saveAnnotation: async () => ({ annotation: box(NEW), readiness: {} }) },
    use: () => useSaveAnnotation('p') as never,
    input: { photo: { id: 'a' }, annotation: {} },
    partial: true,
  },
];

function mount(client: QueryClient, api: object, use: Kind['use']) {
  let held!: { mutateAsync: Run };
  function Reader() {
    held = use();
    return null;
  }
  renderToStaticMarkup(
    <ApiProvider api={{ capabilities: {}, site: {}, ...api } as unknown as Api}>
      <QueryClientProvider client={client}>
        <Reader />
      </QueryClientProvider>
    </ApiProvider>,
  );
  return held.mutateAsync;
}
const hold = <T,>() => {
  let release!: (value: T) => void;
  const answer = new Promise<T>((done) => (release = done));
  return { answer, release };
};
const settle = () => new Promise((done) => setTimeout(done, 5));

describe('저장보다 먼저 시작한 조회가 늦게 와도 저장한 상태가 남는다', () => {
  for (const kind of kinds)
    for (const known of kind.partial ? [true] : [true, false])
      it(`${kind.name} · ${known ? '앞의 값이 있을 때' : '첫 조회일 때'}`, async () => {
        const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
        const run = mount(client, kind.api, kind.use);
        if (known) client.setQueryData(kind.key, kind.old);
        const { answer, release } = hold<unknown>();
        void client
          .fetchQuery({ queryKey: kind.key, queryFn: () => answer, staleTime: 0 })
          .catch(() => {});
        const saving = run(kind.input as never);
        // 박스 저장은 보내기 전에 앞의 조회를 끝낸다. 저장을 보낸 뒤에 시작한 조회를 만든다.
        await Promise.resolve();
        void client
          .fetchQuery({ queryKey: kind.key, queryFn: () => answer, staleTime: 0 })
          .catch(() => {});
        await saving;
        expect(JSON.stringify(client.getQueryData(kind.key))).toContain(NEW);
        release(kind.old);
        await settle();
        expect(JSON.stringify(client.getQueryData(kind.key))).toContain(NEW);
        // 끝낸 조회는 다시 읽어야 한다고 남는다.
        expect(client.getQueryState(kind.key)?.isInvalidated).toBe(true);
      });

  const silent = [
    {
      name: '모델 지정',
      api: { setActiveModel: async () => undefined },
      use: () => useSetActiveModel('p') as never,
      input: { modelId: 'm' },
      keys: [
        ['designations', 'p'],
        ['models', 'p'],
        ['project', 'p'],
        ['results', 'p'],
      ],
    },
    {
      name: '모델 삭제',
      api: { site: { deleteModel: async () => undefined } },
      use: () => useDeleteModel('p') as never,
      input: 'm',
      keys: [
        ['designations', 'p'],
        ['models', 'p'],
        ['project', 'p'],
        ['results', 'p'],
      ],
    },
    {
      name: '판정 기준',
      api: { setAnomalyThreshold: async () => '' },
      use: () => useReviewThreshold('p', undefined, tell) as never,
      input: 0.5,
      keys: [
        ['models', 'p'],
        ['project', 'p'],
        ['results', 'p'],
      ],
    },
  ];
  for (const { name, api, use, input, keys } of silent)
    it(`${name}: 답을 넣지 않는 저장도 앞서 시작한 첫 조회를 지금의 답으로 쓰지 않는다`, async () => {
      const client = new QueryClient();
      const run = mount(client, api, use);
      const { answer, release } = hold<unknown>();
      for (const queryKey of keys)
        void client.fetchQuery({ queryKey, queryFn: () => answer, retry: false }).catch(() => {});
      await run(input as never);
      release('old');
      await settle();
      for (const queryKey of keys) expect(client.getQueryData(queryKey)).toBeUndefined();
    });
});

it('먼저 보낸 저장의 답이 나중 저장의 답보다 늦게 오면 덮지 않고 다시 읽는다', async () => {
  const client = new QueryClient();
  const first = hold<Project>();
  const rename = mount(
    client,
    { renameProject: () => first.answer },
    () => useRenameProject() as never,
  );
  const label = mount(
    client,
    { setNormalLabel: async () => project('second') },
    () => useSetNormalLabel('p') as never,
  );
  const late = rename({ id: 'p' } as never);
  await settle();
  await label({ label: null, revision: null } as never);
  first.release(project('first'));
  await late;
  expect(client.getQueryData<Project>(['project', 'p'])?.name).toBe('second');
  expect(client.getQueryState(['project', 'p'])?.isInvalidated).toBe(true);
});

it('조회 훅 밖에서 읽은 답도 읽는 동안 저장이 끝났으면 넣지 않는다', () => {
  const client = new QueryClient();
  const since = beginRequest();
  storeWrite(client, ['a'], 'saved');
  storeRead(client, ['a'], since, 'read');
  expect(client.getQueryData(['a'])).toBe('saved');
  expect(client.getQueryState(['a'])?.isInvalidated).toBe(true);
  storeRead(client, ['a'], beginRequest(), 'later');
  expect(client.getQueryData(['a'])).toBe('later');
});

describe('저장이 틀리게 만든 목록은 새 목록이 올 때까지 읽는 중이다 (Y18)', () => {
  const key = ['inspections', 'p', 'available', 'history'];
  const list = (name: string) => ({ items: [{ id: 'r', name }], unreadable: [] });
  const run = async () => ({ id: 'r' });
  const writes = [
    {
      name: '판정 확정',
      api: { decideInspection: async () => row(NEW) },
      use: () => useDecideInspection('p', 'r') as never,
      input: { rowId: 1, decision: '합격', guard: {} },
    },
    {
      name: '검사 중지',
      api: { cancelInspection: run },
      use: () => useCancelInspection('p') as never,
      input: 'r',
    },
    {
      name: '실시간 검사 조작',
      api: { site: { controlWatch: run } },
      use: () => useControlWatch('p') as never,
      input: { runId: 'r', action: 'stop' },
    },
    {
      name: '검사 삭제',
      api: { site: { deleteInspection: async () => undefined } },
      use: () => useArchiveActions('p', 'r').remove as never,
      input: undefined,
    },
  ];
  /** 화면이 받는 값 */
  const seen = (client: QueryClient, except?: string, read = true) => {
    screen.read = read;
    let got!: { data: unknown; isPending: boolean; isSuccess: boolean };
    function List() {
      got = useInspections('p', 'available', except);
      return null;
    }
    renderToStaticMarkup(
      <ApiProvider api={{ capabilities: {} } as unknown as Api}>
        <QueryClientProvider client={client}>
          <List />
        </QueryClientProvider>
      </ApiProvider>,
    );
    screen.read = false;
    return got;
  };
  it.each([
    ['남은 검사가 있던 목록', list('old')],
    ['빈 목록', { items: [], unreadable: [] }],
  ])('화면을 열기 전에 받은 %s은 연 뒤에 읽을 때까지 읽는 중이다 (LG1)', (_, old) => {
    const client = new QueryClient();
    client.setQueryData(key, old);
    expect(seen(client, undefined, false)).toMatchObject({
      data: undefined,
      isPending: true,
      isSuccess: false,
    });
    expect(seen(client).data).toEqual(old.items);
    client.clear();
  });
  it.each(writes)('$name', async ({ api, use, input }) => {
    const client = new QueryClient();
    const save = mount(client, api, use);
    client.setQueryData(key, list('old'));
    const { answer, release } = hold<unknown>();
    void client.fetchQuery({ queryKey: key, queryFn: () => answer, staleTime: 0 }).catch(() => {});
    expect(seen(client).data).toEqual(list('old').items);
    await save(input as never);
    expect(seen(client)).toMatchObject({ data: undefined, isPending: true, isSuccess: false });
    // 저장 전에 시작한 읽기는 새 목록이 아니다
    release(list('old'));
    await settle();
    expect(seen(client).data).toBeUndefined();
    // 바뀐 검사를 쓰지 않는 자리는 기다리지 않는다
    expect(seen(client, 'r').data).toEqual(list('old').items);
    expect(seen(client, 'other').data).toBeUndefined();
    client.setQueryData(key, list('new'));
    expect(seen(client)).toMatchObject({ data: list('new').items, isPending: false });
    client.clear();
  });
});

/** 할 일을 세거나 없다고 말하는 목록의 열쇠 */
const WAITING =
  /'review-queue'|keys\.inspections\(|'inspections'|\['home'|'fieldPending'|'trends'|'label-checks-waiting'|'second-check-raise'/;
const NOT_ON_OPEN = /refetchOnMount: false|staleTime: (?:[1-9]|Infinity)/;
/** useWaitingQuery 밖에서 그 열쇠를 읽는 곳과 까닭 */
const OUTSIDE: Record<string, string> = {
  // 요약은 연 뒤의 답만 스스로 고르고, 이 화면에서 받은 미집계만 실패 뒤에도 남긴다. 마지막 검사를 고르는 조회는 수를
  // 말하지 않는다. 요약이 없는 서버의 목록도 연 뒤의 답만 쓴다.
  'api/homeHooks.ts': 'useQuery useQuery useQueries',
  // 방금 답한 뒤에 읽은 목록을 이어 쓴다. 다른 화면에서 왔으면 연 뒤의 답만 센다. 둘째는 다음 사진을 미리 받는다.
  'screens/access/SecondInspectionCheck.tsx': 'useQuery useQuery',
  // 맡은 질문 하나를 찾는다. 답을 남겨 두지 않으므로(gcTime 0) 앞선 답이 없다.
  'screens/access/askedQuestion.ts': 'useQuery',
  // 맡은 사진이 풀리는 시각만 찾는다
  'screens/inspection/SettlePanel.tsx': 'useQuery',
};

/**
 * 답 둘의 차례: 먼저 시작한 것과 나중에 시작한 것이 어느 길로 왔든, 도착한 차례와 관계없이 나중에 시작한 요청의 답이 남는다.
 */
describe('남아 있는 답은 언제나 더 나중에 시작한 요청의 것이다 (V33~V36)', () => {
  const key = ['project', 'p'];
  const make = () => new QueryClient({ defaultOptions: queryDefaults });
  /** 요청을 시작하고, 답을 넣는 일을 돌려준다 */
  const ways: Record<string, (client: QueryClient, value: string) => () => Promise<unknown>> = {
    '조회 도구의 읽기': (client, value) => {
      const { answer, release } = hold<Project>();
      const read = client.fetchQuery({ queryKey: key, queryFn: () => answer }).catch(() => {});
      return () => (release(project(value)), read);
    },
    '그 밖에서 한 읽기': (client, value) => {
      const since = beginRequest();
      return async () => storeRead(client, key, since, project(value));
    },
    '저장의 답': (client, value) => {
      const { answer, release } = hold<Project>();
      const save = mount(
        client,
        { renameProject: () => answer },
        () => useRenameProject() as never,
      );
      const done = save({ id: 'p' } as never);
      return () => (release(project(value)), done);
    },
  };
  const names = Object.keys(ways);
  // 같은 열쇠를 도구로 두 번 읽으면 가고 있는 요청 하나를 함께 쓴다: 견줄 둘이 없다
  const orders = names
    .flatMap((first) => names.map((second) => [first, second] as const))
    .filter(([first, second]) => first !== second || first !== '조회 도구의 읽기');
  it.each(orders)('%s 다음에 시작한 %s', async (first, second) => {
    const client = make();
    const kept = () => client.getQueryData<Project>(key)?.name;
    const early = ways[first]!(client, 'early');
    await settle();
    const late = ways[second]!(client, 'late');
    await settle();
    await late();
    await settle();
    expect(kept()).toBe('late');
    await early();
    await settle();
    expect(kept()).toBe('late');
    client.clear();
  });

  it('읽기 자신의 답도 넣은 답으로 남아, 그보다 먼저 시작한 읽기의 답을 막는다 (V35)', async () => {
    const client = make();
    const since = beginRequest();
    await client.fetchQuery({ queryKey: key, queryFn: async () => 'library' });
    storeRead(client, key, since, 'before');
    expect(client.getQueryData(key)).toBe('library');
    expect(client.getQueryState(key)?.isInvalidated).toBe(true);
  });

  it('함수로 고치는 답도 늦었으면 넣지 않고 다시 읽는다 (V36)', async () => {
    const client = make();
    const since = beginRequest();
    await client.fetchQuery({ queryKey: key, queryFn: async () => ['new', 'old'] });
    const put = vi.fn((list?: string[]) => ['late', ...(list ?? [])]);
    expect(storeWrite(client, key, put, { since })).toBeUndefined();
    expect(put).not.toHaveBeenCalled();
    expect(client.getQueryData(key)).toEqual(['new', 'old']);
    expect(client.getQueryState(key)?.isInvalidated).toBe(true);
  });
});

it('할 일을 세거나 없다고 말하는 목록은 한 훅으로만 읽는다 (LG1)', () => {
  const outside: Record<string, string> = {};
  const inside: string[] = [];
  // 다른 파일의 함수가 정한 설정(`useWaitingQuery(todayQuery(...))`)도 그 함수까지 따라간다
  const makers = new Map(
    sources().flatMap((path) =>
      [
        ...readFileSync(join(SRC, path), 'utf8').matchAll(
          /^export function (\w+)\([^{]*\{\n {2}return queryOptions\([\s\S]*?^\}/gm,
        ),
      ].map(([body, name]) => [name!, body] as const),
    ),
  );
  expect([...makers.keys()].sort()).toEqual(['homeQuery', 'todayQuery']);
  for (const path of sources()) {
    if (path === 'api/cacheWrite.ts') continue;
    const text = readFileSync(join(SRC, path), 'utf8');
    for (const call of text.matchAll(/\b(use\w*Quer(?:y|ies))(?:<[^(]*>)?\(/g)) {
      const start = text.slice(call.index, call.index + 500);
      const maker = makers.get(/^\w+\((\w+)\(/.exec(start)?.[1] ?? '');
      const body = maker ?? start;
      // 열쇠나 설정을 변수로 적었으면 그 변수가 정한 것까지 따라간다
      const seen = new Set<string>();
      const named = (code: string): string =>
        [...code.matchAll(/(?:queryKey: |\.\.\.)(\w+),/g)]
          .map(([, name]) => {
            const from = seen.has(name!) ? -1 : text.search(new RegExp(`const ${name} =`));
            seen.add(name!);
            const made = from < 0 ? '' : text.slice(from, from + 160);
            return made && made + named(made);
          })
          .join(' ');
      const key = `${/queryKey: (\[[^\]]*\]?[^\]]*\])/.exec(body)?.[1]} ${named(body.split(';')[0]!)}`;
      if (!WAITING.test(key)) continue;
      if (call[1] === 'useWaitingQuery') {
        inside.push(path);
        // 열 때 읽지 않는 목록은 연 뒤의 답이 영영 오지 않는다
        expect(body.split(/^ {2}\}\);/m)[0], path).not.toMatch(NOT_ON_OPEN);
      } else outside[path] = [outside[path], call[1]].filter(Boolean).join(' ');
    }
  }
  expect(outside).toEqual(OUTSIDE);
  expect(inside.sort()).toEqual([
    'api/trendsHooks.ts',
    'screens/access/LabelChecksWaiting.tsx',
    'screens/access/ProjectSettings.tsx',
    'screens/access/ProjectSettings.tsx',
    'screens/access/TodayQueue.tsx',
    'screens/field/CandidateReview.tsx',
    'screens/inspection/LinePending.tsx',
    'screens/inspection/ReviewNext.tsx',
    'screens/inspection/useLineQueue.ts',
    'screens/inspection/useSecondQueue.ts',
  ]);
  const hooks = readFileSync(join(SRC, 'api/hooks.ts'), 'utf8');
  expect(hooks.match(/keys\.inspections\(projectId\), archive, 'history'/g)).toHaveLength(1);
  expect(hooks).toContain('return useWaitingQuery(options, except);');
  const history = hooks.slice(hooks.indexOf('function useInspectionHistory'));
  expect(history.slice(0, history.indexOf('\n}'))).not.toMatch(NOT_ON_OPEN);
  expect(queryDefaults.queries).not.toHaveProperty('refetchOnMount');
  expect(queryDefaults.queries).not.toHaveProperty('staleTime');
});

it('요청은 브라우저의 오프라인 표시를 기다리지 않는다 (LG2)', async () => {
  onlineManager.setOnline(false);
  try {
    const client = new QueryClient({ defaultOptions: queryDefaults });
    await expect(client.fetchQuery({ queryKey: ['a'], queryFn: async () => 1 })).resolves.toBe(1);
    const save = client.getMutationCache().build(client, { mutationFn: async () => 2 });
    await expect(save.execute(undefined)).resolves.toBe(2);
    await expect(
      client.fetchQuery({ queryKey: ['b'], queryFn: () => Promise.reject(new Error('닿지 않음')) }),
    ).rejects.toThrow('닿지 않음');
  } finally {
    onlineManager.setOnline(true);
  }
  // 저장소는 하나이고, 어떤 요청도 다시 붙잡도록 정하지 않는다.
  const made = sources().filter((path) =>
    readFileSync(join(SRC, path), 'utf8').includes('new QueryClient('),
  );
  expect(made).toEqual(['main.tsx']);
  expect(readFileSync(join(SRC, 'main.tsx'), 'utf8')).toContain('defaultOptions: queryDefaults');
  for (const path of sources())
    expect(readFileSync(join(SRC, path), 'utf8'), path).not.toMatch(
      /networkMode: '(online|offlineFirst)'/,
    );
});

describe('사진 한 장의 답에 실려 온 전체 집계는 요청의 차례로 정한다 (V45)', () => {
  const key = ['dataset', 'p'];
  const kinds = {
    박스: {
      kind: 'detection',
      part: 'annotations',
      save: 'saveAnnotation',
      answer: (revision: number, reviewed: number) => ({
        annotation: { revision, reviewed: true, boxes: [] },
        readiness: { reviewed },
      }),
      useSave: () => useSaveAnnotation('p') as never,
      send: (id: string) => ({
        photo: { id },
        annotation: { revision: 0, reviewed: true, boxes: [] },
        onLate: () => {},
      }),
    },
    마스크: {
      kind: 'segmentation',
      part: 'masks',
      save: 'saveMask',
      answer: (revision: number, reviewed: number) => ({
        mask: { revision, reviewed: true, classes: [] },
        readiness: { reviewed },
      }),
      useSave: () => useSaveMask('p') as never,
      send: (photoId: string) => ({ photoId, edit: { revision: 0, reviewed: true, strokes: [] } }),
    },
  } as const;
  type Kept = { readiness: { reviewed: number } } & Record<string, Record<string, unknown>>;
  const setup = async (name: keyof typeof kinds) => {
    const { kind, part, save, answer, useSave, send } = kinds[name];
    const client = new QueryClient({ defaultOptions: queryDefaults });
    const read = (reviewed: number, ids: string[]) =>
      client.fetchQuery({
        queryKey: key,
        queryFn: async () => ({
          kind,
          [part]: Object.fromEntries(ids.map((id) => [id, { revision: 1, reviewed: true }])),
          readiness: { reviewed },
        }),
      });
    await read(0, []);
    return {
      client,
      read,
      now: () => client.getQueryData<Kept>(key)!,
      again: () => client.getQueryState(key)?.isInvalidated,
      ids: () => Object.keys(client.getQueryData<Kept>(key)![part]!),
      send: async (id: string, revision: number, reviewed: number) => {
        const held = hold<object>();
        const run = mount(client, { [save]: () => held.answer }, useSave);
        const done = run(send(id) as never);
        await settle();
        return () => (held.release(answer(revision, reviewed)), done);
      },
    };
  };
  const names = Object.keys(kinds) as (keyof typeof kinds)[];

  it.each(names)('%s: 앞선 저장의 늦은 답은 그 사진만 바꾸고 집계는 다시 읽는다', async (name) => {
    const s = await setup(name);
    const first = await s.send('a', 1, 1);
    const second = await s.send('b', 1, 2);
    await second();
    expect(s.now().readiness.reviewed).toBe(2);
    await first();
    expect(s.ids().sort()).toEqual(['a', 'b']);
    expect(s.now().readiness.reviewed).toBe(2);
    expect(s.again()).toBe(true);
  });
  it.each(names)('%s: 저장하는 동안 새로 읽은 집계를 저장의 답이 되돌리지 않는다', async (name) => {
    const s = await setup(name);
    const first = await s.send('a', 1, 1);
    await s.read(2, ['a', 'b']);
    await first();
    expect(s.now().readiness.reviewed).toBe(2);
    expect(s.again()).toBe(true);
  });
  it.each(names)(
    '%s: 나중에 보낸 저장의 답이 뒤에 오면 그 집계를 쓰고 한 번 더 읽는다',
    async (name) => {
      const s = await setup(name);
      const first = await s.send('a', 1, 1);
      const second = await s.send('b', 1, 2);
      await first();
      await second();
      expect(s.now().readiness.reviewed).toBe(2);
      expect(s.again()).toBe(true);
    },
  );
  it.each(names)('%s: 차례로 보낸 저장은 다시 읽지 않고 저마다의 집계를 쓴다', async (name) => {
    const s = await setup(name);
    for (const [id, n] of [
      ['a', 1],
      ['b', 2],
    ] as const) {
      await (
        await s.send(id, 1, n)
      )();
      expect(s.now().readiness.reviewed).toBe(n);
      expect(s.again()).toBe(false);
    }
  });
  it.each([
    ['저장보다 먼저 물은 쪽의 집계는 넣지 않는다', false],
    ['마지막 답 뒤에 물은 쪽의 집계는 넣는다', true],
  ])('이어 받기: %s', async (_, after) => {
    const s = await setup('박스');
    const more = ['datasetMore', 'p', 'c'];
    const page = () => s.client.fetchQuery({ queryKey: more, queryFn: async () => 'page' });
    if (!after) await page();
    await (
      await s.send('a', 1, 1)
    )();
    if (after) await page();
    const put = vi.fn((d: Kept) => d);
    extendRead<Kept>(s.client, key, more, put);
    expect(put).toHaveBeenCalledWith(expect.anything(), after);
  });
});

it('센 수가 모두 0인 답도 없다는 답이다 (V48)', () => {
  for (const nothing of [{ labels: 0, imported: 0 }, { waiting: { photos: 0, records: 0 } }])
    expect(saysNothing(nothing)).toBe(true);
  for (const said of [
    { labels: 1, imported: 0 },
    { secondCheckPercent: 0, secondCheckBlind: true },
    { progress: 0, status: 'running' },
    { waiting: { photos: 2 }, items: 0 },
    {},
    0,
  ])
    expect(saysNothing(said)).toBe(false);
});

describe('예상량은 답이 말하는 근거로만 지금의 답이 된다 (V29)', () => {
  const answer = (settingsRevision?: string, evaluationId?: string | null) =>
    ({ modelId: 'm', settingsRevision, evaluationId }) as unknown as RoutingForecast;
  const setup = (answers: RoutingForecast[], now: { settings: string; history?: string[] }) => {
    const client = new QueryClient();
    client.setQueryData(['project', 'p'], project('old', '1'));
    client.setQueryData(['reevaluations', 'p', 'm'], []);
    let asks = 0;
    const api = {
      routingForecast: async () => answers[Math.min(asks++, answers.length - 1)],
      getProject: async () => project('now', now.settings),
      evaluations: { list: async () => (now.history ?? []).map((id) => ({ id })) },
    } as unknown as Api;
    return { client, ask: () => askRoutingForecast(api, client, 'p', 'm'), count: () => asks };
  };
  it('답이 오는 동안 다른 창이 저장했으면 이 창이 모르고 있어도 다시 묻는다', async () => {
    const s = setup([answer('1', null), answer('2', null)], { settings: '2' });
    expect((await s.ask()).settingsRevision).toBe('2');
    expect(s.count()).toBe(2);
    expect(s.client.getQueryData<Project>(['project', 'p'])?.settingsRevision).toBe('2');
  });
  it('답이 모르던 평가를 말하면 이력을 새로 읽고 같은 답을 쓴다', async () => {
    const s = setup([answer('1', 'e')], { settings: '1', history: ['e'] });
    expect((await s.ask()).evaluationId).toBe('e');
    expect(s.count()).toBe(1);
  });
  it.each([
    ['설정 번호가 없는 답', answer(undefined, null)],
    ['평가를 말하지 않는 답', answer('1')],
    ['거듭 다른 답', answer('9', null)],
  ])('%s은 지금의 답이 되지 않는다', async (_, wrong) => {
    const s = setup([wrong], { settings: '1' });
    await expect(s.ask()).rejects.toMatchObject({ code: 'settings_changing' });
    expect(s.count()).toBe(3);
  });
});
