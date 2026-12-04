import { describe, expect, it } from 'vitest';
import { createFakeApi } from './index';

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

describe('가짜 어댑터: 실시간 검사와 라인', () => {
  it('감시는 끝나지 않고 일시 정지하면 늘지 않으며 중지하면 끝난다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const p = await api.createProject({ task: 'goodbad', name: 'x' });
    await api.importPhotos(p.id, {});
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
    await expect(site.startWatch(p.id, { folder: '없는 폴더' })).rejects.toMatchObject({
      code: 'not_found',
    });
    const run = await api.startInspection(p.id, { kind: 'folder', folder: '2라인 입고' });
    await expect(site.controlWatch(p.id, run.id, 'pause')).rejects.toMatchObject({
      code: 'not_watching',
    });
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

  it('API 키는 발급한 번호로만 회수하고, 통보 주소는 HTTPS만 받는다', async () => {
    const api = createFakeApi({ speedUp: 100 });
    const site = api.site!;
    const k = await site.createInferenceKey('p');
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
});
