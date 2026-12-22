import { ApiError, useApi, useReevaluate, type EvaluationOrientation } from '../../api';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { record as M } from '../../messages.record';
import { stageText } from './ModelRecord';

/** 저장한 평가가 방향 정보가 있는 사진을 검사와 다르게 읽었을 때: 사유 한 문장과 다시 평가 단추 */
export function EvaluationOrientationNotice({
  projectId,
  modelId,
  facts,
}: {
  projectId: string;
  modelId: string | null;
  facts: EvaluationOrientation;
}) {
  const api = useApi();
  const run = useReevaluate(projectId, modelId);
  return (
    <div className="warn" role="status" data-testid="evaluation-orientation">
      <p>{M.orientation(facts)}</p>
      {facts.canReevaluate && modelId && api.evaluations && (
        <div className="acts">
          <Button
            size="sm"
            disabled={run.isPending}
            aria-busy={run.isPending}
            onClick={() => run.mutate()}
          >
            {run.isPending ? M.reevaluating : M.reevaluate}
          </Button>
          {run.isPending && <span className="small muted">{stageText(run.stage, '')}</span>}
        </div>
      )}
      {run.error && (
        <FormError>
          {run.error instanceof ApiError ? run.error.message : M.evaluationFailed}
        </FormError>
      )}
    </div>
  );
}
