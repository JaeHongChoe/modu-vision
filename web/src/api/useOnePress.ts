import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { newIdempotencyKey } from '../domain/idempotency';
import { onePress } from '../messages';
import { ApiError } from './types';
import { isUnknownOutcome } from './unknownOutcome';

const files = new WeakMap<File, number>();
let serial = 0;

// Equal names and sizes do not mean equal bytes. A newly picked File is a new input.
function signature(input: unknown) {
  return JSON.stringify(input, (_, value: unknown) => {
    if (typeof File === 'undefined' || !(value instanceof File)) return value;
    if (!files.has(value)) files.set(value, ++serial);
    return files.get(value);
  });
}

export type Press = { key: string; retry: boolean };

/** shared: 같은 일의 단추가 화면의 다른 자리로 옮겨 가도 이어지는 요청. 없으면 이 단추만의 것이다. */
export function useOnePress(subject: string, shared?: { current: Intent | null }) {
  const own = useRef<Intent | null>(null);
  const current = shared ?? own;
  const [checking, setChecking] = useState(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const send = sender(subject, current, setChecking, () => !!shared || mounted.current);
  return {
    send,
    checking: checking ? onePress.checking(subject) : null,
  };
}

type Intent = { input: string; key: string };
function sender(
  subject: string,
  current: { current: Intent | null },
  setChecking: (value: boolean) => void,
  mounted: () => boolean,
) {
  return async function send<T>(
    input: unknown,
    submit: (request: Press) => Promise<T>,
  ): Promise<T> {
    const value = signature(input);
    const last = current.current;
    const prior = last?.input === value ? last : null;
    const act = prior ?? { input: value, key: newIdempotencyKey() };
    current.current = act;
    const delays = [1000, 3000, 6000];
    try {
      for (let attempt = 0; ; attempt++) {
        try {
          const result = await submit({ key: act.key, retry: !!prior || attempt > 0 });
          if (current.current === act) current.current = null;
          return result;
        } catch (error) {
          if (!isUnknownOutcome(error)) {
            if (current.current === act) current.current = null;
            throw error;
          }
          if (attempt === delays.length)
            throw new ApiError('outcome_unknown', onePress.unknown(subject));
          setChecking(true);
          await new Promise((resolve) => setTimeout(resolve, delays[attempt]));
          if (!mounted() || current.current !== act) throw error;
        }
      }
    } finally {
      setChecking(false);
    }
  };
}

// Some actions (including automatic label drafts) have no dedicated mutation hook.
// Scope their sender to the HTTP client, retaining only requests with no answer yet.
const notices = new Map<Intent, string>();
const listeners = new Set<() => void>();
function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
export function useCheckingAction() {
  return useSyncExternalStore(
    subscribe,
    () => notices.values().next().value,
    () => undefined,
  );
}

export function creationRequests() {
  const pending = new Map<string, Intent>();
  return async function create<T>(
    subject: string,
    path: string,
    body: unknown,
    submit: (key: string) => Promise<T>,
  ) {
    const scope = path + JSON.stringify(body);
    const act = pending.get(scope) ?? { input: signature(body), key: newIdempotencyKey() };
    pending.set(scope, act);
    const current = { current: act as Intent | null };
    const tell = (checking: boolean) => {
      if (checking) notices.set(act, onePress.checking(subject));
      else notices.delete(act);
      for (const listener of listeners) listener();
    };
    try {
      return await sender(subject, current, tell, () => true)(body, ({ key }) => submit(key));
    } finally {
      if (!current.current && pending.get(scope) === act) pending.delete(scope);
    }
  };
}
