/**
 * 오판정 사진의 이름표 확인 요청: 요청 창, 요청 상태, 맡은 확인, 요청 목록, 다시 평가한 기록의 이름표 변경.
 * 어조와 용어는 messages.ts 머리의 용어집을 따른다. 사람·이름표·파일 이름은 인자로만 받는다.
 */

import { num } from './domain/num';

export const ask = {
  open: '이름표 확인 요청',
  title: '이름표 확인 요청',
  photos: (n: number) => `사진 ${num(n)}장`,
  current: '현재 이름표',
  evaluated: (label: string) => `평가할 때 이름표: ${label}`,
  missed: '모델이 찾지 못한 불량',
  proposal: '제안',
  proposalLabel: '바꿀 이름표',
  choose: '이름표를 고르십시오',
  revise: '불량 표시 고치기',
  reviseHint: '확인하는 사람이 사진을 열어 박스나 영역을 고친 뒤 확정합니다.',
  noDefect: '불량 없음',
  noDefectHint: '확정하면 이 사진의 불량 표시를 모두 지웁니다.',
  reason: '요청 사유',
  reasonHint: '예: 확대해 보니 이물이 아니라 조명 반사임. 두 글자 이상 적으십시오.',
  minReason: 2,
  effect: '다른 사람이 확정하기 전에는 이름표가 바뀌지 않으며, 평가는 원래 이름표로 계산합니다.',
  /** 한 사람이 쓰는 설치에서만 보인다. 사용 설명서에도 같은 문장이 있다 (labelling-guide.md) */
  single: '한 사람이 쓰는 설치에서는 확정할 수 없으며, 팀 서버에서 다른 사람이 확정해야 합니다.',
  unconfirmed: '아직 이름표를 확정하지 않은 사진입니다. 사진과 이름표에서 먼저 확정하십시오.',
  cancel: '취소',
  submit: '이름표 확인 요청',
  sent: (n: number) =>
    n > 1 ? `사진 ${num(n)}장의 이름표 확인을 요청했습니다.` : '이름표 확인을 요청했습니다.',
  already: (n: number) => `이미 확인 대기인 사진 ${num(n)}장은 다시 요청하지 않습니다.`,
  restOnly: (n: number) => `나머지 사진 ${num(n)}장만 옮깁니다.`,
  moveRest: '나머지 사진 옮기기',
  rest: (n: number) => `나머지 사진 ${num(n)}장은 요청한 뒤 바로 옮깁니다.`,
} as const;

export const status = {
  states: {
    open: '확인 대기',
    confirmed: '변경 확정',
    kept: '원래 이름표 유지',
    withdrawn: '요청 취소',
    outdated: '요청 무효',
  },
  none: '이름표 없음',
  noMarks: '불량 표시 없음',
  marks: (rows: string) => `불량 표시: ${rows}`,
  boxes: (name: string, count: number) => `${name} ${num(count)}개`,
  to: (from: string, to: string) => `${from} → ${to}`,
  toRevise: '불량 표시 고치기',
  toNoDefect: '불량 표시 모두 지우기',
  asked: (who: string) => `요청: ${who}`,
  decided: (who: string) => `확인: ${who}`,
  withdrawnBy: (who: string) => `취소: ${who}`,
  reason: (text: string) => `사유: ${text}`,
  note: (text: string) => `의견: ${text}`,
  /** 불량을 양품으로 바꾼 확정에서 사진을 100%로 본 적이 없을 때. 100은 배율은 찼으나 원본을 받지 못한 화면 */
  reduced: (percent: number) =>
    percent < 100
      ? `축소 화면(${percent}%)에서 확정`
      : '원본 해상도의 사진을 불러오지 못한 화면에서 확정',
  waiting: '다른 사람이 확정할 때까지 원래 이름표를 씁니다.',
  outdated: '요청한 뒤 이름표가 바뀌었거나 사진이 빠졌습니다. 필요하면 다시 요청하십시오.',
  withdraw: '요청 취소',
  withdrawn: '이름표 확인 요청을 취소했습니다.',
} as const;

export const decide = {
  title: '이름표 확인 요청',
  lead: '사진을 직접 보고 판단하십시오. 확정하면 이름표가 바뀌고, 이전 평가 결과는 그대로 남습니다.',
  reviseLead:
    '사진에서 표시를 고쳐 저장한 뒤 확정하십시오. 고칠 것이 없으면 원래 이름표를 유지하십시오.',
  hold: {
    photo: '맡은 사진이 화면에 열린 뒤에 결정할 수 있습니다.',
    unsaved: '저장하지 않은 표시가 있습니다. 저장한 뒤에 결정할 수 있습니다.',
  },
  confirm: '변경 확정',
  keep: '원래 이름표 유지',
  note: '의견',
  noteHint: '원래 이름표를 유지할 때는 사유를 두 글자 이상 적으십시오.',
  needNote: '원래 이름표를 유지하는 사유를 두 글자 이상 적으십시오.',
} as const;

export const list = {
  tab: '이름표 확인 요청',
  title: '이름표 확인 요청',
  lead: '오판정 사진에서 다른 사람에게 맡긴 이름표 확인입니다. 요청한 사람은 확정할 수 없습니다.',
  totals: (open: number, confirmed: number, kept: number, closed: number) =>
    `확인 대기 ${num(open)}건 · 변경 확정 ${num(confirmed)}건 · 원래 이름표 유지 ${num(kept)}건 · 취소·무효 ${num(closed)}건`,
  empty: '이름표 확인 요청이 없습니다. 결과 화면의 오판정 사진에서 요청할 수 있습니다.',
  photo: '사진',
  change: '원래 이름표 → 제안',
  reason: '사유',
  people: '요청 · 확인',
  state: '상태',
  gone: '삭제하거나 제외한 사진',
  unreadable: (n: number) =>
    `요청 ${num(n)}건의 기록을 읽을 수 없어 이 요청은 더 진행되지 않습니다. 확인이 필요하면 해당 사진에서 다시 요청하십시오.`,
  more: '더 보기',
  shown: (n: number, total: number) => `${num(total)}건 중 ${num(n)}건`,
} as const;

export const changes = {
  column: '이름표 변경',
  notRecorded: '기록 없음',
  none: (compared: number) => `0 / ${num(compared)}장`,
  count: (changed: number, compared: number) => `${num(changed)} / ${num(compared)}장`,
  since: { training: '학습 때와 비교', evaluation: '이전 다시 평가와 비교' },
  toGood: (n: number) => `불량에서 양품으로 ${num(n)}장`,
  toDefect: (n: number) => `양품에서 불량으로 ${num(n)}장`,
  renamed: (n: number) => `이름표 이름만 변경 ${num(n)}장`,
  confirmed: (asked: string, by: string, n: number) => `${asked} 요청 · ${by} 확정 ${num(n)}장`,
  direct: (who: string, n: number) => `${who} 직접 저장 ${num(n)}장`,
  unknown: '기록 없는 사람',
  waiting: (n: number) => `확인 대기 ${num(n)}장은 원래 이름표로 평가`,
  returned: (n: number) => `이전 다시 평가에 없던 ${num(n)}장은 학습 때와 비교`,
} as const;

/** 평가에서 놓친 불량의 기록. 운영 화면의 현장 놓친 불량 수와는 다른 수이므로 늘 `평가에서`를 붙인다. 모델이 한 번 놓친 불량은 서로 다른 두 사람이 양품으로 확정할 때까지 불량으로 채점한다. */
export const recorded = {
  title: (n: number) => `평가에서 놓친 불량으로 기록되어 불량으로 채점: ${num(n)}장`,
  reasons: {
    good: (n: number) => `지금 이름표는 양품 ${num(n)}장`,
    removed: (n: number) => `제외하거나 삭제한 사진 ${num(n)}장`,
    unlabelled: (n: number) => `이름표가 없는 사진 ${num(n)}장`,
    moved: (n: number) => `불량 표시를 옮긴 사진 ${num(n)}장`,
  },
  unreadable: (n: number) => `원본이나 기록을 읽을 수 없어 놓친 불량으로 계산: ${num(n)}장`,
  unreadModels: (n: number) =>
    `모델 ${num(n)}개의 평가 결과 일부를 읽을 수 없어, 놓친 불량이 더 있을 수 있습니다.`,
  notCompared: '평가에서 놓친 불량의 기록과 대조하지 않은 결과',
  leftOutUnknown:
    '이 모델을 학습할 때는 평가에서 놓친 불량을 따로 기록하지 않아, 위 결과에서 빠진 수를 알 수 없습니다.',
  leftOut: (n: number) =>
    `평가에서 놓친 불량으로 기록된 사진 ${num(n)}장은 프로젝트에 없거나, 이름표가 양품으로 지정되었거나, 기록된 표시를 읽을 수 없어 학습에 쓰지 않았고, 위 결과에 들어 있지 않습니다. 모델 비교와 다시 평가에는 불량으로 들어갑니다.`,
  imported: (n: number) =>
    `사진 ${num(n)}장은 평가에서 모델이 놓친 불량으로 기록된 사진과 같아, 기록된 불량 이름표나 표시로 가져왔습니다.`,
} as const;
