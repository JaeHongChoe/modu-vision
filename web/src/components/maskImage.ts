import type { Raster } from '../domain/mask';
import type { MaskInfo } from '../api/segmentation';

export class MaskChanged extends Error {}

export function maskSource({ maskUrl, revision }: MaskInfo) {
  if (maskUrl.startsWith('data:')) return maskUrl;
  return maskUrl + (maskUrl.includes('?') ? '&' : '?') + 'expectedRevision=' + revision;
}

/**
 * 서버의 마스크 PNG(단일 채널)를 래스터로 읽는다. 픽셀 값 0은 배경, n은 그 사진의 maskClasses[n-1]이다.
 * width·height를 주면 PNG 크기가 같은지 확인한다 (다르면 오류).
 */
export async function decodeMask(url: string, width?: number, height?: number): Promise<Raster> {
  if (/[?&]expectedRevision=/.test(url)) {
    const response = await fetch(url, { cache: 'no-store' });
    if (response.status === 409) throw new MaskChanged();
    if (!response.ok) throw new Error('mask');
    const src = URL.createObjectURL(await response.blob());
    try {
      return await readMask(src, width, height);
    } finally {
      URL.revokeObjectURL(src);
    }
  }
  return readMask(url, width, height);
}

async function readMask(url: string, width?: number, height?: number): Promise<Raster> {
  const img = new Image();
  img.src = url;
  await img.decode();
  const w = img.naturalWidth;
  const h = img.naturalHeight;
  if ((width !== undefined && w !== width) || (height !== undefined && h !== height))
    throw new Error('size');
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  if (!ctx) throw new Error('canvas');
  ctx.drawImage(img, 0, 0);
  const rgba = ctx.getImageData(0, 0, w, h).data;
  const data = new Uint8Array(w * h);
  for (let i = 0; i < data.length; i++) data[i] = rgba[i * 4] as number;
  return { width: w, height: h, data };
}
