import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { contrast, parseHex, simulatedContrast, type Deficiency } from './colorVision';

// tokens.css의 판정 색을 읽어 온다: 첫 블록은 밝은 테마, 어두운 테마는 :root[data-theme='dark']
const css = readFileSync(resolve(import.meta.dirname, '../styles/tokens.css'), 'utf8');
const blockAt = (start: number): string => css.slice(start, css.indexOf('}', start));
const light = blockAt(css.indexOf(':root {'));
const dark = blockAt(css.indexOf(":root[data-theme='dark']"));
const token = (block: string, name: string): string => {
  const m = new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{3,6})`).exec(block);
  if (!m?.[1]) throw new Error(`${name}을 찾지 못했습니다`);
  return m[1];
};
const themes = { 밝게: light, 어둡게: dark } as const;
const kinds: Deficiency[] = ['deuteranopia', 'protanopia'];

describe('판정은 색만으로 구별되지 않는다 (색약 모의)', () => {
  for (const [theme, block] of Object.entries(themes)) {
    const pass = token(block, 'pass');
    const fail = token(block, 'fail');
    const bg = token(block, 'on-status');
    for (const kind of kinds) {
      it(`${theme} · ${kind}: 합격과 불합격의 색은 색만으로는 3:1에 못 미친다`, () => {
        // 색 대비가 3:1(WCAG 비텍스트 기준)을 넘게 바뀌면 모양을 요구할 이유를 다시 따져 본다.
        expect(simulatedContrast(pass, fail, kind)).toBeLessThan(3);
      });
      it(`${theme} · ${kind}: 배지 안의 모양(✓ ✕ !)은 배경에서 3:1 이상으로 보인다`, () => {
        for (const status of ['pass', 'fail', 'review']) {
          expect(simulatedContrast(token(block, status), bg, kind)).toBeGreaterThanOrEqual(3);
        }
      });
    }
  }

  it('대비 계산은 흑백 21:1, 같은 색 1:1이다', () => {
    expect(contrast(parseHex('#000'), parseHex('#fff'))).toBeCloseTo(21, 5);
    expect(contrast(parseHex('#777'), parseHex('#777'))).toBeCloseTo(1, 5);
  });
});
