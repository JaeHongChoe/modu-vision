import { Link } from 'react-router-dom';
import type { UnlinkedRejects } from '../../api/generated';
import { overview } from '../../messages.operation';
import { operatePath } from './paths';

const M = overview.unlinkedReject;

/**
 * 어느 사진의 것인지 확인할 수 없는 불합격 기록. 하나라도 남아 있으면 합격을 내보내지 않으므로
 * 기록마다 무엇을 확인할 수 없는지, 누가 어떻게 해결하는지를 함께 적는다.
 */
export function UnlinkedRejectNotice({
  projectId,
  rejects,
}: {
  projectId: string;
  rejects: UnlinkedRejects;
}) {
  return (
    <div className="warn" role="group" aria-label={M.title}>
      <b>{M.title}</b>
      <p>{M.body(rejects.count)}</p>
      <ul aria-label={M.listLabel}>
        {rejects.items.map((item) => (
          <li key={item.decisionId}>
            <b>{M.why[item.why]}</b>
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
            <p className="small">
              {M.todo[item.why === 'line' && !item.openable ? 'lineLost' : item.why]}
            </p>
          </li>
        ))}
      </ul>
      {rejects.count > rejects.items.length && (
        <p className="small">{M.more(rejects.count - rejects.items.length)}</p>
      )}
    </div>
  );
}
