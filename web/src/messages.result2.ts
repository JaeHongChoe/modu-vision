/**
 * 결과 확인(3차): 숫자와 그림이 먼저 오는 결과 화면, 운영 구간을 확대한 점수 분포, 검출 오판정 사진 격자,
 * 그림 먼저인 운영 모델 지정 창의 문구. 용어는 messages.ts 머리말의 용어집을 따른다
 * (놓친 불량 / 과검출 / 재검 / 합격 / 불합격 / 확신도 / 검증 사진 / 운영 모델 / 불량 종류 / 박스).
 */
import { josa } from './domain/josa';

const n = (v: number) => v.toLocaleString('ko-KR');

export const result2 = {
  /* 결과 화면 맨 위: 품질 담당자가 먼저 읽는 세 가지 */
  decision: {
    label: '판단 요약',
    use: '이 모델을 쓸 수 있는가',
    prepare: '운영 준비로 이동',
    miss: '무엇을 놓치는가',
    review: '사람이 얼마나 확인하는가 · 운영 검사 예상',
    verdict: {
      ready: '운영 모델로 지정할 수 있습니다',
      caution: '조건부: 사람 확인을 함께 운영해야 합니다',
      held: '지정할 수 있으나 합격 후보도 사람이 확인합니다',
      improve: '이 모델로 검사하지 마십시오',
    },
    active: '현재 운영 모델입니다',
    requestDesignation: '프로젝트 소유자나 관리자에게 지정을 요청하십시오',
    heldWith: (title: string) => `${title}. 합격 후보도 사람이 확인합니다.`,
    verdictWhy: {
      ready: '평가에서 놓친 불량이 없습니다.',
      caution: '평가에서 놓친 불량이 있습니다. 지정하려면 사유를 남겨야 합니다.',
      held: '자동 합격의 근거가 아직 모자랍니다.',
      improve: '불량을 찾는 비율이 낮아 폴더 검사 화면에서 시험·운영 검사를 시작할 수 없습니다.',
    },
    /** 승인된 사전 학습 파일 없이 학습해 지정할 수 없는 모델의 이유 (불량을 찾는 비율과 무관) */
    trialOnly: '비운영 검사만 가능합니다',
    trialScope: '운영 → 검사에서 시험할 수 있습니다. 결과로 출하 여부를 결정하지 마십시오.',
    afterSettings: '서버에서 사전 학습을 켠 뒤 승인된 파일로 다시 학습합니다.',
    settingsTitle: '운영 검사 준비',
    verdictWhyBoxLimit: '박스 수가 한도를 넘은 사진이 있어 불량을 찾는 비율을 확인하지 못했습니다.',
    verdictWhyPretrained: '승인된 사전 학습 파일 없이 학습한 모델이라 운영 검사에 쓸 수 없습니다.',
    /** 합격 기준을 정하지 못하는 모델 */
    verdictWhyNeverOpens: '이 모델은 사진을 늘려도 자동 합격이 열리지 않습니다.',
    /** 평가 사진에 불량이 없어 조건부일 때의 이유 */
    activeNoDefects: '평가 사진에 불량이 없어 놓치는지 확인하지 못했습니다.',
    verdictWhyNoDefects:
      '평가 사진에 불량이 없어 놓치는지 확인하지 못했습니다. 지정하려면 사유를 남겨야 합니다.',
    missedValue: (missed: number, total: number, unit: string) =>
      total > 0 ? `${n(missed)} / ${n(total)}${unit}` : `${n(missed)}${unit}`,
    missedNone: '평가에서 놓친 불량 없음',
    missedSome: (pct: string) => `평가한 불량 중 놓친 비율 ${pct}`,
    missedUnknown: '평가 사진에 불량이 없어 잴 수 없습니다',
    missedAbsent: '저장된 평가에서 놓친 불량 수를 확인할 수 없습니다.',
    missedNoTotal: '평가에서 놓친 불량이 있습니다. 전체 불량 수는 알 수 없습니다.',
    unmeasured: '측정 불가',
    missedUpper: (field: boolean, defects: number, missed: number, upper: string) =>
      `${field ? '현장' : '독립 확인'} 불량 부품 ${n(defects)}개 중 놓침 ${n(missed)}개 · 놓칠 수 있는 비율 ${upper} 이하(95% 신뢰)`,
    reviewValue: (perThousand: number) => `약 ${n(perThousand)}장`,
    reviewNone: '사람 확인 예측이 아직 없습니다',
    reviewAll: '신규 부품 전부',
    reviewHeldAll: '자동 합격 보류 중 · 자동 불합격 기준이 없어 모든 사진을 재검합니다.',
    reviewAllSub:
      '적용 비율 100% · 새 부품 사진은 모두 사람이 확인합니다. 팀에서는 표본 확인과 두 사람 확인 중 높은 비율을 씁니다.',
    reviewSub: '1,000장 중 · 불량 비율이 평가 사진과 같을 때',
    reviewDense: (pct: string) => `검증 사진의 ${pct}가 재검 또는 불합격으로 갑니다`,
    improveTitle: '모델 개선',
    improveLead: '이 결과로는 검사를 시작하지 않습니다. 아래 중 하나부터 하십시오.',
    improveAdd: '놓친 불량과 비슷한 사진 더하기',
    improveAddHint: '사진과 이름표에서 불량 사진을 추가하고 박스를 그린 뒤 다시 학습하십시오.',
    improveMaskHint:
      '사진과 이름표에서 불량 사진을 추가하고 불량 영역을 표시한 뒤 다시 학습하십시오.',
    improveAdvanced: '고급 학습으로 다시 학습',
    improveAdvancedHint: '입력 크기와 학습 횟수를 늘리거나 다른 모델을 시험합니다.',
    improveCompare: '학습 기록과 비교',
    improveCompareHint: '이전 모델과 놓친 불량 수를 나란히 봅니다.',
  },

  /* 점수 분포의 확대 */
  chart: {
    binRange: (from: string, to: string) => `${from}~${to}%`,
    belowRange: (from: string) => `${from}% 미만`,
    overviewCaption: '전체 범위(0~100%) · 음영이 확대한 구간',
    overviewLabel: (from: string) => `전체 범위의 점수 분포. ${from}% 이상을 확대해 보고 있습니다.`,
    zoomFocus: (from: string) => `운영 구간 확대 (${from}~100%)`,
    zoomFull: '전체 범위 (0~100%)',
    zoomLabel: '점수 축',
    zoomNote: (from: string, below: number) =>
      below > 0
        ? `확신도가 ${from}% 이상에 몰려 있어 그 구간을 확대했습니다. 그 아래 사진 ${n(below)}장은 왼쪽 칸에 모았습니다.`
        : `확신도가 ${from}% 이상에 몰려 있어 그 구간을 확대했습니다.`,
    thresholdValue: (value: string, pct: string) => `${value} (${pct}%)`,
  },

  /* 검출 오판정 사진 격자 */
  mistakes: {
    title: '놓치거나 잘못 검출한 사진',
    missingTruth: '학습할 때의 정답 박스 기록을 찾을 수 없습니다.',
    partial: (shown: number) =>
      shown
        ? '저장된 평가의 일부를 읽을 수 없어 목록이 완전하지 않습니다. 놓치거나 잘못 검출한 사진이 더 있을 수 있습니다.'
        : '저장된 평가의 일부를 읽을 수 없어 놓치거나 잘못 검출한 사진을 모두 확인할 수 없습니다. 오류가 없다는 뜻이 아닙니다.',
    currentTruth: '현재 편집 중인 박스 (실선)',
    legacy:
      '학습 당시의 사진과 박스가 보관되지 않았습니다. 현재 사진과 박스는 평가할 때와 다를 수 있습니다.',
    filterKind: '오류 종류',
    filterClass: '불량 종류',
    kindAll: '전체',
    kindMissed: '위치를 찾지 못한 불량이 있는 사진',
    kindFalse: '놓친 박스 없이 잘못 검출한 사진',
    boxNote:
      '잘못 검출한 박스에는 중복 검출도 포함합니다. 과검출은 양품을 불합격으로 판정한 사진 수입니다.',
    classAll: '모든 종류',
    shown: (from: number, to: number, total: number) =>
      total === 0 ? '해당하는 사진이 없습니다.' : `${n(total)}장 중 ${n(from)}~${n(to)}번째`,
    prev: '이전 쪽',
    next: '다음 쪽',
    page: (p: number, pages: number) => `${n(p)} / ${n(pages)}쪽`,
    open: (file: string) => `${file} 크게 보기`,
    counts: (missed: number, falseCount: number) =>
      [
        missed > 0 ? `놓친 박스 ${n(missed)}개` : null,
        falseCount > 0 ? `잘못 검출 ${n(falseCount)}개` : null,
      ]
        .filter(Boolean)
        .join(' · '),
    caption: (missed: number, falseCount: number, classes: string) =>
      [
        missed > 0 ? `놓친 박스 ${n(missed)}개` : null,
        falseCount > 0 ? `잘못 검출한 박스 ${n(falseCount)}개` : null,
        classes ? `불량 종류 ${classes}` : null,
      ]
        .filter(Boolean)
        .join(' · '),
    howTo: '사진을 누르면 크게 볼 수 있습니다. 좌우 화살표 키로 이전·다음 사진을 봅니다.',
    howToSingle: '사진을 누르면 크게 볼 수 있습니다.',
    noFilterMatch: '조건에 맞는 사진이 없습니다. 거르기 조건을 바꾸십시오.',
  },

  /* 운영 모델 지정 창: 그림 먼저 */
  designate: {
    figures: '검증 결과',
    missed: '놓친 불량',
    overcalls: '과검출',
    defects: '검증 불량',
    candidate: '새 모델',
    current: '지금 운영 모델',
    verdictOk: '평가에서 놓친 불량이 없습니다.',
    verdictHeld: '자동 합격 보류 중입니다. 합격 후보도 사람이 확인합니다.',
    splitRisk: (test: number, validation: number) =>
      `합격 후보로 본 불량 · 시험 ${n(test)}장 · 검증 ${n(validation)}장`,
    verdictMissed: (missed: number, needsReason: boolean) =>
      needsReason
        ? `불량 ${n(missed)}장이 합격 후보입니다. 지정하려면 사유를 적으십시오.`
        : `불량 ${n(missed)}장이 합격 후보입니다.`,
    /** 놓친 불량은 없고 위치만 놓친 검출·분할 모델 (경고 전문은 자세히 안에 있다) */
    verdictLocations: (photos: number) =>
      `놓친 불량은 없지만 불량 사진 ${n(photos)}장에서 표시한 불량 자리를 찾지 못했습니다.`,
    verdictReason: '지정하려면 사유를 적으십시오.',
    verdictNone: '이 모델이 불량을 잡는지 확인하지 못했습니다.',
    details: '자세히: 바뀌는 것과 판정 기준',
    vs: (a: string, b: string) => `${a} → ${josa(b, '으로/로')}`,
  },

  /* 검출 학습 안내 (그림 먼저): 학습 화면의 불량 위치 검출 안내 */
  location: {
    figurePretrained: '사전 학습 파일',
    figurePretrainedValue: '운영 시 승인된 파일 필요',
    figurePhotos: '불량 종류마다',
    /** 쉬운 공개 자료의 숫자라 시작점으로만 말한다. 충분한 수가 아니다 */
    figurePhotosValue: (perKind: number) => `사진 ${n(perKind)}장이 시작점`,
    figurePhotosShort: (kinds: number) => `모자란 종류 ${n(kinds)}개`,
    figureGuard: '찾는 비율이 낮으면',
    figureGuardValue: '시험·운영 검사 시작 불가',
    details: '자세히',
  },
};
