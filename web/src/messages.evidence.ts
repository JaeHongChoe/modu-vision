import { formatUnix } from './domain/format';

/**
 * 자동 합격의 근거와 그 결과(사람 확인), 목표 미검률 설정. 어조는 합니다체.
 * 용어(messages.ts 머리의 용어집과 같다): 자동 합격(사람 확인 없이 합격으로 판정), 재검(사람에게 보낸 사진, 목록은 재검 목록),
 * 놓친 불량(작업 화면의 말. 담당자 설정에서만 "목표 미검률"), 따로 확인한 불량(학습과 독립인 검증 불량).
 * 상한은 검증으로 계산한 값이다. "보증", "확실히" 같은 말로 쓰지 않는다.
 */

const ko = (n: number) => n.toLocaleString('ko-KR');

export const evidence = {
  title: '자동 합격',
  /** 상태 표시: 색과 함께 글자로 말한다 */
  state: {
    open: '허용',
    held: '보류',
    released: '담당자 허용',
    goodOnly: '불량 검증 없음',
    unverified: '불량 미검증 · 합격 허용',
  },
  /** 블록 첫 줄: 작업자의 말로 한 문장. 숫자는 근거 보기 안에 둔다. */
  summary: {
    held: {
      scratch_initialization: '사전 학습 파일 없이 만든 모델이라 자동 합격을 보류했습니다.',
      insufficient_localization: '검증에서 결함 위치를 충분히 찾지 못해 자동 합격을 보류합니다.',
      miss_bound_exceeded:
        '확인한 불량 사진이 아직 적어, 모델이 양품으로 본 사진도 사람이 확인합니다.',
      independent_defect_missed:
        '따로 확인한 불량 중 모델이 놓친 것이 있어, 모델이 양품으로 본 사진도 사람이 확인합니다.',
      calibration_defect_missed:
        '기준을 정한 사진에서 모델이 놓친 불량이 있어, 모델이 양품으로 본 사진도 사람이 확인합니다.',
      no_independent_defect_check:
        '따로 확인한 불량 사진이 없어, 모델이 양품으로 본 사진도 사람이 확인합니다.',
      no_training_pass_cutoff:
        '합격 기준을 정할 불량 사진이 모자라, 모델이 양품으로 본 사진도 사람이 확인합니다.',
      other: '근거가 모자라, 모델이 양품으로 본 사진도 사람이 확인합니다.',
    } as Record<string, string>,
    open: (defects: number) =>
      `따로 확인한 불량 ${ko(defects)}개로 목표를 충족해, 모델이 양품으로 본 사진은 사람 확인 없이 합격으로 처리합니다. 판단이 애매한 사진은 계속 재검으로 보내며, 현장에서 불량을 놓치지 않는다는 보증은 아닙니다.`,
    openNoCount:
      '목표를 충족해, 모델이 양품으로 본 사진은 사람 확인 없이 합격으로 처리합니다. 판단이 애매한 사진은 계속 재검으로 보내며, 현장에서 불량을 놓치지 않는다는 보증은 아닙니다.',
    released: (actor: string, at: string) =>
      `${actor} 계정이 ${at}에 근거가 모자란 채로 자동 합격을 허용했습니다. 모델이 양품으로 본 사진은 사람 확인 없이 합격으로 처리되므로 불량이 통과할 수 있습니다.`,
    unverified:
      '양품 사진만으로 시작해, 불량을 놓치는지 확인하기 전부터 모델이 양품으로 본 사진을 합격으로 처리합니다. 무작위 표본은 사람이 확인하며, 놓친 불량이 확인되면 자동 합격을 닫습니다.',
    closedAgain:
      '현장 확인에서 놓친 불량이 나와 자동 합격을 다시 닫았습니다. 모델이 양품으로 본 사진도 사람이 확인합니다.',
    closedByEvidence:
      '현장 확인 결과로 근거가 목표를 넘어 자동 합격을 다시 닫았습니다. 모델이 양품으로 본 사진도 사람이 확인합니다.',
    goodOnly: (share: string | null) =>
      share
        ? `양품 사진만으로 기준을 정해 불량을 얼마나 놓치는지는 확인하지 않았습니다. 점수가 높은 상위 ${share}의 사진은 사람이 확인합니다.`
        : '양품 사진만으로 기준을 정해 불량을 얼마나 놓치는지는 확인하지 않았습니다. 점수가 높은 사진은 사람이 확인합니다.',
  },
  /** 보류 중 진행 한 줄 */
  progress: (more: number) => `불량 ${ko(more)}개 더 확인되면 자동 합격을 엽니다`,
  progressCount: (have: number, goal: number) => `${ko(have)} / ${ko(goal)}개`,
  progressLabel: (have: number, goal: number) =>
    `자동 합격에 필요한 불량 확인 ${ko(goal)}개 중 ${ko(have)}개`,
  /** 보류·불량 검증 없음의 주 단추 (사진을 바꿀 수 있는 사람에게만) */
  addDefects: '불량 사진 추가',
  addDefectsAfter: '추가한 뒤 다시 학습하면 자동 합격 여부를 새로 판단합니다.',
  /** 검출·분할: 보류는 사진 추가가 아니라 따로 확인한 검사 결과로 풀린다 */
  checkInspections: '검사 결과 확인',
  checkInspectionsAfter:
    '검사자가 따로 확인한 불량 사진이 쌓이면 자동 합격 여부를 새로 판단합니다.',
  /** 처음부터 학습한 모델: 승인 파일 설치 뒤 다시 학습한다 (단계 이름은 학습) */
  retrain: '다시 학습',
  retrainAfter: '관리자에게 사전 학습 파일 설치를 요청한 뒤 다시 학습하십시오.',
  /** 접힘: 숫자와 이유는 여기에만 */
  details: '근거 보기',
  reason: {
    scratch_initialization:
      '승인된 가중치로 다시 학습하거나 담당자가 근거를 검토하고 먼저 허용해야 합니다.',
    insufficient_localization: '결함 위치를 표시한 학습 사진을 보강하고 다시 학습하십시오.',
    miss_bound_exceeded:
      '확인한 불량이 아직 적어, 놓치는 불량이 목표보다 많을 가능성을 배제할 수 없습니다.',
    independent_defect_missed: '따로 확인한 불량 중 합격으로 빠져나간 것이 있습니다.',
    calibration_defect_missed: '합격 기준을 정한 사진에서 합격으로 빠져나간 불량이 있습니다.',
    no_independent_defect_check: '학습과 따로 확인한 불량 사진이 없습니다.',
    no_training_pass_cutoff:
      '학습 사진만으로 합격 기준을 정할 수 없습니다. 불량 사진을 더 넣고 다시 학습하십시오.',
    other: '근거가 부족합니다.',
  } as Record<string, string>,
  fact: {
    checked: '따로 확인한 불량',
    checkedAll: '근거로 센 불량 (검증과 현장)',
    checkedValue: (n: number, caught: number, missed: number) =>
      missed > 0
        ? `${ko(n)}개 (${ko(caught)}개 막음 · ${ko(missed)}개 놓침)`
        : `${ko(n)}개 (모두 막음)`,
    checkedNone: '없음',
    bound: '놓칠 수 있는 비율',
    boundValue: (upper: string, target: string) =>
      `지금 근거로는 ${upper} 이하라고만 말할 수 있습니다 (목표 ${target} 이하)`,
    boundMet: (upper: string, target: string) => `${upper} 이하 (목표 ${target} 이하 · 충족)`,
    boundNone: '계산할 수 없음',
    needed: '자동 합격까지',
    neededValue: (n: number) => `불량 ${ko(n)}개 더 (이후 놓치는 불량이 없을 때)`,
    neededMet: '충족',
    neededUnknown: '합격 기준이 없어 계산하지 않았습니다',
  },
  /** 근거 보기: 검증과 현장 확인을 나눠 센다 */
  field: {
    validation: '학습 때 검증한 불량',
    validationValue: (n: number, missed: number) =>
      n === 0
        ? '없음'
        : missed > 0
          ? `${ko(n)}개 (${ko(missed)}개 놓침)`
          : `${ko(n)}개 (모두 막음)`,
    field: '현장에서 확인한 불량',
    fieldValue: (n: number, caught: number, missed: number) =>
      n === 0
        ? '아직 없음'
        : missed > 0
          ? `${ko(n)}개 (${ko(caught)}개 막음 · ${ko(missed)}개 놓침)`
          : `${ko(n)}개 (모두 막음)`,
    good: (n: number) =>
      `현장에서 양품으로 확인한 ${ko(n)}개는 작업량에는 들어가지만 자동 합격까지 남은 수를 줄이지 않습니다.`,
    order:
      '현장 확인은 들어온 순서로 셉니다. 앞선 사진이 아직 확인되지 않았으면 뒤에서 막은 불량은 그 사진을 확인한 뒤에 더합니다.',
    approximate:
      '부품 번호 없이 들어온 사진은 비슷한 사진끼리 한 개로 묶어 셉니다. 실제 부품 수와 다를 수 있습니다.',
    audit: '연 뒤의 표본 확인',
    auditValue: (bundles: number, caught: number, missed: number, good: number, pending: number) =>
      [
        `${ko(bundles)}개 뽑음`,
        `불량 ${ko(caught)}개 막음`,
        ...(missed > 0 ? [`${ko(missed)}개 놓침`] : []),
        `양품 ${ko(good)}개`,
        ...(pending > 0 ? [`확인 전 ${ko(pending)}개`] : []),
      ].join(' · '),
    auditNone: '아직 뽑힌 사진이 없습니다',
    unsampled: (n: number) =>
      `표본 밖에서 사람이 확인한 ${ko(n)}개는 표시만 하고 근거에는 넣지 않습니다.`,
  },
  /** 다시 닫힌 이유 (근거 보기 안) */
  closed: {
    auditMiss: (n: number) =>
      `표본 확인에서 놓친 불량 ${ko(n)}건이 확인되어 자동 합격을 닫았습니다.`,
    fieldMiss: (n: number) =>
      `현장 확인에서 합격으로 빠져나갈 불량 ${ko(n)}건이 확인되어 자동 합격을 닫았습니다.`,
    evidence: '현장 확인 결과로 놓칠 수 있는 비율이 목표를 넘어 자동 합격을 닫았습니다.',
    at: (when: string) => `${when}에 확인`,
    photo: '그 사진 보기',
  },
  boundNote:
    '비율은 검증 결과로 계산한 보수적인 상한(단측 95%)이며 현장의 놓친 불량 비율을 보증하지 않습니다. 같은 부품을 찍은 사진은 한 개로 셉니다.',
  ranking: {
    title: '재검 목록의 위에서부터 보면',
    lead: (fraction: string, reviewed: number, found: number, total: number) =>
      `검증 사진에서는 재검 목록의 상위 ${fraction}(${ko(reviewed)}장)만 보아도 목록에 있던 불량 ${ko(total)}장 중 ${ko(found)}장을 찾았습니다.`,
    empty:
      '검증 사진의 재검 목록에는 불량이 없었습니다. 불량은 모두 자동 불합격으로 먼저 분류되었습니다.',
    caption:
      '검증 사진에서 잰 값입니다. 자동 불합격으로 먼저 빠진 불량은 이 표에 없습니다. 현장에서도 같은 비율을 보장하지는 않습니다.',
    table: '구간별 표',
    colTop: '목록 상위',
    colReviewed: '확인한 사진',
    colFound: '찾은 불량',
    top: (fraction: string) => `상위 ${fraction}`,
    reviewed: (n: number, total: number) => `${ko(n)} / ${ko(total)}장`,
    found: (n: number, total: number) => `${ko(n)} / ${ko(total)}장`,
  },
  actions: {
    target: '자동 합격 기준 (프로젝트 설정)',
    managerOnly: '자동 합격 기준과 먼저 허용은 이 프로젝트의 담당자가 프로젝트 설정에서 정합니다.',
    release: '근거가 모자라도 먼저 허용…',
    revoke: '허용 해제',
    revoked: '자동 합격 허용을 해제했습니다.',
    released: '자동 합격을 허용했습니다. 감사 기록에 남았습니다.',
    failed: '변경하지 못했습니다.',
    releaseLead:
      '근거가 목표에 미치지 못한 채로 자동 합격을 허용할 수 있습니다. 허용한 계정과 시각이 감사 기록에 남습니다.',
    releaseNotLatest: '먼저 허용은 가장 최근 모델에만 할 수 있습니다.',
    /** 서버가 이 사유로는 먼저 허용을 받지 않는다 (작업마다 다르다) */
    releaseRefused: {
      miss_bound_exceeded:
        '검출·영역 분할은 근거가 모자라다는 이유로 먼저 허용할 수 없습니다. 검사자가 따로 확인한 불량 사진이 쌓이면 자동 합격이 열립니다.',
      insufficient_localization:
        '결함 위치를 충분히 찾지 못한 모델은 먼저 허용할 수 없습니다. 이름표를 고치고 다시 학습하십시오.',
      scratch_initialization:
        '사전 학습 없이 학습했다는 이유로는 이 작업에서 먼저 허용할 수 없습니다. 다시 학습하십시오.',
      other: '이 보류 사유로는 먼저 허용할 수 없습니다.',
    },
  },
  /** 일하는 화면(검사 결과·한 장씩 확인·오늘)의 한 줄 */
  held: {
    line: '자동 합격 보류 중 — 모델이 양품으로 본 사진도 확인합니다.',
    count: (n: number) => `이 검사에서 그렇게 재검이 된 사진 ${ko(n)}장.`,
    link: '근거 보기',
  },
  release: {
    title: '근거가 부족한 상태에서 자동 합격을 허용합니다',
    lead: '허용하면 모델이 양품으로 본 사진은 사람의 확인 없이 합격으로 판정되며, 불량이 그대로 통과할 수 있습니다. 지금의 근거와 허용한 계정·시각이 감사 기록에 남습니다.',
    facts: '지금의 근거',
    model: '모델',
    target: '목표 미검률',
    checked: '따로 확인한 불량',
    checkedValue: (n: number, missed: number) => `${ko(n)}개 (놓침 ${ko(missed)}개)`,
    bound: '놓칠 수 있는 비율 (상한)',
    boundValue: (upper: string) => `최대 ${upper}`,
    needed: '목표까지 더 필요한 불량',
    neededValue: (n: number) => `${ko(n)}개`,
    confirmWord: '자동 합격 허용',
    typeLabel: (word: string) => `계속하려면 '${word}'를 그대로 입력하십시오.`,
    mismatch: '입력한 문구가 다릅니다.',
    keep: '취소',
    confirm: '허용',
    stale: '그 사이 근거가 바뀌었습니다. 화면을 새로 읽었으니 다시 확인하십시오.',
  },
  /** 오늘의 알림 (담당자에게만, 프로젝트 하나에 하나) */
  notice: {
    goodOnlyFirstMiss: (project: string) =>
      `${project}: 양품만으로 시작한 뒤 처음으로 놓친 불량이 확인되어 자동 합격을 닫았습니다.`,
    closedByMiss: (project: string) =>
      `${project}: 표본 확인에서 놓친 불량이 확인되어 자동 합격을 다시 닫았습니다.`,
    closed: (project: string) =>
      `${project}: 현장 확인 결과로 근거가 목표를 넘어 자동 합격을 닫았습니다.`,
    missStillOpen: (project: string) =>
      `${project}: 놓친 불량 1건이 확인되었습니다. 근거가 아직 목표 안이라 자동 합격은 열린 채입니다.`,
    missWhileHeld: (project: string) =>
      `${project}: 표본 확인에서 놓친 불량이 또 확인되었습니다. 자동 합격은 계속 닫혀 있습니다.`,
    opened: (project: string) =>
      `${project}: 현장에서 확인한 불량으로 근거가 목표를 충족해 자동 합격을 열었습니다.`,
    /** 열림의 근거 (서버 gate의 근거로 센 불량과 놓친 수) */
    openedBasis: (defects: number, misses: number) =>
      misses > 0
        ? ` 근거: 검증과 현장에서 확인한 불량 ${ko(defects)}개 중 놓친 것 ${ko(misses)}개.`
        : ` 근거: 검증과 현장에서 확인한 불량 ${ko(defects)}개, 놓친 것 없음.`,
    /** 라인 결정의 사진 (새 창) */
    linePhoto: '라인 사진 보기',
    at: (when: string) => ` (${when})`,
    evidence: '근거 보기',
    photo: '그 사진 보기',
    dismiss: '알림 닫기',
    dismissAria: (project: string) => `${project} 알림 닫기`,
  },
  /** 오늘·이어하기의 자동 합격 표시 (프로젝트 요약의 보류 여부) */
  flag: {
    held: '자동 합격 보류',
    open: '자동 합격 허용',
  },
  /** 한 장씩 확인·검사 목록의 표본 표시 */
  audit: {
    tag: '표본 확인',
    why: '모델을 계속 점검하려고 무작위로 뽑은 사진입니다. 불량으로 보여서 고른 것이 아닙니다.',
  },
  /** 프로젝트 설정 */
  settings: {
    title: '자동 합격 기준',
    lead: '모델이 사람의 확인 없이 합격으로 판정해도 되는지를 정하는 목표입니다. 담당자만 바꿀 수 있습니다.',
    missLabel: '목표 미검률 (%)',
    missHint: (n: string) =>
      `불량 100개 중 합격으로 빠져나갈 수 있는 수를 ${n}개 이하로 하려는 목표입니다. 0.1~50 사이로 입력하십시오.`,
    missEffect:
      '바꾸면 자동 합격의 허용 여부만 새 목표로 다시 판단합니다. 모델과 판정 점수는 그대로이며, 담당자가 먼저 허용한 기록은 해제됩니다.',
    shareLabel: '확인으로 보낼 양품 비율 (%)',
    shareHint: (n: string) =>
      `이상 영역 모델이 점수가 높은 양품 중 상위 ${n}%를 사람이 확인하도록 기준을 정합니다. 다음 학습부터 적용됩니다.`,
    shareRange: '0~100 사이로 입력하십시오.',
    missRange: '0.1 이상 50 이하로 입력하십시오.',
    save: '저장',
    saved: '저장했습니다. 결과 화면의 자동 합격 판단에 반영됩니다.',
    savedShare: '저장했습니다. 다음 학습부터 적용됩니다.',
    current: (target: string) => `지금 목표 ${target}`,
    auditLabel: '표본 확인 비율 (%)',
    auditHint:
      '자동 합격을 연 뒤에도 모델이 판정한 사진 중 이 비율을 무작위로 뽑아 사람이 확인합니다. 1~100 사이로, 기본은 5입니다.',
    auditCaveat:
      '표본이 작아도 놓친 불량 한 건은 나오는 즉시 알려 자동 합격을 닫습니다. 다만 모델이 조금씩 나빠지는 것은 아주 많은 사진을 검사한 뒤에야 드러납니다.',
    auditRange: '1~100 사이의 정수로 입력하십시오.',
    auditSecond: (n: number) => `두 사람 확인 비율(${n}%)이 더 크면 그 비율로 뽑습니다.`,
    modeLabel: '양품만으로 학습한 모델의 시작',
    mode: {
      pass_while_unverified: {
        label: '미검증 상태에서 합격 허용 (기본)',
        cost: () =>
          '양품 확인 일이 바로 줄지만, 첫 놓친 불량이 확인될 때까지 불량이 합격으로 나갈 수 있습니다.',
      },
      hold_until_verified: {
        label: '검증될 때까지 보류',
        cost: (n: number, target: string) =>
          `합격 사진도 사람이 모두 확인해야 하며, 놓친 불량 없이 불량 ${ko(n)}개를 확인해야 자동 합격이 열립니다(목표 미검률 ${target} 기준).`,
      },
    },
    fieldSave: '표본 설정 저장',
    fieldSaved: '저장했습니다. 다음 검사부터 이 비율로 뽑습니다.',
  },
  /** 재검 목록의 순서와 사진마다의 불량 가능성 (서버의 defectScore와 같은 정의) */
  order: {
    label: '확인 순서',
    ranked: '불량 가능성이 높은 순서',
    rankedHint: '재검 목록은 모델이 불량일 가능성이 높다고 본 사진부터 놓입니다.',
    column: '불량 가능성',
    sortedAria: '불량 가능성이 높은 순서로 정렬됨',
    level: { must: '점수 없음', high: '높음', mid: '보통', low: '낮음' },
    mustTitle: '모델이 점수를 매기지 못한 사진입니다. 사람이 꼭 확인합니다.',
    score: (pct: number) => `불량 가능성 점수 ${pct} / 100`,
    plain: '번호 순서',
  },
};

/** 웹 표시용 시각 (초 단위 기록) */
export const evidenceTime = (at: number): string =>
  (at > 0 ? formatUnix(at) : null) ?? '기록 시각 미상';
