import { isActiveRun, type InspectionRun } from '../../api/inspection';
import { openReviewCount } from '../../domain/inspection';

const count = (n: unknown): n is number =>
  typeof n === 'number' && Number.isSafeInteger(n) && n >= 0;

export function unprocessedCount({ total, processed, watch, queueLength }: InspectionRun) {
  if (!count(total) || !count(processed) || processed > total) return null;
  const left = total - processed;
  // 실시간 검사의 대기 수에는 접수 전 파일과 접수 후 미처리 사진이 모두 들어 있다.
  if (watch) return count(queueLength) && queueLength >= left ? queueLength : null;
  return left;
}

export interface IncompleteRun {
  run: InspectionRun;
  left: number | null;
}

function priority(a: InspectionRun, b: InspectionRun) {
  return (
    Number(a.trial === true) - Number(b.trial === true) ||
    Number(!!a.deletedAt) - Number(!!b.deletedAt) ||
    (b.createdAt ?? '').localeCompare(a.createdAt ?? '')
  );
}

export function inspectionWork(available: InspectionRun[], deleted: InspectionRun[]) {
  // 목록을 나누어 읽는 사이에 삭제되었다면 열 수 없는 쪽으로 처리한다.
  const records = new Map(available.map((run) => [run.id, run]));
  for (const run of deleted) if (run.deletedAt) records.set(run.id, run);
  const open: InspectionRun[] = [];
  const incomplete: IncompleteRun[] = [];
  let active = false;
  let unknownReviews = false;
  for (const run of records.values()) {
    if (!run.deletedAt) {
      if (!count(run.reviewCount) || (count(run.processed) && run.reviewCount > run.processed))
        unknownReviews = true;
      else if (openReviewCount(run) > 0) open.push(run);
    }
    if (isActiveRun(run.state)) {
      active = true;
      continue;
    }
    const left = unprocessedCount(run);
    if (left !== 0) incomplete.push({ run, left });
  }
  open.sort(priority);
  incomplete.sort((a, b) => priority(a.run, b.run));
  return { open, incomplete, active, unknownReviews };
}
