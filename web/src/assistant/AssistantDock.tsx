import { useCallback, useEffect, useRef, useState } from 'react';
import { useLocation, useMatch } from 'react-router-dom';
import { useCancelTraining } from '../api';
import { useQuery } from '@tanstack/react-query';
import { assistant as M } from '../messages';
import { AssistantPanel } from './AssistantPanel';
import { AssistantIcon } from '../components/icons';
import { providerKnown } from './ProviderNotice';
import { useAssistantApi } from './context';
import { DOCK_KEY, dockStartsOpen } from './dockStart';
import type { Where } from './sync';
import { pendingRequest } from './timeline';
import { isActive } from './types';
import { useAssistantRun } from './useAssistantRun';

/** 패널을 열었는지. 사용자가 정한 값은 기억한다. */
export function useDockOpen() {
  const [open, setOpenState] = useState(dockStartsOpen);
  const setOpen = useCallback((value: boolean) => {
    setOpenState(value);
    try {
      localStorage.setItem(DOCK_KEY, value ? '1' : '0');
    } catch {
      /* 무시 */
    }
  }, []);
  /** 화면을 보이려고 접는다. 사용자가 접은 것이 아니므로 큰 창의 선택을 바꾸지 않는다. */
  const stepAside = useCallback(() => setOpenState(false), []);
  return { open, setOpen, stepAside };
}

export type Attention = 'none' | 'running' | 'waiting';

export function whereOf(pathname: string): Where {
  const m = /^\/p\/[^/]+\/(data|train|result|operate)(?:\/|$)/.exec(pathname);
  return (m?.[1] as Where | undefined) ?? 'start';
}

/** 머리글의 도우미 버튼. 닫혀 있어도 확인이 필요한 항목이나 진행 중인 일이 있으면 알려 준다. */
export function AssistantToggle({
  open,
  onToggle,
  attention,
  compact = false,
}: {
  open: boolean;
  onToggle: () => void;
  attention: Attention;
  /**
   * 900px 이하에서 글자 없이 아이콘만 둔다. 도움말 단추가 있는 화면에서는 help.css가 1200px 이하에서 이미 글자를 숨기므로,
   * 이 값에 따라 글자가 달라지는 곳은 도움말 단추가 없는 사용 설명서뿐이다.
   */
  compact?: boolean;
}) {
  const label = open
    ? M.toggleClose
    : attention === 'waiting'
      ? M.toggleWaiting
      : attention === 'running'
        ? M.toggleRunning
        : M.toggleOpen;
  return (
    <button
      type="button"
      className={`btn assistant-toggle${open ? ' on' : ''}${compact ? ' compact' : ''}`}
      aria-expanded={open}
      aria-controls="assistant-panel"
      aria-label={label}
      title={label}
      onClick={onToggle}
    >
      <AssistantIcon />
      <span>{M.name}</span>
      {!open && attention !== 'none' && <i className={`dot ${attention}`} aria-hidden="true" />}
    </button>
  );
}

/**
 * 도우미 실행을 따라가는 일은 패널이 접혀 있어도 계속한다(서버에서도 계속된다).
 * 패널의 화면만 열었을 때 그린다.
 */
export function AssistantDock({
  open,
  onClose,
  onStepAside,
  onAttention,
  isAdmin,
}: {
  open: boolean;
  onClose: () => void;
  onStepAside: () => void;
  onAttention: (a: Attention) => void;
  isAdmin: boolean;
}) {
  const api = useAssistantApi();
  const match = useMatch('/p/:projectId/*');
  const project = match?.params.projectId;
  const { pathname, key } = useLocation();
  // 1366 px 이하에서는 패널과 막이 화면을 덮는다. 도우미의 연결로 다른 화면에 가면 접어서 그 화면을 보인다.
  // 막이 없는 큰 창과, 편집기 아래쪽 반 높이로 열린 때에는 그대로 둔다. 패널에서 이어 할 일이 있는 연결(data-keeps-panel)과
  // 보내지 않은 글이 있는 때에도 그대로 둔다: 접으면 그 글이 없어진다.
  const followed = useRef(false);
  const place = useRef(key);
  useEffect(() => {
    if (!open) return;
    const pressed = (event: MouseEvent) => {
      followed.current =
        event.target instanceof Element &&
        !!event.target.closest('[data-assistant-panel]') &&
        !event.target.closest('[data-keeps-panel]');
    };
    document.addEventListener('click', pressed, true);
    return () => document.removeEventListener('click', pressed, true);
  }, [open]);
  useEffect(() => {
    if (place.current === key) return;
    place.current = key;
    const covered = !!document.querySelector<HTMLElement>('.ap-scrim')?.offsetWidth;
    const unsent = [
      ...document.querySelectorAll<HTMLTextAreaElement | HTMLInputElement>(
        '[data-assistant-panel] :is(textarea, input[type="text"], input:not([type]))',
      ),
    ].some((field) => field.value.trim());
    if (followed.current && covered && !unsent) onStepAside();
    followed.current = false;
  }, [key, onStepAside]);
  // 누구나 읽을 수 있는 연결 상태로, 요청을 보내기 전에 도우미를 쓸 수 있는지 알린다.
  const status = useQuery({
    queryKey: ['assistant', 'status'],
    queryFn: () => api.status(),
    enabled: open,
    retry: false,
  });
  const connection = status.data?.connection;
  const run = useAssistantRun(project, connection);
  const unconfigured = status.isSuccess && !status.isFetching && status.data?.configured === false;

  const view = run.view;
  // 중지 요청도 패널을 접었다 다시 열어도 이어서 확인한다.
  const cancelTraining = useCancelTraining(view?.project ?? project ?? '');
  const attention: Attention = !view
    ? 'none'
    : !run.checkingRemoval && pendingRequest(view.timeline, view.state)
      ? 'waiting'
      : isActive(view.state)
        ? 'running'
        : 'none';
  useEffect(() => onAttention(attention), [attention, onAttention]);

  if (!open) return null;
  return (
    <AssistantPanel
      run={run}
      cancelTraining={cancelTraining}
      connection={connection}
      project={project}
      where={whereOf(pathname)}
      isAdmin={isAdmin}
      status={status}
      explainOnly={status.data?.provider === 'local' && status.data.toolCalling === false}
      providerBlocked={!status.isSuccess || status.isFetching || !providerKnown(status.data)}
      unconfigured={unconfigured}
      onClose={onClose}
    />
  );
}
