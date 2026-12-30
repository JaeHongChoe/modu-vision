import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Button } from '../../components/Button';
import { formatShortId, formatStamp } from '../../domain/format';
import { runStateText, type Reception } from '../../domain/inspection';
import { inspection } from '../../messages';
import { operation, overview } from '../../messages.operation';
import { runPages } from '../../messages.inspect';
import type { IncompleteRun } from './inspectionWork';
import { useReception } from '../inspection/useReception';
import { operatePath } from './paths';

const M = overview.todo;
const PAGE_SIZE = 5;

function RecordRow({
  projectId,
  item,
  reception,
}: {
  projectId: string;
  item: IncompleteRun;
  reception: Reception;
}) {
  const { run, left } = item;
  const number = formatShortId(run.id);
  const state = Object.hasOwn(inspection.state, run.state) ? runStateText(run, reception) : null;
  const quantity =
    left === null ? M.leftUnknown : run.watch ? M.leftFiles(left) : inspection.unprocessed(left);
  const time = formatStamp(run.createdAt);
  const description = [
    run.trial ? operation.trial.tag : null,
    run.deletedAt ? inspection.deletedTag : run.archivedAt ? inspection.archivedTag : null,
    state,
    time && M.received(time),
    run.watch?.folder ?? run.folder,
    M.runNumber(number),
  ]
    .filter(Boolean)
    .join(' · ');
  return (
    <div className="op-todo-row op-unprocessed">
      <div>
        <p>
          <strong>{quantity}</strong>
        </p>
        <p className="small">{description}</p>
      </div>
      {!run.deletedAt && (
        <Link
          className="btn sm"
          aria-label={M.openRunAria(number)}
          to={operatePath(projectId, 'inspect/' + run.id)}
        >
          {M.openRun}
        </Link>
      )}
    </div>
  );
}

/** 판정이 없는 자료에는 결정 번호가 없을 수 있다. 이후 검사와의 일치 여부는 추정하지 않는다. */
export function UnprocessedRuns({
  projectId,
  items,
  admin,
  operate,
}: {
  projectId: string;
  items: IncompleteRun[];
  admin: boolean;
  operate: boolean;
}) {
  const [page, setPage] = useState(0);
  const input = useReception(
    projectId,
    items.map(({ run }) => run),
  );
  const [first, ...rest] = items;
  if (!first) return null;
  const pages = Math.ceil(rest.length / PAGE_SIZE);
  const current = Math.min(page, Math.max(0, pages - 1));
  const start = current * PAGE_SIZE;
  return (
    <div className="trends-caution stack-sm" role="group" aria-label={M.leftTitle}>
      <RecordRow projectId={projectId} item={first} reception={input.of(first.run.id)} />
      <p className="small">{M.leftNote(operate)}</p>
      {!operate && items.some(({ run }) => !run.deletedAt && run.watch) && (
        <p className="small">{M.leftLimited}</p>
      )}
      {items.some((item) => item.run.deletedAt) && <p className="small">{M.leftDeleted(admin)}</p>}
      {rest.length > 0 && (
        <details>
          <summary>{M.moreRuns(rest.length)}</summary>
          <div className="stack">
            {rest.slice(start, start + PAGE_SIZE).map((item) => (
              <RecordRow
                key={item.run.id}
                projectId={projectId}
                item={item}
                reception={input.of(item.run.id)}
              />
            ))}
            {pages > 1 && (
              <div className="row">
                <Button size="sm" onClick={() => setPage(current - 1)} disabled={current === 0}>
                  {runPages.prev}
                </Button>
                <span className="small" role="status">
                  {M.currentPage(current + 1, pages)}
                </span>
                <Button
                  size="sm"
                  onClick={() => setPage(current + 1)}
                  disabled={current + 1 >= pages}
                >
                  {runPages.next}
                </Button>
              </div>
            )}
          </div>
        </details>
      )}
    </div>
  );
}
