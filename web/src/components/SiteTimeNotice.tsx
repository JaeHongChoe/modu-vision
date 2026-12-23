import { useQuery } from '@tanstack/react-query';
import { useCanAdminister } from '../api';
import { readServerClock, siteClockSource, useSiteClock } from '../api/siteClock';
import { siteTime as M } from '../messages.sitetime';
import { Button } from './Button';

/**
 * 현장 시간대 안내. 관리자에게는 설정이 없거나 잘못된 사실을, 모든 사람에게는 화면을 연 뒤에 시간대가
 * 바뀐 사실과 서버의 시간대를 알지 못하는 사실을 머리글에 보인다. 문제가 없으면 아무것도 보이지 않는다.
 */
export function SiteTimeNotice() {
  const { zone, assumed, changedTo } = useSiteClock();
  const admin = useCanAdminister();
  const { data } = useQuery({
    queryKey: ['server-clock'],
    queryFn: readServerClock,
    // 로그인이 있으면 60초마다 읽는 로그인 확인이 시간대를 알린다. 설정의 문제는 관리자에게만 온다.
    enabled: siteClockSource === 'clock' || (siteClockSource === 'session' && admin),
    refetchInterval: 5 * 60_000,
    refetchOnWindowFocus: true,
    staleTime: 60_000,
  });
  const problem = admin ? data?.problem : null;
  if (!changedTo && !assumed && !problem) return null;
  return (
    <div className="session-bars">
      {changedTo ? (
        <div className="session-bar" role="alert">
          <p>{M.changed(zone, changedTo)}</p>
          <Button size="sm" onClick={() => window.location.reload()}>
            {M.reload}
          </Button>
        </div>
      ) : (
        assumed && (
          <div className="session-bar" role="status">
            <p>{M.assumed(zone)}</p>
          </div>
        )
      )}
      {problem && (
        <div className="session-bar" role="status">
          <p>{M.problem(problem)}</p>
        </div>
      )}
    </div>
  );
}
