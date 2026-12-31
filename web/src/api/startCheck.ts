import { useSyncExternalStore } from 'react';

/**
 * 업그레이드 확인: 서버를 올린 뒤 이전 검사 기록을 다시 읽는 동안 그 프로젝트의 요청은
 * 503 upgrade_check_running으로 답한다. 어느 화면에서 받았든 머리글의 안내가 진행 정도를 보인다.
 */
export interface StartCheck {
  project: string;
  /** 집계 단계와 단위가 바뀌면 서버가 작성한 문장을 그대로 보인다. */
  recount?: string;
  done: number | null;
  total: number | null;
  /** 이 확인을 처음 알게 된 시각 (ms). 이보다 먼저 받은 "끝남" 응답은 쓰지 않는다. */
  at: number;
}

export const START_CHECK_CODE = 'upgrade_check_running';

let state: StartCheck | null = null;
const listeners = new Set<() => void>();

const count = (value: unknown): number | null =>
  typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 ? value : null;

function set(next: StartCheck | null) {
  state = next;
  listeners.forEach((listener) => listener());
}

/** /projects/{id}/… 요청이 받은 503 본문을 알린다. 프로젝트 밖의 요청(첫 화면 요약)은 본문이 프로젝트를 밝힌다. */
export function reportStartCheck(path: string, details: unknown) {
  const d = details && typeof details === 'object' ? (details as Record<string, unknown>) : {};
  const inPath = /^\/projects\/([^/?#]+)/.exec(path)?.[1];
  const named = typeof d.project === 'string' && d.project ? d.project : null;
  if (!inPath && !named) return;
  const recount = typeof d.recount === 'string' ? d.recount : undefined;
  const done = count(d.done);
  const total = count(d.total);
  const id = inPath ? decodeURIComponent(inPath) : (named as string);
  if (
    state?.project === id &&
    state.done === done &&
    state.total === total &&
    state.recount === recount
  )
    return;
  set({ project: id, done, total, recount, at: state?.project === id ? state.at : Date.now() });
}

export function updateStartCheck(done: number | null, total: number | null, recount?: string) {
  if (state && (state.done !== done || state.total !== total || state.recount !== recount))
    set({ ...state, done, total, recount });
}

export function clearStartCheck() {
  if (state) set(null);
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

/** 지금 알려진 업그레이드 확인 (없으면 null) */
export const currentStartCheck = (): StartCheck | null => state;

export const useStartCheck = (): StartCheck | null =>
  useSyncExternalStore(subscribe, currentStartCheck, () => null);
