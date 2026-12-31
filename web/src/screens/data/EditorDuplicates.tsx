import { useQuery } from '../../api/cacheWrite';
import { useState } from 'react';
import { useApi, usePhotoSummary, type EditorDuplicatePhoto } from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { checks as M, common } from '../../messages';
import { labelEdit as L } from '../../messages.labeledit';
import { photoWork as W } from '../../messages.photowork';
import type { PhotoWork } from './PhotoWork';

/** 편집기에 아직 도착하지 않은 쌍도 고를 수 있다. 원본은 고른 쌍만 읽는다. */
export function EditorDuplicates({
  projectId,
  selected,
  work,
  held,
  exclude,
}: {
  projectId: string;
  selected: string | undefined;
  work: PhotoWork;
  held: boolean;
  exclude: (photo: EditorDuplicatePhoto, ids: string[]) => void;
}) {
  const read = useApi().editorDuplicates;
  const [chosen, setChosen] = useState(selected);
  const copies = useQuery({
    queryKey: ['editorDuplicates', projectId],
    queryFn: () => read!(projectId),
    enabled: !!read,
    gcTime: 0,
    refetchOnWindowFocus: false,
  });
  const copy = chosen ? copies.data?.find((p) => p.id === chosen) : copies.data?.[0];
  const original = copy?.duplicateOf;
  const first = useQuery({
    queryKey: ['editorDuplicates', projectId, original],
    queryFn: async () => {
      const [p] = await read!(projectId, original);
      return p?.id === original && !p?.duplicateOf ? p : null;
    },
    enabled: !!read && !!original,
    gcTime: 0,
    refetchOnWindowFocus: false,
  });
  const reload = () => {
    setChosen(undefined);
    void copies.refetch();
    if (original) void first.refetch();
  };
  const error = (
    <p role="alert">
      {M.duplicateLoadFailed} <LinkButton onClick={reload}>{M.duplicateReload}</LinkButton>
    </p>
  );
  if (!read || copies.isError) return error;
  if (copies.isFetching || !copies.data) return <p role="status">{common.loading}</p>;
  if (!copies.data.length) return <p role="status">{M.duplicateEmpty}</p>;
  if (!copy || !original) return error;
  const ids = [original, ...copies.data.filter((p) => p.duplicateOf === original).map((p) => p.id)];
  const row = (photo: EditorDuplicatePhoto, title: string) => {
    const a = photo.annotation;
    return (
      <div className="stack">
        <b>{title}</b>
        <p style={{ overflowWrap: 'anywhere' }}>
          {photo.file} · {photo.reviewed ? L.stateConfirmed : L.stateOpen} ·{' '}
          {'boxes' in a ? L.boxes(a.boxes) : a.painted ? L.maskPainted : L.maskEmpty}
        </p>
        {work.canExclude && photo.canExclude ? (
          <div>
            <Button
              style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}
              disabled={work.busy || held}
              onClick={() => exclude(photo, ids)}
            >
              {L.excludeOne(photo.file)}
            </Button>
          </div>
        ) : (
          <p className="small muted">{L.cannotExclude}</p>
        )}
      </div>
    );
  };
  return (
    <div className="stack">
      <p>{L.compareCopies}</p>
      <label className="field">
        {M.duplicatesList}
        <select className="select" value={copy.id} onChange={(e) => setChosen(e.target.value)}>
          {copies.data.map((p) => (
            <option key={p.id} value={p.id}>
              {p.file}
            </option>
          ))}
        </select>
      </label>
      <p className="warn">{L.noTransfer}</p>
      {first.isPending || first.isFetching ? (
        <p role="status">{common.loading}</p>
      ) : first.isError || !first.data ? (
        error
      ) : (
        <>
          {row(first.data, M.duplicateFirst)}
          {row(copy, M.duplicateCopy)}
        </>
      )}
    </div>
  );
}

/** 다른 작업자가 반대쪽을 제외했을 수 있어, 제외 직후 같은 사진들의 번호로 다시 센다. */
export function RemainingCopies({
  projectId,
  ids,
  openExcluded,
  close,
}: {
  projectId: string;
  ids: string[];
  openExcluded: () => void;
  close: () => void;
}) {
  const result = usePhotoSummary(projectId, { ids }, true);
  const n = result.data?.photos;
  return (
    <div className="row small" role="status">
      {result.isError ? (
        <>
          {L.remainingUnknown}{' '}
          <LinkButton onClick={() => void result.refetch()}>{common.retry}</LinkButton>
        </>
      ) : result.isFetching || n === undefined ? (
        common.loading
      ) : n === 0 ? (
        <>
          <strong className="form-error">{L.noneLeft}</strong>
          <LinkButton onClick={openExcluded}>{W.excluded.menu}</LinkButton>
        </>
      ) : (
        L.remaining(n, ids.length)
      )}
      <LinkButton onClick={close}>{common.close}</LinkButton>
    </div>
  );
}
