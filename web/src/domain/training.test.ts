import { training } from '../messages';
import { describe, expect, it } from 'vitest';
import { hasTrainedModel, inspectionTask, supportsCalibration, trainingTask } from './tasks';
import type { CandidateValidation } from '../api/training';
import {
  bestMarks,
  firstSearchChoices,
  nextSearchChoice,
  sameSearchChoice,
  searchScores,
  searchProgress,
  onlySelectedCandidate,
  buildAdvanced,
  weightFields,
  weightNames,
  buildTiles,
  defaultTiles,
  resizeTiles,
  candidateSettings,
  chosenByValidation,
  comparable,
  comparisonGroups,
  hasComparison,
  hasComparisonGroup,
  rangeKind,
  differenceFrom,
  isKnownSetting,
  isFastClassifier,
  secondsText,
  settingValue,
  sortComparison,
  sortingCounts,
  recordedSorting,
  recordedWeights,
  comparisonTestCount,
  unreportedTestCount,
  fieldCandidateStatus,
  shortScratch,
} from './training';

describe('사전 학습 없이 시작하면서 직접 넣은 회차', () => {
  const scratch = { photos: 32, labels: 2, rounds: 50, batchSize: 16, minimumSteps: 100 };
  it('서버의 최소 단계보다 짧을 때만 필요한 회차를 말한다', () => {
    expect(shortScratch({ epochs: 12 }, scratch)).toEqual({ epochs: 12, needed: 50 });
    expect(shortScratch({ epochs: 50 }, scratch)).toBeNull();
    expect(shortScratch({}, scratch)).toBeNull();
    // 배치를 줄이면 한 회차의 단계가 늘어난다.
    expect(shortScratch({ epochs: 12, batchSize: 4 }, scratch)).toEqual({ epochs: 12, needed: 13 });
    expect(shortScratch({ epochs: 13, batchSize: 4 }, scratch)).toBeNull();
  });
  it('이름표마다 같은 수를 뽑고 남는 사진은 세지 않는다', () => {
    const odd = { ...scratch, photos: 25, batchSize: 8 };
    expect(shortScratch({ epochs: 25 }, odd)).toEqual({ epochs: 25, needed: 34 });
    expect(shortScratch({ epochs: 34 }, odd)).toBeNull();
    expect(shortScratch({ epochs: 25 }, { ...odd, photos: 26, labels: 3 })).toEqual({
      epochs: 25,
      needed: 34,
    });
  });
  it('이름표마다 분할하고 점검 뒤에는 서버가 센 단계 수를 쓴다', () => {
    const data = (a: number, b: number) =>
      ({ kind: 'classification', labels: [{ count: a }, { count: b }] }) as never;
    const options = { epochs: 50, batchSize: 8 };
    const half = { ...options, splitRatios: [0.5, 0.5, 0] as [number, number, number] };
    const warning = { epochs: 50, needed: 100 };
    expect(shortScratch(half, scratch, data(9, 9))).toBeNull();
    expect(
      shortScratch({ ...options, splitRatios: [0.42, 0.58, 0] }, scratch, data(8, 15)),
    ).toEqual(warning);
    const checked = { rounds: 50, steps: 50, minimumSteps: 100 };
    expect(shortScratch(half, scratch, data(9, 9), checked)).toEqual(warning);
  });
  it('직접 정한 분할 비율이면 이름표가 있는 사진 수로 다시 센다', () => {
    const labels = [
      { id: 'a', name: '양품', photoIds: [], count: 40 },
      { id: 'b', name: '불량', photoIds: [], count: 40 },
    ];
    const dataset = { kind: 'classification', labels } as never;
    expect(shortScratch({ epochs: 30, splitRatios: [0.5, 0.25, 0.25] }, scratch, dataset)).toEqual({
      epochs: 30,
      needed: 34,
    });
  });
});

it('중지 중 취소한 후보가 있어도 완료한 수와 진행률을 부풀리지 않는다', () => {
  const cancelled = { options: {}, state: 'cancelled' as const, jobId: null };
  const candidates = [{ ...cancelled, state: 'training' as const }, cancelled];
  expect(searchProgress({ candidates, state: 'stopping' })).toEqual({ completed: 0, ratio: null });
  expect(searchProgress({ candidates, state: 'running' })).toEqual({ completed: 0, ratio: 0 });
  expect(
    searchProgress({ candidates: [{ ...cancelled, state: 'done' }, cancelled], state: 'stopped' }),
  ).toEqual({ completed: 1, ratio: null });
});
it('일부 후보가 실패한 채 끝났으면 성공한 수만 표시하고 진행 막대는 닫는다', () => {
  const done = { options: {}, state: 'done' as const, jobId: 'first' };
  const failed = { ...done, state: 'failed' as const, jobId: null };
  const candidates = [done, failed];
  expect(searchProgress({ candidates, state: 'running' })).toEqual({ completed: 1, ratio: 0.5 });
  expect(searchProgress({ candidates, state: 'done' })).toEqual({ completed: 1, ratio: null });
  expect(searchProgress({ candidates: [done], state: 'done' })).toEqual({ completed: 1, ratio: 1 });
  const selected = { selectedModelId: done.jobId };
  expect(onlySelectedCandidate({ ...selected, candidates })).toBe(true);
  expect(onlySelectedCandidate({ ...selected, candidates: [done] })).toBe(false);
  expect(
    onlySelectedCandidate({ ...selected, candidates: [done, { ...done, jobId: 'second' }] }),
  ).toBe(false);
  expect(onlySelectedCandidate({ selectedModelId: null, candidates })).toBe(false);
});
it('학습 당시 종류 분류 기록이 있을 때만 놓친 불량을 해당 없음으로 봅니다', () => {
  const val = { total: 44, wrong: 1, missed: null };
  const metrics = { val, test: null };
  expect(recordedSorting({ metrics })).toBe(false);
  expect(recordedSorting({ metrics, recordedClassificationMode: 'inspection' })).toBe(false);
  expect(recordedSorting({ metrics, recordedClassificationMode: 'sorting' })).toBe(true);
  for (const extra of [{ missed: 0 }, { missed: 1 }, { falseRejects: 0 }, { missedLocations: 1 }]) {
    expect(
      recordedSorting({
        metrics: { ...metrics, test: { ...val, ...extra } },
        recordedClassificationMode: 'sorting',
      }),
    ).toBe(false);
  }
});
it('과거의 후보 기록에서 놓침 0과 종류 분류의 해당 없음, 평가 실패를 구별한다', () => {
  const sorting = { missed: null, wrong: 5, total: 12 },
    inspection = { ...sorting, missed: 0 };
  expect(searchScores([sorting, { ...sorting, wrong: 0 }])).toEqual({ kind: 'sorting', total: 12 });
  expect(searchScores([inspection, { ...inspection, failed: 1, total: 9 }])).toEqual({
    kind: 'inspection',
    total: 12,
  });
  expect(searchScores([{ ...sorting, wrong: null }])).toEqual({ kind: 'none', total: null });
  expect(searchScores([sorting, { ...inspection, total: 11 }])).toEqual({
    kind: 'mixed',
    total: null,
  });
});
it('시험 후보는 훈련할 수 있는 일반 모델을 고르고 같은 기본 크기를 두 번 권하지 않는다', () => {
  const base = {
    model: 'base',
    trainable: true,
    defaults: { inputSize: 224 },
    ranges: { inputSize: [224, 320] },
  };
  const models = [
    { ...base, model: 'patch_first' },
    { ...base, model: 'missing', trainable: false },
    base,
    { ...base, model: 'second' },
  ];
  const first = nextSearchChoice(models, []);
  expect(first).toEqual({ model: 'base', inputSize: '' });
  expect(sameSearchChoice(first, { ...first, inputSize: '224' }, base)).toBe(true);
  const second = nextSearchChoice(models, [first]);
  expect(second).toEqual({ model: 'base', inputSize: '320' });
  expect(nextSearchChoice(models, [first, second])).toEqual({ model: 'second', inputSize: '' });
  expect(nextSearchChoice([base], [first, second])).toEqual(first);
  expect(nextSearchChoice([{ ...base, model: 'patch_only' }], []).model).toBe('patch_only');
});
it('직접 지정은 프로젝트의 기본 모델로 시작한다', () => {
  const light = {
    model: 'efficientnet_b0',
    trainable: true,
    defaults: { inputSize: 256 },
    ranges: { inputSize: [128, 224] },
  };
  const fast = { model: 'frozen_resnet18', trainable: true, defaults: {}, ranges: {} };
  expect(firstSearchChoices([light, fast], 'frozen_resnet18')).toEqual([
    { model: 'frozen_resnet18', inputSize: '' },
    { model: 'efficientnet_b0', inputSize: '' },
  ]);
  const plain = [
    { model: 'efficientnet_b0', inputSize: '' },
    { model: 'efficientnet_b0', inputSize: '128' },
  ];
  expect(firstSearchChoices([light, fast], 'efficientnet_b0')).toEqual(plain);
  // 학습할 수 없는 기본 모델과 목록에 없는 기본 모델로는 시작하지 않는다
  expect(firstSearchChoices([light, { ...fast, trainable: false }], 'frozen_resnet18')).toEqual(
    plain,
  );
  expect(firstSearchChoices([light], undefined)).toEqual(plain);
});
it('분류를 처음 고른 방법과 관계없이 지금의 양품 이름표가 다음 학습 방식을 정한다', () => {
  for (const task of ['kinds', 'goodbad'] as const) {
    expect(trainingTask({ task, normalLabel: null })).toBe('kinds');
    expect(trainingTask({ task, normalLabel: null, legacyNormalLabels: ['정상'] })).toBe('goodbad');
    expect(trainingTask({ task, normalLabel: null, legacyNormalLabels: [] })).toBe('kinds');
    expect(
      inspectionTask({
        task,
        normalLabel: null,
        legacyNormalLabels: ['양품'],
        classificationMode: 'sorting',
      }),
    ).toBe('kinds');
    expect(inspectionTask({ task, normalLabel: '신규', classificationMode: 'sorting' })).toBe(
      'kinds',
    );
    expect(inspectionTask({ task, normalLabel: '표준', classificationMode: 'inspection' })).toBe(
      'goodbad',
    );
    expect(
      inspectionTask({ task, normalLabel: null, classificationMode: 'sorting' }, 'inspection'),
    ).toBe('goodbad');
    expect(
      inspectionTask({ task, normalLabel: '표준', classificationMode: 'inspection' }, 'sorting'),
    ).toBe('kinds');
    expect(trainingTask({ task, normalLabel: '표준' })).toBe('goodbad');
  }
  expect(trainingTask({ task: 'anomaly', normalLabel: 'good' })).toBe('anomaly');
});

it('검증만 한 후보에 별도 시험 사진이 있고 목록에 시험 기록이 없으면 사용 전에 알린다', () => {
  const item = {
    validationOnly: true,
    metrics: { val: { total: 18 }, test: null },
    splitCounts: { train: 84, val: 18, test: 18 },
  };
  expect(unreportedTestCount(item)).toBe(18);
  expect(unreportedTestCount({ ...item, splitCounts: null })).toBe(0);
  expect(unreportedTestCount({ ...item, splitCounts: { ...item.splitCounts, test: 0 } })).toBe(0);
  expect(unreportedTestCount({ ...item, metrics: { val: null, test: { total: 18 } } })).toBe(0);
  expect(unreportedTestCount({ ...item, validationOnly: false })).toBe(0);
  for (const validationOnly of [true, false]) {
    const model = { ...item, validationOnly };
    expect(comparisonTestCount(model)).toBe(18);
    expect(comparisonTestCount({ ...model, metrics: { val: null, test: { total: 18 } } })).toBe(0);
    expect(comparisonTestCount({ ...model, splitCounts: null })).toBe(0);
    expect(comparisonTestCount({ ...model, splitCounts: { ...model.splitCounts, test: 0 } })).toBe(
      0,
    );
  }
});

it('고정한 사진으로는 그 뒤 학습한 모델만 비교하고 검증 전용 후보는 시험을 확인한 뒤에만 비교한다', () => {
  const candidate = {
    id: 'b',
    createdAt: 20,
    manifestDigest: 'f',
    validationOnly: true,
    metrics: { val: { total: 18 }, test: null },
    splitCounts: { train: 84, val: 18, test: 18 },
  };
  expect(fieldCandidateStatus(candidate, 'a', 10)).toBe('needsTest');
  expect(fieldCandidateStatus({ ...candidate, splitCounts: null }, 'a', 10)).toBe('excluded');
  const tested = { ...candidate, metrics: { val: null, test: { total: 18 } } };
  expect(fieldCandidateStatus(tested, 'a', 10)).toBe('ready');
  expect(fieldCandidateStatus(tested, 'b', 10)).toBe('excluded');
  expect(fieldCandidateStatus(tested, 'a', 20)).toBe('excluded');
  expect(fieldCandidateStatus(tested, 'a', 30)).toBe('excluded');
  expect(fieldCandidateStatus({ ...tested, manifestDigest: null }, 'a', 10)).toBe('excluded');
  expect(fieldCandidateStatus({ ...candidate, validationOnly: false }, 'a', 10)).toBe('ready');
  expect(fieldCandidateStatus(tested, null, 10)).toBe('excluded');
});

it('종류 분류의 오분류 수는 같은 평가의 장수와 정답 수만 쓰며 누락·실패는 0이 아니다', () => {
  expect(sortingCounts(null)).toBeNull();
  expect(sortingCounts({ total: 0, correct: 0 })).toBeNull();
  expect(sortingCounts({ total: 12, correct: 12 })).toEqual({ total: 12, wrong: 0 });
  expect(sortingCounts({ total: 12, correct: 7 })).toEqual({ total: 12, wrong: 5 });
  expect(sortingCounts({ total: 12, wrong: 6, missed: 0 })).toEqual({ total: 12, wrong: 6 });
  expect(sortingCounts({ total: 12, missed: 0 })).toEqual({ total: 12, wrong: null });
  expect(sortingCounts({ total: 12, correct: 12, wrong: 2 })?.wrong).toBeNull();
  expect(sortingCounts({ total: 12, correct: 13 })?.wrong).toBeNull();
  expect(sortingCounts({ total: 12, correct: 11, failed: 1 })).toEqual({
    total: 12,
    failed: 1,
    wrong: null,
  });
});

it('최근 학습 상태와 관계없이 이전에 완성한 모델을 구분한다', () => {
  for (const status of ['cancelled', 'training', 'draft'] as const) {
    expect(hasTrainedModel({ status })).toBe(false);
    expect(hasTrainedModel({ status, latestModelId: 'last' })).toBe(true);
    expect(hasTrainedModel({ status, activeModelId: 'designated' })).toBe(true);
  }
  expect(hasTrainedModel({ status: 'trained' })).toBe(true);
});

it('첫날 기준 맞춤은 양품을 구별하는 분류에만 있고 저장한 판정 방식이 우선한다', () => {
  expect(supportsCalibration({ task: 'goodbad' })).toBe(true);
  expect(supportsCalibration({ task: 'kinds', classificationMode: 'inspection' })).toBe(true);
  expect(supportsCalibration({ task: 'goodbad', classificationMode: 'sorting' })).toBe(false);
  for (const task of ['location', 'segmentation', 'anomaly', 'reading', 'enhancement'] as const)
    expect(supportsCalibration({ task })).toBe(false);
});

it('자동 학습의 단일 기본 모델을 검증에서 고른 후보로 표시하지 않는다', () => {
  const selected = { selectedModelId: 'one', usedForSelection: true };
  expect(chosenByValidation({ ...selected, usedForSelection: false }, 'one')).toBe(false);
  expect(chosenByValidation(selected, 'one')).toBe(true);
  expect(chosenByValidation(selected, 'two')).toBe(false);
  expect(chosenByValidation({ ...selected, selectedModelId: null }, null)).toBe(false);
});

it('자동 후보에서 타일과 학습률·불량 합성을 기본 설정과 구별한다', () => {
  expect(candidateSettings({})).toBe('');
  expect(candidateSettings({ pretrained: true })).toBe('');
  expect(candidateSettings({ pretrained: false })).not.toBe('');
  expect(candidateSettings({ inputMode: 'tile' })).toBe('입력 방식 타일');
  expect(candidateSettings({ tileSize: 512, tileOverlap: 128 })).toBe(
    '타일 크기 512px · 겹침 폭 128px',
  );
  expect(candidateSettings({ learningRate: 0.00006 })).toBe('학습률 0.00006');
  expect(candidateSettings({ synthesis: { mode: 'mixed', targetClass: '긁힘' } })).toBe(
    '불량 사진 합성 (긁힘)',
  );
  expect(
    candidateSettings({
      model: 'patch_resnet18',
      synthesis: { mode: 'mixed', targetClass: '긁힘' },
    }),
  ).toBe('불량 사진 합성');
});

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
  it('검출과 분할의 타일 크기를 바꾸면 허용 범위 안에서 기본 겹침을 맞춘다', () => {
    const tiles = { tileSize: [0, 256, 512, 1024], tileOverlap: [80, 192] };
    const initial = defaultTiles('location', tiles);
    expect(initial.overlap).toBe('192');
    const smaller = resizeTiles('256', tiles, initial);
    expect(smaller.overlap).toBe('80');
    expect(buildTiles(smaller, tiles).options).toEqual({ tileSize: 256, tileOverlap: 80 });
    expect(buildTiles({ ...smaller, overlap: '79' }, tiles).error).not.toBeNull();
    const manual = { ...defaultTiles('segmentation', tiles), overlapEdited: true };
    expect(resizeTiles('256', tiles, manual).overlap).toBe('128');
    expect(resizeTiles('256', { tileSize: [256] }).overlap).toBe('');
  });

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
    for (const missing of ['', ' ', '0x0', '0.00001']) {
      const result = buildAdvanced({ split: ['75', '25', missing] }, ranges);
      expect(result.errors.split).toBeDefined();
      expect(result.options.splitRatios).toBeUndefined();
    }
    expect(buildAdvanced({ split: ['75', '25', '0'] }, ranges).options.splitRatios).toEqual([
      0.75, 0.25, 0,
    ]);
    expect(buildAdvanced({ split: ['', '', ''] }, ranges)).toEqual({ options: {}, errors: {} });
  });
  it('종류가 바뀌면 입력한 가중치를 다른 이름에 넘기지 않는다', () => {
    const names = weightNames({
      kind: 'classification',
      settingsRevision: null,
      photos: {},
      unlabeled: [],
      labels: [
        { id: 'a', name: 'background', photoIds: [], count: 5 },
        { id: 'b', name: '빈 종류', photoIds: [], count: 0 },
        { id: 'c', name: '찍힘', photoIds: ['p'] },
      ],
    });
    expect(names).toEqual(['background', '찍힘']);
    const previous = { background: '3', '빈 종류': '5', 미확인: '' };
    const { fields, inactive, manual } = weightFields(names, previous);
    expect(inactive).toEqual(['빈 종류']);
    expect(manual).toBe(true);
    expect(buildAdvanced({ weights: fields }, ranges).options.classWeights).toEqual({
      background: 3,
      찍힘: 1,
    });
    expect(weightFields([...names, '빈 종류'], previous).fields['빈 종류']).toBe('5');
  });
  it('자바스크립트 객체 속성과 같은 이름도 사용자가 입력한 가중치만 보낸다', () => {
    const names = ['__proto__', 'constructor', 'toString'];
    const { fields, manual } = weightFields(names, { ['__proto__']: '2' });
    expect(manual).toBe(true);
    const built = buildAdvanced({ weights: fields }, ranges);
    expect(built.options.classWeights).toEqual({ ['__proto__']: 2, constructor: 1, toString: 1 });
    expect(weightFields(names, {}).manual).toBe(false);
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
  it('양품 이름표가 없는 분류는 오분류가 첫 기준이다', () => {
    expect(
      sortComparison([m('a', null, 0, 0, 4), m('b', null, 0, 0, 1)]).map((r) => r.modelId),
    ).toEqual(['b', 'a']);
  });
  it('개수 차이만 부호를 가진다', () => {
    expect(differenceFrom(1, 3)).toBe(-2);
    expect(differenceFrom(3, 3)).toBe(0);
    expect(differenceFrom(null, 3)).toBeNull();
  });
  it('비교 묶음은 Z 뒤에도 되풀이되지 않고 같은 분할 기록에는 같은 기호를 쓴다', () => {
    const many = Array.from({ length: 10_001 }, (_, i) => ({ splitDigest: String(i) }));
    const groups = comparisonGroups([
      { splitDigest: null },
      ...many.slice(0, 26),
      { splitDigest: '0' },
      { splitDigest: '' },
      ...many.slice(26),
    ]);
    expect(groups.size).toBe(many.length);
    expect(new Set(groups.values()).size).toBe(many.length);
    expect([0, 25, 26, 27, 51, 52, 701, 702].map((n) => groups.get(String(n)))).toEqual([
      'A',
      'Z',
      'AA',
      'AB',
      'AZ',
      'BA',
      'ZZ',
      'AAA',
    ]);
    expect(hasComparisonGroup(many)).toBe(false);
    expect(hasComparisonGroup([...many, { splitDigest: '67', inputFormatBlocked: true }])).toBe(
      false,
    );
    expect(hasComparisonGroup([...many, { splitDigest: '67' }])).toBe(true);
  });
  it('같은 분할 기록의 모델 2~5개만 비교할 수 있다', () => {
    const items = [
      { id: 'a', splitDigest: 'x' },
      { id: 'b', splitDigest: 'x' },
      { id: 'c', splitDigest: 'y' },
      { id: 'd', splitDigest: null },
    ];
    expect(hasComparison(items, 'a')).toBe(true);
    expect(hasComparison(items, 'c')).toBe(false);
    expect(hasComparison(items, 'd')).toBe(false);
    expect(hasComparison(items, null)).toBe(false);
    expect(comparable(items, ['a', 'b'])).toBe(true);
    expect(comparable(items, ['a', 'c'])).toBe(false);
    expect(comparable(items, ['a'])).toBe(false);
    expect(comparable(items, ['d', 'd'])).toBe(false);
    expect(comparable(items, ['a', 'a'])).toBe(false);
    const blank = items.map((item) => ({ ...item, splitDigest: '' }));
    expect(comparable(blank, ['a', 'b'])).toBe(false);
    expect(hasComparisonGroup(blank)).toBe(false);
    const withHold = items.map((item) => ({ ...item, inputFormatBlocked: item.id === 'a' }));
    expect(comparable(withHold, ['a', 'b'])).toBe(false);
    expect(hasComparison(withHold, 'a')).toBe(false);
    expect(hasComparison(withHold, 'b')).toBe(false);
  });
});

describe('표시', () => {
  it('사용하지 않는 타일과 픽셀 단위를 다른 값에 붙이지 않는다', () => {
    expect(settingValue('inputSize', 256)).toBe('256px');
    expect(settingValue('tileSize', 0)).toBe('사용 안 함');
    expect(settingValue('tileOverlap', 0)).toBe('0px');
    expect(candidateSettings({ inputSize: 256, tileSize: 0 })).toBe(
      '입력 크기 256px · 타일 크기 사용 안 함',
    );
    expect(settingValue('seed', 0)).toBe('0');
  });

  it('학습 당시의 종류가 확인된 경우에만 배열의 가중치에 이름을 붙인다', () => {
    const values = [1, 7.2664524874423835];
    const names = ['background', '얼룩'];
    expect(recordedWeights(values, names, true)).toEqual({
      summary: "배경 픽셀 1 · '얼룩' 약 7.266",
      exact: "배경 픽셀 1 · '얼룩' 7.2664524874423835",
    });
    expect(recordedWeights({ background: 1, 얼룩: 4 }, undefined, true)).toEqual({
      summary: "배경 픽셀 1 · '얼룩' 4",
      exact: null,
    });
    expect(recordedWeights({ background: 3 }, undefined, false)?.summary).toBe("'background' 3");
    for (const bad of [null, 1, ['금'], ['금', '금'], [null, '금'], ['', '금']]) {
      expect(recordedWeights(values, bad, true)?.summary).toBe(
        '종류 이름 기록 없음 · 첫째 값부터 1, 약 7.266',
      );
    }
    expect(recordedWeights([0.000000123456], ['극소'], false)?.summary).toBe("'극소' 약 1.235e-7");
    expect(recordedWeights('recipe', names, false)).toBeNull();
  });

  it('기록된 설정 값을 문장으로', () => {
    expect(settingValue('splitRatios', [0.7, 0.15, 0.15])).toBe('70% / 15% / 15%');
    expect(settingValue('splitRatios', [0.707, 0.29, 0.003])).toBe('70.7% / 29% / 0.3%');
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
    ).toBe('검증 7장: 놓친 불량 0장 · 과검출 1장 · 재검 2장');
    expect(metricLine('test', { total: 7, correct: 6, failed: 0 })).toBe('시험 7장: 정답 6장');
    expect(metricLine('val', { total: 7 })).toBe('검증 7장');
    expect(metricLine('test', { total: 1050, missed: 26, review: 1001 })).toBe(
      '시험 1,050장: 놓친 불량 26장 · 재검 1,001장',
    );
    expect(metricLine('test', { total: 4, earlierMissed: 2 })).toBe(
      '이전 평가 · 시험 4장 · 놓친 불량 2장',
    );
    expect(metricLine('test', { total: 4, missed: 2, earlierMissed: 2 })).toBe(
      '이전 평가 · 시험 4장 · 놓친 불량 2장 · 평가 당시와 같은 모델 파일인지 확인할 수 없습니다.',
    );
    expect(metricLine('val', null)).toBeNull();
    expect(metricLine('val', { total: null })).toBeNull();
  });

  it('다시 계산하지 못한 시험 사진 기록은 저장된 놓친 불량을 그대로 두고 그 사실을 붙인다', async () => {
    const { metricLine } = await import('./training');
    const line = metricLine('test', { total: 4, missed: 2, wrong: 2, notRecomputed: 1 });
    expect(line).toBe(
      '시험 4장: 놓친 불량 2장 · 오분류 2장 · 저장된 기록(사진 1장을 대조하지 못해 다시 계산하지 못함)',
    );
    expect(line).not.toContain('미측정');
    const { operation } = await import('../messages.operation');
    // 서버가 지정을 거절할 때 쓰는 문장과 같다 (backend/tests/test_held_out_replay_fallback.py).
    expect(operation.dialog.heldOutNotRecomputed(4, 1)).toBe(
      '시험 사진 4장 중 1장의 기록을 대조하지 못해 시험 결과를 다시 계산하지 못했고 저장된 결과로 판단했습니다.',
    );
  });

  it('위치를 찾지 못한 불량 사진은 미검과 다른 이름으로 따로 센다 (검출·분할)', async () => {
    const { metricLine } = await import('./training');
    const line = metricLine('val', {
      total: 18,
      missed: 0,
      missedLocations: 11,
      falseRejects: 1,
      review: 2,
      wrong: null,
    });
    expect(line).toBe('검증 18장: 놓친 불량 0장 · 위치 못 찾음 11장 · 과검출 1장 · 재검 2장');
    // 위치 수가 없거나 0이면 말하지 않는다 (분류는 위치 수가 없다)
    expect(metricLine('val', { total: 7, missed: 1, missedLocations: 0 })).toBe(
      '검증 7장: 놓친 불량 1장',
    );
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

  it('개선 없이 기다릴 회차의 기본값: 처음부터 학습하는 검출은 최대 회차, 나머지는 서버의 값', async () => {
    const { defaultPatience } = await import('./training');
    const detector = { defaults: { epochs: 36, patience: 36 }, patienceWithWeights: 10 };
    expect(defaultPatience(detector, true, undefined)).toBe(36);
    expect(defaultPatience(detector, true, ' 80 ')).toBe(80);
    expect(defaultPatience(detector, true, '여덟')).toBe(36);
    expect(defaultPatience(detector, false, '80')).toBe(10);
    // 검출이 아닌 모델과 이전 서버: 받은 값 그대로
    expect(defaultPatience({ defaults: { epochs: 25, patience: 5 } }, true, '80')).toBe(5);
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

describe('비교표의 가장 적음 표시', () => {
  const m = (id: string, missed: number, review: number) =>
    ({ modelId: id, missed, review, falseRejects: 0, wrong: null }) as never;
  it('혼자 가장 적으면 그 모델만 표시한다', () => {
    const marks = bestMarks(sortComparison([m('a', 1, 0), m('b', 0, 5)]));
    expect([...marks]).toEqual([['b', 'best']]);
  });
  it('같으면 공동 최소이고, 재검으로 순서가 갈렸을 때만 첫 행에 덧붙인다', () => {
    const marks = bestMarks(sortComparison([m('a', 0, 6), m('b', 0, 3)]));
    expect(marks.get('b')).toBe('tiedFirst');
    expect(marks.get('a')).toBe('tied');
    const same = bestMarks(sortComparison([m('a', 0, 3), m('b', 0, 3)]));
    expect(same.get('a')).toBe('tied');
    expect(same.get('b')).toBe('tied');
  });
});

it('짧은 학습은 분으로 올리지 않고 후보별 초를 더한 뒤 표시한다', async () => {
  const { trainingEstimateSeconds, totalSeconds } = await import('./training');
  const { train, training } = await import('../messages');
  expect(trainingEstimateSeconds({ estimatedSeconds: 10.8, estimatedMinutes: 1 })).toBe(10.8);
  expect(trainingEstimateSeconds({ estimatedMinutes: 3 })).toBe(180);
  expect(trainingEstimateSeconds({ estimatedMinutes: null })).toBeNull();
  expect(trainingEstimateSeconds({ estimatedSeconds: 0, estimatedMinutes: 1 })).toBeNull();
  expect(train.estimateRange({ shortest: 120, longest: 325 })).toBe('2분~5분 25초');
  expect(train.recapEstimateValue(10.8)).toBe('약 11초');
  expect(train.estimateBasis(1)).toContain('학습 1번의 기록');
  expect(train.estimateBasis(2)).toContain('학습 2번의 최단·최장 시간');
  expect(training.budgetPer(10.8, 4)).toContain('약 43초');
  expect(training.budgetTotal(20.6)).toContain('약 21초');
  expect(totalSeconds([1, 0])).toBeNull();
  expect(totalSeconds([1, NaN])).toBeNull();
});

it('지정할 때 시험 사진을 다시 쓰면 그 사실을 알린다', () => {
  expect(training.holdout.designate(5, false)).toBe(
    '이 모델을 평가하기 위해 따로 둔 시험 사진 5장을 사용했습니다.',
  );
  expect(training.holdout.designate(5, true)).toBe(
    '이 모델을 평가하기 위해 따로 둔 시험 사진 5장을 다시 사용했습니다.',
  );
});
