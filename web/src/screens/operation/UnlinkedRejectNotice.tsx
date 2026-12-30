import { useState } from 'react';
import { Button } from '../../components/Button';
import { Link } from 'react-router-dom';
import type { UnlinkedRejects } from '../../api/generated';
import { overview } from '../../messages.operation';
import { operatePath } from './paths';

const M = overview.unlinkedReject;
const PAGE_SIZE = 20;
const reason = (item: UnlinkedRejects['items'][number]) =>
  item.why === 'line' && !item.openable ? 'lineLost' : item.why;

/**
 * 어느 사진의 것인지 확인할 수 없는 불합격 기록. 하나라도 남아 있으면 합격을 내보내지 않으므로
 * 각 쪽에서 같은 사유의 해결 방법은 한 번만 표시한다.
 */
export function UnlinkedRejectNotice({
  projectId,
  rejects,
  hideTitle = false,
}: {
  projectId: string;
  hideTitle?: boolean;
  rejects: UnlinkedRejects;
}) {
  const [page, setPage] = useState(0);
  const pages = Math.ceil(rejects.items.length / PAGE_SIZE);
  const current = Math.max(0, Math.min(page, pages - 1));
  const start = current * PAGE_SIZE;
  const items = rejects.items.slice(start, start + PAGE_SIZE);
  return (
    <div className="warn" role="group" aria-label={M.title}>
      {!hideTitle && <b>{M.title}</b>}
      <p>{M.body(rejects.count)}</p>
      <details className="op-rejects">
        <summary>{M.listLabel}</summary>
        {pages > 1 && (
          <div className="row">
            <Button size="sm" disabled={!current} onClick={() => setPage(current - 1)}>
              {M.previous}
            </Button>
            <span className="small" aria-live="polite">
              {M.range(start + 1, start + items.length, rejects.items.length)}
            </span>
            <Button size="sm" disabled={current + 1 >= pages} onClick={() => setPage(current + 1)}>
              {M.next}
            </Button>
          </div>
        )}
        {[...new Set(items.map(reason))].map((why) => (
          <p key={why}>
            <strong>{M.why[why]}</strong> · {M.todo[why]}
          </p>
        ))}
        <ul aria-label={M.listLabel}>
          {items.map((item) => (
            <li key={item.decisionId}>
              <strong>{M.why[reason(item)]}</strong>
              {' · '}
              {M.item(item.name ?? null, item.run ?? null, item.photoId ?? null)}{' '}
              {!item.openable ? null : item.why === 'line' ? (
                <Link
                  className="link"
                  to={operatePath(projectId, `inspect/line/${encodeURIComponent(item.decisionId)}`)}
                >
                  {M.openLine}
                </Link>
              ) : (
                item.run && (
                  <Link
                    className="link"
                    to={operatePath(projectId, `inspect/${encodeURIComponent(item.run)}`)}
                  >
                    {M.openRun}
                  </Link>
                )
              )}
            </li>
          ))}
        </ul>
        {rejects.count > rejects.items.length && (
          <p className="small">{M.more(rejects.count - rejects.items.length)}</p>
        )}
      </details>
    </div>
  );
}
