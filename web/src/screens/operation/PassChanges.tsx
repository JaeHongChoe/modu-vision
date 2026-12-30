import { Link } from 'react-router-dom';
import type { PassesChanged } from '../../api/generated';
import { formatDateTime } from '../../domain/format';
import { overview } from '../../messages.operation';
import { operatePath } from './paths';

const M = overview.passesChanged;

export function changeTitle(changes: PassesChanged[]) {
  const upgrade = changes.some((c) => c.kind === 'upgrade');
  return upgrade && changes.some((c) => c.kind === 'setting') ? M.mixed : M.title(upgrade);
}

export function PassChanges({
  projectId,
  changes,
  hideTitle,
}: {
  projectId: string;
  changes: PassesChanged[];
  hideTitle: boolean;
}) {
  const title = changeTitle(changes);
  return (
    <div className="warn" role="group" aria-label={title}>
      {!hideTitle && <b>{title}</b>}
      {changes.map((c) => {
        const when = formatDateTime(c.at) || null;
        return (
          <div key={c.change} className="op-pass-change">
            <details>
              <summary>
                {[M.source[c.kind], M.summary(c.ended, c.standing), when]
                  .filter(Boolean)
                  .join(' · ')}
              </summary>
              <p>
                {M.body(
                  c.ended,
                  c.standing,
                  c.lines,
                  when,
                  c.kind === 'upgrade' ? undefined : (c.notices ?? null),
                )}{' '}
                {c.kind === 'upgrade' ? M.upgradeNote : M.settingNote}
              </p>
              <ul aria-label={M.listLabel}>
                {c.items.map((item) => (
                  <li key={item.decisionId}>
                    {M.item(item.name ?? null, item.partId ?? null, item.verdict)}
                  </li>
                ))}
              </ul>
            </details>
            <Link
              className="link"
              to={operatePath(projectId, 'records') + '?change=' + encodeURIComponent(c.change)}
            >
              {M.all(c.ended + c.standing)}
            </Link>
          </div>
        );
      })}
    </div>
  );
}
