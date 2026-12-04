import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { useCancelTraining, useProject } from '../api';
import { Button } from '../components/Button';
import { CloseIcon } from '../components/icons';
import { assistant as M } from '../messages';
import { assistantUx as AU } from '../messages.review';
import { announcements, type Signatures } from './announce';
import { Composer } from './Composer';
import { PastRuns, usePastRuns } from './PastRuns';
import { RunTimeline } from './RunTimeline';
import type { Where } from './sync';
import { openApproval, openFiles, openQuestion, runningTrainingJob } from './timeline';
import { isActive } from './types';
import type { RunControls } from './useAssistantRun';

interface Props {
  run: RunControls;
  project: string | undefined;
  where: Where;
  isAdmin: boolean;
  unconfigured: boolean;
  onClose: () => void;
}

export const SETTINGS_PATH = '/assistant/settings';

export function AssistantPanel({ run, project, where, isAdmin, unconfigured, onClose }: Props) {
  const { view } = run;
  const qc = useQueryClient();
  const projectId = view?.project ?? project;
  const projectName = useProject(projectId).data?.name;
  const cancelTraining = useCancelTraining(projectId ?? '');
  const task = useProject(project).data?.task;
  const detection = task === 'location';
  // 편집기(박스·마스크·읽을 영역)가 열려 있는 화면에서는 좁은 폭에서 아래쪽 반 높이 시트로 연다.
  const editorOpen =
    where === 'data' && (task === 'location' || task === 'segmentation' || task === 'reading');
  const [pastOpen, setPastOpen] = useState(false);
  const past = usePastRuns(project, pastOpen);
  const active = view ? isActive(view.state) : false;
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
    if (!timeline || !runId) return;
    const prev = signatures.current.id === runId ? signatures.current.sigs : null;
    const { next, messages } = announcements(prev, timeline);
    signatures.current = { id: runId, sigs: next };
    if (messages.length > 0) setSpoken(messages.join(' '));
  }, [timeline, runId]);

  // 사용자가 아래에 있을 때만 새 항목을 따라 내려간다 (위를 읽는 중이면 그대로 둔다)
  useEffect(() => {
    const el = body.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [timeline]);

  const pendingApproval = timeline ? openApproval(timeline) : undefined;
  const pendingQuestion = timeline ? openQuestion(timeline) : undefined;
  const pendingFiles = timeline ? openFiles(timeline) : undefined;
  const waiting = (pendingApproval ? 1 : 0) + (pendingQuestion ? 1 : 0) + (pendingFiles ? 1 : 0);

  return (
    <>
      {/* 1180 px 미만에서는 패널이 화면 위에 뜨므로 뒤를 가리는 막을 둔다. 누르면 닫힌다. */}
      <div
        className={`ap-scrim${editorOpen ? ' over-editor' : ''}`}
        aria-hidden="true"
        onClick={onClose}
      />
      <aside
        className={`assistant-panel${editorOpen ? ' over-editor' : ''}`}
        id="assistant-panel"
        data-assistant-panel
        aria-label={M.panelLabel}
      >
        <header className="ap-head">
          <h2>{M.name}</h2>
          <div className="ap-tools">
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

        <div
          className="sr"
          role="status"
          aria-live="polite"
          aria-atomic="true"
          aria-label={M.announceLabel}
        >
          {spoken}
        </div>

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
            </div>
          )}

          {run.lost && (
            <p className="tl-note lost" role="status">
              {M.connection.lost}
            </p>
          )}

          {!view && !run.loading && (
            <div className="ap-intro">
              <p>{AU.introOne}</p>
              <details className="ap-more">
                <summary>{AU.moreInfo}</summary>
                <p>{M.intro}</p>
                <p className="small muted">{M.rules}</p>
              </details>
            </div>
          )}
          {run.loading && <p className="small muted">{M.loadingRun}</p>}

          {view && (
            <>
              <div className="ap-ask">
                <span className="tl-kicker">{M.you}</span>
                <p>{view.message}</p>
              </div>
              {waiting > 0 && (
                <button
                  type="button"
                  className="link ap-jump"
                  onClick={() =>
                    body.current
                      ?.querySelector<HTMLElement>(
                        '[data-approval] .tl-acts button:not([disabled]), [data-question] input, [data-files] button:not([disabled])',
                      )
                      ?.focus()
                  }
                >
                  {M.approval.goTo(waiting)}
                </button>
              )}
              <RunTimeline
                timeline={view.timeline}
                state={view.state}
                project={view.project}
                projectName={projectName}
                choices={view.choices}
                isAdmin={isAdmin}
                onAnswer={run.answer}
                onDecide={run.decide}
                onAttach={run.attachFiles}
                attachProject={project}
                detection={detection}
                trainingJob={active ? runningTrainingJob(view.timeline) : null}
                onStopTraining={async (jobId) => {
                  try {
                    await cancelTraining.mutateAsync(jobId);
                    return true;
                  } catch {
                    return false;
                  }
                }}
                onRetry={() =>
                  void run.start({ message: view.message, handles: [], follow: false })
                }
                settingsHref={SETTINGS_PATH}
              />
            </>
          )}

          <details
            className="ap-past"
            open={pastOpen}
            onToggle={(e) => setPastOpen(e.currentTarget.open)}
          >
            <summary>{M.past.title}</summary>
            <PastRuns
              runs={past.data}
              loading={past.isLoading}
              failed={past.isError}
              currentId={view?.id}
              onOpen={run.open}
            />
          </details>
        </div>

        <footer className="ap-foot">
          {active ? (
            <div className="ap-stop">
              <Button variant="danger" onClick={() => void run.stop()} disabled={run.stopping}>
                {run.stopping ? M.stopping : M.stop}
              </Button>
              <p className="small muted">{M.stopNote}</p>
            </div>
          ) : (
            <Composer
              project={project}
              where={where}
              detection={detection}
              disabled={false}
              blocked={unconfigured}
              startError={run.startError}
              onSend={run.start}
              showStarters={!view}
            />
          )}
        </footer>
      </aside>
    </>
  );
}
