import { formatEventTime, formatStamp } from '../domain/format';
import { modelNumber } from '../domain/modelNames';
import { unnamedModel } from './cardNames';
import { num } from '../domain/num';
import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import { line } from '../messages.line';
import { copyResult, serverFolders } from '../messages.inspect';
import { inspectionChanges } from './inspectionApproval';
import type { ApprovalItem, TimelineItem } from './timeline';

const O = L.operation;
type Target = ApprovalItem['target'];
const hash = (v: unknown) => typeof v === 'string' && /^[a-f0-9]{64}$/.test(v);
const count = (v: unknown): v is number =>
  typeof v === 'number' && Number.isSafeInteger(v) && v >= 0;
const readable = (v: unknown): v is string =>
  typeof v === 'string' && !!v.trim() && !/[\p{Cc}\u202a-\u202e\u2066-\u2069]/u.test(v);
const model = (v: unknown) =>
  typeof v === 'string' && /^[a-zA-Z0-9_-]{1,100}$/.test(v) ? modelNumber(v) : '';

function destination(target: Target, registered: unknown) {
  if (!hash(target.outputRevision) || !readable(registered)) return null;
  const label = target.outputName;
  if (label === undefined) return '복사 대상 · ' + serverFolders.outputFallback(registered);
  if (!readable(label)) return null;
  return (
    '판정별 복사 폴더 · ' +
    (label !== registered ? label + ' (등록 이름 ' + registered + ')' : registered)
  );
}

function watchStart(target: Target) {
  const {
    folder,
    publication,
    quietSeconds,
    maxAttempts,
    temporaryPattern,
    copyTo,
    expectedIntervalSeconds,
    defaultIntervalSeconds,
  } = target;
  const interval = expectedIntervalSeconds ?? defaultIntervalSeconds;
  if (
    !model(target.model_id) ||
    !readable(folder) ||
    !hash(target.inputRevision) ||
    !publication ||
    !Object.hasOwn(line.watch.arrival, publication) ||
    typeof quietSeconds !== 'number' ||
    !Number.isFinite(quietSeconds) ||
    quietSeconds < 0.1 ||
    quietSeconds > 3600 ||
    !count(maxAttempts) ||
    maxAttempts < 1 ||
    maxAttempts > 100 ||
    !readable(temporaryPattern) ||
    (expectedIntervalSeconds === undefined) === (defaultIntervalSeconds === undefined) ||
    !count(interval) ||
    interval < 1 ||
    interval > 86400 ||
    (copyTo === undefined &&
      (target.outputName !== undefined || target.outputRevision !== undefined))
  )
    return null;
  const dest = copyTo === undefined ? line.live.notSorted : destination(target, copyTo);
  if (!dest) return null;
  return [
    '입력 폴더 · ' + folder,
    ...unnamedModel(target),
    dest,
    '사진이 들어오는 방식 · ' + line.watch.arrival[publication].label,
    '안정화 대기 시간 ' + quietSeconds + '초 · 최대 ' + num(maxAttempts) + '회 시도',
    '임시 이름 패턴 · ' + temporaryPattern,
    '예상 사진 간격 · ' +
      (expectedIntervalSeconds === undefined ? '서버 기본값 ' : '') +
      num(interval) +
      '초',
    publication === 'settled' ? O.settled : line.watch.arrival[publication].caution,
    line.watch.folderNote,
  ];
}

function retiredRun(item: ApprovalItem, run: Record<string, unknown>) {
  const { total, processed, reviewCount, needsReviewCount, decisions, regionDecisions, state } =
    run;
  const undecidable = run.undecidableReviewCount ?? 0;
  if (
    !count(total) ||
    !count(processed) ||
    processed > total ||
    !count(reviewCount) ||
    reviewCount > processed ||
    !count(needsReviewCount) ||
    needsReviewCount > total ||
    !count(undecidable) ||
    undecidable > needsReviewCount ||
    !count(decisions) ||
    !count(regionDecisions) ||
    typeof state !== 'string' ||
    !['completed', 'aborted', 'failed', 'needs_review'].includes(state)
  )
    return null;
  const lines = [
    '전체 ' +
      num(total) +
      '장 중 ' +
      num(processed) +
      '장 처리 · 미처리 ' +
      num(total - processed) +
      '장',
    '확인 대기 ' + num(reviewCount) + '장 · 재검토 필요 ' + num(needsReviewCount) + '장',
    '사람의 판정 이력 · 사진 ' + num(decisions) + '건 · 영역 ' + num(regionDecisions) + '건',
  ];
  switch (item.tool) {
    case 'copy_inspection': {
      const dest = destination(item.target, item.target.folder);
      if (!dest || needsReviewCount > undecidable || !['completed', 'aborted'].includes(state))
        return null;
      return [
        dest,
        ...lines,
        ...(undecidable ? [copyResult.leavesOut(undecidable)] : []),
        M.approval.inspectionCopy,
      ];
    }
    case 'archive_inspection':
      return run.archived ? null : [...lines, O.archive];
    case 'delete_inspection':
      return run.archived && item.recoverable === false
        ? [...lines, O.delete, O.beforeDelete, M.approval.irreversible]
        : null;
    default:
      return null;
  }
}

export function operationChanges(item: ApprovalItem): string[] | null {
  const { tool, target } = item;
  if (tool === 'inspect_folder') {
    const lines = inspectionChanges(item);
    if (!lines || !readable(target.folder) || !hash(target.inputRevision)) return null;
    if (target.bundleId !== undefined) {
      if (!readable(target.bundleId)) return null;
      lines.push('묶음 번호 · ' + target.bundleId);
    }
    return lines;
  }
  if (tool === 'start_watch') return watchStart(target);
  const { jid, inspection: run } = target;
  if (
    typeof jid !== 'string' ||
    !/^[0-9a-f]{32}$/.test(jid) ||
    !run ||
    !readable(run.displayName) ||
    (run.createdAt !== null && (!readable(run.createdAt) || !formatStamp(run.createdAt))) ||
    (run.folder !== null && !readable(run.folder)) ||
    (run.watch && run.folder === null) ||
    !model(run.modelId) ||
    !hash(run.policyRevision) ||
    ![run.watch, run.archived, run.trial].every((v) => typeof v === 'boolean') ||
    (run.watch && run.trial) ||
    typeof run.state !== 'string' ||
    !Object.hasOwn(M.results.inspection.state, run.state)
  )
    return null;
  const source = run.folder
    ? (run.watch ? '실시간 검사 · ' : '폴더 검사 · ') + run.folder
    : run.createdAt
      ? '사진 업로드 검사'
      : '입력 기록 미확인';
  const lines = [
    source,
    run.createdAt ? '시작 시각 · ' + formatEventTime(run.createdAt) : '시작 시각 미확인',
    ...unnamedModel(target),
    (run.archived ? '보관함 · ' : '') +
      (run.trial ? '비운영 검사 · ' : '') +
      M.results.inspection.state[run.state]!,
  ];
  if (run.watch && run.state === 'failed')
    lines.push(
      readable(run.stopReason)
        ? '중지 사유 · ' + run.stopReason
        : '중지 사유가 기록되지 않았습니다.',
    );
  if (run.copyTo !== undefined) {
    if (!run.watch || !readable(run.copyTo)) return null;
    lines.push('실시간 복사 폴더 등록 이름 · ' + run.copyTo);
  }
  if (tool === 'watch_control') {
    if (!run.watch || run.archived) return null;
    if (target.action === 'pause' && ['accepted', 'running'].includes(run.state))
      return [...lines, O.pause, line.live.pauseNote];
    if (target.action === 'resume' && ['failed', 'paused'].includes(run.state))
      return [...lines, O.resume];
    return null;
  }
  if (tool === 'cancel_inspection') {
    if (
      run.archived ||
      !(run.watch ? ['accepted', 'running', 'paused', 'failed'] : ['accepted', 'running']).includes(
        run.state,
      )
    )
      return null;
    return run.watch
      ? [...lines, O.stop, line.live.stopConfirmBody]
      : [...lines, M.approval.inspectionCancel];
  }
  const details = retiredRun(item, run);
  return details ? [...lines, ...details] : null;
}

/** HTTP 성공만으로는 누락 여부를 알 수 없다. 이전 실행의 기록에도 같은 기준을 쓴다. */
export function copyNeedsAttention(item: TimelineItem): boolean {
  if (item.kind !== 'step' || item.tool !== 'copy_inspection' || item.status !== 'done')
    return false;
  const { processed, copiedCount } = item.result ?? {};
  return !count(processed) || processed === 0 || copiedCount !== processed;
}

export function copyReceipt(
  title: string,
  { processed, copiedCount: copied, restoredHeld }: Record<string, unknown>,
) {
  if (!count(processed) || !count(copied) || copied > processed)
    return { title, lines: [O.missingCount], warningLines: [0] };
  if (processed === 0) return { title, lines: [O.empty], warningLines: [0] };
  const summary = O.copied(processed, copied);
  const held = count(restoredHeld) && restoredHeld > 0 ? [O.restoredHeld(restoredHeld)] : [];
  return processed === copied
    ? { title, lines: [summary, ...held] }
    : { title, lines: [summary, O.partial(processed - copied), ...held], warningLines: [1] };
}
