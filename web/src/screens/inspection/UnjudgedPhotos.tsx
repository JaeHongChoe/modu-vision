import { useState } from 'react';
import { ApiError, useUnjudgedPhotos } from '../../api';
import { Button } from '../../components/Button';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { stoppedRun as M } from '../../messages.inspect';

/** 중지한 검사가 접수만 하고 판정하지 않은 사진의 이름. 펼칠 때 읽고 100장씩 더 보인다. */
export function UnjudgedPhotos({ projectId, runId }: { projectId: string; runId: string }) {
  const [open, setOpen] = useState(false);
  const photos = useUnjudgedPhotos(projectId, runId, open);
  const items = photos.data?.pages.flatMap((page) => page.items) ?? [];
  const total = photos.data?.pages[0]?.total ?? items.length;
  return (
    <details
      className="adv"
      data-testid="unjudged-photos"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>{M.unjudged}</summary>
      <div className="body stack">
        {photos.isLoading && <LoadingBlock />}
        {photos.isError && (
          <ErrorBlock
            message={photos.error instanceof ApiError ? photos.error.message : M.unjudgedFailed}
            onRetry={() => void photos.refetch()}
          />
        )}
        {items.length > 0 && (
          <>
            <p className="small" role="status">
              {M.unjudgedShown(items.length, total)}
            </p>
            {/* 번호는 글자로 쓴다: 목록의 번호 표시(li value)는 32비트까지라 복원한 서버의 13자리 번호가 깨진다 */}
            <ul className="small unjudged-names">
              {items.map((photo) => (
                <li key={photo.id}>
                  <span className="muted">{photo.id}.</span> {photo.name}
                </li>
              ))}
            </ul>
            {photos.hasNextPage && (
              <div>
                <Button
                  size="sm"
                  disabled={photos.isFetchingNextPage}
                  onClick={() => void photos.fetchNextPage()}
                >
                  {M.unjudgedMore}
                </Button>
              </div>
            )}
          </>
        )}
      </div>
    </details>
  );
}
