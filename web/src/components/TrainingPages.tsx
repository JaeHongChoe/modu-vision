import { useEffect, useRef, type RefObject } from 'react';
import type { useTrainingHistory } from '../api';
import { common } from '../messages';
import { trainingState as S } from '../messages.trainingState';
import { Button } from './Button';

export function TrainingPages({
  history,
  heading,
}: {
  history: ReturnType<typeof useTrainingHistory>;
  heading?: RefObject<HTMLHeadingElement | null>;
}) {
  const page = useRef<HTMLSpanElement>(null);
  const previous = useRef(history.page);
  useEffect(() => {
    if (previous.current !== history.page) page.current?.focus();
    previous.current = history.page;
  }, [history.page]);
  return (
    <>
      {(history.older || history.newer) && (
        <div className="row">
          <span className="small muted" ref={page} tabIndex={-1}>
            {S.history.page(history.page)}
          </span>
          <Button size="sm" onClick={history.newer} disabled={!history.newer}>
            {S.history.newer}
          </Button>
          <Button size="sm" onClick={history.older} disabled={!history.older || history.isError}>
            {S.history.older}
          </Button>
        </div>
      )}
      {history.isError ? (
        <div className="row small" role="alert">
          <span className="form-error">{S.history.failed}</span>
          <Button
            size="sm"
            disabled={history.isFetching}
            onClick={() => {
              (page.current ?? heading?.current)?.focus({ preventScroll: true });
              void history.refetch();
            }}
          >
            {common.retry}
          </Button>
        </div>
      ) : history.isLoading ? (
        <p className="small muted" role="status">
          {S.history.loading}
        </p>
      ) : null}
    </>
  );
}
