import { useCallback, useEffect, useState } from 'react';
import { useLocation, useMatch } from 'react-router-dom';
import { useCancelTraining } from '../api';
import { useQuery } from '@tanstack/react-query';
import { assistant as M } from '../messages';
import { AssistantPanel } from './AssistantPanel';
import { AssistantIcon } from '../components/icons';
import { providerKnown } from './ProviderNotice';
import { useAssistantApi } from './context';
import type { Where } from './sync';
import { pendingRequest } from './timeline';
import { isActive } from './types';
import { useAssistantRun } from './useAssistantRun';

const KEY = 'mv-assistant-open';
/** 이 너비 이상이면 처음부터 열어 둔다. 그보다 좁으면 닫아 두고, 열면 화면 위에 겹쳐 뜬다. */
const WIDE = 1360;
/** 이 너비보다 좁으면 패널이 본문 위에 막과 함께 겹친다. 저장한 열림 상태를 따르지 않고 늘 닫힌 채 연다. */
const OVERLAY = 1180;

function initial(): boolean {
  if (typeof window !== 'undefined' && window.innerWidth < OVERLAY) return false;
  try {
    const v = localStorage.getItem(KEY);
    if (v === '1') return true;
    if (v === '0') return false;
  } catch {
    /* 저장소를 못 쓰면 너비로 정한다 */
  }
  return typeof window !== 'undefined' && window.innerWidth >= WIDE;
}

/** 패널을 열었는지. 사용자가 정한 값은 기억한다. */
export function useDockOpen() {
  const [open, setOpenState] = useState(initial);
  const setOpen = useCallback((value: boolean) => {
    setOpenState(value);
    try {
      localStorage.setItem(KEY, value ? '1' : '0');
    } catch {
      /* 무시 */
    }
  }, []);
  return { open, setOpen };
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
  /** 첫 화면에서는 글자 없이 아이콘만 둔다 (새 검사의 시작 단추와 겨루지 않게). */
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
      {!compact && <span>{M.name}</span>}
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
  onAttention,
  isAdmin,
}: {
  open: boolean;
  onClose: () => void;
  onAttention: (a: Attention) => void;
  isAdmin: boolean;
}) {
  const api = useAssistantApi();
  const match = useMatch('/p/:projectId/*');
  const project = match?.params.projectId;
  const { pathname } = useLocation();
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
