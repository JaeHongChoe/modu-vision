import { describe, expect, it } from 'vitest';
import { createFakeApi } from './index';

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

describe('가짜 어댑터: 실시간 검사와 라인', () => {
  it('감시는 끝나지 않고 일시 정지하면 늘지 않으며 중지하면 끝난다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    // 예시 프로젝트는 운영 모델이 있다 (새 프로젝트는 지정하기 전에는 감시를 시작할 수 없다).
    const p = { id: 'recent-screw' };
    const site = api.site!;
    const run = await site.startWatch(p.id, {
      folder: '2라인 입고',
      publication: 'rename',
      quietSeconds: 1,
      maxAttempts: 3,
      temporaryPattern: '*.tmp*',
      copyTo: '검사 보관',
    });
    expect(run.watch).toMatchObject({ publication: 'rename', copyTo: '검사 보관' });
    await sleep(60);
    const first = await api.getInspection(p.id, run.id);
    expect(first.state).toBe('running');
    expect(first.processed).toBeGreaterThan(0);
    const paused = await site.controlWatch(p.id, run.id, 'pause');
    expect(paused.state).toBe('paused');
    const held = (await api.getInspection(p.id, run.id)).processed;
    await sleep(60);
    expect((await api.getInspection(p.id, run.id)).processed).toBe(held);
    expect((await site.controlWatch(p.id, run.id, 'resume')).state).toBe('running');
    await api.cancelInspection(p.id, run.id);
    await sleep(60);
    expect((await api.getInspection(p.id, run.id)).state).toBe('aborted');
  });

  it('등록하지 않은 폴더는 거절하고 폴더 검사에는 일시 정지를 쓸 수 없다', async () => {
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
    const site = api.site!;
    // 운영 모델을 지정하지 않으면 감시를 시작할 수 없고, 일회 폴더 검사는 비운영 검사가 된다.
    await expect(site.startWatch(p.id, { folder: '2라인 입고' })).rejects.toMatchObject({
      code: 'model_not_designated',
    });
    const { items } = await api.listModels(p.id);
    await api.setActiveModel(p.id, items[0]?.id as string, { reason: '시험' });
    await expect(site.startWatch(p.id, { folder: '없는 폴더' })).rejects.toMatchObject({
      code: 'not_found',
    });
    const run = await api.startInspection(p.id, { kind: 'folder', folder: '2라인 입고' });
    expect(run.trial).toBeUndefined();
    await expect(site.controlWatch(p.id, run.id, 'pause')).rejects.toMatchObject({
      code: 'not_watching',
    });
  });

  it('같은 사진을 평가와 학습에 함께 쓰지 않고 프로젝트마다 별도로 확인한다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const project = 'recent-screw';
    const choices = (id: string) => api.site!.listDecisions(id, { limit: 2, reviewedOnly: true });
    const page = await choices(project);
    const first = page.items[0]!.decisionId;
    const second = page.items[1]!.decisionId;
    await api.field!.send(project, first, false, 1);
    expect((await choices(project)).items[0]!.reservedTraining).toBe(true);
    expect((await choices('another')).items[0]!.reservedTraining).toBe(false);
    await expect(
      api.field!.freeze(project, [second, first], { [first]: 1, [second]: 1 }),
    ).rejects.toMatchObject({ code: 'invalid_holdout', details: [first] });
    expect((await choices(project)).items[1]!.reservedHoldout).toBe(false);
    await api.field!.freeze(project, [second], { [second]: 1 });
    expect((await choices(project)).items[1]!.reservedHoldout).toBe(true);
    await expect(api.field!.send(project, second, true, 1)).rejects.toMatchObject({
      code: 'reserved_holdout',
    });
  });

  it('이름표 후보는 사람이 판정한 사진만 최근 순서로 이어 읽는다', async () => {
    const site = createFakeApi({ speedUp: 100 }).site!;
    const first = await site.listDecisions('p', { limit: 3, reviewedOnly: true });
    const next = await site.listDecisions('p', {
      after: first.nextCursor!,
      limit: 3,
      reviewedOnly: true,
    });
    const rows = [...first.items, ...next.items];
    expect(rows).toHaveLength(6);
    expect(
      rows.every(
        (r, i) =>
          r.source !== 'api' &&
          !!r.overrideHistory.at(-1)?.decision &&
          (!i || rows[i - 1]!.time > r.time),
      ),
    ).toBe(true);
  });

  it('결정 기록은 시간 범위로 거르고 쪽 표지로 이어 읽는다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const site = api.site!;
    const all = await site.listDecisions('p', { limit: 100 });
    expect(all.items).toHaveLength(100);
    expect(all.nextCursor).toBe(all.items[99]?.decisionId);
    const second = await site.listDecisions('p', { limit: 100, after: all.nextCursor as string });
    expect(second.items[0]?.decisionId).toBe('d00100');
    const hour = await site.listDecisions('p', {
      start: '2026-12-01T00:00:00.000Z',
      end: '2026-12-01T01:00:00.000Z',
    });
    expect(hour.items).toHaveLength(12);
    expect(hour.nextCursor).toBeNull();
    await expect(site.listDecisions('p', { after: 'nope' })).rejects.toMatchObject({
      code: 'invalid_cursor',
    });
  });

  it('이전 설정을 확인한 사람은 변경된 키를 덮어쓰거나 회수할 수 없다', async () => {
    const site = createFakeApi({ speedUp: 100 }).site!;
    const old = { name: '전면 장비', monitor: false };
    const { id } = await site.createInferenceKey('p', old);
    const revision = (await site.listInferenceKeys('p'))[0]!.revision;
    await site.configureInferenceKey('p', id, { ...old, monitor: true }, revision);
    await expect(site.configureInferenceKey('p', id, old, revision)).rejects.toMatchObject({
      code: 'line_key_changed',
    });
    await expect(site.revokeInferenceKey('p', id, revision)).rejects.toMatchObject({
      code: 'line_key_changed',
    });
    expect((await site.listInferenceKeys('p'))[0]).toMatchObject({ revoked: false, monitor: true });
  });

  it('API 키는 발급한 번호로만 회수하고, 통보 주소는 HTTPS만 받는다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const site = api.site!;
    const k = await site.createInferenceKey('p', { name: '입고 라인', monitor: false });
    expect(k.key.length).toBeGreaterThan(20);
    await site.revokeInferenceKey('p', k.id);
    // 서버는 이미 회수한 키를 다시 회수해도 성공이고, 없는 번호만 not_found다.
    await site.revokeInferenceKey('p', k.id);
    expect((await site.listInferenceKeys('p')).find((x) => x.id === k.id)?.revoked).toBe(true);
    await expect(site.revokeInferenceKey('p', 'nope')).rejects.toMatchObject({ code: 'not_found' });
    await expect(site.setWebhook('p', 'http://x.example')).rejects.toMatchObject({
      code: 'invalid_url',
    });
    expect(await site.setWebhook('p', 'https://x.example/q')).toMatchObject({ enabled: true });
    expect(await site.getWebhook('p')).toMatchObject({
      enabled: true,
      url: 'https://x.example/q',
      pendingCount: 0,
      attempts: [],
    });
    const queued = await site.testWebhook('p');
    expect((await site.getWebhook('p')).attempts[0]).toMatchObject({
      deliveryId: queued.deliveryId,
      status: 204,
      error: null,
    });
    expect(await site.setWebhook('p', null)).toEqual({ enabled: false });
    await expect(site.testWebhook('p')).rejects.toMatchObject({ code: 'webhook_disabled' });
  });

  it('이번 버전의 결정 기록 장면에는 라인 기록이 없고 합격은 모두 사람이 확정했다', async () => {
    const api = createFakeApi({ speedUp: 100, record: ['closed-release'] });
    const { items } = await api.site!.listDecisions('recent-screw', {
      newestFirst: true,
      limit: 200,
    });
    expect(new Set(items.map((d) => d.source))).toEqual(new Set(['run', 'watch']));
    expect(items.some((d) => d.partId)).toBe(false);
    expect(new Set(items.map((d) => d.verdict))).toEqual(new Set(['합격', '불합격', '재검']));
    for (const d of items.filter((row) => row.verdict === '합격'))
      expect(d.overrideHistory.at(-1)).toMatchObject({
        decision: 'OK',
        reviewer: expect.any(String),
      });
  });
});
