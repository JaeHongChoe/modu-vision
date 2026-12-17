import { expect, it } from 'vitest';
import { synthesisSpec } from '../../domain/synthesis';
import { synthesisBody, synthesisScope, type SynthesisDraft } from './SynthesisTraining';

it('원본 패치의 이진 학습과 분할의 종류별 학습 및 기록용 이름표를 구별한다', () => {
  const d: SynthesisDraft = {
    mode: 'mixed',
    value: { ...synthesisSpec(null).defaults, pasteFraction: 0.5, targetClass: '점' },
  };
  const patch = synthesisBody(d, synthesisScope('patch_resnet18', true, true));
  expect(patch).not.toHaveProperty('targetClass');
  expect(patch.pasteFraction).toBe(0.5);
  expect(synthesisBody(d, synthesisScope('segnext_t', true, true))).toMatchObject({
    pasteFraction: 0.5,
    targetClass: '점',
  });
  expect(synthesisBody(d, synthesisScope('patch_resnet18', true, false)).targetClass).toBe('점');
  const classification = synthesisBody(d, synthesisScope('patch_resnet18', false, true));
  expect(classification).not.toHaveProperty('targetClass');
  expect(classification).not.toHaveProperty('pasteFraction');
});
