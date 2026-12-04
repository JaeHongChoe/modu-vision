/**
 * 폴더 검사의 순수 계산. 서버 규칙(backend/api/v2/inspection.py)을 따른다:
 * - 처리하지 못한 사진은 합격이 아니라 재검(이유 code)으로 기록된다 (fail closed).
 * - 재검은 사람이 한 번 확정할 수 있다 (합격/불합격, 종류 분류에서는 모델 종류 하나).
 */
import type {
  CarriedDecision,
  InspectionRow,
  InspectionRun,
  InspectionVerdict,
} from '../api/inspection';
import { isActiveRun } from '../api/inspection';
import { inspection as M, verdictWord } from '../messages';
import type { TaskKind } from '../api/types';
import { reviewFloor } from './segmentation';

export type RunHeadline =
  | 'accepted'
  | 'running'
  | 'stopping'
  | 'done'
  | 'attention'
  | 'aborted'
  | 'abortedAttention'
  | 'failed'
  | 'watching'
  | 'paused'
  | 'needsReview';

/**
 * 검사가 끝난 것으로 읽혀도 되는가: 서버가 모든 사진을 처리해 마쳤고(completed) 확정하지 않은 재검이 없을 때만 done.
 * 재검이 남았거나 처리하지 못한 사진이 있으면 끝났다고 말하지 않는다.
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
      return run.reviewCount > 0 ? 'abortedAttention' : 'aborted';
    default:
      return run.reviewCount > 0 || run.processed < run.total ? 'attention' : 'done';
  }
}

/** 처리하지 못한(판정되지 않은) 사진 수. 진행 중에는 아직 처리 전이므로 0으로 센다. */
export const unprocessedCount = (run: InspectionRun): number =>
  isActiveRun(run.state) ? 0 : Math.max(0, run.total - run.processed);

/** 사람이 봐야 하는 사진 수: 확정하지 않은 재검과 처리하지 못한 사진 */
export const attentionCount = (run: InspectionRun): number =>
  run.reviewCount + unprocessedCount(run);

/** 행이 재검 대기인가 (사람이 아직 확정하지 않았다) */
export const isPending = (row: InspectionRow): boolean =>
  row.needsReview === true || (row.verdict === 'REVIEW' && row.decision === null);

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
    decision: row.decision,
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

/** 사람이 판정을 새로 기록할 수 있는 행: 대기 중이거나 이어받은 판정을 바꾸려는 행 */
export const canDecide = (row: InspectionRow): boolean => isPending(row) || isCarried(row);

/** 확정한 판정을 화면 용어로 (OK/NG는 합격/불합격, 종류 분류의 종류 이름은 그대로) */
export function decisionWord(decision: string): string {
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
  // 서버가 매긴 값이 있으면 그것을 쓴다. null은 점수가 없어 사람이 꼭 봐야 하는 사진이라 맨 앞이다.
  // 점수를 정의하지 않는 작업(검출·분할 등)의 null은 순위가 아니므로 쓰지 않는다.
  if ((task === 'anomaly' || task === 'goodbad') && row.defectScore !== undefined)
    return row.defectScore === null ? Number.POSITIVE_INFINITY : row.defectScore;
  if (task === 'anomaly')
    return typeof row.score === 'number' && Number.isFinite(row.score) ? row.score : null;
  if (task === 'goodbad' && normalLabel && row.prediction && typeof row.confidence === 'number')
    return row.prediction === normalLabel ? 1 - row.confidence : row.confidence;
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
  const key = (r: InspectionRow) => (rank ? rank(r) : null) ?? Number.NEGATIVE_INFINITY;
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

export type RowFilter = 'attention' | 'all' | InspectionVerdict;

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
 */
export function nextPending(
  rows: readonly InspectionRow[],
  from: number,
  claimed: ReadonlySet<number> = new Set(),
): number {
  for (let i = 1; i <= rows.length; i++) {
    const j = (from + i) % rows.length;
    const r = rows[j];
    if (j !== from && r && isPending(r) && !claimed.has(r.id)) return j;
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
  /** 모델 목록에서 찾은 표시 이름. 목록에 없으면 null이고, 잘린 작업 번호를 대신 쓰지 않는다. */
  modelLabel: string | null = null,
  /** 계정 아이디 → 화면에 보일 이름 (표시 이름). 없으면 아이디 그대로 */
  who: (username: string) => string = (u) => u,
): PolicyLines {
  const p = run.policy;
  const lines: string[] = [
    modelLabel ? M.policyModelAt(modelLabel, when) : M.policyModelMissing(when),
    M.policyMode[run.mode],
  ];
  if (!p) {
    if (rowThreshold !== null) lines.push(...thresholdLines(task, rowThreshold));
    return { lines, recorded: false };
  }
  if (p.normalLabel) lines.push(M.policyNormal(p.normalLabel));
  const classification = task === 'goodbad' || task === 'kinds';
  if (classification) {
    const review = Math.round(p.reviewThreshold * 100);
    if (run.mode === 'sorting') lines.push(M.policySorting(review));
    else {
      lines.push(p.reviewThreshold >= 1 ? M.policyPassAll : M.policyPass(review));
      if (p.defectThreshold !== null)
        lines.push(M.policyDefect(Math.round(p.defectThreshold * 100)));
    }
  } else {
    lines.push(...thresholdLines(task, rowThreshold ?? p.reviewThreshold));
  }
  if (p.automaticPassSuspended === true && !classification) lines.push(M.policySuspended);
  else if (p.automaticPassSuspended === false && !classification) lines.push(M.policyAllowed);
  if (p.autoOkOverride?.enabled) lines.push(M.policyOverride(who(p.autoOkOverride.actor)));
  return { lines, recorded: true };
}

function thresholdLines(task: TaskKind, threshold: number): string[] {
  if (task === 'anomaly') return [M.policyScore(threshold.toFixed(3))];
  if (task === 'goodbad' || task === 'kinds') return [];
  return [
    M.policyNg(Math.round(threshold * 100)),
    M.policyReview(Math.round(reviewFloor(threshold) * 100)),
  ];
}

/** 자동 합격을 연 뒤 무작위로 뽑아 사람이 확인하는 표본인가 (점수와 무관하게 뽑혔다) */
export const isAuditSample = (row: { fieldAssignment?: { stream?: string } | null }): boolean =>
  row.fieldAssignment?.stream === 'audit';
