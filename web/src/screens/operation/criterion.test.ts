import { describe, it, expect } from 'vitest';
import { criterionChange, type CriterionDraft } from './criterion';

const base: CriterionDraft = {
  revision: 'a'.repeat(64),
  reviewed: {
    rule: 'held',
    minimumDefects: 30,
    exceptionEnabled: false,
    facts: { defects: 7, missed: 0 },
  },
  count: '',
  reason: '장수 대조',
  allow: false,
};
const change = (edit: Partial<CriterionDraft>) => criterionChange({ ...base, ...edit }, 'current');

describe('최소 장수와 예외 변경', () => {
  it('표현할 수 있는 정수만 저장하며 변경할 값이나 사유가 없으면 보내지 않는다', () => {
    for (const count of [
      '',
      '30',
      '-1',
      '00',
      '1.0',
      '5e3',
      '9007199254740993',
      '9007199254740992',
      '1 000',
      ' 30',
      '1장',
    ])
      expect(change({ count }).input, count).toBeNull();
    for (const edit of [
      { reason: '  ' },
      { reason: '가'.repeat(501) },
      { revision: '' },
      { revision: 'x'.repeat(64) },
    ])
      expect(change({ count: '60', ...edit }).input).toBeNull();
    const max = change({ count: String(Number.MAX_SAFE_INTEGER) });
    expect(max.input).toEqual({
      expectedModelId: 'current',
      expectedRevision: base.revision,
      reason: base.reason,
      minimumDefects: Number.MAX_SAFE_INTEGER,
    });
    expect(max.confirmation).toBeNull();
    expect(change({ count: '1' }).confirmation).toBe('relax');
  });
  it('사유에 보이는 문자가 필요하며 500번째 글자까지 그대로 저장한다', () => {
    const limit = '사'.repeat(498) + '𠮷유';
    for (const reason of [
      '\u200b \ufeff',
      '\n\u2060\u200e\t',
      '\u3164\u115f\u1160\uffa0\u2800',
      '\ufe0f',
      limit + '문',
    ]) {
      expect.soft(change({ count: '60', reason }).input).toBeNull();
    }
    expect(change({ count: '60', reason: limit }).input?.reason).toBe(limit);
    expect(change({ count: '60', reason: '  추가\n비교  ' }).input?.reason).toBe('추가\n비교');
  });
  it('예외 부여와 장수 완화를 함께 요청하면 예외를 확인하고 해제와 함께라면 장수 완화를 확인한다', () => {
    expect(change({ count: '10', allow: true })).toMatchObject({
      input: { minimumDefects: 10, allowException: true },
      confirmation: 'release',
    });
    const reviewed = {
      ...base.reviewed,
      rule: 'legacy_allowance' as const,
      exceptionEnabled: true,
    };
    expect(change({ reviewed, count: '10' })).toMatchObject({
      input: { minimumDefects: 10, allowException: false },
      confirmation: 'relax',
    });
    expect(change({ reviewed })).toMatchObject({
      input: { allowException: false },
      confirmation: null,
    });
    const kept = change({ reviewed, count: '45', allow: true });
    expect(kept.confirmation).toBe('keep');
    expect(kept.input).toEqual({
      minimumDefects: 45,
      reason: base.reason,
      expectedRevision: base.revision,
      expectedModelId: 'current',
    });
  });
  it('예전 설치의 큰 수를 작게 바꿀 때도 완화 확인이 필요하며 근거가 불분명하면 변경을 거절한다', () => {
    const original = { ...base.reviewed, minimumDefects: 2 ** 53 };
    const reviewed = { ...original, minimumDefectsExact: '9007199254740993' };
    expect(change({ reviewed: original, count: '90' }).input).toBeNull();
    expect(change({ reviewed, count: '90' })).toMatchObject({
      input: { minimumDefects: 90 },
      confirmation: 'relax',
    });
    expect(change({ reviewed, count: '9007199254740992' }).input).toBeNull();
    expect(change({ reviewed, allow: true })).toMatchObject({
      input: { allowException: true },
      confirmation: 'release',
    });
    expect(change({ reviewed, allow: true }).input).not.toHaveProperty('minimumDefects');
  });
  it('평가가 모순되거나 모델을 정하기 전이면 예외를 요청할 수 없다', () => {
    expect(
      change({ allow: true, reviewed: { ...base.reviewed, rule: 'stored_evaluation' } }).input,
    ).toBeNull();
    expect(
      criterionChange(
        { ...base, reviewed: { rule: 'held', minimumDefects: 30 }, allow: true },
        null,
      ).input,
    ).toBeNull();
  });
});
