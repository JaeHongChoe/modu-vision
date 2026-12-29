import { num } from './domain/num';

/** 검사 결과 화면과 검사 목록의 문구 */

/** 운영 모델 및 검사 기준 변경 기록 */
export const watchPeriod = {
  /** 사진 번호가 이어지지 않는 구간. 앞에 그 구간을 시작한 시각이 있다. */
  fromThisTime: '이 시각부터 접수한 사진',
} as const;

/** 검사 삭제 확인 */
export const deleteRun = {
  /** `usual`은 언제나 하는 안내. 남은 재검이 있으면 그 장수를 먼저 말한다. */
  body: (openReviews: number, usual: string, second = 0) =>
    openReviews > 0
      ? `이 검사에는 남은 재검 ${num(openReviews)}장이 있습니다${second ? ` (두 번째 사람의 확인을 기다리는 ${num(second)}장 포함)` : ''}. 검사를 삭제하면 이 사진의 판정을 확정할 수 없습니다. ${usual}`
      : usual,
} as const;

/** 검사를 읽지 못했을 때 */
export const readError = {
  unsaved: (count: number, names: string) =>
    `저장되지 않은 판정이 ${num(count)}장 있습니다: ${names}${count > 3 ? ` 외 ${num(count - 3)}장` : ''}`,
  checkAgain: (name: string) => `${name} 다시 확인`,
  disconnected: '연결이 끊겨 판정을 저장할 수 없습니다. 연결되면 이어서 확인하십시오.',
  toList: '검사 목록',
  /** 오류 문장 뒤에 붙인다. 읽어 둔 화면은 그대로 있다. */
  kept: '화면에는 마지막으로 읽은 내용을 표시합니다.',
  /** 다시 읽은 뒤 같은 줄에 남긴다 */
  again: '최신 내용을 다시 불러왔습니다.',
} as const;

/** 검사 진행 카드 */
export const progressCard = {
  finished: '사진을 모두 처리했습니다.',
} as const;

/** 확인하는 역할의 검사 결과 목록 */
export const resultList = { file: '파일' } as const;
