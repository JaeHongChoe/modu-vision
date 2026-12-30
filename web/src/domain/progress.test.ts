import { describe, expect, it } from 'vitest';
import { progress } from '../messages.progress';
import { trainingState } from '../messages.trainingState';
import {
  automaticFraction,
  automaticStage,
  candidateTime,
  paceLine,
  paceText,
  remainingText,
  roundFraction,
  searchTime,
  trainingTime,
} from './progress';

describe('학습 회차와 최종 검증을 구분한 시간 표시', () => {
  const progressRow = {
    state: 'running',
    stage: 'training',
    epoch: 4,
    epochs: 5,
    step: 1,
    steps: 7,
    device: null,
    elapsedSeconds: 41,
    timeEstimate: { basis: 'pace' as const, remainingSeconds: 6 },
  };

  it('마지막 회차에도 처리한 묶음까지만 진행하고 두 줄에 같은 시간을 반복하지 않는다', () => {
    expect(roundFraction(progressRow)).toBeCloseTo(29 / 35);
    expect(roundFraction({ ...progressRow, epoch: 0 })).toBeCloseTo(1 / 35);
    expect(roundFraction({ ...progressRow, epoch: 5, step: 0 })).toBe(1);
    expect(candidateTime(progressRow, progressRow.timeEstimate)).toBe('이번 회차 1 / 7묶음 처리');
    expect(candidateTime(progressRow)).toBe(
      '이번 회차 1 / 7묶음 처리 · 1분 미만 남음 (지금까지의 진행 속도 기준) · 최종 검증·저장 시간 제외',
    );
    expect(candidateTime({ ...progressRow, step: 0, timeEstimate: null })).toBe('');
  });

  it('진행 기록이 늦거나 예측을 넘기면 무엇을 기다리는지 설명한다', () => {
    const calculating = { basis: 'estimating' as const, remainingSeconds: null };
    expect(trainingTime(calculating, 10)).toBe('남은 시간 계산 중');
    expect(trainingTime(calculating, 79, 'preparing')).toBe(
      '남은 시간 미정 · 첫 학습 기록을 기다립니다.',
    );
    expect(trainingTime(calculating, 79)).toBe(
      '남은 시간 미정 · 회차별 진행 기록이 더 필요합니다.',
    );
    expect(trainingTime({ basis: 'pace', seconds: 0 }, 90)).toBe(
      '예상 시간 경과 · 다음 진행 기록을 기다립니다.',
    );
    expect(trainingTime({ basis: 'history', seconds: 180 }, 100)).toBe(
      '남은 시간 미정 · 회차별 진행 기록이 더 필요합니다.',
    );
    expect(trainingTime({ basis: 'finishing' }, 150)).toBe('모델 검증·저장 중 · 남은 시간 미정');
    expect(trainingTime({ basis: 'done' }, 200)).toBe('');
  });

  it('아직 시작하지 않은 후보와 마지막 검증에 현재 후보의 남은 시간을 적용하지 않는다', () => {
    const now = { options: {}, jobId: 'first', state: 'training' as const, progress: progressRow };
    const queued = { options: {}, jobId: null, state: 'queued' as const };
    const job = {
      elapsedSeconds: 70,
      timeEstimate: { basis: 'estimating' as const },
      candidates: [now, queued],
    };
    expect(searchTime(job)).toBe(
      '전체 남은 시간 미정 · 다음 후보의 소요 시간을 아직 알 수 없습니다.',
    );
    expect(
      searchTime({ ...job, candidates: [{ ...now, progress: { ...progressRow, state: 'done' } }] }),
    ).toBe('후보 검증 결과 확인 중 · 남은 시간 미정');
  });
});

describe('남은 시간 문장', () => {
  it('근거가 없으면 숫자를 만들지 않고 계산 중이라고 말한다', () => {
    expect(remainingText(null)).toBe('남은 시간 계산 중');
    expect(remainingText({ seconds: null, basis: 'estimating' })).toBe('남은 시간 계산 중');
    expect(remainingText({ seconds: 300, basis: 'estimating' })).toBe('남은 시간 계산 중');
  });
  it('분 단위로 올리고, 한 시간이 넘으면 시간과 분으로 말한다', () => {
    expect(remainingText({ seconds: 20, basis: 'pace' })).toBe('1분 미만 남음');
    expect(remainingText({ seconds: 61, basis: 'pace' })).toBe('약 2분 남음');
    expect(remainingText({ remainingSeconds: 3600, basis: 'pace' })).toBe('약 1시간 남음');
    expect(remainingText({ seconds: 5430, basis: 'history' })).toBe('약 1시간 31분 남음');
  });
  it('근거를 함께 말할 수 있다', () => {
    expect(remainingText({ seconds: 600, basis: 'history' }, true)).toBe(
      '약 10분 남음 (같은 조건의 지난 학습 기준)',
    );
    expect(remainingText({ seconds: 600, basis: 'pace' }, true)).toBe(
      '약 10분 남음 (지금까지의 진행 속도 기준)',
    );
  });
  it('마무리·중지·끝은 숫자 없이 말한다', () => {
    expect(remainingText({ seconds: null, basis: 'finishing' })).toBe('마무리하는 중');
    expect(remainingText({ seconds: null, basis: 'stopping' })).toBe('중지하는 중');
    expect(remainingText({ seconds: null, basis: 'done' })).toBe('');
  });
});

describe('검사 처리 속도', () => {
  it('잰 속도와 남은 시간을 한 줄로 말한다', () => {
    expect(
      paceText({ photosPerMinute: 240, remainingSeconds: 90, waiting: 360, basis: 'measured' }),
    ).toBe('분당 240장 · 약 2분 남음');
    expect(paceText({ photosPerMinute: 2.5, remainingSeconds: 30, basis: 'measured' })).toBe(
      '분당 2.5장 · 1분 미만 남음',
    );
  });
  it('아직 재지 않은 처리 속도에 남은 시간을 붙이지 않는다', () => {
    expect(paceLine({ basis: 'estimating', waiting: 10 })).toBe('처리 속도와 남은 시간 계산 중');
    expect(paceLine({ basis: 'idle', waiting: 0 })).toBe('새 사진을 기다리는 중');
    expect(paceLine({ basis: 'idle', waiting: 0 }, 0)).toBe('새 사진을 기다리는 중');
    expect(paceLine({ basis: 'idle', waiting: 0 }, null)).toBe('완료 표시 대기 수 미확인');
    expect(paceLine({ basis: 'idle', waiting: 0, photosPerMinute: 20 }, 2)).toBe(
      '파일 2개의 완료 표시를 기다리는 중 · 최근 처리 속도 분당 20장',
    );
    expect(
      paceLine({ basis: 'idle', waiting: 0, photosPerMinute: 25.7, remainingSeconds: 0 }),
    ).toBe('새 사진을 기다리는 중 · 최근 처리 속도 분당 26장');
    expect(paceLine({ basis: 'measured', photosPerMinute: 20, remainingSeconds: 70 })).toBe(
      '처리 속도: 분당 20장 · 약 2분 남음',
    );
  });
  it('세 장을 처리하기 전에는 계산 중, 감시에 사진이 없으면 기다리는 중이다', () => {
    expect(paceText({ photosPerMinute: null, basis: 'estimating', waiting: 10 })).toBe(
      '남은 시간 계산 중',
    );
    expect(paceText({ basis: 'idle', waiting: 0 })).toBe('새 사진을 기다리는 중');
    expect(paceText(null)).toBe('');
  });
});

describe('자동 학습의 단계 표시', () => {
  /** 후보 두 개가 차례로 사진 정리(0) → 장치(1) → 학습(2) → 검증(3) → 끝(4)을 지난다 */
  const walk = (total: number) =>
    Array.from({ length: total }, (_, i) => i + 1).flatMap((candidate) =>
      [0, 1, 2, 3, 4].map((stage) => automaticStage(stage, { candidate, total })),
    );

  it('후보 순번은 학습 시작이나 검증 완료를 뜻하지 않습니다', () => {
    expect(trainingState.automaticProgress(0, 2)).toContain('후보 준비 중');
    expect(trainingState.automaticProgress(1, 2)).toBe(
      '자동 학습 · 후보 1 / 2 · 검증을 마친 후보 중에서 모델을 고릅니다.',
    );
    expect(trainingState.automaticProgress(2, 2)).toContain('후보 2 / 2');
    expect(trainingState.automaticProgress(2, 2, true)).toContain('후보 2 / 2 · 장치 대기 중');
    expect(progress.candidateTrained(2)).toBe('후보 2의 학습 단계 완료');
  });

  it('두 번째 후보로 넘어가도 되돌아가지 않는다', () => {
    for (const total of [1, 2, 3, 5]) {
      const seen = walk(total);
      for (let i = 1; i < seen.length; i++) expect(seen[i]).toBeGreaterThanOrEqual(seen[i - 1]!);
    }
    expect(walk(2)).toEqual([0, 1, 2, 2, 2, 2, 2, 2, 3, 4]);
  });

  it('후보가 하나면 작업의 단계 그대로', () => {
    expect(walk(1)).toEqual([0, 1, 2, 3, 4]);
  });

  it('모델 학습 막대는 끝난 후보와 지금 후보를 합친다', () => {
    expect(automaticFraction(2, 0.5, { candidate: 1, total: 2 })).toBe(0.25);
    expect(automaticFraction(0, 0, { candidate: 2, total: 2 })).toBe(0.5);
    expect(automaticFraction(3, 0, { candidate: 2, total: 2 })).toBe(1);
  });
});
