/**
 * 포인터 아래 원본 픽셀 값. 화면의 사진은 줄인 사진이거나 JPEG라 화면에서 읽은 값은 저장된 값과 다를 수 있다.
 * 서버 사진은 원본을 무손실 PNG 블록(BLOCK × BLOCK, EXIF 방향 적용)으로 받아 읽는다. 블록은 한 번 받으면 기억하므로
 * 같은 블록 안에서 포인터를 움직여도 서버에 다시 묻지 않는다. 서버 주소가 아닌 사진(가짜 자료)은 그 그림이 원본 크기일 때만
 * 그림에서 직접 읽는다. 밝기·대비 조정은 값에 영향을 주지 않는다.
 */

import type { Photo } from '../api/types';
import { photoRenditions } from './photoRenditions';

export const BLOCK = 256;

export interface PixelBlock {
  width: number;
  height: number;
  /** RGBA, 한 줄씩 */
  data: Uint8ClampedArray;
  gray: boolean;
}

export type PixelValue = { gray: number } | { rgb: [number, number, number] };

export interface PixelSource {
  /** 같은 사진이면 같은 값 (블록 기억의 열쇠) */
  key: string;
  read: (bx: number, by: number) => Promise<PixelBlock>;
}

export function blockOf(x: number, y: number): { bx: number; by: number } {
  return { bx: Math.floor(x / BLOCK), by: Math.floor(y / BLOCK) };
}

/** 블록 안 원본 좌표 (x, y)의 값. 블록 밖이면 null */
export function valueIn(block: PixelBlock, x: number, y: number): PixelValue | null {
  const lx = x - Math.floor(x / BLOCK) * BLOCK;
  const ly = y - Math.floor(y / BLOCK) * BLOCK;
  if (lx < 0 || ly < 0 || lx >= block.width || ly >= block.height) return null;
  const i = (ly * block.width + lx) * 4;
  const r = block.data[i] ?? 0;
  if (block.gray) return { gray: r };
  return { rgb: [r, block.data[i + 1] ?? 0, block.data[i + 2] ?? 0] };
}

/* ---------- 블록 기억 (모든 사진 합쳐 최근 블록 몇 개) ---------- */

const KEEP = 192;
const blocks = new Map<string, Promise<PixelBlock>>();
const ready = new Map<string, PixelBlock>();

function remember(id: string, p: Promise<PixelBlock>) {
  blocks.set(id, p);
  while (blocks.size > KEEP) {
    const first = blocks.keys().next().value as string;
    blocks.delete(first);
    ready.delete(first);
  }
}

/** 이미 받은 블록 (없으면 null). 화면은 이것으로 바로 값을 보인다. */
export function cachedBlock(source: PixelSource, bx: number, by: number): PixelBlock | null {
  return ready.get(`${source.key}|${bx}|${by}`) ?? null;
}

/** 블록을 받는다 (같은 블록을 동시에 두 번 받지 않는다). 실패하면 기억하지 않아 다음에 다시 묻는다. */
export function loadBlock(source: PixelSource, bx: number, by: number): Promise<PixelBlock> {
  const id = `${source.key}|${bx}|${by}`;
  const known = blocks.get(id);
  if (known) return known;
  const p = source.read(bx, by).then(
    (b) => {
      ready.set(id, b);
      return b;
    },
    (e: unknown) => {
      blocks.delete(id);
      throw e;
    },
  );
  remember(id, p);
  return p;
}

/** 시험용: 기억을 비운다 */
export function forgetBlocks() {
  blocks.clear();
  ready.clear();
}

/* ---------- 읽는 방법 ---------- */

/** 그림의 (sx, sy, sw, sh) 자리를 w × h 캔버스에 그대로(보간 없이) 옮겨 RGBA를 읽는다. */
function rgbaOf(
  image: CanvasImageSource,
  [sx, sy, sw, sh]: [number, number, number, number],
  w: number,
  h: number,
) {
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  if (!ctx) throw new Error('canvas');
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(image, sx, sy, sw, sh, 0, 0, w, h);
  return ctx.getImageData(0, 0, w, h).data;
}

/** 서버의 무손실 블록 (`…/pixels/{bx}/{by}.png`). content는 화면에 보인 사진 파일의 식별값이다. */
export function serverPixels(root: string, content?: string): PixelSource {
  const pin = content ? `?content=${content}` : '';
  return {
    key: root + pin,
    read: async (bx, by) => {
      const res = await fetch(`${root}/${bx}/${by}.png${pin}`, { credentials: 'same-origin' });
      if (!res.ok) throw new Error(`pixels ${res.status}`);
      const gray = res.headers.get('X-Pixel-Format') === 'gray';
      // 색 공간 변환과 미리 곱한 알파를 끄면 PNG의 값이 그대로 나온다.
      const bitmap = await createImageBitmap(await res.blob(), {
        colorSpaceConversion: 'none',
        premultiplyAlpha: 'none',
      });
      try {
        const { width, height } = bitmap;
        const data = rgbaOf(bitmap, [0, 0, width, height], width, height);
        return { width: bitmap.width, height: bitmap.height, data, gray };
      } finally {
        bitmap.close();
      }
    },
  };
}

/** 원본 크기 그대로인 그림에서 직접 읽는다 (서버 주소가 없는 사진). */
export function imagePixels(
  src: string,
  size: { width: number; height: number },
  displayed?: HTMLImageElement,
): PixelSource {
  let loaded: Promise<HTMLImageElement> | null = displayed ? Promise.resolve(displayed) : null;
  const image = () =>
    (loaded ??= new Promise<HTMLImageElement>((done, fail) => {
      const img = new Image();
      img.onload = () => done(img);
      img.onerror = () => fail(new Error('image'));
      img.src = src;
    }));
  return {
    key: `img:${src.length}:${src.slice(0, 64)}:${src.slice(-64)}`,
    read: async (bx, by) => {
      const img = await image();
      const kx = (img.naturalWidth || size.width) / size.width;
      const ky = (img.naturalHeight || size.height) / size.height;
      const x0 = bx * BLOCK;
      const y0 = by * BLOCK;
      const w = Math.min(BLOCK, size.width - x0);
      const h = Math.min(BLOCK, size.height - y0);
      if (w <= 0 || h <= 0) throw new Error('outside');
      const data = rgbaOf(img, [x0 * kx, y0 * ky, w * kx, h * ky], w, h);
      return { width: w, height: h, data, gray: false };
    },
  };
}

const SERVER_PHOTO =
  /^(.*\/projects\/[^/]+\/(?:inspections\/[^/]+\/)?photos\/[^/?#]+)\/(?:original|thumbnail|preview|full\.jpg|image|view\/base\.jpg)(?:[?#].*)?$/;

const made = new Map<string, PixelSource>();

/**
 * 사진 주소에서 값 읽는 방법을 고른다. 서버 사진이면 무손실 블록, 아니면 그림이 원본 크기일 때만 그림에서 읽는다.
 * 고를 수 없으면 null (좌표만 보인다).
 */
export function pixelsFor(
  url: string | undefined,
  size: { width: number; height: number } | null,
  opts: { fullResolution?: boolean } = {},
): PixelSource | null {
  if (!url) return null;
  const m = SERVER_PHOTO.exec(url);
  const content = m ? /[?&]content=([0-9a-f]+)/.exec(url)?.[1] : undefined;
  const root = m ? `${m[1]}/pixels` : null;
  const key = root ? root + (content ?? '') : opts.fullResolution && size ? `img|${url}` : null;
  if (!key) return null;
  const hit = made.get(key);
  if (hit) return hit;
  const source = root ? serverPixels(root, content) : imagePixels(url, size!);
  made.set(key, source);
  if (made.size > 64) made.delete(made.keys().next().value as string);
  return source;
}

/** 프로젝트 사진의 값 읽는 방법 (크게 보기, 박스 편집기) */
export function photoPixels(photo: Photo): PixelSource | null {
  // 줄인 사진 위의 좌표로 다른 곳의 원본 픽셀을 읽지 않는다.
  if (!photo.original) return null;
  const r = photoRenditions(photo);
  return pixelsFor(r.detail ?? r.base, photo.original, {
    fullResolution: !r.detail && !r.baseLongSide && photo.original.url !== photo.preview,
  });
}
