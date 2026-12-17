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

export function hasException(criterion: PassCriterion) {
  return (
    criterion.exceptionEnabled ??
    (criterion.rule === 'manager_exception' || criterion.rule === 'legacy_allowance')
  );
}

/** 화면의 결론과 사진 수가 같은 평가를 설명할 때만 쓴다. 실제 합격 여부는 별도 서버 판정이다. */
export function readableCriterion(criterion: PassCriterion, modelId: string | null) {
  const { minimumDefects, facts, rule, exceptionEnabled, exceptionReason, reason } = criterion;
  if (criterion.minimumDefectsExact != null) {
    if (!exactMinimum(criterion)) return false;
  } else if (!count(minimumDefects) || !minimumDefects) return false;
  if (exceptionEnabled != null && typeof exceptionEnabled !== 'boolean') return false;
  if ([reason, exceptionReason].some((v) => v != null && (typeof v !== 'string' || !v.trim())))
    return false;
  if (exceptionReason && reason && exceptionReason !== reason) return false;
  if (!modelId && (facts != null || rule !== 'held')) return false;
  if (facts != null) {
    const { total, defects, missed, missedLocations, overcalls } = facts;
    if (!count(defects) || !count(missed) || missed > defects) return false;
    if (missedLocations != null && (!count(missedLocations) || missedLocations > defects))
      return false;
    if (total != null && (!count(total) || total < defects)) return false;
    if (overcalls != null && (!count(overcalls) || (total != null && overcalls > total - defects)))
      return false;
  }
  const meets =
    !!facts && facts.defects >= minimumDefects && !facts.missed && !facts.missedLocations;
  if ((rule === 'stored_evaluation') !== meets) return false;
  switch (rule) {
    case 'held':
      return !exceptionEnabled && !reason && !exceptionReason;
    case 'stored_evaluation':
      return !reason && (!exceptionReason || exceptionEnabled === true);
    case 'manager_exception':
      return exceptionEnabled !== false && !!reason;
    case 'legacy_allowance':
      return exceptionEnabled !== false;
    default:
      return false;
  }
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
  if (e.reason && e.override && !hasException(current)) return true;
  if (!summary) return false;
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
  if (
    summary.exceptionEnabled !== undefined &&
    summary.exceptionEnabled !== current.exceptionEnabled
  )
    return true;
  if (summary.exceptionReason !== undefined && summary.exceptionReason !== current.exceptionReason)
    return true;
  if (summary.facts === undefined) return false;
  if (!summary.facts || !current.facts) return summary.facts !== current.facts;
  const previous = summary.facts,
    now = current.facts;
  return (['defects', 'missed', 'missedLocations', 'total', 'overcalls', 'split'] as const).some(
    (k) => (previous[k] ?? null) !== (now[k] ?? null),
  );
}

export interface CriterionDraft {
  reviewed: PassCriterion;
  revision: string;
  releaseRevision?: string;
  count: string;
  reason: string;
  allow: boolean;
}

/** 수량의 자릿수를 잃거나 기존 명시적 허용을 새 서면 예외로 바꿔서 보내지 않는다. */
export function criterionChange(draft: CriterionDraft, modelId: string | null) {
  const { reviewed, revision, count, reason, allow } = draft;
  const previous = reviewed.minimumDefects;
  const n = count === '' ? previous : Number(count);
  const issue =
    count !== '' && (!/^[0-9]+$/.test(count) || n < 1)
      ? 'digits'
      : count !== '' && !Number.isSafeInteger(n)
        ? 'tooMany'
        : null;
  const changedMinimum = !issue && n !== previous;
  const wasAllowed = hasException(reviewed);
  const changedException = !!modelId && wasAllowed !== allow;
  const changed = changedMinimum || changedException;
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
          ...(draft.releaseRevision && (allow || n < previous)
            ? { expectedReleaseRevision: draft.releaseRevision }
            : {}),
          reason: reason.trim(),
          ...(changedMinimum ? { minimumDefects: n } : {}),
          ...(changedException ? { allowException: allow } : {}),
        }
      : null;
  const confirmation = allow ? (wasAllowed ? 'keep' : 'release') : n < previous ? 'relax' : null;
  return { input, issue, reasonIssue, changed, confirmation } as const;
}
