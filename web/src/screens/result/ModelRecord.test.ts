import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import type { Reevaluation } from '../../api';
import type { ManifestEvaluation } from '../../api/generated';
import { reevaluationFromServer } from '../../api/http/evaluationHttp';
import { record } from '../../messages.record';
import { canReevaluate, summaryOf, TrainingHistoryNote } from './ModelRecord';

const run: Reevaluation = {
  id: 'r',
  modelId: 'm',
  evaluatedBy: '',
  evaluatedAt: 0,
  originalTotal: 100,
  evaluated: 99,
  excluded: 1,
  exclusions: { a: 'processing_failed' },
  coverage: 0.99,
  partial: true,
  metrics: { total: 100, missed: null, wrong: null },
};

it('최근 채점 실패와 부분 평가를 결과 머리에서 숨기지 않으며 기록을 불러오지 못하면 숫자를 단정하지 않습니다', () => {
  const model = { id: 'm', manifestDigest: 'saved' };
  const history = {
    known: true,
    changed: {
      modelId: 'm',
      running: false,
      active: true,
      count: 1,
      edited: 1,
      removed: 0,
      added: 0,
    },
    failed: false,
    changesFailed: false,
    loading: false,
    retry: () => undefined,
    latest: run,
    items: [run],
  };
  const result = renderToStaticMarkup(createElement(TrainingHistoryNote, { model, history }));
  expect(result).toContain('시험 사진 100장 중 99장 사용');
  expect(result).toContain(record.partial);
  expect(result).toContain(record.unscored);
  expect(result).not.toContain('정답 0');
  const error = renderToStaticMarkup(
    createElement(TrainingHistoryNote, {
      model,
      history: { ...history, failed: true, changesFailed: true, latest: undefined },
    }),
  );
  expect(error).toContain(record.changesFailed);
  expect(error).toContain(record.historyFailed);
  expect(error).toContain(record.retryHistory);
  expect(error).not.toContain(record.checkRecord);
  expect(error).not.toContain('학습 후 사진 1장');
  expect(error).not.toContain('99장');
});
it('채점하지 못한 사진은 분류 정답 또는 놓침 0장으로 표시하지 않는다', () => {
  expect(summaryOf(run)).toContain('채점하지 못한');
  expect(summaryOf({ ...run, exclusions: {} })).toBe('평가 결과를 확인할 수 없습니다.');
  expect(record.exclusionCounts(run.exclusions)).toBe('채점 실패 1장');
  expect(record.resultInspection(0, null, { review: 1752 })).toBe(
    '놓친 불량 0장 · 과검출 미측정 · 사람이 확인할 사진 1,752장',
  );
  expect(summaryOf({ ...run, exclusions: {}, metrics: { total: 99, wrong: 1 } })).toBe(
    '정답 98 / 99장',
  );
});

it('평가 당시의 기준은 다른 화면처럼 확률은 백분율로, 이상 점수는 점수로 적는다', () => {
  const measured = { ...run, exclusions: {}, metrics: { total: 99, wrong: 1 } };
  const limits = { passThreshold: 0.8123456789, failThreshold: 0.35 };
  expect(summaryOf({ ...measured, ...limits })).toBe(
    '정답 98 / 99장 · 평가 당시 합격으로 보는 기준 81.23% · 불합격으로 보는 기준 35%',
  );
  expect(summaryOf({ ...measured, ...limits }, true)).toBe(
    '정답 98 / 99장 · 평가 당시 합격으로 보는 기준 0.8123456789 · 불합격으로 보는 기준 0.35',
  );
  expect(summaryOf({ ...measured, passThreshold: 0.99999, failThreshold: null })).toBe(
    '정답 98 / 99장 · 평가 당시 판정 기준 99.999%',
  );
});

it('자동 학습에서 고른 뒤 시험한 후보만 재평가할 수 있다', () => {
  const candidate = {
    manifestDigest: 'saved',
    validationOnly: true,
    splitCounts: { train: 100, val: 20, test: 20 },
    metrics: { val: { total: 20 }, test: null },
  };
  expect(canReevaluate(candidate)).toBe(false);
  const selected = { ...candidate, metrics: { val: { total: 20 }, test: { total: 20 } } };
  expect(canReevaluate(selected)).toBe(true);
  expect(canReevaluate({ ...selected, legacyModel: true })).toBe(false);
  expect(summaryOf({ ...run, exclusions: {}, metrics: { total: 100, failed: 1 } })).toContain(
    '채점하지 못한',
  );
});

it('시험에 불량이 없으면 정답 수나 놓침 0장으로 바꾸지 않는다', () => {
  const s = summaryOf({
    ...run,
    exclusions: {},
    metrics: { total: 44, wrong: 22, missed: null, falseRejects: 22, review: 22 },
  });
  expect(s).toContain('놓친 불량 미측정');
  expect(s).toContain('과검출 22장');
  expect(s).toContain('사람이 확인할 사진 22장');
  expect(s).not.toContain('정답');
});

it('양품을 가릴 수 없는 평가를 시험 사진에 불량이 없는 경우와 구분한다', () => {
  const saved = (missed: boolean | null, defects: number) =>
    summaryOf(
      reevaluationFromServer({
        ...run,
        exclusions: {},
        metrics: {
          total: 1,
          missed: null,
          falseRejects: 0,
          wrong: 0,
          defects,
          photos: [{ missed }],
        },
      } as unknown as ManifestEvaluation),
    );
  expect(saved(null, 1)).toContain('다시 학습하십시오');
  expect(saved(null, 1)).not.toContain('불량 이름표를 확인');
  expect(saved(false, 0)).toContain('불량 이름표를 확인');
});
