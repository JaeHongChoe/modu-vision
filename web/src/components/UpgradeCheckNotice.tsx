import { useEffect } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useQuery } from '../api/cacheWrite';
import { useApi } from '../api';
import { clearStartCheck, updateStartCheck, useStartCheck } from '../api/startCheck';
import { upgradeCheck as M } from '../messages.lifecycle';
import { ProgressBar } from './ProgressBar';
import { SiteTimeNotice } from './SiteTimeNotice';

/**
 * 업그레이드 확인 안내. 서버가 이전 검사 기록을 다시 읽는 동안 그 프로젝트의 요청은 "준비되지 않음"으로
 * 답한다. 어느 화면이든 그 답을 받으면 여기에 진행 정도를 보이고, 끝나면 모든 화면을 다시 읽는다.
 */
export function UpgradeCheckNotice() {
  // 서버 전체에 관한 두 안내는 머리글의 같은 자리에 나온다.
  return (
    <>
      <SiteTimeNotice />
      <UpgradeCheck />
    </>
  );
}

function UpgradeCheck() {
  const check = useStartCheck();
  const read = useApi().projectAccess?.startCheck;
  const cache = useQueryClient();
  const project = check?.project;
  const { data, dataUpdatedAt } = useQuery({
    queryKey: ['start-check', project],
    queryFn: () => read!(project!),
    enabled: !!project && !!read,
    refetchInterval: 2_000,
    gcTime: 0,
    retry: false,
  });
  const since = check?.at;
  useEffect(() => {
    if (since === undefined || !data || dataUpdatedAt <= since) return;
    if (data.running)
      updateStartCheck(data.done ?? null, data.total ?? null, data.recount ?? undefined);
    else {
      clearStartCheck();
      void cache.invalidateQueries();
    }
  }, [cache, data, dataUpdatedAt, since]);
  if (!check) return null;
  const { done, total, recount } = check;
  const known = done !== null && total !== null && total > 0;
  return (
    <div className="session-bars">
      <div className="session-bar" role="status">
        {total === 0 ? (
          <p>{M.starting}</p>
        ) : (
          <p>
            <b>{M.title}</b>{' '}
            {known
              ? recount || done < total
                ? M.progress(done, total, recount)
                : M.finishing
              : M.counting}{' '}
            {M.body}
          </p>
        )}
        {known && (
          <ProgressBar
            value={done / total}
            label={M.bar}
            valueText={M.progress(done, total, recount)}
            style={{ width: 160, flex: 'none' }}
          />
        )}
      </div>
    </div>
  );
}
