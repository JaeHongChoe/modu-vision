import { describe, expect, it } from 'vitest';
import { contrast, inkOn, over } from './boxColors';
import { CLASS_COLORS } from './mask';

const GREY: [number, number, number] = [0x9a, 0x9a, 0x9a];

describe('박스 색', () => {
  it('겹선의 바깥 검정(60%)은 중간 회색 사진 위에서 3:1 이상이다', () => {
    // data.css의 --box-halo와 같은 값. 50%이면 정확히 3.00이라 반올림에 따라 기준을 넘나든다.
    const halo = over([0, 0, 0], 0.6, GREY);
    expect(contrast(halo, GREY)).toBeGreaterThanOrEqual(3);
  });
  it('안쪽 흰색(70%)은 어두운 사진 위에서 3:1 이상이다', () => {
    const dark: [number, number, number] = [0x30, 0x30, 0x30];
    expect(contrast(over([255, 255, 255], 0.7, dark), dark)).toBeGreaterThanOrEqual(3);
  });
  it('종류 색 위의 이름표 글자는 4.5:1 이상이다', () => {
    for (const c of CLASS_COLORS) expect(contrast(c, inkOn(c))).toBeGreaterThanOrEqual(4.5);
  });
});
