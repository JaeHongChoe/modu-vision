import { useQuery } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import { useApi, type EvaluationApi } from '../api';
import { common, verdictWord } from '../messages';
import { record as M } from '../messages.record';
import { LinkButton } from './Button';
import { PhotoLightbox } from './PhotoLightbox';

const PAGE = 50;

interface RecordId {
  projectId: string;
  modelId: string;
  evaluationId?: string | null;
  total?: number | null;
  metric?: 'missed' | 'wrong';
}

/** 다시 평가한 기록 하나에 속한 사진만 엽니다. 시간이 가까운 평가나 현재 사진으로 대신하지 않습니다. */
export function EvaluationMisses({
  projectId,
  modelId,
  evaluationId,
  total,
  metric = 'missed',
}: RecordId) {
  const read = useApi().evaluations?.missedPhotos;
  if (!total || total < 1 || !read || !evaluationId) return null;
  return (
    <MissedList
      key={`${evaluationId}-${metric}`}
      metric={metric}
      read={read}
      projectId={projectId}
      modelId={modelId}
      evaluationId={evaluationId}
      total={total}
    />
  );
}

function MissedList({
  projectId,
  modelId,
  evaluationId,
  total,
  read,
  metric,
}: {
  metric: 'missed' | 'wrong';
  projectId: string;
  modelId: string;
  evaluationId: string;
  total: number;
  read: NonNullable<EvaluationApi['missedPhotos']>;
}) {
  const wrong = metric === 'wrong';
  const opener = useRef<HTMLButtonElement | null>(null);
  const [index, setIndex] = useState<number | null>(null);
  const offset = Math.floor((index ?? 0) / PAGE) * PAGE;
  const query = useQuery({
    queryKey: ['missed-photos', metric, projectId, modelId, evaluationId, offset],
    queryFn: () => read(projectId, modelId, evaluationId, offset, PAGE, metric),
    enabled: index !== null,
    retry: false,
    refetchOnWindowFocus: false,
  });
  const page = query.data;
  const current = index != null ? page?.items[index - offset] : null;
  const invalid =
    page &&
    (page.total !== total || page.items.length !== Math.min(PAGE, total - offset) || !current);
  const failed = index !== null && (query.isError || invalid);
  return (
    <>
      <LinkButton
        className="small evaluation-misses"
        aria-haspopup="dialog"
        onClick={(event) => {
          opener.current = event.currentTarget;
          setIndex(0);
        }}
        disabled={index !== null}
      >
        {wrong ? M.wrongPhotos : M.missedPhotos}
      </LinkButton>
      {failed ? (
        <span className="small" role="alert">
          {invalid
            ? wrong
              ? M.wrongMismatch
              : M.missedMismatch
            : wrong
              ? M.wrongFailed
              : M.missedFailed}{' '}
          <LinkButton onClick={() => void query.refetch()} disabled={query.isFetching}>
            {common.retry}
          </LinkButton>{' '}
          <LinkButton onClick={() => setIndex(null)}>{common.cancel}</LinkButton>
        </span>
      ) : (
        index !== null && (
          <PhotoLightbox
            photos={page?.items ?? []}
            returnTo={opener}
            index={index}
            offset={offset}
            total={total}
            loadingMore={!page}
            onIndex={setIndex}
            onClose={() => setIndex(null)}
            caption={() => <strong>{wrong ? M.wrongTitle : M.missedTitle}</strong>}
            controls={() =>
              current && (
                <div className="row evaluation-miss-facts">
                  {current.truth.length > 0 && (
                    <span>
                      {M.missedLabel} ·{' '}
                      <b>
                        {wrong ? M.kindName(current.truth.join(', ')) : current.truth.join(', ')}
                      </b>
                    </span>
                  )}
                  {current.prediction && (
                    <span>
                      {M.missedPrediction} ·{' '}
                      <b>{wrong ? M.kindName(current.prediction) : current.prediction}</b>
                    </span>
                  )}
                  {current.modelVerdict && (
                    <span>
                      {M.missedVerdict} · <b>{verdictWord[current.modelVerdict]}</b>
                    </span>
                  )}
                  {current.verdict && current.verdict !== current.modelVerdict && (
                    <span>
                      {M.missedRouting} · <b>{verdictWord[current.verdict]}</b>
                    </span>
                  )}
                </div>
              )
            }
          />
        )
      )}
    </>
  );
}
