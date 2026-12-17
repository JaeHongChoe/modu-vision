import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { type ActionProblem, actionProblem } from '../api/storageWarning';
import { ApiError } from '../api/types';
import { Button } from '../components/Button';
import { formatEventTime } from '../domain/format';
import { assistant as M } from '../messages';
import { assistantLocal as L } from '../messages.assistantLocal';
import { ActionMessage } from '../screens/StorageReadNotice';
import type { ReviewedJob } from './jobApproval';
import { readJobState } from './jobCheck';

const J = L.jobApproval;

function problem(error: unknown) {
  if (error instanceof ApiError) {
    if (['http-403', 'forbidden', 'permission_denied'].includes(error.code))
      return { error: J.denied };
    if (['http-404', 'not_found', 'assistant_job_unknown'].includes(error.code))
      return { error: J.unverified, showId: true };
  }
  return { error: actionProblem(error, J.readFailed) };
}

type Reading =
  { status: string; time: string } | { error: ActionProblem; showId?: boolean } | 'busy' | null;

/** 마지막 중지 응답은 이력에 남기고, 사용자가 따로 조회한 시각과 상태를 구분한다. */
export function JobStatusCheck({ job, admin }: { job: ReviewedJob; admin: boolean }) {
  const request = useRef<AbortController | null>(null);
  const body = useRef<HTMLDivElement>(null);
  const [reading, setReading] = useState<Reading>(null);
  useEffect(() => () => request.current?.abort(), []);
  useLayoutEffect(() => {
    if (!reading || reading === 'busy') return;
    const area = body.current;
    const panel = area?.closest('.ap-body')?.getBoundingClientRect();
    const button = area?.querySelector('button')?.getBoundingClientRect();
    // 응답을 기다리며 다른 기록으로 이동했다면 읽던 위치를 유지한다.
    if (panel && button && button.bottom > panel.top && button.top < panel.bottom)
      area?.scrollIntoView({ block: 'nearest' });
  }, [reading]);
  const check = async () => {
    if (request.current) return;
    const controller = (request.current = new AbortController());
    setReading('busy');
    const timer = window.setTimeout(() => {
      controller.abort();
      request.current = null;
      setReading({ error: J.readFailed });
    }, 15000);
    try {
      const state = await readJobState(job, controller.signal);
      if (!controller.signal.aborted)
        setReading({
          status: J.kind[job.kind] + ' · ' + M.jobState[state],
          time: formatEventTime(new Date().toISOString(), true)!,
        });
    } catch (error) {
      if (!controller.signal.aborted) setReading(problem(error));
    } finally {
      window.clearTimeout(timer);
      if (request.current === controller) request.current = null;
    }
  };
  const busy = reading === 'busy';
  return (
    <div ref={body}>
      <Button size="sm" aria-busy={busy} disabled={busy} onClick={() => void check()}>
        {busy ? J.busy : J.read}
      </Button>
      {reading &&
        !busy &&
        ('error' in reading ? (
          <div className="tl-job-reading" role="alert">
            <ActionMessage problem={reading.error} project={job.project} admin={admin} />
            {reading.showId && <p>{J.number(job.id)}</p>}
          </div>
        ) : (
          <div className="tl-job-reading" role="status">
            <strong>{J.latest(reading.status)}</strong>
            <p>{J.number(job.id)}</p>
            <p>{J.readAt(reading.time)}</p>
          </div>
        ))}
    </div>
  );
}
