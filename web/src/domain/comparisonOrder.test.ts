import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import type { CandidateValidation, ComparedCall, ComparedPhoto } from '../api/training';
import { rounds } from '../messages.rounds';
import {
  comparisonConclusion,
  fewestMarks,
  orderComparison,
  rejectsEveryGood,
} from './comparisonOrder';
import {
  failureReason,
  failureSentence,
  learnedNothingNext,
  serverSentence,
} from './trainingFailure';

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
    expect(ids(orderComparison(kinds, none, true))).toEqual(['y', 'x']);
  });

  it('동률은 함께 표시하고, 다른 동률 모델보다 적은 수만 덧붙인다', () => {
    const marks = (...rows: CandidateValidation[]) =>
      Object.fromEntries(fewestMarks(orderComparison(rows, none), none));
    expect(marks(m('a', 1, 0, 0), m('b', 0, 0, 5))).toEqual({ b: { first: 'alone' } });
    expect(marks(m('a', 0, 0, 6), m('b', 0, 0, 3))).toEqual({
      a: { first: 'tied' },
      b: { first: 'tied', tieBreak: 'work' },
    });
    expect(marks(m('a', 0, 2, 3), m('b', 0, 2, 3))).toEqual({
      a: { first: 'tied' },
      b: { first: 'tied' },
    });
    // 첫 줄의 수가 셋 중 가장 적지 않으면 최소라고 하지 않는다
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

  it('재검을 재지 않은 모델은 잰 모델 뒤에 두고, 누구도 재검이 가장 적다고 하지 않는다 (V3)', () => {
    const unknown = (id: string) => ({ ...m(id, 0, 0, 0), review: null as unknown as number });
    // 세 모델이 서로 다른 필드로 답한다: 나눈 수, 보류를 뺀 수, 합계
    const mixed = [
      m('sum', 0, 0, 4),
      m('kept', 0, 0, 9, { recordedReview: 3 }),
      m('split', 0, 0, 7, { modelReview: 2, heldPasses: 5 }),
    ];
    for (const rows of [
      [unknown('x'), ...mixed, unknown('y')],
      [...mixed, unknown('x'), unknown('y')],
    ]) {
      const sorted = orderComparison(rows, none);
      expect(ids(sorted)).toEqual(['split', 'kept', 'sum', 'x', 'y']);
      expect([...fewestMarks(sorted, none).values()].some((mark) => mark.tieBreak)).toBe(false);
      const said = comparisonConclusion(sorted, none, (id) => id, null);
      expect(said).not.toMatch(/확신하지|사람이 확인할|Infinity|null/);
    }
    // 전체만 있는 모델이 섞이면 순서를 가른 까닭일 뿐 가장 적다는 말이 아니다.
    expect(fewestMarks(orderComparison(mixed, none), none).get('split')).toEqual({
      first: 'tied',
      tieBreak: 'review',
      partial: true,
    });
  });

  it('재검을 나누지 않은 모델이 섞이면 둘 다 가진 수만 견주고 그렇다고 말한다 (V50)', () => {
    const said = (...rows: CandidateValidation[]) =>
      comparisonConclusion(orderComparison(rows, none), none, (id) => id, null);
    const split = (id: string, own: number, held: number) =>
      m(id, 0, 0, own + held, { modelReview: own, heldPasses: held });
    // 재검을 나눈 모델이 하나뿐이면 견줄 재검이 없다: 모두 가진 전체를 견준다.
    const one = said(split('a', 4, 3), m('b', 0, 0, 3));
    expect(one).toContain(
      '재검을 측정하지 않은 모델이 있어 사람이 확인할 사진 전체만 비교했습니다. 사람이 확인할 사진은 ‘b’에서 3장으로 가장 적습니다(7장, 3장).',
    );
    expect(one).not.toContain('확신하지 못한');
    // 둘 이상이면 그 모델끼리만 견주고 범위를 밝힌다. 전체만 있는 모델의 수는 넣지 않는다.
    const two = said(split('a', 4, 3), split('c', 2, 6), m('b', 0, 0, 1));
    expect(two).toContain(
      '재검은 측정한 2개 모델끼리만 비교했습니다. 이 2개 모델 중 모델이 확신하지 못한 사진은 ‘c’에서 2장으로 가장 적습니다(2장, 4장).',
    );
    expect(two).not.toContain('‘b’에서');
    // 전체도 없는 모델이 있으면 아무 말도 하지 않는다.
    const none_ = { ...m('u', 0, 0, 0), review: null as unknown as number };
    expect(said(split('a', 4, 3), split('c', 2, 6), none_)).not.toMatch(/재검|확인할|확신/);
  });

  it('보류한 합격 후보가 많은 모델을 뒤로 보내지 않는다: 확신하지 못한 사진이 적은 쪽이 앞이다 (R739)', () => {
    // 열 장씩: a는 2장 합격, 3장 재검, 5장 불합격. b는 5장 합격, 2장 재검, 3장 불합격. 합격은 모두 보류되어 사람이 본다.
    const rows = (part: (unsure: number) => Partial<CandidateValidation>) => [
      m('a', 0, 0, 5, { total: 10, ...part(3) }),
      m('b', 0, 0, 7, { total: 10, ...part(2) }),
    ];
    for (const models of [
      rows((n) => ({ modelReview: n, heldPasses: n === 3 ? 2 : 5 })),
      rows((n) => ({ recordedReview: n })),
    ]) {
      const sorted = orderComparison(models, none);
      expect(ids(sorted)).toEqual(['b', 'a']);
      expect(fewestMarks(sorted, none).get('b')).toEqual({ first: 'tied', tieBreak: 'review' });
      const said = comparisonConclusion(sorted, none, (id) => id, null);
      expect(said).toContain(
        '모델이 확신하지 못한 사진은 ‘b’에서 2장으로 가장 적습니다(2장, 3장).',
      );
      expect(said).not.toContain('사람이 확인할 사진은');
    }
    // 뺀 모델이 있으면 같은 수로 견주고 범위도 함께 적는다.
    const every = new Map([['useless', 5]]);
    const some = orderComparison(
      [m('useless', 0, 5, 0), ...rows((n) => ({ modelReview: n, heldPasses: n === 3 ? 2 : 5 }))],
      every,
    );
    expect(ids(some)).toEqual(['b', 'a', 'useless']);
    expect(comparisonConclusion(some, every, (id) => id, null)).toContain(
      '이 2개 모델 중 모델이 확신하지 못한 사진은 ‘b’에서 2장으로 가장 적습니다(2장, 3장).',
    );
  });

  it('첫 기준을 재지 않은 모델이 있으면 맨 뒤에 놓고 어느 모델도 낫다고 하지 않는다', () => {
    const rows = orderComparison(
      [m('unknown', null, 1, 0), m('a', 3, 1, 2), m('b', 1, 1, 2)],
      none,
    );
    expect(ids(rows)).toEqual(['b', 'a', 'unknown']);
    expect(fewestMarks(rows, none).size).toBe(0);
    const said = comparisonConclusion(rows, none, (id) => id, null);
    expect(said).toContain('판단할 수 없습니다');
    expect(said).not.toContain('적습니다');
    // 다른 기준의 수로 대신하지 않는다: 놓친 불량을 재지 않은 모델의 오분류는 놓친 불량이 아니다.
    const mixed = orderComparison([m('w', null, 1, 0, { wrong: 0 }), m('a', 3, 1, 2)], none);
    expect(ids(mixed)).toEqual(['a', 'w']);
    expect(fewestMarks(mixed, none).size).toBe(0);
  });

  it('빼고 견준 결론은 제외한 모델을 밝히고 문장마다 견준 범위를 적는다', () => {
    const every = new Map([['useless', 9]]);
    const said = (...rows: CandidateValidation[]) =>
      comparisonConclusion(orderComparison(rows, every), every, (id) => id, 4);
    const useless = m('useless', 0, 9, 0);
    const range = '양품을 모두 불량으로 본 ‘useless’ 모델을 제외하고 나머지 2개를 비교했습니다.';
    expect(said(useless, m('a', 1, 0, 6), m('b', 2, 0, 7))).toBe(
      `${range} 이 2개 모델 중 놓친 불량은 ‘a’에서 불량 4장 중 1장으로 가장 적습니다. 이 2개 모델 중 사람이 확인할 사진은 ‘a’에서 6장으로 가장 적습니다(6장, 7장).`,
    );
    expect(said(useless, m('a', 1, 0, 6), m('b', 1, 0, 6))).toBe(
      `${range} 놓친 불량은 이 2개 모델이 모두 불량 4장 중 1장으로 같습니다. 사람이 확인할 사진은 이 2개 모델이 모두 6장으로 같습니다.`,
    );
    expect(said(useless, m('a', 1, 0, 6), m('b', 1, 0, 5), m('c', 2, 0, 5))).toContain(
      '이 3개 모델 중 놓친 불량이 불량 4장 중 1장으로 가장 적은 모델이 둘 이상입니다.',
    );
    // 표의 모델을 모두 견주었으면 범위를 덧붙이지 않는다.
    expect(said(m('a', 1, 0, 6), m('b', 1, 0, 6))).toBe(
      '놓친 불량은 모든 모델이 불량 4장 중 1장으로 같습니다. 사람이 확인할 사진은 모두 6장으로 같습니다.',
    );
  });

  it('과검출을 일부 모델만 쟀으면 동률을 가르지 않는다', () => {
    const rows = orderComparison([m('a', 0, null, 1), m('b', 0, 2, 5)], none);
    expect([...fewestMarks(rows, none)]).toEqual([
      ['b', { first: 'tied' }],
      ['a', { first: 'tied' }],
    ]);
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

  const reason = constant('REASON');
  const photos = constant('PHOTOS');

  it('서버의 원인과 기본 할 일은 이 파일의 문장이다', () => {
    expect(reason).toBe(rounds.failure.reason);
    expect(photos).toBe(rounds.failure.next);
    // 옛 화면이나 다른 자리가 한 줄로 받아도 제품 문장이다.
    expect(serverSentence(`${reason} ${photos}`)).not.toBeNull();
  });

  it.each([
    ['ASK_FOR_FILE', true],
    ['SWITCH_ON', true],
    ['', false],
  ])('원인과 할 일을 나눈다: %s', (before, place) => {
    const next = `${before && constant(before)}${photos}`;
    const failure = { code: 'nothing_learned' as const, detail: `${reason} ${next}` };
    expect(failureReason(failure)).toBe(reason);
    expect(learnedNothingNext(failure, false)).toBe(next);
    expect(failureSentence(failure, false)).toBe(failure.detail);
    // 관리자에게는 요청하라고 하지 않는다. 시작 전 안내와 같은 말로 설치하라고 한다 (S484).
    const forAdmin = learnedNothingNext(failure, true)!;
    expect(forAdmin).not.toContain('관리자');
    expect(forAdmin.includes(rounds.scratch.ask.file_missing.admin)).toBe(
      before === 'ASK_FOR_FILE',
    );
    expect(next.includes(rounds.scratch.ask.file_missing.member)).toBe(before === 'ASK_FOR_FILE');
    if (before !== 'ASK_FOR_FILE') expect(forAdmin).toBe(next);
    // 할 일이 고급 학습을 가리키면 첫 모델이 없어도 그 입구가 보인다.
    expect(next.includes(rounds.failure.place)).toBe(place);
    // 파일 없이 시작하면 강도가 하나뿐이다 (R161).
    expect(next).not.toContain('강도');
  });

  it('할 일이 오지 않으면 기본 할 일을 보이고, 다른 실패에는 붙이지 않는다', () => {
    expect(learnedNothingNext({ code: 'nothing_learned', detail: null }, false)).toBe(photos);
    expect(learnedNothingNext({ code: 'disk_full', detail: null }, false)).toBeNull();
    // 파일이 있는데 사람이 껐으면 관리자에게 보내지 않는다 (S360).
    expect(constant('SWITCH_ON')).not.toContain('관리자');
  });
});
