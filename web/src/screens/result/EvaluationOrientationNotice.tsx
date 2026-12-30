import {
  ApiError,
  useApi,
  useProject,
  useReevaluate,
  type EvaluationFilesNotice as Files,
  type EvaluationOrientation,
} from '../../api';
import { useRoutingForecast } from '../../api/routingForecast';
import { Button } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { adviceOf, asksReevaluation } from '../../domain/resultUse';
import { record as M } from '../../messages.record';
import { stageText } from './ModelRecord';
import { useNamedModel } from './useResultModel';

/**
 * 방향 정보가 있는 사진을 검사와 다르게 읽은 모델의 안내 하나.
 * 평가 사진 문단은 다시 평가하면 없어지고, 학습 사진 문단은 새로 학습할 때까지 남는다.
 */
export function EvaluationOrientationNotice({
  projectId,
  modelId,
  facts,
  readOnly = false,
}: {
  projectId: string;
  modelId: string | null;
  facts: EvaluationOrientation;
  /** 다시 평가할 권한이 없는 역할: 문장만 보인다 */
  readOnly?: boolean;
}) {
  const { status } = facts;
  const pinned = useNamedModel();
  const project = useProject(projectId).data;
  const forecast = useRoutingForecast(projectId, pinned || readOnly ? null : modelId).data;
  const first = !pinned && !!project && asksReevaluation(project, forecast);
  const again = status !== 'unaffected' && !facts.checking;
  return (
    <div className="warn result-notice" role="status" data-testid="evaluation-orientation">
      {status !== 'unaffected' && (
        <p>
          {M.orientation({ ...facts, status })}
          {readOnly && status === 'inputs' && ` ${M.reevaluationBy(facts.canReevaluate)}`}
        </p>
      )}
      {facts.training && !(facts.checking && facts.training.checking) && (
        <p>{M.orientationTraining(facts.training)}</p>
      )}
      {again && !readOnly && facts.canReevaluate && (
        <Reevaluate projectId={projectId} modelId={modelId} filled={first} big />
      )}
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
  const project = useProject(projectId).data;
  const forecast = useRoutingForecast(projectId, modelId).data;
  // 서버가 다시 평가를 권하면 첫 카드의 채운 단추가 그 일을 한다. 같은 단추를 두 번 두지 않는다.
  const advised = !!project && adviceOf(project, forecast)?.step === 'evaluate';
  return (
    <div
      className={`${open ? 'warn' : 'small muted'} result-notice`}
      role="status"
      data-testid="evaluation-files"
    >
      <p>{M.evaluationFiles(facts, true)}</p>
      {open && reevaluate && !advised && facts.canReevaluate && (
        <Reevaluate projectId={projectId} modelId={modelId} />
      )}
    </div>
  );
}

/** filled: 이 화면에서 다음에 할 일이 다시 평가일 때. big: 채우기 전에도 같은 크기로 두어 아래가 밀리지 않는다 */
export function Reevaluate({
  projectId,
  modelId,
  filled = false,
  big = filled,
}: {
  projectId: string;
  modelId: string | null;
  filled?: boolean;
  big?: boolean;
}) {
  const api = useApi();
  const run = useReevaluate(projectId, modelId);
  if (!modelId || !api.evaluations) return null;
  return (
    <>
      <div className="acts">
        <Button
          size={big ? 'big' : 'sm'}
          variant={filled ? 'primary' : 'default'}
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
