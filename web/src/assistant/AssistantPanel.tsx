import { CorrectionList } from '../components/CorrectionList';
import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient, type UseQueryResult } from '@tanstack/react-query';
import { type useCancelTraining, useProject } from '../api';
import { composeJobId } from '../api/http/mapping';
import { useAssistantAccess } from './useAssistantAccess';
import { assistantLocal as L } from '../messages.assistantLocal';
import { Button } from '../components/Button';
import { CloseIcon } from '../components/icons';
import { assistant as M } from '../messages';
import { assistantUx as AU } from '../messages.review';
import { helpPath } from '../screens/help/manual';
import { announcements, type Signatures } from './announce';
import { Composer, type ComposerActions } from './Composer';
import { useKeepFocus } from './keepFocus';
import { PlaceNote } from '../screens/inspection/PlaceNote';
import { useConfirmGate } from '../screens/inspection/useConfirmGate';
import { guardHistoryClick } from './history';
import { PastRuns } from './PastRuns';
import { ProviderNotice } from './ProviderNotice';
import { RunTimeline, viewOf } from './RunTimeline';
import { stopAdvice } from './stopAdvice';
import type { Where } from './sync';
import { pendingRequest, runningTrainingJob } from './timeline';
import { isActive, type AssistantStatus } from './types';
import { actionProblem, spaceWarning } from '../api/storageWarning';
import { ActionMessage } from '../screens/StorageReadNotice';
import type { RunControls } from './useAssistantRun';

interface Props {
  run: RunControls;
  cancelTraining: ReturnType<typeof useCancelTraining>;
  project: string | undefined;
  where: Where;
  isAdmin: boolean;
  status: UseQueryResult<AssistantStatus>;
  unconfigured: boolean;
  providerBlocked: boolean;
  connection?: string;
  explainOnly: boolean;
  onClose: () => void;
}

export const SETTINGS_PATH = '/assistant/settings';

/** 긴 승인 요청도 대상을 먼저 읽고 한 화면씩 확인한다. 이 단추는 승인하거나 거절하지 않는다. */
function ApprovalScroll({ panel }: { panel: RefObject<HTMLDivElement | null> }) {
  const [direction, setDirection] = useState<'next' | 'start' | null>(null);

  useLayoutEffect(() => {
    const body = panel.current;
    const card = body?.querySelector<HTMLElement>('[data-approval].approval');
    if (!body || !card) return;
    const measure = () => {
      const area = viewOf(body);
      const content = card.getBoundingClientRect();
      setDirection(
        content.height <= area.height + 1
          ? null
          : content.top > area.top + 1 || content.bottom <= area.bottom + 1
            ? 'start'
            : 'next',
      );
    };
    const observer = new ResizeObserver(measure);
    observer.observe(body);
    observer.observe(card);
    body.addEventListener('scroll', measure);
    return () => {
      observer.disconnect();
      body.removeEventListener('scroll', measure);
    };
  }, [panel]);

  if (!direction) return null;
  const show = () => {
    const body = panel.current;
    const card = body?.querySelector<HTMLElement>('[data-approval].approval');
    if (!body || !card) return;
    const area = viewOf(body);
    const content = card.getBoundingClientRect();
    // 보이던 만큼만 넘긴다: 읽지 않은 줄을 건너뛰지 않는다. 끝까지 닿지 않으면 한 줄을 겹친다.
    const rest = content.bottom - area.bottom + 8;
    body.scrollTop +=
      direction === 'start' ? content.top - area.top : rest > area.height ? area.height - 24 : rest;
  };
  return <Button onClick={show}>{direction === 'start' ? L.approvalStart : L.approvalNext}</Button>;
}

export function AssistantPanel({
  run,
  cancelTraining,
  project,
  where,
  isAdmin,
  unconfigured,
  status,
  providerBlocked,
  connection,
  explainOnly,
  onClose,
}: Props) {
  const { view } = run;
  const qc = useQueryClient();
  const projectId = view?.project ?? project;
  const projectInfo = useProject(projectId);
  const projectName = projectInfo.isError ? undefined : projectInfo.data?.name;
  const {
    canImport,
    canOperate,
    task,
    projectName: currentProjectName,
  } = useAssistantAccess(project, isAdmin);
  // 편집기(박스·마스크·읽을 영역)가 열려 있는 화면에서는 좁은 폭에서 아래쪽 반 높이 시트로 연다.
  const editorOpen =
    where === 'data' && (task === 'location' || task === 'segmentation' || task === 'reading');
  const historyGuard = useConfirmGate(null);
  const [pastOpen, setPastOpen] = useState(false);
  const composer = useRef<ComposerActions>(null);
  const active = view ? isActive(view.state) : false;
  const changedConnection =
    active && !providerBlocked && (run.connectionChanged || connection !== view?.connection);
  const root = useRef<HTMLElement>(null);
  useKeepFocus(root);
  const body = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const signatures = useRef<{ id: string; sigs: Signatures | null }>({ id: '', sigs: null });
  const [spoken, setSpoken] = useState('');

  // 실행 상태가 바뀌면 지난 요청 목록을 다시 읽는다
  const state = view?.state;
  const runId = view?.id;
  useEffect(() => {
    void qc.invalidateQueries({ queryKey: ['assistant', 'runs'] });
  }, [qc, state, runId]);

  // 스크린리더 알림: 달라진 항목만 공손하게 알린다. 초점은 옮기지 않는다.
  const timeline = view?.timeline;
  useEffect(() => {
    if (!timeline || !runId) {
      setSpoken('');
      return;
    }
    const prev = signatures.current.id === runId ? signatures.current.sigs : null;
    const { next, messages } = announcements(prev, timeline, view?.project ?? null, state);
    signatures.current = { id: runId, sigs: next };
    if (prev === null || messages.length > 0) setSpoken(messages.join(' '));
  }, [timeline, runId, view?.project, state]);

  // 이전 기록을 읽는 동안은 그대로 둔다. 직접 답하거나 첨부한 뒤에는 다음 동작을 보여 준다.
  const followNext = () => {
    stick.current = true;
    if (body.current) body.current.scrollTop = body.current.scrollHeight;
  };
  useLayoutEffect(() => {
    const el = body.current;
    if (!el || !stick.current || pastOpen) return;
    el.scrollTop = el.scrollHeight;
    // 승인 내용이 긴 경우에는 대상을 먼저 읽고 아래로 내려가 승인하도록 한다.
    const approval = el.querySelector<HTMLElement>('[data-approval].approval');
    if (approval) {
      const top = approval.getBoundingClientRect().top - el.getBoundingClientRect().top;
      if (top < 0) el.scrollTop += top;
    }
  }, [timeline, state, pastOpen, providerBlocked, changedConnection]);

  // 실행 결과를 보고 있을 때 창을 줄여도 마지막 안내와 해결 단추가 가려지지 않게 한다.
  // 앞선 기록을 읽거나 승인 대상을 대조하는 동안에는 읽던 위치를 그대로 둔다.
  useLayoutEffect(() => {
    const el = body.current;
    if (!el || !state || active || pastOpen) return;
    let height = el.clientHeight;
    const observer = new ResizeObserver(() => {
      const next = el.clientHeight;
      if (next < height && stick.current) el.scrollTop = el.scrollHeight;
      height = next;
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, [state, active, pastOpen]);

  useEffect(() => {
    // 배경 막이 보일 때 Esc가 뒤쪽 사진의 검토나 편집을 끝내지 않게 한다.
    const escape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || !document.querySelector<HTMLElement>('.ap-scrim')?.offsetWidth)
        return;
      if (document.querySelector('[role="dialog"], [role="alertdialog"], [role="menu"]')) return;
      // 머리글은 막 위에 있다. 펴 둔 계정 메뉴에서 누른 Esc는 그 메뉴를 닫는다.
      if (event.target instanceof Element && event.target.closest('.account-menu[open]')) return;
      event.stopImmediatePropagation();
      if (event.isComposing || event.keyCode === 229) return;
      event.preventDefault();
      onClose();
      document.querySelector<HTMLElement>('.assistant-toggle')?.focus();
    };
    window.addEventListener('keydown', escape, true);
    return () => window.removeEventListener('keydown', escape, true);
  }, [onClose]);

  const pending = view && pendingRequest(view.timeline, view.state);
  const waiting = pending && !run.checkingRemoval ? 1 : 0;
  const trainingJob =
    active && view?.project ? runningTrainingJob(view.timeline, view.project) : null;
  const stopTarget = trainingJob && view?.project ? composeJobId(view.project, trainingJob) : null;
  const sameRequest = !!stopTarget && cancelTraining.variables === stopTarget;
  const trainingStopRequested =
    sameRequest &&
    cancelTraining.data?.id === stopTarget &&
    (cancelTraining.data.status === 'cancelled' || cancelTraining.data.status === 'stopping');

  return (
    <>
      {/* 1366 px 이하에서는 패널이 화면 위에 뜨므로 뒤를 가리는 막을 둔다. 누르면 닫힌다. */}
      <div
        className={`ap-scrim${editorOpen ? ' over-editor' : ''}`}
        aria-hidden="true"
        onClick={onClose}
      />
      <aside
        className={`assistant-panel${editorOpen ? ' over-editor' : ''}`}
        id="assistant-panel"
        ref={root}
        // 빈 곳을 눌러도 초점이 화면이 아니라 도우미에 남는다.
        tabIndex={-1}
        data-assistant-panel
        data-help={helpPath('quality', '도우미')}
        aria-label={M.panelLabel}
      >
        <header className="ap-head">
          <h2>{M.name}</h2>
          <div className="ap-tools">
            {!active && (view || run.unavailable || run.openingHistory || run.removal) && (
              <Button
                size="sm"
                onClick={() => {
                  setPastOpen(false);
                  run.reset();
                }}
              >
                {M.newRequest}
              </Button>
            )}
            {isAdmin && (
              <Link className="btn ghost sm" to={SETTINGS_PATH}>
                {M.settingsLink}
              </Link>
            )}
            <button
              type="button"
              className="iconbtn sm"
              onClick={onClose}
              aria-label={M.toggleClose}
              title={M.toggleClose}
            >
              <CloseIcon />
            </button>
          </div>
        </header>
        <ProviderNotice project={project} status={status} changed={changedConnection} />
        {run.lost === 'storage' && (
          <p className="tl-note lost" role="alert">
            <ActionMessage
              problem={{ storage: spaceWarning() }}
              admin={isAdmin}
              project={projectId}
            />{' '}
            {L.readAgain}
          </p>
        )}

        <div
          className="sr"
          role="status"
          aria-live="polite"
          aria-atomic="true"
          aria-label={M.announceLabel}
        >
          {spoken}
        </div>

        <div className="ap-main">
          <div
            className="ap-body"
            ref={body}
            onScroll={(e) => {
              const el = e.currentTarget;
              stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48;
            }}
          >
            {unconfigured && (
              <div className="tl-card warn unconfigured">
                <h3>{M.unconfigured.title}</h3>
                <p>{isAdmin ? M.unconfigured.adminBody : M.unconfigured.memberBody}</p>
                {isAdmin && (
                  <Link className="btn sm" to={SETTINGS_PATH}>
                    {M.unconfigured.openSettings}
                  </Link>
                )}
                <Button
                  size="sm"
                  onClick={() => void qc.invalidateQueries({ queryKey: ['assistant', 'status'] })}
                >
                  {L.checkProvider}
                </Button>
              </div>
            )}

            {run.lost === 'connection' && (
              <p className="tl-note lost" role="status">
                {M.connection.lost}
              </p>
            )}

            {run.removal && (
              <div
                className={run.removal.complete ? 'tl-card' : 'tl-card ending warn'}
                role={run.removal.complete || run.removal.correctionMessage ? 'status' : 'alert'}
              >
                <h3>
                  {run.removal.name ? L.removal.project(run.removal.name) : L.unnamed.project}
                </h3>
                <p>
                  {run.removal.complete === null
                    ? L.removal.unknown
                    : run.removal.complete
                      ? L.removal.done
                      : L.removal.leftover}
                </p>
                {run.removal.correctionMessage && (
                  <p role="alert">{run.removal.correctionMessage}</p>
                )}
                <CorrectionList removal={run.removal.receipt} receipt />
              </div>
            )}
            {!view && !run.removal && !run.loading && !explainOnly && !providerBlocked && (
              <div className="ap-intro">
                <p>{canOperate ? AU.introOne : L.roleSummary}</p>
                <details className="ap-more">
                  <summary>{AU.moreInfo}</summary>
                  {canOperate && <p>{M.intro}</p>}
                  <p className="small muted">{M.rules}</p>
                </details>
              </div>
            )}
            {run.unavailable && (
              <p className="tl-note lost" role="alert">
                {M.past.expired}
              </p>
            )}
            {run.loading && !run.lost && (
              <p className="small muted" role="status">
                {run.openingHistory ? M.past.reading : M.loadingRun}
              </p>
            )}

            {view && (
              <>
                <div className="ap-ask">
                  <span className="tl-kicker">{M.you}</span>
                  {!view.live && (
                    <p className="small muted">
                      {M.requestTarget(
                        view.project ? projectName || M.past.missingProject : M.past.noProject,
                      )}
                    </p>
                  )}
                  <p>{view.message}</p>
                </div>
                {waiting > 0 && (
                  <button
                    type="button"
                    className="link ap-jump"
                    onClick={() => {
                      const panel = body.current;
                      if (!panel) return;
                      const notice = panel.querySelector<HTMLElement>(
                        '[data-files] [role="alert"][tabindex], [data-question] [role="alert"][tabindex]',
                      );
                      const control = panel.querySelector<HTMLElement>(
                        '[data-approval] .tl-acts button:not([disabled]), [data-question][data-pending] .tl-original:not([open]) > summary, [data-question] textarea:not([disabled]), [data-files] button:not([disabled])',
                      );
                      (
                        notice ??
                        control ??
                        panel.querySelector<HTMLElement>('[data-files][tabindex]')
                      )?.focus();
                    }}
                  >
                    {M.approval.goTo(waiting)}
                  </button>
                )}
                <RunTimeline
                  key={view.id}
                  checkingRemoval={run.checkingRemoval}
                  checkingDecision={run.checkingDecision}
                  unavailable={
                    run.checkingRemoval || !!run.lost || providerBlocked || changedConnection
                  }
                  timeline={view.timeline}
                  state={view.state}
                  project={view.project}
                  projectName={projectName}
                  choices={view.choices}
                  isAdmin={isAdmin}
                  onAnswer={(id, text) => {
                    followNext();
                    return run.answer(id, text);
                  }}
                  onDecide={(id, accept, visibleMs) => {
                    followNext();
                    return run.decide(id, accept, visibleMs);
                  }}
                  onAttach={(id, handles) => {
                    followNext();
                    return run.attachFiles(id, handles);
                  }}
                  trainingJob={trainingJob}
                  trainingStopPending={sameRequest && cancelTraining.isPending}
                  trainingStopRequested={trainingStopRequested}
                  onStopTraining={async (jobId) => {
                    if (!stopTarget || jobId !== trainingJob) return M.stopTrainingFailed;
                    try {
                      // 진행 사건의 번호는 서버 원본이다. 화면 어댑터는 프로젝트와 작업을 함께 받는다.
                      const job = await cancelTraining.mutateAsync(stopTarget);
                      return job.id === stopTarget &&
                        (job.status === 'stopping' || job.status === 'cancelled')
                        ? null
                        : M.stopTrainingFailed;
                    } catch (error) {
                      return actionProblem(error, M.stopTrainingFailed);
                    }
                  }}
                  retryAction={
                    view.project === (project ?? null) ? (
                      <Button
                        size="sm"
                        onClick={() => {
                          composer.current?.recover(view.message);
                          requestAnimationFrame(followNext);
                        }}
                      >
                        {M.retry}
                      </Button>
                    ) : view.project === null ? (
                      <Link className="link" to="/" data-keeps-panel="">
                        {M.retryHome}
                      </Link>
                    ) : projectName ? (
                      <Link
                        className="link"
                        to={`/p/${encodeURIComponent(view.project)}/operate/trends`}
                        data-keeps-panel=""
                      >
                        {M.retryProject(projectName)}
                      </Link>
                    ) : (
                      <p className="small">
                        {projectInfo.isPending ? M.past.reading : M.retryUnavailable}
                      </p>
                    )
                  }
                  settingsHref={SETTINGS_PATH}
                />
              </>
            )}

            <details
              className="ap-past"
              open={pastOpen}
              onClickCapture={(event) => guardHistoryClick(event, historyGuard.takes)}
              onToggle={(e) => setPastOpen(e.currentTarget.open)}
            >
              <summary>{M.past.title}</summary>
              <PastRuns
                key={project ?? 'all'}
                open={pastOpen}
                project={project}
                currentId={view?.id}
                onOpen={(id) => {
                  setPastOpen(false);
                  followNext();
                  run.open(id);
                }}
              />
            </details>
            <PlaceNote by={historyGuard.refused} approval />
          </div>
        </div>

        <footer className="ap-foot">
          {active ? (
            <div className="ap-stop">
              <div className="ap-stop-actions">
                {pending?.kind === 'approval' && (
                  <ApprovalScroll key={pending.requestId} panel={body} />
                )}
                <Button variant="danger" onClick={() => void run.stop()} disabled={run.stopping}>
                  {run.stopping ? M.stopping : M.stop}
                </Button>
              </div>
              {run.stopWarning && (
                <p className="tl-note lost" role="alert">
                  {typeof run.stopWarning !== 'string' && L.stopUnknown + ' '}
                  <ActionMessage problem={run.stopWarning} admin={isAdmin} project={projectId} />
                </p>
              )}
              <p className="small muted">
                {stopAdvice(timeline, pending, trainingStopRequested ? null : trainingJob)}
              </p>
            </div>
          ) : (
            <Composer
              connection={connection}
              isAdmin={isAdmin}
              project={project}
              actions={composer}
              projectName={currentProjectName}
              where={where}
              task={task}
              disabled={run.loading}
              blocked={unconfigured || providerBlocked}
              startError={run.startError}
              onSend={(request) => {
                followNext();
                return run.start(request);
              }}
              explainOnly={explainOnly}
              canOperate={canOperate}
              canImport={canImport}
              showStarters={!view && !run.removal && !explainOnly && !providerBlocked}
            />
          )}
        </footer>
      </aside>
    </>
  );
}
