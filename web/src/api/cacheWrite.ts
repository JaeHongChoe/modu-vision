import {
  hashKey,
  notifyManager,
  useMutation as useQueryMutation,
  useQuery,
  useQueryClient,
  type DefaultError,
  type Query,
  type QueryClient,
  type QueryKey,
  type UseMutationOptions,
  type UseMutationResult,
  type UseQueryOptions,
  type UseQueryResult,
} from '@tanstack/react-query';
import { useState } from 'react';

/**
 * 저장의 답을 조회 저장소에 넣는 하나뿐인 길. 규칙은 셋이다 (V25, V31).
 *
 * 1. 저장의 답을 넣기 전에 같은 키에서 아직 가고 있는 조회를 끝낸다. 그 조회는 저장 전의 상태를 담고도 저장의 답보다
 *    늦게 올 수 있다. 끝낸 조회가 있었으면 저장의 답을 넣은 뒤 다시 읽는다.
 * 2. 요청을 보낸 뒤에 다른 저장이 같은 키에 답을 넣었으면, 늦게 온 답 전체로 그것을 덮지 않고 다시 읽는다.
 *    일부만 고치는 함수는 지금 값 위에 얹으므로 그대로 넣는다.
 *
 * 3. 저장이 답을 주지 않아 다시 읽기만 하는 목록은, 저장 전에 받아 둔 답이 이미 틀린 답이다. voidAfterWrite가 그렇게 적고
 *    읽는 훅은 useWaitingQuery로 저장 뒤의 답이 올 때까지 읽는 중으로 보인다 (Y18).
 *
 * 저장하는 훅은 react-query의 useMutation 대신 여기의 것을 쓰고, 값은 storeWrite로만 넣는다. cacheWrite.test.ts가
 * 이 밖에서 setQueryData나 useMutation을 쓰는 파일을 찾아 실패한다.
 */
interface Stored {
  /** 넣은 차례 */
  at: number;
  /** 넣은 요청 */
  by: number | null;
}
const stored = new WeakMap<QueryClient, Map<string, Stored>>();
let clock = 0;
/** 지금 답을 처리하는 요청이 시작한 차례. 답을 처리하는 함수가 처음 기다리기 전까지만 안다. */
let answering: number | null = null;

const storesOf = (qc: QueryClient) => {
  const all = stored.get(qc) ?? new Map<string, Stored>();
  stored.set(qc, all);
  return all;
};

/** 요청을 보내기 직전에 부른다. 답을 넣을 때 since로 돌려준다. */
export const beginRequest = () => ++clock;

type Put<T> = T | ((previous: T | undefined) => T | undefined);

/** 저장의 답을 넣는다. 돌려주는 값은 넣은 뒤의 값이다. */
export function storeWrite<T>(
  qc: QueryClient,
  queryKey: QueryKey,
  put: Put<T>,
  {
    since = answering,
    reread = true,
  }: {
    /** 이 답을 낸 요청이 시작한 차례. useMutation의 처리 함수 안에서는 저절로 안다 */
    since?: number | null;
    /** 끝낸 조회를 다시 읽는가. 곧 다음 답이 오는 진행 상태만 끈다 */
    reread?: boolean;
  } = {},
): T | undefined {
  const exact = { queryKey, exact: true } as const;
  const id = hashKey(queryKey);
  const stores = storesOf(qc);
  const last = stores.get(id);
  return notifyManager.batch(() => {
    if (typeof put !== 'function' && since !== null && last && last.at > since && last.by !== since)
      return void qc.invalidateQueries(exact);
    const state = qc.getQueryState(queryKey);
    const cut = state !== undefined && state.fetchStatus !== 'idle';
    // 취소는 곧바로 앞의 상태로 되돌린다. 기다리면 그 사이에 다른 조회가 시작될 수 있으므로 이어서 넣는다.
    if (cut) void qc.cancelQueries(exact);
    const now = qc.setQueryData<T>(queryKey, put as never) as T | undefined;
    if (now !== undefined) stores.set(id, { at: ++clock, by: since });
    if (cut && reread) void qc.invalidateQueries(exact);
    return now;
  });
}

/**
 * 여러 키에 나뉜 줄을 고칠 때, 고치기 전의 줄을 담고 올 읽기를 끝내고 값을 넣은 뒤 다시 읽는다.
 * 넣는 일은 가운데에 둔다: 값을 넣으면 다시 읽어야 한다는 표시가 지워진다.
 */
export function settleReads<R = void>(
  qc: QueryClient,
  filters: { queryKey: QueryKey; exact?: true },
  late: (query: Query) => boolean,
  put?: () => R,
): R | undefined {
  return notifyManager.batch(() => {
    const going = qc
      .getQueryCache()
      .findAll(filters)
      .filter((query) => query.state.fetchStatus !== 'idle' && late(query))
      .map(({ queryKey }) => ({ queryKey, exact: true }) as const);
    for (const one of going) void qc.cancelQueries(one);
    const result = put?.();
    for (const one of going) void qc.invalidateQueries(one);
    return result;
  });
}

/**
 * 답을 넣지 않고 다시 읽기만 하는 저장(모델 지정, 삭제, 판정 기준) 뒤에 부른다. react-query는 값이 아직 없는 첫 조회가
 * 가고 있으면 그것을 함께 기다리므로, 저장 전에 시작한 첫 조회가 지난 상태로 남는다. 그 조회를 끝내고 새로 읽는다.
 */
export function rereadAfterWrite(qc: QueryClient, queryKey: QueryKey) {
  settleReads(qc, { queryKey }, ({ state }) => state.data === undefined);
  return qc.invalidateQueries({ queryKey });
}

interface Void {
  /** 무효가 된 답이 몇 번째로 들어온 것인가. 그 뒤에 들어온 답은 저장 뒤의 답이다 */
  at: number;
  /** 저장이 바꾼 것 */
  parts: Set<string>;
}
const voids = new WeakMap<Query, Void>();

/**
 * 저장이 받아 둔 답을 틀리게 만들었는데 새 답은 주지 않는 곳(검사 목록)에 부른다. 가고 있던 읽기는 모두 끝낸다: 그 답도 저장
 * 전의 것이다. part는 저장이 바꾼 것(검사 번호)이다.
 */
export function voidAfterWrite(qc: QueryClient, queryKey: QueryKey, part: string) {
  for (const query of qc.getQueryCache().findAll({ queryKey })) {
    if (query.state.data === undefined) continue;
    const at = query.state.dataUpdateCount;
    const last = voids.get(query);
    const parts = last?.at === at ? last.parts : new Set<string>();
    voids.set(query, { at, parts: parts.add(part) });
  }
  settleReads(qc, { queryKey }, () => true);
  return qc.invalidateQueries({ queryKey });
}

/**
 * 할 일을 세거나 "없다"고 말하는 목록을 읽는 하나뿐인 훅 (Y18, LG1). 이 화면을 연 뒤에 읽었고 마지막 저장으로 무효가 되지 않은 답만
 * 준다. 그 전에는 받아 둔 답이 있어도 읽는 중이다: 옛 장수도, "확인할 사진이 없다"도, 새 검사를 권하는 단추도 그 답에서 나오지 않는다.
 *
 * waitingRead.test.ts가 이런 목록의 열쇠를 이 훅 밖에서 읽는 파일을 찾아 실패한다.
 *
 * except: 부른 쪽이 목록에서 쓰지 않는 부분(검사 번호). 그 부분만 무효여도 답을 그대로 준다.
 */
export function useWaitingQuery<
  TQueryFnData = unknown,
  TError = DefaultError,
  TData = TQueryFnData,
  TQueryKey extends QueryKey = QueryKey,
>(
  options: UseQueryOptions<TQueryFnData, TError, TData, TQueryKey>,
  except?: string,
): UseQueryResult<TData, TError> {
  const result = useQuery(options);
  const client = useQueryClient();
  const id = hashKey(options.queryKey);
  const query = client.getQueryCache().find({ queryKey: options.queryKey, exact: true });
  const count = query?.state.dataUpdateCount ?? 0;
  // 연 뒤의 읽기가 실패만 했는지 알려고, 열 때까지 몇 번 읽은 답인지 적어 둔다.
  const [opened, setOpened] = useState({ id, count });
  if (opened.id !== id) setOpened({ id, count });
  const before = opened.id === id ? opened.count : count;
  // 다시 읽기가 시작되고 끝나는 때에도 다시 그려야 하므로 언제나 읽는다.
  const { isFetching, isFetchedAfterMount, isError, isPlaceholderData } = result;
  const gone = query && voids.get(query);
  const voided = gone?.at === count && [...(gone?.parts ?? [])].some((part) => part !== except);
  // 열 때 읽지 않도록 정한 저장소에서는 받아 둔 답이 지금의 답이다: 기다려도 새 답이 오지 않는다. 제품에는 그런 저장소가 없다.
  const reads = client.defaultQueryOptions(options).refetchOnMount !== false;
  const unread = (reads && !isFetchedAfterMount) || (isError && count <= before);
  if (isPlaceholderData || (!voided && !unread)) return result;
  return {
    ...result,
    data: undefined,
    isSuccess: false,
    ...(!isError && { status: 'pending', isPending: true, isLoading: isFetching }),
  } as UseQueryResult<TData, TError>;
}

/**
 * 조회 훅 밖에서 읽은 답(충돌 뒤 다시 읽기, 쪽 이어 받기)을 넣는다. 읽는 동안 저장의 답이 들어왔으면 넣지 않는다.
 * 답 전체이면 다시 읽고, 일부를 얹는 함수이면 부른 쪽이 그 일부를 다시 읽는다 (undefined를 돌려준다).
 */
export function storeRead<T>(
  qc: QueryClient,
  queryKey: QueryKey,
  since: number,
  put: Put<T>,
): T | undefined {
  const last = storesOf(qc).get(hashKey(queryKey));
  if (last && last.at > since) {
    if (typeof put !== 'function') void qc.invalidateQueries({ queryKey, exact: true });
    return undefined;
  }
  if (typeof put === 'function') return qc.setQueryData<T>(queryKey, put as never) as T | undefined;
  // 가고 있던 조회가 이 답보다 앞서 시작했는지 모른다. 끝내고, 넣은 뒤 다시 읽는다.
  return settleReads(
    qc,
    { queryKey, exact: true },
    () => true,
    () => qc.setQueryData<T>(queryKey, put as never) as T | undefined,
  );
}

/** 요청마다 하나인 문맥 객체로 시작한 차례를 찾는다. 다시 그리면 처리 함수는 바뀌어도 이 객체는 그대로다. */
const began = new WeakMap<object, number>();
const startOf = (context: object | undefined) => (context ? began.get(context) : undefined);
function during<R>(since: number | undefined, run: () => R): R {
  const outer = answering;
  answering = since ?? null;
  try {
    return run();
  } finally {
    answering = outer;
  }
}

/** react-query의 useMutation과 같다. 요청이 시작한 차례를 적어 두어 storeWrite가 늦게 온 답을 알아본다. */
export function useMutation<
  TData = unknown,
  TError = DefaultError,
  TVariables = void,
  TOnMutateResult = unknown,
>(
  options: UseMutationOptions<TData, TError, TVariables, TOnMutateResult>,
): UseMutationResult<TData, TError, TVariables, TOnMutateResult> {
  const { mutationFn, onSuccess, onError, onSettled } = options;
  return useQueryMutation({
    ...options,
    ...(mutationFn && {
      mutationFn: (variables, context) => {
        const at = beginRequest();
        // 문맥이 없으면(react-query를 흉내 낸 시험) 시작한 차례를 모르는 답으로 다룬다.
        if (context as object | undefined) began.set(context, at);
        return mutationFn(variables, context);
      },
    }),
    ...(onSuccess && {
      onSuccess: (...args) => during(startOf(args[3]), () => onSuccess(...args)),
    }),
    ...(onError && {
      onError: (...args) => during(startOf(args[3]), () => onError(...args)),
    }),
    ...(onSettled && {
      onSettled: (...args) => during(startOf(args[4]), () => onSettled(...args)),
    }),
  });
}
