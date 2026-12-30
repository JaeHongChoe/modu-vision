import { useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { keys } from '../../api';

/**
 * 따로 읽은 자료가 모두 같은 운영 모델의 것인가. 운영 모델을 바꾼 직후에는 이전 모델의 상태가 남아 있을 수 있으므로,
 * 다르면 그 상태를 말하지 않고 다시 읽는다. undefined는 아직 읽지 않은 자료이며 비교하지 않는다.
 */
export function useSameModel(projectId: string, models: readonly (string | null | undefined)[]) {
  const client = useQueryClient();
  const known = [...new Set(models.filter((id) => id !== undefined))];
  const same = known.length < 2;
  const differing = same ? '' : known.join(' ');
  useEffect(() => {
    if (!differing) return;
    for (const queryKey of [
      keys.project(projectId),
      ['driftWatch', projectId],
      ['drift', projectId],
    ])
      void client.invalidateQueries({ queryKey });
  }, [client, differing, projectId]);
  return same;
}
