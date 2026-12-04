/**
 * 사진 한 장의 되돌리기·다시 실행 이력. 값은 그 사진의 편집 상태 전체(예: 박스 목록)이며 바꾸지 않는 값으로 다룬다.
 * 박스 편집기와 읽을 영역 편집기가 같이 쓴다. 이력은 최대 HISTORY_LIMIT 단계까지 남긴다.
 */
export const HISTORY_LIMIT = 50;

export interface History<T> {
  past: T[];
  future: T[];
  /** 같은 종류의 연속 동작(예: 같은 박스를 화살표로 여러 번)을 한 단계로 묶는 표지 */
  group?: string;
  groupAt?: number;
}

export const emptyHistory = <T>(): History<T> => ({ past: [], future: [] });

/** 묶음으로 보는 간격. 이보다 오래 쉬었다가 같은 동작을 하면 새 단계가 된다. */
export const GROUP_MS = 1000;

/**
 * 바꾸기 전의 값을 이력에 남긴다. 다시 실행 목록은 비운다.
 * group이 직전과 같고 GROUP_MS 안이면 새 단계를 만들지 않는다(처음 값으로 한 번에 돌아간다).
 */
export function record<T>(h: History<T>, before: T, group?: string, now = Date.now()): History<T> {
  if (group && h.group === group && h.groupAt !== undefined && now - h.groupAt < GROUP_MS)
    return { ...h, future: [], groupAt: now };
  const past = [...h.past, before];
  return {
    past: past.length > HISTORY_LIMIT ? past.slice(past.length - HISTORY_LIMIT) : past,
    future: [],
    ...(group ? { group, groupAt: now } : {}),
  };
}

/** 되돌린다. 되돌릴 것이 없으면 null. */
export function undo<T>(h: History<T>, current: T): { history: History<T>; value: T } | null {
  if (h.past.length === 0) return null;
  const value = h.past[h.past.length - 1] as T;
  return { history: { past: h.past.slice(0, -1), future: [current, ...h.future] }, value };
}

/** 다시 실행한다. 다시 할 것이 없으면 null. */
export function redo<T>(h: History<T>, current: T): { history: History<T>; value: T } | null {
  if (h.future.length === 0) return null;
  const value = h.future[0] as T;
  return { history: { past: [...h.past, current], future: h.future.slice(1) }, value };
}
