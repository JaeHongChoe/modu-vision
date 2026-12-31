import { useLayoutEffect, useSyncExternalStore } from 'react';

/**
 * 운영 현황의 답 하나를 프로젝트의 틀(ProjectWarnings)과 화면이 함께 쓴다. 읽지 못했을 때 화면이 이미 말하고 다시 읽는
 * 단추를 두었으면 틀은 말하지 않는다. 조회 하나의 실패에 문장과 단추는 하나이다.
 */
const telling = new Map<string, number>();
const listeners = new Set<() => void>();

function change(projectId: string, by: number) {
  const count = (telling.get(projectId) ?? 0) + by;
  if (count > 0) telling.set(projectId, count);
  else telling.delete(projectId);
  listeners.forEach((listener) => listener());
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

/** 이 화면의 안내가 합격 취소의 경고까지 포함해 운영 현황을 읽지 못했다고 말하는 동안 `active`로 부른다. */
export function useTellsStatusFailure(projectId: string, active: boolean) {
  useLayoutEffect(() => {
    if (!active) return;
    change(projectId, 1);
    return () => change(projectId, -1);
  }, [projectId, active]);
}

/** 화면의 안내가 이미 말하고 있는가. */
export function useStatusFailureTold(projectId: string) {
  const read = () => telling.has(projectId);
  return useSyncExternalStore(subscribe, read, read);
}
