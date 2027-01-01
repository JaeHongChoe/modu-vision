import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { evalCharts } from '../messages.evalcharts';
import type { OutcomeCounts, SweepPoint, ThresholdPreview } from '../api/evaluationCharts';
import {
  binOf,
  canFoldPreview,
  canReset,
  countOutcomes,
  countsCalledGood,
  formatThreshold,
  histogramLanes,
  laneZones,
  measuredPreview,
  modelCounts,
  outcomeCells,
  photoOutcome,
  previewWork,
  saveBlock,
  sweepIndex,
} from './thresholdPreview';

it('저장과 되돌리기에서 접수 시점, 재검과 자동 합격 조건을 구분한다', () => {
  const save = evalCharts.confirmBody(
    '59%',
    '58%',
    ['0장', '0장'],
    ['1장', '1장'],
    [
      { review: 7, modelReview: 2, heldPasses: 5 },
      { review: 8, modelReview: 4, heldPasses: 4 },
    ],
  );
  expect(save).toContain(
    '사람이 확인할 사진 7장(재검 2 + 보류한 합격 후보 5) → 사람이 확인할 사진 8장(재검 4 + 보류한 합격 후보 4)입니다.',
  );
  const reset = evalCharts.confirmReset('60%', '60%');
  expect(save).not.toContain('자동 합격을 가정한');
  expect(reset).toContain('지금보다 합격이 쉬워지지 않습니다.');
  expect(reset).not.toContain('더 엄격');
  for (const message of [save, reset]) {
    expect(message).toContain('다음 접수부터');
    expect(message).toContain('새 판정 기준의 현장 근거는 처음부터 다시 모읍니다.');
    expect(message).toContain('이미 접수');
    expect(message).toContain('판정 중인 사진의 합격 후보는 재검으로 넘어갑니다.');
    expect(message).toContain('재검');
    expect(message).not.toContain('운영 중인 검사에도 바로');
  }
  expect(evalCharts.saved).not.toContain('쌓일 때까지');
});

it('기준 미리 보기의 세 이름을 섞지 않고, 불합격은 모델이 기록한다고 말한다 (V47, V51)', () => {
  // 확신도 1의 양품, 확신도 1의 불량, 확신도 0.9의 불량. 기준 1에서는 재검 1장, 보류한 합격 후보 1장이다.
  const p = {
    task: 'classification',
    normalLabels: ['양품'],
    defectThreshold: null,
    currentDefectThreshold: null,
    currentThreshold: 1,
    sweep: [],
    photos: [
      { predicted: '양품', score: 1, defective: false },
      { predicted: '불량', score: 1, defective: true },
      { predicted: '불량', score: 0.9, defective: true },
    ],
  } as unknown as ThresholdPreview;
  const work = previewWork(p, 1);
  expect(work).toEqual({ review: 2, modelReview: 1, heldPasses: 1 });
  const words = '사람이 확인할 사진 2장(재검 1 + 보류한 합격 후보 1)입니다.';
  for (const note of [evalCharts.lockNote(work, 3), evalCharts.heldNote(work, 3)]) {
    expect(note).toContain(words);
    expect(note).toContain(
      '확신도가 판정 기준 이상이면 확인 표본을 제외하고 모델이 바로 불합격으로 기록하지만, 합격 후보는 사람이 확인할 때까지 기다립니다.',
    );
  }
  expect(evalCharts.tileReviewAll(work, 3)).toBe('검증 사진 3장 중 · 재검 1 + 보류한 합격 후보 1');
  // 서버가 놓친 불량을 세지 않은 기준에서는 두 부분을 모른다: 전체만 제 이름으로 말한다.
  const held = countOutcomes(p, 1, true);
  const unknown = previewWork({ ...p, sweep: [{ threshold: 1, held }] } as never, 1);
  expect(unknown).toEqual({ review: 2 });
  expect(evalCharts.lockNote(unknown, 3)).toContain('이 기준에서 사람이 확인할 사진 2장입니다.');
  // 자동 불합격이 중지된 모델과 불합격 기준이 따로 있는 모델
  expect(evalCharts.recorded(null)).toContain('불합격 후보도 사람이 확인하며');
  expect(evalCharts.recorded(evalCharts.rejectName('42%'))).toContain('불합격 기준 42% 이상이면');
});

it('놓친 불량 사진에서 기준 근처의 점수를 0%나 100%로 반올림하지 않는다', () => {
  const score = evalCharts.caption.score;
  expect(score('detection', 0.9976)).toBe('최고 박스 확신도 99.76%');
  expect(score('detection', 0.999999)).toBe('최고 박스 확신도 99.99% 초과');
  expect(score('classification', 0.000001)).toBe('확신도 0.01% 미만');
  expect(score('detection', null)).toBe('박스 없음');
});

it('시험에서 놓칠 불량과 재검, 미측정을 구분하고 검증의 수로 대체하지 않는다', () => {
  const counts = {
    total: 12,
    defects: 6,
    missed: 1,
    good: 6,
    rejected: 2,
    review: 5,
    reviewGood: 2,
    reviewDefect: 3,
  };
  const at = (test: OutcomeCounts | null) => ({ test }) as SweepPoint;
  const test = at(counts);
  expect(evalCharts.testImpact(test)).toContain(
    '시험 사진 12장 · 불량 6장 중 1장이 합격 후보입니다.',
  );
  expect(evalCharts.testImpact(test)).toContain('재검 5장 · 과검출 2장');
  expect(evalCharts.testImpact(test, undefined, true)).toContain('불량이 통과할 수 있습니다.');
  expect(evalCharts.testImpact(test)).toContain('합격 후보는 사람이 확인합니다.');
  expect(evalCharts.testImpact(at({ ...counts, missed: 0 }), test)).toContain(
    '저장된 판정 기준에서는 1장',
  );
  for (const sample of [at(null), undefined, at({ ...counts, defects: 0 })]) {
    expect(evalCharts.testImpact(sample)).toContain('미측정');
    expect(evalCharts.testImpact(sample)).not.toContain('0장이 합격');
  }
});

/** 놓친 불량이 없고 기준이 처음 정한 값 그대로인 검증 */
const calm = (): ThresholdPreview => {
  const base = fixture.classificationTraining;
  const normal = base.normalLabels[0]!;
  const rows = base.photos.map((photo) => ({
    ...photo,
    predicted: photo.defective ? '불량' : normal,
    score: 0.99,
  }));
  const counts = countOutcomes({ ...base, photos: rows }, base.currentThreshold, false);
  return {
    ...base,
    photos: rows,
    automaticPassHeld: false,
    sweep: [
      {
        threshold: base.currentThreshold,
        opened: counts,
        held: counts,
        test: counts,
        passCandidateDefects: counts.missed,
        testDefects: counts.defects,
        testPassCandidateDefects: counts.missed,
      },
    ],
    source: 'training',
    selectedThreshold: base.currentThreshold,
    fixedReason: null,
    automaticRejectHeld: false,
  };
};

describe('판정 기준 카드 접기', () => {
  const none = { missed: 0, misclassifiedDefects: 0 };
  it('검증과 시험에서 놓친 불량이 0장이고 기준이 그대로일 때만 접는다', () => {
    expect(canFoldPreview(calm(), none)).toBe(true);
    expect(canFoldPreview({ ...calm(), source: 'server' }, none)).toBe(true);
  });

  it('검증에서 놓치거나 양품으로 오분류한 불량이 있으면 펼친다', () => {
    const p = calm();
    const i = p.photos.findIndex((photo) => photo.defective);
    const as = (score: number) => ({
      ...p,
      sweep: [],
      photos: p.photos.map((photo, k) =>
        k === i ? { ...photo, predicted: p.normalLabels[0]!, score } : photo,
      ),
    });
    expect(canFoldPreview(as(1), none)).toBe(false);
    // 확신도가 낮아 재검으로 가도 모델은 틀렸다
    expect(canFoldPreview(as(0), none)).toBe(false);
  });

  it('판단 요약의 수가 0장이 아니거나 미측정이면 펼친다', () => {
    for (const missed of [1, null, undefined])
      expect(canFoldPreview(calm(), { missed })).toBe(false);
    expect(canFoldPreview(calm(), { missed: 0, misclassifiedDefects: 1 })).toBe(false);
    expect(canFoldPreview(calm(), { missed: 0, missedLocations: 1 })).toBe(false);
  });

  it('시험 사진에서 놓친 불량이 있거나 시험을 재지 못했으면 펼친다', () => {
    const p = calm();
    const counts = countOutcomes(p, p.currentThreshold, false);
    const point = {
      threshold: p.currentThreshold,
      opened: counts,
      held: counts,
      passCandidateDefects: counts.missed,
    };
    const missed = { ...counts, missed: 1 };
    expect(canFoldPreview({ ...p, sweep: [{ ...point, test: counts }] }, none)).toBe(true);
    const undetermined = { ...counts, defects: 0, missed: 0 };
    for (const test of [missed, undetermined, null])
      expect(canFoldPreview({ ...p, sweep: [{ ...point, test }] }, none)).toBe(false);
    expect(canFoldPreview({ ...p, sweep: [] }, none)).toBe(false);
  });

  it('불량 사진이나 점수가 없거나 박스 한도를 넘어 재지 못했으면 펼친다', () => {
    const p = calm();
    const good = p.photos.filter((photo) => !photo.defective);
    expect(canFoldPreview({ ...p, photos: good }, none)).toBe(false);
    for (const i of [0, p.photos.length - 1]) {
      const unscored = p.photos.map((photo, k) => (k === i ? { ...photo, score: null } : photo));
      expect(canFoldPreview({ ...p, photos: unscored }, none)).toBe(false);
    }
    const row = fixture.detection.photos[0]!;
    const found = { ...row, defective: true, score: 0.99, overflow: null };
    const detection = {
      ...fixture.detection,
      photos: [found],
      sweep: [{ ...p.sweep[0]!, threshold: fixture.detection.currentThreshold }],
      automaticPassHeld: false,
      source: 'server' as const,
      selectedThreshold: fixture.detection.currentThreshold,
      fixedReason: null,
    };
    expect(canFoldPreview(detection, none)).toBe(true);
    const limited = { ...detection, photos: [found, { ...found, overflow: 0.99 }] };
    expect(canFoldPreview(limited, none)).toBe(false);
  });

  it('기준을 바꿨거나 기준 없이 고정되었거나 자동 불합격을 멈췄으면 펼친다', () => {
    const p = calm();
    for (const changed of [
      { source: 'project' as const },
      { source: 'calibration' as const },
      { selectedThreshold: p.currentThreshold - 0.1 },
      { fixedReason: 'training_cutoff' as const },
      { automaticRejectHeld: true },
      { automaticPassHeld: true },
    ])
      expect(canFoldPreview({ ...p, ...changed }, none)).toBe(false);
  });
});

/** 서버가 만든 미리 보기 (backend/tests/test_v2_evaluation_charts.py가 서버 응답과 같은지 확인한다) */
const fixture = JSON.parse(
  readFileSync(
    join(__dirname, '..', '..', '..', 'backend', 'tests', 'fixtures', 'threshold_preview.json'),
    'utf8',
  ),
) as Record<'classificationProject' | 'classificationTraining' | 'detection', ThresholdPreview>;

describe('판정 기준 미리 보기: 사진마다의 판정이 서버 숫자와 같다', () => {
  for (const [name, preview] of Object.entries(fixture)) {
    it(`${name}: 모든 기준값에서 놓친 불량·과검출·재검 수가 같다`, () => {
      expect(preview.sweep.length).toBeGreaterThan(100);
      for (const point of preview.sweep) {
        expect(countOutcomes(preview, point.threshold, false), `${point.threshold}`).toEqual(
          point.opened,
        );
        expect(countOutcomes(preview, point.threshold, true), `${point.threshold}`).toEqual(
          point.held,
        );
      }
    });
  }

  it('검출 한도에 닿은 불량과 양품은 재검 수에 남기고 0건으로 집계하지 않는다', () => {
    const rows = fixture.detection.photos;
    const p = {
      ...fixture.detection,
      photos: [{ ...rows[0]!, defective: true, score: 0.9, overflow: 0.3 }],
    };
    const at = (t: number) => measuredPreview(p, t, countOutcomes(p, t, false));
    expect(at(0.5)).toEqual({ limited: 1, missed: null, rejected: null, passedGood: null });
    expect(at(0.51)).toEqual({ limited: 0, missed: 0, rejected: null, passedGood: null });
    expect(countOutcomes(p, 0.5, false).review).toBe(1);
    p.photos.push({ ...rows[1]!, defective: true, score: 0.1, overflow: 0.05 });
    // 판정할 수 있었던 사진에서 확인한 놓침은 별도로 드러낸다.
    expect(at(0.5)).toMatchObject({ limited: 1, missed: 1 });
    p.photos = [{ ...p.photos[0]!, defective: false }];
    expect(at(0.5)).toEqual({ limited: 1, missed: null, rejected: null, passedGood: 0 });
    expect(at(0.51)).toEqual({ limited: 0, missed: null, rejected: 1, passedGood: 0 });
  });

  it('자동 불합격 중지는 합격 가정과 무관하게 모든 불합격 후보를 재검으로 옮긴다', () => {
    const p = { ...fixture.classificationTraining, automaticRejectHeld: true };
    const stopped = countOutcomes(p, p.currentThreshold, true);
    expect(stopped.review).toBe(stopped.total);
    expect(stopped.rejected).toBe(0);
    const opened = outcomeCells(p, p.currentThreshold, false);
    expect(opened.good.fail).toHaveLength(0);
    expect(opened.defect.fail).toHaveLength(0);
    expect(laneZones(p, 'defect', p.currentThreshold)).toEqual([
      { from: 0, to: 1, outcome: 'review' },
    ]);
  });

  it('칸별 사진 수는 숫자와 같고 놓친 불량 칸은 불량→합격이다', () => {
    const p = fixture.classificationProject;
    const t = p.currentThreshold;
    const cells = outcomeCells(p, t, false);
    const counts = countOutcomes(p, t, false);
    expect(cells.defect.pass.length).toBe(counts.missed);
    expect(cells.good.fail.length).toBe(counts.rejected);
    expect(cells.good.review.length + cells.defect.review.length).toBe(counts.review);
  });

  it('분포의 놓친 불량 막대는 모델 판단의 놓친 불량과 같다', () => {
    for (const p of Object.values(fixture)) {
      for (const t of [0.3, 0.5, p.currentThreshold, 0.9, 1]) {
        const lanes = histogramLanes(p, t);
        const bins = lanes.flatMap((lane) => [
          lane.none,
          lane.below,
          ...lane.bins,
          ...(lane.exact ? [lane.exact] : []),
        ]);
        const missed = bins.reduce((n, bin) => n + bin.missed.length, 0);
        expect(missed).toBe(countOutcomes(p, t, false).missed);
        const total = bins.reduce(
          (n, bin) => n + bin.good.length + bin.missed.length + bin.caught.length,
          0,
        );
        expect(total).toBe(p.photos.length);
      }
    }
  });

  it('보류 중이면 합격이 재검으로 간다', () => {
    const p = fixture.detection;
    const photo = p.photos.find((x) => x.score === null && !x.overflow)!;
    expect(photoOutcome(p, photo, 0.5, false)).toBe('pass');
    expect(photoOutcome(p, photo, 0.5, true)).toBe('review');
  });
});

describe('저장 규칙: 합격을 쉽게 만드는 저장은 하지 않는다', () => {
  const p = fixture.classificationProject;
  it('지금보다 엄격한 쪽만 저장할 수 있다', () => {
    expect(saveBlock(p, p.currentThreshold, true)).toBe('same');
    expect(saveBlock(p, 0.9, true)).toBeNull();
    expect(saveBlock(p, 0.5, true)).toBe('looser');
    expect(saveBlock(p, 0.9, false)).toBe('permission');
  });

  it('검출은 낮출수록 엄격하다', () => {
    const d = fixture.detection;
    expect(d.stricter).toBe('lower');
    expect(saveBlock(d, 0.3, true)).toBeNull();
    expect(saveBlock(d, 0.8, true)).toBe('looser');
  });

  it('학습 때 정한 기준은 더 엄격하게만 저장한다', () => {
    const g = fixture.classificationTraining;
    expect(g.source).toBe('training');
    expect(saveBlock(g, 0.8, true)).toBe('looser');
    expect(saveBlock(g, 0.95, true)).toBeNull();
    expect(canReset(g, true)).toBe(false);
  });

  it('학습 때 합격 기준을 정하지 못한 모델은 바꿀 수 없다', () => {
    const g = {
      ...fixture.classificationTraining,
      adjustable: false,
      fixedReason: 'training_cutoff',
    } as ThresholdPreview;
    expect(saveBlock(g, 0.95, true)).toBe('training_cutoff');
  });

  it('모두 재검으로 보내는 동안에는 저장하지 않는다', () => {
    const held = { ...p, fixedReason: 'review_all_normal', adjustable: false } as ThresholdPreview;
    expect(saveBlock(held, 0.99, true)).toBe('review_all_normal');
  });

  it('놓친 불량이 늘어나는 값은 막는다 (방향이 맞아도)', () => {
    const broken = {
      ...p,
      sweep: p.sweep.map((s) => (s.threshold === 0.9 ? { ...s, passCandidateDefects: 99 } : s)),
    };
    expect(saveBlock(broken, 0.9, true)).toBe('more_missed');
    expect(canReset({ ...broken, selectedThreshold: 0.9 }, true)).toBe(false);
  });

  it('기본값 되돌리기는 기본값이 더 엄격할 때만', () => {
    expect(canReset({ ...p, selectedThreshold: 0.95 }, true)).toBe(true);
    expect(canReset({ ...p, selectedThreshold: 0.5 }, true)).toBe(false);
    expect(canReset({ ...p, source: 'server' }, true)).toBe(false);
  });
});

describe('분포 칸과 구간', () => {
  it('2%씩 50칸, 1.0은 마지막 칸, 점수 없음은 null', () => {
    expect(binOf(0)).toBe(0);
    expect(binOf(0.02)).toBe(1);
    expect(binOf(0.7)).toBe(35);
    expect(binOf(1)).toBe(49);
    expect(binOf(null)).toBeNull();
  });

  it('검출 구간은 합격 → 재검 → 불합격, 0.3 아래에서는 재검이 없다', () => {
    const d = fixture.detection;
    expect(
      laneZones(d, 'all', 0.6).map((z) => [z.outcome, +z.from.toFixed(4), +z.to.toFixed(4)]),
    ).toEqual([
      ['pass', 0, 0.4],
      ['review', 0.4, 0.6],
      ['fail', 0.6, 1],
    ]);
    expect(laneZones(d, 'all', 0.25).map((z) => z.outcome)).toEqual(['pass', 'fail']);
  });

  it('기준값 표기와 가장 가까운 자리', () => {
    expect(formatThreshold(0.7)).toBe('0.70');
    expect(formatThreshold(0.8317)).toBe('0.8317');
    expect(formatThreshold(1)).toBe('1.00');
    const p = fixture.classificationTraining;
    expect(p.sweep[sweepIndex(p.sweep, 0.8317)]?.threshold).toBe(0.8317);
    expect(p.sweep[sweepIndex(p.sweep, 0.504)]?.threshold).toBe(0.5);
  });
});

it('학습 기록의 양품 이름표가 다르면 확신도와 구분한다', () => {
  const p = { fixedReason: 'normal_label_changed', adjustable: false } as ThresholdPreview;
  const reason = saveBlock(p, 1, true)!;
  expect(evalCharts.blocked[reason]).toContain('다시 학습하십시오');
  expect(evalCharts.blocked[reason]).not.toContain('100%');
});

describe('자동 합격을 열지 않는 버전의 답에서도 놓친 불량은 서버가 센 수다', () => {
  const closed = (p: ThresholdPreview): ThresholdPreview => ({
    ...p,
    sweep: p.sweep.map((point) => ({ ...point, opened: null, test: null })),
  });

  it('opened를 뺀 답에서 얻은 수가 모든 기준값에서 서버의 opened와 같다', () => {
    for (const [name, value] of Object.entries(fixture)) {
      const p = value as ThresholdPreview;
      if (!p?.sweep?.some((point) => point.opened)) continue;
      for (const point of p.sweep)
        expect(modelCounts(closed(p), point.threshold), `${name} ${point.threshold}`).toEqual(
          modelCounts(p, point.threshold),
        );
    }
  });

  it('합격 기준이 없는 모델이 낮은 확신도로 양품이라 한 불량도 놓친 불량이며 그 사진을 보인다', () => {
    const base = closed(calm());
    const row = base.photos.find((photo) => photo.defective)!;
    const photo = { ...row, predicted: base.normalLabels[0]!, score: 0.55 };
    const held = countOutcomes({ ...base, currentThreshold: 0.6 }, 0.6, true, [photo]);
    const p: ThresholdPreview = {
      ...base,
      noPassLine: true,
      currentThreshold: 0.6,
      photos: [photo],
      sweep: [{ threshold: 0.6, opened: null, held, test: null, passCandidateDefects: 1 }],
    };
    expect(held).toMatchObject({ missed: 0, reviewDefect: 1 });
    expect(modelCounts(p, 0.6)).toMatchObject({ defects: 1, missed: 1, review: 0 });
    expect(countsCalledGood(p)).toBe(true);
    expect(outcomeCells(p, 0.6, false).defect.pass).toEqual([photo]);
    expect(canFoldPreview(p, { missed: 0 })).toBe(false);
  });

  it('서버가 세지 않은 놓친 불량은 0장이 아니라 모르는 수다', () => {
    const p = { ...calm(), sweep: [] };
    const counts = modelCounts(p, p.currentThreshold);
    expect(counts.missed).toBeNull();
    expect(measuredPreview(p, p.currentThreshold, counts).missed).toBeNull();
    expect(canFoldPreview(p, { missed: 0 })).toBe(false);
  });
});
