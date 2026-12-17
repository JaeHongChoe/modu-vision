import { describe, expect, it } from 'vitest';
import { josa, particle } from './josa';

describe('josa', () => {
  it('받침에 따라 조사를 고른다', () => {
    expect(josa('양품', '을/를')).toBe('양품을');
    expect(josa('긁힘', '은/는')).toBe('긁힘은');
    expect(josa('나사', '을/를')).toBe('나사를');
    expect(josa('나사', '이/가')).toBe('나사가');
    expect(josa('불량', '와/과')).toBe('불량과');
    expect(josa('나사', '와/과')).toBe('나사와');
    expect(josa('확인', '이라고/라고')).toBe('확인이라고');
  });
  it("'으로/로'는 받침이 없거나 ㄹ이면 '로'다", () => {
    expect(josa('양품', '으로/로')).toBe('양품으로');
    expect(josa('나사', '으로/로')).toBe('나사로');
    expect(josa('균열', '으로/로')).toBe('균열로');
  });
  it('숫자는 읽는 소리로 고른다', () => {
    expect(josa('라인 1', '으로/로')).toBe('라인 1로');
    expect(josa('라인 3', '으로/로')).toBe('라인 3으로');
    expect(josa('라인 2', '을/를')).toBe('라인 2를');
    expect(josa('12월 10', '은/는')).toBe('12월 10은');
  });
  it('닫는 따옴표와 괄호는 건너뛴다', () => {
    expect(particle("'불량'", '으로/로')).toBe('으로');
    expect(particle('나사 (2)', '을/를')).toBe('를');
  });
  it('자모가 분리된 이름의 끝소리를 읽고 원문은 보존한다', () => {
    const name = '양품'.normalize('NFD');
    expect(josa(name, '이/가')).toBe(name + '이');
    expect(particle('‘나사’'.normalize('NFD'), '이/가')).toBe('가');
    expect(particle('균열'.normalize('NFD'), '으로/로')).toBe('로');
  });
  it('끝소리를 알 수 없으면 둘을 함께 적는다', () => {
    expect(josa('OK', '을/를')).toBe('OK을(를)');
    expect(josa('scratch', '으로/로')).toBe('scratch(으)로');
    expect(josa('', '은/는')).toBe('은(는)');
  });
});
