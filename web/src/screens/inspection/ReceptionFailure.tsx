import { withdrawal } from '../../messages';
import { receptionFailed } from '../../messages.inputState';
import { useTellsStatusFailure } from '../statusFailure';
import { ReadFailure } from '../StorageReadNotice';
import type { useReception } from './useReception';

/** 새 사진이 오는지 읽지 못했다는 안내. 합격 취소의 경고도 같은 답에 있으므로 함께 말하고, 틀은 따로 말하지 않는다. */
export function ReceptionFailure({
  projectId,
  reception,
}: {
  projectId: string;
  reception: ReturnType<typeof useReception>;
}) {
  useTellsStatusFailure(projectId, !!reception.error);
  if (!reception.error) return null;
  return (
    <ReadFailure
      error={reception.error}
      message={`${receptionFailed} ${withdrawal.readFailed}`}
      onRetry={reception.retry}
      projectId={projectId}
    />
  );
}
