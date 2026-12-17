import { describe, expect, it } from 'vitest';
import { ApiError } from '../types';
import { createFakeApi } from './index';

describe('가짜 어댑터: 영역 분할', () => {
  it('샘플은 사진 14장 중 10장을 확인한 상태이고 학습할 수 있다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const p = await api.createProject({ task: 'segmentation', name: 'x' });
    expect(await api.getDataset(p.id)).toMatchObject({ kind: 'segmentation', photos: [] });
    await api.importPhotos(p.id, {});
    const ds = await api.getDataset(p.id);
    if (ds.kind !== 'segmentation') throw new Error('분할');
    expect(ds.photos).toHaveLength(14);
    expect(ds.readiness).toMatchObject({ ready: true, reviewed: 10 });
    expect(ds.classes).toEqual(['균열', '휨']);
  });

  it('마스크를 저장하면 revision이 오르고, 오래된 revision은 충돌이다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const p = await api.createProject({ task: 'segmentation', name: 'x' });
    await api.importPhotos(p.id, {});
    const ds = await api.getDataset(p.id);
    if (ds.kind !== 'segmentation') throw new Error('분할');
    const id = ds.photos[12]?.id as string; // 아직 확인하지 않은 사진
    expect(ds.masks[id]?.reviewed).toBe(false);
    const edit = {
      revision: 0,
      reviewed: true,
      base: 'current' as const,
      strokes: [
        {
          kind: 'rectangle' as const,
          cls: '균열',
          points: [
            [10, 10],
            [60, 40],
          ] as [number, number][],
        },
      ],
    };
    const saved = await api.saveMask(p.id, id, edit);
    expect(saved.mask).toMatchObject({ revision: 1, reviewed: true, classes: ['균열'] });
    expect(saved.readiness.reviewed).toBe(11);
    await expect(api.saveMask(p.id, id, edit)).rejects.toMatchObject({
      code: 'revision_conflict',
    });
    await expect(
      api.saveMask(p.id, id, {
        ...edit,
        revision: 1,
        strokes: [{ kind: 'brush', cls: '없는종류', points: [[1, 1]] }],
      }),
    ).rejects.toMatchObject({ code: 'invalid_mask_class' });
  });

  it('결과는 자동 합격이 보류된 상태로 놓친 불량이 있고, 기준을 바꾸면 다시 계산한다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const p = await api.createProject({ task: 'segmentation', name: 'x' });
    await api.importPhotos(p.id, {});
    const r = await api.getResults(p.id);
    expect(r.segmentation?.passEvidence.allowAutomaticPass).toBe(false);
    expect(
      r.segmentation?.photos.some((x) => x.verdictAtThreshold === 'OK' && x.verdict === 'REVIEW'),
    ).toBe(true);
    await api.setAnomalyThreshold?.(p.id, 0.3);
    const again = await api.getResults(p.id);
    expect(again.segmentation?.threshold).toBeCloseTo(0.3);
  });
});

describe('가짜 어댑터: 폴더 검사', () => {
  async function trainedProject() {
    const api = createFakeApi({ speedUp: 100 });
    const p = await api.createProject({ task: 'goodbad', name: 'x' });
    await api.importPhotos(p.id, {});
    const job = await api.startTraining(p.id, { speed: '빠르게', imageSize: '', device: '' });
    await new Promise<void>((resolve) => {
      const off = api.watchTrainingJob(job.id, (j) => {
        if (j.status === 'done') {
          off();
          resolve();
        }
      });
    });
    return { api, id: p.id };
  }

  it('모델이 없으면 시작할 수 없다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const p = await api.createProject({ task: 'goodbad', name: 'x' });
    await expect(
      api.startInspection(p.id, { kind: 'folder', folder: '2라인 입고' }),
    ).rejects.toMatchObject({ code: 'model_not_ready' });
  });

  it('등록하지 않은 폴더는 거절하고, 등록 폴더는 끝까지 검사하며 재검은 한 번만 확정한다', async () => {
    const { api, id } = await trainedProject();
    const folders = await api.getInspectionFolders(id);
    expect(folders.input.length).toBeGreaterThan(0);
    await expect(
      api.startInspection(id, { kind: 'folder', folder: '없는 폴더' }),
    ).rejects.toMatchObject({
      code: 'not_found',
    });
    const started = await api.startInspection(id, {
      kind: 'folder',
      folder: folders.input[0] as string,
    });
    let run = await api.getInspection(id, started.id);
    for (let i = 0; i < 100 && run.state === 'running'; i++) {
      await new Promise((r) => setTimeout(r, 30));
      run = await api.getInspection(id, started.id);
    }
    expect(run.state).toBe('completed');
    expect(run.processed).toBe(run.total);
    // 처리하지 못한 사진은 합격이 아니라 재검이다.
    const review = (await api.listInspectionRows(id, started.id, { verdict: 'REVIEW' })).items;
    expect(review.some((r) => r.reason === 'processing_failed')).toBe(true);
    expect(run.reviewCount).toBe(review.length);
    const target = review[0];
    if (!target) throw new Error('재검 행이 있어야 한다');
    const guard = { revision: target.decisionRevision, policyRevision: run.policyRevision };
    const decided = await api.decideInspection(id, started.id, target.id, 'OK', guard);
    expect(decided.decisionRevision).toBe(1);
    const current = (
      await api.listInspectionRows(id, started.id, { current: true, verdict: 'REVIEW' })
    ).items;
    expect(current).toHaveLength(review.length - 1);
    expect(current.some((r) => r.id === target.id)).toBe(false);
    expect(
      (await api.listInspectionRows(id, started.id, { verdict: 'REVIEW' })).items,
    ).toHaveLength(review.length);
    expect(
      (await api.listInspectionRows(id, started.id, { current: true, verdict: 'OK' })).items,
    ).toContainEqual(expect.objectContaining({ id: target.id, decision: 'OK' }));
    const next = { revision: decided.decisionRevision, policyRevision: run.policyRevision };
    await expect(
      api.decideInspection(id, started.id, target.id, 'NG', next),
    ).rejects.toBeInstanceOf(ApiError);
    await expect(api.decideInspection(id, started.id, target.id, 'NG', next)).rejects.toMatchObject(
      {
        code: 'already_decided',
      },
    );
    // 오래된 기록 번호나 검사 기준으로는 확정도 되돌리기도 거절된다.
    await expect(
      api.undoInspection(id, started.id, target.id, { ...next, revision: 0 }),
    ).rejects.toMatchObject({ code: 'revision_conflict' });
    await expect(
      api.undoInspection(id, started.id, target.id, { ...next, policyRevision: 'x'.repeat(64) }),
    ).rejects.toMatchObject({ code: 'policy_changed' });
    const undone = await api.undoInspection(id, started.id, target.id, next);
    expect(undone).toMatchObject({ decision: null, reviewer: null, decisionRevision: 2 });
    const changes = await api.listInspectionRows(id, started.id, { changedAfter: 0 });
    expect(changes.items).toEqual([
      expect.objectContaining({ id: target.id, decision: null, decisionRevision: 2 }),
    ]);
    expect((await api.listInspectionRows(id, started.id, { changedAfter: 2 })).items).toHaveLength(
      0,
    );
    await expect(
      api.undoInspection(id, started.id, target.id, { ...next, revision: 2 }),
    ).rejects.toMatchObject({ code: 'no_decision' });
    await api.decideInspection(id, started.id, target.id, 'OK', { ...next, revision: 2 });
    expect((await api.getInspection(id, started.id)).reviewCount).toBe(review.length - 1);
    const copy = await api.copyInspection(id, started.id, folders.output[0] as string);
    // 사람이 여는 폴더 이름: 식별자가 아니라 프로젝트_검사 시각_검사 이름_복사 시각
    expect(copy.snapshot).not.toContain(started.id);
    expect(copy.snapshot).toMatch(/_\d{4}-\d{2}-\d{2}_\d{4}_폴더 검사 .+_복사 /);
    const finished = await api.getInspection(id, started.id);
    expect(Object.values(copy.copied ?? {}).reduce((a, b) => a + b, 0)).toBe(finished.processed);
  });

  it('중지하면 멈춘 사진까지만 기록하고 aborted가 된다', async () => {
    const { api, id } = await trainedProject();
    const started = await api.startInspection(id, { kind: 'folder', folder: '2라인 입고' });
    const stopping = await api.cancelInspection(id, started.id);
    expect(['stopping', 'running']).toContain(stopping.state);
    let run = stopping;
    for (let i = 0; i < 100 && run.state !== 'aborted' && run.state !== 'completed'; i++) {
      await new Promise((r) => setTimeout(r, 30));
      run = await api.getInspection(id, started.id);
    }
    expect(run.state).toBe('aborted');
    expect(run.processed).toBeLessThan(run.total);
  });

  it('모델 패키지: 진짜 zip을 읽어 내용·규격·이용 안내를 돌려준다. 파일이 없으면 실패한다', async () => {
    const { api, id } = await trainedProject();
    const pkg = await api.buildModelPackage(id);
    expect(pkg.files.map((f) => f.name)).toContain('model.onnx');
    expect(pkg.contract.inputSize).toEqual([224, 224]);
    expect(pkg.licence).toContain('이용');
    const failing = createFakeApi({ speedUp: 100, packageFail: true });
    const q = await failing.createProject({ task: 'goodbad', name: 'y' });
    await failing.importPhotos(q.id, {});
    const job = await failing.startTraining(q.id, { speed: '빠르게', imageSize: '', device: '' });
    await new Promise<void>((resolve) => {
      const off = failing.watchTrainingJob(job.id, (j) => {
        if (j.status === 'done') {
          off();
          resolve();
        }
      });
    });
    await expect(failing.buildModelPackage(q.id)).rejects.toMatchObject({
      code: 'graph_unavailable',
    });
  });
});
