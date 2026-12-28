import {
  ApiError,
  useApi,
  useReevaluate,
  type EvaluationFilesNotice as Files,
  type EvaluationOrientation,
} from '../../api';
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
  return (
    <div className="warn result-notice" role="status" data-testid="evaluation-orientation">
      <p>{M.orientation(facts)}</p>
      {facts.canReevaluate && <Reevaluate projectId={projectId} modelId={modelId} />}
    </div>
  );
}

/**
 * 저장한 평가가 지금의 모델 파일로 한 것인지 확인되지 않을 때. 이전 버전의 모델이거나 지금 파일로 이미 다시 평가했으면
 * 한 문장만 보인다. `reevaluate`: 같은 화면에 다시 평가 단추가 이미 있으면 false.
 */
export function EvaluationFilesNotice({
  projectId,
  modelId,
  facts,
  reevaluate,
}: {
  projectId: string;
  modelId: string | null;
  facts: Files;
  reevaluate: boolean;
}) {
  const open = facts.status !== 'noted' && !facts.reevaluatedAt;
  return (
    <div
      className={`${open ? 'warn' : 'small muted'} result-notice`}
      role="status"
      data-testid="evaluation-files"
    >
      <p>{M.evaluationFiles(facts, true)}</p>
      {open && reevaluate && facts.canReevaluate && (
        <Reevaluate projectId={projectId} modelId={modelId} />
      )}
    </div>
  );
}

function Reevaluate({ projectId, modelId }: { projectId: string; modelId: string | null }) {
  const api = useApi();
  const run = useReevaluate(projectId, modelId);
  if (!modelId || !api.evaluations) return null;
  return (
    <>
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
      {run.error && (
        <FormError>
          {run.error instanceof ApiError ? run.error.message : M.evaluationFailed}
        </FormError>
      )}
    </>
  );
}
