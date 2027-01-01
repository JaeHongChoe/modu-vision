import { PreparingRecords, preparingRecords, waitForRecords } from './recordPreparation';
import type { ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { useMutation, useQuery } from '../../api/cacheWrite';
import { keys, useApi, type Dataset } from '../../api';
import type { QueueItem } from '../../api/projectAccess';
import { LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { FormError } from '../../components/FormError';
import { common } from '../../messages';
import { claim as M } from '../../messages.access';
import { labelEdit as L } from '../../messages.labeledit';
import { useOpenPhoto } from '../data/openPhoto';
import { target } from './TodayQueue';

/** 편집기의 사진이 확인되었는가. 다른 작업의 사진이면 모른다(null). */
const confirmed = (data: Dataset | undefined, photo: string): boolean | null =>
  data?.kind === 'detection'
    ? Boolean(data.annotations[photo]?.reviewed)
    : data?.kind === 'segmentation'
      ? Boolean(data.masks[photo]?.reviewed)
      : null;

/**
 * 맡은 확인이 끝난 뒤의 막대. 그 사진이 열려 있는 동안만 보이고, 서버의 목록과 그 사진의 확인 상태로 까닭 하나를
 * 적는다. `오늘로` 옆에서 다음 대기 사진을 맡고 바로 연다.
 */
export function ClaimEnded({
  projectId,
  item,
  name,
}: {
  projectId: string;
  item: QueueItem;
  name: ReactNode;
}) {
  const api = useApi();
  const access = api.projectAccess!;
  const cache = useQueryClient();
  const navigate = useNavigate();
  const open = useOpenPhoto();
  const elsewhere = open !== null && open !== item.photoId;
  const ended = useQuery({
    ...waitForRecords,
    queryKey: [...keys.labelClaim(projectId), item.id, 'ended'],
    enabled: !elsewhere && open !== null,
    gcTime: 0,
    queryFn: async () => {
      const photo = item.photoId!;
      const [focused, waiting] = await Promise.all([
        access.queue(projectId, { summary: true, kind: item.kind, focus: item.id }),
        access.queue(projectId, { kind: item.kind, page: { limit: 2, offset: 0 } }),
      ]);
      const next = waiting.items.find((row) => row.photoId && row.photoId !== photo) ?? null;
      // 목록에 남아 있으면 아무도 맡지 않은 것이다. 없으면 확인되었거나 다른 사람이 맡았다.
      if (focused.items.some((row) => row.id === item.id)) return { cause: L.claimOpen, next };
      const done =
        confirmed(cache.getQueryData<Dataset>(keys.dataset(projectId)), photo) ||
        confirmed(await api.getDataset(projectId, photo), photo);
      return { cause: done ? L.claimDone : L.claimTaken, next };
    },
  });
  const start = useMutation({
    mutationFn: (next: QueueItem) => access.act(projectId, { item: next.id, action: 'claim' }),
    onSuccess: (_, next) => {
      const to = target(projectId, next);
      if (to) navigate(to.path, { state: to.state });
    },
    onError: () => void ended.refetch(),
  });
  if (elsewhere) return null;
  if (preparingRecords(ended.failureReason))
    return <PreparingRecords error={ended.failureReason} />;
  const next = ended.data?.next;
  return (
    <Card className="claim-bar claim-ended">
      {name}
      <span role="status">
        {open === null || ended.isError ? M.noLongerMine : (ended.data?.cause ?? common.loading)}
      </span>
      {next && (
        <LinkButton disabled={start.isPending} onClick={() => start.mutate(next)}>
          {L.claimNext}
        </LinkButton>
      )}
      <Link className="link" to="/">
        {common.home}
      </Link>
      {start.error && <FormError>{start.error.message}</FormError>}
    </Card>
  );
}
