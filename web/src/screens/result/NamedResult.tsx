import { PageHeading } from '../../components/PageHeading';
import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ApiError,
  useOperatingModels,
  useProject,
  useResults,
  useResultsChecking,
  type Project,
  type ModelListItem,
} from '../../api';
import { Button } from '../../components/Button';
import { ErrorBlock, PageState } from '../../components/StateMessage';
import { WarningBox } from '../../components/Warning';
import { numberedModelTitle } from '../../domain/modelNames';
import { unreportedTestCount, usableModel } from '../../domain/training';
import { operation as O } from '../../messages.operation';
import { app, result as M, server, train, training } from '../../messages';
import { DesignateDialog } from '../operation/DesignateDialog';
import { OperatingPill, operatingStopped } from '../operation/FilesChangedNotice';
import { AnomalyReview } from './AnomalyReview';
import { SavedEvaluation } from './DeletedModel';
import { HeldResult } from './ModelInputHold';
import { ModelReading } from './ModelReading';
import { EvaluationOrientationNotice } from './EvaluationOrientationNotice';
import { ModelNotices } from './ModelNotices';
import { PatchSummary, PatchTable } from './PatchReview';
import { ResultRegion } from './ResultModelLine';
import { ReviewView } from './ReviewView';
import { SegmentationReview } from './SegmentationReview';
import { NamedModel } from './useResultModel';

function Designate({
  projectId,
  item,
  refresh,
}: {
  projectId: string;
  item: ModelListItem;
  refresh: () => void;
}) {
  const [open, setOpen] = useState(false);
  const origin = useRef<HTMLButtonElement>(null);
  const count = unreportedTestCount(item);
  const name = numberedModelTitle(item);
  return (
    <>
      <Button ref={origin} size="sm" onClick={() => setOpen(true)}>
        {O.designate}
      </Button>
      <DesignateDialog
        origin={origin}
        projectId={projectId}
        modelId={open ? item.id : null}
        modelName={name}
        onClose={() => {
          setOpen(false);
          if (count) refresh();
        }}
      />
    </>
  );
}

export function NamedResult({ projectId, modelId }: { projectId: string; modelId: string }) {
  const project = useProject(projectId, { watchModels: true });
  if (project.isError)
    return (
      <PageState
        title={app.steps.result}
        error={project.error.message}
        onRetry={() => void project.refetch()}
      />
    );
  if (!project.data) return <PageState title={app.steps.result} text={M.loading} />;
  return <Stored project={project.data} modelId={modelId} />;
}

function Stored({ project, modelId }: { project: Project; modelId: string }) {
  const models = useOperatingModels(project, true);
  const results = useResults(project.id, true, modelId);
  const checking = useResultsChecking(project.id);
  const item = models.data?.items.find((m) => m.id === modelId);
  const active = project.activeModelId === modelId;
  const data = results.data;
  const error = results.error;
  const operate = project.access?.actions.includes('operate') ?? true;
  const canDesignate = operate && (project.access?.canDesignate ?? true);
  // 지정이 바뀌어도 본문은 주소에 적힌 모델의 저장 평가다. 운영 근거나 최신 모델을 대신 쓰지 않는다.
  const scoped = {
    ...project,
    activeModelId: null,
    latestModelId: modelId,
    passEvidence: null,
    modelFilesChangedAt: null,
  };
  if (error instanceof ApiError && error.code === 'model_deleted')
    return (
      <section className="screen stack">
        <h1>{M.deletedModel.history}</h1>
        <p>{error.message}</p>
        <SavedEvaluation projectId={project.id} modelId={modelId} />
        {project.activeModelId && (
          <Link className="link" to={`/p/${project.id}/result`}>
            {train.activeResult}
          </Link>
        )}
      </section>
    );
  if (
    data?.inputFormatBlocked ||
    item?.inputFormatBlocked ||
    (error instanceof ApiError && error.code === 'legacy_model_inputs')
  )
    return (
      <HeldResult project={scoped} facts={data?.evaluationFacts} name={data?.modelDisplayName} />
    );
  if (
    (results.isFetching && !results.isFetchedAfterMount) ||
    (models.isFetching && !models.isFetchedAfterMount) ||
    results.isPending
  )
    return (
      <PageState
        title={app.steps.result}
        project={project.name}
        text={checking ? M.checking : M.loading}
      />
    );
  const empty = data?.tally?.total === 0;
  const partial = !!data?.unreadResults?.includes('training');
  const failed = error || !data || item?.filesUnreadable || !item || models.isError;
  return (
    <NamedModel.Provider value={modelId}>
      <div className={partial ? 'result-page is-partial' : 'result-page'}>
        <div className="result-context">
          <div className="row result-title" role="note">
            <PageHeading>{numberedModelTitle(item ?? { id: modelId })}</PageHeading>
            {item?.speed && training.speedWord[item.speed] && (
              <span>학습 강도 {training.speedWord[item.speed]}</span>
            )}
            {active ? (
              <OperatingPill
                stopped={operatingStopped(project)}
                replace={item?.modelUse?.code === 'not_usable'}
              />
            ) : (
              <>운영 모델이 아닙니다.</>
            )}
            {project.activeModelId && (
              <Link className="link" to={`/p/${project.id}/result`}>
                {train.activeResult}
              </Link>
            )}
            {operate && (
              <Link className="link" to={`/p/${project.id}/operate/model`}>
                모델 목록
              </Link>
            )}
            {!failed && !empty && !active && item && usableModel(item) && canDesignate && (
              <Designate projectId={project.id} item={item} refresh={() => void models.refetch()} />
            )}
          </div>
          {!failed && <ModelReading projectId={project.id} modelId={modelId} task={project.task} />}
          {!failed && <ResultRegion compact projectId={project.id} modelId={modelId} />}
        </div>
        {failed ? (
          <ErrorBlock
            message={
              item?.filesUnreadable
                ? M.filesUnreadable
                : error instanceof ApiError
                  ? error.message
                  : (models.error?.message ?? M.loadFailed)
            }
            onRetry={() => {
              void models.refetch();
              void results.refetch();
            }}
          />
        ) : empty ? (
          <section className="screen stack">
            <h2>{server.noEvaluation}</h2>
            <p>
              {operate
                ? '시험이나 검증에 쓸 사진을 추가한 뒤 다시 학습하십시오.'
                : '담당자가 시험이나 검증에 쓸 사진을 추가한 뒤 다시 학습해야 합니다.'}
            </p>
            {operate && (
              <Link className="link" to={`/p/${project.id}/data`}>
                사진과 이름표
              </Link>
            )}
          </section>
        ) : (
          <>
            <ModelNotices project={active ? project : scoped} results={data} />
            {!!data.unreadResults?.length && (
              <WarningBox
                tone="warn"
                title={O.dialog.unreadTitle}
                body={M.unreadResults(data.unreadResults)}
              />
            )}
            {data.evaluationOrientation && (
              <EvaluationOrientationNotice
                projectId={project.id}
                modelId={modelId}
                facts={data.evaluationOrientation}
                readOnly={!operate}
              />
            )}
            {data.patch ? (
              <section className="screen anomaly-review">
                <PatchSummary facts={data.patch} />
                <PatchTable facts={data.patch} />
              </section>
            ) : data.segmentation ? (
              <SegmentationReview
                project={scoped}
                facts={data.segmentation}
                evidence={data.passEvidence}
                partial={partial}
              />
            ) : data.anomaly ? (
              <AnomalyReview project={scoped} facts={data.anomaly} partial={partial} />
            ) : (
              <ReviewView project={scoped} results={data} />
            )}
          </>
        )}
      </div>
    </NamedModel.Provider>
  );
}
