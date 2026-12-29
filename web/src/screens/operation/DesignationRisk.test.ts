import { it, expect } from 'vitest';
import { result2 } from '../../messages.result2';

it('시험에서 놓치지 않아도 검증의 놓침을 같은 줄에 구분해 알립니다', () => {
  expect(result2.designate.splitRisk(0, 1)).toBe('합격 후보로 본 불량 · 시험 0장 · 검증 1장');
});
