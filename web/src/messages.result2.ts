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
    use: '이 모델을 쓸 수 있는가',
    /** 큰 글자 하나: 합격 후보가 될 불량. 합격선이 없는 모델에는 `놓침` 대신 `양품으로 봄`이라고 쓴다 */
    missed: (
      defects: number | null | undefined,
      missed: number,
      unit: '장' | '곳' | '개' = '장',
      called = false,
    ) => {
      const all = defects == null ? '불량' : `불량 ${n(defects)}${unit} 중`;
      if (!missed && unit !== '장')
        return `불량 ${n(defects ?? 0)}${josa(unit, '을/를')} 모두 찾았습니다.`;
      if (!missed) return `${all} ${called ? '양품으로 본' : '놓친'} 사진이 없습니다.`;
      return `${all} ${n(missed)}${josa(unit, '을/를')} ${called ? '양품으로 보았습니다' : '놓쳤습니다'}.`;
    },
    tooFew: '사진이 적어 판단할 수 없습니다.',
    unknown: '판단할 수 없습니다.',
    /** 지정과 학습을 할 수 없는 사람에게 */
    // 자동 합격을 보류해도 불합격으로 판정한 사진은 표본을 빼고 사람에게 가지 않는다.
    replacing: '불합격 외의 사진은 모두 사람이 확인합니다. 담당자가 모델을 교체합니다.',
    checkingBadge: '확인 중',
    addPhotos: '사진 추가',
    addClass: { defect: '불량 사진 추가', good: '양품 사진 추가' },
    addLabel: (label: string) => `‘${label}’ 사진 추가`,
    openSettings: '학습 설정 열기',
    openRecords: '평가 기록 확인',
    openMissed: '놓친 불량 사진 보기',
    /** 합계가 맞는 표 하나 */
    table: {
      caption: '평가 사진에 대한 모델 판단',
      truth: '실제',
      defect: (count: number) => `불량 ${n(count)}장`,
      good: (count: number) => `양품 ${n(count)}장`,
      passed: '합격 후보',
      called: '양품으로 봄 · 사람이 확인',
      review: '재검',
      rejected: '불합격',
      missedTag: '놓침',
      openTag: '사진 보기',
      foundTag: '찾음',
      overcallTag: '과검출',
    },
    bound: (upper: string) => `놓칠 수 있는 비율 최대 ${upper}%`,
    boundBasis: '95% 신뢰, 번호 없는 사진 포함',
    /** 상한을 센 수. 같은 부품의 사진을 묶어 센 수가 불량 사진 수보다 적으면 `독립 불량`이다 */
    boundOnPhotos: (count: number) => `불량 ${n(count)}장 기준`,
    boundOnParts: (count: number) => `독립 불량 ${n(count)}건 기준`,
    badge: {
      ready: '평가 통과',
      caution: '확인 필요',
      held: '합격 후보 확인',
      improve: '검사 부적합',
    },
    verdict: {
      ready: '운영 모델로 지정할 수 있습니다',
      caution: '사람 확인을 함께 운영해야 합니다',
      held: '합격 후보도 사람이 확인합니다',
      improve: '이 모델로 검사하지 마십시오',
    },
    verdictWhy: {
      ready: '평가에서 놓친 불량이 없습니다.',
      caution: '지정하려면 사유를 남겨야 합니다.',
      held: '자동 합격의 근거가 아직 모자랍니다.',
      improve: '불량을 찾는 비율이 낮아 폴더 검사 화면에서 시험·운영 검사를 시작할 수 없습니다.',
    },
    /** 승인된 사전 학습 파일 없이 학습해 지정할 수 없는 모델의 이유 (불량을 찾는 비율과 무관) */
    trialOnly: '비운영 검사만 가능합니다',
    trialScope: '운영 → 검사에서 시험할 수 있습니다. 결과로 출하 여부를 결정하지 마십시오.',
    afterSettings: '서버에서 사전 학습을 켠 뒤 승인된 파일로 다시 학습합니다.',
    verdictWhyBoxLimit: '박스 수가 한도를 넘은 사진이 있어 불량을 찾는 비율을 확인하지 못했습니다.',
    verdictWhyPretrained: '승인된 사전 학습 파일 없이 학습한 모델이라 운영 검사에 쓸 수 없습니다.',
    /** 합격 기준을 정하지 못하는 모델 */
    verdictWhyNeverOpens: '이 모델에는 합격 기준이 없습니다.',
    /** 평가 사진에 불량이 없어 조건부일 때의 이유 */
    noDefects: '평가 사진에 불량이 없어 놓치는지 확인하지 못했습니다.',
    review: '사람이 얼마나 확인하는가 · 운영 검사 예상',
    reviewValue: (perThousand: number) => `약 ${n(perThousand)}장`,
    reviewNone: '사람 확인 예측이 아직 없습니다',
    reviewAll: '신규 부품 전부',
    reviewHeldAll: '자동 합격 보류 중 · 자동 불합격 기준이 없어 모든 사진을 재검합니다.',
    reviewAllSub:
      '적용 비율 100% · 새 부품 사진은 모두 사람이 확인합니다. 팀에서는 표본 확인과 두 사람 확인 중 높은 비율을 씁니다.',
    reviewSub: '1,000장 중 · 불량 비율이 평가 사진과 같을 때',
    improveAdd: '놓친 불량과 비슷한 사진 더하기',
    improveAdvanced: '고급 학습으로 다시 학습',
    /** 접힘의 이름 */
    folds: {
      criterion: '판정 기준과 점수 분포',
      before: '기준 적용 전 판정과 상세 수치',
      records: '운영 모델과 평가 기록 보기',
    },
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
    verdictMissed: (missed: number) => `불량 ${n(missed)}장이 합격 후보입니다.`,
    allWarnings: '다른 주의 사항 보기',
    /** 놓친 불량은 없고 위치만 놓친 검출·분할 모델 (경고 전문은 자세히 안에 있다) */
    verdictLocations: (photos: number) =>
      `놓친 불량은 없지만 불량 사진 ${n(photos)}장에서 표시한 불량 자리를 찾지 못했습니다.`,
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
