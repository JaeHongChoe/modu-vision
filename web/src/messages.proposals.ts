import { num } from './domain/num';
import { scorePercentText } from './domain/thresholdText';

/**
 * 기계가 만든 두 가지 박스의 문구. 어조는 합니다체. 이름은 종류마다 하나만 쓴다.
 *   사전 박스 ← 제안, 모델의 박스 (학습한 모델이 만들고 사람이 채택하기 전의 박스)
 *   초안     ← 비슷한 박스, 제안 (비슷한 곳 찾기나 확인한 사진의 이름표로 만들고 사람이 채택하기 전의 표시)
 * `제안`은 이 둘의 이름으로 쓰지 않는다.
 */

/** 편집기 옆 칸의 사전 박스와 사진 위의 표지 */
export const proposals = {
  tag: (n: number) => `사전 박스 ${num(n)}`,
  count: (pending: number, total: number) => `확인 대기 ${num(pending)}개 / 전체 ${num(total)}개`,
  list: '이 사진의 사전 박스',
  selection: (n: number, cls: string, score: number) =>
    `사전 박스 ${num(n)} · ${cls} · 점수 ${scorePercentText(score)}`,
  allDecided: '이 사진의 사전 박스를 모두 처리했습니다.',
  rowScore: (certainty: string, score: number) => `${certainty} · ${scorePercentText(score)}`,
  state: { accepted: '채택함', edited: '고쳐서 채택함', rejected: '제외함' },
  acceptAria: (n: number) => `채택 · 사전 박스 ${num(n)}`,
  rejectAria: (n: number) => `제외 · 사전 박스 ${num(n)}`,
  /** 고르지 않은 줄의 채택과 제외: 처음 누르면 고르기만 한다 */
  pickFirst: '먼저 이 사전 박스를 고릅니다. 한 번 더 누르면 저장합니다.',
  previous: '이전 사전 박스',
  next: '다음 사전 박스',
  selectOnly: '선택한 사전 박스만 표시',
  editing:
    '사전 박스를 수정 중입니다. 화살표로 이동하고 Ctrl 또는 Alt와 화살표로 크기를 조절하십시오. Shift를 함께 누르면 10픽셀씩 바뀝니다. Enter로 채택하고 Esc로 취소합니다.',
  pendingFirst: '남은 사전 박스를 모두 채택하거나 제외하면 사진을 확인할 수 있습니다.',
  order:
    '우선·추가는 검수 순서입니다. 검증 사진에서 잘못된 박스가 사진당 평균 1개 이하인 기준을 충족한 사전 박스가 우선입니다. 점수는 불량일 확률과 다를 수 있습니다.',
  truncated: '이 사진은 사전 박스 수가 상한에 걸려 일부가 보이지 않을 수 있습니다.',
  /** 저장된 박스가 없는 사진의 확인: 무엇으로 저장되는지 단추와 답이 말한다 */
  confirmNone: '불량 없음으로 확인 완료',
  noneAccepted:
    "이 사진에는 채택한 사전 박스가 없습니다. 불량이 없으면 '불량 없음으로 확인 완료'를 누르고, 불량이 있으면 박스를 그리십시오.",
  confirmedNone: (by: string | null) =>
    by ? `${by}님이 불량 없음으로 확인했습니다.` : '불량 없음으로 확인했습니다.',
  confirmedBoxes: (by: string | null, boxes: number) =>
    `${by ? `${by}님이 ` : ''}확인을 완료했습니다. 저장된 박스는 ${num(boxes)}개입니다.`,
  /** 옆 칸을 접은 채 C를 눌렀고 저장된 박스가 없다. refused: 사전 박스가 있었고 모두 제외했다. */
  foldedNone: (refused: boolean) =>
    `불량 없음으로 저장하지 않았습니다. ${
      refused ? '이 사진의 사전 박스를 모두 제외했습니다.' : '이 사진에는 저장된 박스가 없습니다.'
    } 불량이 없으면 편집 칸을 펼쳐 확인하거나 Shift+N을 누르십시오.`,
  boxesDiffer:
    '화면의 박스와 저장된 박스가 달라 사진을 확인하지 않았습니다. 저장된 박스를 다시 불러왔습니다. 사진을 보고 다시 누르십시오.',
  /** 한 사진에 두 가지가 모두 있을 때 */
  modelFirst:
    '모델이 만든 사전 박스를 먼저 모두 확인한 뒤, 비슷한 곳으로 만든 초안을 열어 확인하십시오.',
} as const;

/** 사전 박스를 만드는 줄 (편집기 위) */
export const proposalMaking = {
  bar: (photos: number) =>
    `사진 ${num(photos)}장을 처리했습니다. 사전 박스가 없는 사진도 직접 확인하십시오.`,
  budgetHelp:
    '어느 불량의 위치도 짚지 못한 사전 박스만 잘못된 박스로 셉니다. 같은 불량을 여러 번 짚은 사전 박스는 여기에 포함되지 않습니다. 중복, 종류와 모양은 직접 확인하십시오. 허용 개수를 줄이면 불량을 더 놓칠 수 있습니다.',
  truncated: (n: number) => `사전 박스 수가 상한에 걸린 사진 ${num(n)}장`,
  kept: '이미 만든 사전 박스는 남아 있습니다.',
  stopped: (calibrating: boolean, done: number, total: number) => {
    const action = calibrating ? '사전 박스 기준 계산을' : '사전 박스 만들기를';
    const count = total > 0 ? ` 사진 ${num(total)}장 중 ${num(done)}장을 처리했습니다.` : '';
    const kept = !calibrating && done > 0 ? ` ${proposalMaking.kept}` : '';
    return `${action} 중지했습니다.${count}${kept}`;
  },
  /** 검증 사진에서 잘못된 박스가 찾은 불량보다 많은 기준 */
  mostlyWrong: (wrong: number, found: number) =>
    `이 기준으로 검증 사진에서 잘못된 박스가 ${num(wrong)}개, 위치를 찾은 불량이 ${num(found)}개였습니다. 사전 박스의 대부분이 틀릴 수 있으므로 사진 전체를 보며 불량을 직접 표시하고, 확인한 불량 사진이 늘면 다시 학습하십시오.`,
};

/** `초안 한꺼번에 확인`에서 채택할 때: 단추, 물음, 답 */
export const draftReview = {
  accept: (label: string, drafts: number, photos: number) =>
    drafts ? `${label} (초안 ${num(drafts)}개 · 사진 ${num(photos)}장)` : label,
  askTitle: (drafts: number, photos: number) =>
    `사진 ${num(photos)}장의 초안 ${num(drafts)}개를 채택하시겠습니까?`,
  askBody: (unseen: number) =>
    (unseen
      ? `이 가운데 사진 ${num(unseen)}장은 이 목록에서 아직 화면에 나오지 않았습니다. 목록을 끝까지 넘겨 본 뒤 채택하십시오.`
      : '선택한 사진은 모두 이 목록에서 화면에 나왔습니다.') +
    ' 채택한 초안은 이름표로 저장되고, 사진은 확인 전 상태로 남습니다.',
  back: '목록으로 돌아가기',
  confirm: (drafts: number) => `초안 ${num(drafts)}개 채택`,
  /** done은 채택하고 제외한 수를 말하는 문장 */
  stored: (done: string, photos: number) => `${done} 사진 ${num(photos)}장에 저장했습니다.`,
  nothing: '저장한 것이 없습니다.',
} as const;

/** 초안의 채택·제외가 저장되지 않았을 때 */
export const draftDecisions = {
  /** 목록에 보이던 초안 가운데 gone개를 서버가 이미 뺐다. 남은 것은 left개다. */
  changed: (gone: number, left: number) =>
    `저장한 것이 없습니다. 초안 ${num(gone)}개는 이미 처리했거나 같은 종류의 박스와 겹쳐 목록에서 뺐습니다. ` +
    (left
      ? `남은 초안 ${num(left)}개의 번호와 위치를 확인한 뒤 다시 누르십시오.`
      : '남은 초안이 없습니다.'),
  refused: (reason: string) => `저장한 것이 없습니다. ${reason}`,
  otherPhoto: (file: string, text: string) => `${file} · ${text}`,
} as const;
