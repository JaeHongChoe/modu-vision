import { describe, expect, it } from 'vitest';
import type { CandidateValidation } from '../api/training';
import {
  buildAdvanced,
  comparable,
  isMemoryRefusal,
  rangeKind,
  differenceFrom,
  reviewShare,
  isKnownSetting,
  isFastClassifier,
  secondsText,
  settingValue,
  sortComparison,
} from './training';

const ranges = {
  splitRatios: [0, 1],
  inputSize: [128, 224, 320],
  seed: [0, 2147483647],
  epochs: [1, 200],
  batchSize: [2, 32],
  learningRate: [0.000001, 0.1],
  augmentation: ['none', 'standard', 'strong'],
  classWeights: [0.01, 100],
};

describe('설정 범위', () => {
  it('입력 크기·타일·증강은 목록이고 나머지 두 숫자는 범위다', () => {
    expect(rangeKind('inputSize', ranges.inputSize)).toEqual({
      kind: 'choice',
      values: [128, 224, 320],
    });
    expect(rangeKind('epochs', ranges.epochs)).toEqual({ kind: 'range', min: 1, max: 200 });
    expect(rangeKind('augmentation', ranges.augmentation).kind).toBe('choice');
    expect(rangeKind('tileSize', [0, 256, 512]).kind).toBe('choice');
  });
});

describe('입력을 서버 옵션으로', () => {
  it('비운 칸은 보내지 않는다', () => {
    expect(buildAdvanced({}, ranges)).toEqual({ options: {}, errors: {} });
    expect(buildAdvanced({ epochs: ' ' }, ranges).options).toEqual({});
  });
  it('숫자와 허용값을 서버 형식으로 바꾼다', () => {
    const r = buildAdvanced(
      {
        epochs: '5',
        inputSize: '224',
        learningRate: '0.002',
        augmentation: 'strong',
        batchSize: '4',
        seed: '42',
      },
      ranges,
    );
    expect(r.errors).toEqual({});
    expect(r.options).toEqual({
      epochs: 5,
      inputSize: 224,
      learningRate: 0.002,
      augmentation: 'strong',
      batchSize: 4,
      seed: 42,
    });
  });
  it('범위를 벗어나거나 허용값이 아니면 그 칸에 문장을 담는다', () => {
    const r = buildAdvanced(
      { epochs: '500', inputSize: '999', batchSize: '2.5', learningRate: 'x' },
      ranges,
    );
    expect(Object.keys(r.errors).sort()).toEqual([
      'batchSize',
      'epochs',
      'inputSize',
      'learningRate',
    ]);
    expect(r.errors.epochs).toContain('1 ~ 200');
    expect(r.options).toEqual({});
  });
  it('분할 비율은 퍼센트로 입력하고 합이 100이어야 한다', () => {
    expect(buildAdvanced({ split: ['70', '15', '15'] }, ranges).options.splitRatios).toEqual([
      0.7, 0.15, 0.15,
    ]);
    expect(buildAdvanced({ split: ['70', '20', '20'] }, ranges).errors.split).toContain('100');
    expect(buildAdvanced({ split: ['0', '50', '50'] }, ranges).errors.split).toBeDefined();
  });
  it('종류별 가중치는 모든 종류를 보내고 비운 종류는 1이다', () => {
    const r = buildAdvanced({ weights: { OK: '', NG: '3' } }, ranges);
    expect(r.options.classWeights).toEqual({ OK: 1, NG: 3 });
    expect(
      buildAdvanced({ weights: { OK: '', NG: '500' } }, ranges).errors.classWeights,
    ).toBeDefined();
    expect(
      buildAdvanced({ weights: { OK: '', NG: '' } }, ranges).options.classWeights,
    ).toBeUndefined();
  });
  it('서버가 모르는 설정(정상 참조의 에폭 등)은 무시한다', () => {
    expect(buildAdvanced({ epochs: '5' }, { inputSize: [256, 384] }).options).toEqual({});
  });
  it('기본 옵션 위에 얹는다', () => {
    expect(buildAdvanced({ epochs: '3' }, ranges, { model: 'efficientnet_b3' }).options).toEqual({
      model: 'efficientnet_b3',
      epochs: 3,
    });
  });
});

describe('비교', () => {
  const m = (
    modelId: string,
    missed: number | null,
    falseRejects: number,
    review: number,
    wrong: number | null = null,
  ): CandidateValidation => ({
    modelId,
    missed,
    falseRejects,
    review,
    wrong,
    msPerPhoto: 1,
    sizeBytes: 1,
  });
  it('미검 → 재검 → 과검이 적은 모델 먼저', () => {
    const rows = sortComparison([
      m('a', 1, 1, 3),
      m('b', 0, 5, 60),
      m('c', 0, 0, 2),
      m('d', 0, 1, 2),
    ]);
    expect(rows.map((r) => r.modelId)).toEqual(['c', 'd', 'b', 'a']);
  });
  it('정상 이름표가 없는 분류는 오분류가 첫 기준이다', () => {
    expect(
      sortComparison([m('a', null, 0, 0, 4), m('b', null, 0, 0, 1)]).map((r) => r.modelId),
    ).toEqual(['b', 'a']);
  });
  it('재검 비율은 비교한 사진 수에 대한 %이다', () => {
    expect(reviewShare(63, 66)).toBe(95);
    expect(reviewShare(0, 0)).toBe(0);
  });
  it('비율은 0~100 안이고 개수 차이만 부호를 가진다', () => {
    expect(reviewShare(-9, 66)).toBe(0);
    expect(reviewShare(99, 66)).toBe(100);
    expect(differenceFrom(1, 3)).toBe(-2);
    expect(differenceFrom(3, 3)).toBe(0);
    expect(differenceFrom(null, 3)).toBeNull();
  });
  it('같은 분할 기록의 모델 2~5개만 비교할 수 있다', () => {
    const items = [
      { id: 'a', splitDigest: 'x' },
      { id: 'b', splitDigest: 'x' },
      { id: 'c', splitDigest: 'y' },
      { id: 'd', splitDigest: null },
    ];
    expect(comparable(items, ['a', 'b'])).toBe(true);
    expect(comparable(items, ['a', 'c'])).toBe(false);
    expect(comparable(items, ['a'])).toBe(false);
    expect(comparable(items, ['d', 'd'])).toBe(false);
  });
});

describe('표시', () => {
  it('GPU 메모리 거절을 알아본다', () => {
    expect(isMemoryRefusal('GPU 메모리 여유가 부족합니다. 배치 또는 입력 크기를 줄이세요.')).toBe(
      true,
    );
    expect(isMemoryRefusal('이전 모델의 클래스 순서')).toBe(false);
  });
  it('기록된 설정 값을 문장으로', () => {
    expect(settingValue('splitRatios', [0.7, 0.15, 0.15])).toBe('70% / 15% / 15%');
    expect(settingValue('classWeights', { OK: 1, NG: 3 })).toBe('OK 1, NG 3');
    expect(settingValue('pretrained', false)).toBe('아니요');
    expect(settingValue('tileSize', null)).toBe('지정하지 않음');
    expect(settingValue('augmentation', 'recipe')).toBe('서버 권장 설정');
    expect(settingValue('augmentation', 'strong')).toBe('강하게');
    expect(settingValue('transforms', { a: 1 })).toBe('지정하지 않음');
    expect(isKnownSetting('sampler')).toBe(false);
    expect(isKnownSetting('epochs')).toBe(true);
  });
});

describe('서버가 기록한 평가 요약과 기본값', () => {
  it('저장된 평가는 있는 값만 한 줄로 말한다', async () => {
    const { metricLine } = await import('./training');
    expect(
      metricLine('val', { total: 7, missed: 0, falseRejects: 1, review: 2, wrong: null }),
    ).toBe('검증 7장: 미검 0 · 과검 1 · 재검 2');
    expect(metricLine('test', { total: 7, correct: 6, failed: 0 })).toBe('시험 7장: 정답 6');
    expect(metricLine('val', { total: 7 })).toBe('검증 7장');
    expect(metricLine('val', null)).toBeNull();
    expect(metricLine('val', { total: null })).toBeNull();
  });

  it('기본값은 서버가 준 값만 보이고, null은 서버가 정한다고 말한다', async () => {
    const { defaultText } = await import('./training');
    expect(defaultText('batchSize', 16)).toBe('16');
    expect(defaultText('augmentation', 'standard')).toBe('표준');
    expect(defaultText('splitRatios', [0.7, 0.15, 0.15])).toBe('70% / 15% / 15%');
    expect(defaultText('pretrained', false)).toBe('아니요');
    expect(defaultText('tileSize', null)).toBeNull();
    expect(defaultText('classWeights', undefined)).toBeNull();
  });

  it('후보 시험의 총 시간은 모든 후보에 어림이 있을 때만 합계를 낸다', async () => {
    const { totalSeconds } = await import('./training');
    expect(totalSeconds([60, 120])).toBe(180);
    expect(totalSeconds([60, null])).toBeNull();
    expect(totalSeconds([])).toBeNull();
  });

  it('실험용 패치 모델의 타일 크기·간격·블록 수는 서버 범위로 검사한다', async () => {
    const { buildAdvanced } = await import('./training');
    const ranges = { patchSize: [128, 256, 384], stride: [32, 384], unfreezeBlocks: [0, 2] };
    expect(
      buildAdvanced({ patchSize: '256', stride: '128', unfreezeBlocks: '1' }, ranges),
    ).toMatchObject({
      options: { patchSize: 256, stride: 128, unfreezeBlocks: 1 },
      errors: {},
    });
    expect(buildAdvanced({ patchSize: '200', stride: '10' }, ranges).errors).toHaveProperty(
      'patchSize',
    );
    expect(buildAdvanced({ stride: '10' }, ranges).errors).toHaveProperty('stride');
  });
});

describe('이상 영역 입력 방식과 빠른 분류 기록', () => {
  const anomaly = {
    splitRatios: [0, 1],
    inputSize: [256],
    seed: [0, 2147483647],
    inputMode: ['auto', 'whole', 'tile', 'combined'],
  };
  it('입력 방식은 네 값 중 하나만 보낸다', () => {
    expect(rangeKind('inputMode', anomaly.inputMode).kind).toBe('choice');
    expect(buildAdvanced({ inputMode: 'tile' }, anomaly).options.inputMode).toBe('tile');
    expect(buildAdvanced({ inputMode: 'zoom' }, anomaly).errors.inputMode).toBeDefined();
    // 서버가 이 모델에 입력 방식을 알려 주지 않으면 보내지 않는다
    expect(buildAdvanced({ inputMode: 'tile' }, ranges).options.inputMode).toBeUndefined();
  });
  it('기록된 값은 사람이 읽는 말로 쓴다', () => {
    expect(settingValue('inputMode', 'combined')).toBe('함께');
    expect(settingValue('trainingSeconds', 12.43)).toBe('12.4초');
    expect(settingValue('trainingSeconds', 185)).toBe('3분 5초');
    expect(settingValue('model', 'frozen_resnet18')).toBe('빠른 분류');
    expect(isKnownSetting('trainingSeconds')).toBe(true);
    expect(isFastClassifier('frozen_resnet18')).toBe(true);
    expect(isFastClassifier('efficientnet_b0')).toBe(false);
    expect(secondsText(0.02)).toBe('0.1초');
  });
});

it('정상 특징 저장 예산을 고른 배수로 전달한다', () => {
  const budget = { featureBudget: [1, 2] };
  expect(rangeKind('featureBudget', budget.featureBudget).kind).toBe('choice');
  expect(buildAdvanced({ featureBudget: '1' }, budget).options.featureBudget).toBe(1);
  expect(buildAdvanced({ featureBudget: '1.5' }, budget).errors.featureBudget).toBeTruthy();
});
