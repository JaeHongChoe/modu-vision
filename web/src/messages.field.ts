/**
 * 현장에서 배운 것 · 변화 감지 화면의 문구. 어조와 용어는 messages.ts 머리의 용어집을 따른다.
 * 날짜는 설치 서버의 시간대를 따른다.
 */
import type { Metric } from './domain/drift';
import { operation } from './messages.operation';
import { operationStamp } from './domain/operationTime';
import { num } from './domain/num';

const n = (v: number) => v.toLocaleString('ko-KR');

const HELD_ELSEWHERE = '보류한 합격 후보에서 찾은 불량은 운영 추이에서 셉니다.';

export const drift = {
  title: '변화 감지',
  back: '운영 현황',
  /** 무엇을 세는지: 날짜는 서버가 준 지정일 */
  lead: (since: string | null) =>
    `현재 운영 모델이 판정한 사진만 셉니다${since ? `(${since}부터)` : ''}.`,
  period: '기간',
  periods: { 7: '7일', 30: '30일' } as Record<number, string>,

  headline: {
    out: (count: number) => `허용 범위를 벗어난 항목이 ${num(count)}개 있습니다`,
    outNote: '아래 알림에서 근거 사진을 확인하십시오.',
    unread: '최근 사진이 달라졌는지 확인하지 못했습니다',
  },
  method: '세는 방법',

  through: (at: string, zone: string, day?: string) => {
    const time = operationStamp(at, zone, true) ?? day;
    return `마지막 집계는 ${time}(${zone})입니다. `;
  },
  volume: {
    title: '검사량과 현재 판정',
    start: (day: string, zone: string) =>
      `현장 시간대 ${zone}의 0시를 기준으로 ${day}부터 날마다 셉니다. 마지막 날은 현재까지입니다.`,
    other: '이전 모델',
    otherNote: '이전 모델이 판정한 사진은 그림에만 표시하고 아래의 비율에는 넣지 않습니다.',
    otherUnknown: '이전 모델이 판정한 사진 수는 아직 확인하지 못했습니다.',
    /** otherModels: 이전 모델이 판정한 사진도 그림에 있으면 이 수가 현재 모델의 것임을 밝힌다. */
    total: (count: number, otherModels = false) =>
      `${otherModels ? '현재 모델 ' : ''}${n(count)}장 검사`,
    perDay: (avg: number) => {
      if (avg > 0 && avg < 0.1) return '하루 평균 0.1장 미만';
      const rounded = Math.round(avg * 10) / 10;
      return `하루 평균 ${rounded === avg ? '' : '약 '}${n(rounded)}장`;
    },
    busiest: (day: string, count: number) => `가장 많은 날 ${day} · ${n(count)}장`,
    summary: (days: number, count: number, parts: string[], otherModels = false) =>
      `최근 ${num(days)}일 ${otherModels ? '현재 모델 ' : ''}검사 ${n(count)}장. ${parts.join(', ')}.`,
    part: (label: string, count: number) => `${label} ${n(count)}장`,
    count: (count: number) => `${n(count)}장`,
    categories: (count: number) => `종류별 결과 ${n(count)}개 보기`,
    classified: (count: number, byPerson: number | null) =>
      `종류 분류 검사 ${n(count)}장${byPerson == null ? '' : ` 중 사람이 종류를 확정한 사진은 ${n(byPerson)}장입니다.`}`,
    noPass: '종류 분류에서는 합격·불합격 변경률을 계산하지 않습니다.',
    unreadable: (count: number) =>
      `이 기간의 판정 기록 중 ${n(count)}건을 읽지 못했습니다. 아래 숫자에는 들어 있지 않으며 합격으로도 불합격으로도 세지 않았습니다.`,
    /** 기본 7일만 보일 때, 그 앞의 날에서 읽지 못한 기록 */
    unreadableEarlier: (count: number) =>
      `최근 30일 가운데 이 기간보다 앞선 날의 판정 기록 ${n(count)}건을 읽지 못했습니다.`,
    share: (count: number, of: number) => {
      if (!of) return `${n(count)}장`;
      const ratio = count / of;
      const text =
        ratio > 0 && ratio < 0.001
          ? '0.1% 미만'
          : ratio > 0.999 && ratio < 1
            ? '99.9% 초과'
            : ratio.toLocaleString('ko-KR', { style: 'percent', maximumFractionDigits: 1 });
      return `${n(count)}장 · ${text}`;
    },
  },
  verdict: { pass: '합격', review: '확인 대기', fail: '불합격', category: '종류 분류 완료' },

  table: {
    caption: '허용 범위와 비교',
    metric: '항목',
    trend: '날마다',
    value: '값',
    limit: '허용 범위',
    state: '상태',
  },
  metric: {
    reviewRate: '재검률',
    passToFailRate: '합격 → 불합격 변경률',
    brightness: '밝기 변화',
    sharpness: '선명도 변화',
    pixels: '사진 크기 변화',
  } satisfies Record<Metric, string>,
  help: {
    reviewRate: '처음에 재검으로 보낸 비율',
    passToFailRate: '모델이 합격으로 본 사진을 사람이 불합격으로 바꾼 비율',
    brightness: '학습 사진 평균과의 차이',
    sharpness: '학습 사진 평균과의 차이',
    pixels: '학습 사진 평균과의 차이',
  } satisfies Record<Metric, string>,
  overall: '기간 전체',
  fraction: (part: number, total: number) => `${n(total)}장 중 ${n(part)}장`,
  missing: (days: number) => `검사한 날 중 ${num(days)}일은 자료 부족`,
  peak: (day: string) => `가장 높은 날 · ${day}`,
  noValue: '—',
  limit: (p: string) => `${p} 이하`,
  state: {
    ok: '정상 범위',
    out: (days: number) => `벗어남 · ${num(days)}일`,
    unknown: '아직 알 수 없음',
    closed: '적용하지 않음',
  },
  closed: (days: number, all: boolean) =>
    all ? '자동 합격 보류 중' : `자동 합격을 보류한 ${num(days)}일은 적용하지 않음`,
  closedNote:
    '재검률에는 자동 합격을 보류해 보낸 사진과 이후 확정한 사진도 들어갑니다. 자동 합격을 보류한 날에는 합격 후보를 모두 사람이 확인하므로 허용 범위를 적용하지 않습니다.',
  unknownWhy: {
    reviewRate: '재검률을 계산할 수 있는 날이 없습니다.',
    passToFailRate: '모델이 합격으로 본 사진을 사람이 다시 확인한 기록이 아직 없습니다.',
    noPass: `자동으로 합격한 사진이 없습니다. ${HELD_ELSEWHERE}`,
    someHeld: `자동으로 합격한 사진을 다시 확인한 기록이 없습니다. ${HELD_ELSEWHERE}`,
    input: '학습 사진의 기준값이 없거나 사진 특성을 재지 못했습니다.',
  },
  rateSummary: (name: string, days: number, value: string, limit: string) =>
    `${name}, 최근 ${num(days)}일 ${value}, 허용 ${limit} 이하`,
  overturned: (reviewed: number, count: number) =>
    reviewed
      ? `사람이 확인한 ${n(reviewed)}장 중 모델의 합격·불합격 판정을 뒤집은 사진은 ${n(count)}장입니다.`
      : '이 기간에는 합격·불합격 변경을 집계할 수 있는 기록이 없습니다.',
  /** 보류한 날이 있을 때 뒤집은 장수 옆에 둔다. 운영 추이의 놓쳤을 불량과 다른 수임을 알린다. */
  heldElsewhere: HELD_ELSEWHERE,
  directions: (pf: number, fp: number) => `(합격 → 불합격 ${n(pf)}장 · 불합격 → 합격 ${n(fp)}장)`,
  overturnedNote: '재검으로 온 사진을 확정한 것은 뒤집은 것으로 세지 않습니다.',
  inputs: '사진 특성',
  inputsNote: '밝기 · 선명도 · 크기',

  alerts: {
    title: '알림',
    empty: (days: number) => `최근 ${num(days)}일 동안 허용 범위를 벗어난 날이 없습니다.`,
    line: (metric: string, value: string, limit: string) =>
      `${metric} ${value} · 허용 ${limit} 이하`,
    photos: (count: number) => `근거 사진 ${n(count)}장`,
    noPhotos: '근거 사진이 없습니다.',
    alt: (i: number) => `근거 사진 ${i}`,
    notKept: '원본을 보관하지 않은 사진',
    prev: '이전',
    next: '다음',
    range: (a: number, b: number, total: number) => `${num(a)}–${num(b)} / ${n(total)}장`,
    showAll: (count: number) => `알림 모두 보기 (${n(count)}건)`,
    showFewer: '최근 5건만 보기',
  },

  empty: {
    noModel: {
      title: '운영 모델이 아직 없습니다',
      body: '결과 확인에서 검증을 마친 모델을 운영 모델로 지정하고 검사하면 그날부터 검사량과 판정이 쌓입니다.',
      action: '결과 확인으로',
    },
    /** 이전 모델이 판정한 사진 수를 아직 모르므로 기록이 없다고 하지 않는다. */
    noneByModel: '현재 운영 모델이 최근 30일 동안 판정한 사진이 없습니다',
    /** 읽지 못한 기록이 있으면 검사하지 않았다고도, 판정한 사진이 없다고도 하지 않는다. */
    unread: '최근 30일의 검사 기록을 모두 확인하지 못했습니다',
    unreadCount: (count: number) =>
      `최근 30일의 판정 기록 중 ${n(count)}건을 읽지 못했습니다. 합격으로도 불합격으로도 세지 않았습니다.`,
    noRecords: {
      title: '최근 30일 동안 검사한 기록이 없습니다',
      body: '운영 모델로 검사하면, 그날부터 검사량과 판정이 여기에 날마다 쌓입니다. 허용 범위는 지금 정해 둘 수 있습니다.',
    },
  },

  settings: {
    summary: '허용 범위',
    note: (r: string, p: string, i: string) => `재검률 ${r} · 합격 → 불합격 ${p} · 사진 특성 ${i}`,
    lead: '하루 값이 이 값을 넘으면 그날을 벗어남으로 표시합니다.',
    fields: {
      reviewRate: '재검률',
      passToFailRate: '합격 → 불합격 변경률',
      inputRelativeChange: '사진 특성 변화',
    },
    hints: {
      reviewRate: '기본 20%',
      passToFailRate: '기본 2%',
      inputRelativeChange: '기본 25%. 밝기·선명도·크기에 같이 씁니다.',
    },
    save: '허용 범위 저장',
    saving: '저장 중…',
    saved: (time: string) => `저장됨 · ${time}`,
    dirty: '저장하지 않은 변경이 있습니다.',
    conflict:
      '다른 곳에서 허용 범위를 바꿨습니다. 입력한 값은 유지했습니다. 최신 값과 비교한 뒤 저장하십시오.',
    latest: '최신 값',
    compare: '최신 값과 비교했습니다',
    discard: '저장한 값으로 되돌리기',
    refreshing: '최신 허용 범위를 확인하고 있습니다.',
    stale: '새로 불러오지 못해 마지막으로 확인한 검사 기록을 표시합니다.',
    readOnly: '허용 범위는 프로젝트 담당자가 바꿉니다.',
  },
} as const;

/** 분류한 종류와 합격·불합격 코드는 문자열이 같아도 별개입니다. */
export function fieldVerdict(
  value: string | null | undefined,
  sorting: boolean | null = false,
): string {
  if (value == null) return '판정 없음';
  if (sorting) return `분류 · ${value}`;
  if (sorting == null) return value;
  switch (value) {
    case 'OK':
      return '합격';
    case 'NG':
      return '불합격';
    case 'REVIEW':
      return '재검';
    case 'unknown':
      return '판정 없음';
    default:
      return value;
  }
}

export const field = {
  title: '현장에서 배운 것',
  back: '운영 모델',
  lead: '판정한 사진을 이름표 후보로 보내고 다시 학습할 때를 확인합니다.',
  entry: '현장에서 배운 것',

  summary: {
    title: '이름표 후보로 보낸 사진',
    trial: operation.trial.tag,
    trialScope: (count: number) =>
      `비운영 검사 후보 ${n(count)}장 · 현장 후보와 재학습 권장 기준에서 제외했습니다.`,
    trialConfirmed: '이름표를 확인한 시험 사진',
    originUnknown: '검사 출처 확인 불가',
    unverified: (count: number) =>
      `검사 출처를 확인할 수 없는 사진 ${n(count)}장은 집계에서 제외했습니다.`,
    basis:
      '사람의 판정과 모델의 원래 판정 또는 분류 결과를 비교합니다. 재검으로 보류하기 전의 값을 쓰며 사진마다 마지막 제안만 셉니다.',
    since: (when: string) => `운영 모델을 학습한 ${when} 이후`,
    sinceAll: '지금까지',
    scope: (count: number) => `현장 후보 ${n(count)}장`,
    confirmed: '이름표를 확인한 현장 사진',
    disagree: '사람과 모델의 판정이 다름',
    agree: '판정이 같음',
    unknown: (count: number) =>
      `사람이나 모델의 판정 기록이 부족해 ${n(count)}장은 비교하지 못했습니다.`,
    byDecision: '후보로 보낸 사진의 판정',
    count: (count: number) => `${n(count)}장`,
    empty:
      '아직 이름표 후보로 보낸 현장 사진이 없습니다. 아래 ‘판정한 사진 보내기’에서 보내면 여기에 모입니다.',
  },

  retrain: {
    title: '다시 학습할 것을 권장합니다',
    ten: '이름표를 확인한 현장 사진이 10장 이상입니다. 이 사진을 넣어 다시 학습하면 현장 조건을 배운 모델을 만들 수 있습니다.',
    some: '새로 이름표를 확인한 현장 사진이 있습니다. 이 사진을 넣어 다시 학습할 수 있습니다.',
    action: '다시 학습하기',
  },

  driftCard: {
    title: '변화 감지',
    lead: '운영 모델의 현장 판정이 평소와 달라졌는지 날마다 봅니다.',
    open: '변화 감지 보기',
  },

  send: {
    summary: '판정한 사진 보내기',
    note: '이름표 후보 · 평가 사진',
    lead: '사람이 판정한 사진을 이름표 후보로 보내거나, 모델을 비교할 평가 사진으로 모읍니다. 후보는 이름표를 확인한 뒤에 학습에 씁니다.',
    photo: '사람이 판정한 사진',
    pick: '사진 선택',
    changed: (name: string) =>
      `판정이 바뀐 ‘${name}’ 사진을 평가 목록에서 뺐습니다. 최신 판정을 확인하고 다시 담으십시오.`,
    none: '이 목록에는 사람이 판정한 사진이 없습니다.',
    option: (name: string, verdict: string, trial: boolean) =>
      `${trial ? operation.trial.tag + ' · ' : ''}${name} · ${verdict}`,
    choice: (verdict: string, trial: boolean, number: string, name: string) =>
      `${trial ? operation.trial.tag + ' · ' : ''}${verdict} · ${number} · ${name}`,
    selection: (run: string, photo: string) => `검사 번호 ${run} · No. ${photo}`,
    trialHold: '비운영 검사에서 고른 사진이 있습니다. 현장 판정이나 출하 근거로 사용하지 마십시오.',
    sorting: '종류만 분류한 사진은 합격·불합격 비교에 쓸 수 없습니다.',
    first: '처음 목록',
    more: '다음 목록',
    toCandidate: '이름표 후보로 보내기',
    toHoldout: '평가 목록에 담기',
    fixed: '사진을 더 담을 수 없습니다.',
    reserved: '이미 고정한 평가 사진입니다. 학습에 쓸 수 없으므로 다른 사진을 선택하십시오.',
    reservedTag: '평가 사진',
    training:
      '이미 프로젝트에 있거나 학습 자료에 포함된 사진입니다. 평가 목록에는 다른 사진을 담으십시오.',
    trainingTag: '평가 고정 불가',
    listed: '평가 목록에 담은 사진입니다. 이름표 후보로 보내려면 먼저 목록에서 빼십시오.',
    closedTag: '처리 불가로 마감',
    closed:
      '처리하지 못해 불합격으로 마감한 사진은 이름표 후보나 평가 사진으로 쓸 수 없습니다. 다시 촬영한 사진을 사용하십시오.',
    unavailable: '원본과 대조할 수 없는 사진입니다. 다른 사진을 선택하십시오.',
    flagRequired: '검토 대상으로 표시해야 보낼 수 있습니다',
    flagSorting: '종류만 분류한 사진입니다. 검토 대상으로 표시한 뒤 이름표를 확인하십시오.',
    flagged: '검토 대상으로 표시하고 보내기',
    sent: (verdict: string, who: string, pending: boolean | undefined) =>
      pending == null
        ? `판정 이력을 보냈습니다. ‘사진과 이름표’에서 검토할 제안이 있는지 확인하십시오. 판정: ${verdict} · 판정한 사람: ${who}`
        : pending
          ? `이름표 후보로 보냈습니다. 제안한 판정: ${verdict} · 판정한 사람: ${who}`
          : `기존 이름표와 주석을 유지하고 판정 이력만 보관했습니다. 새로 검토할 제안이 없습니다. 판정: ${verdict} · 판정한 사람: ${who}`,
    lineUser: '현장 사용자',
    unknownWho: '기록 없음',
    source: '원래 검사 보기',
    destination: (pending: boolean | undefined) =>
      pending == null ? '사진과 이름표' : pending ? '이름표 검토' : '기존 이름표 보기',
    held: (count: number) => `평가 목록 ${n(count)}장`,
    remove: '빼기',
    removeAria: (name: string) => `${name} 평가 목록에서 빼기`,
    freeze: '평가 사진으로 고정',
    freezeTitle: (count: number) => `${n(count)}장을 평가 사진으로 고정합니다`,
    freezeBody: '고정한 뒤에는 사진을 추가하거나 학습에 쓸 수 없습니다.',
    freezeConfirm: '고정',
    cancel: '취소',
    frozen: (count: number) => `평가 사진 ${n(count)}장을 고정했습니다.`,
    limit: '평가 목록에는 500장까지 담습니다.',
  },

  review: {
    summary: '제안된 이름표 검토',
    note: '후보 사진의 이름표 확정',
    proposed: (verdict: string) => `제안한 판정: ${verdict}`,
    label: '확정할 이름표',
    pick: '이름표 선택',
    accept: '제안 채택',
    zoom: '크게 보기',
    dismiss: '안내 닫기',
    saveError: (name: string, message: string) => `‘${name}’ · ${message}`,
    reject: '제안 제외',
    prev: '이전 제안',
    next: '다음 제안',
    position: (a: number, b: number) => `${num(a)} / ${b}`,
    empty:
      '이 목록에는 확인할 이름표 후보가 없습니다. 판정한 사진을 이름표 후보로 보내면 여기에 나타납니다.',
    first: '처음 목록',
    more: '다음 목록',
    keys: [
      ['A / R / E', '제안 채택 / 제외 / 이름표 고르기'],
      ['N / P', '다음 / 이전 제안'],
    ] as [string, string][],
  },

  compare: {
    summary: '고정한 사진으로 모델 비교',
    note: '운영 모델은 사람이 지정합니다',
    lead: '두 모델을 같은 평가 사진으로 검사합니다. 비교만으로는 운영 모델이 바뀌지 않습니다.',
    model: '비교할 모델',
    pick: '모델 선택',
    run: '비교하기',
    running: '비교 중…',
    frozen: (count: number) => `고정한 평가 사진 ${n(count)}장`,
    fixedAt: (when: string) => `${when}에 고정`,
    /** 합격으로 고정한 뒤 사람이 불합격으로 판정한 사진. 위의 합격·불합격 수가 고정할 때와 다른 이유다. */
    changed: (count: number) =>
      `고정한 뒤 불합격으로 바뀐 사진 ${n(count)}장은 불합격으로 비교합니다.`,
    notFrozen:
      '위의 ‘판정한 사진 보내기’에서 평가 사진을 먼저 고정하십시오. 그 뒤에 학습한 모델을 비교할 수 있습니다.',
    noActive: '비교할 기준이 되는 운영 모델이 없습니다. 모델 목록에서 먼저 지정하십시오.',
    noRecord:
      '고정한 사진 가운데 출처나 종류를 확인할 수 없는 사진이 있어 비교할 수 없습니다. 원래 검사 기록을 확인하십시오.',
    waiting: {
      title: (count: number) => `재검이거나 확인을 기다리는 평가 사진 ${n(count)}장`,
      body: '아래 사진을 모두 합격 또는 불합격으로 확정할 때까지 모델을 비교할 수 없습니다.',
      line: '라인 판정',
      noName: '이름 없는 사진',
      number: (decision: string) => `판정 번호 ${decision}`,
      open: (name: string) => `${name} 확인`,
      more: (count: number) =>
        `그 밖에 ${n(count)}장이 더 있습니다. 위의 사진을 확정하면 이어서 표시합니다.`,
    },
    unavailable: (count: number) =>
      `고정한 원본 ${n(count)}장을 확인할 수 없어 비교를 중단했습니다. 관리자에게 원본을 복구해 달라고 요청한 뒤 다시 확인하십시오.`,
    checkAgain: '고정한 원본 다시 확인',
    noManifest:
      '운영 모델에 학습 자료 기록이 없어 같은 기준으로 비교할 수 없습니다. 모델 목록에서 학습 자료 기록이 있는 모델을 지정하십시오.',
    none: '평가 사진을 고정한 뒤 학습한 모델이 없습니다. 고정한 사진은 학습에 쓰지 않습니다.',
    train: '학습 화면으로',
    models: '모델 목록으로',
    trial: operation.trial.count,
    needsTest: '검증 결과만 있는 후보입니다. 따로 둔 시험 사진으로 평가한 뒤 비교할 수 있습니다.',
    owner: '시험 사진 사용은 운영 권한이 있는 프로젝트 소유자 또는 관리자에게 요청하십시오.',
    testOption: '시험 기록 없음',
    test: '시험 사진 사용 검토…',
    testBody: (name: string, count: number) =>
      `‘${name}’ 모델을 따로 둔 시험 사진 ${n(count)}장으로 평가합니다. 운영 모델은 바뀌지 않습니다.`,
    testConfirm: '시험 사진으로 평가',
    testing: '시험 사진으로 평가 중…',
    tested: '시험 결과를 기록했습니다. 이제 고정한 사진으로 비교할 수 있습니다.',
    unreported:
      '시험 결과가 기록되지 않았습니다. 모델 목록에서 학습 상태와 시험 사진 수를 확인하십시오.',
    noEligible: '비교할 수 있는 모델이 없습니다. 학습 자료 기록과 시험 결과를 확인하십시오.',
    result: (total: number, current: number, candidate: number) =>
      `평가 사진 ${n(total)}장 중 운영 모델은 ${n(current)}장, 새 모델은 ${n(candidate)}장을 맞혔습니다.`,
    caption: '고정한 사진의 판정 비교',
    modelTitle: '모델',
    current: '운영 모델',
    candidate: '새 모델',
    misses: '놓친 불량',
    held: '그중 재검으로 보류',
    falseRejects: '과검출',
    reviews: '재검',
    incomplete: '판정 불가',
    measured: (count: number, total: number) => `${n(total)}장 중 ${n(count)}장`,
    noDefects: '불량 없음',
    noGoods: '양품 없음',
    notApplicable: '해당 없음',
    notMeasured: '미측정',
    missing: '판정 정보를 확인할 수 없습니다. 다시 비교하십시오.',
    partial:
      '판정하지 못한 사진은 집계에서 제외했습니다. 두 모델 모두 평가를 마친 뒤 지정할 수 있습니다.',
    why: '놓친 불량은 모델이 합격으로 본 불량입니다. 이 중 보류한 사진도 재검에 포함합니다. 재검은 맞힌 수에서 뺍니다.',
    basis:
      '각 모델을 학습할 때의 검사 영역과 기준으로 비교합니다. 직접 고른 사진의 결과이므로 현장 전체의 불량 누락률을 추정할 수 없습니다.',
    photos: (total: number) => `사진별 결과 ${n(total)}장`,
    openPhoto: (name: string) => `고정한 사진 크게 보기 · ${name}`,
    openHelp:
      '사진 이름을 누르면 고정한 사진 위에서 사람과 두 모델의 판정을 함께 확인할 수 있습니다.',
    photo: '평가 사진',
    missedAdvice:
      '새 모델이 불량을 놓쳤습니다. 지정하기 전에 해당 사진과 재검 여부를 확인하십시오.',
    noName: (index: number) => `평가 사진 ${n(index)}`,
    truth: '사람의 판정',
    heldVerdict: (value: string, routed: string) => `${value} → ${routed}`,
    page: (a: number, b: number, total: number) => `${n(a)}–${n(b)} / ${n(total)}장`,
    next: '다음 사진 목록',
    previous: '이전 사진 목록',
    activate: '운영 모델로 지정…',
    activated: '운영 모델을 지정했습니다.',
  },
} as const;
