import { describe, expect, it } from 'vitest';
import type { SegmentationPhoto, SegmentationResults } from '../api/segmentation';
import {
  groupKind,
  groupSegmentationPhotos,
  independentCounts,
  rawVerdict,
  reassess,
  reviewFloor,
  suspensionOf,
} from './segmentation';

const photo = (over: Partial<SegmentationPhoto>): SegmentationPhoto => ({
  photoId: over.name ?? 'p',
  name: 'p',
  split: 'test',
  defective: true,
  score: 0.9,
  verdictAtThreshold: 'NG',
  verdict: 'NG',
  perClass: {},
  missedRegions: [],
  falseRegions: [],
  ...over,
});

describe('판정 규칙 (서버와 같다)', () => {
  it('기준 이상은 불합격, 기준−0.20(최소 0.30) 이상은 재검, 그 밖은 합격이다', () => {
    expect(rawVerdict(0.6, 0.6)).toBe('NG');
    expect(rawVerdict(0.59, 0.6)).toBe('REVIEW');
    expect(rawVerdict(0.4, 0.6)).toBe('REVIEW');
    expect(rawVerdict(0.39, 0.6)).toBe('OK');
    expect(rawVerdict(0, 0.6)).toBe('OK');
    expect(reviewFloor(0.4)).toBeCloseTo(0.3);
    expect(reviewFloor(0.9)).toBeCloseTo(0.7);
  });
});

describe('자동 합격 보류의 이유', () => {
  const evidence = (over: Partial<SegmentationResults['passEvidence']>) => ({
    passEvidence: {
      defectiveValidationPhotos: 3,
      falsePasses: 0,
      zeroMissUpper95AtFixedThreshold: null,
      allowAutomaticPass: false,
      ...over,
    },
  });
  it('허용이면 이유가 없다', () => {
    expect(suspensionOf(evidence({ allowAutomaticPass: true }))).toBeNull();
  });
  it('검증 불량이 없으면 근거가 없다', () => {
    expect(suspensionOf(evidence({ defectiveValidationPhotos: 0 }))).toBe('noValidationDefects');
  });
  it('검증 불량이 기준 아래면 검증에서 놓친 것이다', () => {
    expect(suspensionOf(evidence({ falsePasses: 1 }))).toBe('validationMissed');
  });
  it('둘 다 아닌데 보류이면 독립 시험에서 놓친 것이다', () => {
    expect(suspensionOf(evidence({}))).toBe('independentMissed');
  });
});

describe('독립 시험 집계와 묶음 순서', () => {
  const rows = [
    photo({ name: 'miss', score: 0.1, verdictAtThreshold: 'OK', verdict: 'OK' }),
    photo({ name: 'review', score: 0.5, verdictAtThreshold: 'REVIEW', verdict: 'REVIEW' }),
    photo({
      name: 'held',
      defective: false,
      score: 0.05,
      verdictAtThreshold: 'OK',
      verdict: 'REVIEW',
    }),
    photo({ name: 'false', defective: false, score: 0.8 }),
    photo({
      name: 'regions',
      score: 0.9,
      missedRegions: [{ cls: 'a', x: 1, y: 1, w: 2, h: 2, area: 3 }],
    }),
    photo({ name: 'ok', defective: false, score: 0.01, verdictAtThreshold: 'OK', verdict: 'OK' }),
    photo({
      name: 'val',
      split: 'val',
      defective: true,
      score: 0.1,
      verdictAtThreshold: 'OK',
      verdict: 'OK',
    }),
  ];

  it('검증 사진은 세지 않고, 놓친 불량·과검출·재검을 따로 센다', () => {
    expect(independentCounts(rows)).toEqual({
      good: 3,
      defects: 3,
      missedDefects: 1,
      heldDefects: 0,
      passedDefects: 1,
      failedDefects: 1,
      reviewDefects: 1,
      passedGood: 1,
      flaggedGood: 1,
      reviewGood: 1,
    });
  });

  it('놓친 불량이 맨 앞, 재검, 과검출, 영역을 놓친 사진, 맞게 판정한 사진 순이며 시험이 검증보다 앞선다', () => {
    const groups = groupSegmentationPhotos(rows);
    expect(groups.map((g) => g.kind)).toEqual([
      'missed',
      'review',
      'falseAlarm',
      'missedRegions',
      'correct',
    ]);
    expect(groups[0]?.items.map((p) => p.name)).toEqual(['miss', 'val']);
    expect(groupKind(rows[2] as SegmentationPhoto)).toBe('review');
    // 자동 합격 보류로 재검이 된 불량도 놓친 불량이다 (모델이 찾지 못했다)
    const held = photo({
      name: 'held-defect',
      score: 0.1,
      verdictAtThreshold: 'OK',
      verdict: 'REVIEW',
    });
    expect(groupKind(held)).toBe('missed');
    expect(independentCounts([held])).toMatchObject({
      missedDefects: 1,
      heldDefects: 1,
      passedDefects: 0,
      reviewDefects: 1,
    });
  });
});

describe('기준을 바꿨을 때의 미리 보기', () => {
  const rows = [
    photo({ name: 'v1', split: 'val', defective: true, score: 0.9 }),
    photo({ name: 't1', defective: true, score: 0.9 }),
    photo({ name: 't2', defective: true, score: 0.45 }),
    photo({ name: 't3', defective: false, score: 0.05 }),
  ];
  it('기준 60%: 독립 불량 중 합격이 없으므로 자동 합격을 허용한다', () => {
    const r = reassess(rows, 0.6);
    expect(r.allowAutomaticPass).toBe(true);
    expect(r.counts).toMatchObject({ missedDefects: 0, reviewDefects: 1, passedGood: 1 });
  });
  it('기준 95%: 독립 불량이 합격이 되어 보류되고, 합격이 될 양품은 재검이 된다', () => {
    const r = reassess(rows, 0.95);
    expect(r.allowAutomaticPass).toBe(false);
    expect(r.counts.passedGood).toBe(0);
    expect(r.counts.reviewGood).toBe(1);
  });
  it('검증 불량이 없으면 어떤 기준이어도 보류한다', () => {
    expect(
      reassess(
        rows.filter((p) => p.split === 'test'),
        0.6,
      ).allowAutomaticPass,
    ).toBe(false);
  });
});
