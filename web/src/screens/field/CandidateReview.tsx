import { KeyHelp } from '../data/KeyHelp';
import { useId, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useApi } from '../../api/context';
import { useMovePhotos } from '../../api/hooks';
import { labelId, UNLABELED } from '../../api/http/mapping';
import { FormError } from '../../components/FormError';
import { LoadingBlock, ErrorBlock } from '../../components/StateMessage';
import type { PhotoResponse } from '../../api/generated';
import { Button, LinkButton } from '../../components/Button';
import { field } from '../../messages.field';

const M = field.review;

function Proposal({
  id,
  photo,
  labels,
  previous,
  next,
}: {
  id: string;
  photo: PhotoResponse;
  labels: string[];
  previous: () => void;
  next: () => void;
}) {
  const picker = useRef<HTMLSelectElement>(null);
  const pickId = useId();
  const move = useMovePhotos(id);
  const cache = useQueryClient();
  const [label, setLabel] = useState(labels.find((n) => n === photo.pendingLabel) ?? '');
  function decide(target: string) {
    move.mutate(
      { ids: [photo.id], target },
      {
        onSuccess: () => {
          void cache.invalidateQueries({ queryKey: ['field', id] });
          void cache.invalidateQueries({ queryKey: ['fieldPending', id] });
        },
      },
    );
  }
  return (
    <div
      className="proposal"
      role="group"
      aria-label={photo.name}
      tabIndex={0}
      onKeyDown={(e) => {
        if (
          e.target instanceof HTMLSelectElement ||
          e.repeat ||
          e.altKey ||
          e.ctrlKey ||
          e.metaKey ||
          move.isPending
        )
          return;
        const actions: Record<string, () => void> = {
          a: () => (label ? decide(labelId(label)) : picker.current?.focus()),
          r: () => decide(UNLABELED),
          e: () => picker.current?.focus(),
          n: next,
          p: previous,
        };
        const action = actions[e.key.toLowerCase()];
        if (action) {
          e.preventDefault();
          action();
        }
      }}
    >
      <img src={photo.thumbnailUrl} alt={photo.name} />
      <div className="stack">
        <div>
          <strong>{photo.name}</strong>
          <p className="small muted">
            {M.proposed(field.verdicts[photo.pendingLabel ?? ''] ?? photo.pendingLabel ?? '')}
          </p>
        </div>
        <div className="form-rows">
          <label className="form-label" htmlFor={pickId}>
            {M.label}
          </label>
          <div className="form-control">
            <select
              id={pickId}
              ref={picker}
              className="select fit"
              value={label}
              onChange={(e) => setLabel(e.target.value)}
            >
              <option value="">{M.pick}</option>
              {labels.map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="form-actions">
          <Button
            variant="primary"
            disabled={!label || move.isPending}
            onClick={() => decide(labelId(label))}
          >
            {M.accept}
          </Button>
          <Button disabled={move.isPending} onClick={() => decide(UNLABELED)}>
            {M.reject}
          </Button>
        </div>
        {move.error && <FormError>{move.error.message}</FormError>}
      </div>
    </div>
  );
}
export function CandidateReview({ id }: { id: string }) {
  const service = useApi().field!;
  const [cursor, setCursor] = useState('');
  const [index, setIndex] = useState(0);
  const group = useRef<HTMLDivElement>(null);
  const q = useQuery({
    queryKey: ['fieldPending', id, cursor],
    queryFn: () => service.pending(id, cursor),
  });
  if (q.error) return <ErrorBlock message={q.error.message} onRetry={() => void q.refetch()} />;
  if (!q.data) return <LoadingBlock />;
  const pending = q.data.items.filter(
    (p) => p.labelSource === 'field' && p.pendingLabel != null && !p.reviewed && !p.label,
  );
  const at = Math.min(index, Math.max(0, pending.length - 1));
  const current = pending[at];
  const navigate = (offset: number) => {
    setIndex(Math.max(0, Math.min(pending.length - 1, at + offset)));
    requestAnimationFrame(() =>
      group.current?.querySelector<HTMLElement>('[role="group"]')?.focus(),
    );
  };
  return (
    <div className="stack" ref={group}>
      {pending.length === 0 && <p className="muted">{M.empty}</p>}
      {current && (
        <>
          <Proposal
            key={current.id}
            photo={current}
            id={id}
            labels={Object.keys(q.data.counts.labels ?? {})}
            previous={() => navigate(-1)}
            next={() => navigate(1)}
          />
          {pending.length > 1 && (
            <div className="pager">
              <Button size="sm" disabled={at === 0} onClick={() => navigate(-1)}>
                {M.prev}
              </Button>
              <span>{M.position(at + 1, pending.length)}</span>
              <Button size="sm" disabled={at + 1 === pending.length} onClick={() => navigate(1)}>
                {M.next}
              </Button>
            </div>
          )}
          <KeyHelp rows={M.keys} />
        </>
      )}
      {(cursor || q.data.nextCursor) && (
        <div className="form-actions">
          {cursor && <LinkButton onClick={() => setCursor('')}>{M.first}</LinkButton>}
          {q.data.nextCursor && (
            <LinkButton onClick={() => setCursor(q.data.nextCursor ?? '')}>{M.more}</LinkButton>
          )}
        </div>
      )}
    </div>
  );
}
