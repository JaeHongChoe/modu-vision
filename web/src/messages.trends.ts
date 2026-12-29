import { num } from './domain/num';
import { designatedModel, type OperatingModel } from './messages.designated';
/**
 * 운영 추이(일별 수율·재검률, 불량 종류, 자동 합격 보류 기간의 모델 판단 대조)와 결정 기록 검색의 문구.
 * 용어는 messages.ts의 용어집을 따른다: 재검(사람에게 보낸 사진), 놓친 불량, 불량 종류, 운영 모델.
 *
 * 보류 기간의 대조는 기록이다. 자동 합격 기준을 바꾸라거나 바꿀 수 있다는 문장을 쓰지 않는다.
 * 놓쳤을 불량을 먼저, 사람이 확인한 장수를 그다음에 적는다. "절감", "줄일 수 있습니다", "열어도" 같은 말은 쓰지 않는다.
 */

const n = (v: number) => v.toLocaleString('ko-KR');

export const trends = {
  title: '운영 추이',
  partial: {
    warning: (k: number) =>
      `전체 기간의 결정 기록 ${n(k)}건에서 시각·출처·판정 등을 확인하지 못했습니다. 이 기간의 수치가 달라질 수 있습니다. 현장 기록과 대조한 뒤 관리자에게 알리십시오.`,
    failed: (k: number) => `이 기간에 확인된 불합격 ${n(k)}장`,
    deleted: (k: number) => `이 기간의 미확정 기록 중 최소 ${n(k)}장은 삭제한 검사에 속합니다.`,
    show: '집계할 수 있는 기록만 보기',
    search: '읽지 못한 기록은 검색 결과에서 빠집니다.',
    detail:
      '아래 수치와 그림에는 읽지 못한 기록이 빠져 있습니다. 이를 근거로 자동 합격 기준을 변경하지 마십시오.',
    empty: '이 기간에 집계할 수 있는 기록이 없습니다',
    agreed: (k: number) => `집계된 기록 중 사람이 합격으로 확정한 사진 ${n(k)}장`,
    hold: '읽지 못한 기록이 있어 전체 대조 결과를 확인할 수 없습니다.',
  },
  method: '세는 방법',
  methodLines: [
    '운영 검사만 셉니다. 비운영 검사와 종류만 분류한 검사는 뺍니다. 삭제한 검사의 결정 기록은 포함합니다.',
    '판정 번호마다 마지막 판정만 셉니다. 같은 사진도 다시 검사하면 따로 셉니다.',
    '확정분 수율은 합격 ÷ (합격 + 불합격)입니다. 합격 후보가 확인을 기다리면 모두 불합격일 때부터 모두 합격일 때까지의 범위로 적고, 그림에는 낮은 값을 그립니다. 범위가 5%p보다 넓으면 표시하지 않습니다.',
    '재검률은 처음에 재검으로 보낸 장수 ÷ 전체 검사 장수입니다. 이후 확정한 사진도 포함합니다.',
  ],
  confirmed: (passed: number, failed: number) =>
    passed + failed
      ? `판정이 정해진 ${n(passed + failed)}장 중 합격 ${n(passed)}장`
      : '확정한 사진 없음',
  routed: (routed: number, total: number) => `전체 ${n(total)}장 중 ${n(routed)}장`,
  back: '운영 현황으로',
  period: '기간',
  periods: { 7: '7일', 30: '30일', 90: '90일', 365: '1년' } as Record<number, string>,
  zone: (zone: string) => `현장 시간대 ${zone} · 매일 0시 기준`,
  grain: {
    day: '날마다 묶었습니다.',
    week: '주마다(월요일 시작) 묶었습니다. 첫 주와 마지막 주에는 조회 기간에 해당하는 날만 포함합니다.',
  },
  loading: '운영 추이를 불러오는 중…',
  unavailable: '이 서버는 운영 추이를 제공하지 않습니다.',
  preparing: {
    title: '이전 결정 기록을 정리하고 있습니다',
    body: (counted: number, total: number) =>
      `${Math.min(99, Math.floor((counted / Math.max(1, total)) * 100))}%를 정리했습니다. 정리를 마치면 그림이 나타납니다. 검사와 판정은 그대로 진행됩니다.`,
  },
  empty: {
    title: '이 기간에 검사 기록이 없습니다',
    body: '운영 모델로 검사하면 여기에 결정 기록을 집계해 표시합니다.',
  },
  kpi: {
    total: '검사',
    yield: '확정분 수율',
    review: '재검률',
    failed: '불합격',
    pending: '확인 대기',
  },
  pendingShare: (share: string) => `확인 대기 ${share}`,
  waiting: (count: number) => `확인 대기 ${n(count)}장`,
  /** candidates: 수율의 범위에 넣은 합격 후보 (review_counts.rates) */
  yieldCaution: (share: string, decided: number, candidates: number) =>
    `확인 대기가 검사의 ${share}입니다. 확정분 수율은 ${
      candidates
        ? `확정된 사진 ${n(decided)}장과 확인을 기다리는 합격 후보 ${n(candidates)}장으로 계산한 범위이므로`
        : '확정된 사진만으로 계산하므로'
    } 라인의 양품 비율과 다를 수 있습니다.`,
  deletedPending: (k: number) =>
    `확인 대기 중 ${n(k)}장은 삭제한 검사의 기록입니다. 해당 검사에서 사진을 열거나 판정을 확정할 수 없습니다.`,
  volume: {
    title: '검사 장수와 판정',
    y: '검사 (장)',
    summary: (period: string, total: number, passed: number, pending: number, failed: number) =>
      `최근 ${period} 검사 ${n(total)}장: 합격 ${n(passed)}장, 확인 대기 ${n(pending)}장, 불합격 ${n(failed)}장.`,
  },
  series: { passed: '합격', pending: '확인 대기', failed: '불합격' },
  fixScale: '수율과 재검률의 세로축을 0~100%로 고정',
  zoomLabel: (from: string, to: string) => `${from}~${to} 구간 확대`,
  yieldChart: {
    title: '확정분 수율',
    y: '확정분 수율 (%)',
    unavailable: '확인 대기 사진을 확정하면 표시합니다.',
    summary: (period: string, value: string | null, low: string | null) =>
      value === null
        ? `최근 ${period} 확정분 수율은 확인 대기 사진을 확정하면 표시합니다.${low ? ` 가장 낮았던 때 ${low}.` : ''}`
        : `최근 ${period} 확정분 수율 ${value}.${low ? ` 가장 낮았던 때 ${low}.` : ''}`,
  },
  reviewChart: {
    title: '재검률',
    y: '재검률 (%)',
    summary: (period: string, value: string) => `최근 ${period} 재검률 ${value}.`,
  },
  x: { day: '날짜', week: '주 (시작일)' },
  openDay: 'Enter로 그날의 결정 기록을 엽니다.',
  openWeek: 'Enter로 그 주의 결정 기록을 엽니다.',
  tip: {
    routed: (routed: number) => `사람에게 보냄 ${n(routed)}장`,
    none: '검사 없음',
  },
  table: {
    show: '표로 보기',
    recordsScope: '결정 기록에는 같은 기간의 비운영 검사도 포함됩니다.',
    exportScope:
      '검색 중에는 위 기간과 검색 조건에 맞는 기록을 최신순으로 최대 200건씩 내려받습니다. 검색을 해제하면 조회한 기간의 결정 기록 전체를 표와 같은 순서로 최대 1,000건씩 내려받습니다.',
    caption: '기간별 검사와 판정',
    when: '날짜',
    week: '주별 집계 기간',
    total: '검사',
    passed: '합격',
    failed: '불합격',
    pending: '확인 대기',
    routed: '사람에게 보냄',
    yield: '확정분 수율',
    review: '재검률',
    open: '기록',
    openRow: '기록 보기',
  },
  pareto: {
    title: '불량 종류',
    lead: '불합격 사진을 모델이 표시한 불량 종류별로 셉니다. 한 사진에 종류가 둘이면 각각 한 번씩 셉니다. 비율은 종류별 장수의 합을 기준으로 계산합니다.',
    empty: '이 기간에 불합격이 없습니다.',
    chart: '불량 종류 Pareto 그림',
    summary: (top: string, share: string, k: number, kShare: string) =>
      `가장 많은 종류는 ${top}(${share})입니다. 상위 ${num(k)}개 종류가 ${kShare}를 차지합니다.`,
    y: '장수 (장)',
    y2: '누적 (%)',
    untyped: '종류 없음',
    untypedNote:
      '종류 없음은 모델이 불량 종류를 남기지 않은 불합격입니다. 모델이 합격으로 본 사진을 사람이 불합격으로 확정한 경우가 여기에 들어갑니다.',
    other: (k: number) => `기타 (${k}종)`,
    vital: (k: number, share: string) =>
      `누적 80%에 닿는 상위 ${num(k)}개 종류(${share})를 진하게 표시했습니다.`,
    open: 'Enter로 이 종류의 불합격 기록을 엽니다. 기타 막대에서는 접은 종류를 표에 펼칩니다.',
    expand: (k: number) => `기타 ${n(k)}종 펼치기`,
    collapse: (k: number) => `기타 ${n(k)}종 접기`,
    folded: '기타는 여러 종류를 합친 막대입니다. 표에서 각 종류의 순위와 누적 비율을 확인하십시오.',
    foldedVital: (k: number, share: string) =>
      `누적 80%에 닿는 상위 ${num(k)}개 종류가 전체의 ${share}를 차지합니다.`,
    tip: (count: number, share: string, cumulative: string) => [
      `${n(count)}장 (${share})`,
      `누적 ${cumulative}`,
    ],
    table: {
      caption: '불량 종류별 불합격',
      type: '불량 종류',
      count: '장수',
      share: '비율',
      cumulative: '누적',
    },
    photos: (k: number) => `불합격 사진 ${n(k)}장`,
  },
  hold: {
    title: '자동 합격 보류 기간의 모델 판단 대조',
    lead: '현재 운영 모델이 자동 합격 보류 중에 합격으로 판단한 사진을 사람이 확정한 결과와 대조합니다. 표본 확인으로 다시 본 사진은 제외합니다.',
    policy:
      '이 대조는 판정 기록입니다. 자동 합격 기준을 바꾸지 않으며, 기준을 완화하는 근거가 되지 않습니다. 현재 적용 중인 기준과 예외 기록은 운영 현황에서 확인하십시오.',
    policyLink: '자동 합격 기준 보기',
    noOperating: '운영 모델을 지정하면 그 모델의 판단을 대조합니다.',
    none: (period: string, model?: OperatingModel | null) =>
      `최근 ${period} 동안 자동 합격을 보류한 상태에서 ${designatedModel.name(model)}이 합격으로 판단한 사진이 없습니다.${designatedModel.scope(model)}`,
    headline: {
      missed: (k: number) => `모델 판단대로였다면 놓쳤을 불량 ${n(k)}장`,
      agreed: (k: number) => `사람이 확정한 ${n(k)}장 중 불합격 0장`,
      open: '아직 사람이 확정한 사진이 없습니다',
    },
    headlineNote: {
      missed: '사람이 불합격으로 확정했습니다. 결정 기록과 남아 있는 사진을 확인하십시오.',
      agreed: '확인 대기 중인 사진은 대조 결과에 포함되지 않습니다.',
      open: '사람이 확정한 사진만 대조합니다.',
    },
    held: '모델이 합격으로 판단해 사람에게 보낸 사진',
    confirmedFail: '사람이 불합격으로 확정',
    confirmedPass: '사람이 합격으로 확정',
    open: '확인 대기',
    count: (k: number) => `${n(k)}장`,
    unknown: (k: number) => `모델 판단이 기록되지 않은 이전 재검 ${n(k)}장은 대조에서 뺐습니다.`,
    sinceMiss: (day: string, days: number) =>
      `마지막으로 놓쳤을 불량이 나온 날: ${day}` + (days > 0 ? ` (${n(days)}일 전)` : ''),
    sinceStart: (day: string, days: number) =>
      `현재 운영 모델의 보류 중 첫 판단일은 ${day}입니다.` +
      (days > 0 ? ` 첫 판단 이후 ${n(days)}일이 지났습니다.` : ''),
    noBasis: '이 기간에 대조할 수 있는 기록이 없습니다.',
    photoFailed: '사진을 열 수 없습니다.',
    retryPhoto: '사진 다시 읽기',
    before: '조회 기간 이전',
    checkDate: '보류 기록의 날짜를 확인할 수 없습니다. 검사 시각을 확인하십시오.',
    currentOnly: '현재 운영 모델 기록만 보기',
    thatDay: '그날의 불합격 기록 보기',
    thatDayAll: '다른 모델 포함해 그날의 결정 기록 보기',
    byModel: (id: string) => `현재 운영 모델 · 번호 ${id}`,
    filter: '보류 중 모델이 합격으로 판단한 사진',
    failOnly: '놓쳤을 불량',
    heldAll: '보류 중 판단 전체',
    idColumn: '판정 번호',
    showHash: '사진 해시 전체 보기',
    hashPrefix: '사진 해시 (앞 10자리)',
    wholeHash: '사진 해시 (SHA-256)',
    changed:
      '대조 조건에 맞는 기록을 확인하지 못했습니다. 운영 추이에서 기간과 운영 모델을 다시 확인하십시오.',
    allModels: '아래 결정 기록에는 같은 기간에 다른 모델로 검사한 사진도 나타날 수 있습니다.',
    misses: '모델 판단대로였다면 놓쳤을 불량',
    missAlt: (name: string) => `놓쳤을 불량 사진 ${name}`,
    notKept: '사진 없음',
    deleted: '검사 삭제됨',
    openMisses: '이 사진들의 결정 기록 보기',
    openHeld: '보류 중 판단한 사진의 결정 기록 보기',
  },
  overview: {
    title: '운영 추이',
    open: '운영 추이 보기',
    failed: '최근 14일의 운영 추이를 불러오지 못했습니다.',
    empty: '최근 14일에 검사 기록이 없습니다.',
    preparing: '이전 결정 기록을 정리하고 있습니다.',
    yield: '확정분 수율 (14일)',
    review: '재검률 (14일)',
    failedCount: '불합격 (14일)',
    pending: (count: number) => `현재 확인 대기 ${n(count)}장`,
    hold: {
      missed: (k: number) => `보류 기간 대조: 모델 판단대로였다면 놓쳤을 불량 ${n(k)}장`,
      agreed: (k: number) => `보류 기간 대조: 사람이 확정한 모델 합격 판단 ${n(k)}장 중 불합격 0장`,
    },
    yieldSpark: (value: string) => `최근 14일 날마다의 확정분 수율. 기간 전체 ${value}.`,
  },
} as const;

export const search = {
  title: '부품 번호·사진 이름 검색',
  label: '검색어',
  placeholder: '부품 번호 또는 사진 이름',
  waitForPeriod: '조회 기간을 확인한 뒤 검색할 수 있습니다.',
  tooLong: (limit: number) =>
    `검색어는 앞뒤 공백을 제외하고 ${limit}자까지 입력할 수 있습니다. 부품 번호는 앞부분을, 사진 이름은 구별되는 부분을 입력하십시오.`,
  fieldLabel: '찾을 곳',
  field: { any: '전체', part: '부품 번호', name: '사진 이름', decision: '결정 번호' } as const,
  submit: '검색',
  clear: '검색 해제',
  note: '부품 번호는 앞부분이 같으면, 사진 이름은 어디에든 들어 있으면 찾습니다. 결정 번호는 전체를 입력하십시오. 위의 기간을 함께 적용하며 새 기록부터 보입니다.',
  activeTitle: '검색 조건',
  active: {
    q: (q: string) => `검색어 "${q}"`,
    type: (t: string) => `불량 종류 ${t}`,
    untyped: '종류 없는 불합격',
    held: '보류 중 모델이 합격으로 판단한 사진',
    change: '한 번의 변경으로 합격이 바뀐 기록',
    verdict: (v: string) => `판정 ${v}`,
  },
  empty: '조건에 맞는 기록이 없습니다.',
  preparing: '이전 결정 기록을 정리하는 중입니다. 잠시 후 다시 검색하십시오.',
  failed: '검색하지 못했습니다.',
  partColumn: '부품 번호',
  noPart: '—',
  trial: '비운영 검사 · 현장 판정 아님',
} as const;
