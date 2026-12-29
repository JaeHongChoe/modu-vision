import { PageState } from '../../components/StateMessage';
import { OperationTabs, operationTitle, tabOf } from './OperationTabs';

/** 프로젝트를 아직 읽지 못한 운영 화면: 묶음과 제목은 그대로 두고 그 아래에 기다림이나 실패를 보인다. */
export function OperationState({
  projectId,
  sub,
  error,
  onRetry,
}: {
  projectId: string;
  sub: string;
  error?: string;
  onRetry?: () => void;
}) {
  return (
    <div className="op-area">
      <OperationTabs projectId={projectId} tab={tabOf(sub)} />
      <PageState title={operationTitle(sub)} error={error} onRetry={onRetry} />
    </div>
  );
}
