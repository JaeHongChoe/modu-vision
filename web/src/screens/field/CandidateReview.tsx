import { KeyHelp } from '../data/KeyHelp';
import { useId, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useWaitingQuery } from '../../api/cacheWrite';
import { useApi } from '../../api/context';
import { friendlyMessage } from '../../api/errors';
import { saidInOutcome, useMovePhotos } from '../../api/hooks';
import { PhotoOutcomeNotice } from '../data/PhotoOutcomeNotice';
import { labelId, previewUrl, UNLABELED } from '../../api/http/mapping';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { ZoomIcon } from '../../components/icons';
import { useStagePhoto } from '../../components/useStagePhoto';
import { lightbox } from '../../messages';
import { FormError } from '../../components/FormError';
import { LoadingBlock, ErrorBlock } from '../../components/StateMessage';
import type { PhotoResponse } from '../../api/generated';
import { Button, LinkButton } from '../../components/Button';
import { field, fieldVerdict } from '../../messages.field';
import { Pill } from '../../components/Tag';
import { sameLabel } from '../../domain/searchText';

const M = field.review;

function Proposal({
  saving,
  decide,
  photo,
  labels,
  previous,
  next,
}: {
  saving: boolean;
  decide: (target: string) => void;
  photo: PhotoResponse;
  labels: string[];
  previous: () => void;
  next: () => void;
}) {
  const picker = useRef<HTMLSelectElement>(null);
  const pickId = useId();
  const [zoom, setZoom] = useState(false);
  const image = useStagePhoto(photo.id, photo.thumbnailUrl);
  const canDecide = image.ready && !saving && !zoom;
  const [label, setLabel] = useState(
    photo.pendingSorting === true
      ? (photo.pendingLabel && labels.find((n) => sameLabel(n, photo.pendingLabel!))) || ''
      : '',
  );
  return (
    <div
      className="proposal"
      role="group"
      aria-label={photo.name}
      tabIndex={0}
      onKeyDown={(e) => {
        if (
          zoom ||
          e.target instanceof HTMLSelectElement ||
          e.repeat ||
          e.altKey ||
          e.ctrlKey ||
          e.metaKey ||
          saving
        )
          return;
        if (!canDecide && ['a', 'r'].includes(e.key.toLowerCase())) return;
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
      <div className="proposal-preview">
        {!image.failed && (
          <button
            className="proposal-zoom"
            type="button"
            aria-label={lightbox.zoom(photo.name)}
            data-photo={photo.id}
            disabled={!image.ready}
            onClick={() => setZoom(true)}
          >
            <img
              key={image.stage.resetKey}
              src={photo.thumbnailUrl}
              alt={photo.name}
              onLoad={image.stage.onImageLoad}
              onError={image.stage.onImageError}
            />
            <span>
              <ZoomIcon />
              {M.zoom}
            </span>
          </button>
        )}
        {image.notice}
        {zoom && (
          <PhotoLightbox
            photos={[
              {
                id: photo.id,
                file: photo.name,
                url: photo.thumbnailUrl,
                preview: previewUrl(photo.thumbnailUrl),
              },
            ]}
            index={0}
            onIndex={() => {}}
            onClose={() => setZoom(false)}
          />
        )}
      </div>
      <div className="stack">
        <div>
          {photo.pendingTrial !== false && (
            <div>
              <Pill tone="warn">
                {photo.pendingTrial ? field.summary.trial : field.summary.originUnknown}
              </Pill>
            </div>
          )}
          <strong>{photo.name}</strong>
          <p className="small muted">
            {M.proposed(fieldVerdict(photo.pendingLabel, photo.pendingSorting ?? null))}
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
              disabled={saving}
              className="select fit"
              value={label}
              onChange={(e) => setLabel(e.target.value)}
            >
              <option value="">{M.pick}</option>
              {labels.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="form-actions">
          <Button
            variant="primary"
            disabled={!label || !canDecide}
            onClick={() => decide(labelId(label))}
          >
            {M.accept}
          </Button>
          <Button disabled={!canDecide} onClick={() => decide(UNLABELED)}>
            {M.reject}
          </Button>
        </div>
      </div>
    </div>
  );
}
export function CandidateReview({ id }: { id: string }) {
  const service = useApi().field!;
  const cache = useQueryClient();
  const move = useMovePhotos(id, [['fieldPending', id]]);
  const [issue, setIssue] = useState('');
  // 먼저 저장한 사람의 결정으로 사진이 목록에서 빠지더라도 안내가 남아야 한다.
  const refresh = () => {
    void cache.invalidateQueries({ queryKey: ['field', id] });
    void cache.invalidateQueries({ queryKey: ['fieldPending', id] });
  };
  function decide(photo: PhotoResponse, target: string) {
    if (photo.revision == null) {
      setIssue(M.saveError(photo.name, friendlyMessage('revision_required', '')));
      refresh();
      return;
    }
    setIssue('');
    move.mutate(
      { ids: [photo.id], target, revisions: { [photo.id]: photo.revision } },
      {
        onError: (error) =>
          setIssue(saidInOutcome(error) ? '' : M.saveError(photo.name, error.message)),
        onSettled: refresh,
      },
    );
  }
  const [cursor, setCursor] = useState('');
  const [index, setIndex] = useState(0);
  const group = useRef<HTMLDivElement>(null);
  const q = useWaitingQuery({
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
      <PhotoOutcomeNotice projectId={id} />
      {issue && (
        <div className="row">
          <FormError>{issue}</FormError>
          <LinkButton onClick={() => setIssue('')}>{M.dismiss}</LinkButton>
        </div>
      )}
      {pending.length === 0 && <p className="muted">{M.empty}</p>}
      {current && (
        <>
          <Proposal
            key={`${current.id}-${current.revision}`}
            photo={current}
            saving={move.isPending || q.isFetching}
            decide={(target) => decide(current, target)}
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
          {cursor && (
            <LinkButton
              disabled={move.isPending || q.isFetching}
              onClick={() => {
                setCursor('');
                setIndex(0);
              }}
            >
              {M.first}
            </LinkButton>
          )}
          {q.data.nextCursor && (
            <LinkButton
              disabled={move.isPending || q.isFetching}
              onClick={() => {
                setCursor(q.data.nextCursor ?? '');
                setIndex(0);
              }}
            >
              {M.more}
            </LinkButton>
          )}
        </div>
      )}
    </div>
  );
}
