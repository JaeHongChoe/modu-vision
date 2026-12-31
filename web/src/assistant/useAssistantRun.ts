import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError } from '../api/types';
import { useApi } from '../api/context';
import { keepLoadedSharing } from '../api/datasetHooks';
import { actionProblem, type ActionProblem, storageWarning } from '../api/storageWarning';
import { assistantLocal as L } from '../messages.assistantLocal';
import { assistant as M } from '../messages';
import { userIsBusy, watchActivity } from './activity';
import { forgetOthers, readStored, waitingCards, writeStored } from './remembered';
import { removalStatement } from '../messages.lifecycle';
import { savedRemoval, removedName } from './removal';
import { useAssistantApi } from './context';
import { useAccount } from '../screens/TeamSession';
import { attachmentDenied } from './useAttachment';
import {
  applyKeyReceipts,
  invalidationsFor,
  isRevisionError,
  screenName,
  screenPath,
  shouldNavigate,
} from './sync';
import {
  emptyTimeline,
  foldEvents,
  openApproval,
  toolTitle,
  type StepItem,
  type Timeline,
} from './timeline';
import { isActive, type EventsPage, type RunState, type ServerEvent } from './types';

const POLL_ACTIVE_MS = 700;
const POLL_WAITING_MS = 1500;
const POLL_LOST_MS = 2500;
const PAGE = 250;

export interface RunView {
  connection?: string;
  id: string;
  state: RunState;
  message: string;
  project: string | null;
  timeline: Timeline;
  /** 이 브라우저 탭에서 방금 시작한 실행인가 (지난 기록을 다시 여는 것과 구분) */
  live: boolean;
  /** 질문 대기 중 서버가 알려 준 {실제 이름표: 별칭} */
  choices: Record<string, string>;
}

export interface RunControls {
  view: RunView | null;
  /** 서버와 연결이 끊겨 다시 시도하는 중 */
  lost: false | 'connection' | 'storage';
  stopWarning: ActionProblem | null;
  /** 현재 실행 도중에 연결이 바뀌어 보내지 못한 답변이나 승인이 있다. */
  connectionChanged: boolean;
  /** 방금의 이동·알림 문구 (스크린리더용 보조) */
  announce: string;
  startError: ActionProblem | null;
  start(input: { message: string; handles: string[]; follow: boolean }): Promise<boolean>;
  answer(requestId: string, text: string): Promise<ActionProblem | null>;
  decide(requestId: string, approve: boolean, visibleMs?: number): Promise<ActionProblem | null>;
  attachFiles(requestId: string, handles: string[]): Promise<boolean>;
  stop(): Promise<void>;
  /** 지난 기록을 연다 (읽기 전용 보기이지만 진행 중이면 계속 따라간다) */
  open(runId: string): void;
  /** 현재 보던 기록을 닫고 새 요청 입력으로 돌아간다 */
  reset(): void;
  stopping: boolean;
  /** 요청을 보낸 직후 첫 기록을 기다리는 중 */
  loading: boolean;
  openingHistory: boolean;
  unavailable: boolean;
  checkingRemoval: boolean;
  checkingDecision?: string;
  /** 삭제한 프로젝트. 이름은 승인 카드가 보여 준 그대로이며, 카드를 받지 못했으면 없다. */
  removal: {
    name: string | null;
    complete: boolean | null;
    correctionMessage?: string;
    receipt?: unknown;
  } | null;
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/**
 * 도우미 실행 하나를 따라가는 훅: 서버 사건을 받아 목록으로 접고, 화면 데이터를 갱신하고, 답·승인·멈춤을 보낸다.
 * scope: 기억할 위치 (프로젝트 id 또는 'start'). 로그인이 끝나 화면이 새로 그려져도 같은 실행을 이어서 보여 준다.
 */
export function useAssistantRun(project: string | undefined, connection?: string): RunControls {
  const api = useAssistantApi();
  const projectApi = useApi();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const scope = project ?? 'start';
  const scopeRef = useRef(scope);
  scopeRef.current = scope;
  const person = useAccount()?.id ?? '';

  const [view, setView] = useState<RunView | null>(null);
  const [lost, setLost] = useState<RunControls['lost']>(false);
  const [stopWarning, setStopWarning] = useState<{ id: string; message: ActionProblem } | null>(
    null,
  );
  const [unavailable, setUnavailable] = useState(false);
  const [checkingRemoval, setCheckingRemoval] = useState<string | null>(null);
  const [removal, setRemoval] = useState<RunControls['removal']>(null);
  const [checkingDecision, setCheckingDecision] = useState<{
    id: string;
    requestId: string;
  } | null>(null);
  const awaitingRead = useRef<typeof checkingDecision>(null);
  const removalAttempt = useRef<{
    id: string;
    project: string;
    requestId: string;
    before: unknown;
  } | null>(null);
  const returningHome = useRef(false);
  const [changedRun, setChangedRun] = useState<string | null>(null);
  const [announce, setAnnounce] = useState('');
  const [startError, setStartError] = useState<ActionProblem | null>(null);
  const [stopping, setStopping] = useState(false);
  const [attached, setAttached] = useState<{ id: string; live: boolean } | null>(null);

  const followRef = useRef(false);
  const navigated = useRef(new Set<string>());
  const viewRef = useRef<RunView | null>(null);
  const projectRef = useRef(project);
  projectRef.current = project;
  const navigateRef = useRef(navigate);
  navigateRef.current = navigate;

  useEffect(() => watchActivity(), []);

  // 다른 사람이 로그인했으면 앞사람의 요청을 잊고, 이 사람의 승인을 기다리는 요청이 있으면 그것을 연다.
  // 기억한 요청을 여는 아래 효과보다 먼저 실행되어야 한다.
  useEffect(() => {
    if (!forgetOthers(person)) return;
    viewRef.current = null;
    setView(null);
    setAttached(null);
    let left = false;
    void api
      .listRuns(undefined, { limit: PAGE, offset: 0 })
      .then((runs) => {
        if (left) return;
        const cards = waitingCards(runs);
        for (const [key, id] of cards) if (!readStored(key)) writeStored(key, id);
        const id = cards.get(scopeRef.current);
        if (id && !viewRef.current) setAttached((now) => now ?? { id, live: false });
      })
      .catch(() => undefined); // 지난 요청 목록에서 직접 열 수 있다
    return () => {
      left = true;
    };
  }, [api, person]);

  // 화면(프로젝트)이 바뀌면 그 화면에서 보던 기록으로 바꾼다. 진행 중이거나 같은 프로젝트의 기록이면 그대로 둔다.
  useEffect(() => {
    const current = viewRef.current;
    if (current && (isActive(current.state) || current.project === (project ?? null))) return;
    // 삭제 직후에는 홈에 기억해 둔 다른 요청으로 결과를 덮지 않는다.
    if (returningHome.current && !project) {
      returningHome.current = false;
      return;
    }
    returningHome.current = false;
    setRemoval(null);
    const stored = readStored(scope);
    setUnavailable(false);
    setLost(false);
    setView(null);
    viewRef.current = null;
    setAttached(stored ? { id: stored, live: false } : null);
  }, [scope, project]);

  const commit = useCallback((next: RunView | null) => {
    viewRef.current = next;
    setView(next);
  }, []);

  const finishRemoval = useCallback(
    (id: string, target: string, complete: boolean | null, receipt: unknown) => {
      for (const key of [target, 'start']) if (readStored(key) === id) writeStored(key, null);
      for (const key of [
        'project',
        'dataset',
        'operations-status',
        'inspections',
        'decisions',
        'results',
      ])
        qc.removeQueries({ queryKey: [key, target] });
      for (const queryKey of [
        ['projects'],
        ['home'],
        ['assistant', 'runs'],
        ['assistant', 'usage'],
        ['serverDisk'],
      ])
        void qc.invalidateQueries({ queryKey });
      if (viewRef.current?.id !== id) return;
      const name = removedName(viewRef.current.timeline.items);
      removalAttempt.current = null;
      followRef.current = false;
      commit(null);
      setAttached(null);
      setLost(false);
      setUnavailable(false);
      setRemoval({
        name,
        complete,
        receipt,
        correctionMessage: removalStatement(receipt, complete === null ? 'lost' : 'result'),
      });
      if (projectRef.current === target) {
        returningHome.current = true;
        navigateRef.current('/', { replace: true });
      }
    },
    [commit, qc],
  );

  // 실행을 따라가는 반복 조회
  const attachedId = attached?.id;
  const attachedLive = attached?.live ?? false;
  useEffect(() => {
    // 승인을 보낸 탭은 삭제 응답을 먼저 받는다. 그 사이 지난 요청 조회 권한이 사라질 수 있다.
    if (!attachedId || checkingRemoval === attachedId) return;
    let cancelled = false;
    let after = 0;
    let timeline = emptyTimeline();
    let choices: Record<string, string> = {};
    void (async () => {
      let first = true;
      while (!cancelled) {
        let page: EventsPage;
        try {
          // 보내기 전에 시작된 조회는 결정을 다시 보낼 근거가 되지 않는다.
          const checking = awaitingRead.current;
          page = await api.events(attachedId, after);
          if (cancelled) return;
          if (
            checking?.id === attachedId &&
            checking === awaitingRead.current &&
            page.events.length < PAGE
          ) {
            awaitingRead.current = null;
            setCheckingDecision(null);
          }
          setLost(false);
          setUnavailable(false);
        } catch (e) {
          if (cancelled) return;
          if (e instanceof ApiError && (e.code === 'http-404' || e.code === 'http-403')) {
            if (removalAttempt.current?.id === attachedId) {
              // 기록을 읽을 수 없다는 사실만으로 삭제 성공을 단정할 수 없다.
              finishRemoval(
                attachedId,
                removalAttempt.current.project,
                null,
                removalAttempt.current.before,
              );
              return;
            }
            if (readStored(scope) === attachedId) writeStored(scope, null);
            setLost(false);
            setUnavailable(true);
            void qc.invalidateQueries({ queryKey: ['assistant', 'runs'] });
            commit(null);
            setAttached(null);
            return;
          }
          setLost(storageWarning(e) ? 'storage' : 'connection');
          await sleep(POLL_LOST_MS);
          continue;
        }
        if (cancelled) return;
        if (page.events.length > 0 || Object.keys(page.labelChoices).length > 0) {
          choices = page.labelChoices;
          timeline = foldEvents(timeline, page.events, page.labelChoices);
          if (page.events.some((e) => e.reason === 'assistant_destination_changed'))
            void qc.invalidateQueries({ queryKey: ['assistant', 'status'] });
        } else choices = page.labelChoices;
        after = page.cursor;
        const attempt = removalAttempt.current;
        if (attempt?.id === attachedId && page.project === attempt.project) {
          const complete = savedRemoval(timeline, attempt.project, attempt.requestId);
          if (complete !== null) {
            const step = timeline.items.findLast(
              (i) => i.kind === 'step' && i.tool === 'delete_project',
            );
            const message = step?.kind === 'step' ? step.result : null;
            finishRemoval(attachedId, attempt.project, complete, message);
            return;
          }
          if (!isActive(page.state) && page.events.length < PAGE) removalAttempt.current = null;
        }
        const runProject = page.project ?? projectRef.current ?? null;
        commit({
          id: attachedId,
          connection: page.connection,
          state: page.state,
          message: page.message,
          project: page.project,
          timeline,
          live: attachedLive,
          choices,
        });
        // Reading an older result must not replace the shortcut to a pending approval.
        if (page.project && (attachedLive || isActive(page.state)))
          writeStored(page.project, attachedId);
        if (first || page.events.length > 0) {
          first = false;
          if (attachedLive && page.project) applyKeyReceipts(qc, page.events, page.project);
          for (const key of invalidationsFor(page.events, runProject))
            void qc.invalidateQueries({ queryKey: key });
          const conflict = page.events.some(
            (ev) => ev.type === 'error' && isRevisionError(ev.reason),
          );
          if (attachedLive && conflict && page.project) {
            // 사진 화면 밖에서 요청했다면 다시 읽을 활성 목록이 없다. 해당 프로젝트만 읽는다.
            const id = page.project;
            const queryKey = ['dataset', id];
            if (!qc.getQueryCache().find({ queryKey, type: 'active' }))
              void qc.prefetchQuery({
                queryKey,
                queryFn: () => projectApi.getDataset(id),
                structuralSharing: keepLoadedSharing,
              });
          }
          if (attachedLive) followSteps(page.events, timeline, runProject);
        }
        if (page.events.length >= PAGE) continue;
        if (!isActive(page.state) && page.events.length === 0) return;
        await sleep(
          page.state === 'running' ? POLL_ACTIVE_MS : page.state === 'done' ? 250 : POLL_WAITING_MS,
        );
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [
    api,
    attachedId,
    attachedLive,
    checkingRemoval,
    commit,
    finishRemoval,
    projectApi,
    qc,
    scope,
  ]);

  function followSteps(
    events: readonly ServerEvent[],
    timeline: Timeline,
    runProject: string | null,
  ) {
    const closed = events.some((e) => e.type === 'result' || e.type === 'progress');
    if (!closed || !runProject) return;
    // 이번에 닫힌 단계 중 화면 링크가 있는 마지막 것
    const step = [...timeline.items]
      .reverse()
      .find((i): i is StepItem => i.kind === 'step' && i.status === 'done' && i.link !== null);
    if (!step || !step.link) return;
    const key = `${step.id}:${step.progress?.state ?? ''}`;
    const to = screenPath(runProject, step.link, step);
    if (
      shouldNavigate({
        follow: followRef.current,
        busy: userIsBusy(),
        here: to.includes('#')
          ? window.location.pathname + window.location.hash === to
          : window.location.pathname.startsWith(to),
        alreadyDone: navigated.current.has(key),
      })
    ) {
      navigated.current.add(key);
      navigateRef.current(to);
      setAnnounce(
        `${M.stepAnnounceDone(toolTitle(step.tool))} ${M.navigated(screenName(step.link))}`,
      );
    }
  }

  const checkConnection = useCallback(
    (error: unknown, runId?: string) => {
      if (!(error instanceof ApiError && error.code === 'http-412')) return false;
      if (runId) setChangedRun(runId);
      void qc.invalidateQueries({ queryKey: ['assistant', 'status'] });
      return true;
    },
    [qc],
  );

  const start = useCallback<RunControls['start']>(
    async ({ message, handles, follow }) => {
      if (projectRef.current !== project) {
        setStartError(M.draftChanged);
        return false;
      }
      setStartError(null);
      setUnavailable(false);
      try {
        const { id } = await api.startRun({
          message,
          project,
          handles,
          expectedConnection: connection,
        });
        followRef.current = follow;
        navigated.current = new Set();
        writeStored(scope, id);
        removalAttempt.current = null;
        setRemoval(null);
        commit(null);
        setAttached({ id, live: true });
        return true;
      } catch (e) {
        if (checkConnection(e) || (handles.length && attachmentDenied(e))) throw e;
        if (e instanceof ApiError && e.code === 'http-503') {
          setStartError(L.startUnavailable);
          void qc.invalidateQueries({ queryKey: ['assistant', 'status'] });
        } else if (e instanceof ApiError && e.code === 'http-422') setStartError(M.startRejected);
        else setStartError(actionProblem(e, M.startFailed));
        return false;
      }
    },
    [api, checkConnection, commit, connection, project, qc, scope],
  );

  const answer = useCallback<RunControls['answer']>(
    async (requestId, text) => {
      const id = viewRef.current?.id;
      if (!id) return M.question.sendFailed;
      try {
        await api.answer(id, requestId, text);
        return null;
      } catch (error) {
        if (checkConnection(error, id)) return L.answerNotSent;
        return actionProblem(error, M.question.sendFailed);
      }
    },
    [api, checkConnection],
  );

  const decide = useCallback<RunControls['decide']>(
    async (requestId, approve, visibleMs) => {
      const current = viewRef.current;
      if (!current || checkingRemoval) return M.approval.sendFailed;
      const { id, project: target } = current;
      const item = openApproval(current.timeline);
      if (item?.requestId !== requestId || awaitingRead.current?.id === id)
        return M.approval.sendFailed;
      const removing =
        approve && item?.tool === 'delete_project' && item.requestId === requestId && target;
      if (removing) {
        removalAttempt.current = {
          id,
          project: removing,
          requestId,
          before: item.target.removal,
        };
        setCheckingRemoval(id);
      }
      try {
        const receipt = await api.approve(id, requestId, approve, visibleMs);
        if (
          removing &&
          receipt &&
          receipt.project === removing &&
          typeof receipt.complete === 'boolean'
        )
          finishRemoval(id, removing, receipt.complete, receipt);
        return null;
      } catch (error) {
        if (checkConnection(error, id)) {
          removalAttempt.current = null;
          return L.notApproved;
        }
        const refused = error instanceof ApiError && /^http-4\d\d$/.test(error.code);
        return actionProblem(
          error,
          refused
            ? [M.approval.refused, error.message].join(' ')
            : removing
              ? L.removal.unknown
              : M.approval.waiting,
        );
      } finally {
        if (
          viewRef.current?.id === id &&
          openApproval(viewRef.current.timeline)?.requestId === requestId
        ) {
          awaitingRead.current = { id, requestId };
          setCheckingDecision(awaitingRead.current);
        }
        if (removing) setCheckingRemoval(null);
      }
    },
    [api, checkConnection, checkingRemoval, finishRemoval],
  );

  const attachFiles = useCallback<RunControls['attachFiles']>(
    async (requestId, handles) => {
      const id = viewRef.current?.id;
      if (!id) return false;
      try {
        await api.attachFiles(id, requestId, handles);
      } catch (error) {
        checkConnection(error, id);
        throw error;
      }
      return true;
    },
    [api, checkConnection],
  );

  const stop = useCallback(async () => {
    const id = viewRef.current?.id;
    if (!id) return;
    setStopping(true);
    setStopWarning(null);
    try {
      await api.cancel(id);
    } catch (error) {
      setStopWarning({ id, message: actionProblem(error, L.stopUnknown) });
    } finally {
      setStopping(false);
    }
  }, [api]);

  const open = useCallback(
    (runId: string) => {
      if (runId === viewRef.current?.id || checkingRemoval) return;
      setRemoval(null);
      removalAttempt.current = null;
      setUnavailable(false);
      setLost(false);
      commit(null);
      followRef.current = false;
      setAttached({ id: runId, live: false });
    },
    [checkingRemoval, commit],
  );

  const reset = useCallback(() => {
    removalAttempt.current = null;
    setRemoval(null);
    commit(null);
    setAttached(null);
    setUnavailable(false);
    setLost(false);
    setStartError(null);
    if (!removal) writeStored(scope, null);
  }, [commit, removal, scope]);

  return useMemo(
    () => ({
      view,
      lost,
      connectionChanged: changedRun !== null && changedRun === view?.id,
      announce,
      startError,
      start,
      answer,
      decide,
      attachFiles,
      stop,
      open,
      reset,
      stopping,
      stopWarning: stopWarning && stopWarning.id === view?.id ? stopWarning.message : null,
      loading: attached !== null && view === null,
      openingHistory: Boolean(attached && !attached.live && !view),
      unavailable,
      checkingRemoval: !!checkingRemoval,
      checkingDecision: checkingDecision?.id === view?.id ? checkingDecision?.requestId : undefined,
      removal,
    }),
    [
      view,
      lost,
      changedRun,
      announce,
      startError,
      start,
      answer,
      decide,
      attachFiles,
      stop,
      open,
      reset,
      stopping,
      stopWarning,
      attached,
      unavailable,
      checkingRemoval,
      checkingDecision,
      removal,
    ],
  );
}
