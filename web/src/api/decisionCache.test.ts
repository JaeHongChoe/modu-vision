import { type InfiniteData, QueryClient, QueryObserver } from '@tanstack/react-query';
import { describe, expect, it, vi } from 'vitest';
import {
  patchInspectionRows,
  settleDecision,
  shareInspectionData,
  shareInspectionHistory,
  shareInspectionRows,
} from './hooks';
import type { InspectionRow, InspectionRowPage } from './inspection';

const row = (id: number, over: Partial<InspectionRow> = {}): InspectionRow => ({
  id,
  name: `${id}.png`,
  verdict: 'REVIEW',
  decision: null,
  reviewer: null,
  reviewedAt: null,
  decisionRevision: 0,
  ...over,
});

describe('새로 읽은 종류별 수', () => {
  it('읽지 못한 번호와 __proto__를 포함한 검사 목록은 각각 바뀔 때만 교체한다', () => {
    const read = (count = 2) => ({
      items: [{ counts: { ['__proto__']: count } }],
      unreadable: ['one'],
    });
    const before = read();
    expect(shareInspectionHistory(before, read())).toBe(before);
    const changed = shareInspectionHistory(before, read(3)) as typeof before;
    expect(changed.items).not.toBe(before.items);
    expect(changed.items[0]!.counts['__proto__']).toBe(3);
    expect(changed.unreadable).toBe(before.unreadable);
    const other = shareInspectionHistory(before, { ...read(), unreadable: [] }) as typeof before;
    expect(other.items).toBe(before.items);
  });

  it.each([false, true])('진행 중 갱신해도 모든 종류를 센다 (목록 %s)', (list) => {
    const qc = new QueryClient({
      defaultOptions: { queries: { structuralSharing: shareInspectionData } },
    });
    const key = ['inspection'];
    const run = (counts: Record<string, number>) => (list ? [{ counts }] : { counts });
    qc.setQueryData(key, run({}));
    const next = run({ ['__proto__']: 6, ['constructor']: 6 });
    qc.setQueryData(key, next);
    expect(qc.getQueryData(key)).toStrictEqual(next);
    qc.setQueryData(key, run({ ['constructor']: 12 }));
    expect(qc.getQueryData(key)).toStrictEqual(run({ ['constructor']: 12 }));
  });
});

describe('확정 한 건의 목록 갱신', () => {
  it.each([true, false])(
    '되돌린 뒤 다시 읽은 오늘 요약을 예약 갱신이 덮지 않는다 (응답 대기 %s)',
    async (slow) => {
      vi.useFakeTimers();
      const qc = new QueryClient();
      const queryKey = ['home'];
      qc.setQueryData(queryKey, [3]);
      let finish!: () => void;
      const secondPage = new Promise<void>((resolve) => {
        finish = resolve;
      });
      const read = vi.fn(async () => {
        await secondPage;
        return [1, 0];
      });
      read.mockRejectedValueOnce(new Error('연결 끊김'));
      const home = new QueryObserver(qc, {
        queryKey,
        queryFn: read,
        retry: false,
        staleTime: Infinity,
      });
      const unsubscribe = home.subscribe(() => undefined);
      try {
        settleDecision(qc, 'p', 'a', row(1));
        expect((await home.refetch()).isError).toBe(true);
        const retry = home.refetch();
        if (!slow) {
          finish();
          await retry;
        }
        await vi.advanceTimersByTimeAsync(1600);
        expect(read).toHaveBeenCalledTimes(2);
        finish();
        await retry;
        expect(home.getCurrentResult()).toMatchObject({
          data: [1, 0],
          isSuccess: true,
          isFetching: false,
        });
      } finally {
        finish();
        unsubscribe();
        qc.clear();
        vi.useRealTimers();
      }
    },
  );

  it('확정 전에 시작한 오늘 요약은 두 번째 쪽을 기다리고 있어도 새로 읽는다', async () => {
    vi.useFakeTimers();
    const qc = new QueryClient();
    let finish!: () => void;
    let first!: AbortSignal;
    const oldPage = new Promise<void>((resolve) => {
      finish = resolve;
    });
    const home = new QueryObserver(qc, {
      queryKey: ['home'],
      queryFn: async ({ signal }) => {
        if (!first) {
          first = signal;
          await oldPage;
          return [2, 1];
        }
        return [1, 1];
      },
    });
    const unsubscribe = home.subscribe(() => undefined);
    try {
      settleDecision(qc, 'p', 'a', row(1, { decision: 'NG' }));
      await vi.advanceTimersByTimeAsync(1600);
      expect(first.aborted).toBe(true);
      expect(home.getCurrentResult().data).toEqual([1, 1]);
      finish();
      await vi.advanceTimersByTimeAsync(1);
      expect(home.getCurrentResult().data).toEqual([1, 1]);
    } finally {
      finish();
      unsubscribe();
      qc.clear();
      vi.useRealTimers();
    }
  });

  it('연속 확정 때는 검사별로 마지막 요약을 읽고 거절과 되돌리기는 바로 읽는다', () => {
    vi.useFakeTimers();
    try {
      const qc = new QueryClient();
      const request = vi.spyOn(qc, 'invalidateQueries');
      const summaries = () =>
        request.mock.calls.flatMap(([filters]) =>
          filters?.queryKey?.[0] === 'inspection' && filters.refetchType !== 'none'
            ? [filters.queryKey[2]]
            : [],
        );
      const key = ['inspection', 'p', 'a'];
      qc.setQueryData(key, { reviewCount: 220 });
      const first = row(1, { decision: 'NG', decisionRevision: 1 });
      settleDecision(qc, 'p', 'b', first);
      // 확정 보호 때문에 연속 확정은 0.4초 + 사진 그리기 간격으로 온다: 그래도 요약은 마지막 뒤 한 번만 읽는다
      for (let i = 1; i <= 105; i++) {
        settleDecision(qc, 'p', 'a', { ...first, id: i });
        vi.advanceTimersByTime(600);
      }
      expect(qc.getQueryState(key)?.isInvalidated).toBe(true);
      expect(summaries()).toEqual(['b']);
      vi.advanceTimersByTime(1000);
      expect(summaries()).toEqual(['b', 'a']);
      settleDecision(qc, 'p', 'a', first);
      settleDecision(qc, 'p', 'a', row(1));
      settleDecision(qc, 'p', 'b', undefined);
      expect(summaries()).toEqual(['b', 'a', 'a', 'b']);
      expect(request).toHaveBeenCalledWith({ queryKey: ['inspectionRows', 'p', 'b'] });
      vi.advanceTimersByTime(1600);
      expect(summaries()).toEqual(['b', 'a', 'a', 'b']);
      expect(request).toHaveBeenCalledWith({ queryKey: ['home'] });
    } finally {
      vi.useRealTimers();
    }
  });

  it('서버가 돌려준 행으로 같은 번호만 바꾸고, 목록을 다시 읽지 않는다', () => {
    const qc = new QueryClient();
    const key = ['inspectionRows', 'p', 'r', { order: 'defect' }];
    const pages: InfiniteData<InspectionRowPage> = {
      pages: [
        { items: [row(1), row(2)], nextCursor: 2 },
        { items: [row(3)], nextCursor: null },
      ],
      pageParams: [undefined, 2],
    };
    qc.setQueryData(key, pages);
    const other = ['inspectionRows', 'p', 'other'];
    qc.setQueryData(other, pages);

    const decided = row(3, { decision: 'NG', decisionRevision: 1, reviewer: 'x' });
    patchInspectionRows(qc, 'p', 'r', decided);

    const after = qc.getQueryData<InfiniteData<InspectionRowPage>>(key);
    expect(after?.pages[1]?.items[0]).toEqual(decided);
    expect(after?.pages[0]).toBe(pages.pages[0]);
    expect(qc.getQueryState(key)?.isInvalidated).toBe(false);
    // 다른 검사의 목록은 그대로다
    expect(qc.getQueryData(other)).toBe(pages);
  });

  it('늦은 응답으로 다른 창에서 정정한 판정이나 되돌린 기록을 덮지 않는다', () => {
    const qc = new QueryClient();
    const key = ['inspectionRows', 'p', 'r'];
    const items = [
      row(3, { decision: 'NG', decisionRevision: 3 }),
      row(4, { decisionRevision: 2 }),
    ];
    qc.setQueryData<InspectionRowPage>(key, { items, nextCursor: null });
    for (const id of [3, 4])
      patchInspectionRows(qc, 'p', 'r', row(id, { decision: 'OK', decisionRevision: 1 }));
    expect(qc.getQueryData<InspectionRowPage>(key)?.items).toEqual(items);
  });

  it('같은 쪽에서 두 사진이 바뀌면 최신 기록만 한꺼번에 반영합니다', () => {
    const qc = new QueryClient();
    const key = ['inspectionRows', 'p', 'r', 'claimed', 3];
    qc.setQueryData<InspectionRowPage>(key, { items: [row(3), row(4), row(5)], nextCursor: null });
    const updated = row(3, { decision: 'NG', decisionRevision: 2 });
    const undone = row(4, { decisionRevision: 3 });
    patchInspectionRows(qc, 'p', 'r', [
      updated,
      undone,
      row(4, { decision: 'OK', decisionRevision: 2 }),
    ]);
    expect(qc.getQueryData<InspectionRowPage>(key)?.items).toEqual([updated, undone, row(5)]);
  });

  it('이어 읽기가 늦게 도착해도 이미 확정하거나 되돌린 사진을 예전 순서에 놓지 않는다', () => {
    const key = ['inspectionRows', 'p', 'r'];
    const qc = new QueryClient({
      defaultOptions: { queries: { structuralSharing: shareInspectionRows } },
    });
    const first = {
      items: [row(1), row(2, { decision: 'NG', decisionRevision: 1 }), row(3), row(4)],
      nextCursor: 4,
    };
    qc.setQueryData(key, { pages: [first], pageParams: [0] });
    const decided = row(1, { decision: 'OK', decisionRevision: 1 });
    const restored = row(2, { decisionRevision: 2 });
    patchInspectionRows(qc, 'p', 'r', decided);
    patchInspectionRows(qc, 'p', 'r', restored);
    const next = { items: [row(5)], nextCursor: null };
    const newer = row(3, { decision: 'NG', decisionRevision: 1 });
    const late = {
      pages: [{ ...first, items: [newer, first.items[1], first.items[0]] }, next],
      pageParams: [0, 4],
    };
    qc.setQueryData(key, late);
    expect(qc.getQueryData(key)).toEqual({
      pages: [{ items: [newer, restored, decided], nextCursor: 4 }, next],
      pageParams: [0, 4],
    });
    expect(late.pages[0]?.items[2]?.decision).toBeNull();
  });

  it('목록에 없는 번호면 캐시를 바꾸지 않는다', () => {
    const qc = new QueryClient();
    const key = ['inspectionRows', 'p', 'r'];
    const pages: InfiniteData<InspectionRowPage> = {
      pages: [{ items: [row(1)], nextCursor: null }],
      pageParams: [undefined],
    };
    qc.setQueryData(key, pages);
    patchInspectionRows(qc, 'p', 'r', row(9, { decision: 'OK' }));
    expect(qc.getQueryData(key)).toBe(pages);
  });

  it('한 쪽만 읽은 목록(맡은 사진 한 장)도 같은 번호를 바꾸고, 오류 없이 지나간다', () => {
    const qc = new QueryClient();
    const key = ['inspectionRows', 'p', 'r', 'claimed', 3];
    qc.setQueryData<InspectionRowPage>(key, { items: [row(3)], nextCursor: null });
    const decided = row(3, { decision: 'NG', decisionRevision: 1 });
    expect(() => patchInspectionRows(qc, 'p', 'r', decided)).not.toThrow();
    expect(qc.getQueryData<InspectionRowPage>(key)?.items[0]).toEqual(decided);
  });
});
