import { accounts } from '../messages';
import { usePersonName } from './TeamSession';
import { weak as W } from '../messages.weak';
import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { AllowanceLine } from '../components/AllowanceLine';
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom';
import {
  ApiError,
  useCancelTraining,
  useCanAdminister,
  useCapabilities,
  useDataset,
  useMarkStep,
  isActiveSearch,
  useProject,
  useSearch,
  useStartTraining,
  useTrainingJob,
  useTrainingPlan,
  type Speed,
  type TrainingJob,
} from '../api';
import { Button, LinkButton } from '../components/Button';
import { ConfirmDialog } from '../components/Dialogs';
import { PageHeading } from '../components/PageHeading';
import { Segmented } from '../components/Segmented';
import { ErrorBlock, LoadingBlock } from '../components/StateMessage';
import { StepList, type StepItem } from '../components/StepList';
import { Card } from '../components/Card';
import { useToast } from '../components/Toast';
import { WarningBox } from '../components/Warning';
import { classificationWarnings } from '../domain/checks';
import { formatClock } from '../domain/format';
import { TASKS } from '../domain/tasks';
import { Pill } from '../components/Tag';
import { anomaly as A, app, common, train as M, training as T } from '../messages';
import { usePageTitle } from '../usePageTitle';
import { gpu as G } from '../messages.line';
import { ReadingTrain } from './reading/ReadingTrain';
import { EnhancementTrain } from './enhancement/EnhancementTrain';
import { ImproveEntry } from './train/ImproveEntry';
import { durationText, record as R } from '../messages.record';
import { home as H } from '../messages.home';
import type { Dataset } from '../api';

function stepItems(job: TrainingJob, anomaly: boolean): StepItem[] {
  const n = job.trainCount + job.validationCount;
  return M.stages.map((title, i): StepItem => {
    const state = i < job.stage ? 'done' : i === job.stage ? 'now' : 'todo';
    const item: StepItem = { title, state };
    if (i === 0 && state === 'now' && job.preparation) {
      // 접수 뒤 서버가 학습 자료를 준비하는 중: 기존 원본 보관 → 원본 확인 → 자료 만들기
      const p = job.preparation;
      const num = (v: number | null) => (v === null ? '…' : v.toLocaleString('ko-KR'));
      item.detail =
        p.kind === 'preparing'
          ? R.prep.preparing
          : (p.kind === 'transferring' ? R.prep.transferring : R.prep.verifying)(
              num(p.checked),
              num(p.total),
            ) + (p.seconds ? R.prep.left(durationText(p.seconds)) : '');
      if (p.total) {
        item.progress = job.stageFraction;
        item.progressLabel = M.stages[0];
      }
    } else if (i === 0 && i <= job.stage)
      item.detail = anomaly
        ? A.stagePhotos(job.trainCount, job.validationCount)
        : M.stagePhotos(n, job.trainCount, job.validationCount);
    if (i === 1 && i <= job.stage) item.detail = job.deviceNote;
    if (i === 2 && state === 'now') {
      if (!anomaly || job.totalRounds > 0)
        item.detail = M.stageTraining(job.round, job.totalRounds);
      item.progress = job.stageFraction;
      item.progressLabel = M.progressLabel;
    }
    if (i === 2 && state === 'done') item.detail = M.stageTrainingDone(job.totalRounds);
    if (i === 3 && i <= job.stage)
      item.detail = anomaly ? A.evaluate : M.stageValidation(job.validationCount);
    return item;
  });
}

/** 서버가 같은 조건의 실측으로 준 예상 시간에서 남은 시간을 어림한다. 예상을 넘기면 말하지 않는다. */
function remainingFromEstimate(minutes: number | null | undefined, elapsed: number | null): string {
  if (minutes == null || elapsed === null) return '';
  const left = Math.ceil((minutes * 60 - elapsed) / 60);
  return left > 0 ? M.minutesLeftEstimate(left) : '';
}

/** 3. 만들기 */
export function TrainScreen() {
  const { projectId = '' } = useParams();
  const project = useProject(projectId);
  if (project.data?.task === 'reading') return <ReadingTrain project={project.data} />;
  if (project.data?.task === 'enhancement')
    return <EnhancementTrain project={project.data} embedded />;
  return <GenericTrainScreen />;
}

function GenericTrainScreen() {
  const person = usePersonName();
  const { projectId = '' } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const project = useProject(projectId);
  usePageTitle(app.steps.train, project.data?.name);
  const markStep = useMarkStep(projectId);
  const start = useStartTraining(projectId);
  const cancel = useCancelTraining(projectId);
  const qc = useQueryClient();

  const caps = useCapabilities();
  const admin = useCanAdminister();
  const [speed, setSpeed] = useState<Speed>(
    caps.speeds.includes('보통') ? '보통' : (caps.speeds[0] ?? '보통'),
  );
  const [imageSize, setImageSize] = useState<string>(M.imageSizeOptions[0]);
  const [device, setDevice] = useState<string>(M.deviceOptions[0]);
  // 고급 학습 화면에서 시작한 학습은 그 작업 번호를 넘겨 받는다.
  const handedJob = (useLocation().state as { jobId?: string } | null)?.jobId;
  const [startedJobId, setStartedJobId] = useState<string | undefined>(handedJob);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [sawRunning, setSawRunning] = useState(false);
  const searchState = useSearch(projectId, project.data?.latestSearchId);
  const searchJob = searchState.data;
  const searchActive = searchJob !== undefined && isActiveSearch(searchJob.state);

  const plan = useTrainingPlan(projectId, speed);
  const dataset = useDataset(projectId);
  const imbalanceWarning =
    dataset.data?.kind === 'classification' && !dataset.data.anomaly
      ? classificationWarnings(dataset.data, project.data?.normalLabel ?? null).find(
          (w) => w.id === 'imbalance',
        )
      : undefined;
  const jobId = startedJobId ?? project.data?.jobId;
  const job = useTrainingJob(jobId).data;

  const marked = useRef(false);
  useEffect(() => {
    if (!marked.current && project.data) {
      marked.current = true;
      if (!project.data.reached.includes('train')) markStep.mutate('train');
    }
  }, [project.data, markStep]);

  useEffect(() => {
    if (job?.status === 'running' && !searchActive) setSawRunning(true);
  }, [job?.status, searchActive]);

  const askCancel = (id: string) =>
    cancel.mutate(id, {
      // 서버가 멈춘 것을 확인하기 전에는 "멈췄다"고 말하지 않는다.
      onSuccess: (j) => toast(j.status === 'cancelled' ? M.toastStopped : M.toastStopping),
      onError: (e) => toast(e instanceof ApiError ? e.message : M.stopFailed),
    });

  // 다 끝나면 잠깐 "학습 완료"를 보여 주고 결과 화면으로 넘어간다.
  const finishedHere = job?.status === 'done' && sawRunning;
  useEffect(() => {
    if (!finishedHere) return;
    const t = setTimeout(() => {
      navigate(`/p/${projectId}/result`);
      toast(M.doneToast);
    }, 1400);
    return () => clearTimeout(t);
  }, [finishedHere, navigate, projectId, toast]);

  if (project.isError) return <ErrorBlock message={M.loadFailed} />;
  if (!project.data) return <LoadingBlock />;
  const info = TASKS[project.data.task];

  const begin = () => {
    start.mutate(
      { speed, imageSize, device },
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
  const initializationWarning = plan.data?.initializationWarning && (
    <WarningBox tone="warn" title={W.scratchTitle} body={plan.data.initializationWarning} />
  );

  const recap = (
    <div className="recap">
      <div>
        <b>{plan.data ? common.photoCount(plan.data.photoCount) : '…'}</b>
        <span>{anomaly ? A.trainGood : M.recapPhotos}</span>
      </div>
      <div>
        <b>
          {plan.data
            ? anomaly
              ? common.photoCount(plan.data.anomaly?.calibrationGood ?? 0)
              : M.recapCount(plan.data.classCount)
            : '…'}
        </b>
        <span>{anomaly ? A.calibrationGood : classLabel}</span>
      </div>
      {caps.trainingEstimate && plan.data?.estimatedMinutes != null && (
        <div>
          <b>{M.recapEstimateValue(plan.data.estimatedMinutes)}</b>
          <span>{anomaly ? M.recapEstimatePlain : M.recapEstimate(speed)}</span>
          {plan.data.estimateRuns ? (
            <span className="small muted">{M.estimateBasis(plan.data.estimateRuns)}</span>
          ) : null}
        </div>
      )}
    </div>
  );

  // 고급 학습·화질 개선은 첫 모델이 생긴 뒤에만 입구 하나로 보인다.
  const advancedNode = <ImproveEntry project={project.data} />;
  const searchBanner = searchActive && searchJob && (
    <div role="status">
      <WarningBox
        tone="info"
        title={T.searchRunning}
        body={T.searchBanner(searchJob.runs, searchJob.maxRuns)}
      >
        <Button size="sm" onClick={() => navigate(`/p/${projectId}/train/advanced/search`)}>
          {T.searchBannerOpen}
        </Button>
      </WarningBox>
    </div>
  );

  const stopping = job?.status === 'stopping';
  const running = (job?.status === 'running' || stopping) && !searchActive;
  if (running || (finishedHere && job))
    return (
      <section className="screen s3">
        <div>
          <p className="eyebrow">{info.title}</p>
          <PageHeading>
            {finishedHere ? M.titleDone : stopping ? M.titleStopping : M.titleRunning}
          </PageHeading>
          <p className="lead">{job?.preparation ? R.prep.lead : M.leadRunning}</p>
        </div>
        {job && (
          <Card pad>
            <StepList items={stepItems(job, anomaly)} />
            {job.waitReason && <WaitNote reason={job.deviceNote} />}
            <div className="run-foot">
              <div className="timer">
                {job.elapsedSeconds !== null && (
                  <>
                    {M.elapsed} <b>{formatClock(job.elapsedSeconds)}</b>{' '}
                  </>
                )}
                <span className="muted small">
                  {finishedHere
                    ? M.movingToResult
                    : stopping
                      ? M.stoppingNote
                      : job.minutesLeft !== null
                        ? M.minutesLeft(job.minutesLeft)
                        : remainingFromEstimate(plan.data?.estimatedMinutes, job.elapsedSeconds)}
                </span>
              </div>
              <Button
                variant="danger"
                disabled={finishedHere || stopping}
                onClick={() => setConfirmOpen(true)}
              >
                {stopping ? M.stoppingButton : M.stopButton}
              </Button>
            </div>
          </Card>
        )}
        {job && job.status === 'running' && (
          <p className="hint center">{project.data.sample ? H.sampleGuide.running : M.longRun}</p>
        )}
        {job && job.status === 'running' && (
          <p className="hint center">
            {R.duringTraining}{' '}
            <Link className="link" to={`/p/${projectId}/data`}>
              {M.backToData}
            </Link>
          </p>
        )}
        {(job?.createdBy || job?.note) && (
          <p className="hint center">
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
            if (jobId) askCancel(jobId);
          }}
        />
      </section>
    );

  if (job?.status === 'failed')
    return (
      <section className="screen s3">
        {job.failure?.code === 'photo_integrity' ? (
          <IntegrityFailure
            eyebrow={info.title}
            projectId={projectId}
            photoIds={job.failure.photoIds}
            dataset={dataset.data}
          />
        ) : (
          <div>
            <p className="eyebrow">{info.title}</p>
            <PageHeading>{M.failedTitle}</PageHeading>
            <p className="lead">{job.error ?? M.failedFallback}</p>
          </div>
        )}
        {recap}
        {searchBanner}
        {initializationWarning}
        <div className="center">
          <Button
            // 원본 확인 실패를 고치는 길이 있는 관리자에게는 그 길(저장 공간 열기)이 주 단추다
            variant={job.failure?.code === 'photo_integrity' && admin ? 'default' : 'primary'}
            size="big"
            disabled={start.isPending || searchActive || Boolean(plan.data?.blockedReason)}
            onClick={() => begin()}
          >
            {M.retrain}
          </Button>
          <LinkButton onClick={() => navigate(`/p/${projectId}/data`)}>{M.backToData}</LinkButton>
        </div>
        {advancedNode}
      </section>
    );

  // 작업을 읽었으면 작업의 확인된 상태만 믿는다 (영수증으로 멈춤이 확인되기 전에는 "중지됨"이라 하지 않는다).
  if (job ? job.status === 'cancelled' : project.data.status === 'cancelled')
    return (
      <section className="screen s3">
        <div>
          <p className="eyebrow">{info.title}</p>
          <PageHeading>{M.stoppedTitle}</PageHeading>
          <p className="lead">{M.stoppedLead}</p>
        </div>
        {recap}
        {searchBanner}
        {initializationWarning}
        <div className="center">
          <Button
            variant="primary"
            size="big"
            disabled={start.isPending || searchActive || Boolean(plan.data?.blockedReason)}
            onClick={() => begin()}
          >
            {M.retrain}
          </Button>
          <LinkButton onClick={() => navigate(`/p/${projectId}/data`)}>{M.backToData}</LinkButton>
        </div>
        {advancedNode}
      </section>
    );

  const alreadyBuilt = project.data.status === 'trained';
  return (
    <section className="screen s3">
      <div>
        <p className="eyebrow">{info.title}</p>
        <PageHeading>{alreadyBuilt ? M.builtTitle : M.readyTitle}</PageHeading>
        <p className="lead">{alreadyBuilt ? M.builtLead : M.readyLead}</p>
      </div>
      {recap}
      {project.data.sample && !alreadyBuilt && (
        <Card pad className="guide-card stack-sm" role="note">
          <p>
            <b>{H.sampleGuide.title}</b>
          </p>
          <p className="small">{H.sampleGuide.train}</p>
        </Card>
      )}
      {searchBanner}
      {initializationWarning}
      {plan.data?.blockedReason ? (
        <div role="status">
          <WarningBox tone="warn" title={M.blockedTitle} body={plan.data.blockedReason}>
            <Button size="sm" onClick={() => navigate(`/p/${projectId}/data`)}>
              {M.backToData}
            </Button>
          </WarningBox>
        </div>
      ) : (
        imbalanceWarning && (
          <WarningBox tone="warn" title={imbalanceWarning.title} body={imbalanceWarning.body}>
            <Button size="sm" onClick={() => navigate(`/p/${projectId}/data`)}>
              {M.backToData}
            </Button>
          </WarningBox>
        )
      )}
      <div className="center train-acts">
        {alreadyBuilt && (
          // 모델이 이미 있으면 결과를 보는 것이 주된 다음 일이다. 다시 학습은 보조 단추로 둔다.
          <Button variant="primary" size="big" onClick={() => navigate(`/p/${projectId}/result`)}>
            {M.viewResult}
          </Button>
        )}
        <Button
          variant={alreadyBuilt ? 'default' : 'primary'}
          size={alreadyBuilt ? undefined : 'big'}
          disabled={
            start.isPending || searchActive || !plan.data || Boolean(plan.data?.blockedReason)
          }
          aria-busy={start.isPending}
          onClick={() => begin()}
        >
          {start.isPending ? M.starting : alreadyBuilt ? M.retrain : M.start}
        </Button>
        {!alreadyBuilt && (
          <span className="hint">
            <Pill tone="ok">{T.recommended}</Pill> {M.startHint}
          </span>
        )}
      </div>
      <AllowanceLine kind="jobs" />
      {start.isError && (
        <div role="alert">
          <WarningBox
            tone="warn"
            title={M.startFailedTitle}
            body={start.error instanceof ApiError ? start.error.message : M.startFailed}
          />
        </div>
      )}
      {plan.data?.anomaly?.warnings.map((warning) => (
        <p key={warning} className="warn">
          {warning}
        </p>
      ))}
      {!anomaly && (
        <details className="adv">
          <summary>
            {M.advancedSummary} <span className="muted small">{M.advancedNote}</span>
          </summary>
          <div className="body">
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
            {caps.trainingOptions && (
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
                      <option key={o}>{o}</option>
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
                      <option key={o}>{o}</option>
                    ))}
                  </select>
                </div>
              </>
            )}
            <p className="small muted">{M.moreSettings}</p>
          </div>
        </details>
      )}
      {advancedNode}
    </section>
  );
}

/** 장치를 기다리는 이유. 관리자에게는 서버 GPU 화면으로 가는 길을 준다. */
function WaitNote({ reason }: { reason: string }) {
  const admin = useCanAdminister();
  return (
    <div role="status" className="stack wait-note">
      <p>
        <b>{G.waitTitle}</b> {reason}
      </p>
      {admin && (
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
