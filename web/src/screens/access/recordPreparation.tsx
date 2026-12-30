import { ApiError } from '../../api/types';
import { queue } from '../../messages.access';

export const preparingRecords = (error: unknown) =>
  error instanceof ApiError && error.code === 'records_preparing';

export const PREPARATION_WAIT = 5_000;

// 읽기만 다시 시도한다. 대기 중에는 failureReason으로 준비 안내를 보이고 같은 조회와 위치를 유지한다.
export const waitForRecords = {
  retry: (_: number, error: Error) => preparingRecords(error),
  retryDelay: PREPARATION_WAIT,
};

export function PreparingRecords() {
  return (
    <p className="small muted" role="status">
      {queue.preparing}
    </p>
  );
}
