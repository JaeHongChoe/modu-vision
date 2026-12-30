import type { AnomalyPhoto, AnomalyResults } from '../anomaly';
import type { PassEvidence } from '../passEvidence';
import type { ClassificationDataset } from '../types';
import { anomaly as A } from '../../messages';
import type { PhotoFactory } from './sampleData';
import { fakeEvidence, neededMore, rankedCapture, type FakeGate } from './evidence';
import { photoDataUrl } from './photoArt';

/**
 * 가짜 이상 영역 프로젝트 (주소로만 연다: /p/sample-anomaly/...). 결과·근거·입력 방식 화면을 찍으려고 둔다.
 * 두 장면: 기본은 따로 확인한 불량 8개 중 1개를 놓쳐 보류, `record=anomaly-good-only`는 양품만으로 기준을 정해 불량 검증이 없다
 * (기본 시작 방식에서는 검증될 때까지 보류).
 * 숫자끼리 맞도록 결과와 근거를 같은 값에서 만든다.
 */
export const ANOMALY_ID = 'sample-anomaly';
export const ANOMALY_NAME = '신규 커버 이상 영역';
export const ANOMALY_MODEL = 'anomaly-model-0001';

const THRESHOLD = 0.62;

const ANOMALY_GATE: FakeGate = {
  defects: 8,
  misses: 1,
  reviewList: [
    [0.6, true],
    [0.58, false],
    [0.55, false],
    [0.49, true],
    ...Array.from({ length: 16 }, (_, i): [number, boolean] => [0.45 - i * 0.02, false]),
  ],
};

/**
 * 이 프로젝트의 근거 (프로젝트 상세와 결과가 같은 값을 쓴다).
 * 양품만으로 정한 모델은 서버와 같이 시작 방식을 따른다: 기본(검증될 때까지 보류)은 현장 불량 0묶음에서 보류하고
 * 놓침 없이 필요한 묶음 수를 말하며, 불량 검증 없이 합격 허용이면 사유 없이 열려 있지만 검증되지 않았다.
 */
export function fakeAnomalyEvidence(
  goodOnly: boolean,
  missRateTarget: number,
  mode: 'pass_while_unverified' | 'hold_until_verified' = 'hold_until_verified',
): PassEvidence {
  if (goodOnly) {
    const held = mode === 'hold_until_verified';
    return {
      modelId: ANOMALY_MODEL,
      threshold: THRESHOLD,
      reason: held ? 'miss_bound_exceeded' : null,
      override: null,
      missRateTarget,
      defects: 0,
      misses: 0,
      upper95: null,
      needed: held ? neededMore(0, 0, missRateTarget) : null,
      onlyGood: true,
      verified: false,
      targetReviewShare: 0.1,
      reviewRanking: [],
    };
  }
  return {
    ...fakeEvidence(ANOMALY_GATE, missRateTarget, null, ANOMALY_MODEL),
    threshold: THRESHOLD,
    reviewRanking: rankedCapture(ANOMALY_GATE.reviewList),
  };
}

function photo(i: number, defect: boolean, score: number): AnomalyPhoto {
  const verdict = score >= THRESHOLD ? 'NG' : score >= THRESHOLD * 0.8 ? 'REVIEW' : 'OK';
  const url = photoDataUrl({
    kind: 'plate',
    seed: 1200 + i,
    ...(defect ? { defects: [{ t: '긁힘', x: 40 + (i % 3) * 10, y: 50, w: 12, h: 6 }] } : {}),
  });
  return {
    photoId: `anomaly-p${i}`,
    name: `COVER_${String(i + 1).padStart(4, '0')}.jpg`,
    label: defect ? 'defect' : 'good',
    split: 'test',
    score,
    verdictAtThreshold: verdict,
    verdict,
    originalUrl: url,
    heatmapUrl: null,
    thumbnailUrl: url,
    previewUrl: url,
  };
}

export function fakeAnomalyResults(
  goodOnly: boolean,
  missRateTarget: number,
  mode?: 'pass_while_unverified' | 'hold_until_verified',
): AnomalyResults {
  const defects = goodOnly ? 0 : 8;
  const missed = goodOnly ? 0 : 1;
  const independent = {
    good: 40,
    defects,
    flaggedGood: 4,
    missedDefects: missed,
    processingFailures: 0,
  };
  const evidence = fakeAnomalyEvidence(goodOnly, missRateTarget, mode);
  const photos: AnomalyPhoto[] = [
    ...Array.from({ length: defects }, (_, i) => photo(i, true, i === 0 ? 0.41 : 0.7 + i * 0.03)),
    ...Array.from({ length: 12 }, (_, i) =>
      photo(20 + i, false, i < 4 ? 0.66 - i * 0.01 : 0.2 + i * 0.01),
    ),
  ];
  return {
    modelId: ANOMALY_MODEL,
    threshold: THRESHOLD,
    calibration: {
      good: 30,
      defects: goodOnly ? 0 : 6,
      flaggedGood: 3,
      missedDefects: 0,
      processingFailures: 0,
      threshold: THRESHOLD,
      warning: null,
      warningCode: null,
    },
    calibrationAtThreshold: {
      good: 30,
      defects: goodOnly ? 0 : 6,
      flaggedGood: 3,
      missedDefects: 0,
      processingFailures: 0,
    },
    independent,
    independentParts: { ...independent, missRateUpper95: evidence.upper95 },
    reason: evidence.reason as AnomalyResults['reason'],
    autoOkOverride: null,
    photos,
    passEvidence: evidence,
    passEvidenceCurrent: true,
  };
}

/** 사진과 이름표: 양품 40장, 불량 8장 (양품만 장면은 불량 없음). 서버의 역할 칸과 같은 모양이다. */
export function fakeAnomalyDataset(f: PhotoFactory, goodOnly: boolean): ClassificationDataset {
  const good = Array.from({ length: 40 }, (_, i) => f.make({ kind: 'plate', seed: 1300 + i }));
  const bad = goodOnly
    ? []
    : Array.from({ length: 8 }, (_, i) =>
        f.make({
          kind: 'plate',
          seed: 1400 + i,
          defects: [{ t: '긁힘', x: 30 + (i % 4) * 10, y: 55, w: 12, h: 6 }],
        }),
      );
  return {
    kind: 'classification',
    settingsRevision: null,
    anomaly: {
      total: good.length + bad.length,
      train: 28,
      calibrationGood: 12,
      defects: bad.length,
      ready: true,
      code: null,
      reason: null,
      warnings: [],
      warningCodes: [],
      roleCounts: { good: good.length, defect: bad.length, unlabeled: 0 },
    },
    labels: [
      { id: 'good', name: A.good, tone: 'ok', photoIds: good.map((p) => p.id) },
      { id: 'defect', name: A.defect, tone: 'bad', photoIds: bad.map((p) => p.id) },
    ],
    unlabeled: [],
    photos: Object.fromEntries([...good, ...bad].map((p) => [p.id, p])),
  };
}
