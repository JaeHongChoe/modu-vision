import { Link } from 'react-router-dom';
import { useCanAdminister, useInspectionFolders } from '../../api';
import { overview } from '../../messages.operation';

const M = overview.copyHold;

/** 고른 판정별 복사 폴더에 지금 사본을 넣지 않으면 그 까닭과 누가 풀 수 있는지 한 줄로 말한다. */
export function CopyFolderHold({ projectId, folder }: { projectId: string; folder: string }) {
  const admin = useCanAdminister();
  const holds = useInspectionFolders(projectId).data?.outputHolds ?? {};
  const reason = Object.hasOwn(holds, folder) ? holds[folder] : undefined;
  if (!reason) return null;
  return (
    <p className="small warn" role="status">
      {M.reason[reason]}{' '}
      {admin && (
        <Link className="link" to="/admin/folders">
          {M.openFolders}
        </Link>
      )}
    </p>
  );
}
