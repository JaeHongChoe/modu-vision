import { usePersonName } from '../TeamSession';
import {
  ApiError,
  useApi,
  useInputChanges,
  useReevaluate,
  useReevaluations,
  type EvaluationStage,
  type ModelListItem,
  type Reevaluation,
} from '../../api';
import { LinkButton } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { Pill } from '../../components/Tag';
import { formatUnix } from '../../domain/format';
import { record as M } from '../../messages.record';

/** 기록 없는 이전 모델: 서버가 legacyModel이라 했거나 학습 자료 기록(manifestDigest)이 없다. */
export const isLegacyModel = (m: Pick<ModelListItem, 'legacyModel' | 'manifestDigest'>) =>
  m.legacyModel === true || m.manifestDigest === null;

/** 다시 평가할 수 있는 모델: 기록이 있고, 시험 사진을 나눠 두었고, 후보 시험의 검증 전용 모델이 아니다. */
const canReevaluate = (m: ModelListItem) =>
  !isLegacyModel(m) && !m.validationOnly && (m.splitCounts?.test ?? 1) > 0;

export function stageText(stage: EvaluationStage | null, busy: string): string {
  return stage === 'waiting' ? M.waiting : stage === 'evaluating' ? M.evaluating : busy;
}

/**
 * 모델의 학습 자료 기록 한 줄: 숫자가 학습 때 고정한 자료의 값이라는 것, 그 뒤 바뀐 사진 수와 그 결과(다음 학습부터 반영),
 * 그리고 `현재 이름표로 다시 평가`와 그 기록. 결과 화면(사용하는 모델)과 모델 목록(펼친 행)이 같은 것을 쓴다.
 */
export function ModelRecord({
  projectId,
  model,
  compact,
}: {
  projectId: string;
  /** 이전 서버(학습 자료 기록을 모르는 서버)는 undefined로 둔다: 아무것도 그리지 않는다 */
  model: ModelListItem;
  /** 모델 목록의 펼친 행: 기록 한 줄 없이 다시 평가와 기록만 */
  compact?: boolean;
}) {
  const person = usePersonName();
  const api = useApi();
  const known = model.manifestDigest !== undefined || model.legacyModel !== undefined;
  const changes = useInputChanges(projectId, known);
  const history = useReevaluations(projectId, model.id, known && canReevaluate(model));
  const run = useReevaluate(projectId, model.id);
  if (!known) return null;
  if (isLegacyModel(model))
    return (
      <div className="model-record">
        <p className="small muted">{M.legacy}</p>
      </div>
    );
  const changed = changes.data?.find((c) => c.modelId === model.id && !c.running)?.count ?? 0;
  const items = history.data ?? [];
  const latest = items[0];
  return (
    <div className="model-record stack-sm">
      {(!compact || changed > 0) && (
        <p className="small muted">
          {compact ? '' : M.frozen}
          {changed > 0 ? `${compact ? '' : ' '}${M.changed(changed)}` : ''}
        </p>
      )}
      {api.evaluations && canReevaluate(model) && (
        <div className="row record-actions">
          <LinkButton
            disabled={run.isPending}
            aria-busy={run.isPending}
            title={M.reevaluateNote}
            onClick={() => run.mutate()}
          >
            {run.isPending ? M.reevaluating : M.reevaluate}
          </LinkButton>
          {run.isPending && (
            <span className="small muted" role="status">
              {stageText(run.stage, '')}
            </span>
          )}
          {run.isSuccess && !run.isPending && (
            <span className="small form-ok" role="status">
              {M.reevaluated}
            </span>
          )}
        </div>
      )}
      {run.error && (
        <FormError>
          {run.error instanceof ApiError ? run.error.message : M.evaluationFailed}
        </FormError>
      )}
      {history.error && <p className="small muted">{M.historyFailed}</p>}
      {latest && (
        <details className="adv record-history">
          <summary>
            {M.history(items.length)}{' '}
            <span className="muted small">
              — {formatUnix(latest.evaluatedAt)} · {summaryOf(latest)}
              {latest.partial ? ` · ${M.partial}` : ''}
            </span>
          </summary>
          <div className="body stack">
            <p className="small muted">{M.reevaluateNote}</p>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">{M.colWhen}</th>
                    <th scope="col">{M.colWho}</th>
                    <th scope="col">{M.colPhotos}</th>
                    <th scope="col">{M.colResult}</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((e) => (
                    <tr key={e.id}>
                      <td>{formatUnix(e.evaluatedAt)}</td>
                      <td>{person(e.evaluatedBy)}</td>
                      <td>
                        {M.photos(e.evaluated, e.originalTotal)}
                        {e.partial && (
                          <>
                            {' '}
                            <Pill tone="warn" title={M.partialNote}>
                              {M.partial}
                            </Pill>
                          </>
                        )}
                        {e.excluded > 0 && (
                          <span className="small muted note-line">
                            {M.excluded(M.exclusionCounts(e.exclusions))}
                          </span>
                        )}
                      </td>
                      <td>{summaryOf(e)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {items.some((e) => e.partial) && <p className="small muted">{M.partialNote}</p>}
          </div>
        </details>
      )}
    </div>
  );
}

function summaryOf(e: Reevaluation): string {
  const m = e.metrics;
  if (!m || !m.total) return M.noneLeft;
  if (m.missed != null) return M.resultInspection(m.missed, m.falseRejects ?? 0, m.review ?? 0);
  return M.resultCorrect(m.correct ?? m.total - (m.wrong ?? 0), m.total);
}
