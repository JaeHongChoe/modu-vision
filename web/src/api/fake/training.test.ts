import { describe, expect, it, vi } from 'vitest';
import { createFakeApi } from './index';
import { FakeTraining } from './training';

describe('가짜 어댑터: 고급 학습·모델·후보 시험', () => {
  it('불량 판정에 놓침이 없어도 위치가 빠졌으면 저장 평가를 유지하고 사유 없이 지정하지 않는다', async () => {
    const api = createFakeApi({ speedUp: 100, record: ['dense-moderate', 'saved-evaluation'] });
    const project = 'sample-detection';
    const { items, activeModelId } = await api.listModels(project);
    expect(activeModelId).toBeNull();
    const latest = items[0]!;
    const { evaluationFacts } = await api.getResults(project);
    expect(evaluationFacts).toEqual({
      split: 'val',
      total: 24,
      defects: 19,
      missed: 0,
      missedLocations: 3,
      overcalls: null,
    });
    expect(latest.metrics).toMatchObject({
      val: { total: 24, missed: 0, missedLocations: 3, falseRejects: null },
      test: null,
    });
    const preview = await api.getDesignationPreview(project, latest.id);
    expect(await api.routingForecast?.(project, latest.id)).toMatchObject({
      held: true,
      stored: { split: 'val', defects: 19, missed: 0, missedLocations: 3, met: false },
      evaluation: { split: 'val', photos: 24, review: 8, reviewDefects: 3, reviewGood: 5 },
    });
    expect(preview).toMatchObject({
      candidate: evaluationFacts,
      candidateTest: null,
      warning: 'missed_locations',
      reasonRequired: true,
    });
    await expect(api.setActiveModel(project, latest.id, {})).rejects.toMatchObject({
      code: 'reason_required',
    });
    expect((await api.listModels(project)).activeModelId).toBeNull();
  });

  it('카탈로그는 모델별 범위와 이용 허락을 준다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const c = await api.getTrainingCatalogue('recent-screw');
    expect(c.models.map((m) => m.model)).toEqual([
      'efficientnet_b0',
      'efficientnet_b3',
      'patch_resnet18',
      'patch_resnet34',
      'patch_dinov2_s',
      'patch_dinov2_b',
    ]);
    expect(c.models[0]?.weightLicence.status).toBe('unresolved');
    expect(c.models[0]?.ranges.epochs).toEqual([1, 200]);
    // 서버가 이름과 설정별 기본값을 준다. 미리 확정할 수 없는 값(종류별 가중치)만 null이다.
    expect(c.models[0]?.displayName).toBe('분류 경량형');
    expect(c.models[0]?.defaults).toMatchObject({
      batchSize: 8,
      splitRatios: [0.7, 0.15, 0.15],
      classWeights: null,
    });
    // 실험용 패치 모델은 위치 설정(타일 크기·간격)을 가진다.
    expect(c.models[2]?.defaults).toMatchObject({ patchSize: 256, stride: 128 });
    expect(c.models[2]?.ranges.patchSize).toEqual([128, 256, 384]);
  });

  it('시작 전 점검은 학습을 접수하지 않고 서버와 같은 조건에서 메모리 부족을 알린다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const ok = await api.preflightTraining('recent-screw', '빠르게', { batchSize: 4 });
    expect(ok.status).toBe('fits');
    expect(ok.memory?.fits).toBe(true);
    const no = await api.preflightTraining('recent-screw', '빠르게', {
      batchSize: 32,
      inputSize: 320,
    });
    expect(no.status).toBe('insufficient');
    expect(no.memory?.estimatedBytes).toBeGreaterThan(no.memory?.limitBytes ?? 0);
    const patch = await api.preflightTraining('recent-screw', '빠르게', {
      model: 'patch_resnet18',
    });
    expect(patch).toMatchObject({ status: 'not_estimated', memory: null });
    expect((await api.getProject('recent-screw')).status).toBe('trained');
  });

  it('GPU 메모리가 모자라거나 이어 학습의 계약이 다르면 학습을 시작하지 않는다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    await expect(
      api.startTraining('recent-screw', {
        speed: '빠르게',
        imageSize: '',
        device: '',
        advanced: { batchSize: 32, inputSize: 320 },
      }),
    ).rejects.toMatchObject({
      code: 'invalid_training_option',
      message: expect.stringContaining('GPU 메모리'),
    });
    const { items } = await api.listModels('recent-screw');
    const b3 = items.find((i) => i.model === 'efficientnet_b3');
    await expect(
      api.startTraining('recent-screw', {
        speed: '빠르게',
        imageSize: '',
        device: '',
        advanced: { warmStart: b3?.id },
      }),
    ).rejects.toMatchObject({
      code: 'invalid_training_option',
      message: expect.stringContaining('입력 계약'),
    });
    expect((await api.getProject('recent-screw')).status).toBe('trained');
  });

  it('운영 모델 지정은 사유와 함께 기록되고, 되돌리기도 같은 기록이며, 같은 분할끼리 비교한다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const { items } = await api.listModels('recent-screw');
    expect(items.length).toBeGreaterThanOrEqual(2);
    // 예시 프로젝트는 명시적 지정 이전부터 쓰던 모델이 이전으로 운영 모델이 되어 있다.
    const before = await api.listDesignations('recent-screw');
    expect(before.items.map((e) => e.origin)).toEqual(['migration']);
    const current = (await api.getProject('recent-screw')).activeModelId;
    expect(current).toBe(before.items[0]?.modelId);
    const other = items.find((i) => i.id !== current)?.id as string;
    const preview = await api.getDesignationPreview('recent-screw', other);
    expect(preview).toMatchObject({ currentModelId: current, alreadyDesignated: false });
    if (preview.reasonRequired)
      await expect(api.setActiveModel('recent-screw', other, {})).rejects.toMatchObject({
        code: 'reason_required',
      });
    await expect(
      api.setActiveModel('recent-screw', other, { reason: '확인', expectedActiveModelId: other }),
    ).rejects.toMatchObject({ code: 'designation_changed' });
    await api.setActiveModel('recent-screw', other, { reason: '비교 뒤 교체' });
    expect((await api.getProject('recent-screw')).activeModelId).toBe(other);
    const back = await api.getDesignationPreview('recent-screw', current as string);
    expect(back.rollback).toBe(true);
    await api.setActiveModel('recent-screw', current as string, { reason: '되돌림' });
    const after = await api.listDesignations('recent-screw');
    expect(after.items.map((e) => [e.origin, e.modelId, e.previousModelId, e.reason])).toEqual([
      ['rollback', current, other, '되돌림'],
      ['designation', other, current, '비교 뒤 교체'],
      ['migration', current, null, null],
    ]);
    const cmp = await api.compareModels(
      'recent-screw',
      items.slice(0, 2).map((i) => i.id),
    );
    expect(cmp.models).toHaveLength(2);
    expect(cmp.usedForSelection).toBe(false);
    // 목록이 기록된 설정·사진 분할·검증/시험 요약을 함께 준다 (모델마다 결과를 따로 읽지 않는다).
    expect(items[0]?.splitCounts).not.toBeNull();
    expect(items.find((i) => i.model === 'efficientnet_b3')?.trainingOptions).toMatchObject({
      epochs: 15,
    });
    expect(items[0]?.metrics.val?.total).toBeGreaterThan(0);
  });

  it('후보 시험: 같은 키로 다시 보내도 하나이고, 진행하다 끝나면 고른 모델이 목록에 있다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const a = await api.startSearch('recent-screw', { maxRuns: 2 }, 'k1');
    const b = await api.startSearch('recent-screw', { maxRuns: 2 }, 'k1');
    expect(b.id).toBe(a.id);
    expect((await api.getProject('recent-screw')).latestSearchId).toBe(a.id);
    let job = await api.getSearch('recent-screw', a.id);
    for (let i = 0; i < 200 && job.state !== 'done'; i++) {
      await new Promise((r) => setTimeout(r, 20));
      job = await api.getSearch('recent-screw', a.id);
    }
    expect(job.state).toBe('done');
    expect(job.runs).toBe(2);
    const { items } = await api.listModels('recent-screw');
    expect(items.some((i) => i.id === job.selectedModelId)).toBe(true);
    // 후보 시험이 만든 모델은 시험 번호와 검증 전용 표시를 가진다 (직접 학습한 모델과 구별된다).
    const child = items.find((i) => i.id === job.selectedModelId);
    expect(child).toMatchObject({ searchId: a.id, validationOnly: true });
    expect(child?.metrics.test).toBeNull();
    expect(items.filter((i) => i.searchId === null).length).toBeGreaterThanOrEqual(2);
  });

  it('모델에 이름과 메모를 붙이고 비울 수 있다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const { items } = await api.listModels('recent-screw');
    const id = items[0]?.id as string;
    expect(
      await api.describeModel('recent-screw', id, { name: ' 라인 2 시험 ', note: '조명 변경 뒤' }),
    ).toEqual({ id, name: '라인 2 시험', note: '조명 변경 뒤' });
    expect((await api.listModels('recent-screw')).items[0]).toMatchObject({ name: '라인 2 시험' });
    await expect(
      api.describeModel('recent-screw', id, {
        name: '뒤늦은 이름',
        expectedName: '라인 2 시험',
        note: null,
        expectedNote: null,
      }),
    ).rejects.toMatchObject({ code: 'model_description_conflict' });
    expect((await api.listModels('recent-screw')).items[0]).toMatchObject({
      name: '라인 2 시험',
      note: '조명 변경 뒤',
    });
    expect(await api.describeModel('recent-screw', id, { name: '' })).toMatchObject({ name: null });
    expect(
      await api.describeModel('recent-screw', id, { name: '새 이름', expectedName: null }),
    ).toEqual({ id, name: '새 이름', note: '조명 변경 뒤' });
    await expect(
      api.describeModel('recent-screw', 'job_none', { name: 'x' }),
    ).rejects.toMatchObject({
      code: 'not_found',
    });
  });

  it('후보 하나의 시간 어림은 같은 조건의 실측이 있을 때만 값을 준다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    expect(
      (await api.estimateCandidate('recent-screw', { model: 'efficientnet_b0' })).estimatedSeconds,
    ).toBeGreaterThan(0);
    expect(await api.estimateCandidate('recent-screw', { model: 'efficientnet_b3' })).toEqual({
      estimatedSeconds: null,
      basis: null,
    });
  });

  it('후보 시험을 중지하면 대기 후보는 취소된다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const j = await api.startSearch('recent-screw', { maxRuns: 3 }, 'k2');
    expect((await api.cancelSearch('recent-screw', j.id)).state).toBe('stopping');
    let job = await api.getSearch('recent-screw', j.id);
    for (let i = 0; i < 100 && job.state !== 'stopped'; i++) {
      await new Promise((r) => setTimeout(r, 20));
      job = await api.getSearch('recent-screw', j.id);
    }
    expect(job.state).toBe('stopped');
    expect(job.candidates.every((c) => c.state === 'cancelled')).toBe(true);
    await expect(api.cancelSearch('recent-screw', j.id)).rejects.toMatchObject({
      code: 'job_finished',
    });
  });

  it('비교의 개수는 어떤 모델 ID에서도 음수가 아니고 전체 사진 수를 넘지 않는다 (부호 있는 시프트로 음수가 나왔던 결함)', () => {
    const t = new FakeTraining(100, vi.fn(), vi.fn());
    const ids = Array.from({ length: 400 }, (_, i) => `job_p_${i}_${(i * 7919) % 10007}`);
    for (const id of ids) t.add('p', 'efficientnet_b0', 'fast', null, true, 'digest-a', 1, id);
    for (let i = 0; i < ids.length; i += 4) {
      const cmp = t.compare('p', ids.slice(i, i + 4));
      // 모델별 판정 사진 수와 사진 목록 확인값이 비교의 것과 같다 (같은 사진 집합이라는 증거).
      expect(cmp.photoIdsHash).toMatch(/^[0-9a-f]{64}$/);
      for (const m of cmp.models) {
        expect(m.total).toBe(cmp.total);
        for (const n of [m.missed, m.falseRejects, m.review]) {
          expect(n).not.toBeNull();
          expect(n as number).toBeGreaterThanOrEqual(0);
          expect(Number.isInteger(n)).toBe(true);
        }
        expect(m.review).toBeLessThanOrEqual(cmp.total);
      }
    }
  });
});
