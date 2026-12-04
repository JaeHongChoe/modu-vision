import { describe, expect, it } from 'vitest';
import { clamp, nudgeBox, rectFromDrag, resizeFromCorner } from './boxes';

const box = { id: 'b', cls: '긁힘', x: 40, y: 40, w: 20, h: 20 };

describe('rectFromDrag', () => {
  it('어느 방향으로 끌어도 같은 박스가 된다', () => {
    const r = { x: 10, y: 20, w: 30, h: 15 };
    expect(rectFromDrag({ x: 10, y: 20 }, { x: 40, y: 35 })).toEqual(r);
    expect(rectFromDrag({ x: 40, y: 35 }, { x: 10, y: 20 })).toEqual(r);
  });

  it('너무 작게 끌면(2% 이하) 박스로 치지 않는다', () => {
    expect(rectFromDrag({ x: 10, y: 10 }, { x: 12, y: 30 })).toBeNull();
    expect(rectFromDrag({ x: 10, y: 10 }, { x: 10, y: 10 })).toBeNull();
  });
});

describe('nudgeBox', () => {
  it('화살표로 2%씩 옮긴다', () => {
    expect(nudgeBox(box, 'ArrowRight', false)).toMatchObject({ x: 42, y: 40 });
    expect(nudgeBox(box, 'ArrowUp', false)).toMatchObject({ x: 40, y: 38 });
  });

  it('사진 밖으로 나가지 않는다', () => {
    expect(nudgeBox({ ...box, x: 0 }, 'ArrowLeft', false)?.x).toBe(0);
    expect(nudgeBox({ ...box, x: 80 }, 'ArrowRight', false)?.x).toBe(80);
  });

  it('Shift+화살표는 크기를 바꾸고, 3% 밑으로는 줄지 않는다', () => {
    expect(nudgeBox(box, 'ArrowRight', true)).toMatchObject({ w: 22, x: 40 });
    expect(nudgeBox({ ...box, w: 3 }, 'ArrowLeft', true)?.w).toBe(3);
    expect(nudgeBox({ ...box, x: 90, w: 10 }, 'ArrowRight', true)?.w).toBe(10);
  });

  it('화살표가 아닌 키는 무시한다', () => {
    expect(nudgeBox(box, 'a', false)).toBeNull();
  });
});

describe('clamp', () => {
  it('범위 안으로 가둔다', () => {
    expect([clamp(-5, 0, 100), clamp(50, 0, 100), clamp(120, 0, 100)]).toEqual([0, 50, 100]);
  });
});

describe('resizeFromCorner', () => {
  const target = { x: 20, y: 20, w: 40, h: 30 };
  it('반대편 모서리를 고정한 채 네 모서리 모두 크기를 바꾼다', () => {
    expect(resizeFromCorner(target, 'se', 10, 5)).toEqual({ x: 20, y: 20, w: 50, h: 35 });
    expect(resizeFromCorner(target, 'nw', 5, 5)).toEqual({ x: 25, y: 25, w: 35, h: 25 });
    expect(resizeFromCorner(target, 'ne', 10, -10)).toEqual({ x: 20, y: 10, w: 50, h: 40 });
    expect(resizeFromCorner(target, 'sw', -10, 10)).toEqual({ x: 10, y: 20, w: 50, h: 40 });
  });
  it('사진 밖으로 나가지 않고 뒤집히지 않는다', () => {
    expect(resizeFromCorner(target, 'se', 500, 500)).toEqual({ x: 20, y: 20, w: 80, h: 80 });
    const flipped = resizeFromCorner(target, 'nw', 500, 500);
    expect(flipped.w).toBeCloseTo(0.1);
    expect(flipped.h).toBeCloseTo(0.1);
    expect(resizeFromCorner(target, 'nw', -500, -500)).toEqual({ x: 0, y: 0, w: 60, h: 50 });
  });
});
