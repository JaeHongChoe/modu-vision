import { ApiError, useApi, useReevaluate, type EvaluationOrientation } from '../../api';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { record as M } from '../../messages.record';
import { stageText } from './ModelRecord';

/**
 * 방향 정보가 있는 사진을 검사와 다르게 읽은 모델의 안내 하나.
 * 평가 사진 문단은 다시 평가하면 없어지고, 학습 사진 문단은 새로 학습할 때까지 남는다.
 */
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
  const { status } = facts;
  return (
    <div className="warn" role="status" data-testid="evaluation-orientation">
      {status !== 'unaffected' && <p>{M.orientation({ ...facts, status })}</p>}
      {facts.training && <p>{M.orientationTraining(facts.training)}</p>}
      {status !== 'unaffected' && facts.canReevaluate && modelId && api.evaluations && (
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
