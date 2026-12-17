import { describe, expect, it } from 'vitest';
import { tintChanges, countsOf, synthesisProblem, synthesisSpec, DEFECT_KINDS } from './synthesis';

describe('합성 마스크의 원본 좌표', () => {
  it('서로 떨어진 픽셀 수와 전체를 포함한 사각형을 구분합니다', () => {
    const data = new Uint8ClampedArray(4 * 6 * 4);
    for (const pixel of [4, 8, 21]) data[pixel * 4] = 255;
    expect(tintChanges(data, 6)).toEqual({
      count: 3,
      bounds: { x: 2, y: 0, width: 3, height: 4 },
    });
    const wider = new Uint8ClampedArray(data.length);
    for (const pixel of [4, 7, 21]) wider[pixel * 4] = 255;
    expect(tintChanges(wider, 6)).toEqual({
      count: 3,
      bounds: { x: 1, y: 0, width: 4, height: 4 },
    });
    expect(data[4 * 4 + 3]).toBeGreaterThan(0);
    expect(data[5 * 4 + 3]).toBe(0);
  });

  it('빈 마스크에서 영역을 지어내지 않습니다', () => {
    expect(tintChanges(new Uint8ClampedArray(4 * 12), 4)).toEqual({ count: 0, bounds: null });
  });
});

// 서버 Synthesis.model_json_schema()와 같은 모양
const schema = {
  properties: {
    kinds: { items: { enum: ['scratch', 'spot'] }, default: ['scratch', 'spot'] },
    size: { default: [8, 36] },
    contrast: { default: [0.2, 0.65] },
    blur: { default: [0, 1.5] },
    orientation: { default: [0, 180] },
    roiFraction: { default: [0.2, 0.2, 0.8, 0.8] },
    syntheticPerGood: { default: 0.5, exclusiveMinimum: 0, maximum: 3 },
    realFraction: { default: 1 },
    pasteFraction: { default: 0 },
  },
};

describe('결함 생성 설정', () => {
  it('카탈로그 스키마에서 종류와 기본값, 양품당 생성 수의 상한을 읽는다', () => {
    const s = synthesisSpec(schema);
    expect(s.kinds).toEqual(['scratch', 'spot']);
    expect(s.defaults.size).toEqual([8, 36]);
    expect(s.defaults.roiFraction).toEqual([0.2, 0.2, 0.8, 0.8]);
    expect(s.defaults.syntheticPerGood).toBe(0.5);
    expect(s.perGoodMax).toBe(3);
  });

  it('스키마가 없거나 모르는 모양이면 서버 문서의 기본값을 쓴다', () => {
    const s = synthesisSpec(undefined);
    expect(s.kinds).toEqual([...DEFECT_KINDS]);
    expect(s.defaults.size).toEqual([8, 48]);
    expect(s.defaults.syntheticPerGood).toBe(1);
    expect(s.perGoodMax).toBe(4);
  });

  it('서버 검증과 같은 범위를 검사하고 틀린 칸의 이름을 알려 준다', () => {
    const ok = synthesisSpec(schema).defaults;
    expect(synthesisProblem(ok)).toBeNull();
    expect(synthesisProblem({ ...ok, kinds: [] })).toBe('kinds');
    expect(synthesisProblem({ ...ok, size: [40, 8] })).toBe('size');
    expect(synthesisProblem({ ...ok, size: [2, 8] })).toBe('size');
    expect(synthesisProblem({ ...ok, contrast: [0, 0.5] })).toBe('contrast');
    expect(synthesisProblem({ ...ok, blur: [0, 17] })).toBe('blur');
    expect(synthesisProblem({ ...ok, orientation: [-400, 0] })).toBe('orientation');
    expect(synthesisProblem({ ...ok, roiFraction: [0.5, 0, 0.4, 1] })).toBe('roiFraction');
    expect(synthesisProblem({ ...ok, syntheticPerGood: 0 })).toBe('syntheticPerGood');
    expect(synthesisProblem({ ...ok, syntheticPerGood: 5 }, 4)).toBe('syntheticPerGood');
    expect(synthesisProblem({ ...ok, size: [NaN, 8] })).toBe('size');
    // 붙여넣기는 혼합 모드에서만
    expect(synthesisProblem({ ...ok, mode: 'syntheticOnly', pasteFraction: 0.5 })).toBe(
      'pasteFraction',
    );
    expect(synthesisProblem({ ...ok, mode: 'mixed', pasteFraction: 0.5 })).toBeNull();
  });

  it('서버가 센 수는 아는 항목만 읽고, 없으면 null이다', () => {
    expect(countsOf(null)).toBeNull();
    expect(countsOf({})).toBeNull();
    expect(
      countsOf({ goodPhotos: 124, realDefectPhotos: 0, syntheticDefects: 1488, junk: 'x' }),
    ).toEqual({ goodPhotos: 124, realDefectPhotos: 0, syntheticDefects: 1488 });
  });
});
