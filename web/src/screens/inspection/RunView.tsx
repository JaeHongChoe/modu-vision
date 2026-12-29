import { useQueryClient } from '@tanstack/react-query';
import { storageWarning } from '../../api/errors';
import { FolderSelect } from '../../components/FolderSelect';
import { overview } from '../../messages.operation';
import { operatePath } from '../operation/paths';
import { paceLine } from '../../domain/progress';
import { watchHistory } from '../../messages.inspect';
import { permission } from '../../messages.access';
import { usePersonName } from '../TeamSession';
import { DeletedRun, RunLifecycle } from './RunLifecycle';
import { WatchPanel } from './WatchPanel';
import { CopyFolderHold } from './CopyFolderHold';
import { useReviewEntry, useReviewReturn } from './useReviewEntry';
import { entryReady, useStartWait } from './useStartWait';
import { keepOrder } from './pageOrder';
import { type SyntheticEvent, useEffect, useMemo, useRef, useState } from 'react';
import { AppliedRegion } from './InspectionRegionNotice';
import { Link, useNavigate } from 'react-router-dom';
import {
  ApiError,
  refreshInspectionPolicy,
  useCancelInspection,
  useApi,
  useCopyInspection,
  useInspectionRecord,
  useInspectionFolders,
  useInspectionUrls,
  useModels,
  useTrainingCatalogue,
  type DownloadedFile,
  type InspectionRow,
  type InspectionRun,
  type Project,
  useCanAdminister,
} from '../../api';
import { useFileDownload } from '../../api/fileDownload';
import { isActiveRun, isInterruptedWatch, isOpenRun } from '../../api/inspection';
import { Button, LinkButton } from '../../components/Button';
import { Card } from '../../components/Card';
import { thresholdFormatter } from '../../domain/anomaly';
import { ConfirmDialog } from '../../components/Dialogs';
import { DownloadRefusal } from '../../components/FileDownload';
import { PageHeading } from '../../components/PageHeading';
import { ProgressBar } from '../../components/ProgressBar';
import { Pill } from '../../components/Tag';
import { Segmented } from '../../components/Segmented';
import { ErrorBlock, LoadingBlock } from '../../components/StateMessage';
import { RejectElsewhere } from './HeldElsewhere';
import { RecordedVerdict } from '../../components/RecordedVerdict';
import { VerdictBadge } from '../../components/VerdictBadge';
import { SortIcon, VerdictShape, type ShapeTone } from '../../components/icons';
import { evidence as E } from '../../messages.evidence';
import { RunRejectNotice } from '../operation/RejectSafetyNotice';
import { SecondCheckNotice } from './SecondCheckNotice';
import { CheckRejects } from './ReviewNext';
import { reviewNext as RN } from '../../messages.reviewnext';
import { HeldNote, isHeld } from '../result/PassEvidence';
import { WarningBox } from '../../components/Warning';
import {
  isPending,
  heldPassCount,
  openReviewCount,
  sortingCounts,
  policyLines,
  policyThreshold,
  runHeadline,
  runReviewLead,
  unsupportedPhoto,
  reviewListLabel,
  runSource,
  sameVerdict,
  suspicionLevel,
  markerWait,
  waitsToStore,
  unadmittedCount,
  unprocessedCount,
  type RowFilter,
} from '../../domain/inspection';
import {
  carriedDecisionOf,
  defaultRowFilter,
  rowVerdict,
  rowVerdictSpoken,
  decisionStatus,
  filterCarried,
  isAuditSample,
  type CarriedView,
} from '../../domain/inspection';
import {
  formatDateTime,
  formatRunName,
  formatShortId,
  formatStampSeconds,
  formatUnix,
} from '../../domain/format';
import { readingLine } from '../../domain/reading';
import { inspection as M, training as T } from '../../messages';
import { exportFileName } from '../../domain/download';
import { usePageTitle } from '../../usePageTitle';
import { ReviewClaim } from './ReviewClaim';
import { UnjudgedPhotos } from './UnjudgedPhotos';
import { RowReason, RowThumb } from './RowParts';
import { CarryMarker } from './CarryPanel';
import { carry as C, line as L } from '../../messages.line';
import { reviewFlow as RF, runStart as RS } from '../../messages.review';
import { WatchHistory } from './WatchHistory';
import { RunReadError, RunReadNotice } from './RunReadError';
import { keepsPage } from './keepRead';
import { progressCard } from '../../messages.sfRun';
import './run-progress.css';
import { modelTitle } from '../../domain/modelNames';
import { operation as O } from '../../messages.operation';
import { useFolderChoice } from './useFolderChoice';
import { UnsavedNotice } from './UnsavedNotice';
import { ReviewMode } from './ReviewMode';
import { DisplacedRejectNotice, WaitingNotice } from '../operation/RecordNotices';
import { useReviewRows, type useRunRows } from './useRunRows';
import { outputFolderLabel } from './folderNames';
import { copyResult as CR, runPages as RP, stoppedRun as SR } from '../../messages.inspect';

/** 검사 하나: 진행 → 요약·판정 기준 → 결과 목록(불합격·재검 먼저) → 한 장씩 확인 → 결과 저장 */
export function RunView({ project, runId }: { project: Project; runId: string }) {
  const navigate = useNavigate();
  const { query, deleted, checking } = useInspectionRecord(project.id, runId);
  usePageTitle(M.title, project.name);
  const back = () => navigate(`/p/${project.id}/operate/inspect`);
  if (deleted) return <DeletedRun project={project} archive={deleted} />;
  if (checking) return <LoadingBlock />;

  const { data, error } = query;
  const retry = () => void query.refetch();
  if (error && !(data && keepsPage(error)))
    return <RunReadError runId={runId} projectId={project.id} error={error} onRetry={retry} />;
  if (!data) return <LoadingBlock />;
  return (
    <>
      {error && <RunReadNotice error={error} onRetry={retry} />}
      <Run
        key={runId}
        project={project}
        run={data}
        read={query.isFetchedAfterMount}
        onBack={back}
      />
    </>
  );
}

/** 손대지 않은 접힘은 `open`을 따른다. 사람이 펴거나 접었거나 안의 칸을 쓰고 있으면, 검사가 끝나도 그대로 둔다. */
function useFold(open: boolean) {
  const [chosen, choose] = useState<boolean | null>(null);
  const shown = chosen ?? open;
  return {
    show: () => choose(true),
    details: {
      open: shown,
      onToggle: ({ currentTarget: fold }: SyntheticEvent<HTMLDetailsElement>) => {
        if (fold.open !== shown) choose(fold.open);
      },
    },
    body: { onFocus: () => choose(true) },
  };
}

function Run({
  project,
  run,
  read,
  onBack,
}: {
  project: Project;
  run: InspectionRun;
  /** 이 화면을 연 뒤에 검사를 읽었다 (아니면 앞서 읽어 둔 내용이다) */
  read: boolean;
  onBack: () => void;
}) {
  const cancel = useCancelInspection(project.id);
  const [selectedFilter, setFilter] = useState<RowFilter | null>(null);
  const [review, setReview] = useState<number | null>(null);
  const [machine, setMachine] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const active = isOpenRun(run);
  // 진행을 지켜보던 화면에서는 검사가 끝나도 진행 카드의 자리를 남긴다. 누르려던 ‘확인 시작’이 움직이지 않는다.
  const [watchedHere] = useState(active && !run.watch);
  const finishedHere = watchedHere && !active && run.total > 0;
  const interrupted = isInterruptedWatch(run);
  const manage = !project.access || project.access.actions.includes('manage');
  const frames = run.duplicateFrames;
  const replaced = run.replacedPhotos;
  // 확인 중에 남은 장수가 바뀌어도 확정한 사진과 되돌리기를 유지한다.
  const preferred = defaultRowFilter(run);
  const summary = useRef<HTMLDivElement>(null);
  const files = useRef<HTMLDetailsElement>(null);
  const previousDefault = useRef(preferred);
  const filter = selectedFilter ?? (review === null ? preferred : previousDefault.current);
  useEffect(() => {
    if (review === null) previousDefault.current = preferred;
  }, [review, preferred]);
  const qc = useQueryClient();
  const switches = run.modelSwitches?.length ?? 0;
  const lastPeriod = switches + 1;
  // 감시 상태를 읽은 뒤에만 근거를 갱신한다. 이전에 읽은 프로젝트만으로 전환 대기를 추정하지 않는다.
  const previousPeriod = useRef(lastPeriod);
  useEffect(() => {
    if (previousPeriod.current !== lastPeriod) {
      previousPeriod.current = lastPeriod;
      void refreshInspectionPolicy(qc, project.id);
    }
  }, [lastPeriod, project.id, qc]);
  const { list, rank, ranked, period } = useReviewRows(project, run, filter, {
    machine,
    reviewing: review !== null,
  });
  const headline = runHeadline(run);
  const emptyFolder = !run.watch && !!run.folder && !run.total;
  const receiving = active && emptyFolder && run.state !== 'stopping';
  const waits = active ? run.waitsForFile : null;
  const failedIntake = headline === 'failed' && emptyFolder;
  const unprocessed = unprocessedCount(run);
  const waiting = active && waitsToStore(run);
  const displaced = run.displacedRejects ?? [];
  const lastRows = switches
    ? list.rows.filter((row) => period(row).number === lastPeriod)
    : list.rows;
  const policy = policyThreshold(lastRows, project.task);
  const open = openReviewCount(run);
  const pendingStart = open > 0;
  const policyFold = useFold(!pendingStart && !emptyFolder);
  const filesFold = useFold(!pendingStart && !emptyFolder);
  const first = list.firstPending;
  const startWait = useStartWait(run, list);
  // 첫 재검 전과 마지막 확정 뒤에도 감시 중지 단추의 자리를 지킨다.
  const watching = !!run.watch && active;
  useReviewEntry(list.rows, entryReady(read, startWait, list) ? first : undefined, setReview);
  const openRow = useReviewReturn(review, setReview);
  const [page, setPage] = useState(0);
  const [carriedView, setCarriedView] = useState<CarriedView>('with');
  const placed = useRef<number[]>([]);
  const carriedCount = list.rows.filter((row) => carriedDecisionOf(row) !== null).length;
  const shownRows = filterCarried(list.rows, carriedView);
  // 이어받은 판정을 다시 확정해도 확인을 닫기 전에는 그 사진과 되돌리기를 잃지 않는다.
  const carriedSession = useRef(new Set<number>());
  useEffect(() => {
    if (review === null) carriedSession.current.clear();
    else if (carriedView === 'only')
      for (const row of shownRows) carriedSession.current.add(row.id);
  }, [review, carriedView, shownRows]);

  // 실시간 검사를 멈춘 때 폴더에 와 있던 파일 (접수 전이라 처리하지 못한 사진 수에 들지 않는다)
  const queued =
    run.watch && (headline === 'aborted' || headline === 'abortedAttention')
      ? unadmittedCount(run)
      : 0;
  const same = sameVerdict(run);
  const lead = same
    ? RN.allSameLead(run.total)
    : queued > 0
      ? SR.queued(queued, open, run.reviewCount)
      : headline === 'attention'
        ? run.secondChecks
          ? M.runLead.attentionWithSecond(open, run.reviewCount)
          : M.runLead.attention(open, run.reviewCount)
        : headline === 'abortedAttention'
          ? // 처리하지 못한 사진이 없으면(실시간 검사를 멈춘 경우 등) 그 말을 하지 않는다
            unprocessed > 0
            ? M.runLead.abortedAttention(open, run.reviewCount)
            : SR.attentionAllProcessed(open, run.reviewCount)
          : headline === 'heldReject'
            ? M.heldReject(run.othersRejectCount ?? 0)
            : headline === 'heldPass'
              ? M.heldPass(run.reviewCount)
              : headline === 'aborted' && unprocessed === 0
                ? run.processed === 0
                  ? SR.noneProcessed
                  : SR.allProcessed
                : headline === 'needsReview'
                  ? runReviewLead(run, list.rows)
                  : headline === 'accepted'
                    ? M.runLead.running
                    : M.runLead[headline];

  // 한 장씩 확인 중에는 확정 단추가 첫 화면에 보이도록 다른 블록을 두지 않는다.
  if (review !== null) {
    const rows =
      carriedView === 'only'
        ? list.rows.filter(
            (row) => carriedSession.current.has(row.id) || carriedDecisionOf(row) !== null,
          )
        : shownRows;
    return (
      <section className="screen inspection">
        <h1 className="sr">{M.runTitle[waiting ? 'waiting' : headline]}</h1>
        <ReviewMode
          project={project}
          run={run}
          rows={rows}
          startId={review}
          listLabel={reviewListLabel(filter, machine, carriedView)}
          ranked={ranked}
          rank={rank}
          more={
            carriedView === 'with'
              ? list
              : {
                  ...list,
                  includesPending: list.includesPending && carriedView !== 'only',
                }
          }
          onClose={() => setReview(null)}
        />
      </section>
    );
  }

  return (
    <section className="screen inspection">
      <div>
        <LinkButton onClick={onBack}>{M.backToRuns}</LinkButton>
        <p className="eyebrow field-control">
          {M.eyebrow(project.name)} · {formatRunName(run.createdAt, run.id)} ·{' '}
          {RS.runIdTitle(formatShortId(run.id))}
        </p>
        <p className="small muted">{runSource(run)}</p>
        <AppliedRegion task={project.task} region={run.appliedRegion} watch={Boolean(run.watch)} />
        <WatchHistory projectId={project.id} run={run} />
        <PageHeading>
          {same ? RN.allSame[same] : M.runTitle[waiting ? 'waiting' : headline]}
        </PageHeading>
        {waits ? (
          <div className="field-hint">
            <WaitingNotice waits={waits} />
          </div>
        ) : failedIntake ? (
          <div className="stack">
            <p className="warn field-hint" role="alert">
              {M.folderFailed} {run.stopReason || M.folderCheck}
            </p>
            <div>
              <Button variant="primary" onClick={onBack}>
                {M.nextInspection}
              </Button>
            </div>
          </div>
        ) : interrupted ? (
          <p className="lead run-lead-kept warn-text" role="alert">
            {run.stopReason} {manage ? L.live.interruptedAction : L.live.interruptedAsk}
          </p>
        ) : headline === 'failed' ? (
          <p className="warn field-hint" role="alert">
            {run.mode === 'sorting' ? SR.failedSorting : lead}
          </p>
        ) : (
          <p className={watchedHere || run.watch ? 'lead run-lead-kept' : 'lead'} role="status">
            {run.mode === 'sorting' && headline === 'watching' ? O.sorting.watching : lead}
          </p>
        )}
        {run.trial && (
          <p className="small">
            <Pill tone="warn">{O.trial.tag}</Pill>{' '}
            {run.mode === 'sorting' ? O.trial.output : O.trial.note}
          </p>
        )}
      </div>

      {!run.watch && (active || run.processed < run.total || finishedHere) && (
        <Card pad className={watchedHere ? 'stack run-progress-kept' : 'stack'}>
          <div className="run-head">
            <span aria-live="polite">
              {receiving ? M.folderReading : M.progressText(run.processed, run.total)}
            </span>
            {active && (
              <Button
                variant="danger"
                size="sm"
                disabled={run.state === 'stopping' || cancel.isPending}
                onClick={() => setConfirmCancel(true)}
              >
                {run.state === 'stopping' ? M.cancelling : M.cancel}
              </Button>
            )}
          </div>
          {!receiving && (
            <ProgressBar
              value={run.total ? run.processed / run.total : null}
              label={M.progressAria}
            />
          )}
          {active && !receiving && run.pace && !waits && (
            <p className="small muted" data-testid="inspection-pace">
              {paceLine(run.pace)}
            </p>
          )}
          {watchedHere && !receiving && (active ? !run.pace || waits : unprocessed > 0) && (
            <p className="small" aria-hidden="true">
              &nbsp;
            </p>
          )}
          {finishedHere && run.processed >= run.total && (
            <p className="small muted">{progressCard.finished}</p>
          )}
          {cancel.isError && (
            <p role="alert">
              {cancel.error instanceof ApiError ? cancel.error.message : M.cancelFailed}
            </p>
          )}
        </Card>
      )}
      <ConfirmDialog
        open={confirmCancel}
        onOpenChange={setConfirmCancel}
        title={M.cancelConfirmTitle}
        body={M.cancelConfirmBody}
        keepLabel={M.cancelKeep}
        confirmLabel={M.cancelConfirm}
        onConfirm={() => cancel.mutate(run.id)}
      />

      {!failedIntake && !receiving && (
        <>
          <div className="run-summary" ref={summary} tabIndex={-1} id="run-summary">
            <Summary run={run} unprocessed={unprocessed} />
            <Button
              size="sm"
              onClick={() => {
                const fold = files.current;
                if (!fold) return;
                filesFold.show();
                fold.open = true;
                fold.querySelector('summary')?.focus({ preventScroll: true });
                fold.scrollIntoView({ block: 'start' });
              }}
            >
              {RS.files}
            </Button>
          </div>
          {headline !== 'heldReject' && !!run.othersRejectCount && (
            <p className="small">{M.heldReject(run.othersRejectCount)}</p>
          )}
          {headline !== 'heldPass' && heldPassCount(run) > 0 && (
            <p className="small">{M.heldPass(heldPassCount(run))}</p>
          )}
          {/* 다음 할 일이 안내보다 먼저다: 안내가 늘어도 ‘확인 시작’은 첫 화면의 같은 자리에 있다. */}
          {(pendingStart || watching) && (
            <StartBlock
              watching={watching}
              onRevisit={setReview}
              sorting={run.mode === 'sorting'}
              count={open}
              total={run.reviewCount}
              allClaimed={list.allClaimed}
              hasProcessingFailure={list.hasProcessingFailure}
              disabled={!first || startWait || !!list.pendingError}
              loading={startWait || (!first && !list.pendingError && list.pendingLoading)}
              onStart={() => {
                if (!first) return;
                if (carriedView === 'only') {
                  setPage(0);
                  setCarriedView('with');
                }
                if (!list.includesPending) {
                  setMachine(false);
                  setFilter(null);
                  setPage(0);
                }
                setReview(first.id);
              }}
            />
          )}
          {same === 'NG' && <CheckRejects projectId={project.id} run={run} />}
          {!pendingStart && <UnsavedNotice open={setReview} />}
          {pendingStart && list.pendingError && !list.includesPending && (
            <ErrorBlock
              message={storageWarning(list.pendingError) ?? M.listFailed}
              onRetry={() => void list.retryPending()}
            />
          )}
          {displaced.length > 0 && (
            <DisplacedRejectNotice
              projectId={project.id}
              count={run.displacedRejectCount ?? displaced.length}
              items={displaced}
            />
          )}
          {!run.watch && unprocessed > 0 && (
            <>
              <div className="row between">
                <p className="small">{M.unprocessedNext}</p>
                <Button size="sm" onClick={onBack}>
                  {M.nextInspection}
                </Button>
              </div>
              <p className="small muted">{SR.unjudgedAgain}</p>
            </>
          )}
          {unprocessed > 0 && <UnjudgedPhotos projectId={project.id} runId={run.id} />}
          {run.watch?.copyTo && <CopyFolderHold projectId={project.id} folder={run.watch.copyTo} />}
          {/* 감시의 상태와 정지 단추는 ‘확인 시작’ 아래에 선다. 멈추면 이 카드가 없어져도 위의 단추는 움직이지 않는다. */}
          {run.watch &&
            active &&
            (manage ? (
              <WatchPanel projectId={project.id} run={run} />
            ) : (
              <p className="small muted">{permission.manage}</p>
            ))}
          {/* 처리 속도·남은 시간은 서버가 잰다 (backend/api/v2/progress_estimate.py) */}
          {run.watch && headline === 'watching' && run.pace && !waiting && (
            <p className="small muted" data-testid="inspection-pace">
              {paceLine(run.pace, markerWait(run))}
            </p>
          )}
          {run.watch && !active && (
            <p className="small" role="note">
              {SR.watchStopped(markerWait(run))}
            </p>
          )}
          {replaced && replaced.count > 0 && (
            <section className="stack-sm replaced-photos" aria-label={L.live.replacedLabel}>
              <WarningBox
                tone="warn"
                title={L.live.replaced(replaced.count)}
                body={L.live.replacedNote}
              />
              <div className="small">
                <b>{L.live.replacedNames(replaced.recent.length)}</b>
                <ul className="keylist">
                  {replaced.recent.map((photo, i) => (
                    <li key={i} dir="auto">
                      {L.live.replacedLine(
                        photo.name,
                        formatStampSeconds(photo.receivedAt),
                        formatStampSeconds(photo.replacedAt),
                        photo.removed,
                        photo.cause ? (L.live.replacedCause[photo.cause] ?? null) : null,
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            </section>
          )}
          {run.watch && frames && frames.skipped > 0 && (
            <section className="stack-sm skipped-frames" aria-label={L.live.duplicateLabel}>
              <WarningBox
                tone="warn"
                title={L.live.skipped(frames.skipped)}
                body={
                  frames.consecutive >= 3
                    ? overview.alerts.frozen(frames.consecutive)
                    : L.live.skippedNote
                }
              >
                <Link
                  to={
                    operatePath(project.id, 'records') +
                    '?verdict=' +
                    encodeURIComponent(L.live.skippedVerdict)
                  }
                >
                  {L.live.skipRecords}
                </Link>
              </WarningBox>
              <div className="small">
                <b>{L.live.skippedNames(frames.recentNames.length)}</b>
                <ul className="keylist">
                  {frames.recentNames.map((name, i) => (
                    <li key={i} dir="auto">
                      {name}
                    </li>
                  ))}
                </ul>
              </div>
            </section>
          )}
          <SecondCheckNotice projectId={project.id} run={run} />
          {/* 검사 당시의 보류 여부와 그 수는 서버의 검사 요약을 따른다. 이전 서버는 지금 프로젝트의 근거로 정한다. */}
          {run.mode !== 'sorting' &&
            switches === 0 &&
            !(run.modelInputReviewCount && !run.heldGoodReviewCount) && (
              <HeldNote
                project={project}
                held={run.automaticPassHeld ?? isHeld(project)}
                count={run.heldGoodReviewCount ?? null}
              />
            )}
          {run.mode !== 'sorting' && switches > 0 && !!run.heldGoodReviewCount && (
            <p className="held-note">{watchHistory.held(run.heldGoodReviewCount)}</p>
          )}
          <RunRejectNotice run={run} />
          <Results
            projectId={project.id}
            run={run}
            machine={machine}
            onMachine={(checked) => {
              setPage(0);
              setCarriedView('with');
              setMachine(checked);
            }}
            page={page}
            setPage={setPage}
            placed={placed}
            carriedCount={carriedCount}
            shownRows={shownRows}
            period={period}
            carriedView={carriedView}
            setCarriedView={(view) => {
              setPage(0);
              setCarriedView(view);
            }}
            filter={filter}
            onFilter={(f) => {
              setPage(0);
              setCarriedView('with');
              setFilter(f);
            }}
            list={list}
            hideStart={pendingStart}
            anomaly={project.task === 'anomaly'}
            ranked={ranked}
            rank={rank}
            onOpen={openRow}
          />
        </>
      )}
      {/* 판정 기준, 그다음 보관·보고서·결과 저장. 확인할 사진이 남아 있으면 둘 다 접어 둔다. */}
      <details className="adv run-fold" {...policyFold.details}>
        <summary>{RS.policySummary}</summary>
        <div className="body" {...policyFold.body}>
          <Policy
            run={run}
            task={project.task}
            threshold={policy}
            failThreshold={lastRows.find((row) => row.failThreshold !== undefined)?.failThreshold}
            project={project}
          />
        </div>
      </details>
      <details ref={files} className="adv run-fold" {...filesFold.details}>
        <summary>{RS.archiveSummary}</summary>
        <div className="body stack" {...filesFold.body}>
          <RunLifecycle projectId={project.id} run={run} />
          <Outputs project={project} run={run} />
          {!failedIntake && !receiving && (
            <a
              href="#run-summary"
              onClick={(event) => {
                event.preventDefault();
                summary.current?.focus({ preventScroll: true });
                summary.current?.scrollIntoView({ block: 'center' });
              }}
            >
              {pendingStart || watching ? RS.backToReview : RS.backToCounts}
            </a>
          )}
        </div>
      </details>
    </section>
  );
}

/** 확인할 사진이 있으면 맨 위에 둔다: 몇 장이 남았는지와 시작 단추. 보관·보고서·판정 기준은 그 아래 접힘에 있다. */
function StartBlock({
  watching,
  onRevisit,
  allClaimed,
  hasProcessingFailure,
  loading,
  sorting,
  count,
  total,
  disabled,
  onStart,
}: {
  watching: boolean;
  onRevisit: (id: number) => void;
  allClaimed: boolean;
  hasProcessingFailure: boolean;
  loading: boolean;
  sorting: boolean;
  count: number;
  total: number;
  disabled: boolean;
  onStart: () => void;
}) {
  if (count === 0)
    return (
      <Card pad className="review-start">
        <div role="status">
          <h2 className="h3">{RS.emptyWatch}</h2>
          <p className="small muted">{RS.awaitReview}</p>
        </div>
      </Card>
    );
  return (
    <Card pad className="review-start">
      <div>
        <h2 className="h3">{RS.startTitle(count, total)}</h2>
        <p className="small muted">
          {loading
            ? M.reviewLoading
            : allClaimed
              ? M.allClaimed
              : watching && hasProcessingFailure
                ? RS.watchFailure
                : RS.startNote(sorting, hasProcessingFailure)}
        </p>
      </div>
      <UnsavedNotice open={onRevisit} />
      <Button variant="primary" disabled={disabled} onClick={onStart}>
        {M.reviewStart}
      </Button>
    </Card>
  );
}

/* ---------- 요약 ---------- */

function Summary({ run, unprocessed }: { run: InspectionRun; unprocessed: number }) {
  const tiles: { key: string; label: string; value: number; cls: string; shape?: ShapeTone }[] =
    run.mode === 'inspection'
      ? [
          { key: 'OK', label: M.verdict.OK, value: run.counts.OK ?? 0, cls: 'a', shape: 'ok' },
          { key: 'NG', label: M.verdict.NG, value: run.counts.NG ?? 0, cls: 'b', shape: 'bad' },
          {
            key: 'REVIEW',
            label: M.reviewPending(run.reviewCount),
            value: run.reviewCount,
            cls: 'c',
            shape: 'recheck',
          },
        ]
      : [
          ...sortingCounts(run).map(([k, v]) => ({
            key: `class:${k}`,
            label: M.sortedKind(k),
            value: v,
            cls: 'n',
          })),
          ...(run.closedFailureCount
            ? [
                {
                  key: 'closed',
                  label: M.closedFailure,
                  value: run.closedFailureCount,
                  cls: 'b',
                  shape: 'bad' as const,
                },
              ]
            : []),
          {
            key: 'REVIEW',
            label: M.reviewPending(run.reviewCount),
            value: run.reviewCount,
            cls: 'c',
            shape: 'recheck',
          },
        ];
  if (run.handledCount)
    tiles.push({ key: 'handled', label: RF.handled.count, value: run.handledCount, cls: 'n' });
  if (unprocessed > 0)
    tiles.push({
      key: 'unprocessed',
      label: M.unprocessed(unprocessed),
      value: unprocessed,
      cls: 'c',
      shape: 'recheck',
    });
  return (
    <div className="run-counts" role="group" aria-label={M.summaryAria}>
      {tiles.map((t) => (
        <div key={t.key} className={t.cls}>
          <b>{t.value.toLocaleString('ko-KR')}</b>
          <span>
            {t.shape && <VerdictShape tone={t.shape} />}
            {t.label}
          </span>
        </div>
      ))}
    </div>
  );
}

/* ---------- 이 검사가 쓴 판정 기준 (서버가 알려 준 것만) ---------- */

function Policy({
  run,
  task,
  threshold,
  failThreshold,
  project,
}: {
  run: InspectionRun;
  task: Project['task'];
  threshold: number | null;
  failThreshold?: number | null;
  project: Project;
}) {
  const person = usePersonName();
  const navigate = useNavigate();
  const projectId = project.id;
  const models = useModels(projectId);
  const catalogue = useTrainingCatalogue(projectId).data?.models;
  const model = models.data?.items.find((m) => m.id === run.modelId);
  const { lines, recorded } = policyLines(
    run,
    task,
    threshold,
    formatDateTime(run.policy?.modelCreatedAt) ?? formatUnix(model?.createdAt),
    models.isSuccess ? (model ? modelTitle(model, catalogue) : null) : { status: models.status },
    person,
    failThreshold,
  );
  return (
    <Card pad className="stack">
      <h2>
        {run.modelSwitches?.length
          ? watchHistory.latest(run.modelSwitches.length + 1)
          : M.policyTitle}
      </h2>
      {!!run.modelSwitches?.length && <p className="small">{watchHistory.scope}</p>}
      {models.isPending && (
        <p className="small muted" role="status">
          {T.modelsLoading}
        </p>
      )}
      {models.isError && (
        <ErrorBlock message={T.modelsFailed} onRetry={() => void models.refetch()} />
      )}
      <ul className="small keylist">
        {lines.map((l) => (
          <li key={l}>{l}</li>
        ))}
      </ul>
      <p className="small muted">
        {!recorded
          ? M.policyMissing
          : run.mode === 'sorting'
            ? M.sortingPolicy
            : run.modelSwitches?.length
              ? watchHistory.previousRules
              : M.policyFrozen}
      </p>
      {!recorded && threshold === null && <p className="small muted">{M.policyUnknown}</p>}
      <p className="small muted">
        {M.policyChange}{' '}
        <LinkButton onClick={() => navigate(`/p/${projectId}/result`)}>{M.policyLink}</LinkButton>
      </p>
    </Card>
  );
}

/* ---------- 결과 목록 ---------- */

function Results({
  projectId,
  run,
  machine,
  onMachine,
  page,
  setPage,
  placed,
  carriedCount,
  shownRows,
  period,
  carriedView,
  setCarriedView,
  filter,
  onFilter,
  list,
  hideStart,
  anomaly,
  ranked,
  rank,
  onOpen,
}: {
  projectId: string;
  anomaly: boolean;
  ranked: boolean;
  rank: (row: InspectionRow) => number | null;
  run: InspectionRun;
  machine: boolean;
  onMachine: (checked: boolean) => void;
  page: number;
  setPage: (n: number) => void;
  placed: { current: number[] };
  carriedCount: number;
  shownRows: InspectionRow[];
  period: ReturnType<typeof useReviewRows>['period'];
  carriedView: CarriedView;
  setCarriedView: (view: CarriedView) => void;
  filter: RowFilter;
  onFilter: (f: RowFilter) => void;
  list: ReturnType<typeof useRunRows>;
  /** 맨 위의 확인 시작 블록이 이미 있으면 목록 머리에는 두지 않는다 */
  hideStart: boolean;
  onOpen: (id: number) => void;
}) {
  const labelCount = (word: string, n: number) => (machine ? word : M.filterCount(word, n));
  const options: { value: RowFilter; label: string }[] =
    run.mode === 'inspection'
      ? [
          {
            value: 'attention',
            label: labelCount(M.filterAttention, (run.counts.NG ?? 0) + run.reviewCount),
          },
          { value: 'NG', label: labelCount(M.verdict.NG, run.counts.NG ?? 0) },
          { value: 'REVIEW', label: labelCount(M.verdict.REVIEW, run.reviewCount) },
          { value: 'OK', label: labelCount(M.verdict.OK, run.counts.OK ?? 0) },
          { value: 'all', label: M.filterAll },
        ]
      : [
          { value: 'REVIEW', label: labelCount(M.verdict.REVIEW, run.reviewCount) },
          { value: 'all', label: M.filterAll },
        ];
  const current = options.some((o) => o.value === filter) ? filter : (options[0]?.value ?? 'all');
  const first = shownRows.find((r) => isPending(r) || r.verdict === 'NG');
  const needsReview = (run.needsReviewCount ?? 0) > 0;
  const withdrawn = Boolean(
    run.invalidatedReviewCount ||
    run.modelInputReviewCount ||
    shownRows.some((row) => row.reason === 'legacy_model_inputs' || unsupportedPhoto(row)),
  );
  // 수백 장을 한꺼번에 그리지 않는다: 50장씩 쪽으로 나누고, 읽은 쪽이 모자라면 다음 쪽을 읽는다
  const tableTop = useRef<HTMLDivElement>(null);
  const size = RP.size;
  const filtered = carriedView !== 'with';
  const total = list.hasMore ? (filtered ? null : list.total) : shownRows.length;
  const lastPage = total === null ? null : Math.max(0, Math.ceil(total / size) - 1);
  const at = lastPage === null ? page : Math.min(page, lastPage);
  // 첫 쪽은 지금의 정렬 그대로 보이고, 다음 쪽으로 넘긴 뒤에는 이미 놓인 행의 자리를 지킨다 (pageOrder)
  const ordered = useMemo(() => {
    const next = page === 0 ? shownRows : keepOrder(placed.current, shownRows);
    placed.current = next.map((r) => r.id);
    return next;
  }, [page, placed, shownRows]);
  const pageRows = ordered.slice(at * size, (at + 1) * size);
  const { hasMore, loadingMore, loadMore } = list;
  useEffect(() => {
    if (hasMore && !loadingMore && (at + 1) * size >= shownRows.length) loadMore();
  }, [hasMore, loadingMore, loadMore, at, size, shownRows.length]);
  const turn = (to: number) => {
    setPage(to);
    tableTop.current?.scrollIntoView({ block: 'start', behavior: 'instant' });
  };
  return (
    <div className="run-table-wrap" ref={tableTop}>
      <div className="row between">
        <h2>{M.listTitle}</h2>
        {/* 확인할 사진이 있으면 주요 단추, 없으면 한 장씩 보는 보조 단추. 볼 사진이 없으면 단추를 두지 않는다. */}
        {!hideStart && needsReview && (
          <Button
            variant="primary"
            size="sm"
            disabled={shownRows.length === 0}
            onClick={() => {
              const target = first ?? shownRows[0];
              if (target) onOpen(target.id);
            }}
          >
            {M.reviewStart}
          </Button>
        )}
        {!hideStart && !needsReview && shownRows.length > 0 && (
          <Button size="sm" onClick={() => shownRows[0] && onOpen(shownRows[0].id)}>
            {RF.browse}
          </Button>
        )}
      </div>
      <div className="row between">
        <p className="muted section-lead">
          {machine
            ? withdrawn
              ? M.withdrawnFilterHelp
              : M.initialFilterHelp
            : M.currentFilterHelp}
          {ranked && (
            <span className="note-line">
              {E.order.label} · {anomaly ? E.order.anomalyRanked : E.order.ranked}
            </span>
          )}
        </p>
        <label className="run-machine-filter small">
          <input
            type="checkbox"
            checked={machine}
            onChange={(event) => onMachine(event.target.checked)}
          />
          {M.initialFilter}
        </label>
      </div>
      {list.rows.some((r) => r.candidates !== undefined) && (
        <p className="small">
          <Pill tone="warn">{M.experimentalTag}</Pill> {M.experimentalNote}
        </p>
      )}
      {isActiveRun(run.state) && run.processed < run.total && run.reviewCount > 0 && (
        <p className="small">{M.failClosed}</p>
      )}
      <Segmented label={M.filterLabel} value={current} options={options} onChange={onFilter} />
      {(carriedCount > 0 || filtered) && (
        <label className="carried-view small">
          <span>{C.carriedViewLabel}</span>
          <select
            className="select"
            value={carriedView}
            onChange={(e) => setCarriedView(e.target.value as CarriedView)}
          >
            {(['with', 'without', 'only'] as const).map((v) => (
              <option key={v} value={v}>
                {C.carriedView[v]}
              </option>
            ))}
          </select>
          <span className="muted">{C.carriedCount(carriedCount)}</span>
        </label>
      )}
      <div className="field-control">
        {list.loading && !list.error && <LoadingBlock text={M.listRefreshing} />}
        {list.error && (
          <ErrorBlock
            message={
              storageWarning(list.error) ??
              (list.error instanceof ApiError ? list.error.message : M.listFailed)
            }
            onRetry={list.retry}
          />
        )}
        {!list.loading && !list.error && list.rows.length === 0 && (
          <p className="muted">
            {current === 'all' && run.processed === 0 ? M.listEmpty : M.listEmptyFilter}
          </p>
        )}
        {filtered &&
          !list.loading &&
          !list.error &&
          list.rows.length > 0 &&
          shownRows.length === 0 &&
          (list.hasMore ? <LoadingBlock /> : <p className="muted">{C.carriedEmpty}</p>)}
        {shownRows.length > 0 && (
          <div className="table-scroll">
            <table className="data-table run-table">
              <caption className="sr">{M.listTitle}</caption>
              <thead>
                <tr>
                  <th scope="col">No.</th>
                  <th scope="col">{M.thumbHeader}</th>
                  <th scope="col">파일</th>
                  <th scope="col">판정</th>
                  {ranked && (
                    <th
                      scope="col"
                      aria-sort="other"
                      title={anomaly ? E.order.anomalyHint : E.order.rankedHint}
                    >
                      {anomaly ? E.order.anomalyColumn : E.order.column} <SortIcon />
                      <span className="sr">
                        {' '}
                        — {anomaly ? E.order.anomalyRanked : E.order.ranked}
                      </span>
                    </th>
                  )}
                  <th scope="col">상태</th>
                </tr>
              </thead>
              <tbody>
                {pageRows.map((r) => (
                  <Row
                    key={r.id}
                    projectId={projectId}
                    row={r}
                    periodLabel={period(r).label}
                    claim={run.reviewClaims?.[r.id]}
                    trial={!!run.trial}
                    sorting={run.mode === 'sorting'}
                    anomaly={anomaly}
                    score={ranked ? rank(r) : undefined}
                    onOpen={() => onOpen(r.id)}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
        {(at > 0 || (lastPage === null ? hasMore : at < lastPage)) && (
          <div className="bin-more" role="group" aria-label={RP.group}>
            <Button size="sm" disabled={at === 0} onClick={() => turn(at - 1)}>
              {RP.prev}
            </Button>
            <span className="small muted" aria-live="polite">
              {RP.range(
                Math.min(at * size + 1, Math.max(shownRows.length, 1)),
                Math.min((at + 1) * size, shownRows.length),
                total,
              )}
            </span>
            <Button
              size="sm"
              disabled={
                lastPage === null
                  ? !hasMore && (at + 1) * size >= shownRows.length
                  : at >= lastPage || (at + 1) * size >= shownRows.length
              }
              onClick={() => turn(at + 1)}
            >
              {loadingMore && (at + 1) * size >= shownRows.length ? M.loadingMore : RP.next}
            </Button>
          </div>
        )}
      </div>
    </div>
  );
}

function Row({
  projectId,
  claim,
  sorting,
  trial,
  row,
  periodLabel,
  anomaly,
  score,
  onOpen,
}: {
  projectId: string;
  row: InspectionRow;
  periodLabel: string | null;
  claim?: 'mine' | 'other';
  trial: boolean;
  sorting: boolean;
  anomaly: boolean;
  /** 순서를 매긴 목록이면 이 사진의 불량 가능성 (계산할 수 없으면 null), 아니면 undefined */
  score?: number | null;
  onOpen: () => void;
}) {
  const person = usePersonName();
  const pendingRow = isPending(row);
  const decided = row.decision !== null && !row.needsReview ? row.decision : null;
  const { tone, text: word, machineWord } = rowVerdict(row, sorting);
  return (
    <tr data-inspection-row={row.id} className={pendingRow ? 'pending' : undefined}>
      <th scope="row" className="mono">
        {M.rowNo(row.id)}
      </th>
      <td className="run-thumb-cell">
        <RowThumb row={row} />
      </td>
      <td>
        <button
          type="button"
          className="link row-open"
          aria-label={M.rowAria(row.id, row.name, rowVerdictSpoken(row, sorting))}
          title={row.name}
          onClick={onOpen}
        >
          {row.name}
        </button>
        {periodLabel && <div className="small muted inspection-period">{periodLabel}</div>}
        {trial && <div className="small muted trial-mark">{O.trial.tag}</div>}
      </td>
      <td>
        <VerdictBadge tone={tone}>{word}</VerdictBadge>
      </td>
      {score !== undefined &&
        (anomaly ? (
          <td
            className="mono"
            title={
              !isAuditSample(row) && score != null && Number.isFinite(score)
                ? E.order.anomalyHint + ' · ' + score
                : E.order.anomalyHint
            }
          >
            {isAuditSample(row) || score === null
              ? '—'
              : Number.isFinite(score)
                ? thresholdFormatter(4, [
                    score,
                    row.passThreshold ?? row.threshold,
                    row.failThreshold,
                  ])(score)
                : E.order.level.must}
          </td>
        ) : (
          <SuspicionCell score={score} />
        ))}
      <td className="small">
        <span>
          {row.needsReview ? (
            <CarryMarker row={row} sorting={sorting} />
          ) : pendingRow ? (
            <b>{decisionStatus(row, null, sorting)}</b>
          ) : (
            decisionStatus(row, person(row.reviewer), sorting, person(row.secondReviewer) || null)
          )}
          {decided !== null && machineWord && machineWord !== word ? (
            <span className="muted">
              {' '}
              ·{' '}
              {row.reason === 'legacy_model_inputs' ? M.withdrawnVerdict : RF.machine(machineWord)}
            </span>
          ) : null}
          <RowReason row={row} />
        </span>
        <RecordedVerdict row={row} />
        <RejectElsewhere projectId={projectId} row={row} />
        {decided === 'NG' && row.closureReason && (
          <details className="note-line">
            <summary>{RF.closure.reason}</summary>
            <p>{row.closureReason}</p>
          </details>
        )}
        {row.handled && (
          <details className="note-line">
            <summary>{RF.handled.reason}</summary>
            <p>{row.handled.note}</p>
            <p className="muted">
              {RF.handled.by(person(row.handled.by), formatStampSeconds(row.handled.at))}
            </p>
          </details>
        )}
        {pendingRow && claim && (
          <>
            {' '}
            <ReviewClaim owner={claim} />
          </>
        )}
        {!sorting && row.passCriterion && (
          <div>
            {[overview.passCriterion[row.passCriterion.rule], row.passCriterion.reason]
              .filter(Boolean)
              .join(' · ')}
          </div>
        )}
        {isAuditSample(row) && (
          <>
            {' '}
            <Pill title={row.fieldAssignment?.percent === 100 ? E.audit.all : E.audit.why}>
              {E.audit.tag}
            </Pill>
          </>
        )}
        {row.readings && <span className="mono">{readingLine(row.readings)}</span>}
        {!row.needsReview && <CarryMarker row={row} sorting={sorting} />}
      </td>
    </tr>
  );
}

/** 불량 가능성: 세 단계 낱말, 점수는 title. 계산할 수 없으면 줄표. */
function SuspicionCell({ score }: { score: number | null }) {
  const level = suspicionLevel(score);
  return (
    <td className="small">
      {level && score !== null ? (
        <span
          className={`suspicion ${level}`}
          title={level === 'must' ? E.order.mustTitle : E.order.score(Math.round(score * 100))}
        >
          {E.order.level[level]}
        </span>
      ) : (
        <span className="muted">–</span>
      )}
    </td>
  );
}

/* ---------- 결과 저장 ---------- */

function Outputs({ project, run }: { project: Project; run: InspectionRun }) {
  const urls = useInspectionUrls(
    project.id,
    run.id,
    `${run.processed}:${run.reviewCount}:${run.state}`,
  );
  const api = useApi();
  const csv = useFileDownload<void, DownloadedFile>(() =>
    api.downloadInspectionCsv(project.id, run.id),
  );
  const active = isOpenRun(run);
  const empty = !active && run.processed === 0;
  const csvName = useMemo(
    () => exportFileName(project.name, M.csvFileKind, 'csv', run.createdAt),
    [project.name, run.createdAt],
  );
  return (
    <div className="outputs">
      <Card pad className="stack">
        <h2>{M.outputTitle}</h2>
        {run.trial && (
          <p className="small">
            <Pill tone="warn">{O.trial.tag}</Pill> {O.trial.output}
          </p>
        )}
        {unprocessedCount(run) > 0 && (
          <WarningBox
            tone="warn"
            title={M.partialOutputTitle}
            body={M.partialOutput(run.total, run.processed)}
          />
        )}
        <div className="row">
          <a
            className="btn"
            href={urls.csv}
            download={csvName}
            aria-busy={csv.isPending}
            onClick={(event) => {
              event.preventDefault();
              if (!csv.isPending) csv.mutate();
            }}
          >
            {csv.isPending ? M.csvReceiving : M.csv}
          </a>
          <span className="small muted">
            {active ? M.csvActive : empty ? M.csvEmpty : M.csvNote}
          </span>
        </div>
        <DownloadRefusal error={csv.error} fallback={M.csvFailed} />
        <hr className="rule" />
        <h3>{M.copyTitle}</h3>
        {empty ? <p role="status">{M.copyEmpty}</p> : <CopyResult project={project} run={run} />}
      </Card>
    </div>
  );
}

function CopyResult({ project, run }: { project: Project; run: InspectionRun }) {
  const admin = useCanAdminister();
  const folders = useInspectionFolders(project.id);
  const copy = useCopyInspection(project.id, run.id);
  const outputs = folders.data?.output ?? [];
  const {
    chosen: target,
    mark,
    select: setDest,
    missing,
  } = useFolderChoice(outputs, true, folders.data?.outputMarks);
  const active = isOpenRun(run);
  const blocked = run.needsReviewCount ?? 0;
  const copyError = copy.error instanceof ApiError ? copy.error : null;
  const missingOriginals = copy.data?.copied
    ? run.processed - Object.values(copy.data.copied).reduce((total, n) => total + n, 0)
    : 0;
  const copiedTo = copy.data ? outputFolderLabel(folders.data, copy.data.folder) : '';
  return (
    <>
      <p className="small muted">{run.mode === 'sorting' ? M.copySorted : M.copyNote}</p>
      {!active && blocked === 0 && run.reviewCount > 0 && (
        <p className="small">{M.copyPendingWarn(run.reviewCount)}</p>
      )}
      {blocked > 0 && <p role="status">{C.copyBlocked(blocked)}</p>}
      {folders.isLoading && <LoadingBlock />}
      {folders.isError && (
        <ErrorBlock message={M.loadFailed} onRetry={() => void folders.refetch()} />
      )}
      {folders.isSuccess && missing && (
        <p role="alert" className="form-error">
          {M.outputRemoved(missing)}
        </p>
      )}
      {folders.data && outputs.length === 0 && (
        <p className="muted">
          {admin ? M.copyNoneAdmin : M.copyNone}{' '}
          {admin && (
            <Link className="link" to="/admin/folders">
              {M.folderRegister}
            </Link>
          )}
        </p>
      )}
      {outputs.length > 0 && (
        <div className="row">
          <label className="sr" htmlFor="insp-out">
            {M.copyFolderLabel}
          </label>
          <FolderSelect
            displayName={target ? outputFolderLabel(folders.data, target) : ''}
            id="insp-out"
            className="select out-select"
            value={target}
            disabled={copy.isPending}
            onChange={(e) => {
              copy.reset();
              setDest(e.target.value);
            }}
          >
            {!target && (
              <option disabled value="">
                {M.outputAgain}
              </option>
            )}
            {outputs.map((o) => (
              <option key={o} value={o}>
                {outputFolderLabel(folders.data, o)}
              </option>
            ))}
          </FolderSelect>
          <Button
            disabled={
              active ||
              copy.isPending ||
              !target ||
              blocked > 0 ||
              folders.isError ||
              copyError?.code === 'not_found'
            }
            onClick={() =>
              copy.mutate(
                { folder: target, mark },
                {
                  onError: (error) => {
                    if (error instanceof ApiError && error.code === 'folder_changed') {
                      setDest('');
                      void folders.refetch();
                    }
                  },
                },
              )
            }
          >
            {copy.isPending ? M.copying : M.copyAction}
          </Button>
        </div>
      )}
      {copy.data && !copy.isPending && (
        <div className="stack small" role={missingOriginals ? 'alert' : 'status'}>
          <strong className={missingOriginals ? 'form-error' : undefined}>
            {missingOriginals ? CR.partial(copiedTo, missingOriginals) : CR.done(copiedTo)}
          </strong>
          <span className="mono">{CR.where(copy.data.snapshot)}</span>
          {copy.data.copied && <span>{CR.counts(copy.data.copied)}</span>}
          {!!copy.data.regionHeld && <span>{CR.regionHeld(copy.data.regionHeld)}</span>}
          {!!copy.data.restoredHeld && <span>{CR.restoredHeld(copy.data.restoredHeld)}</span>}
        </div>
      )}
      {active && <p className="small muted">{M.copyActive}</p>}
      {copy.isError && (
        <div className="row" role="alert">
          {copyError?.code === 'not_found' ? (
            <>
              <p>{M.folderNotFound}</p>
              <Button size="sm" onClick={() => void folders.refetch().then(() => copy.reset())}>
                {M.reloadFolders}
              </Button>
            </>
          ) : (
            <p className="form-error">{copyError ? copyError.message : M.copyFailed}</p>
          )}
        </div>
      )}
    </>
  );
}
