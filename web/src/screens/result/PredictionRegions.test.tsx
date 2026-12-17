import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it } from 'vitest';
import { PredictionRegions } from './PredictionRegions';

const candidates = (n: number) =>
  Array.from({ length: n }, (_, i) => ({
    cls: `얼룩-${i + 1}번`,
    x: i * 9,
    y: 0,
    w: 3,
    h: 4,
    area: 10,
    confidence: 0.5 + i * 0.01,
  }));

it('아홉 곳 모두 고를 수 있고 판정 기준이 된 아홉 번째 영역이 먼저 나온다', () => {
  const regions = candidates(9);
  const html = renderToStaticMarkup(
    <PredictionRegions regions={regions} selected={regions[8]!} onSelect={() => {}} />,
  );
  expect(html.match(/<button /g)).toHaveLength(9);
  expect(html).toContain('얼룩-9번 · 영역 확률 58% · 10픽셀');
  expect(html.indexOf('얼룩-9번')).toBeLessThan(html.indexOf('얼룩-1번'));
  expect(html.match(/aria-pressed="true"/g)).toHaveLength(1);
  expect(regions[0]!.cls).toBe('얼룩-1번');
});

it('많은 영역은 한 번에 스무 곳씩 보고 나머지 범위로 이동한다', () => {
  const html = renderToStaticMarkup(
    <PredictionRegions regions={candidates(41)} selected={null} onSelect={() => {}} />,
  );
  expect(html.match(/aria-pressed="false"/g)).toHaveLength(20);
  expect(html).toContain('1–20 / 41곳');
  expect(html).toContain('다음 영역');
});
