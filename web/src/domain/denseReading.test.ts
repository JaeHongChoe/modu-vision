import { describe, expect, it } from 'vitest';
import { denseReading } from './denseReading';
import { weak as W } from '../messages.weak';

const recall = (photo: [number, number] | null, object: [number, number]) => ({
  photo: photo ? { hit: photo[0], total: photo[1], rate: photo[0] / photo[1] } : null,
  object: { hit: object[0], total: object[1], rate: object[0] / object[1] },
});

describe('검출·영역 분할의 10초 읽기 (서버 계약)', () => {
  it('데모처럼 사진 단위도 낮고 결함 대부분을 놓치고 없는 표시가 많다', () => {
    const d = denseReading({
      validationRecall: recall([3, 19], [4, 62]),
      pretrainedWeights: { used: true, reason: null },
      insufficientLocalization: true,
      perClass: {
        긁힘: { found: 2, missed: 38, false: 96 },
        찍힘: { found: 2, missed: 20, false: 52 },
      },
    });
    expect(d?.recall).toBe('low');
    expect(d?.reliable).toEqual([]);
    expect(d?.unreliable.map((i) => i.kind)).toEqual(['photo', 'object', 'falseMarks']);
    expect(d?.next).toBe('recall');
    expect(d?.weak).toBe(true);
  });
  it('사전 학습 파일이 없어 처음부터 학습: 다음 할 일은 관리자에게 파일 설치', () => {
    const d = denseReading({
      validationRecall: recall([0, 19], [0, 62]),
      pretrainedWeights: { used: false, reason: 'file_missing' },
    });
    expect(d?.recall).toBe('zero');
    expect(d?.pretrained).toBe('file_missing');
    expect(d?.next).toBe('pretrainedFile');
  });
  it('사전 학습으로 보통 결과: 불량 사진 알아보기는 믿을 수 있고 위치는 믿기 어렵다', () => {
    const d = denseReading({
      validationRecall: recall([16, 19], [35, 62]),
      pretrainedWeights: { used: true, reason: null },
      perClass: {
        긁힘: { found: 22, missed: 18, false: 9 },
        찍힘: { found: 13, missed: 9, false: 6 },
      },
    });
    expect(d?.recall).toBeNull();
    expect(d?.reliable.map((i) => i.kind)).toEqual(['photo', 'falseMarks']);
    expect(d?.unreliable.map((i) => i.kind)).toEqual(['object']);
    expect(d?.next).toBe('checkLocations');
    expect(d?.weak).toBe(false);
  });
  it('사유마다 다른 문장: 파일 없음, 해시 불일치, 끔', () => {
    const facts = (['file_missing', 'hash_mismatch', 'disabled'] as const).map((reason) => {
      const d = denseReading({
        validationRecall: recall([2, 10], [2, 30]),
        pretrainedWeights: { used: false, reason },
      });
      expect(d?.pretrained).toBe(reason);
      return [W.pretrainedFact[reason], W.next[d!.next!]];
    });
    expect(new Set(facts.map((f) => f[0])).size).toBe(3);
    expect(new Set(facts.map((f) => f[1])).size).toBe(3);
  });
  it('끈 사전 학습이라도 결과가 좋으면 다음 할 일이 없다. 사진 단위가 없는 이전 평가도 읽는다', () => {
    const d = denseReading({
      validationRecall: { photo: null, object: { hit: 9, total: 10, rate: 0.9 } },
      pretrainedWeights: { used: false, reason: 'disabled' },
    });
    expect(d?.next).toBeNull();
    expect(d?.weak).toBe(false);
    expect(d?.photo).toBeNull();
  });
  it('계약 값이 없는 이전 서버는 종류별 수로 계산하고, 정답도 기록도 없으면 읽지 않는다', () => {
    const d = denseReading({
      perClass: { a: { found: 0, missed: 12 }, b: { found: 0, missed: 7 } },
    });
    expect(d?.object).toEqual({ hit: 0, total: 19, rate: 0 });
    expect(d?.recall).toBe('zero');
    expect(denseReading({ perClass: {} })).toBeNull();
    expect(denseReading({})).toBeNull();
  });
  it('"거의 찾지 못함"의 기준은 서버가 정한다: 사유가 없으면 숫자만으로 제목을 바꾸지 않는다', () => {
    const base = { validationRecall: recall([1, 10], [1, 11]) };
    expect(denseReading(base)?.recall).toBeNull();
    expect(denseReading({ ...base, insufficientLocalization: false })?.recall).toBeNull();
    expect(denseReading({ ...base, insufficientLocalization: true })?.recall).toBe('low');
  });
});
