import { describe, expect, it } from 'vitest';
import { designatedModel } from './messages.designated';
import { overview } from './messages.operation';
import { trends } from './messages.trends';
import { operatingModelOf } from './screens/operation/useOperatingModel';

const items = [
  { at: '2026-12-24T03:00:00+00:00', modelId: 'job_b' },
  { at: '2026-12-20T03:00:00+00:00', modelId: 'job_a' },
];
const OTHER = '이전 운영 모델의 기록은 이 수에 포함하지 않습니다.';

describe('다른 모델을 지정한 뒤의 수', () => {
  const now = operatingModelOf(items, 'job_b')!;

  it('지금 운영 모델의 번호와 지정한 시각을 말하고, 이전 모델의 기록이 빠졌음을 밝힌다', () => {
    expect(now.earlier).toBe(true);
    expect(now.designated).toMatch(/^2026/);
    const name = `현재 운영 모델(${now.number} · ${now.designated} 지정)`;
    expect(trends.hold.none('7일', now)).toBe(
      `최근 7일 동안 자동 합격을 보류한 상태에서 ${name}이 합격으로 판단한 사진이 없습니다. ${OTHER}`,
    );
    expect(overview.passCriterion.field(0, 0, now)).toBe(
      `${name}에 대해 현장에서 확인한 불량 부품이 아직 없습니다. 놓친 불량은 미측정입니다. ${OTHER}`,
    );
    expect(overview.passCriterion.field(3, 1, now)).toBe(
      `${name}에 대해 현장에서 확인한 불량 부품 3개 중 놓친 불량은 1개입니다. ${OTHER}`,
    );
  });

  it('이전 운영 모델이 없으면 없는 기록을 말하지 않고, 지정 이력을 읽지 못하면 시각을 지어내지 않는다', () => {
    const first = operatingModelOf(items.slice(0, 1), 'job_b');
    expect(trends.hold.none('7일', first)).not.toContain('이전 운영 모델');
    const unread = operatingModelOf(undefined, 'job_b')!;
    expect(designatedModel.name(unread)).toBe(`현재 운영 모델(${unread.number})`);
    expect(operatingModelOf(items, null)).toBeNull();
  });

  it('다시 지정한 모델은 마지막으로 지정한 시각을 쓴다', () => {
    const again = operatingModelOf(
      [{ at: '2026-12-25T03:00:00+00:00', modelId: 'job_a' }, ...items],
      'job_a',
    )!;
    expect(again.designated).toContain('25');
  });

  it('이전 운영 모델이 놓쳤을 불량을 한 줄로 남긴다', () => {
    expect(designatedModel.earlier({ models: 1, held: 40, confirmedFail: 2 })).toBe(
      '이전 운영 모델의 보류 기간 대조: 합격으로 판단한 사진 40장 중 2장을 사람이 불합격으로 확정했습니다.',
    );
    expect(designatedModel.earlier({ models: 2, held: 40, confirmedFail: 0 })).toContain(
      '이전 운영 모델 2개의',
    );
  });
});
