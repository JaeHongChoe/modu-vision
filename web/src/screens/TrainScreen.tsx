import { UnseenComparison } from './train/UnseenComparison';
import { retainedProject } from '../api/projectFile';
import { useTrainingAction } from './train/trainingAction';
import { sbStart } from '../messages.sbStart';
import { startChecks } from '../messages.startChecks';
import { onePress, accounts, server } from '../messages';
import { MaskRecoveryNotice } from './data/MaskRecoveryNotice';
import { usePersonName } from './TeamSession';
import { weak as W } from '../messages.weak';
import { Fragment, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { AllowanceLine } from '../components/AllowanceLine';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import {
  ApiError,
  keys,
  useCancelTraining,
  useCancelSearch,
  useCanAdminister,
  useCapabilities,
  useDataset,
  useMarkStep,
  isActiveSearch,
  waitingCandidate,
  useProject,
  useSearch,
  useStartTraining,
  useStartSearch,
  useTrainingJob,
  useAutomaticEstimate,
  useTrainingPlan,
  type Speed,
  type TrainingRun,
} from '../api';
import { Button, LinkButton } from '../components/Button';
import { ConfirmDialog } from '../components/Dialogs';
import { PageHeading } from '../components/PageHeading';
import { Segmented } from '../components/Segmented';
import { ErrorBlock, PageState } from '../components/StateMessage';
import { storageWarning } from '../api/errors';
import { StepList } from '../components/StepList';
import { Card } from '../components/Card';
import { useToast } from '../components/Toast';
import { WarningBox } from '../components/Warning';
import { PendingLabelChecks } from './train/PendingLabelChecks';
import {
  DesignationBlockerNote,
  DuplicateConflictNote,
  EvaluationNote,
  HeldOutNote,
  PassLineNote,
  LargePhotoNote,
  StartConfirmation,
  ScratchNote,
} from './train/StartChecks';
import { rounds as RO } from '../messages.rounds';
import { trainingEstimateSeconds } from '../domain/training';
import { classificationWarnings, editorDuplicateWarning, fewestPhotos } from '../domain/checks';
import { formatClock } from '../domain/format';
import {
  candidateTime,
  searchTime,
  trainingTime,
  type AutomaticPosition,
} from '../domain/progress';
import { progress as P } from '../messages.progress';
import { TASKS, hasTrainedModel, setupTask, trainingTask } from '../domain/tasks';
import { anomaly as A, app, common, errors, train as M, training as T } from '../messages';
import { usePageTitle } from '../usePageTitle';
import { gpu as G } from '../messages.line';
import { ReadingTrain } from './reading/ReadingTrain';
import { EnhancementTrain } from './enhancement/EnhancementTrain';
import { operatePath } from './operation/paths';
import { operation, overview } from '../messages.operation';
import { NormalLabelLink } from './operation/PassSettings';
import { SearchProgress } from './train/SearchPanel';
import { ImproveEntry } from './train/ImproveEntry';
import { record as R } from '../messages.record';
import { home as H } from '../messages.home';
import { labelSize, reviewedPhotosByClass } from '../domain/dataset';
import { trainingState as S } from '../messages.trainingState';
import { sfTrain as SF } from '../messages.sfTrain';
import { trainingsAhead } from '../api/trainingWait';
import {
  DeviceProblemNote,
  FailureReason,
  LastTrainingNote,
  LocationNotice,
  PretrainedMissingNote,
  TrainingBlocked,
  TrainingHistory,
  TrainingStatusUnknown,
  runTime,
  unfinished,
} from '../components/TrainingNotices';
import { SegmentationPretrainedNotice } from '../components/PretrainedPath';
import type { Dataset } from '../api';
import { TrainingCurvesSection, TrainingCurvesView } from './train/TrainingCurves';

import { dot, stepItems } from './train/trainingSteps';

type TrainProps = { onDataReady: (ready: boolean) => void };

/** 3. 만들기 */
export function TrainScreen(props: TrainProps) {
  const { projectId = '' } = useParams();
  const project = useProject(projectId);
  if (project.data?.task === 'reading')
    return <ReadingTrain key={projectId} project={project.data} />;
  if (project.data?.task === 'enhancement')
    return <EnhancementTrain project={project.data} embedded />;
  return <GenericTrainScreen {...props} />;
}

/** 학습 중에는 기록을 감추되, 펼친 행과 누르던 단추는 같은 프로젝트 안에서 유지한다. */
function TrainingPage({
  projectId,
  children,
  showHistory = false,
  afterHistory,
  fallback,
}: {
  projectId: string;
  children?: ReactNode;
  showHistory?: boolean;
  afterHistory?: ReactNode;
  fallback?: ReactNode;
}) {
  return (
    <>
      {fallback}
      <section className="screen s3" style={fallback ? { display: 'none' } : undefined}>
        {children}
        <TrainingHistory key={projectId} projectId={projectId} hidden={!showHistory} />
        {afterHistory}
      </section>
    </>
  );
}

function GenericTrainScreen({ onDataReady }: TrainProps) {
  const person = usePersonName();
  const { projectId = '' } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const project = useProject(projectId);
  usePageTitle(app.steps.train, project.data?.name);
  const markStep = useMarkStep(projectId);
  const start = useStartTraining(projectId);
  const searchStart = useStartSearch(projectId, '학습이');
  const [ownSearch, setOwnSearch] = useState<string>();
  const pending = start.isPending || searchStart.isPending;
  const startError = start.error ?? searchStart.error;
  const cancel = useCancelTraining(projectId);
  const cancelSearch = useCancelSearch(projectId);
  const qc = useQueryClient();

  const action = useTrainingAction(project.data);
  const caps = useCapabilities();
  const admin = useCanAdminister();
  const defaultSpeed = caps.speeds.includes('보통') ? '보통' : (caps.speeds[0] ?? '보통');
  const [speed, setSpeed] = useState<Speed>(defaultSpeed);
  const [imageSize, setImageSize] = useState<string>(M.imageSizeOptions[0]);
  const [device, setDevice] = useState<string>(M.deviceOptions[0]);
  // 고급 학습 화면에서 시작한 학습은 그 작업 번호를 넘겨 받는다.
  const handedJob = (useLocation().state as { jobId?: string } | null)?.jobId;
  const [startedJobId, setStartedJobId] = useState<string | undefined>(handedJob);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [sawRunning, setSawRunning] = useState(false);
  const searchState = useSearch(projectId, ownSearch ?? project.data?.latestSearchId);
  const searchJob = searchState.data;
  const searchActive = searchJob !== undefined && isActiveSearch(searchJob.state);

  useEffect(() => {
    if (searchJob?.automatic && searchActive) setOwnSearch(searchJob.id);
  }, [searchJob, searchActive]);
  const plan = useTrainingPlan(projectId, speed);
  const ready =
    !!plan.data &&
    plan.data.photoCount > 0 &&
    !plan.data.blockedReason &&
    !plan.data.conflictingDuplicates;
  useLayoutEffect(() => {
    onDataReady(ready);
    return () => onDataReady(true);
  }, [onDataReady, ready]);
  // 사전 학습 파일 없이 시작하는 분류 학습은 길이가 하나뿐이다. 강도를 고르지 않고, 서버가 후보 하나로 접수한다.
  const scratch = plan.data?.fromNothing;
  // 다른 후보만 처음부터 시작하게 되는 서버에서도 후보는 기본 모델 하나다.
  const onlyDefault = !scratch && Boolean(plan.data?.singleReason);
  useLayoutEffect(() => {
    if (!(scratch || onlyDefault) || speed === defaultSpeed) return;
    // 강도를 바꾼 사이에 후보 구성이 달라졌다면 이전 기본값의 예상 시간도 다시 확인한다.
    void qc.invalidateQueries({ queryKey: keys.plan(projectId, defaultSpeed) });
    setSpeed(defaultSpeed);
    setConfirmed(false);
  }, [scratch, onlyDefault, speed, defaultSpeed, qc, projectId]);
  const maxRuns = scratch || onlyDefault ? 2 : speed === '빠르게' ? 1 : speed === '보통' ? 2 : 4;
  const automatic = useAutomaticEstimate(
    projectId,
    maxRuns,
    !scratch &&
      !onlyDefault &&
      maxRuns > 1 &&
      caps.trainingEstimate &&
      plan.data !== undefined &&
      !plan.data.blockedReason &&
      !plan.data.conflictingDuplicates?.count,
  );
  const dataset = useDataset(projectId);
  const duplicate = editorDuplicateWarning(dataset.data);
  const imbalanceWarning =
    dataset.data?.kind === 'classification' && !dataset.data.anomaly
      ? classificationWarnings(dataset.data, project.data?.normalLabel ?? null).find(
          (w) => w.id === 'imbalance',
        )
      : undefined;
  const jobId = startedJobId ?? project.data?.jobId;
  const training = useTrainingJob(jobId);
  const latestJob = training.data;
  // 프로젝트가 아직 지난 학습의 작업 번호를 보낼 때가 있습니다. 이번 후보로 확인되기 전에는 그 장수와 단계를 표시하지 않습니다.
  const automaticRunning = Boolean(searchJob?.automatic && searchActive);
  const candidateIndex =
    searchJob?.candidates.findIndex(
      (c) => c.jobId != null && c.jobId === (latestJob?.sourceId ?? latestJob?.id),
    ) ?? -1;
  const job = automaticRunning && candidateIndex < 0 ? undefined : latestJob;

  const projectWarning = storageWarning(project.error);
  const progressError =
    projectWarning ??
    storageWarning(training.error) ??
    storageWarning(searchState.error) ??
    (job?.status === 'running' || job?.status === 'stopping' || project.data?.status === 'training'
      ? training.error?.message
      : null) ??
    (searchActive || ownSearch ? searchState.error?.message : null);
  const marked = useRef(false);
  useEffect(() => {
    if (!marked.current && project.data) {
      marked.current = true;
      if (!project.data.reached.includes('train')) markStep.mutate('train');
    }
  }, [project.data, markStep]);

  useEffect(() => {
    if (job?.status === 'running' && !searchActive && !ownSearch) setSawRunning(true);
  }, [job?.status, searchActive, ownSearch]);

  const askCancel = (id: string) =>
    cancel.mutate(id, {
      // 서버가 멈춘 것을 확인하기 전에는 "멈췄다"고 말하지 않는다.
      onSuccess: (j) => toast(j.status === 'cancelled' ? M.toastStopped : M.toastStopping),
      onError: (e) => toast(e instanceof ApiError ? e.message : M.stopFailed),
    });

  // 다 끝나면 잠깐 "학습 완료"를 보여 주고 결과 화면으로 넘어간다.
  const finishedHere = job?.status === 'done' && sawRunning && !searchActive && !ownSearch;
  useEffect(() => {
    const automaticDone =
      ownSearch &&
      searchJob?.id === ownSearch &&
      searchJob.state === 'done' &&
      searchJob.selectedModelId &&
      (!project.data?.activeModelId || project.data.activeModelId === searchJob.selectedModelId);
    if (progressError || (!finishedHere && !automaticDone)) return;
    const t = setTimeout(() => {
      const completed = automaticDone ? searchJob?.selectedModelId : (job?.sourceId ?? job?.id);
      navigate(
        project.data?.activeModelId && completed && completed !== project.data.activeModelId
          ? `/p/${projectId}/result/model/${encodeURIComponent(completed)}`
          : `/p/${projectId}/result`,
      );
      // 결과 화면 자체가 완료를 보여 준다. 읽기 프로그램에만 이동을 알린다.
      toast(M.doneToast, undefined, 'announce');
    }, 1400);
    return () => clearTimeout(t);
  }, [
    finishedHere,
    job?.sourceId,
    job?.id,
    navigate,
    ownSearch,
    progressError,
    project.data?.activeModelId,
    projectId,
    searchJob,
    toast,
  ]);

  if (project.isError && !retainedProject(project) && !projectWarning)
    return (
      <TrainingPage
        projectId={projectId}
        fallback={
          <PageState
            title={app.steps.train}
            error={project.error.message}
            onRetry={() => void project.refetch()}
          />
        }
      />
    );
  if (!project.data)
    return <TrainingPage projectId={projectId} fallback={<PageState title={app.steps.train} />} />;
  const task = trainingTask(project.data);
  const info =
    TASKS[
      dataset.data?.kind === 'classification'
        ? setupTask(project.data, dataset.data.labels.length)
        : task
    ];
  if (progressError)
    return (
      <TrainingPage
        projectId={projectId}
        fallback={
          <TrainingStatusUnknown
            task={info.title}
            message={progressError}
            onRetry={() => {
              if (projectWarning) void project.refetch();
              if (jobId && training.error) void training.refetch();
              if (searchState.error) void searchState.refetch();
            }}
          />
        }
      />
    );

  // 다시 학습 안내와 실제 요청이 같은 후보 수를 사용한다.
  // 운영에 지정할 수 없는 모델이 되는 시작은 확인한 뒤에만 보낸다 (서버도 확인이 없으면 거절한다).
  const blocker = plan.data?.designationBlocker;
  const confirmations = blocker && confirmed ? { confirmations: [blocker.code] } : {};
  const begin = () => {
    start.reset();
    searchStart.reset();
    if (maxRuns > 1) {
      searchStart.mutate(
        { input: { automatic: true, maxRuns, ...confirmations } },
        {
          onSuccess: (j) => {
            setOwnSearch(j.id);
            setStartedJobId(undefined);
            setSawRunning(false);
          },
          onSettled: () => void qc.invalidateQueries({ queryKey: ['allowances'] }),
        },
      );
      return;
    }
    setOwnSearch(undefined);
    start.mutate(
      { speed, imageSize, device, ...confirmations },
      {
        onSuccess: (j) => {
          setStartedJobId(j.id);
          setSawRunning(true);
        },
        // 접수됐든 거절됐든 남은 작업 허용량을 다시 읽는다.
        onSettled: () => void qc.invalidateQueries({ queryKey: ['allowances'] }),
      },
    );
  };

  const anomaly = project.data.task === 'anomaly';
  const classLabel = M.recapClasses(
    project.data.task === 'location' || project.data.task === 'segmentation',
  );
  // 불량 위치 검출은 쓸 만한 결과에 필요한 것과 품질이 모자랄 때 하는 일을 학습 전에 늘 알린다 (서비스 준비 감사 B6).
  const smallStudy =
    task === 'location' ? (
      <LocationNotice
        counts={
          dataset.data?.kind === 'detection' ? reviewedPhotosByClass(dataset.data) : undefined
        }
      />
    ) : (
      task === 'segmentation' && (
        <>
          {/* 파일이 없을 때는 아래의 경고가 까닭과 할 일을 함께 말한다 */}
          {plan.data && !plan.data.initializationReason && <SegmentationPretrainedNotice />}
          {plan.data && plan.data.photoCount > 0 && plan.data.photoCount <= 1000 && (
            <WarningBox
              tone="warn"
              title={W.smallStudy.title}
              body={W.smallStudy[task](plan.data.photoCount)}
            />
          )}
        </>
      )
    );
  // 사전 학습 파일이 없으면 그 사실과 관리자가 할 일을 말한다 (품질 확인에서야 실패하지 않도록).
  const initializationWarning = plan.data?.initializationReason ? (
    <PretrainedMissingNote
      reason={plan.data.initializationReason}
      detection={task === 'location'}
    />
  ) : (
    plan.data?.initializationWarning && (
      <WarningBox tone="warn" title={W.scratchTitle} body={plan.data.initializationWarning} />
    )
  );
  const deviceProblem = plan.data?.deviceProblem && (
    <DeviceProblemNote device={plan.data.deviceProblem} />
  );
  const unavailable =
    plan.isError ||
    !plan.data ||
    Boolean(plan.data.blockedReason || plan.data.deviceProblem || plan.data.conflictingDuplicates);
  const cannotStart = unavailable || (Boolean(blocker) && !confirmed);
  // 시작을 여는 확인란은 시작 단추와 같은 줄 묶음에 둔다. 까닭을 적은 안내는 본문에 남는다.
  const confirmation = blocker && (
    <StartConfirmation confirmed={confirmed} onConfirm={setConfirmed} />
  );
  const dataProblem =
    !plan.isError && plan.data?.blockedReason ? (
      <TrainingBlocked projectId={projectId} reason={plan.data.blockedReason} />
    ) : null;
  const fewest =
    dataset.data?.kind === 'classification' && !dataset.data.anomaly
      ? fewestPhotos(dataset.data, W.fewPhotos.enough)
      : null;
  const photosIn = (plan.data?.photoCount ?? 0) > 0;
  // 사진이 없거나 양품 이름표가 없는 분류에는 합격이 없으므로 시험 불량과 합격 기준을 말하지 않는다.
  const passes =
    photosIn &&
    (dataset.data?.kind !== 'classification' ||
      anomaly ||
      Boolean(project.data.normalLabel) ||
      Boolean(project.data.normalLabelRequired));
  /** 시작을 막는 사유와 지금 처리할 일. 늘 보인다. */
  const conditions = (
    <>
      {project.data.normalLabelRequired && (
        <WarningBox
          tone="warn"
          title={overview.normalRequired.title}
          body={overview.normalRequired.body}
        >
          <NormalLabelLink project={project.data} />
        </WarningBox>
      )}
      <MaskRecoveryNotice projectId={projectId} dataset={dataset.data} disabled={pending} />
      {duplicate && (
        <WarningBox tone="warn" title={duplicate.title} body={duplicate.body}>
          {!dataProblem && (
            <Button size="sm" onClick={() => navigate(`/p/${projectId}/data`)}>
              {M.backToData}
            </Button>
          )}
        </WarningBox>
      )}
      {deviceProblem}
      {dataProblem}
      {plan.data?.conflictingDuplicates && (
        <DuplicateConflictNote conflicts={plan.data.conflictingDuplicates} />
      )}
      {(deviceProblem || dataProblem || plan.data?.conflictingDuplicates) && (
        <div>
          <Button size="sm" onClick={() => void plan.refetch()}>
            {M.recheckPlan}
          </Button>
        </div>
      )}
      {blocker && (
        <div id="designation-reason" tabIndex={-1}>
          {plan.data?.initializationReason ? (
            initializationWarning
          ) : (
            <DesignationBlockerNote blocker={blocker} />
          )}
        </div>
      )}
      {passes && (
        <PassLineNote
          notice={
            plan.data?.passLineNotice ??
            (maxRuns > 1 ? plan.data?.comparisonPassLineNotice : undefined)
          }
        />
      )}
      <PendingLabelChecks counts={plan.data?.labelChecks} onRefresh={() => void plan.refetch()} />
      <AllowanceLine kind="jobs" show="out" />
    </>
  );
  const hasModel = hasTrainedModel(project.data);
  const { activeModelId, latestModelId } = project.data;
  const compareLatest =
    action.compare && (project.data.access?.actions.includes('operate') ?? true);
  const compareEntry = (
    <Button
      onClick={() => navigate(operatePath(projectId, 'model'), { state: { compareLatest: true } })}
    >
      {operation.compareEntry}
    </Button>
  );
  const retrainFirst = action.primary === 'retrain';
  const viewResult = action.newResult
    ? '새 모델 결과 보기'
    : activeModelId
      ? M.activeResult
      : M.viewResult;
  const resultPath =
    action.newResult && latestModelId
      ? `/p/${projectId}/result/model/${encodeURIComponent(latestModelId)}`
      : `/p/${projectId}/result`;
  const modelNote = hasModel ? S.earlierModel(Boolean(project.data.activeModelId)) : S.noModel;
  const checking = start.checking ?? searchStart.checking;
  const startNotice = checking ? (
    <p role="status">{checking}</p>
  ) : (
    startError && (
      <div role="alert">
        <WarningBox
          tone="warn"
          title={
            startError instanceof ApiError && startError.code === 'outcome_unknown'
              ? onePress.unknownTitle
              : M.startFailedTitle
          }
          body={startError instanceof ApiError ? startError.message : M.startFailed}
        />
      </div>
    )
  );
  const last = project.data.lastTraining;
  const firstSplit = !hasModel && !last && (task === 'location' || task === 'segmentation');
  // 고급 학습과 후보 시험은 여기서 시작하는 일반 학습과 조건이 다르다.
  const settings = unfinished(last)
    ? last.kind === 'search'
      ? 'search'
      : last.kind === 'advanced'
        ? 'settings'
        : null
    : null;
  const checkSettings = settings && (
    <Button
      variant="primary"
      size="big"
      disabled={pending || searchActive}
      onClick={() => navigate(`/p/${projectId}/train/advanced/${settings}`)}
    >
      {settings === 'search' ? M.checkSearch : M.checkAdvanced}
    </Button>
  );
  const newTraining = scratch || onlyDefault ? RO.scratch.start : M.newTraining(speed);
  const retrainPlan = (
    <p id="retrain-plan" className="small">
      {scratch
        ? RO.scratch.again(scratch.rounds)
        : onlyDefault
          ? M.onlyDefault.again
          : M.retrainPlan(speed, maxRuns)}
    </p>
  );
  const retryActions = (integrity = false) => (
    <div className="train-acts">
      {!integrity && checkSettings}
      <Button
        variant={settings || (integrity && admin) ? 'default' : 'primary'}
        size={settings ? undefined : 'big'}
        disabled={pending || searchActive || cannotStart}
        aria-busy={pending}
        aria-describedby={settings ? undefined : 'retrain-plan'}
        onClick={() => begin()}
      >
        {pending ? M.starting : settings ? newTraining : M.retrain}
      </Button>
      {hasModel && <LinkButton onClick={() => navigate(resultPath)}>{viewResult}</LinkButton>}
      {!dataProblem && (
        <LinkButton onClick={() => navigate(`/p/${projectId}/data`)}>{M.backToData}</LinkButton>
      )}
      {confirmation}
    </div>
  );
  // 끝난 학습(실패·중지 포함)의 회차별 곡선. 서버가 보관하므로 다시 시작한 뒤에도 남는다.
  const curvesSection = <TrainingCurvesSection key={projectId} projectId={projectId} />;

  const split = plan.data?.anomaly;
  // 불량 사진이 없을 때의 한계와 다음 행동은 사진 수 바로 아래에서 한 번만 안내한다.
  const warnings = split?.warnings.filter(
    (warning, i) =>
      !anomaly ||
      split.defects > 0 ||
      (split.warningCodes?.[i] !== 'no_defect_validation' &&
        warning !== errors.warningCodes.no_defect_validation),
  );
  const roles = split?.roleCounts;
  const testGood = roles && split ? roles.good - split.train - split.calibrationGood : null;
  const estimatedSeconds = trainingEstimateSeconds(plan.data);
  const single = scratch || onlyDefault || speed === '빠르게';
  const F = M.facts;
  const photosFact = !plan.data
    ? null
    : anomaly
      ? [
          F.of(A.trainGood, plan.data.photoCount),
          split && F.of(A.calibrationGood, split.calibrationGood),
          testGood != null && testGood >= 0 && F.of(A.testGood, testGood),
        ]
          .filter(Boolean)
          .join(' · ')
      : [
          common.photoCount(plan.data.photoCount),
          `${classLabel} ${M.recapCount(plan.data.classCount)}`,
          action.added > 0 && F.added(action.added),
        ]
          .filter(Boolean)
          .join(' · ');
  const outlook = passes ? plan.data?.heldOutOutlook : null;
  const sample = plan.data?.evaluationSample;
  const noDefects = anomaly && split?.defects === 0;
  // 자동 합격을 열지 않는 버전의 서버는 필요한 수를 보내지 않는다 (notShown).
  const testDefects =
    outlook?.minimum != null &&
    outlook.now.testDefects < outlook.minimum &&
    F.testDefects(outlook.now.testDefects, outlook.minimum);
  const missing = !plan.data
    ? []
    : unavailable
      ? [F.blocked]
      : [
          (scratch || plan.data.initializationReason) && F.noPretrained,
          fewest && F.few(fewest.name, labelSize(fewest), W.fewPhotos.enough),
          imbalanceWarning?.title,
          noDefects && F.noDefects,
          testDefects,
          sample && startChecks.evaluationShort(sample, Boolean(noDefects || testDefects)),
        ].filter((text): text is string => Boolean(text));
  const range = single ? plan.data?.estimateRange : automatic?.basis;
  const timeFact = !plan.data
    ? null
    : !caps.trainingEstimate || unavailable
      ? '–'
      : single
        ? estimatedSeconds == null
          ? M.firstEstimate
          : range
            ? M.estimateRange(range)
            : M.recapEstimateValue(estimatedSeconds)
        : automatic?.estimatedSeconds != null && automatic.basis
          ? `${M.estimateRange(automatic.basis)} (${F.candidates(automatic.basis.automaticRuns)})`
          : automatic?.estimatedSeconds === null
            ? M.firstEstimate
            : F.checking;
  const waitingFact = plan.isError ? '–' : F.checking;
  // 세 줄의 자리는 읽는 동안에도 같으므로 아래의 단추가 움직이지 않는다.
  const recap = (
    <dl className="recap" aria-busy={!plan.data && !plan.isError}>
      <div>
        <dt>{F.photos}</dt>
        <dd>{photosFact ?? waitingFact}</dd>
      </div>
      <div>
        <dt>{F.missing}</dt>
        <dd>{plan.data ? missing.join(' · ') || F.nothing : waitingFact}</dd>
      </div>
      <div>
        <dt>{F.time}</dt>
        <dd>{timeFact ?? waitingFact}</dd>
      </div>
    </dl>
  );
  const planProblem = plan.isError && (
    <ErrorBlock
      message={storageWarning(plan.error) ?? M.planFailed}
      onRetry={() => void plan.refetch()}
    />
  );
  const estimateBasis = !plan.data
    ? null
    : single
      ? estimatedSeconds != null && plan.data.estimateRuns
        ? M.estimateBasis(plan.data.estimateRuns)
        : null
      : automatic?.estimatedSeconds != null && automatic.basis
        ? M.estimateAllBasis
        : null;
  /** 시작을 막지 않는 안내. 접기 하나에 모으고, 부족한 것은 위의 세 줄이 먼저 말한다. */
  const notices = [
    ['study', smallStudy],
    ['scratch', scratch && <ScratchNote facts={scratch} />],
    [
      'few',
      // 처음부터 학습할 때는 위의 안내가 더 큰 한계를 말한다
      plan.data && !scratch && fewest && (
        <WarningBox
          tone="warn"
          title={W.fewPhotos.title}
          body={W.fewPhotos.body(fewest.name, labelSize(fewest))}
        />
      ),
    ],
    ['init', !(blocker && plan.data?.initializationReason) && initializationWarning],
    [
      'imbalance',
      !dataProblem && imbalanceWarning && (
        <WarningBox tone="warn" title={imbalanceWarning.title} body={imbalanceWarning.body}>
          <Button size="sm" onClick={() => navigate(`/p/${projectId}/data`)}>
            {M.backToData}
          </Button>
        </WarningBox>
      ),
    ],
    [
      'large',
      plan.data?.largePhotos?.warning && <LargePhotoNote estimate={plan.data.largePhotos} />,
    ],
    [
      'held-out',
      outlook && (outlook.notice || outlook.changeable) && (
        <HeldOutNote
          outlook={outlook}
          anomaly={anomaly}
          settingsPath={`/p/${projectId}/train/advanced/settings`}
        />
      ),
    ],
    [
      'defects',
      anomaly && split && (
        <p className={split.defects ? 'small muted' : 'warn'}>
          {A.plannedDefects(split.defects)}
          {roles?.unlabeled ? ' ' + A.unassigned(roles.unlabeled) : ''}
        </p>
      ),
    ],
    ...(warnings ?? []).map((warning) => [
      warning,
      <p key={warning} className="warn">
        {warning}
      </p>,
    ]),
  ].filter(([, node]) => Boolean(node)) as [string, ReactNode][];
  const details = (
    <details className="adv train-details">
      <summary>
        {M.advancedSummary}{' '}
        {notices.length > 0 && <span className="muted small">{F.notices(notices.length)}</span>}
      </summary>
      <div className="body">
        {notices.map(([key, node]) => (
          <Fragment key={key}>{node}</Fragment>
        ))}
        {project.data.sample && !hasModel && (
          <p className="small guide-card" role="note">
            <b>{H.sampleGuide.title}</b> {H.sampleGuide.train}
          </p>
        )}
        {(hasModel || unfinished(last)) && !settings && retrainPlan}
        <EvaluationNote sample={plan.data?.evaluationSample} />
        {estimateBasis && <p className="small muted">{estimateBasis}</p>}
        {onlyDefault && <p className="small muted">{sbStart.defaultStrength(defaultSpeed)}</p>}
        {!scratch && !onlyDefault && (
          <>
            <div>
              <span className="flabel">{M.precision}</span>
              <div className="field-control">
                <Segmented
                  label={M.precision}
                  value={speed}
                  options={caps.speeds}
                  onChange={setSpeed}
                />
              </div>
              <p className="hint field-hint">{M.precisionHint}</p>
            </div>
            {!caps.trainingOptions && <p className="small muted">{M.serverDecides}</p>}
            {!anomaly && caps.trainingOptions && (
              <>
                <div className="field">
                  <label htmlFor="imgsz">{M.imageSize}</label>
                  <select
                    id="imgsz"
                    className="select"
                    value={imageSize}
                    onChange={(e) => setImageSize(e.target.value)}
                  >
                    {M.imageSizeOptions.map((o) => (
                      <option key={o} value={o}>
                        {o}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="dev">{M.device}</label>
                  <select
                    id="dev"
                    className="select"
                    value={device}
                    onChange={(e) => setDevice(e.target.value)}
                  >
                    {M.deviceOptions.map((o) => (
                      <option key={o} value={o}>
                        {o}
                      </option>
                    ))}
                  </select>
                </div>
              </>
            )}
            {firstSplit && (
              <div className="stack">
                <p className="small">{M.firstSplitHint}</p>
                <Link
                  className="link"
                  to={`/p/${projectId}/train/advanced/settings`}
                  state={{ focusSplit: true }}
                >
                  {M.firstSplit}
                </Link>
              </div>
            )}
          </>
        )}
        <AllowanceLine kind="jobs" show="left" />
        <p className="small muted">{hasModel ? M.moreSettings : M.firstSettings}</p>
      </div>
    </details>
  );

  // 고급 학습·화질 개선은 첫 모델이 생긴 뒤에만 입구 하나로 보인다.
  const advancedNode = <ImproveEntry project={project.data} />;
  // 끝난 자동 학습이 실패·중지면 실패 안내가 대신 말하므로 후보 진행 표시는 보이지 않는다.
  const searchEndedBadly =
    searchJob?.automatic && (searchJob.state === 'failed' || searchJob.state === 'stopped');
  const searchBanner =
    searchJob?.automatic &&
    !searchEndedBadly &&
    (searchActive ||
      ownSearch === searchJob.id ||
      (!startedJobId && searchJob.selectedModelId === project.data.latestModelId)) ? (
      <SearchProgress
        projectId={projectId}
        job={searchJob}
        catalogue={[]}
        recovered={!ownSearch}
        previousTitle={
          retrainFirst && searchJob.selectedModelId === latestModelId
            ? T.previousTraining(action.previousPhotos)
            : undefined
        }
        task={task}
      />
    ) : (
      searchActive &&
      searchJob && (
        <div role="status">
          <WarningBox
            tone="info"
            title={T.searchRunning}
            body={T.searchBanner(searchJob.runs, searchJob.candidates.length)}
          >
            <Button size="sm" onClick={() => navigate(`/p/${projectId}/train/advanced/search`)}>
              {T.searchBannerOpen}
            </Button>
          </WarningBox>
        </div>
      )
    );

  // 자동 학습에서 지금 보이는 작업의 후보 순번입니다.
  const automaticAt: AutomaticPosition | undefined =
    automaticRunning && searchJob && job
      ? {
          candidate: candidateIndex + 1,
          total: searchJob.candidates.length,
        }
      : undefined;
  const waiting = automaticRunning
    ? searchJob?.candidates.find(waitingCandidate)?.progress
    : undefined;
  const queued = !!(job?.queued || waiting);
  const candidate =
    automaticRunning && searchJob && searchJob.candidates.length > 1
      ? searchJob.candidates.find((c) => c.state === 'training')?.progress
      : undefined;
  const reason = job?.waitReason ?? waiting?.waitReason;
  const reservation = reason === 'uncertain_reservation';
  const ahead = job?.ahead?.count != null ? job.ahead : trainingsAhead(waiting);
  const knownWait = !reservation && (queued || !!reason) && ahead.count !== null;
  const stopping = automaticRunning ? searchJob?.state === 'stopping' : job?.status === 'stopping';
  const running = automaticRunning || ((job?.status === 'running' || stopping) && !searchActive);
  if (running || (finishedHere && job))
    return (
      <TrainingPage projectId={projectId}>
        <div>
          <p className="eyebrow">{info.title}</p>
          <PageHeading>
            {finishedHere
              ? M.titleDone
              : stopping
                ? M.titleStopping
                : reservation
                  ? M.titleWaiting
                  : M.titleRunning}
          </PageHeading>
          <p className="lead">
            {finishedHere
              ? M.leadDone
              : stopping
                ? M.stoppingNote
                : reservation
                  ? M.reservationLead
                  : job?.preparation
                    ? R.prep.lead
                    : M.leadRunning}
          </p>
          {startError instanceof ApiError && startError.code === 'outcome_unknown' && (
            <div role="alert">
              <WarningBox
                tone="warn"
                title={onePress.progressTitle}
                body={onePress.progressBody(
                  startError.cause instanceof Error ? startError.cause.message : undefined,
                )}
              />
            </div>
          )}
        </div>
        <Card pad>
          {!stopping && job?.secondStart && job.status === 'running' ? (
            <p className="automatic-progress" role="status">
              {P.secondStart}
            </p>
          ) : (
            !stopping &&
            automaticRunning &&
            searchJob && (
              <p className="automatic-progress" role="status">
                {S.automaticProgress(
                  automaticAt?.candidate ?? searchJob.runs,
                  searchJob.candidates.length,
                  queued,
                )}
              </p>
            )
          )}
          {job && (
            <StepList
              items={stepItems(job, anomaly, automaticRunning ? automaticAt : undefined, stopping)}
            />
          )}
          {!stopping && (reason || knownWait) && (
            <WaitNote
              reason={
                knownWait
                  ? SF.waiting(ahead)
                  : (server.waitReasons[reason ?? ''] ?? server.deviceQueued)
              }
              detail={
                knownWait && reason && reason !== 'device_reserved'
                  ? server.waitReasons[reason]
                  : undefined
              }
              reservation={reservation}
            />
          )}
          <div className="run-foot">
            {/* 서로 다른 조회 시각에 받은 전체 예상 시간과 후보별 예상 시간을 섞지 않는다. */}
            <div className="timer" data-testid="training-time">
              {automaticRunning && searchJob ? (
                <>
                  {searchJob.elapsedSeconds != null && (
                    <>
                      {P.totalElapsed} <b>{formatClock(searchJob.elapsedSeconds)}</b>{' '}
                    </>
                  )}
                  <span className="muted small">
                    {stopping
                      ? null
                      : queued
                        ? dot(M.queueClock, searchJob.elapsedSeconds != null)
                        : dot(searchTime(searchJob), searchJob.elapsedSeconds != null)}
                  </span>
                  {/* 끝난 후보의 작업이 아직 보이는 동안(다음 후보로 넘어가는 사이)에는 후보 줄을 감춘다 */}
                  {candidate &&
                    !stopping &&
                    !queued &&
                    candidate.elapsedSeconds != null &&
                    candidate.state !== 'done' && (
                      <div className="muted small" data-testid="candidate-time">
                        {P.currentCandidate} {P.elapsed} {formatClock(candidate.elapsedSeconds)}{' '}
                        {dot(candidateTime(candidate, searchJob.timeEstimate))}
                      </div>
                    )}
                </>
              ) : (
                <>
                  {job && job.elapsedSeconds !== null && (
                    <>
                      {M.elapsed} <b>{formatClock(job.elapsedSeconds)}</b>{' '}
                    </>
                  )}
                  <span className="muted small">
                    {finishedHere
                      ? M.movingToResult
                      : stopping
                        ? null
                        : job
                          ? dot(
                              job.queued
                                ? M.queueClock
                                : trainingTime(
                                    job.timeLeft,
                                    job.elapsedSeconds,
                                    job.stage < 2 ? 'preparing' : 'training',
                                  ),
                              job.elapsedSeconds !== null,
                            )
                          : null}
                  </span>
                </>
              )}
            </div>
            {!finishedHere && (
              <Button variant="danger" disabled={stopping} onClick={() => setConfirmOpen(true)}>
                {stopping ? M.stoppingButton : M.stopButton}
              </Button>
            )}
          </div>
          <div className="run-curves">
            <TrainingCurvesView
              projectId={projectId}
              runId={automaticRunning ? searchJob?.id : jobId}
              live
              completedJobId={job?.status === 'done' ? (job.sourceId ?? job.id) : undefined}
              hideSingleFit
            />
          </div>
        </Card>
        {!stopping && !reservation && !knownWait && job && job.status === 'running' && (
          <p className="hint">
            {queued || reason
              ? SF.waiting(ahead)
              : project.data.sample
                ? H.sampleGuide.running
                : automaticRunning && searchJob && searchJob.candidates.length > 1
                  ? P.automaticContinues
                  : M.longRun}
          </p>
        )}
        {job && job.status === 'running' && (
          <p className="hint">
            {R.duringTraining}{' '}
            <Link className="link" to={`/p/${projectId}/data`}>
              {M.backToData}
            </Link>
          </p>
        )}
        {(job?.createdBy || job?.note) && (
          <p className="hint">
            {job.createdBy ? accounts.jobCreator(person(job.createdBy)) : job.note}
          </p>
        )}
        <ConfirmDialog
          open={confirmOpen}
          onOpenChange={setConfirmOpen}
          title={M.confirmTitle}
          body={M.confirmBody}
          keepLabel={M.confirmKeep}
          confirmLabel={M.confirmStop}
          onConfirm={() => {
            if (automaticRunning && searchJob)
              cancelSearch.mutate(searchJob.id, { onError: (e) => toast(e.message) });
            else if (jobId) askCancel(jobId);
          }}
        />
      </TrainingPage>
    );

  if (
    job?.status === 'failed' &&
    !(searchJob?.automatic && searchJob.state === 'done' && !startedJobId)
  )
    return (
      <TrainingPage projectId={projectId} showHistory afterHistory={advancedNode}>
        {job.failure?.code === 'photo_integrity' ? (
          <IntegrityFailure
            eyebrow={info.title}
            projectId={projectId}
            photoIds={job.failure.photoIds}
            dataset={dataset.data}
          />
        ) : (
          <div className="stack-sm">
            <p className="eyebrow">{info.title}</p>
            <PageHeading>{M.failedTitle}</PageHeading>
            {failedAtText(last) && <p className="small muted">{failedAtText(last)}</p>}
            <div className="warn training-note" role="status">
              <FailureReason
                dataBlocked={Boolean(dataProblem)}
                failure={
                  job.failureCause ??
                  (last?.state === 'failed' ? last.failure : null) ?? {
                    code: 'unknown',
                    detail: job.error ?? null,
                  }
                }
              />
              <p className="small">{modelNote}</p>
            </div>
          </div>
        )}
        {recap}
        {retryActions(job.failure?.code === 'photo_integrity')}
        {startNotice}
        {planProblem}
        {searchBanner}
        {conditions}
        {details}
        {curvesSection}
      </TrainingPage>
    );

  // 작업을 읽었으면 작업의 확인된 상태만 믿는다 (영수증으로 멈춤이 확인되기 전에는 "중지됨"이라 하지 않는다).
  if (job ? job.status === 'cancelled' : project.data.status === 'cancelled') {
    // 자동 학습이 실패하면(서버 재시작 등) 서버가 학습 중이던 후보를 멈춘다. 사람이 중지한 것이 아니므로
    // "중지했습니다"가 아니라 학습 기록과 같은 까닭을 말한다.
    const runFailure = last?.state === 'failed' ? last.failure : null;
    return (
      <TrainingPage projectId={projectId} showHistory afterHistory={advancedNode}>
        {runFailure ? (
          <div className="stack-sm">
            <p className="eyebrow">{info.title}</p>
            <PageHeading>{M.failedTitle}</PageHeading>
            {failedAtText(last) && <p className="small muted">{failedAtText(last)}</p>}
            <div className="warn training-note" role="status">
              <FailureReason failure={runFailure} dataBlocked={Boolean(dataProblem)} />
              <p className="small">{modelNote}</p>
            </div>
          </div>
        ) : (
          <div>
            <p className="eyebrow">{info.title}</p>
            <PageHeading>{M.stoppedTitle}</PageHeading>
            <p className="lead">{M.stoppedLead}</p>
            <p className="small">{modelNote}</p>
          </div>
        )}
        {recap}
        {retryActions()}
        {startNotice}
        {planProblem}
        {searchBanner}
        {conditions}
        {details}
        {curvesSection}
      </TrainingPage>
    );
  }

  const alreadyBuilt = hasModel;
  // 새 학습이 실패·중지됐으면 "학습된 모델이 있습니다"로 가리지 않는다. 이전 모델이 계속 쓰인다고 말한다.
  const lastEnded = !searchActive && !startedJobId && unfinished(last) ? last : null;
  const showRetrain = lastEnded ? !settings : alreadyBuilt;
  const resultButton = (
    <Button
      variant={retrainFirst ? 'default' : 'primary'}
      size={retrainFirst ? undefined : 'big'}
      onClick={() => navigate(resultPath)}
    >
      {viewResult}
    </Button>
  );
  const startButton = (
    <Button
      variant={(lastEnded ? settings : alreadyBuilt && !retrainFirst) ? 'default' : 'primary'}
      size={(lastEnded ? settings : alreadyBuilt && !retrainFirst) ? undefined : 'big'}
      disabled={pending || searchActive || cannotStart}
      aria-busy={pending}
      aria-describedby={showRetrain ? 'retrain-plan' : undefined}
      onClick={() => begin()}
    >
      {pending
        ? M.starting
        : lastEnded && settings
          ? newTraining
          : alreadyBuilt || lastEnded
            ? M.retrain
            : M.start}
    </Button>
  );
  return (
    <TrainingPage
      projectId={projectId}
      showHistory={Boolean(alreadyBuilt || lastEnded || last)}
      afterHistory={advancedNode}
    >
      <div>
        <p className="eyebrow">{info.title}</p>
        <PageHeading>
          {lastEnded
            ? lastEnded.state === 'failed'
              ? S.failedTitle
              : S.stoppedTitle
            : alreadyBuilt
              ? M.builtTitle
              : M.readyTitle}
        </PageHeading>
        {alreadyBuilt && !lastEnded && action.newResult && (
          <p className="lead" role="note">
            {M.differentModel}
          </p>
        )}
      </div>
      {lastEnded && (
        <LastTrainingNote
          run={lastEnded}
          modelNote={modelNote}
          dataBlocked={Boolean(dataProblem)}
        />
      )}
      {recap}
      <div className="train-acts">
        {lastEnded && checkSettings}
        {alreadyBuilt && !lastEnded ? (
          <>
            {retrainFirst ? startButton : resultButton}
            {compareLatest &&
              (action.unseen ? (
                <UnseenComparison
                  view="training"
                  projectId={projectId}
                  models={action.unseen}
                  fallback={compareEntry}
                />
              ) : (
                compareEntry
              ))}
            {retrainFirst ? resultButton : startButton}
          </>
        ) : (
          startButton
        )}
        {alreadyBuilt && lastEnded && (
          <LinkButton onClick={() => navigate(resultPath)}>{viewResult}</LinkButton>
        )}
        {confirmation}
      </div>
      {startNotice}
      {planProblem}
      {searchBanner}
      {conditions}
      {details}
      {(alreadyBuilt || lastEnded || last) && curvesSection}
    </TrainingPage>
  );
}

/** 실패한 학습이 끝난 시각 (프로젝트의 마지막 학습이 실패로 기록돼 있을 때) */
function failedAtText(last: TrainingRun | null | undefined): string | null {
  const at = last?.state === 'failed' ? runTime(last) : null;
  return at ? S.failedAt(at) : null;
}

/** 장치를 기다리는 이유. 관리자에게는 서버 GPU 화면으로 가는 길을 준다. */
function WaitNote({
  reason,
  reservation,
  detail,
}: {
  reason: string;
  reservation: boolean;
  detail?: string | undefined;
}) {
  const admin = useCanAdminister();
  return (
    <div role="status" className="stack wait-note">
      {!reservation && <b>{G.waitTitle}</b>}
      <p>{reason}</p>
      {detail && <p className="small">{detail}</p>}
      {admin && !reservation && (
        <p className="small">
          <Link className="link" to="/admin/gpus">
            {G.waitSee}
          </Link>
        </p>
      )}
    </div>
  );
}

/** 학습 자료의 원본 확인에 실패했다 (photo_integrity): 어느 사진인지와 고치는 길 */
function IntegrityFailure({
  eyebrow,
  projectId,
  photoIds,
  dataset,
}: {
  eyebrow: string;
  projectId: string;
  photoIds: string[];
  dataset: Dataset | undefined;
}) {
  const admin = useCanAdminister();
  const SHOWN = 5;
  const names = photoIds.map((id) => photoName(dataset, id) ?? id);
  return (
    <div className="stack">
      <div>
        <p className="eyebrow">{eyebrow}</p>
        <PageHeading>{R.integrity.title}</PageHeading>
        <p className="lead">{R.integrity.lead(photoIds.length)}</p>
      </div>
      {photoIds.length > 0 && (
        <Card pad className="stack-sm">
          <h2 className="h4">{R.integrity.photos}</h2>
          <ul className="integrity-list small mono">
            {names.slice(0, SHOWN).map((n, i) => (
              <li key={photoIds[i]}>{n}</li>
            ))}
          </ul>
          {names.length > SHOWN && (
            <p className="small muted">{R.integrity.more(names.length - SHOWN)}</p>
          )}
          <p className="small">{admin ? R.integrity.fixAdmin : R.integrity.fixMember}</p>
          {admin && (
            <div>
              <Link
                className="btn primary"
                to={`/admin/storage?project=${encodeURIComponent(projectId)}`}
              >
                {R.integrity.open}
              </Link>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}

function photoName(ds: Dataset | undefined, id: string): string | undefined {
  if (!ds) return undefined;
  if (ds.kind === 'classification') return ds.photos[id]?.file;
  return ds.photos.find((p) => p.id === id)?.file;
}
