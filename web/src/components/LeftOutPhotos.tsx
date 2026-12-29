import { Link } from 'react-router-dom';
import { routing as M } from '../messages.routing';

/** 독립 시험 불량으로 세지 않은 시험 사진의 목록. 수와 까닭은 서버의 문장(designation.certification)이 말한다. */
export function LeftOutPhotos({
  projectId,
  modelId,
  count,
}: {
  projectId: string;
  modelId: string | null | undefined;
  count: number | null | undefined;
}) {
  if (!count || !modelId) return null;
  return (
    <Link to={`/p/${encodeURIComponent(projectId)}/data?left-out=${encodeURIComponent(modelId)}`}>
      {M.leftOutPhotos(count)}
    </Link>
  );
}
