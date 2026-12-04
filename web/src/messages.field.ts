/**
 * 현장에서 배운 것 · 변화 감지 화면의 문구. 어조와 용어는 messages.ts 머리의 용어집을 따른다.
 * 날짜는 domain/drift.ts의 dayLabel로 이 컴퓨터 시간대의 월·일로 쓴다. 시간대 이름은 쓰지 않는다.
 */
import type { Metric, MetricState } from './domain/drift';

const n = (v: number) => v.toLocaleString('ko-KR');

export const drift = {
  title: '변화 감지',
  back: '현장에서 배운 것',
  backResult: '확인하고 쓰기',
  lead: '사용 중인 모델의 현장 검사에서 판정이 평소와 달라졌는지 날마다 봅니다.',
  period: '기간',
  periods: { 7: '최근 7일', 30: '최근 30일' } as Record<number, string>,

  headline: {
    out: (count: number) => `허용 범위를 벗어난 항목이 ${count}개 있습니다`,
    ok: '모든 항목이 허용 범위 안에 있습니다',
    unknown: '아직 판단할 기록이 부족합니다',
  } satisfies Record<MetricState, unknown>,
  headlineNote: {
    out: '아래 알림에서 그날의 근거 사진을 확인하십시오.',
    ok: '재검률과 합격 → 불합격 변경률이 날마다 허용 범위 안이었습니다.',
    unknown: '사람이 확인한 검사가 쌓이면 판단합니다.',
  } satisfies Record<MetricState, string>,

  volume: {
    title: '검사량과 판정',
    total: (count: number) => `${n(count)}장 검사`,
    perDay: (avg: number) => `하루 평균 ${n(Math.round(avg))}장`,
    busiest: (day: string, count: number) => `가장 많은 날 ${day} · ${n(count)}장`,
    summary: (days: number, count: number, pass: number, review: number, fail: number) =>
      `최근 ${days}일 검사 ${n(count)}장. 합격 ${n(pass)}장, 재검 ${n(review)}장, 불합격 ${n(fail)}장.`,
    share: (count: number, of: number) =>
      `${n(count)}장 · ${of ? Math.round((count / of) * 100) : 0}%`,
  },
  verdict: { pass: '합격', review: '재검', fail: '불합격' },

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
    reviewRate: '모델이 재검으로 넘긴 사진의 비율',
    passToFailRate: '모델이 합격으로 본 사진을 사람이 불합격으로 바꾼 비율',
    brightness: '학습 사진 평균과의 차이',
    sharpness: '학습 사진 평균과의 차이',
    pixels: '학습 사진 평균과의 차이',
  } satisfies Record<Metric, string>,
  overall: '기간 전체',
  peak: (day: string) => `가장 높은 날 · ${day}`,
  noValue: '—',
  limit: (p: string) => `${p} 이하`,
  state: {
    ok: '정상 범위',
    out: (days: number) => `벗어남 · ${days}일`,
    unknown: '아직 알 수 없음',
  },
  unknownWhy: {
    reviewRate: '모델 판정이 기록된 검사가 없습니다.',
    passToFailRate: '사람이 확인한 합격 판정이 아직 없습니다.',
    input: '학습 사진의 기준값이 없거나 사진 특성을 재지 못했습니다.',
  },
  rateSummary: (name: string, days: number, value: string, limit: string) =>
    `${name}, 최근 ${days}일 ${value}, 허용 ${limit} 이하`,
  overturned: (reviewed: number, count: number) =>
    reviewed
      ? `사람이 확인한 ${n(reviewed)}장 중 ${n(count)}장의 판정을 바꿨습니다.`
      : '이 기간에 사람이 확인한 검사가 없습니다.',
  directions: (pf: number, fp: number) => `합격 → 불합격 ${n(pf)}장 · 불합격 → 합격 ${n(fp)}장`,
  inputs: '사진 특성',
  inputsNote: '밝기 · 선명도 · 크기',

  alerts: {
    title: '알림',
    lead: '허용 범위를 벗어난 날과 그 근거가 된 사진입니다.',
    empty: (days: number) =>
      `최근 ${days}일 동안 허용 범위를 벗어난 날이 없습니다. 벗어나는 날이 생기면 그날의 근거 사진과 함께 여기에 표시됩니다.`,
    line: (metric: string, value: string, limit: string) =>
      `${metric} ${value} · 허용 ${limit} 이하`,
    photos: (count: number) => `근거 사진 ${n(count)}장`,
    noPhotos: '근거 사진이 없습니다.',
    alt: (i: number) => `근거 사진 ${i}`,
    notKept: '원본을 보관하지 않은 사진',
    prev: '이전',
    next: '다음',
    range: (a: number, b: number, total: number) => `${a}–${b} / ${n(total)}장`,
    showAll: (count: number) => `알림 모두 보기 (${n(count)}건)`,
    showFewer: '최근 5건만 보기',
  },

  empty: {
    noModel: {
      title: '사용할 모델이 아직 없습니다',
      body: '확인하고 쓰기에서 사용할 모델을 지정하고 검사하면, 그날부터 검사량과 판정이 여기에 날마다 쌓입니다.',
      action: '확인하고 쓰기로',
    },
    noRecords: {
      title: '최근 30일 동안 검사한 기록이 없습니다',
      body: '사용 중인 모델로 폴더나 생산 라인에서 검사하면, 그날부터 검사량과 판정이 여기에 날마다 쌓입니다. 허용 범위는 지금 정해 둘 수 있습니다.',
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
    readOnly: '허용 범위는 프로젝트 담당자가 바꿉니다.',
  },
} as const;

export const field = {
  title: '현장에서 배운 것',
  back: '확인하고 쓰기',
  lead: '현장 검사에서 사람이 판정한 사진을 이름표 후보로 보내고, 다시 학습할 때를 알려 줍니다.',
  entry: '현장에서 배운 것',

  summary: {
    title: '현장 사진으로 확인한 것',
    since: (when: string) => `${when}에 사용할 모델을 지정한 뒤`,
    sinceAll: '지금까지',
    confirmed: '이름표를 확인한 현장 사진',
    disagree: '사람과 모델의 판정이 다름',
    agree: '판정이 같음',
    unknown: (count: number) => `비교할 수 없는 사진 ${n(count)}장은 세지 않았습니다.`,
    byDecision: '후보로 보낸 사진의 판정',
    count: (count: number) => `${n(count)}장`,
    empty:
      '아직 이름표 후보로 보낸 현장 사진이 없습니다. 아래 ‘판정한 사진 보내기’에서 보내면 여기에 모입니다.',
  },
  verdicts: { OK: '합격', NG: '불합격', REVIEW: '재검', unknown: '판정 없음' } as Record<
    string,
    string
  >,

  retrain: {
    title: '다시 학습을 권합니다',
    ten: '이름표를 확인한 현장 사진이 10장을 넘었습니다. 이 사진을 넣어 다시 학습하면 현장 조건을 배운 모델을 만들 수 있습니다.',
    some: '새로 이름표를 확인한 현장 사진이 있습니다. 이 사진을 넣어 다시 학습할 수 있습니다.',
    action: '다시 학습하기',
  },

  driftCard: {
    title: '변화 감지',
    lead: '사용 중인 모델의 현장 판정이 평소와 달라졌는지 날마다 봅니다.',
    open: '변화 감지 보기',
  },

  send: {
    summary: '판정한 사진 보내기',
    note: '이름표 후보 · 평가 사진',
    lead: '사람이 판정한 현장 사진을 이름표 후보로 보내거나, 모델을 비교할 평가 사진으로 모읍니다. 후보는 이름표를 확인한 뒤에 학습에 씁니다.',
    photo: '사람이 판정한 사진',
    pick: '사진 선택',
    none: '이 목록에는 사람이 판정한 사진이 없습니다.',
    option: (name: string, verdict: string) => `${name} · ${verdict}`,
    first: '처음 목록',
    more: '다음 목록',
    toCandidate: '이름표 후보로 보내기',
    toHoldout: '평가 목록에 담기',
    flagged: '검토 대상으로 표시하고 보내기',
    sent: (verdict: string, who: string) =>
      `이름표 후보로 보냈습니다. 제안한 판정: ${verdict} · 판정한 사람: ${who}`,
    lineUser: '현장 사용자',
    unknownWho: '기록 없음',
    source: '원래 검사 보기',
    review: '이름표 검토',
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
    note: '현장 후보의 이름표 확정',
    proposed: (verdict: string) => `제안한 판정: ${verdict}`,
    label: '확정할 이름표',
    pick: '이름표 선택',
    accept: '제안 채택',
    reject: '제안 제외',
    prev: '이전 제안',
    next: '다음 제안',
    position: (a: number, b: number) => `${a} / ${b}`,
    empty:
      '이 목록에는 확인할 현장 후보가 없습니다. 판정한 사진을 이름표 후보로 보내면 여기에 나타납니다.',
    first: '처음 목록',
    more: '다음 목록',
    keys: [
      ['A / R / E', '제안 채택 / 제외 / 이름표 고르기'],
      ['N / P', '다음 / 이전 제안'],
    ] as [string, string][],
  },

  compare: {
    summary: '고정한 사진으로 모델 비교',
    note: '사용할 모델은 사람이 지정합니다',
    lead: '두 모델을 같은 평가 사진으로 검사합니다. 비교만으로는 사용할 모델이 바뀌지 않습니다.',
    model: '비교할 모델',
    pick: '모델 선택',
    run: '비교하기',
    running: '비교 중…',
    none: '비교할 새 모델이 없습니다. 현장 사진을 넣어 다시 학습하면 여기에서 고를 수 있습니다.',
    result: (total: number, current: number, candidate: number) =>
      `평가 사진 ${n(total)}장 중 사용 중인 모델은 ${n(current)}장, 새 모델은 ${n(candidate)}장을 맞혔습니다.`,
    activate: '사용할 모델로 지정',
    activated: '사용할 모델을 지정했습니다.',
  },
} as const;
