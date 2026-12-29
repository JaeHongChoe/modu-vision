import {
  pretrainingBlocks,
  recordedPretraining,
  registrationHelps,
} from '../../domain/denseReading';
import { inspectionNeedsPretrained as memberNeedsPretrained } from '../../messages.weak';
import { useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { isPatchModel, useCanAdminister, useTrainingCatalogue, type Project } from '../../api';
import { Button, LinkButton } from '../../components/Button';
import { Fold } from '../../components/Fold';
import { PretrainedAdminLink, usePretrainedNeedsText } from '../../components/PretrainedPath';
import { DesignateDialog } from '../operation/DesignateDialog';
import {
  FilesChangedNotice,
  OperatingPill,
  operatingStopped,
} from '../operation/FilesChangedNotice';
import { DesignationHistory } from '../operation/DesignationHistory';
import { useResultModel } from './useResultModel';
import { ReportButton, useRequestedReport } from './ReportButton';
import { operatePath } from '../operation/paths';
import { SynthesisRecordView } from './SynthesisRecord';
import { ModelRecord } from './ModelRecord';
import { Pill } from '../../components/Tag';
import { metricLine, recordedSorting } from '../../domain/training';
import { region } from '../../messages.region';
import { modelNumber, modelTitle } from '../../domain/modelNames';
import { ErrorBlock } from '../../components/StateMessage';
import { inspection as I, training as T } from '../../messages';
import { operation as M } from '../../messages.operation';
import { record as RT } from '../../messages.record';
import { applyBar as AB } from '../../messages.review';

const H = M.history;

/**
 * 운영 모델을 알린다. 운영 모델은 사람이 지정한 모델 하나뿐이며 저절로 정해지지 않는다.
 * 지정하지 않았으면 이 화면이 보이는 모델(가장 최근 학습)과 `운영 모델로 지정…`(확인 창)을,
 * 모델이 여럿이면 `모델 목록에서 고르기`(이동만 함)를 따로 보인다.
 */
export function ModelNote({
  project,
  foldedActions,
  record,
  inspectionNotice,
  inspectionState,
  pretrainedBlocked = false,
  readiness,
}: {
  project: Project;
  /** 결과 화면: 숫자가 학습 때 고정한 자료의 값이라는 것과 다시 평가를 함께 보인다 */
  record?: boolean;
  /** 폴더 검사에서는 사용 모델과 주의 사항을 먼저 보이고, 지정과 보고서를 접습니다. */
  inspectionNotice?: ReactNode;
  inspectionState?: 'pending' | 'blocked' | 'ready';
  pretrainedBlocked?: boolean;
  readiness?: {
    lead: string;
    operatingStep?: string;
    caution: boolean;
    /** 이 모델로 검사하지 말아야 한다: 주 행동은 모델 개선이고, 이 모델의 지정 단추는 두지 않는다 */
    forbidden?: boolean;
    action: ReactNode;
    secondary: ReactNode;
  };
  /** 있으면 보고서와 함께 `다른 작업` 접힘 안에 둔다 */
  foldedActions?: ReactNode;
}) {
  const navigate = useNavigate();
  const { models, items, activeId, usedId } = useResultModel(project);
  const requestedReport = useRequestedReport(usedId);
  const catalogue = useTrainingCatalogue(project.id).data?.models;
  const [designating, setDesignating] = useState<string | null>(null);
  const admin = useCanAdminister();
  const sorting = project.classificationMode === 'sorting';
  const used = items.find((i) => i.id === usedId);
  const canOperate = project.access?.canDesignate ?? !project.access;
  // 운영 모델보다 나중에 학습한 모델: 다시 학습해도 운영 모델은 바뀌지 않으므로 따로 알린다
  const newer = activeId
    ? items.find(
        (i) =>
          i.id === project.latestModelId &&
          i.id !== activeId &&
          (used === undefined || i.createdAt > used.createdAt),
      )
    : undefined;
  const usedCause = recordedPretraining(used);
  const newerCause = recordedPretraining(newer);
  const usedAdvice = usePretrainedNeedsText(memberNeedsPretrained, usedCause);
  const newerAdvice = usePretrainedNeedsText(memberNeedsPretrained, newerCause);
  const usedBlocked = pretrainedBlocked || pretrainingBlocks(used);
  const newerBlocked = pretrainingBlocks(newer);
  const inspection = inspectionNotice !== undefined;
  const stopped = operatingStopped(project);
  // 검사할 수 없는 모델은 지정도 서버가 거절한다. 단추를 두지 않고 그 이유를 말한다.
  const usedRefusal = used?.inspectionRefusal?.message;
  const newerRefusal = newer?.inspectionRefusal?.message;
  if (models.isLoading) return <>{inspectionNotice}</>;
  if (models.isError)
    return (
      <>
        {inspectionNotice}
        <ErrorBlock message={T.modelsFailed} onRetry={() => void models.refetch()} />
      </>
    );
  if (!usedId)
    return (
      <>
        <p className="model-note small muted" role="status">
          {M.noneTrained}
        </p>
        {inspectionNotice}
      </>
    );
  const usedName = used ? modelTitle(used, catalogue) : T.modelByNumber(modelNumber(usedId));
  const list = items.length > 1 && canOperate && (
    <LinkButton onClick={() => navigate(operatePath(project.id, 'model'))}>{M.goToList}</LinkButton>
  );
  const target = activeId ? newer : used;
  const blocked = activeId ? newerBlocked : usedBlocked;
  const targetCause = activeId ? newerCause : usedCause;
  const canRegister = registrationHelps(targetCause);
  const otherChoice = items.some(
    (i) => i.id !== target?.id && !i.inputFormatBlocked && !pretrainingBlocks(i),
  );
  const canOffer = !activeId || newer !== undefined;
  const forbidden = readiness?.forbidden ?? false;
  const refusal = activeId ? newerRefusal : usedRefusal;
  const spatial = project.task === 'location' || project.task === 'segmentation';
  const refused = !!refusal || (!activeId && spatial && forbidden);
  const canStart = canOffer && canOperate && !blocked && !refused;
  // 아직 운영 모델이 없으면 첫 검사(놓친 불량이 있으면 모델 개선)를 지정 단추보다 먼저 보인다.
  // 폴더 검사는 지정 없이 할 수 있고 그 합격 후보는 재검으로 남는다.
  // 운영 모델이 있고 새 모델을 권할 때는 접어 둔다: 그때 폴더 검사는 새 모델이 아니라 운영 모델로 돈다.
  const actionFirst = canStart && !forbidden && !activeId;
  // 승인된 사전 학습 파일 없이 학습해 운영 모델로 지정할 수 없는 모델: 평가 숫자가 좋아도 이 줄은 폴더 검사를 권하지 않는다.
  // "운영 검사에 사용할 수 없습니다" 바로 아래에 검사 시작 단추가 놓이지 않게, 관리자에게 갈 곳(파일 등록)만 둔다.
  const unusable = canOffer && blocked;
  // 사전 학습 파일 없이 만든 모델의 안전 문장은 검사 금지 안내보다 앞선다
  const verdict =
    forbidden && readiness && !blocked
      ? readiness.lead
      : !canOffer
        ? AB.already(readiness?.caution ? readiness.lead : null)
        : blocked
          ? activeId
            ? newerAdvice
            : usedAdvice
          : !canOperate
            ? M.designationLimited
            : refusal
              ? refusal
              : newer
                ? AB.newerDesignation
                : readiness?.caution
                  ? sorting
                    ? readiness.lead
                    : AB.checkBeforeDesignation(readiness.lead)
                  : AB.canDesignate;
  const wasSorting = newer && recordedSorting(newer);
  const unknownMisses =
    newer &&
    !wasSorting &&
    (!!newer.unreadResults?.length ||
      newer.validationOnly ||
      ![newer.metrics.test, newer.metrics.val].some((metric) => metric?.missed != null) ||
      [newer.metrics.test, newer.metrics.val].some((metric) => metric && metric.missed == null));
  const newerMissed =
    newer &&
    (newer.evaluationRequired ||
      [newer.metrics.test, newer.metrics.val].some(
        (metric) =>
          metric &&
          [metric.missed, metric.misclassifiedDefects, metric.missedLocations].some(
            (n) => n != null && n > 0,
          ),
      ));
  const identity = (
    <>
      {usedName}
      <span className="muted"> · {T.modelNumber(modelNumber(usedId))}</span>
    </>
  );
  const details = (
    <>
      {activeId ? (
        <div className={readiness || inspection ? 'small stack' : 'model-note small stack'}>
          {!inspection ? (
            <p role="status">
              <b>{M.label}</b> {identity} <OperatingPill stopped={stopped} /> {!newer && list}
            </p>
          ) : (
            !newer && list
          )}
          {!inspection && usedBlocked && !pretrainedBlocked && <p className="warn">{usedAdvice}</p>}
          {newer && (
            <>
              <p>
                {M.newer} {modelTitle(newer, catalogue)}
                <span className="muted"> · {T.modelNumber(modelNumber(newer.id))}</span>{' '}
                {!readiness && canOperate && !newerBlocked && !newerRefusal && (
                  <Button size="sm" onClick={() => setDesignating(newer.id)}>
                    {M.designate}
                  </Button>
                )}{' '}
                {list}
              </p>
              {!canOperate && <p>{M.designationLimited}</p>}
              <p className="muted">{newerBlocked ? newerAdvice : (newerRefusal ?? M.newerNote)}</p>
            </>
          )}
        </div>
      ) : (
        <div className={readiness || inspection ? 'small stack' : 'model-note small stack'}>
          {!inspection && (
            <p role="status">
              <b>{M.label}</b> <Pill tone="warn">{M.none}</Pill>
            </p>
          )}
          <p>
            {!inspection && (
              <>
                {M.showing} {identity} ·{' '}
              </>
            )}
            {usedId === project.latestAutoModelId ? M.autoSelected : M.latest}{' '}
            {!readiness && canOperate && !usedBlocked && !usedRefusal && (
              <Button size="sm" onClick={() => setDesignating(usedId)}>
                {M.designate}
              </Button>
            )}{' '}
            {list}
          </p>
          {!canOperate && <p>{M.designationLimited}</p>}
          {!pretrainedBlocked && !(inspection && usedBlocked) && (
            <p className="muted">
              {usedBlocked
                ? usedAdvice
                : (usedRefusal ?? (sorting ? M.sorting.noOperating : M.noneNote))}
            </p>
          )}
        </div>
      )}
      {record && used && (
        <ModelRecord projectId={project.id} model={used} anomaly={project.task === 'anomaly'} />
      )}
      {record && (
        <Fold summary={H.show}>
          <DesignationHistory projectId={project.id} canDesignate={canOperate} headingLevel={3} />
        </Fold>
      )}
      {used?.trainingOptions?.synthesis != null && (
        <SynthesisRecordView
          patch={isPatchModel(used.model)}
          projectId={project.id}
          modelId={usedId}
        />
      )}
      {foldedActions !== undefined ? (
        <details className="adv other-actions" open={requestedReport || undefined}>
          <summary>{AB.otherActions}</summary>
          <div className="body stack">
            <ReportButton projectId={project.id} target={{ kind: 'model', modelId: usedId }} />
            <div className="row">{foldedActions}</div>
          </div>
        </details>
      ) : (
        <ReportButton projectId={project.id} target={{ kind: 'model', modelId: usedId }} />
      )}
    </>
  );
  return (
    <>
      {!record && <FilesChangedNotice project={project} />}
      {readiness ? (
        <div className="model-note stack">
          {newer && canOperate && (
            <div className="designation-candidate" data-testid="designation-candidate">
              <b>
                {AB.candidate} · {modelTitle(newer, catalogue)}
              </b>{' '}
              <span className="small muted">· {T.modelNumber(modelNumber(newer.id))}</span>
              <div className={newerMissed ? 'small candidate-risk' : 'small muted'}>
                {wasSorting ? T.metricSorting : region.status.originalMiss} ·{' '}
                {(['test', 'val'] as const)
                  .map((split) => {
                    const metric = newer.metrics[split];
                    return wasSorting ||
                      sorting ||
                      metric?.missed != null ||
                      metric?.missedLocations
                      ? metricLine(split, metric)
                      : null;
                  })
                  .filter(Boolean)
                  .join(' · ') ||
                  (newer.evaluationRequired
                    ? RT.reevaluateFirst(newer.evaluationRequired)
                    : wasSorting
                      ? T.metricSortingUnknown
                      : T.metricUnmeasured)}
              </div>
            </div>
          )}
          <p
            className={readiness.caution || (canOffer && !canStart) ? 'use-verdict bad' : undefined}
            role="status"
          >
            {(!newer && readiness.operatingStep) || verdict}
          </p>
          {unusable && !forbidden ? (
            targetCause === 'approval_missing' && canOperate ? (
              <div className="row">
                <Button
                  variant="primary"
                  onClick={() =>
                    navigate(
                      otherChoice ? operatePath(project.id, 'model') : `/p/${project.id}/train`,
                    )
                  }
                >
                  {otherChoice ? M.goToList : I.toTrain}
                </Button>
              </div>
            ) : (
              admin &&
              canRegister && (
                <div className="row">
                  <PretrainedAdminLink button />
                </div>
              )
            )
          ) : (
            <div className="row">
              {actionFirst && readiness.action}
              {canStart && !forbidden ? (
                <Button
                  size={actionFirst ? 'big' : undefined}
                  variant={
                    actionFirst || readiness.caution || newerMissed || unknownMisses
                      ? 'default'
                      : 'primary'
                  }
                  onClick={() => setDesignating(target?.id ?? usedId)}
                >
                  {M.designate}
                </Button>
              ) : (
                readiness.action
              )}
              {!newer && readiness.operatingStep && readiness.secondary}
            </div>
          )}
          <Fold summary={AB.details} open={requestedReport || undefined}>
            {details}
            <div className="row">
              {canStart && !forbidden && !actionFirst && readiness.action}
              {canStart && forbidden && (
                <Button size="sm" onClick={() => setDesignating(target?.id ?? usedId)}>
                  {M.designate}
                </Button>
              )}
              {!unusable && (newer || !readiness.operatingStep) && readiness.secondary}
            </div>
          </Fold>
        </div>
      ) : inspection ? (
        <div className="model-note small stack">
          <p role="status">
            {identity}{' '}
            {inspectionState === 'pending' ? (
              <Pill>{I.gateCheckingTag}</Pill>
            ) : inspectionState === 'blocked' ? (
              <Pill tone="warn">{I.gateBlockedTag}</Pill>
            ) : activeId ? (
              <OperatingPill stopped={stopped} />
            ) : (
              <Pill tone="warn">{M.none}</Pill>
            )}
          </p>
          {usedBlocked && <p className="warn">{usedAdvice}</p>}
          {inspectionNotice}
          <Fold
            summary={
              canOperate && (canOffer || list) ? M.manageForInspection : M.reportForInspection
            }
          >
            <div className="stack">{details}</div>
          </Fold>
        </div>
      ) : (
        details
      )}
      {canOperate && (
        <DesignateDialog
          projectId={project.id}
          modelId={designating}
          modelName={designating === newer?.id ? modelTitle(newer, catalogue) : usedName}
          onClose={() => setDesignating(null)}
        />
      )}
    </>
  );
}
