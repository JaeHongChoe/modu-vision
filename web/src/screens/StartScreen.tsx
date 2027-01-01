import { countWaiting } from '../domain/waitingCount';
import { record } from '../messages.record';
import { useRemovalSummary } from '../api/lifecycleHooks';
import { useRelease } from '../api/release';
import { FEW_PHOTOS } from '../domain/resultOutcome';
import {
  removalStatement,
  projectRemovalWork,
  readingHolds,
  removalWarning,
} from '../messages.lifecycle';
import { InspectionHistoryWarning } from './inspection/InspectionHistoryWarning';
import { calibration } from '../messages.calibration';
import { operatePath } from './operation/paths';
import { FilesChangedLine, operatingStopped } from './operation/FilesChangedNotice';
import { StoppedNotice } from './operation/StoppedNotice';
import { accounts } from '../messages';
import { HomeReadFailure, RowPicture } from './HomeReading';
import { permission, roles, queue as queueMessages } from '../messages.access';
import { useAccount, usePersonName } from './TeamSession';
import { UnsavedAnswers } from './inspection/UnsavedNotice';
import { useGoneKeeps } from './data/useGoneKeeps';
import { showsCreateBlock } from '../domain/teamStart';
import { limitedHome as LH } from '../messages.team';
import { isOver, useKeptBounds } from '../api/keptFigures';
import { notInTime, PreparingRecords } from './access/recordPreparation';
import { ExpertAnswers, useExpertAnswers } from './access/ExpertAnswers';
import {
  HeldLine,
  LeftOutNote,
  ReadAt,
  TodayQueue,
  heldNamed,
  useQueueRows,
} from './access/TodayQueue';
import { evidencePath } from './result/PassEvidence';
import { evidence as E } from '../messages.evidence';
import type { FieldNotice } from '../domain/fieldNotice';
import { Fragment, useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  ApiError,
  useApi,
  useCapabilities,
  useCreateProject,
  useCreateSampleProject,
  useDeleteProject,
  useRenameProject,
  useFirstProjects,
  useProjects,
  useHome,
  useSampleInfo,
  type ProjectSummary,
  type HomeState,
  type PassHolds,
  type ReviewEntry,
  type TaskKind,
} from '../api';
import { Button } from '../components/Button';
import { FormError } from '../components/FormError';
import { Card } from '../components/Card';
import { MenuButton } from '../components/MenuButton';
import { changedDecisions, CorrectionList } from '../components/CorrectionList';
import { ConfirmDialog, Drawer } from '../components/Dialogs';
import { useToast } from '../components/Toast';
import { PageHeading } from '../components/PageHeading';
import { usePageTitle } from '../usePageTitle';
import { CheckIcon } from '../components/icons';
import { TaskIcon } from '../components/TaskIcon';
import { Pill } from '../components/Tag';
import { Fold } from '../components/Fold';
import { failureReason } from '../domain/trainingFailure';
import {
  canTrain,
  nextStep,
  opensTrial,
  orderTrainingAlerts,
  resumeStep,
  splitByAge,
} from '../domain/resumeStep';
import { startJoin } from '../messages.sfStart';
import { seesNoProject } from '../domain/startJoin';
import { onePress, common, inspection, start as M } from '../messages';
import { operation as O, overview } from '../messages.operation';
import { home as H } from '../messages.home';
import { TASKS, defaultProjectName } from '../domain/tasks';
import { matchingProjects, operatingFirst, resumeRows, shownAbove } from '../domain/resumeRows';
import { formatDateTime, formatSecondOfDay, formatShortId } from '../domain/format';
import { trainingState as TS } from '../messages.trainingState';
import { synthetic as SY } from '../messages.synthetic';
import {
  DeviceProblemNote,
  FailureReason,
  LocationNotice,
  runTime,
  unfinished,
} from '../components/TrainingNotices';
import { reviewEntryState } from './inspection/useReviewEntry';
import { passLineProjects } from '../domain/nextStep';
import { PretrainedCreateWarning } from '../components/PretrainedPath';
import { WatchBehindToday } from './operation/WatchDelay';

/** 첫 줄 세 카드. 분류 카드는 양품/불량과 종류 분류를 함께 맡는다(분류 방식은 카드를 고른 뒤 정한다). */
const MAIN: TaskKind[] = ['goodbad', 'location', 'segmentation'];
/** "실험용 검사 유형" 접힘 안의 실험용 유형 (docs/STATUS.md의 실험용) */
const MORE: TaskKind[] = ['reading', 'enhancement', 'anomaly'];
type Receipt = { title: string; message: string; removal: unknown; lostId?: string };
const RECENT_SHOWN = 5;
const copyHold = overview.copyHold;

function focusCreateHeading(heading: HTMLElement | null) {
  heading?.focus({ preventScroll: true });
  heading?.scrollIntoView({ block: 'start' });
}

/** 첫 화면(오늘): 남은 재검 → 이어하기 → 새 검사 */
export function StartScreen() {
  usePageTitle(H.title);
  const { line } = useRelease();
  const preview = useFirstProjects();
  const projects = useProjects();
  useGoneKeeps(projects.data);
  const { projectAccess: access, site } = useApi();
  const hasSummary = Boolean(site?.getHome);
  const queue = useHome(projects.data);
  const reviewQueue = useQueueRows(access ? (projects.data ?? []) : []);
  const answers = useExpertAnswers(projects.data ?? []);
  const summaryUnknown = hasSummary && (queue.failed || !!queue.preparing);
  const readFailed = projects.isError || queue.failed || answers.isError;
  const combined =
    readFailed &&
    reviewQueue.failed &&
    !reviewQueue.loaded &&
    !reviewQueue.preparingProjects?.length &&
    reviewQueue.missing.every((item) => !item.noPhoto && !item.checking);
  // 확인 목록이 이전 기록을 정리하는 중이라고 답한 프로젝트는 그 문장 하나로 말한다 (LG11). 세지 못했다는 사실(queue.uncounted)은
  // 다음 할 일과 보류를 고를 때 그대로 쓴다.
  const preparing = new Set(reviewQueue.preparingProjects?.map((p) => p.id));
  const uncounted = queue.uncounted.filter((p) => !preparing.has(p.projectId));
  const hasProjects = (projects.data?.length ?? 0) > 0;
  const account = useAccount();
  const teamSettings = Boolean(useCapabilities().teamSettings);
  const canCreate = showsCreateBlock(projects.data ?? [], account, teamSettings);
  const pending = queue.loading || reviewQueue.pending;
  const opening = projects.isPending || (!projects.isFetchedAfterMount && projects.isFetching);
  const firstPage = !projects.isError && preview?.length ? preview : null;
  const createEarly = firstPage && opening && (!teamSettings || account?.administrator);
  // 처음 받은 목록이 자리 잡기 전에 카드를 보이면 누르려던 위치에 다른 작업이 들어온다.
  // 그 사이에 새 검사를 요청하면 바로 제목 아래에 연다. 이후 목록이 바뀌어도 작성 중인 양식은 옮기지 않는다.
  // 다른 화면에서 유형을 정해 온 경우(양품만 있는 프로젝트의 이상 영역 안내)에는 새 검사를 바로 연다.
  const wanted = (useLocation().state as { createTask?: TaskKind } | null)?.createTask;
  const [createAt, setCreateAt] = useState<'top' | 'end' | null>(wanted ? 'top' : null);
  if (createAt === null && projects.isSuccess && (!hasProjects || !pending)) {
    setCreateAt('end');
  }
  // 재검이 남은 프로젝트: 이어하기의 다음 할 일에서 그 재검을 되풀이해 권하지 않는다.
  const listed = new Set([
    ...reviewQueue.rows.map((r) => r.project.id),
    ...queue.entries.map((e) => e.project.id),
  ]);
  // 재검 목록 위에 이미 적은 보류는 아래 자동 합격 줄에서 되풀이하지 않는다.
  const named = heldNamed(
    access ? reviewQueue.rows : queue.entries.map(({ project }) => ({ project })),
    queue.held,
  );
  const passRows = passLineProjects(projects.data ?? [], queue.held).filter(
    (p) => !named.has(p.id),
  );
  const [drafting, setDrafting] = useState(false);
  // 마지막 프로젝트를 삭제하면 이어하기 목록도 사라진다. 정정 안내는 그 밖에 둔다.
  const [receipt, setReceipt] = useState<Receipt>();

  return (
    <section className="screen home" aria-labelledby="h1">
      <div>
        <div className="row between">
          <PageHeading id="h1">{H.title}</PageHeading>
          <div className="row">
            {(createEarly || (hasProjects && canCreate)) && (
              <Button
                size="sm"
                onClick={() => {
                  // 바로 제목 아래에 연다. 아래에서 이미 유형을 고른 양식은 옮기지 않고 그곳을 보인다.
                  if (createAt !== 'top' && !drafting) setCreateAt('top');
                  else focusCreateHeading(document.getElementById('home-create'));
                }}
              >
                {H.create.jump}
              </Button>
            )}
          </div>
        </div>
        {!hasProjects && projects.isSuccess && canCreate && <p className="lead">{H.leadFirst}</p>}
        {seesNoProject(projects.data, account, teamSettings) && <p className="lead">{startJoin}</p>}
      </div>
      {canCreate && createAt === 'top' && (
        <CreateBlock first={false} focusOnMount wanted={wanted} />
      )}
      {firstPage && createAt !== 'top' && (
        <FirstProjects projects={firstPage} pending={opening || pending} />
      )}
      {queue.preparing && !reviewQueue.preparing && <PreparingRecords late={queue.late} />}
      {!queue.preparing &&
        !reviewQueue.preparing &&
        projects.isFetching &&
        notInTime(projects.failureReason) && <PreparingRecords late />}
      {readFailed && (
        <HomeReadFailure
          projects={projects}
          queue={queue}
          answers={answers}
          hasSummary={hasSummary}
          reviews={combined ? reviewQueue : null}
        />
      )}
      {projects.data?.map((project) =>
        project.unlinkedInspections ? (
          <InspectionHistoryWarning key={project.id} project={project} />
        ) : null,
      )}
      <LeftOutNote leftOut={reviewQueue.leftOut} />
      <WatchBehindToday />
      <FieldNoticeLine notices={queue.notices} projects={projects.data ?? []} />
      {uncounted.map(({ projectId, name }) => (
        <p className="held-note" key={projectId} role="status">
          <Pill tone="warn">{H.passUnknown}</Pill>
          <strong className="note-line">{name}</strong>
          {H.uncounted}
        </p>
      ))}
      {projects.data?.filter(operatingStopped).map((project) => (
        <FilesChangedLine key={project.id} project={project} />
      ))}
      {queue.rejectStops.map(({ projectId, name }) => (
        <p className="held-note" key={projectId} role="status">
          <Pill tone="warn">{calibration.noticeTitle}</Pill>
          <strong className="note-line">{name}</strong>
          {calibration.short}
          <Link to={operatePath(projectId)}>{calibration.statusLink}</Link>
        </p>
      ))}
      {queue.losses.map(({ projectId, name, ledgerLoss }) => (
        <p className="held-note" key={projectId} role="status">
          <Pill tone="warn">{overview.ledgerLoss.tag}</Pill>
          <strong className="note-line">{name}</strong>
          {overview.ledgerLoss.home(!!ledgerLoss?.hadAddress, line)}
          <Link to={`${operatePath(projectId)}#op-notices`}>{copyHold.openStatus}</Link>
        </p>
      ))}
      {queue.copyHolds.map(({ projectId, name, reason }) => (
        <p className="held-note" key={projectId} role="status">
          <Pill tone="warn">{copyHold.tag}</Pill>
          <strong className="note-line">{name}</strong>
          {copyHold.reason[reason]}
          <Link to={`${operatePath(projectId)}#op-notices`}>{copyHold.openStatus}</Link>
        </p>
      ))}
      {queue.trainingDevice && <DeviceProblemNote device={queue.trainingDevice} />}
      {queue.stoppedProjects?.map((stopped) => (
        <StoppedNotice key={stopped.noticeKey} stopped={stopped} named />
      ))}
      {queue.storageWarning && (
        <div className="form-error" role="alert">
          {queue.storageWarning.message}
        </div>
      )}
      <UnsavedAnswers projects={projects.data ?? []} />
      {access ? (
        <TodayQueue
          covered={combined}
          queue={reviewQueue}
          inspectionTotals={queue.summarized && !teamSettings ? queue.entries : []}
          {...(queue.summarized
            ? { held: queue.held, uncounted: queue.uncounted }
            : summaryUnknown
              ? { held: null }
              : {})}
        />
      ) : (
        queue.entries.length > 0 && (
          <ReviewBlock
            entries={queue.entries}
            {...(queue.summarized ? { held: queue.held } : {})}
          />
        )
      )}
      <ExpertAnswers answers={answers} />
      <TrainingAlerts projects={projects.data ?? []} />
      {projects.isPending && !firstPage && (
        <section className="home-block" aria-labelledby="home-resume" aria-busy="true">
          <div className="home-head">
            <h2 id="home-resume" tabIndex={-1}>
              {H.resume.title}
            </h2>
          </div>
          <p className="muted small" role="status">
            {common.loading}
          </p>
        </section>
      )}
      <Drawer
        open={!!receipt}
        title={receipt?.title ?? ''}
        closeLabel={common.close}
        onOpenChange={(open) => {
          if (!open) setReceipt(undefined);
        }}
      >
        {receipt?.lostId && (
          <p role="status">
            {projects.isFetching
              ? '프로젝트 목록을 다시 읽고 있습니다.'
              : projects.isError
                ? '프로젝트 목록을 다시 읽지 못했습니다.'
                : projects.data?.some((p) => p.id === receipt.lostId)
                  ? '다시 읽은 목록에 프로젝트가 있습니다.'
                  : '다시 읽은 목록에 프로젝트가 없습니다.'}
          </p>
        )}
        <p role="alert">{receipt?.message}</p>
        <CorrectionList removal={receipt?.removal} receipt />
      </Drawer>
      {hasProjects && (
        <ResumeBlock
          showReceipt={setReceipt}
          receivedAt={projects.dataUpdatedAt}
          projects={projects.data ?? []}
          pending={pending}
          summaryFailed={summaryUnknown}
          uncounted={queue.uncounted}
          preparing={preparing}
          next={queue.next}
          held={queue.held}
          passAuthority={queue.passAuthority}
          passReasons={queue.passReasons}
          waiting={queue.waiting}
          readAt={queue.readAt}
          listed={listed}
          above={shownAbove(!!access, reviewQueue.rows, queue.entries)}
          passShown={new Set([...named, ...passRows.map((p) => p.id)])}
        />
      )}
      {passRows.length > 0 && (
        <PassLines
          rows={passRows}
          held={queue.held}
          authority={queue.passAuthority}
          reasons={queue.passReasons}
        />
      )}
      {/* 목록을 받은 뒤에 그린다. 먼저 그리면 이어하기가 들어오며 카드가 아래로 밀린다. */}
      {projects.data &&
        (canCreate ? (
          createAt === 'end' && <CreateBlock first={!hasProjects} onDraft={setDrafting} />
        ) : (
          <p className="small muted home-no-create">{LH.noCreate}</p>
        ))}
      <TrainingAlerts projects={projects.data ?? []} past />
    </section>
  );
}

/** 화면을 누르거나 키보드로 이동하는 도중 다른 프로젝트나 확인 단추가 그 자리에 오지 않게 한다. */
function FirstProjects({ projects, pending }: { projects: ProjectSummary[]; pending: boolean }) {
  const [pointing, setPointing] = useState(false);
  const [focused, setFocused] = useState(false);
  if (!pending && !pointing && !focused) return null;
  return (
    <nav
      className="home-block first-projects"
      aria-label={H.recent.title}
      onPointerEnter={() => setPointing(true)}
      onPointerLeave={() => setPointing(false)}
      onFocus={() => setFocused(true)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false);
      }}
    >
      <div className="home-head">
        <h2>{H.recent.title}</h2>
        <p className="small muted">{pending ? H.recent.checking : H.recent.ready}</p>
      </div>
      <ul>
        {projects.map((project) => (
          <li key={project.id}>
            <Link className="btn" to={nextStep(project, new Map()).path} title={project.name}>
              <span>{project.name}</span>
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/* ---------- 실패·중지한 학습 ---------- */
/**
 * 마지막 학습이 실패했거나 중지된 프로젝트. 하루가 지나지 않은 것은 확인할 일 바로 아래에,
 * 지난 것과 다시 학습할 수 없는 사람의 것은 화면 끝에 접어 둔다 (past).
 * 실패를 먼저, 그다음 중지를 보인다. 다시 학습은 학습 화면에서 한다 (속도와 설정을 그 화면이 정한다).
 */
function TrainingAlerts({
  projects,
  past = false,
}: {
  projects: ProjectSummary[];
  past?: boolean;
}) {
  const [now] = useState(Date.now);
  const alerts = projects.filter((p) => unfinished(p.lastTraining));
  const { fresh, old } = splitByAge(alerts.filter(canTrain), now);
  if (!past) return <TrainingList rows={fresh} />;
  // 학습할 수 없는 프로젝트의 기록은 새것도 접어 둔다. 접기는 어느 역할에나 하나이고 이름도 같다.
  return <TrainingList rows={[...old, ...alerts.filter((p) => !canTrain(p))]} folded />;
}

function TrainingList({
  rows: found,
  folded = false,
}: {
  rows: ProjectSummary[];
  folded?: boolean;
}) {
  const navigate = useNavigate();
  const { ordered, rest, failed: otherFailures, stopped } = orderTrainingAlerts(found);
  if (!ordered.length) return null;
  const list = (rows: ProjectSummary[]) => (
    <ul className="training-rows">
      {rows.map((p) => {
        const run = p.lastTraining as NonNullable<ProjectSummary['lastTraining']>;
        const at = runTime(run) ?? '';
        const failed = run.state === 'failed';
        const readOnly = !canTrain(p);
        return (
          <li key={p.id} className={failed ? 'warn training-note' : 'warn info training-note'}>
            <b>
              {p.name} · {failed ? TS.home.failedRow(at) : TS.home.stoppedRow(at)}
            </b>
            {readOnly ? (
              <>
                {failed && <p>{failureReason(run.failure)}</p>}
                <p>{TS.home.readOnlyLead}</p>
              </>
            ) : failed ? (
              <FailureReason failure={run.failure} />
            ) : (
              <p>{TS.stoppedLead}</p>
            )}
            <p className="small">
              {p.activeModelId || p.latestModelId || p.resumeAt === 'result'
                ? TS.earlierModel(Boolean(p.activeModelId))
                : TS.noModel}
            </p>
            {!readOnly && (
              <div className="acts">
                <Button
                  size="sm"
                  aria-label={TS.home.openAria(p.name)}
                  onClick={() => navigate(`/p/${p.id}/train`)}
                >
                  {TS.home.open}
                </Button>
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
  if (folded) return <Fold summary={TS.home.past(ordered.length)}>{list(ordered)}</Fold>;
  return (
    <section className="home-block" aria-labelledby="home-training">
      <div className="home-head">
        <h2 id="home-training">{TS.home.title}</h2>
      </div>
      {list(ordered.slice(0, 1))}
      {rest.length > 0 && <Fold summary={TS.home.more(otherFailures, stopped)}>{list(rest)}</Fold>}
    </section>
  );
}

/* ---------- 현장 알림 (담당자) ---------- */
const DISMISSED = 'mv-field-notice-dismissed';

function readDismissed(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(DISMISSED) ?? '[]') as unknown;
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [];
  } catch {
    return [];
  }
}

/**
 * 자동 합격이 다시 닫혔거나 열렸거나, 양품만으로 시작한 프로젝트에서 처음 놓친 불량이 나왔을 때 담당자에게 한 줄.
 * 프로젝트가 여럿이어도 가장 최근 것 하나만 보이고, 닫으면 이 브라우저에서 다시 띄우지 않는다.
 */
function FieldNoticeLine({
  notices,
  projects,
}: {
  notices: HomeState['notices'];
  projects: ProjectSummary[];
}) {
  const { automaticPass } = useRelease();
  const [dismissed, setDismissed] = useState(readDismissed);
  const names = new Map(projects.map((p) => [p.id, p.name]));
  const shown = notices
    .filter((n) => n.manager && names.has(n.projectId))
    .filter((n) => !dismissed.includes(n.projectId + '|' + n.notice.key))
    // 표본 확인 기한 초과는 시각이 없어도 가장 먼저 보인다 (지금 할 일이 있는 알림)
    .sort(
      (a, b) =>
        Number(b.notice.kind === 'overdueAudit') - Number(a.notice.kind === 'overdueAudit') ||
        (b.notice.time ?? '').localeCompare(a.notice.time ?? ''),
    )[0];
  if (!shown) return null;
  const name = names.get(shown.projectId) ?? '';
  const n: FieldNotice = shown.notice;
  const when = formatDateTime(n.time);
  const dismiss = () => {
    const next = [...dismissed, shown.projectId + '|' + n.key].slice(-50);
    setDismissed(next);
    try {
      localStorage.setItem(DISMISSED, JSON.stringify(next));
    } catch {
      /* 저장하지 못해도 이번 화면에서는 닫는다 */
    }
  };
  return (
    <div
      className={`field-notice${n.kind === 'opened' || n.kind === 'missStillOpen' ? ' is-info' : ''}`}
      role="status"
    >
      <p>
        {E.notice[n.kind](name, n.missSource, automaticPass)}
        {n.basis && E.notice.openedBasis(n.basis.defects, n.basis.misses)}
        {when && <span className="muted">{E.notice.at(when)}</span>}{' '}
        <Link className="link" to={evidencePath(shown.projectId)}>
          {E.notice.evidence}
        </Link>
        {n.photo && n.kind !== 'opened' && (
          <>
            {' · '}
            <Link
              className="link"
              to={`/p/${shown.projectId}/operate/inspect/${n.photo.runId}`}
              state={{ review: true, photoId: n.photo.photoId }}
            >
              {E.notice.photo}
            </Link>
          </>
        )}
        {n.linePhotoUrl && n.kind !== 'opened' && (
          <>
            {' · '}
            <a className="link" href={n.linePhotoUrl} target="_blank" rel="noreferrer">
              {E.notice.linePhoto}
            </a>
          </>
        )}
      </p>
      <Button size="sm" variant="ghost" aria-label={E.notice.dismissAria(name)} onClick={dismiss}>
        {E.notice.dismiss}
      </Button>
    </div>
  );
}

function PassLines({
  rows,
  held,
  authority,
  reasons,
}: {
  rows: ProjectSummary[];
  held: PassHolds;
  authority: HomeState['passAuthority'];
  reasons: HomeState['passReasons'];
}) {
  const holds = rows.filter((p) => held.get(p.id) === true);
  const visible = rows.filter((p) => held.get(p.id) !== true);
  const list = (projects: ProjectSummary[]) => (
    <ul className="review-queue">
      {projects.map((p) => {
        const hold = held.get(p.id);
        return (
          <li
            key={p.id}
            className={`card review-item pass-line${hold === false ? ' is-open' : ''}`}
          >
            <PassFlag held={hold} authority={authority.get(p.id)} />
            <span className="meta">
              <Link className="nm" to={`/p/${p.id}/${p.resumeAt}`}>
                {p.name}
              </Link>
              <span className="st">
                {TASKS[p.task].title}
                {hold
                  ? ` · ${reasons.get(p.id) ?? overview.passCriterion.held}`
                  : reasons.has(p.id) && ` · ${reasons.get(p.id)}`}
              </span>
            </span>
            <Link className="btn" aria-label={H.pass.resultAria(p.name)} to={evidencePath(p.id)}>
              {H.pass.result}
            </Link>
          </li>
        );
      })}
    </ul>
  );
  return (
    <section className="home-block" aria-labelledby="home-pass">
      <h2 className="sr" id="home-pass">
        {H.pass.title}
      </h2>
      {visible.length > 0 && list(visible)}
      {holds.length > 0 && (
        <details className="pass-holds">
          <summary className="card">{H.pass.holds(holds.length)}</summary>
          {list(holds)}
        </details>
      )}
    </section>
  );
}

function ReviewBlock({ entries, held }: { entries: ReviewEntry[]; held?: PassHolds }) {
  const navigate = useNavigate();
  return (
    <section className="home-block" aria-labelledby="home-review">
      <div className="home-head">
        <h2 id="home-review">{H.review.title}</h2>
        <HeldLine
          projects={entries.map((e) => e.project)}
          {...(held !== undefined ? { held } : {})}
        />
      </div>
      <ul className="review-queue">
        {entries.map((e, index) => {
          const { total, runCount, trialCount } = countWaiting([e], e.runId);
          const when = formatDateTime(e.runCreatedAt);
          const runLabel = e.runName ?? (when ? H.review.runAt(when) : H.review.runUnknown);
          return (
            <li key={e.project.id} className="card review-item">
              <span className="review-count">{H.review.count(total)}</span>
              <span className="meta">
                <span className="nm">{e.project.name}</span>
                <span className="st">
                  {TASKS[e.project.task].title} · {runLabel}
                  {!!trialCount && ` · ${O.trial.count(trialCount)}`}
                  {runCount !== null && runCount < total
                    ? ` · ${H.review.openingRun(formatShortId(e.runId), runCount)}`
                    : e.runs !== null && e.runs > 1
                      ? ` · ${H.review.otherRuns(e.runs - 1)}`
                      : ''}
                  <ReadAt entries={[e]} />
                </span>
              </span>
              <Button
                variant={index === 0 ? 'primary' : 'default'}
                aria-label={H.review.openAria(e.project.name, total)}
                onClick={() =>
                  navigate(`/p/${e.project.id}/operate/inspect/${e.runId}`, {
                    state: reviewEntryState,
                  })
                }
              >
                {H.review.open}
              </Button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** 자동 합격의 지금 상태 한 마디. held가 null이면 평가 중이라 아직 모른다. */
function PassFlag({
  held,
  authority = 'open',
  listed = false,
  children,
}: {
  held: boolean | null | undefined;
  authority?: keyof typeof E.flag;
  /** 다른 말 뒤에 이어 적는다 */
  listed?: boolean;
  children?: ReactNode;
}) {
  const tone = held === null ? ' unknown' : held ? ' held' : '';
  return (
    <span className={`pass-flag${tone}`}>
      {listed && ' · '}
      {held === null ? H.passUnknown : E.flag[held ? 'held' : authority]}
      {children}
    </span>
  );
}

/* ---------- 이어하기 ---------- */
type Next = HomeState['next'];

function ResumeBlock({
  showReceipt,
  receivedAt,
  projects: everything,
  pending,
  summaryFailed,
  uncounted,
  preparing,
  next,
  held,
  passAuthority,
  passReasons,
  waiting,
  readAt,
  listed,
  above,
  passShown,
}: {
  showReceipt: (receipt: Receipt) => void;
  receivedAt: number;
  projects: ProjectSummary[];
  pending: boolean;
  summaryFailed: boolean;
  /** 요약은 왔지만 이번에 세지 못한 프로젝트 */
  uncounted: HomeState['uncounted'];
  /** 이전 기록을 정리하는 중이라고 위에서 이미 말한 프로젝트 */
  preparing: ReadonlySet<string>;
  next: Next;
  /** 프로젝트 요약의 자동 합격 보류 여부 (근거가 있는 프로젝트만) */
  held: PassHolds;
  passAuthority: HomeState['passAuthority'];
  passReasons: HomeState['passReasons'];
  waiting: HomeState['waiting'];
  readAt: HomeState['readAt'];
  /** 재검이 남은 프로젝트 */
  listed: ReadonlySet<string>;
  /** 위 확인 목록에 이름이 나온 프로젝트 (모두 보기 전에는 빼 둔다) */
  above: ReadonlySet<string>;
  /** 자동 합격 줄에 이미 나온 프로젝트: 이어하기 줄에서 자동 합격 상태를 되풀이하지 않는다 */
  passShown: ReadonlySet<string>;
}) {
  const person = usePersonName();
  const navigate = useNavigate();
  const caps = useCapabilities();
  useKeptBounds(
    everything.map((p) => p.readAt),
    receivedAt,
  );
  const rename = useRenameProject();
  const remove = useDeleteProject();
  const toast = useToast();
  const [all, setAll] = useState(false);
  const [order, setOrder] = useState<{ ids: string; rows: string[] }>();
  const [query, setQuery] = useState('');
  const [renaming, setRenaming] = useState<{ id: string; name: string; before?: string } | null>(
    null,
  );
  const [deleting, setDeleting] = useState<{ id: string; name: string } | null>(null);
  const preview = useRemovalSummary();
  const [changed, setChanged] = useState('');
  const recent = useRef<HTMLUListElement>(null);
  const [focus, setFocus] = useState<{ id: string; removed?: string }>();
  useEffect(() => {
    if (!focus || !recent.current || preview.isPending || renaming) return;
    if (focus.removed && everything.some((p) => p.id === focus.removed)) return;
    const rows = [...recent.current.querySelectorAll<HTMLElement>('.recent-row')];
    const row = rows.find((r) => r.dataset.project === focus.id);
    const target =
      row?.querySelector<HTMLElement>('[aria-haspopup="menu"]') ??
      row?.querySelector<HTMLElement>('.recent-open') ??
      document.getElementById('home-project-search') ??
      document.getElementById('home-resume');
    target?.focus();
    setFocus(undefined);
  }, [focus, everything, preview.isPending, renaming, pending]);
  const reviewRemoval = (target: ProjectSummary, before?: unknown) => {
    setChanged('');
    setDeleting(target);
    preview.mutate(target, {
      onSuccess: (next) => {
        if (before) setChanged(changedDecisions(before, next));
      },
      onError: () => {
        setFocus({ id: target.id });
        setDeleting(null);
        toast('삭제할 자료를 읽지 못했으니 다시 확인하십시오.');
      },
    });
  };
  // 확인 창을 연 뒤 담당자나 프로젝트 이름이 바뀔 수 있다. 권한을 되찾아도 이전 요청은 되살리지 않는다.
  if (renaming && !everything.some((p) => p.id === renaming.id && canTrain(p))) setRenaming(null);
  if (
    deleting &&
    !everything.some(
      (p) => p.id === deleting.id && (!p.access || p.access.actions.includes('manage')),
    )
  )
    setDeleting(null);
  // 요약과 확인 목록이 오면 첫 다섯 프로젝트와 다음 작업이 함께 바뀐다.
  // 도착 순서에 따라 같은 단추가 다른 곳을 열지 않게 첫 조회가 끝난 뒤 목록을 보여 준다.
  if (pending && !all && !renaming && !deleting)
    return (
      <section className="home-block" aria-labelledby="home-resume" aria-busy="true">
        <div className="home-head">
          <h2 id="home-resume" tabIndex={-1}>
            {H.resume.title}
          </h2>
        </div>
        <p className="muted small" role="status">
          {H.resume.loading}
        </p>
      </section>
    );
  const searching = query.trim() !== '';
  const unread = (p: ProjectSummary) =>
    summaryFailed || uncounted.some((u) => u.projectId === p.id);
  const unconfirmed = (p: ProjectSummary) =>
    unread(p) &&
    (summaryFailed || !preparing.has(p.id)) &&
    (p.activeModelId || p.resumeAt === 'result') &&
    p.task !== 'reading' &&
    p.task !== 'enhancement';
  // 위 확인 목록이 권한 검사를 여기서 다른 검사로 한 번 더 권하지 않는다.
  const step = (p: ProjectSummary) => resumeStep(p, next, listed.has(p.id));
  const action = (p: ProjectSummary) => (unread(p) ? H.resume.openProject : step(p).text);
  const previous = (p: ProjectSummary) => {
    const entry = next.get(p.id);
    if (
      !entry?.latestRunId ||
      unread(p) ||
      entry.action === 'review_inspection' ||
      entry.action === 'open_inspection'
    )
      return null;
    return (
      <Link className="btn sm" to={`/p/${p.id}/operate/inspect/${entry.latestRunId}`}>
        {entry.trial && `${O.trial.tag} · `}
        {H.resume.lastResult}
      </Link>
    );
  };
  const expired = (p: ProjectSummary) => isOver(p.readAt, receivedAt);
  // 이 줄은 목록과 요약을 함께 쓴다. 둘 중 먼저 읽은 시각을 적는다.
  const earlier = (p: ProjectSummary) => {
    const times = [
      expired(p) ? undefined : p.readAt,
      summaryFailed ? undefined : readAt.get(p.id),
    ].filter((at) => !!at);
    const time = formatSecondOfDay(times.sort()[0]);
    return time ? H.readAt(time) : null;
  };
  const fewPhotos = (p: ProjectSummary) =>
    !expired(p) &&
    p.photoCount &&
    p.photoCount < FEW_PHOTOS &&
    [H.resume.action.train_model, H.resume.next.train].some((text) => action(p) === text)
      ? `사진이 ${p.photoCount}장뿐입니다. 학습 후 평가할 사진이 부족할 수 있습니다.`
      : null;
  // 운영 중인 프로젝트, 최근 검사 순. 보고 있는 동안에는 새 검사가 끝나도 줄의 자리를 바꾸지 않는다.
  const ids = everything.map((p) => p.id).join();
  if (order?.ids !== ids)
    setOrder({
      ids,
      rows: operatingFirst(everything, (p) => next.get(p.id)?.latestRunAt).map((p) => p.id),
    });
  const place = new Map(order?.rows.map((id, index) => [id, index]));
  const sorted = [...everything].sort((a, b) => (place.get(a.id) ?? 0) - (place.get(b.id) ?? 0));
  const shown = searching
    ? matchingProjects(sorted, query)
    : resumeRows(sorted, above, all, RECENT_SHOWN);

  return (
    <section className="home-block" aria-labelledby="home-resume" aria-busy={pending}>
      <div className="home-head row between">
        <h2 id="home-resume" tabIndex={-1}>
          {H.resume.title}
        </h2>
        {(everything.length > RECENT_SHOWN || query !== '') && (
          <div className="row home-find">
            {searching && shown.length > 0 && (
              <span className="small muted" role="status">
                {H.resume.matches(shown.length, everything.length)}
              </span>
            )}
            <label className="small" htmlFor="home-project-search">
              {H.resume.projectName}
            </label>
            <input
              className="input"
              type="search"
              id="home-project-search"
              value={query}
              placeholder={H.resume.keyword}
              onChange={(event) => setQuery(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Escape' && !event.nativeEvent.isComposing) setQuery('');
              }}
            />
          </div>
        )}
      </div>
      <Card>
        <ul className="recent" ref={recent}>
          {shown.map((r) => (
            <li key={r.id} data-project={r.id} className="recent-row">
              {renaming?.id === r.id ? (
                <form
                  className="recent-rename"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const name = renaming.name.trim();
                    if (!name) return;
                    if (name === (renaming.before ?? r.name)) {
                      setFocus({ id: r.id });
                      setRenaming(null);
                      return;
                    }
                    rename.mutate(
                      { id: r.id, name, expectedName: renaming.before ?? r.name },
                      {
                        onSuccess: () => {
                          setFocus({ id: r.id });
                          setRenaming(null);
                          toast(M.renamed(name));
                        },
                        onError: (err) => {
                          setRenaming((draft) =>
                            draft?.id === r.id ? { id: draft.id, name: draft.name } : draft,
                          );
                          toast(err instanceof ApiError ? err.message : M.renameFailed);
                        },
                      },
                    );
                  }}
                >
                  {rename.isError && <span>현재 이름은 ‘{r.name}’입니다.</span>}
                  <input
                    className="input"
                    aria-label={M.renameInputAria(r.name)}
                    maxLength={60}
                    required
                    autoFocus
                    value={renaming.name}
                    onChange={(e) =>
                      setRenaming({
                        id: r.id,
                        name: e.target.value,
                        before: renaming.before ?? r.name,
                      })
                    }
                  />
                  <Button size="sm" type="submit" disabled={rename.isPending}>
                    {M.save}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      setFocus({ id: r.id });
                      setRenaming(null);
                    }}
                  >
                    {common.cancel}
                  </Button>
                </form>
              ) : (
                <>
                  <button
                    type="button"
                    className="recent-open"
                    aria-label={H.resume.openAria(
                      r.name,
                      [
                        (unconfirmed(r) || held.get(r.id) === null) && H.passUnknown,
                        !summaryFailed && waiting.has(r.id) && inspection.waitingState,
                        action(r),
                        expired(r) && queueMessages.overdue,
                        earlier(r),
                        fewPhotos(r),
                      ]
                        .filter(Boolean)
                        .join('. '),
                    )}
                    onClick={() => navigate(step(r).path)}
                  >
                    <span className="mini">
                      {r.cover && <RowPicture key={r.cover.url} url={r.cover.url} />}
                    </span>
                    <span className="meta">
                      <span className="nm">
                        {r.name}
                        {r.sample && (
                          <>
                            {' '}
                            <Pill title={H.sampleTagTitle}>{H.sampleTag}</Pill>
                          </>
                        )}
                      </span>
                      <span className="st">
                        {TASKS[r.task].title} · {expired(r) ? queueMessages.overdue : r.statusText}
                        {r.createdBy && ' · ' + accounts.creator(person(r.createdBy))}
                        {r.latestTrainingBy && ' · ' + accounts.trainer(person(r.latestTrainingBy))}
                        {unconfirmed(r) && (
                          <span className="pass-flag unknown"> · {H.passUnknown}</span>
                        )}
                        {held.has(r.id) && (searching || !passShown.has(r.id)) && (
                          <PassFlag
                            held={held.get(r.id)}
                            authority={passAuthority.get(r.id)}
                            listed
                          >
                            {!held.get(r.id) &&
                              passReasons.has(r.id) &&
                              ` · ${passReasons.get(r.id)}`}
                          </PassFlag>
                        )}
                      </span>
                      {next.get(r.id)?.currentEvaluation && (
                        <span className="small">
                          <br />
                          {record.currentEvaluation(next.get(r.id)!.currentEvaluation!)}
                        </span>
                      )}
                      {earlier(r) && (
                        <span className="small muted" data-read-at={r.id}>
                          {earlier(r)}
                        </span>
                      )}
                      {fewPhotos(r) && <span className="small warn-text">{fewPhotos(r)}</span>}
                    </span>
                    <span
                      className={
                        listed.size === 0 && r === shown[0] && !unread(r) && canTrain(r)
                          ? 'next btn primary'
                          : 'next'
                      }
                    >
                      {!summaryFailed && waiting.has(r.id) && (
                        <Pill tone="warn">{inspection.waitingState}</Pill>
                      )}
                      {!summaryFailed &&
                        opensTrial(r, next) &&
                        step(r).path === nextStep(r, next).path && (
                          <Pill tone="warn">{O.trial.tag}</Pill>
                        )}
                      {action(r)}
                    </span>
                  </button>
                  {previous(r)}
                  {caps.projectManagement &&
                    (!r.access || r.access.actions.includes('operate')) && (
                      <MenuButton
                        disabled={preview.isPending || remove.isPending}
                        label={
                          remove.isPending && remove.variables.id === r.id ? (
                            <span role="status">삭제 중…</span>
                          ) : deleting?.id === r.id && preview.isPending ? (
                            <span role="status">{readingHolds}</span>
                          ) : (
                            <span aria-hidden="true">{H.resume.manage}</span>
                          )
                        }
                        ariaLabel={H.resume.more(r.name)}
                        items={[
                          {
                            id: 'rename',
                            label: M.rename,
                            onSelect: () => {
                              rename.reset();
                              setRenaming({ id: r.id, name: r.name, before: r.name });
                            },
                          },
                          ...(caps.teamSettings && r.access?.actions.includes('manage')
                            ? [
                                {
                                  id: 'settings',
                                  label: '프로젝트 설정',
                                  onSelect: () => navigate('/p/' + r.id + '/settings'),
                                },
                              ]
                            : []),
                          ...(!r.access || r.access.actions.includes('manage')
                            ? [
                                {
                                  id: 'delete',
                                  label: M.delete,
                                  onSelect: () => {
                                    reviewRemoval(r);
                                  },
                                },
                              ]
                            : []),
                        ]}
                      />
                    )}
                </>
              )}
            </li>
          ))}
        </ul>
        {shown.length === 0 && (
          <p className="muted small recent-empty" role="status">
            {searching ? H.resume.noMatch : H.resume.allListed}
          </p>
        )}
        {!searching && (everything.length > shown.length || all) && everything.length > 0 && (
          <div className="recent-foot">
            <Button size="sm" variant="ghost" aria-expanded={all} onClick={() => setAll((v) => !v)}>
              {all ? H.resume.showFewer : H.resume.showAll(everything.length)}
            </Button>
          </div>
        )}
      </Card>
      <ConfirmDialog
        open={deleting !== null && preview.isSuccess}
        onOpenChange={(open) => {
          if (!open && deleting) {
            setFocus({ id: deleting.id });
            setDeleting(null);
          }
        }}
        title={M.deleteTitle(preview.data?.name ?? '')}
        body={
          `사진 ${preview.data?.photos}장과 학습 모델 ${preview.data?.models}개가 있습니다. ` +
          (preview.data?.excluded ? `제외한 사진 ${preview.data.excluded}장도 삭제됩니다. ` : '') +
          projectRemovalWork(preview.data) +
          M.deleteBody +
          removalWarning(preview.data?.holds)
        }
        details={
          <>
            {changed && <p role="alert">{changed}</p>}
            <CorrectionList removal={preview.data} />
          </>
        }
        keepLabel={common.cancel}
        confirmLabel={M.deleteConfirm}
        onConfirm={() => {
          const target = deleting;
          if (!target || !preview.data) return;
          const seen = preview.data;
          // 목록을 다시 읽어 마지막 프로젝트가 사라져도 결과는 부모 창에 남긴다.
          void remove.mutateAsync({ id: target.id, seen }).then(
            (r) => {
              const index = shown.findIndex((p) => p.id === target.id);
              const next = shown[index + 1] ?? shown[index - 1];
              setFocus({ id: next?.id ?? '', removed: target.id });
              const title = M.deleted(r.name, r.photos, r.models);
              const message = removalStatement(r);
              if (
                r.correctionMessage ||
                r.undeliveredCorrections !== 0 ||
                r.secondChecks !== 0 ||
                r.undecided !== 0
              )
                showReceipt({ title, message, removal: r });
              else toast(title + ' ' + message);
            },
            (err: unknown) => {
              if (
                !(err instanceof ApiError) ||
                err.code === 'unreachable' ||
                /^http-5/.test(err.code)
              ) {
                showReceipt({
                  title: `‘${seen.name}’ 프로젝트의 삭제 결과를 확인하지 못했습니다.`,
                  message: removalStatement(seen, 'lost'),
                  removal: seen,
                  lostId: target.id,
                });
                return;
              }
              toast((err instanceof Error && err.message) || M.deleteFailed);
              const row = everything.find((p) => p.id === target.id);
              if (row && err instanceof ApiError && err.code === 'project_removal_changed')
                reviewRemoval(row, seen);
            },
          );
        }}
      />
    </section>
  );
}

/* ---------- 새 검사 ---------- */
// 선택이 바뀌어 양식이 새로 붙을 때만 움직인다. 키보드 초점은 검사 유형에 둔다.
function revealProjectForm(node: HTMLElement | null) {
  node?.scrollIntoView({ block: 'nearest' });
}

function CreateBlock({
  first,
  focusOnMount,
  wanted,
  onDraft,
}: {
  first: boolean;
  focusOnMount?: boolean;
  wanted?: TaskKind;
  /** 유형을 골라 작성을 시작했다 */
  onDraft?: (drafting: boolean) => void;
}) {
  const navigate = useNavigate();
  const caps = useCapabilities();
  const hasSite = Boolean(useApi().site);
  const [teamDefaultRole, setTeamDefaultRole] = useState<
    'team' | 'labeller' | 'inspector' | 'viewer'
  >('viewer');
  const sample = useSampleInfo();
  const create = useCreateProject();
  const createSample = useCreateSampleProject();
  const [card, setCard] = useState<TaskKind | null>(wanted ?? null);
  const [classify, setClassify] = useState<'goodbad' | 'kinds'>('goodbad');
  const [name, setName] = useState('');
  const [moreOpen, setMoreOpen] = useState(false);

  const unavailable = sample.data?.unavailableTasks;
  const runnable = (k: TaskKind) =>
    k === 'location'
      ? caps.locationTask
      : k === 'segmentation'
        ? Boolean(caps.segmentationTask)
        : k === 'reading' || k === 'enhancement'
          ? hasSite
          : k === 'anomaly'
            ? Boolean(caps.anomalyTask)
            : true;
  const main = MAIN.filter(runnable);
  const more = MORE.filter(runnable);
  const task: TaskKind | null = card === 'goodbad' ? classify : card;

  const onCreate = () => {
    if (!task || unavailable?.[task] || create.isPending) return;
    const sent = name.trim() || defaultProjectName(task, new Date());
    setName(sent);
    create.mutate(
      {
        task,
        name: sent,
        teamDefaultRole: caps.teamSettings ? teamDefaultRole : undefined,
      },
      { onSuccess: (p) => navigate(`/p/${p.id}/data`) },
    );
  };

  // 고른 카드 바로 뒤에 붙는 이름 칸과 시작. 카드 격자가 dense로 채워 넓은 화면에서는 카드 줄 아래에 온다.
  const attached = task && (
    <div
      ref={revealProjectForm}
      className="task-attached"
      role="group"
      aria-label={H.create.attachedTitle(TASKS[task].title)}
    >
      {card === 'goodbad' && (
        <fieldset className="classify-choice">
          <legend className="flabel">{H.create.classify.legend}</legend>
          {(['goodbad', 'kinds'] as const).map((v) => (
            <label key={v} className="radio-line">
              <input
                type="radio"
                name="classify"
                disabled={create.isPending}
                value={v}
                checked={classify === v}
                onChange={() => setClassify(v)}
              />{' '}
              <b>{H.create.classify[v]}</b>{' '}
              <span className="small muted">{H.create.classify[`${v}Help`]}</span>
            </label>
          ))}
        </fieldset>
      )}
      <div className="startrow">
        <div className="field">
          <label htmlFor="pname">{M.nameLabel}</label>
          <input
            id="pname"
            readOnly={create.isPending}
            className="input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder={M.namePlaceholder}
            autoComplete="off"
            aria-describedby="pname-hint"
          />
        </div>
        {caps.teamSettings && (
          <label className="field team-role-field">
            <span>{permission.defaultRole}</span>
            <select
              className="select fit"
              value={teamDefaultRole}
              disabled={create.isPending}
              onChange={(e) => setTeamDefaultRole(e.target.value as typeof teamDefaultRole)}
            >
              {/* 프로젝트 설정의 기본 역할 목록과 같은 순서 */}
              {(['team', 'labeller', 'inspector', 'viewer'] as const).map((role) => (
                <option key={role} value={role}>
                  {roles[role].name}
                </option>
              ))}
            </select>
          </label>
        )}
        <Button
          type="submit"
          variant="primary"
          aria-disabled={create.isPending}
          aria-busy={create.isPending}
        >
          {create.isPending ? M.creating : M.create}
        </Button>
      </div>
      <span className="hint" id="pname-hint">
        {!create.isPending && M.nameHint(defaultProjectName(task, new Date()))}
        <span role="status">{create.isPending && (create.checking ?? onePress.creating)}</span>
      </span>
      {create.isError && (
        <p role="alert" className="form-error" ref={revealProjectForm}>
          {create.error instanceof ApiError ? create.error.message : M.createFailed}
        </p>
      )}
      {(task === 'location' || task === 'segmentation') && (
        <PretrainedCreateWarning task={task === 'location' ? 'detection' : 'segmentation'} />
      )}
      {task === 'location' && <LocationNotice creating />}
    </div>
  );

  const cards = (kinds: TaskKind[], experimental: boolean): ReactNode =>
    kinds.map((k) => (
      <Fragment key={k}>
        <label className="taskcard">
          <input
            type="radio"
            name="task"
            value={k}
            disabled={
              create.isPending ||
              Boolean(unavailable?.[k]) ||
              (hasSite &&
                !sample.data &&
                (k === 'reading' || k === 'enhancement' || k === 'anomaly'))
            }
            checked={card === k && !unavailable?.[k]}
            onChange={() => {
              setCard(k);
              onDraft?.(true);
            }}
          />
          <span className="check" aria-hidden="true">
            <CheckIcon size={14} />
          </span>
          <TaskIcon task={k} />
          <span className="t">
            {TASKS[k].title}
            {experimental && (
              <>
                {' '}
                <Pill tone="warn">{H.create.experimental}</Pill>
              </>
            )}
          </span>
          <span className="d">{H.cards[k]}</span>
          <span className="ex">{unavailable?.[k] ?? H.examples[k] ?? TASKS[k].example}</span>
          {k === 'anomaly' && !unavailable?.[k] && (
            <span className="ex limit">{SY.anomalyChecked}</span>
          )}
          {(k === 'location' || k === 'segmentation') && !unavailable?.[k] && (
            <span className="ex limit">
              {TS.location.operating}
              {k === 'location' && (
                <>
                  <br />
                  {TS.location.card}
                </>
              )}
            </span>
          )}
        </label>
        {card === k && !unavailable?.[k] && attached}
      </Fragment>
    ));

  return (
    <section className="home-block" aria-labelledby="home-create">
      {!first && (
        <div className="home-head">
          <h2 id="home-create" ref={focusOnMount ? focusCreateHeading : undefined} tabIndex={-1}>
            {H.create.title}
          </h2>
          <p className="muted small">{H.create.lead}</p>
        </div>
      )}
      {first && (
        <h2 id="home-create" className="sr" tabIndex={-1}>
          {H.create.title}
        </h2>
      )}
      {/* 응답이 늦어져도 사용자가 누르려던 카드나 접힘이 밀려나지 않게 한 줄을 유지한다. */}
      {!sample.data?.available && (
        <div className="sample-line small muted">
          {sample.isPending ? (
            <span role="status">{H.sampleChecking}</span>
          ) : (
            <Link to="/help/quick-start">{H.preparePhotos}</Link>
          )}
        </div>
      )}
      {sample.data?.available && (
        <div className="sample-line">
          <p className="small muted">{H.sample(sample.data.photoCount || '…')}</p>
          <Button
            size="sm"
            disabled={createSample.isPending}
            aria-busy={createSample.isPending}
            onClick={() =>
              createSample.mutate(undefined, { onSuccess: (p) => navigate(`/p/${p.id}/data`) })
            }
          >
            {createSample.isPending ? H.sampleOpening : M.sampleButton}
          </Button>
          {createSample.error && (
            <FormError>
              {createSample.error instanceof ApiError ? createSample.error.message : H.sampleFailed}
            </FormError>
          )}
        </div>
      )}
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          onCreate();
        }}
      >
        <fieldset className="taskcards">
          <legend className="sr">{H.create.group}</legend>
          {cards(main, false)}
        </fieldset>
        {more.length > 0 && (
          <details
            className="more-tasks"
            open={moreOpen || (card !== null && more.includes(card))}
            onToggle={(e) => {
              const open = e.currentTarget.open;
              setMoreOpen(open);
              // 접으면 그 안에서 고른 유형도 놓는다 (보이지 않는 선택으로 시작하지 않게).
              if (!open && card !== null && more.includes(card)) {
                setCard(null);
                onDraft?.(false);
              }
            }}
          >
            <summary>
              {H.create.more}{' '}
              <span className="more-kinds">
                {H.create.moreKinds(more.map((k) => TASKS[k].title))}
              </span>
            </summary>
            <p className="small muted">{H.create.moreNote}</p>
            <fieldset className="taskcards">
              <legend className="sr">{H.create.more}</legend>
              {cards(more, true)}
            </fieldset>
          </details>
        )}
      </form>
    </section>
  );
}
