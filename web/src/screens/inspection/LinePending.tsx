import { PreparingRecords, preparingRecords, waitForRecords } from '../access/recordPreparation';
import { useState } from 'react';
import { useWaitingQuery } from '../../api/cacheWrite';
import { useApi } from '../../api';
import type { QueueItem } from '../../api/projectAccess';
import { Button } from '../../components/Button';
import { Drawer } from '../../components/Dialogs';
import { FormError } from '../../components/FormError';
import { LoadingBlock } from '../../components/StateMessage';
import { operationStamp } from '../../domain/operationTime';
import { formatShortId } from '../../domain/format';
import { common } from '../../messages';
import { lineReview as M } from '../../messages.review';
import { inputZone, type InputClock } from '../operation/inputAlerts';

const PAGE = 8;

export function LineIdentity({ item, zone }: { item: QueueItem; zone: string | undefined }) {
  const date = zone && operationStamp(item.at, zone, true);
  const id = item.id.slice('line/'.length);
  return (
    <span className="small muted" title={M.id(id)}>
      {date && `${date} (${zone})`}
      <span className="line-number">{M.id(formatShortId(id))}</span>
    </span>
  );
}

/** 손상된 원본을 미확정으로 남겨도 나머지 사진을 중단 없이 확인할 수 있게 한다. */
export function LinePending({
  id,
  clock,
  current,
  claimed,
  busy,
  error,
  select,
  close,
}: {
  id: string;
  clock?: InputClock;
  current: string;
  claimed: boolean;
  busy: boolean;
  error: Error | null;
  select: (item: QueueItem) => void;
  close: () => void;
}) {
  const api = useApi().projectAccess!;
  const zone = clock?.legacy ? undefined : clock?.timeZone;
  const [page, setPage] = useState(0);
  const query = useWaitingQuery({
    ...waitForRecords,
    queryKey: ['review-queue', id, 'line', 'page', page],
    queryFn: () => api.queue(id, { kind: 'line', page: { limit: PAGE + 1, offset: page * PAGE } }),
    refetchOnMount: 'always',
  });
  const items = query.data?.items.filter((item) => item.kind === 'line') ?? [];
  const message = query.error ?? error;
  return (
    <Drawer
      open
      wide
      onOpenChange={(show) => {
        if (!show) close();
      }}
      closeLabel={M.close}
      title={M.listTitle}
    >
      <p className="small">
        {M.listHint} {claimed && M.claimHint}
      </p>
      {zone && <p className="small muted">{inputZone(clock)}</p>}
      {message && (
        <div className="row">
          <FormError>{message.message}</FormError>
          {query.error && (
            <Button size="sm" onClick={() => void query.refetch()}>
              {common.retry}
            </Button>
          )}
        </div>
      )}
      {preparingRecords(query.failureReason) ? (
        <PreparingRecords error={query.failureReason} />
      ) : query.isPending ? (
        <LoadingBlock />
      ) : (
        !query.error &&
        (items.length ? (
          <div className="table-scroll">
            <table className="data-table line-pending">
              <thead>
                <tr>
                  <th scope="col">{M.photo}</th>
                  <th scope="col">{M.when}</th>
                  <th scope="col">{M.action}</th>
                </tr>
              </thead>
              <tbody>
                {items.slice(0, PAGE).map((item) => {
                  const name = item.photoName || M.image;
                  const number = item.id.slice('line/'.length);
                  return (
                    <tr key={item.id} aria-current={current === item.id || undefined}>
                      <th scope="row">
                        <div title={name}>{name}</div>
                        {item.photoAvailable === false && (
                          <p className="small muted">
                            {item.photoUnreadable && !item.originalNote
                              ? M.noPhoto.unreadableTag
                              : M.noPhoto.tag}
                          </p>
                        )}
                        {item.partId && (
                          <p title={M.part(item.partId)} className="small muted">
                            {M.part(item.partId)}
                          </p>
                        )}
                      </th>
                      <td>
                        <LineIdentity item={item} zone={zone} />
                      </td>
                      <td>
                        {current === item.id ? (
                          M.current
                        ) : (
                          <Button
                            size="sm"
                            disabled={busy || query.isFetching}
                            aria-label={M.openAria(name, formatShortId(number))}
                            onClick={() => select(item)}
                          >
                            {M.open}
                          </Button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p role="status">{page ? M.noPage : M.done}</p>
        ))
      )}
      {(page > 0 || items.length > PAGE) && (
        <div className="pager">
          <Button size="sm" disabled={page === 0 || busy} onClick={() => setPage(page - 1)}>
            {M.prev}
          </Button>
          <span role="status">
            {!query.error && items.length
              ? M.range(page * PAGE + 1, page * PAGE + Math.min(PAGE, items.length))
              : M.page(page + 1)}
          </span>
          <Button
            size="sm"
            disabled={items.length <= PAGE || busy}
            onClick={() => setPage(page + 1)}
          >
            {M.nextPage}
          </Button>
        </div>
      )}
    </Drawer>
  );
}
