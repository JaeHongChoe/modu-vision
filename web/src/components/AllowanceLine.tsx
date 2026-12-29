import { useAllowances } from '../api';
import { formatBytes } from '../domain/format';
import { allowance as M } from '../messages.record';

/**
 * 이 계정의 남은 허용량 한 줄 (사진 올리기 또는 작업). 서버가 허용량을 알려 주지 않거나 제한이 없는 계정이면
 * 아무것도 그리지 않는다. 다 썼으면 이유와 할 일을 알림으로 보인다. 최종 접수 여부는 각 요청의 응답이 정한다.
 */
export function AllowanceLine({
  kind,
  show,
}: {
  kind: 'uploads' | 'jobs';
  /** 작업: 다 쓴 알림과 남은 수를 다른 곳에 둘 때 하나만 그린다 */
  show?: 'out' | 'left';
}) {
  const q = useAllowances();
  const data = q.data;
  if (!data) return null;
  if (kind === 'uploads') {
    const u = data.uploads;
    if (!u) return null;
    const files = Math.max(0, u.files.limit - u.files.used);
    const bytes = Math.max(0, u.bytes.limit - u.bytes.used);
    const window = M.window(u.windowSeconds);
    if (files === 0 || bytes === 0)
      return (
        <p className="allowance-line out" role="alert">
          {M.uploadsOut(window)}
        </p>
      );
    return (
      <p className="allowance-line small muted">
        {M.uploadsLeft(files, formatBytes(bytes), window)}
      </p>
    );
  }
  const j = data.jobs;
  if (!j) return null;
  const left = Math.max(0, j.limit - j.used);
  if (left === 0)
    return show === 'left' ? null : (
      <p className="allowance-line out" role="alert">
        {M.jobsOut(j.limit)}
      </p>
    );
  return show === 'out' ? null : (
    <p className="allowance-line small muted">{M.jobsLeft(left, j.limit)}</p>
  );
}
