import type { Page } from '@playwright/test';
import { png } from './images';
import { api } from './site-helpers';

/** 새 표시가 그려진 뒤부터 페이지 시계로 0.4초를 센다. */
export async function waitForMarks(page: Page) {
  const painted = await page.evaluate(async () => {
    await new Promise(requestAnimationFrame);
    await new Promise(requestAnimationFrame);
    return performance.now();
  });
  await page.waitForFunction((at) => performance.now() - at >= 400, painted);
}

/**
 * 사진을 본 것으로 셀 때까지 기다린다. 화면은 본 시간을 눈금마다 0.1초까지만 세므로, 바쁜 기계에서는 사진이 나온 뒤
 * 0.4초가 지나도 아직 다 세지 않았을 수 있다. 그때 누른 ‘불량 없음’은 저장하지 않고 한 번 더 묻는다.
 */
export const waitForSeen = (page: Page) =>
  page.waitForFunction(
    () => Number(document.querySelector<HTMLElement>('[data-share-seen]')?.dataset.shareSeen) > 0,
  );

/** 라벨 초안 시험과 라벨링 시간 측정의 합성 사진 (240×160). */
export const W = 240;
export const H = 160;
/** 한 사진에 같은 패드 네 개 (사진마다 조금씩 옮긴다) */
export const PADS = [
  [30, 30],
  [150, 28],
  [36, 104],
  [160, 100],
] as const;
export const SIDE = 26;

export function padPhoto(seed: number) {
  const dx = (seed % 3) * 3;
  const dy = (seed % 2) * 4;
  const pads = PADS.map(([x, y]) => [x + dx, y + dy] as const);
  const buffer = png(
    W,
    (x, y) => {
      const n = (x * 7 + y * 13 + seed * 17) % 9;
      for (const [px, py] of pads) {
        const u = x - px;
        const v = y - py;
        if (u < 0 || v < 0 || u >= SIDE || v >= SIDE) continue;
        const r = Math.hypot(u - SIDE / 2, v - SIDE / 2);
        if (r > 8 && r < 12) return [40 + n, 42 + n, 45 + n];
        if (v >= 11 && v < 15 && u >= 4 && u < 22) return [70 + n, 70 + n, 72 + n];
        return [205 + n, 205 + n, 200 + n];
      }
      return [170 + n, 172 + n, 168 + n];
    },
    H,
  );
  return { buffer, pads };
}

export type Ellipse = { x: number; y: number; rx: number; ry: number };

/** 밝은 바탕에 어두운 타원 하나. seed가 없으면 가운데의 큰 타원, 있으면 사진마다 다른 자리와 크기. */
export function blobPhoto(seed?: number) {
  const c: Ellipse =
    seed === undefined
      ? { x: 120, y: 80, rx: 46, ry: 28 }
      : {
          x: 60 + ((seed * 37) % 120),
          y: 45 + ((seed * 23) % 70),
          rx: 16 + ((seed * 11) % 24),
          ry: 11 + ((seed * 7) % 16),
        };
  const inside = (x: number, y: number) => ((x - c.x) / c.rx) ** 2 + ((y - c.y) / c.ry) ** 2 <= 1;
  const buffer = png(
    W,
    (x, y) => {
      const n = (x * 5 + y * 3 + (seed ?? 0) * 11) % 7;
      return inside(x, y) ? [60 + n, 52 + n, 50 + n] : [214 + n, 214 + n, 210 + n];
    },
    H,
  );
  return { buffer, ellipse: c, inside, box: [c.x - c.rx, c.y - c.ry, 2 * c.rx, 2 * c.ry] as const };
}

export const iou = (a: readonly number[], b: readonly number[]) => {
  const ix = Math.max(0, Math.min(a[0]! + a[2]!, b[0]! + b[2]!) - Math.max(a[0]!, b[0]!));
  const iy = Math.max(0, Math.min(a[1]! + a[3]!, b[1]! + b[3]!) - Math.max(a[1]!, b[1]!));
  return (ix * iy) / (a[2]! * a[3]! + b[2]! * b[3]! - ix * iy);
};

export type ApiPhoto = {
  id: string;
  name: string;
  revision: number;
  reviewed: boolean;
  boxes?: { x: number; y: number; w: number; h: number; cls: string }[];
  maskClasses?: string[];
};

/** 프로젝트의 사진 (파일 이름 순서) */
export const photosOf = async (id: string) =>
  (await api<{ items: ApiPhoto[] }>(`/projects/${id}/photos`)).items.sort((a, b) =>
    a.name.localeCompare(b.name),
  );
