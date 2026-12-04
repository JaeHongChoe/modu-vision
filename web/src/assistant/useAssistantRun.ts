import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError } from '../api/types';
import { assistant as M } from '../messages';
import { userIsBusy, watchActivity } from './activity';
import { useAssistantApi } from './context';
import { invalidationsFor, screenName, screenPath, shouldNavigate } from './sync';
import { emptyTimeline, foldEvents, toolTitle, type StepItem, type Timeline } from './timeline';
import { isActive, type EventsPage, type RunState, type ServerEvent } from './types';

const KEY = 'mv-assistant-run:';
const POLL_ACTIVE_MS = 700;
const POLL_WAITING_MS = 1500;
const POLL_LOST_MS = 2500;
const PAGE = 250;

function readStored(scope: string): string | null {
  try {
    return localStorage.getItem(KEY + scope);
  } catch {
    return null;
  }
}
function writeStored(scope: string, id: string | null) {
  try {
    if (id) localStorage.setItem(KEY + scope, id);
    else localStorage.removeItem(KEY + scope);
  } catch {
    /* 저장소를 못 쓰면 기억하지 않는다 */
  }
}

export interface RunView {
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
  lost: boolean;
  /** 서버가 도우미를 쓸 수 없다고 알린 상태 (키 없음) */
  unconfigured: boolean;
  /** 방금의 이동·알림 문구 (스크린리더용 보조) */
  announce: string;
  startError: string | null;
  start(input: { message: string; handles: string[]; follow: boolean }): Promise<boolean>;
  answer(requestId: string, text: string): Promise<boolean>;
  decide(requestId: string, approve: boolean): Promise<boolean>;
  attachFiles(requestId: string, handles: string[]): Promise<boolean>;
  stop(): Promise<void>;
  /** 지난 기록을 연다 (읽기 전용 보기이지만 진행 중이면 계속 따라간다) */
  open(runId: string): void;
  /** 현재 보던 기록을 닫고 새 요청 입력으로 돌아간다 */
  reset(): void;
  stopping: boolean;
  /** 요청을 보낸 직후 첫 기록을 기다리는 중 */
  loading: boolean;
}

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

/**
 * 도우미 실행 하나를 따라가는 훅: 서버 사건을 받아 목록으로 접고, 화면 데이터를 갱신하고, 답·승인·멈춤을 보낸다.
 * scope: 기억할 위치 (프로젝트 id 또는 'start'). 로그인이 끝나 화면이 새로 그려져도 같은 실행을 이어서 보여 준다.
 */
export function useAssistantRun(project: string | undefined): RunControls {
  const api = useAssistantApi();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const scope = project ?? 'start';

  const [view, setView] = useState<RunView | null>(null);
  const [lost, setLost] = useState(false);
  const [unconfigured, setUnconfigured] = useState(false);
  const [announce, setAnnounce] = useState('');
  const [startError, setStartError] = useState<string | null>(null);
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

  // 화면(프로젝트)이 바뀌면 그 화면에서 보던 기록으로 바꾼다. 진행 중이거나 같은 프로젝트의 기록이면 그대로 둔다.
  useEffect(() => {
    const current = viewRef.current;
    if (current && (isActive(current.state) || current.project === (project ?? null))) return;
    const stored = readStored(scope);
    setView(null);
    viewRef.current = null;
    setAttached(stored ? { id: stored, live: false } : null);
  }, [scope, project]);

  const commit = useCallback((next: RunView | null) => {
    viewRef.current = next;
    setView(next);
  }, []);

  // 실행을 따라가는 반복 조회
  const attachedId = attached?.id;
  const attachedLive = attached?.live ?? false;
  useEffect(() => {
    if (!attachedId) return;
    let cancelled = false;
    let after = 0;
    let timeline = emptyTimeline();
    let choices: Record<string, string> = {};
    void (async () => {
      let first = true;
      while (!cancelled) {
        let page: EventsPage;
        try {
          page = await api.events(attachedId, after);
          setLost(false);
        } catch (e) {
          if (cancelled) return;
          if (e instanceof ApiError && (e.code === 'http-404' || e.code === 'http-403')) {
            writeStored(scope, null);
            commit(null);
            setAttached(null);
            return;
          }
          if (e instanceof ApiError && e.code === 'unreachable') setLost(true);
          await sleep(POLL_LOST_MS);
          continue;
        }
        if (cancelled) return;
        if (page.events.length > 0 || Object.keys(page.labelChoices).length > 0) {
          choices = page.labelChoices;
          timeline = foldEvents(timeline, page.events, page.labelChoices);
        } else choices = page.labelChoices;
        after = page.cursor;
        const runProject = page.project ?? projectRef.current ?? null;
        commit({
          id: attachedId,
          state: page.state,
          message: page.message,
          project: page.project,
          timeline,
          live: attachedLive,
          choices,
        });
        if (page.project) writeStored(page.project, attachedId);
        if (first || page.events.length > 0) {
          first = false;
          for (const key of invalidationsFor(page.events, runProject))
            void qc.invalidateQueries({ queryKey: key });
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
  }, [api, attachedId, attachedLive, commit, qc, scope]);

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
    const to = screenPath(runProject, step.link);
    if (
      shouldNavigate({
        follow: followRef.current,
        busy: userIsBusy(),
        here: window.location.pathname.startsWith(to),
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

  const start = useCallback<RunControls['start']>(
    async ({ message, handles, follow }) => {
      setStartError(null);
      try {
        const { id } = await api.startRun({ message, project, handles });
        setUnconfigured(false);
        followRef.current = follow;
        navigated.current = new Set();
        writeStored(scope, id);
        commit(null);
        setAttached({ id, live: true });
        return true;
      } catch (e) {
        if (e instanceof ApiError && e.code === 'http-503') setUnconfigured(true);
        else if (e instanceof ApiError && e.code === 'http-422') setStartError(M.startRejected);
        else setStartError(M.startFailed);
        return false;
      }
    },
    [api, commit, project, scope],
  );

  const answer = useCallback<RunControls['answer']>(
    async (requestId, text) => {
      const id = viewRef.current?.id;
      if (!id) return false;
      try {
        await api.answer(id, requestId, text);
        return true;
      } catch {
        return false;
      }
    },
    [api],
  );

  const decide = useCallback<RunControls['decide']>(
    async (requestId, approve) => {
      const id = viewRef.current?.id;
      if (!id) return false;
      try {
        await api.approve(id, requestId, approve);
        return true;
      } catch {
        return false;
      }
    },
    [api],
  );

  const attachFiles = useCallback<RunControls['attachFiles']>(
    async (requestId, handles) => {
      const id = viewRef.current?.id;
      if (!id) return false;
      try {
        await api.attachFiles(id, requestId, handles);
        return true;
      } catch {
        return false;
      }
    },
    [api],
  );

  const stop = useCallback(async () => {
    const id = viewRef.current?.id;
    if (!id) return;
    setStopping(true);
    try {
      await api.cancel(id);
    } catch {
      /* 이미 끝났을 수 있다. 다음 조회가 실제 상태를 보여 준다. */
    } finally {
      setStopping(false);
    }
  }, [api]);

  const open = useCallback(
    (runId: string) => {
      commit(null);
      followRef.current = false;
      setAttached({ id: runId, live: false });
    },
    [commit],
  );

  const reset = useCallback(() => {
    commit(null);
    setAttached(null);
    setStartError(null);
    writeStored(scope, null);
  }, [commit, scope]);

  return useMemo(
    () => ({
      view,
      lost,
      unconfigured,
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
      loading: attached !== null && view === null,
    }),
    [
      view,
      lost,
      unconfigured,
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
      attached,
    ],
  );
}
