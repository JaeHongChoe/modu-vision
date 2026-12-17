import { describe, expect, it } from 'vitest';
import type { ThresholdPreview } from '../api/evaluationCharts';
import { focusDomain, percentText, thresholdPercent, tickDecimals, ticks } from './scoreAxis';
import { binOf, formatThreshold, histogramLanes } from './thresholdPreview';

// 실제 분류 모델에서 본 모양: 확신도 대부분이 0.99~1.00, 기준값 0.9932 (결과 화면 재현값)
const operating = [
  ...Array.from({ length: 40 }, (_, i) => 0.99 + (i + 1) * 0.00024),
  0.42,
  0.81,
  0.95,
  0.97,
  0.6,
  0.88,
];

describe('점수 축: 운영 구간 확대', () => {
  it('점수가 0.99 이상에 몰리면 0.99~1을 고르고 기준값이 구간 안쪽에 있다', () => {
    expect(focusDomain(operating, [0.9932, 0.9932])).toEqual({ from: 0.99, to: 1 });
  });

  it('선택 가능한 기준이 적어도 두 개 남도록 확대한다', () => {
    expect(focusDomain([1, 1], [1], [0.9, 0.99, 1])).toEqual({ from: 0.99, to: 1 });
    expect(focusDomain([1, 1], [1], [0.5, 1])).toBeNull();
    expect(focusDomain([1, 1], [1], [0.9999, 1])).toEqual({ from: 0.9999, to: 1 });
  });

  it('기준값이 구간 왼쪽 끝에 붙으면 한 단계 넓힌다', () => {
    // 0.9905는 0.99 구간의 폭 10% 안이라 끝에 붙는다 → 0.98
    expect(focusDomain(operating, [0.9905])).toEqual({ from: 0.98, to: 1 });
  });

  it('점수가 고르게 퍼지면 확대하지 않는다', () => {
    const spread = Array.from({ length: 50 }, (_, i) => i / 50);
    expect(focusDomain(spread, [0.5])).toBeNull();
    expect(focusDomain([], [0.5])).toBeNull();
    expect(focusDomain([null, undefined], [0.5])).toBeNull();
  });

  it('기준값이 0.9보다 낮으면 확대하지 않는다 (기준값이 그림에서 사라지지 않게)', () => {
    expect(focusDomain(operating, [0.6])).toBeNull();
  });

  it('눈금은 0.1% 간격, 소수 한 자리로 쓴다', () => {
    const d = { from: 0.99, to: 1 };
    expect(ticks(d)).toHaveLength(11);
    expect(ticks(d)[0]).toBeCloseTo(0.99, 10);
    expect(ticks(d)[10]).toBe(1);
    expect(tickDecimals(d)).toBe(1);
    expect(ticks(d).map((v) => percentText(v, tickDecimals(d)))).toEqual([
      '99.0',
      '99.1',
      '99.2',
      '99.3',
      '99.4',
      '99.5',
      '99.6',
      '99.7',
      '99.8',
      '99.9',
      '100',
    ]);
    expect(tickDecimals({ from: 0, to: 1 })).toBe(0);
    expect(tickDecimals({ from: 0.999, to: 1 })).toBe(2);
  });

  it('구간의 50칸으로 나누고 구간 아래는 -1', () => {
    const d = { from: 0.99, to: 1 };
    expect(binOf(0.42, d)).toBe(-1);
    expect(binOf(0.99, d)).toBe(0);
    expect(binOf(0.9932, d)).toBe(16);
    expect(binOf(1, d)).toBe(49);
    expect(binOf(null, d)).toBeNull();
    expect(binOf(0.5)).toBe(25);
  });
});

describe('퍼센트와 기준값 표기: 1보다 작은 값은 100%가 되지 않는다', () => {
  it.each([
    [0.9932, 2, '99.32'],
    [0.9976, 2, '99.76'],
    [0.9996, 0, '99.96'],
    [0.99996, 2, '99.996'],
    [0.5, 0, '50'],
    [1, 2, '100'],
    [0, 1, '0'],
  ])('%s → %s', (v, d, text) => {
    expect(percentText(v, d)).toBe(text);
  });

  it('기준값 표기와 같은 정밀도', () => {
    expect(thresholdPercent(0.9932, formatThreshold(0.9932))).toBe('99.32');
    expect(thresholdPercent(0.7, formatThreshold(0.7))).toBe('70');
    expect(formatThreshold(0.99996)).toBe('0.99996');
    expect(formatThreshold(0.999999)).toBe('0.99999');
    expect(thresholdPercent(0.99996, formatThreshold(0.99996))).toBe('99.996');
  });
});

describe('확대한 분포', () => {
  const preview = {
    task: 'classification',
    normalLabels: ['OK'],
    currentThreshold: 0.9932,
    selectedThreshold: 0.9932,
    defectThreshold: 0.6,
    currentDefectThreshold: 0.6,
    photos: operating.map((score, i) => ({
      photoId: null,
      name: `p${i}`,
      defective: i >= 40,
      truth: i >= 40 ? 'NG' : 'OK',
      predicted: i >= 40 ? 'NG' : 'OK',
      score,
    })),
    sweep: [],
  } as unknown as ThresholdPreview;

  it('정확히 100%인 사진만 따로 세고 바로 아래 칸에 중복해 넣지 않는다', () => {
    const photos = [1, 0.999999999, 1].map((score, i) => ({
      ...preview.photos[i]!,
      score,
      defective: i === 2,
    }));
    const [normal] = histogramLanes({ ...preview, photos }, 1, { from: 0.99, to: 1 });
    expect(normal?.exact?.good).toEqual([photos[0]]);
    expect(normal?.exact?.missed).toEqual([photos[2]]);
    expect(normal?.bins.at(-1)?.good).toEqual([photos[1]]);
    expect(normal?.bins.at(-1)?.missed).toEqual([]);
  });

  it('구간 아래 사진은 사라지지 않고 아래 칸에 모인다', () => {
    const lanes = histogramLanes(preview, 0.9932, { from: 0.99, to: 1 });
    const count = (b: { good: unknown[]; caught: unknown[]; missed: unknown[] }) =>
      b.good.length + b.caught.length + b.missed.length;
    const inBins = lanes.reduce((n, l) => n + l.bins.reduce((m, b) => m + count(b), 0), 0);
    const below = lanes.reduce((n, l) => n + count(l.below), 0);
    expect(inBins).toBe(40);
    expect(below).toBe(6);
    // 0~1 전체를 그리면 아래 칸은 늘 비어 있다
    expect(histogramLanes(preview, 0.9932).every((l) => count(l.below) === 0)).toBe(true);
  });
});
