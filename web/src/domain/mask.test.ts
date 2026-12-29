import { describe, expect, it } from 'vitest';
import type { MaskStroke } from '../api/segmentation';
import {
  applyStroke,
  classColor,
  comparisonTruth,
  countAreas,
  emptyRaster,
  sameAreas,
  sameMask,
  paletteAfter,
  pixelsPerClass,
  rasterToRgba,
  replay,
  strokeProblem,
} from './mask';

const at = (r: ReturnType<typeof emptyRaster>, x: number, y: number) => r.data[y * r.width + x];

it('정답 강조색으로 한 픽셀과 다른 종류의 경계를 보이고, 배경을 비운다', () => {
  const r = emptyRaster(6, 4);
  r.data.set([1, 1, 1, 1, 0, 0, 1, 1, 1, 2, 0, 0, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 3]);
  const before = r.data.slice();
  const bytes = comparisonTruth(r);
  const rgba = (x: number, y: number) =>
    Array.from(bytes.slice((y * 6 + x) * 4, (y * 6 + x + 1) * 4));
  expect(rgba(5, 3)).toEqual([0, 220, 255, 255]);
  expect(rgba(1, 1)).toEqual([0, 220, 255, 184]);
  expect(rgba(2, 1)).toEqual([0, 220, 255, 255]);
  expect(rgba(4, 0)).toEqual([0, 0, 0, 0]);
  expect(r.data).toEqual(before);
});

describe('마스크 그리기', () => {
  it('다각형은 안쪽을 그 종류의 값(순서+1)으로 채운다', () => {
    const r = emptyRaster(20, 20);
    applyStroke(r, ['균열'], {
      kind: 'polygon',
      cls: '균열',
      points: [
        [4, 4],
        [14, 4],
        [14, 14],
        [4, 14],
      ],
    });
    expect(at(r, 8, 8)).toBe(1);
    expect(at(r, 1, 1)).toBe(0);
    expect(at(r, 18, 18)).toBe(0);
  });

  it('사각형은 마주 보는 두 꼭짓점의 안쪽을 채우고, 지우개(cls null)는 배경으로 되돌린다', () => {
    const r = emptyRaster(20, 20);
    applyStroke(r, ['휨'], {
      kind: 'rectangle',
      cls: '휨',
      points: [
        [2, 2],
        [10, 10],
      ],
    });
    expect(at(r, 5, 5)).toBe(1);
    applyStroke(r, ['휨'], { kind: 'brush', cls: null, points: [[5, 5]], diameter: 3 });
    expect(at(r, 5, 5)).toBe(0);
    expect(at(r, 9, 9)).toBe(1);
  });

  it('브러시는 지름만큼의 원을 따라 칠하고 사진 밖으로 나가지 않는다', () => {
    const r = emptyRaster(30, 30);
    applyStroke(r, ['a'], {
      kind: 'brush',
      cls: 'a',
      points: [
        [2, 15],
        [27, 15],
      ],
      diameter: 5,
    });
    expect(at(r, 15, 15)).toBe(1);
    expect(at(r, 15, 13)).toBe(1);
    expect(at(r, 15, 10)).toBe(0);
    expect(r.data.length).toBe(900);
    applyStroke(r, ['a'], { kind: 'brush', cls: 'a', points: [[0, 0]], diameter: 9 });
    expect(at(r, 0, 0)).toBe(1);
  });

  it('palette에 없는 종류는 오류다', () => {
    expect(() =>
      applyStroke(emptyRaster(4, 4), [], {
        kind: 'brush',
        cls: 'x',
        points: [[1, 1]],
        diameter: 1,
      }),
    ).toThrow();
  });
});

describe('팔레트와 다시 그리기', () => {
  const strokes: MaskStroke[] = [
    {
      kind: 'rectangle',
      cls: '휨',
      points: [
        [0, 0],
        [3, 3],
      ],
    },
    {
      kind: 'rectangle',
      cls: '균열',
      points: [
        [6, 6],
        [9, 9],
      ],
    },
    {
      kind: 'rectangle',
      cls: '휨',
      points: [
        [12, 12],
        [14, 14],
      ],
    },
  ];

  it('서버와 같은 순서: 이미 있는 종류 뒤에 새 종류가 처음 나온 순서로 붙는다', () => {
    expect(paletteAfter(['균열'], strokes)).toEqual(['균열', '휨']);
    expect(paletteAfter([], strokes)).toEqual(['휨', '균열']);
    expect(paletteAfter(['a'], [{ kind: 'brush', cls: null, points: [[0, 0]] }])).toEqual(['a']);
  });

  it('서버 마스크 위에 획을 더해 다시 그리면 되돌리기(획을 빼고 다시 그리기)와 같다', () => {
    const base = emptyRaster(16, 16);
    applyStroke(base, ['균열'], {
      kind: 'rectangle',
      cls: '균열',
      points: [
        [14, 0],
        [15, 1],
      ],
    });
    const full = replay(base, ['균열'], strokes);
    const undone = replay(base, ['균열'], strokes.slice(0, 2));
    expect(at(full.raster, 13, 13)).toBe(2); // 균열=1, 휨=2
    expect(at(undone.raster, 13, 13)).toBe(0);
    expect(at(full.raster, 14, 0)).toBe(1); // 서버 마스크는 그대로
    expect(base.data.some((v) => v === 2)).toBe(false); // base는 바뀌지 않는다
    expect(pixelsPerClass(full.raster, full.palette)).toMatchObject({
      균열: expect.any(Number),
      휨: expect.any(Number),
    });
  });

  it('범위를 벗어난 좌표와 모자란 꼭짓점은 서버가 거절하는 획으로 가려낸다', () => {
    expect(
      strokeProblem(
        {
          kind: 'polygon',
          cls: 'a',
          points: [
            [0, 0],
            [1, 1],
          ],
        },
        10,
        10,
      ),
    ).toBe('polygon');
    expect(strokeProblem({ kind: 'brush', cls: 'a', points: [[11, 1]] }, 10, 10)).toBe('range');
    expect(
      strokeProblem(
        {
          kind: 'rectangle',
          cls: 'a',
          points: [
            [0, 0],
            [5, 5],
          ],
        },
        10,
        10,
      ),
    ).toBeNull();
  });
});

describe('색', () => {
  it('종류 색은 프로젝트 종류 순서로 정하고 배경은 투명이다', () => {
    const classes = ['균열', '휨'];
    expect(classColor(classes, '균열')).not.toBe(classColor(classes, '휨'));
    const r = emptyRaster(2, 1);
    r.data[1] = 1;
    const rgba = rasterToRgba(r, ['휨'], classes, 1);
    expect(rgba[3]).toBe(0);
    expect(rgba[7]).toBe(255);
  });

  it('보이지 않게 한 종류는 그리지 않는다', () => {
    const r = emptyRaster(1, 1);
    r.data[0] = 1;
    expect(rasterToRgba(r, ['a'], ['a'], 1, new Set())[3]).toBe(0);
  });
});

describe('칠한 영역의 수', () => {
  const count = (width: number, rows: string[]) =>
    countAreas({
      width,
      height: rows.length,
      data: Uint8Array.from(rows.join(''), Number),
    });

  it('빈 마스크는 0곳이다', () => {
    expect(count(3, ['000', '000'])).toBe(0);
  });

  it('떨어진 덩어리를 따로, 대각선으로 닿은 픽셀을 함께 센다', () => {
    expect(count(5, ['11000', '00000', '00011'])).toBe(2);
    expect(count(4, ['1000', '0100', '0010'])).toBe(1);
    expect(count(4, ['0010', '0100', '1000'])).toBe(1);
  });

  it('나중에 이어지는 갈래와 가운데가 빈 고리를 한 곳으로 센다', () => {
    expect(count(5, ['10101', '10101', '11111'])).toBe(1);
    expect(count(5, ['11111', '10001', '11111'])).toBe(1);
  });

  it('닿아 있어도 종류가 다르면 따로 센다', () => {
    expect(count(4, ['1122', '1122'])).toBe(2);
    expect(count(3, ['121', '121'])).toBe(3);
  });
});

it('종류 순서만 바뀐 영역은 같고 같은 넓이도 위치나 종류가 다르면 바뀐 것이다', () => {
  const a = emptyRaster(2, 1);
  const b = emptyRaster(2, 1);
  a.data[0] = 1;
  b.data[0] = 2;
  expect(sameAreas(a, ['점'], b, ['선', '점'])).toBe(true);
  expect(sameAreas(a, ['점'], b, ['점', '선'])).toBe(false);
  b.data.set([0, 1]);
  expect(sameAreas(a, ['점'], b, ['점'])).toBe(false);
});

it('서로 다른 색인 번호의 4,000 × 3,000 마스크를 100ms 안에 대조한다', () => {
  const a = emptyRaster(4000, 3000);
  const b = emptyRaster(4000, 3000);
  a.data.fill(1);
  b.data.fill(2);
  const sent = { raster: a, classes: ['흠'] };
  const edit = { reviewed: false, strokes: [] };
  const saved = { raster: b, classes: ['점', '흠'], reviewed: false };
  const start = performance.now();
  const same = sameMask(sent, edit, saved);
  const elapsed = performance.now() - start;
  expect(same).toBe(true);
  expect(elapsed).toBeLessThan(100);
  expect(sameMask(sent, { ...edit, reviewed: true }, saved)).toBe(false);
  b.data[b.data.length - 1] = 1;
  expect(sameMask(sent, edit, saved)).toBe(false);
});
