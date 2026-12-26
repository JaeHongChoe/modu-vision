import { binaryEvaluation } from './binaryEvaluation';
import type { RoutingForecast } from '../generated';
import type { PassEvidence } from '../passEvidence';
import type { savedDetectionFacts } from './denseScenes';

/** 서버 designation.DEFAULT_DEFECT_MINIMUM과 같다: 저장된 평가에 필요한 불량 사진 수 */
const MINIMUM = 30;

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
  const storedMet = stored.misses === 0 && !saved?.missedLocations && stored.defects >= MINIMUM;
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
            needed: Math.max(0, MINIMUM - stored.defects),
            met: storedMet,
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
