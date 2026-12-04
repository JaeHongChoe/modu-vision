import { describe, expect, it } from 'vitest';
import {
  angleFromPointer,
  canHaveDirection,
  clearDirection,
  cornerPoint,
  corners,
  envelope,
  flipDirection,
  fromRect,
  headVector,
  keepInside,
  normalize,
  nudgeRotated,
  resizeRotated,
  rotateBy,
  serverEnvelope,
  setAngle,
  snap,
  wrapAngle,
} from './rotated';

const SIZE = { width: 400, height: 300 };
const close = (a: number, b: number, d = 1e-6) => expect(Math.abs(a - b)).toBeLessThan(d);

describe('회전 박스 계산 (서버 oriented_geometry와 같은 규칙)', () => {
  it('서버 문서의 예: 중심 (150,100), 80×12, 30°의 꼭짓점과 외접 사각형', () => {
    const r = { cx: 150, cy: 100, width: 80, height: 12, angle: 30, direction: false };
    const pts = corners(r);
    // 서버: u=(cos30, sin30), direction=false면 u,v를 뒤집는다
    const u = [Math.cos(Math.PI / 6), Math.sin(Math.PI / 6)];
    const v = [-(u[1] as number), u[0] as number];
    const a = [(-80 * (u[0] as number)) / 2, (-80 * (u[1] as number)) / 2];
    const b = [(-12 * (v[0] as number)) / 2, (-12 * (v[1] as number)) / 2];
    close(pts[0]?.x ?? 0, (a[0] as number) - (b[0] as number) + 150);
    close(pts[0]?.y ?? 0, (a[1] as number) - (b[1] as number) + 100);
    const e = envelope(r);
    close(e.w, 80 * Math.cos(Math.PI / 6) + 12 * Math.sin(Math.PI / 6));
    close(e.h, 80 * Math.sin(Math.PI / 6) + 12 * Math.cos(Math.PI / 6));
    // 방향이 달라도 같은 사각형이므로 외접 사각형이 같다
    expect(envelope({ ...r, direction: true })).toEqual(e);
  });

  it('각도를 [-90, 90)로 접고, 180° 돌리면 머리 방향이 뒤집힌다', () => {
    expect(wrapAngle(45)).toEqual({ angle: 45, flipped: false });
    expect(wrapAngle(90)).toEqual({ angle: -90, flipped: true });
    expect(wrapAngle(-91)).toEqual({ angle: 89, flipped: true });
    expect(wrapAngle(270)).toEqual({ angle: -90, flipped: false });
    const r = { cx: 200, cy: 150, width: 100, height: 20, angle: 80, direction: true };
    const turned = rotateBy(r, 20, SIZE);
    close(turned.angle, -80);
    expect(turned.direction).toBe(false);
    // 방향을 모르면 방향도 생기지 않는다
    expect(rotateBy({ ...r, direction: undefined }, 20, SIZE).direction).toBeUndefined();
  });

  it('긴 변이 width가 되도록 바꾼다 (축 90° 변경, 머리 방향은 지운다)', () => {
    const n = normalize({ cx: 10, cy: 10, width: 20, height: 60, angle: 0, direction: true });
    expect([n.width, n.height, n.angle]).toEqual([60, 20, -90]);
    expect(n.direction).toBeUndefined();
  });

  it('정사각형에 가까우면 머리를 정할 수 없다', () => {
    expect(canHaveDirection({ width: 100, height: 96 })).toBe(false);
    expect(canHaveDirection({ width: 100, height: 40 })).toBe(true);
    const r = { cx: 50, cy: 50, width: 100, height: 96, angle: 0 };
    expect(flipDirection(r)).toEqual(r);
    expect(normalize({ ...r, direction: true }).direction).toBeUndefined();
  });

  it('머리 방향 뒤집기는 한 번에 바뀌고, 모름 → 지정 → 반대 → 지정으로 돈다', () => {
    const r = { cx: 100, cy: 100, width: 80, height: 20, angle: 0 };
    const a = flipDirection(r);
    expect(a.direction).toBe(true);
    expect(headVector(a)).toEqual({ x: 1, y: 0 });
    const b = flipDirection(a);
    expect(b.direction).toBe(false);
    const hv = headVector(b);
    expect(hv?.x).toBe(-1);
    expect(flipDirection(b).direction).toBe(true);
    expect(headVector(clearDirection(b))).toBeNull();
  });

  it('축에 평행한 사각형에서 만든다: 세로로 긴 상자는 -90°', () => {
    expect(fromRect({ x: 10, y: 20, w: 100, h: 40 })).toEqual({
      cx: 60,
      cy: 40,
      width: 100,
      height: 40,
      angle: 0,
    });
    const tall = fromRect({ x: 10, y: 20, w: 40, h: 100 });
    expect([tall.width, tall.height, tall.angle]).toEqual([100, 40, -90]);
    const e = envelope(tall);
    close(e.w, 40);
    close(e.h, 100);
  });

  it('돌려서 사진 밖으로 나가면 안쪽으로 옮기고, 외접 사각형은 항상 사진 안이다', () => {
    const r = { cx: 395, cy: 150, width: 120, height: 20, angle: 0 };
    const inside = keepInside(r, SIZE);
    const e = envelope(inside);
    expect(e.x + e.w).toBeLessThanOrEqual(400 + 1e-6);
    for (const delta of [10, 45, 90, 135, 179]) {
      const t = rotateBy({ ...r, cx: 200 }, delta, SIZE);
      const te = envelope(t);
      expect(te.x).toBeGreaterThanOrEqual(-1e-6);
      expect(te.y).toBeGreaterThanOrEqual(-1e-6);
      expect(te.x + te.w).toBeLessThanOrEqual(400 + 1e-6);
      expect(te.y + te.h).toBeLessThanOrEqual(300 + 1e-6);
    }
    // 사진보다 큰 상자는 줄인다
    const big = keepInside({ cx: 200, cy: 150, width: 900, height: 40, angle: 0 }, SIZE);
    expect(big.width).toBeLessThanOrEqual(400);
  });

  it('숫자로 각도를 정한다', () => {
    const r = { cx: 200, cy: 150, width: 100, height: 20, angle: 0 };
    expect(setAngle(r, 33.5, SIZE).angle).toBe(33.5);
    expect(setAngle(r, 100, SIZE).angle).toBe(-80);
  });

  it('손잡이를 끌면 중심에서 포인터 쪽으로: 위쪽이 0°', () => {
    const c = { x: 100, y: 100 };
    close(angleFromPointer(c, { x: 100, y: 0 }), 0);
    close(angleFromPointer(c, { x: 200, y: 100 }), 90);
    close(angleFromPointer(c, { x: 0, y: 100 }), -90);
    expect(snap(37, 15)).toBe(30);
    expect(snap(38, 15)).toBe(45);
  });

  it('화살표는 옮기고 Shift+화살표는 크기를 바꾼다', () => {
    const r = { cx: 200, cy: 150, width: 100, height: 20, angle: 20 };
    const moved = nudgeRotated(r, 'ArrowRight', false, SIZE);
    close(moved?.cx ?? 0, 208);
    const grown = nudgeRotated(r, 'ArrowRight', true, SIZE);
    close(grown?.width ?? 0, 108);
    expect(nudgeRotated(r, 'a', false, SIZE)).toBeNull();
  });

  it('모서리 크기 조절은 반대편 모서리를 고정한다 (회전한 상자에서도)', () => {
    const r = { cx: 200, cy: 150, width: 100, height: 40, angle: 30 };
    const before = corners(r);
    // se 모서리 = 안쪽 좌표 (+w/2, +h/2). 반대편 nw = (-w/2, -h/2)
    const fixed = { x: before[3]?.x ?? 0, y: before[3]?.y ?? 0 };
    // 모서리를 긴 변 방향으로 20, 짧은 변 방향으로 10 더 끈다
    const t = (30 * Math.PI) / 180;
    const target = {
      x: (before[1]?.x ?? 0) + 20 * Math.cos(t) - 10 * Math.sin(t),
      y: (before[1]?.y ?? 0) + 20 * Math.sin(t) + 10 * Math.cos(t),
    };
    const next = resizeRotated(r, 'se', target, SIZE);
    close(next.width, 120, 1e-4);
    close(next.height, 50, 1e-4);
    const after = corners(next);
    close(after[3]?.x ?? 0, fixed.x, 1e-4);
    close(after[3]?.y ?? 0, fixed.y, 1e-4);
  });

  it('서버에 보내는 외접 사각형은 사진 경계를 넘지 않고 꼭짓점 범위와 같다', () => {
    const r = keepInside({ cx: 399, cy: 150, width: 120, height: 30, angle: 37 }, SIZE);
    const e = serverEnvelope(r, SIZE);
    expect(e.x + e.w).toBeLessThanOrEqual(400);
    const raw = envelope(r);
    expect(Math.abs(e.w - raw.w)).toBeLessThan(1e-3);
    expect(Math.abs(e.x - raw.x)).toBeLessThan(1e-3);
  });

  it('모서리 손잡이 위치는 안쪽 좌표의 모서리와 같다', () => {
    const r = { cx: 200, cy: 150, width: 100, height: 40, angle: 0 };
    expect(cornerPoint(r, 'se')).toEqual({ x: 250, y: 170 });
    expect(cornerPoint(r, 'nw')).toEqual({ x: 150, y: 130 });
  });
});
