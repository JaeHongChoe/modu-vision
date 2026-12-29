import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import { useApi, useCapabilities, type InspectionRow, type InspectionRun } from '../../api';
import type { Action } from '../../api/generated';
import type { QueueItem } from '../../api/projectAccess';
import { useSaveMutation } from '../../api/saveMutation';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { inspection as M } from '../../messages';
import { reviewNext as RN } from '../../messages.reviewnext';
import { reviewFlow as RF } from '../../messages.review';
import { target } from '../access/TodayQueue';

/** 합격인데 사본이 합격 폴더 밖에 있는 사진: 끝내는 일을 이 사람이 할 수 있는 말로 적는다. */
export function CopyAway({ row }: { row: InspectionRow }) {
  if (!row.copyFolder) return null;
  const act =
    row.decision === null ? 'pass' : row.undoRecords === 'undo' ? 'again' : ('other' as const);
  return (
    <p className="small warn-text" role="note">
      {RN.copyAway(row.copyFolder, act)}
    </p>
  );
}

/** 의견이 갈린 사진의 묶음만 (오늘의 같은 줄) */
export const disputes = (items: readonly QueueItem[]) => {
  const found = items.filter((item) => item.disputed);
  return { first: found[0], total: found.reduce((n, item) => n + (item.group?.total ?? 1), 0) };
};

/** 이견 정리를 기록한 뒤: 몇 장이 남았는지와 다음 사진. 없으면 오늘로 돌아간다. */
export function AfterSettlement({ projectId }: { projectId: string }) {
  const access = useApi().projectAccess;
  const shared = Boolean(useCapabilities().teamSettings);
  const navigate = useNavigate();
  const left = useQuery({
    queryKey: ['review-queue', projectId, 'disputed'],
    queryFn: () => access!.queue(projectId, { summary: true, kind: 'blocked' }),
    enabled: Boolean(access),
    gcTime: 0,
  });
  const open = useSaveMutation({
    mutationFn: (item: QueueItem) =>
      access!.act(projectId, { item: item.id, action: 'claim' } satisfies Action),
  });
  if (!left.data) return null;
  const { first, total } = disputes(left.data.items);
  const to = first && target(projectId, first);
  const go = () => {
    if (!first || !to) return;
    const { photoId } = to.state;
    if (!shared) return navigate(to.path, { state: { review: true, photoId } });
    open.mutate(first, { onSuccess: () => navigate(to.path, { state: to.state }) });
  };
  return (
    <div className="stack" role="status">
      <p className="small">{total > 0 ? RN.disputesLeft(total) : RN.noDispute}</p>
      <div>
        {to ? (
          <Button variant="primary" size="sm" disabled={open.isPending} onClick={go}>
            {RN.nextDispute}
          </Button>
        ) : (
          <Button size="sm" onClick={() => navigate('/')}>
            {M.reviewToday}
          </Button>
        )}
      </div>
      {open.error && <FormError>{open.error.message}</FormError>}
    </div>
  );
}

/** 판정이 모두 불합격인 검사: 사람이 확인하지 않은 첫 사진을 한 장씩 확인으로 연다. */
export function CheckRejects({ projectId, run }: { projectId: string; run: InspectionRun }) {
  if (!run.uncheckedRejects) return null;
  return (
    <div>
      <Link
        className="btn primary"
        to={`/p/${projectId}/operate/inspect/${run.id}`}
        state={{ review: true, photoId: String(run.uncheckedRejects.first) }}
      >
        {RF.checkRejects}
      </Link>
    </div>
  );
}
