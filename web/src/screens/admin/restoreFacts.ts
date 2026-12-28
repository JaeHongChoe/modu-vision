import type { BackupOverview } from '../../api/setup';
import { formatEventTime } from '../../domain/format';
import { backups as M } from '../../messages.adminSetup';

type Receipt = NonNullable<BackupOverview['lastRestore']>;

/** 새 설치의 최근 백업 시각은 복원한 자료의 기준 시각이 아니다. */
export function restoreFacts(receipt: Receipt) {
  const digest =
    receipt.archiveSha256 && /^[0-9a-f]{64}$/.test(receipt.archiveSha256)
      ? receipt.archiveSha256
      : null;
  const checked = receipt.verified && receipt.decisionFilesVerified === true;
  const snapshot = checked ? formatEventTime(receipt.snapshotAt) : null;
  const latest =
    checked && receipt.decisions > 0 && receipt.undatedDecisions === 0
      ? formatEventTime(receipt.latestDecisionAt)
      : null;
  const warnings: string[] = [];
  if (!digest) warnings.push(M.unknownDigest);
  if (!checked && receipt.decisions > 0) warnings.push(M.decisionsUnknown);
  if (checked && receipt.decisions > 0 && !latest)
    warnings.push(M.undated(receipt.undatedDecisions || null));
  if (receipt.storesVerified === false) warnings.push(M.storesUnknown);
  if (receipt.storesVerified != null && receipt.newerThanServer == null)
    warnings.push(M.versionUnknown);
  if (receipt.clockMismatch) warnings.push(M.clockMismatch);
  for (const item of receipt.warnings ?? [])
    warnings.push(M.linePhotosMissing(item.project, item.count, item.decisions));
  return {
    digest,
    snapshot,
    latest,
    warnings,
    checked,
    knownPeriod: !!snapshot && !receipt.clockMismatch && (!receipt.decisions || !!latest),
  };
}
