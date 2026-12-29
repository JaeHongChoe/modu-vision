import { num } from './domain/num';
import { PASS_BUTTON, passAgain, recheckPart } from './messages.inspect';
/**
 * 확인·결과 화면의 안전하고 일정한 동작 (검토 4·7·10번, 상세 흐름 검토 6·7번).
 * 기존 용어는 바꾸지 않고 이 파일에서만 더한다.
 */
export const shape = {
  confusionHit: '정답',
  confusionMiss: '오판정',
} as const;

export const lineReview = {
  independent: '모델의 판단은 표시하지 않습니다. 사진을 확대해 전체를 확인한 뒤 판정하십시오.',
  notice:
    '장비에 이미 보낸 응답은 바뀌지 않습니다. 같은 요청을 다시 보내면 판정이 달라질 수 있습니다. 이미 내보낸 부품이 있는지 확인하십시오.',
  next: '다음 사진 확인',
  done: '직접 확인할 라인 재검 사진이 더 없습니다.',
  unavailable:
    '다른 사람이 맡았거나 이미 확인한 사진입니다. 오늘에서 남은 사진을 다시 확인하십시오.',
  readOnly: '이 프로젝트에서 라인 재검을 확정할 권한이 없습니다.',
  reload: '최신 상태 확인',
  stale: '판정이 바뀌었습니다. 최신 상태를 다시 확인하십시오.',
  saved: (ok: boolean) => (ok ? '합격으로 확정했습니다.' : '불합격으로 확정했습니다.'),
  /** 두 사람 확인 대상인 라인 사진: 한 사람의 합격은 다른 사람이 확인할 때까지 재검으로 남는다. */
  savedPending:
    '합격으로 판정했습니다. 두 사람 확인 대상이어서 다른 사람이 확인할 때까지 재검으로 남습니다.',
  savedDisagreed:
    '앞선 사람의 판정과 달라 다른 의견으로 기록하고 재검으로 남겼습니다. 담당자가 양품으로 정리해도 불합격을 낸 사람이 판정을 거두거나 한 사람이 더 양품으로 확인해야 합격이 됩니다.',
  /** 사진이 해당 부품의 것임을 증명할 수 없는 기록: 양품 의견은 남지만 합격이 되지 않는다. */
  savedOpinion: '의견을 저장했습니다. 이 기록의 판정은 재검이며 합격으로 바뀌지 않습니다.',
  savedBecause: (why: string) => `의견을 저장했습니다. ${why}`,
  savedCheck:
    '부품을 직접 확인한 기록을 남겼습니다. 이 기록의 판정은 재검이며 합격으로 바뀌지 않습니다.',
  more: (n: number) => `확인 대기 ${num(n)}장`,
  /** 사진을 보관하지 않은 라인 기록: 부품을 직접 확인하고 판정한다. */
  noPhoto: {
    tag: '사진 없음',
    title: '사진이 보관되지 않은 기록입니다',
    lead: '이 기록에는 볼 수 있는 사진이 없습니다. 아래 정보로 부품을 찾아 직접 확인한 뒤 판정하십시오.',
    automatic: '라인에 자동으로 답한 판정',
    reason: '재검이 된 사유',
    part: '부품 번호',
    received: '접수 시각',
    unknown: '기록 없음',
    /** 보관한 사진을 읽을 수 없는 기록: 사진 없는 기록과 똑같이 부품을 직접 확인하고 판정한다. */
    unreadableTag: '사진을 읽을 수 없음',
    unreadableTitle: '보관한 사진을 읽을 수 없는 기록입니다',
    unreadableLead:
      '보관한 사진이 손상되었거나 검사 당시의 사진과 달라 표시할 수 없습니다. 아래 정보로 부품을 찾아 직접 확인한 뒤 판정하십시오.',
    /** 이 기록을 보낸 라인 키. 이 정보를 저장하기 전의 기록에는 없다. */
    sender: '보낸 라인 키',
    senderNamed: (name: string, id: string) => `${name} (키 번호 ${id})`,
    senderNumber: (id: string) => `키 번호 ${id}`,
    rule: '불합격은 바로 확정할 수 있습니다. 합격은 부품을 직접 확인했음을 표시하고 확인한 내용을 적어야 확정할 수 있습니다.',
    /** 두 사람 확인을 사용하는 동안 모든 사람에게 같은 문장이다: 앞선 판정이 있는지 알리지 않는다. */
    secondCheck:
      '사진이 없는 기록은 두 번째 확인에서 합격으로 확정할 수 없습니다. 합격이 저장되지 않으면 불합격으로 확정하거나 재검으로 두십시오.',
    checked: '부품을 직접 확인했습니다',
    noteLabel: '확인한 내용',
    noteHint: '확인한 방법과 결과를 적으십시오. 합격으로 확정할 때만 판정 기록과 CSV에 남습니다.',
    /** 라인에 답한 합격이 그대로 유효한 기록: 서버가 표시를 요구하지 않을 때만 쓴다. */
    ruleGiven:
      '라인에 답한 합격이 유효한 기록입니다. 그대로 합격으로 확정하거나, 부품에 불량이 있으면 불합격으로 확정하십시오.',
    settleHint:
      '볼 수 있는 사진이 없는 기록입니다. 부품을 확인한 방법과 결과를 정리 사유에 적으십시오.',
    settleArmed: (rejects: number) =>
      `${rejects > 0 ? `불합격 의견 ${num(rejects)}건이 있는` : '이견이 있는'} 이 기록을 합격으로 정리합니다. 부품을 직접 확인해 양품이 확실할 때만 한 번 더 누르십시오.`,
    required: '합격으로 확정하려면 부품을 직접 확인했음을 표시하고 확인한 내용을 입력하십시오.',
  },
  list: '대기 목록 보기',
  listTitle: '라인 확인 대기 목록',
  close: '대기 목록 닫기',
  listHint: '접수한 순서입니다. 다른 사진을 열어도 지금 사진은 재검으로 남습니다.',
  claimHint: '맡은 사진을 넘기려면 먼저 맡기를 해제하십시오.',
  noPage: '이 쪽에 남은 사진이 없습니다. 이전 쪽을 확인하십시오.',
  range: (start: number, end: number) =>
    start === end ? `${num(start)}번째` : `${num(start)}–${num(end)}번째`,
  current: '열린 사진',
  photo: '사진과 부품 번호',
  when: '접수 시각과 결정 번호',
  action: '확인',
  open: '열기',
  openAria: (name: string, id: string) => `${name} (결정 번호 ${id}) 열기`,
  id: (id: string) => `결정 번호 ${id}`,
  part: (id: string) => `부품 번호 ${id}`,
  prev: '이전 쪽',
  nextPage: '다음 쪽',
  page: (n: number) => `${num(n)}쪽`,
  missing: '재시도해도 열리지 않으면 담당자에게 결정 번호를 알려 원본을 확인하십시오.',
  image: '라인 검사 사진',
  waiting: '판정이 저장될 때까지 기다려 주십시오.',
} as const;

/** 한 장씩 확인에서 합격을 기록하는 단추의 이름 */

/** 사람이 합격으로 판정했지만 지금은 재검인 사진이 무엇을 기다리는가. 합격을 막은 다른 사유는 사유 줄이 말한다. */
const PASS_NOW = {
  pending: '두 번째 확인을 기다립니다',
  disagreed: '의견이 갈려 재검입니다',
  unmatched: '두 사람 확인 기록을 대조할 때까지 재검입니다',
} as const;

/** 재검이 된 사유를 서버가 주지 않은 합격 */
const CAUSE_UNRECORDED = '재검이 된 사유가 기록에 없습니다';

/** 한 장씩 확인: 제자리에 있는 확정 단추 */
/** 합격이 재검이 된 사진: 어느 사진 때문인지와, 확인할 일 목록에 없을 때 누가 무엇을 하는지 */
export const heldPass = {
  rejected: '불합격으로 판정된 같은 사진',
  disputed: '사람의 판정이 서로 다른 같은 사진',
  inspection: (name: string) => `검사 ${name}`,
  line: '라인 검사',
  photoNumber: (id: number) => `사진 ${num(id)}번`,
  noName: '이름 없는 사진',
  actsHere:
    '이 사진은 확인할 일 목록에 나오지 않습니다. 합격으로 처리하려면 판정 권한이 있는 사람이 이 화면에서 사진을 확인하고 판정하십시오.',
};

export const reviewFlow = {
  /** 확정 단추의 단축키 표기 (종류 분류는 번호) */
  keyHint: { pass: 'P', fail: 'F' },
  passButton: { label: PASS_BUTTON },
  /**
   * 사람이 한 일과 사진의 지금 상태. waits는 판정한 합격이 지금은 재검일 때만 준다 (두 사람 확인의 상태, 그 밖의
   * 사유면 'other'). 재검은 사람이 확정한 것이 아니므로 확정한 판정으로 적지 않는다. cause는 두 사람 확인이 아닌
   * 사유다 (domain/returnedPass.ts). 기록에 없으면 없다고 적는다.
   */
  decidedLine: (
    decision: string,
    who: string | null,
    time: string | null,
    waits: 'pending' | 'agreed' | 'disagreed' | 'unmatched' | 'other' | null = null,
    cause: string | null = null,
  ) =>
    `${waits ? `합격 의견을 냈습니다 · ${waits === 'agreed' || waits === 'other' ? (cause ?? CAUSE_UNRECORDED) : PASS_NOW[waits]}` : `확정함: ${decision}`}${who ? ` · ${who}` : ''}${time ? ` · ${time}` : ''}`,
  causeUnrecorded: `${CAUSE_UNRECORDED}.`,
  notDecidable: '아직 검사 결과가 없어 판정을 확정할 수 없습니다.',
  failedSort: '처리하지 못한 사진은 종류를 확정할 수 없습니다.',
  failedPass: '처리하지 못한 사진은 합격으로 확정할 수 없습니다.',
  /** 모델이 무엇이라고 했는가 (한 줄) */
  keyHelp: '확인 단축키 보기',
  scoreCaution: '100%여도 틀릴 수 있습니다.',
  confidenceNote: '확신도는 모델의 예측 점수입니다. 100%여도 틀릴 수 있습니다.',
  opinionTitle: '모델 판단',
  exactOpinion: '반올림 전 점수와 판정 기준 보기',
  opinion: {
    classified: (good: boolean, confidence: string | null) =>
      `${good ? '양품' : '불량'}${confidence === null ? '' : ` · 확신도 ${confidence}`}`,
    abovePass: (score: string, pass: string) => `이상 점수 ${score} · 합격 후보 기준 ${pass} 이상`,
    bandReview: '합격 후보에 들지 않아 사람이 판정합니다.',
    passCandidate: (score: string, threshold: string) =>
      `합격 후보 · 이상 점수 ${score} (기준 ${threshold} 미만)`,
    score: (defect: boolean, score: string, threshold: string) =>
      `${defect ? '불량' : '양품'} · 이상 점수 ${score} (불합격 기준 ${threshold} 이상)`,
    found: (regions: boolean, n: number) =>
      n === 0
        ? `양품 · 찾은 ${regions ? '불량 영역' : '불량 박스'} 없음`
        : `불량 · ${regions ? `불량 영역 ${num(n)}곳` : `불량 박스 ${num(n)}개`}`,
    verdictNg: '불량',
    carried: (ng: boolean) => `이전 검사에서 사람이 ${ng ? '불합격' : '합격'}으로 확정한 사진`,
    none: '판단 없음 · 모델이 이 사진을 판정하지 못했습니다',
    hidden: '표본 확인 사진이므로 모델 판단을 보이지 않습니다. 사진만 보고 판정하십시오.',
  },
  reasonTitle: '재검으로 온 이유',
  firstReasonTitle: '처음 재검한 이유',
  returned: '사람들의 의견이 갈린 사진입니다. 사진을 다시 확인하십시오.',
  /** 불량 쪽 사진을 합격으로 바꿀 때: 한 번 더 확인하기 */
  /** button은 그 화면에서 합격을 기록하는 단추의 이름이다 (두 사람 확인은 이름이 다르다) */
  passArmed: (button: string = PASS_BUTTON) =>
    `모델 판단과 다르게 합격으로 확정합니다. 사진을 다시 보고 ${passAgain(button)}`,
  passArmedRecheck: (reason: string, button: string = PASS_BUTTON) =>
    `${reason} 원본 전체를 확인하고 ${passAgain(button)}`,
  passArmedCarried: (button: string = PASS_BUTTON) =>
    `이전 검사에서 사람이 불합격으로 확정한 사진입니다. 사진을 다시 보고 ${passAgain(button)}`,
  carriedTitle: (decision: string) => `이전 검사에서 사람이 확정한 판정 · ${decision}`,
  carriedNote: '다시 확정하면 새 판정을 사용하며 변경 내역을 기록합니다.',
  passArmedUnknown: (button: string = PASS_BUTTON) =>
    `모델이 판정하지 못한 사진을 합격으로 확정합니다. 사진을 다시 보고 ${passAgain(button)}`,
  passArmedIndependent: `라인 재검은 모델의 판단을 표시하지 않으므로 합격을 한 번 더 확인합니다. 원본 전체를 확인하고 ${passAgain()}`,
  /** 사진이 없거나 읽을 수 없는 라인 기록: 볼 원본이 없다. */
  passArmedPart: `사진을 볼 수 없는 기록이므로 합격을 한 번 더 확인합니다. 부품을 직접 확인해 ${passAgain()}`,
  passConfirm: '한 번 더 누르면 합격으로 확정',
  /** 이 사진의 앞선 판정: 누가 했는지와 몇 번인지는 말하지 않는다. 본인의 판정만 본인에게 말한다. */
  rejectedBefore: '이 사진은 앞서 불합격으로 판정된 적이 있습니다.',
  ownEarlier: (rejected: boolean) =>
    `앞서 직접 ${rejected ? '불합격' : '합격'}으로 판정하신 사진입니다.`,
  /** 사진이 절반 넘게 화면 밖에 있거나 다른 창에 가려져 확정을 받지 않는다 */
  notInView:
    '사진의 절반 이상이 보여야 확정할 수 있습니다. 사진이 보이도록 화면을 옮기거나 사진을 가린 창을 닫으십시오.',
  /** 사진이 보인 지 0.4초가 지나기 전에 누른 확정은 받지 않는다 */
  tooEarly: '사진이 화면에 나온 직후의 누름은 받지 않았습니다. 사진을 확인한 뒤 다시 누르십시오.',
  /** 확정 뒤의 분명한 저장 표시 */
  saved: '저장됨',
  savedNote: '서버에 저장했습니다. 판정을 확정한 사람이나 관리자만 확정을 되돌릴 수 있습니다.',
  /** 검사 이력에 해석할 수 없거나 판정 기록과 다른 항목이 있는 사진: 불합격만 저장되고 되돌릴 수 없다 (서버 rejectOnly) */
  rejectOnly: {
    before: '불합격으로 확정하면 이 검사에서 되돌릴 수 없습니다.',
    after:
      '검사 이력에 해석할 수 없거나 판정 기록과 내용이 다른 항목이 있어 이 불합격은 이 검사에서 되돌릴 수 없습니다.',
  },
  noUndo: '서버에 저장했습니다. 이 확정은 되돌릴 수 없습니다.',
  rejectOnlyKeys: (overlay: boolean) =>
    `← → 또는 [ ] 이전·다음 · F 불합격으로 확정 · 확정은 사진이 나온 지 0.4초 뒤부터, 키를 뗐다가 다시 누를 때만 받습니다${overlay ? ' · O 모델 표시 숨기기·복원' : ''} · Esc 닫기`,
  secondFailed: '두 사람 확인 상태를 불러오지 못했습니다.',
  secondChanged: '서버의 판정이 바뀌었습니다. 목록에서 현재 판정을 확인하십시오.',
  savedTeam: '다른 사람이 확인합니다. 의견이 갈리면 재검으로 돌아갑니다.',
  /** 두 번째 확인을 맡은 담당자·관리자의 목록에서 아직 표시하지 않는 첫 확인자의 이름과 의견 */
  answerFirst: '의견을 낸 뒤 표시',
  agreedTeam: '다른 사람이 이 판정에 동의했습니다.',
  /** 동의한 본인에게만. 다른 사람에게는 누가 동의했는지 말하지 않는다. */
  agreedOwn: (who: string) => `이 판정에 동의했습니다${who ? ` · ${who}` : ''}`,
  overturned: '모델 판단과 다르게 확정',
  /** 한 장씩 확인의 머리: 이 화면에서 아직 끝나지 않은 사진 */
  remaining: (n: number) => (n === 0 ? '남은 사진 없음' : `남은 사진 ${num(n)}장`),
  saving: (n: number) => `판정 ${num(n)}장 저장 중`,
  undoing: '확정을 되돌리는 중입니다.',
  unchecked: (n: number) => `모델이 불합격으로 본 사진 ${num(n)}장은 사람이 확인하지 않았습니다.`,
  checkRejects: '불합격 사진 확인',
  doneTitle: '재검 사진을 모두 확정했습니다',
  /** 불합격 사진을 확인한 뒤의 마침 안내 */
  rejectsDone: '불합격 사진을 모두 확인했습니다',
  rejectsHeld: (n: number) => `다른 사람이 맡아 확인하는 불합격 사진 ${num(n)}장`,
  doneTeam: '두 사람 확인 대상은 다른 사람의 ‘오늘’에 표시됩니다.',
  doneNext:
    '목록으로 돌아가 결과 파일을 내려받거나 판정별 폴더로 복사하십시오. 확정은 모두 서버에 저장되어 있습니다.',
  doneInspector:
    '확정은 모두 서버에 저장되었습니다. 검사 결과에서 각 사진의 판정을 확인할 수 있습니다.',
  doneToday: '확정은 모두 서버에 저장되었습니다. 오늘로 돌아가 남은 작업을 확인하십시오.',
  unavailableKeys: '[ ] 이전·다음 · Z 방금 확정 되돌리기 · Esc 닫기',
  browse: '한 장씩 보기',
  doneBack: '검사 결과로 돌아가기',
  keys: (overlay: boolean) =>
    `← → 또는 [ ] 이전·다음 · F 불합격으로 확정 · P 합격으로 확정 (모델이 양품으로 본 사진은 한 번, 모델이 불량으로 봤거나 판정하지 못한 사진, 색 표시를 켰거나 일부만 보았거나 원본을 보지 못한 사진 등은 안내가 뜬 뒤 Enter로 한 번 더 확인) · 확정은 사진이 나온 지 0.4초 뒤부터, 키를 뗐다가 다시 누를 때만 받습니다 · Z 방금 확정 되돌리기${overlay ? ' · O 모델 표시 숨기기·복원' : ''} · Esc 닫기`,
  machine: (word: string) => `기계 판정 ${word}`,
  /** 처리하지 못한 사진(열 수 없거나 판정하지 못한 사진)을 사유와 함께 불합격으로 닫기 */
  closure: {
    label: '처리 불가 마감',
    reason: '처리 불가 사유',
    submit: '불합격으로 마감',
    note: '처리 불가 사유를 적고 ‘불합격으로 마감’을 누르면 사유와 담당자, 시각을 서버에 기록합니다.',
    line: (reason: string) => `처리 불가 사유 · ${reason}`,
  },
  /** 화면에서 사진을 보고 확정한 판정이 아님을 밝힌다 */
  partCheck: (who: string | null, note: string) =>
    `화면의 사진이 아니라 부품을 직접 확인한 합격입니다${who ? ' · ' + who : ''} · ${note}`,
  /** 사진 없이 남은 기록을 닫기. 볼 사진이 없으므로 판정이 아니다. */
  handled: {
    title: '사진이 없는 기록',
    count: '사진 없이 처리 완료',
    reason: '부품 처리 내용',
    submit: '처리 완료로 닫기',
    note: '사진이 없어 판정할 수 없습니다. 부품을 어떻게 처리했는지 적고 ‘처리 완료로 닫기’를 누르십시오. 합격이나 불합격으로 세지 않고 검사하지 못한 사진으로 남깁니다.',
    line: (note: string) => `부품 처리 내용 · ${note}`,
    by: (who: string, when: string | null) => `${who}${when ? ` · ${when}` : ''} 처리 완료로 닫음`,
  },
} as const;

/** 검사 실행: 확인할 사진이 있을 때의 첫 블록과 접힘 */
export const runStart = {
  /** 검사 목록의 번호 앞 6자리: 이어받은 판정 문구가 가리키는 번호와 맞춰 볼 수 있다 */
  runIdTitle: (id: string) => `검사 번호 ${id}`,
  emptyWatch: '재검 대기 중인 사진이 없습니다.',
  awaitReview: '재검할 사진이 생기면 여기에 확인 시작 단추가 표시됩니다.',
  watchFailure: '처리 불가 사진은 사유를 적어 불합격으로만 마감할 수 있습니다.',
  startTitle: (n: number, total = n) => recheckPart(n, total),
  startNote: (sorting: boolean, hasProcessingFailure: boolean) => {
    const task = sorting
      ? '사진을 한 장씩 보고 종류를 확정합니다.'
      : '재검 사진을 한 장씩 확인합니다.';
    const closure = hasProcessingFailure
      ? ' 처리 불가로 재검에 들어온 사진은 사유를 적어 불합격으로만 마감할 수 있습니다. 사진이 없는 기록은 부품 처리 내용을 적고 닫습니다.'
      : '';
    return `${task}${closure} 판정은 즉시 서버에 기록됩니다.`;
  },
  policySummary: '이 검사의 판정 기준',
  files: '보고서·파일',
  backToReview: '수량과 확인으로 돌아가기',
  backToCounts: '수량으로 돌아가기',
  archiveSummary: '보고서 · 결과 파일 저장 · 보관',
} as const;

/** 결과 화면의 현장 적용 줄 */
/** 제목이 `검증 사진`이든 `시험 사진`이든 맞도록 지정 확인 창과 같은 말 `평가 사진`을 쓴다. */
export const applyBar = {
  already: (reason: string | null) =>
    reason ? `운영 모델로 지정되어 있습니다. ${reason}` : '이미 운영 모델로 지정되어 있습니다.',
  canDesignate: '운영 모델로 지정할 수 있습니다.',
  candidate: '지정할 모델',
  current: '지금 운영 모델',
  newerDesignation: '새로 학습한 모델의 평가 결과를 확인한 뒤 지정할 수 있습니다.',
  checkBeforeDesignation: (reason: string) => `지정 전에 확인하십시오. ${reason}`,
  details: '운영 모델과 평가 기록 보기',
  otherActions: '다른 작업',
  addAndRetrain: '사진 추가 후 다시 학습',
  missedLead: (n: number, unit = '개') =>
    `이 모델은 평가 사진에서 불량 ${n}${unit}${unit === '곳' ? '을' : '를'} 놓쳤습니다. 오늘 현장에 그대로 쓰는 것은 권하지 않습니다. 놓친 불량과 비슷한 사진을 더 넣어 다시 학습하십시오.`,
  missedFigure: (n: number) => `놓친 불량 ${num(n)}장`,
  missedUnmeasured: '놓친 불량 미측정',
  missedShort: (n: number, unit = '개') => `평가 사진에서 놓친 불량이 ${n}${unit} 있습니다.`,
  /** 보류 중. 권하는 일(원인에 따른 단추)은 위 자동 합격 블록에 하나만 둔다 */
  heldLead: '자동 합격 보류 중이므로 폴더 검사의 합격 후보도 사람이 확인합니다.',
  cleanLead:
    '평가 사진의 불량은 모두 찾았습니다. 현장에 쓰기 전에 현장 사진으로 한 번 더 확인하십시오.',
  /** 양품만으로 정해 불량을 확인하지 못한 모델 (자동 합격 알약의 "불량 검증 없음") */
  unverifiedLead:
    '불량 검증 없음: 이 모델이 불량을 얼마나 놓치는지는 확인하지 않았습니다. 폴더 검사의 합격은 불량이 없다는 확인이 아닙니다.',
  relabelOnly: '이름표 바꾸기',
} as const;

/** 결과 화면의 오판정 사진: 왜 틀렸는지 한 문장과 바로 할 일 (서버가 준 값으로 가른 묶음에서 만든다) */
export const mistake = {
  nextLabel: '다음',
  segmentation: {
    missed: {
      why: '불량이 있는 사진인데 판정 기준을 적용하면 합격 후보가 됩니다.',
      next: '불량 영역을 이름표로 정확히 그려 넣고, 비슷한 사진을 더 추가해 다시 학습하십시오.',
    },
    review: {
      why: (held: number, uncertain: number) =>
        [
          held > 0 && `자동 합격을 보류해 합격 후보 ${num(held)}장을 재검으로 보냈습니다.`,
          uncertain > 0 && `영역 확률이 재검 구간에 든 사진은 ${num(uncertain)}장입니다.`,
        ]
          .filter(Boolean)
          .join(' '),
      next: '사진을 확대해 정답 영역과 모델이 찾은 영역을 비교하십시오.',
    },
    falseAlarm: {
      why: '양품 사진에서 불량 영역을 찾아 불합격으로 판정했습니다.',
      next: '표시된 영역이 실제 불량이 아닌지 확인하고, 양품이면 같은 조건의 양품 사진을 더 추가하십시오.',
    },
    missedRegions: {
      why: '불량은 찾았지만 이름표의 불량 영역 일부를 찾지 못했습니다.',
      next: '놓친 영역과 비슷한 사진을 더 추가하거나 이름표의 영역을 점검하십시오.',
    },
  },
  anomaly: {
    missed: {
      why: '불량 사진이지만 이상 점수가 합격 후보 기준 미만입니다.',
      next: '이름표와 촬영 조건을 확인하고 비슷한 불량 사진을 더 확보해 다시 학습하십시오.',
    },
    falseAlarm: {
      why: '양품 사진이지만 이상 점수가 합격 후보 기준 이상입니다.',
      next: '원본에서 불량이 없는지 확인하고 같은 조건의 양품 사진을 더 추가해 다시 학습하십시오.',
    },
  },
  detection: {
    nextMissed: '놓친 불량과 비슷한 사진을 더 추가하고 박스를 정확히 그려 다시 학습하십시오.',
    nextFalse:
      '정답과 겹쳐도 중복이거나 위치가 맞지 않을 수 있습니다. 박스와 불량 종류를 확인하십시오.',
  },
} as const;

/** 문자 읽기·사진 복원의 결과 첫 블록 */
export const heroes = {
  reading: {
    eyebrow: (name: string) => `결과 확인 · ${name}`,
    sentence: (crops: number, exact: number) =>
      `시험 영역 ${num(crops)}개 중 ${num(exact)}개를 한 글자도 틀리지 않고 읽었습니다`,
    sentenceNone: '이 리더가 얼마나 정확히 읽는지 잰 기록이 아직 없습니다',
    factChars: (pct: string) => `글자 정확도 ${pct}`,
    factWhole: (pct: string) => `문자열 전체가 맞은 비율 ${pct}`,
    factAuto: (n: number) =>
      `자동 판정이 켜진 영역 ${num(n)}개: 점수가 기준을 넘으면 자동으로 정합니다`,
    factOff: (off: number, n: number) =>
      `자동 판정이 꺼진 영역 ${num(off)}개 (전체 ${num(n)}개): 읽은 결과는 모두 사람이 확인합니다`,
    factNoMetrics: '아래에서 사진을 읽어 보고, 전사를 확정한 뒤에 쓰십시오',
    next: '틀리게 읽은 사진은 아래 전사에서 고쳐 확정하십시오. 확정한 전사는 추가 학습에 쓸 수 있습니다.',
  },
  restoration: {
    eyebrow: (name: string) => `결과 확인 · ${name}`,
    /** 제목은 사람의 말로 먼저 쓴다. PSNR 값은 아래 수치 줄(factPsnr)에 보조로 둔다. 검사 정확도와는 다른 수치다. */
    better: (split: string) => `${split} 사진에서 복원 후 기준 사진과의 차이가 줄었습니다`,
    worse: (split: string) => `${split} 사진에서 복원 후 기준 사진과의 차이가 커졌습니다`,
    same: (split: string) =>
      `${split} 사진에서 복원 후 기준 사진과의 차이가 표시 자릿수에서 같습니다`,
    noModel: '아직 학습한 복원 모델이 없습니다',
    factPsnr: (before: string, after: string) => `PSNR ${before} → ${after} dB`,
    factSsim: (before: string, after: string) => `SSIM ${before} → ${after}`,
    factWorse: (n: number, validation: number, test: number) => {
      if (!validation && !test) return '사진별 PSNR 변화 기록이 없습니다.';
      const scope = [validation && `검증 ${num(validation)}장`, test && `시험 ${num(test)}장`]
        .filter(Boolean)
        .join(' · ');
      return `${scope} 중 복원 뒤 PSNR이 낮아진 사진 ${num(n)}장`;
    },
    worseTitle: '복원 뒤 오히려 나빠진 사진',
    worseWhy: (before: string, after: string) =>
      `PSNR이 ${before} dB에서 ${after} dB로 낮아졌습니다.`,
    worseNext:
      '이 사진 쌍이 같은 장면인지 확인하고, 비슷한 장면의 사진 쌍을 더 추가해 다시 학습하십시오.',
  },
} as const;

/** 도우미 승인 카드: 대상 사진 */
export const approvalTargets = {
  max: 8,
  more: (n: number, rest: number) => `전체 ${num(n)}장 중 나머지 ${num(rest)}장 보기`,
  partial: (n: number) => `불러온 ${num(n)}장만 화면에서 보기`,
  open: '사진과 이름표 열기',
  excluded: '제외한 사진 열기',
  missingImage: '미리 보기 불가',
  show: '화면에서 보기',
} as const;

/** 도우미 패널 */
export const assistantUx = {
  introOne:
    '요청을 적으면 도우미가 대신 진행합니다. 자료나 설정을 바꾸는 작업은 건마다 승인을 받습니다.',
  moreInfo: '자세히',
  attach: '사진 첨부',
  attachOpen: '사진 첨부 열기',
} as const;
