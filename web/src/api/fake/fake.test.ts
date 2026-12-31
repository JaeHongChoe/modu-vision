import { describe, expect, it } from 'vitest';
import { nextStep } from '../../domain/resumeStep';
import { ApiError } from '../types';
import { createFakeApi, parseFakeOptions } from './index';

describe('parseFakeOptions', () => {
  it('?fake= 쉼표 목록을 읽는다', () => {
    expect(parseFakeOptions('?fake=import-error,slow')).toMatchObject({
      importError: true,
      slow: true,
      speedUp: 1,
      packageFail: false,
      stalePolicy: false,
      decidedElsewhere: false,
    });
    expect(parseFakeOptions('?fake=stale-policy,decided-elsewhere')).toMatchObject({
      stalePolicy: true,
      decidedElsewhere: true,
    });
    expect(parseFakeOptions('?fake=package-fail').packageFail).toBe(true);
    expect(parseFakeOptions('?fake=fast').speedUp).toBe(10);
    expect(parseFakeOptions('')).toMatchObject({
      importError: false,
      slow: false,
      speedUp: 1,
      packageFail: false,
      stalePolicy: false,
      decidedElsewhere: false,
    });
  });
});

describe('가짜 어댑터', () => {
  it('최근 양품·불량 예시에는 학습 당시의 양품 이름표가 있고 종류 분류에는 없다', async () => {
    const api = createFakeApi();
    const project = await api.getProject('recent-screw');
    expect(project.normalLabel).toBe('양품');
    const ds = await api.getDataset(project.id);
    expect(ds.kind).toBe('classification');
    if (ds.kind !== 'classification') return;
    expect(ds.labels.find((l) => l.name === project.normalLabel)?.photoIds).toHaveLength(40);
    expect((await api.getProject('recent-parts')).normalLabel).toBeNull();
    await api.setNormalLabel(project.id, null, ds.settingsRevision);
    expect((await api.getProject(project.id)).normalLabel).toBeNull();
  });

  it('샘플 프로젝트는 서버의 샘플과 같다: 양품 12 · 불량 12, 모두 이름표가 있고 경고할 것이 없다', async () => {
    const api = createFakeApi();
    const p = await api.createSampleProject();
    const ds = await api.getDataset(p.id);
    expect(ds.kind).toBe('classification');
    if (ds.kind !== 'classification') return;
    expect(ds.labels.map((l) => [l.name, l.photoIds.length])).toEqual([
      ['양품', 12],
      ['불량', 12],
    ]);
    expect(ds.unlabeled).toHaveLength(0);
    expect(Object.values(ds.photos).filter((x) => x.duplicateOf)).toHaveLength(0);
    expect((await api.getProject(p.id)).normalLabel).toBe('양품');
    expect((await api.getSampleInfo()).photoCount).toBe(24);
  });

  it('자동 합격이 보류면 폴더 검사도 서버처럼 합격 판정을 재검으로 보낸다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const run = await api.startInspection('recent-screw', { kind: 'folder', folder: '2라인 입고' });
    await new Promise((r) => setTimeout(r, 300));
    const done = await api.getInspection('recent-screw', run.id);
    expect(done.counts.OK ?? 0).toBe(0);
    expect(done.policy?.automaticPassSuspended).toBe(true);
    const open = createFakeApi({ speedUp: 100, record: ['auto-pass-open'] });
    const run2 = await open.startInspection('recent-screw', {
      kind: 'folder',
      folder: '2라인 입고',
    });
    await new Promise((r) => setTimeout(r, 300));
    expect(((await open.getInspection('recent-screw', run2.id)).counts.OK ?? 0) > 0).toBe(true);
  });

  it('자동 합격 근거가 없어도 100%로 설정하면 모든 불합격 사진을 재검으로 보낸다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const id = 'recent-screw';
    const before = await api.getFieldSettings!(id);
    await api.setFieldSettings!(id, { ...before, expected: before, fieldAuditPercent: 100 });
    const run = await api.startInspection(id, { kind: 'folder', folder: '2라인 입고' });
    await new Promise((r) => setTimeout(r, 400));
    const { items } = await api.listInspectionRows(id, run.id);
    expect(items.some((r) => r.verdict === 'NG')).toBe(false);
    const samples = items.filter((r) => r.rejectSample);
    expect(samples.length).toBeGreaterThan(0);
    for (const row of samples) {
      expect(row).toMatchObject({ verdict: 'REVIEW', reason: 'reject_sample', sampleOf: 'NG' });
      expect(row.fieldAssignment).toBeUndefined();
    }
  });

  it('현장 근거 보류 중: 불합격은 불합격으로 두고 표본만 재검이며, 재검마다 구체적인 이유가 있다', async () => {
    const api = createFakeApi({ speedUp: 100, record: ['field-evidence'] });
    const run = await api.startInspection('recent-screw', { kind: 'folder', folder: '2라인 입고' });
    await new Promise((r) => setTimeout(r, 400));
    const rows = (await api.listInspectionRows('recent-screw', run.id)).items;
    const rejected = rows.filter((r) => r.fieldAssignment?.stream === 'rejected');
    expect(rejected.length).toBeGreaterThan(0);
    for (const r of rejected)
      expect([r.verdict, r.reason ?? null]).toEqual(
        r.fieldAssignment?.sampled ? ['REVIEW', 'reject_sample'] : ['NG', r.reason ?? null],
      );
    expect(rows.filter((r) => r.verdict === 'OK')).toHaveLength(0);
    for (const r of rows.filter((x) => x.verdict === 'REVIEW' && !x.processingError))
      expect(r.reason).not.toBe('field_confirmation');
  });

  it('이상 영역 예시: 결과와 근거의 숫자가 같고, 양품만 장면은 불량 검증 없음이다', async () => {
    const api = createFakeApi();
    const r = await api.getResults('sample-anomaly');
    const p = await api.getProject('sample-anomaly');
    expect(r.anomaly?.independent.defects).toBe(8);
    expect(r.anomaly?.passEvidence?.defects).toBe(8);
    expect(p.passEvidence?.modelId).toBe(r.anomaly?.modelId);
    const only = createFakeApi({ record: ['anomaly-good-only'] });
    expect((await only.getProject('sample-anomaly')).passEvidence?.onlyGood).toBe(true);
  });

  it('새 프로젝트는 비어 있고, 가져오면 샘플이 채워지며 진행 상황을 알린다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const p = await api.createProject({ task: 'kinds', name: '시험' });
    const empty = await api.getDataset(p.id);
    expect(empty).toMatchObject({ kind: 'classification', labels: [] });
    const seen: number[] = [];
    const r = await api.importPhotos(p.id, { onProgress: (x) => seen.push(x.done) });
    expect(r.added).toBe(49);
    expect(seen.at(-1)).toBe(49);
    const filled = await api.getDataset(p.id);
    expect(filled.kind === 'classification' && filled.labels.map((l) => l.name)).toEqual([
      '나사',
      '너트',
      '와셔',
    ]);
    expect(filled.kind === 'classification' && filled.labels.map((l) => l.photoIds.length)).toEqual(
      [22, 20, 5],
    );
  });

  it('import-error 상태에서는 가져오기가 ApiError로 실패한다', async () => {
    const api = createFakeApi({ importError: true, speedUp: 100 });
    const p = await api.createProject({ task: 'goodbad', name: '시험' });
    const err = await api.importPhotos(p.id, {}).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).code).toBe('import-failed');
    expect((err as ApiError).details.length).toBeGreaterThan(0);
  });

  it('같은 이름의 이름표는 거절한다', async () => {
    const api = createFakeApi();
    const p = await api.createSampleProject();
    await expect(api.addLabel(p.id, '양품')).rejects.toMatchObject({ code: 'duplicate-label' });
  });

  it('만들기: 시작하면 진행되다가 끝나고, 프로젝트가 완성 상태가 된다', async () => {
    const api = createFakeApi({ speedUp: 200 });
    const p = await api.createSampleProject();
    const job = await api.startTraining(p.id, { speed: '보통', imageSize: '', device: '' });
    expect(job.status).toBe('running');
    const final = await new Promise<string>((resolve) => {
      const stop = api.watchTrainingJob(job.id, (j) => {
        if (j.status !== 'running') {
          stop();
          resolve(j.status);
        }
      });
    });
    expect(final).toBe('done');
    expect((await api.getProject(p.id)).status).toBe('trained');
  });

  it('만들기를 멈추면 접수(중지하는 중) 뒤 확인되어야 취소 상태가 된다', async () => {
    const api = createFakeApi({ speedUp: 10 });
    const p = await api.createSampleProject();
    const job = await api.startTraining(p.id, { speed: '보통', imageSize: '', device: '' });
    const row = (await api.listProjects()).find((item) => item.id === p.id)!;
    expect(row).toMatchObject({ statusText: '모델 학습 중', resumeAt: 'train' });
    expect(nextStep(row, new Map([[p.id, { action: 'train_model', latestRunId: null }]]))).toEqual({
      text: '다음: 학습 진행 확인',
      path: `/p/${p.id}/train`,
    });
    const accepted = await api.cancelTrainingJob(job.id);
    expect(accepted.status).toBe('stopping');
    // 확인 전에는 프로젝트도 멈췄다고 하지 않는다
    expect((await api.getProject(p.id)).status).toBe('training');
    const seen: string[] = [];
    const final = await new Promise<string>((resolve) => {
      const stop = api.watchTrainingJob(job.id, (j) => {
        seen.push(j.status);
        if (j.status !== 'running' && j.status !== 'stopping') {
          stop();
          resolve(j.status);
        }
      });
    });
    expect(final).toBe('cancelled');
    // 접수 뒤에는 running으로 돌아가지 않는다
    expect(seen.slice(seen.indexOf('stopping')).every((s) => s !== 'running')).toBe(true);
    expect((await api.getProject(p.id)).status).toBe('cancelled');
  });

  it('틀린 사진을 처리하면 안내 문장이 남는다', async () => {
    const api = createFakeApi();
    const p = await api.createSampleProject();
    const before = await api.getResults(p.id);
    expect(before.wrong.every((w) => !w.resolution)).toBe(true);
    expect(before.wrong).toHaveLength(2);
    expect(before.wrong.filter((w) => w.truth.tone === 'bad')).toHaveLength(1);
    const after = await api.resolveWrongPhoto(p.id, 'wrong-0', 'relabel');
    expect(after.wrong[0]?.resolution).toBe('양품으로 변경 · 다음 학습에 반영');
  });

  it('양품 이름표는 실제 서버처럼 본 번호가 없거나 그 뒤에 이름표가 바뀌었으면 거절한다', async () => {
    const api = createFakeApi();
    const id = 'recent-parts';
    const read = async () => {
      const ds = await api.getDataset(id);
      if (ds.kind !== 'classification') throw new Error(ds.kind);
      return ds;
    };
    const shown = await read();
    const [a, b] = shown.labels;
    if (!a || !b) throw new Error('labels');
    await expect(api.setNormalLabel(id, a.name, null)).rejects.toMatchObject({
      code: 'revision_required',
    });
    // 두 이름을 맞바꾸면 이름은 같지만 본 이름표가 아니다.
    await api.renameLabel(id, a.id, '임시');
    await api.renameLabel(id, b.id, a.name);
    await api.renameLabel(id, a.id, b.name);
    await expect(api.setNormalLabel(id, a.name, shown.settingsRevision)).rejects.toMatchObject({
      code: 'policy_changed',
    });
    expect((await api.getProject(id)).normalLabel).toBeNull();
    const saved = await api.setNormalLabel(id, a.name, (await read()).settingsRevision);
    expect(saved.normalLabel).toBe(a.name);
    // 저장한 답의 번호는 다시 읽은 번호와 같다. 이름표를 더하면 그 번호로는 저장할 수 없다.
    const after = (await read()).settingsRevision;
    expect(after).toBe(saved.settingsRevision);
    await api.addLabel(id, '새 이름표');
    await expect(api.setNormalLabel(id, null, after)).rejects.toMatchObject({
      code: 'policy_changed',
    });
  });

  it('삭제 전에 확인한 미전송 정정 건수가 삭제 결과에도 남는다', async () => {
    const api = createFakeApi({ record: ['undelivered-corrections'] });
    const seen = await api.site?.removalSummary?.('recent-parts');
    expect(seen?.undeliveredCorrections).toBe(2);
    expect((await api.deleteProject('recent-parts')).undeliveredCorrections).toBe(2);
  });

  it('프로젝트 이름 바꾸기·양품 이름표·삭제', async () => {
    const api = createFakeApi();
    const p = await api.createSampleProject();
    expect((await api.renameProject(p.id, ' 새 이름 ')).name).toBe('새 이름');
    const seen = p.settingsRevision ?? null;
    expect((await api.setNormalLabel(p.id, '양품', seen)).normalLabel).toBe('양품');
    await expect(api.setNormalLabel(p.id, '없는 이름표', seen)).rejects.toMatchObject({
      code: 'not-found',
    });
    const r = await api.deleteProject(p.id);
    expect(r).toMatchObject({ name: '새 이름' });
    expect(r.photos).toBeGreaterThan(0);
    await expect(api.getProject(p.id)).rejects.toMatchObject({ code: 'not-found' });
    const before = (await api.listProjects()).length;
    await api.deleteProject('recent-parts');
    expect((await api.listProjects()).length).toBe(before - 1);
  });
});
