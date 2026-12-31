import type { RoutingForecast } from './api/generated';
import type { CutoffRemedy } from './api/passEvidence';
import { neverOpens } from './domain/nextStep';
import { regionHold } from './messages.region';
import { formatUnix } from './domain/format';
import { labelRequired, labelRequiredRead } from './messages.evalcharts';
import { release } from './messages.release';
import { classReview, rotatedPassNotOffered, routing } from './messages.routing';

/**
 * 자동 합격의 근거와 그 결과(사람 확인), 놓친 불량 비율 목표 설정. 어조는 합니다체.
 * 용어(messages.ts 머리의 용어집과 같다): 자동 합격(사람 확인 없이 합격으로 판정), 재검(사람에게 보낸 사진, 목록은 재검 목록),
 * 놓친 불량(작업 화면의 말. 담당자 설정에서만 "놓친 불량 비율 목표"), 따로 확인한 불량(학습과 독립인 검증 불량).
 * 상한은 검증으로 계산한 값이다. "보증", "확실히" 같은 말로 쓰지 않는다.
 */

const ko = (n: number) => n.toLocaleString('ko-KR');
const trialScope =
  '폴더 검사에서는 합격 후보도 사람이 확인합니다. 운영 모델로 지정하면 이 예외는 해제됩니다.';
const auditNote = '지금의 근거와 허용한 계정·시각이 감사 기록에 남습니다.';

const foundIn = (source?: string) =>
  source === 'audit'
    ? '표본 확인에서 '
    : source === 'automatic'
      ? '이미 자동 합격한 부품에서 '
      : source === 'held'
        ? '합격을 보류한 부품에서 '
        : '';

export const evidence = {
  title: '자동 합격',
  /** 상태 표시: 색과 함께 글자로 말한다 */
  state: {
    open: '허용',
    held: '보류',
    released: '담당자 허용',
    goodOnly: '불량 검증 없음',
    /** 설정의 시작 방식 이름과 같다 */
    unverified: '불량 검증 없음 · 합격 허용',
  },
  /** 블록 첫 줄: 작업자의 말로 한 문장. 숫자는 근거 보기 안에 둔다. */
  changedRole:
    '양품과 불량을 구분하는 기준이 달라 이전 평가에서 센 불량 수와 놓침 비율을 현재 자동 합격의 근거로 사용할 수 없습니다.',
  summary: {
    held: {
      ...regionHold,
      get inspection_region_hidden() {
        return regionHold.inspection_region_hidden;
      },
      automatic_pass_not_offered: release.automaticPass,
      scratch_initialization: '사전 학습 파일 없이 만든 모델이라 자동 합격을 보류했습니다.',
      rotated_pass_not_offered: rotatedPassNotOffered,
      insufficient_localization:
        '검증에서 불량 위치를 찾는 성능을 충분히 확인하지 못해 자동 합격을 보류합니다.',
      miss_bound_exceeded:
        '현장에서 확인한 결과만으로는 놓친 불량이 목표 범위 안에 있다고 판단할 수 없어 자동 합격을 보류합니다.',
      independent_defect_missed:
        '따로 확인한 불량 중 모델이 놓친 것이 있어, 모델이 합격으로 본 사진도 사람이 확인합니다.',
      calibration_defect_missed:
        '기준을 정한 사진에서 모델이 놓친 불량이 있어, 모델이 합격으로 본 사진도 사람이 확인합니다.',
      no_independent_defect_check:
        '따로 확인한 불량 사진이 없어, 모델이 합격으로 본 사진도 사람이 확인합니다.',
      evidence_check_running:
        '표본 집계를 판정 기록과 대조하고 있습니다. 합격 후보는 재검으로 보냅니다.',
      stored_evaluation_required:
        '지정 모델의 저장 평가가 자동 합격 기준을 충족하지 않아 재검으로 보냅니다.',
      redesignation_confirmation_required:
        '운영 모델을 다시 지정한 뒤 확인한 새 부품만으로는 불량을 놓칠 위험이 목표 이내라고 확인할 수 없어 자동 합격을 보류합니다.',
      normal_label_required: labelRequired,
      normal_label_changed:
        '학습 당시와 양품 이름표가 달라 자동 합격을 보류합니다. 양품 이름표를 확인하고, 새 기준을 사용하려면 다시 학습하십시오.',
      trained_from_nothing:
        '사전 학습 파일 없이 만든 모델이라 합격 기준이 없습니다. 모델이 양품으로 본 사진은 모두 사람이 확인합니다.',
      model_without_pass_cutoff:
        '합격 기준을 정하지 않는 종류의 모델입니다. 모델이 양품으로 본 사진은 모두 사람이 확인합니다.',
      label_added_after_training:
        '학습에 없던 불량 이름표가 붙은 사진이 있어 자동 합격을 보류합니다.',
      more_than_two_labels:
        '이전 버전에서 이름표 3개 이상으로 학습한 모델이라 합격 기준이 없습니다. 모델이 양품으로 본 사진은 모두 사람이 확인합니다.',
      no_training_pass_cutoff:
        '학습할 때 합격 기준을 정하지 못해 모델이 양품으로 본 사진도 사람이 확인합니다.',
      confirmed_pass_miss:
        '합격 후보에서 불량을 확인했습니다. 해당 검사 조건의 놓침 상한이 목표를 넘어 자동 합격을 보류합니다.',
      unmeasured_pass_miss:
        '통계에서 제외한 합격 후보에서 불량을 확인해 자동 합격을 중지했습니다. 해당 판정을 확인하십시오. 놓침이 맞으면 프로젝트 담당자가 다시 학습해 다른 모델을 지정해야 합니다.',
      overdue_audit:
        '확인 기한을 넘긴 무작위 표본이 있어 자동 합격을 보류합니다. 대기 중인 표본을 확인하십시오.',
      unverifiable_inputs:
        '학습과 기준 설정에 사용한 사진을 확인할 수 없어 자동 합격을 보류합니다.',
      model_evidence_unavailable:
        '이 모델의 저장된 평가를 읽을 수 없어 자동 합격을 보류합니다. 모델이 합격으로 본 사진도 사람이 확인합니다.',
      drift_hold:
        '최근 사진이 운영 모델의 평가 사진과 달라져 자동 합격을 보류합니다. 운영 현황의 변화 감지에서 원인을 확인한 뒤 담당자가 해제하십시오.',
      drift_no_reference:
        '운영 모델에 비교 기준이 없어 자동 합격을 보류합니다. 운영 현황의 변화 감지에서 담당자가 비교 기준을 만드십시오.',
      drift_calculation_failed:
        '변화 감지가 최근 사진을 확인하지 못해 자동 합격을 보류합니다. 자동으로 다시 시도하며, 계속되면 서버 관리자에게 알리십시오.',
      stop_unconfirmed:
        '변화 감지가 찾은 변화를 자동 합격 보류로 저장하는 중입니다. 저장을 마치면 보류로 표시합니다.',
      drift_collecting:
        '변화 감지가 최근 사진 200장이 평가 사진과 같은 범위에 있는지 확인하는 중이어서 자동 합격을 보류합니다. 합격 후보는 사람이 확인합니다.',
      other: '근거가 모자라, 모델이 합격으로 본 사진도 사람이 확인합니다.',
    } as Record<string, string>,
    open: (defects: number) =>
      `현장에서 확인한 불량 부품 ${ko(defects)}개로 놓친 불량이 목표 범위 안에 있음을 확인했습니다. 무작위 표본은 사람이 확인하며 표본에 들지 않은 합격 후보만 자동 합격으로 처리합니다.`,
    openNoCount: '서버가 자동 합격을 허용했습니다. 무작위 표본과 재검 후보는 사람이 확인합니다.',
    released: (actor: string, at: string, trial = false) =>
      trial
        ? `${actor} 계정이 ${at}에 단일 사진 판정에서만 자동 합격을 허용했습니다. 불량이 통과할 수 있습니다. ${trialScope}`
        : `${actor} 계정이 ${at}에 근거가 부족한 상태에서 자동 합격을 허용했습니다. 불량이 통과할 수 있습니다. 확인 표본과 이전에 확인 대상으로 정한 부품은 사람이 확인합니다.`,
    unverified:
      '담당자가 불량 검증 없이 합격하도록 정해, 모델이 합격으로 본 사진 중 무작위 표본을 제외한 사진을 자동 합격으로 처리합니다.',
    closedAgain:
      '현장 확인에서 놓친 불량이 나와 자동 합격을 다시 닫았습니다. 모델이 합격으로 본 사진도 사람이 확인합니다.',
    closedByEvidence:
      '현장 확인 결과로 근거가 목표를 넘어 자동 합격을 다시 닫았습니다. 모델이 합격으로 본 사진도 사람이 확인합니다.',
    goodOnly: (share: string | null) =>
      share
        ? `양품 사진만으로 기준을 정해 불량을 얼마나 놓치는지는 확인하지 않았습니다. 점수가 높은 상위 ${share}의 사진은 사람이 확인합니다.`
        : '양품 사진만으로 기준을 정해 불량을 얼마나 놓치는지는 확인하지 않았습니다. 점수가 높은 사진은 사람이 확인합니다.',
  },
  /** 보류 중 진행 한 줄. 조건(모두 놓치지 않음)은 근거 보기를 열지 않아도 본문에 있다 */
  progress: (more: number, minimum?: number | null) => {
    const stored =
      minimum == null
        ? '저장 평가 기준'
        : `저장 평가 기준(불량 ${ko(minimum)}장 이상 · 놓친 불량 0장)`;
    return `${stored}을 충족한 상태에서 현장 불량 부품 ${ko(more)}개를 더 확인하고 하나도 놓치지 않으면 자동 합격이 열립니다.`;
  },
  storedFirst: (s: NonNullable<RoutingForecast['stored']>) => {
    const split = s.split === 'val' ? '검증' : s.split === 'test' ? '시험' : '평가';
    // 자동 합격을 열지 않는 버전의 서버는 필요한 수를 보내지 않는다 (notShown).
    const needed = (unit: string) => (s.minimum == null ? '' : ` / 필요 ${ko(s.minimum)}${unit}`);
    const count = s.defects
      ? `${split} 불량 사진 ${ko(s.defects)}장${s.units == null ? needed('장') : `(독립 불량 ${ko(s.units)}건)${needed('건')}`} · 놓친 불량 ${s.missed == null ? '미측정' : `${ko(s.missed)}장`}`
      : `저장 평가에 쓸 불량 사진이 없습니다${s.minimum == null ? '' : `. 불량 사진 ${ko(s.minimum)}장 이상이 필요합니다`}`;
    const errors =
      s.defects && s.misclassifiedDefects != null
        ? `${classReview.count(s.misclassifiedDefects)}(재검 포함) · `
        : '';
    const missed = s.missedLocations
      ? ` · 위치를 찾지 못한 불량 사진 ${ko(s.missedLocations)}장`
      : '';
    const excluded = s.split === 'val' && s.defects ? ` ${routing.validationExcluded}` : '';
    return `${errors}${count}${missed}.${excluded} 불량 사진을 먼저 보강하십시오. 다시 학습하면 새 모델의 현장 근거는 처음부터 모읍니다.`;
  },
  goodOnlyFirst:
    '검사 결과에서 불량 사진을 찾으면 추가하고 다시 학습하십시오. 현장 확인만으로는 저장 평가 기준을 충족할 수 없습니다.',
  progressCount: (have: number, goal: number) => `${ko(have)} / ${ko(goal)}개`,
  progressLabel: (have: number, goal: number) =>
    `자동 합격에 필요한 불량 부품 ${ko(goal)}개 중 ${ko(have)}개 확인`,
  /** 보류·불량 검증 없음의 주 단추 (사진을 바꿀 수 있는 사람에게만) */
  correctMiss: '잘못 기록한 판정 바로잡기',
  newModel: '새 운영 모델 지정',
  checkRole: '양품 이름표 확인',
  checkRoleAfter: '사진과 이름표에서 양품으로 지정한 이름표를 확인하십시오.',
  addDefects: '불량 사진 추가',
  addDefectsAfter: '추가해 다시 학습하면 새 모델이 되며, 현장 근거는 처음부터 다시 모읍니다.',
  /** 근거 부족·표본 기한 초과: 다시 학습이 아니라 검사 결과를 확인한다 */
  prepareInspections: '검사 결과 확인 준비',
  trialExcluded: '먼저 운영 모델을 지정해야 합니다. 비운영 검사는 현장 근거에 포함되지 않습니다.',
  checkInspections: '검사 결과 확인',
  checkInspectionsAfter:
    '사람이 확인한 불량과 놓친 불량을 현장 근거로 기록합니다. 다시 학습하면 현장 근거가 처음부터 다시 시작합니다.',
  /** 처음부터 학습한 모델: 승인 파일 설치 뒤 다시 학습한다 (단계 이름은 학습) */
  retrain: '다시 학습',
  retrainAfter: '관리자에게 사전 학습 파일 설치를 요청한 뒤 다시 학습하십시오.',
  /** 접힘: 숫자와 이유는 여기에만 */
  details: '근거 보기',
  reason: {
    ...regionHold,
    get inspection_region_hidden() {
      return regionHold.inspection_region_hidden;
    },
    redesignation_confirmation_required:
      '다시 지정한 뒤 처음 들어온 부품만 따로 셉니다. 이전에 확인한 사진은 포함하지 않습니다.',
    scratch_initialization: '승인된 가중치로 다시 학습한 뒤 현장 검사 결과를 확인하십시오.',
    rotated_pass_not_offered: rotatedPassNotOffered,
    insufficient_localization: '불량 위치를 표시한 학습 사진을 보강하고 다시 학습하십시오.',
    miss_bound_exceeded: '현재 확인량과 놓친 불량 수로는 목표를 충족하지 못했습니다.',
    independent_defect_missed: '따로 확인한 불량 중 합격으로 빠져나간 것이 있습니다.',
    calibration_defect_missed: '판정 기준을 정한 사진에서 합격으로 빠져나간 불량이 있습니다.',
    no_independent_defect_check: '학습과 따로 확인한 불량 사진이 없습니다.',
    label_added_after_training: '새 불량 사진을 포함해 다시 학습하십시오.',
    normal_label_required: labelRequired,
    normal_label_changed:
      '사진과 이름표에서 양품 이름표를 확인하십시오. 변경한 양품 이름표를 사용하려면 다시 학습하십시오.',
    /** 까닭과 할 일은 서버의 passLine.advice가 말한다 (backend/api/v2/pass_line.py) */
    no_training_pass_cutoff: '모델에 합격 기준이 없어 자동 합격을 보류합니다.',
    evidence_check_running: '대조는 자동으로 진행됩니다.',
    confirmed_pass_miss:
      '검사 영역이나 판정 기준을 바꿔도 중지는 유지됩니다. 판정을 잘못 기록했다면 해당 검사에서 바로잡으십시오.',
    unmeasured_pass_miss:
      '놓친 불량을 현장 표본으로 셀 수 없어 이 모델의 자동 합격을 허용하지 않습니다. 판정을 잘못 기록한 경우에만 확정 권한이 있는 담당자가 해당 검사에서 바로잡습니다.',
    overdue_audit: '확인 기한을 넘긴 무작위 표본이 남아 있습니다. 대기 중인 표본을 확인하십시오.',
    unverifiable_inputs: '학습과 기준 설정에 사용한 사진의 해시를 확인할 수 없습니다.',
    model_evidence_unavailable:
      '저장된 평가에 읽을 수 없는 부분이 있습니다. 서버 관리자에게 이 모델의 저장된 평가를 확인하도록 요청하십시오.',
    drift_hold:
      '최근 사진이 평가 사진과 달라졌습니다. 운영 현황의 변화 감지에서 원인을 확인한 뒤 담당자가 보류를 해제하십시오.',
    drift_no_reference:
      '운영 현황의 변화 감지에서 비교 기준 만들기를 누르면 저장된 평가 사진으로 기준을 만듭니다. 그 뒤 받은 사진은 200장을 확인할 때까지 비교를 계속합니다.',
    drift_calculation_failed:
      '변화 감지가 최근 사진을 자동으로 다시 확인합니다. 계속되면 서버 관리자에게 알리십시오.',
    stop_unconfirmed:
      '저장을 마치면 운영 현황의 변화 감지에 보류로 표시됩니다. 그때 원인을 확인하십시오.',
    drift_collecting:
      '운영 모델을 지정하거나 변화 감지의 보류를 해제한 뒤에는 입력마다 사진 200장을 확인할 때까지 비교를 계속합니다. 검사를 계속하십시오.',
    other: '근거가 부족합니다.',
  } as Record<string, string>,
  /** 합격 기준을 정하지 못하는 모델: 자동 합격을 여는 길. 길이 있을 때만 다시 학습을 권한다 (S478). */
  opens: {
    fast_classifier:
      '고급 학습에서 ‘빠른 분류’ 모델로 다시 학습하십시오. 합격 기준은 이 모델만 학습하면서 정합니다. 서버에 이 모델의 사전 학습 파일이 없으면 관리자가 먼저 설치해야 합니다.',
    none: '합격 기준은 ‘빠른 분류’ 모델만 학습하면서 정합니다.',
  },
  fact: {
    checked: '따로 확인한 불량',
    checkedAll: '근거로 센 현장 불량',
    /** 근거로 센 현장 불량은 부품 단위로 센다 (진행 한 줄과 같은 단위) */
    checkedValue: (n: number, caught: number, missed: number) =>
      missed > 0
        ? `부품 ${ko(n)}개 (${ko(caught)}개 막음 · ${ko(missed)}개 놓침)`
        : `부품 ${ko(n)}개 (모두 막음)`,
    checkedNone: '없음',
    bound: '놓칠 수 있는 비율',
    boundValue: (upper: string, target: string) =>
      `지금 근거로는 ${upper} 이하라고만 말할 수 있습니다 (목표 ${target} 이하)`,
    boundMet: (upper: string, target: string) => `${upper} 이하 (목표 ${target} 이하 · 충족)`,
    boundNone: '계산할 수 없음',
    needed: '목표 충족까지',
    neededValue: (n: number) => `불량 부품 ${ko(n)}개 더 (이후 놓치는 불량이 없을 때)`,
    neededMet: '충족',
    neededUnknown: '다른 보류 조건이 있어 추가량을 표시하지 않습니다',
  },
  reentry: {
    title: '다시 지정한 뒤의 새 부품',
    counts: (good: number, caught: number, missed: number) =>
      `양품 ${ko(good)}개 · 불량 ${ko(caught + missed)}개 (${ko(caught)}개 막음 · ${ko(missed)}개 놓침)`,
    since: (when: string) =>
      `${when} 이후 처음 들어온 부품만 셉니다. 같은 조건의 전체 기간과 따로 집계하므로 두 수를 더하지 마십시오.`,
    all: '현장 불량 · 전체 기간',
    allBound: '놓침 상한 · 전체 기간',
    waiting: '앞선 검사 확인 후 반영',
    upper: (value: string, target: string) =>
      `놓침 상한 ${value} (95% 신뢰 수준 · 목표 ${target} 이하)`,
    needed: (count: number) =>
      `이후 놓침이 없으면 새 부품의 놓침 상한을 목표 이내로 낮추는 데 불량 ${ko(count)}개가 더 필요합니다.`,
    approximate: '부품 번호가 없는 사진은 비슷한 것끼리 묶습니다.',
    mixed: '같은 부품으로 묶인 사진에 불량이 한 장이라도 있으면 그 부품은 양품으로 세지 않습니다.',
    missingGood: '다시 지정한 뒤 들어온 양품도 확인하십시오.',
    missed: '새 부품에서 놓친 불량이 있습니다. 불량 수만 늘려서는 이 조건을 충족할 수 없습니다.',
  },
  /** 근거 보기: 검증과 현장 확인을 나눠 센다 */
  field: {
    validation: '학습 때 검증한 불량 중 독립 표본',
    validationNote:
      '모델 선택에 쓴 검증 사진은 독립 표본에서 제외합니다. 저장 평가의 사진 수와 현장에서 확인한 부품 수는 따로 셉니다.',
    validationValue: (n: number, missed: number | null) =>
      n === 0
        ? '없음'
        : missed === null
          ? `${ko(n)}개 (놓침 미측정)`
          : missed > 0
            ? `${ko(n)}개 (${ko(missed)}개 놓침)`
            : `${ko(n)}개 (모두 막음)`,
    field: '현장에서 확인한 불량',
    fieldValue: (n: number, caught: number, missed: number) =>
      n === 0
        ? '아직 없음'
        : missed > 0
          ? `부품 ${ko(n)}개 (${ko(caught)}개 막음 · ${ko(missed)}개 놓침)`
          : `부품 ${ko(n)}개 (모두 막음)`,
    good: (n: number) => `현장에서 양품으로 확인한 ${ko(n)}개는 불량 부품 수에 들어가지 않습니다.`,
    secondPending: (n: number) =>
      `두 사람 확인을 마치지 않은 사진 ${ko(n)}장은 막은 불량으로 세지 않습니다. 놓친 불량은 바로 반영합니다.`,
    deletedReview:
      '삭제한 검사에 확인을 마치지 못한 사진이 있어 현장 근거를 모두 반영할 수 없습니다. 관리자와 삭제 전 백업을 확인하십시오. 복구할 수 없으면 프로젝트 담당자가 다른 모델을 검증한 뒤 지정하십시오.',
    deletedCount: '삭제한 검사로 집계 보류',
    deletedOverdue:
      '확인 기한을 넘긴 표본이 있어 자동 합격을 보류합니다. 삭제한 검사의 확인 기록도 점검하십시오.',
    earlierSecond: '앞선 검사의 두 사람 확인을 마치면 이후에 확정한 불량을 집계에 반영합니다.',
    /** 사람을 기다리는 사진 한 장에서 차례대로 세는 수가 멈췄다. 까닭과 기다리는 수(그 사진의 부품 포함)는 서버가 준 때만 말한다. */
    stopped: (returnedFor: string | undefined, held: number | undefined) =>
      `${
        returnedFor === 'legacy_history'
          ? '이전 버전의 기록으로는 되돌린 판정을 알 수 없는 사진'
          : '사람의 확인을 기다리는 앞선 사진'
      }에서 현장 확인의 집계가 멈췄으며, 이 사진을 판정하면 집계를 기다리는 불량${
        held ? ` 부품 ${ko(held)}개를` : '을'
      } 차례대로 집계합니다.`,
    openWaiting: '앞선 검사 확인',
    openWaitingLine: '라인 결정 기록 보기',
    openChecks: '운영 현황에서 확인할 사진 보기',
    order:
      '현장 확인은 들어온 순서로 셉니다. 앞선 사진이 아직 확인되지 않았으면 뒤에서 막은 불량은 그 사진을 확인한 뒤에 더합니다.',
    approximate:
      '부품 번호 없이 들어온 사진은 비슷한 사진끼리 한 개로 묶어 셉니다. 실제 부품 수와 다를 수 있습니다.',
    audit: '무작위 표본 확인',
    auditValue: (bundles: number, caught: number, missed: number, good: number, pending: number) =>
      [
        `${ko(bundles)}개 뽑음`,
        `불량 ${ko(caught)}개 막음`,
        ...(missed > 0 ? [`${ko(missed)}개 놓침`] : []),
        `양품 ${ko(good)}개`,
        ...(pending > 0 ? [`확인 전 ${ko(pending)}개`] : []),
      ].join(' · '),
    auditNone: '아직 뽑힌 사진이 없습니다',
    /** 여러 모델·판정 기준을 시도할수록 잘못 열릴 위험이 커지므로 함께 보인다 */
    units: '이 프로젝트의 모델·판정 기준',
    unitsValue: (registered: number, opened: number) =>
      `${ko(registered)}개 등록 · 그중 현장 검증으로 열린 것 ${ko(opened)}개`,
    unsampled: (n: number) =>
      `표본 밖에서 사람이 확인한 ${ko(n)}개는 표시만 하고 근거에는 넣지 않습니다.`,
  },
  /** 다시 닫힌 이유 (근거 보기 안) */
  closed: {
    auditMiss: (n: number) =>
      `표본 확인에서 놓친 불량 ${ko(n)}개가 확인되어 자동 합격을 닫았습니다.`,
    fieldMiss: (n: number) =>
      `현장 확인에서 합격으로 빠져나갈 불량 ${ko(n)}개가 확인되어 자동 합격을 닫았습니다.`,
    evidence: '현장 확인 결과로 놓칠 수 있는 비율이 목표를 넘어 자동 합격을 닫았습니다.',
    at: (when: string) => `${when}에 확인`,
    photo: '그 사진 보기',
  },
  /** 근거의 수가 평가 표의 장수와 다른 까닭 */
  countedByPart:
    '근거는 부품으로, 평가 표는 사진으로 셉니다. 같은 부품의 사진은 한 번만 세므로 두 수가 다를 수 있습니다.',
  boundNote:
    '놓칠 수 있는 비율은 지금까지 확인한 불량 부품 수로 95% 신뢰 수준에서 말할 수 있는 최댓값입니다. 부품 번호가 없는 사진은 비슷한 사진을 한 부품으로 세므로 부품 수는 근삿값입니다.',
  ranking: {
    title: '재검 목록의 위에서부터 보면',
    lead: (fraction: string, reviewed: number, found: number, total: number) =>
      `검증 사진에서는 재검 목록의 상위 ${fraction}(${ko(reviewed)}장)만 보아도 목록에 있던 불량 ${ko(total)}장 중 ${ko(found)}장을 찾았습니다.`,
    empty: '검증에서 순위를 계산한 재검 목록에 불량이 없어 순위별 비교는 표시하지 않습니다.',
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
    managerOnly: '놓친 불량 비율 목표는 담당자가 프로젝트 설정에서 정합니다.',
    release: '근거가 모자라도 먼저 허용…',
    revoke: '허용 해제',
    revoked: '자동 합격 허용을 해제했습니다.',
    released: '자동 합격을 허용했습니다. 감사 기록에 남았습니다.',
    trialReleased: '단일 사진 판정에서만 자동 합격을 허용했습니다. 감사 기록에 남았습니다.',
    failed: '변경하지 못했습니다.',
    releaseLead:
      '근거가 목표에 미치지 못한 채로 자동 합격을 허용할 수 있습니다. 허용한 계정과 시각이 감사 기록에 남습니다.',
    trialReleaseLead: `단일 사진 판정에서만 자동 합격을 먼저 허용할 수 있습니다. ${trialScope}`,
    releaseNotLatest: '현재 선택한 모델의 근거를 확인한 뒤 먼저 허용할 수 있습니다.',
    /** 이상 탐지: 담당자 예외 자체가 없다 (불량 사진으로 놓침을 확인할 수 없는 유형) */
    noException:
      '이상 탐지에서는 자동 합격 예외를 허용하지 않습니다. 불량이 합격될 위험을 불량 사진으로 확인할 수 없으므로 합격 후보는 모두 사람이 확인합니다.',
    /** 서버가 이 사유로는 먼저 허용을 받지 않는다 (작업마다 다르다) */
    releaseRefused: {
      miss_bound_exceeded:
        '불량을 놓칠 위험이 목표 이내라고 확인되지 않은 모델은 담당자가 먼저 허용할 수 없습니다.',
      insufficient_localization:
        '불량 위치를 충분히 찾지 못한 모델은 먼저 허용할 수 없습니다. 이름표를 고치고 다시 학습하십시오.',
      scratch_initialization:
        '사전 학습 없이 학습했다는 이유로는 이 작업에서 먼저 허용할 수 없습니다. 다시 학습하십시오.',
      other: '자동 합격을 먼저 허용할 수 없습니다. 결과 확인에서 보류 사유를 확인하십시오.',
    },
  },
  /** 일하는 화면(검사 결과·한 장씩 확인·오늘)의 한 줄 */
  held: {
    line: '모델이 합격으로 본 사진도 사람이 확인합니다.',
    count: (n: number) => `검사 당시 이 때문에 재검으로 보낸 사진은 ${ko(n)}장입니다.`,
    link: '근거 보기',
  },
  release: {
    title: '근거가 부족한 상태에서 자동 합격을 허용합니다',
    lead: `합격 후보를 사람이 확인하지 않아 불량이 그대로 통과할 수 있습니다. 확인 표본과 이전에 확인 대상으로 정한 부품은 사람이 확인합니다. ${auditNote}`,
    trialLead: `단일 사진 판정에서 불량이 그대로 통과할 수 있습니다. ${trialScope} ${auditNote}`,
    trialReset: '운영 모델로 지정하면 단일 사진 판정에서 허용한 예외는 해제됩니다.',
    facts: '지금의 근거',
    model: '모델',
    target: '놓친 불량 비율 목표',
    unmeasured: '미측정',
    checkedValue: (n: number, missed: number | null) =>
      n === 0 ? '0개' : `${ko(n)}개 (놓침 ${missed === null ? '미측정' : ko(missed) + '개'})`,
    bound: '놓칠 수 있는 비율 (상한)',
    fieldBound: '현장에서 놓칠 수 있는 비율 (95% 상한)',
    boundValue: (upper: string) => `최대 ${upper}`,
    needed: '목표까지 더 필요한 불량',
    fieldNeeded: '목표까지 더 필요한 현장 불량',
    neededCondition: '이후 놓치는 불량이 없을 때',
    neededValue: (n: number) => `${ko(n)}개`,
    confirmWord: '자동 합격 예외 허용',
    typeLabel: (word: string) => `계속하려면 ‘${word}’을 그대로 입력하십시오.`,
    mismatch: '입력한 문구가 다릅니다.',
    keep: '취소',
    confirm: '허용',
    stale: '그 사이 자동 합격의 기준이나 근거가 바뀌었습니다. 최신 내용을 다시 확인하십시오.',
  },
  /** 오늘의 알림 (담당자에게만, 프로젝트 하나에 하나) */
  notice: {
    overdueAudit: (project: string) =>
      `${project}에서 확인 기한을 넘긴 표본이 있어 자동 합격을 보류합니다.`,
    defaultHeld: (project: string) =>
      `${project}에는 저장된 시작 설정과 불량 검증 기록이 없어 자동 합격을 보류합니다.`,
    unverifiedOpened: (project: string) =>
      `${project}에서 담당자 설정에 따라 통계적 검증 없이 자동 합격을 허용합니다.`,
    // 자동 합격을 열지 않는 버전은 닫지도 않는다: 놓친 불량이 확인된 사실만 말한다.
    goodOnlyFirstMiss: (project: string, source: string | undefined, automaticPass: boolean) =>
      automaticPass
        ? `${project}: 양품만으로 시작한 뒤 처음으로 ${foundIn(source)}놓친 불량이 확인되어 자동 합격을 닫았습니다.`
        : `${project}: ${foundIn(source)}놓친 불량이 확인되었습니다.`,
    closedByMiss: (project: string, source: string | undefined, automaticPass: boolean) =>
      automaticPass
        ? `${project}: ${foundIn(source)}놓친 불량이 확인되어 자동 합격을 다시 닫았습니다.`
        : `${project}: ${foundIn(source)}놓친 불량이 확인되었습니다.`,
    closed: (project: string) =>
      `${project}: 현장 확인 결과로 근거가 목표를 넘어 자동 합격을 닫았습니다.`,
    missStillOpen: (project: string, source?: string) =>
      `${project}: ${foundIn(source)}놓친 불량 1개가 확인되었습니다. 근거가 아직 목표 안이라 자동 합격은 열린 채입니다.`,
    missWhileHeld: (project: string, source?: string) =>
      `${project}: ${foundIn(source)}놓친 불량이 또 확인되었습니다. 자동 합격은 계속 닫혀 있습니다.`,
    opened: (project: string) =>
      `${project}: 현장에서 확인한 불량으로 근거가 목표를 충족해 자동 합격을 열었습니다.`,
    /** 열림의 근거 (서버 gate의 근거로 센 불량과 놓친 수) */
    openedBasis: (defects: number, misses: number) =>
      misses > 0
        ? ` 근거: 현장에서 확인한 불량 부품 ${ko(defects)}개 중 놓친 것 ${ko(misses)}개.`
        : ` 근거: 현장에서 확인한 불량 부품 ${ko(defects)}개, 놓친 것 없음.`,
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
    verified: '현장 검증으로 자동 합격 허용',
    manager_release: '담당자 조기 허용 · 불량 검증 없음',
    unverified_pass: '불량 검증 없이 자동 합격 허용',
  },
  /** 한 장씩 확인·검사 목록의 표본 표시 */
  audit: {
    tag: '표본 확인',
    why: '모델을 계속 점검하려고 무작위로 뽑은 사진입니다. 불량으로 보여서 고른 것이 아닙니다.',
    all: '이 사진에 적용한 표본 확인 비율은 100%입니다. 모델의 판정과 관계없이 사람이 확인합니다.',
    rejectAll: '확인 비율이 100%여서 모델이 불합격으로 본 사진을 모두 사람이 확인합니다.',
  },
  /** 프로젝트 설정 */
  settings: {
    title: '자동 합격 기준',
    lead: '놓친 불량의 허용 범위와 사람이 확인할 표본을 정합니다. 표본 확인과 중지 판단에 쓰며 담당자만 바꿀 수 있습니다.',
    conflict:
      '다른 곳에서 기준이 바뀌어 저장하지 않았습니다. 현재 기준을 불러온 뒤 바꿀 항목을 다시 입력하십시오.',
    loadingField: '표본 설정을 불러오고 있습니다.',
    failedField: '표본 설정을 불러오지 못했습니다. 설정을 다시 불러와 확인한 뒤 저장하십시오.',
    retryField: '표본 설정 다시 불러오기',
    reload: '입력을 지우고 현재 기준 불러오기',
    reloading: '현재 기준을 불러오고 있습니다.',
    reloadFailed:
      '현재 기준을 불러오지 못했습니다. 입력은 그대로 남아 있습니다. 다시 시도하십시오.',
    reloaded: '현재 적용 중인 기준을 불러왔습니다.',
    missLabel: '놓친 불량 비율 목표 (%)',
    missStep: '놓친 불량 비율 목표는 0.1% 단위로 입력하십시오.',
    shareStep: '새 비율은 0~100 사이의 정수로 입력하십시오.',
    editTargets: '프로젝트 설정에서 목표와 표본 기준 편집',
    reviewShare: (pct: string) =>
      `확인으로 보낼 양품 비율은 ${pct}입니다. 다음 학습에서 ‘빠른 분류’를 사용할 때 적용합니다.`,
    modelSampling: '양품만으로 학습한 모델의 시작 설정은 이상 영역 검사에서만 씁니다.',
    storedSampling: '문자 읽기와 사진 복원에서는 저장한 값으로 자동 합격을 결정하지 않습니다.',
    savedSampling: '저장한 값이 실제로 적용되는지는 모델과 양품 이름표 설정에 따라 다릅니다.',
    storedSamplingTitle: '저장한 표본 확인 기준',
    storedUnavailable: '저장한 표본 확인 기준을 읽지 못했습니다.',
    policyReadOnly:
      '분류 모델에 저장된 목표입니다. 실제 적용 여부는 모델과 양품 이름표 설정에 따라 다릅니다.',
    noRevision: '판정 기준의 버전을 확인할 수 없습니다. 현재 기준을 다시 읽으십시오.',
    criteriaChanged:
      '편집을 시작한 뒤 기준이 바뀌었습니다. 현재 기준을 불러오면 작성 중인 값은 지워집니다. 새 값을 확인한 뒤 다시 입력하십시오.',
    readCriteria: '현재 기준 불러오기',
    reading: '표본과 두 사람 확인 기준을 읽고 있습니다.',
    readError: (reason: string) =>
      `표본과 두 사람 확인 기준을 모두 읽어야 저장할 수 있습니다. ${reason}`,
    savedTargets: (miss: boolean, share: boolean) =>
      miss && share
        ? '놓친 불량 비율 목표와 확인으로 보낼 양품 비율을 저장했습니다.'
        : miss
          ? '놓친 불량 비율 목표를 저장했습니다.'
          : '확인으로 보낼 양품 비율을 저장했습니다.',
    checkSaved: (names: string) => `${names} 저장 여부를 확인하지 못했습니다.`,
    readSpace:
      '서버 저장 공간이 부족해 현재 기준을 확인할 수 없습니다. 공간을 확보한 뒤 다시 읽으십시오.',
    shareLabel: '확인으로 보낼 양품 비율 (%)',
    shareRange: '0~100 사이의 정수로 입력하십시오.',
    missRange: '0.1 이상 5 이하로 입력하십시오. 기본값 5%보다 느슨하게 정할 수 없습니다.',
    save: '저장',
    /** 자동 합격 기준 한 폼의 성공 문장: 바뀐 항목의 이름 */
    saved: (names: string) => `저장했습니다: ${names}.`,
    current: (target: string) => `지금 목표 ${target}`,
    auditLabel: '표본 확인 비율 (%)',
    auditRange: '1~100 사이의 정수로 입력하십시오.',
    /** 표본을 줄이면 놓친 불량을 찾을 사진이 줄어든다. 사유를 적고 한 번 더 누른다. */
    lowerTitle: (from: number, to: number) =>
      `표본 확인 비율을 ${from}%에서 ${to}%로 낮추시겠습니까?`,
    lowerEffect: '사람이 확인하는 표본이 줄어 놓친 불량을 늦게 찾을 수 있습니다.',
    lowerReason: '낮추는 사유 (두 글자 이상)',
    lowerKeep: '취소',
    lowerConfirm: (to: number) => `${to}%로 낮추기`,
    pendingHoursLabel: '표본 확인 기한 (시간)',
    pendingHoursRange: '1~168 사이의 정수로 입력하십시오.',
    hoursUnit: '시간',
    /** 목표를 강화한 뒤: 그 전에 자동 합격으로 기록된 판정 (서버 passesBeforeTightening) */
    passesBeforeTightening: (n: number) =>
      `목표를 강화하기 전에 자동 합격으로 기록된 판정이 ${ko(n)}건 있습니다.`,
    passesBeforeTighteningList: '판정 번호 보기',
    auditSecond: (n: number) => `두 사람 확인이 켜져 있어 지금은 이 비율 대신 ${n}%를 뽑습니다.`,
    modeLabel: '양품만으로 학습한 모델의 시작',
    /** 성공 문장에 넣는 항목 이름 */
    fieldName: {
      miss: '놓친 불량 비율 목표',
      share: '확인으로 보낼 양품 비율',
      audit: '표본 확인 비율',
      hours: '표본 확인 기한',
      mode: '양품만으로 학습한 모델의 시작',
    },
    mode: {
      /** 결과 알약(불량 검증 없음 · 합격 허용)과 같은 말 */
      pass_while_unverified: {
        label: '불량 검증 없음 · 합격 허용',
        cost: '양품 확인 일이 바로 줄지만, 첫 놓친 불량이 확인될 때까지 불량이 합격으로 나갈 수 있습니다.',
      },
      hold_until_verified: { label: '합격 후보를 사람이 확인 (기본)' },
    },
  },
  /** 재검 목록의 순서와 사진마다의 불량 가능성 (서버의 defectScore와 같은 정의) */
  order: {
    label: '확인 대기 순서',
    ranked: '표본과 점수 없는 사진부터, 나머지는 불량 가능성이 높은 순서',
    anomalyRanked: '표본과 점수 없는 사진부터, 나머지는 이상 점수가 높은 순서',
    anomalyColumn: '이상 점수',
    anomalyHint:
      '양품과 차이가 클수록 이상 점수가 높습니다. 불량일 확률을 뜻하지 않습니다. 표본 확인 사진과 점수가 없는 사진은 번호 순서로 먼저 확인합니다.',
    auditOrder: '표본 확인 사진은 모델 점수와 관계없이 번호 순서로 확인합니다.',
    rankedHint:
      '표본 확인 사진과 점수가 없는 사진은 번호 순서로 먼저 확인합니다. 나머지는 불량 가능성이 높은 사진부터 확인합니다.',
    column: '확인 우선순위',
    level: { must: '점수 없음', high: '높음', mid: '보통', low: '낮음' },
    mustTitle: '모델이 점수를 매기지 못한 사진입니다. 사람이 꼭 확인합니다.',
    score: (pct: number) => `확인 순서를 정하는 점수 ${pct} / 100 · 불량일 확률이 아닙니다.`,
    plain: '번호 순서',
  },
};

/** 지정 전과 재지정 후 모두 유효한 안내. 다른 규칙에서 생긴 중지도 유지된다. */
export function routingHold(reason: RoutingForecast['holdReason']) {
  if (!reason) return null;
  return reason === 'redesignation_confirmation_required'
    ? '이전에 운영한 모델입니다. 다시 지정한 뒤 확인한 새 부품만으로는 불량을 놓칠 위험이 목표 이내라고 확인할 수 없어 자동 합격을 보류합니다.'
    : (evidence.summary.held[reason] ?? evidence.summary.held.other);
}

/** 보류를 푸는 길 한 문장. 결과 확인, 운영 모델 지정, 프로젝트 설정이 같은 답을 쓴다. */
export const holdAdvice = (reason: string, remedy?: CutoffRemedy): string =>
  neverOpens(reason)
    ? evidence.opens[remedy ?? 'none']
    : Object.hasOwn(evidence.reason, reason)
      ? evidence.reason[reason]!
      : evidence.reason.other!;

/** 자동 합격을 열지 않는 버전에서도 남는 할 일. 여는 조건을 채우려는 단추는 두지 않는다. */
const WORK = new Set([
  'unmeasured_pass_miss',
  'confirmed_pass_miss',
  'overdue_audit',
  'label_added_after_training',
  'normal_label_changed',
  'scratch_initialization',
  'insufficient_localization',
  'independent_defect_missed',
  'calibration_defect_missed',
]);

/** 이 버전에서 할 수 있는 일인가. 자동 합격을 열지 않으면 그 길을 여는 일은 어느 화면도 권하지 않는다. */
export const offered = (automaticPass: boolean, reason: string | null | undefined): boolean =>
  automaticPass || WORK.has(reason ?? '');

/** 화면에 보일 안내. 이 버전에서 할 수 없는 일이면 null이다. 화면은 holdAdvice가 아니라 이 답을 쓴다. */
export const offeredAdvice = (
  automaticPass: boolean,
  reason: string | null | undefined,
  remedy?: CutoffRemedy,
): string | null => (reason && offered(automaticPass, reason) ? holdAdvice(reason, remedy) : null);

/** 저장한 평가의 수에서 나온 보류. 그 평가를 다시 해야 하는 동안에는 말하지 않는다. 검사 영역의 상태는 영역 안내가 말한다. */
const FROM_EVALUATION = new Set([
  'miss_bound_exceeded',
  'independent_defect_missed',
  'calibration_defect_missed',
  'no_independent_defect_check',
  'stored_evaluation_required',
  'insufficient_localization',
  'inspection_region_changed',
  'inspection_region_incomplete',
  'inspection_region_missed',
  'inspection_region_normal_changed',
]);

/** 읽기만 하는 사람에게 보이는 보류 문장. 이름표를 정하거나 학습하라고 시키지 않고 담당자가 할 일을 말한다 (V7). */
const HELD_READ: Record<string, string> = {
  normal_label_required: labelRequiredRead,
  normal_label_changed:
    '학습 당시와 양품 이름표가 달라 자동 합격을 보류합니다. 담당자가 양품 이름표를 확인하고, 새 기준을 사용하려면 다시 학습해야 합니다.',
};
/** 보류 한 문장. `trains`: 학습할 수 있는 사람인가 */
export const heldSaid = (reason: string, trains: boolean): string | undefined =>
  (trains ? undefined : HELD_READ[reason]) ?? evidence.summary.held[reason];

/**
 * 평가를 다시 할 때까지도 사실인 보류 사유: 가린 곳, 현장에서 확인한 놓침, 기한을 넘긴 표본 등. 같은 사유는 한 번만 준다.
 * 읽기만 하는 역할의 결과 화면이 쓴다.
 */
export const standingHolds = (reasons: readonly (string | null | undefined)[]): string[] =>
  [...new Set(reasons)].flatMap((reason) =>
    reason && !FROM_EVALUATION.has(reason) && Object.hasOwn(evidence.summary.held, reason)
      ? [heldSaid(reason, false)!]
      : [],
  );

/** 웹 표시용 시각 (초 단위 기록) */
export const evidenceTime = (at: number): string =>
  (at > 0 ? formatUnix(at) : null) ?? '기록 시각 미상';

/** 합격 기준이 없는 까닭. 모델의 종류와 학습 방법에 관계없이 참인 사실만 말한다. */
const NO_LINE = {
  // 기준을 기록하기 전의 모델, 기준을 정하지 않는 모델, 사진 보정을 앞에 둔 모델이 모두 이 사유로 온다.
  no_field_gate: '이 운영 모델에는 자동 합격에 쓸 합격 기준이 없습니다.',
  no_training_pass_cutoff: '학습할 때 합격 기준을 정하지 못한 모델입니다.',
  trained_from_nothing: '사전 학습 파일 없이 만든 모델이라 합격 기준이 없습니다.',
  model_without_pass_cutoff: '합격 기준을 정하지 않는 종류의 모델입니다.',
  more_than_two_labels: '이전 버전에서 이름표 3개 이상으로 학습한 모델에는 합격 기준이 없습니다.',
} as const;

/**
 * 현장 확인을 더 해도 운영 모델의 합격 기준을 정할 수 없는 경우. 운영 현황, 모델 목록, 첫 화면이 함께 쓴다.
 * 기준을 정하는 길은 자동 합격을 여는 버전에서만 잇는다 (offeredAdvice와 같은 규칙, R671).
 */
export function fieldLimit(
  reason: string | null | undefined,
  automaticPass: boolean,
  remedy?: CutoffRemedy,
  /** 학습할 수 있는 사람인가. 아니면 담당자가 할 일로 말한다 (V7) */
  trains = true,
): string | null {
  switch (reason) {
    case 'normal_label_required':
      return trains ? labelRequired : labelRequiredRead;
    case 'normal_label_changed':
      return (
        '이 운영 모델은 현재 양품 이름표를 양품으로 배우지 못했습니다. 모든 사진을 사람이 확인합니다. ' +
        (trains
          ? '양품 이름표를 확인한 뒤 다시 학습하십시오.'
          : '담당자가 양품 이름표를 확인한 뒤 다시 학습해야 합니다.')
      );
    case 'label_added_after_training':
      return (
        '학습에 없던 불량 이름표가 붙은 사진이 있어 자동 합격을 보류합니다. ' +
        (trains
          ? '새 불량 사진을 포함해 다시 학습하십시오.'
          : '담당자가 새 불량 사진을 포함해 다시 학습해야 합니다.')
      );
    case 'no_training_pass_cutoff':
      return automaticPass
        ? `${NO_LINE[reason]} 학습 사진의 이름표를 확인한 뒤 다시 학습하십시오.`
        : NO_LINE[reason];
    case 'no_field_gate':
    case 'trained_from_nothing':
    case 'model_without_pass_cutoff':
    case 'more_than_two_labels':
      return automaticPass
        ? `${NO_LINE[reason]} ${evidence.opens[remedy ?? 'none']}`
        : NO_LINE[reason];
    default:
      return null;
  }
}
