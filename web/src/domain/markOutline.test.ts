import { describe, expect, it } from 'vitest';
import { markFrames, polygonPath, traceMask, unionRect } from './markOutline';

const raster = (rows: string[]) => ({
  width: rows[0]!.length,
  height: rows.length,
  data: Uint8Array.from(rows.join('').split('').map(Number)),
});

describe('칠한 영역의 윤곽', () => {
  it('한 영역은 픽셀 가장자리를 도는 고리 하나와 외접 사각형 하나다', () => {
    expect(traceMask(raster(['00000', '01110', '01110', '00000']))).toEqual({
      path: 'M1 1L4 1L4 3L1 3L1 1Z',
      areas: [{ x: 1, y: 1, width: 3, height: 2 }],
    });
  });

  it('떨어진 영역은 따로, 모서리만 닿은 픽셀은 한 영역으로 센다', () => {
    expect(traceMask(raster(['1001', '1000'])).areas).toEqual([
      { x: 0, y: 0, width: 1, height: 2 },
      { x: 3, y: 0, width: 1, height: 1 },
    ]);
    expect(traceMask(raster(['100', '010', '001'])).areas).toEqual([
      { x: 0, y: 0, width: 3, height: 3 },
    ]);
    expect(traceMask(raster(['001', '010', '100'])).areas).toEqual([
      { x: 0, y: 0, width: 3, height: 3 },
    ]);
  });

  it('구멍은 경로에 들어가지만 영역으로 세지 않는다', () => {
    const { path, areas } = traceMask(raster(['1111', '1001', '1111']));
    expect(path.match(/M/g)).toHaveLength(2);
    expect(areas).toEqual([{ x: 0, y: 0, width: 4, height: 3 }]);
  });

  it('종류를 주면 그 값만 따라가고, 칠한 곳이 없으면 비어 있다', () => {
    expect(traceMask(raster(['1220']), 2).areas).toEqual([{ x: 1, y: 0, width: 2, height: 1 }]);
    expect(traceMask(raster(['000']))).toEqual({ path: '', areas: [] });
  });
});

describe('표시를 보여 줄 자리', () => {
  const at = (x: number, y: number) => ({ x, y, width: 12, height: 12 });

  it('가까운 표시는 함께, 멀리 떨어진 표시는 하나씩 보여 준다', () => {
    expect(markFrames([])).toEqual([]);
    expect(markFrames([at(10, 10), at(100, 50)])).toEqual([
      { x: 10, y: 10, width: 102, height: 52 },
    ]);
    expect(markFrames([at(10, 10), at(4000, 3000)])).toHaveLength(2);
    // 작은 표시 하나는 둘레를 함께 보여 준다
    expect(markFrames([at(100, 100)])).toEqual([{ x: 74, y: 86, width: 64, height: 40 }]);
    // 큰 표시 하나는 나누지 않는다
    expect(markFrames([{ x: 0, y: 0, width: 4000, height: 3000 }])).toHaveLength(1);
  });

  it('다각형 경로와 모두를 감싸는 사각형', () => {
    expect(
      polygonPath([
        [1, 2],
        [3, 4],
        [5, 6],
      ]),
    ).toBe('M1 2L3 4L5 6Z');
    expect(polygonPath([])).toBe('');
    expect(unionRect([])).toBeNull();
  });
});
