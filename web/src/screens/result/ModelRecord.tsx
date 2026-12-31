import { useNamedModel } from './useResultModel';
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
import { EvaluationMisses } from '../../components/EvaluationMisses';
import { LinkButton } from '../../components/Button';
import { FormError } from '../../components/FormError';
import { Pill } from '../../components/Tag';
import { formatStampSeconds } from '../../domain/format';
import type { LabelChanges } from '../../api/labelRequests';
import { threshold } from '../../messages.evaluation';
import { changes as LC, recorded as RM } from '../../messages.labelRequests';
import { record as M } from '../../messages.record';
import { result as R } from '../../messages';

/** 기록 없는 이전 모델: 서버가 legacyModel이라 했거나 학습 자료 기록(manifestDigest)이 없다. */
export const isLegacyModel = (m: Pick<ModelListItem, 'legacyModel' | 'manifestDigest'>) =>
  m.legacyModel === true || m.manifestDigest === null;

/** 자동 학습으로 고른 모델도 처음에는 검증 전용이었다. 시험 결과가 있으면 선택이 끝난 모델이다. */
export const canReevaluate = (
  m: Pick<
    ModelListItem,
    | 'legacyModel'
    | 'manifestDigest'
    | 'validationOnly'
    | 'metrics'
    | 'splitCounts'
    | 'inputFormatBlocked'
  >,
) =>
  !m.inputFormatBlocked &&
  !isLegacyModel(m) &&
  (!m.validationOnly || (m.metrics.test?.total ?? 0) > 0) &&
  (m.splitCounts?.test ?? 1) > 0;

const evaluatedAt = (e: Reevaluation) =>
  formatStampSeconds(new Date(e.evaluatedAt * 1000).toISOString());

export function stageText(stage: EvaluationStage | null, busy: string): string {
  return stage === 'waiting' ? M.waiting : stage === 'evaluating' ? M.evaluating : busy;
}

/** 결과 머리와 아래 기록에서 같은 모델의 변경 수와 평가 이력을 읽습니다. */
export function useTrainingHistory(projectId: string, model?: ModelListItem) {
  const known = !!model && (model.manifestDigest !== undefined || model.legacyModel !== undefined);
  const changes = useInputChanges(projectId, known);
  const history = useReevaluations(
    projectId,
    model?.id ?? null,
    known && !!model && !isLegacyModel(model),
  );
  const change = known
    ? changes.data?.find((c) => c.modelId === model?.id && !c.running)
    : undefined;
  const changed = change?.count ? change : undefined;
  const items = history.data ?? [];
  return {
    known,
    changed,
    items,
    changesFailed: known && changes.isError,
    failed: history.isError,
    loading: history.isFetching || changes.isFetching,
    retry: () => {
      if (history.isError) void history.refetch();
      if (changes.isError) void changes.refetch();
    },
    latest: history.isError ? undefined : items[0],
  };
}

function ReloadHistory({ history }: { history: ReturnType<typeof useTrainingHistory> }) {
  if (!history.failed && !history.changesFailed) return null;
  return (
    <LinkButton disabled={history.loading} onClick={history.retry}>
      {history.loading ? M.historyLoading : M.retryHistory}
    </LinkButton>
  );
}

const recordTarget = (id: string) => `model-evaluation-${id}`;

export function TrainingHistoryNote({
  model,
  history,
  anomaly,
}: {
  model: Pick<ModelListItem, 'id' | 'manifestDigest' | 'legacyModel'>;
  history: ReturnType<typeof useTrainingHistory>;
  /** 이상 탐지 프로젝트: 기준이 확률이 아니라 이상 점수이다 */
  anomaly?: boolean;
}) {
  const pinned = useNamedModel();
  const { changed, latest, failed, changesFailed } = history;
  if (!history.known || isLegacyModel(model) || (!changed && !latest && !failed && !changesFailed))
    return null;
  return (
    <div id="result-history-note" className="training-history-note small" role="note" tabIndex={-1}>
      {latest ? (
        <>
          <b>
            {M.lastReview} · {evaluatedAt(latest)}
          </b>{' '}
          <span>
            {M.testUse(latest.evaluated, latest.originalTotal)} · {summaryOf(latest, anomaly)}
            {latest.partial ? ` · ${M.partial}` : ''}
          </span>
        </>
      ) : (
        <>
          {!changesFailed && changed && <span>{M.changedSince(changed)}</span>}
          {failed && <span>{M.historyFailed}</span>}
        </>
      )}
      {changesFailed && <span>{M.changesFailed}</span>}
      <ReloadHistory history={history} />
      {!pinned && (latest || (!failed && !changesFailed)) && (
        <a href={`#${recordTarget(model.id)}`} className="link">
          {latest ? M.reviewDetails : M.checkRecord}
        </a>
      )}
    </div>
  );
}

/**
 * 모델의 학습 자료 기록 한 줄: 숫자가 학습 때 고정한 자료의 값이라는 것, 그 뒤 바뀐 사진 수와 그 결과(다음 학습부터 반영),
 * 그리고 `현재 기준으로 다시 평가`와 그 기록. 결과 화면(사용하는 모델)과 모델 목록(펼친 행)이 같은 것을 쓴다.
 */
export function ModelRecord({
  projectId,
  model,
  compact,
  anomaly,
}: {
  projectId: string;
  /** 이상 탐지 프로젝트: 기준이 확률이 아니라 이상 점수이다 */
  anomaly?: boolean;
  /** 이전 서버(학습 자료 기록을 모르는 서버)는 undefined로 둔다: 아무것도 그리지 않는다 */
  model: ModelListItem;
  /** 모델 목록의 펼친 행: 기록 한 줄 없이 다시 평가와 기록만 */
  compact?: boolean;
}) {
  const person = usePersonName(true);
  const api = useApi();
  const history = useTrainingHistory(projectId, model);
  const { known, changed, items, failed, latest, changesFailed } = history;
  const target = compact ? undefined : recordTarget(model.id);
  const run = useReevaluate(projectId, model.id);
  // 결과 화면은 같은 사실을 맨 위에서 알린다
  const unread = compact && !!model.unreadResults?.length && (
    <p className="small warn-text">{R.unreadRow(model.unreadResults)}</p>
  );
  if (!known) return null;
  if (isLegacyModel(model))
    return (
      <div className="model-record">
        {unread}
        <p className="small muted">{M.legacy}</p>
      </div>
    );
  return (
    <div
      className="model-record stack-sm"
      id={!latest ? target : undefined}
      tabIndex={target && !latest ? -1 : undefined}
    >
      {unread}
      {(!compact || changed || changesFailed) && (
        <p className="small muted">
          {compact ? '' : M.frozen}
          {changesFailed
            ? ' ' + M.changesFailed
            : changed
              ? `${compact ? '' : ' '}${M.changed(changed)}`
              : ''}
        </p>
      )}
      {!!model.recordedMissesLeftOut && (
        <p className="small">{RM.leftOut(model.recordedMissesLeftOut)}</p>
      )}
      {model.recordedMissesLeftOut === null && <p className="small muted">{RM.leftOutUnknown}</p>}
      {(failed || changesFailed) && (
        <div className="row small" role="alert">
          {failed && <span>{M.historyFailed}</span>}
          <ReloadHistory history={history} />
        </div>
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
              {run.checking ?? stageText(run.stage, '')}
            </span>
          )}
          {run.isSuccess && !run.isPending && (
            <span className="small form-ok" role="status">
              {run.data && hasFailures(run.data) ? M.unscored : M.reevaluated}
            </span>
          )}
        </div>
      )}
      {run.error && (
        <FormError>
          {run.error instanceof ApiError ? run.error.message : M.evaluationFailed}
        </FormError>
      )}
      {latest && (
        <details className="adv record-history">
          <summary>
            {M.history(items.length)}{' '}
            <span className="muted small">
              — {evaluatedAt(latest)} · {summaryOf(latest, anomaly)}
              {latest.partial ? ` · ${M.partial}` : ''}
            </span>
          </summary>
          <div className="body stack" id={target} tabIndex={target ? -1 : undefined}>
            <p className="small muted">{M.reevaluateNote}</p>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">{M.colWhen}</th>
                    <th scope="col">{M.colWho}</th>
                    <th scope="col">{M.colPhotos}</th>
                    <th scope="col">{LC.column}</th>
                    <th scope="col">{M.colResult}</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((e) => (
                    <tr key={e.id}>
                      <td>{evaluatedAt(e)}</td>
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
                        <RecordedMissLines misses={e.recordedMisses} />
                      </td>
                      <td>
                        <LabelChangeCell changes={e.labelChanges ?? null} />
                      </td>
                      <td>
                        {summaryOf(e, anomaly)}{' '}
                        {!hasFailures(e) && (
                          <EvaluationMisses
                            projectId={projectId}
                            modelId={model.id}
                            evaluationId={e.id}
                            metric={categoryOnly(e) ? 'wrong' : 'missed'}
                            total={categoryOnly(e) ? e.metrics?.wrong : e.metrics?.missed}
                          />
                        )}
                      </td>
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

/** 지금 이름표 대신 놓친 불량 기록으로 채점한 사진 수와 까닭. 뺀 사진이 아니라 센 사진이다. */
export function RecordedMissLines({ misses }: { misses?: Reevaluation['recordedMisses'] }) {
  if (!misses) return <span className="small muted note-line">{RM.notCompared}</span>;
  const by = (reason: string) => misses.photos.filter((p) => p.reason === reason).length;
  const reasons = (['good', 'removed', 'unlabelled', 'moved'] as const).flatMap((reason) => {
    const n = by(reason);
    return n ? [RM.reasons[reason](n)] : [];
  });
  const changed = misses.photos.filter((p) => p.reason).length;
  return (
    <>
      {changed > 0 && (
        <span className="small note-line">
          {RM.title(changed)} ({reasons.join(' · ')})
        </span>
      )}
      {misses.unreadable > 0 && (
        <span className="small note-line">{RM.unreadable(misses.unreadable)}</span>
      )}
      {Boolean(misses.unreadModels) && (
        <span className="small note-line">{RM.unreadModels(misses.unreadModels!)}</span>
      )}
    </>
  );
}

/** 앞선 결과와 달라진 이름표 수와 바꾼 사람. 이 기능 전의 결과에는 기록이 없으므로 0으로 적지 않는다. */
export function LabelChangeCell({ changes }: { changes: LabelChanges | null }) {
  const person = usePersonName(true);
  if (!changes) return <span className="muted">{LC.notRecorded}</span>;
  const name = (who: string | null | undefined) => (who ? person(who) : LC.unknown);
  const lines = [
    ...(changes.toGood ? [LC.toGood(changes.toGood)] : []),
    ...(changes.toDefect ? [LC.toDefect(changes.toDefect)] : []),
    ...changes.people.map((p) =>
      p.confirmedBy
        ? LC.confirmed(name(p.changedBy), name(p.confirmedBy), p.count)
        : LC.direct(name(p.changedBy), p.count),
    ),
    ...(changes.renamed ? [LC.renamed(changes.renamed)] : []),
    ...(changes.returned && changes.since === 'evaluation' ? [LC.returned(changes.returned)] : []),
    ...(changes.openRequests ? [LC.waiting(changes.openRequests)] : []),
  ];
  return (
    <>
      {changes.changed ? LC.count(changes.changed, changes.compared) : LC.none(changes.compared)}
      <span className="small muted note-line">{LC.since[changes.since]}</span>
      {lines.map((line) => (
        <span key={line} className="small note-line">
          {line}
        </span>
      ))}
    </>
  );
}

/** 종류 이름을 맞히는 평가에서는 오분류를 놓친 불량으로 부르지 않습니다. */
function categoryOnly(e: Reevaluation) {
  return e.metrics?.missed == null && e.metrics?.falseRejects == null && e.metrics?.wrong != null;
}

function hasFailures(e: Reevaluation): boolean {
  return Boolean(e.metrics?.failed) || Object.values(e.exclusions).includes('processing_failed');
}

/** 이상 점수는 확률이 아니므로 `anomaly`이면 백분율로 바꾸지 않는다. */
export function summaryOf(e: Reevaluation, anomaly = false): string {
  const limits =
    e.passThreshold == null
      ? ''
      : e.failThreshold == null
        ? ` · 평가 당시 판정 기준 ${threshold(e.passThreshold, anomaly)}`
        : ` · 평가 당시 합격으로 보는 기준 ${threshold(e.passThreshold, anomaly)}` +
          ` · 불합격으로 보는 기준 ${threshold(e.failThreshold, anomaly)}`;
  return countsOf(e) + limits;
}

function countsOf(e: Reevaluation): string {
  if (hasFailures(e)) return M.unscored;
  const m = e.metrics;
  // 장수를 모르는 것과 남은 사진이 없는 것은 다르다 (V27).
  if (e.evaluated === 0 || m?.total === 0) return M.noneLeft;
  if (!m) return M.unknown;
  if (m.missed != null || m.falseRejects != null)
    return M.resultInspection(m.missed, m.falseRejects, m, m.missUnavailable);
  if (m.correct == null && m.wrong == null) return M.unknown;
  const correct = m.correct ?? (m.total == null ? null : m.total - (m.wrong ?? 0));
  return correct === null ? M.unknown : M.resultCorrect(correct, m.total);
}
