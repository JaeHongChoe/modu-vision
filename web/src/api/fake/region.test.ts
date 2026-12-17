import { describe, expect, it } from 'vitest';
import { createFakeRegion, type FakeRegionDeps } from './region';

const rect = {
  kind: 'rect' as const,
  points: [
    [0.1, 0.1],
    [0.9, 0.9],
  ],
};

function setup(over: Partial<FakeRegionDeps> = {}) {
  let evaluations = 0;
  const api = createFakeRegion({
    speedUp: 1000,
    taskOf: () => 'location',
    activeOf: () => 'm1',
    evaluationsOf: () => evaluations,
    conflictScene: false,
    canManage: () => true,
    ...over,
  });
  return { api, reevaluate: () => (evaluations += 1) };
}

describe('가짜 검사 영역', () => {
  it('영역을 바꾸면 새 판이 되고, 다시 평가할 때까지 운영 모델의 자동 합격을 보류한다', async () => {
    const { api, reevaluate } = setup();
    const first = await api.getInspectionRegion('p');
    expect(first.region).toMatchObject({ revision: 0, whole: true });
    expect(first.activeModel).toMatchObject({ evaluated: true, passesHeld: false });

    const saved = await api.setInspectionRegion('p', {
      expectedRevision: 0,
      include: [rect],
      exclude: [],
    });
    expect(saved.region.revision).toBe(1);
    expect(saved.activeModel).toMatchObject({ evaluated: false, passesHeld: true });
    expect(saved.history[0]).toMatchObject({ revision: 1, include: 1, activeModelId: 'm1' });

    reevaluate();
    const after = await api.getInspectionRegion('p');
    expect(after.activeModel).toMatchObject({ evaluated: true, evaluatedRevisions: [0, 1] });

    // 같은 내용은 새 판을 만들지 않는다
    const same = await api.setInspectionRegion('p', {
      expectedRevision: 1,
      include: [rect],
      exclude: [],
    });
    expect(same.region.revision).toBe(1);
  });

  it('먼저 바뀐 판, 사유 없는 가림, 겹치는 불량 표시를 거절한다', async () => {
    const { api } = setup({ conflictScene: true });
    await expect(
      api.setInspectionRegion('p', { expectedRevision: 4, include: [rect], exclude: [] }),
    ).rejects.toMatchObject({ code: 'region_changed' });
    await expect(
      api.setInspectionRegion('p', {
        expectedRevision: 0,
        include: [rect],
        outside: 'mask',
        exclude: [],
      }),
    ).rejects.toMatchObject({ code: 'reason_required' });
    await expect(
      api.setInspectionRegion('p', {
        expectedRevision: 0,
        include: [rect],
        outside: 'mask',
        outsideReason: '지그',
        exclude: [],
      }),
    ).rejects.toMatchObject({
      code: 'labels_in_masked_area',
      details: ['p-scratch-03', 'p-scratch-11'],
    });
  });

  it('문자 읽기 프로젝트와 담당자가 아닌 사람은 바꿀 수 없다', async () => {
    const reader = setup({ taskOf: () => 'reading' }).api;
    expect((await reader.getInspectionRegion('p')).supported).toBe(false);
    const viewer = setup({ canManage: () => false }).api;
    expect((await viewer.getInspectionRegion('p')).canEdit).toBe(false);
    await expect(
      viewer.setInspectionRegion('p', { expectedRevision: 0, include: [rect], exclude: [] }),
    ).rejects.toMatchObject({ code: 'forbidden' });
  });
});
