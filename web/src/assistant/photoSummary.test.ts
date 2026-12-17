import { describe, expect, it } from 'vitest';
import { countLines } from './photoSummary';
import { emptyTimeline, foldEvents } from './timeline';

const labels = foldEvents(emptyTimeline(), [], {
  긁힘: 'label_3f9a1c20be71',
  찍힘: 'label_6ddf2222a9d1',
});
describe('도우미에서 확인하는 사진 현황', () => {
  it('영역 분할에서 확인을 마친 사진 수와 불량 종류별 장수를 구별한다', () => {
    const result = countLines(
      { total: 5, reviewed: 2, ready: false, train: 2, photosPerClass: { label_3f9a1c20be71: 1 } },
      labels,
    );
    expect(result).toEqual([
      '확인한 사진 2장 / 5장',
      '아직 확인하지 않은 사진 3장',
      "확인한 사진 중 '긁힘' 표시 1장",
    ]);
    expect(countLines({ total: 0, reviewed: 0, train: 0, ready: false }, labels)).toEqual([
      '확인한 사진 0장 / 0장',
    ]);
  });
  it('학습과 검증으로 나눈 영역 분할 사진에서도 학습 장수를 양품 수로 쓰지 않는다', () => {
    const lines = countLines(
      {
        total: 256,
        reviewed: 256,
        ready: true,
        train: 192,
        val: 64,
        test: 0,
        roleCounts: { good: 128, defect: 128, unreviewed: 0 },
        photosPerClass: { label_3f9a1c20be71: 64, label_6ddf2222a9d1: 64 },
      },
      labels,
    );
    expect(lines).toEqual([
      '확인한 사진 256장 / 256장',
      "확인한 사진 중 '긁힘' 표시 64장",
      "확인한 사진 중 '찍힘' 표시 64장",
    ]);
  });
  it('양품 기반 검사만 학습용·기준 설정용 양품과 불량을 말한다', () => {
    const lines = countLines(
      { total: 12, train: 8, calibrationGood: 2, defects: 2, ready: true },
      labels,
    );
    expect(lines).toEqual(['사진 12장 · 학습용 양품 8장 · 기준 설정용 양품 2장 · 불량 2장']);
  });
  it('확인 또는 시험에 쓴 사진 수를 모르면 0장으로 대신하지 않는다', () => {
    expect(countLines({ total: 2, boxesPerClass: {} }, labels)).toEqual([
      '사진 2장 · 확인한 사진 수 미측정',
    ]);
    expect(countLines({ total: 4, train: 3, val: 1 }, labels)).toEqual(['사진 4장']);
    expect(countLines({}, labels)).toEqual(['전체 사진 수를 확인할 수 없습니다.']);
  });
});
