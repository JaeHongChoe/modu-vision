import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import type { CandidateValidation, ComparedCall, ComparedPhoto } from '../api/training';
import { rounds } from '../messages.rounds';
import { fewestMarks, orderComparison, rejectsEveryGood } from './comparisonOrder';
import { failureReason, serverSentence } from './trainingFailure';

const m = (
  modelId: string,
  missed: number | null,
  falseRejects: number | null,
  review: number,
  extra: Partial<CandidateValidation> = {},
): CandidateValidation => ({
  modelId,
  missed,
  falseRejects,
  review,
  wrong: null,
  msPerPhoto: null,
  sizeBytes: 1,
  total: 13,
  ...extra,
});
const photo = (id: string, defective: boolean | null, truth: string[]): ComparedPhoto => ({
  id,
  name: id,
  defective,
  truth,
  width: 1,
  height: 1,
});
const photos = [
  photo('g1', false, ['양품']),
  photo('g2', false, ['양품']),
  photo('d1', true, ['불량']),
];
const call = (
  photoId: string,
  prediction: string,
  modelVerdict: ComparedCall['modelVerdict'],
): ComparedCall => ({ photoId, prediction, modelVerdict, verdict: modelVerdict, score: 0.6 });

const none = new Map<string, number>();
const ids = (rows: CandidateValidation[]) => rows.map((r) => r.modelId);

describe('모델 비교표의 순서와 표시', () => {
  it('첫 사용자의 비교: 양품을 모두 틀린 모델이 아래로 가고 최소 표시를 받지 않는다', () => {
    // 13장 = 양품 9장 + 불량 4장. 쓸모없는 모델은 재검이 0장이라 전에는 첫 줄이었다.
    const useless = m('useless', 0, 9, 0, { defects: 4 });
    const right = m('right', 0, 0, 9, { defects: 4 });
    const every = rejectsEveryGood([useless, right], null, 13);
    expect([...every]).toEqual([['useless', 9]]);
    const rows = orderComparison([useless, right], every);
    expect(ids(rows)).toEqual(['right', 'useless']);
    expect([...fewestMarks(rows, every)]).toEqual([
      ['right', { first: 'tied', tieBreak: 'rejects' }],
    ]);
  });

  it('놓친 불량, 과검출, 재검 순서로 놓고 원래 배열은 바꾸지 않는다', () => {
    const models = [m('a', 1, 0, 0), m('b', 0, 2, 0), m('c', 0, 1, 7), m('d', 0, 1, 5)];
    expect(ids(orderComparison(models, none))).toEqual(['d', 'c', 'b', 'a']);
    expect(ids(models)).toEqual(['a', 'b', 'c', 'd']);
    // 종류 분류는 오분류가 첫 기준이다
    const kinds = [m('x', null, null, 0, { wrong: 4 }), m('y', null, null, 3, { wrong: 1 })];
    expect(ids(orderComparison(kinds, none))).toEqual(['y', 'x']);
  });

  it('동률은 함께 표시하고, 다른 동률 모델보다 적은 수만 덧붙인다', () => {
    const marks = (...rows: CandidateValidation[]) =>
      Object.fromEntries(fewestMarks(orderComparison(rows, none), none));
    expect(marks(m('a', 1, 0, 0), m('b', 0, 0, 5))).toEqual({ b: { first: 'alone' } });
    expect(marks(m('a', 0, 0, 6), m('b', 0, 0, 3))).toEqual({
      a: { first: 'tied' },
      b: { first: 'tied', tieBreak: 'review' },
    });
    expect(marks(m('a', 0, 2, 3), m('b', 0, 2, 3))).toEqual({
      a: { first: 'tied' },
      b: { first: 'tied' },
    });
    // 첫 줄의 재검이 셋 중 가장 적지 않으면 "재검 최소"라고 하지 않는다
    expect(marks(m('a', 0, 0, 5), m('b', 0, 0, 7), m('c', 0, 3, 0)).a).toEqual({ first: 'tied' });
  });

  it('양품을 모두 틀린 모델의 놓친 불량이 더 적으면 아무도 최소라고 하지 않는다', () => {
    const every = new Map([['useless', 9]]);
    const rows = orderComparison([m('useless', 0, 9, 0), m('b', 2, 0, 4), m('c', 1, 1, 4)], every);
    expect(ids(rows)).toEqual(['c', 'b', 'useless']);
    expect(fewestMarks(rows, every).size).toBe(0);
    const only = [m('useless', 0, 9, 0)];
    expect(fewestMarks(only, every).size).toBe(0);
    expect(fewestMarks([], none).size).toBe(0);
  });

  it('확신도가 낮아 재검으로 보낸 양품도 불량 이름표로 예측했으면 센다', () => {
    const low = m('low', 0, 1, 1, {
      total: 3,
      wrong: 2,
      defects: 1,
      photos: [call('g1', '불량', 'NG'), call('g2', '불량', 'REVIEW'), call('d1', '불량', 'NG')],
    });
    const held = m('held', 0, 1, 1, {
      ...low,
      modelId: 'held',
      photos: [call('g1', '불량', 'NG'), call('g2', '양품', 'REVIEW'), call('d1', '불량', 'NG')],
    });
    expect([...rejectsEveryGood([low, held], photos, 3)]).toEqual([['low', 2]]);
  });

  it('양품 수를 모르거나 양품이 없거나 판정하지 못한 사진이 있으면 단정하지 않는다', () => {
    const row = m('a', 0, 2, 0, { total: 3 });
    expect(rejectsEveryGood([row], null, 3).size).toBe(0);
    expect(rejectsEveryGood([row], photos.slice(1), 3).size).toBe(0);
    expect([...rejectsEveryGood([row], photos, 3)]).toEqual([['a', 2]]);
    expect(rejectsEveryGood([{ ...row, failed: 1 }], photos, 3).size).toBe(0);
    expect(rejectsEveryGood([m('a', 0, 0, 0, { defects: 13 })], null, 13).size).toBe(0);
    expect(rejectsEveryGood([m('a', 0, null, 0, { defects: 4 })], null, 13).size).toBe(0);
  });
});

describe('남길 회차가 없는 학습', () => {
  const source = readFileSync(
    resolve(process.cwd(), '../backend/engine/training_rounds.py'),
    'utf8',
  );
  // 파이썬 상수 하나의 문자열 조각을 이어 읽는다.
  const constant = (name: string) => {
    const block = new RegExp(`^${name} = \\(?\\s*((?:"[^"]*"\\s*)+)`, 'm').exec(source)![1]!;
    return [...block.matchAll(/"([^"]*)"/g)].map((x) => x[1]).join('');
  };

  it.each([
    ['NEXT_FROM_NOTHING', rounds.failure.nextFromNothing],
    ['NEXT_FROM_WEIGHTS', rounds.failure.nextFromWeights],
  ])('서버가 보내는 한 줄은 이 파일의 원인과 할 일이다: %s', (name, next) => {
    const sent = `${constant('REASON')} ${constant(name)}`;
    expect(sent).toBe(`${rounds.failure.reason} ${next}`);
    expect(serverSentence(sent)).toBe(sent);
    expect(failureReason({ code: 'unknown', detail: sent })).toBe(sent);
  });

  it('파일 없이 학습했으면 파일을 먼저 말하고, 꼼꼼하게는 늘 마지막에 말한다', () => {
    const { nextFromNothing: without, nextFromWeights: used } = rounds.failure;
    expect(without.indexOf('파일')).toBeLessThan(without.indexOf('사진을 늘려'));
    for (const next of [without, used])
      expect(next.indexOf('사진을 늘려')).toBeLessThan(next.indexOf('꼼꼼하게'));
    expect(used).not.toContain('파일');
  });
});
