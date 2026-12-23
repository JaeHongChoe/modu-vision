import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import type { StepText } from './describe';
import type { StepItem, TimelineItem } from './timeline';

const J = L.jobStatus;
const starts = {
  start_training: 'training',
  import_photos: 'import',
  search_models: 'search',
  start_prelabel: 'prelabel',
} as const;

export type JobKind = (typeof starts)[keyof typeof starts] | 'comparison' | 'reevaluation';
export function startJobKind(tool: string) {
  return Object.hasOwn(starts, tool) ? starts[tool as keyof typeof starts] : null;
}

// 이전 버전의 기록에 종류가 없을 때만 앞선 시작 요청을 참고한다.
export function jobKind(result: Record<string, unknown>, fallback: JobKind | null): JobKind | null {
  switch (result.kind) {
    case undefined:
      return fallback;
    case 'training':
    case 'search':
    case 'import':
    case 'prelabel':
    case 'comparison':
    case 'reevaluation':
      return result.kind;
    default:
      return null;
  }
}

function jobState(step: StepItem) {
  const r = step.result;
  const id = r?.id ?? step.progress?.jobId;
  if (
    !r ||
    r.readProblem ||
    typeof id !== 'string' ||
    !/^[A-Za-z0-9_-]{1,100}$/.test(id) ||
    (step.progress && step.progress.jobId !== id) ||
    (startJobKind(step.tool) && r.kind !== undefined && r.kind !== startJobKind(step.tool))
  )
    return null;
  return typeof r.state === 'string' && Object.hasOwn(M.jobState, r.state) ? r.state : null;
}

export function stoppingJob(title: string): StepText {
  return { title, attention: M.jobState.stopping!, lines: [J.pending] };
}

export function jobText(title: string, step: StepItem, statusInBadge: boolean): StepText {
  const state = jobState(step);
  const check = { title, attention: L.checkStatus, lines: [J.check], warningLines: [0] };
  if (!state) return check;
  if (state === 'stopping') return stoppingJob(title);
  const live = state === 'running' || state === 'queued';
  if (live && startJobKind(step.tool))
    return { title, accepted: true, lines: [M.results.accepted] };
  if (step.tool === 'cancel_job' && state !== 'stopped' && state !== 'failed') return check;
  const p = step.progress;
  const lines: string[] = [];
  if (live) {
    const stage = p?.stage && Object.hasOwn(M.stage, p.stage) ? M.stage[p.stage] : null;
    const status = M.jobState[state]!;
    const detail = [
      statusInBadge ? null : status,
      stage !== status ? stage : null,
      p && p.epoch !== null && p.epochs !== null ? M.epochs(p.epoch, p.epochs) : null,
    ]
      .filter(Boolean)
      .join(' · ');
    if (detail) lines.push(detail);
    return { title, lines };
  }
  if (step.job === 'training' && p && p.epoch !== null && p.epochs !== null) {
    lines.push(p.epoch ? J.rounds(p.epoch, p.epochs) : J.first(p.epochs));
    if (state === 'done' && p.epoch > 0 && p.epoch < p.epochs) lines.push(J.short);
    if (state !== 'done' && p.epoch > 0) lines.push(J.interrupted);
  }
  if (state === 'done') return { title, lines };
  if (state === 'failed') lines.unshift(step.job === 'training' ? J.trainingFailed : J.failed);
  return {
    title,
    lines,
    attention: M.jobState[state]!,
    ...(state === 'failed' ? { warningLines: [0] } : {}),
  };
}

/** 특징 계산은 별도 작업 번호를 쓴다. 시작과 중지 응답 모두 계산 중인 상태로 돌아올 수 있다. */
export function featureJobText(title: string, step: StepItem): StepText | null {
  const { tool, result } = step;
  if (!['start_embeddings', 'cancel_embeddings', 'embedding_status'].includes(tool)) return null;
  const { id, state, completed, total } = result ?? {};
  const F = L.featureJob;
  if (
    typeof id !== 'string' ||
    !/^[a-f0-9]{32}$/.test(id) ||
    typeof total !== 'number' ||
    !Number.isSafeInteger(total) ||
    typeof completed !== 'number' ||
    !Number.isSafeInteger(completed) ||
    completed < 0 ||
    completed > total ||
    (state !== 'running' && state !== 'failed' && state !== 'stopped' && state !== 'done') ||
    (state === 'done' && completed !== total)
  )
    return { title, attention: L.checkStatus, lines: [F.unknown], warningLines: [0] };

  const receipt = state === 'running' && tool !== 'embedding_status';
  const message = receipt ? (tool === 'start_embeddings' ? F.start : F.cancel) : F[state];
  const lines = [message, F.progress(completed, total), F.id(id)];
  if (receipt) return { title, accepted: true, lines };
  if (state === 'done') return { title, lines };
  return {
    title,
    attention: M.jobState[state]!,
    lines,
    warningLines: state === 'failed' ? [0] : [],
  };
}

// 202는 중지 요청의 접수다. 종료 여부는 마지막 작업 기록으로만 안내한다.
export function jobNotice(items: TimelineItem[]) {
  const last = items.findLast((item) => item.kind === 'step');
  if (last?.status === 'done') {
    const feature = featureJobText('', last);
    if (feature)
      return { body: feature.lines[0]!, warning: !!(feature.accepted || feature.attention) };
  }
  if (
    !last ||
    last.status === 'failed' ||
    (!startJobKind(last.tool) && last.tool !== 'get_job' && last.tool !== 'cancel_job')
  )
    return null;
  const training = last.job === 'training' || last.tool === 'start_training';
  const warn = (body: string) => ({ body, warning: true });
  switch (jobState(last)) {
    case 'done':
      if (last.tool === 'cancel_job') return warn(J.check);
      return training ? { body: J.trainingDone, warning: false } : null;
    case 'stopping':
      return warn(J.checkStop);
    case 'stopped':
      return warn(training ? J.trainingStopped : J.stopped);
    case 'failed':
      return warn(training ? J.trainingFailed : J.failed);
    case 'queued':
    case 'running':
      return warn(J.atCheck);
    default:
      return warn(J.check);
  }
}
