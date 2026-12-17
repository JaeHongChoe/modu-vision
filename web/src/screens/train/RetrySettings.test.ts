import { expect, it } from 'vitest';
import { retryDraft } from './RetrySettings';
import { buildAdvanced, buildTiles } from '../../domain/training';
import { synthesisBody, synthesisScope } from './SynthesisTraining';
const model = {
  model: 'segnext_t',
  pretrainedChoices: [true, false],
  warmStart: true,
  synthesis: {},
  ranges: {
    epochs: [1, 200],
    seed: [0, 2147483647],
    splitRatios: [0, 1],
    classWeights: [0.01, 100],
    tileSize: [0, 256, 512],
    tileOverlap: [0, 384],
  },
};
it('중지 전의 입력을 이름 기준으로 불러오고 비율·0·체크 해제를 그대로 다시 보낸다', () => {
  const settings = {
    epochs: 3,
    seed: 0,
    splitRatios: [0.71, 0.29, 0],
    classWeights: { background: 1, 얼룩: 2.5 },
  };
  const d = retryDraft(
    { ...settings, pretrained: false, tileSize: 256, tileOverlap: 0 },
    model,
    [],
  )!;
  expect(d.values.split).toEqual(['71', '29', '0']);
  expect(d.pretrained).toBe(false);
  expect(buildAdvanced(d.values, model.ranges)).toEqual({ options: settings, errors: {} });
  expect(buildTiles(d.tiles!, model.ranges)).toEqual({
    options: { tileSize: 256, tileOverlap: 0 },
    error: null,
  });
});
it('학습 가능한 모델이 사라졌거나 항목을 지원하지 않으면 다른 설정으로 바꾸지 않는다', () => {
  expect(retryDraft({ model: 'patch_resnet18' }, model, [])).toBeNull();
  expect(retryDraft({ model: 'patch_resnet18' }, undefined, [])).toBeNull();
  expect(retryDraft({ patchSize: 128 }, model, [])).toBeNull();
  expect(retryDraft({ warmStart: 'job_1' }, model, [])).toBeNull();
  expect(retryDraft({ warmStart: 'job_1' }, model, [{ id: 'job_1', warmStart: false }])).toBeNull();
  expect(retryDraft({ warmStart: 'job_1' }, model, [{ id: 'job_1', warmStart: true }])?.warm).toBe(
    'job_1',
  );
  expect(retryDraft({ pretrained: true }, { ...model, pretrainedChoices: [false] }, [])).toBeNull();
  expect(retryDraft({ synthesis: {} }, { ...model, synthesis: null }, [])).toBeNull();
});
it('합성 방식을 바꾸지 않고 실제 불량 직접 사용·붙여넣기 확률과 관심 영역을 복원한다', () => {
  const s = {
    mode: 'mixed' as const,
    realFraction: 0,
    pasteFraction: 0.125,
    syntheticPerGood: 0.125,
    roiFraction: [0, 0, 0.25, 1],
    targetClass: '얼룩',
  };
  const d = retryDraft({ synthesis: s }, model, [])!;
  expect(synthesisBody(d.synthesis!, synthesisScope(model.model, true, true))).toMatchObject(s);
});
