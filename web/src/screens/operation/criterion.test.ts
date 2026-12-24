import { describe, it, expect } from 'vitest';
import {
  criterionChange,
  criterionConflict,
  readableCriterion,
  type CriterionDraft,
} from './criterion';
import type { PassEvidence } from '../../api/passEvidence';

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
};
const change = (edit: Partial<CriterionDraft>) => criterionChange({ ...base, ...edit }, 'current');

describe('최소 장수 변경', () => {
  it('놓친 불량이 없어도 양품으로 오분류한 불량이 있으면 저장 평가로 승인하지 않는다', () => {
    const facts = { defects: 30, missed: 0, misclassifiedDefects: 2 };
    const held = { ...base.reviewed, facts };
    expect(readableCriterion(held, 'm')).toBe(true);
    expect(readableCriterion({ ...held, rule: 'stored_evaluation' }, 'm')).toBe(false);
    for (const misclassifiedDefects of [-1, 0, 1.5, 31]) {
      expect(
        readableCriterion({ ...held, facts: { ...facts, missed: 1, misclassifiedDefects } }, 'm'),
      ).toBe(false);
    }
  });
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
    const fifty = { ...base.reviewed, minimumDefects: 50 };
    expect(change({ reviewed: fifty, count: '40' }).confirmation).toBe('relax');
    expect(change({ reviewed: fifty, count: '60' }).confirmation).toBeNull();
  });
  it('최소 장수는 누구도 30장보다 적게 정할 수 없다', () => {
    const fifty = { ...base.reviewed, minimumDefects: 50 };
    for (const count of ['0', '1', '10', '29']) {
      expect(change({ count }), count).toMatchObject({ input: null, issue: 'belowFloor' });
      expect(change({ reviewed: fifty, count }), count).toMatchObject({
        input: null,
        issue: 'belowFloor',
      });
    }
    expect(change({ count: 'x' }).issue).toBe('digits');
    expect(change({ reviewed: fifty, count: '30' }).input?.minimumDefects).toBe(30);
    expect(change({ count: '31' }).input?.minimumDefects).toBe(31);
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
  it('자동 합격 허용은 어떤 경우에도 요청하지 않으며 허용이 남아 있다는 기준은 읽을 수 없는 기준이다', () => {
    const request = change({ count: '45' });
    expect(request.input).toEqual({
      minimumDefects: 45,
      reason: base.reason,
      expectedRevision: base.revision,
      expectedModelId: 'current',
    });
    expect(request.input).not.toHaveProperty('allowException');
    // 장수가 그대로이면 보낼 변경이 없다.
    expect(change({}).input).toBeNull();
    for (const stale of [
      { ...base.reviewed, rule: 'legacy_allowance' as const, exceptionEnabled: true },
      { ...base.reviewed, rule: 'manager_exception' as const, reason: '시험' },
      { ...base.reviewed, exceptionEnabled: true },
      { ...base.reviewed, exceptionReason: '시험' },
    ])
      expect(change({ reviewed: stale, count: '45' }).input).toBeNull();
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
  });
  it('저장 평가와 기준이 모순되면 변경을 요청할 수 없다', () => {
    expect(
      change({ count: '60', reviewed: { ...base.reviewed, rule: 'stored_evaluation' } }).input,
    ).toBeNull();
    expect(
      criterionChange(
        {
          ...base,
          count: '60',
          reviewed: { rule: 'held', minimumDefects: 30, exceptionEnabled: true },
        },
        null,
      ).input,
    ).toBeNull();
  });
});

describe('근거와 기준의 대조', () => {
  const current = { rule: 'held', minimumDefects: 30 } as const;
  const evidence = (passCriterion: object) => ({ passCriterion }) as unknown as PassEvidence;
  it('같은 기준이면 어긋나지 않는다', () => {
    expect(criterionConflict(evidence({ rule: 'held', minimumDefects: 30 }), current, null)).toBe(
      false,
    );
  });
  it('근거가 자동 합격 허용 상태나 사유를 말하면 어떤 경우에도 어긋난 것으로 본다', () => {
    expect(
      criterionConflict(evidence({ rule: 'held', exceptionEnabled: true }), current, null),
    ).toBe(true);
    expect(
      criterionConflict(evidence({ rule: 'held', exceptionReason: '시험' }), current, null),
    ).toBe(true);
  });
});
