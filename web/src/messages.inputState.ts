/** 입력의 상태를 부르는 말. 운영 현황, 검사 목록, 한 검사의 화면이 모두 이 말을 쓴다. */
export const inputState = {
  receiving: '받는 중',
  /** 받고 있으나 예상 간격 안에 새 사진이 없음 */
  silent: '사진 없음',
  stopped: '멈춤',
  stopping: '멈추는 중',
} as const;
