import { describe, expect, it } from 'vitest';
import {
  clampView,
  filterOf,
  fitScale,
  fitView,
  frameView,
  isNeutral,
  MAX_SCALE,
  minScale,
  needsDetail,
  panBy,
  pinchView,
  pixelAt,
  stepScale,
  tileLevel,
  toImage,
  toScreen,
  visibleRect,
  visibleTiles,
  wheelFactor,
  zoomTo,
  type View,
} from './zoom';

/** 20메가픽셀 (5472 × 3648) 사진과 1100 × 620 보기 창 */
const photo = { width: 5472, height: 3648 };
const box = { width: 1100, height: 620 };

describe('맞춤과 한계', () => {
  it('맞춤은 사진 전체가 보기 창에 들어가는 배율이고 가운데에 놓입니다', () => {
    const v = fitView(photo, box);
    expect(v.scale).toBeCloseTo(620 / 3648, 10);
    expect(photo.height * v.scale).toBeCloseTo(620, 6);
    expect(v.y).toBeCloseTo(0, 6);
    expect(v.x).toBeCloseTo((1100 - photo.width * v.scale) / 2, 6);
  });

  it('작은 영역을 가운데로 확대하고 양 끝 픽셀이 보입니다', () => {
    const frame = { x: 1150, y: 525, width: 32, height: 48 };
    const v = frameView(photo, box, frame);
    expect(v.scale).toBeGreaterThan(5);
    expect(toScreen(v, { x: 1166, y: 549 })).toEqual({ x: 550, y: 310 });
    const shown = visibleRect(v, photo, box);
    expect(shown.x).toBeLessThan(frame.x);
    expect(shown.y).toBeLessThan(frame.y);
    expect(shown.x + shown.w).toBeGreaterThan(frame.x + frame.width);
    expect(shown.y + shown.h).toBeGreaterThan(frame.y + frame.height);
  });

  it('영역이 한 픽셀이거나 모서리에 닿아도 보기 창을 넘지 않습니다', () => {
    const v = frameView(photo, box, { x: photo.width - 1, y: 0, width: 1, height: 1 });
    expect(v.scale).toBe(MAX_SCALE);
    expect(v.x).toBe(box.width - photo.width * MAX_SCALE);
    expect(v.y).toBe(0);
    expect(frameView(photo, box, { ...photo, x: 0, y: 0 })).toEqual(fitView(photo, box));
  });

  it('맞춤보다 작게 줄이지 않고, 3200%보다 크게 키우지 않습니다', () => {
    const v = fitView(photo, box);
    expect(zoomTo(v, 0.001, { x: 0, y: 0 }, photo, box).scale).toBeCloseTo(minScale(photo, box));
    expect(zoomTo(v, 999, { x: 0, y: 0 }, photo, box).scale).toBe(MAX_SCALE);
  });

  it('보기 창보다 작은 사진은 100%까지 줄일 수 있습니다', () => {
    const small = { width: 320, height: 240 };
    expect(fitScale(small, box)).toBeGreaterThan(1);
    expect(minScale(small, box)).toBe(1);
  });

  it('크게 본 사진은 보기 창 밖으로 빈틈이 생기도록 밀리지 않습니다', () => {
    const v = clampView({ scale: 1, x: 500, y: 500 }, photo, box);
    expect(v.x).toBe(0);
    expect(v.y).toBe(0);
    const w = clampView({ scale: 1, x: -1e9, y: -1e9 }, photo, box);
    expect(w.x).toBe(box.width - photo.width);
    expect(w.y).toBe(box.height - photo.height);
  });
});

describe('좌표가 배율과 무관하게 정확합니다', () => {
  it('화면 → 원본 → 화면 변환이 모든 단계 배율에서 되돌아옵니다', () => {
    let v: View = fitView(photo, box);
    for (let i = 0; i < 30; i++) {
      v = zoomTo(v, stepScale(v.scale, 1, fitScale(photo, box)), { x: 700, y: 300 }, photo, box);
      const p = { x: 123.25, y: 456.75 };
      const q = toScreen(v, toImage(v, p));
      expect(q.x).toBeCloseTo(p.x, 9);
      expect(q.y).toBeCloseTo(p.y, 9);
    }
    expect(v.scale).toBe(MAX_SCALE);
  });

  it('휠로 확대해도 포인터 아래의 원본 픽셀이 같은 화면 자리에 남습니다', () => {
    let v = zoomTo(fitView(photo, box), 1, { x: 550, y: 310 }, photo, box);
    const at = { x: 412, y: 233 };
    const under = toImage(v, at);
    for (const f of [1.3, 2, 4, 0.5, 8]) {
      v = zoomTo(v, v.scale * f, at, photo, box);
      const again = toImage(v, at);
      expect(again.x).toBeCloseTo(under.x, 6);
      expect(again.y).toBeCloseTo(under.y, 6);
    }
  });

  it('픽셀 좌표 표시는 원본 픽셀의 정수 번호이고 사진 밖은 비웁니다', () => {
    const v: View = { scale: 8, x: -800, y: -400 };
    // 화면 (0,0)은 원본 (100, 50), 화면 (7.99, 7.99)도 같은 픽셀
    expect(pixelAt(v, { x: 0, y: 0 }, photo)).toEqual({ x: 100, y: 50 });
    expect(pixelAt(v, { x: 7.99, y: 7.99 }, photo)).toEqual({ x: 100, y: 50 });
    expect(pixelAt(v, { x: 8, y: 8 }, photo)).toEqual({ x: 101, y: 51 });
    expect(pixelAt({ scale: 1, x: 10, y: 10 }, { x: 5, y: 5 }, photo)).toBeNull();
    expect(pixelAt({ scale: 1, x: 0, y: 0 }, { x: 5472, y: 0 }, photo)).toBeNull();
  });

  it('두 손가락 핀치는 처음 두 점 가운데의 원본 점을 지금 두 점 가운데로 옮깁니다', () => {
    const start = zoomTo(fitView(photo, box), 1, { x: 550, y: 310 }, photo, box);
    const from: [{ x: number; y: number }, { x: number; y: number }] = [
      { x: 400, y: 300 },
      { x: 600, y: 300 },
    ];
    const anchor = toImage(start, { x: 500, y: 300 });
    const v = pinchView(
      start,
      from,
      [
        { x: 350, y: 320 },
        { x: 750, y: 320 },
      ],
      photo,
      box,
    );
    expect(v.scale).toBeCloseTo(2, 9);
    const mid = toImage(v, { x: 550, y: 320 });
    expect(mid.x).toBeCloseTo(anchor.x, 6);
    expect(mid.y).toBeCloseTo(anchor.y, 6);
  });

  it('방향키 이동은 사진 끝에서 멈춥니다', () => {
    const v = zoomTo(fitView(photo, box), 1, { x: 0, y: 0 }, photo, box);
    expect(panBy(v, 100, 100, photo, box)).toEqual(v);
    expect(panBy(v, -60, 0, photo, box).x).toBe(v.x - 60);
  });
});

describe('단계 배율과 휠', () => {
  it('+ −는 정해진 배율과 맞춤 배율에서 멈춥니다', () => {
    const fit = 0.17;
    expect(stepScale(0.17, 1, fit)).toBe(0.2);
    expect(stepScale(0.2, -1, fit)).toBe(0.17);
    expect(stepScale(1, 1, fit)).toBe(1.5);
    expect(stepScale(1, -1, fit)).toBe(0.667);
    expect(stepScale(32, 1, fit)).toBe(32);
  });

  it('줄 단위·쪽 단위 휠도 화소 단위와 같은 크기로 확대하고, 한 번에 너무 크게 바꾸지 않습니다', () => {
    expect(wheelFactor(-3, 1, false)).toBeCloseTo(wheelFactor(-48, 0, false), 10);
    expect(wheelFactor(-100, 0, false)).toBeGreaterThan(1);
    expect(wheelFactor(100, 0, false)).toBeLessThan(1);
    expect(wheelFactor(-1e6, 0, false)).toBeCloseTo(Math.exp(0.7), 10);
    // 트랙패드 핀치(ctrl+휠)는 작은 움직임에도 반응합니다
    expect(wheelFactor(-10, 0, true)).toBeGreaterThan(wheelFactor(-10, 0, false));
  });
});

describe('원본 해상도 조각', () => {
  const grid = { ...photo, tileSize: 1024, maxLevel: 3 };

  it('화면 픽셀보다 거칠지 않은 가장 거친 단계를 고릅니다', () => {
    expect(tileLevel(1, 1, 3)).toBe(0);
    expect(tileLevel(4, 1, 3)).toBe(0);
    expect(tileLevel(0.5, 1, 3)).toBe(1);
    expect(tileLevel(0.3, 1, 3)).toBe(1);
    expect(tileLevel(0.2, 1, 3)).toBe(2);
    expect(tileLevel(0.2, 2, 3)).toBe(1);
    expect(tileLevel(0.01, 1, 3)).toBe(3);
  });

  it('바탕(긴 변 2048)보다 고운 배율에서만 조각을 받습니다', () => {
    const base = 2048 / 5472;
    expect(needsDetail(base * 0.9, 1, photo, 2048)).toBe(false);
    expect(needsDetail(base * 1.2, 1, photo, 2048)).toBe(true);
    expect(needsDetail(base * 0.6, 2, photo, 2048)).toBe(true);
    expect(needsDetail(4, 1, { width: 1000, height: 800 }, 1000)).toBe(false);
    expect(needsDetail(1, 1, { width: 2049, height: 1024 }, 2048)).toBe(true);
  });

  it('보이는 영역을 덮는 조각만, 가운데부터 고릅니다', () => {
    const v = zoomTo(fitView(photo, box), 1, { x: 550, y: 310 }, photo, box);
    const r = visibleRect(v, photo, box);
    const tiles = visibleTiles(v, grid, box, 0);
    expect(tiles.length).toBeGreaterThan(0);
    expect(tiles.length).toBeLessThanOrEqual(6);
    // 보이는 영역의 네 모서리가 모두 어느 조각에 들어 있다
    for (const [x, y] of [
      [r.x, r.y],
      [r.x + r.w - 0.01, r.y],
      [r.x, r.y + r.h - 0.01],
      [r.x + r.w - 0.01, r.y + r.h - 0.01],
    ] as const)
      expect(tiles.some((t) => x >= t.x && x < t.x + t.w && y >= t.y && y < t.y + t.h)).toBe(true);
    // 가장 앞의 조각은 화면 가운데의 조각이다
    const c = toImage(v, { x: 550, y: 310 });
    const first = tiles[0]!;
    expect(
      c.x >= first.x && c.x < first.x + first.w && c.y >= first.y && c.y < first.y + first.h,
    ).toBe(true);
  });

  it('보이는 조각이 64개를 넘어도 하나도 빼지 않습니다', () => {
    const huge = { width: 16_000, height: 10_000, tileSize: 1024, maxLevel: 4 };
    const screen = { width: 7680, height: 4320 };
    const v = zoomTo(fitView(huge, screen), 0.501, { x: 3840, y: 2160 }, huge, screen);
    const r = visibleRect(v, huge, screen);
    const tiles = visibleTiles(v, huge, screen, 0);
    expect(tiles.length).toBeGreaterThan(64);
    const covered = tiles.reduce((sum, t) => {
      const w = Math.min(t.x + t.w, r.x + r.w) - Math.max(t.x, r.x);
      const h = Math.min(t.y + t.h, r.y + r.h) - Math.max(t.y, r.y);
      return sum + w * h;
    }, 0);
    expect(covered / (r.w * r.h)).toBeCloseTo(1, 9);
  });

  it('가장자리 조각은 사진 끝에서 잘립니다', () => {
    const v = zoomTo(fitView(photo, box), 1, { x: 1100, y: 620 }, photo, box);
    const tiles = visibleTiles(
      { ...v, x: box.width - photo.width, y: box.height - photo.height },
      grid,
      box,
      0,
    );
    const last = tiles.find((t) => t.col === 5 && t.row === 3)!;
    expect(last.w).toBe(5472 - 5 * 1024);
    expect(last.h).toBe(3648 - 3 * 1024);
  });
});

describe('밝기·대비', () => {
  it('그대로이면 필터를 걸지 않고, 바꾸면 CSS 필터로만 보입니다', () => {
    expect(filterOf({ brightness: 100, contrast: 100 })).toBe('none');
    expect(isNeutral({ brightness: 100, contrast: 100 })).toBe(true);
    expect(filterOf({ brightness: 150, contrast: 80 })).toBe('brightness(1.5) contrast(0.8)');
  });
});
