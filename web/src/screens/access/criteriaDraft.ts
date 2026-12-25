import type { FieldSettings, Project } from '../../api/types';
import { changedCriteria } from '../../domain/nextStep';

const precise = new Intl.NumberFormat('ko-KR', {
  style: 'percent',
  maximumSignificantDigits: 17,
  useGrouping: false,
});
export const rateText = (v: number) => precise.format(v);
const rateInput = (v: number) => rateText(v).replace('%', '');

export function criteriaSnapshot(project: Project, field?: FieldSettings, second?: number) {
  return {
    revision: project.policyRevision,
    target: project.missRateTarget ?? 0.05,
    share: project.targetReviewShare ?? 0.1,
    anomaly: project.task === 'anomaly',
    field,
    second,
  };
}

type Criteria = ReturnType<typeof criteriaSnapshot>;
export type Input = {
  miss?: string;
  share?: string;
  audit?: string;
  hours?: string;
  mode?: FieldSettings['goodOnlyStartingMode'];
};
export type Draft = { initial: Criteria; input: Input };

/** 입력을 시작한 뒤 바뀐 설정을 덮지 않는다. 읽는 중이던 항목은 처음 확인한 값부터 대조한다. */
export function changedSinceEdit(before: Criteria, now: Criteria) {
  const field = before.field;
  return (
    before.revision !== now.revision ||
    before.target !== now.target ||
    before.share !== now.share ||
    before.anomaly !== now.anomaly ||
    (before.second !== undefined && before.second !== now.second) ||
    (field !== undefined &&
      (field.fieldAuditPercent !== now.field?.fieldAuditPercent ||
        field.fieldPendingHours !== now.field?.fieldPendingHours ||
        field.goodOnlyStartingMode !== now.field?.goodOnlyStartingMode))
  );
}

/** 저장된 값은 반올림하지 않는다. 새로 바꾸는 값에만 입력 단위를 적용한다. */
export function criteriaValues(initial: Criteria, input: Input) {
  const { target, share: shareNow, anomaly, field } = initial;
  const miss = input.miss ?? rateInput(target);
  const share = input.share ?? rateInput(shareNow);
  const percent = input.audit ?? String(field?.fieldAuditPercent ?? '');
  const hours = input.hours ?? String(field?.fieldPendingHours ?? '');
  const chosen = input.mode ?? field?.goodOnlyStartingMode ?? 'hold_until_verified';
  const missValue = Number(miss);
  const missRange = miss !== '' && Number.isFinite(missValue) && missValue >= 0.1 && missValue <= 5;
  // 서버는 출하 기본값(5%)보다 느슨한 목표를 받지 않는다. 더 엄격하게 낮추는 것만 입력할 수 있다.
  const missOriginal = missValue === Number(rateInput(target)) && target <= 0.05;
  const missValid = missRange && (missOriginal || Number.isInteger(missValue * 10));
  const shareValue = Number(share);
  const shareRange =
    share !== '' && Number.isFinite(shareValue) && shareValue >= 0 && shareValue <= 100;
  const shareOriginal = shareValue === Number(rateInput(shareNow));
  const shareValid = shareRange && (shareOriginal || Number.isInteger(shareValue));
  const auditValue = Number(percent);
  const auditValid =
    !field ||
    (percent !== '' && Number.isInteger(auditValue) && auditValue >= 1 && auditValue <= 100);
  const hoursValue = Number(hours);
  const hasHours = field?.fieldPendingHours !== undefined;
  const hoursValid =
    !hasHours ||
    (hours !== '' && Number.isInteger(hoursValue) && hoursValue >= 1 && hoursValue <= 168);
  const missRate = missOriginal ? target : Math.round(missValue * 10) / 1000;
  const shareRate = shareOriginal ? shareNow : shareValue / 100;
  const changed = changedCriteria(
    {
      ...(missValid ? { miss: missRate } : {}),
      ...(anomaly && shareValid ? { share: shareRate } : {}),
      ...(field && auditValid ? { audit: auditValue } : {}),
      ...(hasHours && hoursValid ? { hours: hoursValue } : {}),
      ...(anomaly && field ? { mode: chosen } : {}),
    },
    {
      miss: target,
      share: shareNow,
      ...(field
        ? {
            audit: field.fieldAuditPercent,
            mode: field.goodOnlyStartingMode,
            hours: field.fieldPendingHours,
          }
        : {}),
    },
  );
  const valid = missValid && (!anomaly || shareValid) && auditValid && hoursValid;
  return {
    miss,
    share,
    percent,
    hours,
    chosen,
    missValue,
    missRange,
    missValid,
    shareValue,
    shareRange,
    shareValid,
    auditValue,
    auditValid,
    hoursValue,
    hasHours,
    hoursValid,
    missRate,
    shareRate,
    changed,
    valid,
  };
}
