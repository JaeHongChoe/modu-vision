/**
 * 학습·자동 학습·후보 시험·검사의 지난 시간, 남은 시간, 처리 속도.
 * 값은 모두 서버가 잰다 (backend/api/v2/progress_estimate.py). 화면은 계산하지 않고 이 문장으로만 옮긴다.
 * 근거가 없으면 숫자를 지어내지 않고 "계산 중"이라고 말한다. 어조는 합니다체, 용어는 messages.ts 첫머리의 용어집을 따른다.
 */
const ko = (n: number) => n.toLocaleString('ko-KR');

export const progress = {
  elapsed: '경과 시간',
  totalElapsed: '전체 경과 시간',
  remaining: '남은 시간',
  /** 남은 시간 문장. 분 단위로 올림한다. */
  aboutLeft: (minutes: number) =>
    minutes < 1
      ? '1분 미만 남음'
      : minutes < 60
        ? `약 ${ko(minutes)}분 남음`
        : minutes % 60 === 0
          ? `약 ${ko(minutes / 60)}시간 남음`
          : `약 ${ko(Math.floor(minutes / 60))}시간 ${ko(minutes % 60)}분 남음`,
  estimating: '남은 시간 계산 중',
  finishing: '마무리하는 중',
  stopping: '중지하는 중',
  basis: {
    pace: '지금까지의 진행 속도 기준',
    history: '같은 조건의 지난 학습 기준',
  },
  /** 자동 학습·후보 시험 전체 */
  candidateTrained: (candidate: number) => `후보 ${ko(candidate)}의 학습 단계 완료`,
  currentCandidate: '지금 후보',
  /** 자동 학습의 "모델 학습" 단계: 여러 후보를 차례로 학습하는 동안 단계 표시는 앞으로만 간다 */
  candidateOf: (k: number, n: number) => `후보 ${ko(k)} / ${ko(n)}`,
  candidatePreparing: '학습 준비 중',
  candidateWaiting: '장치 대기 중',
  firstDevice: '첫 후보에 장치를 배정했습니다.',
  selecting: '검증 결과를 확인하고 있습니다.',
  candidateValidating: '검증 사진으로 측정하는 중',
  /** 서버가 다시 시작되어도 자동 학습은 남은 후보를 이어서 학습한다 (backend/api/v2/search_jobs.py recover) */
  automaticContinues:
    '이 화면을 닫거나 서버가 다시 시작되어도 자동 학습은 서버에서 남은 후보를 이어서 학습합니다.',
  searchContinues:
    '이 화면을 닫거나 서버가 다시 시작되어도 후보 시험은 서버에서 이어서 진행됩니다.',
  restarted: (n: number) =>
    n > 1
      ? `서버 재시작으로 ${ko(n)}번 다시 학습했습니다.`
      : '서버 재시작으로 처음부터 다시 학습했습니다.',
  /** 검사 */
  perMinute: (n: number) => `분당 ${n >= 10 ? ko(Math.round(n)) : ko(Math.round(n * 10) / 10)}장`,
  waiting: (n: number) => `남은 사진 ${ko(n)}장`,
  queue: (n: number) => `대기 ${ko(n)}장`,
  idle: '새 사진을 기다리는 중',
  markerWait: (n: number) => `파일 ${ko(n)}개의 완료 표시를 기다리는 중`,
  markerUnknown: '완료 표시 대기 수 미확인',
  idleWithRate: (message: string, rate: string) => `${message} · 최근 처리 속도 ${rate}`,
  paceLabel: '처리 속도',
  measuring: '처리 속도와 남은 시간 계산 중',
} as const;
