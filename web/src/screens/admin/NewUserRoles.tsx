import { useId, useLayoutEffect, useRef, useState } from 'react';
import { Button } from '../../components/Button';
import { TASKS } from '../../domain/tasks';
import { assignable, roles, settings } from '../../messages.access';
import { newUser as N } from '../../messages.team';
import { projectRoleList, roleCounts, type NewUserRole, type ProjectReview } from './newUserAccess';

export function NewUserRoles({
  review,
  chosen,
  changed,
  stale,
  pending,
  readOnly,
  choose,
}: {
  review: ProjectReview;
  chosen: Record<string, NewUserRole>;
  changed: Set<string>;
  stale: boolean;
  pending: boolean;
  readOnly: boolean;
  choose: (id: string, role: NewUserRole | '') => void;
}) {
  const picker = useRef<HTMLDetailsElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const listId = useId();
  const [expanded, setExpanded] = useState(false);
  const [clipped, setClipped] = useState(false);
  const [filter, setFilter] = useState({ content: review.content, value: '' });
  const searchable = review.rows.length > 5 && !stale;
  const query = searchable && filter.content === review.content ? filter.value : '';
  const {
    rows,
    hiddenChoices,
    label: projectLabel,
  } = projectRoleList(review, changed, chosen, query);
  function find(value: string) {
    setExpanded(false);
    setFilter({ content: review.content, value });
    if (list.current) list.current.scrollTop = 0;
  }
  useLayoutEffect(() => {
    if (!stale) return;
    if (picker.current) picker.current.open = true;
    if (list.current) list.current.scrollTop = 0;
  }, [stale, review.content]);
  // 행 수가 같아도 긴 이름, 확대 배율과 창 너비에 따라 가려지는 행은 달라진다.
  useLayoutEffect(() => {
    const viewport = list.current;
    const table = viewport?.querySelector('table');
    if (!viewport || !table || expanded) return;
    const observer = new ResizeObserver(() =>
      setClipped(viewport.scrollHeight > viewport.clientHeight + 1),
    );
    observer.observe(viewport);
    observer.observe(table);
    return () => observer.disconnect();
  }, [expanded]);
  const { inherited, excluded } = roleCounts(review, chosen);
  const defaults = (Object.keys(inherited) as (keyof typeof inherited)[])
    .filter((role) => inherited[role])
    .map((role) => N.roleCount(roles[role].name, inherited[role]));

  return (
    <details className="team-role-picker" ref={picker}>
      <summary>
        <span>{N.chooseRoles(review.rows.length)}</span>
        {defaults.length > 0 && (
          <span className="muted"> · {N.defaultCounts(defaults.join(', '))}</span>
        )}
        {excluded > 0 && <span className="muted"> · {N.roleCount(N.excluded, excluded)}</span>}
      </summary>
      {(searchable || clipped || expanded) && (
        <div className="team-project-search row">
          {searchable && (
            <>
              <label className="small" htmlFor="new-user-project">
                {N.findProject}
              </label>
              <input
                className="input fit"
                ref={search}
                id="new-user-project"
                type="search"
                value={query}
                placeholder={N.byNameOrId}
                disabled={pending}
                autoComplete="off"
                onChange={(event) => find(event.currentTarget.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && !event.nativeEvent.isComposing)
                    event.preventDefault();
                }}
              />
              {query && (
                <Button
                  size="sm"
                  disabled={pending}
                  onClick={() => {
                    find('');
                    search.current?.focus();
                  }}
                >
                  {N.clearSearch}
                </Button>
              )}
              <span role="status" className="small muted">
                {query && N.found(rows.length, review.rows.length)}
                {hiddenChoices > 0 && <strong> · {N.outside(hiddenChoices)}</strong>}
              </span>
            </>
          )}
          {(expanded || clipped) && rows.length > 0 && (
            <Button
              size="sm"
              aria-controls={listId}
              aria-expanded={expanded}
              onClick={() => setExpanded(!expanded)}
            >
              {expanded ? N.shrinkRoles : N.expandRoles}
            </Button>
          )}
        </div>
      )}
      <div
        ref={list}
        id={listId}
        className={expanded ? 'team-add-roles-list expanded' : 'team-add-roles-list'}
        hidden={rows.length === 0}
      >
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">{N.colProject}</th>
              <th scope="col" className="cell-fit">
                {N.colRole}
              </th>
              <th scope="col" className="cell-fit">
                {N.colEffective}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((p) => {
              const label = projectLabel(p);
              const selected = chosen[p.id];
              const result = selected
                ? N.individual(roles[selected].name)
                : p.mode === 'team'
                  ? N.inherited(roles[p.defaultRole].name)
                  : N.excluded;
              return (
                <tr key={p.id}>
                  <th scope="row">
                    <a
                      className="link"
                      href={`/p/${encodeURIComponent(p.id)}/settings#project-access`}
                      aria-label={N.openProject(p.name, p.id)}
                      target="_blank"
                      rel="noopener"
                    >
                      {label}
                    </a>
                    <div className="small muted">
                      {TASKS[p.task].title} · {settings.access[p.mode].label}
                    </div>
                  </th>
                  <td className="cell-fit">
                    <select
                      className="select fit"
                      aria-label={N.roleAria(label)}
                      aria-describedby={'effective-' + p.id}
                      value={selected ?? ''}
                      disabled={pending || readOnly}
                      onChange={(event) => choose(p.id, event.target.value as NewUserRole | '')}
                    >
                      <option value="">{N.keepDefault}</option>
                      {assignable.map((role) => (
                        <option key={role} value={role}>
                          {roles[role].name}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td className="cell-fit" id={'effective-' + p.id}>
                    {changed.has(p.id) && <strong className="warn-text">{N.changed} · </strong>}
                    {result}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </details>
  );
}
