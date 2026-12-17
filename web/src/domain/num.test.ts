import { describe, expect, it } from 'vitest';
import { num, photoNumber } from './num';
import { strip } from '../messages.editor';
import { board } from '../messages';

describe('num', () => {
  it('writes counts with thousands separators and leaves text alone', () => {
    expect(num(5000)).toBe('5,000');
    expect(num(42)).toBe('42');
    expect(num('12+')).toBe('12+');
  });
  it('사진 수와 같은 표기로 번호를 입력하고 범위 밖이거나 잘못 쓴 값은 거부한다', () => {
    expect(strip.jumpHint(1060)).toBe('1–1,060');
    expect(strip.jumpInvalid(1060)).toContain('1,060');
    expect(photoNumber(' 1,060 ', 1060)).toBe(1060);
    expect(photoNumber('1060', 1060)).toBe(1060);
    expect(photoNumber(num(1250000), 1250000)).toBe(1250000);
    for (const s of ['', '0', '1,061', '1,06', '1,,000', ' 1 0', '1e3', '0x1', '+1', '-1', '1.2']) {
      expect(photoNumber(s, 1060)).toBeNull();
    }
  });
  it('the photo screen total uses the separator', () => {
    expect(board.summaryTotal(5000)).toBe('전체 5,000장');
  });
});
