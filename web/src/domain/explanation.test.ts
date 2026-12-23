import { describe, expect, it } from 'vitest';
import { mapStartsOn } from './explanation';

describe('사람이 켠 모델이 본 곳을 이어서 보일 사진', () => {
  it('불량으로 답한 사진끼리만 잇는다', () => {
    expect(mapStartsOn('불량', ['양품'], false)).toBe(true);
    expect(mapStartsOn('양품', ['양품'], false)).toBe(false);
    expect(mapStartsOn(' OK ', ['ok'], false)).toBe(false);
  });
  it('적용한 이름표나 지금의 이름표 중 하나라도 양품이면 잇지 않는다', () => {
    expect(mapStartsOn('정상', ['정상', '양품'], false)).toBe(false);
    expect(mapStartsOn('정상', [null, '양품'], false, true)).toBe(false);
  });
  it('양품으로 답했는지 알 수 없으면 잇지 않는다', () => {
    expect(mapStartsOn('불량', [null, undefined, ' '], false)).toBe(false);
    expect(mapStartsOn(undefined, ['양품'], false)).toBe(false);
    expect(mapStartsOn('불량', [null], false, false)).toBe(true);
  });
  it('종류 분류에는 양품이 없으므로 잇는다', () => {
    expect(mapStartsOn('나사', [null], true)).toBe(true);
  });
});
