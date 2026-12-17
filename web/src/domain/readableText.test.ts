import { expect, it } from 'vitest';
import { readableText, unsafeNameBreak } from './readableText';

it('검토 근거와 장비 이름은 채움 문자만으로는 쓸 수 없고 조합한 글자와 기호는 유지한다', () => {
  for (const v of [
    '',
    '  ',
    '\u115f\u1160',
    '\u3164',
    '\u2800',
    '\uffa0',
    '\u0300',
    '\u034f',
    '\u200b',
    '\u2060',
    '\uFE0F',
  ])
    expect(readableText(v)).toBe(false);
  for (const v of ['가', '1', '확인 e\u0301', '\u1100\u1161', '🔧', '👩‍🔧']) {
    expect(readableText(v)).toBe(true);
    expect(unsafeNameBreak(v)).toBe(false);
  }
});

it('장비 이름에서 줄바꿈, 제어 문자와 문자 방향을 바꾸는 표시를 찾는다', () => {
  for (const v of ['\n', '\t', '\u2028', '\u2029', '\u202e', '\u061c', '\u2069'])
    expect(unsafeNameBreak('장비' + v + '1')).toBe(true);
});
