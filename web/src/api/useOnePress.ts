import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { newIdempotencyKey } from '../domain/idempotency';
import { REREAD_LIMIT_MS, within } from '../domain/within';
import { common, onePress } from '../messages';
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

/** 접수가 불확실해도 나중 요청의 거절 사유에 따라 화면의 기준은 갱신해야 한다. */
export function refusalCode(error: unknown) {
  if (!(error instanceof ApiError)) return undefined;
  return error.code === 'outcome_unknown' && error.cause instanceof ApiError
    ? error.cause.code
    : error.code;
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

/** 다시 보낸 요청이 정한 시간 안에 답하지 않았다. 곧바로 실패한 것과 달리 스스로 또 보내지 않는다. */
class Unanswered extends ApiError {
  constructor() {
    super('unreachable', common.serverUnreachable);
  }
}

/**
 * 다시 보낸 요청은 화면이 보냈든 사람이 다시 눌렀든 정한 시간(until)까지만 기다린다. 처음 요청이 접수되었는지 묻는 것이라 답이
 * 없으면 답을 잃은 것과 같고, 같은 번호로 또 보내도 일은 한 번만 만들어진다. 맨 처음 요청은 오래 걸리는 일일 수 있어
 * 끊지 않는다.
 */
async function answerOf<T>(until: number | null, submit: () => Promise<T>): Promise<T> {
  if (until === null) return submit();
  const left = Math.max(0, until - performance.now());
  const answer = await within(left, async () => ({ result: await submit() }));
  if (!answer) throw new Unanswered();
  return answer.result;
}

/** sent: 한 번이라도 보냈다. 그 뒤에 보내는 것은 모두 다시 보낸 것이다. */
type Intent = { input: string; key: string; sent?: boolean };
function sender(
  subject: string,
  current: { current: Intent | null },
  setChecking: (value: boolean) => void,
  mounted: () => boolean,
) {
  return async function send<T>(
    input: unknown,
    submit: (request: Press) => Promise<T>,
    // 번호로 읽은 접수만 결과를 정한다. null은 접수 없음, undefined는 확인할 수 없음이다.
    read?: (key: string) => Promise<NoInfer<T> | null | undefined>,
  ): Promise<T> {
    const value = signature(input);
    const last = current.current;
    const prior = last?.input === value ? last : null;
    const act = prior ?? { input: value, key: newIdempotencyKey() };
    current.current = act;
    const again = !!act.sent;
    act.sent = true;
    const delays = [1000, 3000, 6000];
    // 사람이 다시 눌렀으면 그 확인 전체가 한 번의 한도 안에 끝난다. 사이를 두고 다시 보내는 시간도 여기에 든다.
    const end = again ? performance.now() + REREAD_LIMIT_MS : null;
    try {
      if (again) setChecking(true);
      for (let attempt = 0; ; attempt++) {
        const until = end ?? (attempt ? performance.now() + REREAD_LIMIT_MS : null);
        try {
          const result = await answerOf(until, () =>
            submit({ key: act.key, retry: !!prior || attempt > 0 }),
          );
          if (current.current === act) current.current = null;
          return result;
        } catch (error) {
          if (!isUnknownOutcome(error)) {
            if (again || attempt > 0) {
              // 나중 요청의 거절은 첫 요청의 결과가 아니다. 같은 번호의 접수가 확인될 때까지 보관한다.
              const remaining = until === null ? REREAD_LIMIT_MS : until - performance.now();
              if (read && remaining > 0) {
                const saved = await within(remaining, () => read(act.key)).catch(() => undefined);
                if (saved !== undefined) {
                  if (current.current === act) current.current = null;
                  if (saved === null) throw error;
                  return saved;
                }
              }
              const reason = error instanceof Error ? error.message : common.serverUnreachable;
              const unknown = new ApiError(
                'outcome_unknown',
                onePress.refusedLater(subject, reason),
              );
              unknown.cause = error;
              throw unknown;
            }
            if (current.current === act) current.current = null;
            throw error;
          }
          const wait = delays[attempt];
          const over = end !== null && wait !== undefined && performance.now() + wait >= end;
          if (wait === undefined || over || error instanceof Unanswered)
            throw new ApiError('outcome_unknown', onePress.unknown(subject));
          setChecking(true);
          await new Promise((resolve) => setTimeout(resolve, wait));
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

export function creationRequests(refresh?: (path: string) => Promise<void>) {
  const pending = new Map<string, Intent>();
  return async function create<T>(
    subject: string,
    path: string,
    body: unknown,
    submit: (key: string) => Promise<T>,
    read?: (key: string) => Promise<NoInfer<T> | null | undefined>,
  ) {
    const scope = path + signature(body);
    const act = pending.get(scope) ?? { input: signature(body), key: newIdempotencyKey() };
    pending.set(scope, act);
    const current = { current: act as Intent | null };
    const tell = (checking: boolean) => {
      if (checking) notices.set(act, onePress.checking(subject));
      else notices.delete(act);
      for (const listener of listeners) listener();
    };
    try {
      return await sender(
        subject,
        current,
        tell,
        () => true,
      )(
        body,
        ({ key }) => submit(key),
        read ??
          (refresh
            ? async () => {
                await refresh(path);
                return undefined;
              }
            : undefined),
      );
    } finally {
      if (!current.current && pending.get(scope) === act) pending.delete(scope);
    }
  };
}
