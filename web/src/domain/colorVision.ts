/**
 * 색각 이상 모의와 대비 계산 (판정을 색만으로 구별하지 않는다는 점을 시험하는 데 쓴다).
 * 모의는 Machado·Oliveira·Fernandes (2009)의 강도 1.0 행렬을 선형 RGB에 적용한다.
 */
export type Rgb = readonly [number, number, number];
export type Deficiency = 'deuteranopia' | 'protanopia';

const MATRIX: Record<Deficiency, readonly (readonly number[])[]> = {
  deuteranopia: [
    [0.367322, 0.860646, -0.227968],
    [0.280085, 0.672501, 0.047413],
    [-0.01182, 0.04294, 0.968881],
  ],
  protanopia: [
    [0.152286, 1.052583, -0.204868],
    [0.114503, 0.786281, 0.099216],
    [-0.003882, -0.048116, 1.051998],
  ],
};

export function parseHex(hex: string): Rgb {
  const h = hex.replace('#', '');
  const n = h.length === 3 ? [...h].map((c) => c + c) : (h.match(/../g) ?? []);
  return [0, 1, 2].map((i) => parseInt(n[i] ?? '00', 16)) as unknown as Rgb;
}

const toLinear = (c: number) => {
  const s = c / 255;
  return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
};
const fromLinear = (v: number) => {
  const c = Math.min(1, Math.max(0, v));
  return 255 * (c <= 0.0031308 ? c * 12.92 : 1.055 * c ** (1 / 2.4) - 0.055);
};

export function simulate(rgb: Rgb, kind: Deficiency): Rgb {
  const lin = rgb.map(toLinear);
  const m = MATRIX[kind];
  return m.map((row) =>
    fromLinear(row.reduce((sum, k, i) => sum + k * (lin[i] ?? 0), 0)),
  ) as unknown as Rgb;
}

export function luminance(rgb: Rgb): number {
  const [r, g, b] = rgb.map(toLinear) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** WCAG 대비 (1~21) */
export function contrast(a: Rgb, b: Rgb): number {
  const la = luminance(a);
  const lb = luminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

export function simulatedContrast(a: string, b: string, kind: Deficiency): number {
  return contrast(simulate(parseHex(a), kind), simulate(parseHex(b), kind));
}
