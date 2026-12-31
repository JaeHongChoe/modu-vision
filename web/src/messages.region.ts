/**
 * 검사 영역(ROI)과 제외 영역 문구. 프로젝트 설정의 `검사 영역` 카드와 검사 영역 화면이 쓴다.
 * 용어는 messages.ts의 용어집을 따른다: 재검, 불합격, 합격, 운영 모델, 다시 평가.
 * 이 화면의 말: `검사 영역`(모델이 판정할 곳), `제외 영역`(검사 영역 안에서 뺄 곳), `가림`(모델이 보지 못하게 회색으로 칠함).
 * 영역 밖 결함을 조용히 넘기지 않는다는 것을 늘 함께 말한다.
 */
import type { RegionEvaluation, RoutingForecast } from './api/generated';
import { formatDateTime } from './domain/format';
import { josa, particle } from './domain/josa';
import { reviewText } from './domain/reviewCount';

const n = (v: number) => v.toLocaleString('ko-KR');

/** 재검 이유 코드 (messages.ts의 reasons에 더한다) */
export const regionReasons = {
  outside_inspection_region: '검사 영역 밖에서만 불량 후보를 찾아 재검으로 보냈습니다.',
  inspection_region_hidden:
    '가린 곳이 있는 프로젝트라 합격 후보를 재검으로 보냈습니다. 가린 곳의 불량은 모델이 볼 수 없습니다.',
  inspection_region_unreadable: '검사 영역 설정을 읽지 못해 재검으로 보냈습니다.',
  inspection_region_changed:
    '검사 영역이 바뀐 뒤 운영 모델을 다시 평가하지 않아 자동 합격을 보류했습니다.',
} as const;

/** 후보를 비교하는 학습에서 첫 후보에만 가림이 적용되던 버전의 모델 */
export const regionLostInTraining = (trains: boolean) =>
  '후보를 비교하는 학습에서 검사 영역의 가림이 이 모델에 적용되지 않아 가리지 않은 사진으로 학습했습니다. ' +
  (trains ? '다시 학습하십시오.' : '담당자가 다시 학습해야 합니다.');

/**
 * 이번 버전이 자동 합격을 여는가. api/release.tsx만 정한다. 받기 전에는 열지 않는 것으로 본다.
 * 열지 않는 버전에서는 가림을 자동 합격이 없는 까닭으로 말하지 않는다. 가림의 뜻만 말하고, 버전의 문장은 화면이 한 번 보인다.
 */
let passOffered = false;
export const regionSpeaksFor = (automaticPass: boolean) => {
  passOffered = automaticPass;
};

export const regionHold = {
  /** 읽을 때마다 정한다: 펼쳐 담으면(...regionHold) 값이 굳으므로 담는 곳에서 이 칸을 다시 잇는다 (messages.evidence.ts) */
  get inspection_region_hidden(): string {
    return passOffered
      ? '가린 곳이 있어 자동 합격이 없습니다. 합격 후보도 모두 사람이 확인합니다.'
      : '가린 곳이 있습니다. 가린 곳의 불량은 모델이 볼 수 없습니다.';
  },
  inspection_region_changed: '현재 검사 영역으로 평가하기 전에는 합격 후보도 사람이 확인합니다.',
  inspection_region_normal_changed:
    '영역 평가 이후 양품 이름표가 바뀌어 자동 합격을 보류합니다. 현재 기준으로 다시 평가하십시오.',
  inspection_region_incomplete:
    '현재 검사 영역에서 시험 사진 전체의 놓침 여부를 확인하지 못해 자동 합격을 보류합니다.',
  inspection_region_missed:
    '현재 검사 영역에서 불량을 놓쳐 자동 합격을 보류합니다. 놓친 사진의 이름표와 검사 영역을 확인하십시오.',
} as const;

const checkDefects = (test?: RegionEvaluation | null) =>
  !!test &&
  test.evaluated > 0 &&
  test.evaluated === test.originalTotal &&
  test.missed == null &&
  test.falseRejects != null;

export const region = {
  title: '검사 영역',
  back: '프로젝트 설정',
  lead: '모델이 판정할 곳과 뺄 곳을 사진 위에 그립니다. 학습, 평가, 검사와 모델 패키지에 같은 영역을 적용합니다.',
  unsupported:
    '문자 읽기와 사진 복원 프로젝트에는 검사 영역을 정할 수 없습니다. 읽을 자리나 복원할 사진 전체를 그대로 씁니다.',
  readOnly: '검사 영역은 프로젝트 담당자가 바꿀 수 있습니다. 지금 영역을 보기만 합니다.',
  noPhotos: '사진을 가져온 뒤 검사 영역을 그릴 수 있습니다.',
  loadFailed: '검사 영역을 불러오지 못했습니다.',

  /* 프로젝트 설정 카드 */
  card: {
    title: '검사 영역',
    whole:
      '사진 전체를 검사합니다. 지그·배경·날짜 인쇄처럼 판정에서 뺄 곳이 있으면 검사 영역을 정하십시오.',
    summary: (revision: number, include: number, exclude: number, masked: boolean) =>
      `판 ${n(revision)} · 검사 영역 ${include ? `${n(include)}곳` : '사진 전체'} · 제외 영역 ${n(exclude)}곳${masked ? ' · 가린 곳 있음' : ''}`,
    open: '검사 영역 설정',
    view: '검사 영역 보기',
  },

  inspection: {
    applied: (revision: number, masked: boolean, classification: boolean) =>
      `검사 영역 판 ${n(revision)} · ${masked ? '모델은 가린 곳을 볼 수 없습니다.' : classification ? '사진 전체를 함께 판정합니다.' : '재검 영역이 있습니다.'}`,
    watch: '최근 묶음의 검사 영역입니다. 사진마다 적용된 판을 확인하십시오.',
    notice: '검사 영역을 확인하지 못했습니다. 검사 전에 프로젝트 설정을 확인하십시오.',
    see: '검사 영역 확인',
    compare: '가린 곳과 원본 비교',
    /** 자동 합격을 열지 않는 버전에서는 앞 문장(applied)이 이미 모델이 가린 곳을 볼 수 없다고 말한다 */
    get noPass(): string {
      return passOffered
        ? '가린 곳이 있어 자동 합격이 없습니다. 합격 후보도 모두 재검으로 보냅니다.'
        : '';
    },
    masked: '판정 전 입력 · 회색 부분은 모델이 볼 수 없습니다.',
    original: '원본 · 가린 곳도 직접 확인하십시오.',
    /** 한 장씩 확인의 사진 위에 그리는 경계 */
    outline: {
      include: '검사 영역의 경계',
      exclude: '제외 영역의 경계',
      both: '검사 영역의 경계 (점선은 제외 영역)',
    },
  },

  /* 운영 모델과의 관계 */
  status: {
    hold: regionHold,
    areaChecking: '검사 영역을 확인하고 있습니다.',
    areaLoading: '검사 영역을 확인하고 있습니다. 아래 수치는 학습 당시의 평가입니다.',
    areaFailed: '검사 영역 확인 실패 · 학습 당시 기준',
    loading: '검사 영역 확인 중…',
    failed: '검사 영역 확인 실패',
    fromTraining: '학습 때와 같음',
    changed: '학습할 때와 검사 영역이 다릅니다.',
    checkArea: '현재 영역에서 다시 평가한 결과를 확인하십시오.',
    areaUnknown: '현재 검사 영역과 같은지 확인하지 못했습니다. 아래 수치는 학습 당시의 평가입니다.',
    originalLabels: '아래의 학습 결과와 사진별 점수는 학습 당시 이름표로 계산했습니다.',
    originalScores: '아래의 학습 결과와 사진별 점수는 이전 검사 영역의 값입니다.',
    originalMiss: '학습 당시 검사 영역',
    originalScope: (
      forecast?: Pick<RoutingForecast, 'regionMismatch' | 'regionHold' | 'regionEvaluation'> | null,
    ) =>
      forecast?.regionHold &&
      (forecast.regionEvaluation || forecast.regionHold === 'inspection_region_normal_changed') &&
      !forecast.regionMismatch
        ? '학습 당시 이름표'
        : '학습 당시 검사 영역',
    normalChanged: '검사 영역을 평가한 뒤 양품 이름표를 변경했습니다.',
    checkReassessment: '다시 평가한 시험 사진과 이름표를 확인하십시오.',
    currentShort: '현재 영역',
    currentMiss: '현재 검사 영역에서 놓친 불량',
    notMeasured: '아직 확인하지 못했습니다.',
    photoCount: (count: number) => `${n(count)}장`,
    inspectionDefects: (count: number) => `시험 불량 ${n(count)}장 중`,
    evaluation: (test: RegionEvaluation) =>
      [
        `현재 영역에서 다시 평가한 시험 사진 ${n(test.evaluated)} / ${n(test.originalTotal)}장`,
        test.missed == null
          ? '놓친 불량 미측정'
          : `놓친 불량 ${n(test.missed)}장` +
            (test.defectPhotos ? `(시험 불량 ${n(test.defectPhotos)}장 중)` : ''),
        test.falseRejects == null ? null : `과검출 ${n(test.falseRejects)}장`,
        test.review == null ? null : reviewText({ review: test.review }),
      ]
        .filter(Boolean)
        .join(' · '),
    sortingTitle: '검사 영역과 종류 분류',
    sortingScope: '현재는 종류만 분류하며 합격과 불합격은 판정하지 않습니다.',
    sortingAssessment: (test: RegionEvaluation) =>
      [
        `이 영역에서 다시 평가한 시험 사진 ${n(test.evaluated)} / ${n(test.originalTotal)}장`,
        test.missed == null ? null : `이전 양품·불량 평가에서 놓친 불량 ${n(test.missed)}장`,
        test.missed == null || test.falseRejects == null
          ? null
          : `과검출 ${n(test.falseRejects)}장`,
        test.review == null ? null : reviewText({ review: test.review }),
      ]
        .filter(Boolean)
        .join(' · '),
    sortingMissing: '현재 검사 영역에서 종류를 올바르게 분류하는지 확인하십시오.',
    checkPass: '자동 합격 여부는 운영 현황에서 확인하십시오.',
    evaluatedLabels: '평가 당시의 이름표로 계산했습니다. 이름표를 고쳤다면 다시 평가하십시오.',
    operations: '자동 합격 상태 확인',
    evaluatedTitle: '운영 모델이 지금 검사 영역으로 평가되었습니다',
    incompleteTitle: '자동 합격 보류 중 · 평가 기록을 확인하십시오',
    checkDefects,
    labels: '사진과 이름표 확인',
    incomplete: (retry: boolean, test?: RegionEvaluation | null) =>
      !retry
        ? '관리자에게 운영 모델과 평가 기록의 복구를 요청하십시오.'
        : checkDefects(test)
          ? '시험 사진의 불량 이름표를 확인하십시오. 시험에 불량 사진이 없으면 불량 사진을 포함해 다시 학습하십시오.'
          : '원본 사진과 모델 저장 상태를 확인한 뒤 다시 평가하십시오.',
    hiddenTitle: '자동 합격 없음 · 가린 곳이 있습니다',
    /** 자동 합격을 열지 않는 버전: 가림 때문에 자동 합격이 없는 것처럼 말하지 않는다. 다음 줄에 버전의 문장이 온다. */
    maskedTitle: '가린 곳이 있습니다',
    masked: '가린 곳의 불량은 모델이 볼 수 없습니다.',
    heldTitle: '자동 합격 보류 중 · 운영 모델을 다시 평가하십시오',
    /** 판 0은 영역을 정하기 전의 안쪽 번호라 적지 않는다 */
    evaluated: (model: string, revision: number) =>
      revision
        ? `운영 모델 ${josa(model, '은/는')} 지금 검사 영역(판 ${n(revision)})으로 평가되었습니다.`
        : `운영 모델 ${josa(model, '은/는')} 지금 검사 영역으로 평가되었습니다.`,
    held: (model: string) =>
      `검사 영역이 바뀐 뒤 운영 모델 ${josa(model, '을/를')} 다시 평가하지 않았습니다. 다시 평가할 때까지 합격으로 볼 사진도 재검으로 보냅니다.`,
    heldNoTest:
      '이 모델에는 학습 때 따로 둔 시험 사진이 없어 다시 평가할 수 없습니다. 새 검사 영역으로 다시 학습하십시오.',
    noModel:
      '운영 모델이 없습니다. 운영 모델을 지정하면 그 모델이 어느 검사 영역으로 평가되었는지 여기에 보입니다.',
    reevaluate: '운영 모델 다시 평가',
    reevaluating: '다시 평가하는 중…',
    reevaluated: (revision: number) =>
      revision
        ? `검사 영역 판 ${n(revision)}의 평가 결과를 저장했습니다.`
        : '현재 검사 영역의 평가 결과를 저장했습니다.',
    editing: '편집 중인 영역은 아직 평가되지 않았습니다',
    saveFirst: '다시 평가하려면 아래에서 검사 영역을 저장하거나 변경을 취소하십시오.',
  },

  /* 도구 */
  tools: '그리기 도구',
  tool: {
    select: '선택',
    includeRect: '검사 영역 □',
    includePolygon: '검사 영역 ⬠',
    excludeRect: '제외 영역 □',
    excludePolygon: '제외 영역 ⬠',
  },
  toolHelp: {
    select: '도형을 눌러 고르고, 끌어서 옮기거나 꼭짓점을 끌어 모양을 바꿉니다. Delete로 지웁니다.',
    rect: '사진 위를 끌어 사각형을 그립니다.',
    polygon:
      '꼭짓점마다 누르고 첫 점을 누르거나 Enter로 닫습니다. Backspace는 마지막 점을 지우고 Esc는 그리기를 취소합니다.',
  },
  pan: '확대한 사진은 스페이스를 누른 채 끌거나 가운데 단추로 끌어 옮깁니다.',
  modelView: '모델이 보는 사진',
  modelViewNote:
    '가린 곳을 회색으로 칠한 모습입니다. 저장 전에는 이 화면에서 그린 영역으로 미리 봅니다.',
  photosFailed: '검사 영역을 확인할 사진 목록을 불러오지 못했습니다.',
  previewHelp: '도형을 고치려면 ‘모델이 보는 사진’을 끄십시오.',
  previewLoading: '모델에 입력할 사진을 불러오고 있습니다.',
  previewFailed:
    '모델에 입력할 사진을 불러오지 못했습니다. 검사 영역을 다시 불러온 뒤 확인하십시오.',
  previewRetry: '검사 영역 다시 불러오기',
  modelViewServer: '서버가 만든 모델 입력입니다.',
  photoPosition: (i: number, total: number) => `사진 ${n(i)} / ${n(total)}`,
  prevPhoto: '이전 사진',
  nextPhoto: '다음 사진',
  photoHint:
    '다른 사진에서도 영역이 맞는지 넘겨 보며 확인하십시오. 영역은 사진 크기에 대한 비율로 저장됩니다.',
  stageAria: (name: string) => `${name} 위의 검사 영역 편집`,

  /* 목록 */
  includeTitle: '검사 영역',
  includeNone: '그린 검사 영역이 없어 사진 전체를 검사합니다.',
  includeExceptMasked: '가린 곳을 뺀 나머지 부분을 검사합니다.',
  includeWithExclusions: '사진 전체에 아래의 제외 영역 규칙을 적용합니다.',
  includeItem: (i: number, kind: 'rect' | 'polygon') =>
    `검사 영역 ${n(i)} · ${kind === 'rect' ? '사각형' : '다각형'}`,
  excludeTitle: '제외 영역',
  excludeNone: '제외 영역이 없습니다.',
  excludeItem: (i: number) => `제외 영역 ${n(i)}`,
  excludeName: '이름',
  excludeNamePlaceholder: '예: 날짜 인쇄, 고정 지그',
  remove: '지우기',
  removeAria: (what: string) => `${what} 지우기`,
  select: (what: string) => `${what} 고르기`,

  outsideTitle: '검사 영역 밖',
  handlingLabel: '처리',
  handling: {
    review: '재검으로 보냄',
    mask: '가리고 검사하지 않음',
  },
  handlingHelp: {
    review:
      '모델은 이곳도 봅니다. 이곳에서만 불량 후보를 찾으면 불합격 대신 재검으로 보내 사람이 확인합니다. 불량을 놓칠 위험을 줄이기 위한 기본 설정입니다.',
    mask: '학습과 판정 전에 이곳을 회색으로 칠해 모델이 보지 못하게 합니다. 이곳의 불량은 검사하지 않으므로 사유를 남겨야 합니다.',
  },
  hiddenNoPassTitle: '가린 곳이 있으면 자동 합격이 없습니다.',
  hiddenNoPass: '합격 후보도 모두 재검으로 보내 사람이 확인합니다.',
  classificationNote:
    '양품/불량 분류 모델은 불량 위치를 알려 주지 않습니다. 가린 곳을 제외한 사진 전체를 함께 판정합니다.',
  sortingNote: '종류 분류 모델은 가린 곳을 제외한 사진 전체를 보고 종류를 정합니다.',
  classifyReview: '가리지 않고 함께 판정',
  classifyHelp:
    '모델이 이곳도 함께 봅니다. 이곳만 재검으로 보낼 수 없습니다. 불량을 놓칠 위험을 줄이기 위한 기본 설정입니다.',
  reason: '가리는 사유',
  reasonPlaceholder: '예: 부품이 놓이지 않는 고정 지그',
  reasonRequired: '가리는 곳마다 사유를 적으십시오.',
  wholePhoto: '사진 전체',

  /* 저장 */
  note: '변경 메모 (선택)',
  notePlaceholder: '예: 지그 교체로 오른쪽 여백 조정',
  save: '검사 영역 저장',
  saving: '저장하는 중…',
  discard: '변경 취소',
  discardAndReload: '변경을 버리고 최신 판 열기',
  stale: (revision: number) =>
    `다른 사람이 편집했거나 다른 화면에서 저장한 판이 있습니다. 이 초안은 저장할 수 없습니다. 최신 판(${n(revision)})을 열어 변경 내용을 다시 확인하십시오.`,
  saved: (revision: number) =>
    `검사 영역 판 ${n(revision)}${particle(String(revision), '을/를')} 저장했습니다.`,
  unchanged: '바뀐 것이 없습니다.',
  dirty: '저장하지 않은 변경이 있습니다.',
  leaveTitle: '검사 영역에 저장하지 않은 변경이 있습니다',
  leaveBody:
    '지금 이동하면 그리던 도형과 변경 내용이 사라집니다. 보관하려면 이 화면에서 검사 영역을 저장하십시오.',
  saveEffectSorting:
    '실시간 검사는 다음 사진부터 새 영역을 씁니다. 새 영역에서 종류가 맞게 분류되는지 확인하십시오.',
  saveEffect:
    '검사 영역의 모양이나 처리 방식을 바꾸면 이전 평가와 현장 근거를 쓸 수 없습니다. 현장 근거는 영역별로 따로 셉니다. 바꾼 뒤에는 새 영역으로 다시 평가하십시오. 실시간 검사는 다음 사진부터 새 영역을 씁니다.',
  saveEffectHidden:
    '가린 곳이 있는 동안 자동 합격이 없습니다. 합격 후보도 모두 재검으로 보냅니다. 영역의 모양이나 처리 방식을 바꾸면 이전 평가와 현장 근거를 쓸 수 없습니다. 실시간 검사는 다음 사진부터 새 영역을 씁니다.',
  confirmMaskTitle: '가린 곳의 불량은 검사하지 않습니다',
  confirmMaskBody: (count: number) =>
    `가리는 곳이 ${n(count)}곳 있습니다. 그곳의 불량은 모델이 볼 수 없으므로 자동 합격 없이 합격 후보를 모두 재검으로 보냅니다. 사유를 확인하고 저장하십시오.`,
  /** 자동 합격을 열지 않는 버전 */
  confirmMasked: (count: number) =>
    `가리는 곳이 ${n(count)}곳 있습니다. 그곳의 불량은 모델이 볼 수 없습니다. 합격 후보는 사람이 확인합니다. 사유를 확인하고 저장하십시오.`,
  confirmMaskSorting: (count: number) =>
    `가리는 곳이 ${n(count)}곳 있습니다. 모델은 그곳을 보지 않고 종류를 정합니다. 사유를 확인하고 저장하십시오.`,
  confirmMaskOk: '가린 채로 저장',
  confirmMaskKeep: '돌아가 고치기',
  conflictTitle: '가린 곳과 겹치는 불량 표시가 있습니다',
  conflictBody: (count: number) =>
    `불량을 표시한 사진 ${n(count)}장이 가린 곳과 겹칩니다. 그곳을 재검으로 바꾸거나 표시를 고치십시오. 가린 곳의 불량으로 학습하면 모델이 회색을 불량으로 배웁니다.`,
  conflictMore: (more: number) => `외 ${n(more)}장`,
  polygonOpen: '그리던 다각형을 닫거나 취소한 뒤 저장하십시오.',
  tooMany: '검사 영역과 제외 영역은 각각 16곳까지 그릴 수 있습니다.',
  tooSmall: '너무 작은 도형은 그리지 않았습니다.',

  /* 이력 */
  historyTitle: '변경 이력',
  historyNone: '아직 바꾼 적이 없습니다. 지금은 사진 전체를 검사합니다.',
  historyCols: ['판', '바꾼 시각', '바꾼 사람', '내용', '그때 운영 모델', '메모'] as const,
  historyContent: (include: number, exclude: number, masked: boolean, whole: boolean) =>
    whole
      ? '사진 전체'
      : `검사 영역 ${include ? `${n(include)}곳` : '사진 전체'} · 제외 ${n(exclude)}곳${masked ? ' · 가림' : ''}`,
  when: (iso: string) => formatDateTime(iso),
  none: '—',
  current: '현재',

  legendTitle: '사진 위 표시',
  legend: {
    include: '검사 영역',
    review: '재검으로 보내는 곳',
    together: '함께 판정하는 곳',
    mask: '가린 곳',
  },
} as const;
