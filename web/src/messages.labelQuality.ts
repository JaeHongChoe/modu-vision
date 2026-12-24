/**
 * 이름표 품질: 두 사람 확인의 독립 표시와 종류별 일치 점수, 반려 사유, 사람별 작업량, 화면 안 불량 정의서.
 * 어조와 용어는 messages.ts 머리의 용어집을 따른다 (불량 종류, 박스, 이름표, 불량 없음).
 * 사용자 이름·불량 종류 이름·파일 이름은 인자로만 받는다.
 */

import type { RejectReason, ReferenceKind } from './api/labelQuality';
import { num } from './domain/num';

const n = (v: number) => v.toLocaleString('ko-KR');

export const reasons: Record<RejectReason, { name: string; hint: string }> = {
  missed_defect: { name: '불량 누락', hint: '먼저 표시에 없는 불량이 있습니다.' },
  extra_label: { name: '불량이 아닌 곳 표시', hint: '불량이 아닌 곳을 불량으로 표시했습니다.' },
  wrong_class: { name: '불량 종류 다름', hint: '불량 종류를 잘못 골랐습니다.' },
  inaccurate_region: {
    name: '위치·크기 부정확',
    hint: '박스나 영역이 불량을 제대로 감싸지 않습니다.',
  },
  definition_mismatch: {
    name: '정의서 기준과 다름',
    hint: '불량 정의서의 판정 기준과 맞지 않습니다.',
  },
  unclear_photo: { name: '사진으로 판단 불가', hint: '초점·조명 문제로 판단할 수 없습니다.' },
  other: { name: '기타', hint: '의견에 내용을 적으십시오.' },
};

export const kinds: Record<ReferenceKind, { name: string; hint: string }> = {
  good: { name: '양품 예', hint: '이 종류로 보지 않는 사진' },
  defect: { name: '불량 예', hint: '이 종류로 판정하는 사진' },
  borderline: { name: '경계 예', hint: '판단이 갈리기 쉬운 사진과 판정' },
};

/** 사진 전체에 붙인 이름표는 양품이나 부품 종류일 수도 있다. */
export const labelKinds: typeof kinds = {
  defect: { name: '해당 예', hint: '이 이름표를 붙이는 사진' },
  good: { name: '다른 예', hint: '이 이름표를 붙이지 않는 사진' },
  borderline: kinds.borderline,
};

/** 이상 영역 프로젝트의 이름표 */
export const anomalyNames: Record<string, string> = { good: '양품', defect: '불량' };

export const check = {
  eyebrow: '두 사람 확인 · 독립 표시',
  title: '먼저 표시를 가리고 직접 표시',
  lead: '먼저 저장한 표시는 제출할 때까지 보이지 않습니다. 불량 정의서를 기준으로 직접 표시하고 제출하십시오.',
  leadLabel:
    '먼저 저장한 이름표는 제출할 때까지 보이지 않습니다. 불량 정의서를 기준으로 이름표를 고르고 제출하십시오.',
  unsupported:
    '이 과제는 독립 표시를 지원하지 않습니다. 사진을 보고 위에서 동의하거나 반려하십시오.',
  submit: '내 표시 제출',
  submitLabel: '내 이름표 제출',
  submitting: '제출 중…',
  confirmTitle: '표시를 제출하시겠습니까?',
  confirmBody: '제출하면 고칠 수 없습니다. 먼저 저장한 표시와 비교한 결과가 바로 나옵니다.',
  confirmEmpty: '표시한 불량이 없습니다. 이 사진을 불량 없음으로 제출합니다.',
  confirm: '제출',
  chooseLabel: '이 사진의 이름표',
  photoAlt: (name: string) => `확인할 사진 ${name}`,
  classLegend: '표시할 불량 종류',
  classKey: (i: number) => `숫자 ${i}`,
  marks: (count: number) => (count ? `내 표시 ${n(count)}개` : '아직 표시가 없습니다 (불량 없음)'),
  boxHelp:
    '사진 위를 끌어 박스를 그립니다. 박스를 눌러 고르고 끌어 옮기며, 모서리로 크기를 바꿉니다. Delete로 지우고 숫자 키로 종류를 바꿉니다.',
  regionHelp:
    '사진 위를 차례로 눌러 영역의 꼭짓점을 찍고, 첫 점을 누르거나 Enter로 닫습니다. Esc는 그리던 영역을 취소합니다. 영역을 눌러 고른 뒤 Delete로 지웁니다.',
  remove: '고른 표시 지우기',
  undo: '마지막 표시 지우기',
  zoom: '확대',
  zoomFit: '맞춤',
  zoomOriginal: '100%',
  firstReviewer: (who: string) => `첫 확인자 ${who}님`,
  maskFirst: (who: string) => `${who}님 표시 (주황색 영역)`,
  zoomLevel: (z: number) => `${z}배`,
  layers: '겹쳐 보기',
  layerFirst: (who: string) => `${who}님 표시 (점선)`,
  layerSecond: '내 표시 (실선)',
  noFirstMarks: '먼저 표시에 불량이 없습니다.',
  loadFailed: '확인할 사진을 불러오지 못했습니다.',
  claimLost: '맡은 시간이 지났습니다. 오늘에서 다시 맡으십시오.',
};

export const result = {
  title: '종류별 일치 점수',
  lead: (task: string, threshold: string) => {
    if (task === 'detection')
      return `같은 종류의 박스가 겹친 정도로 점수를 매깁니다. 짝이 없는 박스는 0점입니다. 기준 ${threshold}.`;
    if (task === 'segmentation')
      return `같은 종류로 칠한 영역에서 겹친 픽셀 수를 합친 픽셀 수로 나눕니다. 기준 ${threshold}.`;
    return `두 사람이 고른 이름표가 같으면 100%, 다르면 두 이름표 모두 0%입니다. 기준 ${threshold}.`;
  },
  overall: '사진 점수 (가장 낮은 종류)',
  labelColumn: '이름표',
  pixelCounts: '먼저 표시한 사람과 내가 칠한 픽셀 수',
  cls: '불량 종류',
  first: '먼저',
  second: '나',
  matched: '일치',
  score: '점수',
  ok: '기준 충족',
  below: '기준 미달',
  missedByFirst: (count: number) => `먼저 표시에 없음 ${n(count)}`,
  missedBySecond: (count: number) => `내 표시에 없음 ${n(count)}`,
  units: { photo: '', box: '개', pixel: '픽셀' } as const,
  value: (v: number, unit: 'photo' | 'box' | 'pixel') =>
    unit === 'photo' ? (v ? '선택' : '—') : `${n(v)}${unit === 'box' ? '개' : ''}`,
  allClear: '두 사람 모두 불량을 표시하지 않았습니다.',
  labels: (first: string, second: string) => `먼저: ${first} · 나: ${second}`,
  missedTitle: '놓친 불량일 수 있습니다',
  checkFirst: '먼저 표시한 불량을 확인하십시오',
  checkFirstBody:
    '첫 번째 확인은 불량, 두 번째 확인은 양품입니다. 불량을 놓치지 않았는지 다시 확인하십시오.',
  different: '이름표가 다릅니다',
  differentBody: '불량 정의서와 사진을 대조하고 반려하려면 사유를 고르십시오.',
  missedWarning: (count: number) =>
    `먼저 표시에 없는 불량이 ${n(count)}건 있습니다. 반려를 검토하십시오.`,
  submittedAt: (time: string) => `제출 ${time}`,
};

export const decide = {
  waiting: '아래에서 독립 표시를 제출하면 일치 점수가 여기에 나오고 동의나 반려를 할 수 있습니다.',
  scoreLine: (score: string, threshold: string) => `사진 점수 ${score} · 기준 ${threshold}`,
  belowHint: '기준 미달입니다. 동의하려면 이유를 의견에 적으십시오.',
  agree: '동의',
  rejectStart: '반려…',
  reject: '반려 확정',
  cancel: '취소',
  reasonsLegend: '반려 사유',
  reasonsHint:
    '반려하면 사진이 확인 전 상태로 돌아가 학습에서 빠지고, 다시 확인할 목록에 들어갑니다.',
  noteRequired: '의견 (필수)',
  noteOptional: '의견',
  needReason: '반려 사유를 하나 이상 고르십시오.',
  needNote: '의견을 적으십시오.',
  book: '불량 정의서',
  rejected: (who: string) => `${who}님이 반려한 표시입니다`,
  previousLabel: (label: string) => `반려 전 이름표: ${label}`,
  rejectedReasons: (names: string) => `반려 사유: ${names}`,
};

export const queue = {
  rejected: (count: number, who: string, names: string) =>
    `반려 ${n(count)}건 · ${who}님 · ${names}`,
};

export const page = {
  title: '이름표 품질',
  back: '프로젝트 설정',
  backHome: '오늘',
  lead: '정의서로 종류별 판정 기준을 맞추고, 두 사람 확인의 일치 점수와 사람별 작업량을 봅니다.',
  singleLead: '정의서에 종류별 판정 기준과 예시를 남기고, 이름표 확인 기록을 살펴봅니다.',
  tabs: { book: '불량 정의서', agreement: '일치 점수', people: '사람별 작업량' },
  tabsLabel: '이름표 품질 보기',
  managerOnly: '일치 점수와 작업량은 프로젝트 담당자와 관리자가 봅니다.',
  entryTitle: '이름표 품질과 불량 정의서',
  entryLead: '종류마다 정의와 기준 사진을 두고, 두 사람 확인의 일치 점수와 사람별 작업량을 봅니다.',
  entryOpen: '이름표 품질 열기',
  unavailable: '이 서버는 이름표 품질 기능을 제공하지 않습니다.',
};

export const book = {
  lead: '라벨러와 확인자는 이 정의와 기준 사진으로 판정합니다. 두 사람 확인의 결과에는 제출할 때의 정의서 판을 기록합니다.',
  singleLead: '종류별 정의와 기준 사진을 확인하고 같은 기준으로 이름표를 붙이십시오.',
  labelDefinitionHint: '이 이름표를 붙이는 대상의 특징을 한두 문장으로 적습니다.',
  labelCriteriaHint: '다른 종류와 구별하는 기준과 판단하기 어려운 경우의 처리 방법을 적습니다.',
  labelEmpty: '등록한 이름표가 없습니다. 사진과 이름표에서 이름표를 먼저 만드십시오.',
  version: (v: number) => (v > 0 ? `제${n(v)}판` : '작성 전'),
  updated: (who: string, time: string) => `${who} · ${time}`,
  never: '아직 작성하지 않았습니다.',
  empty: '불량 종류가 없습니다. 사진과 이름표에서 불량 종류를 먼저 만드십시오.',
  definition: '정의',
  criteria: '판정 기준',
  definitionHint: '이 불량이 무엇인지 한두 문장으로 적습니다.',
  criteriaHint: '크기·위치·개수 등 불량으로 판정하는 조건을 적습니다. 예: 길이 0.5 mm 이상.',
  noDefinition: '정의가 없습니다.',
  noCriteria: '판정 기준이 없습니다.',
  edit: '정의 고치기',
  save: '저장',
  cancel: '취소',
  saved: (cls: string) => `‘${cls}’ 정의를 저장했습니다.`,
  references: '기준 사진',
  noReference: '기준 사진 없음',
  addReference: '기준 사진 추가',
  addTitle: (cls: string, kind: string) => `‘${cls}’ ${kind} 추가`,
  pickLead:
    '프로젝트 사진에서 고릅니다. 고른 사진은 정의서에 따로 보관되므로 원래 사진을 지워도 남습니다.',
  selected: (file: string) => `선택한 사진 · ${file}`,
  caption: '설명',
  captionHint: '선택. 무엇을 보아야 하는지 적습니다.',
  add: '추가',
  added: '기준 사진을 추가했습니다.',
  remove: '삭제',
  removeAria: (cls: string, kind: string, i: number) => `‘${cls}’ ${kind} ${i}번 삭제`,
  removeTitle: '기준 사진을 삭제하시겠습니까?',
  removeBody: '정의서에서만 지웁니다. 프로젝트 사진은 그대로 있습니다.',
  removed: '기준 사진을 삭제했습니다.',
  perKind: (max: number) => `구분마다 ${num(max)}장까지`,
  orphans: '지금 없는 종류의 정의',
  orphansLead: '이름을 바꾸거나 지운 종류의 정의입니다. 필요한 내용을 옮긴 뒤 삭제하십시오.',
  removeClass: (cls: string) => `‘${cls}’ 정의 삭제`,
  search: '사진 이름으로 찾기',
  tag: '태그',
  anyTag: '태그 전체',
  tagsUnavailable: '태그 목록을 불러오지 못했습니다. 사진 이름으로 검색할 수 있습니다.',
  tagNoMatch: '조건에 맞는 사진이 없습니다. 태그나 사진 이름을 바꾸십시오.',
  enlarge: '선택한 사진 크게 보기',
  noPhotos: '고를 사진이 없습니다.',
  page: (start: number, end: number, matched: number) =>
    `${num(start)}–${num(end)} / ${num(matched)}장`,
  previousPage: '이전 사진 목록',
  nextPage: '다음 사진 목록',
  noMatch: '이름이 맞는 사진이 없습니다. 다른 이름으로 검색하십시오.',
  badFormat: '형식 확인 필요',
  badPhoto: '사진을 열지 못했습니다.',
  retryPhoto: '다시 시도',
  checkOriginal:
    '형식을 확인해야 하는 사진은 기준 사진으로 쓸 수 없습니다. ‘사진과 이름표’에서 원본을 확인하십시오.',
  unverified: '원본 형식 미확인',
  unverifiedHelp:
    '이전 버전에서 추가한 사진은 원본 형식을 확인할 수 없습니다. 판정 기준으로 사용하기 전에 원본을 확인해 다시 등록하십시오.',
  reviewCopy: '보관본 보기',
  open: '크게 보기',
  source: (name: string) => `원본 ${name}`,
  conflict:
    '다른 담당자가 정의서를 고쳤습니다. 지금 저장된 내용을 확인하고, 입력한 내용으로 바꾸려면 다시 저장하십시오.',
  changedWhileEditing:
    '편집하는 동안 다른 담당자가 이 정의서를 고쳤습니다. 지금 저장된 내용은 아래와 같습니다. 저장하면 먼저 거절됩니다.',
  savedNow: '지금 저장된 내용',
  panel: '불량 정의서',
  panelOpen: '전체 정의서',
  kindCount: (kind: string, count: number) => `${kind} ${n(count)}장`,
};

export const stats = {
  period: '기간',
  days: (d: number) => `최근 ${n(d)}일`,
  threshold: '일치 기준',
  thresholdHint:
    '두 표시가 겹친 비율(IoU)로 비교합니다. 점수가 기준보다 낮거나 한쪽이 놓친 표시가 있으면 기준 미달입니다. 30~95% 사이의 정수를 입력하십시오.',
  thresholdInvalid: '30~95% 사이의 정수를 입력하십시오.',
  averageThreshold: '평균 점수 막대의 기준선 설정',
  labelThresholdHint:
    '평균 점수 막대에 표시할 기준선입니다. 30~95% 사이의 정수를 입력하십시오. 사진별 일치 여부는 바뀌지 않습니다.',
  labelRule:
    '사진마다 두 사람이 고른 이름표가 같으면 100%, 다르면 0%입니다. 이름표가 다르면 기준 미달입니다.',
  labelTitle: '이름표별 일치',
  label: '이름표',
  labelFirstOnly: '첫 번째만 선택',
  labelSecondOnly: '두 번째만 선택',
  thresholdSave: '기준 적용',
  /** 퍼센트는 '퍼센트로'로 읽는다 */
  thresholdSaved: (percent: number) => `일치 기준을 ${n(percent)}%로 바꿨습니다.`,
  summary: (comparisons: number, decided: number, rejected: number) =>
    `독립 표시 ${n(comparisons)}건 · 결정 ${n(decided)}건 · 반려 ${n(rejected)}건`,
  comparisonWindow:
    '최근 독립 표시 5,000건과 그보다 먼저 제출한 표시 중 현재 이름표의 결정이 남은 건을 집계합니다.',
  recentWindow: (shown: number, total: number) =>
    `독립 표시 ${n(total)}건 중 최근 ${n(shown)}건을 보여 드립니다.`,
  labelLead:
    '두 사람이 서로 다른 이름표를 고르면 각 이름표에 1건씩 셉니다. 반려한 사진을 고쳐 다시 제출하면 별도로 셉니다.',
  classesTitle: '불량 종류별 일치',
  classesLead:
    '한 사람이라도 그 종류를 표시한 경우만 셉니다. 반려한 사진을 고쳐 다시 제출하면 별도로 셉니다. 점수가 낮은 종류부터 보입니다.',
  cls: '불량 종류',
  comparisons: '비교',
  mean: '평균 점수',
  belowCount: '기준 미달',
  missedByFirst: '먼저 놓침',
  missedBySecond: '다시 놓침',
  noComparisons:
    '아직 독립 표시가 없습니다. 첫 확인자와 다른 사람이 ‘오늘’의 ‘두 사람 확인’에서 독립 표시를 제출하면 점수가 나옵니다. 두 사람 확인은 프로젝트 설정에서 켭니다.',
  noComparisonsSingle:
    '아직 독립 표시가 없습니다. 두 사람 확인은 팀으로 사용할 때 설정할 수 있습니다.',
  reasonsTitle: '반려 사유',
  noReasons: '반려한 표시가 없습니다.',
  recentTitle: '최근 독립 표시',
  atSubmission: '제출 당시 기준',
  thresholdsAtSubmission: (current: string) =>
    `이 표의 점수 색과 표식은 제출 당시 기준을 따릅니다. 위의 종류별 기준 미달 수는 현재 기준 ${current}로 계산합니다.`,
  photo: '사진',
  firstBy: '먼저',
  secondBy: '다시',
  score: '점수',
  decision: '결정',
  when: '제출',
  decisions: { agree: '동의', disagree: '반려', none: '결정 전' },
  peopleTitle: '사람별 작업량',
  peopleLead: (d: number) =>
    `현재 확인된 사진을 화면에서 마지막으로 확인한 사람별로 셉니다. 가져온 이름표는 확인한 사진에 넣지 않고 가져온 사람의 줄에 따로 적으며, 가져온 사람의 기록이 없으면 제외합니다. 최근은 ${n(d)}일 안입니다. 기간을 바꾸면 ‘최근’ 열만 달라집니다.`,
  peopleChecks:
    '두 번째 확인과 확인받음은 독립 표시를 제출한 횟수입니다. ‘받은 평균 점수’에는 반려와 수정 후 재확인 점수가 각각 들어갑니다. 가져온 이름표를 확인한 결과는 가져온 사람의 확인받음, 반려받음, 받은 평균 점수에 넣지 않습니다.',
  paintedTypes: '칠한 종류 수는 사진마다 서로 다른 불량 종류를 세어 더합니다.',
  person: '사람',
  confirmed: '확인한 사진',
  recent: '최근',
  labelUnit: (task: string) =>
    task === 'detection' ? '박스 수' : task === 'segmentation' ? '칠한 종류 수' : '이름표 수',
  secondChecks: '두 번째 확인',
  rejectedByThem: '반려함',
  checkedByOthers: '확인받음',
  rejectedReceived: '반려받음',
  meanAgreement: '받은 평균 점수',
  lastAt: '마지막 작업',
  none: '—',
  noPeople: '이름표 확인자별로 집계할 기록이 없습니다.',
};
