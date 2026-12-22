import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { png } from '../e2e-http/images';

/** 순회가 쓰는 합성 부품 사진. 회색 벨트 위의 금속 판에 구멍 두 개가 있고, 불량이면 한 곳에 흠이 있다. */
export type Kind = '양품' | '긁힘' | '찍힘';
export const WIDTH = 480;
export const HEIGHT = 360;

const rng = (seed: number) => {
  let s = (seed * 2654435761) >>> 0 || 1;
  return () => {
    s ^= s << 13;
    s >>>= 0;
    s ^= s >>> 17;
    s ^= s << 5;
    s >>>= 0;
    return s / 0x100000000;
  };
};

export type Box = { x: number; y: number; w: number; h: number };
export type Part = { data: Buffer; defect: Box | null; scratch: [number, number][] | null };

export function part(seed: number, kind: Kind, shift = 0): Part {
  const r = rng(seed + 11);
  for (let i = 0; i < 8; i++) r();
  const ox = 70 + r() * 30;
  const oy = 60 + r() * 24;
  const w = 310;
  const h = 210;
  const tone = 168 + r() * 14 + shift;
  const grain = Array.from({ length: 4096 }, () => (r() - 0.5) * 12);
  const holes = [
    [ox + 52, oy + h / 2],
    [ox + w - 52, oy + h / 2],
  ];
  const sx = ox + 90 + r() * 70;
  const sy = oy + 50 + r() * 60;
  const angle = 0.25 + r() * 0.5;
  const length = 70 + r() * 40;
  const radius = 11 + r() * 5;
  const ex = sx + Math.cos(angle) * length;
  const ey = sy + Math.sin(angle) * length;
  const data = png(
    WIDTH,
    (x, y) => {
      const n = grain[(x * 31 + y * 57 + ((x * y) >> 3)) & 4095]!;
      const inside = x > ox && x < ox + w && y > oy && y < oy + h;
      if (!inside) {
        const edge = x > ox - 5 && x < ox + w + 7 && y > oy - 3 && y < oy + h + 9;
        const base = edge ? 44 : 70 + ((y >> 4) % 2) * 3;
        return [base + n * 0.6, base + 2 + n * 0.6, base + 5 + n * 0.6];
      }
      let v = tone + ((y - oy) / h) * -16 + Math.sin(y * 0.9 + seed) * 3 + n;
      for (const [hx, hy] of holes) {
        const d = Math.hypot(x - hx!, y - hy!);
        if (d < 22) return [38 + n * 0.4, 39 + n * 0.4, 43 + n * 0.4];
        if (d < 27) v = 215 + n;
      }
      if (kind === '긁힘') {
        const t = Math.max(
          0,
          Math.min(1, ((x - sx) * (ex - sx) + (y - sy) * (ey - sy)) / length ** 2),
        );
        const d = Math.hypot(x - (sx + t * (ex - sx)), y - (sy + t * (ey - sy)));
        if (d < 1.8) v = 62 + n;
        else if (d < 3.4) v += 34;
      }
      if (kind === '찍힘') {
        const d = Math.hypot(x - sx, y - sy);
        if (d < radius) v = 84 + (d / radius) * 40 + n;
        else if (d < radius + 2.5) v += 40;
      }
      const c = Math.max(0, Math.min(255, v));
      return [c, Math.min(255, c + 2), Math.min(255, c + 5)];
    },
    HEIGHT,
  );
  const defect =
    kind === '긁힘'
      ? { x: sx - 5, y: sy - 5, w: ex - sx + 10, h: ey - sy + 10 }
      : kind === '찍힘'
        ? { x: sx - radius - 3, y: sy - radius - 3, w: radius * 2 + 6, h: radius * 2 + 6 }
        : null;
  return {
    data,
    defect,
    scratch:
      kind === '긁힘'
        ? [
            [sx, sy],
            [ex, ey],
          ]
        : null,
  };
}

/** 이름표 폴더별로 사진을 쓴다. 폴더 이름이 이름표가 된다. */
export function labelled(root: string, counts: Partial<Record<Kind, number>>, seed: number) {
  let n = seed;
  for (const [kind, count] of Object.entries(counts) as [Kind, number][]) {
    mkdirSync(join(root, kind), { recursive: true });
    for (let i = 0; i < count; i++, n++)
      writeFileSync(
        join(root, kind, `plate-${String(n).padStart(4, '0')}.png`),
        part(n, kind).data,
      );
  }
  return root;
}

/** 이름에 정답을 넣은 검사 사진: 화면의 장수를 따로 셀 수 있다. */
export function unlabelled(root: string, kinds: Kind[], seed: number, prefix = 'lot') {
  mkdirSync(root, { recursive: true });
  const names = { 양품: 'good', 긁힘: 'scratch', 찍힘: 'dent' } as const;
  return kinds.map((kind, i) => {
    const name = `${prefix}-${String(i + 1).padStart(3, '0')}-${names[kind]}.png`;
    const data = part(seed + i, kind).data;
    writeFileSync(join(root, name), data);
    return { name, kind, data, path: join(root, name) };
  });
}
