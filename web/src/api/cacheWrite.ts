import {
  hashKey,
  notifyManager,
  useInfiniteQuery as useLibraryInfiniteQuery,
  useMutation as useQueryMutation,
  useQueries as useLibraryQueries,
  useQuery as useLibraryQuery,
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
import { useEffect, useRef, useState } from 'react';
import { beginRequest, bookOf } from './readOrder';

export { beginRequest } from './readOrder';

/**
 * 서버에서 받은 것을 조회 저장소에 넣고 꺼내는 하나뿐인 길. 모든 답은 그 답을 낸 요청이 언제 시작했는지와 함께 남는다:
 * 조회 도구가 읽은 답(useQuery), 그 밖에서 읽은 답(storeRead), 저장의 답(storeWrite), 일부만 고치는 함수까지.
 *
 * 1. 차례. 남아 있는 답이 더 나중에 시작한 요청의 것이면 바꾸지 않는다. 저장은 서버에 언제 적혔는지 모르므로 저장의 답은
 *    그것을 넣은 때의 답으로 치고, 저장이 끝나기 전에 시작한 읽기로는 바꾸지 않는다. 늦게 온 저장의 답도 늦은 답이다.
 *    넣지 않은 답은 버리고 다시 읽는다 (V25, V31, V35, V36).
 * 2. 일부만 고치는 함수도 같다. 서버가 그 일부에 번호를 매기면(사진의 저장 번호) 요청의 차례 대신 그 번호로 견준다(newer).
 *    서버가 순서를 정한 목록에 끼워 넣는 함수는 그 순서를 지킨다. 한 장의 답에 실려 온 전체 집계는 그 사진의 번호로 견줄 수
 *    없다: 언제나 요청의 차례로 정하고(totals), 넣지 않았거나 다른 답과 엇갈렸으면 다시 읽는다 (V45).
 * 3. 저장의 답을 넣기 전에 같은 키에서 아직 가고 있는 조회를 끝낸다. 그 조회는 저장 전의 상태를 담고도 저장의 답보다 늦게
 *    올 수 있다. 끝낸 조회가 있었으면 저장의 답을 넣은 뒤 다시 읽는다.
 * 4. 저장이 답을 주지 않아 다시 읽기만 하는 목록은, 저장 전에 받아 둔 답이 이미 틀린 답이다. voidAfterWrite가 그렇게 적고
 *    읽는 훅은 useWaitingQuery로 저장 뒤의 답이 올 때까지 읽는 중으로 보인다 (Y18).
 * 5. "없다"는 말은 화면을 연 뒤에 시작한 요청에서만 나온다. 열기 전에 시작한 요청의 빈 답은 새 답이 올 때까지 읽는 중이고,
 *    그 답은 연 뒤에 도착해도 연 뒤의 답이 아니다 (V43).
 *
 * cacheWrite.test.tsx가 이 밖에서 저장소에 값을 넣거나 react-query의 조회와 저장 훅을 바로 쓰는 파일을 찾아 실패한다.
 */

/** 지금 답을 처리하는 요청이 시작한 차례. 답을 처리하는 함수가 처음 기다리기 전까지만 안다. */
let answering: number | null = null;

type Put<T> = T | ((previous: T | undefined) => T | undefined);

function mark(
  qc: QueryClient,
  queryKey: QueryKey,
  from: number,
  by: number | null,
  totals = by ?? from,
) {
  bookOf(qc).kept.set(hashKey(queryKey), { from, by, totals });
}

/** 저장의 답을 넣는다. 돌려주는 값은 넣은 뒤의 값이고, 늦은 답이어서 넣지 않았으면 undefined다. */
export function storeWrite<T>(
  qc: QueryClient,
  queryKey: QueryKey,
  put: Put<T>,
  {
    since = answering,
    reread = true,
    newer,
    totals,
  }: {
    /**
     * 이 답을 낸 요청이 시작한 차례. useMutation의 처리 함수 안에서는 저절로 안다. 'now'는 물은 요청이 없는 것이다: 서버가
     * 스스로 보낸 진행 상태, 이 창에서 방금 정한 것. 모르면 넣고 나서 다시 읽는다.
     */
    since?: number | 'now' | null;
    /** 끝낸 조회를 다시 읽는가. 곧 다음 답이 오는 진행 상태만 끈다 */
    reread?: boolean;
    /** 일부만 고치는 함수: 남아 있는 그 일부가 서버의 번호로 보아 이 답보다 새 것인가. 있으면 요청의 차례 대신 이것으로 정한다 */
    newer?: (kept: T) => boolean;
    /** newer와 함께: 이 답에 실려 온 전체 집계를 넣는 함수. 번호와 관계없이 요청의 차례로 정한다 */
    totals?: (data: T) => T;
  } = {},
): T | undefined {
  const exact = { queryKey, exact: true } as const;
  const kept = bookOf(qc).kept.get(hashKey(queryKey));
  return notifyManager.batch(() => {
    if (newer) {
      const now = qc.getQueryData<T>(queryKey);
      if (now !== undefined && newer(now)) return undefined;
    } else if (typeof since === 'number' && kept && kept.from > since && kept.by !== since)
      return void qc.invalidateQueries(exact);
    const state = qc.getQueryState(queryKey);
    const cut = state !== undefined && state.fetchStatus !== 'idle';
    // 취소는 곧바로 앞의 상태로 되돌린다. 기다리면 그 사이에 다른 조회가 시작될 수 있으므로 이어서 넣는다.
    if (cut) void qc.cancelQueries(exact);
    const by = typeof since === 'number' ? since : null;
    // 언제 물었는지 모르는 집계는 넣지 않는다. 다른 답과 엇갈린 저장의 집계는 넣어도 그 저장이 빠졌을 수 있어 다시 읽는다.
    const counted = totals !== undefined && by !== null && by > (kept?.totals ?? 0);
    const crossed = totals !== undefined && (!counted || (kept?.from ?? 0) > by);
    const now = qc.setQueryData<T>(queryKey, (previous: T | undefined) => {
      const next =
        typeof put === 'function' ? (put as (old: T | undefined) => T | undefined)(previous) : put;
      return counted && next !== undefined ? totals(next) : next;
    }) as T | undefined;
    if (now !== undefined)
      mark(
        qc,
        queryKey,
        beginRequest(),
        by,
        newer && !counted ? (kept?.totals ?? 0) : (by ?? undefined),
      );
    if ((cut && reread) || (since === null && !newer) || crossed) void qc.invalidateQueries(exact);
    return now;
  });
}

/**
 * 이어 받은 뒤쪽을 붙인다. put은 이미 있는 줄을 바꾸지 않으므로 앞의 답을 대신하지 않고, 남아 있는 답의 차례도 그대로다.
 * 쪽에도 전체 집계가 실려 온다. 그 쪽(page)을 물은 뒤에 다른 답이 들어왔으면 latest가 거짓이고 집계는 넣지 않는다 (V45).
 */
export function extendRead<T>(
  qc: QueryClient,
  queryKey: QueryKey,
  page: QueryKey,
  put: (previous: T, latest: boolean) => T,
) {
  const book = bookOf(qc);
  const kept = book.kept.get(hashKey(queryKey));
  const from = book.kept.get(hashKey(page))?.from ?? 0;
  const latest = from > (kept?.from ?? 0);
  qc.setQueryData<T>(queryKey, (previous) => previous && put(previous, latest));
  if (kept) mark(qc, queryKey, kept.from, kept.by, latest ? from : kept.totals);
}

/**
 * 여러 키에 나뉜 줄을 서버가 매긴 번호로 견주어 고친다. put이 번호를 견준다. late인 읽기는 고치기 전의 줄을 담고 올 것이다.
 */
export function storeRows<T>(
  qc: QueryClient,
  filters: { queryKey: QueryKey; exact?: true },
  late: (query: Query) => boolean,
  put: (data: T) => T,
) {
  settleReads(qc, filters, late, () => {
    for (const { queryKey, state } of qc.getQueryCache().findAll(filters)) {
      const now = state.data as T | undefined;
      const next = now && put(now);
      if (next === now) continue;
      qc.setQueryData<T>(queryKey, next as never);
      mark(qc, queryKey, beginRequest(), null);
    }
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
 * 할 일을 세거나 "없다"고 말하는 목록을 읽는 하나뿐인 훅 (Y18, LG1, V43). 이 화면을 연 뒤에 시작한 요청이 읽었고 마지막 저장으로 무효가 되지 않은 답만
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
 * 조회 훅 밖에서 읽은 답(충돌 뒤 다시 읽기, 쪽 이어 받기)을 넣는다. 읽는 동안 저장의 답이나 더 나중에 시작한 읽기의 답이 들어왔으면
 * 넣지 않는다. 답 전체이면 다시 읽고, 일부를 얹는 함수이면 부른 쪽이 그 일부를 다시 읽는다 (undefined를 돌려준다).
 */
export function storeRead<T>(
  qc: QueryClient,
  queryKey: QueryKey,
  since: number,
  put: Put<T>,
): T | undefined {
  const { kept, began } = bookOf(qc);
  const id = hashKey(queryKey);
  const last = kept.get(id);
  if (last && last.from > since) {
    if (typeof put !== 'function') void qc.invalidateQueries({ queryKey, exact: true });
    return undefined;
  }
  const store = () => {
    const now = qc.setQueryData<T>(queryKey, put as never) as T | undefined;
    if (now !== undefined) mark(qc, queryKey, since, null);
    return now;
  };
  if (typeof put === 'function') return store();
  // 이 답보다 먼저 시작한 조회가 가고 있으면 끝내고, 넣은 뒤 다시 읽는다. 나중에 시작한 조회의 답은 이 답을 바꾼다.
  return settleReads(qc, { queryKey, exact: true }, () => !((began.get(id) ?? 0) > since), store);
}

/** 조회 훅 밖에서 물은 것을 읽지 못했다. 남아 있는 답과 그 차례는 그대로 둔다. */
export function storeFailure(query: Query, error: Error) {
  query.setState({ status: 'error', error, errorUpdatedAt: Date.now() });
}

/** 화면을 열었다 (App). 주소가 바뀔 때마다 새 화면이다. */
export function openPage(qc: QueryClient, path: string) {
  const { page } = bookOf(qc);
  if (page.path === path) return;
  page.path = path;
  page.at = beginRequest();
}

/** 아무것도 없다는 답: null, 빈 목록, 목록이 모두 빈 답, 센 수가 모두 0인 답 (V48) */
export function saysNothing(data: unknown): boolean {
  if (data === null) return true;
  if (Array.isArray(data)) return data.length === 0;
  if (typeof data !== 'object') return false;
  const { pages, ...rest } = data as Record<string, unknown>;
  if (Array.isArray(pages)) return pages.every(saysNothing);
  const lists = ['items', 'rows', 'photos', 'groups', 'unreadable']
    .map((name) => rest[name])
    .filter(Array.isArray);
  if (lists.length > 0) return lists.every((list) => list.length === 0);
  const counts = Object.values(rest).filter((one) => one !== undefined && one !== null);
  return (
    counts.some((one) => one === 0 || typeof one === 'object') &&
    counts.every((one) => one === 0 || (typeof one === 'object' && saysNothing(one)))
  );
}

interface Opened {
  id: string;
  /** 이 자리가 읽기 시작한 차례 */
  at: number;
  /** 이 자리가 있는 화면을 연 차례 */
  page: number;
}
type Shown = Pick<UseQueryResult, 'isFetchedAfterMount' | 'isPlaceholderData' | 'isError'>;
/**
 * 연 뒤에 도착했어도 열기 전에 시작한 요청의 답은 연 뒤의 답이 아니다. 언제 시작했는지 모르는 답(이 창에만 있는 값)은
 * 조회 도구의 말을 그대로 쓴다.
 */
function readBefore(qc: QueryClient, id: string, opened: Opened, result: Shown) {
  const from = bookOf(qc).kept.get(id)?.from;
  // 읽지 못한 것은 없다는 말이 아니다. 실패는 그 자리의 실패로 보인다.
  if (from === undefined || result.isPlaceholderData || result.isError)
    return { early: false, nothing: false };
  return {
    early: result.isFetchedAfterMount && from < opened.at,
    nothing: from < opened.page && saysNothing(qc.getQueryCache().get(id)?.state.data),
  };
}
function correct<R extends object>(result: R, { early, nothing }: ReturnType<typeof readBefore>) {
  if (!early && !nothing) return result;
  const { isFetching } = result as unknown as UseQueryResult;
  return {
    ...result,
    isFetchedAfterMount: false,
    ...(nothing && {
      keptNothing: true,
      data: undefined,
      isSuccess: false,
      status: 'pending',
      isPending: true,
      isLoading: isFetching,
    }),
  };
}
/**
 * 열기 전의 빈 답이라 읽는 중으로 바로잡은 결과인가. 한 목록을 여러 조회로 나누어 읽는 곳에서는 빈 부분 하나가 "없다"는 말이
 * 아니다: 다른 부분의 줄은 그대로 보이고, 모두 비었을 때만 새 답을 기다린다.
 */
export const keptNothing = (result: object) => 'keptNothing' in result;
const enabled = (result: { isEnabled?: boolean }) => result.isEnabled !== false;

/** 이 자리를 연 뒤의 답만 연 뒤의 답으로 보이고, 열기 전의 요청을 함께 기다렸으면 그 답 뒤에 한 번 더 읽는다. */
function useOpened<R extends object>(queryKey: QueryKey, result: R): R {
  const { isFetchedAfterMount, isPlaceholderData, isError, refetch } =
    result as unknown as UseQueryResult;
  const qc = useQueryClient();
  const id = hashKey(queryKey);
  const open = (page: number): Opened => ({ id, at: beginRequest(), page });
  const [opened, setOpened] = useState(() => open(bookOf(qc).page.at));
  if (opened.id !== id) setOpened(open(opened.page));
  const before =
    opened.id === id && enabled(result)
      ? readBefore(qc, id, opened, { isFetchedAfterMount, isPlaceholderData, isError })
      : { early: false, nothing: false };
  // 새 요청은 연 뒤에 시작하므로 되풀이하지 않는다. 조회 도구는 읽은 항목이 바뀔 때만 다시 그리므로 필요할 때만 읽는다.
  const again =
    (before.early || before.nothing) && !(result as unknown as UseQueryResult).isFetching;
  useEffect(() => {
    if (again) void refetch({ cancelRefetch: false });
  }, [again, refetch]);
  return correct(result, before);
}

/** react-query의 useQuery와 같다. 화면을 열기 전에 시작한 요청의 답을 연 뒤의 답으로 치지 않는다. */
export const useQuery = function useQuery(options: UseQueryOptions) {
  return useOpened(options.queryKey, useLibraryQuery(options));
} as typeof useLibraryQuery;

/** react-query의 useInfiniteQuery와 같다. 규칙은 useQuery와 같다. */
export const useInfiniteQuery = function useInfiniteQuery(
  options: Parameters<typeof useLibraryInfiniteQuery>[0],
) {
  return useOpened(options.queryKey, useLibraryInfiniteQuery(options));
} as typeof useLibraryInfiniteQuery;

/** react-query의 useQueries와 같다. 규칙은 useQuery와 같고, 묶는 함수(combine)도 바로잡은 결과를 받는다. */
export const useQueries = function useQueries(options: {
  queries: readonly { queryKey: QueryKey }[];
  combine?: (results: UseQueryResult[]) => unknown;
}) {
  const { queries, combine } = options;
  const qc = useQueryClient();
  const [opened] = useState(() => ({ id: '', at: beginRequest(), page: bookOf(qc).page.at }));
  const again = useRef<UseQueryResult[]>([]);
  const settle = (results: UseQueryResult[]) => {
    again.current = [];
    return results.map((result, at) => {
      if (!enabled(result)) return result;
      const before = readBefore(qc, hashKey(queries[at]!.queryKey), opened, result);
      if ((before.early || before.nothing) && !result.isFetching) again.current.push(result);
      return correct(result, before);
    });
  };
  const results = useLibraryQueries({
    ...options,
    ...(combine && { combine: (all: UseQueryResult[]) => combine(settle(all)) }),
  } as never) as unknown;
  const shown = combine ? results : settle(results as UseQueryResult[]);
  useEffect(() => {
    for (const { refetch } of again.current.splice(0)) void refetch({ cancelRefetch: false });
  });
  return shown;
} as unknown as typeof useLibraryQueries;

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
