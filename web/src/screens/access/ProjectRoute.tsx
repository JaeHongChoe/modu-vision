import { decisionLimits, inspectionBlock, pretrainedForbids } from '../../domain/nextStep';
import { decisionVerdict } from '../../domain/resultDecision';
import { isUnknownOutcome } from '../../api/unknownOutcome';
import { retainedProject } from '../../api/projectFile';
import { Fold } from '../../components/Fold';
import { DeletedRun } from '../inspection/RunLifecycle';
import { PhotoGallery } from './PhotoGallery';
import { TrainingTimeNote } from './TrainingTimeNote';
import { standingHolds } from '../../messages.evidence';
import { region } from '../../messages.region';
import { useRoutingForecast } from '../../api/routingForecast';
import { permission } from '../../messages.access';
import { ReportButton, ResultReports } from '../result/ReportButton';
import { usePersonName } from '../TeamSession';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ReviewAssignment } from './ReviewAssignment';
import { AskedPhotoGuard } from './AskedPhotoGuard';
import { ExpertSlot, type EditorPhoto, type ExpertHost, type RemovedMarksSeen } from './ExpertSlot';
import { SecondLabel } from './SecondLabel';
import { SecondInspectionCheck, isInspectionCheck } from './SecondInspectionCheck';
import { secondCheck as SC } from '../../messages.inspect';
import type { QueueItem } from '../../api/projectAccess';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, Navigate, useNavigate, useLocation, useParams } from 'react-router-dom';
import {
  ApiError,
  isOpenRun,
  refreshInspectionPolicy,
  type Results,
  useApi,
  useProject,
  useDataset,
  useResults,
  useResultsChecking,
  useInspections,
  useUnreadableInspections,
  useInspectionRecord,
  useInspectionPhotoView,
  useInspectionViewUrl,
  useInspectionUrls,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { RejectElsewhere } from '../inspection/HeldElsewhere';
import { RecordedVerdict } from '../../components/RecordedVerdict';
import { PageHead, PageHeading } from '../../components/PageHeading';
import { ErrorBlock, LoadingBlock, PageState } from '../../components/StateMessage';
import { TrainingStatusUnknown } from '../../components/TrainingNotices';
import { storageWarning } from '../../api/errors';
import { LineReview } from '../inspection/LineReview';
import { ReviewClaim } from '../inspection/ReviewClaim';
import { CarryMarker } from '../inspection/CarryPanel';
import { AppliedRegion, ReviewedRegion } from '../inspection/InspectionRegionNotice';
import { WatchHistory } from '../inspection/WatchHistory';
import { LinkedReadNotice, RunReadError, RunReadNotice } from '../inspection/RunReadError';
import { Unsaved, useUnsavedDecisions } from '../inspection/unsaved';
import { UnsavedNotice } from '../inspection/UnsavedNotice';
import { keepsPage, missingRun } from '../inspection/keepRead';
import { Segmented } from '../../components/Segmented';
import { RowReason, RowThumb } from '../inspection/RowParts';
import { RunStatus } from '../inspection/RunStatus';
import { useReception } from '../inspection/useReception';
import { RunsTable } from '../inspection/RunsTable';
import { SecondCheckNotice } from '../inspection/SecondCheckNotice';
import { ReviewMode, ReviewImage } from '../inspection/ReviewMode';
import { CheckRejects, CopyAway } from '../inspection/ReviewNext';
import {
  WithdrawalMark,
  WithdrawalWait,
  WithdrawalWarnings,
} from '../inspection/WithdrawalWarnings';
import { reviewNext as RN } from '../../messages.reviewnext';
import { stageNav } from '../../messages.workscreen';
import { shortcutKey } from '../../domain/reviewKeys';
import { useFitHeight } from '../data/useFitHeight';
import { DisplacedRejectNotice, WaitingNotice } from '../operation/RecordNotices';
import { RunRejectNotice } from '../operation/RejectSafetyNotice';
import { useReviewRows } from '../inspection/useRunRows';
import { useReviewEntry, useReviewReturn } from '../inspection/useReviewEntry';
import { entryReady, useStartWait } from '../inspection/useStartWait';
import { formatRunName, formatShortId } from '../../domain/format';
import { modelOpinion } from '../../domain/reviewOpinion';
import { watchHistory } from '../../messages.inspect';
import { reviewFlow, runStart as RS } from '../../messages.review';
import {
  commonReason,
  decisionStatus,
  heldPassCount,
  asksReview,
  isPending,
  isAuditSample,
  type RowFilter,
  reviewReason,
  saysHold,
  runReviewLead,
  rowVerdict,
  saidDecision,
  sameVerdict,
  watchPeriods,
} from '../../domain/inspection';
import { OperationState } from '../operation/OperationState';
import { MovedTo } from '../../components/MovedTo';
import { movedFromResult, operatePath } from '../operation/paths';
import { matchesResultModel, useResultModel } from '../result/useResultModel';
import { ModelNotices } from '../result/ModelNotices';
import { ResultRegion, ResultTitle } from '../result/ResultModelLine';
import { modelInputBlocked } from '../../domain/tasks';
import { DeletedResult, lastDeletedModel } from '../result/DeletedModel';
import { HeldResult } from '../result/ModelInputHold';
import { ReadOnlyAnomaly } from '../result/AnomalyReview';
import { PatchSummary, PatchTable } from '../result/PatchReview';
import { countedAt } from '../../domain/segmentation';
import { SegmentationSummary } from '../result/SegmentationReview';
import { PassEvidencePanel } from '../result/PassEvidence';
import { DecisionStrip } from '../result/DecisionStrip';
import { EvaluationOrientationNotice } from '../result/EvaluationOrientationNotice';
import { ReviewEstimate } from '../result/RoutingForecast';
import type { InspectionRun } from '../../api';
import type { InspectionRow } from '../../api/inspection';
import { PassNote } from '../../components/ReleaseNote';
import { Card } from '../../components/Card';
import { InspectionHistoryWarning } from '../inspection/InspectionHistoryWarning';
import { Tag } from '../../components/Tag';
import { VerdictBadge } from '../../components/VerdictBadge';
import { app, common, inspection, result } from '../../messages';
import { operation } from '../../messages.operation';
import { record } from '../../messages.record';
import { limited as L, roles, type RoleKey } from '../../messages.access';
import { resultList } from '../../messages.sfRun';
import './inspector-results.css';

export function ProjectRoute({ children }: { children: ReactNode }) {
  const { key, state, pathname } = useLocation();
  const { projectId = '' } = useParams();
  const item = (state as { assignment?: QueueItem } | null)?.assignment;
  const [readyFor, setReadyFor] = useState<string | null>(null);
  const [host, attach] = useState<ExpertHost | null>(null);
  const [editorPhoto, report] = useState<EditorPhoto | null>(null);
  const [marks, reportMarks] = useState<RemovedMarksSeen | null>(null);
  const slot =
    (item?.kind === 'expert' ||
      item?.kind === 'correction' ||
      (item?.kind === 'photo' && item.rejection)) &&
    item.photoId
      ? { kind: item.kind, photoId: item.photoId, attach, report, reportMarks }
      : null;
  return (
    <ExpertSlot.Provider value={slot}>
      <ReviewAssignment
        key={key}
        labelReady={readyFor === key}
        expertHost={slot ? host : null}
        editorPhoto={slot ? editorPhoto : null}
        marks={slot ? marks : null}
      />
      <AskedPhotoGuard projectId={projectId}>
        {pathname.includes('/operate/inspect/') ? (
          <DecisionPage key={pathname}>
            <WorkingPage onLabelReady={setReadyFor}>{children}</WorkingPage>
          </DecisionPage>
        ) : (
          <WorkingPage onLabelReady={setReadyFor}>{children}</WorkingPage>
        )}
      </AskedPhotoGuard>
    </ExpertSlot.Provider>
  );
}
function DecisionPage({ children }: { children: ReactNode }) {
  const value = useUnsavedDecisions();
  return <Unsaved.Provider value={value}>{children}</Unsaved.Provider>;
}
function WorkingPage({
  children,
  onLabelReady,
}: {
  children: ReactNode;
  onLabelReady: (key: string | null) => void;
}) {
  const { projectId: id = '' } = useParams();
  const location = useLocation();
  const path = location.pathname.split('/').slice(3);
  const training = path[0] === 'train' && !path[1];
  const p = useProject(id, { retryStorageWarning: training });
  const assignment = location.state as {
    review?: boolean;
    photoId?: string;
    assignment?: QueueItem;
  } | null;
  const labelQuality = Boolean(useApi().labelQuality);
  const keptRun = path[1] === 'inspect' && path[2] && !['watch', 'line'].includes(path[2]);
  // Keep the upload owner mounted while the data page shows its retry button.
  const keepData = path[0] === 'data' && p.data && isUnknownOutcome(p.error);
  if (p.error && !keepData && !retainedProject(p) && !(keptRun && p.data && keepsPage(p.error))) {
    const warning = training && storageWarning(p.error);
    if (!warning)
      return (
        <RouteState
          projectId={id}
          path={path}
          error={p.error.message}
          onRetry={missingRun(p.error) ? undefined : () => void p.refetch()}
        />
      );
    // 진행 중인 작업은 프로젝트를 다시 읽을 때도 조회합니다. 먼저 연 학습 화면은
    // 아래 권한 검사를 거쳐 그 자리에서 경고를 표시하고 같은 작업을 계속 확인합니다.
    if (!p.data || p.data.task === 'reading' || p.data.task === 'enhancement')
      return <TrainingStatusUnknown message={warning} onRetry={() => void p.refetch()} />;
  }
  if (!p.data) return <RouteState projectId={id} path={path} />;
  const actions = p.data.access?.actions;
  // 새 탭에서도 배정 목록과 같은 사진 번호로 연다. 배정·권한 판정은 그대로 적용한다.
  if (path[0] === 'data' && !assignment?.assignment) {
    const photoId = new URLSearchParams(location.search).get('photo');
    if (photoId)
      return <Navigate replace to={location.pathname} state={{ photoId, linked: true }} />;
  }
  if (assignment?.assignment?.kind === 'second' && assignment.photoId && path[0] === 'data')
    return labelQuality && assignment.assignment.source === 'photo' ? (
      <SecondLabel
        key={location.key}
        projectId={id}
        item={assignment.assignment}
        onLabelReady={onLabelReady}
      />
    ) : (
      <PhotoView id={id} target={assignment.photoId} />
    );
  if (path[0] === 'operate' && path[1] === 'inspect' && path[2] === 'line')
    return (
      <LineReview
        key={location.key}
        project={p.data}
        decisionId={path.length === 4 ? (path[3] ?? '') : ''}
      />
    );
  if (
    path[1] === 'inspect' &&
    path[2] &&
    (assignment?.assignment || assignment?.review === true) &&
    assignment.photoId &&
    (actions?.includes('inspect') ||
      (!assignment.assignment && (!actions || actions.includes('read'))))
  )
    // An evidence link can name any photo, including one outside the first page or default filter.
    return (
      <ClaimedInspection
        key={location.key}
        project={p.data}
        runId={path[2]}
        photo={Number(assignment.photoId)}
      />
    );
  if (!actions || actions.includes('operate')) return <>{children}</>;
  if (path[0] === 'data')
    return actions.includes('label') ? (
      <>{children}</>
    ) : (
      <PhotoView id={id} target={assignment?.photoId} />
    );
  if (path[0] === 'result' && (path[1] === 'package' || (path[1] === 'model' && path.length === 3)))
    return <>{children}</>;
  if (path[0] === 'train') return <TrainRefused project={p.data} />;
  if (path[0] === 'operate') {
    // 검사 상세까지 운영 탭을 유지한다. 운영 화면이 역할에 따라 읽기·확인과 검사 시작을 나눈다.
    return <>{children}</>;
  }
  const moved = path[0] === 'result' ? movedFromResult(id, path.slice(1).join('/')) : null;
  if (moved) return <MovedTo to={moved} />;
  return (
    <ResultReports key={p.data.id}>
      <ResultView project={p.data} />
    </ResultReports>
  );
}

/** 프로젝트를 아직 읽지 못한 화면. 어느 화면인지는 주소로 안다. */
function RouteState({
  projectId,
  path,
  error,
  onRetry,
}: {
  projectId: string;
  path: string[];
  error?: string;
  onRetry?: () => void;
}) {
  const [part, ...rest] = path;
  if (part === 'operate')
    return (
      <OperationState
        projectId={projectId}
        sub={rest.filter(Boolean).join('/')}
        error={error}
        onRetry={onRetry}
      />
    );
  const title =
    part === 'data' ? app.steps.data : part === 'train' ? app.steps.train : app.steps.result;
  return <PageState title={title} error={error} onRetry={onRetry} />;
}

const roleName = (project: Project) => roles[(project.access?.role ?? 'none') as RoleKey].name;

function TrainRefused({ project }: { project: Project }) {
  return (
    <section className="screen">
      <div className="page-head">
        <p className="eyebrow">{L.roleNote(roleName(project))}</p>
        <PageHeading>{L.train.title}</PageHeading>
      </div>
      <Card pad className="notice" role="alert">
        <h2 className="h3">{L.train.heading}</h2>
        <p>{L.train.body}</p>
        <div className="acts">
          <Link className="btn" to={'/p/' + project.id + '/data'}>
            {L.train.photos}
          </Link>
          <Link className="btn" to={'/p/' + project.id + '/result'}>
            {L.train.result}
          </Link>
        </div>
      </Card>
    </section>
  );
}

function PhotoView({ id, target }: { id: string; target?: string }) {
  const project = useProject(id);
  return (
    <section className="screen">
      <div className="page-head">
        {project.data && <p className="eyebrow">{L.roleNote(roleName(project.data))}</p>}
        <PageHeading>{L.photos.title}</PageHeading>
        <p className="lead">{target ? L.photos.target : L.photos.lead}</p>
        {project.data?.access?.role === 'viewer' && (
          <p className="small muted">{permission.export}</p>
        )}
      </div>
      {target ? <AssignedPhoto id={id} target={target} /> : <PhotoGallery key={id} id={id} />}
    </section>
  );
}

function AssignedPhoto({ id, target }: { id: string; target: string }) {
  const q = useDataset(id, target);
  if (q.error) return <ErrorBlock message={q.error.message} onRetry={() => void q.refetch()} />;
  if (!q.data || (q.isFetching && !q.isFetchedAfterMount)) return <LoadingBlock />;
  const d = q.data;
  const all = Array.isArray(d.photos) ? d.photos : Object.values(d.photos);
  const labelOf = (photoId: string) =>
    d.kind === 'classification'
      ? d.labels.find((l) => l.photoIds.includes(photoId))?.name
      : undefined;
  const photo = all.find((p) => p.id === target);
  return photo ? (
    <Card pad className="view-one">
      <img src={photo.preview ?? photo.original?.url ?? photo.url} alt={photo.file} />
      <dl className="facts-list">
        <dt>{L.rows.photo}</dt>
        <dd>{photo.file}</dd>
        {d.kind === 'classification' && (
          <>
            <dt>{L.photos.label}</dt>
            <dd>
              <Tag small>{labelOf(photo.id) ?? L.photos.noLabel}</Tag>
            </dd>
          </>
        )}
      </dl>
    </Card>
  ) : (
    <ErrorBlock message={L.rows.notFound} />
  );
}

// 요약과 저장한 사진은 품질 담당자와 같은 기준으로 읽고, 새 사진 판정과 기준 변경은 열지 않는다.
function StoredEvaluation({
  project,
  data,
  passed,
}: {
  project: Project;
  data: Results;
  /** 서버가 쓸 수 있다고 한 모델인가. 아니면 옛 수치를 합격 색으로 보이지 않는다 */
  passed: boolean;
}) {
  if (data.patch)
    return (
      <>
        <PatchSummary facts={data.patch} />
        <PatchTable key={data.patch.modelId} facts={data.patch} embedded />
      </>
    );
  if (data.segmentation)
    return (
      <SegmentationSummary
        facts={countedAt(data.segmentation, project.reviewThreshold ?? data.segmentation.threshold)}
        showLegacyBound={!data.passEvidence}
        holdReason={data.passEvidence?.reason}
      />
    );
  if (data.anomaly) return <ReadOnlyAnomaly facts={data.anomaly} />;
  return (
    <>
      <p className="lead">
        {data.headline.before}
        <strong>{data.headline.highlight}</strong>
        {data.headline.after}
      </p>
      <ul className="facts">
        {data.facts.map((f) => (
          <li key={f.text} className={f.tone === 'ok' && !passed ? undefined : f.tone}>
            {f.text}
          </li>
        ))}
      </ul>
    </>
  );
}

function ResultView({ project }: { project: Project }) {
  const qc = useQueryClient();
  const { models, usedId } = useResultModel(project);
  const q = useResults(project.id, !!usedId);
  const checking = useResultsChecking(project.id);
  const showRegion = project.task !== 'reading' && project.task !== 'enhancement' && !!usedId;
  const forecast = useRoutingForecast(project.id, showRegion ? usedId : null);
  // ‘오늘’에서 근거 보기를 연 검사자에게도 현재 모델의 근거를 보여 준다.
  const evidence = q.data?.anomaly?.passEvidence ?? q.data?.passEvidence;
  const showEvidence =
    showRegion && project.classificationMode !== 'sorting' && evidence?.modelId === usedId;

  // 저장된 평가가 검사와 같은 방향으로 읽었다는 근거가 없으면 그 수치와 그 수치로 만든 근거를 보이지 않는다.
  const again = q.data?.evaluationRequired;

  const opening =
    (models.isFetching && !models.isFetchedAfterMount) || (q.isFetching && !q.isFetchedAfterMount);
  const error = models.error ?? (usedId ? q.error : null);
  const deleted = lastDeletedModel(project);
  if (deleted && !usedId) return <DeletedResult project={project} modelId={deleted} />;
  if (usedId && !error && !matchesResultModel(project, models.data, q.data?.selection)) {
    if (models.isFetching || q.isFetching)
      return (
        <PageState
          title={L.result.title}
          project={project.name}
          text={checking ? result.checking : common.loading}
        />
      );
    return (
      <PageState
        title={L.result.title}
        project={project.name}
        error={result.modelChanged}
        onRetry={() => void refreshInspectionPolicy(qc, project.id)}
      />
    );
  }
  if (
    usedId &&
    !opening &&
    ((q.error instanceof ApiError && q.error.code === 'legacy_model_inputs') ||
      q.data?.inputFormatBlocked ||
      modelInputBlocked(project))
  )
    return (
      <HeldResult
        project={project}
        name={q.data?.modelDisplayName}
        facts={q.data?.inputFormatBlocked ? q.data.evaluationFacts : null}
      />
    );
  const sorting = project.classificationMode === 'sorting';
  const facts = q.data?.evaluationFacts;
  const ready = !error && !opening && !models.isLoading && usedId && q.data ? q.data : null;
  const headline =
    ready && `${ready.headline.before}${ready.headline.highlight}${ready.headline.after}`;
  const dense = ready?.dense ?? null;
  const use = forecast.data?.modelUse ?? models.data?.items.find((m) => m.id === usedId)?.modelUse;
  const pictured =
    ready?.dense || ready?.detection || ready?.segmentation || ready?.anomaly || ready?.patch;
  return (
    <section className="screen result-page">
      {ready ? (
        <>
          <div className="result-context">
            <ResultTitle project={project} report={showRegion} />
            {showRegion && <ResultRegion compact projectId={project.id} modelId={usedId} />}
          </div>
          <ModelNotices project={project} results={ready} />
          {ready.evaluationOrientation && (
            <EvaluationOrientationNotice
              projectId={project.id}
              modelId={usedId!}
              facts={ready.evaluationOrientation}
              readOnly
            />
          )}
          {again && ready.evaluationOrientation?.status !== again.status && (
            <p className="warn" role="status">
              <strong>{record.reevaluateFirst(again)}.</strong> {record.reevaluateWhy(again, true)}
            </p>
          )}
          {/* 다시 평가할 때까지 결론과 자동 합격 카드가 없다. 합격 후보를 사람이 확인한다는 말은 남긴다. */}
          {again &&
            showRegion &&
            !sorting &&
            standingHolds([
              forecast.data?.regionHold,
              showEvidence ? evidence?.reason : null,
              forecast.data?.holdReason,
            ]).map((text) => (
              <p key={text} className="warn" role="status">
                {text}
              </p>
            ))}
          {again && showRegion && !sorting && <PassNote />}
          {/* 카드의 수도 학습 당시의 것이다. 접힌 곳이 아니라 카드보다 먼저 말한다. */}
          {!again && !ready.patch && !ready.segmentation && !ready.anomaly && (
            <TrainingTimeNote project={project} />
          )}
          {!again && showRegion && (
            <DecisionStrip
              project={project}
              verdict={decisionVerdict({
                forbidden: inspectionBlock(dense) !== null || pretrainedForbids(dense),
                missed: facts?.missed,
                held: true,
                noDefects: facts?.defects === 0,
              })}
              {...decisionLimits(dense)}
              holdReason={evidence?.reason}
              passCard={!again && !!showEvidence}
              headline={(sorting && headline) || undefined}
              summary={(!facts && !pictured && headline) || undefined}
              missed={
                facts
                  ? {
                      missed: facts.missed,
                      defects: facts.defects,
                      locations: facts.missedLocations,
                    }
                  : null
              }
            />
          )}
          {!again && showEvidence && evidence && (
            <PassEvidencePanel project={project} evidence={evidence} />
          )}
          {!again && (
            <Fold summary={L.result.figures} className="result-figures">
              <div className="stack">
                {(forecast.isFetching ||
                  forecast.isError ||
                  forecast.data?.regionMismatch ||
                  forecast.data?.regionHold) && (
                  <strong>{region.status.originalScope(forecast.data)}</strong>
                )}
                <StoredEvaluation project={project} data={ready} passed={use?.code === 'usable'} />
                {showRegion && !sorting && <ReviewEstimate project={project} />}
              </div>
            </Fold>
          )}
        </>
      ) : (
        <>
          <PageHeading>{L.result.title}</PageHeading>
          {error ? (
            <ErrorBlock
              message={error.message}
              onRetry={() => {
                void models.refetch();
                if (usedId) void q.refetch();
              }}
            />
          ) : opening || models.isLoading || usedId ? (
            <p className="muted small" role="status">
              {checking ? result.checking : common.loading}
            </p>
          ) : (
            <p className="muted">{L.result.noModel}</p>
          )}
        </>
      )}
      <div className="adv-entry">
        <div>
          <h2>{L.result.operate}</h2>
          <p className="small muted">{L.result.operateLead}</p>
        </div>
        <Link className="btn" to={operatePath(project.id)}>
          {L.result.operateOpen}
        </Link>
      </div>
    </section>
  );
}

/** 운영 → 검사 (재검을 확정하거나 보기만 하는 역할): 검사 기록 표. 검사를 시작하는 일은 작업하는 역할이 한다. */
export function LimitedRuns({ project }: { project: Project }) {
  const runs = useInspections(project.id);
  const unreadable = useUnreadableInspections(project.id);
  return (
    <section className="screen">
      <div className="page-head">
        <p className="eyebrow">{L.roleNote(roleName(project))}</p>
        <PageHeading>{L.result.runs}</PageHeading>
      </div>
      <InspectionHistoryWarning project={project} />
      <Card pad className="stack" role="region" aria-label={L.result.runs}>
        {runs.error ? (
          <ErrorBlock message={runs.error.message} onRetry={() => void runs.refetch()} />
        ) : !runs.data ? (
          <p className="muted small" role="status">
            {common.loading}
          </p>
        ) : runs.data.length || unreadable.length ? (
          <RunsTable projectId={project.id} runs={runs.data} unreadable={unreadable} />
        ) : (
          <>
            <p>{project.unlinkedInspections ? inspection.runsUnlinked : L.result.noRuns}</p>
            {!project.unlinkedInspections && (
              <p className="muted">
                {project.access?.actions.includes('inspect')
                  ? L.result.waitReview
                  : L.rows.readOnly}
              </p>
            )}
            <div className="row">
              <Button size="sm" disabled={runs.isFetching} onClick={() => void runs.refetch()}>
                {L.result.reloadRuns}
              </Button>
              {runs.isFetching && <span role="status">{common.loading}</span>}
            </div>
          </>
        )}
      </Card>
    </section>
  );
}

export function InspectionDetail({ project, runId }: { project: Project; runId: string }) {
  const { query: q, deleted, checking } = useInspectionRecord(project.id, runId);
  if (deleted) return <DeletedRun project={project} archive={deleted} />;
  if (checking) return <LoadingBlock />;
  const retry = () => void q.refetch();
  if (q.error && !(q.data && keepsPage(q.error)))
    return <RunReadError runId={runId} projectId={project.id} error={q.error} onRetry={retry} />;
  if (!q.data) return <LoadingBlock />;
  return (
    <>
      {q.error && (
        <RunReadNotice
          error={q.error}
          onRetry={retry}
          readOnly={!project.access?.actions.includes('inspect')}
        />
      )}
      <Rows project={project} run={q.data} read={q.isFetchedAfterMount} />
    </>
  );
}
function ClaimedInspection({
  project,
  runId,
  photo,
}: {
  project: Project;
  runId: string;
  photo: number;
}) {
  const api = useApi();
  const { query: run, deleted, checking } = useInspectionRecord(project.id, runId);
  const valid = Number.isSafeInteger(photo) && photo > 0;
  const q = useQuery({
    enabled: valid && !deleted,
    queryKey: ['inspectionRows', project.id, runId, 'claimed', photo],
    queryFn: () => api.listInspectionRows(project.id, runId, { after: photo - 1, limit: 1 }),
    refetchInterval: (query) => (query.state.error ? 10_000 : false),
  });
  if (deleted) return <DeletedRun project={project} archive={deleted} />;
  if (checking) return <LoadingBlock />;
  if (!valid) return <ErrorBlock message={L.rows.linkNotFound} />;
  const error = run.error ?? q.error;
  const retry = () => {
    if (run.error) void run.refetch();
    if (q.error) void q.refetch();
  };
  if (error && !(run.data && q.data && keepsPage(error)))
    return <RunReadError runId={runId} projectId={project.id} error={error} onRetry={retry} />;
  if (!run.data || !q.data) return <LoadingBlock />;
  const row = q.data.items.find((r) => r.id === photo);
  if (!row) return <ErrorBlock message={L.rows.linkNotFound} />;
  // 읽기 권한만 있는 사람은 확인 키와 확정 요청을 등록하지 않는 별도 화면을 엽니다.
  const readOnly = project.access && !project.access.actions.includes('inspect');
  return (
    <>
      <LinkedReadNotice error={error} onRetry={retry} readOnly={!!readOnly} />
      {readOnly ? (
        <LinkedReadOnly project={project} run={run.data} row={row} />
      ) : (
        <ClaimedReview project={project} run={run.data} claimed={row} readError={q.error} />
      )}
    </>
  );
}

/** 주소로 연 사진: 앞뒤 사진은 같은 검사의 사진 번호 순이다. */
function LinkedReadOnly({
  project,
  run,
  row,
}: {
  project: Project;
  run: InspectionRun;
  row: InspectionRow;
}) {
  const api = useApi();
  const navigate = useNavigate();
  const location = useLocation();
  const near = useQuery({
    queryKey: ['inspectionRows', project.id, run.id, 'beside', row.id],
    queryFn: () =>
      api.listInspectionRows(project.id, run.id, {
        after: Math.max(0, row.id - 1 - BESIDE),
        limit: 2 * BESIDE + 1,
      }),
  }).data?.items;
  return (
    <ReadOnlyInspectionPhoto
      project={project}
      run={run}
      row={row}
      previous={near?.filter((r) => r.id < row.id).at(-1)?.id}
      next={near?.find((r) => r.id > row.id)?.id}
      onOpen={(photo) =>
        navigate(location.pathname + location.search, {
          replace: true,
          state: { review: true, photoId: String(photo) },
        })
      }
    />
  );
}

/** 앞뒤 사진을 찾을 때 읽는 장수: 판정하지 못한 번호를 건너뛴다. */
const BESIDE = 10;

function ReadOnlyInspectionPhoto({
  project,
  run,
  row,
  previous,
  next,
  onOpen,
  onClose,
}: {
  project: Project;
  run: InspectionRun;
  row: InspectionRow;
  /** 앞뒤 사진의 번호. 없으면 끝이거나 아직 모른다. */
  previous: number | undefined;
  next: number | undefined;
  onOpen: (photo: number) => void;
  onClose?: () => void;
}) {
  const person = usePersonName();
  const urls = useInspectionUrls(project.id, run.id, '');
  const viewUrl = useInspectionViewUrl(project.id, run.id);
  const info = useInspectionPhotoView(project.id, run.id, row.id);
  const view = info.isPending ? undefined : (info.data ?? null);
  const src = view
    ? viewUrl(row.id, 'base', false, view.photoContent)
    : (row.previewUrl ?? urls.image(row.id, false));
  const [state, setState] = useState<'loading' | 'error' | 'ready'>('loading');
  const fit = useRef<HTMLDivElement>(null);
  useFitHeight(fit, { reserve: 16, min: 300 });
  const step = (photo: number | undefined) => photo !== undefined && onOpen(photo);
  const keys = useRef<(e: KeyboardEvent) => void>(() => undefined);
  keys.current = (e) => {
    const key = shortcutKey(e);
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if (document.querySelector('[role="alertdialog"], [role="dialog"]')) return;
    if (key === '[' || key === 'k') step(previous);
    else if (key === ']' || key === 'j') step(next);
  };
  useEffect(() => {
    const listen = (e: KeyboardEvent) => keys.current(e);
    window.addEventListener('keydown', listen);
    return () => window.removeEventListener('keydown', listen);
  }, []);
  const v = rowVerdict(row, run.mode === 'sorting');
  const period = watchPeriods(run, run.policy?.normalLabel ?? project.normalLabel)(row);
  const opinion =
    run.mode === 'sorting' || row.reason === 'legacy_model_inputs'
      ? null
      : modelOpinion(row, project.task, period.normal);
  return (
    <section className="screen inspection">
      <div className="review">
        <div className="row between">
          <div className="row">
            <PageHeading>{L.rows.linked}</PageHeading>
            <strong className="mono">{inspection.rowNo(row.id)}</strong>
            {period.label && <span className="small">{period.label}</span>}
          </div>
          <div className="row">
            <div className="review-nav" role="group" aria-label={stageNav.group}>
              <Button size="sm" disabled={previous === undefined} onClick={() => step(previous)}>
                {inspection.reviewPrev} <kbd aria-hidden="true">[</kbd>
              </Button>
              <Button size="sm" disabled={next === undefined} onClick={() => step(next)}>
                {inspection.reviewNext} <kbd aria-hidden="true">]</kbd>
              </Button>
            </div>
            {onClose ? (
              <Button size="sm" onClick={onClose}>
                {L.rows.toResult}
              </Button>
            ) : (
              <Link
                className="btn sm"
                replace
                to={operatePath(project.id, `inspect/${encodeURIComponent(run.id)}`)}
              >
                {L.rows.toResult}
              </Link>
            )}
          </div>
        </div>
        <div className="row">
          <p className="small muted">
            {L.roleNote(roleName(project))} · {formatRunName(run.createdAt, run.id)} ·{' '}
            {RS.runIdTitle(formatShortId(run.id))}
          </p>
          <ReviewedRegion
            task={project.task}
            row={row}
            showInput={state === 'ready' && !opinion?.hidden}
          />
          {!run.trial && <WithdrawalWait projectId={project.id} />}
        </div>
        {run.trial && (
          <p className="small">
            {operation.trial.note}
            <WithdrawalWait projectId={project.id} />
          </p>
        )}
        <WithdrawalWarnings projectId={project.id} run={run.id} />
        <div className="review-grid" ref={fit}>
          <div className="review-image" aria-busy={state === 'loading'}>
            {state === 'error' ? (
              <div className="stack review-image-failed">
                <p role="alert">{inspection.photoLoadFailed}</p>
                <Button
                  size="sm"
                  onClick={() => {
                    void info.refetch();
                    setState('loading');
                  }}
                >
                  {common.retry}
                </Button>
              </div>
            ) : (
              <ReviewImage
                row={row}
                overlay={false}
                view={view}
                src={src}
                viewUrl={viewUrl}
                onLoad={() => setState('ready')}
                onError={() => setState('error')}
              />
            )}
            {state === 'loading' && (
              <span className="review-loading small" role="status">
                {inspection.photoLoading}
              </span>
            )}
          </div>
          <Card pad className="stack review-side">
            <p className="mono name">{row.name}</p>
            <div className="row review-verdict">
              <VerdictBadge tone={v.tone}>{v.text}</VerdictBadge>
              <WithdrawalMark projectId={project.id} run={run.id} photo={row.id} />
            </div>
            {!row.needsReview && (
              <p>
                {decisionStatus(
                  row,
                  person(row.reviewer),
                  run.mode === 'sorting',
                  person(row.secondReviewer) || null,
                )}
              </p>
            )}
            <RecordedVerdict row={row} />
            <RejectElsewhere projectId={project.id} row={row} />
            <CopyAway row={row} />
            <CarryMarker row={row} sorting={run.mode === 'sorting'} />
            {(row.reason === 'legacy_model_inputs' ||
              (row.reason && isPending(row) && !isAuditSample(row))) && (
              <p className="small">{reviewReason(row)}</p>
            )}
            {opinion && (
              <dl className="review-opinion">
                <dt>{reviewFlow.opinionTitle}</dt>
                <dd>{opinion.hidden ? L.rows.blind : opinion.line}</dd>
              </dl>
            )}
            {opinion &&
              !opinion.hidden &&
              period.differentNormal &&
              (project.task === 'goodbad' || project.task === 'kinds') && (
                <p className="small warn-text">{watchHistory.previous(period.normal)}</p>
              )}
            {opinion && !opinion.hidden && row.confidence != null && (
              <p className="small muted">{reviewFlow.confidenceNote}</p>
            )}
            <p className="small muted">{L.rows.readOnly}</p>
          </Card>
        </div>
      </div>
    </section>
  );
}

/** 맡은 사진에서 시작해, 확정하면 같은 검사의 다음 재검으로 이어 간다 (맡은 한 장에서 멈추지 않는다). */
function ClaimedReview({
  project,
  run,
  claimed,
  readError,
}: {
  project: Project;
  run: InspectionRun;
  claimed: InspectionRow;
  readError: unknown;
}) {
  const navigate = useNavigate();
  // 검사 화면의 한 장씩 확인과 같은 순서 (분류·이상 영역은 불량 가능성이 높은 사진부터)
  const filter = run.mode === 'sorting' ? 'all' : 'attention';
  const { list, rank, ranked } = useReviewRows(project, run, filter, { reviewing: true });
  const prepended = !list.rows.some((r) => r.id === claimed.id);
  const rows = prepended ? [claimed, ...list.rows] : list.rows;
  // 두 사람 확인: 맡은 한 장만 보이고, 첫 확인의 단추 대신 동의·다른 의견을 둔다. 다음 장은 그 칸이 맡아 연다.
  const location = useLocation();
  const opened = location.state as {
    assignment?: QueueItem;
    ownAnswer?: boolean;
  } | null;
  const item = opened?.assignment;
  const [answered, setAnswered] = useState(false);
  // 서버가 불합격만 저장하는 사진의 합격은 동의도 다른 의견도 받지 않는다: 두 번째 사람도 첫 확인처럼 불합격을 확정한다.
  // 확정한 뒤에도 같은 화면에 머문다.
  const rejects = claimed.rejectOnly === true && claimed.decision !== 'NG';
  const [ordinary, setOrdinary] = useState(rejects);
  if (rejects && !ordinary) setOrdinary(true);
  if (
    isInspectionCheck(item) &&
    !ordinary &&
    // 방금 본인이 답했거나 그 답을 되돌린 사진은 확정 차례가 본인의 기록만큼 달라져 있다. 판정은 서버가 다시 확인한다.
    !(answered || opened?.ownAnswer) &&
    // 첫 확인자의 의견을 표시하지 않는 확인은 판정 없이 온다. 그때는 확정 차례만 맞춰 본다.
    // 기다리는 합격의 지금 판정은 재검이고, 첫 사람의 말은 recordedVerdict에 있다.
    ((item.blind !== true && (!item.decision || item.decision !== saidDecision(claimed))) ||
      !item.id.endsWith('/' + claimed.decisionRevision))
  )
    return (
      <section className="screen stack">
        <PageHeading>{SC.heading}</PageHeading>
        <ErrorBlock message={SC.stale} />
        <div>
          <Button onClick={() => navigate('/', { replace: true })}>{inspection.reviewToday}</Button>
        </div>
      </section>
    );
  if (isInspectionCheck(item))
    return (
      <section className="screen inspection">
        <PageHeading>{SC.heading}</PageHeading>
        <ReviewMode
          key={item.id}
          project={project}
          run={run}
          rows={[claimed]}
          startId={claimed.id}
          rank={rank}
          check={
            ordinary ? undefined : (
              <SecondInspectionCheck
                projectId={project.id}
                item={item}
                rejectOnly={claimed.rejectOnly}
                onAnswered={() => setAnswered(true)}
              />
            )
          }
          assignment={ordinary ? <ReviewAssignment onPhoto asFirst /> : undefined}
          ownDecision={item.blind === true}
          returnToToday
          onClose={() => navigate('/')}
        />
      </section>
    );
  return (
    <section className="screen inspection">
      <h1 className="sr">{L.rows.linked}</h1>
      <ReviewMode
        project={project}
        run={run}
        rows={rows}
        startId={claimed.id}
        linkedError={readError}
        prepended={prepended}
        listLabel={filter === 'attention' ? inspection.filterAttention : inspection.filterAll}
        assignment={item ? <ReviewAssignment onPhoto /> : null}
        ranked={ranked}
        rank={rank}
        more={list}
        returnToToday={!!item}
        onClose={() =>
          item
            ? navigate('/')
            : navigate(location.pathname + location.search, { replace: true, state: null })
        }
      />
    </section>
  );
}

function Rows({ project, run, read }: { project: Project; run: InspectionRun; read: boolean }) {
  const person = usePersonName();
  const reception = useReception(project.id, [run]);
  const [active, setActive] = useState<number | null>(null);
  const [filter, setFilter] = useState<RowFilter>('all');
  const { list, rank, ranked, period } = useReviewRows(project, run, filter, {
    reviewing: active !== null,
  });
  const first = list.firstPending;
  const startWait = useStartWait(run, list);
  useReviewEntry(list.rows, entryReady(read, startWait, list) ? first : undefined, setActive);
  const openRow = useReviewReturn(active, setActive);
  const inspect = project.access?.actions.includes('inspect');
  const same = sameVerdict(run);
  // 재검과 불합격 목록은 따로 답한다. 판정이 바뀐 사진이 잠시 어느 쪽에도 없으면
  // 다시 읽는 동안에만 마지막으로 찾은 행을 보인다. 다 읽어도 없으면(읽은 쪽 뒤에 있으면) 예전 판정을 보이지 않고 닫는다.
  const found = active === null ? undefined : list.rows.find((r) => r.id === active);
  const [lastFound, setLastFound] = useState<InspectionRow>();
  if (found && found !== lastFound) setLastFound(found);
  const opened = found ?? (list.refreshing && lastFound?.id === active ? lastFound : undefined);
  const placed = opened ? list.rows.findIndex((r) => r.id === opened.id) : -1;
  const { hasMore, loadMore } = list;
  // 읽은 쪽의 끝에 닿기 전에 다음 쪽을 읽는다.
  const nearEnd = !inspect && placed >= 0 && placed >= list.rows.length - 2;
  useEffect(() => {
    if (nearEnd && hasMore) loadMore();
  }, [nearEnd, hasMore, loadMore]);
  if (!inspect && opened)
    return (
      <ReadOnlyInspectionPhoto
        key={opened.id}
        project={project}
        run={run}
        row={opened}
        previous={placed > 0 ? list.rows[placed - 1]!.id : undefined}
        next={placed >= 0 ? list.rows[placed + 1]?.id : undefined}
        onOpen={setActive}
        onClose={() => setActive(null)}
      />
    );
  // 다시 읽지 못해도 열어 둔 확인을 닫지 않는다. 시작한 사진이 목록에서 옮겨져도 확인은 보던 사진에 머문다.
  if (inspect && active !== null && !list.loading) {
    return (
      <section className="screen inspection">
        <h1 className="sr">
          {formatRunName(run.createdAt, run.id)} · {RS.runIdTitle(formatShortId(run.id))}
        </h1>
        <ReviewMode
          project={project}
          run={run}
          rows={list.rows}
          startId={active}
          ranked={ranked}
          rank={rank}
          more={list}
          onClose={() => setActive(null)}
        />
      </section>
    );
  }
  const usual = commonReason(list.rows);
  return (
    <section className="screen">
      <div className="run-top">
        <PageHead
          back={{ to: '/p/' + project.id + '/operate/inspect', label: L.rows.back }}
          above={`${L.roleNote(roleName(project))} · ${RS.runIdTitle(formatShortId(run.id))}`}
          title={formatRunName(run.createdAt, run.id)}
        >
          {same && <p className="lead">{RN.allSame[same]}.</p>}
          <AppliedRegion
            task={project.task}
            region={run.appliedRegion}
            watch={Boolean(run.watch)}
          />
          <WatchHistory projectId={project.id} run={run} />
          {!!run.needsReviewCount && <p className="small">{runReviewLead(run, list.rows)}</p>}
          {!!run.othersRejectCount && (
            <p className="small">{inspection.heldReject(run.othersRejectCount)}</p>
          )}
          {heldPassCount(run) > 0 && (
            <p className="small">{inspection.heldPass(heldPassCount(run))}</p>
          )}
          {isOpenRun(run) && run.waitsForFile && <WaitingNotice waits={run.waitsForFile} />}
        </PageHead>
        {inspect && first && !list.error && !list.loading && (
          <div className="review-start">
            <Button
              variant="primary"
              size="big"
              disabled={startWait}
              onClick={() => setActive(first.id)}
            >
              {inspection.reviewStart}
            </Button>
            {startWait && <p className="small muted">{inspection.reviewLoading}</p>}
          </div>
        )}
        <WithdrawalWait projectId={project.id} />
      </div>
      <WithdrawalWarnings projectId={project.id} run={run.id} />
      <div className="row">
        <RunStatus run={run} reception={reception.of(run.id)} />
        <span className="small muted num">{inspection.runProgress(run.processed, run.total)}</span>
        {run.reviewCount > 0 && <strong>{inspection.needsAttention(run.reviewCount)}</strong>}
        {inspect && list.allClaimed && <p className="small muted">{inspection.allClaimed}</p>}
      </div>
      {inspect && same === 'NG' && <CheckRejects projectId={project.id} run={run} />}
      {inspect && <UnsavedNotice open={setActive} />}
      {run.trial && <p className="small">{operation.trial.note}</p>}
      {!!run.displacedRejects?.length && (
        <DisplacedRejectNotice
          projectId={project.id}
          count={run.displacedRejectCount ?? run.displacedRejects.length}
          items={run.displacedRejects}
        />
      )}
      <SecondCheckNotice projectId={project.id} run={run} />
      <RunRejectNotice run={run} />
      {!inspect && <p className="small muted">{L.rows.readOnly}</p>}
      {(run.state === 'completed' || run.state === 'aborted') && (
        <ReportButton
          projectId={project.id}
          target={{ kind: 'inspection', runId: run.id }}
          trial={!!run.trial}
          sorting={run.mode === 'sorting'}
        />
      )}
      {!inspect && (
        <Segmented<RowFilter>
          label={inspection.filterLabel}
          value={filter}
          onChange={setFilter}
          options={
            run.mode === 'inspection'
              ? [
                  {
                    value: 'attention',
                    label: inspection.filterCount(
                      inspection.filterAttention,
                      (run.counts.NG ?? 0) + run.reviewCount,
                    ),
                  },
                  {
                    value: 'NG',
                    label: inspection.filterCount(inspection.verdict.NG, run.counts.NG ?? 0),
                  },
                  {
                    value: 'REVIEW',
                    label: inspection.filterCount(inspection.verdict.REVIEW, run.reviewCount),
                  },
                  {
                    value: 'OK',
                    label: inspection.filterCount(inspection.verdict.OK, run.counts.OK ?? 0),
                  },
                  {
                    value: 'all',
                    label: inspection.filterCount(inspection.filterAll, run.processed),
                  },
                ]
              : [
                  {
                    value: 'REVIEW',
                    label: inspection.filterCount(inspection.verdict.REVIEW, run.reviewCount),
                  },
                  {
                    value: 'all',
                    label: inspection.filterCount(inspection.filterAll, run.processed),
                  },
                ]
          }
        />
      )}
      {list.error && <ErrorBlock message={list.error.message} onRetry={list.retry} />}
      {list.error && !list.rows.length ? null : list.loading ? (
        <LoadingBlock />
      ) : list.rows.length === 0 ? (
        <Card pad className="notice">
          <p>{L.rows.empty}</p>
        </Card>
      ) : (
        <Card pad className="stack">
          {!saysHold(usual) &&
            list.rows.some(
              (row) => isPending(row) && !isAuditSample(row) && saysHold(reviewReason(row)),
            ) && <PassNote />}
          {usual && <p className="small">{RS.commonReason(usual)}</p>}
          <div className="table-scroll">
            <table className="data-table inspector-results">
              <thead>
                <tr>
                  <th scope="col">{L.rows.number}</th>
                  <th scope="col">{L.rows.photo}</th>
                  <th scope="col">{resultList.file}</th>
                  <th scope="col">{L.rows.verdict}</th>
                  <th scope="col">{RS.reasonColumn}</th>
                  {inspect && (
                    <th scope="col">
                      <span className="sr">{L.rows.open}</span>
                    </th>
                  )}
                </tr>
              </thead>
              <tbody>
                {list.rows.map((row) => {
                  const v = rowVerdict(row, run.mode === 'sorting');
                  const periodLabel = period(row).label;
                  return (
                    <tr key={row.id} data-inspection-row={row.id}>
                      <td className="mono">{inspection.rowNo(row.id)}</td>
                      <td className="run-thumb-cell">
                        <RowThumb row={row} />
                      </td>
                      <th scope="row">
                        {inspect ? (
                          row.name
                        ) : (
                          <button type="button" className="link" onClick={() => openRow(row.id)}>
                            {row.name}
                          </button>
                        )}
                        {periodLabel && (
                          <div className="small muted inspection-period">{periodLabel}</div>
                        )}
                        {run.trial && (
                          <div className="small muted trial-mark">{operation.trial.tag}</div>
                        )}
                      </th>
                      <td>
                        <VerdictBadge tone={v.tone}>{v.text}</VerdictBadge>
                      </td>
                      <td>
                        <WithdrawalMark projectId={project.id} run={run.id} photo={row.id} />{' '}
                        {!row.needsReview &&
                          decisionStatus(
                            row,
                            person(row.reviewer),
                            run.mode === 'sorting',
                            person(row.secondReviewer) || null,
                          )}
                        <RowReason row={row} usual={usual} />
                        <RecordedVerdict row={row} />
                        <RejectElsewhere projectId={project.id} row={row} />
                        <CarryMarker row={row} sorting={run.mode === 'sorting'} />
                        {isPending(row) && run.reviewClaims?.[row.id] && (
                          <>
                            {' '}
                            <ReviewClaim owner={run.reviewClaims[row.id]} />
                          </>
                        )}
                      </td>
                      {inspect && (
                        <td>
                          <Button
                            size="sm"
                            aria-label={
                              asksReview(row)
                                ? L.rows.openAria(row.name)
                                : L.rows.viewAria(row.name)
                            }
                            onClick={() => openRow(row.id)}
                          >
                            {asksReview(row) ? L.rows.open : L.rows.view}
                          </Button>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {list.hasMore && (
            <div>
              <Button onClick={list.loadMore}>{L.rows.more}</Button>
            </div>
          )}
        </Card>
      )}
    </section>
  );
}
