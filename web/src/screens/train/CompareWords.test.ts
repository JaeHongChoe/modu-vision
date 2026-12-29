import { it, expect } from 'vitest';
import { result, training } from '../../messages';

it('목록의 사진 구성 기호로 모델을 고르고 공통 사진의 판정을 비교합니다', () => {
  expect(training.colSplit).toBe('사진 구성 기호');
  expect(training.modelsLead).toContain('기호가 같은 모델');
  expect(result.temperatureAtBound).toContain('같은 사진에서 두 모델의 판정을 비교하십시오.');
});
