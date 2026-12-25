/**
 * 두 번째 확인과 이름표 확인 요청에서, 보지 않은 채 확정하거나 찾은 불량을 잃지 않게 하는 문구.
 * 담당자에게 물은 내용과 답, 가져온 이름표의 구분도 여기 둔다.
 * 어조와 용어는 messages.ts 머리의 용어집을 따른다. 사람·이름표·파일 이름은 인자로만 받는다.
 */
import { num } from './domain/num';

/** 줄여 본 배율(%). 100%에 이르지 않은 사진을 100%라고 하지 않게 내린다 */
export const wholePercent = (scale: number) => Math.floor(scale * 100 + 1e-6);
const down = (scale: number) => `${wholePercent(scale)}%`;

/** 줄여 본 사진을 표시 없이 제출할 때 */
export const reduced = {
  small: (scale: number) =>
    `사진을 ${down(scale)}로 줄여 보고 있습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 제출하려면 한 번 더 누르십시오.`,
  loading:
    '원본 해상도의 사진을 아직 불러오지 못했습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 제출하려면 한 번 더 누르십시오.',
  actual: '100%로 보기',
} as const;

/** 이름표 확인 요청이 열린 사진. 서버가 저장을 거절할 때의 문장과 같다 */
export const openRequest = {
  region: '이 사진의 이름표 확인 요청',
  decideFirst: '이 사진의 이름표 확인 요청이 열려 있습니다. 요청을 먼저 결정하십시오.',
} as const;

/** 확인을 기다리는 사진이 있는 이름표를 양품 이름표로 지정하려 할 때 */
export const goodLabel = {
  requests: (label: string, count: number) =>
    `‘${label}’ 이름표에 이름표 확인 요청이 열린 사진이 ${num(count)}장 있어 지정하지 않았습니다. 요청을 먼저 결정하십시오.`,
  missesLater: (count: number) =>
    `모델이 찾지 못한 불량으로 남은 사진도 ${num(count)}장 있습니다. 요청을 모두 결정하면 이 사진 수를 확인하고 지정할 수 있습니다.`,
  misses: (label: string, count: number) =>
    `‘${label}’ 이름표에 모델이 찾지 못한 불량으로 남은 사진이 ${num(count)}장 있습니다. 양품 이름표로 지정해도 이 기록은 남고, 사진마다 확정할 때까지 불량으로 셉니다. 그대로 지정하려면 아래 단추를 누르십시오.`,
  confirm: (count: number) => `${num(count)}장을 불량으로 두고 지정`,
} as const;

/** 다 그리지 않은 표시 */
export const unfinished = {
  box: '박스가 너무 작아 만들지 않았습니다. 사진을 확대한 뒤 다시 그리십시오.',
  area: (corners: number) =>
    `그리던 영역이 닫히지 않아 제출하지 않았습니다 (점 ${num(corners)}개). ${corners < 3 ? '점을 세 개 이상 찍은 뒤 ' : ''}Enter를 눌러 닫거나 Esc를 눌러 버린 다음 제출하십시오.`,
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

/** 표시를 지우는 이름표 확인 요청 */
export const removal = {
  lead: '윤곽 안의 불량 표시를 지우는 요청입니다. 불량이 정말 없는지 확인하십시오. O를 누르면 윤곽을 숨기며, 결정할 때까지 표시는 고칠 수 없습니다.',
  noteHint: '불량 표시를 지우거나 원래 이름표를 유지할 때는 사유를 두 글자 이상 적으십시오.',
  goodHint: '불량을 양품으로 바꾸거나 원래 이름표를 유지할 때는 사유를 두 글자 이상 적으십시오.',
  /** 불량을 양품으로 바꾸는 사진을 줄여 보고 확정하려 할 때 */
  good: {
    small: (scale: number) =>
      `사진을 ${down(scale)}로 줄여 보고 있습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 확정하려면 한 번 더 누르십시오.`,
    loading:
      '원본 해상도의 사진을 아직 불러오지 못했습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 확정하려면 한 번 더 누르십시오.',
  },
  needGoodNote: '불량을 양품으로 바꾸는 사유를 두 글자 이상 적으십시오.',
  noteRequired: '의견 (필수)',
  needNote: '불량 표시를 지우는 사유를 두 글자 이상 적으십시오.',
  hidden: '윤곽을 숨겼습니다. O를 눌러 다시 표시합니다.',
  position: (at: number, total: number) => `지울 표시 ${num(at)}/${num(total)}`,
  /** 보지 않은 표시가 남아 있는데 확정하려 할 때. 누르기는 아직 보지 않은 다음 표시를 연다 */
  unseen: (left: number, total: number) =>
    `지울 표시 ${num(total)}개 가운데 ${num(left)}개를 아직 보지 않아 확정하지 않았습니다. 보지 않은 표시를 열었습니다. 모두 본 뒤 다시 누르십시오.`,
  allSeen: '지울 표시를 모두 보았습니다. 확정하려면 다시 누르십시오.',
  /** 표시를 모두 보았으나 앞의 누르기에 이어 눌러 기록하지 않았을 때 */
  tooSoon:
    '지울 표시를 모두 보았습니다. 이어서 빠르게 누른 것은 확정으로 받지 않습니다. 확정하려면 잠시 뒤 한 번 더 누르십시오.',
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
  rejectedImport: '가져온 이름표를 반려했습니다. 사진을 보고 이름표를 다시 확정해야 합니다.',
  changed: '이름표 변경을 확정했습니다.',
  changedTo: (change: string) => `이름표 변경을 확정했습니다. ${change}`,
  removed: (count: number) =>
    `이름표 변경을 확정했습니다. 불량 표시 ${num(count)}개를 삭제했습니다.`,
  removedAll: '이름표 변경을 확정했습니다. 불량 표시를 모두 삭제했습니다.',
  kept: '원래 이름표를 유지했습니다.',
  answered: (who: string) => `답을 보냈습니다. ${who}님이 오늘과 사진에서 봅니다.`,
} as const;

/** 가져온 이름표는 가져온 사람이 확인한 사진으로 세지 않는다 */
export const imported = {
  count: (n: number) => `가져온 이름표 ${num(n)}`,
  label: '가져온 이름표',
  /** 가져온 이름표는 먼저 확인한 사람이 없다 */
  instead: (text: string) => text.replace('먼저 확인한 이름표', '가져온 이름표'),
  missedByMe: '가져온 이름표에 있는 불량이 내 표시에 없습니다. 사진을 다시 보십시오.',
  maskFailed:
    '가져온 이름표의 영역을 불러오지 못했습니다. 비교 그림이 보여야 동의하거나 반려할 수 있습니다.',
  checkFirstBody:
    '가져온 이름표는 불량, 내 확인은 양품입니다. 불량을 놓치지 않았는지 다시 확인하십시오.',
  /** 두 사람 확인에서 먼저 확인한 사람 대신 적는다 */
  by: (who: string) => (who ? `가져온 이름표 (가져온 사람 ${who})` : '가져온 이름표'),
} as const;

/** 프로젝트 설정의 두 사람 확인: 이름표도 다른 사람에게 간다 */
export const checksWaiting = {
  lead: '켜면 이름표도 확인한 사람과 다른 사람이 한 번 더 확인합니다.',
  loading: '다른 사람의 확인을 기다릴 이름표를 세고 있습니다.',
  failed: '다른 사람의 확인을 기다릴 이름표 수를 불러오지 못했습니다.',
  before: (n: number, brought: number) =>
    n === 0
      ? '지금 확인을 마친 이름표가 없어, 켜도 바로 기다리는 이름표는 없습니다.'
      : `켜면 이름표 ${num(n)}개가 바로 다른 사람의 확인을 기다립니다${brought ? ` (가져온 이름표 ${num(brought)}개 포함)` : ''}.`,
  on: (n: number, brought: number) =>
    n === 0
      ? '지금 다른 사람의 확인을 기다리는 이름표가 없습니다.'
      : `지금 이름표 ${num(n)}개가 다른 사람의 확인을 기다립니다${brought ? ` (가져온 이름표 ${num(brought)}개 포함)` : ''}. 끄면 목록에서 빠집니다.`,
} as const;

/** 담당자에게 물은 내용과 돌아온 답 */
export const question = {
  send: '전문가 확인 요청',
  region: '이 사진에 관한 질문과 답',
  open: '담당자의 답을 기다리는 사진입니다.',
  asked: (who: string, at: string) => `${who}님이 ${at}에 물었습니다.`,
  askedText: (text: string) => `질문: ${text}`,
  answered: (who: string, at: string) => `${who}님이 ${at}에 답했습니다.`,
  answer: (text: string) => `답: ${text}`,
  noText: '의견 없이 확인을 마쳤습니다.',
  read: '확인했습니다',
  past: (n: number) => `이 사진에 관한 답 ${num(n)}건`,
  /** 오늘 */
  today: '내가 물은 내용의 답',
  openPhoto: '사진 열기',
  photoGone: '삭제하거나 제외한 사진입니다.',
  photo: '사진',
  failed: '받은 답을 불러오지 못했습니다.',
  /** 답을 기다리는 사진을 확인하려 할 때 */
  confirmTitle: '답을 기다리는 사진을 확인하시겠습니까?',
  confirmOne: (who: string, text: string) =>
    `${who}님이 담당자에게 물은 내용에 아직 답이 없습니다. 질문: ${text}`,
  confirmMany: (n: number) => `이 가운데 사진 ${num(n)}장은 담당자의 답을 기다리고 있습니다.`,
  wait: '답을 기다리기',
  confirmAnyway: '답 없이 확인',
  stays: '담당자의 답을 기다립니다. 이름표를 확정하지 않았습니다.',
  /** 열린 질문이 있는지 읽지 못했을 때 */
  unread:
    '담당자에게 물은 내용이 있는지 확인하지 못해 이름표를 확정하지 않았습니다. 잠시 뒤 다시 시도하십시오.',
  savedOpen: (n: number) =>
    `사진 ${num(n)}의 표시를 저장했습니다. 담당자의 답을 기다리므로 확인 전으로 둡니다.`,
} as const;

/** 담당자가 답하는 화면 */
export const answering = {
  note: '답 (필수)',
  hint: (who: string) => `${who}님이 오늘과 이 사진에서 답을 봅니다. 두 글자 이상 적으십시오.`,
  need: '답을 두 글자 이상 적으십시오.',
  send: '답 보내기',
  small: (scale: number) =>
    `사진을 ${down(scale)}로 줄여 보고 있습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 답하려면 한 번 더 누르십시오.`,
  loading:
    '원본 해상도의 사진을 아직 불러오지 못했습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 답하려면 한 번 더 누르십시오.',
  position: (at: number, total: number) => `불량 표시 ${num(at)}/${num(total)}`,
} as const;
