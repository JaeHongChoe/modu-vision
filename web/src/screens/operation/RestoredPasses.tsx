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
  const remaining = held.items.slice(5);
  const row = (n: Held['items'][number]) => (
    <li key={n.decisionId}>
      {M.restoredPasses.item(n.name ?? null, n.decisionId)}
      {(n.line || (n.run && n.photoId != null)) && (
        <>
          {' '}
          <Link
            className="link"
            to={operatePath(
              projectId,
              n.line
                ? `inspect/line/${encodeURIComponent(n.decisionId)}`
                : `inspect/${encodeURIComponent(n.run!)}`,
            )}
            state={n.line ? undefined : { review: true, photoId: String(n.photoId) }}
          >
            {M.withdrawnLine.link}
          </Link>
        </>
      )}
    </li>
  );
  return (
    <div className="warn" role="group" aria-label={M.restoredPasses.title}>
      {!compact && <b>{M.restoredPasses.title}</b>}
      <p>{held.message}</p>
      <ul aria-label={M.restoredPasses.listLabel}>
        {held.items.slice(0, 5).map(row)}
      </ul>
      {remaining.length > 0 && (
        <details>
          <summary>{M.restoredPasses.expand(remaining.length)}</summary>
          <ul>{remaining.map(row)}</ul>
        </details>
      )}
      {held.count > held.items.length && (
        <p className="small">{M.restoredPasses.more(held.count - held.items.length)}</p>
      )}
    </div>
  );
}
