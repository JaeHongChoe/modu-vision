import { formatShortId } from '../domain/format';
import { assistant as M, inspection } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import type { StepText } from './describe';
import type { TimelineItem } from './timeline';

const I = M.results.inspection;
const S = L.inspectionStatus;
const count = (n: unknown): n is number =>
  typeof n === 'number' && Number.isSafeInteger(n) && n >= 0;

type Result = Record<string, unknown>;

export const isInspectionStart = (tool: string) =>
  tool === 'start_watch' || tool === 'inspect_folder' || tool === 'inspect_uploaded';

const validId = (id: unknown): id is string => typeof id === 'string' && /^[a-f0-9]{32}$/.test(id);

// 시작 응답에는 처리 상태가 없다. 처리 여부는 같은 번호의 상태를 읽은 뒤에만 알 수 있다.
export function inspectionReceipt(title: string, tool: string, r: Result): StepText {
  if (!validId(r.id))
    return { title, lines: [S.noReceipt], warningLines: [0], attention: S.noStatus };
  const lines: string[] = [tool === 'start_watch' ? L.operation.watchStarted : I.started];
  if (r.trial === true) lines.push(S.trial);
  return { title, lines, accepted: true };
}

export const isInspectionReading = (tool: string) =>
  tool === 'inspection_status' || tool === 'watch_control' || tool === 'cancel_inspection';

// 종류 분류의 counts에는 확인 대기가 들어 있지 않다. 나머지 검사의 REVIEW는 대기 장수와 같다.
function buckets(r: Result, processed: number, pending: number) {
  const { mode, counts } = r;
  if (!counts || typeof counts !== 'object' || Array.isArray(counts)) return null;
  const sorting = mode === 'sorting';
  if (!sorting && mode !== undefined && mode !== 'inspection') return null;
  let sum = sorting ? pending : 0;
  let review = 0;
  const rows: [string, number][] = [];
  for (const [label, n] of Object.entries(counts)) {
    if (!count(n) || n > processed - sum) return null;
    if (sorting ? !/^label_[0-9a-f]{12}$/.test(label) : !Object.hasOwn(M.results.verdict, label))
      return null;
    if (label === 'REVIEW') review = n;
    sum += n;
    rows.push([label, n]);
  }
  if (sum !== processed || (!sorting && review !== pending)) return null;
  return rows;
}

// 검사 진행 조회의 성공과 판정 확정은 다르다. 이전 기록도 근거가 없는 장수를 0으로 읽지 않는다.
export function inspectionSnapshot(r: Result) {
  const { total, processed, reviewCount, needsReviewCount } = r;
  const state = typeof r.state === 'string' && Object.hasOwn(I.state, r.state) ? r.state : null;
  const progress =
    count(total) && count(processed) && processed <= total
      ? { total, processed, left: total - processed }
      : null;
  const pending =
    progress && count(reviewCount) && reviewCount <= progress.processed ? reviewCount : null;
  const blocked =
    progress && count(needsReviewCount) && needsReviewCount <= progress.total
      ? needsReviewCount
      : null;
  // 첫 사람의 확정은 두 번째 사람이 동의하기 전까지 확정한 판정이 아니다. 대조할 수 없는 확인도 끝난 것으로 보지 않는다.
  const checks = r.secondChecks as Result | null | undefined;
  const allChecks =
    checks == null
      ? 0
      : count(checks.pending) && (checks.unmatched === undefined || count(checks.unmatched))
        ? checks.pending + (checks.unmatched ?? 0)
        : null;
  // 두 번째 사람을 기다리는 합격은 확인 대기(reviewCount)에 이미 들어 있다. 여기서는 그 밖의 확인만 센다.
  const passes = r.unconfirmedPassCount ?? 0;
  const second =
    allChecks === null || !count(passes) || passes > (pending ?? 0)
      ? null
      : Math.max(0, allChecks - passes);
  const rows = progress && pending !== null ? buckets(r, progress.processed, pending) : null;
  // 진행 중에는 아직 처리하지 않은 사진에도 이전 검사에서 이어받은 판정이 있을 수 있다.
  const inconsistent =
    !state ||
    !progress ||
    (reviewCount !== undefined && pending === null) ||
    (needsReviewCount !== undefined && blocked === null) ||
    second === null ||
    (progress !== null && second > progress.processed) ||
    (blocked !== null && pending !== null && blocked > pending + progress.left) ||
    (r.counts !== undefined && rows === null) ||
    (state === 'completed' &&
      (!rows ||
        (blocked !== null && blocked > 0) ||
        (pending === 0 && (blocked === null || r.mode === undefined))));
  // 실시간 검사의 파일 대기 수는 접수 전 파일과 접수 후 미처리 사진을 모두 센다.
  // 항목이 없는 과거 응답이나 일괄 검사에는 파일 수를 추정해 붙이지 않는다.
  const queue =
    r.queueLength === undefined
      ? undefined
      : count(r.queueLength) && (!progress || r.queueLength >= progress.left)
        ? r.queueLength
        : null;
  const clear = queue === undefined || queue === 0;
  const empty = state === 'completed' && clear && !inconsistent && progress.total === 0;
  const closed =
    state === 'completed' &&
    clear &&
    !inconsistent &&
    !empty &&
    progress.left === 0 &&
    pending === 0 &&
    second === 0;
  const value =
    progress && progress.total && clear && !inconsistent
      ? progress.processed / progress.total
      : null;
  return {
    state,
    progress,
    pending,
    second,
    blocked,
    rows,
    queue,
    inconsistent,
    empty,
    closed,
    value,
  };
}

export function inspectionText(
  title: string,
  r: Result,
  labelName: (label: string) => string,
  cancelling: boolean,
): StepText {
  const { state, progress, pending, second, blocked, rows, queue, inconsistent, empty, closed } =
    inspectionSnapshot(r);
  const finished = state === 'completed';
  const stopped = state === 'aborted' || state === 'failed';
  const left = finished || stopped || state === 'needs_review' ? progress?.left : 0;
  const name = finished
    ? inconsistent || queue === null
      ? S.noStatus
      : left || queue
        ? S.processingCheck
        : S.processed
    : state
      ? I.state[state]!
      : S.noStatus;
  const lines = empty
    ? [S.empty]
    : progress
      ? [
          queue === undefined
            ? I.progress(name, progress.processed, progress.total)
            : progress.total === 0
              ? S.waitingInput(name)
              : S.acceptedPhotos(name, progress.processed, progress.total),
        ]
      : name === S.noStatus
        ? []
        : [name];
  const warningLines: number[] = [];
  const warn = (line: string) => {
    warningLines.push(lines.length);
    lines.push(line);
  };
  if (validId(r.id))
    lines.push((closed ? '' : S.atCheck + ' · ') + L.download.run(formatShortId(r.id)));
  if (r.trial === true) lines.push(S.trial);
  if (empty) return { title, lines, warningLines: [0], attention: L.operation.checkCount };
  if (queue === null) warn(S.unknownQueue);
  if (queue) {
    warn(S.files(queue, stopped));
    if (progress?.left) warn(S.inQueue(progress.left));
  }
  if (inconsistent) {
    if (progress) warningLines.push(0);
    warn(S.unknown);
    return { title, lines, warningLines, attention: L.operation.checkCount };
  }
  const active = state === 'accepted' || state === 'running';
  for (const [label, n] of rows ?? []) {
    if (label === 'REVIEW' && n === pending) continue;
    lines.push(I.counts(r.mode === 'sorting' ? labelName(label) : M.results.verdict[label]!, n));
  }
  if (pending) warn(I.review(pending));
  if (second) warn(S.secondPending(second));
  if (blocked) {
    warn(S.again(blocked));
    warn(progress?.left === 0 ? S.overlap : S.checkOverlap);
  }
  if (left && !queue) warn(inspection.unprocessed(left));
  if (cancelling && state === 'aborted') lines.push(I.stopped);
  if (closed) lines.push(S.noneAtCheck);
  else if (finished && (pending || second)) warn(S.reviewFirst);
  if (queue === null) return { title, lines, warningLines, attention: L.operation.checkCount };
  if (!active && !closed) {
    if (!finished || left) warningLines.unshift(0);
    const attention = finished ? (left || queue ? S.processingCheck : S.pending) : name;
    return { title, lines, warningLines, attention };
  }
  return warningLines.length ? { title, lines, warningLines } : { title, lines };
}

// 지난 요청도 조회 당시의 사실만 안내한다. 모델 문장은 펼쳐 볼 수 있도록 답변 원문에 남긴다.
export function inspectionNotice(items: TimelineItem[]) {
  const steps = items.filter((item) => item.kind === 'step');
  const last = steps.at(-1);
  const warn = (body: string) => ({ body, warning: true });
  const readings = steps.filter((item) => isInspectionReading(item.tool) && item.status === 'done');
  // 다른 검사의 완료 기록이나 모델 답변으로 이번 검사의 실행을 확인할 수 없다.
  const unchecked = new Map<string, string>();
  for (const { tool, status, result } of steps) {
    if (status !== 'done') continue;
    const id = result?.id;
    if (isInspectionStart(tool)) {
      if (!validId(id)) return warn(S.noReceipt);
      unchecked.set(id, tool === 'start_watch' ? S.watchUnchecked : S.batchUnchecked);
    } else if (validId(id) && (isInspectionReading(tool) || tool === 'delete_inspection'))
      unchecked.delete(id);
  }
  if (unchecked.size) {
    if (unchecked.size > 1 || readings.length) return warn(S.unchecked);
    return warn(unchecked.values().next().value ?? S.unchecked);
  }
  // 조회 뒤 확정·삭제 등 다른 작업을 마쳤다면, 이전 조회로 그 결과를 대신하지 않는다.
  if (!last || !isInspectionReading(last.tool) || last.status !== 'done') return null;
  for (const { result } of readings) {
    if (!result || result.readProblem) return warn(S.check);
    const { state, pending, second, progress, queue, inconsistent, empty, closed } =
      inspectionSnapshot(result);
    if (closed) continue;
    if (readings.length > 1) return warn(S.multiple);
    if (empty) return warn(S.checkInput);
    if (inconsistent || queue === null) return warn(S.checkCount);
    if (queue) {
      const stopped = state === 'aborted' || state === 'failed';
      return warn(S.filesAtCheck(S.files(queue, stopped), pending, stopped));
    }
    if (
      progress?.left &&
      (state === 'aborted' ||
        state === 'failed' ||
        state === 'completed' ||
        state === 'needs_review')
    )
      return warn(S.unprocessed(inspection.unprocessed(progress.left), pending));
    if (pending) return warn(S.pendingAtCheck(pending));
    if (second) return warn(S.secondAtCheck(second));
    return warn(S.check);
  }
  return { body: S.closedAtCheck, warning: false };
}
