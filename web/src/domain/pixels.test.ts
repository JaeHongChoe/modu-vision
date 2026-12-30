import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  BLOCK,
  blockOf,
  cachedBlock,
  forgetBlocks,
  loadBlock,
  photoPixels,
  pixelsFor,
  valueIn,
  type PixelBlock,
  type PixelSource,
} from './pixels';

function block(width: number, height: number, gray = false): PixelBlock {
  const data = new Uint8ClampedArray(width * height * 4);
  for (let y = 0; y < height; y++)
    for (let x = 0; x < width; x++) {
      const i = (y * width + x) * 4;
      data[i] = x % 256;
      data[i + 1] = y % 256;
      data[i + 2] = (x + y) % 256;
      data[i + 3] = 255;
    }
  return { width, height, data, gray };
}

afterEach(() => forgetBlocks());

describe('픽셀 블록 좌표', () => {
  it('원본 좌표를 BLOCK 단위 블록으로 나눈다', () => {
    expect(blockOf(0, 0)).toEqual({ bx: 0, by: 0 });
    expect(blockOf(BLOCK - 1, BLOCK)).toEqual({ bx: 0, by: 1 });
    expect(blockOf(3000, 2000)).toEqual({ bx: 11, by: 7 });
  });

  it('블록 안의 값을 그 자리에서 읽는다 (색은 세 값, 회색은 한 값)', () => {
    const b = block(BLOCK, BLOCK);
    // 원본 (300, 260) = 블록 (1, 1)의 (44, 4)
    expect(valueIn(b, BLOCK + 44, BLOCK + 4)).toEqual({ rgb: [44, 4, 48] });
    expect(valueIn(block(BLOCK, BLOCK, true), 7, 9)).toEqual({ gray: 7 });
  });

  it('사진 가장자리에서 잘린 블록 밖은 값이 없다', () => {
    const edge = block(100, 50);
    expect(valueIn(edge, 2 * BLOCK + 99, 49)).toEqual({ rgb: [99, 49, 148] });
    expect(valueIn(edge, 2 * BLOCK + 100, 10)).toBeNull();
    expect(valueIn(edge, 2 * BLOCK + 10, 50)).toBeNull();
  });
});

describe('값 읽는 방법 고르기', () => {
  it('원본 크기를 모르는 사진과 저장한 미리 보기에서 원본 색을 추정하지 않는다', () => {
    const url = '/api/v2/projects/p1/photos/ph_1/preview';
    const photo = { id: 'ph_1', file: 'part.png', url, preview: url };
    expect(photoPixels(photo)).toBeNull();
    const recorded = '/api/v2/projects/p1/models/m1/evidence/photos/ph_1/preview';
    expect(
      photoPixels({
        ...photo,
        url: recorded,
        preview: recorded,
        original: { url: recorded, width: 6144, height: 3072 },
      }),
    ).toBeNull();
  });
  it('서버 사진이면 원본의 무손실 블록 주소를 쓴다 (줄인 사진·원본 해상도 주소 모두)', () => {
    const a = pixelsFor('/api/v2/projects/p1/photos/ph_1/preview?size=2048', null);
    const b = pixelsFor('/api/v2/projects/p1/photos/ph_1/full.jpg', null);
    expect(a?.key).toBe('/api/v2/projects/p1/photos/ph_1/pixels');
    expect(b).toBe(a);
    const c = pixelsFor('/api/v2/projects/p1/inspections/j9/photos/12/view/base.jpg', null);
    expect(c?.key).toBe('/api/v2/projects/p1/inspections/j9/photos/12/pixels');
    const d = pixelsFor('/api/v2/projects/p1/inspections/j9/photos/12/image?overlay=true', null);
    expect(d?.key).toBe(c?.key);
  });

  it('화면에 보인 사진 파일을 가리키는 주소면 그 파일의 블록만 읽는다', async () => {
    const photo = '/api/v2/projects/p1/inspections/j9/photos/12';
    const asked: string[] = [];
    vi.stubGlobal('fetch', async (url: string) => {
      asked.push(url);
      return new Response(null, { status: 409 });
    });
    try {
      const old = pixelsFor(`${photo}/view/base.jpg?content=${'a'.repeat(64)}`, null)!;
      const now = pixelsFor(`${photo}/view/base.jpg?content=${'b'.repeat(64)}`, null)!;
      expect(old.key).not.toBe(now.key);
      await expect(loadBlock(old, 0, 1)).rejects.toThrow();
      expect(asked).toEqual([`${photo}/pixels/0/1.png?content=${'a'.repeat(64)}`]);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('서버 주소가 아닌 그림은 원본 크기일 때만 그림에서 읽는다 (줄인 그림의 값을 원본 값으로 보이지 않는다)', () => {
    const size = { width: 640, height: 480 };
    expect(pixelsFor('data:image/svg+xml,<svg/>', size)).toBeNull();
    expect(pixelsFor('data:image/svg+xml,<svg/>', size, { fullResolution: true })).not.toBeNull();
    expect(pixelsFor('data:image/svg+xml,<svg/>', null, { fullResolution: true })).toBeNull();
    expect(pixelsFor(undefined, size)).toBeNull();
  });
});

describe('블록 기억', () => {
  it('같은 블록은 한 번만 받고, 받은 뒤에는 바로 꺼낸다', async () => {
    let calls = 0;
    const source: PixelSource = {
      key: 'k1',
      read: async () => {
        calls += 1;
        return block(BLOCK, BLOCK);
      },
    };
    expect(cachedBlock(source, 0, 0)).toBeNull();
    const [a, b] = await Promise.all([loadBlock(source, 0, 0), loadBlock(source, 0, 0)]);
    expect(a).toBe(b);
    expect(calls).toBe(1);
    expect(cachedBlock(source, 0, 0)).toBe(a);
    await loadBlock(source, 1, 0);
    expect(calls).toBe(2);
  });

  it('받지 못한 블록은 기억하지 않아 다음에 다시 묻는다', async () => {
    let calls = 0;
    const source: PixelSource = {
      key: 'k2',
      read: async () => {
        calls += 1;
        if (calls === 1) throw new Error('503');
        return block(10, 10);
      },
    };
    await expect(loadBlock(source, 0, 0)).rejects.toThrow('503');
    expect(cachedBlock(source, 0, 0)).toBeNull();
    await expect(loadBlock(source, 0, 0)).resolves.toMatchObject({ width: 10 });
    expect(calls).toBe(2);
  });
});
