/**
 * 장치를 기다리는 학습보다 앞선 학습. 서버가 모든 프로젝트를 세어 수만 준다 (backend/api/v2/waiting_trainings.py):
 * 볼 권한이 없는 프로젝트의 이름·모델·사람은 응답에 없다.
 */
export interface TrainingsAhead {
  /** 앞선 학습 수. 이전 서버이거나 서버가 세지 못했으면 null */
  count: number | null;
  /** 앞선 학습이 모두 끝나기까지 걸릴 시간(초). 서버가 같은 조건의 지난 학습을 잰 기록이 있을 때만 있다 */
  seconds: number | null;
}

// 작업 계약(types.ts)의 TrainingJob에 이 화면이 쓰는 값 하나를 더한다.
declare module './types' {
  interface TrainingJob {
    /** 차례를 기다릴 때만 */
    ahead?: TrainingsAhead;
  }
}

/** 서버의 작업 응답(학습 작업, 자동 학습에서 지금 후보의 진행)에서 앞선 학습을 읽는다. 어림하지 않는다. */
export function trainingsAhead(answer: object | null | undefined): TrainingsAhead {
  const { trainingsAhead: count, trainingsAheadSeconds: seconds } = (answer ?? {}) as Record<
    string,
    unknown
  >;
  return {
    count: typeof count === 'number' ? count : null,
    seconds: typeof seconds === 'number' && seconds > 0 ? seconds : null,
  };
}
