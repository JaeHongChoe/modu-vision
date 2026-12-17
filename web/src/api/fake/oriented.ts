import type { AlignedCrop, OrientedJudgment, OrientedMetrics } from '../oriented';
import type { Results } from '../types';
import { rotatedMark } from '../../domain/orientedMarks';
import { encodePng } from './png';
import { photoDataUrl } from './photoArt';

/** 가짜 서버의 회전 박스 지표 (합성 값). 서버 oriented_metrics.summarize와 같은 모양이다. */
export const FAKE_ORIENTED: OrientedMetrics = {
  photos: 24,
  truthBoxes: 52,
  candidateFloor: 'inspection_policy',
  budgets: [
    [1, 0.596, 0.346, 0.488, 31, 2.3, 5.9],
    [3, 0.788, 0.538, 0.502, 41, 2.3, 5.9],
    [5, 0.788, 0.615, 0.511, 41, 2.4, 6.1],
    [10, 0.788, 0.654, 0.517, 41, 2.4, 6.1],
  ].map(([budget, pointing, iou50, mean, angleCount, median, p90]) => ({
    budget: budget as number,
    threshold: 0.5,
    falsePerPhoto: budget as number,
    pointingRecall: pointing as number,
    iou50Recall: iou50 as number,
    matched: Math.round((pointing as number) * 52),
    meanRotatedIoU: mean as number,
    angleCount: angleCount as number,
    angleMedian: median as number,
    angleP90: p90 as number,
  })),
};

/** 회전 박스 모델의 결과로 바꾼다: 지표를 붙이고, 잘못 찾은 후보 하나를 회전한 상자로 보인다. */
export function fakeOrientedResults(results: Results): Results {
  const size = { width: 1000, height: 750 };
  const url = photoDataUrl({ kind: 'plate', seed: 905 });
  const tilted = rotatedMark(
    { cx: 520, cy: 380, width: 240, height: 56, angle: 28, direction: true },
    size,
    { tone: 'bad', pattern: 'dotted' },
  );
  return {
    ...results,
    detection: {
      split: 'val',
      oriented: FAKE_ORIENTED,
      mistakes: [
        {
          photo: { id: 'fake-rot', file: 'IMG_014.jpg', url, original: { url, ...size } },
          marks: [tilted],
          missed: 0,
          false: 1,
        },
      ],
    },
  };
}

/** 새 사진의 회전 판정. 사진 크기로 정렬됨/재검을 갈라 두 경우를 모두 볼 수 있다. */
export function fakeOrientedJudgment(seed: number, directionEnabled: boolean): OrientedJudgment {
  const ok = seed % 2 === 0;
  return {
    alignment: ok
      ? { verdict: 'ALIGNED', mode: 'axis', angle: 23.4, confidence: 0.87 }
      : { verdict: 'REVIEW', reason: 'ambiguous_axis', confidence: 0.41 },
    upright: directionEnabled
      ? { verdict: 'REVIEW', reason: 'direction_unverified', confidence: 0.87 }
      : null,
    candidates: [
      {
        cls: '긁힘',
        confidence: 0.91,
        axisConfidence: ok ? 0.87 : 0.41,
        headScore: directionEnabled ? 0.34 : null,
        rotated: {
          cx: 480,
          cy: 360,
          width: 220,
          height: 48,
          angle: 23.4,
          direction: directionEnabled ? true : null,
        },
      },
    ],
  };
}

/** 수평으로 정렬한 크롭 (합성 줄무늬 PNG) */
export function fakeCrop(): AlignedCrop {
  const w = 220;
  const h = 48;
  const px = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      const band = Math.floor(x / 22) % 2 === 0;
      px[i] = band ? 70 : 120;
      px[i + 1] = band ? 90 : 140;
      px[i + 2] = band ? 130 : 170;
      px[i + 3] = 255;
    }
  return {
    blob: new Blob([encodePng(w, h, 4, px) as BlobPart], { type: 'image/png' }),
    angle: 23.4,
    confidence: 0.87,
  };
}
