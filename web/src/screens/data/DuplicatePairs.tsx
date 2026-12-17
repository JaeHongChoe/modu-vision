import { useState } from 'react';
import { ApiError, useDuplicates, useRemoveDuplicates } from '../../api';
import type { DuplicateChoice, DuplicatePair, DuplicateReview } from '../../domain/dataset';
import { Button } from '../../components/Button';
import { ConfirmDialog, Drawer } from '../../components/Dialogs';
import { PhotoLightbox } from '../../components/PhotoLightbox';
import { useToast } from '../../components/Toast';
import { checks as M, board, common } from '../../messages';
import { FileRows } from './FileRows';

const SHOWN = 8;
const BATCH = 500;

/** 현재까지 받아 둔 예시만 보인다. 정리할 때에는 전체 목록을 따로 읽는다. */
export function DuplicatePairs({ pairs, total }: { pairs: DuplicatePair[]; total: number }) {
  if (!pairs.length) return null;
  const shown = pairs.slice(0, SHOWN);
  return (
    <div className="dup-pairs" role="group" aria-label={M.duplicatesList}>
      {shown.length > 0 && (
        <ul className="small">
          {shown.map(({ copy, first, conflict }) => (
            <li key={copy.id}>
              <span className="mono">{first.file}</span>
              {conflict && <> ({first.label ?? M.pairUnlabeled})</>} ·{' '}
              <span className="mono">{copy.file}</span> ({copy.label ?? M.pairUnlabeled})
            </li>
          ))}
        </ul>
      )}
      {total > shown.length && (
        <p className="small muted">{M.duplicatesMore(total - shown.length)}</p>
      )}
    </div>
  );
}

interface Pending {
  choice: DuplicateChoice;
  title: string;
  body: string;
  kept?: string;
}

export function DuplicateReviewDrawer({
  projectId,
  disabled,
  onClose,
}: {
  projectId: string;
  disabled: boolean;
  onClose: () => void;
}) {
  const list = useDuplicates(projectId);
  const remove = useRemoveDuplicates(projectId);
  const toast = useToast();
  const [ask, setAsk] = useState<Pending | null>(null);
  const [zoom, setZoom] = useState<DuplicateReview | null>(null);
  const [done, setDone] = useState('');
  const [query, setQuery] = useState('');
  const rows = list.data ?? [];
  const different = rows.filter((p) => p.conflict).length;
  const error = remove.error ?? list.error;
  const locked = disabled || list.isFetching || remove.isPending || Boolean(error);
  const keep = (pair: DuplicateReview, photo: DuplicatePair['copy']) => {
    if (!photo.label) return;
    const other = photo.id === pair.first.id ? pair.copy : pair.first;
    setAsk({
      choice: { pairs: [pair], keepId: photo.id },
      kept: photo.label,
      title: M.duplicateSingleTitle(photo.label),
      body: M.duplicateSingleBody(
        photo.file,
        photo.label,
        other.file,
        other.label ?? M.pairUnlabeled,
      ),
    });
  };
  const confirm = () => {
    if (!ask || locked) return;
    setDone('');
    remove.mutate(ask.choice, {
      onSuccess: ({ removed }) => {
        const message = ask.kept ? M.keepDone(ask.kept) : board.dedupeDone(removed);
        if (removed === rows.length) {
          onClose();
          toast(message);
        } else setDone(message);
      },
    });
  };

  return (
    <Drawer
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={M.duplicateReview}
      closeLabel={common.cancel}
      wide
    >
      {error ? (
        <div className="warn" role="alert">
          <p>{error instanceof ApiError ? error.message : M.duplicateLoadFailed}</p>
          <Button
            onClick={() => {
              remove.reset();
              void list.refetch();
            }}
          >
            {M.duplicateReload}
          </Button>
        </div>
      ) : list.isFetching || remove.isPending ? (
        <p role="status">{remove.isPending ? M.duplicateRemoving : M.duplicateLoading}</p>
      ) : !rows.length ? (
        <p role="status">{M.duplicateEmpty}</p>
      ) : (
        <>
          {done && <p role="status">{done}</p>}
          <strong>{M.duplicateSummary(rows.length, different)}</strong>
          <p className="small">{M.duplicateScope}</p>
          {different > 0 && <p className="warn small">{M.duplicatesConflict(different)}</p>}
          <FileRows
            files={rows}
            pairs
            filter={{ value: query, onChange: setQuery }}
            className="duplicate-review"
            tools={(matched) => {
              const safe = matched.filter((pair) => !pair.conflict && !pair.protected);
              if (!safe.length) return null;
              const pairs = safe.slice(0, BATCH);
              const only = pairs.length === 1 ? pairs[0] : undefined;
              return (
                <div className="row duplicate-batch">
                  <span className="small">
                    {M.duplicateMatched} {safe.length > BATCH && M.duplicateBatchLimit(BATCH)}
                  </span>
                  <Button
                    disabled={locked}
                    onClick={() =>
                      setAsk({
                        choice: { pairs },
                        title: M.duplicateBatchTitle(pairs.length, Boolean(query.trim())),
                        body: only
                          ? M.duplicateSingleBody(
                              only.first.file,
                              only.first.label ?? M.pairUnlabeled,
                              only.copy.file,
                              only.copy.label ?? M.pairUnlabeled,
                            )
                          : M.duplicateBatchBody,
                      })
                    }
                  >
                    {M.duplicateBatch(pairs.length)}
                  </Button>
                </div>
              );
            }}
            render={(pair) => (
              <div className="duplicate-row">
                <button
                  type="button"
                  className="duplicate-open"
                  aria-label={M.duplicateView(pair.copy.file)}
                  onClick={() => setZoom(pair)}
                >
                  <img src={pair.photo.url} alt="" />
                </button>
                <div className="stack-sm small">
                  {[pair.first, pair.copy].map((photo) => (
                    <div key={photo.id}>
                      <span className="muted">
                        {photo === pair.first ? M.duplicateFirst : M.duplicateCopy}
                      </span>{' '}
                      <span className="mono">{photo.file}</span> ·{' '}
                      <b>{photo.label ?? M.pairUnlabeled}</b>
                    </div>
                  ))}
                  {pair.protected ? (
                    <span className="muted">{M.duplicateProtected}</span>
                  ) : (
                    pair.conflict && (
                      <div className="row">
                        {[pair.first, pair.copy].map((photo) => {
                          const other = photo === pair.first ? pair.copy : pair.first;
                          return (
                            photo.label && (
                              <Button
                                key={photo.id}
                                size="sm"
                                disabled={locked}
                                aria-label={M.keepInAria(
                                  photo.label,
                                  other.label ?? M.pairUnlabeled,
                                )}
                                onClick={() => keep(pair, photo)}
                              >
                                {M.keepIn(photo.label)}
                              </Button>
                            )
                          );
                        })}
                      </div>
                    )
                  )}
                </div>
              </div>
            )}
          />
        </>
      )}
      <ConfirmDialog
        open={Boolean(ask)}
        onOpenChange={(open) => {
          if (!open) setAsk(null);
        }}
        title={ask?.title ?? ''}
        body={ask?.body ?? ''}
        keepLabel={common.cancel}
        confirmLabel={board.removeConfirm}
        onConfirm={confirm}
      />
      {zoom && (
        <PhotoLightbox
          photos={[zoom.photo]}
          index={0}
          onIndex={() => {}}
          onClose={() => setZoom(null)}
          caption={() => (
            <>
              {zoom.first.label ?? M.pairUnlabeled} · {zoom.copy.label ?? M.pairUnlabeled}
            </>
          )}
        />
      )}
    </Drawer>
  );
}
