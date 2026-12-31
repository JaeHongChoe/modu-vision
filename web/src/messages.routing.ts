/**
 * 첫날 판정 경로: 재검으로 보낸 사진마다의 이유와, 지금 설정이 사람에게 보내는 양(결과 확인·운영 모델 지정).
 * 용어는 messages.ts의 용어집을 따른다 (재검, 합격 후보, 놓친 불량, 운영 모델, 불량 부품).
 */
import { thresholdPercent } from './domain/thresholdText';
import { release } from './messages.release';
import { calibrationReasons, evaluationName } from './messages.calibration';

const ko = (n: number) => Math.round(n).toLocaleString('ko-KR');
const estimate = (n: number) => n.toLocaleString('ko-KR', { maximumFractionDigits: 1 });

/** 회전 박스 모델(RF-DETR)의 자동 합격 보류: 학습 방식이나 근거가 아니라 모델 종류 때문이라 풀리지 않는다. */
export const rotatedPassNotOffered =
  '회전 박스 모델에는 자동 합격을 제공하지 않으므로 합격 후보도 사람이 확인합니다.';

/** 모델의 최상위 이름표와 판정 기준의 합격 후보를 구분한다. 두 수는 같은 묶음에서 읽는다. */
export const classReview = {
  errors: '불량을 양품으로 오분류',
  count: (n: number | null | undefined) =>
    `불량을 양품으로 오분류 ${n == null ? '미측정' : `${ko(n)}장`}`,
  criterion: '저장한 판정 기준에서 놓친 불량',
  reviewed: '저장한 판정 기준에 따라 오분류한 불량을 모두 재검으로 보냅니다.',
  inspect: '오분류한 불량 사진 보기',
  unavailable: '오분류한 불량 사진을 이 결과에서 열 수 없습니다.',
  validation: (n: number) => `검증 불량 ${ko(n)}장 중`,
} as const;

/** 재검 이유 code → 문장. messages.ts의 inspection.reasons가 이 값을 먼저 쓴다. */
export const routingReasons: Record<string, string> = {
  redesignation_confirmation_required:
    '운영 모델을 다시 지정한 뒤 확인한 새 부품만으로는 불량을 놓칠 위험이 목표 이내라고 확인할 수 없어 자동 합격을 보류합니다.',
  model_not_designated:
    '검사 중 운영 모델이 바뀌어 재검으로 보냈습니다. 사람이 판정을 확인하십시오.',
  automatic_pass_override_revoked: '자동 합격 예외를 해제해 합격 후보도 사람이 확인합니다.',
  pass_rule_changed:
    '검사 중 판정 기준이나 자동 합격 목표가 바뀌었습니다. 사진을 확인하고 판정을 확정하십시오.',
  evidence_check_running:
    '표본 집계를 판정 기록과 대조하고 있습니다. 합격 후보는 재검으로 보냅니다.',
  stored_evaluation_required:
    '저장 평가가 자동 합격 기준을 충족하지 않아 합격 후보도 사람이 확인합니다.',
  drift_hold:
    '변화 감지로 자동 합격을 보류했습니다. 관리 담당자가 원인을 확인해야 합니다. 합격 후보는 사람이 확인합니다.',
  drift_no_reference:
    '운영 모델에 비교 기준이 없어 최근 사진이 달라졌는지 알 수 없습니다. 합격 후보는 사람이 확인합니다.',
  drift_calculation_failed:
    '변화 감지가 최근 사진을 확인하지 못했습니다. 자동으로 다시 확인합니다. 합격 후보는 사람이 확인합니다.',
  drift_collecting:
    '변화 감지가 이 입력의 사진 200장이 평가 사진과 같은 범위에 있는지 확인하는 중이어서 자동 합격을 보류합니다. 합격 후보는 사람이 확인합니다.',
  drift_recheck:
    '변화 감지로 자동 합격을 보류하기 전에 자동으로 합격한 사진입니다. 변화가 시작된 뒤의 합격일 수 있어 사람이 다시 확인합니다.',
  pass_candidate_held: `모델은 합격으로 보았습니다. ${release.automaticPass}`,
  automatic_pass_not_offered: release.automaticPass,
  line_not_offered: release.line,
  inherited_review: '같은 사진이 이전 검사에서 확인 대상으로 정해져 사람이 확인합니다.',
  reject_sample:
    '모델이 불합격으로 본 사진 중 무작위로 고른 확인 표본입니다. 판정이 맞는지 확인하십시오.',
  audit_sample: '무작위로 고른 확인 표본입니다. 판정이 맞는지 확인하십시오.',
  low_confidence: '모델의 확신도가 판정 기준에 못 미쳐 사람이 판정합니다.',
  stop_unconfirmed:
    '자동 합격 보류나 사람의 불합격을 저장하는 중이었거나, 합격으로 답할 수 있는지 확인하지 못했습니다. 사진을 확인하고 판정을 확정하십시오.',
  line_pass_not_released:
    '이번 버전의 라인 연동은 합격을 내보내지 않습니다. 합격 후보는 사람이 확인합니다.',
  capture_unproven:
    '촬영한 사진이 해당 부품의 것임을 장비가 증명할 수 없어 합격으로 답하지 않았습니다. 해당 부품을 확인하십시오.',
  not_delivered:
    '합격을 장비에 전달했는지 확인되지 않았거나, 답하기 전에 판정 기록을 다시 확인하지 못했습니다. 해당 부품을 확인하십시오.',
  same_photo_other_part:
    '사람이 판정한 사진과 같은 사진이 다른 부품 번호로 들어왔습니다. 카메라가 멈추었거나 같은 사진을 다시 보내고 있는지 확인하십시오.',
  ...calibrationReasons,
};

/** 서버 오류 code → 문장. messages.ts의 errors.byCode가 함께 쓴다. */
export const routingErrors = {
  looser_than_training: (_server: string, details?: Record<string, unknown>) => {
    const t = details?.trainingThreshold;
    return `학습 때 정한 판정 기준${typeof t === 'number' ? `(${thresholdPercent(t)})` : ''}보다 합격이 쉬워지는 기준은 저장할 수 없습니다. 같거나 더 엄격한 기준만 저장합니다.`;
  },
  /** 저장한 값이 기준일 때와 기본값으로 되돌릴 때의 까닭을 서버가 문장으로 보낸다 */
  looser_pass_rule: (server: string) => server,
} as const;

export const routing = {
  title: '사람이 확인할 양',
  loading: '재검 예상량을 계산하는 중…',
  failed: '재검 예상량을 계산하지 못했습니다.',
  changing: '설정이 바뀌는 중입니다. 잠시 후 다시 시도하십시오.',
  preparing: '이전 결정 기록을 정리하는 중입니다. 잠시 후 다시 시도하십시오.',
  volumeExample: '검사량 예시',
  volumeRecent: (days: number) => `최근 14일 중 운영 검사 ${ko(days)}일 평균`,
  deferred: '예측 보류',
  normalChanged: '양품 이름표가 바뀌어 이전 평가로는 재검량을 예측할 수 없습니다.',
  previousLabels: '학습 당시 이름표로는 현재 재검량을 예측할 수 없습니다.',
  regionMismatch: {
    held: '학습 때와 검사 영역이 다릅니다. 자동 합격을 보류합니다. 현재 검사 영역으로 다시 평가하거나 학습하십시오.',
    evaluated:
      '현재 검사 영역에서 다시 평가했습니다. 이전 영역의 점수로는 재검량을 예측하지 않습니다.',
  },
  regionLink: '검사 영역과 평가 상태 확인',
  missingSample: (gap: 'good' | 'defect', split?: string | null) =>
    `${evaluationName(split)} 사진에 ${gap === 'good' ? '양품' : '불량'}이 없어 현장 재검량을 예측할 수 없습니다.`,
  /** 정답을 모르는 사진이 있어 양품이 없다고도 있다고도 할 수 없는 평가 */
  goodUnknown: (split?: string | null) =>
    `${evaluationName(split)} 사진 중 정답을 알 수 없는 사진이 있어 양품이 포함되었는지 확인할 수 없습니다.`,
  goodAtRisk: (good: number, rejected: number, split?: string | null) =>
    rejected === good
      ? `${evaluationName(split)} 양품 ${ko(good)}장 모두 불합격 후보입니다.`
      : `${evaluationName(split)} 양품 ${ko(good)}장 중 ${ko(rejected)}장이 불합격 후보입니다.`,
  /** review: reviewText가 만든 구절. 보류를 넣은 수는 재검이라고 하지 않는다 (V37) */
  workload: (photos: number, review: string, sample: number, split?: string | null) =>
    `${evaluationName(split)} ${ko(photos)}장 중 ${review} + 표본 약 ${estimate(sample)}장`,
  trial:
    '운영 모델로 지정하지 않은 모델을 쓰는 비운영 검사에서는 사람이 확인할 사진을 합격·불합격 후보 중에서 따로 뽑지 않습니다.',
  /** 첫 문장: 하루 기준 */
  daily: (toPerson: number, photos: number, afterDesignation = false) =>
    `${afterDesignation ? '운영 모델 지정 후' : '현재 기준에서'} 불량 비율이 평가 사진과 같으면 하루 ${ko(photos)}장 중 약 ${ko(toPerson)}장을 사람이 확인합니다.`,
  dailyExample: (toPerson: number, photos: number, afterDesignation = false) =>
    `${afterDesignation ? '운영 모델 지정 후' : '현재 기준에서'} 불량 비율이 평가 사진과 같으면 하루 ${ko(photos)}장을 검사할 때 약 ${ko(toPerson)}장을 사람이 확인합니다.`,
  dailyHeldAll: (photos: number) =>
    `자동 합격 보류 중이고 자동 불합격 기준이 없어 하루 ${ko(photos)}장을 검사하면 모두 사람이 확인합니다.`,
  dailyAll: (photos: number) =>
    `표본 확인에 적용하는 비율이 100%이므로 새 부품 사진을 하루 ${ko(photos)}장 검사하면 모두 사람이 확인합니다.`,
  basisAll: (days: number) => `최근 14일 중 운영 검사를 한 ${ko(days)}일의 하루 평균 검사량입니다.`,
  samplingAll: '재검 사진과 합격·불합격 후보를 모두 사람이 확인합니다.',
  samplingInherited:
    '팀에서는 ‘표본 확인 비율’과 ‘두 사람 확인’ 중 높은 비율을 씁니다. 표본은 사진마다 새로 뽑으며, 한 번 확인 대상이 된 사진은 다시 검사해도 사람이 확인합니다.',
  passCandidates: (n: number) => `합격 후보 ${ko(n)}장`,
  rejectCandidates: (n: number) => `불합격 후보 ${ko(n)}장`,
  dailyBasisRecent: (days: number) =>
    `최근 14일 중 운영 검사를 한 ${ko(days)}일의 하루 평균 검사량과 평가 사진의 판정 비율로 계산했습니다.`,
  dailyBasisExample: (photos: number, all: boolean) =>
    `최근 14일간 집계할 운영 검사 기록이 없어 하루 ${ko(photos)}장을 예로 들었습니다.` +
    (all ? '' : ' 비율은 평가 사진의 판정에서 계산했습니다.'),
  /** 평가 사진 내역 */
  /** 평가에 쓴 사진 묶음을 이름으로 적는다: 같은 화면의 기준 미리 보기는 검증 사진을 쓴다 */
  breakdownTitle: (photos: number, split?: string | null) =>
    `${evaluationName(split)} 사진 ${ko(photos)}장의 판정`,
  breakdownPass: (n: number) => `자동 합격 ${ko(n)}장`,
  breakdownReject: (n: number) => `불합격 ${ko(n)}장`,
  breakdownSample: (n: number) => `불합격 중 확인 표본 약 ${estimate(n)}장`,
  breakdownAudit: (n: number) => `자동 판정 후보 중 무작위 확인 표본 약 ${estimate(n)}장`,
  held: '합격 후보와 확신이 낮은 사진은 사람이 확인합니다. 자동 불합격을 멈춘 경우에는 불합격 후보도 재검으로 보냅니다.',
  opened:
    '자동 합격이 열려 있어도 재검 사진은 모두 사람이 확인합니다. 자동 합격·불합격 사진 중에서는 무작위 확인 표본만 사람이 확인합니다.',
  /** 자동 합격에 아직 없는 근거 */
  missingTitle: '자동 합격에 아직 필요한 근거',
  nothingMissing: '자동 합격에 필요한 근거를 갖추었습니다.',
  storedUnmeasured: (minimum?: number | null) =>
    '자동 합격 기준에 쓸 수 있는 저장 평가가 없습니다.' +
    (minimum == null ? '' : ` 불량 사진 ${ko(minimum)}장 이상에서 놓친 불량이 없어야 합니다.`),
  classBlocked: '재검으로 보낸 오분류도 저장 평가 기준을 충족하지 못합니다.',
  storedLocations: (n: number) => `위치를 찾지 못한 불량 사진 ${ko(n)}장`,
  validationExcluded: '필요한 장수에는 독립 시험 사진만 세며 검증 사진은 포함하지 않습니다.',
  /** units: 같은 부품을 한 번씩 세고 독립이 아닌 사진을 뺀 수. 사진 수와 같으면 서버가 주지 않는다. */
  storedLine: (
    defects: number,
    minimum: number | null | undefined,
    missed: number,
    units?: number | null,
  ) =>
    (units == null
      ? `평가 근거: 비교한 불량 사진 ${ko(defects)}장`
      : `평가 근거: 독립 불량 ${ko(units)}건(비교한 불량 사진 ${ko(defects)}장)`) +
    (minimum == null ? '' : ` / 필요 ${ko(minimum)}${units == null ? '장' : '건'}`) +
    ` · 놓친 불량 ${ko(missed)}장`,
  leftOutPhotos: (n: number) => `세지 않은 시험 사진 ${ko(n)}장 보기`,
  storedNeed: (needed?: number | null) =>
    needed == null
      ? ''
      : `불량 비교 사진 ${ko(needed)}장이 더 필요하고, 놓친 불량은 0장이어야 합니다.`,
  storedMissedLocations: '위치를 찾지 못한 불량이 있어 이 모델로는 평가 근거를 채울 수 없습니다.',
  storedMissed: '평가에서 놓친 불량이 있어 이 모델로는 평가 근거를 채울 수 없습니다.',
  storedMet: '평가 근거는 갖추었습니다.',
  fieldPending: '앞선 검사의 확인을 마치면 이후에 확정한 불량을 현장 근거에 반영합니다.',
  fieldLine: (confirmed: number, missed: number) =>
    confirmed === 0 && missed === 0
      ? '현장 근거: 사람이 확정한 불량 부품이 아직 없습니다.'
      : `현장 근거: 사람이 확정한 불량 부품 ${ko(confirmed)}개 · 놓친 불량 ${ko(missed)}개`,
  fieldNeed: (needed: number) => `놓친 불량 없이 불량 부품 ${ko(needed)}개를 더 확정해야 합니다.`,
  fieldMet: '현장 근거는 갖추었습니다.',
  /** 가장 빠른 정당한 방법 */
  fastestTitle: '가장 빠른 방법',
  fastest: {
    add_defects_and_retrain: (photos: number | null, minimum: number) =>
      photos
        ? `불량 사진 약 ${ko(photos)}장에 이름표를 붙여 추가하고 다시 학습하십시오. 현재 평가 비율로 추산한 양입니다. 다시 나눈 뒤 평가에 쓰는 불량 사진이 ${ko(minimum)}장 이상인지 확인하십시오.`
        : `불량 사진을 더 추가하고 다시 학습해 평가에 쓰는 불량 사진을 ${ko(minimum)}장 이상으로 만드십시오.`,
    retrain_without_misses:
      '놓친 불량이나 오분류한 불량과 같은 종류의 사진을 더 추가하고 다시 학습하십시오. 놓친 불량과 불량을 양품으로 오분류한 사진이 없어야 합니다.',
    finish_pass_candidates:
      '먼저 앞선 합격 후보의 재검을 끝내십시오. 그 전에 확정한 불량은 근거로 세지 않습니다.',
    confirm_defects:
      '운영 모델로 지정한 뒤 재검에서 불량으로 확정한 부품을 현장 근거로 셉니다. 비운영 검사는 제외합니다. 같은 부품으로 보이는 사진은 부품 하나로 셉니다.',
  },
  retrainResets:
    '다시 학습하면 새 모델이 되어 현장 근거는 처음부터 다시 모읍니다. 평가 근거를 먼저 채우십시오.',
  never: '보류 중에는 합격 후보를 자동으로 합격시키지 않습니다.',
  sampleSetting: (percent: number) =>
    `표본 확인에 적용하는 비율은 ${percent}%입니다. ‘표본 확인 비율’과 ‘두 사람 확인’ 중 높은 비율을 씁니다. 현장 검증 대상에서 무작위로 뽑아 실제 비율은 다를 수 있습니다.`,
} as const;
