import { useEffect, useRef, useSyncExternalStore } from 'react';
import type { QueueItem } from '../../api/projectAccess';

/**
 * 두 사람 확인에서 저장하지 못한 답의 사진. 첫 확인의 저장하지 못한 판정(inspection/unsaved.ts, S439)과 같은 규칙이다:
 * 답이 저장되거나 그 사진을 다시 열어 지금 상태를 볼 때까지 이름을 남긴다. 답한 뒤에는 오늘로 돌아가므로 화면이 아니라
 * 창에 두고, 새로 고치면 잊는다. 다시 보내지는 않는다.
 */
export interface UnsavedAnswer {
  /** 누른 계정. 같은 창에서 다른 사람이 로그인하면 보이지 않는다. */
  who: string;
  projectId: string;
  run: string;
  photo: number;
  item: QueueItem;
  /** 이 항목은 더 답할 수 없다: 판정이 바뀌었거나 맡기가 끝났다 */
  closed: boolean;
  /** 저장하지 못한 것이 아니라, 답을 받지 못해 저장되었는지 모른다 */
  unknown?: boolean;
  at: number;
}

let kept: readonly UnsavedAnswer[] = [];
const listeners = new Set<() => void>();
const set = (next: readonly UnsavedAnswer[]) => {
  kept = next;
  for (const tell of listeners) tell();
};
const subscribe = (tell: () => void) => {
  listeners.add(tell);
  return () => void listeners.delete(tell);
};
type Place = Pick<UnsavedAnswer, 'who' | 'projectId' | 'run' | 'photo'>;
const same = (a: Place, b: Place) =>
  a.who === b.who && a.projectId === b.projectId && a.run === b.run && a.photo === b.photo;

/** 앞서 답을 잃은 사진이면, 나중에 보낸 답이 거절되어도 앞의 것은 모르는 채로 남는다. */
export const keepUnsaved = (answer: Omit<UnsavedAnswer, 'at'>) => {
  const unknown = answer.unknown || kept.some((one) => same(one, answer) && one.unknown);
  const others = kept.filter((one) => !same(one, answer));
  set([...others, { ...answer, ...(unknown ? { unknown } : {}), at: performance.now() }]);
};

/** before를 주면 그 전에 저장하지 못한 것만 뺀다. */
export const dropUnsaved = (place: Place, before = Infinity) => {
  const next = kept.filter((one) => !same(one, place) || one.at >= before);
  if (next.length !== kept.length) set(next);
};

export function useUnsavedAnswers(who: string): UnsavedAnswer[] {
  const all = useSyncExternalStore(
    subscribe,
    () => kept,
    () => kept,
  );
  return all.filter((one) => one.who === who);
}

/** 사진이 화면에 나와 볼 수 있게 되었다(shown): 이번에 열기 전에 저장하지 못한 답이면 그 뒤의 상태를 본 것이다. */
export function useAnswerSeen(place: Place | null, shown: boolean) {
  const key = place && JSON.stringify([place.who, place.projectId, place.run, place.photo]);
  const opened = useRef({ key, at: performance.now() });
  if (opened.current.key !== key) opened.current = { key, at: performance.now() };
  useEffect(() => {
    if (!key || !shown) return;
    const [account, projectId, run, photo] = JSON.parse(key) as [string, string, string, number];
    dropUnsaved({ who: account, projectId, run, photo }, opened.current.at);
  }, [key, shown]);
}
