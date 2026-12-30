import { describe, expect, it } from 'vitest';
import type { SegmentationPhoto, SegmentationResults } from '../../api/segmentation';
import { inspectionBlock } from '../../domain/nextStep';
import { segmentationReading } from './SegmentationReview';

const photos = (split: 'val' | 'test', found: number, missed: number) =>
  Array.from({ length: found + missed }, (_, i) => ({
    photoId: `${split}${i}`,
    name: `${split}${i}.png`,
    split,
    defective: true,
    score: i < found ? 0.9 : 0,
    perClass: { 흠: { found: i < found ? 1 : 0, missed: i < found ? 0 : 1, false: 0 } },
  })) as unknown as SegmentationPhoto[];

/** 서버의 재현율은 시험 사진의 값이다 */
const results = (validationFound: number) =>
  ({
    photos: [...photos('val', validationFound, 20 - validationFound), ...photos('test', 18, 2)],
    perClass: {},
    validationRecall: {
      photo: { hit: 18, total: 20, rate: 0.9 },
      object: { hit: 18, total: 20, rate: 0.9 },
    },
  }) as unknown as SegmentationResults;

describe('영역 분할의 10초 읽기: 서버처럼 위치를 덜 찾은 쪽을 따른다', () => {
  it('검증 사진에서 하나도 찾지 못한 모델은 시험 사진의 수가 좋아도 검사를 막는다', () => {
    const { reading } = segmentationReading(results(0));
    expect(reading).toMatchObject({ split: 'val', recall: 'zero', object: { hit: 0, total: 20 } });
    expect(inspectionBlock(reading)).toBe('recall');
  });

  it('검증 사진에서 10% 이하만 찾아 서버가 보류한 모델은 검증 사진의 수를 적는다', () => {
    const { reading } = segmentationReading(results(2), 'insufficient_localization');
    expect(reading).toMatchObject({ split: 'val', recall: 'low', object: { hit: 2, total: 20 } });
  });

  it('검증 사진에서 그보다 많이 찾으면 시험 사진의 수를 보인다', () => {
    const { reading, localized } = segmentationReading(results(3));
    expect(reading).toMatchObject({ split: 'test', recall: null, object: { hit: 18, total: 20 } });
    expect(localized).toBe(3);
  });
});
