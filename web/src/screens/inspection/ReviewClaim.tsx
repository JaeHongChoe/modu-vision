import { useQueryClient } from '@tanstack/react-query';
import { useApi, type InspectionRow } from '../../api';
import { keys } from '../../api/hooks';
import type { Action } from '../../api/generated';
import { useSaveMutation } from '../../api/saveMutation';
import { FormError } from '../../components/FormError';
import { LinkButton } from '../../components/Button';
import { Pill } from '../../components/Tag';
import { inspection as M } from '../../messages';
import { claim as C } from '../../messages.access';

export function ReviewClaim({ owner }: { owner?: 'mine' | 'other' }) {
  if (!owner) return null;
  return (
    <Pill
      tone={owner === 'other' ? 'warn' : undefined}
      title={owner === 'other' ? M.claimedByOther : M.mineHint}
    >
      {owner === 'other' ? M.claimOther : M.claimMine}
    </Pill>
  );
}

/** 한 장씩 확인에서 연 사진을 내가 맡고 있다: 처음 연 사진이 아니어도 그렇다고 하고 여기에서 맡기를 해제한다. */
export function HeldPhoto({
  projectId,
  runId,
  row,
}: {
  projectId: string;
  runId: string;
  row: InspectionRow;
}) {
  const access = useApi().projectAccess;
  const cache = useQueryClient();
  const release = useSaveMutation({
    mutationFn: () =>
      access!.act(projectId, {
        // 사람의 판정이 바뀌어 다시 기다리는 재검은 오늘의 다른 줄에 있다 (서버 review_queue의 두 종류)
        item: `${row.needsReview ? 'blocked' : 'inspection'}/${runId}-${row.id}`,
        action: 'release',
      } satisfies Action),
    onSettled: () =>
      Promise.all([
        cache.invalidateQueries({ queryKey: keys.inspection(projectId, runId) }),
        cache.invalidateQueries({ queryKey: ['review-queue', projectId] }),
      ]),
  });
  return (
    <div className="claim-bar claim-photo small">
      <strong>{C.title}</strong>
      {access && (
        <LinkButton disabled={release.isPending} onClick={() => release.mutate(undefined)}>
          {C.release}
        </LinkButton>
      )}
      {release.error && <FormError>{release.error.message}</FormError>}
    </div>
  );
}
