import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useDataset } from '../api';
import { Button } from '../components/Button';
import { approvalTargets as T } from '../messages.review';

type TargetPhoto = { id: string; name: string };

function Thumbnail({ url }: { url: string }) {
  const [failed, setFailed] = useState(false);
  if (failed)
    return (
      <span className="small muted" role="img" aria-label={T.missingImage}>
        {T.missingImage}
      </span>
    );
  return <img src={url} alt="" loading="lazy" draggable={false} onError={() => setFailed(true)} />;
}

/** 승인 때의 파일 이름을 보존한다. 첫 쪽에 없는 사진도 서버가 확인한 번호로 미리 볼 수 있다. */
export function ApprovalTargets({
  projectId,
  photos,
  pending,
}: {
  projectId: string;
  photos: TargetPhoto[];
  pending: boolean;
}) {
  const navigate = useNavigate();
  const { data } = useDataset(projectId);
  const loaded =
    data?.kind === 'classification'
      ? data.photos
      : Object.fromEntries((data?.photos ?? []).map((photo) => [photo.id, photo]));
  const selectable =
    data?.kind === 'classification'
      ? photos
          .map((p) => p.id)
          .filter((id) => Object.hasOwn(loaded, id))
          .slice(0, 200)
      : [];
  const query = selectable.length ? `?show=${encodeURIComponent(selectable.join(','))}` : '';
  const list = (group: TargetPhoto[]) => (
    <ul className="ap-target-list">
      {group.map(({ id, name }) => {
        const local = Object.hasOwn(loaded, id) ? loaded[id] : undefined;
        const url =
          local?.url ??
          `/api/v2/projects/${encodeURIComponent(projectId)}/photos/${encodeURIComponent(id)}/thumbnail`;
        return (
          <li key={id}>
            {pending && <Thumbnail key={url} url={url} />}
            <bdi className="mono small">{name || local?.file || id}</bdi>
          </li>
        );
      })}
    </ul>
  );
  return (
    <div className="ap-targets" data-approval-targets>
      {list(photos.slice(0, T.max))}
      {photos.length > T.max && (
        <details>
          <summary>{T.more(photos.length, photos.length - T.max)}</summary>
          {list(photos.slice(T.max))}
        </details>
      )}
      {pending && (
        <Button size="sm" onClick={() => navigate(`/p/${projectId}/data${query}`)}>
          {selectable.length === photos.length
            ? T.show
            : selectable.length
              ? T.partial(selectable.length)
              : T.open}
        </Button>
      )}
    </div>
  );
}
