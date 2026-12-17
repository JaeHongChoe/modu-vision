import { useLayoutEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Button } from '../components/Button';
import { ReadFailure } from '../screens/StorageReadNotice';
import { formatUnix } from '../domain/format';
import { assistant as M } from '../messages';
import { useAccount } from '../screens/TeamSession';
import { useAssistantApi } from './context';
import { clipRequest, readHistory } from './history';

const P = M.past;

export function PastRuns({
  open,
  project,
  currentId,
  onOpen,
}: {
  open: boolean;
  project: string | undefined;
  currentId: string | undefined;
  onOpen: (id: string) => void;
}) {
  const api = useAssistantApi();
  const user = useAccount();
  const [page, setPage] = useState(0);
  const marker = useRef<HTMLDivElement>(null);
  const paging = useRef(false);
  const past = useQuery({
    queryKey: ['assistant', 'runs', user?.id, project ?? null, page],
    enabled: open,
    retry: false,
    queryFn: () => readHistory(api, project, page),
  });
  useLayoutEffect(() => {
    if (!open || past.isFetching) return;
    const control = marker.current;
    const panel = control?.closest<HTMLElement>('.ap-body');
    const header = control?.closest('details')?.querySelector('summary');
    if (header && panel)
      panel.scrollTop +=
        header.getBoundingClientRect().top - panel.getBoundingClientRect().top - 10;
    if (paging.current) {
      control?.focus({ preventScroll: true });
      paging.current = false;
    }
  }, [open, page, past.isFetching]);
  if (!open) return null;
  if (past.isFetching)
    return (
      <p role="status" className="small muted">
        {P.reading}
      </p>
    );
  if (past.isError || !past.data)
    return (
      <div ref={marker} tabIndex={-1}>
        <ReadFailure
          standalone
          error={past.error}
          projectId={project}
          message={P.loadFailed}
          onRetry={() => void past.refetch()}
        />
      </div>
    );
  const { rows, more, offset } = past.data;
  return (
    <>
      <div className="past-controls" ref={marker} tabIndex={-1}>
        <span className="small muted" role="status">
          {rows.length ? P.pageRange(offset + 1, offset + rows.length) : P.empty}
        </span>
        <button type="button" className="link small" onClick={() => void past.refetch()}>
          {P.reload}
        </button>
      </div>
      {(more || page > 0) && (
        <div className="past-nav" role="group" aria-label={P.pageLabel}>
          <Button
            size="sm"
            disabled={!page}
            onClick={() => {
              paging.current = true;
              setPage((n) => n - 1);
            }}
          >
            {P.newer}
          </Button>
          <Button
            size="sm"
            disabled={!more}
            onClick={() => {
              paging.current = true;
              setPage((n) => n + 1);
            }}
          >
            {P.older}
          </Button>
        </div>
      )}
      <ul className="past">
        {rows.map((r) => {
          const text = clipRequest(r.preview) || P.missingText;
          const projectName = r.project ? r.projectName || P.missingProject : P.noProject;
          const when =
            r.startedAt && r.startedAt > 0 && r.startedAt < 253402300800
              ? formatUnix(r.startedAt)
              : null;
          const detail = [projectName, when || P.missingTime].join(' · ');
          const status = P.states[r.state] ?? P.missingState;
          return (
            <li key={r.id}>
              <button
                type="button"
                className="past-row"
                aria-current={r.id === currentId ? 'true' : undefined}
                aria-label={P.openLabel([text, detail, status].join(' · '))}
                onClick={() => onOpen(r.id)}
              >
                <span className="past-msg">
                  {text}
                  <span className="past-detail">{detail}</span>
                </span>
                <span className={`past-state ${r.state}`}>{status}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </>
  );
}
