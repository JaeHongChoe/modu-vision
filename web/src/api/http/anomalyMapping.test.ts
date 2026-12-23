import { expect, test } from 'vitest';
import { anomalyDataset } from './anomalyMapping';
import { anomaly as M } from '../../messages';
import {
  anomalyReviewOrder,
  judgmentSentence,
  scoredAnomalyCounts,
  formatScore,
  groupAnomalyPhotos,
  missStatement,
  previewAnomalyCounts,
  scoreDigits,
  scoreRelation,
  thresholdRange,
  moveThreshold,
  thresholdFormatter,
} from '../../domain/anomaly';
import type { AnomalyPhoto } from '../anomaly';

test('keeps the two role bins, original URL, group key, and server readiness', () => {
  const readiness = {
    total: 2,
    train: 0,
    calibrationGood: 0,
    defects: 0,
    ready: false,
    reason: '양품을 추가하십시오.',
    warnings: ['시험 불량 없음'],
  };
  const base = { name: 'part.png', split: null, thumbnailUrl: '/thumb' };
  const data = anomalyDataset(
    [
      {
        ...base,
        id: '1',
        revision: 3,
        label: 'good',
        groupKey: 'part-a',
        originalUrl: '/original',
      },
      {
        ...base,
        id: '2',
        label: null,
        width: 6144,
        height: 3072,
        previewUrl: '/preview',
        originalUrl: '/original',
      },
    ],
    readiness,
  );
  expect(data.labels).toEqual([
    { id: 'good', name: '양품', tone: 'ok', photoIds: ['1'] },
    { id: 'defect', name: '불량', tone: 'bad', photoIds: [] },
  ]);
  expect(data.unlabeled).toEqual(['2']);
  expect(data.photos['1']).toMatchObject({ preview: '/original', groupKey: 'part-a', revision: 3 });
  expect(data.photos['2']).toMatchObject({
    preview: '/preview',
    original: { url: '/original', width: 6144, height: 3072 },
  });
  expect(data.anomaly).toEqual(readiness);
});

test('preview matches inclusive cutoff, counts failed photos and excludes calibration rows', () => {
  const photo: AnomalyPhoto = {
    photoId: '1',
    label: 'good',
    split: 'test',
    name: 'part.png',
    score: 0.5,
    verdict: 'NG',
    verdictAtThreshold: 'NG',
    originalUrl: null,
    heatmapUrl: null,
  };
  const defect: AnomalyPhoto = {
    ...photo,
    label: 'defect',
    score: 0.49,
    verdict: 'REVIEW',
    verdictAtThreshold: 'OK',
  };
  expect(
    previewAnomalyCounts(
      [photo, defect, { ...defect, score: null }, { ...photo, split: 'val' }],
      'test',
      0.5,
    ),
  ).toEqual({ good: 1, defects: 2, flaggedGood: 1, missedDefects: 1, processingFailures: 1 });
  expect(anomalyReviewOrder(defect)).toBeLessThan(anomalyReviewOrder(photo));
  const failed = [
    { ...photo, score: null },
    { ...defect, score: null },
  ];
  expect(groupAnomalyPhotos(failed, 0.5).map((g) => g.kind)).toEqual(['failed']);
  expect(scoredAnomalyCounts(previewAnomalyCounts(failed, 'test', 0.5), failed)).toEqual({
    good: 0,
    defects: 0,
    flaggedGood: 0,
    missedDefects: 0,
    processingFailures: 2,
  });
});

test('uses the inclusive reject cutoff for an anomaly judgment, not the pass cutoff', () => {
  const line = (
    score: number,
    verdict: 'OK' | 'REVIEW' | 'NG',
    failThreshold: number | null = 0.959,
  ) =>
    judgmentSentence(
      {
        score,
        verdict,
        policyVersion: 3,
        threshold: 0.892,
        passThreshold: 0.892,
        failThreshold,
        reason: 'miss_bound_exceeded',
        autoOkOverride: null,
        heatmapUrl: null,
        regions: [],
      },
      (v) => v.toFixed(3),
    );
  expect(line(0.891, 'REVIEW')).toContain('자동 합격이 보류');
  expect(line(0.8919, 'REVIEW')).toContain('반올림하기 전');
  expect(line(0.892, 'REVIEW')).toContain('재검 구간');
  expect(line(0.894, 'REVIEW')).toContain('합격 후보는 0.892 미만, 불합격 후보는 0.959 이상');
  expect(line(0.894, 'REVIEW')).not.toContain('보류');
  expect(line(0.959, 'NG')).toContain('기준 0.959 이상');
  expect(line(0.961, 'REVIEW', null)).toContain('자동 불합격 기준이 없어');
});

test('states what the sample can show instead of a raw upper bound', () => {
  const parts = (defects: number, missed: number, upper: number | null) => ({
    good: 0,
    defects,
    flaggedGood: 0,
    missedDefects: missed,
    processingFailures: 0,
    missRateUpper95: upper,
  });
  expect(missStatement(parts(0, 0, null))).toEqual({ kind: 'none' });
  // 2개 중 2개를 놓치면 상한이 100%: 이 결과로는 판단할 수 없다고 말한다
  const unbounded = missStatement(parts(2, 2, 1));
  expect(unbounded).toEqual({ kind: 'unbounded', parts: 2, missed: 2 });
  expect(M.missUnbounded(2)).toContain('판단할 수 없습니다');
  const caught = missStatement(parts(16, 0, 0.17075));
  expect(caught).toEqual({ kind: 'caught', parts: 16, upper: 17.1 });
  expect(M.missCaught(16, 17.1)).toBe(
    '시험한 불량 부품 16개를 모두 찾았습니다. 시험한 부품 수를 고려하면 놓칠 수 있는 비율은 17.1% 이하입니다(95% 신뢰). 실제 불량을 모두 찾는다는 뜻은 아닙니다.',
  );
  expect(missStatement(parts(24, 0, 1 - Math.pow(0.05, 1 / 24)))).toEqual({
    kind: 'caught',
    parts: 24,
    upper: 11.8,
  });
  expect(missStatement(parts(30, 2, 0.2))).toEqual({
    kind: 'missed',
    parts: 30,
    missed: 2,
    upper: 20,
  });
});

test('rounds scores to the digits that separate photos and narrows the slider to them', () => {
  expect(scoreDigits([0.956419, 0.966365, 0.958029])).toBe(4);
  expect(scoreDigits([0.2, 0.9])).toBe(3);
  expect(formatScore(0.966118, 4)).toBe('0.9661');
  const range = thresholdRange([0.956419, 0.966365], 0.9602, 1);
  expect(range.min).toBeGreaterThan(0.9);
  expect(range.max).toBe(1);
  expect(range.step).toBe(0.0001);
  expect(thresholdRange([], 0.5)).toEqual({ min: 0.498, max: 0.502, step: 0.0001 });
});

test('이상 점수가 넓게 퍼져도 기준을 넘나드는 사진을 같은 점수로 표시하지 않는다', () => {
  const score = 0.9065356254577637;
  const boundary = 0.9066165089607239;
  const wide = [score, boundary, 0.3, 0.99];
  const digits = scoreDigits(wide, [boundary]);
  expect(wide.slice(0, 2).map((s) => formatScore(s, digits))).toEqual(['0.9065', '0.9066']);
  expect(scoreDigits([0.1, 0.8, 0.8001], [0.2, null, 0.8])).toBe(4);
  expect(scoreDigits([0.1, 0.8, 0.8], [0.2, 0.8])).toBe(3);
});

test('넷째 자리까지 같아도 실제 기준과 같은지, 더 낮은지, 더 높은지 밝힌다', () => {
  const fmt = (x: number) => formatScore(x, 4);
  expect(scoreRelation(0.90001, 0.90002, fmt)).toBe('반올림 전 기준 미만');
  expect(scoreRelation(0.90003, 0.90002, fmt)).toBe('반올림 전 기준 초과');
  expect(scoreRelation(0.90002, 0.90002, fmt)).toBe('기준과 같음');
  expect(scoreRelation(0.899, 0.90002, fmt)).toBe('');
  expect(scoreRelation(null, 0.90002, fmt)).toBe('');
});

test('대량의 점수도 작은 묶음과 같은 자릿수와 막대 범위를 쓴다', () => {
  const many = [...Array<number>(200_000).fill(0.55), 0.8];
  expect(scoreDigits(many)).toBe(scoreDigits([0.55, 0.8]));
  expect(thresholdRange(many, 0.66)).toEqual(thresholdRange([0.55, 0.8], 0.66));
});

test('한 칸씩 올렸다 내리면 직접 입력한 기준의 마지막 자리와 시험 판정까지 되돌린다', () => {
  const step = thresholdRange([0.2, 0.9]).step;
  const up = moveThreshold('0.89779', step, 1);
  expect(up).toBe('0.89879');
  expect(moveThreshold(up, step, -1)).toBe('0.89779');
  const narrow = thresholdRange([0.956419, 0.966365]).step;
  expect(moveThreshold('0.9559999999999999', narrow, 1)).toBe('0.9560999999999999');
  expect(moveThreshold('1e-7', step, 1)).toBe('0.0010001');
  expect(moveThreshold('0.0001', step, -1)).toBe('0');
  expect(moveThreshold('0.9995', step, 1)).toBe('1');
});

test('학습 기준과 검사 기준이 다르면 구별되는 자리까지 보이고, 같은 기준은 반올림한다', () => {
  const values = [0.8934040665626526, 0.8934000000234557];
  expect(values.map(thresholdFormatter(4, [...values, null]))).toEqual(['0.893404', '0.893400']);
  expect(thresholdFormatter(4, [0.12, 0.12, 0.9])(0.12)).toBe('0.1200');
  const near = [0.02, 0.020000000000000007];
  expect(near.map(thresholdFormatter(3, near))).toEqual(near.map(String));
});

test('puts missed defects first, then false alarms, test before validation', () => {
  const p = (id: string, label: 'good' | 'defect', split: 'test' | 'val', v: 'OK' | 'NG') =>
    ({
      photoId: id,
      name: `${id}.png`,
      label,
      split,
      score: 0.5,
      verdict: v,
      verdictAtThreshold: v,
      originalUrl: null,
      heatmapUrl: null,
    }) as AnomalyPhoto;
  const groups = groupAnomalyPhotos(
    [
      p('ok-good', 'good', 'test', 'OK'),
      p('false-val', 'good', 'val', 'NG'),
      p('missed-val', 'defect', 'val', 'OK'),
      p('missed-test', 'defect', 'test', 'OK'),
    ],
    0.6,
  );
  expect(groups.map((g) => [g.kind, g.items.map((i) => i.photoId)])).toEqual([
    ['missed', ['missed-test', 'missed-val']],
    ['falseAlarm', ['false-val']],
    ['correct', ['ok-good']],
  ]);
});
