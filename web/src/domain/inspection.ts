/**
 * 폴더 검사의 순수 계산. 서버 규칙(backend/api/v2/inspection.py)을 따른다:
 * - 처리하지 못한 사진은 합격이 아니라 재검(이유 code)으로 기록된다 (fail closed).
 * - 재검은 사람이 한 번 확정할 수 있다 (합격/불합격, 종류 분류에서는 모델 종류 하나).
 */
import { inputState, liveTitle } from '../messages.inputState';
import { formatShortId } from './format';
import { modelNumber } from './modelNames';
import { carryNotice, stoppedRun, watchHistory } from '../messages.inspect';
import { calibration } from '../messages.calibration';
import { evidence } from '../messages.evidence';
import { release } from '../messages.release';
import { watchPeriod } from '../messages.sfRun';
import type {
  CarriedDecision,
  InspectionBox,
  InspectionRow,
  InspectionRun,
  InspectionVerdict,
} from '../api/inspection';
import { isActiveRun, isOpenRun } from '../api/inspection';
import { inspection as M, verdictWord } from '../messages';
import { overview } from '../messages.operation';
import type { TaskKind, Verdict } from '../api/types';
import { reviewFloor } from './segmentation';
import { sameLabel } from './searchText';
import { exactThreshold, ruleLimit } from './thresholdText';

/** 저장 응답이 밀려도 다음 사진을 볼 수 있게 작은 사진만 더 준비합니다.
 * 크기를 모르는 사진과 큰 사진은 두 장, 그 뒤 네 장은 각각 1백만 화소,
 * 나머지 26장은 각각 65,536화소 이하로 제한합니다. */
export function reviewPrefetchCount(
  size?: { width: number; height: number } | null,
  decisions = Infinity,
) {
  if (!size || !(size.width > 0 && size.height > 0)) return 2;
  const pixels = size.width * size.height;
  // 첫 확정 직후 26장의 크기를 한꺼번에 요청하면 지금 보여 줄 사진이 뒤로 밀립니다.
  // 이미 준비하는 여섯 장에서 시작해 한 장을 넘길 때마다 한 장씩 더 준비합니다.
  return pixels <= 65_536 ? Math.min(32, 6 + decisions) : pixels <= 1_048_576 ? 6 : 2;
}

/**
 * 영역 판정의 순서는 서버 inspection_evidence.evidence와 같다. 앞선 배열이 비어 있어도
 * 다음 배열로 넘어가지 않는다. 한 곳이라도 위치가 비면 뒤의 번호를 당겨 쓰지 않는다.
 */
export function inspectionOutlines(row: InspectionRow) {
  const candidates = row.candidates?.map(({ x, y, width, height }) => ({
    x,
    y,
    w: width,
    h: height,
  }));
  const boxes = row.boxes ?? [];
  const regions = row.regions ?? [];
  const outlines: InspectionBox[] = [...boxes, ...regions, ...(candidates ?? [])];
  const targets = candidates ?? row.regions ?? boxes;
  const mapped =
    targets.length > 0 &&
    row.regionDecisions?.length === targets.length &&
    targets.every(({ x, y, w, h }) => [x, y, w, h].every(Number.isFinite) && w > 0 && h > 0);
  return { outlines, offset: mapped ? outlines.length - targets.length : null };
}

/**
 * 구간의 사진 범위. 사진 번호는 접수한 장수와 다를 수 있다: 서버를 복원하면 다음 사진의 번호가 크게 건너뛴다.
 * 그래서 마지막 구간에 사진이 없는지를 장수만으로 정하지 않고, 그 구간의 사진을 읽은 결과(`photos`)로 정한다.
 * 번호가 건너뛴 뒤의 구간은 번호 대신 시작 시각으로 말한다. 아직 확인하지 못했으면 아무 말도 하지 않는다.
 */
export function watchRange(
  run: Pick<InspectionRun, 'modelSwitches' | 'total'>,
  index: number,
  photos?: boolean,
): string | null {
  const last = run.modelSwitches?.[index]?.lastPhotoNumber;
  if (last == null) return null;
  const next = run.modelSwitches?.[index + 1];
  const jumped = last > run.total;
  if (next ? next.lastPhotoNumber === last : jumped ? photos === false : last === run.total)
    return watchHistory.empty;
  if (!jumped) return watchHistory.boundary(last);
  return next || photos ? watchPeriod.fromThisTime : null;
}

/** 마지막 구간에 사진이 있는지 장수로 알 수 없어 물어야 하면, 그 앞 구간의 마지막 사진 번호 */
export function uncertainPeriodStart(
  run: Pick<InspectionRun, 'modelSwitches' | 'total'>,
): number | null {
  const last = run.modelSwitches?.at(-1)?.lastPhotoNumber;
  return last != null && last > run.total ? last : null;
}

/** 변경은 다음 접수 묶음부터 적용된다. 지금 설정이 아니라 두 묶음의 기록을 비교한다. */
export function watchChange(
  entry: NonNullable<InspectionRun['modelSwitches']>[number],
  end?: number | null,
  range: string | null = entry.lastPhotoNumber == null
    ? null
    : end === entry.lastPhotoNumber
      ? watchHistory.empty
      : watchHistory.boundary(entry.lastPhotoNumber),
) {
  const parts: string[] = [];
  if (range) parts.push(range);
  const original = watchHistory.model(modelNumber(entry.previousModelId));
  if (entry.previousModelId !== entry.modelId) {
    parts.push(`${original} → ${watchHistory.model(modelNumber(entry.modelId))}`);
  } else {
    parts.push(original);
    if (!entry.normalChanged && !entry.regionChanged) parts.push(watchHistory.sameModel);
  }
  if (entry.normalChanged)
    parts.push(watchHistory.normal(entry.previousNormalLabel, entry.normalLabel));
  if (entry.regionChanged) parts.push(watchHistory.region);
  return parts.join(' · ');
}

/** 보고서와 같은 구간 번호다. 변경 직전의 마지막 사진까지는 이전 기준으로 처리했다.
 * 서버가 사진에 기록한 값을 우선하고, 이전 서버의 행만 변경 기록을 거슬러 복원한다. */
export function watchPeriods(
  run: Pick<InspectionRun, 'modelId' | 'modelSwitches'>,
  lastNormal: string | null,
) {
  const changes = run.modelSwitches ?? [];
  const normals = [lastNormal];
  const ends: number[] = [];
  const valid = changes.every((change, index) => {
    const end = change.lastPhotoNumber;
    if (
      end == null ||
      !Number.isSafeInteger(end) ||
      end < (ends[index - 1] ?? 0) ||
      change.modelId !== (changes[index + 1]?.previousModelId ?? run.modelId)
    )
      return false;
    ends.push(end);
    return true;
  });
  let normal = lastNormal;
  for (let i = changes.length - 1; i >= 0; i--) {
    const change = changes[i]!;
    if (change.normalChanged) normal = change.previousNormalLabel ?? null;
    normals[i] = normal;
  }
  normals[changes.length] = lastNormal;
  const roleChanged = changes.some((change) => change.normalChanged);
  return (row: Pick<InspectionRow, 'id' | 'modelId' | 'appliedNormalLabel'>) => {
    let lo = 0;
    let hi = ends.length;
    while (lo < hi) {
      const mid = Math.floor((lo + hi) / 2);
      if (ends[mid]! < row.id) lo = mid + 1;
      else hi = mid;
    }
    const expected = changes[lo]?.previousModelId ?? run.modelId;
    const known = valid && (!row.modelId || row.modelId === expected);
    const number = known ? lo + 1 : null;
    const modelId = row.modelId || (known ? expected : null);
    const applied =
      row.appliedNormalLabel !== undefined ? row.appliedNormalLabel : known ? normals[lo]! : null;
    const label =
      changes.length || !known
        ? [
            number === null ? watchHistory.unknown : watchHistory.period(number),
            modelId && watchHistory.model(modelNumber(modelId)),
          ]
            .filter(Boolean)
            .join(' · ')
        : null;
    return {
      number,
      modelId,
      label,
      normal: applied,
      differentNormal: applied !== lastNormal || (!applied && (roleChanged || !known)),
    };
  };
}

/**
 * 첫 판정이 필요한 재검 수. 두 번째 사람의 확인만 남은 합격은 재검으로 세지만 여기서 다시 판정하지 않는다.
 * 다른 사람의 불합격으로 보류한 합격도 같다: 그 사람만 끝낼 수 있다.
 * 한 사람이 할 일의 길이일 뿐 '재검' 건수가 아니다. 화면의 재검 건수는 언제나 reviewCount다. 사진을 판정하는
 * 검사자에게는 서버가 나눈 수를 보내지 않으므로 둘이 같다.
 */
export const openReviewCount = (
  run: Pick<InspectionRun, 'reviewCount' | 'unconfirmedPassCount' | 'othersRejectCount'>,
): number => run.reviewCount - (run.unconfirmedPassCount ?? 0) - (run.othersRejectCount ?? 0);

/** 결과를 지금 저장할 수 없어 기다리는 검사인가. 일시 정지·중지하는 중이면 그 상태를 말한다. */
export const waitsToStore = (run: Pick<InspectionRun, 'state' | 'waitsForFile'>): boolean =>
  run.state === 'running' && Boolean(run.waitsForFile);

/** 실시간 검사에 새 사진이 오는가 (서버의 판단). 답을 받지 못했으면 받는 중이라고 하지 않는다. */
export type Reception = 'receiving' | 'silent' | 'checking' | 'unknown';

/** 검사의 상태를 한 마디로 (오늘, 검사 목록, 운영 현황) */
export const runStateText = (
  run: Pick<InspectionRun, 'state' | 'waitsForFile' | 'watch'>,
  reception: Reception = 'unknown',
): string => {
  if (waitsToStore(run)) return M.waitingState;
  if (run.watch && run.state === 'running') return inputState[reception];
  return M.state[run.state];
};

/** 열려 있는 재검 중 현장 검사가 먼저다. 같은 용도 안에서는 최근 접수한 검사부터 연다. */
export function reviewQueue(runs: readonly InspectionRun[]) {
  const open = runs.filter(
    (r) => !r.deletedAt && (!r.archivedAt || r.pendingFieldReview) && r.reviewCount > 0,
  );
  const first = open.sort(
    (a, b) =>
      // 첫 판정이 남은 검사를 두 번째 확인만 남은 검사보다 먼저 연다.
      Number(!openReviewCount(a)) - Number(!openReviewCount(b)) ||
      Number(!!a.trial) - Number(!!b.trial) ||
      (b.createdAt ?? '').localeCompare(a.createdAt ?? '') ||
      b.id.localeCompare(a.id),
  )[0];
  return {
    first,
    runs: open.length,
    total: open.reduce((n, r) => n + r.reviewCount, 0),
    /** total 가운데 다른 사람만 끝낼 수 있는 합격: 두 번째 사람의 확인(판정하는 검사자에게는 알리지 않는다)이나 불합격을 판정한 사람의 판정이 남았다 */
    waiting: open.reduce((n, r) => n + r.reviewCount - openReviewCount(r), 0),
    /** waiting 가운데 같은 사진을 불합격으로 판정한 사람의 판정을 기다리는 합격 */
    others: open.reduce((n, r) => n + (r.othersRejectCount ?? 0), 0) || undefined,
    trialCount: open.reduce((n, r) => n + (r.trial ? r.reviewCount : 0), 0),
  };
}

export function secondCheckAttention(run: InspectionRun) {
  const checks = run.secondChecks;
  return Boolean(checks && (checks.pending || checks.disagreed || checks.unmatched));
}

/**
 * 합격으로 판정했지만 남아 있는 다른 의견이나 확인할 수 없는 판정 기록 때문에 재검인 사진. 두 사람 확인을 쓰면 같은
 * 사진을 그 확인의 대기·다른 의견·대조 불가로 알리므로 여기서 다시 세지 않는다.
 */
export const heldPassCount = (run: InspectionRun): number =>
  secondCheckAttention(run) ? 0 : (run.unconfirmedPassCount ?? 0);

export type RunHeadline =
  | 'accepted'
  | 'running'
  | 'stopping'
  | 'done'
  | 'secondCheck'
  | 'heldReject'
  | 'heldPass'
  | 'attention'
  | 'aborted'
  | 'abortedAttention'
  | 'failed'
  | 'watching'
  | 'paused'
  | 'needsReview';

/**
 * 서버가 모든 사진을 처리하고 사람이 확정한 뒤 두 사람 확인의 대기·다른 의견·대조 불가도 없어야 done.
 * 재검이 한 장이라도 남았거나 처리하지 못한 사진이 있으면 누구의 일이든 끝났다고 말하지 않는다.
 */
export function runHeadline(run: InspectionRun): RunHeadline {
  switch (run.state) {
    case 'accepted':
      return 'accepted';
    case 'running':
      return run.watch ? 'watching' : 'running';
    case 'paused':
      return 'paused';
    case 'needs_review':
      return 'needsReview';
    case 'stopping':
      return 'stopping';
    case 'failed':
      return 'failed';
    case 'aborted':
      return openReviewCount(run) > 0 ? 'abortedAttention' : 'aborted';
    default:
      if (openReviewCount(run) > 0 || run.processed < run.total) return 'attention';
      if (secondCheckAttention(run)) return 'secondCheck';
      if (run.othersRejectCount) return 'heldReject';
      return run.reviewCount > 0 ? 'heldPass' : 'done';
  }
}

/** 한 검사의 화면 제목. 실시간 검사는 새 사진이 들어온다고 서버가 답한 때에만 검사하는 중이라고 한다. */
export function runTitle(run: InspectionRun, reception: Reception = 'unknown'): string {
  if (isOpenRun(run) && waitsToStore(run)) return M.runTitle.waiting;
  const headline = runHeadline(run);
  return headline === 'watching' && reception !== 'receiving'
    ? liveTitle(reception)
    : M.runTitle[headline];
}

/** 처리하지 못한(판정되지 않은) 사진 수. 진행 중에는 아직 처리 전이므로 0으로 센다. */
export const unprocessedCount = (run: InspectionRun): number =>
  isActiveRun(run.state) ? 0 : Math.max(0, run.total - run.processed);

/** 완료 표시 방식에서 아직 확인하지 못한 수(null)와 다른 방식(undefined)을 구분한다. */
export const markerWait = (run: InspectionRun) =>
  run.watch?.publication === 'marker' ? (run.waitingForMarker ?? null) : undefined;

/** 대기 수에는 이미 접수돼 추론을 기다리는 사진도 들어 있다. 접수 전 파일과 중복해 세지 않는다. */
export const unadmittedCount = (run: InspectionRun) =>
  run.watch && !isActiveRun(run.state)
    ? Math.max(0, (run.queueLength ?? 0) - unprocessedCount(run))
    : 0;

/** 처리 중·중단·중지 여부와 재검 대기 수에 포함되지 않는 사진을 한 장씩 확인 중에도 알린다. */
export function reviewRunStatus(run: InspectionRun, reception: Reception = 'unknown') {
  if (isActiveRun(run.state)) {
    const status = waitsToStore(run)
      ? M.waitingState
      : run.watch && run.state === 'running'
        ? runTitle(run, reception)
        : M.state[run.state];
    return {
      warning: false,
      // 진행 수와 재검 목록은 받는 시점이 다르다. 접수 장수만 함께 표시한다.
      text:
        !run.watch && run.state === 'running' && run.total > 0 && !waitsToStore(run)
          ? stoppedRun.running(run.total)
          : status,
    };
  }
  const unprocessed = unprocessedCount(run);
  const queued = unadmittedCount(run);
  const markers = markerWait(run);
  const text = [
    run.state === 'failed' && stoppedRun.interrupted,
    run.state === 'aborted' && stoppedRun.stopped,
    unprocessed > 0 && M.unprocessed(unprocessed),
    queued > 0 && stoppedRun.queuedFiles(queued),
    markers !== undefined && markers !== 0 && stoppedRun.markers(markers),
  ]
    .filter(Boolean)
    .join(' · ');
  return text ? { warning: true, text } : null;
}

/** 마친 검사의 사진이 모두 같은 판정이다 (재검도 처리하지 못한 사진도 없다). 종류 분류에는 쓰지 않는다. */
export function sameVerdict(run: InspectionRun): 'OK' | 'NG' | null {
  if (run.mode !== 'inspection' || run.watch || !run.total || run.reviewCount) return null;
  const headline = runHeadline(run);
  if (headline !== 'done' && headline !== 'secondCheck') return null;
  return (['OK', 'NG'] as const).find((v) => run.counts[v] === run.total) ?? null;
}

/** 사람이 봐야 하는 사진 수: 확정하지 않은 재검과 처리하지 못한 사진 */
export const attentionCount = (run: InspectionRun): number =>
  run.reviewCount + unprocessedCount(run);

/** 검사 당시의 재검 사유를 설명한다. 확정·재검토 등 이후 상태를 처음 이유로 쓰지 않는다. */
export function reviewReason({
  reason,
  reasonCode,
  reasonMessage,
  fieldAssignment,
  rejectSample,
  decision,
  needsReview,
  passHoldReason,
}: InspectionRow) {
  if ((fieldAssignment ?? rejectSample)?.percent === 100) {
    if (reason === 'reject_sample') return evidence.audit.rejectAll;
    if (reason === 'audit_sample') return evidence.audit.all;
  }
  if (reason === 'legacy_model_inputs' && decision && !needsReview) return M.withdrawnReviewed;
  // 합격 기준을 정하지 못하는 모델이 양품으로 본 사진: 근거나 확신도가 모자란다고 말하지 않는다 (S478).
  if (passHoldReason) return M.reasons[passHoldReason];
  if (reason && Object.hasOwn(M.reasons, reason)) return M.reasons[reason];
  if (reason && reasonCode === reason && reasonMessage?.trim()) return reasonMessage;
  return M.reasonUnknown;
}

/** 자동 합격을 열지 않는 버전의 문장이 든 사유인가 */
export const saysHold = (reason: string | null | undefined): boolean =>
  !!reason?.includes(release.automaticPass);

/**
 * 그 문장은 한 화면에 한 번만 온전히 쓴다. 표의 행과 이미 말한 화면에서는 짧은 표시로 바꾼다.
 * 남는 사유가 자동 합격을 보류한다고 이미 말하면 짧은 표시도 덧붙이지 않는다.
 */
export function shortHold(reason: string): string {
  if (!saysHold(reason)) return reason;
  const rest = reason.replaceAll(release.automaticPass, '').trim();
  return /자동 합격을 보류/.test(rest) ? rest : `${rest} ${evidence.flag.held}.`.trim();
}

/**
 * 확인 대기 사진에 가장 많은 사유. 두 장 이상 같을 때만 표 위에 한 번 쓰고 행에서는 뺀다.
 * 표본 확인 사진은 사유를 보이지 않으므로 세지 않는다. 장수는 말하지 않는다 (읽은 행만 안다).
 */
export function commonReason(rows: readonly InspectionRow[]): string | null {
  const seen = new Map<string, number>();
  for (const row of rows) {
    if (!isPending(row) || row.needsReview || isAuditSample(row) || !row.reason) continue;
    const text = reviewReason(row);
    if (text) seen.set(text, (seen.get(text) ?? 0) + 1);
  }
  const [top] = [...seen].sort((a, b) => b[1] - a[1]);
  return top && top[1] > 1 ? top[0] : null;
}

/** 행이 이 사람의 재검 대기인가: 사람이 아직 확정하지 않았거나, 이 사람의 불합격이 다른 사람의 합격을 보류하고 있다. */
export const isPending = (row: InspectionRow): boolean =>
  !row.handled &&
  (row.needsReview === true ||
    row.rejectIsOwn === true ||
    (row.verdict === 'REVIEW' && row.decision === null));

/**
 * 목록이 재검으로 보이고 사람의 판정을 기다리는 사진인가. 확정하지 않은 재검과, 사람이 합격으로 확정했지만 다시 판정해야
 * 끝나는 사진(기록을 대조할 수 없는 합격, 불합격만 받는 사진)이다. 두 번째 사람의 확인만 남은 합격은 들지 않는다.
 */
export const asksDecision = (row: InspectionRow): boolean =>
  isPending(row) ||
  row.settledPassAsks === true ||
  (row.rejectOnly === true && row.decision !== 'NG');

/**
 * 지금 판정이 재검인가. 두 번째 확인을 기다리는 합격처럼 이미 사람이 판정한 재검도 포함한다. 사진 없이 남아
 * 처리 완료로 닫은 기록은 판정이 재검이어도 기다리는 것이 없으므로 뺀다.
 */
export const isRecheck = (row: InspectionRow, sorting: boolean): boolean =>
  !row.handled && rowVerdict(row, sorting).tone === 'recheck';

/** 확인 순서는 유지하되 다른 사람이 이미 맡은 사진은 직접 열 때만 보여 준다. */
export const availableReview = (
  rows: readonly InspectionRow[],
  claims: InspectionRun['reviewClaims'],
) => rows.find((row) => isPending(row) && claims?.[row.id] !== 'other');

/** 검사 결과와 결정 기록에서 현재 판정에 대한 확인을 같은 말로 표시한다. */
export function secondCheckText(
  check: NonNullable<InspectionRow['secondCheck']>,
  basis?: InspectionRow['secondOpinionBasis'],
  /** 동의한 사람 (담당자와 관리자에게만 온다) */
  who?: string | null,
) {
  const text = {
    pending: M.secondCheckPending,
    agreed: M.secondCheckAgreed,
    disagreed: M.secondCheckDifference,
    unmatched: M.secondCheckUnmatched,
  }[check];
  return [text, check === 'agreed' && who, basis && M.secondOpinionBasis[basis]]
    .filter(Boolean)
    .join(' · ');
}

/**
 * 역할에 따라 목록 화면은 다르지만 재검토 안내는 같다.
 * 이전 확정과 근거 변경이 모두 확인된 사진만 세고, 일부만 읽었으면 사유를 단정하지 않는다.
 */
export function runReviewLead(run: InspectionRun, rows: readonly InspectionRow[]): string {
  const changed = rows.filter(
    (row) =>
      row.needsReview &&
      row.reasonCode === 'changed_evidence' &&
      !row.returnedForDisagreement &&
      !row.returnedFor &&
      row.previousDecision?.decision != null,
  ).length;
  return carryNotice.runLead(
    run.needsReviewCount ?? 0,
    run.invalidatedReviewCount,
    run.modelInputReviewCount,
    changed,
    run.reviewCount,
  );
}

/**
 * 모델이 재검으로 보낸 사진에서 사람의 확정을 되돌렸다. 이유 코드(decision_undone)는 없고 서버가 이 표시로만 알린다.
 * 첫 판정을 가린 응답은 이 표시 없이 평소의 재검으로 온다. 화면은 판정 기록의 수로 추정하지 않는다.
 */
export const undoneToRecheck = (row: InspectionRow): boolean =>
  row.undoneToRecheck === true && !row.needsReview && row.decision === null && !row.handled;

/** 한 사람의 합격이 두 번째 사람을 기다린다. 아직 그 사진을 확인할 수 있는 사람에게는 서버가 이 표시를 주지 않는다. */
export const isWaitingPass = (row: InspectionRow): boolean =>
  row.decision === 'REVIEW' && row.recordedVerdict === 'OK' && row.secondCheck === 'pending';

/**
 * 사람들의 의견이 갈려 재검인 사진. 누가 어디에서 다른 의견을 기록했는지, 두 사람 확인을 켰는지와 관계없다.
 * 서버는 모든 사람에게 returnedFor로 알리고, 목록의 이전 표시(returnedForDisagreement)는 판정하는 사람에게만 준다.
 */
export const opinionsDiffer = (row: InspectionRow): boolean =>
  row.returnedForDisagreement === true || row.returnedFor === 'opinions_differ';

/** 지금 재검토를 요청한 이유만 사용한다. 처음 재검 사유나 이전 판정의 유무로 추정하지 않는다. */
export function recheckReason(row: InspectionRow): string | null {
  const reasons = carryNotice.recheckReason;
  if (opinionsDiffer(row)) return reasons.opinions_differ;
  // 합격이 지금 재검인 이유는 당시 판정 옆에(RecordedVerdict), 두 사람 확인 대기는 판정 상태에 적는다.
  if (row.handoutStop || row.reasonCode === 'second_check_pending') return null;
  if (
    row.returnedFor === 'source_decision_changed' ||
    row.returnedFor === 'conflicting_decisions' ||
    row.returnedFor === 'source_decision_waiting' ||
    row.returnedFor === 'settlement_open' ||
    row.returnedFor === 'record_behind' ||
    row.returnedFor === 'region_defect' ||
    row.returnedFor === 'deleted_inspection_reject' ||
    row.returnedFor === 'record_unmatched' ||
    row.returnedFor === 'carried_pass_ended'
  )
    return reasons[row.returnedFor];
  if (row.reasonCode === 'legacy_model_inputs' || row.reason === 'legacy_model_inputs')
    return reasons.legacy_model_inputs;
  if (row.reasonCode === 'changed_evidence') {
    // 재확정까지 되돌린 첫 검사에도 같은 코드가 온다. 직전 확정의 취소만 알 수 있다.
    if (!row.previousDecision && row.decision === null && row.decisionRevision >= 2)
      return reasons.undone;
    return reasons.changed_evidence;
  }
  return row.reasonCode && row.reasonCode !== row.reason ? row.reasonMessage?.trim() || null : null;
}

/**
 * 재검토가 필요한 사진의 이전 판정 문장 (목록 한 줄, 설명 본문). 이전 판정과 사유를 모르는 이전 서버는 null.
 * 서버가 이유를 따로 준 사진은 근거가 달라진 것이 아니라 사람의 판정이 바뀌었거나 서로 다른 것이다.
 */
export function previousDecisionLine(
  row: InspectionRow,
  kind: 'row' | 'body',
  sorting: boolean,
): string | null {
  // 처음 검사한 사진도 의견이 갈리면 재검으로 돌아온다.
  if (opinionsDiffer(row))
    return kind === 'row' ? M.decisionReturned : carryNotice.bodyDisagreement;
  const N = carryNotice;
  if (undoneToRecheck(row)) return N.rowUndoneRecheck;
  if (row.returnedFor === 'decision_undone') return kind === 'row' ? N.rowUndone : N.bodyUndone;
  if (row.returnedFor === 'legacy_history') return kind === 'row' ? N.rowLegacy : N.bodyLegacy;
  if (row.returnedFor === 'settlement_open')
    return kind === 'row' ? N.rowSettlementOpen : N.recheckBody(N.recheckReason.settlement_open);
  if (row.returnedFor === 'region_defect')
    return kind === 'row' ? N.rowRegionDefect : N.recheckBody(N.recheckReason.region_defect);
  if (row.returnedFor === 'record_behind')
    return kind === 'row' ? N.rowRecordBehind : N.recheckBody(N.recheckReason.record_behind);
  const p = row.previousDecision;
  // 근거가 달라졌다는 말은 서버가 다른 이유를 주지 않은 사진에만 한다.
  const knowsSource =
    row.returnedFor === 'source_decision_changed' || row.returnedFor === 'conflicting_decisions';
  if (
    !p ||
    (row.returnedFor && (p.decision === null || !knowsSource)) ||
    (!row.returnedFor && row.reasonCode !== 'changed_evidence')
  ) {
    const reason = recheckReason(row);
    return reason && kind === 'body' ? N.recheckBody(reason) : reason;
  }
  const run = formatShortId(p.sourceRun);
  if (p.decision === null) return kind === 'row' ? N.rowRegion(run) : N.bodyRegion(run);
  const word = (p.sourceSorting ?? sorting) ? M.sortedKind(p.decision) : decisionWord(p.decision);
  if (row.returnedFor === 'source_decision_changed')
    return kind === 'row' ? N.rowSourceChanged(word, run) : N.bodySourceChanged(word, run);
  if (row.returnedFor === 'conflicting_decisions')
    return kind === 'row' ? N.rowConflict(word, run) : N.bodyConflict(word, run);
  return kind === 'row' ? N.rowDecision(word, run) : N.bodyDecision(word, run);
}

/** 사람이 확정한 판정과 기계가 처리한 판정을 구분한다. 재검토가 필요하면 이전 확정을 내세우지 않는다. */
export function decisionStatus(
  row: InspectionRow,
  by: string | null,
  sorting = false,
  second: string | null = null,
): string {
  if (row.handled) return M.handledStatus;
  const who = by && row.viaAssistant ? M.viaAssistant(by) : by;
  if (row.needsReview) return M.decisionRecheck;
  if (row.decision === 'NG' && row.closureReason) return M.decisionClosed(who);
  const said = saidDecision(row);
  if (said !== null) {
    // 두 번째 사람을 기다리는 합격은 아직 확정이 아니다. 첫 사람의 말과 지금 상태를 나누어 적는다 (S6).
    if (row.decision === 'REVIEW' && row.secondCheck && row.secondCheck !== 'agreed') {
      const waits =
        row.secondCheck === 'pending' ? M.secondCheckWaits : secondCheckText(row.secondCheck);
      const firstWord = M.firstSaid(decisionWord(said), who);
      return row.partCheck
        ? `${firstWord} · ${M.decisionPart} · ${waits}`
        : `${firstWord} · ${waits}`;
    }
    const first =
      sorting && !row.closureReason ? M.sorted(said, who) : M.decisionDone(decisionWord(said), who);
    // 화면에서 사진을 보고 확정한 판정과 구분한다.
    const basis = row.partCheck ? `${first} · ${M.decisionPart}` : first;
    if (!row.secondCheck) return basis;
    const opinion = secondCheckText(row.secondCheck, row.secondOpinionBasis, second);
    return opinion ? `${basis} · ${opinion}` : basis;
  }
  if (row.verdict === 'REVIEW') return opinionsDiffer(row) ? M.decisionReturned : M.decisionPending;
  if (row.verdict) return M.decisionAutomatic[row.verdict];
  return row.prediction ? M.decisionSorted : M.decisionWaiting;
}

/** 사람이 내린 판정. 지금은 재검인 합격이면 decision은 REVIEW이고 사람이 한 말은 recordedVerdict에 있다. */
export const saidDecision = (row: InspectionRow): string | null =>
  row.decision === 'REVIEW' ? (row.recordedVerdict ?? row.decision) : row.decision;

const decisionTone = { OK: 'ok', NG: 'bad', REVIEW: 'recheck' } as const;

/**
 * 종류는 판정처럼 보이는 이름이어도 판정 기호나 색을 붙이지 않는다. 처리 실패 마감은 실제 불합격이다.
 * 지금 합격이 아닌 합격(두 사람 확인 대기, 답한 뒤의 변경)은 서버가 REVIEW로 준다 (waiting). 당시의 말은
 * recordedVerdict에만 있다.
 */
export function rowVerdict(
  row: InspectionRow,
  sorting: boolean,
): {
  tone: Verdict;
  text: string;
  machineWord: string;
  waiting?: true;
} {
  const verdict = row.needsReview ? 'REVIEW' : row.verdict;
  const machineWord = verdict
    ? M.verdict[verdict]
    : row.prediction && sorting
      ? M.sortedKind(row.prediction)
      : (row.prediction ?? M.decisionWaiting);
  if (row.decision !== null && !row.needsReview) {
    if (sorting && !row.closureReason)
      return { tone: 'kind', text: M.sortedKind(row.decision), machineWord };
    if (row.decision === 'REVIEW')
      return { tone: 'recheck', text: M.verdict.REVIEW, machineWord, waiting: true };
    if (row.decision === 'OK' || row.decision === 'NG')
      return { tone: decisionTone[row.decision], text: M.verdict[row.decision], machineWord };
  }
  return { tone: verdict ? decisionTone[verdict] : 'kind', text: machineWord, machineWord };
}

/** 화면 낭독기에 읽어 주는 판정. 지금은 재검인 합격은 그 이유까지 말한다. */
export function rowVerdictSpoken(row: InspectionRow, sorting: boolean): string {
  const { text, waiting } = rowVerdict(row, sorting);
  if (row.handoutStop) return `${text} · ${row.handoutStop.message}`;
  return waiting && row.secondCheck ? `${text} · ${secondCheckText(row.secondCheck)}` : text;
}

/** 이전 검사의 판정을 근거가 같아 이어받은 행 (재검토가 필요하면 이어받지 않은 것으로 본다) */
export const isCarried = (row: InspectionRow): boolean =>
  Boolean(row.decisionSourceRun) && row.needsReview !== true;

/**
 * 이어받은 판정 (서버 carriedDecision). 계약 값이 행에 있으면 그대로, 없으면 이어받은 행의
 * decisionSourceRun·decision·reviewer·reviewedAt으로 만든다 (서버가 같은 값으로 결정 원장에 남긴다).
 */
export function carriedDecisionOf(row: InspectionRow): CarriedDecision | null {
  if (row.needsReview === true) return null;
  if (row.carriedDecision !== undefined) return row.carriedDecision;
  if (!row.decisionSourceRun || row.decision === null) return null;
  return {
    sourceRun: row.decisionSourceRun,
    decision: saidDecision(row) ?? row.decision,
    reviewer: row.reviewer,
    reviewedAt: row.reviewedAt,
  };
}

/** 목록에서 이어받은 판정을 어떻게 볼지: 함께, 빼고, 그것만 */
export type CarriedView = 'with' | 'without' | 'only';

export function filterCarried<T extends InspectionRow>(rows: T[], view: CarriedView): T[] {
  if (view === 'with') return rows;
  return rows.filter((r) => (carriedDecisionOf(r) !== null) === (view === 'only'));
}

const UNJUDGED = new Set([
  'processing_failed',
  'unreadable',
  'unsupported_depth',
  'multiple_frames',
  'engine_error',
  'too_large',
  'replaced_before_inspection',
  'removed_before_inspection',
  'stopped_without_copy',
  'kept_photo_unused',
  'secured_copy_changed',
  'model_evidence_unavailable',
  'model_not_ready',
]);

const WITHOUT_PHOTO = new Set([
  'replaced_before_inspection',
  'removed_before_inspection',
  'stopped_without_copy',
  'kept_photo_unused',
  'secured_copy_changed',
]);

/** 사진 없이 남은 기록. 판정할 수 없어 사람은 부품을 어떻게 처리했는지 적고 닫기만 한다 (판정이 아니다). */
export const isWithoutPhoto = (row: InspectionRow): boolean =>
  Boolean(row.reason && WITHOUT_PHOTO.has(row.reason));

export const isProcessingFailed = (row: InspectionRow): boolean =>
  Boolean(row.processingError || (row.reason && UNJUDGED.has(row.reason)));

/** 사진을 다시 받아도 이 브라우저에서 정확히 보여 줄 수 없는 경우. */
export function unsupportedPhoto(row: InspectionRow) {
  const code = row.processingError || row.reason;
  return code === 'unsupported_depth' || code === 'multiple_frames' ? code : null;
}

/** 자동 판정을 확인하거나 바꿀 때 서버에 현재 행 번호와 함께 명시적으로 보낸다. */
export const canOverride = (row: InspectionRow): boolean =>
  row.decision === null &&
  !isProcessingFailed(row) &&
  (row.verdict === 'OK' || row.verdict === 'NG' || (row.verdict === null && !!row.prediction));

/** 모델이 불합격으로 판정했고 아직 사람이 확정하지 않은 사진 */
export const isUnconfirmedReject = (row: InspectionRow): boolean =>
  row.verdict === 'NG' && !row.handled && !asksDecision(row) && canOverride(row);

export const canDecide = (row: InspectionRow): boolean =>
  asksDecision(row) || isCarried(row) || canOverride(row);

/** 목록의 단추가 ‘확인’인가: 사람의 판정이나 두 번째 확인이 남은 사진이다. 나머지는 열어 보는 것뿐이므로 ‘보기’다. */
export const asksReview = (row: InspectionRow): boolean =>
  asksDecision(row) || (!row.handled && row.secondCheck === 'pending');

/** 되돌리기를 서버가 받는가. 이전 서버는 알려 주지 않으므로 받는 것으로 둔다. */
export const canUndo = (row: InspectionRow): boolean =>
  !row.handled && row.decision !== null && row.undoRecords !== null;

/** 확정한 판정을 화면 용어로 (OK/NG는 합격/불합격, 종류 분류의 종류 이름은 그대로) */
export function decisionWord(decision: string, kind = false): string {
  if (kind) return decision;
  return decision === 'OK' || decision === 'NG' || decision === 'REVIEW'
    ? verdictWord[decision]
    : decision;
}

/** 사람이 확정한 판정이 있으면 그것이 최종이다. 종류 분류에서 판정이 없으면 예측한 종류가 곧 답이다. */
export function finalOf(row: InspectionRow): string | null {
  return row.decision ?? row.verdict ?? row.prediction ?? null;
}

/** 검토 순서: 확정하지 않은 재검 → 불합격 → 확정한 재검 → 나머지. 같은 묶음 안은 번호 순이다. */
export function reviewRank(row: InspectionRow): number {
  if (isPending(row)) return 0;
  if (row.verdict === 'NG') return 1;
  if (row.verdict === 'REVIEW') return 2;
  return 3;
}

/**
 * 불량 가능성 (0~1, 클수록 의심). 서버의 확인 목록 순위(defectScore)와 같은 정의다:
 * 이상 영역은 이상 점수, 양품/불량 분류는 양품으로 예측했으면 1 − 확신도, 불량으로 예측했으면 확신도.
 * 계산할 수 없으면(종류 분류·처리 실패·검출 등) null.
 */
export function suspicion(
  row: InspectionRow,
  task: TaskKind,
  normalLabel: string | null,
): number | null {
  if (isAuditSample(row) || row.reason === 'legacy_model_inputs') return null;
  // 서버가 매긴 값이 있으면 그것을 쓴다. null은 점수가 없어 사람이 꼭 봐야 하는 사진이라 맨 앞이다.
  // 점수를 정의하지 않는 작업(검출·분할 등)의 null은 순위가 아니므로 쓰지 않는다.
  if ((task === 'anomaly' || task === 'goodbad') && row.defectScore !== undefined)
    return row.defectScore === null ? Number.POSITIVE_INFINITY : row.defectScore;
  if (task === 'anomaly')
    return typeof row.score === 'number' && Number.isFinite(row.score) ? row.score : null;
  if (task === 'goodbad' && normalLabel && row.prediction && typeof row.confidence === 'number')
    return sameLabel(row.prediction, normalLabel) ? 1 - row.confidence : row.confidence;
  return null;
}

/** 불량 가능성 점수(0~1)를 세 단계 낱말로. 숫자는 title에 둔다. */
export function suspicionLevel(score: number | null): 'must' | 'high' | 'mid' | 'low' | null {
  if (score === Number.POSITIVE_INFINITY) return 'must';
  if (score === null || !Number.isFinite(score)) return null;
  return score >= 0.5 ? 'high' : score >= 0.2 ? 'mid' : 'low';
}

/**
 * 검토 순서: 묶음(재검 대기 → 불합격 → 확정한 재검 → 나머지) 안에서 불량 가능성이 높은 사진부터,
 * 같거나 계산할 수 없으면 번호 순. rank를 주지 않으면 번호 순이다.
 */
export function sortForReview(
  rows: readonly InspectionRow[],
  rank?: (row: InspectionRow) => number | null,
): InspectionRow[] {
  // 무작위 표본과 판정이 철회된 사진은 점수 없는 사진과 함께 번호 순으로 먼저 보여 준다. 순서도 모델 판단의 단서다.
  const key = (r: InspectionRow) =>
    rank && (isAuditSample(r) || r.reason === 'legacy_model_inputs')
      ? Number.POSITIVE_INFINITY
      : ((rank ? rank(r) : null) ?? Number.NEGATIVE_INFINITY);
  return [...rows].sort((a, b) => reviewRank(a) - reviewRank(b) || key(b) - key(a) || a.id - b.id);
}

/** 이 목록이 불량 가능성 순서로 놓였는가 (재검 대기 사진 중 하나라도 순위를 계산할 수 있다) */
export function rankedForReview(
  rows: readonly InspectionRow[],
  rank: (row: InspectionRow) => number | null,
): boolean {
  return rows.some((r) => isPending(r) && rank(r) !== null);
}

/** 서로 다른 쿼리에서 받은 행을 번호로 합친다 (같은 번호는 뒤의 것으로 덮는다). */
export function mergeRows(...lists: readonly (readonly InspectionRow[])[]): InspectionRow[] {
  const byId = new Map<number, InspectionRow>();
  for (const list of lists) for (const r of list) byId.set(r.id, r);
  return [...byId.values()];
}

/** 종류 이름과 같은 칸에 담긴 처리 불가 마감과 사진 없는 처리 완료는 따로 센다. */
export function sortingCounts(run: InspectionRun): [string, number][] {
  return Object.entries(run.counts)
    .map(([name, amount]): [string, number] => [
      name,
      amount -
        (name === 'NG'
          ? (run.closedFailureCount ?? 0)
          : name === 'REVIEW'
            ? (run.handledCount ?? 0)
            : 0),
    ])
    .filter(([, amount]) => amount > 0);
}

export type RowFilter = 'attention' | 'all' | InspectionVerdict;

/** 명시적으로 고른 조건은 유지한다. 처음 열거나 재검을 모두 마치면 빈 기본 목록 대신 결과를 보여 준다. */
export function defaultRowFilter(run: InspectionRun): RowFilter {
  const sorting = run.mode === 'sorting';
  // 실시간 검사는 처리할 파일이 없어도 계속 실행 중이다.
  const finishedBatch =
    !isActiveRun(run.state) || (run.watch && run.processed > 0 && run.queueLength === 0);
  if (finishedBatch && run.reviewCount === 0 && (sorting || !run.counts.NG)) return 'all';
  return sorting ? 'REVIEW' : 'attention';
}

/** 시작할 때 선택한 목록이다. 확정이 끝난 사진도 이 창을 닫기 전에는 넘겨 볼 수 있다. */
export function reviewListLabel(filter: RowFilter, machine: boolean, carried: CarriedView) {
  const name =
    filter === 'all' ? M.filterAll : filter === 'attention' ? M.filterAttention : M.verdict[filter];
  const label = machine && filter !== 'all' ? M.reviewListMachine(name) : name;
  return carried === 'with' ? label : `${label} · ${M.reviewListCarried[carried]}`;
}

/** 필터가 서버에 묻는 판정들 (불합격·재검을 먼저) */
export function filterVerdicts(filter: RowFilter): InspectionVerdict[] {
  switch (filter) {
    case 'attention':
      return ['REVIEW', 'NG'];
    case 'all':
      return ['REVIEW', 'NG', 'OK'];
    default:
      return [filter];
  }
}

/** 판정에 쓴 기준을 행에서 읽는다. 서버가 행에 기준을 주지 않으면(분류) null. */
export function policyThreshold(rows: readonly InspectionRow[], task: TaskKind): number | null {
  if (task === 'goodbad' || task === 'kinds') return null;
  for (const r of rows) if (typeof r.threshold === 'number') return r.threshold;
  return null;
}

/** 재검 이유 code → 문장 (모르는 code는 null) */
export const reasonCode = (row: InspectionRow): string | null => row.reason ?? null;

/** 방향키로 이동할 다음 번호 (범위를 벗어나면 그대로) */
export const step = (index: number, delta: number, length: number): number =>
  Math.max(0, Math.min(length - 1, index + delta));

/**
 * 다음 재검 대기 행의 위치 (현재 다음부터, 없으면 처음부터). 없으면 -1.
 * claimed: 이 화면에서 이미 확정을 눌러 서버에 기록하는 중인 번호 (목록이 다시 읽히기 전에도 건너뛴다).
 * rejects: 불합격 사진을 확인하는 중이면 확정하지 않은 불합격 사진도 연다. 합격으로 처리한 사진은 열지 않는다.
 */
export function nextPending(
  rows: readonly InspectionRow[],
  from: number,
  claimed: ReadonlySet<number> = new Set(),
  rejects = false,
): number {
  for (let i = 1; i <= rows.length; i++) {
    const j = (from + i) % rows.length;
    const r = rows[j];
    if (!r || j === from || claimed.has(r.id)) continue;
    if (asksDecision(r) || (rejects && isUnconfirmedReject(r))) return j;
  }
  return -1;
}

/** 검사한 사진의 출처: 등록 폴더 이름이나 올린 장수. 이전 검사는 기록이 없어 null이다. */
export function runSource(run: InspectionRun): string | null {
  if (run.watch) return M.runSourceWatch(run.watch.folder);
  if (run.folder) return M.runSourceFolder(run.folder);
  if (run.uploadedCount !== null) return M.runSourceUpload(run.uploadedCount);
  return null;
}

export interface PolicyLines {
  lines: string[];
  /** 서버가 기록한 기준이 있다 */
  recorded: boolean;
}

/**
 * 이 검사가 접수할 때 쓴 판정 기준을 서버가 기록한 값으로 읽는다. 기록이 없으면(이전 검사) 행의 기준만 쓴다.
 * 값을 지어내지 않는다: 서버가 null로 준 항목은 말하지 않는다.
 */
export function policyLines(
  run: InspectionRun,
  task: TaskKind,
  rowThreshold: number | null,
  when: string | null,
  /** 목록을 다 읽고도 해당 모델이 없으면 null이다. 아직 읽지 못한 경우와 구분한다. */
  modelLabel: string | null | { status: 'pending' | 'error' } = null,
  /** 계정 아이디 → 화면에 보일 이름 (표시 이름). 없으면 아이디 그대로 */
  who: (username: string) => string = (u) => u,
  /** 예전 검사에서는 사진별로만 불합격 경계를 기록했다. null은 불합격 기준 없음이다. */
  rowFailThreshold?: number | null,
): PolicyLines {
  const p = run.policy;
  const lines: string[] = [];
  const saved = run.modelDisplayName?.trim();
  const current = typeof modelLabel === 'string' ? modelLabel.trim() : null;
  const name = saved || current;
  if (name) lines.push(M.policyModelAt(name, when, modelNumber(run.modelId)));
  if (saved && current && saved !== current) lines.push(M.policyCurrentModelName(current));
  if (modelLabel === null) lines.push(M.policyModelMissing(name ? null : when));
  lines.push(M.policyMode[run.mode]);
  if (run.mode === 'sorting') {
    const cutoff = p?.reviewThreshold ?? rowThreshold;
    if (cutoff !== null) lines.push(M.policySorting(`${ruleLimit(cutoff, '미만', true)}%`));
    if (run.trial) lines.push(M.sortingTrial);
    return { lines, recorded: !!p };
  }
  const trial = run.trial;
  if (!p) {
    if (trial) lines.push(M.policyTrial);
    if (rowThreshold !== null) lines.push(...thresholdLines(task, rowThreshold, rowFailThreshold));
    return { lines, recorded: false };
  }
  if (p.normalLabel)
    lines.push(
      task === 'anomaly' && p.normalLabel === 'good'
        ? M.policyAnomalyNormal
        : M.policyNormal(p.normalLabel),
    );
  const classification = task === 'goodbad' || task === 'kinds';
  if (classification) {
    const review = `${ruleLimit(p.reviewThreshold, '미만', true)}%`;
    // 기준이 100%여도 양품 확신도가 정확히 100%인 사진이 있습니다. 보류 여부는 접수 기록을 따릅니다.
    const allHeld = p.reviewThreshold >= 1 && p.automaticPassSuspended !== false;
    lines.push(allHeld ? M.policyPassAll : M.policyPass(review));
    if (!trial && !allHeld && p.automaticPassSuspended) lines.push(M.policySuspended);
    if (p.defectThreshold !== null)
      lines.push(M.policyDefect(`${ruleLimit(p.defectThreshold, '미만', true)}%`));
    if (!trial && p.automaticRejectHeld)
      lines.push(run.modelSwitches?.length ? watchHistory.suspended : calibration.atStart);
    if (!trial && run.heldRejectReviewCount)
      lines.push(calibration.during(run.heldRejectReviewCount));
  } else {
    lines.push(
      ...thresholdLines(
        task,
        rowThreshold ?? p.reviewThreshold,
        rowFailThreshold === undefined ? (p.defectThreshold ?? undefined) : rowFailThreshold,
      ),
    );
  }
  if (trial) lines.push(M.policyTrial);
  else if (p.automaticPassSuspended === true && !classification) lines.push(M.policySuspended);
  else if (p.automaticPassSuspended === false && !classification)
    lines.push(run.modelSwitches?.length ? watchHistory.permitted : M.policyAllowed);
  if (p.passCriterion)
    lines.push(
      p.passCriterion.rule === 'manager_exception' &&
        p.automaticPassSuspended === true &&
        (task === 'segmentation' || task === 'location')
        ? overview.passCriterion.storedException
        : overview.passCriterion[p.passCriterion.rule],
    );
  else if (p.autoOkOverride?.enabled) {
    lines.push(
      overview.passCriterion[
        p.autoOkOverride.writtenReason ? 'manager_exception' : 'legacy_allowance'
      ],
    );
  }
  if (p.autoOkOverride?.enabled) {
    lines.push(
      [M.policyOverride(who(p.autoOkOverride.actor)), p.autoOkOverride.writtenReason]
        .filter(Boolean)
        .join(' · '),
    );
  } else if (p.automaticPassSuspended === false && p.passCriterion?.reason) {
    lines.push(`자동 합격 예외 사유 · ${p.passCriterion.reason}`);
  }
  return { lines, recorded: true };
}

function thresholdLines(task: TaskKind, threshold: number, fail?: number | null): string[] {
  if (task === 'anomaly')
    return [
      M.policyScore(exactThreshold(threshold, 4)),
      fail === undefined
        ? M.policyAnomalyUnknown
        : fail === null
          ? M.policyAnomalyNone
          : M.policyAnomalyReject(exactThreshold(fail, 4)),
      ...(typeof fail === 'number' && fail > threshold ? [M.policyAnomalyReview] : []),
    ];
  if (task === 'goodbad' || task === 'kinds') return [];
  const floor = reviewFloor(threshold);
  const high = `${ruleLimit(threshold, '이상', true)}%`;
  const from = ruleLimit(floor, '이상', true);
  const to = ruleLimit(threshold, '미만', true);
  return [
    task === 'location' ? M.policyBox(high) : M.policyNg(high),
    ...(from < to ? [M.policyReview(`${from}%`, `${to}%`)] : []),
    M.policyBelow(`${ruleLimit(floor, '미만', true)}%`),
  ];
}

/** 자동 합격을 연 뒤 무작위로 뽑아 사람이 확인하는 표본인가 (점수와 무관하게 뽑혔다) */
export const isAuditSample = (row: { fieldAssignment?: { stream?: string } | null }): boolean =>
  row.fieldAssignment?.stream === 'audit';
