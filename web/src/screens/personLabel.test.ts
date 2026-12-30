import { describe, expect, it } from 'vitest';
import { personLabel } from './TeamSession';

describe('personLabel', () => {
  it('서버의 자동 처리는 계정명으로 표시하지 않는다', () => {
    expect(personLabel('server', undefined)).toBe('서버 자동 처리');
    expect(personLabel('server', { kim: '김검사' })).toBe('서버 자동 처리');
    // 예약하기 전에 만든 같은 아이디의 계정은 사람으로 보인다.
    expect(personLabel('server', { server: '서버실 김' })).toBe('서버실 김');
    expect(personLabel('server', { server: 'server' })).toBe('server');
  });
  it('단일 사용자 구성의 내부 이름을 화면 용어로 바꾼다', () => {
    expect(personLabel('process-token', undefined)).toBe('현장 사용자');
    expect(personLabel('process-token', { 'process-token': 'x' })).toBe('현장 사용자');
  });
  it('표시 이름만 보이고, 이름이 같은 사람이 또 있거나 기록이면 아이디를 붙인다', () => {
    expect(personLabel('kim', { kim: '김검사', lee: '이검사' })).toBe('김검사');
    expect(personLabel('kim', { kim: '김검사', kim2: '김검사' })).toBe('김검사 (kim)');
    expect(personLabel('kim', { kim: '김검사' }, true)).toBe('김검사 (kim)');
  });
  it('표시 이름이 없으면 아이디만 보인다', () => {
    expect(personLabel('lee', { kim: '김검사' })).toBe('lee');
    expect(personLabel(null, undefined)).toBe('');
  });
});
