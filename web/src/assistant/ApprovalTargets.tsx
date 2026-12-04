import { useNavigate } from 'react-router-dom';
import { useDataset, type Dataset, type Photo } from '../api';
import { Button } from '../components/Button';
import { approvalTargets as T } from '../messages.review';
import type { ApprovalItem } from './timeline';

/** 승인 카드가 가리키는 사진 번호. 삭제·이동처럼 사진을 대상으로 하는 도구만 있다. */
export function targetPhotoIds(a: Pick<ApprovalItem, 'tool' | 'target'>): string[] {
  if (a.target.ids && a.target.ids.length > 0) return a.target.ids;
  if (a.target.photo_id) return [a.target.photo_id];
  return [];
}

function photosOf(dataset: Dataset | undefined): Map<string, Photo> {
  const m = new Map<string, Photo>();
  if (!dataset) return m;
  const list = dataset.kind === 'classification' ? Object.values(dataset.photos) : dataset.photos;
  for (const p of list) m.set(p.id, p);
  return m;
}

/** 대상 사진의 섬네일(최대 8장)과 파일 이름, 그리고 사진과 이름표 화면에서 선택해 보여 주는 단추. */
export function ApprovalTargets({
  projectId,
  ids,
  pending,
}: {
  projectId: string;
  ids: string[];
  pending: boolean;
}) {
  const navigate = useNavigate();
  const dataset = useDataset(projectId);
  const photos = photosOf(dataset.data);
  const shown = ids.slice(0, T.max);
  const rest = ids.length - shown.length;
  return (
    <div className="ap-targets" data-approval-targets>
      <ul className="ap-target-list">
        {shown.map((id) => {
          const p = photos.get(id);
          return (
            <li key={id}>
              {p ? (
                <img src={p.url} alt="" loading="lazy" draggable={false} />
              ) : (
                <span aria-hidden />
              )}
              <span className="mono small">{p?.file ?? T.gone}</span>
            </li>
          );
        })}
      </ul>
      {rest > 0 && <p className="small muted">{T.more(rest)}</p>}
      {pending && (
        <Button
          size="sm"
          onClick={() =>
            navigate(`/p/${projectId}/data?show=${encodeURIComponent(ids.slice(0, 200).join(','))}`)
          }
        >
          {T.show}
        </Button>
      )}
    </div>
  );
}
