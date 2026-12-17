import { describe, expect, it } from 'vitest';
import type { Box } from '../api/types';
import {
  boxCss,
  flipBoxDirection,
  grabOffset,
  moveBox,
  nudgeAny,
  nudgeByScreen,
  parseAngle,
  resizeBox,
  rotateBoxBy,
  rotateBoxTo,
  rotationHandleSide,
  setBoxAngle,
  toAxisBox,
  toRotatedBox,
  turnKey,
  withoutDirection,
} from './boxEdit';
import { envelope } from './rotated';

const SIZE = { width: 400, height: 200 };
const axis: Box = { id: 'a', cls: 'scratch', x: 25, y: 25, w: 50, h: 20 };

describe('박스 편집: 축 평행 박스와 회전 박스를 한 모양으로', () => {
  it('축 평행 박스를 회전 박스로 바꾸면 위치와 크기는 그대로고 각도는 0이다', () => {
    const r = toRotatedBox(axis, SIZE);
    expect(r.rotated).toMatchObject({ cx: 200, cy: 70, width: 200, height: 40, angle: 0 });
    expect(r.x).toBeCloseTo(25);
    expect(r.w).toBeCloseTo(50);
    const back = toAxisBox(r);
    expect(back.rotated).toBeUndefined();
    expect(back.x).toBeCloseTo(25);
  });

  it('회전 박스의 화면 스타일은 중심 기준 회전이다', () => {
    const r = rotateBoxBy(toRotatedBox(axis, SIZE), 30, SIZE);
    const css = boxCss(r, SIZE);
    expect(css.transform).toBe('rotate(30deg)');
    expect(css.left).toBe('25%');
    expect(css.width).toBe('50%');
    expect(boxCss(axis, SIZE).transform).toBeUndefined();
  });

  it('돌린 뒤 외접 사각형(퍼센트)이 꼭짓점 범위와 같다', () => {
    const r = rotateBoxBy(toRotatedBox(axis, SIZE), 45, SIZE);
    const e = envelope(r.rotated!);
    expect(r.x).toBeCloseTo((e.x / 400) * 100);
    expect(r.h).toBeCloseTo((e.h / 200) * 100);
  });

  it('손잡이로 돌리면 위쪽이 0°이고 Shift는 15° 배수로 맞춘다', () => {
    const r = toRotatedBox(axis, SIZE);
    const right = rotateBoxTo(r, { x: 80, y: 35 }, SIZE);
    expect(right.rotated?.angle).toBeCloseTo(90 - 180, 3); // 90°는 -90°로 접힌다
    const snapped = rotateBoxTo(r, { x: 70, y: 10 }, SIZE, 15);
    expect((snapped.rotated?.angle ?? 1) % 15).toBe(0);
  });

  it('사진 가장자리에서는 반대쪽 손잡이를 쓰고 돌릴 때 머리 방향을 지킨다', () => {
    const r = { cx: 200, cy: 20, width: 150, height: 40, angle: 0, direction: true };
    expect(rotationHandleSide(r, SIZE, SIZE)).toBe('bottom');
    expect(rotationHandleSide({ ...r, cy: 180 }, SIZE, SIZE)).toBe('top');
    expect(rotationHandleSide({ ...r, cx: 20, cy: 100, angle: -90 }, SIZE, SIZE)).toBe('bottom');
    expect(rotationHandleSide({ ...r, cy: 100, height: 180, width: 240 }, SIZE, SIZE)).toBe(
      'inside',
    );
    const b = { ...axis, rotated: r };
    const result = rotateBoxTo(b, { x: 45, y: 30 }, SIZE, 15, true);
    expect(result.rotated).toMatchObject({ direction: true, angle: 30 });
  });

  it('회전 박스를 옮겨도 사진 밖으로 나가지 않는다', () => {
    const r = rotateBoxBy(toRotatedBox(axis, SIZE), 60, SIZE);
    const moved = moveBox(r, 80, 80, SIZE);
    expect(moved.x).toBeGreaterThanOrEqual(-1e-9);
    expect(moved.x + moved.w).toBeLessThanOrEqual(100 + 1e-6);
    expect(moved.y + moved.h).toBeLessThanOrEqual(100 + 1e-6);
  });

  it('축 평행 박스의 이동·크기·키보드는 이전과 같다', () => {
    const m = moveBox(axis, 10, 5, SIZE);
    expect([m.x, m.y]).toEqual([35, 30]);
    const big = resizeBox(
      axis,
      'se',
      { dx: 5, dy: 5, pointer: { x: 0, y: 0 }, grab: { x: 0, y: 0 } },
      SIZE,
    );
    expect([big.w, big.h]).toEqual([55, 25]);
    expect(nudgeAny(axis, 'ArrowRight', false, SIZE)?.x).toBe(27);
    // 회전 키는 축 평행 박스에서는 아무것도 하지 않는다
    expect(nudgeAny(axis, '.', false, SIZE)).toBeNull();
  });

  it('키보드: , .는 1°, Shift를 더하면 15°, H는 방향 있음일 때만 머리를 뒤집는다', () => {
    const r = toRotatedBox(axis, SIZE);
    expect(nudgeAny(r, '.', false, SIZE)?.rotated?.angle).toBe(1);
    expect(nudgeAny(r, ',', false, SIZE)?.rotated?.angle).toBe(-1);
    expect(nudgeAny(r, '>', true, SIZE)?.rotated?.angle).toBe(15);
    expect(nudgeAny(r, '<', true, SIZE)?.rotated?.angle).toBe(-15);
    // ]는 사전 박스의 '다음 사진' 키라서 회전에 쓰지 않는다
    expect(nudgeAny(r, ']', false, SIZE)).toBeNull();
    expect(nudgeAny(r, 'h', false, SIZE, false)).toBeNull();
    expect(nudgeAny(r, 'h', false, SIZE, true)?.rotated?.direction).toBe(true);
  });

  it('모서리를 끌 때 손잡이가 튀지 않는다 (잡은 위치의 간격을 유지)', () => {
    const r = rotateBoxBy(toRotatedBox(axis, SIZE), 20, SIZE);
    // se 손잡이에서 3% 떨어진 곳을 잡는다
    const grab = grabOffset(r, 'se', { x: 70, y: 50 }, SIZE);
    const same = resizeBox(r, 'se', { dx: 0, dy: 0, pointer: { x: 70, y: 50 }, grab }, SIZE);
    expect(same.rotated?.width).toBeCloseTo(r.rotated?.width ?? 0, 6);
    expect(same.rotated?.height).toBeCloseTo(r.rotated?.height ?? 0, 6);
  });

  it('숫자 각도: 접어서 저장하고, 숫자가 아니면 읽지 않는다', () => {
    const r = toRotatedBox(axis, SIZE);
    expect(setBoxAngle(r, 120, SIZE).rotated?.angle).toBe(-60);
    expect(parseAngle(' 12,5 ')).toBe(12.5);
    expect(parseAngle('')).toBeNull();
    expect(parseAngle('abc')).toBeNull();
  });

  it('머리 방향: 한 번에 뒤집고, 방향 있음이 꺼지면 저장할 때 뺀다', () => {
    const r = toRotatedBox(axis, SIZE);
    const a = flipBoxDirection(r, SIZE);
    expect(a.rotated?.direction).toBe(true);
    expect(flipBoxDirection(a, SIZE).rotated?.direction).toBe(false);
    expect(withoutDirection(a).rotated?.direction).toBeUndefined();
    expect(withoutDirection(axis)).toBe(axis);
  });
});

describe('화면 픽셀 단위 키보드 이동', () => {
  const stage = { width: 500, height: 375 };
  const box = { id: 'b', cls: '긁힘', x: 40, y: 40, w: 20, h: 20 };
  it('화살표 한 번에 화면 1 px, Shift는 10 px 옮긴다', () => {
    const one = nudgeByScreen(box, 'ArrowRight', { shift: false, resize: false }, null, stage)!;
    expect(one.x).toBeCloseTo(40 + 100 / 500, 6);
    const ten = nudgeByScreen(box, 'ArrowDown', { shift: true, resize: false }, null, stage)!;
    expect(ten.y).toBeCloseTo(40 + (10 * 100) / 375, 6);
    expect(ten.x).toBe(40);
  });
  it('Ctrl·Alt+화살표는 오른쪽·아래 경계를 옮겨 크기를 바꾼다', () => {
    const grown = nudgeByScreen(box, 'ArrowRight', { shift: false, resize: true }, null, stage)!;
    expect(grown.x).toBe(40);
    expect(grown.w).toBeCloseTo(20 + 100 / 500, 6);
  });
  it('회전 박스도 화면 1 px만큼 중심을 옮긴다 (원본 픽셀로 환산)', () => {
    const size = { width: 1000, height: 750 };
    const r = toRotatedBox(box, size);
    const moved = nudgeByScreen(r, 'ArrowRight', { shift: false, resize: false }, size, stage)!;
    expect(moved.rotated!.cx - r.rotated!.cx).toBeCloseTo(1000 / 500, 6);
    const down = nudgeByScreen(r, 'ArrowDown', { shift: false, resize: false }, size, stage)!;
    expect(down.rotated!.cy - r.rotated!.cy).toBeCloseTo(750 / 375, 6);
  });
  it('화살표가 아니면 null, 회전 키는 turnKey가 맡는다', () => {
    expect(nudgeByScreen(box, 'a', { shift: false, resize: false }, null, stage)).toBeNull();
    expect(turnKey(box, 'ArrowLeft', false, null, false)).toBeNull();
  });
});
