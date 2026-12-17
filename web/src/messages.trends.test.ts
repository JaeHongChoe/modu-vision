import { describe, expect, it } from 'vitest';
import { search, trends } from './messages.trends';

function strings(value: unknown): string[] {
  if (typeof value === 'string') return [value];
  if (typeof value === 'function') {
    const out = (value as (...a: unknown[]) => unknown)(3, 5, 7, 9, 11);
    return strings(out);
  }
  if (Array.isArray(value)) return value.flatMap(strings);
  if (value && typeof value === 'object') return Object.values(value).flatMap(strings);
  return [];
}

describe('운영 추이 문구', () => {
  const all = [...strings(trends), ...strings(search)];

  it('보류 기간 대조를 자동 합격 기준을 완화하라는 권고로 쓰지 않습니다', () => {
    const banned = [
      '절감',
      '줄일 수',
      '아낄 수',
      '열어도',
      '열 수 있',
      '열면',
      '완화하십시오',
      '완화할 수',
      '낮추십시오',
      '바꾸십시오',
      '권장',
      '추천',
      '안전합니다',
      '충분합니다',
    ];
    for (const text of all) for (const word of banned) expect(text, text).not.toContain(word);
    expect(trends.hold.policy).toContain('자동 합격 기준을 바꾸지 않으며');
    expect(trends.hold.policy).toContain('완화하는 근거가 되지 않습니다');
  });

  it('합니다체로 쓰고 용어집에서 뺀 말을 쓰지 않습니다', () => {
    for (const text of all) {
      expect(text, text).not.toMatch(/미검출|놓침|결함 종류|클래스|확인 목록/);
      expect(text, text).not.toMatch(/(해요|했어요|이에요|예요)[.!]?$/);
    }
  });
});
