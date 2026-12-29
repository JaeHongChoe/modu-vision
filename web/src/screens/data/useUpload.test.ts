import { expect, it } from 'vitest';
import { sameDrop } from './useUpload';

it('다시 놓은 사진은 순서와 무관하게 이름과 크기, 수정 시각과 개수가 모두 같아야 한다', () => {
  const file = (name: string, size = 1, lastModified = 2) => ({ name, size, lastModified }) as File;
  const first = [file('가'), file('나'), file('가')];
  expect(sameDrop(first, [file('나'), file('가'), file('가')])).toBe(true);
  expect(sameDrop(first, [file('나'), file('가'), file('나')])).toBe(false);
  expect(sameDrop(first, [file('나'), file('가'), file('가', 2)])).toBe(false);
  expect(sameDrop(first, [file('나'), file('가'), file('가', 1, 3)])).toBe(false);
});
