import { describe, it, expect } from 'vitest';
import type { TrainingJob } from '../../api';
import { trainingState } from '../../messages.trainingState';
import { dot, stepItems } from './trainingSteps';

const job: TrainingJob = {
  id: 'j',
  projectId: 'p',
  stage: 0,
  stageFraction: 0,
  status: 'running',
  round: 0,
  totalRounds: 5,
  trainCount: 0,
  validationCount: 0,
  deviceNote: '장치를 기다리고 있습니다.',
  elapsedSeconds: null,
  timeLeft: null,
};
const second = { candidate: 2, total: 2 };
describe('학습 작업의 확인된 상태와 장수', () => {
  it('학습을 일찍 마치면 계획한 회차가 아니라 실제 마친 회차까지 보인다', () => {
    const early = { ...job, round: 44, totalRounds: 50 };
    expect(stepItems({ ...early, stage: 3 }, false)[2]?.detail).toBe('44회차 완료');
    expect(stepItems({ ...early, stage: 4, status: 'done' }, false)[2]?.detail).toBe('44회차 완료');
  });
  it('중지 요청이 접수되면 장치 대기 안내를 감춘다', () => {
    expect(stepItems({ ...job, queued: true }, false, undefined, true)[0]?.detail).toBeUndefined();
    const queued = { ...job, stage: 1 };
    expect(stepItems(queued, false)[1]?.detail).toBe(job.deviceNote);
    expect(stepItems(queued, false, undefined, true)[1]?.detail).toBeUndefined();
    expect(trainingState.automaticProgress(1, 1, true)).toBe(
      '자동 학습 · 장치 대기 중 · 기본 설정으로 한 번 학습합니다.',
    );
  });
  it('현재 후보의 장치 대기를 이미 끝난 첫 장치 준비로 옮기지 않는다', () => {
    const steps = stepItems({ ...job, queued: true }, false, second);
    expect(steps[1]?.state).toBe('done');
    expect(steps[1]?.detail).not.toContain('기다리고');
    expect(steps[2]).toMatchObject({ state: 'now', detail: '후보 2 / 2 · 장치 대기 중' });
    expect(steps[0]?.detail).toBeUndefined();
  });
  it('시각을 모르면 남은 시간 앞에 가운뎃점이 붙지 않는다', () => {
    expect(dot('계산 중', false)).toBe('계산 중');
    expect(dot('계산 중', true)).toBe('· 계산 중');
    expect(dot('', true)).toBe('');
  });
  it('후보가 하나일 때 후보를 비교한다는 설명을 하지 않는다', () => {
    expect(trainingState.automaticProgress(1, 1)).toBe(
      '자동 학습 · 기본 설정으로 한 번 학습합니다.',
    );
    expect(trainingState.automaticProgress(1, 1, true)).toContain('장치 대기 중');
  });
  it('학습 자료가 준비되지 않았다면 양품 0장이라고 말하지 않는다', () => {
    expect(stepItems(job, true)[0]?.detail).toBeUndefined();
  });
  it('작업을 위해 확정한 사진 수만 보여 주며 후보 선택과 시험을 분리한다', () => {
    const stages = stepItems(
      { ...job, stage: 3, splitCounts: { train: 148, val: 36, test: 13 }, validationOnly: true },
      false,
      second,
    );
    expect(stages[0]?.detail).toBe('사진 197장 중 학습 148장, 검증 36장, 시험 13장');
    expect(stages[3]?.detail).toBe(
      '검증 사진 36장으로 확인합니다. 시험 사진은 후보 선택에 쓰지 않습니다.',
    );
  });
  it('마지막 후보가 끝나도 전체 학습 결과를 받기 전에는 검증 결과 확인 중이다', () => {
    const done = { ...job, stage: 4, status: 'done' as const };
    expect(stepItems(done, false, second)[3]).toMatchObject({
      state: 'now',
      detail: '검증 결과를 확인하고 있습니다.',
    });
    expect(stepItems(done, false)[3]).toMatchObject({
      state: 'done',
      detail: '검증을 마쳤습니다.',
    });
  });
  it('후보가 실패해도 단계 목록은 뒤로 가지 않는다', () => {
    const now = (j: TrainingJob, at: typeof second) =>
      stepItems(j, false, at).findIndex((step) => step.state === 'now');
    const checking = { ...job, stage: 3 };
    const failed = { ...job, stage: 1, status: 'failed' as const };
    // 마지막 후보: 검증 칸에 머문다. 끝난 학습 칸에 "완료"나 "준비 중"을 쓰지 않는다.
    expect([now(checking, second), now(failed, second)]).toEqual([3, 3]);
    const last = stepItems(failed, false, second);
    expect(last[3]?.detail).toBe('검증 결과를 확인하고 있습니다.');
    expect(last[2]).toMatchObject({ state: 'done' });
    expect(last[2]?.detail).toBeUndefined();
    // 앞 후보: 다음 후보가 시작할 때까지 모델 학습 칸에 머문다.
    const first = { candidate: 1, total: 2 };
    expect([now(checking, first), now(failed, first)]).toEqual([2, 2]);
    expect(stepItems(failed, false, first)[2]).toMatchObject({
      detail: '후보 1 / 2',
      progress: 0.5,
    });
  });
});
