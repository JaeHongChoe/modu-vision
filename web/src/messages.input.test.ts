import { describe, expect, it } from 'vitest';
import { lengthWarning } from './messages.input';

describe('입력 길이 안내', () => {
  it.each([100, 500, 1000, 4000])(
    '보조 평면 문자가 있어도 서버와 같은 %i자 한도를 적용한다',
    (limit) => {
      const value = '🟡'.repeat(limit - 1) + '끝';
      expect(lengthWarning(value, limit)).toBeNull();
      expect(lengthWarning('글'.repeat(limit), limit)).toBeNull();
      expect(lengthWarning(value + '한', limit)).toBe(
        '현재 ' +
          (limit + 1).toLocaleString('ko-KR') +
          '자입니다. ' +
          limit.toLocaleString('ko-KR') +
          '자 이하로 줄이십시오.',
      );
    },
  );
});
