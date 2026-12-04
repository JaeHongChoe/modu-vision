import { expect, test } from 'vitest';
import { anomalyDataset } from './anomalyMapping';
import { anomaly as M } from '../../messages';
import {
  anomalyReviewOrder,
  formatScore,
  groupAnomalyPhotos,
  missStatement,
  previewAnomalyCounts,
  scoreDigits,
  thresholdRange,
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
      { ...base, id: '1', label: 'good', groupKey: 'part-a', originalUrl: '/original' },
      { ...base, id: '2', label: null },
    ],
    readiness,
  );
  expect(data.labels).toEqual([
    { id: 'good', name: '양품', tone: 'ok', photoIds: ['1'] },
    { id: 'defect', name: '불량', tone: 'bad', photoIds: [] },
  ]);
  expect(data.unlabeled).toEqual(['2']);
  expect(data.photos['1']).toMatchObject({ preview: '/original', groupKey: 'part-a' });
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
  expect(caught).toEqual({ kind: 'caught', parts: 16, upper: 18 });
  expect(M.missCaught(16, 18)).toBe(
    '시험한 불량 부품 16개를 모두 찾았습니다. 다만 16개로 확인할 수 있는 것은 실제로 놓치는 비율이 18%보다 낮을 가능성이 높다(95% 신뢰)는 정도입니다.',
  );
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
