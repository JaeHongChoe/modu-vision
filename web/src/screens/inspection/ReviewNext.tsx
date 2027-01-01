import { countWaiting } from '../../domain/waitingCount';
import { PreparingRecords, preparingRecords, waitForRecords } from '../access/recordPreparation';
import type { ReactNode } from 'react';
import { useWaitingQuery } from '../../api/cacheWrite';
import { Link, useNavigate } from 'react-router-dom';
import {
  useApi,
  useCapabilities,
  useInspections,
  type InspectionRow,
  type InspectionRun,
} from '../../api';
import type { Action } from '../../api/generated';
import type { QueueItem } from '../../api/projectAccess';
import { useSaveMutation } from '../../api/saveMutation';
import { ReadFailure } from '../StorageReadNotice';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { inspection as M } from '../../messages';
import { reviewNext as RN } from '../../messages.reviewnext';
import { reviewFlow as RF } from '../../messages.review';
import { target } from '../access/TodayQueue';
import { reviewEntryState } from './useReviewEntry';
import { onePress } from './useReviewSteps';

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
  return { first: found[0], total: countWaiting(found).total };
};

/** 이견 정리를 기록한 뒤: 몇 장이 남았는지와 다음 사진. 없으면 오늘로 돌아간다. */
export function AfterSettlement({ projectId }: { projectId: string }) {
  const access = useApi().projectAccess;
  const shared = Boolean(useCapabilities().teamSettings);
  const navigate = useNavigate();
  const left = useWaitingQuery({
    ...waitForRecords,
    queryKey: ['review-queue', projectId, 'disputed'],
    queryFn: () => access!.queue(projectId, { summary: true, kind: 'blocked' }),
    enabled: Boolean(access),
    gcTime: 0,
  });
  const open = useSaveMutation({
    mutationFn: (item: QueueItem) =>
      access!.act(projectId, { item: item.id, action: 'claim' } satisfies Action),
  });
  if (preparingRecords(left.failureReason)) return <PreparingRecords error={left.failureReason} />;
  if (left.isError)
    return (
      <ReadFailure
        error={left.error}
        message={RN.disputesFailed}
        onRetry={() => void left.refetch()}
        standalone
        projectId={projectId}
      />
    );
  if (!access) return null;
  // 읽지 않은 장수에서 다음으로 가는 단추는 나오지 않는다 (LG12)
  if (!left.data)
    return (
      <p className="small muted" role="status">
        {RN.disputesReading}
      </p>
    );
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

/** 마침 안내의 장수: 이 사람이 누른 판정대로 센다. 사진 없이 닫은 기록은 판정이 아니므로 따로 센다. */
export const answerCounts = (given: readonly (string | undefined)[]) => ({
  pass: given.filter((d) => d === 'OK').length,
  fail: given.filter((d) => d === 'NG').length,
  handled: given.filter((d) => d === 'handled').length,
});

/** 첫 판정을 기다리는 사진이 있는 다른 검사 가운데 가장 먼저 만든 것. 비운영 검사에서는 비운영 검사만 잇는다. */
export const nextRun = (runs: readonly InspectionRun[], now: InspectionRun) =>
  runs
    .filter(
      (r) =>
        r.id !== now.id &&
        !!r.trial === !!now.trial &&
        r.reviewCount - (r.unconfirmedPassCount ?? 0) > 0,
    )
    .sort((a, b) => (a.createdAt ?? '').localeCompare(b.createdAt ?? ''))[0];

/** 다른 검사가 기다리면 그 검사의 확인을 바로 연다. */
export function NextRun({
  projectId,
  run,
  takes,
}: {
  projectId: string;
  run: InspectionRun;
  takes: (act: string) => boolean;
}) {
  const navigate = useNavigate();
  const next = nextRun(useInspections(projectId, 'available', run.id).data ?? [], run);
  if (!next) return null;
  return (
    <Button
      variant="primary"
      {...onePress(() => {
        if (takes('leave'))
          navigate(`/p/${projectId}/operate/inspect/${next.id}`, { state: reviewEntryState });
      })}
    >
      {RF.nextRun}
    </Button>
  );
}

/**
 * 확정할 사진이 없을 때 확정 단추의 자리에 놓이는 마침 안내. 단추는 오른쪽 칸에만 둔다: 왼쪽은 합격 단추가 있던 자리다.
 */
export function ReviewEnd({
  waiting,
  title,
  next,
  backLabel,
  backShort,
  onBack,
  children,
}: {
  /** 이 검사에 아직 남은 사진이 있다: 끝났다는 색을 쓰지 않는다 */
  waiting: boolean;
  title: string;
  next: ReactNode;
  backLabel: string;
  /** 단추에 보이는 짧은 말 */
  backShort: string;
  onBack: () => void;
  children: ReactNode;
}) {
  return (
    <div className={waiting ? 'review-done waiting' : 'review-done'} role="status">
      {children}
      <div className="review-end">
        <b>{title}</b>
        <div className="stack-sm">
          {next}
          <Button aria-label={backLabel} {...onePress(onBack)}>
            {backShort}
          </Button>
        </div>
      </div>
    </div>
  );
}
