import type {
  OverviewPassCriterion as PassCriterion,
  ReviewedCriterionChange,
} from '../../api/generated';
import type { PassEvidence } from '../../api/passEvidence';
import { readableText as readableReason } from '../../domain/readableText';

export { readableReason };

const count = (n: number) => Number.isSafeInteger(n) && n >= 0;

/** 이전 설치가 허용한 큰 정수는 서버 원문을 확인할 때만 대조한다. 새 값의 입력 범위는 그대로 둔다. */
function exactMinimum(c: PassCriterion) {
  const n = c.minimumDefects,
    raw = c.minimumDefectsExact;
  // 숫자 필드가 표현 범위를 넘더라도 서버가 보낸 십진수 원문은 자리 손실 없이 읽는다.
  if (typeof raw !== 'string' || typeof n !== 'number' || !(n > Number.MAX_SAFE_INTEGER))
    return null;
  return /^[1-9]\d{15,}$/.test(raw) && Number(raw) === n ? raw : null;
}

export function longMinimum(c: PassCriterion) {
  const raw = exactMinimum(c);
  return raw && raw.length > 24 ? raw : null;
}

export function shownMinimum(c: PassCriterion) {
  const raw = exactMinimum(c);
  if (!raw) return c.minimumDefects;
  if (longMinimum(c)) return raw.slice(0, 6) + '…' + raw.slice(-6);
  return BigInt(raw).toLocaleString('ko-KR');
}

/** 화면의 결론과 사진 수가 같은 평가를 설명할 때만 쓴다. 실제 합격 여부는 별도 서버 판정이다. */
export function readableCriterion(criterion: PassCriterion, modelId: string | null) {
  const { minimumDefects, facts, rule, exceptionEnabled, exceptionReason, reason } = criterion;
  // 어떤 유형에서도 자동 합격 허용은 없다. 서버가 허용 상태나 허용 사유를 보내면 읽을 수 없는 기준으로 본다.
  if (exceptionEnabled || exceptionReason) return false;
  if (criterion.minimumDefectsExact != null) {
    if (!exactMinimum(criterion)) return false;
  } else if (!count(minimumDefects) || !minimumDefects) return false;
  if (reason != null && (typeof reason !== 'string' || !reason.trim())) return false;
  if (!modelId && (facts != null || rule !== 'held')) return false;
  if (facts != null) {
    const { total, defects, missed, missedLocations, misclassifiedDefects, overcalls, units } =
      facts;
    if (units != null && (!count(units) || units > defects)) return false;
    if (
      misclassifiedDefects != null &&
      (!count(misclassifiedDefects) ||
        misclassifiedDefects < missed ||
        misclassifiedDefects > defects)
    )
      return false;
    if (!count(defects) || !count(missed) || missed > defects) return false;
    if (missedLocations != null && (!count(missedLocations) || missedLocations > defects))
      return false;
    if (total != null && (!count(total) || total < defects)) return false;
    if (overcalls != null && (!count(overcalls) || (total != null && overcalls > total - defects)))
      return false;
  }
  // 모델 선택에 쓰지 않은 시험 사진으로 잰 평가만 기준을 충족한다. 서버의 판단(certification)과도 같아야 한다.
  const meets =
    !!facts &&
    facts.split === 'test' &&
    facts.criterion?.counted !== false &&
    (facts.units ?? facts.defects) >= minimumDefects &&
    !facts.selectionMissed &&
    !facts.missed &&
    !facts.missedLocations &&
    !facts.misclassifiedDefects;
  if (criterion.certification && criterion.certification.met !== meets) return false;
  if ((rule === 'stored_evaluation') !== meets) return false;
  // 담당자 예외와 이전 설치의 허용은 어떤 유형에서도 더 이상 합격 기준이 아니다.
  return (rule === 'held' || rule === 'stored_evaluation') && !reason;
}

/** 운영 기준은 15초, 프로젝트 근거는 30초마다 읽는다. 양쪽에서 확인한 값만 서로 대조한다. */
export function criterionConflict(
  e: PassEvidence,
  current: PassCriterion | null | undefined,
  modelId: string | null,
) {
  const summary = e.passCriterion;
  if (!current) return !!summary;
  if (!readableCriterion(current, modelId)) return true;
  if (!summary) return false;
  // 어떤 유형에도 허용은 없다. 근거 쪽이 허용 상태나 허용 사유를 말하면 기준과 맞지 않는 것으로 본다.
  if (summary.exceptionEnabled || summary.exceptionReason) return true;
  if (
    (summary.ruleRevision != null && summary.ruleRevision !== (current.ruleRevision ?? 0)) ||
    (summary.approvalRevision != null && summary.approvalRevision !== current.approvalRevision) ||
    (summary.regionRevision != null && summary.regionRevision !== (current.regionRevision ?? 0))
  )
    return true;
  if (summary.rule !== current.rule || (summary.reason ?? null) !== (current.reason ?? null))
    return true;
  if (summary.minimumDefects !== undefined && summary.minimumDefects !== current.minimumDefects)
    return true;
  if (summary.facts === undefined) return false;
  if (!summary.facts || !current.facts) return summary.facts !== current.facts;
  const previous = summary.facts,
    now = current.facts;
  return (
    [
      'defects',
      'missed',
      'missedLocations',
      'misclassifiedDefects',
      'total',
      'overcalls',
      'split',
    ] as const
  ).some((k) => (previous[k] ?? null) !== (now[k] ?? null));
}

export interface CriterionDraft {
  reviewed: PassCriterion;
  revision: string;
  releaseRevision?: string;
  count: string;
  reason: string;
}

/** 저장 평가의 최소 불량 장수는 누구도 이보다 적게 정할 수 없다 (서버 designation.MINIMUM_FLOOR). */
export const MINIMUM_FLOOR = 30;

/** 수량의 자릿수를 잃지 않고 보낸다. 자동 합격 허용은 어떤 유형에서도 요청하지 않는다. */
export function criterionChange(draft: CriterionDraft, modelId: string | null) {
  const { reviewed, revision, count, reason } = draft;
  const previous = reviewed.minimumDefects;
  const n = count === '' ? previous : Number(count);
  const issue =
    count !== '' && !/^[0-9]+$/.test(count)
      ? 'digits'
      : count !== '' && !Number.isSafeInteger(n)
        ? 'tooMany'
        : count !== '' && n < MINIMUM_FLOOR
          ? 'belowFloor'
          : null;
  const changedMinimum = !issue && n !== previous;
  const changed = changedMinimum;
  const reasonIssue =
    Array.from(reason).length > 500
      ? 'reasonLimit'
      : reason && !readableReason(reason)
        ? 'reasonMissing'
        : null;
  const input: ReviewedCriterionChange | null =
    !issue &&
    changed &&
    reason.trim() &&
    !reasonIssue &&
    /^[0-9a-f]{64}$/.test(revision) &&
    readableCriterion(reviewed, modelId)
      ? {
          expectedModelId: modelId,
          expectedRevision: revision,
          ...(reviewed.ruleRevision != null ? { expectedRuleRevision: reviewed.ruleRevision } : {}),
          ...(reviewed.regionRevision != null || reviewed.ruleRevision != null
            ? { expectedRegionRevision: reviewed.regionRevision ?? 0 }
            : {}),
          ...(draft.releaseRevision && n < previous
            ? { expectedReleaseRevision: draft.releaseRevision }
            : {}),
          reason: reason.trim(),
          ...(changedMinimum ? { minimumDefects: n } : {}),
        }
      : null;
  const confirmation = n < previous ? 'relax' : null;
  return { input, issue, reasonIssue, changed, confirmation } as const;
}
