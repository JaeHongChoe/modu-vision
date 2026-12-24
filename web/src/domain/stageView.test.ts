import { describe, expect, it } from 'vitest';
import {
  addLook,
  cellSize,
  common,
  countedScale,
  isEnlarged,
  overviewBox,
  overviewCorner,
  overviewSize,
  placeOf,
  probeGap,
  probePoints,
  remember,
  seenGrid,
  shareSeen,
  stageValues,
  takeBack,
  tourStops,
  viewAtPlace,
  viewAtScale,
  type Box,
  type Corner,
  type GivenLook,
  type SeenGrid,
} from './stageView';
import { clampView, fitScale, fitView, NEUTRAL, toImage, type Size, type View } from './zoom';

/** 1366×768과 1920×1080에서 잰 사진 자리 */
const LOW: Size = { width: 952, height: 466 };
const HIGH: Size = { width: 1506, height: 778 };
const BIG: Size = { width: 5000, height: 4000 };
const SMALL: Size = { width: 1600, height: 1200 };

const corner = (image: Size, vp: Size, scale: number, right: boolean, bottom: boolean): View =>
  clampView({ scale, x: right ? -1e9 : 1e9, y: bottom ? -1e9 : 1e9 }, image, vp);

describe('본 자리의 비율', () => {
  it('칸은 긴 변을 200으로 나눈 원본 픽셀 정수이고 1픽셀보다 작지 않습니다', () => {
    expect(cellSize(BIG)).toBe(25);
    expect(cellSize(SMALL)).toBe(8);
    expect(cellSize({ width: 96, height: 40 })).toBe(1);
  });

  it('0.4초가 되기 전에는 세지 않고, 나누어 본 시간은 더합니다', () => {
    const g = seenGrid(BIG);
    const v = fitView(BIG, LOW);
    addLook(g, v, LOW, 399);
    expect(shareSeen(g, v.scale)).toBe(0);
    addLook(g, v, LOW, 1);
    expect(shareSeen(g, v.scale)).toBe(1);
  });

  it('더 크게 본 시간은 작은 배율에도 들고, 작게 본 시간은 큰 배율에 들지 않습니다', () => {
    const g = seenGrid(BIG);
    addLook(g, fitView(BIG, LOW), LOW, 1000);
    expect(shareSeen(g, 1)).toBe(0);
    addLook(g, corner(BIG, LOW, 1, false, false), LOW, 200);
    addLook(g, corner(BIG, LOW, 2, false, false), LOW, 200);
    // 두 배율에서 모두 보인 것은 200%에서 보인 476×233픽셀뿐이다
    expect(shareSeen(g, 1)).toBeCloseTo((475 * 225) / (5000 * 4000), 6);
    expect(shareSeen(g, 2)).toBe(0);
    expect(shareSeen(g, fitScale(BIG, LOW))).toBe(1);
  });

  it('한 모서리만 보면 그 모서리의 비율이고, 가려진 자리와 창 밖의 자리는 빠집니다', () => {
    const v = corner(BIG, LOW, 1, true, true);
    const whole = seenGrid(BIG);
    addLook(whole, v, LOW, 400);
    expect(shareSeen(whole, 1)).toBeCloseTo((950 * 450) / (5000 * 4000), 6);
    const covered = seenGrid(BIG);
    addLook(covered, v, LOW, 400, undefined, [{ x: 0, y: 0, w: 952, h: 233 }]);
    expect(shareSeen(covered, 1)).toBeCloseTo((950 * 225) / (5000 * 4000), 6);
    const half = seenGrid(BIG);
    addLook(half, v, LOW, 400, { x: 0, y: 233, w: 952, h: 233 });
    expect(shareSeen(half, 1)).toBeCloseTo((950 * 225) / (5000 * 4000), 6);
  });

  it('두 상자에 함께 드는 부분만 남기고, 떨어져 있으면 아무것도 세지 않습니다', () => {
    const a = { x: 0, y: 0, w: 100, h: 50 };
    expect(common(a, { x: 40, y: -20, w: 100, h: 50 })).toEqual({ x: 40, y: 0, w: 60, h: 30 });
    const none = common(a, { x: 300, y: 300, w: 10, h: 10 });
    expect([none.w, none.h]).toEqual([0, 0]);
    const g = seenGrid(BIG);
    addLook(g, fitView(BIG, LOW), LOW, 1000, none);
    expect(shareSeen(g, fitScale(BIG, LOW))).toBe(0);
  });

  it('크기가 없는 안내 칸은 아무것도 가리지 않습니다', () => {
    const g = seenGrid(SMALL);
    addLook(g, fitView(SMALL, LOW), LOW, 400, undefined, [{ x: 400, y: 200, w: 0, h: 0 }]);
    expect(shareSeen(g, 0.1)).toBe(1);
  });
});

describe('브라우저 확대와 배율', () => {
  it('100%보다 작게 보면 그만큼 낮추고, 크게 보아도 더 쳐주지 않습니다', () => {
    expect([0.5, 1, 1.5, 2].map((ratio) => countedScale(1, ratio))).toEqual([0.5, 1, 1, 1]);
  });

  it('50%에서 100%로 본 자리는 50%로 본 것이고, 200%로 보아야 100%로 본 것입니다', () => {
    const g = seenGrid(BIG);
    const at1 = corner(BIG, LOW, 1, false, false);
    addLook(g, at1, LOW, 400, undefined, [], countedScale(1, 0.5));
    expect(shareSeen(g, 1)).toBe(0);
    expect(shareSeen(g, 0.5)).toBeCloseTo((950 * 450) / (5000 * 4000), 6);
    addLook(g, corner(BIG, LOW, 2, false, false), LOW, 400, undefined, [], countedScale(2, 0.5));
    expect(shareSeen(g, 1)).toBeCloseTo((475 * 225) / (5000 * 4000), 6);
  });
});

describe('뒤늦게 찾은 것', () => {
  const v = fitView(BIG, LOW);
  const all = { x: 0, y: 0, w: LOW.width, h: LOW.height };
  const late = { x: 300, y: 100, w: 120, h: 90 };
  const next = { x: 380, y: 150, w: 100, h: 80 };
  const look = (covers: Box[] = [], ms = 300): GivenLook => ({
    view: v,
    viewport: LOW,
    ms,
    shown: all,
    covers,
    counted: v.scale,
  });
  const add = (g: SeenGrid, l: GivenLook) =>
    addLook(g, l.view, l.viewport, l.ms, l.shown, l.covers, l.counted);

  it('그 자리가 얻은 시간을 되돌리면 처음부터 빼고 센 것과 같고, 겹치거나 다시 찾아도 두 번 빼지 않습니다', () => {
    const [g, right] = [seenGrid(BIG), seenGrid(BIG)];
    const nav = { x: 0, y: 0, w: 320, h: 120 };
    // 먼저 본 시간은 그대로 남는다
    for (const grid of [g, right]) add(grid, look([], 200));
    add(g, look([nav]));
    add(right, look([nav, late, next]));
    expect(g.time).not.toEqual(right.time);
    takeBack(g, takeBack(g, look([nav]), [late, next]), [late]);
    expect(g.time).toEqual(right.time);
    expect(shareSeen(g, v.scale)).toBeLessThan(1);
    add(g, look([], 200));
    expect(shareSeen(g, v.scale)).toBe(1);
  });

  it('다른 자리를 보던 때의 시간은 그때의 보기로 되돌립니다', () => {
    const g = seenGrid(BIG);
    const at = corner(BIG, LOW, 1, true, true);
    const there = { ...look(), view: at, counted: 1 };
    add(g, there);
    add(g, look());
    takeBack(g, there, [all]);
    expect(Math.max(...g.time.get(Math.max(...g.time.keys()))!)).toBe(0);
    expect(Math.min(...g.time.get(Math.min(...g.time.keys()))!)).toBe(300);
  });
});

describe('최근에 센 것의 기억', () => {
  const look: GivenLook = {
    view: fitView(BIG, LOW),
    viewport: LOW,
    ms: 60,
    shown: { x: 0, y: 0, w: LOW.width, h: LOW.height },
    covers: [],
    counted: fitView(BIG, LOW).scale,
  };

  it('점이 한 바퀴 도는 동안의 것만 남깁니다', () => {
    let looks: (GivenLook | null)[] = [];
    for (let ms = 1; ms <= 11; ms++) looks = remember(looks, true, { ...look, ms });
    expect(looks.map((l) => l?.ms)).toEqual([4, 5, 6, 7, 8, 9, 10, 11]);
  });

  it('다른 창이 오래 열려 있었어도, 그 전에 얻은 시간을 되돌립니다', () => {
    const g = seenGrid(BIG);
    let looks: (GivenLook | null)[] = [];
    for (let i = 0; i < 7; i++) {
      addLook(g, look.view, LOW, look.ms, look.shown, [], look.counted);
      looks = remember(looks, true, look);
    }
    expect(shareSeen(g, look.counted)).toBe(1);
    for (let i = 0; i < 20; i++) looks = remember(looks, false, null);
    for (const l of looks) if (l) takeBack(g, l, [look.shown]);
    expect(Math.max(...[...g.time.values()].flatMap((t) => [...t]))).toBe(0);
  });
});

describe('사진 위에 뜬 것을 찾는 점', () => {
  const whole = (vp: Size) => ({ x: 0, y: 0, w: vp.width, h: vp.height });
  const turns = (vp: Size, from: number, n: number) =>
    Array.from({ length: n }, (_, i) => probePoints(whole(vp), from + i)).flat();

  it('한 번에 80개를 넘지 않고 모두 드러난 부분 안에 있습니다', () => {
    for (const vp of [LOW, HIGH, { width: 7600, height: 4100 }, { width: 300, height: 40 }])
      for (let turn = 0; turn < 8; turn++) {
        const points = probePoints(whole(vp), turn);
        expect(points.length).toBeLessThanOrEqual(80);
        expect(points.every((p) => p.x > 0 && p.y > 0 && p.x < vp.width && p.y < vp.height)).toBe(
          true,
        );
      }
    expect(probePoints({ x: 0, y: 0, w: 3, h: 400 }, 0)).toEqual([]);
  });

  it('안쪽 점의 둘레를 점 사이의 거리만큼 잡으면 드러난 부분을 빈틈없이 덮습니다', () => {
    for (const vp of [LOW, HIGH, { width: 300, height: 40 }]) {
      const gap = probeGap(whole(vp));
      const inside = probePoints(whole(vp), 0).filter(
        (p) => p.x > 2 && p.y > 2 && p.x < vp.width - 2 && p.y < vp.height - 2,
      );
      const xs = [...new Set(inside.map((p) => p.x))].sort((a, b) => a - b);
      const ys = [...new Set(inside.map((p) => p.y))].sort((a, b) => a - b);
      expect(xs.length * gap.w).toBeCloseTo(vp.width);
      expect(ys.length * gap.h).toBeCloseTo(vp.height);
      for (const [list, step] of [
        [xs, gap.w],
        [ys, gap.h],
      ] as const)
        for (let i = 1; i < list.length; i++) expect(list[i]! - list[i - 1]!).toBeCloseTo(step);
    }
  });

  it('옆에서 들어온 얇은 띠는 첫 번에, 메뉴 크기의 것은 네 번 안에 닿습니다', () => {
    for (const vp of [LOW, HIGH]) {
      const strip = probePoints(whole(vp), 3).filter((p) => p.y < 4);
      expect(strip.length).toBeGreaterThan(1);
      for (let from = 0; from < 8; from++) {
        const points = turns(vp, from, 4);
        for (let x = 0; x + 190 <= vp.width; x += 23)
          for (let y = 0; y + 44 <= vp.height; y += 11)
            expect(
              points.some((p) => p.x >= x && p.x <= x + 190 && p.y >= y && p.y <= y + 44),
              `${vp.width}: ${x}, ${y}, ${from}`,
            ).toBe(true);
      }
    }
  });
});

describe('다음 부분', () => {
  const photos: Size[] = [
    BIG,
    SMALL,
    { width: 1404, height: 1070 },
    { width: 512, height: 512 },
    { width: 900, height: 4000 },
    { width: 6000, height: 700 },
  ];
  for (const vp of [LOW, HIGH, { width: 640, height: 360 }])
    for (const image of photos)
      for (const k of [1.05, 1.4, 2, 3.3, 6]) {
        const scale = fitScale(image, vp) * k;
        it(`${image.width}×${image.height}를 ${vp.width}×${vp.height}에서 맞춤의 ${k}배로 모두 훑습니다`, () => {
          const stops = tourStops(image, vp, scale);
          expect(stops.length).toBeGreaterThan(1);
          const g = seenGrid(image);
          const nav = overviewSize(image, vp);
          for (const s of stops) {
            expect(s.view.scale).toBeCloseTo(scale, 9);
            addLook(g, s.view, vp, 400, undefined, [overviewBox(s.corner, nav, vp)]);
          }
          // 전체 사진 그림에 가린 자리까지 이웃한 자리에서 보인다
          expect(shareSeen(g, scale)).toBe(1);
          // 읽는 순서: 왼쪽에서 오른쪽, 위에서 아래
          stops.slice(1).forEach(({ view }, i) => {
            const before = stops[i]!.view;
            expect(view.y < before.y - 1e-6 || view.x < before.x - 1e-6).toBe(true);
          });
        });
      }

  it('맞춤에서는 나눌 부분이 없습니다', () => {
    expect(tourStops(BIG, LOW, fitScale(BIG, LOW))).toEqual([]);
  });

  it('겹침이 작아 화면 수가 크게 늘지 않습니다', () => {
    // 100%에서 겹치지 않고 나누면 6 × 9 = 54곳이다
    expect(tourStops(BIG, LOW, 1).length).toBeLessThanOrEqual(70);
  });
});

describe('전체 사진 그림의 모서리', () => {
  const nav = overviewSize(BIG, LOW);

  it('보는 자리가 닿은 모서리에서 비키고, 닿지 않은 동안에는 제자리에 있습니다', () => {
    const at = (right: boolean, bottom: boolean) => corner(BIG, LOW, 1, right, bottom);
    const middle = viewAtScale(1, null, BIG, LOW);
    expect(overviewCorner(middle, BIG, LOW, nav, 'bottom-right')).toBe('bottom-right');
    const moved = overviewCorner(at(true, true), BIG, LOW, nav, 'bottom-right');
    expect(moved).not.toBe('bottom-right');
    // 비킨 뒤에는 그 자리가 막힐 때까지 돌아오지 않는다
    expect(overviewCorner(middle, BIG, LOW, nav, moved)).toBe(moved);
    expect(overviewCorner(at(false, true), BIG, LOW, nav, 'bottom-left')).not.toBe('bottom-left');
    expect(overviewCorner(at(false, false), BIG, LOW, nav, 'top-left')).not.toBe('top-left');
    expect(overviewCorner(at(true, false), BIG, LOW, nav, 'top-right')).not.toBe('top-right');
  });

  // 편집기에서는 안내가 놓이는 왼쪽 아래를 되도록 쓰지 않는다
  for (const [place, avoid] of [
    ['사진 보기', []],
    ['편집기', ['bottom-left']],
  ] as const)
    it(`${place}: 사진의 어느 자리도 모든 보기에서 그림에 가리지는 않습니다`, () => {
      for (const k of [1.002, 1.03, 1.2, 2, 5]) {
        const scale = fitScale(SMALL, LOW) * k;
        const size = overviewSize(SMALL, LOW);
        const g = seenGrid(SMALL);
        let at: Corner = 'bottom-right';
        const w = SMALL.width * scale - LOW.width;
        const h = SMALL.height * scale - LOW.height;
        for (let y = 0; y <= 12; y++)
          for (let x = 0; x <= 12; x++) {
            const v = clampView({ scale, x: (-w * x) / 12, y: (-h * y) / 12 }, SMALL, LOW);
            at = overviewCorner(v, SMALL, LOW, size, at, avoid);
            addLook(g, v, LOW, 400, undefined, [overviewBox(at, size, LOW)]);
          }
        expect(shareSeen(g, scale), `${k}`).toBe(1);
      }
    });

  it('어느 배율에서나 사진의 네 모서리는 끝까지 옮기면 그림 밖에 있습니다', () => {
    for (const image of [BIG, SMALL, { width: 1000, height: 750 }, { width: 8000, height: 400 }])
      for (const vp of [LOW, HIGH, { width: 804, height: 503 }])
        for (const avoid of [[], ['bottom-left']] as const)
          for (const from of ['bottom-right', 'top-right', 'top-left', 'bottom-left'] as const)
            for (const k of [1.001, 1.01, 1.1, 1.5, 3, 10, 100]) {
              const scale = fitScale(image, vp) * k;
              const nav = overviewSize(image, vp);
              for (const right of [true, false])
                for (const bottom of [true, false]) {
                  const v = corner(image, vp, scale, right, bottom);
                  const b = overviewBox(overviewCorner(v, image, vp, nav, from, avoid), nav, vp);
                  const x = right ? v.x + image.width * v.scale - 0.5 : v.x + 0.5;
                  const y = bottom ? v.y + image.height * v.scale - 0.5 : v.y + 0.5;
                  const under = x > b.x && x < b.x + b.w && y > b.y && y < b.y + b.h;
                  const which = `${image.width} ${vp.width} ${from} ${k} ${right} ${bottom}`;
                  expect(under, which).toBe(false);
                }
            }
  });

  it('가운데를 확대하는 동안에는 모서리마다 형편이 같으므로 까닭 없이 뛰지 않습니다', () => {
    for (let k = 1.02; k < 6; k *= 1.05) {
      const scale = fitScale(SMALL, LOW) * k;
      const v = viewAtScale(scale, null, SMALL, LOW);
      const size = overviewSize(SMALL, LOW);
      expect(overviewCorner(v, SMALL, LOW, size, 'bottom-right'), `${k}`).toBe('bottom-right');
    }
  });

  it('안내가 놓인 모서리는 다른 자리가 있는 한 쓰지 않습니다', () => {
    const end = corner(BIG, LOW, 1, true, true);
    expect(overviewCorner(end, BIG, LOW, nav, 'bottom-right', ['bottom-left'])).toBe('top-right');
  });

  it('작은 창에서는 창의 3분의 1을 넘지 않고, 길쭉한 사진에서도 24픽셀보다 얇지 않습니다', () => {
    const tiny = overviewSize(BIG, { width: 300, height: 198 });
    expect(tiny.width).toBeLessThanOrEqual(80);
    expect(tiny.height).toBeLessThanOrEqual(66);
    expect(overviewSize({ width: 8000, height: 200 }, HIGH).height).toBe(24);
  });
});

describe('배율과 자리', () => {
  it('마지막 자리는 같은 크기의 사진에서 그대로, 다른 크기에서는 같은 비율의 자리로 돌아옵니다', () => {
    const v = clampView({ scale: 1, x: -1200, y: -900 }, BIG, LOW);
    const back = viewAtPlace(placeOf(v, BIG, LOW), BIG, LOW);
    expect(back.scale).toBe(1);
    expect(back.x).toBeCloseTo(-1200, 6);
    expect(back.y).toBeCloseTo(-900, 6);
    const other = viewAtPlace({ scale: 1, cx: 0.5, cy: 0.5 }, SMALL, LOW);
    expect(toImage(other, { x: 476, y: 233 })).toEqual({ x: 800, y: 600 });
  });

  it('필요한 배율로 표시한 자리를 가운데에 놓고, 맞춤보다 작게 줄이지 않습니다', () => {
    const v = viewAtScale(2, { x: 3000, y: 2000, w: 40, h: 20 }, BIG, LOW);
    expect(v.scale).toBe(2);
    const middle = toImage(v, { x: 476, y: 233 });
    expect(middle.x).toBeCloseTo(3020, 6);
    expect(middle.y).toBeCloseTo(2010, 6);
    expect(viewAtScale(0.01, null, BIG, LOW).scale).toBeCloseTo(fitScale(BIG, LOW), 9);
  });
});

describe('화면에 내주는 값', () => {
  const now = {
    view: fitView(BIG, LOW),
    image: BIG,
    viewport: LOW,
    originalSizeKnown: true,
    largestScale: 0,
    grid: seenGrid(BIG),
    askedScale: 2.4,
    adjust: NEUTRAL,
    originalNotSeen: null,
    window: { width: 1366, height: 768 },
    devicePixelRatio: 1,
  };

  it('맞춤에서는 확대가 아니고, 못 본 부분을 묻지 않습니다', () => {
    const v = stageValues(now);
    expect(v.fittedScaleBrowserPixels).toBeCloseTo(0.1165, 4);
    expect(v.timesFitted).toBeCloseTo(1, 9);
    expect(v.enlarged).toBe(false);
    expect(v.partNeverSeenAtThisScale).toBe(false);
    expect(v.shareSeenAtAskedScale).toEqual({ scale: 2.4, share: 0 });
    expect(v.adjusted).toBe(false);
  });

  it('확대한 채 일부만 보았으면 그렇다고 말하고, 가장 크게 본 배율과 조정을 함께 줍니다', () => {
    const view = corner(BIG, LOW, 1, true, true);
    const grid = seenGrid(BIG);
    addLook(grid, view, LOW, 400);
    const v = stageValues({
      ...now,
      view,
      grid,
      largestScale: 3,
      adjust: { brightness: 300, contrast: 100 },
    });
    expect(isEnlarged(view, BIG, LOW)).toBe(true);
    expect(v.enlarged).toBe(true);
    expect(v.partNeverSeenAtThisScale).toBe(true);
    expect(v.shareSeenAtThisScale).toBeCloseTo(0.0214, 4);
    expect(v.largestScaleBrowserPixels).toBe(3);
    expect(v.adjusted).toBe(true);
  });

  it('브라우저를 50%로 보면 배율을 모두 반으로 내주고, 장치 픽셀 비를 함께 줍니다', () => {
    const view = corner(BIG, LOW, 1, true, true);
    const half = stageValues({ ...now, view, devicePixelRatio: 0.5 });
    expect(half.scaleBrowserPixels).toBe(0.5);
    expect(half.largestScaleBrowserPixels).toBe(0.5);
    expect(half.fittedScaleBrowserPixels).toBeCloseTo(0.1165 / 2, 4);
    expect(half.devicePixelRatio).toBe(0.5);
    const more = stageValues({ ...now, view, devicePixelRatio: 1.5 });
    expect(more.scaleBrowserPixels).toBe(1);
    expect(more.devicePixelRatio).toBe(1.5);
  });

  it('원본 크기를 모르면 배율을 원본의 것으로 내주지 않습니다', () => {
    const v = stageValues({ ...now, originalSizeKnown: false, originalNotSeen: 'size-unknown' });
    expect(v.fittedScaleBrowserPixels).toBeNull();
    expect(v.scaleBrowserPixels).toBeNull();
    expect(v.largestScaleBrowserPixels).toBeNull();
    expect(v.shareSeenAtAskedScale).toBeNull();
    expect(v.timesFitted).toBeCloseTo(1, 9);
    expect(v.originalNotSeen).toBe('size-unknown');
  });
});
