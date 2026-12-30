import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { headingIds, parseMarkdown } from './screens/help/markdown';
import { release } from './messages.release';
import { regionHold, regionSpeaksFor } from './messages.region';
import { evidence } from './messages.evidence';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';
import type * as ReactModule from 'react';
import type { InspectionRow, InspectionRun } from './api';
import { SecondCheckState, tellsSecondCheck } from './screens/inspection/SecondCheckNotice';
import { settings, queue, claim } from './messages.access';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { ApiProvider, type Api, type ModelListItem } from './api';
import type { CandidateValidation } from './api/training';
import {
  comparisonConclusion,
  fewestMarks,
  orderComparison,
  rejectsEveryGood,
} from './domain/comparisonOrder';
import { listedFigures } from './domain/training';
import { runStateText } from './domain/inspection';
import { useReception } from './screens/inspection/useReception';
import { DriftScreen } from './screens/field/DriftScreen';
import { startChecks } from './messages.startChecks';
import { yieldRange } from './domain/trends';
import { trendLines } from './assistant/trendSummary';
import { evaluation } from './messages.evaluation';

// 브라우저용 저장소가 서버용 값을 따로 주지 않으면 지금 값을 읽습니다.
vi.mock('react', async (load) => {
  const react = await load<typeof ReactModule>();
  return {
    ...react,
    useSyncExternalStore: <T,>(
      _subscribe: (onStoreChange: () => void) => () => void,
      getSnapshot: () => T,
      getServerSnapshot?: () => T,
    ) => (getServerSnapshot ?? getSnapshot)(),
  };
});

it('첫 불합격도 검사자의 설정 권한과 관계없이 확인 대기라고 알린다', () => {
  const run = {} as InspectionRun;
  const row = { decision: 'NG', secondCheck: 'pending' } as InspectionRow;
  expect(tellsSecondCheck(run, row, true)).toBe(true);
  expect(tellsSecondCheck(run, row, false)).toBe(true);
  expect(tellsSecondCheck(run, { ...row, secondCheck: null }, true)).toBe(false);
  const text = renderToStaticMarkup(
    <SecondCheckState outcome={row.secondCheck} basis={null} own={false} me="" row={row} />,
  );
  expect(text).toContain('두 사람 확인 대기');
  expect(text).toContain('다른 사람이 확인합니다');
});

it('두 사람 확인으로 새로 재검이 되는 건수와 이미 재검이었던 건수를 구분한다', () => {
  const counts = { ended: 0, waiting: 1, fallen: 0, passFolder: null, notices: 0 };
  expect(settings.second.raise(counts)).toContain('이미 재검인 판정');
  expect(settings.second.raise({ ...counts, ended: 1 })).not.toContain('이미 재검인 판정');
  expect(settings.second.raise({ ...counts, waiting: 0 })).toContain('재검이 되는 합격은 없습니다');
});

const score = (modelId: string, missed: number | null, falseRejects: number, review: number) =>
  ({
    modelId,
    total: 10,
    defects: 5,
    missed,
    falseRejects,
    review,
    wrong: missed,
    msPerPhoto: null,
    sizeBytes: 1,
  }) as CandidateValidation;
const name = (id: string) => id;
const rows = [score('a', 1, 0, 6), score('b', 1, 0, 6), score('c', 0, 5, 0)];
const excluded = rejectsEveryGood(rows, null, 10);
const ordered = orderComparison(rows, excluded);

it('비교표는 양품을 전부 불합격으로 본 모델을 뒤로 보내며 최소 표시를 하지 않는다', () => {
  expect([...excluded]).toEqual([['c', 5]]);
  expect(ordered.map((nameOf) => nameOf.modelId)).toEqual(['a', 'b', 'c']);
  expect(fewestMarks(ordered, excluded).size).toBe(0);
});

it.fails(
  'N1 비교 결론에서 세 번째 모델과 다른 두 모델의 수를 모든 모델의 수라고 쓰지 않는다',
  () => {
    expect(comparisonConclusion(ordered, excluded, name, 5)).not.toContain('모든 모델이');
  },
);

it('양불 검사의 오분류가 0이어도 놓친 불량을 모르면 순위를 매기지 않는다', () => {
  const unknown = [{ ...score('a', null, 1, 4), wrong: 0 }, score('b', 1, 0, 6)];
  expect(comparisonConclusion(unknown, new Map(), name, null)).toContain('판단할 수 없습니다');
  expect(fewestMarks(unknown, new Map()).size).toBe(0);
  expect(comparisonConclusion(unknown, new Map(), name, null, true)).toContain('오분류');
});

it('검증의 놓친 불량과 분모를 함께 가져오고 미측정 과검출은 비워 둔다', () => {
  const item = {
    metrics: { test: { total: 1001, missed: 0, falseRejects: 0 }, val: null },
    modelUse: { split: 'val', total: 8, missed: 1, good: 5, defects: 3, review: 1 },
  } as unknown as ModelListItem;
  expect(listedFigures(item)).toMatchObject({
    split: 'val',
    total: 8,
    missed: 1,
    missedOf: 3,
    falseOf: 5,
    falseRejects: null,
    review: 1,
  });
});

const client = () =>
  new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: false } } });
const api = { field: {}, site: {} } as unknown as Api;
function Reception() {
  const run = { state: 'running', watch: {} } as InspectionRun;
  return <span>{runStateText(run, useReception('p', [run]).of('r'))}</span>;
}

function status(state: string, inputStopped: boolean) {
  const q = client();
  q.setQueryData(['operations-status', 'p'], { watches: [{ id: 'r', state, inputStopped }] });
  return renderToStaticMarkup(
    <ApiProvider api={api}>
      <QueryClientProvider client={q}>
        <Reception />
      </QueryClientProvider>
    </ApiProvider>,
  );
}

it('실시간 검사에서 예상 간격을 넘긴 경우와 정상 수신이 구분된다', () => {
  expect(status('running', true)).toContain('사진 없음');
  expect(status('running', false)).toContain('받는 중');
});

it.fails('N2 검사 목록이 갱신되기 전에도 서버가 멈춤을 알린 입력은 받는 중이 아니다', () => {
  expect(status('stopped', false)).not.toContain('받는 중');
});

function drift(previous: number, active: string | null = 'new', heldDay = false) {
  const q = client();
  q.setQueryData(['project', 'p'], {
    id: 'p',
    name: '점검',
    activeModelId: 'new',
    latestModelId: 'new',
    task: 'goodbad',
  });
  q.setQueryData(['driftWatch', 'p'], {
    modelId: 'new',
    state: 'held',
    photos: 200,
    window: 200,
    level: 2,
    hold: null,
    settings: { holdAt: 'severe' },
    history: [],
    measures: [],
  });
  q.setQueryData(['drift', 'p', 30], {
    activeModelId: active,
    generatedAt: '2026-12-30T00:00:00Z',
    timeZone: 'UTC',
    thresholds: { reviewRate: 0.2, passToFailRate: 0.02, inputRelativeChange: 0.25, revision: 0 },
    days: [
      {
        day: '2026-12-30',
        status: 'unknown',
        volume: heldDay ? 5 : 0,
        otherModels: previous,
        verdictMix: heldDay ? { OK: 2, REVIEW: 3 } : {},
        reviewJudged: !heldDay,
        reviewRate: heldDay ? 0.6 : null,
        reviewed: heldDay ? 5 : 0,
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
  return renderToStaticMarkup(
    <MemoryRouter>
      <ApiProvider api={api}>
        <QueryClientProvider client={q}>
          <DriftScreen id="p" />
        </QueryClientProvider>
      </ApiProvider>
    </MemoryRouter>,
  );
}

it('검사 기록이 없어도 보류를 알리고 다른 모델의 보류는 옮겨 적지 않는다', () => {
  expect(drift(0)).toContain('자동 합격 보류');
  expect(drift(0, 'old')).toContain('운영 모델이 바뀌어');
  expect(drift(0, 'old')).not.toContain('자동 합격 보류');
});

const onlyPrevious = drift(1001);
const beforeDesignation = drift(0, null);
it('다른 모델의 집계만 있는 경우에도 서버가 보낸 현재 보류는 표시한다', () => {
  expect(onlyPrevious).toContain('자동 합격 보류');
  expect(drift(1001, 'new', true)).toContain('이전 모델 1,001장');
  expect(beforeDesignation).toContain('변화 감지');
});

it.fails('N3 이전 모델이 1,001장을 판정한 기간은 검사 기록이 없는 기간이 아니다', () => {
  expect(onlyPrevious).toContain('이전 모델 1,001장');
});

it.fails('N4 지정 직전의 집계가 남아 있어도 지금 지정된 모델이 없다고 단정하지 않는다', () => {
  expect(beforeDesignation).not.toContain('운영 모델이 아직 없습니다');
});

it('학습 화면은 서버가 정한 평가 최소 수 미만인 종류만 말한다', () => {
  const sample = { split: 'val' as const, defects: 1, good: 0, minimum: 5 };
  expect(startChecks.evaluationShort(sample)).toContain('양품 0장, 불량 1장');
  expect(startChecks.evaluationShort({ ...sample, defects: 5, good: 1001 })).toBe(false);
});

it('수율 폭 5%p와 그 초과, 미확정 사진만 있을 때 및 도우미의 집계를 구분한다', () => {
  expect(yieldRange(19, 0, 1)).toEqual({ yieldRate: 0.95, yieldHigh: 1 });
  expect(yieldRange(18, 0, 1).yieldRate).toBeNull();
  expect(yieldRange(0, 0, 1).yieldRate).toBeNull();
  const lines = trendLines({
    start: '2026-12-30',
    end: '2026-12-30',
    timeZone: 'UTC',
    periodDays: 1,
    uncertainRecords: 0,
    deletedPending: 0,
    totals: {
      total: 20,
      passed: 19,
      failed: 0,
      candidates: 1,
      pending: 1,
      routed: 20,
      yieldRate: 0.95,
      yieldHigh: 1,
      reviewRate: 1,
    },
  }).lines.join(' ');
  expect(lines).toContain('95');
  expect(lines).toContain('100');
});

it('보류한 날에 합격에서 불합격으로 뒤집은 수와 보류 후보를 구분한다', () => {
  expect(drift(0, 'new', true)).toContain('보류한 합격 후보에서 찾은 불량은 운영 추이에서 셉니다');
});

it('평가표의 자동 불합격 수를 모르면 0장이라고 덧붙이지 않는다', () => {
  const waiting = (waitingRejected?: number) =>
    evaluation.kpi.waitingDetail({
      photos: { total: 88 },
      selection: { records: 88 },
      load: { waiting: 75 },
      waitingRejected,
    } as Parameters<typeof evaluation.kpi.waitingDetail>[0]);
  expect(waiting()).not.toContain('자동 불합격');
  expect(waiting(13)).toContain('자동 불합격 13장 포함');
  expect(waiting(13)).toContain('확인 대기 75건');
});

it('가림 설명은 상태와 근거 양쪽에서 같은 사실만 적는다', () => {
  try {
    regionSpeaksFor(true);
    expect(evidence.reason.inspection_region_hidden).toContain('자동 합격');
  } finally {
    regionSpeaksFor(false);
  }
  const masked = '가린 곳이 있습니다. 가린 곳의 불량은 모델이 볼 수 없습니다.';
  expect(regionHold.inspection_region_hidden).toBe(masked);
  expect(evidence.summary.held.inspection_region_hidden).toBe(masked);
  expect(evidence.reason.inspection_region_hidden).toBe(masked);
});

it('평가표의 필요 부품 수는 근거가 충분한지 판단하는 데만 쓴다', () => {
  const text = evaluation.rule({
    evidence: { target: 0.05, requiredParts: 59, additionalParts: 52 },
  } as Parameters<typeof evaluation.rule>[0]);
  expect(text).toContain('59개');
  expect(text).not.toContain('자동 합격');
});

const manual = (page: string) =>
  readFileSync(join(__dirname, '../../docs/manual', page + '.md'), 'utf8');
const inspector = manual('inspector');
const details = manual('inspector-details');
const line = manual('line-connection');

it('역할 안내 여섯 쪽의 첫 길과 작업자 화면의 단추 이름을 대조한다', () => {
  const index = manual('README');
  expect(index).toContain(release.line);
  expect(index).toContain(release.automaticPass);
  for (const page of ['quality', 'administrator', 'line-connection']) {
    const source = manual(page);
    expect(index).toContain('(' + page + '.md)');
    const ids = new Set(headingIds(parseMarkdown(source)));
    const links = [
      ...source
        .split('\n')
        .slice(0, 20)
        .join('\n')
        .matchAll(/\]\(#([^)]+)\)/g),
    ];
    expect(links.length).toBeGreaterThan(10);
    for (const link of links) expect(ids.has(link[1]!), page + ' ' + link[1]).toBe(true);
  }
  expect(index).toContain('(inspector.md)');
  expect(inspector).toContain('(inspector-details.md)');
  for (const text of [
    queue.titleReview,
    queue.titleRejects,
    queue.claim,
    queue.release,
    claim.agree,
    claim.disagree,
  ])
    expect(inspector).toContain('**' + text + '**');
  expect(details).toContain('**' + queue.titleRejects + '**');
  expect(line).toContain(release.line);
});

it.fails(
  'N7 라인 요청을 거절하는 판에서 불합격 송신과 새 키 발급을 시운전 단계로 요구하지 않는다',
  () => {
    expect(line).not.toMatch(
      /이 버전은 라인에 불합격과 재검만 내보내고|새 키를 넣은 뒤 게이트웨이를 다시 시작/,
    );
  },
);

it.fails('N8 첫 불합격의 별도 목록을 보는 검사자에게 재검 수만 보인다고 하지 않는다', () => {
  expect(inspector).not.toContain('재검으로 남은 사진의 수만 보입니다');
});

it.fails('N9 시험과 검증의 총수와 놓침이 같아도 시험에 검증의 분모를 붙이지 않는다', () => {
  // 서버 사례 test_equal_totals_can_still_describe_different_evaluations와 같은 두 평가입니다.
  const item = {
    metrics: { test: { total: 10, missed: 1 }, val: { total: 10 } },
    modelUse: {
      split: 'val',
      code: 'not_usable',
      total: 10,
      missed: 1,
      good: 8,
      defects: 2,
      review: 0,
      cells: { goodRejected: 1 },
    },
  } as unknown as ModelListItem;
  const shown = listedFigures(item);
  if (shown?.split === 'test') {
    expect([null, 5]).toContain(shown.missedOf);
    expect([null, 0]).toContain(shown.falseRejects);
  }
});
