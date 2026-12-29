import { useState } from 'react';
import type { DecisionSearchPage, DecisionSearchQuery } from '../../api/trends';
import { useDecisionSearch } from '../../api/trendsHooks';
import { Button } from '../../components/Button';
import { Segmented } from '../../components/Segmented';
import { RetryNotice } from '../../components/StateMessage';
import { operationBound, operationStamp } from '../../domain/operationTime';
import { modelNumber } from '../../domain/modelNames';
import { line } from '../../messages.line';
import { search, trends } from '../../messages.trends';
import { ReadFailure } from '../StorageReadNotice';

const H = trends.hold;
const D = line.decisions;
const LIMIT = 10;

function isPhotoHash(value: string | null): value is string {
  return typeof value === 'string' && /^[a-f0-9]{64}$/i.test(value);
}

function photoHash(value: string | null, full: boolean) {
  if (!isPhotoHash(value)) return D.noHash;
  if (!full) return value.slice(0, 10);
  return (
    <>
      {value.slice(0, 32)}
      <wbr />
      {value.slice(32)}
    </>
  );
}

interface Scope {
  projectId: string;
  timeZone: string;
  modelId: string;
  start: string;
  end: string;
  hasMisses: boolean;
  openDay?: () => void;
}

/** 같은 기간에 모델을 바꿨어도, 카드에서 대조한 운영 모델의 보류 기록만 펼친다. */
export function HeldRecords(scope: Scope) {
  const [expanded, setExpanded] = useState(false);
  const title = scope.openDay ? H.thatDay : H.currentOnly;
  return (
    <details className="adv" onToggle={(event) => setExpanded(event.currentTarget.open)}>
      <summary>{title}</summary>
      {expanded && (
        <div className="body stack">
          <Records
            key={JSON.stringify([
              scope.projectId,
              scope.modelId,
              scope.timeZone,
              scope.start,
              scope.end,
              scope.hasMisses,
            ])}
            {...scope}
            title={title}
          />
          {scope.openDay && (
            <div className="row">
              <Button size="sm" onClick={scope.openDay}>
                {H.thatDayAll}
              </Button>
            </div>
          )}
        </div>
      )}
    </details>
  );
}

type Filter = 'missed' | 'all';

function Records({
  projectId,
  timeZone,
  modelId,
  start,
  end,
  hasMisses,
  openDay,
  title,
}: Scope & { title: string }) {
  const [filter, setFilter] = useState<Filter>(hasMisses ? 'missed' : 'all');
  return (
    <>
      <div className="row seg-fit">
        <strong>{H.byModel(modelNumber(modelId))}</strong>
        <span className="small muted">{start === end ? start : start + ' ~ ' + end}</span>
        {hasMisses && !openDay && (
          <Segmented<Filter>
            label={H.filter}
            options={[
              { value: 'missed', label: H.failOnly },
              { value: 'all', label: H.heldAll },
            ]}
            value={filter}
            onChange={setFilter}
          />
        )}
      </div>
      <Page
        key={filter}
        projectId={projectId}
        timeZone={timeZone}
        modelId={modelId}
        start={start}
        end={end}
        missesOnly={filter === 'missed'}
        title={title}
      />
    </>
  );
}

interface PageProps {
  projectId: string;
  timeZone: string;
  modelId: string;
  start: string;
  end: string;
  missesOnly: boolean;
  title: string;
}

function conditions(
  { modelId, start, end, missesOnly, timeZone }: PageProps,
  after?: string,
): DecisionSearchQuery | null {
  const first = operationBound(start, false, timeZone);
  const until = operationBound(end, true, timeZone);
  if (!modelId || !first || !until || first >= until) return null;
  return {
    held: true,
    modelId,
    timeZone,
    start: first,
    end: until,
    verdict: missesOnly ? '불합격' : undefined,
    after,
    limit: LIMIT,
  };
}

function inScope(page: DecisionSearchPage, scope: PageProps, cursors: string[]) {
  const ids = new Set(page.items.map((d) => d.decisionId));
  return (
    page.items.length > 0 &&
    ids.size === page.items.length &&
    (!page.nextCursor ||
      (!cursors.includes(page.nextCursor) && page.nextCursor === page.items.at(-1)?.decisionId)) &&
    page.items.every((d) => {
      const day = operationStamp(d.time, scope.timeZone)?.slice(0, 10);
      return (
        typeof d.decisionId === 'string' &&
        d.decisionId.trim() !== '' &&
        day &&
        day >= scope.start &&
        day <= scope.end &&
        d.project === scope.projectId &&
        d.modelId === scope.modelId &&
        !d.trial &&
        (scope.missesOnly ? d.verdict === '불합격' : ['합격', '불합격', '재검'].includes(d.verdict))
      );
    })
  );
}

function Page(scope: PageProps) {
  const [fullHash, setFullHash] = useState(false);
  const [cursors, setCursors] = useState<string[]>([]);
  const query = conditions(scope, cursors.at(-1));
  const result = useDecisionSearch(scope.projectId, query, 60_000);
  const data = result.data;
  const retry = () => {
    if (cursors.length) setCursors([]);
    else void result.refetch();
  };
  if (!query)
    return (
      <p className="warn" role="alert">
        {H.checkDate}
      </p>
    );
  if (result.isPlaceholderData || result.isPending) return <p role="status">{D.loading}</p>;
  if (result.error)
    return (
      <ReadFailure
        standalone
        error={result.error}
        projectId={scope.projectId}
        message={result.error.message}
        onRetry={retry}
      />
    );
  if (!data || !inScope(data, scope, cursors))
    return <RetryNotice message={H.changed} onRetry={retry} />;
  const next = data.nextCursor;
  const paginate = cursors.length > 0 || !!next;
  const hasHash = data.items.some((d) => isPhotoHash(d.photoHash ?? null));
  const hashLabel = !hasHash ? D.photo : fullHash ? H.wholeHash : H.hashPrefix;
  const zone = scope.timeZone;
  return (
    <>
      {(paginate || hasHash) && (
        <div className="row">
          {paginate && (
            <>
              <Button
                size="sm"
                disabled={result.isFetching || !cursors.length}
                onClick={() => setCursors(cursors.slice(0, -1))}
              >
                {D.prev}
              </Button>
              <span className="small" role="status">
                {D.page(cursors.length + 1)}
              </span>
              <Button
                size="sm"
                disabled={result.isFetching || !next}
                onClick={() => next && setCursors([...cursors, next])}
              >
                {D.next}
              </Button>
            </>
          )}
          {hasHash && (
            <label className="row small">
              <input
                type="checkbox"
                checked={fullHash}
                onChange={(event) => setFullHash(event.target.checked)}
              />
              {H.showHash}
            </label>
          )}
        </div>
      )}
      <div className="table-scroll">
        <table className="data-table held-records">
          <caption className="sr">{scope.title}</caption>
          <thead>
            <tr>
              {[
                D.time + ' (' + zone + ')',
                D.name,
                search.partColumn,
                D.verdict,
                H.idColumn,
                hashLabel,
              ].map((label) => (
                <th key={label} scope="col">
                  {label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.items.map((d) => (
              <tr key={d.decisionId}>
                <td className="mono">{operationStamp(d.time, zone, true)}</td>
                <td>
                  <bdi>{d.name}</bdi>
                </td>
                <td className="mono small">
                  <bdi>{d.partId ?? search.noPart}</bdi>
                </td>
                <td>{d.verdict === '재검' ? H.open : d.verdict}</td>
                <td className="mono small">
                  <bdi>{d.decisionId}</bdi>
                </td>
                <td className="mono small">{photoHash(d.photoHash ?? null, fullHash)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
