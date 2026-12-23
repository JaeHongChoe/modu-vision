/**
 * 박스·영역 편집기에서 사진의 확인 상태(`reviewed`)를 정하는 규칙. 두 편집기가 저장할 값을 여기서만 정한다.
 *
 * - 확인 전 사진은 `사진 확인 완료`(C)와 `불량 없음`(Shift+N)으로만 확인됨이 된다.
 * - 확인한 사진을 고치면 확인됨으로 남는다. 다만 마지막 박스나 영역을 지우면 확인 전이 된다:
 *   박스도 영역도 없는 확인은 `불량 없음`을 누른 사람만 한다.
 * - 되돌리기·다시 실행은 그 단계의 박스·영역과 확인 상태를 함께 되살린다.
 */
export type ReviewedChange =
  /** 그리기·옮기기·크기·회전·종류·삭제·추가. marks는 바꾼 뒤 남은 박스(또는 칠한 획) 수 */
  | { kind: 'edit'; marks: number }
  /** `사진 확인 완료` 또는 `불량 없음` */
  | { kind: 'confirm' }
  /** 되돌리기·다시 실행: reviewed는 그 단계에 남긴 확인 상태 */
  | { kind: 'restore'; reviewed: boolean };

export function reviewedAfter(reviewed: boolean, change: ReviewedChange): boolean {
  switch (change.kind) {
    case 'confirm':
      return true;
    case 'restore':
      return change.reviewed;
    case 'edit':
      return reviewed && change.marks > 0;
  }
}

/**
 * 서버에 보낼 값. 모델이 만든 사전 박스 묶음이 있는 사진의 확인은 검수 기록의 confirm만 맡으므로
 * 박스 저장으로는 언제나 확인 전이다(서버도 409로 거절한다).
 */
export const reviewedToSend = (reviewed: boolean, hasProposals: boolean): boolean =>
  reviewed && !hasProposals;
