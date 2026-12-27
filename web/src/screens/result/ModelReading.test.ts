import { expect, it } from 'vitest';
import { inputSentence } from './ModelReading';

it('학습에 기록한 입력 크기와 판정 방식을 구별한다', () => {
  const record = {
    width: 224,
    height: 224,
    tile: null,
    combined: false,
    reduces: true,
    smallerThanPixel: null,
  };
  expect(inputSentence('goodbad', record)).toBe('사진을 224×224로 줄여 판단합니다.');
  expect(inputSentence('segmentation', { ...record, tile: 512 })).toContain('각 부분을 224×224');
  expect(inputSentence('location', { ...record, width: 416, height: 416 })).toContain(
    '416×416으로 줄여 불량 위치',
  );
  expect(inputSentence('anomaly', { ...record, combined: true })).toContain('사진 전체와 각 부분');
});
