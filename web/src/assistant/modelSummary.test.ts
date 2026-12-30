import { describe, expect, it } from 'vitest';
import { describeStep } from './describe';
import { emptyTimeline, foldEvents, type StepItem } from './timeline';
import { call, ok } from './testEvents';
import { announcements } from './announce';
import { screenPath } from './sync';

const summary = (result: Record<string, unknown>) => {
  const timeline = foldEvents(emptyTimeline(), [
    call('model_results'),
    ok('model_results', result),
  ]);
  return describeStep(timeline.items[0] as StepItem, timeline);
};

const comparison = (models: unknown[], extra: Record<string, unknown> = {}) => {
  const timeline = foldEvents(emptyTimeline(), [
    call('compare_models'),
    {
      ...ok('compare_models', { total: 8, split: 'test', models, ...extra }),
      displayNames: { job_100001: '표면 1' },
    },
  ]);
  const step = timeline.items[0] as StepItem;
  return { ...describeStep(step, timeline), path: screenPath('demo', 'operate/model', step) };
};

it('비교한 모델만 다시 선택하고 시험 사진 사용과 정답 차이를 알린다', () => {
  const card = comparison(
    [
      { modelId: 'job_100001', total: 8, wrong: 4, review: 8 },
      { modelId: 'job_100003', total: 8, wrong: null, review: 1 },
    ],
    { rankingAllowed: false, differentLabelPhotos: 2 },
  );
  expect(card.path).toBe('/p/demo/operate/model?compare=job_100001,job_100003');
  expect(card.lines[0]).toContain('시험 사진 8장');
  expect(card.lines[1]).toContain('순위를 매기지 않습니다');
  expect(card.lines[2]).toBe('표면 1 · 오분류 4장 · 사람이 확인할 사진 8장');
  expect(card.lines[3]).toBe('이름을 확인할 수 없는 모델 · 사람이 확인할 사진 1장');
  expect(card.lines[4]).toContain('독립적인 최종 성능 근거');
  expect(card.warningLines).toEqual([1, 2, 4]);
});

it('비교 카드의 사람이 확인할 사진은 결과 화면처럼 두 부분으로 적는다 (R739)', () => {
  const card = comparison([
    { modelId: 'job_100001', total: 8, wrong: null, review: 7, modelReview: 2, heldPasses: 5 },
    { modelId: 'job_100002', total: 8, wrong: null, review: 3 },
  ]);
  expect(card.lines[1]).toBe('표면 1 · 사람이 확인할 사진 7장(재검 2 + 보류한 합격 후보 5)');
});

it('비교할 때 모델이 틀린 불량과 저장한 판정 기준에서 놓친 불량을 함께 경고한다', () => {
  const shared = { total: 8, wrong: 4, review: 8, defects: 4, missed: 0 };
  const card = comparison([
    { modelId: 'job_100001', ...shared, misclassifiedDefects: 4 },
    { modelId: 'job_100002', ...shared, misclassifiedDefects: 2, missed: 1, review: 7 },
    { modelId: 'job_100003', ...shared, misclassifiedDefects: null },
    { modelId: 'job_100004', ...shared, misclassifiedDefects: 5 },
  ]);
  expect(card.lines[1]).toContain(
    '시험 불량 사진 4장 중 불량을 양품으로 오분류 4장 · 저장한 판정 기준에서 놓친 불량 0장',
  );
  expect(card.lines[1]).toContain('모두 재검으로 보냅니다');
  expect(card.lines[2]).toContain(
    '불량을 양품으로 오분류 2장 · 저장한 판정 기준에서 놓친 불량 1장',
  );
  expect(card.lines[2]).not.toContain('모두 재검으로 보냅니다');
  for (const line of card.lines.slice(3, 5)) {
    expect(line).toContain('불량을 양품으로 오분류 미측정');
    expect(line).not.toContain('놓친 불량 0장');
  }
  expect(card.warningLines).toEqual([1, 2, 3, 4, 5]);
});

it('비교에 쓴 모델 수나 번호가 잘못되면 목록으로만 안내한다', () => {
  for (const ids of [
    ['one'],
    ['a', 'a'],
    ['a', '?b'],
    ['a', null],
    ['a', 'b', 'c', 'd', 'e', 'f'],
  ]) {
    const card = comparison(ids.map((modelId) => ({ modelId })));
    expect(card.path).toBe('/p/demo/operate/model');
    expect(card.warningLines).toEqual([0]);
  }
});

describe('도우미에 표시한 저장 평가', () => {
  it('모두 재검으로 돌렸어도 오분류를 먼저 경고하고 두 수를 함께 읽는다', () => {
    const facts = { defects: 4, total: 8, missed: 0, misclassifiedDefects: 4, split: 'test' };
    const result = summary({ evaluationFacts: facts });
    expect(result.warningLines).toEqual([0]);
    expect(result.lines[0]).toContain(
      '시험 불량 사진 4장 중 불량을 양품으로 오분류 4장 · 저장한 판정 기준에서 놓친 불량 0장',
    );
    const timeline = foldEvents(emptyTimeline(), [
      call('model_results'),
      ok('model_results', { evaluationFacts: facts }),
    ]);
    const spoken = announcements({}, timeline).messages.join(' ');
    expect(spoken).toContain(result.lines[0]);
    expect(spoken).toContain('오분류한 불량을 모두 재검으로 보냅니다.');
    expect(spoken).not.toContain('놓친 불량 없음');
    for (const errors of [-1, 5, 1.5, true]) {
      const lines = summary({ evaluationFacts: { ...facts, misclassifiedDefects: errors } }).lines;
      expect(lines.join(' ')).not.toContain('놓친 불량 0장');
    }
  });
  it('정답률을 읽기 전에 평가한 불량 사진 수와 놓친 불량을 같은 기준으로 재확인한다', () => {
    const result = summary({
      total: 4,
      correct: 2,
      split: 'val',
      usedForSelection: true,
      validationPolicy: { counts: { missed: 0 } },
      evaluationFacts: { total: 4, defects: 2, missed: 2, overcalls: 0, split: 'val' },
      mistakes: [{}, {}],
    });
    expect(result.lines[0]).toBe('검증 불량 사진 2장 중 놓친 불량 2장');
    expect(result.warningLines).toEqual([0]);
    expect(result.lines).toContain('양품 사진 2장 중 불량으로 판정한 사진 0장');
    expect(result.lines).toContain('검증 사진 4장 중 2장을 맞혔습니다.');
    expect(result.lines.join(' ')).not.toContain('%');
    expect(result.lines.join(' ')).toContain('모델 선정에 쓴 검증 사진');
  });
  it('시험과 검증을 구분하고 100장까지만 내려받은 오판정 목록도 전체 장수로 보고한다', () => {
    const result = summary({
      split: 'test',
      total: 150,
      correct: 35,
      mistakes: Array(100).fill({}),
      mistakeCount: 115,
      evaluationFacts: { defects: 125, missed: 110, total: 150, overcalls: 5, split: 'test' },
    });
    expect(result.title).toBe('시험 결과 확인');
    expect(result.lines.join(' ')).not.toContain('검증');
    expect(result.lines).toContain('시험 사진 150장 중 35장을 맞혔습니다 (23%).');
    expect(result.lines).toContain('틀린 사진 115장');
    expect(result.lines).not.toContain('틀린 사진 100장');
  });
  it('위치 놓침은 양품으로 통과시킨 사진 수와 구분하고 측정하지 않은 값은 0으로 적지 않는다', () => {
    const { lines, warningLines } = summary({
      totalPhotos: 15,
      split: 'val',
      evaluationFacts: { defects: 6, missed: 0, missedLocations: 3, total: 15, split: 'val' },
      perClass: { 점: { found: 2, missed: 3 } },
    });
    expect(lines[0]).toBe('검증 불량 사진 6장 중 놓친 불량 0장');
    expect(warningLines).toEqual([1]);
    expect(lines).toContain('불량 위치를 찾지 못한 사진 3장 (불량 사진 6장 중)');
    expect(lines.join(' ')).toContain('잘못 찾음 미측정');
    expect(lines.join(' ')).not.toContain('이름표 없는 사진');
    expect(lines.join(' ')).not.toContain('불량으로 판정한 사진 0장');
  });
  it('사진에 불량이 있다고 판단했어도 놓친 위치가 있으면 함께 읽는다', () => {
    const timeline = foldEvents(emptyTimeline(), [
      call('model_results'),
      ok('model_results', { evaluationFacts: { defects: 3, missed: 0, missedLocations: 2 } }),
    ]);
    const spoken = announcements({}, timeline).messages.join(' ');
    expect(spoken).toContain('놓친 불량 0장');
    expect(spoken).toContain('불량 위치를 찾지 못한 사진 2장');
  });
  it('불량 수나 미검 수가 빠졌거나 모순되면 미측정으로 남긴다', () => {
    for (const evaluationFacts of [
      null,
      {},
      { defects: 3 },
      { missed: 1 },
      { defects: 0, missed: 0 },
      { defects: 1, missed: 2 },
      { defects: 2, missed: -1 },
      { defects: 1.2, missed: 0 },
      { defects: 2, missed: 0, total: 1 },
    ]) {
      const result = summary({ evaluationFacts, total: 4, correct: 4 });
      expect(result.warningLines).toEqual([0]);
      const text = result.lines.join(' ');
      expect(text).toContain('놓친 불량 수를 확인하지 못했습니다');
      expect(text).not.toContain('놓친 불량 0장');
    }
  });
  it('과거 오판정 목록이 표시 한도까지 찼다면 전체 장수로 단정하지 않는다', () => {
    expect(summary({ mistakes: Array(100).fill({}) }).lines.join(' ')).toContain('100장 이상');
    expect(
      summary({ split: 'test', total: 5, correct: 6, usedForSelection: true }).lines.join(' '),
    ).not.toContain('120%');
  });
  it('한 장이 틀린 결과를 100%로 올리지 않고 과거 자료 변경도 안내한다', () => {
    const shown = summary({ split: 'test', total: 1000, correct: 999, stale: true }).lines.join(
      ' ',
    );
    expect(shown).toContain('99% 초과');
    expect(shown).not.toContain('100%');
    expect(shown).toContain('학습 후 자료가 바뀌었습니다');
    expect(summary({ split: 'test', total: 1000, correct: 1 }).lines.join(' ')).toContain(
      '1% 미만',
    );
  });
  it('사진이 적거나, 모델 선택에 썼거나, 썼는지 모르는 검증 사진이면 비율을 적지 않는다', () => {
    for (const e of [
      { split: 'test', total: 5, correct: 5, usedForSelection: false },
      { split: 'val', total: 1000, correct: 950, usedForSelection: true },
      { split: 'val', total: 1000, correct: 950 },
    ]) {
      const shown = summary(e).lines.join(' ');
      expect(shown).toContain(`${e.correct.toLocaleString('ko-KR')}장을 맞혔습니다.`);
      expect(shown).not.toContain('%');
    }
  });
});
