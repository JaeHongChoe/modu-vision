import { Link } from 'react-router-dom';
import { operatePath } from './paths';
import type { RestoredPasses as Held } from '../../api/generated';
import { overview as M } from '../../messages.operation';

/**
 * 복원 전의 사진과 복원 뒤 첫 검사 때 폴더에 있던 사진 가운데 합격이나 분류 결과의 통보나 판정별 사본을 보류한 것. 보내거나 숨기는
 * 단추는 없다. 사람이 그 사진을 다시 판정하거나 기록이 더는 그렇게 읽히지 않으면 목록에서 빠진다.
 */
export function RestoredPasses({
  held,
  projectId,
  compact,
}: {
  held: Held;
  projectId: string;
  compact?: boolean;
}) {
  return (
    <div className="warn" role="group" aria-label={M.restoredPasses.title}>
      {!compact && <b>{M.restoredPasses.title}</b>}
      <p>{held.message}</p>
      <ul aria-label={M.restoredPasses.listLabel}>
        {held.items.map((n) => (
          <li key={n.decisionId}>
            {M.restoredPasses.item(n.name ?? null, n.decisionId)}
            {n.line && (
              <>
                {' '}
                <Link
                  className="link"
                  to={operatePath(projectId, `inspect/line/${encodeURIComponent(n.decisionId)}`)}
                >
                  {M.withdrawnLine.link}
                </Link>
              </>
            )}
          </li>
        ))}
      </ul>
      {held.count > held.items.length && (
        <p className="small">{M.restoredPasses.more(held.count - held.items.length)}</p>
      )}
    </div>
  );
}
