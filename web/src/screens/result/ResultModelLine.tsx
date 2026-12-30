import { ModelReading } from './ModelReading';
import { Link } from 'react-router-dom';
import { useTrainingCatalogue, type Project } from '../../api';
import { useResultModel } from './useResultModel';
import { useRoutingForecast } from '../../api/routingForecast';
import { region as regionCopy } from '../../messages.region';
import { OperatingPill, operatingStopped } from '../operation/FilesChangedNotice';
import { operatePath } from '../operation/paths';
import { Pill } from '../../components/Tag';
import { modelNumber, numberedModelTitle } from '../../domain/modelNames';
import { operation as M } from '../../messages.operation';
import { record } from '../../messages.record';
import { app, training as T } from '../../messages';
import { PageHeading } from '../../components/PageHeading';
import { ReportButton } from './ReportButton';

/**
 * 결과 화면의 제목 줄: 어느 모델의 결과인가, 그 모델이 운영 중인가, 보고서. 서버의 결과는 운영 모델,
 * 없으면 가장 최근 학습 모델의 것이다. 그 아래 한 줄에 모델이 사진을 보는 크기와 다른 모델로 가는 길을 둔다.
 */
export function ResultTitle({ project, report = true }: { project: Project; report?: boolean }) {
  const { models, items, activeId, usedId: shownId, canCompare } = useResultModel(project);
  const catalogue = useTrainingCatalogue(project.id).data?.models;
  const forecast = useRoutingForecast(project.id, shownId);
  const shown = items.find((i) => i.id === shownId);
  if (!shownId && !models.isLoading) return <PageHeading>{app.steps.result}</PageHeading>;
  const operate = project.access?.actions.includes('operate') ?? true;
  const use = forecast.isError ? undefined : (forecast.data?.modelUse ?? shown?.modelUse);
  const newer =
    !!shown &&
    activeId !== null &&
    items.some(
      (i) =>
        i.id !== activeId &&
        (!i.searchId || i.id === project.latestAutoModelId) &&
        i.createdAt > shown.createdAt,
    );
  return (
    <div className="result-title">
      <PageHeading>
        {shown
          ? numberedModelTitle(shown, catalogue)
          : shownId
            ? T.modelNumber(modelNumber(shownId))
            : app.steps.result}
      </PageHeading>
      {!activeId ? (
        <Pill tone="warn">{M.notOperating}</Pill>
      ) : (
        <OperatingPill stopped={operatingStopped(project)} replace={use?.code === 'not_usable'} />
      )}
      {report && shownId && (
        <ReportButton
          compact
          floating
          projectId={project.id}
          target={{ kind: 'model', modelId: shownId }}
        />
      )}
      <p className="small muted result-model-line" role="note">
        {!shown
          ? models.isLoading
            ? M.modelLoading
            : M.modelMissing
          : activeId
            ? newer
              ? M.resultOf.newer
              : null
            : shownId === project.latestAutoModelId
              ? M.resultOf.autoSelected
              : M.resultOf.latest}{' '}
        {shown && shownId && (
          <ModelReading projectId={project.id} modelId={shownId} task={project.task} />
        )}{' '}
        {shown?.speed && T.speedWord[shown.speed] && (
          <span>학습 강도 {T.speedWord[shown.speed]}. </span>
        )}
        {/* 이전 학습과 비교하려는 사람의 입구: 운영 → 모델의 모델 목록과 비교. 완료 모델이 하나면 할 일을 말한다. */}
        {shown &&
          operate &&
          (canCompare ? (
            <Link
              className="link"
              to={operatePath(project.id, 'model')}
              state={{ compareLatest: newer }}
            >
              {M.compareEntry}
            </Link>
          ) : (
            <span>{items.length < 2 ? M.compareNeedsTwo : M.compareNeedsSameSplit}</span>
          ))}
        {/* 저장된 평가가 이미 판단했으면(평가 통과) 자동 확인의 실패는 모델 목록에만 남긴다: 한 화면이 두 말을 하지 않는다. */}
        {shown?.learningCheckFailed && use?.code !== 'usable' && (
          <span className="warn-text">
            <br />
            {record.learningCheckFailed}
          </span>
        )}
        {!!shown?.testPhotoUses?.length && (
          <span className="warn-text">
            <br />
            {T.holdout.uses(shown.testPhotoUses)}. {T.holdout.afterUse}
          </span>
        )}
      </p>
    </div>
  );
}

/** 검사자와 담당자는 같은 모델 결과와 검사 영역의 차이를 함께 본다. */
export function ResultRegion({
  projectId,
  modelId,
  compact = false,
  awaitingAreaNote = false,
}: {
  compact?: boolean;
  awaitingAreaNote?: boolean;
  projectId: string;
  modelId?: string | null;
}) {
  const { data, isError, isFetching } = useRoutingForecast(projectId, modelId);
  const copy = regionCopy.status;
  // 이미 검사 영역 때문에 보류 중이면 영역을 대조하는 동안에도 안내 문장 자리를 남깁니다.
  if (compact && awaitingAreaNote && (isFetching || isError)) {
    return (
      <div
        className={isError ? 'warn result-region' : 'warn info result-region'}
        role="status"
        data-testid="result-region"
      >
        <p>{isError ? copy.areaFailed : copy.areaChecking}</p>
      </div>
    );
  }
  if (compact && (isFetching || isError)) {
    return (
      <span
        className={isError ? 'small result-area-failed' : 'small muted'}
        role="status"
        data-testid="result-region"
      >
        {isError ? copy.areaFailed : copy.areaChecking}
      </span>
    );
  }
  if (isFetching || isError)
    return (
      <p
        className={isError ? 'warn result-region' : 'small muted result-region'}
        role="note"
        data-testid="result-region"
      >
        {isError ? copy.areaUnknown : copy.areaLoading}
      </p>
    );
  if (!data?.regionMismatch && !data?.regionHold)
    // 확인을 마친 뒤에도 문장의 자리를 비워 두어 아래의 숫자와 단추가 움직이지 않게 합니다.
    return compact && data ? (
      <span className="small result-region-kept" aria-hidden="true">
        {copy.areaChecking}
      </span>
    ) : null;
  return (
    <div
      className={data.regionHold ? 'warn result-region' : 'warn info result-region'}
      role="note"
      data-testid="result-region"
    >
      {!compact && data.regionHold && <b>{copy.hold[data.regionHold]}</b>}
      {data.regionEvaluation && <b>{copy.evaluation(data.regionEvaluation)}</b>}
      <p>
        {data.regionMismatch && !data.regionEvaluation && <>{copy.changed} </>}
        {data.regionMismatch ? copy.originalScores : copy.originalLabels}
      </p>
    </div>
  );
}
