import type { Query, QueryCache, QueryClient } from '@tanstack/react-query';

/**
 * 요청의 차례를 적는 장부. 조회 저장소마다 하나이고, 답을 넣고 꺼내는 길(cacheWrite)만 읽는다.
 */
export interface Kept {
  /** 남아 있는 답의 차례. 이보다 먼저 시작한 요청의 답으로 바꾸지 않는다 */
  from: number;
  /** 넣은 저장 요청 */
  by: number | null;
  /**
   * 답 속의 전체 집계(확인한 사진 수, 준비 상태)를 낸 요청이 시작한 차례. 사진 한 장만 고친 답은 from을 올려도 집계는 그대로일 수
   * 있어 따로 적는다 (V45).
   */
  totals: number;
}
export interface Book {
  kept: Map<string, Kept>;
  /** 가고 있거나 마지막으로 간 조회가 시작한 차례 */
  began: Map<string, number>;
  /** 지금 화면을 연 차례 */
  page: { path: string; at: number };
}
const books = new WeakMap<QueryCache, Book>();
let clock = 0;

/** 저장소를 만들자마자 부른다 (main.tsx). 그 뒤의 모든 조회가 언제 시작했는지 적는다. */
export function trackReads(cache: QueryCache): Book {
  const known = books.get(cache);
  if (known) return known;
  const book: Book = {
    kept: new Map(),
    began: new Map(),
    page: { path: '', at: 0 },
  };
  books.set(cache, book);
  cache.subscribe((event) => {
    if (event.type !== 'updated') return;
    const id = event.query.queryHash;
    const { action } = event;
    if (action.type === 'fetch') book.began.set(id, ++clock);
    else if (action.type === 'success') {
      const from = book.began.get(id);
      // 이 길이 넣은 값은 넣은 뒤에 차례를 적는다. 다른 데서 넣은 값(이 창에만 있는 것)은 차례가 없다.
      if (from === undefined || action.manual) book.kept.delete(id);
      else book.kept.set(id, { from, by: null, totals: from });
    }
  });
  return book;
}
export const bookOf = (qc: QueryClient) => trackReads(qc.getQueryCache());

/**
 * 가고 있던 조회를 조용히 끝내고 다시 시작하면 저장소는 시작을 알리지 않는다. 모든 조회의 기본값(queryDefaults)이 시작할
 * 때마다 이것을 부른다.
 */
export const noteFetch = (qc: QueryClient, query: Pick<Query, 'queryHash'>) =>
  void bookOf(qc).began.set(query.queryHash, ++clock);

/** 요청을 보내기 직전에 부른다. 답을 넣을 때 since로 돌려준다. */
export const beginRequest = () => ++clock;
