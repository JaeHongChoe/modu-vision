import { expect, it } from 'vitest';
import { dataTraining } from './dataTraining';
import { synthetic } from '../messages.synthetic';

it('분류·이상 영역·검출·분할에서 진행 중인 학습을 먼저 엽니다', () => {
  for (const experiment of [false, true]) {
    const next = dataTraining({ status: 'training' }, experiment);
    expect(next.operate).toBe(true);
    expect(next.settings).toBe(false);
    expect(next.label).toBe('학습 진행 보기');
    expect(next.readyNote).toContain('시작할 때 저장한');
  }
  expect(dataTraining({ status: 'trained' }).label).toBe('다음: 학습');
  expect(dataTraining({ status: 'draft' }, true)).toMatchObject({
    label: synthetic.openExperiment,
    settings: true,
  });
});

it('라벨러는 진행 화면이나 실험으로 보내지 않고 담당자에게 요청하도록 안내합니다', () => {
  for (const status of ['training', 'draft', 'trained'] as const) {
    const next = dataTraining(
      { status, access: { role: 'labeller', actions: ['read', 'label'] } },
      true,
    );
    expect(next).toMatchObject({ operate: false, label: '학습 권한 필요', settings: false });
    expect(next.readyNote).toContain(status === 'training' ? '시작할 때 저장한' : '담당자');
  }
  expect(dataTraining(undefined).operate).toBe(false);
});
