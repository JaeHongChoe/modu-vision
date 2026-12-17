import { formatDateTime } from '../../domain/format';
import { lineKeyNumbers } from '../../domain/lineKeyNumbers';
import type { OperationsStatus } from '../../api/generated';
import { overview } from '../../messages.operation';

const A = overview.alerts;

export function lineKeyNames(keys: OperationsStatus['lineKeys']) {
  const number = lineKeyNumbers(keys);
  return (row: OperationsStatus['lineKeys'][number]) =>
    row.displayName && row.displayName !== row.id.slice(0, 8)
      ? A.namedKey(row.displayName, number(row.id))
      : number(row.id);
}

export function inputAlerts(
  status: OperationsStatus,
  modelLabel?: (id: string) => string,
  team = true,
) {
  const keyName = lineKeyNames(status.lineKeys);
  const inputs = [
    ...status.watches.map((row) => ({ row, kind: A.watch })),
    ...status.lineKeys.map((row) => ({ row, kind: A.line })),
  ].flatMap(({ row, kind }) => {
    const name = kind === A.line ? keyName(row) : (row.displayName ?? row.id.slice(0, 8));
    const source = `${kind} ${name}`;
    const issues = [];
    if (row.stopReason) {
      // 서버가 덧붙인 조치 안내는 역할에 맞게 경고 아래에서 한 번만 표시한다.
      const reason = row.stopReason;
      const suffix = A.lineResumeHint;
      const canSplit = kind === A.line && row.canResume && reason.endsWith(suffix);
      issues.push((canSplit && reason.slice(0, -suffix.length).trim()) || reason);
    }
    const soloMonitor = row.inputStopped && kind === A.line && !team;
    if (row.inputStopped) {
      issues.push(
        kind === A.watch
          ? A.watchStopped(row.expectedIntervalSeconds)
          : soloMonitor
            ? A.stoppedSolo
            : A.stopped,
      );
      const last = formatDateTime(row.lastPhotoAt);
      if (last) issues.push(A.lastPhoto(last));
    }
    if (row.modelMismatch) {
      issues.push(A.mismatch);
      if (row.modelId && modelLabel) issues.push(A.model(modelLabel(row.modelId)));
    }
    return issues.length
      ? [
          {
            key: kind + row.id,
            resume: row.canResume ? { id: row.id, line: kind === A.line } : undefined,
            source,
            soloMonitor,
            text: `${source} · ${issues.join(' ')}`,
          },
        ]
      : [];
  });
  return [
    ...inputs,
    ...(status.storageIssues ?? []).map((issue) => ({
      key: issue,
      source: undefined,
      soloMonitor: false,
      text: A.storage[issue],
      resume: undefined,
    })),
  ];
}
