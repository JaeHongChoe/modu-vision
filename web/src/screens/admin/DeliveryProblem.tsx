import { ApiError, useCanAdminister } from '../../api';
import { actionProblem } from '../../api/storageWarning';
import { deliveryHistory } from '../../messages.notify';
import { ActionMessage } from '../StorageReadNotice';

export function DeliveryProblem({
  error,
  projectId,
  fallback,
  test = false,
}: {
  error: unknown;
  projectId: string;
  fallback: string;
  test?: boolean;
}) {
  const admin = useCanAdminister();
  const problem = actionProblem(error, error instanceof ApiError ? error.message : fallback);
  if (typeof problem === 'string') return problem;
  return (
    <span className="delivery-problem">
      <span>{test ? deliveryHistory.testStorage : deliveryHistory.saveStorage}</span>
      <ActionMessage problem={problem} admin={admin} project={projectId} />
    </span>
  );
}
