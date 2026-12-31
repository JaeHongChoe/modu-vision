import { binaryEvaluation } from './binaryEvaluation';
import type { RoutingForecast } from '../generated';
import type { PassEvidence } from '../passEvidence';
import type { savedDetectionFacts } from './denseScenes';
import type { StoredEvidence } from '../generated';

/** 서버 designation.DEFAULT_DEFECT_MINIMUM과 같다: 저장된 평가에 필요한 불량 사진 수 */
const MINIMUM = 30;

/** 서버 designation.test_defects_missing과 같은 문장 */
export function testDefectsMissing(defects: number, units = defects) {
  if (units !== defects)
    return `독립 시험 불량은 ${defects.toLocaleString('ko-KR')}장이며 같은 부품을 한 번씩 세면 ${units.toLocaleString('ko-KR')}건입니다. 최소 ${MINIMUM}건이 필요합니다. 시험 사진은 앞으로 추가해 이름표를 확인한 사진으로 채웁니다. 서로 다른 부품의 시험 불량이 ${MINIMUM}건 이상 모인 뒤 새로 학습해 주십시오.`;
  return `독립 시험 불량은 ${defects.toLocaleString('ko-KR')}장이며 최소 ${MINIMUM}장이 필요합니다. 시험 사진은 앞으로 추가해 이름표를 확인한 사진으로 채웁니다. 시험 불량이 ${MINIMUM}장 이상 모인 뒤 새로 학습해 주십시오.`;
}

/** 서버 designation.certification과 같다: 모델 선택에 쓰지 않은 시험 사진만 저장 평가 기준을 충족한다. */
function certification(
  split: string,
  defects: number,
  missed: number,
): NonNullable<StoredEvidence['certification']> {
  if (split === 'val')
    return {
      met: false,
      reason: 'validation_only',
      notice: `모델 선택에 쓴 검증 사진으로 측정한 결과는 자동 합격 근거로 인정하지 않습니다. ${testDefectsMissing(0)}`,
    };
  const counted = `독립 시험 불량 ${defects.toLocaleString('ko-KR')}장`;
  if (missed)
    return {
      met: false,
      cohort: 'test',
      reason: 'missed',
      notice: `${counted} 중 놓친 불량 ${missed.toLocaleString('ko-KR')}장`,
    };
  if (defects < MINIMUM)
    return {
      met: false,
      cohort: 'test',
      reason: 'too_few',
      notice: testDefectsMissing(defects),
    };
  return { met: true, cohort: 'test' };
}

/**
 * 가짜 어댑터의 재검 예상량. 서버(backend/api/v2/routing_forecast.py)와 같은 계산을 한다:
 * 결과 화면과 같은 사진을 지금 판정 규칙으로 나누고 하루 1,000장(예시)에 곱한다.
 * 보류 중이면 양품 후보·애매한 사진은 사람에게, 확신 불량은 불합격으로 두고 표본 비율만큼 사람에게 보낸다.
 */
export function fakeRoutingForecast(
  modelId: string,
  evidence: PassEvidence | null,
  percent: number,
  saved?: ReturnType<typeof savedDetectionFacts>,
  open = false,
  labelled?: number,
): RoutingForecast {
  const held =
    !evidence || evidence.validation?.misses === null || (!!evidence.reason && !evidence.override);
  const split = saved?.split ?? 'test';
  const binary = binaryEvaluation(open, evidence?.threshold ?? 0.6, held);
  const photos = saved?.total ?? binary.total;
  // 저장 평가 예시는 맞힌 위치를 불합격으로 보내고 나머지는 모두 확인합니다.
  const rejected = saved ? saved.defects - saved.missedLocations : binary.rejected;
  const review = saved ? photos - rejected : binary.reviewList.length;
  const own = !held ? review : saved ? null : binary.own;
  const passed = photos - review - rejected;
  const reviewDefects = saved?.missedLocations ?? binary.reviewList.filter(([, bad]) => bad).length;
  const samplePercent = (held ? rejected : passed + rejected) * percent;
  const sample = samplePercent / 100;
  const toPerson = review + sample;
  // 하루 예상량을 반올림할 때까지 정수 단위로 계산한다.
  const share = (review * 100 + samplePercent) / (photos * 100);
  const stored = evidence?.validation ?? {
    defects: evidence?.defects ?? 0,
    misses: evidence?.misses ?? 0,
  };
  const certified = certification(
    split,
    stored.defects,
    Math.max(stored.misses ?? 0, saved?.missedLocations ?? 0),
  );
  const storedMet = stored.misses === 0 && certified.met;
  const labelledDefects = evidence?.onlyGood ? 0 : (labelled ?? stored.defects);
  const field = evidence?.field;
  const fieldMet = !!evidence?.verified || (!evidence?.reason && !evidence?.onlyGood);
  const fastest: RoutingForecast['fastest'] = [];
  if (!storedMet) {
    if (stored.misses || saved?.missedLocations) fastest.push('retrain_without_misses');
    if (stored.defects < MINIMUM) fastest.push('add_defects_and_retrain');
  }
  if (held && !fieldMet && !field?.deletedReview) {
    if (field?.waitingForReview) fastest.push('finish_pass_candidates');
    fastest.push('confirm_defects');
  }
  return {
    modelId,
    held,
    auditPercent: percent,
    evaluation: {
      split,
      photos,
      passed,
      rejected,
      review,
      ...(own !== null && { modelReview: own, heldPasses: review - own }),
      reviewDefects,
      reviewGood: review - reviewDefects,
      rejectSample: Math.round(sample * 10) / 10,
      toPerson: Math.round(toPerson * 10) / 10,
      personShare: share,
    },
    daily: { photos: 1000, toPerson: Math.round(1000 * share), source: 'example', days: 0 },
    stored:
      stored.misses === null
        ? null
        : {
            split,
            defects: stored.defects,
            // 비교한 불량이 없으면 놓침은 0장이 아니라 미측정이다
            missed: stored.defects ? stored.misses : null,
            missedLocations: saved?.missedLocations,
            minimum: MINIMUM,
            needed: Math.max(0, MINIMUM - (split === 'test' ? stored.defects : 0)),
            met: storedMet,
            certification: certified,
          },
    field: {
      // 서버처럼 게이트의 독립 불량 수(진행 줄과 같은 수)를 쓴다
      confirmed: field?.caught ?? evidence?.defects ?? 0,
      missed: field?.missed ?? evidence?.misses ?? 0,
      needed: evidence?.needed ?? null,
      target: evidence?.missRateTarget ?? 0.05,
      waiting: !!field?.waitingForReview,
      deletedReview: !!field?.deletedReview,
      met: fieldMet,
    },
    labelledDefects,
    defectPhotosToAdd:
      stored.defects && stored.defects < MINIMUM
        ? Math.max(0, Math.ceil((MINIMUM * labelledDefects) / stored.defects) - labelledDefects)
        : null,
    fastest,
  };
}
