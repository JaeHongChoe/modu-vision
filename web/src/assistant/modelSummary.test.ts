import { describe, expect, it } from 'vitest';
import { describeStep } from './describe';
import { emptyTimeline, foldEvents, type StepItem } from './timeline';
import { call, ok } from './testEvents';
import { announcements } from './announce';

const summary = (result: Record<string, unknown>) => {
  const timeline = foldEvents(emptyTimeline(), [
    call('model_results'),
    ok('model_results', result),
  ]);
  return describeStep(timeline.items[0] as StepItem, timeline);
};

describe('도우미에 표시한 저장 평가', () => {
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
    expect(result.lines).toContain('검증 사진 4장 중 2장을 맞혔습니다 (50%).');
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
    const shown = summary({ split: 'val', total: 1000, correct: 999, stale: true }).lines.join(' ');
    expect(shown).toContain('99% 초과');
    expect(shown).not.toContain('100%');
    expect(shown).toContain('학습 후 자료가 바뀌었습니다');
    expect(summary({ split: 'test', total: 1000, correct: 1 }).lines.join(' ')).toContain(
      '1% 미만',
    );
  });
});
