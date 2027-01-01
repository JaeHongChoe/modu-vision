import type { Page } from 'playwright';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import {
  focusManager,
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
  keys,
  type Api,
  type Project,
  type ModelList,
  type ModelListItem,
  type InspectionRun,
} from './api';
import { appendPage } from './domain/datasetPages';
import type { DetectionDataset, DatasetPage } from './api/types';
import { trackReads } from './api/readOrder';
import { extendRead, openPage, useWaitingQuery } from './api/cacheWrite';
import { evalCharts } from './messages.evalcharts';
import { countOutcomes } from './domain/thresholdPreview';
import { useRunRows } from './screens/inspection/useRunRows';
import { ConfirmGate } from './screens/inspection/confirmGate';
import { LabelChecksWaiting } from './screens/access/LabelChecksWaiting';
import { ModelStanding } from './components/ModelStanding';
import { useSaveAnnotation, useReevaluate } from './api/hooks';
import { askRoutingForecast, routingForecastKey, useRoutingForecast } from './api/routingForecast';
import type { CandidateValidation } from './api/training';
import { settingsChange } from './assistant/settingsApproval';
import type { ApprovalItem } from './assistant/timeline';
import { comparisonSummary } from './assistant/modelSummary';
import { orderComparison, fewestMarks, comparisonConclusion } from './domain/comparisonOrder';
import { summarizeWindow } from './domain/drift';
import { listedFigures } from './domain/training';
import { standingHolds } from './messages.evidence';
import { record } from './messages.record';
import { dropAnswers } from './screens/signInKeeping';
import { DriftScreen } from './screens/field/DriftScreen';
import { useReception } from './screens/inspection/useReception';
import { reevaluationFromServer } from './api/http/evaluationHttp';
import { summaryOf } from './screens/result/ModelRecord';
import { decisionVerdict } from './domain/resultDecision';
import { ReviewFigure } from './screens/result/RoutingForecast';
import { ModelNote } from './screens/result/ModelNote';
import { OperatingState } from './screens/result/OperatingState';
import { DecisionStrip } from './screens/result/DecisionStrip';
import { NamedResult } from './screens/result/NamedResult';
import { ComparisonView } from './screens/train/ComparisonView';
import { ModelsPanel, Metrics } from './screens/train/ModelsPanel';

// 개발 서버에서만 포트를 주어 실제 단추의 가림과 실행을 확인한다. 일반 단위 시험에서는 서버를 열지 않는다.
if (process.env.PAGE_READ_PORT) {
  describe('승인 카드의 실제 배치', () => {
    let ran = false;
    let ranAfterReturn = false;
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
            // 단추 줄은 스크롤되는 칸의 아래 테두리 자리에 있다. 남은 거리는 글이 보이는 자리의 끝에서 잰다.
            const shownTo = area.top + body.clientTop + body.clientHeight;
            const rest = () => el.getBoundingClientRect().bottom - shownTo + 8;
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
          // 끝을 본 이력과 지금 가림 여부를 구분한다. 문장을 바꾸지 않고 처음으로 돌아간다.
          await card.evaluate((el) => el.scrollIntoView({ block: 'start' }));
          await page.waitForTimeout(700);
          const back = await geometry();
          expect(back.end - back.top).toBeGreaterThan(24);
          expect(await yes.evaluate((el) => el === document.activeElement)).toBe(true);
          await page.keyboard.press('Enter');
          await page.waitForTimeout(900);
          ranAfterReturn = (await panel.textContent())!.includes('사진 3장을 삭제했습니다.');
          console.log({ back, ranAfterReturn });
        } finally {
          await browser.close();
        }
      } finally {
        await server.close();
      }
    }, 90000);
    it('V12 실제 카드 끝 한 줄을 가린 상태의 키보드 승인 경계', () => {
      expect(ran).toBe(false);
    });
    // 조율 담당의 판단(2026-12-30, V23): 같은 글이면 끝을 한 번 본 것으로 충분하고, 글이 바뀌면 다시 묻는다.
    // 처음 기대는 `승인하는 순간에도 끝이 보여야 한다`(false)였다. 바뀐 글이 다시 닫는 것은 아래 V22·V12의 beforeAll과
    // e2e/approval-end.spec.ts가 본다.
    it('V23 한 번 끝을 본 뒤 같은 글의 앞으로 돌아가 누른 승인은 받는다', () => {
      expect(ranAfterReturn).toBe(true);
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
it('V1 가림 보류와 현재 재평가의 검사 금지를 함께 알린다', () => {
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
    // 조율 담당의 판단(2026-12-30, V21): 전체를 재검이라고 부르지 않는다. 처음 기대는 `재검 3장`이었다.
    '둘째 · 사람이 확인할 사진 3장',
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
it('V2 도우미가 전송하는 실제 필드로 재검과 보류를 구별한다', () => {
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
it('V3 서버가 허용하는 null 재검은 1장보다 적다고 표시하지 않는다', () => {
  const unknown = { ...b, review: null } as unknown as CandidateValidation;
  const rows = orderComparison([row('one', 1), unknown], none);
  expect(fewestMarks(rows, none).get('b')?.tieBreak).toBeUndefined();
});

// 훅이 매번 같은 ref를 받도록 하고 쿼리 상태는 실제 QueryObserver에서 가져온다.
const probe = vi.hoisted(() => ({
  result: null as unknown,
  history: null as unknown,
  effects: null as React.EffectCallback[] | null,
  focus: null as React.EffectCallback[] | null,
  refs: [] as { current: unknown }[],
  index: 0,
}));
vi.mock('react', async (load) => {
  const react = await load<typeof React>();
  return {
    ...react,
    useEffect(fn: React.EffectCallback, deps?: React.DependencyList) {
      if (probe.effects && deps?.length === 5 && deps[1] === 'p' && deps[2] === 'm')
        probe.effects.push(fn);
      if (probe.focus && deps?.length === 3 && deps[1] === 'p' && deps[2] === true)
        probe.focus.push(fn);
      return react.useEffect(fn, deps);
    },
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
      if (
        probe.history &&
        (options.queryKey[0] === 'inspections' || options.queryKey[2] === 'label-checks-waiting')
      )
        return probe.history;
      if (probe.result && options.queryKey[2] === 'routing-forecast') return probe.result;
      return query.useQuery(options);
    },
  };
});
const oldAnswer = {
  settingsRevision: '1',
  evaluationId: null,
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
  client.setQueryData(['project', 'p'], { ...project(), settingsRevision: '1' });
  const first = read(observer.getCurrentResult(), 'p', 'm', client);
  if (changed) {
    client.setQueryData(['project', 'p'], { ...project(), settingsRevision: '2' });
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
it('V4 기준 저장 완료로 결과를 무효화하면 기존 수를 현재 판단으로 주지 않는다', () => {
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
it('V5 예상량 재조회 실패 후에는 과거의 전수 오분류 경고도 남지 않는다', () => {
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
it('V6 시험 사진이 없는 미지정 모델은 펼치기 전에도 다시 학습 필요라고 표시한다', () => {
  expect(list().split('<tbody>')[1]!.split('</tr>')[0]).toContain('다시 학습 필요');
});
it('V7 읽기 전용 결과의 보류 안내는 다시 학습을 직접 지시하지 않는다', () => {
  const holds = standingHolds(['normal_label_changed']);
  const first = card(false, false, { modelUse: null, holdReason: 'normal_label_changed' });
  expect([...holds, first].join(' ')).not.toContain('다시 학습하십시오');
});
const learned = { status: 'affected' as const, photos: 1, unread: 0 };
function named(dense = false) {
  const client = cache();
  client.setQueryData(['project', 'p'], project());
  if (dense) client.setQueryData(['project', 'p'], { ...project(), task: 'detection' });
  client.setQueryData(['models', 'p'], {
    activeModelId: 'm',
    items: [{ ...item, evaluationRequired: null }],
  });
  client.setQueryData(['results', 'p', 'model', 'm'], {
    ...(dense
      ? {
          dense: {
            pretrained: 'disabled',
            recall: null,
            photoWeak: false,
            photo: null,
            object: null,
            falseMarks: null,
            reliable: [],
            unreliable: [],
            next: null,
            split: 'test',
            weak: false,
          },
        }
      : {}),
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
    ...(dense
      ? {
          ...hidden,
          regionEvaluation: again,
          modelUse: {
            code: 'not_usable',
            name: '검사 부적합',
            missed: 11,
            defects: 20,
            sentence: ban + ' 불량 20장 중 11장을 놓쳤습니다.',
            action: '고급 학습에서 다시 학습하십시오.',
            step: 'advanced',
            wrongClasses: [],
          },
        }
      : {}),
  });
  return html(client, <NamedResult projectId="p" modelId="m" />);
}
it('개별 모델의 결과 카드까지 열리고 방향 안내는 역할에 맞는다', () => {
  expect(named()).toContain('data-testid="decision-strip"');
  expect(record.orientationTraining(learned, true)).toContain('담당자가 다시 학습해야');
  expect(record.orientationTraining(learned, false)).toContain('다시 학습하십시오');
});
it('V8 개별 모델 결과에서도 학습 방향이 잘못된 사진과 재학습 안내가 보인다', () => {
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
it('V9 이전 모델 장수 생략도 미확인으로 처리한다', () => {
  expect(drift()).not.toContain('검사한 기록이 없습니다');
});
it('V10 운영 모델이 바뀐 동안 이전 집계 장수를 현재 장수로 적지 않는다', () => {
  expect(drift(1, 'old')).not.toContain('현재 모델 1장 검사');
});
it('V11 8일 전 읽지 못한 기록이 있으면 30일 내내 검사 기록이 없다고 하지 않는다', () => {
  expect(drift(0, 'm', 1)).not.toContain('검사한 기록이 없습니다');
});

it('V14 운영 모델 교체를 확인하는 동안 빈 집계를 기록 없음으로 표시하지 않는다', () => {
  const text = drift(0, 'previous');
  expect(text).toContain('운영 모델이 바뀌어 상태를 다시 확인하고 있습니다.');
  expect(text).not.toContain('검사한 기록이 없습니다');
});

it('V13 읽기 전용 첫 카드에서 양품 지정은 담당자의 일이다', () => {
  const text = card(false, false, { modelUse: null, holdReason: 'normal_label_required' });
  expect(text).toContain('담당자가 사진과 이름표에서 양품 이름표를 먼저 지정해야 합니다.');
  expect(text).not.toContain('지정하십시오');
});

it('검출 모델의 개별 결과에서 실제 첫 카드를 그린다', () => {
  expect(named(true)).toContain('data-testid="decision-strip"');
});
it('V16 위치가 양호한 비운영 모델의 재평가 금지는 비운영 시험보다 우선한다', () => {
  const text = named(true);
  expect(text).toContain(ban);
  expect(text).not.toContain('비운영 검사만 가능합니다');
});

// 두 번째 창에서 바뀐 내용을 첫 창의 다른 조회가 먼저 받는다.
function otherWindow(settings: boolean) {
  probe.refs = [];
  const client = cache();
  const key = routingForecastKey('p', 'm');
  client.setQueryData(['project', 'p'], { ...project(), settingsRevision: '1' });
  client.setQueryData(key, oldAnswer);
  const observer = new QueryObserver(client, {
    queryKey: key,
    queryFn: async () => ({ modelId: 'm', modelUse: { missed: 11 } }),
  });
  const stop = observer.subscribe(() => {});
  read(observer.getCurrentResult(), 'p', 'm', client);
  if (settings) client.setQueryData(['project', 'p'], { ...project(), settingsRevision: '2' });
  else client.setQueryData(['reevaluations', 'p', 'm'], [{ id: 'new', metrics: { missed: 11 } }]);
  const idle = read(observer.getCurrentResult(), 'p', 'm', client);
  void observer.refetch();
  const asking = read(observer.getCurrentResult(), 'p', 'm', client);
  stop();
  return [idle, asking].map((answer) => answer.data?.modelUse?.missed);
}
it('V17 프로젝트만 먼저 새 설정을 읽어도 지난 답을 새 번호의 답으로 삼지 않는다', () => {
  expect(otherWindow(true)).toEqual([undefined, undefined]);
});
it('V18 다른 창의 재평가 완료를 이력에서 읽은 뒤에는 전의 답을 지금 판단으로 삼지 않는다', () => {
  expect(otherWindow(false)).toEqual([undefined, undefined]);
});

async function firstRead() {
  probe.refs = [];
  const client = cache();
  const key = routingForecastKey('p', 'm');
  client.setQueryData(['project', 'p'], { ...project(), settingsRevision: '1' });
  let finish!: (answer: typeof oldAnswer) => void;
  const delayed = new Promise<typeof oldAnswer>((resolve) => {
    finish = resolve;
  });
  const fresh = { ...oldAnswer, modelUse: { ...oldAnswer.modelUse, missed: 11 } };
  const queryFn = vi.fn().mockReturnValueOnce(delayed).mockResolvedValue(fresh);
  const observer = new QueryObserver(client, { queryKey: key, queryFn });
  const stop = observer.subscribe(() => {});
  const show = () => read(observer.getCurrentResult(), 'p', 'm', client);
  const before = show().isFetching;
  client.setQueryData(['project', 'p'], { ...project(), settingsRevision: '2' });
  const saving = client.invalidateQueries({ queryKey: ['results', 'p'] });
  finish(oldAnswer);
  await saving;
  const after = show().data?.modelUse?.missed;
  stop();
  return { before, after };
}
it('첫 조회 중에 기준을 저장하는 순서를 만든다', async () => {
  expect((await firstRead()).before).toBe(true);
});
it('V19 설정 변경 직전에 시작한 첫 조회가 저장 후 늦게 와도 지난 미검출 수를 쓰지 않는다', async () => {
  expect((await firstRead()).after).not.toBe(0);
});

const unmeasured = {
  ...a,
  review: null,
  modelReview: null,
  heldPasses: null,
} as unknown as CandidateValidation;
function compareTable() {
  return html(
    cache(),
    <ComparisonView
      project={project()}
      comparison={{
        split: 'test',
        splitDigest: 'd',
        usedForSelection: false,
        usedForPassPolicy: false,
        total: 8,
        photoIdsHash: 'same',
        rankingAllowed: true,
        models: [unmeasured, b],
      }}
      items={[]}
      catalogue={undefined}
      activeModelId={null}
      onDesignate={() => {}}
      onReady={() => {}}
      onClose={() => {}}
    />,
  );
}
it('비교표와 도우미가 전체 재검 미측정을 재검 0장으로 적지 않는다', () => {
  expect(compareTable()).toContain('미측정');
  expect(comparison([compact(unmeasured), compact(b)])[1]).toBe('첫째');
});
it('V20 비교표에 미측정 장수의 비율을 0%로 덧붙이지 않는다', () => {
  expect(compareTable()).not.toContain('전체의 0%');
});
it('V21 도우미에서 한 항목만 알려진 경우 전체 장수를 모델의 재검 수로 쓰지 않는다', () => {
  const partial = [row('a', 7, { heldPasses: 5 }), row('a', 7, { modelReview: 2 })];
  expect(
    partial.map((model) => comparison([compact(model), compact(b)])[1]?.includes('재검 7장')),
  ).toEqual([false, false]);
});
it('도우미는 유효한 순서만 보존하고 모호한 모델이나 실패를 순위로 만들지 않는다', () => {
  for (const models of [
    [a, b],
    [b, a],
    [a, a],
    [],
    [null, b],
    [{ ...a, failed: 1 }, b],
    [unmeasured, a],
  ]) {
    for (const rankingAllowed of [true, false, undefined]) {
      const text = comparisonSummary(
        '비교',
        { total: 8, split: 'val', models, rankingAllowed },
        { a: '첫째', b: '둘째' },
      ).lines.join(' ');
      expect(text).not.toMatch(/최소|1위|추천|가장 적/);
      if (models[0] === b) expect(text.indexOf('둘째')).toBeLessThan(text.indexOf('첫째'));
    }
  }
});

// 테스트용 빈 브라우저 프로필에서 탭의 기본 확대 기능을 사용한다. 핀치 확대와 구분해 DPR도 읽는다.
if (process.env.PAGE_READ_PORT) {
  describe('브라우저 자체의 확대와 글자 확대', () => {
    const clipped: number[] = [];
    const blocked: number[] = [];
    beforeAll(async () => {
      const { createServer } = await import('vite');
      const { chromium } = await import('playwright');
      const { mkdtempSync, writeFileSync, rmSync } = await import('node:fs');
      const root = mkdtempSync(resolve(process.cwd(), '.read-zoom-'));
      const server = await createServer({
        server: { port: Number(process.env.PAGE_READ_PORT), strictPort: true },
        logLevel: 'error',
      });
      try {
        writeFileSync(
          resolve(root, 'manifest.json'),
          JSON.stringify({
            manifest_version: 3,
            name: 'Page zoom',
            version: '1.0',
            background: { service_worker: 'zoom.js' },
          }),
        );
        writeFileSync(
          resolve(root, 'zoom.js'),
          'chrome.runtime.onInstalled.addListener(() => {});',
        );
        await server.listen();
        const context = await chromium.launchPersistentContext('', {
          channel: 'chromium',
          viewport: null,
          args: [
            '--window-size=1366,760',
            '--disable-extensions-except=' + root,
            '--load-extension=' + root,
          ],
        });
        try {
          const worker =
            context.serviceWorkers()[0] ??
            (await context.waitForEvent('serviceworker', { timeout: 10000 }));
          const page = context.pages()[0]!;
          page.setDefaultTimeout(8000);
          await page.goto(server.resolvedUrls!.local[0] + '?fake=fast&assistant=approval');
          await page.getByRole('button', { name: '샘플로 시작' }).click();
          await page.getByRole('heading', { level: 1, name: '사진과 이름표' }).waitFor();
          await page.locator('.assistant-toggle').click();
          const panel = page.locator('[data-assistant-panel]');
          const card = panel.locator('[data-approval].approval');
          const yes = card.getByRole('button', { name: '승인하고 실행', exact: true });
          const hint = card.locator('[id^=ap-unread-]');
          const bounds = () =>
            card.evaluate((el) => {
              const bar = el.querySelector('.tl-actbar')!;
              const last = bar.previousElementSibling!;
              const note = bar.querySelector('[id^=ap-unread-]')?.getBoundingClientRect();
              const area = el.closest('.ap-body')!.getBoundingClientRect();
              return {
                width: innerWidth,
                height: innerHeight,
                dpr: devicePixelRatio,
                scale: visualViewport!.scale,
                hidden: last.getBoundingClientRect().bottom - bar.getBoundingClientRect().top,
                area: [area.top, area.bottom],
                note: [note?.top, note?.bottom],
                barTop: bar.getBoundingClientRect().top,
                noteVisible: !!note && note.top >= area.top - 1 && note.bottom <= area.bottom + 1,
              };
            });
          for (const zoom of [1.25, 1.5, 2, 1]) {
            await worker.evaluate(async (factor) => {
              const tabs = (
                globalThis as unknown as {
                  chrome: {
                    tabs: {
                      query: (q: { active: boolean }) => Promise<{ id: number }[]>;
                      setZoom: (id: number, z: number) => Promise<void>;
                    };
                  };
                }
              ).chrome.tabs;
              await tabs.setZoom((await tabs.query({ active: true }))[0]!.id, factor);
            }, zoom);
            await page.waitForFunction((z) => Math.abs(devicePixelRatio - z) < 0.01, zoom);
            if (zoom === 1) {
              await page.setViewportSize({ width: 420, height: 620 });
              await page.addStyleTag({
                content:
                  '.approval p, .approval li, .approval button {font-size: 150% !important; line-height: 1.4 !important;}',
              });
            }
            await panel.getByLabel('도우미에게 요청').fill('사진 3장을 삭제해 주십시오.');
            await panel.getByRole('button', { name: '보내기', exact: true }).click();
            await card.locator('[data-approval-targets] li').nth(2).waitFor();
            await hint.waitFor();
            await page.waitForTimeout(600);
            if (zoom !== 2) {
              await card.evaluate(
                (el, dy) => {
                  el.closest('.ap-body')!.scrollTop += dy;
                },
                (await bounds()).hidden - 2,
              );
              await page.waitForTimeout(300);
            }
            const before = await bounds();
            if (zoom !== 2) expect(before.hidden).toBeLessThan(3);
            console.log('zoom', zoom, before);
            if (zoom === 2)
              expect(
                await panel.evaluate((el) => el.getBoundingClientRect().top),
              ).toBeLessThanOrEqual(1);
            expect(before.scale).toBe(1);
            expect(before.hidden).toBeGreaterThan(1);
            if (!before.noteVisible) clipped.push(zoom);
            expect(await yes.getAttribute('aria-describedby')).toBe(await hint.getAttribute('id'));
            expect(await hint.textContent()).toContain(
              '내용을 끝까지 확인하면 승인할 수 있습니다.',
            );
            await yes.focus();
            await page.keyboard.press('Enter');
            await page.waitForTimeout(550);
            expect(await yes.getAttribute('aria-disabled')).toBe('true');
            await page.keyboard.press('End');
            await page.waitForTimeout(1000);
            console.log('End', zoom, await bounds(), await yes.getAttribute('aria-disabled'));
            if ((await yes.getAttribute('aria-disabled')) === 'true') blocked.push(zoom);
            else expect((await bounds()).hidden).toBeLessThanOrEqual(1);
            expect(await yes.evaluate((el) => el === document.activeElement)).toBe(true);
            await card.evaluate((el) => {
              const area = el.closest('.ap-body')!;
              area.scrollTop = 0;
              el.querySelector('.tl-actbar')!.previousElementSibling!.append(
                ' 변경된 주의 사항입니다.'.repeat(15),
              );
              el.scrollIntoView({ block: 'start' });
            });
            await hint.waitFor();
            expect(await yes.getAttribute('aria-disabled')).toBe('true');
            if (zoom === 2) {
              await page.setViewportSize({ width: 1366, height: 1200 });
            }
            await card.getByRole('button', { name: '거절', exact: true }).click();
            if (zoom !== 1)
              await panel.getByRole('button', { name: '새 요청', exact: true }).click();
          }
        } finally {
          await context.close();
        }
      } finally {
        await server.close();
        rmSync(root, { recursive: true, force: true });
      }
    }, 100000);
    it('V12 125%와 150%, 좁은 창의 글자 확대에서도 안내와 키보드 경로를 지킨다', () => {
      expect(clipped.filter((z) => z !== 2)).toEqual([]);
      expect(blocked.filter((z) => z !== 2)).toEqual([]);
    });
    it('V22 브라우저 200% 확대에서도 승인 안내와 키보드 End 경로를 유지한다', () => {
      expect({ clipped, blocked }).toEqual({ clipped: [], blocked: [] });
    });
  });
}

it('로그인이 끝나면 새 사람에게 지난 예상량과 재평가 이력이 넘어가지 않는다', () => {
  const client = cache();
  client.setQueryData(routingForecastKey('p', 'm'), oldAnswer);
  client.setQueryData(['reevaluations', 'p', 'm'], [{ id: 'first' }]);
  dropAnswers(client);
  expect(client.getQueryCache().getAll()).toEqual([]);
});

// 실제 N1에도 6을 60으로 표시하는 변이를 넣어 대조했다. 문자열 포함 단언은 숫자 경계를 확인하지 않는다.
it('V24 N1의 보류 장수 검사가 보류 60장도 6장으로 받아들이지 않는다', () => {
  const spec = readFileSync(
    resolve(import.meta.dirname, '../e2e-http/page-numbers.spec.ts'),
    'utf8',
  ).split("test('N9")[0]!;
  const prefix = spec.match(/toContainText\('([^']*보류한 합격 후보 6)'\)/)?.[1];
  expect(prefix && '재검 0 + 보류한 합격 후보 60'.includes(prefix)).not.toBe(true);
});

// 세 독립 문서와 실제 HTTP 서버를 사용한다. 응답의 순서만 제어하고 본문과 번호는 바꾸지 않는다.
// 모의 어댑터를 쓰는 두 사례는 아래 HTTP 준비가 VITE_API를 바꾸기 전에 실행한다.
if (process.env.PAGE_READ_PORT) {
  describe('저장 직전 재조회와 설정 반영 사이의 변경', () => {
    let saved = -1;
    const shownAfterSwitch: boolean[] = [];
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
          const page = await browser.newPage();
          page.setDefaultTimeout(15000);
          // 화면은 그대로 두고 모의 어댑터의 저장 순서만 바꾼다.
          await page.route('**/src/main.tsx*', async (route) => {
            const response = await route.fetch();
            await route.fulfill({
              response,
              body:
                (await response.text()) +
                `
            const controls=api.projectAccess;
            const save=controls.secondCheck.bind(controls);
            controls.secondCheck=async (id,input)=>{
              if(input.secondCheckBlind===false){
                await save(id,{secondCheckPercent:100});
                document.body.dataset.before=String((await controls.checkSettings(id)).secondCheckPercent);
              }
              if(input.secondCheckBlind===true)await save(id,{secondCheckPercent:0});
              const result=await save(id,input);
              document.body.dataset.after=String((await controls.checkSettings(id)).secondCheckPercent);
              return result;
            };
            `,
            });
          });
          await page.goto(
            server.resolvedUrls!.local[0] + 'p/recent-screw/settings?fake=fast&role=manager',
          );
          await page.locator('summary', { hasText: '두 사람 확인' }).click();
          const blind = page.getByRole('checkbox', {
            name: '첫 확인자의 이름과 의견을 표시하지 않고 확인',
          });
          await blind.uncheck();
          await page.waitForFunction(() => document.body.dataset.after !== undefined);
          expect(await page.locator('body').getAttribute('data-before')).toBe('100');
          saved = Number(await page.locator('body').getAttribute('data-after'));
          console.log('switch percent', saved);
          const on = page.getByRole('radio', { name: '모든 합격을 두 사람이 확인' });
          await page.getByRole('status').filter({ hasText: '표시하도록 바꿨습니다' }).waitFor();
          shownAfterSwitch.push(await on.isChecked());
          // 다시 연결해 켜진 값을 확인한다. 이번에는 다른 창이 그 사이에 끈다.
          await page.evaluate(() => {
            window.dispatchEvent(new Event('offline'));
            window.dispatchEvent(new Event('online'));
          });
          await vi.waitFor(async () => expect(await on.isChecked()).toBe(true), { timeout: 8000 });
          await blind.check();
          await page
            .getByRole('status')
            .filter({ hasText: '표시하지 않도록 바꿨습니다' })
            .waitFor();
          expect(await page.locator('body').getAttribute('data-after')).toBe('0');
          shownAfterSwitch.push(await on.isChecked());
          console.log('두 사람 확인 표시', shownAfterSwitch);
        } finally {
          await browser.close();
        }
      } finally {
        await server.close();
      }
    }, 60000);
    it.fails('V64 의견 표시 저장의 응답에서 두 사람 확인도 서버가 돌려준 현재 값으로 보인다', () =>
      expect(shownAfterSwitch).toEqual([true, false]),
    );
    it('V53 의견 표시만 바꾸어도 다른 창이 방금 켠 두 사람 확인이 꺼지지 않는다', () =>
      expect(saved).toBe(100));
  });
}

if (process.env.PAGE_READ_PORT) {
  describe('같은 사진을 다시 열어 이미 거절한 제안', () => {
    let returned = -1;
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
          const page = await browser.newPage();
          page.setDefaultTimeout(12000);
          await page.route('**/src/main.tsx*', async (route) => {
            const response = await route.fetch();
            await route.fulfill({
              response,
              body:
                (await response.text()) +
                `
            const smart=api.smart;
            const promptOriginal=smart.prompt.bind(smart);
            smart.prompt=async (...args)=>{
              const value=await promptOriginal(...args);
              document.body.dataset.waiting='yes';
              await new Promise(resolve=>window.addEventListener('releaseAnswer',resolve,{once:true}));
              document.body.dataset.empty=String((await smart.read(args[0],args[1]))===null);
              return value;
            };
            `,
            });
          });
          await page.goto(server.resolvedUrls!.local[0] + 'p/recent-bracket/data?fake=fast');
          const tool = page.getByRole('button', { name: '보조 도구' });
          const stage = page.getByRole('group', { name: '불량 제안 영역' });
          await tool.click();
          await page.locator('.stage[aria-busy="false"]').first().waitFor();
          await stage.click();
          await page.waitForFunction(() => document.body.dataset.waiting === 'yes');
          await tool.click();
          await tool.click();
          const box = stage.locator('.proposal');
          await box.waitFor();
          await stage.press('r');
          await box.waitFor({ state: 'detached' });
          await page.evaluate(() => window.dispatchEvent(new Event('releaseAnswer')));
          await page.waitForFunction(() => document.body.dataset.empty !== undefined);
          expect(await page.locator('body').getAttribute('data-empty')).toBe('true');
          await page.evaluate(
            () =>
              new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
          );
          returned = await box.count();
          console.log('proposal after reject', returned);
        } finally {
          await browser.close();
        }
      } finally {
        await server.close();
      }
    }, 60000);
    it('V56 제안의 답이 거절보다 늦게 도착해도 거절한 박스가 다시 생기지 않는다', () =>
      expect(returned).toBe(0));
  });
}

// 여섯 번째 검토. 창에 보이는 실제 카드와 편집 영역의 사각형만 재고 그림은 남기지 않는다.
async function measurePage(page: Page, selector: string, name: string) {
  const target = page.locator(selector).first();
  await target.waitFor();
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    for (const colorScheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme });
      await page.evaluate(() => document.fonts.ready.then(() => true));
      await page.waitForTimeout(400);
      const rect = await target.evaluate((node) => {
        const r = node.getBoundingClientRect();
        return {
          x: Math.round(r.left),
          y: Math.round(r.top),
          w: Math.round(r.width),
          h: Math.round(r.height),
          overflow: document.documentElement.scrollWidth - window.innerWidth,
          dark: matchMedia('(prefers-color-scheme: dark)').matches,
        };
      });
      console.log('page-box', name, width, colorScheme, JSON.stringify(rect));
      expect(rect.dark).toBe(colorScheme === 'dark');
      expect(rect.w).toBeGreaterThan(0);
      expect(rect.h).toBeGreaterThan(0);
      expect(rect.x).toBeGreaterThanOrEqual(-1);
      expect(rect.x + rect.w).toBeLessThanOrEqual(width + 1);
      expect(rect.overflow).toBeLessThanOrEqual(1);
    }
  }
}

if (process.env.PAGE_READ_PORT) {
  describe('분류의 뒤늦은 쓰기와 결과 화면의 실제 크기', () => {
    let said = '';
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
          const page = await browser.newPage({ baseURL: server.resolvedUrls!.local[0] });
          page.setDefaultTimeout(15000);
          await page.goto('/p/recent-screw/result?fake=fast');
          await measurePage(page, '[data-testid="decision-strip"]', '결과');
          await page.locator('[data-testid="threshold-fold"] > summary').click();
          await measurePage(page, '[data-testid="threshold-preview"]', '기준');
          await page.goto('/p/sample-detection/operate/model?fake=fast&record=dense-moderate');
          const choices = page.getByRole('checkbox', { name: /비교에 넣기/ });
          await choices.nth(0).check();
          await choices.nth(1).check();
          await page.getByRole('button', { name: '선택한 모델 비교' }).press('Enter');
          await measurePage(page, '.comparison-summary', '비교');
          await page.goto('/p/recent-bracket/data?fake=fast');
          await measurePage(page, '.stage[aria-busy="false"]', '박스');
          // 불량으로 옮긴 답을 기다리는 사이, 다른 사람이 같은 사진을 양품으로 돌려놓은 목록이 도착한다.
          await page.route('**/src/main.tsx*', async (route) => {
            const response = await route.fetch();
            await route.fulfill({
              response,
              body:
                (await response.text()) +
                `
              const move=api.movePhotos.bind(api);
              api.movePhotos=async (...args)=>{
                const [id,ids]=args;
                const answer=await move(...args);
                await move(id,ids,'L1');
                await queryClient.refetchQueries({queryKey:['dataset',id],exact:true});
                const now=queryClient.getQueryData(['dataset',id]);
                document.body.dataset.fresh=String(now.labels[0].photoIds.includes(ids[0]));
                return answer;
              };
            `,
            });
          });
          await page.goto('/?fake=fast');
          await page.getByRole('button', { name: '샘플로 시작' }).click();
          const photo = page.locator('#bin-L1 button.thumb').first();
          await photo.click();
          const id = await photo.getAttribute('data-photo');
          await page
            .getByRole('region', { name: '선택한 사진' })
            .getByRole('button', { name: '→ 불량' })
            .click();
          await page.locator('body[data-fresh="true"]').waitFor();
          await page.locator('#bin-L1 [data-photo="' + id + '"]').waitFor();
          await page.waitForTimeout(400);
          said = await page.locator('body').innerText();
          console.log('분류', said.match(/이름표 변경 완료[^\n]*/)?.[0]);
        } finally {
          await browser.close();
        }
      } finally {
        await server.close();
      }
    }, 90000);
    it('양품으로 되돌아온 목록이 남는다', () => expect(said).toContain('양품'));
    it.fails(
      'V57 분류에서 더 새 이름표를 읽은 뒤 앞선 불량 변경을 그대로 완료했다고 하지 않는다',
      () => expect(said).not.toContain('이름표 변경 완료 · 불량'),
    );
  });
}

// 첫 저장은 서버에 닿았지만 그 답을 잃는다. 다시 읽은 첫 저장의 픽셀보다 둘째 저장의 목록을 먼저 보낸다.
async function lostMask(
  page: Page,
  way: '늦은 답' | '다시 불러오기' | '앞선 저장' | '바로 읽기' | '둘째 읽기',
) {
  const { api: send, upload } = await import('../e2e-http/site-helpers');
  const { png } = await import('../e2e-http/images');
  const { id } = await send<{ id: string }>('/projects', {
    task: 'segmentation',
    name: '앞선 저장 ' + way,
  });
  const base = '/projects/' + id;
  await send(base + '/labels', { name: '선' });
  await upload(id, [{ name: 'part.png', buffer: png(240, () => [120, 90, 75], 160) }]);
  const photos = async () =>
    (await send<{ items: { id: string; revision: number }[] }>(base + '/photos')).items[0]!;
  const path = base + '/photos/' + (await photos()).id + '/mask';
  const replaceMask = () =>
    send(
      path,
      {
        revision: 1,
        reviewed: false,
        base: 'empty',
        strokes: [
          {
            kind: 'rectangle',
            cls: '선',
            points: [
              [200, 5],
              [235, 40],
            ],
          },
        ],
      },
      'PUT',
    );
  await page.goto('/p/' + id + '/data');
  const area = page.getByRole('application', { name: /마스크 편집 영역/ });
  await vi.waitFor(async () => expect(await area.getAttribute('aria-busy')).toBe('false'), {
    timeout: 12000,
  });
  if (way === '늦은 답')
    await measurePage(page, '[role="application"][aria-label*="마스크 편집 영역"]', '마스크');
  const paint = async (x: number) => {
    const b = (await area.boundingBox())!;
    await page.mouse.move(b.x + b.width * x, b.y + b.height * 0.3);
    await page.mouse.down();
    await page.mouse.move(b.x + b.width * x, b.y + b.height * 0.7, { steps: 5 });
    await page.mouse.up();
    if (x === 0.32) await page.getByText('저장 전 1획', { exact: true }).waitFor();
  };
  const colored = () =>
    area
      .locator('canvas')
      .first()
      .evaluate((node: HTMLCanvasElement) => {
        const at = (x: number, y: number) =>
          node
            .getContext('2d')!
            .getImageData(Math.round(node.width * x), Math.round(node.height * y), 1, 1).data[3]! >
          0;
        return [at(0.32, 0.5), at(0.9, 0.1)];
      });
  await paint(0.32);
  const wait = until<void>();
  let held = false,
    delivered = false;
  let puts = 0,
    gets = 0;
  const skip = way === '다시 불러오기' || way === '둘째 읽기' ? 2 : way === '앞선 저장' ? 1 : 0;
  await page.route('**' + path + '*', async (route) => {
    if (route.request().method() === 'PUT' && ++puts === 1) {
      expect((await route.fetch()).ok()).toBe(true);
      return route.abort('connectionreset');
    }
    if (
      route.request().method() === 'GET' &&
      new URL(route.request().url()).searchParams.get('expectedRevision') === '1'
    ) {
      if (++gets <= skip) return route.abort('connectionreset');
      const response = await route.fetch();
      expect(response.ok()).toBe(true);
      held = true;
      await wait.promise;
      await route.fulfill({ response });
      delivered = true;
      return;
    }
    await route.fallback();
  });
  const line = page.locator('.save-line');
  try {
    await page.getByRole('button', { name: '저장', exact: true }).click();
    if (skip) {
      const retry = line.getByRole('button', { name: '다시 저장' });
      await retry.waitFor();
      if (way === '앞선 저장') {
        await page.keyboard.press('Control+z');
        await page.waitForTimeout(250);
        await paint(0.52);
      }
      await retry.click();
      if (way === '둘째 읽기') {
        await line.getByRole('button', { name: '다시 불러오기' }).waitFor();
        await replaceMask();
        await line.getByRole('button', { name: '다시 불러오기' }).click();
        await page
          .getByText(/최신 마스크를 다시 불러왔습니다/)
          .first()
          .waitFor();
        await page.waitForTimeout(1800);
        const pixels = await colored();
        const text = await line.innerText();
        console.log('둘째 읽기', pixels, text);
        expect((await photos()).revision).toBe(2);
        return { pixels, text, warning: true, restore: false };
      }
      if (way === '다시 불러오기')
        await line.getByRole('button', { name: '다시 불러오기' }).click();
    }
    await vi.waitFor(() => expect(held).toBe(true), { timeout: 10000 });
    if (way === '늦은 답') await line.getByRole('button', { name: '다시 저장' }).waitFor();
    await replaceMask();
    expect((await photos()).revision).toBe(2);
    const next = page.waitForResponse(
      (r) => r.request().method() === 'GET' && new URL(r.url()).pathname.endsWith(base + '/photos'),
    );
    await page.evaluate(() => {
      window.dispatchEvent(new Event('offline'));
      window.dispatchEvent(new Event('online'));
    });
    await (await next).finished();
    await page.waitForTimeout(400);
    expect(await colored()).toEqual([way !== '앞선 저장', false]);
  } finally {
    wait.finish();
  }
  await vi.waitFor(() => expect(delivered).toBe(true), { timeout: 5000 });
  await page.waitForTimeout(1500);
  const pixels = await colored();
  const text = await line.innerText();
  const body = await page.locator('body').innerText();
  const warning =
    /다른 곳에서 이 사진의 마스크|다른 곳에서 마스크|최신 마스크를 다시 불러왔습니다/.test(body);
  const restore = await page.getByRole('button', { name: '획 복원', exact: true }).isVisible();
  const notices = await page.locator('.toast').allInnerTexts();
  console.log('재확인', way, { pixels, text, warning, restore, puts, gets, notices });
  expect(puts).toBe(skip ? 2 : 1);
  await page.unrouteAll({ behavior: 'wait' });
  return { pixels, warning, restore, text };
}

if (process.env.PAGE_READ_HTTP) {
  describe('실제 HTTP 결과 화면', () => {
    const masks = new Map<string, Awaited<ReturnType<typeof lostMask>>>();
    let afterOld = -1;
    let asks = -1;
    let stale = '',
      fresh = '';
    beforeAll(async () => {
      const { chromium } = await import('playwright');
      const { execFileSync } = await import('node:child_process');
      const { default: setup } = await import('../e2e-http/global-setup');
      const close = await setup();
      try {
        const browser = await chromium.launch();
        try {
          const baseURL = (await import('../playwright.http.config')).default.use!.baseURL!;
          const reader = await browser.newPage({
            baseURL,
            viewport: { width: 1920, height: 1080 },
          });
          const writer = await browser.newPage({ baseURL, viewport: { width: 1366, height: 768 } });
          for (const page of [reader, writer]) page.setDefaultTimeout(12000);
          const seed = (name: string, ...args: string[]) =>
            JSON.parse(
              execFileSync(
                (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
                [
                  '-m',
                  'web.e2e-http.' + name,
                  resolve(process.env.MV_E2E_TMP!, 'projects'),
                  ...args,
                ],
                { cwd: resolve('..'), encoding: 'utf8' },
              ),
            );
          const { classification: id } = seed('evaluation_charts_fixture', '--test');
          const path = '/api/v2/projects/' + id;
          const projectRead = await reader.request.get(path);
          const model = (await projectRead.json()).latestModelId;
          const strip = reader.getByTestId('decision-strip');
          const verdict = strip.locator('[data-model-use]');
          await reader.goto('/p/' + id + '/result/model/' + model);
          await verdict.waitFor();
          await writer.goto('/p/' + id + '/result');
          await writer.getByTestId('decision-strip').locator('[data-model-use]').waitFor();
          await writer.locator('[data-testid="threshold-fold"] > summary').click();
          const panel = writer.getByTestId('threshold-preview');
          await panel.getByRole('slider', { name: '판정 기준' }).press('End');
          await panel.getByRole('button', { name: '판정 기준 저장…' }).click();
          const gate = () => {
            let release!: () => void;
            const wait = new Promise<void>((r) => {
              release = r;
            });
            let done = false;
            return {
              wait,
              release: () => {
                done = true;
                release();
              },
              delivered: () => done,
            };
          };
          const generic = await browser.newPage({
            baseURL,
            viewport: { width: 1920, height: 1080 },
          });
          generic.setDefaultTimeout(12000);
          const settled = gate();
          const delayed = gate();
          const mainVerdict = generic.getByTestId('decision-strip').locator('[data-model-use]');
          await generic.route(
            '**/routing-forecast',
            async (route) => {
              const response = await route.fetch();
              settled.release();
              await delayed.wait;
              await route.fulfill({ response });
            },
            { times: 1 },
          );
          await generic.goto('/p/' + id + '/result');
          await vi.waitFor(() => expect(settled.delivered()).toBe(true), { timeout: 12000 });
          const hold = gate();
          let requests = 0;
          await reader.route('**/routing-forecast', async (route) => {
            requests++;
            await hold.wait;
            await route.continue();
          });
          try {
            await writer
              .getByRole('alertdialog')
              .getByRole('button', { name: '저장', exact: true })
              .click();
            await writer.getByText('판정 기준을 저장했습니다.').waitFor();
            const now = await reader.request.get(path);
            expect(now.headers().etag).toBeTruthy();
            expect(now.headers().etag).not.toBe(projectRead.headers().etag);
            await strip
              .getByText(/확인 중/)
              .first()
              .waitFor({ timeout: 40000 });
            expect(await verdict.count()).toBe(0);
          } finally {
            hold.release();
            delayed.release();
          }
          await verdict.waitFor();
          await reader.waitForTimeout(700);
          asks = requests;
          await mainVerdict.waitFor();
          const freshEl = strip.locator('[data-model-use]');
          stale = await mainVerdict.innerText();
          fresh = await freshEl.innerText();
          console.log('generic before reload', stale, 'named', fresh);
          await generic.reload();
          await mainVerdict.waitFor();
          expect(await mainVerdict.innerText()).toBe(fresh);
          expect(fresh).toBe(ban);
          await generic.close();
          console.log('V17', requests);
          await reader.unrouteAll({ behavior: 'wait' });
          // 다시 연결할 때 먼저 시작한 결과 조회만 지연한다. 저장 뒤의 새 조회는 먼저 끝난다.
          const { too_few: small } = seed('model_use_fixture');
          await reader.goto('/p/' + small + '/result');
          await strip.locator('[data-model-use="too_few"]').waitFor();
          const edit = reader.getByRole('button', { name: '이름표 바꾸기' });
          await edit.scrollIntoViewIfNeeded();
          const got = gate();
          const old = gate();
          const sent = gate();
          await reader.route(
            /\/results\?includeCurrentLabels=true$/,
            async (route) => {
              const response = await route.fetch();
              expect(response.ok()).toBe(true);
              got.release();
              await old.wait;
              await route.fulfill({ response });
              sent.release();
            },
            { times: 1 },
          );
          const forecast = gate();
          await reader.route('**/routing-forecast', async (route) => {
            await forecast.wait;
            await route.continue();
          });
          const fixed = reader.locator('.wrong.fixed');
          try {
            await reader.evaluate(() => {
              window.dispatchEvent(new Event('offline'));
              window.dispatchEvent(new Event('online'));
            });
            await vi.waitFor(() => expect(got.delivered()).toBe(true), { timeout: 12000 });
            const patch = reader.waitForResponse(
              (r) => r.request().method() === 'PATCH' && r.url().includes('/photos/'),
            );
            await edit.click();
            expect((await patch).ok()).toBe(true);
            forecast.release();
            await fixed.waitFor();
            console.log('saved', await fixed.count());
          } finally {
            forecast.release();
            old.release();
          }
          await vi.waitFor(() => expect(sent.delivered()).toBe(true), { timeout: 12000 });
          await reader.waitForTimeout(1500);
          afterOld = await fixed.count();
          await reader.unrouteAll({ behavior: 'wait' });
          await reader.reload();
          await fixed.waitFor();
          console.log('afterOld', afterOld, 'reload', await fixed.count());
          for (const way of [
            '늦은 답',
            '바로 읽기',
            '앞선 저장',
            '다시 불러오기',
            '둘째 읽기',
          ] as const) {
            const page = await browser.newPage({ baseURL });
            page.setDefaultTimeout(15000);
            try {
              masks.set(way, await lostMask(page, way));
            } finally {
              await page.close();
            }
          }
        } finally {
          await browser.close();
        }
      } finally {
        await close();
      }
    }, 240000);
    it('기다림이 끝난 뒤 늦은 답이 와도 저장 여부 미확인과 그린 획은 남는다', () => {
      expect(masks.get('늦은 답')!.pixels).toEqual([true, false]);
      expect(masks.get('늦은 답')!.text).toContain('다시 저장');
    });
    for (const [id, way] of [
      ['V58', '바로 읽기'],
      ['V59', '앞선 저장'],
      ['V60', '다시 불러오기'],
    ] as const) {
      if (way !== '바로 읽기')
        it(way + ' 경로에서 둘째 저장이 현재의 마스크다', () =>
          expect(masks.get(way)!.pixels).toEqual([false, true]),
        );
      it.fails(id + ' ' + way + ' 경로에서 다른 곳의 저장을 알리고 둘째 마스크를 보인다', () =>
        expect(masks.get(way)).toMatchObject({ warning: true, pixels: [false, true] }),
      );
    }
    it.fails('V61 새 마스크를 불러왔다고 하면 실제로 그 마스크가 보인다', () =>
      expect(masks.get('둘째 읽기')!.pixels[1]).toBe(true),
    );
    it('V17 다른 창에서 판정 기준을 저장한 뒤 새 답까지 확인 중이다', () => expect(asks).toBe(1));
    it('V29 다른 창의 저장 전 시작한 일반 결과 첫 조회도 같은 모델의 최신 판단을 표시한다', () =>
      expect(stale).toBe(fresh));
    it('V25 저장한 이름표의 고친 표시가 앞선 결과 조회 뒤에도 남는다', () =>
      expect(afterOld).toBe(1));
  });
}

const current = {
  id: 'again',
  evaluatedAt: '2026-12-30T00:00:00Z',
  evaluated: 8,
  originalTotal: 8,
  metrics: {
    total: 8,
    missed: 1,
    falseRejects: 0,
    review: 7,
    modelReview: 2,
    recordedReview: 2,
    defects: 3,
    goods: 5,
  },
};
const latest = (total: number | null) =>
  reevaluationFromServer({
    ...current,
    modelId: 'm',
    evaluatedAt: 1000,
    exclusions: {},
    metrics: { ...current.metrics, total },
  } as unknown as Parameters<typeof reevaluationFromServer>[0]);
const revisited = {
  ...item,
  evaluationRequired: null,
  currentEvaluation: current,
  modelUse: { ...current.metrics, good: 5, split: 'test', review: 2 },
} as unknown as ModelListItem;
it('재평가 모델의 목록은 전체 7장 중 모델이 보낸 재검 2장만 센다', () => {
  expect(listedFigures(revisited)?.review).toBe(2);
});
it('V26 같은 재평가의 상세와 이력에서 보류를 포함한 7장을 재검이라고 하지 않는다', () => {
  const details = html(cache(), <Metrics item={revisited} />);
  expect([details, summaryOf(latest(8))].map((text) => text.includes('재검 7장'))).toEqual([
    false,
    false,
  ]);
});
it('V27 평가한 사진이 8장이고 총계가 null이면 사진이 남지 않았다고 하지 않는다', () => {
  expect(summaryOf(latest(null))).not.toContain('평가할 사진이 남지 않았습니다');
});

function refusedComparison() {
  const active = {
    ...item,
    id: 'a',
    evaluationRequired: null,
    modelUse: { code: 'not_usable', name: '검사 부적합', sentence: ban },
  } as unknown as ModelListItem;
  const p = { ...project(), activeModelId: 'a' };
  const models = {
    data: { items: [active], activeModelId: 'a' },
    isSuccess: true,
  } as unknown as UseQueryResult<ModelList>;
  const client = cache();
  client.setQueryData(['designations', 'p'], { items: [], activeModelId: 'a' });
  return [
    html(client, <ModelsPanel project={p} models={models} catalogue={undefined} />),
    html(
      cache(),
      <ComparisonView
        project={p}
        comparison={{
          split: 'test',
          splitDigest: 'd',
          usedForSelection: false,
          usedForPassPolicy: false,
          total: 8,
          photoIdsHash: 'same',
          rankingAllowed: true,
          models: [{ ...a, missed: 2 }, b],
        }}
        items={[active]}
        catalogue={undefined}
        activeModelId="a"
        onDesignate={() => {}}
        onReady={() => {}}
        onClose={() => {}}
      />,
    ),
  ];
}
it('검사 부적합인 운영 모델의 목록과 비교표를 함께 연다', () => {
  const [table, comparison] = refusedComparison();
  expect(table).toContain('운영 중 · 교체 필요');
  expect(comparison).toContain('운영 중');
});
it('V28 운영 모델이 검사 부적합이면 비교표에도 교체 필요가 남는다', () => {
  expect(refusedComparison()[1]).toContain('운영 중 · 교체 필요');
});

function labelHoldCard() {
  const client = cache();
  client.setQueryData(routingForecastKey('p', 'm'), {
    held: true,
    modelId: 'm',
    holdReason: 'normal_label_required',
    modelUse: null,
  });
  const verdict = decisionVerdict({ forbidden: false, missed: 0, held: false });
  return html(
    client,
    <DecisionStrip
      project={{ ...project(), activeModelId: null, normalLabelRequired: true, normalLabel: null }}
      verdict={verdict}
      missed={{ missed: 0, defects: 8 }}
    />,
  );
}
it('V30 양품 이름표 지정 보류가 있으면 저장된 놓침 0장만으로 평가 통과를 표시하지 않는다', () => {
  expect(labelHoldCard()).not.toContain('평가 통과');
});

async function delayedHistory() {
  const client = cache();
  const key = ['reevaluations', 'p', 'm'];
  let finish!: (prior: ReturnType<typeof latest>[]) => void;
  const old = new Promise<ReturnType<typeof latest>[]>((resolve) => {
    finish = resolve;
  });
  const inFlight = client.fetchQuery({ queryKey: key, queryFn: () => old });
  const newer = latest(8);
  const local = { ...api, evaluations: { run: async () => newer } } as unknown as Api;
  let run!: ReturnType<typeof useReevaluate>;
  function Reader() {
    run = useReevaluate('p', 'm');
    return null;
  }
  html(
    client,
    <ApiProvider api={local}>
      <Reader />
    </ApiProvider>,
  );
  await run.mutateAsync();
  const head = () => client.getQueryData<{ id: string }[]>(key)?.[0]?.id;
  const first = head();
  finish([]);
  await inFlight;
  return [first, head()];
}
it('실제 재평가 성공 콜백이 이력 첫 행에 새 평가를 넣는다', async () => {
  expect((await delayedHistory())[0]).toBe('again');
});
it('V31 재평가보다 먼저 시작한 이력 조회가 늦게 와도 방금 마친 평가를 지우지 않는다', async () => {
  expect((await delayedHistory())[1]).toBe('again');
});
it('판단에 관계없는 이름만 바뀌면 같은 설정 번호의 답을 유지하고 다른 번호이면 거둔다', () => {
  probe.refs = [];
  const client = cache();
  const key = routingForecastKey('p', 'm');
  client.setQueryData(key, oldAnswer);
  const observer = new QueryObserver(client, { queryKey: key, queryFn: async () => oldAnswer });
  const view = (name: string, settingsRevision: string) => {
    client.setQueryData(['project', 'p'], { ...project(), name, settingsRevision });
    return read(observer.getCurrentResult(), 'p', 'm', client).data;
  };
  expect(view('첫 이름', '1')).toEqual(oldAnswer);
  expect(view('새 이름', '1')).toEqual(oldAnswer);
  expect(view('새 이름', '2')).toBeUndefined();
});
it('비운영 제한만 알려진 모델도 예상량을 읽는 동안 확인 중이라고 말한다', () => {
  probe.refs = [];
  probe.index = 0;
  probe.result = { isFetching: true };
  try {
    const shown = html(
      cache(),
      <DecisionStrip
        project={{ ...project(), activeModelId: null }}
        verdict="improve"
        missed={null}
        trialOnly
        pretrained
        pretraining="disabled"
      />,
    );
    expect(shown).toContain('확인 중');
    expect(shown).not.toContain('비운영 검사만 가능합니다');
  } finally {
    probe.result = null;
  }
});

// 응답 계약에서 행과 묶음의 장수는 모두 null일 수 있다. 분자가 측정돼 있어도 분모가 없다.
function unknownSize() {
  const total = null as unknown as number;
  return html(
    cache(),
    <ComparisonView
      project={project()}
      comparison={{
        split: 'test',
        splitDigest: 'd',
        usedForSelection: false,
        usedForPassPolicy: false,
        total,
        photoIdsHash: 'same',
        rankingAllowed: false,
        models: [
          { ...b, total },
          { ...b, modelId: 'c', total },
        ],
      }}
      items={[]}
      catalogue={undefined}
      activeModelId={null}
      onDesignate={() => {}}
      onReady={() => {}}
      onClose={() => {}}
    />,
  );
}
it('전체 장수가 미측정인 비교표도 사람에게 보낸 장수는 표시한다', () => {
  expect(unknownSize()).toContain('3장');
});
it('V32 모델과 묶음의 전체 장수가 모두 null일 때 3장을 전체의 0%라고 하지 않는다', () => {
  expect(unknownSize()).not.toContain('전체의 0%');
});

// 네 번째 검토. 응답이 만들어진 뒤 전달되기 전 다른 창이 저장한 경우.
function until<T>() {
  let finish!: (value: T) => void;
  const promise = new Promise<T>((r) => {
    finish = r;
  });
  return { promise, finish };
}
function windowRead() {
  const client = cache();
  const key = ['project', 'p'];
  const history = ['reevaluations', 'p', 'm'];
  const initial = { ...project(), settingsRevision: '1' };
  client.setQueryData(key, initial);
  client.setQueryData(history, []);
  const start = until<void>();
  const send = until<void>();
  let now = initial;
  let evaluationId: string | null = null;
  const remote = {
    getProject: async () => now,
    evaluations: { list: async () => (evaluationId ? [{ id: evaluationId }] : []) },
    routingForecast: async () => {
      const snapshot = { ...oldAnswer, settingsRevision: now.settingsRevision, evaluationId };
      start.finish();
      await send.promise;
      return snapshot;
    },
  };
  const ask = () => askRoutingForecast(remote as unknown as Api, client, 'p', 'm');
  return {
    ask,
    client,
    key,
    history,
    start,
    send,
    remote,
    save: () => {
      now = { ...initial, settingsRevision: '2' };
    },
    evaluate: () => {
      evaluationId = 'again';
    },
  };
}
it('V29 늦은 첫 답보다 새 프로젝트 번호가 있으면 새 설정의 답을 기다린다', async () => {
  const w = windowRead();
  const received = w.ask();
  await w.start.promise;
  w.save();
  w.send.finish();
  expect((await received).settingsRevision).toBe('2');
});
it('V33 첫 답이 오는 동안 다른 창이 평가를 마치면 전의 평가를 현재로 보이지 않는다', async () => {
  const w = windowRead();
  const received = w.ask();
  await w.start.promise;
  w.evaluate();
  w.send.finish();
  const answer = await received.catch(() => null);
  expect(answer && answer.evaluationId !== 'again').toBeFalsy();
});
it('V34 다른 창이 저장한 뒤 현재 설정 확인이 실패하면 이전 답을 확정하지 않는다', async () => {
  const w = windowRead();
  const received = w.ask();
  await w.start.promise;
  w.save();
  w.remote.getProject = async () => {
    throw new Error('연결 실패');
  };
  w.send.finish();
  const answer = await received.catch(() => null);
  expect(answer?.settingsRevision).not.toBe('1');
});
async function twoReads() {
  const w = windowRead();
  const original = w.remote.getProject;
  const waiting = until<void>(),
    resume = until<void>();
  w.send.finish();
  w.remote.getProject = async () => {
    const snapshot = await original();
    waiting.finish();
    await resume.promise;
    return snapshot;
  };
  const delayed = w.ask().catch(() => null);
  await waiting.promise;
  w.save();
  w.remote.getProject = original;
  const recent = await w.ask();
  resume.finish();
  await delayed;
  return [recent.settingsRevision, w.client.getQueryData<Project>(w.key)?.settingsRevision];
}
it('새 예상량이 설정 2를 먼저 읽는다', async () => expect((await twoReads())[0]).toBe('2'));
it('V35 먼저 시작한 예상량의 설정 확인이 늦게 와도 프로젝트 번호가 되돌아가지 않는다', async () => {
  expect((await twoReads())[1]).toBe('2');
});

async function delayedEvaluation() {
  const client = cache();
  const key = ['reevaluations', 'p', 'm'];
  const start = until<void>(),
    end = until<void>();
  const saved = latest(8);
  const later = { ...saved, id: 'later', evaluatedAt: saved.evaluatedAt + 10 };
  const local = {
    ...api,
    evaluations: {
      run: async () => {
        start.finish();
        await end.promise;
        return saved;
      },
    },
  } as unknown as Api;
  let run!: ReturnType<typeof useReevaluate>;
  function Reader() {
    run = useReevaluate('p', 'm');
    return null;
  }
  html(
    client,
    <ApiProvider api={local}>
      <Reader />
    </ApiProvider>,
  );
  const result = run.mutateAsync();
  await start.promise;
  await client.fetchQuery({ queryKey: key, queryFn: async () => [later, saved] });
  const ids = () => client.getQueryData<{ id: string }[]>(key)?.map((e) => e.id);
  const first = ids();
  end.finish();
  await result;
  return [first, ids()];
}
it('재평가 응답 전 목록은 최근 평가부터 읽는다', async () => {
  expect((await delayedEvaluation())[0]).toEqual(['later', 'again']);
});
it('V36 더 새 평가까지 읽은 뒤 먼저 끝난 재평가의 응답이 늦게 와도 첫 줄은 최신 평가다', async () => {
  expect((await delayedEvaluation())[1]).toEqual(['later', 'again']);
});

function workload() {
  const query = {
    data: {
      held: true,
      auditPercent: 0,
      evaluation: {
        split: 'test',
        photos: 8,
        good: 5,
        review: 7,
        rejectSample: 0,
        personShare: 7 / 8,
      },
    },
  } as unknown as ReturnType<typeof useRoutingForecast>;
  return html(cache(), <ReviewFigure query={query} trial={false} />);
}
it('현재 기준으로 사람이 확인할 장수를 1,000장당 875장으로 읽는다', () =>
  expect(workload()).toContain('875'));
it('V37 보류를 포함한 예상량도 합계 7장을 모델의 재검이라고 부르지 않는다', () => {
  expect(workload()).not.toContain('재검 7장');
});
function titleWithBan() {
  const client = cache();
  client.setQueryData(routingForecastKey('p', 'm'), {
    ...oldAnswer,
    modelUse: { ...oldAnswer.modelUse, code: 'not_usable', name: '검사 부적합', sentence: ban },
    held: true,
    evaluationOrientation: { status: 'inputs', canReevaluate: true },
  });
  return html(client, <OperatingState project={project()} modelId="m" item={item} />);
}
it('운영 모델 금지와 평가 보류가 겹치면 교체를 말하고 초록이 없다', () => {
  expect(titleWithBan()).toContain('운영 중 · 교체 필요');
  expect(titleWithBan()).not.toMatch(/pill ok|평가 통과/);
});

if (process.env.PAGE_READ_PORT) {
  describe('합격을 불합격으로 바꾸는 승인 단추', () => {
    let reason = false;
    beforeAll(async () => {
      const { build } = await import('vite');
      const { chromium } = await import('playwright');
      vi.stubEnv('NODE_ENV', 'production');
      const output = await build({
        oxc: { jsx: { development: false } },
        configFile: false,
        logLevel: 'error',
        define: { 'process.env.NODE_ENV': '"production"' },
        build: {
          write: false,
          lib: { entry: 'e2e/guard-approval.tsx', name: 'Approval', formats: ['iife'] },
        },
      }).finally(() => vi.unstubAllEnvs());
      const bundle = Array.isArray(output) ? output[0] : output;
      if (!bundle || !('output' in bundle)) throw Error('승인 화면을 만들지 못했습니다.');
      const js = bundle.output.find((entry) => entry.type === 'chunk')!.code;
      const browser = await chromium.launch();
      try {
        const page = await browser.newPage();
        page.setDefaultTimeout(6000);
        page.on('pageerror', (e) => console.log('guardError:', e.message));
        await page.route('**/guard-test', (route) =>
          route.fulfill({ contentType: 'text/html', body: '<div id="root"></div>' }),
        );
        await page.route('**/photos/2/image?*', (route) =>
          route.fulfill({
            contentType: 'image/svg+xml',
            body: '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><circle r="30"/></svg>',
          }),
        );
        const url = (await import('../playwright.http.config')).default.use!.baseURL!;
        await page.goto(url + '/guard-test');
        await page.addScriptTag({ content: js });
        const early = await page.evaluate(async () => {
          const find = () =>
            document.querySelector<HTMLInputElement>('input[type="checkbox"]:enabled');
          const start = performance.now();
          while (!find()) {
            if (performance.now() - start > 3500) throw Error('guard ' + document.body.innerText);
            await new Promise(requestAnimationFrame);
          }
          find()!.click();
          await new Promise(requestAnimationFrame);
          const button = [...document.querySelectorAll('button')].find(
            (b) => b.textContent === '승인하고 실행',
          )!;
          const img = document.querySelector<HTMLImageElement>('.tl-decision-picture img')!;
          const elapsed =
            performance.now() -
            (performance.getEntriesByName(img.src)[0] as PerformanceResourceTiming).responseEnd;
          button.click();
          await new Promise(requestAnimationFrame);
          return {
            elapsed,
            approved: document.body.dataset.approved,
            disabled: button.disabled,
            text: document.body.innerText,
          };
        });
        console.log('early photo', JSON.stringify(early));
        expect(early.elapsed).toBeLessThan(400);
        expect(early.approved).toBeUndefined();
        reason = /직후|잠시|0[.]4초|400|너무 빨리/.test(early.text);
        await page.getByRole('button', { name: '승인하고 실행' }).click();
        expect(
          await page.evaluate(() => Number(document.body.dataset.visible)),
        ).toBeGreaterThanOrEqual(400);
      } finally {
        await browser.close();
      }
    }, 60000);
    it('V39 사진이 있는 승인도 400ms 안에 누르면 받지 않은 이유를 말한다', () =>
      expect(reason).toBe(true));
  });
}

it('V40 재평가에서 합계만 받은 모델을 목록의 재검 열에 전체 장수로 싣지 않는다', () => {
  const partial = {
    ...revisited,
    modelUse: null,
    currentEvaluation: {
      ...current,
      metrics: { total: 8, review: 7, missed: 1, goods: 5, defects: 3 },
    },
  } as unknown as ModelListItem;
  expect(listedFigures(partial)?.review).not.toBe(7);
});

// 발표된 합성 응답에 관한 실제 비교 함수로, 필드가 잘못된 때와 아예 없을 때를 구분한다.
if (process.env.PAGE_READ_HTTP) {
  describe('기준을 따르는 수치의 대조', () => {
    let accepted: boolean[] = [];
    beforeAll(async () => {
      const { execFileSync } = await import('node:child_process');
      accepted = JSON.parse(
        execFileSync(
          (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
          [
            '-c',
            `
import json, tempfile
from pathlib import Path
from copy import deepcopy
from scripts.acceptance import customer_api as c
data=json.loads(Path('backend/tests/fixtures/closed_release_answers.json').read_text())
c.published=data['before'].get
c.step='compare'
path=next(k for k in data['before'] if k.endswith('/results') and '/models/' in k)
url='/api/v2'+path
group=c.MODEL+'/results'
left=data['before'][path]
def accepted(change):
    answer=deepcopy(data['compare'][path])
    if change=='omit': del answer['settingsForecast']
    if change=='move': answer['settingsForecast']['ordinaryThreshold']=.7
    if change=='wrong': answer['settingsForecast']['settingsRevision']='"'+'b'*64+'"'
    right, wrong=c.closed_release(group,url,left,answer)
    # The number of the settings is held against the other answers of the same moment, so these are given to the comparison as well.
    pages={url.removesuffix('/job_model1/results'):dict(items=[dict(id='job_model1')]),url:answer,
           url.replace('/results','/routing-forecast'):data['compare'][path.replace('/results','/routing-forecast')]}
    with tempfile.TemporaryDirectory() as folder:
        for i,body in enumerate(pages.values()):
            Path(folder,str(i)).write_text(json.dumps(body)); Path(folder,f'{i}.status').write_text('200')
        apart=list(c.one_moment(Path(folder),list(pages)))
    return not wrong and not apart and not c.unnamed(group,url,left,right)
print(json.dumps([accepted(k) for k in ('none','move','omit','wrong')]))
`,
          ],
          { cwd: resolve('..'), encoding: 'utf8' },
        ),
      );
    }, 15000);
    it('현재 응답을 받고 0.7로 잘못 바꾼 기준을 거절한다', () =>
      expect(accepted.slice(0, 2)).toEqual([true, false]));
    it('V41 새 위치의 기준과 수치가 통째로 빠지면 대조가 거절한다', () =>
      expect(accepted[2]).toBe(false),
    );
    it('V42 예상량과 다른 설정 번호도 형식만으로 대조를 통과하지 않는다', () =>
      expect(accepted[3]).toBe(false),
    );
  });
}

// 새 화면의 첫 관찰자가 앞서 시작한 조회를 함께 기다리는 순서다.
async function openedAfterRequest() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const key = ['inspections', 'p', 'available', 'history'];
  const old = until<{ items: string[]; unreadable: string[] }>();
  const before = client.fetchQuery({ queryKey: key, queryFn: () => old.promise });
  const later = { items: ['new'], unreadable: [] };
  const observer = new QueryObserver(client, { queryKey: key, queryFn: async () => later });
  const stop = observer.subscribe(() => {});
  old.finish({ items: [], unreadable: [] });
  await before;
  const result = observer.getCurrentResult();
  probe.history = result;
  let shown: unknown;
  function List() {
    shown = useWaitingQuery({ queryKey: key, queryFn: async () => later }).data;
    return null;
  }
  try {
    html(client, <List />);
  } finally {
    probe.history = null;
    stop();
    client.clear();
  }
  return { shown, after: result.isFetchedAfterMount };
}
it('먼저 시작한 조회도 새 화면에서는 연 뒤에 받은 것으로 친다', async () => {
  expect((await openedAfterRequest()).after).toBe(true);
});
it('V43 연 뒤 새 검사가 있는 목록을 읽을 때까지 열기 전 조회의 빈 답을 쓰지 않는다', async () => {
  expect((await openedAfterRequest()).shown).not.toEqual({ items: [], unreadable: [] });
});

function twoStandings() {
  const client = cache();
  const p = { ...project(), normalLabelRequired: true, normalLabel: null };
  const shown = { ...item, evaluationRequired: null, modelUse: null } as unknown as ModelListItem;
  client.setQueryData(['models', 'p'], { items: [shown], activeModelId: 'm' });
  client.setQueryData(['project', 'p'], p);
  client.setQueryData(routingForecastKey('p', 'm'), {
    held: true,
    holdReason: 'normal_label_required',
    modelId: 'm',
    modelUse: null,
  });
  return [
    html(client, <OperatingState project={p} modelId="m" item={shown} />),
    html(client, <ModelNote project={p} part="name" />),
  ];
}
it('양품 이름표 필요를 아는 제목은 운영 중 옆에 확인 필요를 붙인다', () => {
  const [title, note] = twoStandings();
  expect(title).toContain('운영 중 · 확인 필요');
  expect(note).toContain('운영 중');
});
it('V44 같은 프로젝트의 모델 안내도 이름표 보류 옆에 초록을 남기지 않는다', () => {
  expect(twoStandings()[1]).not.toContain('pill ok');
});

if (process.env.PAGE_READ_HTTP) {
  describe('보류한 합격 후보가 있는 재평가 보고서', () => {
    let rows: [string, string | number][] = [];
    beforeAll(async () => {
      const { execFileSync } = await import('node:child_process');
      rows = JSON.parse(
        execFileSync(
          (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
          [
            '-c',
            `
import json
from datetime import timezone
from types import SimpleNamespace
from backend.api.v2 import report_tables as r, evaluation_orientation
scores=dict(total=8,review=2,defects=3,goods=5,missed=1,falseRejects=0,
            photos=[dict(verdict=v) for v in ['REVIEW']*2+['OK']*5+['NG']])
entry=dict(evaluations=[dict(id='e',metrics=scores)])
result=dict(split='test',currentEvaluation=dict(id='e',evaluated=8,evaluatedAt='2026-12-30T00:00:00Z',metrics=dict(scores,review=7)))
r.model_rows=lambda *_:(result,{},entry,dict(automaticPassSuspended=True),[],True)
r.local_timestamp=lambda *_:'2026-12-30 10:00:00'
r.report_first_page.in_zone=lambda *_:'2026-12-30'
r.report_person=lambda *_:None
r.display_zone=lambda *_:timezone.utc
r.header=lambda *a,**kw:SimpleNamespace(rows=[])
r.store.metadata=lambda *_:({}, {})
r.report_first_page.since_training=lambda *_:{'word':''}
r.report_cover.model_cover=lambda **kw:SimpleNamespace()
evaluation_orientation.training=lambda *_:None
rows=r.make_model(None,dict(task='classification'),'m',1000)[0].rows
print(json.dumps(rows))
`,
          ],
          { cwd: resolve('..'), encoding: 'utf8' },
        ),
      );
    }, 15000);
    it('보고서가 재평가 8장을 읽는다', () => expect(rows).toContainEqual(['시험 사진', 8]));
    it('V38 보고서에서 보류한 합격 후보를 더한 전체의 이름이 재검은 아니다', () =>
      expect(rows).not.toContainEqual(['재검', 7]));
  });
}

// 다섯 번째 검토. 먼저 저장한 한 장의 응답에 목록 전체의 집계도 실린다.
async function twoPhotos() {
  const client = cache();
  const key = ['dataset', 'p'];
  const annotation = { reviewed: true, revision: 1, boxes: [] };
  const data = {
    kind: 'detection',
    annotations: { a: annotation, b: annotation },
    readiness: { reviewed: 2 },
  };
  const sent = until<void>(),
    release = until<void>();
  const local = {
    ...api,
    saveAnnotation: async () => {
      sent.finish();
      await release.promise;
      return { annotation, readiness: { reviewed: 1 } };
    },
  } as unknown as Api;
  let save!: ReturnType<typeof useSaveAnnotation>;
  function Reader() {
    save = useSaveAnnotation('p');
    return null;
  }
  html(
    client,
    <ApiProvider api={local}>
      <Reader />
    </ApiProvider>,
  );
  const saving = save.mutateAsync({
    photo: { id: 'a', file: 'a', url: '' },
    annotation: { ...annotation, revision: 0 },
    onLate: () => {},
  });
  await sent.promise;
  // 다른 창에서 b도 저장한 뒤 새로 읽었다. a의 번호는 그대로다.
  await client.fetchQuery({ queryKey: key, queryFn: async () => data });
  release.finish();
  await saving;
  return {
    data: client.getQueryData<typeof data>(key),
    invalidated: client.getQueryState(key)?.isInvalidated,
  };
}
it('확인된 두 장은 모두 목록에 남는다', async () =>
  expect(Object.keys((await twoPhotos()).data!.annotations)).toEqual(['a', 'b']));
it('V45 먼저 보낸 박스 저장의 응답이 뒤에 확인한 다른 사진의 수를 빼지 않는다', async () => {
  const { data, invalidated } = await twoPhotos();
  expect(invalidated || data?.readiness.reviewed === 2).toBe(true);
});

function candidate() {
  const client = cache();
  const model = {
    ...item,
    modelUse: oldAnswer.modelUse,
    evaluationRequired: null,
  } as unknown as ModelListItem;
  const p = { ...project(), activeModelId: 'another' };
  client.setQueryData(routingForecastKey('p', 'm'), {
    ...oldAnswer,
    held: true,
    regionHold: 'inspection_region_hidden',
  });
  const at = (where: Project) =>
    html(client, <ModelStanding project={where} modelId="m" item={model} operating={false} />);
  return [at(p), at({ ...p, activeModelId: null })];
}
it('같은 후보의 개별 결과에 가림 보류가 있다', () => expect(candidate()[1]).toContain('확인 필요'));
it('V46 같은 모델의 가림 보류를 이미 읽었으면 후보 행에 초록 통과가 없다', () =>
  expect(candidate()[0]).not.toContain('pill ok'));

const samplePreview = {
  task: 'classification',
  normalLabels: ['양품'],
  defectThreshold: null,
  currentDefectThreshold: null,
  currentThreshold: 1,
  photos: [
    { predicted: '양품', score: 1, defective: false },
    { predicted: '불량', score: 1, defective: true },
    { predicted: '불량', score: 0.9, defective: true },
  ],
} as unknown as Parameters<typeof countOutcomes>[0];
it('분류 기준 1에서 확신도 1의 양품은 보류하고 불량은 모델이 거른다', () => {
  expect(countOutcomes(samplePreview, 1, false)).toMatchObject({ reviewGood: 0, reviewDefect: 1 });
  expect(countOutcomes(samplePreview, 1, true)).toMatchObject({ reviewGood: 1, reviewDefect: 1 });
});
it('V47 기준 미리 보기는 보류한 양품까지 더한 수를 재검이라고 부르지 않는다', () => {
  const counts = countOutcomes(samplePreview, 1, true);
  expect(evalCharts.lockNote(counts.review, counts.total)).not.toContain('재검은 2장');
});

async function beforeSwitch() {
  const client = cache();
  const key = ['access', 'p', 'label-checks-waiting', true];
  const before = until<{ labels: number; imported: number }>();
  openPage(client, 'before');
  const earlier = client.fetchQuery({ queryKey: key, queryFn: () => before.promise });
  openPage(client, 'settings');
  const observer = new QueryObserver(client, {
    queryKey: key,
    queryFn: async () => ({ labels: 2, imported: 0 }),
  });
  const stop = observer.subscribe(() => {});
  before.finish({ labels: 0, imported: 0 });
  await earlier;
  const local = {
    ...api,
    labelQuality: { checksWaiting: async () => ({ labels: 2, imported: 0 }) },
  } as unknown as Api;
  probe.history = observer.getCurrentResult();
  try {
    return html(
      client,
      <ApiProvider api={local}>
        <LabelChecksWaiting id="p" on open />
      </ApiProvider>,
    );
  } finally {
    probe.history = null;
    stop();
    client.clear();
  }
}
it('V48 열기 전 0개라는 답으로 두 사람 확인을 끌 때 기다리는 이름표가 없다고 하지 않는다', async () => {
  expect(await beforeSwitch()).not.toContain('기다리는 이름표가 없습니다');
});

// 화면과 같은 effect만 실행한다. 결과를 다시 읽는 중에 다른 창에서 최신 평가를 읽은 경우다.
async function resultsInFlight() {
  const client = cache();
  const key = ['results', 'p'];
  client.setQueryData(key, 'cached');
  const older = until<string>();
  let count = 0;
  const obs = new QueryObserver(client, {
    queryKey: key,
    staleTime: 0,
    queryFn: () => (++count === 1 ? older.promise : Promise.resolve('new')),
  });
  const stop = obs.subscribe(() => {});
  const first = client.getQueryCache().find({ queryKey: key })!.promise;
  const draw = (id: string) => {
    client.setQueryData(['project', 'p'], { ...project(), settingsRevision: '1' });
    client.setQueryData(['reevaluations', 'p', 'm'], [{ id }]);
    probe.effects = [];
    try {
      html(client, <OperatingState project={project()} modelId="m" item={item} />);
      for (const effect of probe.effects) effect();
    } finally {
      probe.effects = null;
    }
  };
  try {
    draw('prior');
    draw('latest');
    const invalidated = client.getQueryState(key)?.isInvalidated;
    older.finish('old');
    await first?.catch(() => undefined);
    await client
      .getQueryCache()
      .find({ queryKey: key })
      ?.promise?.catch(() => undefined);
    return { invalidated, count, value: client.getQueryData(key) };
  } finally {
    stop();
    client.clear();
  }
}
it('새 평가를 알면 결과를 무효로 표시한다', async () =>
  expect((await resultsInFlight()).invalidated).toBe(true));
it('V49 앞선 결과 조회가 진행 중에 다른 창의 최신 평가를 알아도 이전 결과로 끝나지 않는다', async () => {
  expect((await resultsInFlight()).value).not.toBe('old');
});

it('V50 합계만 있는 비교 행을 모델이 확신하지 못한 수의 최솟값으로 쓰지 않는다', () => {
  const rows = orderComparison([row('known', 7, { modelReview: 4, heldPasses: 3 }), b], none);
  expect(comparisonConclusion(rows, none, (id) => id, null)).not.toContain(
    '확신하지 못한 사진은 ‘b’에서 3장',
  );
});
it('V51 분류 판정 기준의 안내가 같은 확신도의 불합격도 설명한다', () => {
  const guide = [evalCharts.direction.higher, evalCharts.lockNote(2, 3)].join(' ');
  expect(guide).toMatch(/불합격/);
});

it('V52 두 사람 확인 때 모든 불합격이 표본이라는 문장에 비운영 검사 예외가 있다', () => {
  const manual = readFileSync(
    resolve(import.meta.dirname, '../../docs/manual/auto-pass.md'),
    'utf8',
  );
  const note = manual.split('### 보류 중의 판정 경로')[1]!.split('\n##')[0]!;
  expect(note.split('\n').find((line) => line.startsWith('| 불합격 후보 중 확인 표본'))).toMatch(
    /비운영 검사|운영 검사에서만|운영 모델로 검사/,
  );
});
it('두 창의 승인 시계가 독립적이고 399ms의 키·포인터는 모두 거절된다', () => {
  let t = 0;
  const first = new ConfirmGate(400, () => t);
  const next = new ConfirmGate(400, () => t);
  first.show('same');
  t = 399;
  expect(first.press('Enter', false, 'same').ok).toBe(false);
  first.release('Enter');
  expect(first.point('same').ok).toBe(false);
  expect(first.point('same').ok).toBe(false);
  t = 400;
  next.show('same');
  expect(first.point('same').ok).toBe(true);
  expect(next.press('Space', false, 'same').ok).toBe(false);
  next.release('Space');
  next.hide();
  t = 1000;
  next.show('same');
  expect(next.point('same').ok).toBe(false);
});

if (process.env.PAGE_READ_HTTP) {
  describe('합성 모델 보고서의 표지 안에서 이름을 대조한다', () => {
    let chart: number;
    beforeAll(async () => {
      const { execFileSync } = await import('node:child_process');
      const [detail, total] = JSON.parse(
        execFileSync(
          (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
          [
            '-c',
            `
import json
from backend.api.v2.report_sample import model_tables
cover=model_tables().cover
print(json.dumps([cover.kpis[1].detail,sum(n for bar in cover.charts[0].bars for word,n,_ in bar.segments if word=="재검")]))
`,
          ],
          { cwd: resolve('..'), encoding: 'utf8' },
        ),
      ) as [string, number];
      expect(detail).toContain('재검 8 + 보류한 합격 후보 53');
      chart = total;
      console.log('chart named', chart);
    }, 15000);
    it('V54 평가 표지 막대의 재검이 합계 61장을 뜻하지 않는다', () => expect(chart).not.toBe(61));
  });
}

it('검사 목록에서 열기 전 빈 합격 쪽과 함께 읽은 불합격 행은 보인다', async () => {
  const client = cache();
  openPage(client, 'before');
  for (const verdict of ['REVIEW', 'NG', 'OK']) {
    const items = verdict === 'NG' ? [{ id: 3, verdict, decision: null }] : [];
    await client.fetchQuery({
      queryKey: [...keys.inspectionRows('p', 'r', verdict), 'id', true],
      queryFn: async () => ({
        pages: [{ items, total: items.length, nextCursor: null }],
        pageParams: [0],
      }),
    });
  }
  openPage(client, 'run');
  function Rows() {
    const result = useRunRows(
      'p',
      {
        id: 'r',
        mode: 'inspection',
        processed: 1,
        handledCount: 0,
        reviewCount: 0,
      } as InspectionRun,
      'all',
    );
    return <b>{result.loading ? '읽는 중' : result.rows.map((r) => r.id).join(',')}</b>;
  }
  expect(html(client, <Rows />)).toBe('<b>3</b>');
});

it('V55 도우미의 비교도 기록한 재검 2장과 보류한 합격 후보 5장을 모두 말한다', () => {
  const old = row('a', 7, { recordedReview: 2, heldPasses: 5 });
  expect(comparison([compact(old), compact(b)])[1]).toContain('재검 2 + 보류한 합격 후보 5');
});

// 이어 받기의 첫 쪽과 끝 쪽 사이에 다른 창에서 같은 수의 사진을 교체했다.
// 첫 쪽의 끝 사진과 커서는 그대로여서, 과거의 끝 쪽도 같은 목록에 붙는다.
async function duplicateAfterRead() {
  const client = cache();
  trackReads(client.getQueryCache());
  const key = ['dataset', 'p'];
  const tail = ['datasetMore', 'p', 'name:a'];
  const head = (copies: number) =>
    ({
      kind: 'detection',
      duplicateCount: copies,
      photos: [{ id: 'a' }],
      annotations: {},
      more: { cursor: 'name:a', total: 2, fresh: 1 },
      readiness: { reviewed: 1 },
    }) as unknown as DetectionDataset;
  const old = until<DatasetPage>();
  try {
    await client.fetchQuery({ queryKey: key, queryFn: () => head(0) });
    const fetching = client.fetchQuery({ queryKey: tail, queryFn: () => old.promise });
    await client.fetchQuery({ queryKey: key, staleTime: 0, queryFn: () => head(1) });
    old.finish({
      dataset: {
        kind: 'detection',
        photos: [{ id: 'b' }],
        annotations: {},
        duplicateCount: 0,
        readiness: { reviewed: 0 },
      },
      total: 2,
      next: null,
    } as unknown as DatasetPage);
    const page = await fetching;
    extendRead<DetectionDataset>(client, key, tail, (value, latest) =>
      appendPage(value, 'name:a', page, latest),
    );
    return client.getQueryData<DetectionDataset>(key)!;
  } finally {
    client.clear();
  }
}
it('이어 받기보다 새 첫 쪽의 확인 수를 보존한다', async () =>
  expect((await duplicateAfterRead()).readiness?.reviewed).toBe(1));
it.fails('V62 앞서 물은 마지막 쪽의 중복 수 0으로 새 목록의 중복 1장을 숨기지 않는다', async () =>
  expect((await duplicateAfterRead()).duplicateCount).toBe(1),
);

// 복귀 직전에 읽기 시작한 본문 한 건. 각 응답은 한 차례씩 걸린다.
// 첫 본문을 받은 직후 복귀 때 요청한 이력이 도착하고 두 번째 본문은 그 다음 차례에 도착한다.
async function bodyOnReturn() {
  const client = cache();
  trackReads(client.getQueryCache());
  const key = ['results', 'p'];
  const history = ['reevaluations', 'p', 'm'];
  const before = until<string>(),
    after = until<string>();
  const local = {
    ...api,
    routingForecast: async () => ({}),
    evaluations: { list: async () => [] },
  } as unknown as Api;
  const draw = () => {
    probe.effects = [];
    try {
      html(
        client,
        <ApiProvider api={local}>
          <OperatingState project={project()} modelId="m" item={item} />
        </ApiProvider>,
      );
      for (const effect of probe.effects) effect();
    } finally {
      probe.effects = null;
    }
  };
  const read = (id: string) =>
    client.fetchQuery({ queryKey: history, queryFn: () => [{ id }], staleTime: 0 });
  await client.fetchQuery({
    queryKey: ['project', 'p'],
    queryFn: () => ({ ...project(), settingsRevision: '1' }),
  });
  await read('first');
  await client.fetchQuery({ queryKey: key, queryFn: () => 'first' });
  let calls = 0;
  const body = new QueryObserver(client, {
    queryKey: key,
    staleTime: Infinity,
    queryFn: () => (++calls === 1 ? before : after).promise,
  });
  const stop = body.subscribe(() => {});
  const was = focusManager.isFocused();
  const clean: Array<() => void> = [];
  try {
    probe.focus = [];
    draw();
    for (const effect of probe.focus as React.EffectCallback[]) {
      const cleanup = effect();
      if (cleanup) clean.push(cleanup);
    }
    probe.focus = null;
    const prior = body.refetch();
    focusManager.setFocused(false);
    focusManager.setFocused(true);
    await new Promise((done) => setTimeout(done, 20));
    before.finish('first');
    // 복귀 때 따로 요청했다면 새 본문도 같은 한 차례 안에 도착한다.
    if (calls > 1) after.finish('second');
    await prior;
    if (calls > 1) await client.getQueryCache().find({ queryKey: key })?.promise;
    await read('second');
    draw();
    const atOne = body.getCurrentResult().data;
    after.finish('second');
    await client.getQueryCache().find({ queryKey: key })?.promise;
    return { atOne, final: client.getQueryData(key), subscribed: clean.length, calls };
  } finally {
    probe.focus = null;
    for (const undo of clean) undo();
    focusManager.setFocused(was);
    stop();
    client.clear();
  }
}
it('복귀 전 본문과 복귀 때의 새 이력이 엇갈려도 다음 답에는 새 본문이다', async () => {
  const state = await bodyOnReturn();
  expect(state.subscribed).toBeGreaterThan(0);
  expect(state.calls).toBeGreaterThanOrEqual(2);
  expect(state.final).toBe('second');
});
it.fails('V63 복귀 전부터 오는 본문이 있어도 복귀 뒤 한 응답 안에 새 본문으로 바뀐다', async () =>
  expect((await bodyOnReturn()).atOne).toBe('second'),
);

function switchApproval(withPercent: boolean) {
  const previousSettings = {
    secondCheckPercent: 100,
    secondCheckBlind: false,
    partCheckAllowed: true,
  };
  const requestedSettings = {
    secondCheckBlind: true,
    ...(withPercent ? { secondCheckPercent: 100 } : {}),
  };
  return settingsChange({
    tool: 'review_settings',
    target: {
      previousSettings,
      requestedSettings,
      nextSettings: { ...previousSettings, ...requestedSettings },
      waitingChecks: { labels: 0, inspections: 0 },
      checkChange: { added: 0, unreadable: 0, lines: 0 },
      otherSamplePercent: 10,
    },
  } as unknown as ApprovalItem);
}
it('도우미가 비율을 함께 보낸 가림 변경을 표시한다', () =>
  expect(switchApproval(true)?.join(' ')).toContain('첫 확인자의 이름과 의견 표시 안 함'));
it.fails('V65 도우미가 비율을 그대로 둔 가림 변경도 승인 카드에 표시한다', () =>
  expect(switchApproval(false)).toEqual(switchApproval(true)),
);
