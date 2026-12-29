import { useState } from 'react';
import { ApiError, useProject, useDesignations, type DesignationEntry } from '../../api';
import { differentNormalRole, type ApprovalBasis } from '../../api/designation';
import type { TaskKind } from '../../api/types';
import { thresholdPercent } from '../../domain/thresholdText';
import { ErrorBlock } from '../../components/StateMessage';
import { Button } from '../../components/Button';
import { Pill } from '../../components/Tag';
import { formatDateTime, formatStampSeconds } from '../../domain/format';
import { operation as M, overview } from '../../messages.operation';
import { inspection as I, training as T } from '../../messages';
import { modelNumber, numberedModelTitle, recordedModelName } from '../../domain/modelNames';
import { separateErrors } from '../../domain/training';
import { usePersonName } from '../TeamSession';
import { DesignateDialog } from './DesignateDialog';
import { HistoryItem as CalibrationHistoryItem } from './CalibrationPanel';
import { calibration as C } from '../../messages.calibration';

/**
 * 운영 모델 지정 이력 표. 프로젝트의 모든 역할(검사자 포함)이 본다.
 * `canDesignate`이면 직전 모델로 되돌리는 단추를 보인다. 되돌리기도 같은 확인 창과 같은 기록을 거친다.
 */
export function DesignationHistory(props: HistoryProps) {
  return useDesignationHistory(props).section;
}

interface HistoryProps {
  projectId: string;
  canDesignate: boolean;
  headingLevel?: 2 | 3;
}

/** 목록과 이력에서 같은 대상을 같은 확인 창으로 연다. */
export function useDesignationHistory({ projectId, canDesignate, headingLevel = 2 }: HistoryProps) {
  const history = useDesignations(projectId);
  const task = useProject(projectId).data?.task;
  const classification = task === 'goodbad' || task === 'kinds';
  const displayName = usePersonName(true);
  const person = (actor: string | null | undefined) =>
    actor === 'process-token' ? M.history.localOperator : displayName(actor);
  const [rollback, setRollback] = useState<string | null>(null);
  const Heading = headingLevel === 2 ? 'h2' : 'h3';
  const items = history.data?.items ?? [];
  const previous = history.data?.previousModelId ?? null;
  const previousName = items.find((e) => e.modelId === previous)?.modelDisplayName ?? undefined;
  const back =
    canDesignate && previous ? (
      <Button size="sm" onClick={() => setRollback(previous)}>
        {M.rollback}
      </Button>
    ) : null;
  const section = (
    <section className="stack" aria-labelledby={`designations-${projectId}`}>
      <Heading id={`designations-${projectId}`} className={headingLevel === 3 ? 'h4' : undefined}>
        {M.history.title}
      </Heading>
      <p className="small muted">{M.history.lead}</p>
      {history.isLoading && (
        <p className="small muted" role="status">
          {M.history.loading}
        </p>
      )}
      {history.isError && (
        <ErrorBlock
          message={history.error instanceof ApiError ? history.error.message : M.history.failed}
          onRetry={() => void history.refetch()}
        />
      )}
      {history.data && items.length === 0 && <p className="small muted">{M.history.empty}</p>}
      {items.length > 0 && (
        <div className="table-scroll">
          <table className="data-table designation-history">
            <caption className="sr">{M.history.caption}</caption>
            <thead>
              <tr>
                <th scope="col">{M.history.colAt}</th>
                <th scope="col">{M.history.colActor}</th>
                <th scope="col">{M.history.colModel}</th>
                <th scope="col">{M.history.colReason}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((e) => (
                <Row key={e.id} entry={e} person={person} classification={classification} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!!history.data?.passCriterionHistory?.length && (
        <section className="stack" aria-labelledby={`criteria-${projectId}`}>
          <h3 className="h4" id={`criteria-${projectId}`}>
            {M.history.criteriaTitle}
          </h3>
          <ul className="stack calibration-history">
            {[...history.data.passCriterionHistory].reverse().map((record) => (
              <li key={record.at}>
                {formatStampSeconds(record.at)} ·{' '}
                {record.origin === 'upgrade'
                  ? M.history.upgrade
                  : record.viaAssistant === true
                    ? I.viaAssistant(person(record.actor))
                    : person(record.actor)}{' '}
                ·{' '}
                {record.modelId
                  ? numberedModelTitle({
                      id: record.modelId,
                      displayName: items.find((item) => item.modelId === record.modelId)
                        ?.modelDisplayName,
                    })
                  : M.history.beforeDesignation}
                {record.minimumDefects != null && record.previousMinimumDefects != null && (
                  <>
                    {' '}
                    ·{' '}
                    {M.history.minimumChanged(record.previousMinimumDefects, record.minimumDefects)}
                  </>
                )}
                {record.allowException != null && (
                  <>
                    {' '}
                    ·{' '}
                    <strong>
                      {record.allowException
                        ? record.scope === 'stored_evaluation'
                          ? M.history.storedOnly
                          : M.history.allowed
                        : M.history.withdrawn}
                    </strong>
                  </>
                )}
                <p className="small">{record.reason}</p>
                {record.allowException &&
                  (record.approvalBasis ? (
                    <Basis basis={record.approvalBasis} task={task} />
                  ) : (
                    <p className="small muted">{M.history.oldApproval}</p>
                  ))}
              </li>
            ))}
          </ul>
        </section>
      )}
      {!!history.data?.calibrationHistory?.length && (
        <section className="stack" aria-labelledby={`calibrations-${projectId}`}>
          <h3 id={`calibrations-${projectId}`} className="h4">
            {C.historyTitle}
          </h3>
          <ul className="stack calibration-history">
            {history.data.calibrationHistory.map((entry) => (
              <CalibrationHistoryItem key={entry.id} entry={entry} person={person} />
            ))}
          </ul>
        </section>
      )}
      {items.some((e) => e.origin === 'migration') && (
        <p className="small muted">{M.history.migrationNote}</p>
      )}
      {back && <div>{back}</div>}
      {canDesignate && (
        <DesignateDialog
          projectId={projectId}
          modelId={rollback}
          modelName={previousName}
          onClose={() => setRollback(null)}
        />
      )}
    </section>
  );
  return {
    section,
    back,
    previous,
    active: history.data?.activeModelId,
    loading: history.isLoading,
  };
}

function Basis({ basis, task }: { basis: ApprovalBasis; task?: TaskKind }) {
  const {
    minimumDefects,
    reviewThreshold,
    missRateTarget,
    regionRevision,
    facts,
    regionEvaluation,
    fieldDefects,
    fieldMissed,
  } = basis;
  const history = M.history;
  const copy = overview.passCriterion;
  return (
    <p className="small muted">
      {history.basis(minimumDefects, thresholdPercent(missRateTarget))}
      {task && (
        <>
          {' '}
          ·{' '}
          {reviewThreshold == null
            ? history.noCutoff
            : history.cutoff(
                task === 'segmentation' || task === 'location',
                task === 'anomaly' ? String(reviewThreshold) : thresholdPercent(reviewThreshold),
              )}
        </>
      )}
      {regionRevision > 0 && <> · {history.regionRevision(regionRevision)}</>}
      <br />
      {facts ? (
        <>
          {separateErrors(facts.misclassifiedDefects, facts.missed) !== null && (
            <>{M.dialog.wrongGoodCount(facts.misclassifiedDefects!)} · </>
          )}
          {history.approvedPhotos(facts.split, facts.defects, facts.missed)}
          {facts.missedLocations != null && copy.located(facts.missedLocations)}
        </>
      ) : regionEvaluation ? (
        history.reevaluated(regionEvaluation.evaluated, regionEvaluation.missed)
      ) : (
        copy.unmeasured
      )}
      {fieldDefects != null && fieldMissed != null && (
        <> · {history.approvedField(fieldDefects, fieldMissed)}</>
      )}
    </p>
  );
}

function Row({
  entry: e,
  person,
  classification,
}: {
  entry: DesignationEntry;
  classification: boolean;
  person: (u: string | null | undefined) => string;
}) {
  const sorting = e.classificationMode === 'sorting';
  const roleChanged = differentNormalRole(e.training);
  const trained = e.training?.evaluation;
  const validationMissed = e.training?.validationMissed;
  const threshold = e.training?.passThreshold;
  const unknownMode = classification && !e.classificationMode && !e.validation;
  const criterion = e.passCriterion && (
    <div>
      {overview.passCriterion[e.passCriterion.rule]}
      {e.passCriterion.reason && ` · ${e.passCriterion.reason}`}
    </div>
  );
  return (
    <tr>
      <td className="small">{formatDateTime(e.at)}</td>
      <td className="small">
        {e.actor === 'server'
          ? M.history.server
          : e.viaAssistant === true
            ? I.viaAssistant(person(e.actor))
            : person(e.actor)}
      </td>
      <th scope="row">
        {recordedModelName(e.modelDisplayName, e.modelId)}
        <span className="small muted"> · {T.modelNumber(modelNumber(e.modelId))}</span>
      </th>
      <td className="small">
        <span className="note-line">{e.reason ?? M.history.noReason}</span>
        <details className="adv">
          <summary>{M.history.colMore}</summary>
          <dl className="body facts-list">
            <div className="contents">
              <dt>{M.history.colKind}</dt>
              <dd>
                <Pill tone={e.origin === 'rollback' ? 'warn' : undefined}>
                  {M.history.origin[e.origin]}
                </Pill>
              </dd>
            </div>
            <div className="contents">
              <dt>{M.history.colPrevious}</dt>
              <dd>
                {e.previousModelId ? (
                  <>
                    {recordedModelName(e.previousModelDisplayName, e.previousModelId)}
                    <span className="muted">
                      {' '}
                      · {T.modelNumber(modelNumber(e.previousModelId))}
                    </span>
                  </>
                ) : (
                  M.history.none
                )}
              </dd>
            </div>
            <div className="contents">
              <dt>{M.history.colValidation}</dt>
              <dd>
                {roleChanged && (
                  <>
                    <div>
                      {M.dialog.roleThen} · {M.dialog.normal(e.training?.normal ?? [])}
                    </div>
                    <div>
                      {separateErrors(trained?.misclassifiedDefects, trained?.missed) !== null && (
                        <>{M.dialog.wrongGoodCount(trained!.misclassifiedDefects!)} · </>
                      )}
                      {trained
                        ? M.dialog.splitMissed(trained.split, trained.missed)
                        : M.history.noFacts}
                    </div>
                  </>
                )}
                {threshold != null && <div>{M.dialog.passCutoff(thresholdPercent(threshold))}</div>}
                {validationMissed != null && trained?.split !== 'val' && (
                  <div>
                    {separateErrors(
                      e.training?.validationMisclassifiedDefects,
                      validationMissed,
                    ) !== null && (
                      <>{M.dialog.wrongGoodCount(e.training!.validationMisclassifiedDefects!)} · </>
                    )}
                    {M.dialog.splitMissed('val', validationMissed)}
                  </div>
                )}
                {roleChanged && (
                  <div>
                    {M.dialog.roleDesignation} ·{' '}
                    {M.dialog.normal(e.training?.designationNormal ?? [])}
                  </div>
                )}
                {sorting
                  ? M.sorting.title
                  : e.validation && e.validation.defects > 0
                    ? M.history.facts(e.validation)
                    : M.history.noFacts}
                {unknownMode && <div className="muted">{M.history.modeMissing}</div>}
                {criterion &&
                  !sorting &&
                  (unknownMode ? (
                    <details>
                      <summary>{M.history.recordedSetting}</summary>
                      {criterion}
                    </details>
                  ) : (
                    criterion
                  ))}
                {e.candidateField && <div>{M.dialog.fieldResult(e.candidateField)}</div>}
                {e.warning && (
                  <>
                    {' '}
                    <Pill tone="warn">{M.history.warned}</Pill>
                  </>
                )}
              </dd>
            </div>
          </dl>
        </details>
      </td>
    </tr>
  );
}
