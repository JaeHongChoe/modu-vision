import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { TrendChart, TrendSwatch, type TrendSeries } from './TrendChart';

const series: TrendSeries[] = [
  { key: 'pass', label: '합격', tone: 'pass' },
  { key: 'review', label: '재검', tone: 'review' },
  { key: 'fail', label: '불합격', tone: 'fail' },
];
const labels = ['12월 1일 (화)', '12월 2일 (수)', '12월 3일 (목)'];

function heights(html: string, key: string): number[] {
  return [...html.matchAll(new RegExp(`height="([\\d.]+)"[^>]*data-series="${key}"`, 'g'))].map(
    (m) => Number(m[1]),
  );
}

describe('막대 추세', () => {
  it('가장 많은 날의 막대가 가장 높고, 계열 높이는 장수에 비례합니다', () => {
    const html = renderToStaticMarkup(
      <TrendChart
        kind="bars"
        labels={labels}
        series={series}
        values={[
          [10, 0, 0],
          [16, 3, 1],
          [5, 5, 0],
        ]}
        unit="장"
        summary="요약"
      />,
    );
    const pass = heights(html, 'pass');
    expect(pass).toHaveLength(3);
    expect(pass[1]! / pass[0]!).toBeCloseTo(1.6, 5);
    // 재검이 0장인 첫날은 막대를 그리지 않는다. 둘째 날 재검 3장과 셋째 날 합격 5장의 높이는 3:5다.
    const review = heights(html, 'review');
    expect(review).toHaveLength(2);
    expect(review[0]! * 5).toBeCloseTo(pass[2]! * 3, 5);
    expect(review[1]!).toBeCloseTo(pass[2]!, 5);
    expect(heights(html, 'fail')).toHaveLength(1);
    expect(html).toContain('12월 2일 (수) · 20장 (합격 16장 · 재검 3장 · 불합격 1장)');
    expect(html).not.toContain('NaN');
  });

  it('판정은 색과 함께 무늬로도 구별합니다 (재검 빗금, 불합격 격자)', () => {
    const html = renderToStaticMarkup(
      <TrendChart
        kind="bars"
        labels={labels.slice(0, 1)}
        series={series}
        values={[[1, 1, 1]]}
        unit="장"
        summary="요약"
      />,
    );
    expect(html).toMatch(/class="tc-review" fill="url\(#[^)]+-review\)"/);
    expect(html).toMatch(/class="tc-fail" fill="url\(#[^)]+-fail\)"/);
    expect(html).toMatch(/<rect[^>]*class="tc-pass"(?![^>]*fill=)/);
    expect(renderToStaticMarkup(<TrendSwatch tone="review" />)).toContain('-review)');
  });

  it('검사가 없는 날은 바닥 표시만 있고 읽기 프로그램에는 요약 문장을 줍니다', () => {
    const html = renderToStaticMarkup(
      <TrendChart
        kind="bars"
        labels={labels}
        series={series}
        values={[
          [0, 0, 0],
          [0, 0, 0],
          [0, 0, 0],
        ]}
        unit="장"
        summary="최근 3일 검사 0장"
      />,
    );
    expect(html).toContain('role="img"');
    expect(html).toContain('aria-label="최근 3일 검사 0장"');
    expect(html.match(/class="tc-empty"/g)).toHaveLength(3);
    expect(html).not.toContain('data-series');
    expect(html).not.toContain('NaN');
  });
});

describe('비율 추세', () => {
  const format = (v: number) => `${Math.round(v * 100)}%`;
  it('허용 범위를 넘은 날은 세모, 나머지는 점으로 그립니다', () => {
    const html = renderToStaticMarkup(
      <TrendChart
        kind="rate"
        labels={labels}
        values={[0.1, 0.3, 0.15]}
        limit={0.2}
        format={format}
        summary="요약"
      />,
    );
    expect(html.match(/data-out="true"/g)).toHaveLength(1);
    expect(html.match(/class="tc-dot"/g)).toHaveLength(2);
    expect(html).toContain('12월 2일 (수) · 30%');
    expect(html).toContain('data-limit="0.2"');
  });

  it('값이 없는 날에서 선을 끊고, 값이 하나도 없어도 그립니다', () => {
    const gap = renderToStaticMarkup(
      <TrendChart
        kind="rate"
        labels={[...labels, '12월 4일 (금)']}
        values={[0.1, 0.12, null, 0.1]}
        limit={0.2}
        format={format}
        summary="요약"
      />,
    );
    expect(gap.match(/<polyline/g)).toHaveLength(1);
    expect(gap.match(/class="tc-dot"/g)).toHaveLength(3);
    const none = renderToStaticMarkup(
      <TrendChart
        kind="rate"
        labels={labels}
        values={[null, null, null]}
        limit={0}
        format={format}
        summary="요약"
      />,
    );
    expect(none).not.toContain('NaN');
    expect(none).not.toContain('<polyline');
  });

  it('허용 범위 선은 범위보다 높은 값이 있어도 그림 안에 있습니다', () => {
    const html = renderToStaticMarkup(
      <TrendChart
        kind="rate"
        labels={labels}
        values={[0.9, 0.95, 1]}
        limit={0.02}
        format={format}
        summary="요약"
      />,
    );
    const line = /<line x1="0" x2="200" y1="([\d.]+)"[^>]*class="tc-limit"/.exec(html);
    const limitY = Number(line?.[1]);
    expect(limitY).toBeGreaterThan(0);
    expect(limitY).toBeLessThanOrEqual(40);
  });
});
