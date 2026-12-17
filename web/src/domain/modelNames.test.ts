import { describe, expect, it } from 'vitest';
import {
  modelName,
  modelNumber,
  trainingRunNumber,
  modelTitle,
  numberedModelTitle,
  optionValueLabel,
  recordedModelName,
} from './modelNames';
import { rawIdentifiersIn } from './rawIds';

describe('모델 이름', () => {
  it('카탈로그가 표시 이름을 주면 그것을 앞세우고 식별자는 보조로 둔다', () => {
    expect(
      modelName('efficientnet_b0', [{ model: 'efficientnet_b0', displayName: '분류 기본' }]),
    ).toEqual({
      primary: '분류 기본',
      secondary: 'efficientnet_b0',
    });
  });
  it('주지 않으면 알려진 식별자에 한국어 이름을 붙인다', () => {
    expect(modelName('yolox_s').primary).toBe('위치 검출 표준형');
    expect(modelName('oriented_yolox_tiny').primary).toBe('회전 박스 검출');
    expect(modelName('yolox_s').secondary).toBe('yolox_s');
  });
  it('모르는 식별자는 본문에 내보내지 않고 일반 이름을 쓴다 (식별자는 보조로만)', () => {
    expect(modelName('newnet_x')).toEqual({ primary: '학습 모델', secondary: 'newnet_x' });
    expect(modelName(null).primary).toBe('종류 기록 없음');
  });
  it('선택 값을 한국어로 보인다', () => {
    expect(['none', 'standard', 'strong'].map((v) => optionValueLabel('augmentation', v))).toEqual([
      '없음',
      '표준',
      '강하게',
    ]);
    expect(optionValueLabel('inputSize', 224)).toBe('224');
  });
});

describe('하나의 모델 표시 이름과 짧은 번호', () => {
  const id = 'job_' + 'ab12cd'.padEnd(32, '0');
  it('짧은 번호는 접두어를 뺀 앞 6자리이고 서버의 보고서·CSV와 같은 규칙이다', () => {
    expect(modelNumber(id)).toBe('ab12cd');
    expect(modelNumber('job_ocr_' + 'fe98'.padEnd(32, '0'))).toBe('fe9800');
    expect(modelNumber('job_enhance_' + '0a1b2c'.padEnd(32, '0'))).toBe('0a1b2c');
  });
  it('학습 번호는 단일 학습이면 모델 번호로, 자동 학습이면 후보를 묶은 작업 번호로 구별한다', () => {
    expect(trainingRunNumber(id)).toBe(modelNumber(id));
    expect(trainingRunNumber('search_12ab34'.padEnd(39, '0'))).toBe('12ab34');
    expect(trainingRunNumber('search_98fa12'.padEnd(39, '0'))).toBe('98fa12');
  });
  it('서버가 지은 이름을 그대로 쓰고, 없으면 같은 규칙(붙인 이름, 레시피 이름 · 만든 시각)으로 짓는다', () => {
    expect(modelTitle({ id, displayName: '빠른 분류 · 2026-12-02 15:07', model: 'x' })).toBe(
      '빠른 분류 · 2026-12-02 15:07',
    );
    expect(modelTitle({ id, name: '2라인 기준', model: 'frozen_resnet18' })).toBe('2라인 기준');
    const made = modelTitle({ id, model: 'frozen_resnet18', createdAt: 1_765_000_000 });
    expect(made).toMatch(/^빠른 분류 · \d{4}-\d{2}-\d{2} \d{2}:\d{2}$/);
    expect(modelTitle({ id, model: null })).toBe('모델 ab12cd');
    expect(recordedModelName(null, id)).toBe('모델 ab12cd');
  });
  it('같은 시각이나 이름인 모델의 선택·확인 문구는 번호로 구분하며 번호만 있으면 반복하지 않는다', () => {
    const displayName = '빠른 분류 · 2026-12-02 15:07';
    expect(numberedModelTitle({ id, displayName })).toBe(displayName + ' · 번호 ab12cd');
    expect(numberedModelTitle({ id: 'job_789abc34', displayName })).toBe(
      displayName + ' · 번호 789abc',
    );
    expect(numberedModelTitle({ id, name: '검사 후보' })).toBe('검사 후보 · 번호 ab12cd');
    expect(numberedModelTitle({ id })).toBe('모델 ab12cd');
  });
  it('어떤 경로로 지은 이름에도 내부 식별자가 없다', () => {
    const names = [
      modelTitle({ id, model: 'anomalib_padim', createdAt: 1_765_000_000 }),
      modelTitle({ id, model: 'rfdetr_nano_obb' }),
      modelTitle({ id }),
      recordedModelName(undefined, id),
    ];
    expect(rawIdentifiersIn(names.join('\n'))).toEqual([]);
  });
});

describe('내부 식별자 찾기', () => {
  it('작업 번호, 레시피 식별자, 학습 엔진 이름을 찾는다', () => {
    expect(
      rawIdentifiersIn(
        [
          '모델 job_0123abcd',
          '레시피 frozen_resnet18',
          'efficientnet_b0',
          'resnet18.a1_in1k',
          'GetiTune EfficientNet-B0',
          'anomalib/PatchCore',
        ].join('\n'),
      ),
    ).toHaveLength(6);
  });
  it('사람이 읽는 이름과 짧은 번호는 통과한다', () => {
    expect(
      rawIdentifiersIn('빠른 분류 · 2026-12-02 15:07 · 번호 ab12cd\nRF-DETR Nano 회전 박스'),
    ).toEqual([]);
  });
});
