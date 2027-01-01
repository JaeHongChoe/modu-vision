import { useWaitingQuery } from '../../api/cacheWrite';
import { useApi } from '../../api';
import { checksWaiting as M } from '../../messages.secondlabel';

/** 두 사람 확인을 켜거나 끄기 전에, 이름표도 다른 사람에게 간다는 것과 지금 몇 개에 미치는지 알린다. */
export function LabelChecksWaiting({
  id,
  on,
  open,
}: {
  id: string;
  /** 지금 적용된 설정. 읽지 못했으면 없다 */
  on: boolean | undefined;
  open: boolean;
}) {
  const api = useApi().labelQuality;
  const known = on !== undefined;
  // 화면을 열기 전에 시작한 읽기의 수는 0도 다른 수도 지금의 수가 아니다. 새 답이 올 때까지 세는 중이다 (V48).
  const waiting = useWaitingQuery({
    queryKey: ['access', id, 'label-checks-waiting', on],
    queryFn: () => api!.checksWaiting!(id),
    enabled: Boolean(open && known && api?.checksWaiting),
    // 이 수를 보고 켜고 끄므로 앞서 센 수를 다시 쓰지 않는다
    staleTime: 0,
  });
  if (!api) return null;
  return (
    <p className="small" data-testid="label-checks-waiting">
      {M.lead}{' '}
      {known && api.checksWaiting && (
        <strong role="status">
          {waiting.isError
            ? M.failed
            : waiting.data && !waiting.isFetching
              ? (on ? M.on : M.before)(waiting.data.labels, waiting.data.imported)
              : M.loading}
        </strong>
      )}
    </p>
  );
}
