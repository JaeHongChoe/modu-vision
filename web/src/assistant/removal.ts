import { formatEventTime } from '../domain/format';
import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import type { ApprovalItem, Timeline, TimelineItem } from './timeline';

const R = L.removal;
const unknownQueue = '통보·메일 전송 대기 건수와 실패 건수를 확인할 수 없습니다.';

const count = (value: unknown): value is number =>
  typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;

export function removalPreview(item: ApprovalItem): string[] | null {
  const { projectName, removal } = item.target;
  if (
    !item.requestId ||
    item.recoverable !== false ||
    !count(item.photoCount) ||
    !count(item.modelCount) ||
    typeof projectName !== 'string' ||
    !projectName.trim() ||
    /[\p{Cc}\u202a-\u202e\u2066-\u2069]/u.test(projectName) ||
    !removal ||
    typeof removal !== 'object' ||
    Array.isArray(removal)
  )
    return null;
  const {
    photos,
    excluded,
    models,
    snapshots,
    trainingOriginals: originals,
    inspections,
    decisions,
    pending,
    failed,
    secondChecks,
    undecided,
    correctionMessage,
    undeliveredCorrections,
  } = removal as Record<string, unknown>;
  if (!count(photos) || !count(excluded) || !count(models) || !count(snapshots)) return null;
  if (!count(originals)) return null;
  if (!count(inspections)) return null;
  const unknownLedger =
    (decisions === null || count(decisions)) &&
    pending === null &&
    failed === null &&
    typeof correctionMessage === 'string' &&
    (!!correctionMessage || (count(decisions) && undeliveredCorrections === 0));
  if (!unknownLedger && (!count(decisions) || !count(pending) || !count(failed))) return null;
  const unknownWork = secondChecks === null && undecided === null;
  if (!unknownWork && (!count(secondChecks) || !count(undecided))) return null;
  const made = formatEventTime(item.target.projectCreatedAt);
  return [
    // 이름이 같은 프로젝트는 만든 시각으로 구별한다.
    made ? R.created(made) : R.noCreated,
    M.approval.projectDelete(photos, models),
    R.photos(photos, excluded),
    R.models(models, snapshots),
    ...(originals ? [R.originals(originals)] : []),
    count(decisions) ? R.records(inspections, decisions) : R.unknownLedger(inspections),
    count(secondChecks) && count(undecided) ? R.openWork(secondChecks, undecided) : R.unknownWork,
    ...(undeliveredCorrections === 0 ? ['미전송 정정 통보 0건'] : []),
    ...(typeof correctionMessage === 'string' && correctionMessage ? [correctionMessage] : []),
    ...(count(pending) && count(failed)
      ? [R.alerts(pending, failed)]
      : count(decisions) && correctionMessage !== unknownQueue
        ? [unknownQueue]
        : []),
    R.effect,
    R.backup,
    M.approval.irreversible,
  ];
}

/** 승인 응답을 잃었을 때도 이 프로젝트의 같은 승인과 실제 삭제 결과가 모두 있어야 한다. */
export function savedRemoval(
  timeline: Timeline,
  project: string,
  requestId: string,
): boolean | null {
  let approved = false;
  for (const item of timeline.items) {
    if (item.kind === 'approval') {
      approved =
        item.tool === 'delete_project' &&
        item.target.project_id === project &&
        item.requestId === requestId &&
        item.decision === 'approved';
    }
    if (approved && item.kind === 'step' && item.tool === 'delete_project') {
      const result = item.result;
      return item.status === 'done' &&
        result?.deleted === project &&
        result.recoverable === false &&
        typeof result.complete === 'boolean'
        ? result.complete
        : null;
    }
  }
  return null;
}

export function removalNeedsAttention(item: TimelineItem): boolean {
  return (
    item.kind === 'step' &&
    item.tool === 'delete_project' &&
    item.status === 'done' &&
    item.result?.complete !== true
  );
}

/** 지금은 없는 프로젝트의 이름: 마지막 삭제 승인 카드에 있던 것 */
export function removedName(items: readonly TimelineItem[]): string | null {
  const card = items.findLast((i) => i.kind === 'approval' && i.tool === 'delete_project');
  const name = card?.kind === 'approval' ? card.target.projectName : null;
  return typeof name === 'string' && name.trim() ? name : null;
}
