import { describe, expect, it } from 'vitest';
import { segResult } from '../messages';
import type { SegmentationPhoto, SegmentationResults } from '../api/segmentation';
import {
  countedAt,
  groupKind,
  missedAreas,
  groupSegmentationPhotos,
  hasDetectedRegion,
  independentCounts,
  validationGoodOnly,
  rawVerdict,
  reassess,
  segmentationPreview,
  reviewFloor,
  suspensionOf,
} from './segmentation';

it('새 사진의 영역 확률은 끝값과 미측정을 구분한다', () => {
  const line = (v?: number) => segResult.judgeRegion('얼룩', v, 1500);
  expect(line(0.9975929856300354)).toBe('얼룩 · 영역 확률 99.76% · 1,500픽셀');
  expect(line(0.99999999)).toContain('99.99% 초과');
  expect(line(0.00000001)).toContain('0.01% 미만');
  expect(line(1)).toContain('100%');
  expect(line(0)).toContain('확률 0%');
  expect(line()).toContain('확률 미측정');
});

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

it('검증 점수가 0인 경우 실제 영역, 빈 예측과 기록이 없는 이전 평가를 구분한다', () => {
  const empty = photo({ score: 0, foundRegions: [] });
  const mark = { cls: '얼룩', x: 0, y: 0, w: 2, h: 1, area: 2, confidence: 0 };
  const counts = { found: 0, missed: 1, false: 0, intersection: 0, union: 2 };
  expect(hasDetectedRegion(empty)).toBe(false);
  expect(hasDetectedRegion({ ...empty, missedRegions: [mark] })).toBe(false);
  expect(hasDetectedRegion({ ...empty, foundRegions: [mark] })).toBe(true);
  expect(hasDetectedRegion({ ...empty, falseRegions: [mark] })).toBe(true);
  const legacy = { ...empty, foundRegions: null };
  expect(hasDetectedRegion(legacy)).toBeNull();
  expect(hasDetectedRegion({ ...legacy, score: 0.2 })).toBe(true);
  expect(hasDetectedRegion({ ...legacy, perClass: { 얼룩: counts } })).toBe(false);
  expect(hasDetectedRegion({ ...legacy, perClass: { 얼룩: { ...counts, found: 1 } } })).toBe(true);
});

it('검증 양품만 있는 평가에서 과검출과 재검을 구분하고 독립 시험과 섞지 않는다', () => {
  const good = photo({ split: 'val', defective: false });
  const passEvidence = {
    defectiveValidationPhotos: 0,
    falsePasses: 0,
    zeroMissUpper95AtFixedThreshold: null,
    allowAutomaticPass: false,
  };
  const review = photo({
    split: 'val',
    defective: false,
    verdict: 'REVIEW',
    verdictAtThreshold: 'OK',
  });
  const photos = [good, review];
  expect(validationGoodOnly({ passEvidence, photos })).toEqual({ good: 2, rejected: 1, review: 1 });
  expect(independentCounts(photos).good).toBe(0);
  expect(
    validationGoodOnly({ passEvidence: { ...passEvidence, defectiveValidationPhotos: 1 }, photos }),
  ).toBeNull();
  for (const rows of [
    [],
    [good, photo({ split: 'val' })],
    [good, photo({ defective: false })],
    [good, { ...review, score: NaN }],
  ]) {
    expect(validationGoodOnly({ passEvidence, photos: rows })).toBeNull();
  }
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

describe('분할 기준 미리 보기', () => {
  const validation = [
    photo({ split: 'val', score: 0.2999 }),
    photo({ split: 'val', score: 0.3 }),
    photo({ split: 'val', score: 0.4 }),
    photo({ split: 'val', defective: false, score: 0.6 }),
    photo({ split: 'val', defective: false, score: 0.59 }),
  ];

  it('시험이 없을 때만 검증 사진을 쓰며 양품의 재검과 과검출을 구분한다', () => {
    expect(segmentationPreview(validation, 0.6)).toEqual({
      split: 'val',
      defects: 3,
      missedDefects: 2,
      good: 2,
      flaggedGood: 1,
    });
    expect(segmentationPreview(validation, 0.3)).toEqual({
      split: 'val',
      defects: 3,
      missedDefects: 1,
      good: 2,
      flaggedGood: 2,
    });
  });

  it('한 종류만 있어도 시험과 검증을 섞지 않는다', () => {
    expect(segmentationPreview([...validation, photo({ score: 0 })], 0.6)).toEqual({
      split: 'test',
      defects: 1,
      missedDefects: 1,
      good: 0,
      flaggedGood: 0,
    });
    expect(segmentationPreview([], 0.6)).toMatchObject({ good: 0, defects: 0 });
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
      perClass: { a: { found: 1, missed: 1, false: 0, intersection: 1, union: 2 } },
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

describe('저장된 평가를 지금 기준에서 센다', () => {
  const area = (confidence: number | null) =>
    ({ cls: '얼룩', x: 0, y: 0, w: 2, h: 1, area: 2, confidence }) as never;
  const found = (name: string, score: number, areas: (number | null)[]) =>
    photo({
      name,
      photoId: name,
      score,
      verdictAtThreshold: rawVerdict(score, 0.9),
      verdict: rawVerdict(score, 0.9),
      perClass: { 얼룩: { found: areas.length, missed: 0, false: 0, intersection: 1, union: 2 } },
      foundRegions: areas.map(area),
    });
  const facts = {
    split: 'test',
    threshold: 0.9,
    passEvidence: { allowAutomaticPass: false },
    perClass: {
      얼룩: { found: 4, missed: 0, false: 1, intersection: 3, union: 6, pixelIoU: 0.5 },
    },
    photos: [
      found('sure', 0.95, [0.95]),
      found('unsure', 0.8, [0.8]),
      found('two', 0.95, [0.95, 0.5]),
    ],
  } as unknown as SegmentationResults;

  it('측정한 기준과 같아도 기준 아래의 영역은 찾은 것이 아니다', () => {
    const at = countedAt(facts, 0.9);
    expect(at.photos.map((p) => p.perClass['얼룩']?.found)).toEqual([1, 0, 1]);
    expect(at.photos.map((p) => p.perClass['얼룩']?.missed)).toEqual([0, 1, 1]);
    expect(at.perClass['얼룩']).toMatchObject({ found: 2, missed: 2, false: 1, pixelIoU: 0.5 });
    expect(at.photos.map((p) => p.verdictAtThreshold)).toEqual(['NG', 'REVIEW', 'NG']);
  });

  it('사진별 묶음과 놓친 영역 수도 지금 쓰는 기준에서 센다', () => {
    const two = facts.photos[2] as SegmentationPhoto;
    expect([missedAreas(two), groupKind(two)]).toEqual([0, 'correct']);
    const [counted] = countedAt({ ...facts, photos: [two] }, 0.9).photos as [SegmentationPhoto];
    expect([missedAreas(counted), groupKind(counted)]).toEqual([1, 'missedRegions']);
  });

  it('기준이 바뀌면 사진 판정도 다시 하고, 보류 중이면 합격 대신 재검으로 둔다', () => {
    const at = countedAt(facts, 0.99);
    expect(at.threshold).toBe(0.99);
    expect(at.photos.map((p) => p.verdictAtThreshold)).toEqual(['REVIEW', 'REVIEW', 'REVIEW']);
    const odd = { ...found('odd', 0.95, [0.95]), verdictAtThreshold: 'OK' as const };
    expect(countedAt({ ...facts, photos: [odd] }, 0.6).photos[0]?.verdictAtThreshold).toBe('OK');
    const low = countedAt({ ...facts, photos: [found('low', 0.2, [0.2])] }, 0.6);
    expect(low.photos[0]).toMatchObject({ verdictAtThreshold: 'OK', verdict: 'REVIEW' });
  });

  it('영역의 확신도 기록이 없으면 사진의 점수로 본다', () => {
    const at = countedAt({ ...facts, photos: [found('old', 0.8, [null])] }, 0.9);
    expect(at.photos[0]?.perClass['얼룩']).toMatchObject({ found: 0, missed: 1 });
    const same = countedAt({ ...facts, photos: [found('old', 0.95, [null])] }, 0.9);
    expect(same.photos[0]?.perClass['얼룩']).toMatchObject({ found: 1, missed: 0 });
  });
});
