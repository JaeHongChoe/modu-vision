/**
 * 품목 평가표: 고정한 모델과 기준이 새 부품에서 불량을 놓쳤는지, 사람이 볼 일이 얼마인지 적고 확대 여부를 정하는 기록.
 * 서버: backend/api/v2/evaluation_sheets.py, 보고서 문구는 backend/api/v2/report_evaluation.py와 같은 말을 쓴다.
 * 처음 재검·확인 대기·재검률은 서버의 review_counts.inspected가 센 값을 그대로 보인다.
 * 용어는 messages.ts의 용어집을 따른다 (불량 부품, 놓친 불량, 재검, 합격 후보, 놓칠 수 있는 비율, 운영 모델).
 */
import { thresholdPercent } from './domain/thresholdText';
import type {
  Restore,
  SheetBasis,
  SheetFigures,
  SheetHold,
  SheetMisses,
  SheetNewness,
  SheetPhotos,
} from './api/generated';

const ko = (n: number) => n.toLocaleString('ko-KR');

/** 상한은 올림한다. 계산한 값보다 위험을 작게 적지 않는다 (보고서와 같은 규칙). */
export const upperPercent = (v: number) => `${(Math.ceil(v * 1000 - 1e-9) / 10).toFixed(1)}%`;
/** 목표는 입력한 자릿수 그대로 적는다. 반올림하면 더 느슨한 목표로 보일 수 있다. */
export const targetPercent = (v: number) => `${Number((v * 100).toPrecision(10))}%`;
/** 비율은 언제나 분자·분모와 함께 쓴다. 0이 아닌 수를 0.0%로 적지 않는다. */
export const share = (part: number, whole: number) =>
  !whole
    ? '미측정'
    : part > 0 && part / whole < 0.001
      ? '0.1% 미만'
      : part < whole && part / whole > 0.999
        ? '99.9% 초과'
        : `${((part / whole) * 100).toFixed(1)}%`;
/** 운영 기준 편집과 같이 확률만 백분율로 쓰고 이상 점수는 원래 단위로 둔다. */
export const threshold = (v: number | null, anomaly = false) =>
  v === null ? '없음' : anomaly ? String(v) : thresholdPercent(v);

/** 반은 언제나 올린다. 보고서의 half_up(report_evaluation.py)과 같은 계산이다. */
const halfUp = (value: number, scale = 1) => Math.floor(value * scale + 0.5) / scale;

export function duration(seconds: number | null): string {
  if (seconds === null) return '미측정';
  const short = halfUp(seconds, 10);
  if (short < 60) return `${short}초`;
  const whole = halfUp(seconds);
  const [h, m, s] = [Math.floor(whole / 3600), Math.floor((whole % 3600) / 60), whole % 60];
  if (h) return `${ko(h)}시간 ${m}분`;
  return `${m}분 ${s}초`;
}

type Action = {
  text: string;
  to?: 'inspect' | 'records' | 'overview' | 'limit' | 'restore';
  link?: string;
};

/** 보류 사유 한 줄과 다음에 할 일. 저장한 평가표에서는 사유만 보인다. */
export function holdText(hold: SheetHold, sheet: SheetFigures): string {
  const n = ko(hold.count ?? 0);
  const { capacity } = sheet.load;
  return {
    missed_defects: `불량 부품 ${ko(sheet.misses.defectiveParts)}개 중 ${n}개를 모델이 합격 후보로 보았습니다.`,
    missed_elsewhere: `위 집계 밖의 기록에서도 모델이 합격 후보로 본 불량 사진 ${n}장을 확인했습니다.`,
    unresolved_risk: `불합격 의견이 있었지만 확정되지 않은 합격 후보 사진이 ${n}장 있습니다.`,
    restore_unconfirmed: '백업에서 복원한 상태를 프로젝트 담당자가 아직 확인하지 않았습니다.',
    unreadable_records: `내용을 읽을 수 없는 판정 기록이 ${n}건 있습니다. 놓친 불량이 들어 있을 수 있습니다.`,
    unopened_inspections: `기준 고정 전에 검사한 사진 ${n}장의 검사 파일을 열 수 없습니다. 뒤에 검사한 사진이 같은 사진인지 확인할 수 없어 새 근거로 세지 않습니다.`,
    comparing: `보관한 사진 ${n}장을 아직 대조하지 못했습니다.`,
    uncompared_defects: `사진을 대조할 수 없는 불량 부품을 빼면 근거가 부족합니다. 불량 부품 ${n}개를 더 확인하고 하나도 놓치지 않아야 합니다.`,
    no_photos: '모델과 기준을 고정한 뒤 검사한 사진이 없습니다.',
    inputs_unverified: '학습과 기준 설정에 쓰지 않은 새 사진인지 저장 기록으로 확인할 수 없습니다.',
    unconfirmed: `사람 확인이 끝나지 않은 사진이 ${n}장 있습니다.`,
    conflicting: `같은 사진의 판정이 엇갈린 사진이 ${n}장 있습니다.`,
    undetermined: `합격 후보 여부를 확인할 수 없는 사진이 ${n}장 있습니다.`,
    insufficient_defects: `근거가 부족합니다. 불량 부품 ${n}개를 더 확인하고 하나도 놓치지 않아야 합니다.`,
    safety_stop: '이 모델의 자동 합격을 멈춘 사유가 남아 있습니다.',
    limit_unset: '교대당 재검 한도를 정하지 않았습니다.',
    load_unobserved: `검사 기록이 한 교대(${capacity.shiftHours}시간)보다 짧아 교대당 재검 장수를 확인할 수 없습니다.`,
    load_over_limit: `한 교대의 처음 재검이 최대 ${n}장으로 한도 ${ko(capacity.reviewsPerShift ?? 0)}장을 넘었습니다.`,
  }[hold.code];
}

export const holdAction: Record<SheetHold['code'], Action> = {
  missed_defects: {
    text: '놓친 불량의 원인을 확인해 모델을 다시 학습하거나 기준을 높인 뒤 새 부품으로 다시 평가하십시오. 사진 이름은 평가표를 만들어 보고서에서 확인합니다.',
    to: 'records',
    link: '결정 기록 보기',
  },
  missed_elsewhere: {
    text: '다른 기간, 제외한 사진, 비운영 검사, 두 번째 확인을 기다리는 사진까지 모두 확인한 수입니다. 기간을 바꿔도 없어지지 않습니다. 불합격 의견이 남은 사진을 한 사람만 합격으로 확정했으면 놓친 불량으로 셉니다. 두 사람이 합격으로 확인하면 빠집니다. 검사 영역이나 전처리를 바꾸기 전의 놓친 불량은 같은 사진을 지금 기준으로 다시 검사해 합격 후보가 아닌지 확인하십시오.',
    to: 'records',
    link: '결정 기록 보기',
  },
  unresolved_risk: {
    text: '같은 사진의 다른 기록에 불합격이 남아 있거나, 의견이 엇갈리거나, 불합격을 되돌린 뒤 판정이 끝나지 않은 경우입니다. 기간을 바꿔도 보류는 계속됩니다. 평가표를 만든 뒤 보고서에서 사진 이름을 찾아 부품을 확인하고 판정을 확정하십시오.',
    to: 'records',
    link: '결정 기록 보기',
  },
  unreadable_records: {
    text: '어느 모델의 어떤 판정인지 확인할 때까지 확대를 보류합니다. 기간을 바꿔도 없어지지 않습니다. 평가표를 만들면 보고서에 기록 이름이 나옵니다. 관리자에게 알려 기록 점검을 요청하고, 재검으로 표시된 기록은 부품을 확인해 판정을 확정하십시오.',
    to: 'records',
    link: '결정 기록 보기',
  },
  unopened_inspections: {
    text: '관리자에게 알려 해당 검사의 파일을 백업에서 복원하십시오. 파일을 읽으면 보류가 끝납니다. 기간을 바꾸거나 새 부품을 더 검사하거나 그 검사를 삭제해도 없어지지 않습니다. 평가표를 만들면 보고서에 사진 이름이 나옵니다.',
  },
  restore_unconfirmed: {
    text: '백업 뒤의 판정과 설정 변경은 복원한 자료에 없습니다. 복원 시각을 확인한 뒤 복원한 상태를 확인하십시오.',
    to: 'restore',
    link: '복원 상태 확인하기',
  },
  comparing: {
    text: '서버가 보관한 사진을 차례로 읽고 있습니다. 잠시 뒤 화면을 다시 열어 확인하십시오.',
  },
  uncompared_defects: {
    text: '화소를 저장하기 전에 검사했고 원본도 남지 않은 사진은 학습 사진을 다시 저장한 것인지 확인할 수 없습니다. 새 부품을 계속 검사하고 판정을 확정하십시오.',
    to: 'inspect',
    link: '검사 열기',
  },
  no_photos: {
    text: '운영 모델로 새 부품을 검사하고 판정을 확정하십시오.',
    to: 'inspect',
    link: '검사 열기',
  },
  inputs_unverified: {
    text: '학습 사진 기록이 남는 모델로 다시 학습해 운영 모델로 지정한 뒤 새 부품을 검사하십시오.',
  },
  unconfirmed: {
    text: '확인 대기와 두 번째 확인을 마치십시오. 자동 합격·자동 불합격 사진도 사람이 판정을 확정해야 합니다.',
    to: 'inspect',
    link: '검사 열기',
  },
  conflicting: {
    text: '검사 기록에서 같은 사진의 판정과 의견을 대조해 잘못된 확정을 고치십시오. 의견이 다르면 담당자가 이견을 정리하십시오.',
    to: 'records',
    link: '결정 기록 보기',
  },
  undetermined: { text: '해당 부품을 운영 모델로 다시 촬영해 검사하십시오.' },
  insufficient_defects: {
    text: '새 부품을 계속 검사하고 판정을 확정하십시오. 양품이 늘어도 이 근거는 채워지지 않습니다. 부품마다 하위 폴더에 나누어 폴더로 검사하십시오. 하위 폴더의 이름을 부품 번호로 씁니다. 담당자의 확인이 없으면 번호가 없는 불량 사진은 근거로 세지 않습니다.',
    to: 'inspect',
    link: '검사 열기',
  },
  safety_stop: {
    text: '운영 현황에서 멈춘 사유를 확인하고 해제 절차를 마치십시오.',
    to: 'overview',
    link: '운영 현황 보기',
  },
  limit_unset: {
    text: '작업자가 한 교대에 감당할 수 있는 재검 장수를 정하십시오.',
    to: 'limit',
    link: '한도 정하기',
  },
  load_unobserved: { text: '한 교대 이상 검사한 뒤 다시 확인하십시오.' },
  load_over_limit: {
    text: '재검할 사람을 늘려 한도를 다시 정하거나, 재검 원인을 줄인 뒤 다시 평가하십시오.',
  },
};

/** 사진 구분. 모든 사진은 한 구분에만 들어간다. 순서와 이름은 보고서와 같다. */
export const photoGroups: [Exclude<keyof SheetPhotos, 'total'>, string, string][] = [
  ['defect', '불량으로 확인', '놓친 불량의 분모입니다.'],
  ['good', '양품으로 확인', ''],
  ['unconfirmed', '사람 확인 전', '양품도 불량도 아닙니다. 남아 있으면 확대를 보류합니다.'],
  ['conflicting', '판정이 엇갈림', '같은 사진에 합격과 불합격이 함께 있습니다.'],
  [
    'undetermined',
    '합격 후보 여부 미확인',
    '모델이 합격 후보로 보았는지 기록에서 확인할 수 없습니다.',
  ],
  [
    'unjudged',
    '모델이 판정하지 못함',
    '시간 초과나 읽지 못한 사진입니다. 불량을 찾아낸 근거로 세지 않습니다.',
  ],
  ['training', '제외 · 학습·검증·기준 설정에 쓴 사진', '새 사진이 아닙니다.'],
  ['before_fixed', '제외 · 기준 고정 전에 검사한 사진·부품', '새 사진이 아닙니다.'],
  ['linked', '제외 · 위 부품을 찍은 다른 사진', '새 부품이 아닙니다.'],
  [
    'missed_part',
    '제외 · 놓친 부품을 찍은 다른 사진',
    '같은 부품의 다른 사진을 놓쳤으므로 찾아낸 불량으로 세지 않습니다.',
  ],
  [
    'opposed',
    '제외 · 이견을 정리한 사진',
    '담당자가 판정을 정리했지만 다른 의견이 남아 있습니다. 찾아낸 불량이나 확정한 양품으로 세지 않습니다.',
  ],
  ['repeated', '제외 · 이전 판정을 이어받은 사진', '이 검사에서 사람이 새로 확인하지 않았습니다.'],
  [
    'ineligible',
    '제외 · 검사 때 근거에서 빠진 사진',
    '입력, 운영 모델, 사진이 어느 부품인지 가운데 하나를 확인할 수 없던 사진입니다.',
  ],
  ['unidentified', '사진 대조 불가', '사진 기록이 없어 새 사진인지 확인할 수 없습니다.'],
];

type Stamp = (iso: string) => string;
const gap = (restore: Restore, stamp: Stamp) =>
  restore.restoredAt
    ? `백업 시각부터 복원 시각까지의 판정은 이 자료에 없습니다(백업 ${restore.backupAt ? stamp(restore.backupAt) : '시각 기록 없음'}, 복원 ${stamp(restore.restoredAt)}).`
    : '백업에서 복원한 기록을 읽을 수 없습니다. 백업 시각부터 복원 시각까지의 판정은 이 자료에 없습니다.';

/** 평가표로 알 수 없는 것. 서명하는 보고서의 첫 쪽과 같은 문장이다. */
export function limits(sheet: SheetFigures, stamp: Stamp = (iso) => iso) {
  const { misses: m, newness: n } = sheet;
  return [
    ...(sheet.restores ?? []).map((restore) => gap(restore, stamp)),
    '사람이 모델의 결과를 본 뒤 판정했을 수 있습니다. 모델의 의견을 따른 판정이 있으면 놓친 불량이 실제보다 적게 나옵니다.',
    !m.unnumberedPhotos
      ? '불량 부품은 부품 번호나 묶음 이름으로 셌습니다. 번호를 잘못 붙였으면 부품 수도 틀립니다.'
      : m.unnumberedCounted
        ? `부품 번호가 없는 불량 사진 ${ko(m.unnumberedPhotos)}장은 프로젝트 담당자의 확인에 따라 한 장을 한 부품으로 셌습니다. 같은 부품이 섞여 있으면 근거가 실제보다 많아 보입니다.`
        : `부품 번호가 없는 불량 사진 ${ko(m.unnumberedPhotos)}장은 서로 다른 부품인지 알 수 없어 근거로 세지 않았습니다. 놓친 사진은 번호가 없어도 셉니다.`,
    '새 사진인지는 파일과 부품 번호로 확인하고, 화소 값이 있는 사진은 화소로도 확인했습니다. 다시 압축하거나 크기를 바꾼 사진과 번호 없이 다시 찍은 학습 부품은 새 사진으로 보입니다.' +
      (n.notCompared ? ` 사진 ${ko(n.notCompared)}장은 화소를 대조하지 못했습니다.` : ''),
    ...(m.unanswered
      ? [
          `현재 기준으로 다시 판정하지 못한 불량 ${ko(m.unanswered)}장은 찾아낸 불량으로 세지 않았습니다. 지금 기준에서 놓치는지는 알 수 없습니다.`,
        ]
      : []),
    ...(sheet.selection.lineRecords !== 0
      ? [
          '라인에서 받은 사진의 부품 번호가 촬영 신호로 매긴 번호이면, 신호가 두 번 들어온 부품 하나를 부품 두 개로 셉니다.',
        ]
      : []),
  ];
}

/** ‘양품으로 확인’ 가운데 어느 검사에서도 다시 열 수 없는 사진. 보고서의 deleted_text(report_evaluation.py)와 같은 문장이다. */
export const deletedGood = ({ good, goodInDeletedRuns }: SheetPhotos) =>
  goodInDeletedRuns
    ? `양품으로 확인 ${ko(good)}장 가운데 ${ko(goodInDeletedRuns)}장은 삭제한 검사에만 기록이 있어 검사 화면에서 다시 열 수 없습니다.`
    : '';

export const evaluation = {
  open: '품목 평가표',
  title: '품목 평가표',
  eyebrow: (project: string) => `${project} · 운영 · 모델`,
  lead: '운영 모델과 판정 기준을 고정한 뒤 검사한 새 부품으로, 이 품목에서 모델을 더 넓게 써도 되는지 확인합니다. 모델 설정이나 자동 합격은 바꾸지 않습니다.',
  loading: '검사 기록을 세는 중…',
  reading: (read: number) =>
    read
      ? `평가표를 만드는 중입니다. 검사 기록 ${ko(read)}건을 읽었습니다.`
      : '평가표를 만들 차례를 기다리고 있습니다.',
  failed: '평가표를 읽지 못했습니다.',
  noServer: '이 화면은 서버에 연결한 경우에만 씁니다.',
  unavailable: {
    unsupported_task: '양품과 불량을 판정하는 검사에서만 평가표를 만들 수 있습니다.',
    sorting: '종류만 나누는 분류에는 합격·불합격이 없어 평가표를 만들 수 없습니다.',
    no_model:
      '운영 모델이 없습니다. 운영 모델을 지정하고 새 부품을 검사하면 평가표를 만들 수 있습니다.',
    no_criterion: '운영 모델의 판정 기준을 확인할 수 없습니다. 모델과 양품 이름표를 확인하십시오.',
  },
  modelLink: '운영 모델 보기',
  back: '품목 평가표',
  conclusion: { hold: '확대 보류', expandable: '확대 가능' },
  nowTitle: '지금 기록으로 본 결론',
  storedTitle: '결론',
  reasonsTitle: '보류 사유',
  met: '놓친 불량이 없고, 근거와 교대당 재검 장수가 정한 기준을 충족했습니다.',
  notGuarantee:
    '‘확대 가능’은 정한 기준을 충족했다는 뜻이며 불량을 한 건도 놓치지 않는다는 보증이 아닙니다.',
  kpi: {
    missed: '놓친 불량 부품',
    missedDetail: (parts: number, bound: string) =>
      `불량 부품 ${ko(parts)}개 중 합격 후보 · 놓칠 수 있는 비율의 상한 ${bound}`,
    noBound: '계산 불가',
    waiting: '사람 확인 전 사진',
    /** 서로 다른 사진과 검사 기록은 다른 수다. 한 사진을 두 번 검사하면 기록은 두 건이다. */
    waitingDetail: ({ photos, selection, load, waitingRejected }: SheetFigures) =>
      `${waitingRejected ? `자동 불합격 ${ko(waitingRejected)}장 포함 · ` : ''}서로 다른 사진 ${ko(photos.total)}장 중 · 검사 기록 ${ko(selection.records)}건 중 확인 대기 ${ko(load.waiting)}건`,
    time: '총 재검 시간',
    timeDetail: (reviewed: number, measured: number) =>
      `사람이 확인한 재검 기록 ${ko(reviewed)}건 중 ${ko(measured)}건의 측정값`,
    sent: '처음 재검',
    sentDetail: (sent: number, records: number) =>
      `재검률 ${share(sent, records)} · 판정한 검사 기록 ${ko(records)}건 중`,
  },
  parts: (n: number) => `${ko(n)}개`,
  photos: (n: number) => `${ko(n)}장`,
  records: (n: number) => `${ko(n)}건`,
  rule: (sheet: SheetFigures) =>
    `확인한 불량 부품 수로 놓칠 수 있는 비율의 상한(95% 신뢰)을 계산해 목표 ${targetPercent(sheet.evidence.target)} 이하일 때만 근거가 충분하다고 봅니다. 하나도 놓치지 않아도 불량 부품 ${ko(sheet.evidence.requiredParts)}개가 필요합니다.`,
  detailsTitle: '평가 근거',
  model: '운영 모델',
  criterion: '판정 기준',
  criterionText: (c: SheetBasis['criterion'], anomaly = false) =>
    `합격 ${threshold(c.passThreshold, anomaly)} · 불합격 ${threshold(c.rejectThreshold, anomaly)} · ${c.regionRevision === null ? '사진 전체' : `검사 영역 판 ${ko(c.regionRevision)}`} · ${c.version}`,
  fixed: '기준 고정',
  fixedBy: {
    designation: '운영 모델 지정',
    threshold: '판정 기준 변경',
    normal_label: '양품 이름표 변경',
    region: '검사 영역 변경',
    enhancement: '전처리 변경',
    criterion_change: '다른 기준으로 한 마지막 검사',
    unknown: '지정 시각 기록 없음',
  },
  selection: '사진 선택',
  all: '기준 고정 뒤 검사한 사진 전부',
  period: (first: string, last: string) => `${first} ~ ${last} 검사`,
  outside: (records: number, waiting: number) =>
    `고른 기간 밖에 같은 모델과 기준의 검사 기록 ${ko(records)}건이 있습니다(사람 확인 전 ${ko(waiting)}건).`,
  numbered: '번호로 확인한 불량 부품',
  unnumbered: '부품 번호가 없는 불량 사진',
  unnumberedText: (m: SheetMisses) =>
    m.unnumberedPhotos
      ? `${ko(m.unnumberedPhotos)}장 (${m.unnumberedCounted ? '한 장을 한 부품으로 셈' : '근거로 세지 않음'})`
      : '0장',
  allParts: '번호 없는 사진까지 센 불량 부품',
  partsBoth: (m: SheetMisses) =>
    `부품 번호로 확인한 불량 부품 ${ko(m.numberedParts)}개 · 번호가 없는 불량 사진 ${ko(m.unnumberedPhotos)}장까지 한 개씩 세면 ${ko(m.allParts)}개. ${m.unnumberedCounted ? '번호가 없는 사진도 근거로 셌습니다.' : '번호가 없는 사진은 근거로 세지 않았습니다.'}`,
  missUnits: '놓친 불량을 센 단위',
  /** 놓친 불량은 사진과 기록으로, 찾아낸 불량은 부품으로 센다. 단위를 섞어 읽지 않게 함께 적는다. */
  missUnitsText: (m: SheetMisses) =>
    `놓친 불량 사진 ${ko(m.missedPhotos + m.elsewhere)}장(${typeof m.missedRecords === 'number' ? `판정 기록 ${ko(m.missedRecords)}건` : '판정 기록 수는 기록 없음'}) · 찾아낸 불량 부품 ${ko(m.defectiveParts - m.missedParts)}개. 놓친 불량은 부품 번호가 같아도 합치지 않습니다.`,
  /** 이전 집계 방법의 평가표에 없는 값은 0으로 적지 않는다. */
  counted: (n: number | null | undefined) => (typeof n === 'number' ? `${ko(n)}장` : '기록 없음'),
  stated: '번호 없는 사진의 확인',
  statedBy: (by: string, at: string) => `부품 하나에 한 장씩 찍은 사진임을 확인함 · ${by} · ${at}`,
  statedNone: '확인 없음',
  pixels: '화소 대조',
  pixelsText: (n: SheetNewness) =>
    `사진 ${ko(n.compared)}장을 학습·검증·기준 설정 사진 ${ko(n.knownPhotos)}장 중 화소 값이 있는 ${ko(n.knownWithPixels)}장과 대조 · 대조하지 못한 사진 ${ko(n.notCompared)}장 · 다시 저장한 사진 ${ko(n.copies)}장 제외`,
  earlier: '고정 전 사진 대조',
  earlierText: (n: SheetNewness) =>
    typeof n.earlierPhotos !== 'number'
      ? '기록 없음'
      : `기준 고정 전에 검사한 사진 ${ko(n.earlierPhotos)}장 중 화소 값이 있는 ${ko(n.earlierWithPixels ?? 0)}장과 대조`,
  limitsTitle: '이 평가표의 한계',
  elsewhere: '집계 밖의 놓친 불량 사진',
  risks: '확정되지 않은 합격 후보',
  unanswered: '현재 기준으로 다시 판정하지 못한 불량',
  carried: '상한을 계산한 부품',
  carriedText: ({ evidence, misses }: SheetFigures) =>
    typeof evidence.parts !== 'number' || evidence.parts === misses.defectiveParts
      ? `불량 부품 ${ko(misses.defectiveParts)}개`
      : `불량 부품 ${ko(misses.defectiveParts)}개 중 사진을 대조한 ${ko(evidence.parts)}개`,
  outdated: { rules: '이전 집계 방법으로 작성', restore: '복원 전 작성' },
  outdatedNote: {
    rules: '이전 집계 방법으로 만든 평가표입니다. 지금의 결론이 아닙니다. 새 평가표를 만드십시오.',
    restore:
      '백업에서 복원하기 전에 만든 평가표입니다. 지금의 결론이 아닙니다. 복원한 상태를 확인하고 새 평가표를 만드십시오.',
  },
  then: (conclusion: string) => `당시 결론 ${conclusion}`,
  load: '한 교대 동안 가장 많은 처음 재검',
  loadText: (sheet: SheetFigures) => {
    const { capacity, peakShift } = sheet.load;
    if (!capacity.reviewsPerShift || !capacity.shiftHours)
      return '한도를 정하지 않아 계산하지 않음';
    return `${peakShift === null ? '미측정' : `${ko(peakShift)}장`} / 한도 ${ko(capacity.reviewsPerShift)}장 (${capacity.shiftHours}시간)`;
  },
  observed: '기록한 시간 폭',
  hours: (n: number | null) =>
    n === null ? '미측정' : `${halfUp(n, 10).toLocaleString('ko-KR')}시간`,
  median: '재검 한 장의 중앙값',
  groupsTitle: '사진 구분',
  groupsCaption: (total: number) => `검사한 서로 다른 사진 ${ko(total)}장의 구분`,
  colGroup: '구분',
  colPhotos: '사진 수',
  colNote: '설명',
  total: '합계',
  /** 평가할 사진과 만들기 */
  makeTitle: '평가할 사진과 저장',
  makeLead:
    '기본은 기준을 고정한 뒤 검사한 사진 전부입니다. 기간을 정하면 평가표에 기간과 제외한 장수를 함께 적습니다. 기간 밖에서 놓친 불량도 보류 사유로 남습니다.',
  invalidDay: '날짜를 yyyy-mm-dd 형식으로 입력하십시오. 예를 들어 2026-01-31로 입력합니다.',
  firstDay: '시작일',
  lastDay: '종료일',
  usePeriod: '이 기간으로 보기',
  useAll: '전부로 되돌리기',
  bothDays: '시작일과 종료일을 함께 정하십시오.',
  dayOrder: '시작일은 종료일보다 늦을 수 없습니다.',
  create: '평가표 만들기',
  creating: '저장하는 중…',
  createNote:
    '만든 평가표는 고치거나 지울 수 없고, 뒤에 바뀐 판정은 반영되지 않습니다. 보류 결론도 그대로 남습니다.',
  readOnly:
    '평가표를 만들고 재검 한도, 번호 없이 찍은 사진, 복원 상태를 확인하는 일은 프로젝트 담당자가 합니다.',
  /** 한도 */
  limitTitle: '교대당 재검 한도',
  limitLead:
    '한 교대에 사람이 볼 수 있는 재검 장수입니다. 정하지 않으면 처음 재검만 보여 주고 확대를 보류합니다.',
  shiftHours: '한 교대의 시간',
  reviewsPerShift: '한 교대에 볼 수 있는 재검 장수',
  limitNow: (hours: number, reviews: number) => `${hours}시간에 ${ko(reviews)}장`,
  limitUnset: '미설정',
  limitSave: '한도 저장',
  limitSaving: '저장하는 중…',
  limitSaved: '재검 한도를 저장했습니다. 이미 만든 평가표의 한도는 바뀌지 않습니다.',
  limitCleared: '재검 한도를 지웠습니다. 한도를 정할 때까지 확대를 보류합니다.',
  limitInvalid:
    '시간은 1~24, 재검 장수는 1~1,000,000의 정수로 함께 입력하십시오. 한도를 지우려면 두 칸을 모두 비우십시오.',
  /** 백업에서 복원한 뒤 한 번 하는 확인 */
  restoreTitle: '백업에서 복원한 상태',
  restoreNow: (backup: string | null, restored: string | null) =>
    `백업 ${backup ?? '시각 기록 없음'} · 복원 ${restored ?? '시각을 읽을 수 없음'}`,
  restoreLead:
    '백업한 뒤 복원할 때까지의 판정, 놓친 불량, 설정 변경은 복원한 자료에 없습니다. 확인할 때까지 확대를 보류합니다. 번호 없이 찍은 사진의 확인은 복원 뒤에 다시 해야 합니다.',
  restoreAgree:
    '복원한 판정 기록과 설정을 살펴보았고, 백업 뒤에 놓친 불량이나 바꾼 기준이 있는지 확인했습니다.',
  restoreSave: '복원 상태 확인',
  restoreSaving: '저장하는 중…',
  restoreDone: (by: string, at: string) => `확인함 · ${by} · ${at}`,
  restoreOpen: '확인 전',
  restoreSaved: '복원한 상태를 확인했습니다. 복원 전에 만든 평가표는 지난 기록으로 남습니다.',
  /** 번호 없이 찍은 사진: 프로젝트에 한 번 정하는 확인 */
  looseTitle: '번호 없이 찍은 사진',
  looseLead:
    '번호가 없으면 서로 다른 부품인지 알 수 없으므로, 확인이 없는 동안 번호가 없는 불량 사진은 근거로 세지 않습니다. 번호 없이 찍을 때 언제나 부품 하나에 한 장만 찍는 품목이면 프로젝트에서 한 번 확인하십시오. 확인하면 새 평가표부터 불량 사진 한 장을 부품 한 개로 셉니다.',
  looseUnset: '확인 없음',
  looseStated: (by: string, at: string) => `확인함 · ${by} · ${at}`,
  looseWithdrawn: (by: string, at: string) => `확인을 철회함 · ${by} · ${at}`,
  looseBeforeRestore: '백업에서 복원하기 전에 한 확인은 이어지지 않습니다. 다시 확인하십시오.',
  looseAgree: '이 프로젝트에서 번호 없이 찍은 사진은 모두 부품 하나에 한 장씩입니다.',
  looseNote:
    '실제 촬영 방법을 확인한 경우에만 선택하십시오. 한 부품을 두 번 찍은 사진이 섞이면 근거가 실제보다 많아 보입니다. 확인과 철회는 계정 이름과 시각을 남깁니다.',
  looseSave: '확인 저장',
  looseWithdraw: '확인 철회',
  looseSaving: '저장하는 중…',
  looseSaved: '확인을 저장했습니다. 이미 만든 평가표는 바뀌지 않습니다.',
  looseCleared:
    '확인을 철회했습니다. 번호가 없는 불량 사진은 근거로 세지 않습니다. 이미 만든 평가표는 바뀌지 않습니다.',
  /** 목록 */
  listTitle: '만든 평가표',
  listCaption: '최근 것부터',
  listEmpty: '아직 만든 평가표가 없습니다.',
  colNumber: '평가표 번호',
  colAt: '만든 시각',
  colBy: '만든 사람',
  colModel: '운영 모델',
  colMissed: '놓친 불량 부품',
  colConclusion: '결론',
  missedOf: (missed: number, parts: number) =>
    parts ? `${ko(missed)}개 / ${ko(parts)}개` : '미측정',
  made: (at: string, by: string) => `${at} · ${by}`,
  countedAt: (at: string) => `기록을 읽은 때 · ${at}`,
  frozen: '기록을 읽은 뒤에 들어온 사진과 판정은 이 평가표에 반영되지 않습니다.',
  guide: '평가표 읽는 방법',
} as const;
