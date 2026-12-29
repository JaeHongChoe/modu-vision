import { PageState } from '../../components/StateMessage';
import { retainedProject } from '../../api/projectFile';
import { useEffect, useRef } from 'react';
import { Link, useParams } from 'react-router-dom';
import { home as H } from '../../messages.home';
import { useQueryClient } from '@tanstack/react-query';
import {
  ApiError,
  refreshInspectionPolicy,
  useMarkStep,
  useModels,
  useProject,
  useResults,
  useResultsChecking,
} from '../../api';
import { app, result as M } from '../../messages';
import { record } from '../../messages.record';
import { operation } from '../../messages.operation';
import { PageHeading } from '../../components/PageHeading';
import { WarningBox } from '../../components/Warning';
import { canTrain } from '../../domain/resumeStep';
import { modelInputBlocked, trainingInProgress } from '../../domain/tasks';
import { DeletedResult, lastDeletedModel } from './DeletedModel';
import { HeldResult } from './ModelInputHold';
import { EvaluationFilesNotice, EvaluationOrientationNotice } from './EvaluationOrientationNotice';
import { usePageTitle } from '../../usePageTitle';
import type { Project } from '../../api';
import { NamedResult } from './NamedResult';
import { AnomalyReview } from './AnomalyReview';
import { PackageScreen } from './PackageScreen';
import { MovedTo } from '../../components/MovedTo';
import { movedFromResult } from '../operation/paths';
import { matchesResultModel } from './useResultModel';
import { ModelNotices } from './ModelNotices';
import { ResultModelLine, ResultRegion } from './ResultModelLine';
import { ResultReports } from './ReportButton';
import { PatchReview } from './PatchReview';
import { ReviewView } from './ReviewView';
import { ImproveEntry } from '../train/ImproveEntry';
import { SegmentationReview } from './SegmentationReview';
import { ReadingResult } from '../reading/ReadingResult';
import { EnhancementResult } from '../enhancement/EnhancementResult';
import { ImpactView } from '../enhancement/ImpactView';

/**
 * 4. 결과 확인 — 학습한 모델을 판단하는 곳: 검증 결과, 비교, 운영 모델 지정.
 * 검사와 운영 모델의 일상 관리는 운영(/operate)에 있고, 이전 주소(/result/inspect 등)는 그쪽으로 넘긴다.
 * 사진 복원은 운영이 없으므로 모델 패키지를 결과 아래(/result/package)에 그대로 둔다.
 */
export function ResultScreen() {
  const { projectId = '', '*': sub = '' } = useParams();
  const project = useProject(projectId);
  const enhancement = project.data?.task === 'enhancement';
  const moved = movedFromResult(projectId, sub);
  if (moved && project.isPending) return <PageState title={app.steps.result} text={M.loading} />;
  if (project.data && moved && !(enhancement && sub === 'package')) return <MovedTo to={moved} />;
  const selected = /^model\/([^/]+)$/.exec(sub)?.[1];
  if (selected && project.data?.task === 'enhancement')
    return <EnhancementResult project={project.data} requestedId={selected} />;
  if (selected && project.data?.task === 'reading')
    return <ReadingResult project={project.data} requestedId={selected} />;
  if (selected && project.isPending) return <PageState title={app.steps.result} text={M.loading} />;
  if (selected)
    return (
      <NamedResult key={projectId + '/' + selected} projectId={projectId} modelId={selected} />
    );
  const deleted = project.data && lastDeletedModel(project.data);
  if (!sub && project.data && deleted && !project.isError) {
    if (project.isFetching && !project.isFetchedAfterMount)
      return <PageState title={app.steps.result} project={project.data?.name} text={M.loading} />;
    return <DeletedResult project={project.data} modelId={deleted} />;
  }
  if (project.data?.task === 'reading') return <ReadingResult project={project.data} />;
  if (project.data && enhancement && sub !== 'package')
    return <EnhancementResult project={project.data} />;
  if (project.data && sub === 'enhancement') return <ImpactView project={project.data} />;
  return (
    <ResultReports key={projectId}>
      <GenericResultScreen />
    </ResultReports>
  );
}

function GenericResultScreen() {
  const { projectId = '', '*': sub = '' } = useParams();
  const project = useProject(projectId);
  const apply = sub === 'package';
  // 모델 패키지는 결과(학습 평가)를 읽지 않는다. 학습 직후가 아니어도 열 수 있어야 한다.
  const results = useResults(projectId, !apply);
  const checking = useResultsChecking(projectId);
  const qc = useQueryClient();
  const models = useModels(projectId, !apply && !!results.data?.selection);
  const markStep = useMarkStep(projectId);
  const marked = useRef<string | null>(null);

  useEffect(() => {
    if (
      apply ||
      !results.isSuccess ||
      !results.isFetchedAfterMount ||
      !project.isSuccess ||
      project.data.id !== projectId ||
      marked.current === projectId
    )
      return;
    marked.current = projectId;
    if (!project.data.reached.includes('result')) markStep.mutate('result');
  }, [
    apply,
    projectId,
    project.data,
    project.isSuccess,
    results.isSuccess,
    results.isFetchedAfterMount,
    markStep,
  ]);

  const missingModel =
    !apply &&
    results.isError &&
    results.error instanceof ApiError &&
    results.error.code === 'model-not-ready';
  const waiting = missingModel && project.isSuccess && trainingInProgress(project.data);
  const { refetch: readProject, dataUpdatedAt } = project;
  const { refetch: readResults } = results;
  useEffect(() => {
    if (!waiting) return;
    // 진행 화면을 따로 열지 않아도 첫 학습이 끝나면 새로 읽는다.
    // 완료 전에는 무거운 평가 자료를 요청하지 않는다.
    const timer = window.setTimeout(async () => {
      const current = await readProject({ cancelRefetch: false });
      if (
        current.isSuccess &&
        !trainingInProgress(current.data) &&
        (current.data.latestModelId || current.data.activeModelId)
      )
        void readResults({ cancelRefetch: false });
    }, 3000);
    return () => window.clearTimeout(timer);
  }, [waiting, dataUpdatedAt, readProject, readResults]);

  if (missingModel && project.isSuccess) return <NoResultYet project={project.data} />;
  if (
    !apply &&
    project.isSuccess &&
    results.error instanceof ApiError &&
    results.error.code === 'legacy_model_inputs'
  )
    return <HeldResult project={project.data} />;

  if ((project.isError && !retainedProject(project)) || (!apply && results.isError))
    return (
      <PageState
        title={app.steps.result}
        project={project.data?.name}
        error={
          project.error instanceof ApiError
            ? project.error.message
            : results.error instanceof ApiError
              ? results.error.message
              : M.loadFailed
        }
        onRetry={() => {
          void project.refetch();
          if (!apply) void results.refetch();
        }}
      />
    );
  // 이전 방문의 모델이나 현장 근거를 이번 결과로 잠깐 표시하지 않는다.
  // 같은 화면에서 판정 기준을 저장하고 다시 읽을 때는 열린 설정과 초점을 그대로 둔다.
  const opening =
    (project.isFetching && !project.isFetchedAfterMount) ||
    (results.isFetching && !results.isFetchedAfterMount);
  if (!project.data || (!apply && (!results.data || opening)))
    return (
      <PageState
        title={app.steps.result}
        project={project.data?.name}
        text={checking ? M.checking : M.loading}
      />
    );

  if (sub === 'package') return <PackageScreen project={project.data} />;
  const data = results.data;
  if (!data)
    return <PageState title={app.steps.result} project={project.data?.name} text={M.loading} />;
  // 처음 읽을 때는 이미 확인한 모델 번호로 평가와 예상량을 먼저 표시합니다.
  // 이전 방문에서 보관한 목록은 새 응답을 받은 뒤에만 이름과 비교에 씁니다.
  if (data.selection && models.data && models.isFetching && !models.isFetchedAfterMount)
    return <PageState title={app.steps.result} project={project.data?.name} text={M.loading} />;
  if (!matchesResultModel(project.data, models.data, data.selection)) {
    if (models.isFetching || results.isFetching || project.isFetching)
      return <PageState title={app.steps.result} project={project.data?.name} text={M.loading} />;
    return (
      <PageState
        title={app.steps.result}
        project={project.data?.name}
        error={M.modelChanged}
        onRetry={() => void refreshInspectionPolicy(qc, projectId)}
      />
    );
  }
  if (data.inputFormatBlocked || modelInputBlocked(project.data))
    return (
      <HeldResult
        project={project.data}
        facts={data.inputFormatBlocked ? data.evaluationFacts : null}
        name={data.modelDisplayName}
      />
    );
  // 학습할 때의 평가를 다 읽지 못하면 아래의 수치와 목록은 읽은 사진만 센 것이다. 성적처럼 보이지 않게 한다.
  const partial = data.unreadResults?.includes('training') ?? false;
  const view = data.patch ? (
    <PatchReview project={project.data} facts={data.patch} />
  ) : data.segmentation ? (
    <SegmentationReview
      project={project.data}
      facts={data.segmentation}
      evidence={data.passEvidence}
      partial={partial}
    />
  ) : data.anomaly ? (
    <AnomalyReview project={project.data} facts={data.anomaly} partial={partial} />
  ) : (
    <ReviewView key="review" project={project.data} results={data} />
  );
  const evaluatedModelId =
    data.selection?.modelId ?? project.data.activeModelId ?? project.data.latestModelId ?? null;
  // 결과 아래 "결과가 만족스럽지 않으면": 고급 학습·화질 개선으로 가는 입구 하나
  return (
    <div
      key={data.selection?.modelId}
      className={partial ? 'result-page is-partial' : 'result-page'}
    >
      {project.data.sample && (
        <p className="quiet-line result-sample">
          {H.sampleGuide.result}
          <Link className="link" to="/">
            {H.sampleGuide.home}
          </Link>
        </p>
      )}
      <ModelNotices project={project.data} results={data} />
      <div className="result-context">
        <ResultModelLine project={project.data} />
        <ResultRegion
          compact
          awaitingAreaNote={(data.passEvidence ?? project.data.passEvidence)?.reason?.startsWith(
            'inspection_region_',
          )}
          projectId={projectId}
          modelId={project.data.activeModelId ?? project.data.latestModelId}
        />
      </div>
      {!!data.unreadResults?.length && (
        <WarningBox
          tone="warn"
          title={operation.dialog.unreadTitle}
          body={M.unreadResults(data.unreadResults)}
        />
      )}
      {data.evaluationOrientation && (
        <EvaluationOrientationNotice
          projectId={projectId}
          modelId={evaluatedModelId}
          facts={data.evaluationOrientation}
        />
      )}
      {!data.currentEvaluation && data.evaluationFiles && (
        <EvaluationFilesNotice
          projectId={projectId}
          modelId={evaluatedModelId}
          facts={data.evaluationFiles}
          reevaluate={!data.evaluationOrientation}
        />
      )}
      {data.currentEvaluation && (
        <p role="status" className="training-history-note" data-testid="current-evaluation">
          <strong>{record.currentEvaluation(data.currentEvaluation)}</strong>
        </p>
      )}
      {(data.currentEvaluation ||
        data.evaluationRequired?.status === 'inputs' ||
        data.evaluationRequired?.status === 'files') && (
        <h2 className="small muted" data-testid="previous-evaluation">
          {record.previousEvaluation(
            data.evaluationRequired?.evaluatedAt ?? data.trainingEvaluatedAt,
          )}
        </h2>
      )}
      {view}
      <div className="result-improve">
        <ImproveEntry project={project.data} />
      </div>
    </div>
  );
}

function NoResultYet({ project }: { project: Project }) {
  usePageTitle(app.steps.result, project.name);
  const text = M.beforeTraining;
  const allowed = canTrain(project);
  const running = allowed && trainingInProgress(project);
  const train = allowed && (running || !!project.lastTraining || !!project.latestSearchId);
  const body = !allowed
    ? text.restricted
    : running
      ? text.running
      : train
        ? text.returnToTraining
        : text.prepare;
  return (
    <section className="screen">
      <PageHeading>{app.steps.result}</PageHeading>
      <div role="status">
        <WarningBox tone="info" title={text.title} body={body}>
          <Link className="btn primary sm" to={`/p/${project.id}/${train ? 'train' : 'data'}`}>
            {running ? text.goToProgress : train ? text.goToTraining : text.goToData}
          </Link>
        </WarningBox>
      </div>
    </section>
  );
}
