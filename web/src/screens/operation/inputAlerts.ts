import { operationStamp } from '../../domain/operationTime';
import { lineKeyNumbers } from '../../domain/lineKeyNumbers';
import type { OperationsStatus } from '../../api/generated';
import { overview } from '../../messages.operation';

const A = overview.alerts;

export type InputClock = { timeZone: string; legacy: boolean };

export const inputZone = (clock?: InputClock) =>
  clock ? overview.today.zone(clock.timeZone, clock.legacy) : 'UTC';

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
  clock?: InputClock,
) {
  const stamp = (at: string | null) => {
    const time = operationStamp(at, clock?.timeZone ?? 'UTC');
    return time ? `${time} (${inputZone(clock)})` : null;
  };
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
    if (row.activityIssue) issues.push(row.activityIssue);
    const frames = row.duplicateFrames;
    if (kind === A.watch && frames?.lastAlertAt) {
      issues.push(
        frames.consecutive >= 3
          ? A.frozen(frames.consecutive)
          : A.frozenEarlier(stamp(frames.lastAlertAt) ?? frames.lastAlertAt),
      );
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
      const last = stamp(row.lastPhotoAt);
      if (last) issues.push(A.lastPhoto(last));
    }
    const copies = row.copiesWaiting;
    if (copies)
      issues.push(A.copiesWaiting(copies.name, copies.cause, copies.count, row.stopReason));
    if (row.modelMismatch) {
      issues.push(A.mismatch);
      if (row.modelId && modelLabel) issues.push(A.model(modelLabel(row.modelId)));
    }
    return issues.length
      ? [
          {
            key: kind + row.id,
            resume: row.canResume
              ? { id: row.id, line: kind === A.line, number: row.stopNumber ?? 0 }
              : undefined,
            source,
            soloMonitor,
            text: `${source} · ${issues.join(' ')}`,
          },
        ]
      : [];
  });
  return [
    ...inputs,
    // 쓰지 못한 사본(copies_not_written)은 위에서 그 검사 입력의 줄에 표시한다.
    ...(status.storageIssues ?? []).flatMap((issue) =>
      // 화면은 이 key로 다른 알림이 이미 말한 문제를 뺀다. 폴더마다 한 줄인 것만 폴더를 붙인다.
      (issue === 'copies_confirm'
        ? (status.copyQuestions ?? []).map((one) => ({
            key: `${issue} ${one.output}`,
            text: A.copyQuestion(one.name, one.count),
          }))
        : issue === 'copies_not_written'
          ? []
          : [
              {
                key: issue as string,
                text:
                  A.storage[issue] +
                  (issue === 'low_disk_space' && status.afterUpgrade
                    ? ' ' + status.afterUpgrade
                    : ''),
              },
            ]
      ).map((row) => ({ ...row, source: undefined, soloMonitor: false, resume: undefined })),
    ),
  ];
}
