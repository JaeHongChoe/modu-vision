import { afterEach, expect, it, vi } from 'vitest';
import { readJobState } from './jobCheck';
import { storageWarning } from '../api/storageWarning';
import type { ReviewedJob } from './jobApproval';

const job: ReviewedJob = {
  project: 'p',
  id: 'job_1',
  kind: 'training',
  createdAt: '2026-01-01T00:00:00Z',
};
const target = { projectId: job.project, id: job.id, kind: job.kind, createdAt: job.createdAt };
const signal = new AbortController().signal;

afterEach(() => vi.unstubAllGlobals());

it('승인한 작업의 최신 상태만 한 번 조회하며 중지 요청을 다시 보내지 않는다', async () => {
  const send = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', send);
  for (const state of ['queued', 'running', 'stopping', 'stopped', 'failed', 'done']) {
    send.mockResolvedValueOnce(Response.json({ ...target, state }));
    expect(await readJobState(job, signal)).toBe(state);
  }
  expect(send).toHaveBeenCalledTimes(6);
  for (const [path, options] of send.mock.calls) {
    expect(path).toBe('/api/v2/projects/p/jobs/job_1');
    expect(options).toMatchObject({
      method: 'GET',
      cache: 'no-store',
      redirect: 'error',
      mode: 'same-origin',
      signal,
    });
    expect(options?.body).toBeUndefined();
  }
});

it('별도의 작업 번호 조회도 프로젝트와 승인한 번호, 종류, 시각, 중지 확인을 대조한다', async () => {
  const send = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', send);
  const record = { ...target, state: 'stopped' };
  for (const bad of [
    null,
    {},
    { ...record, id: 'another' },
    { ...record, projectId: 'elsewhere' },
    { ...record, projectId: null },
    { ...record, kind: 'search' },
    { ...record, state: 'constructor' },
    { ...record, state: ['done'] },
    { ...record, createdAt: null },
    { ...record, createdAt: '2026-01-01T00:00:01Z' },
    { ...record, cancel: { exitConfirmed: false } },
    { ...record, cancel: { reservationReleased: false } },
    { ...record, state: 'running', cancel: { requested: true } },
  ]) {
    send.mockResolvedValueOnce(Response.json(bad));
    await expect(readJobState(job, signal)).rejects.toMatchObject({
      code: 'assistant_job_unknown',
    });
  }
  const prelabel = { ...job, kind: 'prelabel' } as const;
  const result = {
    ...record,
    kind: 'prelabel',
    projectId: undefined,
    cancellation: { requested: true, exitConfirmed: true, reservationReleased: true },
  };
  send.mockResolvedValueOnce(Response.json(result));
  expect(await readJobState(prelabel, signal)).toBe('stopped');
  send.mockResolvedValueOnce(Response.json({ ...result, cancellation: { exitConfirmed: false } }));
  await expect(readJobState(prelabel, signal)).rejects.toMatchObject({
    code: 'assistant_job_unknown',
  });
});

it('잘못된 경로는 조회하지 않으며 거절과 저장 공간 부족은 서로 구분한다', async () => {
  const send = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', send);
  for (const invalid of [
    { project: '..' },
    { id: 'another/cancel' },
    { project: 'other?x' },
    { id: '%2e' },
  ])
    await expect(readJobState({ ...job, ...invalid }, signal)).rejects.toMatchObject({
      code: 'assistant_job_unknown',
    });
  expect(send).not.toHaveBeenCalled();
  send.mockResolvedValueOnce(Response.json({ code: 'forbidden' }, { status: 403 }));
  await expect(readJobState(job, signal)).rejects.toMatchObject({ code: 'forbidden' });
  send.mockResolvedValueOnce(new Response(null, { status: 507 }));
  expect(await readJobState(job, signal).catch(storageWarning)).toContain('저장 공간');
  expect(send).toHaveBeenCalledTimes(2);
});
