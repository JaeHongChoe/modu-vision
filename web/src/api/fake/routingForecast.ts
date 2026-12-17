import type { RoutingForecast } from '../generated';
import type { PassEvidence } from '../passEvidence';
import type { savedDetectionFacts } from './denseScenes';

/** 서버 designation.DEFAULT_DEFECT_MINIMUM과 같다: 저장된 평가에 필요한 불량 사진 수 */
const MINIMUM = 30;
/** 가짜 데이터셋의 라벨된 불량 사진 수 */
const LABELLED = 40;

/**
 * 가짜 어댑터의 재검 예상량. 서버(backend/api/v2/routing_forecast.py)와 같은 계산을 한다:
 * 평가 사진 52장(양품 후보 30·확신 불량 18·애매 4)을 지금 판정 규칙으로 나누고 하루 1,000장(예시)에 곱한다.
 * 보류 중이면 양품 후보·애매한 사진은 사람에게, 확신 불량은 불합격으로 두고 표본 비율만큼 사람에게 보낸다.
 */
export function fakeRoutingForecast(
  modelId: string,
  evidence: PassEvidence | null,
  percent: number,
  saved?: ReturnType<typeof savedDetectionFacts>,
): RoutingForecast {
  const held =
    !evidence || evidence.validation?.misses === null || (!!evidence.reason && !evidence.override);
  const split = saved?.split ?? 'test';
  const photos = saved?.total ?? 52;
  // 저장 평가 예시는 맞힌 위치를 불합격으로 보내고 나머지는 모두 확인합니다.
  const passed = held || saved ? 0 : 30;
  const rejected = saved ? saved.defects - saved.missedLocations : 18;
  const review = photos - passed - rejected;
  const reviewDefects = saved?.missedLocations ?? 1;
  const sample = ((held ? rejected : passed + rejected) * percent) / 100;
  const toPerson = review + sample;
  const share = toPerson / photos;
  const stored = evidence?.validation ?? {
    defects: evidence?.defects ?? 0,
    misses: evidence?.misses ?? 0,
  };
  const storedMet = stored.misses === 0 && !saved?.missedLocations && stored.defects >= MINIMUM;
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
            missed: stored.misses,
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
    labelledDefects: evidence?.onlyGood ? 0 : LABELLED,
    defectPhotosToAdd:
      stored.defects && stored.defects < MINIMUM
        ? Math.max(0, Math.ceil((MINIMUM * LABELLED) / stored.defects) - LABELLED)
        : null,
    fastest,
  };
}
