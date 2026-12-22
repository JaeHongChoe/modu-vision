import { describe, expect, it } from 'vitest';
import type { SearchJob } from '../training';
import type { TaskKind } from '../types';
import {
  createFakeTrainingInsight,
  type FakeInsightDeps,
  type FakeRunView,
} from './trainingInsight';

function deps(task: TaskKind, over: Partial<FakeInsightDeps> = {}): FakeInsightDeps {
  return {
    speedUp: 1000,
    task: () => task,
    job: () => null,
    search: () => null,
    model: (_p, id) => (id.startsWith('m') ? { singleFit: id === 'm-frozen', epochs: 12 } : null),
    seeded: (_p, id) => id === 'm-seed',
    ...over,
  };
}

const running: FakeRunView = { state: 'running', done: 7, total: 30, singleFit: false };

describe('가짜 학습 곡선', () => {
  it('진행 중인 학습은 끝난 회차까지만 있고 보관한 회차가 없다', async () => {
    const api = createFakeTrainingInsight(deps('goodbad', { job: () => running }));
    const c = await api.getTrainingCurves('p', 'job-1');
    const s = c.series[0]!;
    expect(c.kind).toBe('training');
    expect(s.method).toBe('epochs');
    expect(s.points.map((p) => p.epoch)).toEqual([1, 2, 3, 4, 5, 6, 7]);
    expect(s.totalEpochs).toBe(30);
    expect(s.keptEpoch).toBeNull();
    // 두 이름표 분류는 검증 사진의 놓친 불량·과검출을 회차마다 센다
    expect(s.points[0]).toMatchObject({ defects: 4, goods: 3 });
    expect(typeof s.points[0]!.missed).toBe('number');
  });

  it('과제마다 그 과제의 검증 점수를 준다', async () => {
    const view = { ...running, state: 'done' as const, done: 30 };
    const pointOf = async (task: TaskKind) =>
      (await createFakeTrainingInsight(deps(task, { job: () => view })).getTrainingCurves('p', 'j'))
        .series[0]!;
    expect(await pointOf('location')).toMatchObject({ keptEpoch: expect.any(Number) as number });
    expect((await pointOf('location')).points[0]).toHaveProperty('map50');
    expect((await pointOf('segmentation')).points[0]).toHaveProperty('dice');
    expect((await pointOf('kinds')).points[0]).toHaveProperty('f1');
    expect((await pointOf('anomaly')).method).toBe('single_fit');
    expect((await pointOf('anomaly')).points).toEqual([]);
  });

  it('후보 시험은 후보마다 곡선 하나이고, 고른 후보를 표시한다', async () => {
    const search = {
      id: 's1',
      selectedModelId: 'c2',
      candidates: [
        { jobId: 'c1', state: 'done', options: { model: 'a', epochs: 5 } },
        { jobId: null, state: 'queued', options: { model: 'a' } },
        { jobId: 'c2', state: 'done', options: { model: 'frozen_resnet18' } },
      ],
    } as unknown as SearchJob;
    const api = createFakeTrainingInsight(deps('kinds', { search: () => search }));
    const c = await api.getTrainingCurves('p', 's1');
    expect(c.kind).toBe('search');
    expect(c.series.map((s) => [s.candidate, s.selected, s.method])).toEqual([
      [1, false, 'epochs'],
      [3, true, 'single_fit'],
    ]);
    expect(c.series[0]!.points).toHaveLength(5);
  });

  it('모델 번호로 물으면 그 모델의 끝난 곡선을 주고, 모르는 번호는 찾을 수 없다', async () => {
    const api = createFakeTrainingInsight(deps('kinds'));
    const s = (await api.getTrainingCurves('p', 'm-1')).series[0]!;
    expect([s.state, s.points.length]).toEqual(['done', 12]);
    await expect(api.getTrainingCurves('p', 'nothing')).rejects.toMatchObject({
      code: 'not_found',
    });
  });
});

describe('가짜 처리 시간', () => {
  it('처음부터 있던 모델은 잰 기록을 지니고, 늘 장치와 사진 크기가 함께 있다', async () => {
    const api = createFakeTrainingInsight(deps('goodbad'));
    const st = await api.getModelTiming('p', 'm-seed');
    expect(st.measuring).toBe(false);
    expect(st.timing).toMatchObject({
      source: 'measurement',
      device: { kind: 'cpu' },
      photoSize: { width: 1280, height: 960 },
    });
    expect(st.timing!.device.name).toContain('연습용');
  });

  it('새 모델은 잠시 측정 중이었다가 기록이 생긴다', async () => {
    const api = createFakeTrainingInsight(deps('goodbad'));
    expect((await api.getModelTiming('p', 'm-new')).measuring).toBe(true);
    await new Promise((r) => setTimeout(r, 20));
    const after = await api.getModelTiming('p', 'm-new');
    expect(after.measuring).toBe(false);
    expect(after.timing?.medianMs).toBeGreaterThan(0);
  });

  it('비교에서 잰 시간은 기록이 없을 때만 모델에 남는다', async () => {
    const api = createFakeTrainingInsight(deps('kinds'));
    const first = api.recordComparison('p', 'm-a', 65);
    expect(first).toMatchObject({ source: 'comparison', photos: 65 });
    expect(api.timingOf('p', 'm-a')?.source).toBe('comparison');
    await api.measureModelTiming('p', 'm-a');
    api.recordComparison('p', 'm-a', 65);
    expect(api.timingOf('p', 'm-a')?.source).toBe('measurement');
  });

  it('잴 수 없는 과제는 까닭을 말하고 다시 재기를 거절한다', async () => {
    const api = createFakeTrainingInsight(deps('reading'));
    const st = await api.getModelTiming('p', 'm-1');
    expect([st.measurable, st.reason, st.timing]).toEqual([false, 'not_supported', null]);
    await expect(api.measureModelTiming('p', 'm-1')).rejects.toMatchObject({
      code: 'timing_not_supported',
    });
    await expect(api.getModelTiming('p', 'nothing')).rejects.toMatchObject({ code: 'not_found' });
  });
});
