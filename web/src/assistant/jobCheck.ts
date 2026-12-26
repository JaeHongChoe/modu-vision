import { ownFetch } from '../api/ownSignIn';
import type { JobResponse } from '../api/generated';
import { Http } from '../api/http/client';
import { ApiError } from '../api/types';
import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import type { ReviewedJob } from './jobApproval';

function consistent(notice: unknown, state: string) {
  if (notice == null) return true;
  if (typeof notice !== 'object' || Array.isArray(notice)) return false;
  if (state === 'stopping' || state === 'failed' || state === 'done') return true;
  const stopped = state === 'stopped';
  return ['requested', 'exitConfirmed', 'reservationReleased'].every(
    (flag) => !Object.hasOwn(notice, flag) || (notice as Record<string, unknown>)[flag] === stopped,
  );
}

/** 승인 당시 화면에 표시된 작업만 조회한다. 조회 결과는 도우미 공급자에게 보내지 않는다. */
export async function readJobState(job: ReviewedJob, signal: AbortSignal) {
  const invalid = () => new ApiError('assistant_job_unknown', L.jobApproval.unverified);
  if (![job.project, job.id].every((value) => /^[A-Za-z0-9_-]{1,100}$/.test(value)))
    throw invalid();
  const http = new Http({ fetch: ownFetch });
  const row = await http.json<JobResponse>('/projects/' + job.project + '/jobs/' + job.id, {
    method: 'GET',
    signal,
    cache: 'no-store',
    redirect: 'error',
    mode: 'same-origin',
  });
  if (
    !row ||
    row.id !== job.id ||
    row.kind !== job.kind ||
    (row.projectId !== job.project && !(job.kind === 'prelabel' && row.projectId == null)) ||
    (job.createdAt !== null && row.createdAt !== job.createdAt) ||
    typeof row.state !== 'string' ||
    !Object.hasOwn(M.jobState, row.state) ||
    !consistent(row.cancel, row.state) ||
    !consistent(row.cancellation, row.state)
  )
    throw invalid();
  return row.state;
}
