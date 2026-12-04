import { describe, expect, it } from 'vitest';
import { modelName, optionValueLabel } from './modelNames';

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
    expect(modelName('yolox_s').secondary).toBe('yolox_s');
  });
  it('모르는 식별자는 그대로 보이고 보조 글자는 없다', () => {
    expect(modelName('newnet_x')).toEqual({ primary: 'newnet_x', secondary: null });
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
