import { useState } from 'react';
import { useApi } from '../../api/context';
import { useLineOriginal } from '../../api/lineOriginalsHooks';
import { RetryNotice } from '../../components/StateMessage';
import { lineOriginals } from '../../messages.lineOriginals';

const M = lineOriginals.photo;

/** 라인 판정 한 건의 사진. 볼 수 없으면 보관하지 않은 이유를 같은 자리에 적는다. */
export function LinePhotoView({
  projectId,
  decisionId,
  name,
}: {
  projectId: string;
  decisionId: string;
  name: string;
}) {
  const api = useApi().lineOriginals;
  const original = useLineOriginal(projectId, decisionId);
  const [failed, setFailed] = useState(false);
  if (!api) return null;
  const src = api.photoUrl(projectId, decisionId);
  return (
    <section className="stack-sm line-photo" aria-label={M.title}>
      <h3 className="h4">{M.title}</h3>
      {original.isPending && (
        <p className="small muted" role="status">
          {M.loading}
        </p>
      )}
      {original.isError && (
        <RetryNotice message={M.failed} onRetry={() => void original.refetch()} />
      )}
      {original.data &&
        (original.data.state !== 'kept' || original.data.message ? (
          <p className="small">{original.data.message ?? M.none}</p>
        ) : failed ? (
          <p className="small" role="alert">
            {M.imageFailed}
          </p>
        ) : (
          <>
            <img src={src} alt={M.alt(name)} onError={() => setFailed(true)} />
            <a className="link small" href={src} target="_blank" rel="noopener">
              {M.open}
            </a>
          </>
        ))}
    </section>
  );
}
