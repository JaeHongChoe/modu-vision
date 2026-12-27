import { NoInspectionModel } from './BeforeDesignation';
import { lastDeletedModel } from '../result/DeletedModel';
import { trainingInProgress } from '../../domain/tasks';
import { ModelInputHold } from '../result/ModelInputHold';
import { NormalLabelLink, PassSettings } from './PassSettings';
import {
  pretrainingBlocks,
  recordedPretraining,
  registrationHelps,
} from '../../domain/denseReading';
import { region } from '../../messages.region';
import { markerWait, reviewQueue, runStateText, waitsToStore } from '../../domain/inspection';
import { stoppedRun } from '../../messages.inspect';
import { FormError } from '../../components/FormError';
import { useModelGate } from '../inspection/ModelGateNote';
import { useLineQueue } from '../inspection/useLineQueue';
import { useSecondQueue } from '../inspection/useSecondQueue';
import { recordsQuery } from '../../domain/trends';
import { Fragment, useId } from 'react';
import { ActionMessage, ReadFailure, useStorageReadNotice } from '../StorageReadNotice';
import { storageWarning } from '../../api/storageWarning';
import { RejectSafetyNotice } from './RejectSafetyNotice';
import { DriftWatchCard } from './DriftWatch';
import { inspectionNeedsPretrained } from '../../messages.weak';
import { PretrainedAdminLink, usePretrainedNeedsText } from '../../components/PretrainedPath';
import { permission } from '../../messages.access';
import { common } from '../../messages';
import { useMutation, useQuery, useQueryClient, type UseQueryResult } from '@tanstack/react-query';
import { useOperationDay } from '../../api/operationDay';
import { inputAlerts, inputZone, lineKeyNames, type InputClock } from './inputAlerts';
import { lineChangeUnconfirmed } from '../../api/line';
import { inspectionWork, unprocessedCount } from './inspectionWork';
import { UnprocessedRuns } from './UnprocessedRuns';
import { UnlinkedRejectNotice } from './UnlinkedRejectNotice';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  ApiError,
  isOpenRun,
  isInterruptedWatch,
  useFieldSettings,
  organizeKeys,
  keys,
  useApi,
  useCanAdminister,
  useCapabilities,
  useDesignations,
  useInspections,
  useModels,
  useTrainingCatalogue,
  type InspectionRun,
  type Project,
} from '../../api';
import { Button } from '../../components/Button';
import { Card } from '../../components/Card';
import { operationStamp } from '../../domain/operationTime';
import { PageHeading } from '../../components/PageHeading';
import { LoadingBlock, RetryNotice } from '../../components/StateMessage';
import { Pill } from '../../components/Tag';
import { WarningBox } from '../../components/Warning';
import { formatDateTime, formatRunName, formatShortId, formatUnix } from '../../domain/format';
import { MIN_PHOTOS_TO_BUILD, MIN_REVIEWED_PHOTOS } from '../../domain/checks';
import { modelTitle, recordedModelName } from '../../domain/modelNames';
import { evidenceState } from '../../domain/passEvidence';
import { offersFirstInspection } from '../../domain/nextStep';
import { evidence as E } from '../../messages.evidence';
import { home } from '../../messages.home';
import { deletedInspection } from '../../messages.deleted';
import { countScope } from '../../messages.counts';
import { area as A, operation as O, overview as M } from '../../messages.operation';
import { usePageTitle } from '../../usePageTitle';
import type { OperationsStatus } from '../../api/generated';
import { rejectSafetyKey } from '../../api/calibration';
import { overviewAnchors, todayFigures as T } from '../../messages.sfAdmin';
import { OPERATION_ANCHORS } from '../admin/summaryLinks';
import { useSettingsAnchor } from '../admin/useSettingsAnchor';

const H = O.history;
import { reviewEntryState } from '../inspection/useReviewEntry';
import { TONE, evidencePath, evidenceSummary } from '../result/PassEvidence';
import { helpPath } from '../help/manual';
import { useAccount, usePersonName } from '../TeamSession';
import { useFieldLimit } from './useFieldLimit';
import { PassCriterionCard } from './PassCriterionCard';
import { PassCopyNotice } from './PassCopyNotice';
import { LineOriginalsNotice } from './LineOriginalsNotice';
import { DisplacedRejectNotice, WaitingNotice } from './RecordNotices';
import { StoppedNotice } from './StoppedNotice';
import { UpgradeNotices } from './UpgradeNotices';
import { FilesChangedNotice, OperatingPill } from './FilesChangedNotice';
import { criterionConflict, readableCriterion } from './criterion';
import { operatePath } from './paths';
import { DeliveryFailures } from './DeliveryFailures';
import { FailedMailAlerts } from './FailedMailAlerts';
import { useToday, type TodayState } from './useToday';
import { useReviewUpdates } from './useReviewUpdates';
import { useOperatingModel } from './useOperatingModel';
import { useOverviewTrends } from '../../api/trendsHooks';
import { LineResponseLink } from './LineResponseScreen';
import { fieldSample, supportsOpenSummary } from './evidenceSample';
import { FieldGroupingNote, ReadOnlyEvidence } from './ReadOnlyEvidence';
import { TrendsLink, TrendsSummary } from './TrendsSummary';

/**
 * 운영 → 현황 (운영의 첫 화면). 작업자가 먼저 볼 것은 일감이다:
 * ① 지금 할 일(재검·표본 확인) → ② 상태(운영 모델, 자동 합격) → ③ 입력(실시간 검사·라인) → ④ 오늘 검사 → 변화 감지.
 * 모든 수는 서버가 이미 가진 값(검사 목록, 지정 이력, 자동 합격 근거, 결정 기록)에서 온다. 새 지표를 지어내지 않는다.
 */
export function OperationOverview({ project }: { project: Project }) {
  usePageTitle(M.title, project.name);
  const calendar = useOperationDay(project.id);
  const clock = calendar.error ? undefined : calendar.data;
  const team = useAccount() !== null;
  const { hash } = useLocation();
  const models = useModels(project.id);
  const items = models.data?.items ?? [];
  const activeId = models.data?.activeModelId ?? null;
  const operating = useOperatingModel(project.id, activeId);
  const updates = useReviewUpdates(project.id, activeId !== null);
  const trends = useOverviewTrends(project.id);
  const uncertain =
    trends.data?.uncertainRecords ||
    (trends.isError || !trends.data || trends.data.preparing ? null : 0);
  const api = useApi();
  const cache = useQueryClient();
  const status = useQuery({
    queryKey: ['operations-status', project.id],
    queryFn: () => api.operationsStatus(project.id),
    refetchInterval: 15_000,
  });
  // 두 요청 사이에 다른 담당자가 지정할 수 있다. 이전 모델의 합격 상태를 현재 상태로 표시하지 않는다.
  const changed =
    models.isSuccess &&
    status.data !== undefined &&
    (status.data.activeModelId !== activeId ||
      (project.activeModelId !== undefined && project.activeModelId !== activeId));
  const refreshModel = () => {
    // 일시적인 조회 실패로 상위 프로젝트 화면과 작성 중인 기준을 닫지 않는다.
    return Promise.all([
      updates.refetch(),
      ...[
        ['operations-status', project.id],
        keys.models(project.id),
        keys.designations(project.id),
        keys.results(project.id),
        keys.inspections(project.id),
        rejectSafetyKey(project.id),
        ['decisions', project.id],
      ].map((queryKey) => cache.invalidateQueries({ queryKey })),
    ]);
  };
  const current = status.data?.passCriterion;
  const policy = project.passEvidence;
  const conflict = !!(
    activeId &&
    !changed &&
    status.isSuccess &&
    policy &&
    ((policy.modelId !== null && policy.modelId !== activeId) ||
      (policy.reason !== 'redesignation_confirmation_required' &&
        criterionConflict(policy, current, activeId)))
  );
  const checkCriterion = () => Promise.all([status.refetch(), updates.refetch()]);
  const modelPending = changed || !models.isSuccess;
  const criterion = status.data?.passCriterion && (
    <PassSettings
      key={'criterion-' + project.id}
      overview
      project={project}
      open={hash === '#op-pass-criterion'}
    >
      <PassCriterionCard
        key={project.id}
        project={project}
        modelId={status.data.activeModelId}
        operating={operating}
        criterion={status.data.passCriterion}
        revision={status.data.passCriterionRevision}
        stale={status.isError || updates.isError}
        conflict={conflict}
        modelPending={modelPending}
        onCheck={modelPending ? refreshModel : checkCriterion}
      />
    </PassSettings>
  );
  // 관리 요약의 할 일은 알림이나 상태 칸을 바로 연다.
  const settled = !models.isPending && !status.isPending;
  useSettingsAnchor(OPERATION_ANCHORS.notices, settled, 'start');
  useSettingsAnchor(OPERATION_ANCHORS.status, settled, 'start');
  const operate = project.access?.actions.includes('operate') ?? true;
  const navigate = useNavigate();
  const latest = items.find((model) => model.id === project.latestModelId) ?? items[0];
  const cause = recordedPretraining(latest);
  const needsPretrained = usePretrainedNeedsText(
    operate ? inspectionNeedsPretrained : M.noOperating.pretrainedLimited,
    cause,
  );
  const pretrainedMissing =
    items.length > 0 &&
    items.every((model) => model.inputFormatBlocked || pretrainingBlocks(model));
  const chooseOther =
    !pretrainedMissing &&
    pretrainingBlocks(latest) &&
    (!project.access || project.access.canDesignate);
  const noOperatingHint = pretrainedMissing
    ? needsPretrained
    : chooseOther
      ? M.noOperating.other
      : !project.access || project.access.canDesignate
        ? project.classificationMode === 'sorting'
          ? O.sorting.designate
          : M.noOperating.body
        : M.noOperating.bodyLimited;

  const storageNotice = useStorageReadNotice(project.id);
  const head = (
    <>
      <div className="page-head">
        <p className="eyebrow">{A.eyebrow(project.name)}</p>
        <PageHeading>{M.title}</PageHeading>
        <p className="lead">{project.task === 'enhancement' ? M.restoration.lead : M.lead}</p>
      </div>
      {storageNotice}
      {(status.data?.normalLabelRequired || project.normalLabelRequired) && (
        <WarningBox tone="warn" title={M.normalRequired.title} body={M.normalRequired.body}>
          <NormalLabelLink project={project} />
        </WarningBox>
      )}
      {(!models.isSuccess || (items.length === 0 && !changed)) && status.data && (
        <InputWarnings
          key={'inputs-' + project.id}
          project={project}
          inputs={status}
          alerts={inputAlerts(status.data, undefined, team, clock)}
          blocked={!models.isSuccess}
          active={false}
        />
      )}
    </>
  );
  // 운영 모델이 없다는 안내를 첫 화면에 두도록 다른 운영 알림과 따로 놓는다. key가 있어 화면 상태가 바뀌어도 이어진다.
  const notices = (
    <div
      key={project.id}
      id={OPERATION_ANCHORS.notices}
      className="op-notices"
      role="group"
      aria-label={overviewAnchors.notices}
      tabIndex={-1}
    >
      <OperationalNotices
        project={project}
        status={status}
        activeId={models.isSuccess && !changed ? activeId : undefined}
        held={models.isSuccess && !changed && !activeId && latest?.inputFormatBlocked}
      />
    </div>
  );
  if (models.isLoading)
    return (
      <section className="screen op-overview">
        {head}
        {notices}
        <LoadingBlock text={M.loading} />
      </section>
    );
  if (models.isError)
    return (
      <section className="screen op-overview">
        {head}
        {notices}
        <ReadFailure block error={models.error} message={M.modelsFailed} onRetry={refreshModel} />
        <TrendsLink project={project} />
        {criterion}
      </section>
    );
  if (items.length === 0 && !changed)
    return (
      <section className="screen op-overview">
        {head}
        {notices}
        {project.task === 'enhancement' ? (
          <RestorationStep project={project} sharedWarning={!!storageNotice} />
        ) : trainingInProgress(project) || lastDeletedModel(project) ? (
          <NoInspectionModel project={project} />
        ) : (
          <NoModel project={project} sharedWarning={!!storageNotice} />
        )}
        <Todo project={project} operating={false} showSamples={false} trends={trends} />
        <TrendsLink project={project} />
        {/* 모델이 없어도 담당자는 자동 합격 기준을 미리 정할 수 있다 */}
        {criterion}
      </section>
    );
  return (
    <section className="screen op-overview">
      {head}
      {!activeId && !changed && !latest?.inputFormatBlocked && (
        <div role="status">
          <WarningBox
            tone="warn"
            title={pretrainedMissing ? M.noOperating.blockedTitle : M.noOperating.title}
            body={noOperatingHint}
          >
            <Button
              size="sm"
              variant={chooseOther ? 'default' : 'primary'}
              onClick={() => navigate(`/p/${project.id}/result`)}
            >
              {M.noOperating.toResult}
            </Button>
            {operate && items.length > 1 && (
              <Button
                size="sm"
                variant={chooseOther ? 'primary' : 'default'}
                onClick={() => navigate(operatePath(project.id, 'model'))}
              >
                {M.noOperating.toModels}
              </Button>
            )}
            {pretrainedMissing && registrationHelps(cause) && <PretrainedAdminLink button />}
            <FirstInspection
              project={project}
              operate={operate}
              pretrainingBlocked={pretrainingBlocks(latest)}
            />
          </WarningBox>
        </div>
      )}
      {notices}
      {!activeId && <TrendsLink project={project} />}
      <Todo
        project={project}
        operating={!changed && activeId !== null}
        showSamples={!updates.isError}
        trends={trends}
      />
      <Status
        project={project}
        clock={clock}
        activeId={activeId}
        inputs={status}
        refreshModel={changed ? refreshModel : undefined}
        evidenceError={updates.error}
        checkCriterion={conflict ? checkCriterion : undefined}
        refreshEvidence={updates.isError ? () => void updates.refetch() : undefined}
      />
      {criterion}
      {activeId && (
        <>
          {!changed && !storageWarning(status.error) && (
            <Inputs project={project} activeId={activeId} partial={(uncertain ?? 0) > 0} />
          )}
          <Today project={project} uncertain={uncertain} />
          <TrendsSummary project={project} query={trends} />
          <DriftWatchCard project={project} />
        </>
      )}
    </section>
  );
}

/** 지정 전에도 할 수 있는 폴더 검사(비운영 검사)로 바로 간다. 검사할 수 없거나 아직 모르면 아무것도 두지 않는다. */
function FirstInspection({
  project,
  operate,
  pretrainingBlocked,
}: {
  project: Project;
  operate: boolean;
  pretrainingBlocked: boolean;
}) {
  const navigate = useNavigate();
  const caps = useCapabilities();
  const gate = useModelGate(project);
  if (!caps.inspection || !offersFirstInspection(gate, { operate, pretrainingBlocked }))
    return null;
  return (
    <Button size="sm" onClick={() => navigate(operatePath(project.id, 'inspect'))}>
      {M.todo.startInspection}
    </Button>
  );
}

/** 집계만으로 부족하다고 확인할 수 있는 조건만 안내한다. 묶음별 분할과 학습 가능 여부는 사진 화면에서 확인한다. */
function preparationShortfall(task: Project['task'], ready: number, marked?: number) {
  if (!ready) return null;
  const m = M.noModel;
  if ((task === 'goodbad' || task === 'kinds') && ready < MIN_PHOTOS_TO_BUILD * 2)
    return m.fewLabeled(ready, MIN_PHOTOS_TO_BUILD);
  if (
    (task === 'location' || task === 'segmentation') &&
    (ready < MIN_REVIEWED_PHOTOS || marked === 0)
  )
    return m.fewReviewed(ready, MIN_REVIEWED_PHOTOS, task === 'segmentation');
  if (task === 'anomaly' && ready < 2) return m.fewGroups;
  return null;
}

type PreparationProps = { project: Project; sharedWarning: boolean };

/** 복원 모델은 검사 모델 목록에 없다. 바로 가기로 현황에 들어와도 프로젝트의 복원 학습을 기준으로 안내한다. */
function RestorationStep({ project, sharedWarning }: PreparationProps) {
  const navigate = useNavigate();
  const m = M.restoration;
  const operate = project.access?.actions.includes('operate') ?? true;
  const trained = !!(project.latestModelId || project.activeModelId);
  const training = project.status === 'training';
  const empty = !trained && !training && project.photoCount === 0;
  const recover = sharedWarning && operate && !trained && !training;
  const body = !operate
    ? m.limited
    : training
      ? m.training
      : trained
        ? m.result
        : recover
          ? M.recoverSpace(M.readAgain, empty ? M.noPhotos : undefined)
          : empty
            ? m.empty
            : m.pair;
  const train = (
    <Button
      size="sm"
      variant={trained || empty || recover ? 'default' : 'primary'}
      onClick={() => navigate(`/p/${project.id}/train`)}
    >
      {M.noModel.action}
    </Button>
  );
  return (
    <div role="status">
      <WarningBox tone="info" title={trained ? m.trained : m.prepare} body={body}>
        {!operate ? (
          <Link className="link" to={helpPath('quality', trained ? '복원-결과' : '사진-쌍-준비')}>
            {m.guide}
          </Link>
        ) : empty ? (
          <div className="op-first-step">
            <Button
              size="sm"
              variant={recover ? 'default' : 'primary'}
              onClick={() => navigate(`/p/${project.id}/data`)}
            >
              {M.noModel.add}
            </Button>
            <details className="small">
              <summary>{M.noModel.after}</summary>
              <p>{m.pair}</p>
              {train}
            </details>
          </div>
        ) : (
          <>
            {trained && (
              <Button
                size="sm"
                variant="primary"
                onClick={() => navigate(`/p/${project.id}/result`)}
              >
                {M.noOperating.toResult}
              </Button>
            )}
            {train}
          </>
        )}
      </WarningBox>
    </div>
  );
}
function NoModel({ project, sharedWarning }: PreparationProps) {
  const admin = useCanAdminister();
  const navigate = useNavigate();
  const operate = project.access?.actions.includes('operate') ?? true;
  const canPrepare =
    operate && (project.access?.actions.includes('label') ?? true) && project.status !== 'training';
  const annotate = project.task === 'location' || project.task === 'segmentation';
  const organize = useApi().organize;
  const checkPhotos =
    canPrepare &&
    project.photoCount !== 0 &&
    !!organize &&
    project.task !== 'reading' &&
    project.task !== 'enhancement';
  // Use totals only. Importing annotation files does not mean the operator has confirmed any of them.
  const counts = useQuery({
    queryKey: organizeKeys.facets(project.id),
    queryFn: () => organize!.facets(project.id),
    enabled: checkPhotos,
    refetchOnMount: 'always',
    refetchInterval: 30000,
    retry: false,
  });
  const facets = checkPhotos && counts.isSuccess ? counts.data : undefined;
  const pending = facets?.labelStates?.[annotate ? 'unreviewed' : 'unlabeled'];
  const ready = facets?.labelStates?.[annotate ? 'reviewed' : 'labeled'];
  const known =
    facets &&
    Number.isSafeInteger(facets.total) &&
    pending != null &&
    ready != null &&
    Number.isSafeInteger(pending) &&
    Number.isSafeInteger(ready) &&
    pending >= 0 &&
    ready >= 0 &&
    pending + ready === facets.total;
  const empty = canPrepare && (project.photoCount === 0 || (known && facets.total === 0));
  const loading = checkPhotos && counts.isPending;
  const unknown = checkPhotos && !loading && !known;
  const storage = unknown && storageWarning(counts.error);
  const localRetry = unknown && !(storage && sharedWarning);
  const recover = operate && project.status !== 'training' && (sharedWarning || !!storage);
  const shortfall = known
    ? preparationShortfall(project.task, ready, facets.labelStates?.marked)
    : null;
  const prepare = empty || unknown || !!shortfall || (known && pending > 0);
  const m = M.noModel;
  const guidance = project.access && !project.access.canDesignate ? m.request : m.body;
  const train = operate && (
    <Button size="sm" onClick={() => navigate(`/p/${project.id}/train`)}>
      {m.action}
    </Button>
  );
  const waiting =
    known && pending > 0
      ? (annotate ? m.unreviewed : m.unlabeled)(facets.total, pending)
      : undefined;
  const state = empty ? M.noPhotos : loading ? m.counting : unknown ? m.unknown : waiting;
  const body = !operate
    ? m.limited(project.access?.actions.includes('inspect') ?? true)
    : recover
      ? M.recoverSpace(sharedWarning ? M.readAgain : common.retry, state)
      : empty
        ? m.empty
        : waiting
          ? [waiting, annotate ? m.markPhotos : m.checkLabels, shortfall].filter(Boolean).join(' ')
          : (state ?? shortfall ?? guidance);
  return (
    <div role="status">
      <WarningBox tone={unknown ? 'warn' : 'info'} title={m.title} body={body}>
        {localRetry && storage && (
          <p role="alert">
            <ActionMessage problem={{ storage }} admin={admin} project={project.id} />
          </p>
        )}
        {loading ? null : prepare ? (
          <div className="op-first-step">
            {localRetry && (
              <Button
                size="sm"
                variant={storage ? 'primary' : 'default'}
                disabled={counts.isFetching}
                onClick={() => void counts.refetch()}
              >
                {common.retry}
              </Button>
            )}
            <Button
              size="sm"
              variant={recover ? 'default' : 'primary'}
              onClick={() => navigate(`/p/${project.id}/data`)}
            >
              {empty ? m.add : m.review}
            </Button>
            {known && ready > 0 ? (
              train
            ) : (
              <details className="small">
                <summary>{m.after}</summary>
                <p>{guidance}</p>
                {train}
              </details>
            )}
          </div>
        ) : (
          train
        )}
      </WarningBox>
    </div>
  );
}

/** 모델 목록과 독립적으로 받은 입력 중지·저장소 경고다. 재개는 서버가 허용한 대상만 요청한다. */
function InputWarnings({
  project,
  inputs,
  alerts,
  blocked,
  active,
}: {
  project: Project;
  inputs: UseQueryResult<OperationsStatus>;
  alerts: ReturnType<typeof inputAlerts>;
  blocked: boolean;
  active: boolean;
}) {
  const group = useId();
  const admin = useCanAdminister();
  const { site } = useApi();
  const canManage = site && (!project.access || project.access.actions.includes('manage'));
  const resume = useMutation({
    mutationFn: async ({ id, line }: { id: string; line: boolean; source: string }) => {
      if (line) await site!.resumeInferenceKey(project.id, id);
      else await site!.controlWatch(project.id, id, 'resume');
    },
    onSettled: () => inputs.refetch(),
  });
  if (!alerts.length && !resume.isError) return null;
  const selected = resume.variables;
  // 재개 요청의 응답과 다시 읽은 장치 상태는 별개다. 입력 중지가 풀려도 판정 성공을 뜻하지 않는다.
  const current =
    selected && inputs.isSuccess
      ? (selected.line ? inputs.data.lineKeys : inputs.data.watches).find(
          (row) => row.id === selected.id,
        )?.state
      : undefined;
  const storage = storageWarning(resume.error);
  const resumable = alerts.some((message) => message.resume);
  const matching = resume.isError
    ? alerts.find(
        ({ resume: action, source }) =>
          action &&
          action.id === resume.variables.id &&
          action.line === resume.variables.line &&
          source === resume.variables.source,
      )
    : undefined;
  const outcome = resume.isError && (
    <div role="alert" className="stack-sm">
      <p>
        <span className={matching ? 'sr' : undefined}>{resume.variables.source} · </span>
        {lineChangeUnconfirmed(resume.error) || !(resume.error instanceof ApiError)
          ? M.alerts.resumeUnknown
          : M.alerts.resumeFailed + ' ' + resume.error.message}
      </p>
      {storage && (
        <p className="small">
          <ActionMessage problem={{ storage }} admin={admin} project={project.id} />
        </p>
      )}
      <div className="row">
        <span className="small">
          {current === 'running'
            ? M.alerts.resumeRunning
            : current === 'stopped'
              ? M.alerts.resumeStopped
              : current === 'paused'
                ? M.alerts.resumePaused
                : M.alerts.resumeUnread}
        </span>
        <Button size="sm" disabled={inputs.isFetching} onClick={() => void inputs.refetch()}>
          {M.alerts.readInput}
        </Button>
        <Button size="sm" onClick={() => resume.reset()}>
          {M.alerts.closeResume}
        </Button>
      </div>
    </div>
  );
  return (
    <>
      {inputs.isError && <p className="small muted">{M.alerts.stale}</p>}
      {outcome && !matching && <div className="warn">{outcome}</div>}
      {alerts.map(({ key, text, resume: action, source, soloMonitor }, index) => (
        <div key={key} className="warn stack-sm">
          <div role="status">
            <span id={group + index}>{text}</span>{' '}
            {soloMonitor && admin && canManage && (
              <Link
                className="link"
                aria-describedby={group + index}
                to={
                  '/admin/line-keys?project=' +
                  encodeURIComponent(project.id) +
                  '#issued-keys-title'
                }
              >
                {M.alerts.keySettings}
              </Link>
            )}
            {action && canManage && (
              <Button
                size="sm"
                aria-describedby={group + index}
                disabled={resume.isPending || inputs.isError || blocked || (action.line && !active)}
                onClick={() => resume.mutate({ ...action, source })}
              >
                {action.line ? M.alerts.resumeLine : M.alerts.resumeWatch}
              </Button>
            )}
          </div>

          {matching?.key === key && outcome}
        </div>
      ))}
      {resumable && !canManage && <p className="small muted">{M.alerts.askManager}</p>}
      {canManage && alerts.some((message) => message.resume?.line) && (
        <p className="small muted">{active ? M.alerts.checkLine : M.alerts.beforeResume}</p>
      )}
    </>
  );
}

function OperationalNotices({
  held,
  project,
  activeId,
  status,
}: {
  project: Project;
  activeId: string | null | undefined;
  held?: boolean;
  status: UseQueryResult<OperationsStatus>;
}) {
  const api = useApi();
  const copy = M.deliveryFailures;
  const retry = useMutation({
    mutationFn: (id: number) => api.retryOperationalAlert(project.id, id),
    onSettled: () => status.refetch(),
  });
  const current = status.isSuccess ? status.data : undefined;
  const alerts = current?.failedAlerts ?? [];
  const admin = project.access?.actions.includes('admin') ?? true;
  return (
    <>
      <RejectSafetyNotice
        projectId={project.id}
        {...(activeId !== undefined && { activeModelId: activeId })}
        activeRejectStop={status.isSuccess ? status.data.activeRejectStop : null}
        canDesignate={project.access?.canDesignate ?? true}
      />
      {status.isLoading && (
        <p className="small muted" aria-live="polite">
          {M.statusLoading}
        </p>
      )}
      {status.isError && (
        <ReadFailure
          error={status.error}
          message={M.statusFailed}
          retryLabel={M.reloadStatus}
          onRetry={() => void status.refetch()}
        />
      )}
      {held ? (
        <ModelInputHold project={project} retirement={current?.designationRemoval} />
      ) : (
        current?.designationRemoval && (
          <WarningBox
            tone="warn"
            title={copy.types.designation_removed}
            body={current.designationRemoval}
          />
        )
      )}
      <FilesChangedNotice
        project={{ ...project, activeModelId: activeId }}
        changedAt={current?.modelFilesChangedAt}
        onClose={() => void status.refetch()}
      />
      {current?.unlinkedRejects && (
        <UnlinkedRejectNotice projectId={project.id} rejects={current.unlinkedRejects} />
      )}
      {current?.displacedRejects && (
        <DisplacedRejectNotice projectId={project.id} {...current.displacedRejects} closedAccount />
      )}
      <UpgradeNotices project={project} status={current} onChanged={() => status.refetch()} />
      {current?.lineCommissioning && (
        <WarningBox
          tone="info"
          title={M.lineCommissioning.title}
          body={M.lineCommissioning.body(
            current.lineCommissioning.keyName ?? null,
            formatUnix(current.lineCommissioning.expiresAt),
          )}
        />
      )}
      {current?.fieldEvidenceRecount && (
        <WarningBox
          tone="warn"
          title={M.fieldRecount.title}
          body={[
            current.fieldEvidenceRecount.message,
            M.fieldRecount.units(current.fieldEvidenceRecount.units),
          ].join(' ')}
        />
      )}
      {current?.returnedInheritedDecisions && (
        <WarningBox
          tone="warn"
          title={M.returnedInherited.title}
          body={M.returnedInherited.body(
            current.returnedInheritedDecisions.count,
            formatDateTime(current.returnedInheritedDecisions.at) || null,
          )}
        >
          <Link className="link" to={`/p/${project.id}/operate/inspect`}>
            {M.returnedInherited.link}
          </Link>
        </WarningBox>
      )}
      {current?.pendingInheritedReturns ? (
        <WarningBox
          tone="warn"
          title={M.pendingReturns.title}
          body={M.pendingReturns.body(current.pendingInheritedReturns)}
        />
      ) : null}
      {current?.upgradedLinePasses && (
        <WarningBox
          tone="warn"
          title={M.upgradedLine.title}
          body={M.upgradedLine.body(
            current.upgradedLinePasses.withdrawn,
            current.upgradedLinePasses.unverified,
            current.upgradedLinePasses.tracked,
            formatDateTime(current.upgradedLinePasses.at ?? null) || null,
          )}
        />
      )}
      {current?.legacyHistoryHeld && (
        <WarningBox
          tone="warn"
          title={M.legacyHistory.title}
          body={M.legacyHistory.body(
            current.legacyHistoryHeld.photos,
            current.legacyHistoryHeld.lines,
            formatDateTime(current.legacyHistoryHeld.at ?? null) || null,
          )}
        >
          <Link className="link" to={`/p/${project.id}/operate/inspect`}>
            {M.legacyHistory.link}
          </Link>
        </WarningBox>
      )}
      {current?.passesChanged?.map((c) => (
        <div
          className="warn"
          role="group"
          key={c.change}
          aria-label={M.passesChanged.title(c.kind === 'upgrade')}
        >
          <b>{M.passesChanged.title(c.kind === 'upgrade')}</b>
          <p>
            {M.passesChanged.body(
              c.ended,
              c.standing,
              c.lines,
              formatDateTime(c.at) || null,
              c.kind === 'upgrade' ? undefined : (c.notices ?? null),
            )}{' '}
            {c.kind === 'upgrade' ? M.passesChanged.upgradeNote : M.passesChanged.settingNote}
          </p>
          <details className="adv">
            <summary>{M.passesChanged.listLabel}</summary>
            <ul aria-label={M.passesChanged.listLabel}>
              {c.items.map((item) => (
                <li key={item.decisionId}>
                  {M.passesChanged.item(item.name ?? null, item.partId ?? null, item.verdict)}
                </li>
              ))}
            </ul>
          </details>
          <Link
            className="link"
            to={`/p/${project.id}/operate/records?change=${encodeURIComponent(c.change)}`}
          >
            {M.passesChanged.all(c.ended + c.standing)}
          </Link>
        </div>
      ))}
      {current?.singlePersonLinePasses && (
        <div className="warn" role="group" aria-label={M.singleLine.title}>
          <b>{M.singleLine.title}</b>
          <p>
            {M.singleLine.body(
              current.singlePersonLinePasses.count,
              formatDateTime(current.singlePersonLinePasses.at ?? null) || null,
            )}
          </p>
          <ul aria-label={M.singleLine.listLabel}>
            {current.singlePersonLinePasses.items.map((item) => (
              <li key={item.decisionId}>
                {M.singleLine.item(
                  item.name ?? null,
                  item.partId ?? null,
                  item.reviewer ?? null,
                  formatDateTime(item.at ?? null) || null,
                )}
              </li>
            ))}
          </ul>
          {current.singlePersonLinePasses.count > current.singlePersonLinePasses.items.length && (
            <p className="small">
              {M.singleLine.more(
                current.singlePersonLinePasses.count - current.singlePersonLinePasses.items.length,
              )}
            </p>
          )}
        </div>
      )}
      {current?.withdrawnLinePasses && (
        <div className="warn" role="group" aria-label={M.withdrawnLine.title}>
          <b>{M.withdrawnLine.title}</b>
          <p>{M.withdrawnLine.body(current.withdrawnLinePasses.count)}</p>
          <ul aria-label={M.withdrawnLine.listLabel}>
            {current.withdrawnLinePasses.items.map((item) => (
              <li key={item.decisionId}>
                {item.reason && <b>{M.withdrawnLine.reasons[item.reason] ?? item.reason}</b>}
                {item.reason && ' · '}
                {M.withdrawnLine.item(
                  item.name ?? null,
                  item.partId ?? null,
                  formatDateTime(item.at ?? null) || null,
                )}{' '}
                {item.reviewable === false && (
                  <span className="small">{M.withdrawnLine.noPhoto} </span>
                )}
                <Link
                  className="link"
                  to={operatePath(
                    project.id,
                    `inspect/line/${encodeURIComponent(item.decisionId)}`,
                  )}
                >
                  {M.withdrawnLine.link}
                </Link>
              </li>
            ))}
          </ul>
          {current.withdrawnLinePasses.count > current.withdrawnLinePasses.items.length && (
            <p className="small">
              {M.withdrawnLine.more(
                current.withdrawnLinePasses.count - current.withdrawnLinePasses.items.length,
              )}
            </p>
          )}
        </div>
      )}
      {current?.upgradedPassCopies && (
        <WarningBox
          tone={
            current.upgradedPassCopies.missing + current.upgradedPassCopies.waiting > 0
              ? 'warn'
              : 'info'
          }
          title={M.upgradedCopies.title}
          body={M.upgradedCopies.body(
            current.upgradedPassCopies,
            formatDateTime(current.upgradedPassCopies.at) || null,
          )}
        />
      )}
      {current?.stopped && <StoppedNotice stopped={current.stopped} />}
      {!!current?.omittedInspectionCount && (
        <p className="warn" role="status">
          {M.omittedInspections(current.omittedInspectionCount)}
        </p>
      )}
      {current?.waitingInspections?.map((waits) => (
        <WaitingNotice key={waits.reason} waits={waits} inspections={waits.inspections} />
      ))}
      {current?.passCopyIssues && (
        <PassCopyNotice
          project={project}
          issues={current.passCopyIssues}
          onChanged={() => status.refetch()}
        />
      )}
      <LineOriginalsNotice projectId={project.id} admin={admin} />
      {current?.backupScheduleRequired && (
        <WarningBox
          tone="warn"
          title={M.backupSchedule.title}
          body={admin ? M.backupSchedule.admin : M.backupSchedule.body}
        >
          {admin && (
            <Link className="link" to="/admin/storage#backup-title">
              {M.backupSchedule.link}
            </Link>
          )}
        </WarningBox>
      )}
      {status.data?.heldNotices && (
        <WarningBox
          tone="warn"
          title={M.deliveryFailures.heldNotices(status.data.heldNotices.count)}
          body={status.data.heldNotices.message}
        />
      )}
      <DeliveryFailures
        projectId={project.id}
        admin={admin}
        channel="webhook"
        items={alerts}
        retrying={
          status.data?.webhookBlocked ? status.data.heldAlerts : status.data?.retryingAlerts
        }
        blocked={status.data?.webhookBlocked ? 'webhook' : null}
        unavailable={status.isError}
        retry={retry}
      />
      <FailedMailAlerts project={project} />
    </>
  );
}

/** ① 지금 할 일. 검사 목록의 사진, 라인 요청과 표본 묶음은 단위가 다르다. */
function Todo({
  project,
  operating,
  showSamples,
  trends,
}: {
  project: Project;
  operating: boolean;
  showSamples: boolean;
  trends: ReturnType<typeof useOverviewTrends>;
}) {
  const runs = useInspections(project.id);
  const removed = useInspections(project.id, 'deleted');
  const canSearch = Boolean(useApi().trends);
  const admin = useCanAdminister();
  const report = trends.isSuccess && !trends.data.preparing ? trends.data : null;
  const deleted = report?.openDeletedReviews ?? 0;
  const lineCount = report?.openLineReviews;
  const lineClear = lineCount === 0;
  const records = operatePath(project.id, 'records');
  const reviewRecords = canSearch ? records + '?verdict=' + encodeURIComponent('재검') : records;
  const navigate = useNavigate();
  const inspect = project.access?.actions.includes('inspect') ?? true;
  const operate = project.access?.actions.includes('operate') ?? true;
  const { open, active, incomplete, unknownReviews } = inspectionWork(
    runs.isSuccess ? runs.data : [],
    removed.isSuccess ? removed.data : [],
  );
  const { total, waiting, others, trialCount, first, runs: openCount } = reviewQueue(open);
  const trialOnly = total > 0 && trialCount === total;
  const line = useLineQueue(project);
  const linePending = line.enabled && line.query.isPending;
  const lineError = line.enabled && line.query.isError;
  const second = useSecondQueue(project);
  const secondError = second.enabled && second.query.isError;
  const secondPending = second.enabled && !secondError && !second.query.isFetchedAfterMount;

  const field = operating && showSamples ? project.passEvidence?.field : null;
  // 두 번째 확인을 기다리는 수는 담당자와 보기 전용에게만 말한다. 판정하는 검사자에게는 모두 평소의 재검이다.
  const manage = project.access?.actions.includes('manage') ?? true;
  const otherChecks = inspect && !manage ? 0 : (field?.secondChecksPending ?? 0);
  const empty =
    !linePending &&
    !lineError &&
    line.total === 0 &&
    !secondPending &&
    !secondError &&
    second.total === 0 &&
    !otherChecks &&
    !field?.deletedReview;
  const pending = field?.auditPendingKnown === false ? null : field?.auditPending;
  const deadline = formatUnix(field?.pendingDeadline);
  // 기한이 있는 표본은 근거 집계에서 제외된 묶음일 수도 있다.
  const hasSamples = !!deadline || (pending != null && pending > 0);
  const unknown = operating && (!showSamples || pending === null);
  // 운영 모델이 없고 할 일도 없으면 빈 상태 안내 하나로 충분하다
  if (
    !operating &&
    empty &&
    total === 0 &&
    !unknownReviews &&
    !incomplete.length &&
    !deleted &&
    !runs.isError &&
    !removed.isError &&
    (lineClear || trends.isLoading)
  )
    return null;
  return (
    <Card pad className="stack" role="region" aria-labelledby="op-todo">
      <h2 id="op-todo" className="h3">
        {M.todo.title}
      </h2>
      {field?.deletedReview && (
        <p className="small" role="status">
          {field.deletedSecondChecks
            ? deletedInspection.secondChecks(field.deletedSecondChecks)
            : E.field.deletedReview}
        </p>
      )}
      {runs.isError ? (
        <ReadFailure
          error={runs.error}
          message={M.runsFailed}
          retryLabel={M.todo.reload}
          onRetry={() => {
            void runs.refetch();
            if (removed.isError) void removed.refetch();
          }}
        />
      ) : !runs.data ? (
        <p className="small muted" role="status">
          {M.loading}
        </p>
      ) : total > 0 && first ? (
        <div className="op-todo-row">
          <div>
            <p className="op-big">{M.todo.review(total)}</p>
            <p className="small muted">
              {M.todo.reviewRuns(openCount)} · {countScope.inspections}
              {first.pendingFieldReview && <> · {M.todo.archivedReview}</>}
            </p>
            {waiting > 0 && (
              <p className="small">{M.todo.parts(total - waiting, waiting, others)}</p>
            )}
            {unknownReviews && <p className="small">{M.todo.knownOnly}</p>}
            {!inspect && <p className="small muted">{M.todo.readOnly}</p>}
            {trialCount > 0 && (
              <p className="small">
                {trialOnly ? M.todo.trialOnly : M.todo.withTrials(trialCount)}
              </p>
            )}
          </div>
          {inspect && waiting === total ? null : inspect ? (
            <Button
              variant="primary"
              size="big"
              aria-label={
                waiting > 0
                  ? M.todo.startFirstAria(
                      trialOnly ? M.todo.startTrial : M.todo.start,
                      total - waiting,
                    )
                  : trialOnly
                    ? M.todo.startTrialAria(total)
                    : M.todo.startAria(total)
              }
              onClick={() =>
                navigate(operatePath(project.id, `inspect/${first.id}`), {
                  state: reviewEntryState,
                })
              }
            >
              {trialOnly ? M.todo.startTrial : M.todo.start}
            </Button>
          ) : (
            <Link className="btn" to={operatePath(project.id, `inspect/${first.id}`)}>
              {trialOnly ? M.todo.viewTrial : M.todo.viewRun}
            </Link>
          )}
        </div>
      ) : !empty || !lineClear || unknownReviews ? null : hasSamples ? (
        <div className="op-todo-row">
          <p>{M.todo.samplesElsewhere}</p>
          <Link className="btn" to={records}>
            {M.todo.records}
          </Link>
        </div>
      ) : unknown || deleted > 0 || incomplete.length > 0 || !removed.isSuccess ? null : (
        <div className="op-todo-row">
          <p>{active ? M.todo.noReviewYet : M.todo.none}</p>
          {operate && (
            <Button onClick={() => navigate(operatePath(project.id, 'inspect'))}>
              {M.todo.startInspection}
            </Button>
          )}
        </div>
      )}
      {(linePending || secondPending) && !runs.isPending && (
        <p className="small muted" role="status">
          {M.loading}
        </p>
      )}
      {lineError ? (
        <div className="row">
          <FormError>{M.todo.lineError}</FormError>
          <Button size="sm" onClick={() => void line.query.refetch()}>
            {common.retry}
          </Button>
        </div>
      ) : (
        line.first && (
          <div className="op-todo-row">
            <div>
              <p className="op-big">
                {(line.withoutPhoto ? M.todo.lineRecords : M.todo.linePhotos)(line.total)}
              </p>
              <p className="small muted">
                {line.withoutPhoto ? M.todo.lineNoPhoto(line.withoutPhoto) : M.todo.linePhotoScope}
              </p>
            </div>
            <Button
              variant={total > waiting ? 'default' : 'primary'}
              size="big"
              aria-label={(line.withoutPhoto ? M.todo.lineRecordsStartAria : M.todo.lineStartAria)(
                line.total,
              )}
              disabled={line.open.isPending}
              onClick={() => line.first && line.open.mutate(line.first)}
            >
              {M.todo.lineStart}
            </Button>
          </div>
        )
      )}
      {line.open.error && <FormError>{line.open.error.message}</FormError>}
      {secondError ? (
        <div className="row">
          <FormError>{M.todo.secondError}</FormError>
          <Button
            size="sm"
            onClick={() => void second.query.refetch()}
            disabled={second.query.isFetching}
          >
            {common.retry}
          </Button>
        </div>
      ) : second.first ? (
        <div className="op-todo-row">
          <div>
            <p className="op-big">{M.todo.second(second.total)}</p>
            <p className="small muted">
              {M.todo.secondScope}
              {total > 0 && <> {M.todo.secondIncluded}</>}
            </p>
            {second.trialCount > 0 && <Pill tone="warn">{O.trial.count(second.trialCount)}</Pill>}
          </div>
          <Button
            variant={total > waiting || line.total ? 'default' : 'primary'}
            size="big"
            aria-label={M.todo.secondStartAria(second.total)}
            disabled={second.open.isPending}
            onClick={() => second.first && second.open.mutate(second.first)}
          >
            {M.todo.secondStart}
          </Button>
        </div>
      ) : (
        !secondPending &&
        !field?.deletedReview &&
        otherChecks > 0 && <p className="small">{M.todo.secondElsewhere(otherChecks)}</p>
      )}
      {second.open.error && <FormError>{second.open.error.message}</FormError>}
      {unknownReviews && (
        <div className="op-todo-row trends-caution">
          <p role="status">{M.todo.unknownReviews}</p>
          <Link className="btn sm" to={operatePath(project.id, 'inspect')}>
            {M.todo.runList}
          </Link>
        </div>
      )}
      {incomplete.length > 0 && (
        <UnprocessedRuns
          key={project.id}
          items={incomplete}
          projectId={project.id}
          admin={admin}
          operate={operate}
        />
      )}
      {!runs.isError &&
        (removed.isError ? (
          <ReadFailure
            error={removed.error}
            message={M.todo.deletedFailed}
            onRetry={() => void removed.refetch()}
          />
        ) : (
          runs.isSuccess &&
          removed.isPending && (
            <p role="status" className="small muted">
              {M.loading}
            </p>
          )
        ))}
      {(incomplete.length > 0 || removed.isError) &&
        total === 0 &&
        operate &&
        operating &&
        runs.isSuccess &&
        lineClear &&
        !unknown &&
        !deleted &&
        !hasSamples && (
          <div className="row">
            <Link className="link small" to={operatePath(project.id, 'inspect')}>
              {M.todo.startInspection}
            </Link>
          </div>
        )}
      {!lineClear &&
        (trends.isError ? (
          <ReadFailure
            error={trends.error}
            message={M.todo.lineFailed}
            onRetry={() => void trends.refetch()}
          />
        ) : trends.isLoading || trends.data?.preparing ? (
          <p role="status" className="small muted">
            {trends.isLoading ? M.todo.linePending : M.todo.linePreparing}
          </p>
        ) : (
          <div className="op-todo-row">
            {lineCount != null && Number.isSafeInteger(lineCount) && lineCount > 0 ? (
              <div>
                <p>
                  <b className="op-big">{M.todo.line(lineCount)}</b>{' '}
                  <span className="small muted">{M.todo.lineScope}</span>
                </p>
                <p className="small muted">{M.todo.lineDetails}</p>
                {line.total > 0 && line.total !== lineCount && (
                  <p className="small muted">{countScope.lineAll}</p>
                )}
                <p className="small">{M.todo.lineHold}</p>
              </div>
            ) : (
              <p role="status">{M.todo.lineUnknown}</p>
            )}
            <Link className="btn" to={reviewRecords}>
              {M.todo.records}
            </Link>
          </div>
        ))}
      {deleted > 0 && (
        <div className="op-todo-row trends-caution">
          <div>
            <p>
              <strong>{M.todo.deleted(deleted, !!report?.uncertainRecords)}</strong>{' '}
              <span className="small muted">{M.todo.lineScope}</span>
            </p>
            <p className="small">{M.todo.deletedNote(admin)}</p>
          </div>
          {lineClear && (
            <div className="row">
              <Link className="btn" to={reviewRecords}>
                {M.todo.deletedRecords}
              </Link>
              {total === 0 && operating && operate && runs.isSuccess && !unknown && !hasSamples && (
                <Link className="link" to={operatePath(project.id, 'inspect')}>
                  {M.todo.startInspection}
                </Link>
              )}
            </div>
          )}
        </div>
      )}
      {hasSamples ? (
        <div className="small">
          <p>
            <b>{pending && pending > 0 ? M.todo.samples(pending) : M.todo.pendingOnly}</b> ·{' '}
            {deadline ? M.todo.samplesDeadline(deadline) : M.todo.samplesNoDeadline}
          </p>
          <p className="muted">{M.todo.samplesNote}</p>
        </div>
      ) : unknown ? (
        <p role="status">{M.todo.samplesUnknown}</p>
      ) : null}
    </Card>
  );
}

/**
 * ② 상태: 운영 모델(지정 시각·지정한 사람)과 자동 합격. 자동 합격 근거가 운영 모델의 것이 아니면 말하지 않는다.
 */
function Status({
  project,
  clock,
  activeId,
  inputs,
  refreshModel,
  checkCriterion,
  evidenceError,
  refreshEvidence,
}: {
  project: Project;
  clock?: InputClock;
  activeId: string | null;
  inputs: UseQueryResult<OperationsStatus>;
  refreshModel: (() => void) | undefined;
  checkCriterion: (() => void) | undefined;
  evidenceError: unknown;
  refreshEvidence: (() => void) | undefined;
}) {
  const models = useModels(project.id);
  const catalogue = useTrainingCatalogue(project.id).data?.models;
  const history = useDesignations(project.id);
  const settings = useFieldSettings(project.id);
  const hours = settings.isSuccess ? settings.data?.fieldPendingHours : undefined;
  const keyName = lineKeyNames(inputs.data?.lineKeys ?? []);
  const person = usePersonName();
  const entry = history.data?.items.find((e) => e.modelId === activeId);
  const modelName = (id: string) => {
    const listed = models.data?.items.find((item) => item.id === id);
    const saved = history.data?.items.find((item) => item.modelId === id);
    const number = recordedModelName(null, id);
    const title = listed
      ? modelTitle(listed, catalogue)
      : recordedModelName(saved?.modelDisplayName, id);
    return title === number ? title : `${title} (${number})`;
  };
  const limit = useFieldLimit(project, activeId);
  const e = project.passEvidence;
  const own = e && (e.modelId === null || e.modelId === activeId);
  const areaHold = inputs.isSuccess ? inputs.data.passCriterion?.regionHold : null;
  const reentry = own && e.reason === 'redesignation_confirmation_required';
  const state = reentry ? 'held' : own ? evidenceState(e) : null;
  // 저장 평가의 사진 수와 분리한다. 재지정 보류 중에는 재지정 이후의 확인 수만 먼저 보인다.
  const field = !reentry && activeId && e?.modelId === activeId ? e.field : null;
  const sample = own ? fieldSample(e) : null;
  const suggestsPass = state === 'open' || state === 'released' || state === 'unverified';
  const openUncertain =
    !!checkCriterion ||
    (suggestsPass && (!inputs.isSuccess || inputs.data.passCriterion?.rule === 'held')) ||
    (state === 'open' && e && !supportsOpenSummary(e, project.missRateTarget));
  const missed = field && sample ? sample.missed : null;
  const unconfirmedMiss =
    !reentry && own && !sample && ((field?.missed ?? 0) > 0 || (e.misses ?? 0) > 0);
  const hasGroups = !!(field && (sample?.defects || field.approximateUnits));
  const team = useAccount() !== null;
  const stopped = Boolean(activeId && inputs.data?.modelFilesChangedAt);
  // 위의 알림이 이유와 다시 지정하는 단추를 보이므로 상태 칸에서 같은 말을 되풀이하지 않는다.
  const alerts = inputs.data
    ? inputAlerts(inputs.data, modelName, team, clock).filter(
        ({ key }) => !(activeId && key === 'model_files_changed'),
      )
    : [];
  if (!refreshModel && !activeId && alerts.length === 0) return null;
  return (
    <Card pad className="stack" role="region" aria-labelledby="op-status">
      <h2 id="op-status" className="h3" tabIndex={-1}>
        {M.state.title}
      </h2>
      <InputWarnings
        key={'inputs-' + project.id}
        project={project}
        inputs={inputs}
        alerts={alerts}
        blocked={!!refreshModel || !!refreshEvidence}
        active={!!activeId && !refreshModel}
      />
      {storageWarning(inputs.error) ? (
        <p className="warn" role="status">
          {M.state.notMeasured}
        </p>
      ) : refreshModel ? (
        <RetryNotice message={M.passCriterion.modelChanged} onRetry={refreshModel} />
      ) : refreshEvidence ? (
        <ReadFailure
          error={evidenceError}
          message={M.state.evidenceFailed}
          onRetry={refreshEvidence}
        />
      ) : (
        <dl className="facts-list">
          {inputs.data?.lineKeys
            .filter((key) => key.state !== 'stopped')
            .map((key) => (
              <Fragment key={key.id}>
                <dt>
                  {M.inputs.lineKey(keyName(key))}
                  {key.lastPhotoAt && <div className="small muted">{inputZone(clock)}</div>}
                </dt>
                <dd>
                  {key.lastPhotoAt === null
                    ? M.inputs.lineKeyNone
                    : M.inputs.lineKeyPhoto(
                        operationStamp(key.lastPhotoAt, clock?.timeZone ?? 'UTC'),
                      )}
                </dd>
              </Fragment>
            ))}
          <dt>{M.state.model}</dt>
          <dd>
            <b>{activeId ? modelName(activeId) : M.state.noModel}</b>{' '}
            {stopped && <OperatingPill stopped />}{' '}
            {entry && (
              <span className="muted">
                {M.state.designated(
                  formatDateTime(entry.at) ?? entry.at,
                  entry.actor === 'server' ? H.server : person(entry.actor),
                )}
              </span>
            )}{' '}
            <Link className="link" to={operatePath(project.id, 'model')}>
              {M.state.history}
            </Link>
          </dd>
          {stopped && project.classificationMode !== 'sorting' && (
            <>
              <dt>{M.state.autoPass}</dt>
              <dd>
                <Pill tone={TONE.held}>{E.state.held}</Pill> {O.filesChanged.short}
              </dd>
            </>
          )}
          {!stopped &&
            !e &&
            activeId &&
            project.classificationMode !== 'sorting' &&
            (project.passState || project.task === 'goodbad' || project.task === 'kinds') && (
              <>
                <dt>{M.state.autoPass}</dt>
                <dd>
                  {limit ? (
                    <>
                      <Pill tone="warn">{E.state.held}</Pill> {limit}
                    </>
                  ) : project.passState === 'unknown' ? (
                    <span className="pass-flag unknown">{home.passUnknown}</span>
                  ) : project.passState === 'held' ? (
                    <>
                      <Pill tone="warn">{E.state.held}</Pill> {M.state.notEvaluated}
                    </>
                  ) : inputs.isSuccess &&
                    inputs.data.activeModelId === activeId &&
                    inputs.data.passCriterion?.rule === 'held' &&
                    readableCriterion(inputs.data.passCriterion, activeId) ? (
                    <>
                      <Pill tone="warn">{E.state.held}</Pill> {M.passCriterion.held}
                    </>
                  ) : (
                    <span className="muted">
                      {inputs.isLoading ? M.loading : M.state.notMeasured}
                    </span>
                  )}
                </dd>
              </>
            )}
          {!stopped && e && project.classificationMode !== 'sorting' && (
            <>
              <dt>{M.state.autoPass}</dt>
              <dd>
                {inputs.isError ? (
                  <span className="form-error">{M.state.unavailable}</span>
                ) : areaHold ? (
                  <>
                    <Pill tone={TONE.held}>{E.state.held}</Pill> {region.status.hold[areaHold]}{' '}
                    {project.access && !project.access.actions.includes('operate') ? (
                      <ReadOnlyEvidence
                        evidence={e}
                        groupingShown={false}
                        label={M.state.evidence}
                      />
                    ) : (
                      <Link className="link region-check-link" to={evidencePath(project.id)}>
                        {M.state.evidence}
                      </Link>
                    )}
                  </>
                ) : suggestsPass && inputs.isPending ? (
                  <span role="status" className="muted">
                    {M.state.checkingEvidence}
                  </span>
                ) : own && state ? (
                  <>
                    <Pill tone={openUncertain ? 'warn' : TONE[state]}>
                      {openUncertain ? M.state.checkEvidence : E.state[state]}
                    </Pill>{' '}
                    {openUncertain ? (
                      <span role="status">
                        {checkCriterion ? M.state.conflictingEvidence : M.state.openUncertain}
                        {checkCriterion && (
                          <>
                            {' '}
                            <Button size="sm" onClick={checkCriterion}>
                              {M.passCriterion.check}
                            </Button>
                          </>
                        )}
                      </span>
                    ) : reentry ? (
                      <>
                        {M.state.reentryHold(e.reentry)}{' '}
                        <Link
                          className="link"
                          to={helpPath('auto-pass', '이전-운영-모델을-다시-지정할-때')}
                        >
                          {M.state.reentryHelp}
                        </Link>
                        {e.reentry && (
                          <p className="muted small">{M.state.reentryCounts(e.reentry)}</p>
                        )}
                      </>
                    ) : (
                      (limit ?? evidenceSummary(e, person))
                    )}{' '}
                    {missed !== null && missed > 0 && (
                      <p role="status">
                        <strong className="hold-line miss">{M.state.fieldMisses(missed)}</strong>
                      </p>
                    )}
                    {unconfirmedMiss && (
                      <p role="status" className="hold-line miss">
                        {M.state.inconsistentMiss}
                      </p>
                    )}
                    {hasGroups && field && (
                      <FieldGroupingNote approximate={field.approximateUnits} />
                    )}
                    {project.access && !project.access.actions.includes('operate') ? (
                      <ReadOnlyEvidence
                        evidence={e}
                        groupingShown={hasGroups}
                        label={reentry ? M.state.cumulativeEvidence : M.state.evidence}
                      />
                    ) : (
                      <Link className="link" to={evidencePath(project.id)}>
                        {reentry ? M.state.cumulativeEvidence : M.state.evidence}
                      </Link>
                    )}
                  </>
                ) : (
                  <span className="muted">{M.state.otherModel}</span>
                )}
              </dd>
              {inputs.isSuccess &&
                field &&
                field.auditPendingKnown !== false &&
                (field.auditPending ?? 0) > 0 &&
                !formatUnix(field.pendingDeadline) &&
                typeof hours === 'number' &&
                Number.isSafeInteger(hours) &&
                hours > 0 && (
                  <>
                    <dt>{M.state.newSamples}</dt>
                    <dd>{M.state.newSamplesDeadline(hours)}</dd>
                  </>
                )}
            </>
          )}
        </dl>
      )}
    </Card>
  );
}

const watching = (r: InspectionRun) => Boolean(r.watch) && isOpenRun(r) && !r.deletedAt;

/** ③ 입력: 실행 중인 실시간 검사와 라인 판정의 오늘 마지막 시각 (결정 기록에서) */
function Inputs({
  project,
  activeId,
  partial,
}: {
  project: Project;
  activeId: string;
  partial: boolean;
}) {
  const runs = useInspections(project.id);
  const today = useToday(project.id);
  const site = useApi().site;
  const navigate = useNavigate();
  const manage = project.access?.actions.includes('manage') ?? true;
  const watches = (runs.data ?? []).filter(watching);
  const last = (runId: string) => {
    if (today.isError) return M.inputs.unknown;
    if (!today.data) return today.isLoading ? M.inputs.loading : null;
    if (today.data.capped || today.data.excluded || partial) return M.inputs.partial;
    const at = today.data.counts.lastByRun.get(runId);
    if (!at) return M.inputs.noneToday;
    const time = operationStamp(at, today.data.timeZone)?.slice(11);
    return time ? M.inputs.watchLast(time) : M.inputs.unknown;
  };
  return (
    <Card pad className="stack" role="region" aria-labelledby="op-inputs">
      <h2 id="op-inputs" className="h3">
        {M.inputs.title}
      </h2>
      {today.data && !today.isError && (
        <p className="small muted">{M.today.zone(today.data.timeZone, today.data.legacy)}</p>
      )}
      {runs.isError ? (
        <ReadFailure
          error={runs.error}
          message={M.inputs.failed}
          retryLabel={M.inputs.reload}
          onRetry={() => void runs.refetch()}
        />
      ) : runs.isPending ? (
        <p role="status">{M.loading}</p>
      ) : watches.length === 0 ? (
        <div className="op-todo-row">
          <p className="muted">{M.inputs.noWatch}</p>
          {manage ? (
            <Button size="sm" onClick={() => navigate(operatePath(project.id, 'inspect/watch'))}>
              {M.inputs.startWatch}
            </Button>
          ) : (
            <p className="small muted">
              {M.inputs.startWatch} · {permission.manage}
            </p>
          )}
        </div>
      ) : (
        <ul className="op-list">
          {watches.map((r) => {
            const waiting = unprocessedCount(r);
            const interrupted = isInterruptedWatch(r);
            const markers = markerWait(r);
            const label = `${M.inputs.watch} · ${r.watch?.folder ?? formatRunName(r.createdAt, r.id)}`;
            return (
              <li key={r.id}>
                <span className="op-list-main">
                  <b>{label}</b>
                  <Pill
                    tone={
                      interrupted
                        ? 'bad'
                        : r.state === 'running' && !waitsToStore(r)
                          ? 'ok'
                          : 'warn'
                    }
                  >
                    {waitsToStore(r) ? runStateText(r) : (M.inputs.watchState[r.state] ?? r.state)}
                  </Pill>
                  {r.modelId !== activeId && <Pill tone="warn">{M.inputs.otherModel}</Pill>}
                </span>
                <span className="small muted">
                  {[
                    last(r.id),
                    r.state === 'paused' ? M.inputs.pausedCount : null,
                    interrupted
                      ? null
                      : waiting === null
                        ? M.inputs.queueUnknown
                        : M.inputs.queue(waiting),
                    !interrupted && markers !== undefined && markers !== 0
                      ? stoppedRun.markers(markers)
                      : null,
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </span>
                <Link
                  className="btn sm"
                  to={operatePath(project.id, `inspect/${r.id}`)}
                  aria-label={M.inputs.openAria(label)}
                >
                  {M.inputs.open}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
      {runs.isSuccess && watches.length > 0 && <p className="small muted">{M.inputs.watchNote}</p>}
      {site && (
        <p className="small">
          <b>{M.inputs.line}</b>{' '}
          <span className="muted">
            {today.isError
              ? M.inputs.unknown
              : !today.data
                ? M.inputs.loading
                : today.data.capped || today.data.excluded || partial
                  ? M.inputs.partial
                  : today.data.counts.lineLast
                    ? M.inputs.lineLast(
                        operationStamp(today.data.counts.lineLast, today.data.timeZone)?.slice(
                          11,
                        ) ?? M.inputs.unknown,
                      )
                    : M.inputs.lineNone}
          </span>{' '}
          <LineResponseLink projectId={project.id} />
        </p>
      )}
    </Card>
  );
}

/** ④ 오늘 검사: 결정 기록을 센 값. 서버가 결정 기록을 주지 않으면 그렇다고 말한다. */
function Today({ project, uncertain }: { project: Project; uncertain: number | null }) {
  const today = useToday(project.id);
  const site = useApi().site;
  return (
    <Card pad className="stack" role="region" aria-labelledby="op-today">
      <div className="row between">
        <h2 id="op-today" className="h3">
          {M.today.title}
        </h2>
        <span className="small muted">
          {today.data &&
            !today.isError &&
            M.today.since(today.data.day, today.data.timeZone, today.data.legacy)}
        </span>
      </div>
      {!site ? (
        <p className="muted">{M.today.unavailable}</p>
      ) : today.isError ? (
        <ReadFailure
          error={today.error}
          message={
            today.error instanceof ApiError && today.error.code === 'decision_summary_unavailable'
              ? today.error.message // 어느 기록인지 서버 문장이 말한다
              : M.today.failed
          }
          onRetry={() => void today.refetch()}
        />
      ) : !today.data ? (
        <p className="small muted" role="status">
          {M.today.loading}
        </p>
      ) : (
        <>
          {uncertain === null && (
            <p className="small warn" role="status">
              {M.today.unverified}
            </p>
          )}
          <TodayFigures state={today.data} projectId={project.id} uncertain={uncertain} />
        </>
      )}
    </Card>
  );
}

/** 이름을 다 적지 않고 보이는 기록 수 */
const UNREADABLE_SHOWN = 5;

function TodayFigures({
  state,
  projectId,
  uncertain,
}: {
  state: TodayState;
  projectId: string;
  uncertain: number | null;
}) {
  const c = state.counts;
  const incomplete = state.excluded || (uncertain ?? 0) > 0;
  const lowerBound = state.capped || incomplete;
  if (!lowerBound && c.inspected === 0 && c.trial === 0 && uncertain === null) return null;
  if (!lowerBound && c.inspected === 0 && c.trial === 0)
    return <p className="muted">{M.today.empty}</p>;
  const n = lowerBound ? M.today.atLeast : M.today.count;
  const day = state.day;
  return (
    <>
      {incomplete && (
        <p className="warn small" role="status">
          {uncertain ? M.today.minimum(uncertain) : M.today.incomplete}
        </p>
      )}
      {state.capped && (
        <p className="warn small" role="status">
          {M.today.capped(state.read)}
        </p>
      )}
      {(c.unreadable?.length ?? 0) > 0 && (
        <div className="warn small" role="status">
          <p>{M.today.unreadable(c.unreadable!.length)}</p>
          <ul aria-label={M.today.unreadableList}>
            {c.unreadable!.slice(0, UNREADABLE_SHOWN).map((id) => {
              const cut = id.lastIndexOf('-');
              const run = cut > 0 ? id.slice(0, cut) : id;
              return (
                <li key={id}>
                  <span title={id}>{formatShortId(run) + id.slice(run.length)}</span>{' '}
                  <Link
                    className="link"
                    to={operatePath(projectId, `inspect/${encodeURIComponent(run)}`)}
                  >
                    {M.passCopy.link}
                  </Link>
                </li>
              );
            })}
          </ul>
          {c.unreadable!.length > UNREADABLE_SHOWN && (
            <p>{M.passCopy.more(c.unreadable!.length - UNREADABLE_SHOWN)}</p>
          )}
        </div>
      )}
      <div
        className={
          'stat-row op-stats' +
          (c.sorted > 0 ? ' with-sorting' : '') +
          (c.trial > 0 ? ' with-trial' : '')
        }
      >
        <div>
          <b>{n(c.inspected)}</b>
          <span>{T.operating}</span>
        </div>
        {c.trial > 0 && (
          <div>
            <b>{n(c.trial)}</b>
            <span>{T.trial}</span>
          </div>
        )}
        <div>
          <b>{n(c.pass)}</b>
          <span>{M.today.pass}</span>
        </div>
        <div>
          <b>{n(c.fail)}</b>
          <span>{M.today.fail}</span>
        </div>
        {c.sorted > 0 && (
          <div>
            <b>{n(c.sorted)}</b>
            <span>{M.today.sorted}</span>
          </div>
        )}
        <div>
          <b>{n(c.waiting)}</b>
          <span>{M.today.waiting}</span>
        </div>
        <div>
          <b>{n(c.confirmed)}</b>
          <span>{M.today.confirmed}</span>
        </div>
      </div>
      <p className="small muted">
        {c.trial > 0 && T.apart + ' '}
        {M.today.note}{' '}
        <Link
          className="link"
          to={
            operatePath(projectId, 'records') +
            '?' +
            recordsQuery({ from: day, to: day }) +
            '&newest=1'
          }
        >
          {M.today.records}
        </Link>
      </p>
    </>
  );
}
