/**
 * 두 번째 확인과 이름표 변경 확인에서, 보지 않은 채 확정하거나 찾은 불량을 잃지 않게 하는 문구.
 * 어조와 용어는 messages.ts 머리의 용어집을 따른다. 사람·이름표·파일 이름은 인자로만 받는다.
 */
import { num } from './domain/num';
import { viewer } from './messages.viewer';

/** 줄여 본 사진을 표시 없이 제출할 때 */
export const reduced = {
  small: (scale: number) =>
    `사진을 ${viewer.zoomValue(scale)}로 줄여 보고 있습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 제출하려면 한 번 더 누르십시오.`,
  loading:
    '원본 해상도의 사진을 아직 불러오지 못했습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 제출하려면 한 번 더 누르십시오.',
  actual: '100%로 보기',
} as const;

export const compare = {
  missedByMe: '먼저 확인한 사람이 찾은 불량이 내 표시에 없습니다. 사진을 다시 보십시오.',
  missedByMeTitle: '내 표시에 없는 불량이 있습니다',
  maskFailed:
    '먼저 확인한 사람의 영역을 불러오지 못했습니다. 비교 그림이 보여야 동의하거나 반려할 수 있습니다.',
  fill: '영역 채우기',
  outlines: '윤곽 보기',
  outlinesKey: '윤곽을 숨기거나 다시 표시합니다 (O)',
} as const;

/** 내 표시에만 있는 불량을 이름표에 더할지 묻는다 */
export const extra = {
  question: (count: number, names: string) =>
    `먼저 확인한 이름표에 없는 불량을 ${num(count)}개 표시했습니다 (${names}). 어떻게 하시겠습니까?`,
  hint: '더하면 다른 사람이 한 번 더 확인합니다.',
  add: '이름표에 더하기',
  wrong: '내 표시가 틀렸습니다',
  cancel: '취소',
  recorded: {
    add: (count: number) => `두 번째 확인의 표시 ${num(count)}개를 이름표에 더함`,
    wrong: (count: number) => `두 번째 확인의 표시 ${num(count)}개는 틀렸다고 답함`,
  },
} as const;

/** 표시를 지우는 이름표 변경 확인 */
export const removal = {
  lead: '윤곽 안의 불량 표시를 지우는 요청입니다. 불량이 정말 없는지 확인하십시오. O를 누르면 윤곽을 숨기며, 결정할 때까지 표시는 고칠 수 없습니다.',
  noteHint: '불량 표시를 지우거나 원래 이름표를 유지할 때는 사유를 두 글자 이상 적으십시오.',
  noteRequired: '의견 (필수)',
  needNote: '불량 표시를 지우는 사유를 두 글자 이상 적으십시오.',
  hidden: '윤곽을 숨겼습니다. O를 눌러 다시 표시합니다.',
  position: (at: number, total: number) => `지울 표시 ${num(at)}/${num(total)}`,
  previous: '이전 표시',
  next: '다음 표시',
} as const;

/** 오늘로 돌아왔을 때 방금 기록한 일을 한 줄로 알린다 */
export const recorded = {
  line: (photo: string, text: string) => `${photo}: ${text}`,
  agreed: '먼저 확인한 이름표에 동의했습니다.',
  added: (count: number) =>
    `먼저 확인한 이름표에 동의하고 내 표시 ${num(count)}개를 더했습니다. 다른 사람이 한 번 더 확인합니다.`,
  disowned: (count: number) =>
    `먼저 확인한 이름표에 동의했습니다. 내 표시 ${num(count)}개는 틀린 것으로 기록했습니다.`,
  rejected: '이름표를 반려했습니다. 먼저 확인한 사람이 다시 확인합니다.',
  changed: '이름표 변경을 확정했습니다.',
  changedTo: (change: string) => `이름표 변경을 확정했습니다. ${change}`,
  removed: (count: number) =>
    `이름표 변경을 확정했습니다. 불량 표시 ${num(count)}개를 삭제했습니다.`,
  removedAll: '이름표 변경을 확정했습니다. 불량 표시를 모두 삭제했습니다.',
  kept: '원래 이름표를 유지했습니다.',
} as const;
