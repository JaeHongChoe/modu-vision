import { useEffect, useMemo, useRef, useSyncExternalStore } from 'react';
import { focusManager, useQueryClient } from '@tanstack/react-query';
import { useQuery } from './cacheWrite';
import { place, shownAt, type WithdrawalBook } from '../domain/withdrawal';
import { useApi } from './context';
import { leaveStatus, readStatusNow, statusQuery, statusReads } from './statusReads';
import type { PassCopyIssues } from './generated';
import type { Api } from './types';
import { firstLists, followed, listsOf, remaining, withdrawalBook } from './withdrawalWarnings';

/** 보이는 탭이 프로젝트의 경고를 다시 읽는 간격. 사본의 이동과 수신 확인은 서버가 알려 주지 않는다. */
export const WITHDRAWAL_READ_MS = 30_000;

const useBook = <T>(book: WithdrawalBook, value: () => T) =>
  useSyncExternalStore(book.subscribe, value, value);

/**
 * 합격 폴더에 남아 있을 수 있는 사본의 수를 적는 알림이 묻는 곳. 말해도 되는지는 WithdrawalBook이 정한다.
 * inTitle: 화면 위의 틀이 그 수(또는 수를 모른다는 것)를 이미 말한다.
 */
export function usePassFolderCopies(api: Api, projectId: string) {
  const book = withdrawalBook(api);
  return {
    copies: useBook(book, () => book.inPassFolder(projectId)),
    inTitle: useBook(
      book,
      () =>
        book.copies(projectId) !== 0 &&
        shownAt(book.snapshot(), place.project(projectId)).sentences.length > 0,
    ),
    limit: useBook(book, () => book.listLimit(projectId)),
  };
}

/**
 * 알림이 그릴 사본의 목록: 첫 목록과 이어 읽은 목록, 남은 수. 책에 적힌 답이 지금 그리는 답과 다르면 곧 새 답을 그리므로, 그때까지
 * 앞 답의 남은 수와 다음 목록의 자리를 말하지 않는다.
 */
export function useCopyLists(api: Api, projectId: string, issues: PassCopyIssues) {
  const book = withdrawalBook(api);
  const held = useBook(book, () => listsOf(book, projectId));
  const relisting = useBook(book, () => book.sumsStale(projectId));
  const first = useMemo(() => firstLists(issues), [issues]);
  const same = held?.key === first.key;
  const lists = held && (same || held.replacing) ? held : first;
  const stale = relisting || !!lists.replacing || (held !== null && !same);
  return {
    stale,
    items: lists.rows,
    failedAt: lists.failed ? lists.readAt : undefined,
    next: stale ? null : lists.next,
    rest: remaining(lists, stale),
  };
}

/**
 * 현황을 새로 받으면 사람이 펼쳤던 범위까지만 차례로 다시 읽는다. 이미 읽은 자리라서
 * followed가 현재 목록의 끝에 붙이지 않는다. 새 범위를 다 받기 전에는 보이는 행을 바꾸지 않는다.
 */
export function useRefreshCopies(
  api: Api,
  project: string,
  issues: PassCopyIssues | null | undefined,
  updated: number,
) {
  const book = withdrawalBook(api);
  const stale = useBook(book, () => book.sumsStale(project));
  // 같은 첫 쪽이 더 빨리 다시 와도 진행 중인 뒷장 조회를 매번 처음으로 돌리지 않는다.
  const reading = useRef<ReturnType<typeof listsOf>>(null);
  useEffect(
    () => () => {
      reading.current = null;
    },
    [api, project],
  );
  useEffect(() => {
    if (!issues || book.sumsStale(project)) return;
    const prior = listsOf(book, project);
    const first = firstLists(issues);
    if (!prior || prior.key !== first.key || prior.rows.length <= first.rows.length) return;
    if (reading.current === prior) return;
    reading.current = prior;
    const refresh = async () => {
      let held = first;
      while (held.next !== null && held.rows.length < prior.rows.length) {
        let page: PassCopyIssues | null;
        try {
          page = await api.listPassCopies(project, held.next);
        } catch {
          if (reading.current === prior) book.refreshed(project, prior, 'failed');
          return;
        }
        if (reading.current !== prior || book.lists(project) !== prior) return;
        const joined = followed(held, page);
        if (!joined) return book.refreshed(project, prior, null);
        held = joined;
      }
      book.refreshed(project, prior, held);
    };
    void refresh().finally(() => {
      if (reading.current === prior) reading.current = null;
    });
  }, [api, book, project, issues, updated]);
  return stale;
}

/**
 * 프로젝트 전체의 경고(운영 현황의 답)를 읽는 한 곳. 프로젝트의 틀(ProjectWarnings)만 부르며, 다른 화면은 경고 때문에
 * 따로 읽거나 시계를 두지 않는다. 프로젝트의 화면(`page`)을 열 때, 탭이 다시 보일 때, 보이는 동안 마지막 요청을 보낸
 * 때부터 30초마다, 마지막 답의 사본 수를 믿을 수 없게 될 때 한 번 묻고, 가고 있는 요청을 기다리지 않는다. 답의 차례와
 * 자리는 statusReads.ts가 지키고, 답을 적어 두는 일은 withdrawalWarnings.ts가 한다.
 */
export function useWithdrawalStatus(projectId: string, page: string) {
  const api = useApi();
  const qc = useQueryClient();
  const query = useQuery({
    ...statusQuery(api, projectId),
    staleTime: WITHDRAWAL_READ_MS,
    refetchOnMount: 'always',
    // 다시 보일 때와 30초마다는 아래에서 새로 보낸다. 조회 도구는 가고 있던 요청에 합치고, 답이 온 뒤부터 시간을 센다.
    refetchOnWindowFocus: false,
  });
  // 화면을 연 때의 차례. 이 화면을 그리면서 이미 새로 보냈으면 한 번 더 보내지 않는다.
  const opened = useRef({ at: '', turn: 0 });
  const at = `${projectId} ${page}`;
  if (opened.current.at !== at) opened.current = { at, turn: statusReads(api, projectId).last };
  useEffect(() => {
    if (statusReads(api, projectId).last === opened.current.turn)
      void readStatusNow(api, qc, projectId);
  }, [api, qc, projectId, page]);
  // 다른 프로젝트로 옮기면 이 프로젝트의 느린 조회가 자리를 차지하지 않는다. 화면이 모두 내려간 뒤에 확인한다.
  useEffect(
    () => () => {
      window.setTimeout(() => leaveStatus(api, qc, projectId), 0);
    },
    [api, qc, projectId],
  );
  // 가려지기 전에 보낸 요청의 답은 다시 보인 뒤의 답이 아니다.
  useEffect(
    () =>
      focusManager.subscribe((visible) => {
        if (visible) void readStatusNow(api, qc, projectId);
      }),
    [api, projectId, qc],
  );
  // 마지막 답의 사본 수를 믿을 수 없게 된 때. 그 뒤에 보낸 요청이 이미 가고 있으면 한 번 더 보내지 않는다. 다시 물은 답도
  // 믿을 수 없으면 이 값이 그대로이므로 그다음은 시계가 묻는다.
  const book = withdrawalBook(api);
  const recount = () => book.recount(projectId);
  const newer = useSyncExternalStore(book.subscribe, recount, recount);
  useEffect(() => {
    if (newer && !statusReads(api, projectId).open.some((one) => one.began > newer))
      void readStatusNow(api, qc, projectId);
  }, [api, qc, projectId, newer]);
  useEffect(() => {
    let timer = 0;
    const wait = (ms: number) => {
      timer = window.setTimeout(tick, ms);
    };
    const tick = () => {
      // 다른 까닭으로 읽었으면 그때부터 30초를 센다.
      const left = statusReads(api, projectId).sentAt + WITHDRAWAL_READ_MS - performance.now();
      if (left > 0) return wait(left);
      if (focusManager.isFocused()) void readStatusNow(api, qc, projectId);
      wait(WITHDRAWAL_READ_MS);
    };
    wait(WITHDRAWAL_READ_MS);
    return () => window.clearTimeout(timer);
  }, [api, qc, projectId]);
  // 앞서 읽은 답은 간격보다 오래되지 않았을 때만 첫 답으로 삼는다.
  const waiting = !query.isError && (!query.data || (query.isStale && !query.isFetchedAfterMount));
  return { query, waiting };
}
