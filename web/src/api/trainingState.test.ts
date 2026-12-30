import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { summaryFromServer, projectFromServer, trainingJobFromServer } from './http/mapping';
import type { ServerJob, ServerProject } from './http/serverTypes';
import type { TrainingRun } from './types';
import { createFakeApi } from './fake';
import { trainingState as S } from '../messages.trainingState';

/** 서비스 준비 감사 B3·S3: 새 학습의 실패·중지가 이전 모델에 가려지지 않는다. */
const KILLED = 'Owned worker exited before terminal publication (exit -9)';

const failedRun: TrainingRun = {
  id: 'job_2',
  kind: 'quick',
  state: 'failed',
  createdAt: '2026-12-09T05:00:00.000Z',
  finishedAt: '2026-12-09T05:00:40.000Z',
  durationSeconds: 40,
  createdBy: 'lee',
  modelId: null,
  failure: { code: 'worker_stopped', detail: KILLED },
};

const project = (over: Partial<ServerProject> = {}): ServerProject => ({
  id: 'p1',
  name: '나사',
  task: 'classification',
  createdAt: '2026-12-01T03:00:00Z',
  variant: 'goodbad',
  resume: 'results',
  photoCount: 20,
  labels: [],
  latestJob: { id: 'job_2', kind: 'training', state: 'failed' },
  latestModelId: 'job_1',
  coverUrl: null,
  ...over,
});

// 만든 날(monthDay)은 아직 브라우저의 날짜다: site-time-exceptions.json 묶음 2. 고치면 이 두 줄을 지운다.
beforeAll(() => void vi.stubEnv('TZ', 'Asia/Seoul'));
afterAll(() => void vi.unstubAllEnvs());

describe('마지막 학습의 실패와 중지', () => {
  it('이전 모델이 있어도 새 학습이 실패했으면 오늘 화면은 "모델 완성"이라 하지 않는다', () => {
    const summary = summaryFromServer(project({ lastTraining: failedRun }), 'goodbad', null);
    expect(summary.statusText).toBe(S.status.failed(' · 12월 1일 생성'));
    expect(summary.statusText).not.toContain('모델 완성');
    expect(summary.badge.text).toBe(S.status.failedBadge);
    expect(summary.lastTraining?.failure?.code).toBe('worker_stopped');
    // 모델이 있으니 상태는 trained로 남고, 화면이 실패를 따로 알린다
    const p = projectFromServer(project({ lastTraining: failedRun }), 'goodbad');
    expect(p.status).toBe('trained');
    expect(p.lastTraining?.state).toBe('failed');
  });

  it('중지한 학습은 모델이 있으면 "마지막 학습 중지"로 보이고, 끝난 학습은 그대로 "모델 완성"이다', () => {
    const stopped = { ...failedRun, state: 'stopped' as const, failure: null };
    expect(summaryFromServer(project({ lastTraining: stopped }), 'goodbad', null).statusText).toBe(
      S.status.stopped(' · 12월 1일 생성'),
    );
    const done = { ...failedRun, state: 'done' as const, failure: null };
    expect(
      summaryFromServer(project({ lastTraining: done, latestJob: null }), 'goodbad', null)
        .statusText,
    ).toContain('모델 완성');
  });

  it('실패한 작업은 서버가 줄인 까닭과 관리자용 원문을 함께 받는다', () => {
    const job: ServerJob = {
      id: 'job_2',
      projectId: 'p1',
      kind: 'training',
      state: 'failed',
      stage: 'failed',
      error: KILLED,
      failure: { code: 'worker_stopped', detail: KILLED },
    };
    expect(trainingJobFromServer(job).failureCause).toEqual({
      code: 'worker_stopped',
      detail: KILLED,
    });
    expect(S.causes.worker_stopped.reason).not.toMatch(/[A-Za-z]/);
  });

  it('모든 까닭에 한국어 이유와 담당자·관리자의 할 일이 있다', () => {
    for (const cause of Object.values(S.causes)) {
      expect(cause.reason).toMatch(/[가-힣]/);
      expect(cause.member).toMatch(/십시오\.$/);
      expect(cause.admin).toMatch(/십시오\.$/);
    }
  });
});

describe('가짜 어댑터: 학습 실패와 GPU 없음', () => {
  it('train-fail: 학습이 실패해도 이전 모델이 남고 학습 기록과 마지막 학습에 까닭이 남는다', async () => {
    const api = createFakeApi({ speedUp: 50, trainFail: true });
    const before = await api.getProject('recent-screw');
    expect(before.latestModelId).toBeTruthy();
    const started = await api.startTraining('recent-screw', {
      speed: '빠르게',
      imageSize: '',
      device: '',
    });
    let job = started;
    for (let i = 0; i < 100 && job.status === 'running'; i++) {
      await new Promise((r) => setTimeout(r, 20));
      job = await api.getTrainingJob(started.id);
    }
    expect(job.status).toBe('failed');
    expect(job.failureCause?.code).toBe('worker_stopped');
    // 가짜 서버가 작업 끝을 정리할 때까지 (150 ms마다 확인)
    await new Promise((r) => setTimeout(r, 400));
    const after = await api.getProject('recent-screw');
    expect(after.status).toBe('trained');
    expect(after.latestModelId).toBe(before.latestModelId);
    expect(after.lastTraining).toMatchObject({ state: 'failed', kind: 'quick' });
    const history = await api.getTrainingHistory?.('recent-screw');
    expect(history?.[0]).toMatchObject({ id: started.id, state: 'failed' });
    const row = (await api.listProjects()).find((p) => p.id === 'recent-screw');
    expect(row?.statusText).toBe(S.status.failed(''));
  });

  it('gpu-off: 학습 계획이 장치 문제를 알리고 시작을 거절하며, 첫 화면 요약도 알린다', async () => {
    const api = createFakeApi({ speedUp: 50, gpuOff: true });
    const plan = await api.getTrainingPlan('recent-screw', '빠르게');
    expect(plan.deviceProblem?.state).toBe('unavailable');
    await expect(
      api.startTraining('recent-screw', { speed: '빠르게', imageSize: '', device: '' }),
    ).rejects.toMatchObject({
      code: 'engine_unavailable',
    });
    expect((await api.site?.getHome?.())?.trainingDevice?.state).toBe('unavailable');
    expect((await api.site?.getGpus())?.training?.state).toBe('unavailable');
  });
});
