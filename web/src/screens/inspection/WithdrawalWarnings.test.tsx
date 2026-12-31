import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import type React from 'react';
import type { ReactElement } from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import {
  ApiProvider,
  keys,
  useApi,
  type Api,
  type InspectionRow,
  type InspectionRun,
  type Project,
} from '../../api';
import { createFakeApi } from '../../api/fake';
import { opened } from '../../api/release.fixture';
import { SERVER_PAGE } from '../../api/serverPage';
import { statusReads } from '../../api/statusReads';
import { withdrawalBook, withWithdrawals } from '../../api/withdrawalWarnings';
import { ToastProvider } from '../../components/Toast';
import { formatShortId, formatTimeOfDay } from '../../domain/format';
import { place, shownAt, type Warned } from '../../domain/withdrawal';
import { inspection, withdrawal as M } from '../../messages';
import { ProjectWarnings } from '../ProjectWarnings';
import { InspectionDetail, ProjectRoute } from '../access/ProjectRoute';
import { DriftWatchCard } from '../operation/DriftWatch';
import { OperationOverview } from '../operation/OperationOverview';
import { LineReview } from './LineReview';
import { ReviewMode } from './ReviewMode';
import { RunView } from './RunView';
import { SecondCheckNotice } from './SecondCheckNotice';

// 서버에서 그리는 시험에는 화면 밖의 저장소를 읽는 두 번째 함수가 필요하다. 브라우저에서는 쓰이지 않는다.
vi.mock('react', async (original) => {
  const react = await original<typeof React>();
  return {
    ...react,
    useSyncExternalStore: <T,>(listen: (go: () => void) => () => void, read: () => T) =>
      react.useSyncExternalStore(listen, read, read),
  };
});

const SERVER = join(fileURLToPath(new URL('.', import.meta.url)), '../../../../backend/api/v2');
/** 서버 코드에 있는 문장 그대로 */
const sentence = (file: string, name: string) => {
  const source = readFileSync(join(SERVER, file), 'utf8');
  const [, body] = new RegExp(`^${name} = \\(?((?:\\s*"[^"]*")+)`, 'm').exec(source)!;
  return [...body!.matchAll(/"([^"]*)"/g)].map(([, part]) => part).join('');
};
const COPY = sentence('live_copies.py', 'WITHDRAW_WARNING');
const NOTICE = sentence('decision_records.py', 'CORRECTION_WARNING');
const BOTH = { passCopyWarning: COPY, correctionWarning: NOTICE };

const row = (id: number, over: object = {}) =>
  ({
    id,
    name: `part-0${id}.png`,
    verdict: 'REVIEW',
    prediction: 'OK',
    confidence: 0.7,
    reason: 'low_confidence',
    decision: null,
    decisionRevision: 0,
    reviewer: null,
    reviewedAt: null,
    ...over,
  }) as unknown as InspectionRow;
const run = {
  id: 'r',
  modelId: 'm',
  mode: 'inspection',
  classes: ['OK', 'NG'],
  state: 'completed',
  total: 2,
  processed: 2,
  counts: { REVIEW: 2 },
  reviewCount: 2,
  createdAt: '2026-12-26T01:00:00+00:00',
  folder: null,
  uploadedCount: 2,
  policyRevision: 'x',
  policy: null,
} as unknown as InspectionRun;
const status = { activeModelId: 'm', watches: [], lineKeys: [], failedAlerts: [] };
const project = (actions: string[]) =>
  ({
    id: 'p',
    name: '검사',
    task: 'goodbad',
    classes: ['OK', 'NG'],
    normalLabel: 'OK',
    activeModelId: 'm',
    latestModelId: 'm',
    access: { role: actions.includes('manage') ? 'manager' : 'viewer', actions },
  }) as unknown as Project;
const manager = project(['read', 'inspect', 'operate', 'manage']);
const viewer = project(['read']);

/** 서버 하나: 다음 답을 정해 두고, 화면이 쓰는 함수로 보내고 읽는다 */
function floor() {
  const answers = { act: {} as Warned, run: {} as Warned, row: {} as Warned, status: {} as object };
  const fails = { on: false };
  const answer = (value: () => object) => async () => {
    if (fails.on) throw new Error('읽지 못했습니다.');
    return value();
  };
  const fake = createFakeApi();
  const act = answer(() => ({ ...row(2), ...answers.act }));
  const api = withWithdrawals({
    ...fake,
    inspectionCsvUrl: () => '/results.csv',
    inspectionImageUrl: () => '/image',
    decideInspection: act,
    undoInspection: act,
    settleInspection: act,
    getInspection: answer(() => ({ ...run, ...answers.run })),
    listInspectionRows: answer(() => ({ items: [row(1), row(2, answers.row)], nextCursor: null })),
    operationsStatus: answer(() => ({ ...status, ...answers.status })),
    projectAccess: { linePhotoUrl: () => '/image', confirmLine: act, settleLine: act },
    field: { recheckPasses: act },
  } as unknown as Api);
  const guard = { revision: 0, policyRevision: 'x' };
  return {
    api,
    answers,
    fails,
    photo: () => api.undoInspection('p', 'r', 2, guard),
    line: () => api.projectAccess!.confirmLine!('p', 'd', { revision: 1, verdict: null }),
    drift: () => api.field!.recheckPasses('p', 'one'),
    readRun: () => api.getInspection('p', 'r'),
    readRows: () => api.listInspectionRows('p', 'r'),
    readStatus: () => api.operationsStatus('p'),
  };
}
type Floor = ReturnType<typeof floor>;

const at = '2026-12-20T10:00:00Z';
const watch = {
  modelId: 'm',
  state: 'held',
  level: 2,
  recovered: false,
  hold: { holdId: 'one', placedAt: at, measures: ['brightness'], level: 2, photos: 200 },
  measures: [],
  photos: 200,
  window: 200,
  required: 100,
  settings: { holdAt: 'severe' },
  history: [],
  canManage: true,
  chart: null,
  reference: null,
};
function draw(api: Api, node: ReactElement, path = '/', seen: object | null = status) {
  const qc = new QueryClient();
  const rows = [row(1), row(2)];
  qc.setQueryData(keys.inspection('p', 'r'), run);
  for (const word of ['REVIEW', 'NG', 'OK', 'all'])
    for (const order of ['id', 'defect'])
      qc.setQueryData([...keys.inspectionRows('p', 'r', word), order, true], {
        pages: [{ items: word === 'REVIEW' || word === 'all' ? rows : [], nextCursor: null }],
        pageParams: [0],
      });
  qc.setQueryData(['inspectionRows', 'p', 'r', 'claimed', 2], { items: [row(2)] });
  qc.setQueryData(keys.project('p'), viewer);
  if (seen) qc.setQueryData(['operations-status', 'p'], seen);
  qc.setQueryData(keys.models('p'), { items: [{ id: 'm', projectId: 'p' }], activeModelId: 'm' });
  qc.setQueryData(['driftWatch', 'p'], watch);
  qc.setQueryData(['drift', 'p', 7], { days: [], thresholds: {} });
  const entry = path === '/' ? '/' : { pathname: path, state: { review: true, photoId: '2' } };
  return renderToStaticMarkup(
    opened(
      <QueryClientProvider client={qc}>
        <ApiProvider api={api}>
          <MemoryRouter initialEntries={[entry]}>
            <ToastProvider>
              <ProjectWarnings projectId="p" page={path} />
              {node}
            </ToastProvider>
          </MemoryRouter>
        </ApiProvider>
      </QueryClientProvider>,
    ),
  );
}

const SURFACES: Record<
  string,
  {
    act: keyof Floor & ('photo' | 'line' | 'drift');
    page: (api: Api, seen?: object | null) => string;
  }
> = {
  '검사 결과': {
    act: 'photo',
    page: (api, seen) => draw(api, <RunView project={manager} runId="r" />, '/', seen),
  },
  '검사자의 검사 결과': {
    act: 'photo',
    page: (api, seen) =>
      draw(api, <InspectionDetail project={project(['read', 'inspect'])} runId="r" />, '/', seen),
  },
  '보기 전용의 검사 결과': {
    act: 'photo',
    page: (api, seen) => draw(api, <InspectionDetail project={viewer} runId="r" />, '/', seen),
  },
  '한 장씩 확인': {
    act: 'photo',
    page: (api, seen) =>
      draw(
        api,
        <ReviewMode
          project={manager}
          run={run}
          rows={[row(1), row(2)]}
          startId={2}
          onClose={() => {}}
        />,
        '/',
        seen,
      ),
  },
  '보기 전용의 사진': {
    act: 'photo',
    page: (api, seen) =>
      draw(
        api,
        <Routes>
          <Route path="/p/:projectId/*" element={<ProjectRoute>{null}</ProjectRoute>} />
        </Routes>,
        '/p/p/operate/inspect/r',
        seen,
      ),
  },
  '라인 사진 확인': {
    act: 'line',
    page: (api, seen) => draw(api, <LineReview project={manager} decisionId="d" />, '/', seen),
  },
  '변화 감지': { act: 'drift', page: (api) => draw(api, <DriftWatchCard project={manager} />) },
  '운영 현황': { act: 'photo', page: (api) => draw(api, <OperationOverview project={viewer} />) },
};

/** 경고 상자: 그 안에 단추가 없고, 접힘이나 숨김 안에 있지 않다 */
function box(markup: string) {
  const start = markup.indexOf('data-withdrawal');
  if (start < 0) return null;
  const before = markup.slice(0, start);
  for (const tag of ['details', 'dialog'])
    expect(before.split(`<${tag}`).length, tag).toBe(before.split(`</${tag}>`).length);
  const alert = markup.indexOf('role="alert"', start);
  if (alert < 0) return null;
  const text = markup.slice(alert, markup.indexOf('</div>', alert));
  expect(text).not.toMatch(/<button|<summary|hidden/);
  return text;
}

describe.each(Object.entries(SURFACES))('%s', (_, { act, page }) => {
  it('경고가 없으면 아무 말도 하지 않는다', () => {
    expect(box(page(floor().api))).toBeNull();
  });

  it('쓰기의 답에 실린 두 문장을 그대로 한 번씩 보이고, 닫거나 접는 단추가 없다', async () => {
    const f = floor();
    f.answers.act = BOTH;
    await f[act]();
    const markup = page(f.api);
    const text = box(markup)!;
    for (const said of [COPY, NOTICE]) {
      expect(text).toContain(`<p>${said}</p>`);
      expect(markup.split(said)).toHaveLength(2);
    }
    expect(text).toContain('합격 취소 미완료 · 프로젝트 전체');
  });

  it('경고 없는 다음 쓰기, 읽지 못한 답, 알 수 없다는 답은 거두지 않고, 새로 읽은 답만 거둔다', async () => {
    const f = floor();
    f.answers.act = BOTH;
    await f[act]();
    f.answers.act = {};
    await f[act]();
    expect(box(page(f.api))).toContain(COPY);
    f.fails.on = true;
    await expect(f.readStatus()).rejects.toThrow();
    expect(box(page(f.api))).toContain(COPY);
    f.fails.on = false;
    f.answers.status = { stopped: { reason: 'unreadable', inspections: [] } };
    await f.readStatus();
    expect(box(page(f.api))).toContain(NOTICE);
    f.answers.status = { correctionWarning: NOTICE };
    await f.readStatus();
    expect(box(page(f.api))).not.toContain(COPY);
    expect(box(page(f.api))).toContain(NOTICE);
    f.answers.status = {};
    await f.readStatus();
    expect(box(page(f.api))).toBeNull();
  });
});

describe('검사에 딸린 것', () => {
  const pages = [
    '검사 결과',
    '검사자의 검사 결과',
    '보기 전용의 검사 결과',
    '한 장씩 확인',
    '보기 전용의 사진',
  ];
  it.each(pages)('%s: 다시 연 화면은 검사를 읽은 답으로 말하고, 그 답이 거둔다', async (name) => {
    const f = floor();
    const page = () => {
      const markup = SURFACES[name]!.page(f.api);
      if (!box(markup)) return null;
      expect(markup.split(M.ofRun([]))).toHaveLength(2);
      return box(markup);
    };
    f.answers.run = { correctionWarning: NOTICE };
    await f.readRun();
    expect(page()).toContain(NOTICE);
    f.fails.on = true;
    await expect(f.readRun()).rejects.toThrow();
    expect(page()).toContain(NOTICE);
    f.fails.on = false;
    f.answers.run = {};
    await f.readRun();
    expect(page()).toBeNull();
  });

  it.each(pages)('%s: 경고가 있는 사진에만 짧은 표시가 있다', async (name) => {
    const f = floor();
    f.answers.row = { passCopyWarning: COPY };
    await f.readRows();
    const marks = SURFACES[name]!.page(f.api).match(
      new RegExp(`class="pill warn"[^>]*>.*?${M.mark}`, 'g'),
    );
    expect(marks).toHaveLength(1);
  });

  it('사진을 넘긴 뒤에도 방금 취소한 사진의 번호가 경고에 있다', async () => {
    const f = floor();
    f.answers.act = BOTH;
    await f.photo();
    const markup = draw(
      f.api,
      <ReviewMode
        project={manager}
        run={run}
        rows={[row(1), row(2)]}
        startId={1}
        onClose={() => {}}
      />,
    );
    // 서버의 다음 답이 오기 전에는 이 검사에 남았다고 하지 않는다.
    expect(markup).toContain(
      '방금 취소한 사진: No. 2. 사본이 합격 폴더에 남아 있는지 확인하고 있습니다. 수신처에 취소가 전달되었는지 확인하고 있습니다.',
    );
    expect(markup).not.toContain(M.ofRun([]));
    expect(box(markup)).not.toContain(inspection.rowNo(2));
  });

  it('취소한 사진이 다른 검사에만 남았다는 답이 오면 이 검사의 한 줄과 표시를 거둔다', async () => {
    const f = floor();
    f.answers.act = { passCopyWarning: COPY };
    await f.photo();
    const page = () => SURFACES['검사 결과']!.page(f.api);
    expect(page()).toContain('data-withdrawal-here');
    const item = {
      run: 'other',
      photoId: 9,
      state: 'waiting',
      place: '합격',
      target: '재검',
      inPassFolder: true,
      warnsPhoto: true,
    };
    const issues = {
      missing: 0,
      waiting: 1,
      inPassFolder: 1,
      warnsPhoto: 1,
      items: [item],
      next: null,
    };
    // 센 수보다 적게 실은 답과, 서버가 옮길 수 없는 폴더에 이 사진의 사본이 있다는 답은 거두지 않는다.
    const mine = { run: 'r', photoId: 2, target: '재검', inPassFolder: false, warnsPhoto: true };
    for (const over of [
      { inPassFolder: 2 },
      { items: [item, { ...mine, state: 'released', place: '합격' }] },
      { items: [item, { ...mine, state: 'unconfirmed', place: '합격' }] },
      { items: [item, { ...mine, state: 'waiting', place: null, folderChanged: true }] },
    ]) {
      // 프로젝트의 경고가 없는 답이라도 목록에 이 사진이 있으면 남는다.
      for (const warning of [{ passCopyWarning: COPY }, {}]) {
        f.answers.status = { ...warning, passCopyIssues: { ...issues, inPassFolder: 0, ...over } };
        await f.readStatus();
        expect(page(), JSON.stringify(over)).toContain('data-withdrawal-here');
      }
    }
    f.answers.status = { passCopyWarning: COPY };
    await f.readStatus();
    expect(page()).toContain('data-withdrawal-here');
    f.answers.status = { passCopyWarning: COPY, passCopyIssues: issues };
    await f.readStatus();
    expect(page()).not.toContain('data-withdrawal-here');
    expect(page()).not.toContain('pill warn');
    expect(box(page())).toContain(COPY);
    f.answers.act = { passCopyWarning: COPY };
    await f.photo();
    f.answers.status = {
      passCopyWarning: COPY,
      passCopyIssues: { ...issues, items: [{ ...item, run: 'r', photoId: 2 }] },
    };
    await f.readStatus();
    expect(page()).toContain(M.ofRun([inspection.rowNo(2)]));
  });

  it('라인 사진은 문장을 되풀이하지 않고 취소가 끝나지 않은 사진의 번호만 더한다', async () => {
    const f = floor();
    f.answers.act = BOTH;
    await f.line();
    const markup = SURFACES['라인 사진 확인']!.page(f.api);
    expect(markup).toContain(M.justNow('라인 사진', [formatShortId('d')], true, true));
    expect(markup.split(COPY)).toHaveLength(2);
  });
});

/** 검사나 라인 사진의 판정을 보이는 화면 */
const VERDICTS = Object.keys(SURFACES).filter((name) => !['변화 감지', '운영 현황'].includes(name));

it('화면이 일부만 바꾼 Api를 써도 틀이 읽은 답이 화면의 표시를 거두고, 읽는 차례도 하나이다', async () => {
  const f = floor();
  const seen: Api[] = [];
  const Look = () => {
    seen.push(useApi());
    return null;
  };
  // AskedPhotoGuard처럼 바깥의 것을 옮겨 담는다.
  const Inner = () => (
    <ApiProvider api={{ ...useApi() }}>
      <Look />
    </ApiProvider>
  );
  renderToStaticMarkup(
    <ApiProvider api={f.api}>
      <Look />
      <Inner />
    </ApiProvider>,
  );
  const [frame, page] = seen as [Api, Api];
  expect(page).not.toBe(frame);
  f.answers.act = { passCopyWarning: COPY };
  await page.undoInspection('p', 'r', 2, { revision: 0, policyRevision: 'x' });
  const marks = (api: Api) => shownAt(withdrawalBook(api).snapshot(), place.run('p', 'r')).places;
  expect([marks(frame), marks(page)]).toEqual([['photo/2'], ['photo/2']]);
  await frame.operationsStatus('p');
  expect([marks(frame), marks(page)]).toEqual([[], []]);
  expect(statusReads(page, 'p')).toBe(statusReads(frame, 'p'));
});

describe('프로젝트 전체의 답', () => {
  const STATUS = {
    passCopyWarning: COPY,
    passCopyIssues: {
      missing: 0,
      waiting: 3,
      inPassFolder: 3,
      warnsPhoto: 3,
      total: 3,
      items: [2, 9].map((photoId) => ({
        run: photoId === 2 ? 'r' : 'other',
        photoId,
        name: 'part.png',
        folder: 'out',
        state: 'waiting',
        at: '2026-12-26T01:00:00+00:00',
        place: '합격',
        target: '재검',
        inPassFolder: true,
        warnsPhoto: true,
      })),
      next: 2,
    },
  };

  it.each(VERDICTS)(
    '%s: 새로 연 화면도 다른 검사의 경고를 프로젝트의 경고로 보이고 개수와 운영 현황으로 가는 길을 둔다',
    async (name) => {
      const f = floor();
      const elsewhere = {
        ...STATUS,
        passCopyIssues: { ...STATUS.passCopyIssues, items: [STATUS.passCopyIssues.items[1]] },
      };
      f.answers.status = elsewhere;
      await f.readStatus();
      const markup = SURFACES[name]!.page(f.api, { ...status, ...elsewhere });
      expect(box(markup)).toContain('합격 취소 미완료 · 프로젝트 전체 · 사본 3개');
      expect(box(markup)).toContain(`<p>${COPY}</p>`);
      expect(markup.split(COPY)).toHaveLength(2);
      expect(box(markup)).not.toContain('<a');
      expect(markup).toMatch(/href="\/p\/p\/operate"[^>]*>운영 현황 보기<\/a>/);
      f.answers.status = {};
      await f.readStatus();
      expect(box(SURFACES[name]!.page(f.api))).toBeNull();
    },
  );

  it('서버가 개수를 말하지 않은 취소 통보의 경고에는 개수를 적지 않는다', async () => {
    const f = floor();
    f.answers.status = { correctionWarning: NOTICE };
    await f.readStatus();
    const text = box(SURFACES['검사 결과']!.page(f.api, { ...status, ...f.answers.status }))!;
    expect(text).toContain('합격 취소 미완료 · 프로젝트 전체</b>');
  });

  it('답이 연 검사의 사진을 말하면 그 사진에 표시하고 검사의 한 줄을 더하며 서버의 문장은 한 번이다', async () => {
    const f = floor();
    f.answers.status = STATUS;
    await f.readStatus();
    const markup = SURFACES['검사 결과']!.page(f.api, { ...status, ...STATUS });
    expect(markup.match(/class="pill warn"[^>]*>.*?합격 취소 미완료/g)).toHaveLength(1);
    expect(markup.split(COPY)).toHaveLength(2);
    expect(markup.split(M.ofRun([]))).toHaveLength(2);
  });

  it.each(VERDICTS)(
    '%s: 첫 답이 오기 전에는 확인하고 있다고만 하고 사진과 단추는 그대로 있다',
    (name) => {
      const said = '합격 취소가 완료되었는지 확인하고 있습니다.';
      const f = floor();
      const before = SURFACES[name]!.page(f.api, null);
      expect(before.split(said)).toHaveLength(2);
      expect(box(before)).toBeNull();
      const after = SURFACES[name]!.page(f.api);
      expect(after).not.toContain(said);
      expect(before.match(/<(button|img)/g)?.length).toBe(after.match(/<(button|img)/g)?.length);
    },
  );

  it.each(VERDICTS)('%s: 서버가 알 수 없다고 하면 경고 상자 없이 한 줄로 말한다', async (name) => {
    const f = floor();
    f.answers.status = { ledgerLoss: { hadAddress: true } };
    await f.readStatus();
    const markup = SURFACES[name]!.page(f.api);
    expect(markup.split(M.unknown)).toHaveLength(2);
    const mine = markup.slice(markup.indexOf('data-withdrawal'), markup.indexOf(M.unknown));
    expect(mine).not.toContain('role="alert"');
  });
});

describe('접힌 두 번째 확인 대기 목록', () => {
  const secondChecks = { pending: 3, agreed: 0, disagreed: 0, unmatched: 0 };
  type Seen = { at: string; pending: number; marked: number; whole: boolean } | Error | null;
  const heading = (api: Api, seen: Seen, total = 5) => {
    const waits = { ...run, total, secondChecks } as InspectionRun;
    const qc = new QueryClient({ defaultOptions: { queries: { retryOnMount: false } } });
    const key = ['withdrawnAmongPending', 'p', 'r', total, undefined, undefined, secondChecks];
    if (seen instanceof Error)
      qc.getQueryCache()
        .build(qc, { queryKey: key })
        .setState({ status: 'error', error: seen, fetchStatus: 'idle' });
    else if (seen) qc.setQueryData(key, seen);
    const markup = renderToStaticMarkup(
      <QueryClientProvider client={qc}>
        <ApiProvider api={api}>
          <SecondCheckNotice projectId="p" run={waits} />
        </ApiProvider>
      </QueryClientProvider>,
    );
    expect(markup).toContain('<details class="adv"><summary>');
    const text = /<summary>(.*?)<\/summary>/
      .exec(markup)![1]!
      .replace(/<[^>]+>/g, '')
      .trim();
    return text.slice(inspection.secondCheckList.length).trim();
  };
  const at = '2026-12-31T01:02:00Z';
  const counted = (marked: number, over = {}) => ({ at, pending: 3, marked, whole: true, ...over });
  const warned = async () => {
    const f = floor();
    f.answers.row = BOTH;
    await f.readRows();
    return f.api;
  };

  it('경고가 없는 검사의 제목에는 아무것도 없다', () => {
    expect(heading(floor().api, counted(1))).toBe('');
  });

  it('다 센 뒤에만 센 시각과 함께 수를 적고, 세는 동안에는 표시와 확인 중만 보인다', async () => {
    const api = await warned();
    expect(heading(api, null)).toBe('합격 취소 미완료 · 확인 중');
    expect(heading(api, counted(1))).toBe(`합격 취소 미완료 1장 ${formatTimeOfDay(at)} 기준`);
    expect(heading(api, counted(0))).toBe('');
    expect(heading(api, new Error('읽지 못했습니다.'))).toBe(M.amongFailed);
  });

  it('다 담기지 않은 답이나 대기 수와 맞지 않는 답으로는 수를 적지 않는다', async () => {
    const api = await warned();
    expect(heading(api, counted(1, { whole: false }))).toBe(M.amongRun);
    expect(heading(api, counted(1, { pending: 2 }))).toBe(M.amongRun);
  });

  it('답 하나에 들지 않는 검사는 세지 않고, 대기 사진이 아니라 검사에 있다고만 한다', async () => {
    const api = await warned();
    expect(heading(api, null, SERVER_PAGE)).toBe('합격 취소 미완료 · 확인 중');
    expect(heading(api, null, SERVER_PAGE + 1)).toBe('이 검사에 합격 취소 미완료 사진 있음');
  });

  it('한 답의 장수는 서버의 한도이다', () => {
    const route = readFileSync(join(SERVER, 'inspection.py'), 'utf8');
    const [, most] =
      /"\/inspections\/\{jid\}\/photos"[\s\S]*?limit: int = Query\(100, ge=1, le=(\d+)\)/.exec(
        route,
      )!;
    expect(SERVER_PAGE).toBe(Number(most));
  });
});

it('서버가 알 수 없다고 하면 운영 현황은 경고가 없어도 이상이 없다고 읽히게 두지 않는다', async () => {
  const f = floor();
  f.answers.status = { stopped: { reason: 'unreadable', inspections: [] } };
  await f.readStatus();
  expect(SURFACES['운영 현황']!.page(f.api)).toContain(M.unknown);
  f.answers.status = {};
  await f.readStatus();
  expect(SURFACES['운영 현황']!.page(f.api)).not.toContain(M.unknown);
});

it('서버의 두 문장을 화면 파일에 옮겨 적지 않는다', () => {
  const root = fileURLToPath(new URL('../../', import.meta.url));
  const files = readdirSync(root, { recursive: true, encoding: 'utf8' }).filter(
    // api/fake는 화면이 아니라 서버를 대신한다.
    (file) => /\.tsx?$/.test(file) && !/\.test\.tsx?$/.test(file) && !file.startsWith('api/fake/'),
  );
  expect(files.length).toBeGreaterThan(300);
  const parts = [COPY, NOTICE].flatMap((text) => text.match(/[^.]+\./g)!.map((s) => s.trim()));
  // '해당 부품을 출하하지 마십시오.'는 라인 보류의 말(messages.operation.ts)에도 있던 말이라 세지 않는다.
  const own = parts.filter((part) =>
    /사본을 옮기지|남은 사본을 출하|통보를 받았는지|통보 상태를/.test(part),
  );
  expect(own).toHaveLength(4);
  for (const file of files) {
    const source = readFileSync(join(root, file), 'utf8');
    for (const part of own) expect(source.includes(part), `${file}: ${part}`).toBe(false);
  }
});
