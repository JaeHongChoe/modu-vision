import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderToStaticMarkup } from 'react-dom/server';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { ApiProvider, type Api, type InspectionRun, type ModelListItem } from './api';
import { listedFigures } from './domain/training';
import { DriftScreen } from './screens/field/DriftScreen';
import { useReception } from './screens/inspection/useReception';

const api = { field: {}, site: {} } as unknown as Api;
const cache = () =>
  new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } });
const draw = (client: QueryClient, body: React.ReactNode) =>
  renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={api}>
        <QueryClientProvider client={client}>{body}</QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );

describe('모델 목록의 수와 분모', () => {
  const use = { code: 'not_usable', total: 10, missed: 1, good: 8, defects: 2, review: 0 };
  const item = (metrics: object, modelUse: object, more = {}) =>
    ({ metrics, modelUse: { ...use, ...modelUse }, ...more }) as unknown as ModelListItem;
  const both = { test: { total: 10, missed: 1 }, val: { total: 10, missed: 1 } };

  it('놓친 장수가 같으면 상태를 정한 검증을 제 분모와 함께 보인다', () => {
    expect(listedFigures(item(both, { split: 'val' }))).toMatchObject({
      split: 'val',
      missed: 1,
      missedOf: 2,
      falseOf: 8,
    });
  });

  it.each([{ missedLocations: 3 }, { earlierMissed: 2 }, { wrong: 4 }])(
    '놓친 장수가 같아도 시험에만 있는 문제를 검증으로 바꾸며 숨기지 않는다: %o',
    (problem) => {
      const metrics = { test: { total: 10, missed: 0, ...problem }, val: { total: 10, missed: 0 } };
      expect(listedFigures(item(metrics, { split: 'val', missed: 0 }))).toMatchObject({
        split: 'test',
        missed: 0,
        missedOf: null,
        falseOf: null,
        ...problem,
      });
    },
  );

  it('다른 평가의 답이나 어느 평가인지 모르는 답에서 분모를 가져오지 않는다', () => {
    const unknown = listedFigures(item(both, { split: null }));
    expect(unknown).toMatchObject({ split: 'test', missed: 1, missedOf: null, falseOf: null });
    const more = { test: { total: 10, missed: 2 }, val: null };
    expect(listedFigures(item(more, { split: 'val' }))).toMatchObject({
      split: 'test',
      missed: 2,
      missedOf: null,
    });
    // 시험에서 재지 않은 수를 검증의 0장으로 채우지 않는다.
    expect(
      listedFigures(item({ test: { total: 10 }, val: null }, { split: 'val', missed: 0 })),
    ).toMatchObject({ split: 'test', missed: null });
  });

  it('같은 평가의 답이면 분모를 적는다: 시험, 검증, 재평가, 평가가 하나뿐인 이전 답', () => {
    const one = { test: { total: 10, missed: 1 }, val: null };
    expect(listedFigures(item(both, { split: 'test' }))?.missedOf).toBe(2);
    expect(listedFigures(item(one, { split: null }))?.missedOf).toBe(2);
    expect(listedFigures(item({ test: null, val: one.test }, { split: 'val' }))).toMatchObject({
      split: 'val',
      missedOf: 2,
    });
    const again = { currentEvaluation: { metrics: { total: 10, missed: 1 } } };
    expect(listedFigures(item(both, { split: 'test' }, again))).toMatchObject({
      split: 'again',
      missedOf: 2,
    });
  });
});

describe('실시간 검사의 수신 상태', () => {
  function Reception() {
    const run = { id: 'r', state: 'running', watch: {} } as InspectionRun;
    return <span>{useReception('p', [run]).of('r')}</span>;
  }
  it.each([
    ['running', false, 'receiving'],
    ['running', true, 'silent'],
    ['paused', false, 'checking'],
    ['stopped', false, 'checking'],
  ])('목록은 실행 중이고 운영 상태는 %s, 간격 초과 %s이면 %s이다', (state, inputStopped, said) => {
    const client = cache();
    client.setQueryData(['operations-status', 'p'], {
      watches: [{ id: 'r', state, inputStopped }],
    });
    expect(draw(client, <Reception />)).toBe(`<span>${said}</span>`);
  });
});

describe('변화 감지의 빈 기간', () => {
  const screen = (otherModels: number | null, activeModelId: string | null, project = true) => {
    const client = cache();
    if (project)
      client.setQueryData(['project', 'p'], {
        id: 'p',
        name: '점검',
        task: 'goodbad',
        activeModelId,
        latestModelId: 'm',
      });
    client.setQueryData(['driftWatch', 'p'], {
      modelId: activeModelId,
      state: activeModelId ? 'collecting' : 'no_model',
      photos: 0,
      window: 200,
      required: 100,
      hold: null,
      settings: { holdAt: 'severe' },
      history: [],
      measures: [],
    });
    client.setQueryData(['drift', 'p', 30], {
      activeModelId,
      generatedAt: '2026-12-30T00:00:00Z',
      timeZone: 'UTC',
      thresholds: {},
      days: [
        {
          day: '2026-12-30',
          status: 'unknown',
          volume: 0,
          otherModels,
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
        },
      ],
    });
    return draw(client, <DriftScreen id="p" />);
  };

  it('이전 모델의 장수를 아직 세지 못했으면 검사한 기록이 없다고 하지 않는다', () => {
    const uncounted = screen(null, 'm');
    expect(uncounted).not.toContain('검사한 기록이 없습니다');
    expect(uncounted).toContain('이전 모델이 판정한 사진 수는 아직 확인하지 못했습니다.');
    expect(screen(0, 'm')).toContain('최근 30일 동안 검사한 기록이 없습니다');
  });

  it('이전 모델만 판정했으면 큰 수가 현재 모델의 것임을 밝힌다', () => {
    expect(screen(1001, 'm')).toContain('현재 모델 0장 검사');
  });

  it('운영 모델이 없다는 말은 프로젝트를 읽은 뒤에 한다', () => {
    expect(screen(0, null)).toContain('운영 모델이 아직 없습니다');
    expect(screen(0, null, false)).not.toContain('운영 모델이 아직 없습니다');
  });
});
