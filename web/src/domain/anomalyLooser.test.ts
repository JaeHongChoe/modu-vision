import { describe, expect, it } from 'vitest';
import type { AnomalyPhoto, AnomalyResults } from '../api/anomaly';
import { addedPassPhotos, automaticPassThreshold } from './anomaly';

const photo = (label: 'good' | 'defect', split: 'test' | 'val', score: number | null) =>
  ({ label, split, score }) as AnomalyPhoto;

describe('합격이 쉬워지는 이상 점수 기준', () => {
  const photos = [
    photo('good', 'val', 0.1),
    photo('good', 'val', 0.2),
    photo('good', 'val', 0.3),
    photo('good', 'val', 0.4),
    photo('good', 'val', null),
    photo('good', 'test', 0.5),
    photo('defect', 'test', 0.45),
    photo('defect', 'test', 0.6),
  ];

  it('새로 합격 후보가 되는 사진만 세고 그중 불량을 따로 센다', () => {
    expect(addedPassPhotos(photos, 0.4, 0.6)).toEqual({ total: 8, photos: 3, defects: 1 });
    // 기준과 점수가 같은 사진은 합격 후보가 아니다
    expect(addedPassPhotos(photos, 0.45, 0.5)).toEqual({ total: 8, photos: 1, defects: 1 });
    expect(addedPassPhotos(photos, 0.5, 0.5).photos).toBe(0);
    expect(addedPassPhotos(photos, 0.6, 0.1).photos).toBe(0);
  });

  it('자동 값은 서버와 같이 검증 양품의 위쪽 몫을 남기고 검증 불량의 가장 낮은 점수를 넘지 않는다', () => {
    const facts = (over: object) =>
      ({
        photos,
        failThreshold: null,
        calibration: { threshold: 0.7 },
        ...over,
      }) as unknown as AnomalyResults;
    expect(automaticPassThreshold(facts({ targetReviewShare: 0.25 }))).toBe(0.4);
    expect(automaticPassThreshold(facts({ targetReviewShare: 0.5 }))).toBe(0.3);
    expect(automaticPassThreshold(facts({ targetReviewShare: 0 }))).toBe(0.4);
    const held = [...photos, photo('defect', 'val', 0.25)];
    expect(automaticPassThreshold(facts({ targetReviewShare: 0.25, photos: held }))).toBe(0.25);
    expect(automaticPassThreshold(facts({ targetReviewShare: 0.25, photos: [] }))).toBe(0);
    // 근거가 없으면 지어내지 않고, 경계가 하나인 이전 모델은 검증에서 정한 값을 쓴다
    expect(automaticPassThreshold(facts({}))).toBeNull();
    expect(automaticPassThreshold(facts({ failThreshold: undefined }))).toBe(0.7);
  });
});
