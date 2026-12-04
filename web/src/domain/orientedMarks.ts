import type { Mark } from '../api/types';
import {
  cornersPercent,
  envelopePercent,
  headVector,
  type PixelSize,
  type Rotated,
} from './rotated';

/** 회전 박스를 사진 위에 덧그리는 표시로. 머리 방향을 알면 중심에서 머리 쪽으로 화살표가 붙는다. */
export function rotatedMark(
  r: Rotated,
  size: PixelSize,
  extra: Pick<Mark, 'tone'> & Partial<Pick<Mark, 'dashed' | 'pattern' | 'label'>>,
): Mark {
  const env = envelopePercent(r, size);
  const head = headVector(r);
  const mark: Mark = {
    shape: 'polygon',
    ...env,
    points: cornersPercent(r, size),
    ...extra,
  };
  if (head) {
    const half = r.width / 2;
    mark.head = {
      from: { x: (r.cx / size.width) * 100, y: (r.cy / size.height) * 100 },
      to: {
        x: ((r.cx + head.x * half) / size.width) * 100,
        y: ((r.cy + head.y * half) / size.height) * 100,
      },
    };
  }
  return mark;
}

/** 서버 후보(원본 픽셀)의 표시: 회전 박스면 다각형, 아니면 축 정렬 사각형 */
export function candidateMark(
  box: { x: number; y: number; w: number; h: number; rotated?: Rotated | null },
  size: PixelSize,
  extra: Pick<Mark, 'tone'> & Partial<Pick<Mark, 'dashed' | 'pattern' | 'label'>>,
): Mark {
  if (box.rotated) return rotatedMark(box.rotated, size, extra);
  return {
    shape: 'rect',
    x: (box.x / size.width) * 100,
    y: (box.y / size.height) * 100,
    w: (box.w / size.width) * 100,
    h: (box.h / size.height) * 100,
    ...extra,
  };
}
