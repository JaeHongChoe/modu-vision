import { Link } from 'react-router-dom';
import { useLineOriginalStatus } from '../../api/lineOriginalsHooks';
import { WarningBox } from '../../components/Warning';
import { lineLimitBody, lineOriginals as M } from '../../messages.lineOriginals';

/**
 * 새 라인 사진을 보관하지 못하거나 곧 못하게 될 때의 알림. 저장 공간 화면을 열지 않는 사람도 알아야 한다.
 * 한도에 가깝지만 비울 사진이 있는 동안(near)은 저장 공간 화면에서만 알린다.
 */
export function useLineOriginalsNotice({
  projectId,
  admin,
}: {
  projectId: string;
  admin: boolean;
}) {
  const status = useLineOriginalStatus(projectId).data;
  const level = status?.level;
  if (level !== 'filling' && level !== 'full' && level !== 'disk_low') return null;
  return {
    title: M.levels[level].title,
    count: 1,
    render: (compact: boolean) => (
      <WarningBox
        tone="warn"
        title={compact ? '' : M.levels[level].title}
        body={lineLimitBody(level, status?.daysToLimit)}
      >
        {admin && (
          <Link
            className="link"
            to={`/admin/storage?project=${encodeURIComponent(projectId)}#line-photos-title`}
          >
            {M.storageLink}
          </Link>
        )}
      </WarningBox>
    ),
  };
}

export function LineOriginalsNotice(props: Parameters<typeof useLineOriginalsNotice>[0]) {
  return useLineOriginalsNotice(props)?.render(false) ?? null;
}
