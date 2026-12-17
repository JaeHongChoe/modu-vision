import { createElement as h } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { rateText, rateTick } from '../domain/trends';
import { trends } from '../messages.trends';
import { ParetoChart } from './ParetoChart';
import { countAxis } from './chartAxis';
import { TrendAxisChart } from './TrendAxisChart';

const pct = (v: number) => `${(v * 100).toFixed(0)}%`;

describe('축이 있는 날짜별 그림', () => {
  it('여섯 자리 이상 장수는 쉼표와 단위가 그림 안에 들어가게 왼쪽 여백을 늘립니다', () => {
    const count = (n: number) => `${n.toLocaleString('ko-KR')}장`;
    expect(countAxis(1, count).ticks).toEqual([0, 1]);
    const large = countAxis(112400, count);
    expect(large.left).toBeGreaterThanOrEqual(69);
    expect(countAxis(1124000, count).left).toBeGreaterThan(large.left);
    expect(countAxis(112400, (n) => n.toLocaleString('ko-KR')).left).toBeGreaterThan(56);
  });
  it.each([1, 2, 9])('검사 %i장의 세로축은 정수 장수를 중복 없이 표시합니다', (total) => {
    const html = renderToStaticMarkup(
      h(TrendAxisChart, {
        kind: 'stacked',
        title: '검사',
        summary: '요약',
        labels: ['오늘'],
        ticks: ['오늘'],
        series: [{ key: 'pending', label: '확인 대기', tone: 'review' }],
        values: [[total]],
        format: (v) => `${v}장`,
        yLabel: '검사 (장)',
        xLabel: '날짜',
      }),
    );
    const ticks = [...html.matchAll(/>([\d.]+)장<\/text>/g)].map((m) => Number(m[1]));
    expect(ticks[0]).toBe(0);
    expect(ticks.at(-1)).toBeGreaterThanOrEqual(total);
    expect(ticks.every(Number.isInteger)).toBe(true);
    expect(new Set(ticks).size).toBe(ticks.length);
  });
  it.each([
    ['zero', 0, ['0.0%', '0.25%', '0.5%', '0.75%', '1.0%']],
    ['rate', 1, ['99.0%', '99.25%', '99.5%', '99.75%', '100.0%']],
  ] as const)('%s 축의 0.25%%p 간격을 그대로 표시합니다', (domain, value, expected) => {
    const html = renderToStaticMarkup(
      h(TrendAxisChart, {
        kind: 'line',
        domain,
        title: '비율',
        summary: '요약',
        labels: ['오늘'],
        ticks: ['오늘'],
        series: [{ key: 'y', label: '비율', tone: 'line' }],
        values: [[value]],
        format: rateText,
        formatTick: rateTick,
        yLabel: '비율 (%)',
        xLabel: '날짜',
      }),
    );
    const ticks = [...html.matchAll(/>([\d.]+%)<\/text>/g)].map((m) => m[1]);
    expect(ticks).toEqual(expected);
  });

  it.each([
    ['rate', '20.0%~100.0%', 0.4, 0.5],
    ['zero', '0.0%~80.0%', 2 / 3, 0.5],
    ['full', null, 0.4, 0.5],
    ['full', null, 2 / 3, 0.5],
  ] as const)(
    '%s 비율 그림에 실제 확대 범위를 표시하고 고정하면 같은 값의 높이가 같습니다 (%s, %s)',
    (domain, range, first, last) => {
      const html = renderToStaticMarkup(
        h(TrendAxisChart, {
          kind: 'line',
          domain,
          title: '비율',
          summary: '요약',
          labels: ['어제', '오늘'],
          ticks: ['어제', '오늘'],
          series: [{ key: 'y', label: '비율', tone: 'line' }],
          values: [[first], [last]],
          format: rateText,
          formatTick: rateTick,
          zoomLabel: trends.zoomLabel,
          yLabel: '비율 (%)',
          xLabel: '날짜',
          height: 200,
        }),
      );
      if (range) {
        expect(html).toContain(`비율 (%) · ${range} 구간 확대`);
        expect(html).toContain(`${range} 구간 확대. ← → 키로`);
      } else {
        expect(html).not.toContain('구간 확대');
        expect([...html.matchAll(/cy="([\d.]+)"/g)].at(-1)?.[1]).toBe('95');
      }
    },
  );

  it('세로축 이름·단위 눈금·가로축 날짜·읽기 프로그램 요약이 있습니다', () => {
    const html = renderToStaticMarkup(
      h(TrendAxisChart, {
        kind: 'line',
        domain: 'rate',
        title: '수율',
        summary: '최근 7일 수율 97.0%.',
        labels: ['12월 1일', '12월 2일', '12월 3일'],
        ticks: ['12. 1.', '12. 2.', '12. 3.'],
        series: [{ key: 'y', label: '수율', tone: 'line' }],
        values: [[0.97], [null], [0.95]],
        format: pct,
        yLabel: '수율 (%)',
        xLabel: '날짜',
      }),
    );
    expect(html).toContain('수율 (%)');
    expect(html).toContain('>날짜<');
    expect(html).toContain('>12. 1.<');
    expect(html).toContain('>100%<');
    expect(html).toContain('aria-label="수율. 최근 7일 수율 97.0%."');
    expect(html).toContain('tabindex="0"');
    expect(html).toContain('← → 키로 점을 옮깁니다.');
    // 값이 없는 날에서 선을 끊으므로 선 조각은 없고 점만 둘이다
    expect(html).not.toContain('<polyline');
    expect(html.match(/class="ac-dot"/g)).toHaveLength(2);
    expect(html).not.toContain('NaN');
  });

  it('90일에 연속 검사일과 앞뒤가 빈 날이 섞여도 모든 값을 선이나 점으로 표시합니다', () => {
    const labels = Array.from({ length: 90 }, (_, i) => String(i + 1));
    const readings = new Map([
      [0, 0],
      [12, 0.55],
      [25, 0.4],
      [26, 0.5],
      [88, Number.NaN],
      [89, 1],
    ]);
    const html = renderToStaticMarkup(
      h(TrendAxisChart, {
        kind: 'line',
        title: '비율',
        summary: '90일',
        labels,
        ticks: labels,
        series: [{ key: 'y', label: '비율', tone: 'line' }],
        values: labels.map((_, i) => [readings.get(i) ?? null]),
        format: rateText,
        formatTick: rateTick,
        yLabel: '비율 (%)',
        xLabel: '날짜',
      }),
    );
    expect(html.match(/<polyline /g)).toHaveLength(1);
    expect(html.match(/class="ac-dot"/g)).toHaveLength(3);
    expect(html).not.toContain('NaN');
  });

  it('쌓은 막대는 판정 무늬를 쓰고 높이가 장수에 비례합니다', () => {
    const html = renderToStaticMarkup(
      h(TrendAxisChart, {
        kind: 'stacked',
        title: '검사',
        summary: '요약',
        labels: ['a', 'b'],
        ticks: ['a', 'b'],
        series: [
          { key: 'passed', label: '합격', tone: 'pass' },
          { key: 'pending', label: '확인 대기', tone: 'review' },
          { key: 'failed', label: '불합격', tone: 'fail' },
        ],
        values: [
          [40, 0, 0],
          [20, 10, 10],
        ],
        format: (v) => `${v}장`,
        yLabel: '검사 (장)',
        xLabel: '날짜',
        limit: { value: 30, label: '기준' },
      }),
    );
    const heightOf = (key: string) =>
      [...html.matchAll(new RegExp(`height="([\\d.]+)"[^>]*data-series="${key}"`, 'g'))].map((m) =>
        Number(m[1]),
      );
    expect(heightOf('passed')[0]! / heightOf('passed')[1]!).toBeCloseTo(2, 5);
    expect(html).toMatch(/class="tc-fail" fill="url\(#[^)]+-fail\)"/);
    expect(html).toContain('data-limit="30"');
    expect(html).toContain('검사 (장)');
  });

  it('점이 없어도 그릴 수 있고 초점을 받지 않습니다', () => {
    const html = renderToStaticMarkup(
      h(TrendAxisChart, {
        kind: 'line',
        title: 't',
        summary: 's',
        labels: [],
        ticks: [],
        series: [{ key: 'y', label: 'y', tone: 'line' }],
        values: [],
        format: pct,
        yLabel: 'y',
        xLabel: 'x',
      }),
    );
    expect(html).toContain('tabindex="-1"');
    expect(html).not.toContain('NaN');
  });
});

describe('Pareto 그림', () => {
  it('긴 이름의 시작과 끝을 남기고 같은 눈금이 생기면 순서로 구별합니다', () => {
    const prefix = '표면'.repeat(49);
    const labels = [
      prefix + '두',
      prefix + '셋',
      '표면' + '공'.repeat(49) + '균열',
      '표면' + '틈'.repeat(49) + '균열',
      '금속면𠮷부위긁힘',
      '불량상부의흔적',
      '변색',
      '기타',
    ];
    const html = renderToStaticMarkup(
      h(ParetoChart, {
        title: '불량 종류',
        summary: '표면',
        bars: labels.map((label, i) => ({
          label,
          full: label,
          count: 1,
          share: 1 / 8,
          cumulative: (i + 1) / 8,
        })),
        vital: 7,
        countText: String,
        rateText: pct,
        yLabel: '장수 (장)',
        y2Label: '누적 (%)',
        lines: () => [],
      }),
    );
    const ticks = [...html.matchAll(/text-anchor="middle">([^<]+)<\/text>/gu)].map((m) => m[1]!);
    expect(ticks).toHaveLength(8);
    expect(new Set(ticks).size).toBe(8);
    expect(ticks[0]).toMatch(/^표.*….*두$/);
    expect(ticks[1]).toMatch(/^표.*….*셋$/);
    expect(ticks[4]).not.toMatch(/[\ud800-\udfff]/u);
    expect(ticks[5]!.normalize('NFC')).not.toMatch(/[ᄀ-ᇿ]/u);
    expect(ticks.slice(-2)).toEqual(['변색', '기타']);
  });
  it.each([1, 2, 3, 9, 100001])('불량 %i장에서 장수 축과 비율 축을 구별합니다', (count) => {
    const html = renderToStaticMarkup(
      h(ParetoChart, {
        title: '불량 종류',
        summary: '금',
        bars: [{ label: '금', full: '금', count, share: 1, cumulative: 1 }],
        vital: 1,
        countText: (v) => `${v}장`,
        rateText: pct,
        yLabel: '장수 (장)',
        y2Label: '누적 (%)',
        lines: () => [],
      }),
    );
    const ticks = [...html.matchAll(/>([\d.]+)장<\/text>/g)].map((m) => Number(m[1]));
    expect(ticks[0]).toBe(0);
    expect(ticks.at(-1)).toBeGreaterThanOrEqual(count);
    expect(ticks.every(Number.isInteger)).toBe(true);
    expect(new Set(ticks).size).toBe(ticks.length);
    expect(html).toContain('>25%<');
    expect(html).toContain('>100%<');
  });
  it('막대는 장수, 선은 누적 비율이고 주요 종류만 진하게 칠합니다', () => {
    const html = renderToStaticMarkup(
      h(ParetoChart, {
        title: '불량 종류',
        summary: '가장 많은 종류는 긁힘',
        bars: [
          { label: '긁힘', full: '긁힘', count: 60, share: 0.6, cumulative: 0.6 },
          {
            label: '아주 긴 불량 종류 이름입니다',
            full: '아주 긴 불량 종류 이름입니다',
            count: 30,
            share: 0.3,
            cumulative: 0.9,
          },
          { label: '이물', full: '이물', count: 10, share: 0.1, cumulative: 1 },
        ],
        vital: 2,
        countText: (v) => String(v),
        rateText: pct,
        yLabel: '장수 (장)',
        y2Label: '누적 (%)',
        lines: () => [],
      }),
    );
    expect(html.match(/class="pc-bar vital"/g)).toHaveLength(2);
    expect(html.match(/class="pc-bar"/g)).toHaveLength(1);
    expect(html).toContain('data-limit="0.8"');
    expect(html).toContain('누적 (%)');
    expect(html).toContain('장수 (장)');
    expect(html).toContain('<polyline');
    expect(html).toContain('…');
    const counts = [...html.matchAll(/height="([\d.]+)"[^>]*data-count="(\d+)"/g)].map((m) => [
      Number(m[1]),
      Number(m[2]),
    ]);
    expect(counts[0]![0]! / counts[2]![0]!).toBeCloseTo(6, 5);
  });
});
