import { mkdirSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { setImmediate } from 'node:timers/promises';
import { promisify } from 'node:util';
import { deflate, deflateSync } from 'node:zlib';

/** 외부 라이브러리 없이 작은 RGB PNG를 만든다. */
function crc32(buf: Buffer): number {
  let c = ~0;
  for (const byte of buf) {
    c ^= byte;
    for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xedb88320 : c >>> 1;
  }
  return ~c >>> 0;
}

function chunk(type: string, data: Buffer): Buffer {
  const head = Buffer.alloc(8);
  head.writeUInt32BE(data.length, 0);
  head.write(type, 4, 'ascii');
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(Buffer.concat([head.subarray(4), data])), 0);
  return Buffer.concat([head, data, crc]);
}

/** 한 장짜리 무압축 단색 TIFF. */
export function grayTiff(width: number, height: number, bits: 8 | 16 = 8): Buffer {
  const size = (width * height * bits) / 8;
  const offset = 8 + 2 + 9 * 12 + 4;
  const image = Buffer.alloc(offset + size);
  image.write('II');
  image.writeUInt16LE(42, 2);
  image.writeUInt32LE(8, 4);
  const tags = [
    [256, 4, width],
    [257, 4, height],
    [258, 3, bits],
    [259, 3, 1],
    [262, 3, 1],
    [273, 4, offset],
    [277, 3, 1],
    [278, 4, height],
    [279, 4, size],
  ] as const;
  image.writeUInt16LE(tags.length, 8);
  tags.forEach(([key, type, value], i) => {
    const start = 10 + i * 12;
    image.writeUInt16LE(key, start);
    image.writeUInt16LE(type, start + 2);
    image.writeUInt32LE(1, start + 4);
    image.writeUInt32LE(value, start + 8);
  });
  image.fill(192, offset);
  for (let y = 0; y < height; y++) {
    const start = offset + ((width * y + Math.floor(width / 4)) * bits) / 8;
    image.fill(43, start, start + bits);
  }
  return image;
}

/** 첫 장은 깨끗하고 두 번째 장에만 흠집이 있다. */
export function twoPageTiff(width: number, height: number): Buffer {
  const first = grayTiff(width, height);
  const second = Buffer.from(first.subarray(8));
  const pixels = first.length - width * height;
  first.fill(192, pixels);
  first.writeUInt32LE(first.length, pixels - 4);
  // 두 번째 장의 화소 위치도 파일 첫 바이트에서 센다.
  second.writeUInt32LE(first.length + pixels - 8, 2 + 5 * 12 + 8);
  return Buffer.concat([first, second]);
}

type Pixel = (x: number, y: number) => [number, number, number];

function fillRow(raw: Buffer, size: number, y: number, pixel: Pixel) {
  raw[y * (size * 3 + 1)] = 0;
  for (let x = 0; x < size; x++) {
    const [r, g, b] = pixel(x, y);
    raw.set([r, g, b], y * (size * 3 + 1) + 1 + x * 3);
  }
}

function pngFile(size: number, height: number, packed: Buffer): Buffer {
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(size, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr.set([8, 2, 0, 0, 0], 8);
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', ihdr),
    chunk('IDAT', packed),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

export function png(size: number, pixel: Pixel, height = size): Buffer {
  const raw = Buffer.alloc((size * 3 + 1) * height);
  for (let y = 0; y < height; y++) fillRow(raw, size, y, pixel);
  return pngFile(size, height, deflateSync(raw));
}

/**
 * 만드는 데 몇 초가 걸리는 큰 사진. png()와 같은 바이트를 돌려주지만 몇 줄마다 Node의 다른 일을 먼저 하게 한다.
 * 그래야 그사이 서버가 닫은 연결을 fetch가 알고 버린다 (서버는 5초, fetch는 4초 쉰 연결을 닫는다).
 */
export async function largePng(size: number, pixel: Pixel, height = size): Promise<Buffer> {
  const raw = Buffer.alloc((size * 3 + 1) * height);
  for (let y = 0; y < height; y++) {
    fillRow(raw, size, y, pixel);
    if (y % 16 === 15) await setImmediate();
  }
  return pngFile(size, height, await promisify(deflate)(raw));
}

/** 시드가 다르면 바이트도 달라서 서버가 중복으로 보지 않는다. */
function rng(seed: number) {
  let s = seed >>> 0 || 1;
  return () => {
    s ^= s << 13;
    s >>>= 0;
    s ^= s >>> 17;
    s ^= s << 5;
    s >>>= 0;
    return s / 0x100000000;
  };
}

/**
 * 정상: 밝은 바탕에 둥근 부품. 불량: 같은 모양에 어두운 긁힘이 가로지른다.
 * covered: 비율로 준 사각형 [왼쪽, 위, 오른쪽, 아래]을 서버가 가린 곳에 칠하는 회색으로 칠한다.
 */
export function partImage(
  seed: number,
  defect: boolean,
  covered?: readonly [number, number, number, number],
): Buffer {
  const r = rng(seed);
  const cx = 28 + r() * 8;
  const cy = 28 + r() * 8;
  const noise = Array.from({ length: 64 * 64 }, () => r() * 18);
  const [left, top, right, bottom] = (covered ?? [1, 1, 0, 0]).map((edge) =>
    Math.floor(edge * 64),
  ) as [number, number, number, number];
  return png(64, (x, y) => {
    if (x >= left && x <= right && y >= top && y <= bottom) return [128, 128, 128];
    const n = noise[y * 64 + x] ?? 0;
    const d = Math.hypot(x - cx, y - cy);
    let rgb: [number, number, number] = d < 20 ? [150, 155, 165] : [225, 225, 220];
    if (defect && Math.abs(y - x - 4) < 2 && d < 24) rgb = [40, 30, 30];
    return [Math.min(255, rgb[0] + n), Math.min(255, rgb[1] + n), Math.min(255, rgb[2] + n)];
  });
}

/**
 * 양품은 초록, 불량은 붉은 단색 사진. 사전 학습 파일이 없는 작은 모델도 가려 배운다. 짧은 자동 학습(5회차)은
 * 종류마다 160장쯤 있어야 하고, 그보다 적으면 남길 회차가 없어 실패로 끝난다.
 */
export function colourImage(seed: number, defect: boolean): Buffer {
  const [r, g, b] = defect ? ([200, 60, 50] as const) : ([110, 130, 60] as const);
  return png(64, (x, y) => (x + y * 64 === seed % 4096 ? [0, 0, 0] : [r + (seed % 8), g, b]));
}

/**
 * dir/dataset/<이름표>/*.png 와 사진이 아닌 파일 하나. 반환: 올릴 폴더 경로.
 * labels: 이름표 폴더 이름들(기본 정상·불량). duplicate: 첫 이름표의 첫 사진을 다른 이름으로 한 번 더 넣는다.
 */
export function writeFolder(
  dir: string,
  perLabel: number,
  labels: readonly string[] = ['정상', '불량'],
  duplicate = false,
  seed = 100,
  image = partImage,
): string {
  const root = join(dir, 'dataset');
  labels.forEach((label, li) => {
    mkdirSync(join(root, label), { recursive: true });
    for (let i = 0; i < perLabel; i++)
      writeFileSync(
        join(root, label, `p${li}-${i + 1}.png`),
        image(seed + li * 400 + i, li % 2 === 1),
      );
  });
  if (duplicate && labels[0])
    writeFileSync(join(root, labels[0], 'copy-of-first.png'), image(seed, false));
  writeFileSync(join(root, '메모.txt'), '사진이 아닌 파일 (서버가 제외해야 함)');
  return root;
}

/**
 * 영역 분할 시험 사진: 어두운 바탕에 붉은 사각 결함 하나, 결함 위치는 사진마다 조금씩 다르다.
 * dir/seg/ 에 사진 count장(앞의 clean장은 결함 없음)과 같은 이름의 LabelMe JSON을 쓴다.
 * 결함 종류는 'pit'과 'dent'를 번갈아 쓴다. 반환: 올릴 폴더 경로.
 */
export function writeSegmentationSet(dir: string, count: number, clean = 4): string {
  const root = join(dir, 'seg');
  mkdirSync(root, { recursive: true });
  for (let i = 0; i < count; i++) {
    const defective = i >= clean;
    const x = 12 + (i % 14) * 2;
    const y = 15 + (i % 10);
    const noise = rng(500 + i);
    const grain = Array.from({ length: 96 * 96 }, () => Math.floor(noise() * 10));
    const image = png(96, (px, py) => {
      const inside = defective && px >= x && px <= x + 34 && py >= y && py <= y + 34;
      const g = grain[py * 96 + px] ?? 0;
      return inside ? [230, 50 + g, 25] : [20 + (i % 9) + g, 25 + g, 25];
    });
    const name = `s${String(i).padStart(2, '0')}`;
    writeFileSync(join(root, `${name}.png`), image);
    const points = [
      [x, y],
      [x + 34, y],
      [x + 34, y + 34],
      [x, y + 34],
    ];
    writeFileSync(
      join(root, `${name}.json`),
      JSON.stringify({
        version: '5.0.0',
        flags: {},
        imagePath: `${name}.png`,
        imageHeight: 96,
        imageWidth: 96,
        shapes: defective
          ? [{ label: i % 2 === 0 ? 'pit' : 'dent', points, shape_type: 'polygon', flags: {} }]
          : [],
      }),
    );
  }
  return root;
}

/** 등록한 폴더의 사진만 비운다. 폴더를 새로 만들면 서버는 등록한 폴더가 바뀌었다고 알리고, 뒤의 시험이 그 안내를 만난다. */
export function emptyInspectionFolder(dir: string): void {
  mkdirSync(dir, { recursive: true });
  for (const name of readdirSync(dir)) rmSync(join(dir, name), { recursive: true, force: true });
}

/** 검사용 사진 폴더: 정상·불량 사진 count장과 열 수 없는 파일 하나(서버가 재검으로 남겨야 한다) */
export function writeInspectionPhotos(dir: string, count: number, withCorrupt = true): string {
  mkdirSync(dir, { recursive: true });
  for (let i = 0; i < count; i++)
    writeFileSync(
      join(dir, `part-${String(i).padStart(3, '0')}.png`),
      partImage(9000 + i, i % 3 === 0),
    );
  if (withCorrupt) writeFileSync(join(dir, 'broken.png'), 'not an image');
  return dir;
}
