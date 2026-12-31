import { useSyncExternalStore } from 'react';

/**
 * 두 사람 확인에서 저장 중인 답. 불합격의 확인은 저장을 기다리지 않고 다음 사진을 열므로(S167) 화면이 바뀐 뒤에도 앞 사진의
 * 답이 저장되었는지 알아야 한다. 저장되었다는 말은 서버가 답한 뒤에만 한다. 창에만 두고 새로 고치면 잊는다.
 */
type State = 'sending' | 'stored' | 'refused';

let states: ReadonlyMap<string, State> = new Map();
const running = new Set<Promise<unknown>>();
const listeners = new Set<() => void>();
const set = (item: string, state: State) => {
  states = new Map(states).set(item, state);
  for (const tell of listeners) tell();
};
const subscribe = (tell: () => void) => {
  listeners.add(tell);
  return () => void listeners.delete(tell);
};

/** 답을 보내고, 서버가 답할 때까지 그 항목을 저장 중으로 둔다. */
export function sendAnswer<T>(item: string, request: Promise<T>): Promise<T> {
  set(item, 'sending');
  const done = request.then(
    (answer) => {
      set(item, 'stored');
      return answer;
    },
    (error: unknown) => {
      set(item, 'refused');
      throw error;
    },
  );
  const settled = done.catch(() => undefined).finally(() => running.delete(settled));
  running.add(settled);
  return done;
}

/** 저장 중인 답의 항목. 서버의 목록에는 아직 남아 있다. */
export const onWay = () =>
  [...states].flatMap(([item, state]) => (state === 'sending' ? item : []));

/** 보낸 답이 모두 저장되거나 거절될 때까지 기다린다. */
export const allAnswered = () => Promise.all([...running]);

/** 이 창에서 보낸 답의 지금 상태. 이 창에서 보내지 않은 답은 undefined */
export function useAnswerState(item: string | undefined): State | undefined {
  const all = useSyncExternalStore(
    subscribe,
    () => states,
    () => states,
  );
  return item === undefined ? undefined : all.get(item);
}
