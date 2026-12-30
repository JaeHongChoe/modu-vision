import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import {
  QueryClient,
  QueryClientProvider,
  QueryObserver,
  type UseQueryResult,
} from '@tanstack/react-query';
import type * as Query from '@tanstack/react-query';
import type * as React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { beforeAll, describe, expect, it, vi } from 'vitest';
import {
  ApiProvider,
  type Api,
  type Project,
  type ModelList,
  type ModelListItem,
  type InspectionRun,
} from './api';
import { routingForecastKey, useRoutingForecast } from './api/routingForecast';
import type { CandidateValidation } from './api/training';
import { comparisonSummary } from './assistant/modelSummary';
import { orderComparison, fewestMarks, comparisonConclusion } from './domain/comparisonOrder';
import { summarizeWindow } from './domain/drift';
import { listedFigures } from './domain/training';
import { standingHolds } from './messages.evidence';
import { record } from './messages.record';
import { DriftScreen } from './screens/field/DriftScreen';
import { useReception } from './screens/inspection/useReception';
import { DecisionStrip } from './screens/result/DecisionStrip';
import { NamedResult } from './screens/result/NamedResult';
import { ModelsPanel, Metrics } from './screens/train/ModelsPanel';

// 개발 서버에서만 포트를 주어 실제 단추의 가림과 실행을 확인한다. 일반 단위 시험에서는 서버를 열지 않는다.
if (process.env.PAGE_READ_PORT) {
  describe('승인 카드의 실제 배치', () => {
    let ran = false;
    beforeAll(async () => {
      const { createServer } = await import('vite');
      const { chromium } = await import('playwright');
      const server = await createServer({
        server: { port: Number(process.env.PAGE_READ_PORT), strictPort: true },
        logLevel: 'error',
      });
      try {
        await server.listen();
        const browser = await chromium.launch();
        try {
          const page = await browser.newPage({ viewport: { width: 1366, height: 560 } });
          page.setDefaultTimeout(10000);
          await page.goto(server.resolvedUrls!.local[0] + '?fake=fast&assistant=approval');
          await page.getByRole('button', { name: '샘플로 시작' }).click();
          await page.getByRole('heading', { level: 1, name: '사진과 이름표' }).waitFor();
          await page.locator('.assistant-toggle').click();
          const panel = page.locator('[data-assistant-panel]');
          const request = async () => {
            await panel.getByLabel('도우미에게 요청').fill('사진 3장을 삭제해 주십시오.');
            await panel.getByRole('button', { name: '보내기', exact: true }).click();
          };
          await request();
          const card = panel.locator('[data-approval].approval');
          const yes = card.getByRole('button', { name: '승인하고 실행', exact: true });
          await card.locator('[data-approval-targets] li').nth(2).waitFor();
          await card.locator('[id^=ap-unread-]').waitFor();
          const geometry = () =>
            card.evaluate((el) => {
              const bar = el.querySelector('.tl-actbar')!;
              const last = bar.previousElementSibling!;
              const end = last.getBoundingClientRect().bottom;
              const top = bar.getBoundingClientRect().top;
              const acts = bar.querySelector('.tl-acts')!.getBoundingClientRect().top;
              return {
                end,
                top,
                acts,
                hidden: end + parseFloat(getComputedStyle(bar).paddingTop) - acts,
                last: last.textContent,
              };
            });
          const initial = await geometry();
          expect(initial.hidden).toBeGreaterThan(24);
          await card.evaluate((el, dy) => {
            el.closest('.ap-body')!.scrollTop += dy;
          }, initial.hidden - 23);
          await page.waitForTimeout(900);
          const before = await geometry();
          const disabled = await yes.getAttribute('aria-disabled');
          expect(before.last).toContain('복구할 수 없습니다');
          expect(before.end - before.top).toBeGreaterThan(15);
          await yes.evaluate((el) => (el as HTMLElement).focus({ preventScroll: true }));
          await page.keyboard.press('Enter');
          await page.waitForTimeout(900);
          ran = (await panel.textContent())!.includes('사진 3장을 삭제했습니다.');
          console.log({ initial, before, disabled, ran });
          if (!ran) await card.getByRole('button', { name: '거절', exact: true }).click();
          const newRequest = panel.getByRole('button', { name: '새 요청', exact: true });
          await newRequest.click();
          await page.setViewportSize({ width: 1366, height: 1000 });
          await request();
          const ready = card
            .locator('button:not([aria-disabled=true])')
            .filter({ hasText: '승인하고 실행' });
          await ready.waitFor();
          expect((await geometry()).hidden).toBeLessThan(1);
          // 핀치 확대 시 보이는 창 밖에 있는 승인 단추에는 다시 체류 시간이 필요하다.
          const session = await page.context().newCDPSession(page);
          await session.send('Emulation.setPageScaleFactor', { pageScaleFactor: 2 });
          await page.waitForFunction(() => window.visualViewport!.scale > 1.5);
          await card
            .locator('button[aria-disabled=true]')
            .filter({ hasText: '승인하고 실행' })
            .waitFor();
          await session.send('Emulation.setPageScaleFactor', { pageScaleFactor: 1 });
          await ready.waitFor();
          // 창을 줄이고 마지막 문장이 길어지면 이전 읽음으로 승인되지 않는다.
          await page.setViewportSize({ width: 1366, height: 620 });
          await card.evaluate((el) => {
            el.scrollIntoView({ block: 'start' });
            el.querySelector('.tl-actbar')!.previousElementSibling!.append(
              ' 삭제 대상을 다시 확인하십시오.',
            );
          });
          await card.locator('[id^=ap-unread-]').waitFor();
          expect(await yes.getAttribute('aria-disabled')).toBe('true');
          // 남은 거리가 한 화면보다 12px 짧다. 항상 24px를 남기는 이전 이동과 구별한다.
          const extent = await card.evaluate((el) => {
            const body = el.closest('.ap-body')!;
            const area = body.getBoundingClientRect();
            const bar = el.querySelector('.tl-actbar')!;
            const seen = bar.getBoundingClientRect().top - area.top;
            const rest = () => el.getBoundingClientRect().bottom - area.bottom + 8;
            const last = bar.previousElementSibling as HTMLElement;
            last.style.paddingBottom = Math.max(0, seen - rest() - 12) + 'px';
            return { rest: rest(), seen, start: body.scrollTop };
          });
          expect(extent.rest).toBeGreaterThan(extent.seen - 24);
          expect(extent.rest).toBeLessThanOrEqual(extent.seen);
          await panel.getByRole('button', { name: '승인 내용 더 보기' }).click();
          await ready.waitFor();
          const moved =
            (await panel.locator('.ap-body').evaluate((el) => el.scrollTop)) - extent.start;
          console.log({ extent, moved });
          expect(moved).toBeGreaterThanOrEqual(extent.rest - 1);
          expect(moved).toBeLessThanOrEqual(extent.seen + 1);
          expect((await geometry()).hidden).toBeLessThanOrEqual(1);
          await card.getByRole('button', { name: '거절', exact: true }).click();
          await newRequest.click();
          await page.setViewportSize({ width: 1366, height: 560 });
          await request();
          await card.locator('[id^=ap-unread-]').waitFor();
          await yes.focus();
          await page.keyboard.press('Enter');
          await page.waitForTimeout(600);
          expect(await yes.getAttribute('aria-disabled')).toBe('true');
          await page.keyboard.press('End');
          await ready.waitFor();
          expect(await yes.evaluate((el) => el === document.activeElement)).toBe(true);
        } finally {
          await browser.close();
        }
      } finally {
        await server.close();
      }
    }, 90000);
    it.fails('V12 실제 카드 끝 한 줄을 가린 상태의 키보드 승인 경계', () => {
      expect(ran).toBe(false);
    });
  });
}

// 서버 출력과 같은 최소 필드로 카드와 목록을 그린다.
const api = { capabilities: {}, site: {}, field: {} } as unknown as Api;
const cache = () =>
  new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
const project = (train = true) =>
  ({
    id: 'p',
    task: 'goodbad',
    classificationMode: 'inspection',
    normalLabel: '양품',
    activeModelId: 'm',
    latestModelId: 'm',
    access: { actions: train ? ['read', 'operate'] : ['read'], canDesignate: false },
  }) as unknown as Project;
const html = (client: QueryClient, body: React.ReactNode) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={api}>
        <QueryClientProvider client={client}>{body}</QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
const ban = '이 모델로 검사하지 마십시오.';
const hidden = { regionHold: 'inspection_region_hidden', regionMismatch: 'evaluated' };
const again = { evaluationId: 'e', originalTotal: 30, evaluated: 30, missed: 11, defectPhotos: 20 };
function card(train: boolean, noPassLine: boolean, extra: object) {
  const client = cache();
  const sentence =
    ban + ' 불량 20장 중 11장을 ' + (noPassLine ? '양품으로 보았습니다.' : '놓쳤습니다.');
  client.setQueryData(routingForecastKey('p', 'm'), {
    held: true,
    modelId: 'm',
    modelUse: {
      code: 'not_usable',
      name: '검사 부적합',
      missed: 11,
      defects: 20,
      noPassLine,
      sentence,
      action: '고급 학습에서 다시 학습하십시오.',
      step: 'advanced',
      wrongClasses: [],
    },
    ...extra,
  });
  return html(
    client,
    <DecisionStrip project={project(train)} verdict="held" missed={{ missed: 0, defects: 19 }} />,
  );
}
const hold = { regionHold: 'inspection_region_missed', regionEvaluation: again };
it.each([true, false])(
  '같은 재평가의 금지는 보류나 합격 기준 유무와 관계없이 남는다. 학습 권한 %s',
  (train) => {
    for (const noLine of [false, true])
      for (const state of [{ held: false }, { held: true }, hold]) {
        const text = card(train, noLine, state);
        expect(text).toContain(ban);
        expect(text).toContain(noLine ? '11장을 양품으로 보았습니다' : '11장을 놓쳤습니다');
        expect(text.includes('다시 학습하십시오')).toBe(train);
      }
    for (const regionEvaluation of [
      null,
      { ...again, missed: 1 },
      { ...again, defectPhotos: 22 },
    ]) {
      expect(card(train, false, { ...hold, regionEvaluation })).not.toContain('data-model-use=');
    }
  },
);
it.fails('V1 가림 보류와 현재 재평가의 검사 금지를 함께 알린다', () => {
  const cards = [
    card(true, false, { ...hidden, regionEvaluation: again }),
    card(false, true, { ...hold, regionMismatch: 'evaluated' }),
    card(true, false, { ...hold, regionHold: 'inspection_region_hidden' }),
  ];
  expect(cards.map((text) => text.includes(ban))).toEqual([true, true, true]);
});
const row = (
  modelId: string,
  review: number,
  extra: Partial<CandidateValidation> = {},
): CandidateValidation => ({
  modelId,
  total: 8,
  missed: 0,
  falseRejects: 0,
  wrong: null,
  review,
  sizeBytes: 1,
  msPerPhoto: null,
  ...extra,
});
const comparison = (models: CandidateValidation[]) =>
  comparisonSummary('비교', { total: 8, split: 'test', models }, { a: '첫째', b: '둘째' }).lines;
const a = row('a', 7, { modelReview: 2, heldPasses: 5 });
const b = row('b', 3);
it('도우미는 받은 순서를 유지하며 보류가 양수이고 두 수가 있으면 나누어 적는다', () => {
  expect(comparison([a, b]).slice(1, 3)).toEqual([
    '첫째 · 사람이 확인할 사진 7장(재검 2 + 보류한 합격 후보 5)',
    '둘째 · 재검 3장',
  ]);
  expect(comparison([row('b', 1, { modelReview: 1, heldPasses: 0 }), a])[1]).toBe(
    '둘째 · 재검 1장',
  );
});
// 실제 도우미가 비교 결과를 줄일 때 허용하는 숫자만 카드에 건넨다.
const runtime = readFileSync(
  resolve(import.meta.dirname, '../../backend/assistant/runtime.py'),
  'utf8',
);
const numeric = runtime
  .split('def compact(')[1]!
  .split('elif isinstance(v, (int, float)) and k in (')[1]!
  .split('):')[0]!;
const compact = (model: CandidateValidation) =>
  Object.fromEntries(
    Object.entries(model).filter(([k]) => k === 'modelId' || numeric.includes('"' + k + '"')),
  ) as unknown as CandidateValidation;
it('도우미가 전송하는 합계와 카드의 합계가 같다', () => {
  expect(compact(a)).toMatchObject({ total: 8, review: 7 });
  expect(comparison([compact(a), compact(b)])[1]).toContain('7장');
});
it.fails('V2 도우미가 전송하는 실제 필드로 재검과 보류를 구별한다', () => {
  expect(comparison([compact(a), compact(b)])[1]).toContain('재검 2 + 보류한 합격 후보 5');
});
const none = new Map<string, number>();
it('혼합 이력·0·동률·과검출·제외 범위에 같은 순서를 쓴다', () => {
  const zero = row('z', 8, { recordedReview: 0 });
  const equal = row('e', 2);
  expect(orderComparison([b, a], none)).toEqual([a, b]);
  expect(fewestMarks(orderComparison([b, a], none), none).get('a')?.tieBreak).toBe('review');
  const rows = orderComparison([b, a, equal, zero], none);
  expect(rows).toEqual([zero, a, equal, b]);
  expect(fewestMarks(rows, none).get('z')?.tieBreak).toBe('review');
  expect(comparisonConclusion(rows, none, (id) => id, null)).toContain('‘z’에서 0장');
  expect(
    orderComparison([row('x', 0, { missed: 1 }), row('y', 0, { falseRejects: 1 }), a], none)[0],
  ).toBe(a);
  const missing = orderComparison([row('u', 0, { missed: null }), b], none);
  expect(fewestMarks(missing, none).size).toBe(0);
  const excluded = new Map([['x', 3]]);
  const words = comparisonConclusion(
    [a, b, row('x', 0, { falseRejects: 3 })],
    excluded,
    (id) => id,
    5,
  );
  expect(words).toContain('‘x’ 모델을 제외');
  expect(words.match(/이 2개 모델/g)).toHaveLength(2);
});
it.fails('V3 서버가 허용하는 null 재검은 1장보다 적다고 표시하지 않는다', () => {
  const unknown = { ...b, review: null } as unknown as CandidateValidation;
  const rows = orderComparison([row('one', 1), unknown], none);
  expect(fewestMarks(rows, none).get('b')?.tieBreak).toBeUndefined();
});

// 훅이 매번 같은 ref를 받도록 하고 쿼리 상태는 실제 QueryObserver에서 가져온다.
const probe = vi.hoisted(() => ({
  result: null as unknown,
  refs: [] as { current: unknown }[],
  index: 0,
}));
vi.mock('react', async (load) => {
  const react = await load<typeof React>();
  return {
    ...react,
    useRef(initial: unknown) {
      if (probe.result && initial === undefined)
        return (probe.refs[probe.index++] ??= { current: initial });
      return react.useRef(initial);
    },
  };
});
vi.mock('@tanstack/react-query', async (load) => {
  const query = await load<typeof Query>();
  return {
    ...query,
    useQuery(options: Query.UseQueryOptions) {
      if (probe.result && options.queryKey[2] === 'routing-forecast') return probe.result;
      return query.useQuery(options);
    },
  };
});
const oldAnswer = {
  modelId: 'm',
  modelUse: {
    code: 'usable',
    name: '평가 통과',
    sentence: '현재 기준으로 평가에서 놓친 불량이 없습니다.',
    defects: 10,
    missed: 0,
    wrongClasses: ['긁힘'],
  },
};
function read(state: unknown, id = 'p', model = 'm', client = cache()) {
  probe.result = state;
  probe.index = 0;
  let value!: ReturnType<typeof useRoutingForecast>;
  function Read() {
    value = useRoutingForecast(id, model);
    return null;
  }
  try {
    html(client, <Read />);
    return value;
  } finally {
    probe.result = null;
  }
}
function pending(changed = true) {
  probe.refs = [];
  const client = cache();
  const key = routingForecastKey('p', 'm');
  client.setQueryData(key, oldAnswer);
  const observer = new QueryObserver(client, { queryKey: key, queryFn: async () => oldAnswer });
  const stop = observer.subscribe(() => {});
  client.setQueryData(['project', 'p'], { ...project(), settingsRevision: 'one' });
  const first = read(observer.getCurrentResult(), 'p', 'm', client);
  if (changed) {
    client.setQueryData(['project', 'p'], { ...project(), settingsRevision: 'two' });
    void client.invalidateQueries({ queryKey: ['results', 'p'] });
  } else void observer.refetch();
  const during = observer.getCurrentResult();
  const same = read(during, 'p', 'm', client);
  stop();
  return { first, during, same };
}
it('단순 재조회는 유지하고 프로젝트·모델 교체나 오류 때 일반 답을 지운다', () => {
  const { first, during, same } = pending(false);
  expect(during.isFetching).toBe(true);
  expect(first.data).toEqual(oldAnswer);
  expect(same.data).toEqual(oldAnswer);
  expect(read(during, 'q').data).toBeUndefined();
  expect(read(during, 'p', 'n').data).toBeUndefined();
  expect(read({ ...during, isFetching: false, isError: true }).data).toBeUndefined();
});
it.fails('V4 기준 저장 완료로 결과를 무효화하면 기존 수를 현재 판단으로 주지 않는다', () => {
  const { same } = pending();
  expect(same.data?.modelUse?.missed).toBeUndefined();
});
function namedAfterFailure() {
  const { during } = pending();
  probe.result = { ...during, isFetching: false, isError: true, error: new Error('읽기 실패') };
  probe.index = 0;
  try {
    return named();
  } finally {
    probe.result = null;
  }
}
it('조회 실패 시 개별 모델의 첫 카드는 평가 통과를 거둔다', () => {
  const text = namedAfterFailure();
  expect(text).toContain('data-testid="decision-strip"');
  expect(text).not.toContain('data-model-use="usable"');
});
it.fails('V5 예상량 재조회 실패 후에는 과거의 전수 오분류 경고도 남지 않는다', () => {
  expect(namedAfterFailure()).not.toContain('‘긁힘’ 사진을 모두 잘못 분류했습니다');
});
it('같은 키로 늦게 도착한 첫 답이 최신 답을 덮지 않는다', async () => {
  const client = cache();
  const key = routingForecastKey('p', 'm');
  client.setQueryData(key, 0);
  let finish!: (n: number) => void;
  const earlier = new Promise<number>((resolve) => {
    finish = resolve;
  });
  const observer = new QueryObserver(client, {
    queryKey: key,
    queryFn: vi.fn().mockReturnValueOnce(earlier).mockResolvedValueOnce(2),
  });
  const stop = observer.subscribe(() => {});
  const first = observer.refetch();
  await observer.refetch();
  finish(1);
  await first;
  expect(client.getQueryData(key)).toBe(2);
  stop();
});

const required = {
  status: 'inputs' as const,
  change: 'good' as const,
  photos: 0,
  unread: 0,
  canReevaluate: false,
};
const item = {
  id: 'm',
  name: '후보',
  createdAt: 1000,
  searchId: null,
  metrics: { val: null, test: null },
  evaluationRequired: required,
} as unknown as ModelListItem;
function list() {
  const models = {
    data: { items: [item], activeModelId: null },
    isSuccess: true,
  } as unknown as UseQueryResult<ModelList>;
  return html(
    cache(),
    <ModelsPanel
      project={{ ...project(), activeModelId: null }}
      models={models}
      catalogue={undefined}
    />,
  );
}
it('목록 상세와 담당자 안내는 확인 중·평가·학습·기록을 구별한다', () => {
  expect(list()).toContain('후보');
  expect(html(cache(), <Metrics item={item} />)).toContain('다시 학습 필요');
  expect(record.reevaluateWhy(required, true)).toContain('담당자가 다시 학습해야');
  expect(record.reevaluateWhy({ ...required, canReevaluate: true }, true)).toContain(
    '담당자가 다시 평가해야',
  );
  expect(record.reevaluateFirst({ ...required, status: 'files', checking: true })).toBe(
    '모델 파일 확인 중',
  );
  expect(record.reevaluateWhy({ ...required, reevaluatedAt: '2026-12-30' })).toContain(
    '평가 기록에 있습니다',
  );
});
it.fails('V6 시험 사진이 없는 미지정 모델은 펼치기 전에도 다시 학습 필요라고 표시한다', () => {
  expect(list().split('<tbody>')[1]!.split('</tr>')[0]).toContain('다시 학습 필요');
});
it.fails('V7 읽기 전용 결과의 보류 안내는 다시 학습을 직접 지시하지 않는다', () => {
  const holds = standingHolds(['normal_label_changed']);
  const first = card(false, false, { modelUse: null, holdReason: 'normal_label_changed' });
  expect([...holds, first].join(' ')).not.toContain('다시 학습하십시오');
});
const learned = { status: 'affected' as const, photos: 1, unread: 0 };
function named() {
  const client = cache();
  client.setQueryData(['project', 'p'], project());
  client.setQueryData(['models', 'p'], {
    activeModelId: 'm',
    items: [{ ...item, evaluationRequired: null }],
  });
  client.setQueryData(['results', 'p', 'model', 'm'], {
    evaluationOrientation: {
      status: 'unaffected',
      training: learned,
      photos: 0,
      unread: 0,
      canReevaluate: true,
    },
    headline: { before: '시험 기록', highlight: '', after: '' },
    wrong: [],
    metrics: [],
    facts: [],
    score: null,
  });
  client.setQueryData(routingForecastKey('p', 'm'), {
    held: true,
    modelId: 'm',
    trainingOrientation: learned,
  });
  return html(client, <NamedResult projectId="p" modelId="m" />);
}
it('개별 모델의 결과 카드까지 열리고 방향 안내는 역할에 맞는다', () => {
  expect(named()).toContain('data-testid="decision-strip"');
  expect(record.orientationTraining(learned, true)).toContain('담당자가 다시 학습해야');
  expect(record.orientationTraining(learned, false)).toContain('다시 학습하십시오');
});
it.fails('V8 개별 모델 결과에서도 학습 방향이 잘못된 사진과 재학습 안내가 보인다', () => {
  expect(named()).toContain(record.orientationTraining(learned, false));
});

it('목록 분모는 같은 평가에만 붙고 시험의 위치 놓침은 1장도 유지한다', () => {
  const figures = (test: object, split: string | null) =>
    listedFigures({
      ...item,
      evaluationRequired: null,
      metrics: { test: { total: 10, ...test }, val: { total: 10, missed: 0 } },
      modelUse: { split, total: 10, defects: 2, good: 8, missed: 0, review: 0 },
    } as unknown as ModelListItem);
  expect(figures({ missed: 0 }, 'val')).toMatchObject({ split: 'val', missedOf: 2 });
  expect(figures({ missed: 0, missedLocations: 1 }, 'val')).toMatchObject({
    split: 'test',
    missedOf: null,
    missedLocations: 1,
  });
  expect(figures({ missed: 1 }, null)).toMatchObject({ split: 'test', missedOf: null });
  expect(
    listedFigures({
      ...item,
      metrics: { test: { total: 1 }, val: null },
    } as unknown as ModelListItem)?.missed,
  ).toBeNull();
});
function Reception() {
  const status = useReception('p', [{ id: 'r', state: 'running', watch: {} } as InspectionRun]);
  return (
    <span>
      {status.of('r')} {status.interval('r') ?? '모름'}
    </span>
  );
}
it.each([
  ['running', false, 'receiving'],
  ['running', true, 'silent'],
  ['paused', false, 'checking'],
  ['stopped', false, 'checking'],
  [null, false, 'unknown'],
] as const)('수신 상태 %s, 간격 도달 %s', (state, inputStopped, expected) => {
  const client = cache();
  client.setQueryData(['operations-status', 'p'], {
    watches: state ? [{ id: 'r', state, inputStopped, expectedIntervalSeconds: 1 }] : [],
  });
  expect(html(client, <Reception />)).toContain(expected + ' ' + (state ? '1' : '모름'));
});
const day = {
  status: 'unknown',
  volume: 0,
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
};
function drift(otherModels?: number | null, activeModelId: string | null = 'm', unread = 0) {
  const client = cache();
  client.setQueryData(['project', 'p'], project());
  client.setQueryData(['driftWatch', 'p'], {
    modelId: 'm',
    state: 'collecting',
    photos: 0,
    window: 200,
    required: 100,
    hold: null,
    settings: { holdAt: 'severe' },
    history: [],
    measures: [],
  });
  const days = Array.from({ length: 30 }, (_, i) => ({
    ...day,
    day: '2026-12-' + String(i + 1).padStart(2, '0'),
    unreadableRecords: i === 21 ? unread : 0,
    ...(otherModels === undefined
      ? {}
      : { otherModels: i === 29 ? otherModels : otherModels === null ? null : 0 }),
    ...(activeModelId === 'old' && i === 29
      ? { volume: 1, verdictMix: { 재검: 1 }, reviewRate: 1 }
      : {}),
  }));
  client.setQueryData(['drift', 'p', 30], {
    activeModelId,
    generatedAt: '2026-12-30T00:00:00Z',
    timeZone: 'UTC',
    thresholds: {},
    days,
  });
  return html(client, <DriftScreen id="p" />);
}
it('기록 없음, 미확인, 이전 모델 1장, 모델 지정 전의 집계를 구별한다', () => {
  expect(drift(0)).toContain('검사한 기록이 없습니다');
  expect(drift(null)).toContain('이전 모델이 판정한 사진 수는 아직 확인하지 못했습니다');
  expect(drift(1)).toContain('현재 모델 0장 검사');
  expect(drift(0, null)).not.toContain('운영 모델이 아직 없습니다');
  expect(drift(1, 'old')).toContain('운영 모델이 바뀌어');
  const state = (reviewRate: number | null) =>
    summarizeWindow(
      [{ ...day, day: '2026-12-30', volume: 5, reviewRate }] as Parameters<
        typeof summarizeWindow
      >[0],
      { reviewRate: 0.2 } as Parameters<typeof summarizeWindow>[1],
    ).rates[0]!.state;
  expect([0, 0.2, 1, null].map(state)).toEqual(['ok', 'ok', 'out', 'unknown']);
});
it.fails('V9 이전 모델 장수 생략도 미확인으로 처리한다', () => {
  expect(drift()).not.toContain('검사한 기록이 없습니다');
});
it.fails('V10 운영 모델이 바뀐 동안 이전 집계 장수를 현재 장수로 적지 않는다', () => {
  expect(drift(1, 'old')).not.toContain('현재 모델 1장 검사');
});
it.fails('V11 8일 전 읽지 못한 기록이 있으면 30일 내내 검사 기록이 없다고 하지 않는다', () => {
  expect(drift(0, 'm', 1)).not.toContain('검사한 기록이 없습니다');
});
