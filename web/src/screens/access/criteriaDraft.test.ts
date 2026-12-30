import { expect, it } from 'vitest';
import { criteriaValues, changedSinceEdit, rateText, type Draft } from './criteriaDraft';

const saved: Draft['initial'] = {
  target: 0.01234,
  share: 0.12345,
  anomaly: true,
  revision: 'v1',
  second: 12,
  field: {
    fieldPendingHours: 24,
    fieldAuditPercent: 5,
    goodOnlyStartingMode: 'hold_until_verified',
  },
};

it('놓친 불량 비율 목표는 0.1부터 5까지 모든 입력 단위를 정확히 저장하며 새로 입력한 소수 자릿수를 반올림하지 않는다', () => {
  for (let i = 1; i <= 50; i++) {
    const v = criteriaValues(saved, { miss: String(i / 10) });
    expect(v.valid).toBe(true);
    expect(v.changed).toEqual(['miss']);
    expect(v.missRate).toBe(i / 1000);
    expect(rateText(v.missRate)).toBe(String(i / 10) + '%');
  }
  for (const miss of ['', '0', '0.09', '0.14', '1.2341', '5.1', '10', '50', '50.1', '100', 'NaN'])
    expect(criteriaValues(saved, { miss }).valid).toBe(false);
});

it('양품 확인 비율은 정수로 바꿀 수 있고 기존 정밀도는 다른 항목을 바꿔도 유지한다', () => {
  const v = criteriaValues(saved, { audit: '8' });
  expect(v.valid).toBe(true);
  expect(v.miss).toBe('1.234');
  expect(v.share).toBe('12.345');
  expect(v.changed).toEqual(['audit']);
  expect(criteriaValues(saved, { share: '12.3' }).valid).toBe(false);
  for (const share of ['0', '100']) {
    const next = criteriaValues(saved, { share });
    expect(next.valid).toBe(true);
    expect(next.changed).toEqual(['share']);
    expect(next.shareRate).toBe(Number(share) / 100);
  }
});

it('목표가 같아도 다른 판정 기준과 표본 기한, 두 사람 확인 설정이 달라진 경우를 감지한다', () => {
  expect(changedSinceEdit(saved, { ...saved })).toBe(false);
  expect(changedSinceEdit(saved, { ...saved, revision: 'v2' })).toBe(true);
  expect(changedSinceEdit(saved, { ...saved, second: 20 })).toBe(true);
  expect(
    changedSinceEdit(saved, { ...saved, field: { ...saved.field!, fieldPendingHours: 48 } }),
  ).toBe(true);
});
