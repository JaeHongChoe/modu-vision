import { classColor } from './mask';

/**
 * 박스·종류 칩의 색. 테마와 상관없이 종류별 고정 색(마스크 편집기와 같은 classColor)을 쓴다.
 * 박스 테두리는 바깥 검정 + 종류 색 + 안쪽 흰색의 겹선이라 밝은 사진·어두운 사진 어디서나 보인다(data.css `.box`).
 */

const channel = (v: number) => {
  const c = v / 255;
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
};

const rgb = (hex: string): [number, number, number] => [
  parseInt(hex.slice(1, 3), 16),
  parseInt(hex.slice(3, 5), 16),
  parseInt(hex.slice(5, 7), 16),
];

/** WCAG 상대 휘도 */
export function luminance(color: string | [number, number, number]): number {
  const [r, g, b] = typeof color === 'string' ? rgb(color) : color;
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

/** WCAG 대비 */
export function contrast(
  a: string | [number, number, number],
  b: string | [number, number, number],
) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

/** 바탕 위에 반투명 색을 얹은 결과 */
export function over(
  top: [number, number, number],
  alpha: number,
  base: [number, number, number],
): [number, number, number] {
  return top.map((t, i) => Math.round(t * alpha + (base[i] as number) * (1 - alpha))) as [
    number,
    number,
    number,
  ];
}

/** 종류 색 위의 글자 색: 대비가 큰 쪽(검정 또는 흰색) */
export const inkOn = (color: string): string =>
  contrast(color, '#000000') >= contrast(color, '#ffffff') ? '#111111' : '#ffffff';

/** 박스 하나에 붙이는 CSS 변수 */
export function boxColorStyle(classes: readonly string[], cls: string): Record<string, string> {
  const c = classColor(classes, cls);
  return { '--box-c': c, '--box-ink': inkOn(c) };
}
