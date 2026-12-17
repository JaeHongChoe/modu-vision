import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { CurveChart, domainOf, niceStep, pathOf, ticks, type CurveLine } from './CurveChart';

const lines: CurveLine[] = [
  {
    key: 'train',
    label: '학습 손실',
    values: [0.9, 0.5, null, 0.2],
    tone: 'accent',
    marker: 'circle',
  },
  {
    key: 'val',
    label: '검증 손실',
    values: [1.0, 0.6, 0.4, 0.3],
    tone: 'neutral',
    marker: 'square',
    dashed: true,
  },
];

const props = {
  title: '손실',
  unit: '손실 값',
  xLabel: '회차',
  epochs: [1, 2, 3, 4],
  xMax: 10,
  lines,
  format: (v: number) => v.toFixed(2),
  kept: 3,
  keptLabel: '보관한 회차',
  noValue: '기록 없음',
  readout: (e: number, parts: string[]) => `${e}회차 · ${parts.join(' · ')}`,
  sliderLabel: '손실 그림',
  tableToggle: '표로 보기',
  tableCaption: '손실 표',
};

describe('회차 곡선 그림의 계산', () => {
  it('눈금 간격은 1·2·5 단위이고 정수 눈금은 1보다 작아지지 않는다', () => {
    expect(niceStep(1, 4)).toBe(0.5);
    expect(niceStep(100, 4)).toBe(50);
    expect(ticks(0, 1, 4)).toEqual([0, 0.5, 1]);
    expect(ticks(1, 3, 6, true)).toEqual([1, 2, 3]);
  });

  it('값의 범위는 0에서 시작해 가장 큰 값보다 위에서 끝나고, 고정 범위는 그대로 쓴다', () => {
    const [lo, hi] = domainOf(lines);
    expect(lo).toBe(0);
    expect(hi).toBeGreaterThanOrEqual(1);
    expect(domainOf(lines, [0, 1])).toEqual([0, 1]);
    expect(domainOf([])).toEqual([0, 1]);
  });

  it('값이 없는 회차(검증하지 않은 회차)는 건너뛰고 앞뒤 점을 잇는다', () => {
    expect(pathOf([null, [0, 0], [1, 1], null, [3, 3]])).toBe('M0.0 0.0L1.0 1.0L3.0 3.0');
    expect(pathOf([null, null])).toBe('');
  });
});

describe('회차 곡선 그림', () => {
  const html = renderToStaticMarkup(createElement(CurveChart, props));

  it('축 이름, 범례, 보관한 회차 표시를 그린다', () => {
    expect(html).toContain('손실 값');
    expect(html).toContain('>회차<');
    expect(html).toContain('학습 손실');
    expect(html).toContain('검증 손실');
    expect(html).toContain('보관한 회차');
    expect(html).toMatch(/class="cc-kept" data-kept="3"/);
    expect(html).not.toContain('NaN');
  });

  it('선은 색과 함께 선 모양으로도 구별한다', () => {
    expect(html).toMatch(/class="cc-line cc-accent"/);
    expect(html).toMatch(/class="cc-line cc-neutral cc-dashed"/);
  });

  it('키보드로 회차를 옮기는 슬라이더이고, 처음에는 마지막 회차를 읽는다', () => {
    expect(html).toContain('role="slider"');
    expect(html).toContain('tabindex="0"');
    expect(html).toContain('aria-valuemin="1"');
    expect(html).toContain('aria-valuemax="4"');
    expect(html).toContain('aria-valuetext="4회차 · 학습 손실 0.20 · 검증 손실 0.30"');
  });

  it('끝에 검증 기록이 없는 회차도 남기고 최근에 측정한 0을 먼저 읽는다', () => {
    const sparse = renderToStaticMarkup(
      createElement(CurveChart, {
        ...props,
        lines: lines.map((line, i) => ({
          ...line,
          values: [null, i === 0 ? 0 : null, null, null],
        })),
      }),
    );
    expect(sparse).toContain('aria-valuemax="4"');
    expect(sparse).toContain('aria-valuenow="2"');
    expect(sparse).toContain('aria-valuetext="2회차 · 학습 손실 0.00 · 검증 손실 기록 없음"');
    expect((sparse.match(/<tr/g) ?? []).length).toBe(5);
  });

  it('같은 값을 표로도 열고, 값이 없는 회차는 "기록 없음"이라 적는다', () => {
    expect(html).toContain('<caption class="sr">손실 표</caption>');
    expect(html).toContain('3 (보관한 회차)');
    expect(html).toContain('기록 없음');
    expect((html.match(/<tr/g) ?? []).length).toBe(5);
  });
});
