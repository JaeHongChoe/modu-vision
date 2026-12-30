/** 입력의 상태를 부르는 말. 운영 현황, 검사 목록, 한 검사의 화면이 모두 이 말을 쓴다. */
export const inputState = {
  receiving: '받는 중',
  /** 받고 있으나 예상 간격 안에 새 사진이 없음 */
  silent: '사진 없음',
  /** 새 사진이 오는지 서버의 답을 기다리는 동안 */
  checking: '수신 확인 중',
  /** 서버가 답하지 않아 새 사진이 오는지 모름 */
  unknown: '수신 미확인',
  stopped: '멈춤',
  stopping: '멈추는 중',
} as const;

/** 실시간 검사의 화면 제목. 새 사진이 들어오는 때에만 검사하는 중이라고 한다. */
export const liveTitle = (state: 'silent' | 'checking' | 'unknown') =>
  `실시간 검사: ${inputState[state]}`;
/** 새 사진이 들어오는지 모르는 동안의 할 일. 지켜보고 있다고 하지 않는다. */
export const liveLead = '불합격과 재검은 아래에서 바로 확인하십시오.';

export const receptionFailed =
  '실시간 검사에 새 사진이 오는지 확인하지 못했습니다. 자동으로 다시 확인합니다.';
