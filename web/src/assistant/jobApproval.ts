import { formatEventTime } from '../domain/format';
import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import type { ApprovalItem, Timeline } from './timeline';

const J = L.jobApproval;
const key = /^[A-Za-z0-9_-]{1,100}$/;

/** 서버가 읽은 작업과 승인 대상의 번호가 같고 아직 중지할 수 있어야 한다. */
export function jobApproval(item: ApprovalItem) {
  const { projectName, job_id, job } = item.target;
  if (
    !item.requestId ||
    typeof item.target.project_id !== 'string' ||
    !key.test(item.target.project_id) ||
    typeof projectName !== 'string' ||
    !projectName.trim() ||
    /[\p{Cc}\u202a-\u202e\u2066-\u2069]/u.test(projectName) ||
    typeof job_id !== 'string' ||
    !key.test(job_id) ||
    !job ||
    typeof job !== 'object' ||
    Array.isArray(job)
  )
    return null;
  const { id, kind, state, createdAt } = job as Record<string, unknown>;
  if (
    id !== job_id ||
    (kind !== 'training' && kind !== 'search' && kind !== 'import' && kind !== 'prelabel') ||
    (state !== 'running' && state !== 'queued')
  )
    return null;
  const stamp = typeof createdAt === 'string' ? formatEventTime(createdAt, true) : null;
  if (createdAt !== undefined && !stamp) return null;
  const screen: 'train' | 'data' = kind === 'training' || kind === 'search' ? 'train' : 'data';
  return {
    screen,
    job: {
      project: item.target.project_id,
      id,
      kind,
      createdAt: typeof createdAt === 'string' ? createdAt : null,
    } as const,
    lines: [
      J.kind[kind] + ' · ' + M.jobState[state],
      ...(stamp ? [J.created(stamp)] : []),
      J.number(id),
      J.effect[screen],
    ],
  };
}

/** 중지 승인과 결과 사이에는 서버가 프로젝트를 다시 읽는 단계만 올 수 있다. */
export function reviewedStop(timeline: Timeline, project: string | null) {
  if (!project) return null;
  const items = timeline.items;
  const end = items.at(-1);
  const changed =
    end?.kind === 'error' &&
    (end.code === 'assistant_job_changed' || end.code === 'assistant_job_unknown');
  if (!changed && end?.kind !== 'final') return null;
  let index = items.length - 2;
  const step = items[index];
  const sent = step?.kind === 'step' && step.tool === 'cancel_job' ? step : null;
  if (sent) index--;
  const check = items[index];
  if (check?.kind === 'step' && check.tool === 'get_project' && check.status === 'done') index--;
  const prior = items[index];
  if (
    prior?.kind !== 'approval' ||
    prior.tool !== 'cancel_job' ||
    prior.target.project_id !== project ||
    prior.decision !== 'approved'
  )
    return null;
  const preview = jobApproval(prior);
  if (!preview) return null;
  if (changed) return !sent || sent.status === 'failed' ? preview : null;
  const result = sent?.result;
  return result?.state === 'stopping' &&
    result.id === preview.job.id &&
    result.kind === preview.job.kind &&
    (result.projectId === undefined || result.projectId === project)
    ? preview
    : null;
}

export type ReviewedJob = NonNullable<ReturnType<typeof jobApproval>>['job'];
