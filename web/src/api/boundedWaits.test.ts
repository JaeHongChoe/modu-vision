import type * as React from 'react';
import type * as Query from '@tanstack/react-query';
import { MutationObserver, QueryClient, QueryObserver } from '@tanstack/react-query';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/** 훅을 한 번만 그린다. 요청과 다시 읽기는 제품의 훅과 실제 QueryClient를 지난다. */
const h = vi.hoisted(() => ({ qc: null as unknown, api: {} as Record<string, unknown> }));
vi.mock('react', async (load) => ({
  ...(await load<typeof React>()),
  useState: (first: unknown) => [first, () => undefined],
  useRef: (first: unknown) => ({ current: first }),
  useCallback: (call: unknown) => call,
  useMemo: (make: () => unknown) => make(),
  useEffect: () => undefined,
}));
vi.mock('@tanstack/react-query', async (load) => ({
  ...(await load<typeof Query>()),
  useQueryClient: () => h.qc,
  useQuery: ({ queryKey }: Query.QueryOptions) => ({
    data: (h.qc as QueryClient).getQueryData(queryKey!),
  }),
  useMutation: (options: Query.MutationObserverOptions) => ({
    error: null,
    isIdle: true,
    reset: () => undefined,
    mutateAsync: (v: void) => new MutationObserver(h.qc as QueryClient, options).mutate(v),
  }),
}));
vi.mock('./context', () => ({ useApi: () => h.api }));
const png = vi.hoisted(() => ({ read: vi.fn() }));
vi.mock('../components/maskImage', () => ({ decodeMask: png.read, maskSource: () => 'mask' }));

import {
  keys,
  useMovePhotos,
  usePhotoOutcome,
  useReloadInTime as reloadHook,
  useRemovePhotos,
  useSaveMask as maskHook,
  type MaskAttempt,
} from './hooks';
import {
  organizeKeys,
  useExcludePhotos,
  usePurgeExcluded,
  useRestorePhotos,
} from './organizeHooks';
import { ApiError, type Dataset } from './types';
import { REREAD_LIMIT_MS } from '../domain/within';
import { board, segmentation } from '../messages';
import { useMaskProposalHistory as historyHook } from '../screens/data/useMaskProposalHistory';

const lost = () => new ApiError('unreachable', '연결 끊김');
const never = () => new Promise<never>(() => undefined);
const almost = () => vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS - 1);
const soon = () => vi.advanceTimersByTimeAsync(1);
/** 보내기가 한도에 끝난 뒤의 읽기는 남은 시간(0)만 기다린다. 가짜 시계는 그것을 다음 1ms에 부른다. */
const resendOver = () => vi.advanceTimersByTimeAsync(2);

/** 지금까지의 결과를 볼 수 있는 약속 */
function watch<T>(work: Promise<T>) {
  const seen: { value?: T; error?: ApiError; ended: boolean } = { ended: false };
  work.then(
    (value) => Object.assign(seen, { value, ended: true }),
    (error: ApiError) => Object.assign(seen, { error, ended: true }),
  );
  return seen;
}

let qc: QueryClient;
beforeEach(() => {
  vi.useFakeTimers();
  h.qc = qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  h.api = {};
  png.read.mockReset();
});
afterEach(() => {
  qc.clear();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('사진 작업의 답을 잃은 뒤의 목록 읽기', () => {
  /** 화면에 있는 목록 두 개. 처음에는 읽혀 있고, 그 뒤의 읽기는 read가 정한다. */
  async function lists() {
    const at = { read: async (): Promise<unknown> => ({}) };
    for (const queryKey of [keys.dataset('p'), organizeKeys.excluded('p')])
      new QueryObserver(qc, { queryKey, queryFn: () => at.read() }).subscribe(() => undefined);
    await vi.advanceTimersByTimeAsync(0);
    return at;
  }
  const ids = { ids: ['a'], revisions: { a: 1 } };
  const actions = {
    move: ['movePhotos', () => useMovePhotos('p').mutateAsync({ ids: ['a'], target: 'l:양품' })],
    remove: ['removePhotos', () => useRemovePhotos('p').mutateAsync({ a: 1 })],
    exclude: ['exclude', () => useExcludePhotos('p').mutateAsync({ selection: ids, count: 1 })],
    restore: ['restore', () => useRestorePhotos('p').mutateAsync(ids)],
    purge: ['purgeExcluded', () => usePurgeExcluded('p').mutateAsync(ids)],
  } as const;
  const names = Object.keys(actions) as (keyof typeof actions)[];
  const answerWith = (method: string, work: () => Promise<unknown>) => {
    h.api = { [method]: work, organize: { [method]: work } };
  };

  it.each(names)(
    '%s: 목록도 답이 없으면 정한 시간 뒤에 확인하지 못했다고 끝나고, 다시 읽는 단추가 남는다',
    async (name) => {
      const [method, run] = actions[name];
      const page = await lists();
      answerWith(method, () => Promise.reject(lost()));
      page.read = never;
      const act = watch<unknown>(run());
      await almost();
      expect(act.ended).toBe(false);
      await soon();
      expect(act.error).toMatchObject({
        code: 'photo_outcome_unknown',
        message: board.outcomeUnknown[name],
      });
      const { outcome } = usePhotoOutcome('p');
      expect(outcome?.message).toBe(board.outcomeUnknown[name]);

      // 단추의 읽기도 같은 시간에 끝나 다시 누를 수 있고 안내는 남는다.
      const again = watch(usePhotoOutcome('p').reading.mutateAsync(outcome!));
      await almost();
      expect(again.ended).toBe(false);
      await soon();
      expect(again.error).toBeDefined();
      expect(usePhotoOutcome('p').outcome).toBe(outcome);

      page.read = async () => ({ fresh: true });
      const read = watch(usePhotoOutcome('p').reading.mutateAsync(outcome!));
      await soon();
      expect(read).toMatchObject({ ended: true });
      expect(read.error).toBeUndefined();
      expect(usePhotoOutcome('p').outcome).toBeNull();
    },
  );

  it.each(names)('%s: 목록을 읽지 못해도 실패했다고 말하지 않는다', async (name) => {
    const [method, run] = actions[name];
    const page = await lists();
    answerWith(method, () => Promise.reject(lost()));
    page.read = () => Promise.reject(lost());
    const act = watch<unknown>(run());
    await soon();
    expect(act.error).toMatchObject({ code: 'photo_outcome_unknown' });
  });

  it.each(names)('%s: 목록이 제때 오면 다시 읽었다고 말하고 안내는 남지 않는다', async (name) => {
    const [method, run] = actions[name];
    await lists();
    answerWith(method, () => Promise.reject(lost()));
    const act = watch<unknown>(run());
    await soon();
    expect(act.error).toMatchObject({ code: 'photo_list_refreshed', message: board.refreshed });
    expect(usePhotoOutcome('p').outcome).toBeNull();
  });

  it('저장은 되었고 그 뒤의 목록만 읽지 못했으면 저장된 것으로 말한다', async () => {
    await lists();
    const [method, run] = actions.move;
    answerWith(method, () => Promise.reject(new ApiError('photo_list_unread', board.listUnread)));
    const act = watch<unknown>(run());
    await soon();
    expect(act.error).toMatchObject({ code: 'photo_list_unread' });
    expect(usePhotoOutcome('p').outcome?.message).toBe(board.listUnread);
  });

  it.each(['exclude', 'restore', 'purge'] as const)(
    '%s: 저장된 뒤의 목록이 답하지 않아도 정한 시간 뒤에 단추가 풀린다',
    async (name) => {
      const [method, run] = actions[name];
      const page = await lists();
      answerWith(method, async () => ({}));
      page.read = never;
      const act = watch<unknown>(run());
      await almost();
      expect(act.ended).toBe(false);
      await soon();
      expect(act).toMatchObject({ ended: true, value: {} });
    },
  );

  it.each(names)('%s: 거절은 그대로 말하고, 목록을 기다리는 시간은 같다', async (name) => {
    const [method, run] = actions[name];
    const page = await lists();
    answerWith(method, () => Promise.reject(new ApiError('photo_not_found', '없는 사진')));
    page.read = never;
    const act = watch<unknown>(run());
    await almost();
    await soon();
    expect(act.error).toMatchObject({ code: 'photo_not_found' });
    expect(usePhotoOutcome('p').outcome).toBeNull();
  });
});

describe('마스크 저장의 답을 잃은 뒤의 읽기', () => {
  const raster = (n: number) => ({ width: 1, height: 1, data: new Uint8Array([n]) });
  const strokes = [{}] as MaskAttempt['edit']['strokes'];
  const attempt: MaskAttempt = {
    photoId: 'a',
    edit: { revision: 1, reviewed: false, base: 'current', strokes },
    drawing: { raster: raster(1), classes: ['긁힘'] },
  };
  const stored = {
    kind: 'segmentation',
    photos: [{ id: 'a' }],
    readiness: {},
    masks: {
      a: { revision: 2, reviewed: false, classes: ['긁힘'], maskUrl: '', width: 1, height: 1 },
    },
  } as unknown as Dataset;

  /** 저장의 답도 다시 읽은 답(목록, 또는 그 뒤의 PNG)도 오지 않은 마스크 */
  async function unread(step: '목록' | 'PNG', sent = attempt) {
    let answer!: (found: Dataset) => void;
    let decoded!: (found: unknown) => void;
    h.api = {
      saveMask: () => Promise.reject(lost()),
      getDataset: () =>
        step === 'PNG' ? Promise.resolve(stored) : new Promise((done) => (answer = done)),
    };
    png.read.mockImplementation(() => new Promise((done) => (decoded = done)));
    const late = vi.fn();
    const save = maskHook('p', late);
    qc.setQueryData(keys.dataset('p'), { kind: 'segmentation', masks: {} });
    const act = watch(save.mutateAsync(sent));
    await almost();
    expect(act.ended).toBe(false);
    await soon();
    expect(act.ended).toBe(true);
    return {
      act,
      late,
      save,
      come: async (pixel: number) => {
        if (step === '목록') answer(stored);
        await vi.advanceTimersByTimeAsync(0);
        decoded(raster(pixel));
        await vi.advanceTimersByTimeAsync(0);
      },
    };
  }

  it.each(['목록', 'PNG'] as const)(
    '%s이 답하지 않으면 정한 시간 뒤에 다시 저장할 수 있고, 늦은 답은 내 획일 때만 알린다',
    async (step) => {
      const mine = await unread(step);
      expect(mine.act.error).toMatchObject({ code: 'mask_unknown', message: segmentation.unknown });
      await mine.come(1);
      expect(mine.late).toHaveBeenCalledTimes(1);
      expect(mine.late.mock.calls[0]).toMatchObject([attempt, { mask: { revision: 2 } }]);
      // 받아들일지는 화면이 정한다. 그 전에는 목록이 그대로다.
      expect(qc.getQueryData(keys.dataset('p'))).toMatchObject({ masks: {} });
      await mine.save.keepLate('a', mine.late.mock.calls[0]![1]);
      expect(qc.getQueryData(keys.dataset('p'))).toMatchObject({ masks: { a: { revision: 2 } } });
    },
  );

  it('늦은 답이 다른 사람의 마스크이면 아무것도 바꾸지 않는다', async () => {
    const other = await unread('목록');
    await other.come(0);
    expect(other.late).not.toHaveBeenCalled();
    expect(qc.getQueryData(keys.dataset('p'))).toEqual({ kind: 'segmentation', masks: {} });
  });

  it('다시 저장이 거절된 뒤의 읽기도 같은 시간에 끝나고, 늦은 답에서 내 첫 저장을 알아본다', async () => {
    const first = await unread('목록');
    let answer!: (found: Dataset) => void;
    h.api.saveMask = () => Promise.reject(new ApiError('revision_conflict', '다른 편집자'));
    h.api.getDataset = () => new Promise((done) => (answer = done));
    const again = watch(first.save.mutateAsync(attempt));
    await almost();
    expect(again.ended).toBe(false);
    await soon();
    expect(again.error).toMatchObject({ code: 'mask_reload_failed' });
    png.read.mockResolvedValue(raster(1));
    answer(stored);
    await vi.advanceTimersByTimeAsync(0);
    expect(first.late).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['획', attempt],
    ['불량 없음', { ...attempt, edit: { ...attempt.edit, reviewed: true, strokes: [] } }],
    ['되돌리기', { ...attempt, drawing: undefined }],
  ] as const)(
    '%s의 답을 잃고 다시 보낸 저장도 정한 시간에 끝나고, 늦게 저장되었다고 답하면 그때 알린다',
    async (name, given) => {
      const sent = given as typeof attempt;
      const first = await unread('목록', sent);
      const put: ((saved: object) => void)[] = [];
      h.api.saveMask = () => new Promise((done) => put.push(done));
      h.api.getDataset = never;
      for (const n of [1, 2]) {
        const again = watch(first.save.mutateAsync(sent));
        await almost();
        expect(again.ended).toBe(false);
        await resendOver();
        expect(again.error).toMatchObject({ code: 'mask_unknown' });
        expect(put).toHaveLength(n);
      }
      expect(first.save.awaiting('a')).toBe(true);
      const saved = { mask: { revision: 2 }, readiness: {} };
      put[0]!(saved);
      await vi.advanceTimersByTimeAsync(0);
      if (name === '되돌리기') expect(first.late).not.toHaveBeenCalled();
      else expect(first.late.mock.calls).toEqual([[sent, saved]]);
    },
  );

  /** 획마다 한 픽셀. 서버의 마스크는 지금까지 저장한 획의 수다. */
  const drawn = (n: number): MaskAttempt => ({
    photoId: 'a',
    edit: { ...attempt.edit, strokes: many.slice(0, n) },
    drawing: { raster: raster(n), classes: many.map((_, i) => `종류 ${i}`) },
  });
  const many = [{}, {}, {}] as MaskAttempt['edit']['strokes'];
  const holding = (n: number, revision: number) => {
    const { classes } = drawn(n).drawing!;
    const mask = { revision, reviewed: false, classes, maskUrl: '', width: 1, height: 1 };
    h.api.getDataset = async () => ({ ...stored, masks: { a: mask } });
    png.read.mockResolvedValue(raster(n));
  };
  const full = new ApiError('disk_nearly_full', '공간 부족');
  /** 첫 획의 답과 그 뒤의 읽기를 잃었다. */
  async function lostFirst() {
    h.api = { saveMask: () => Promise.reject(lost()), getDataset: () => Promise.reject(lost()) };
    const save = maskHook('p', vi.fn());
    qc.setQueryData(keys.dataset('p'), { kind: 'segmentation', masks: {} });
    await expect(save.mutateAsync(drawn(1))).rejects.toMatchObject({ code: 'mask_unknown' });
    h.api.saveMask = () => Promise.reject(full);
    return save;
  }

  it('다시 보낸 저장만 거절되고 읽지 못했으면 앞의 저장은 모른다고 말한다', async () => {
    const save = await lostFirst();
    await expect(save.mutateAsync(drawn(1))).rejects.toMatchObject({
      code: 'mask_refused_unknown',
      message: segmentation.refusedUnknown('공간 부족'),
    });
    expect(await save.settle('a')).toBeNull();
    holding(1, 2);
    expect(await save.settle('a')).toMatchObject({
      is: 'stored',
      found: { mask: { revision: 2 } },
    });
  });

  it('다시 보낸 저장이 거절된 뒤 읽어 앞의 저장이 있으면 저장된 것이고, 없으면 거절된 까닭만 말한다', async () => {
    const save = await lostFirst();
    holding(0, 1);
    await expect(save.mutateAsync(drawn(1))).rejects.toBe(full);
    expect(await save.settle('a')).toEqual({ is: 'absent' });
    holding(1, 2);
    expect(await save.mutateAsync(drawn(1))).toMatchObject({ mask: { revision: 2 } });
  });

  it('앞의 획은 저장되었고 이어 그린 획만 거절되었으면 저장된 것과 함께 알린다', async () => {
    const save = await lostFirst();
    holding(1, 2);
    await expect(save.mutateAsync(drawn(2))).rejects.toMatchObject({
      code: 'mask_stored_before',
      message: segmentation.storedThenRefused('공간 부족'),
      attempt: drawn(1),
      found: { mask: { revision: 2 } },
    });
  });

  it('이어 붙인 저장의 답도 잃으면 그 전체를 기억해 다음 획을 다른 사람의 충돌로 보지 않는다', async () => {
    const save = await lostFirst();
    const puts: [number, number][] = [];
    const answers = [
      () => Promise.reject(new ApiError('revision_conflict', '')),
      () => Promise.reject(lost()),
      () => Promise.reject(new ApiError('revision_conflict', '')),
      async () => ({ mask: { revision: 4 }, readiness: {} }),
    ];
    h.api.saveMask = (_: string, __: string, body: MaskAttempt['edit']) => {
      puts.push([body.revision, body.strokes.length]);
      return answers.shift()!();
    };
    holding(1, 2);
    await expect(save.mutateAsync(drawn(2))).rejects.toMatchObject({ code: 'mask_unknown' });
    holding(2, 3);
    expect(await save.mutateAsync(drawn(3))).toMatchObject({ mask: { revision: 4 } });
    expect(puts).toEqual([
      [1, 2],
      [2, 1],
      [1, 3],
      [3, 1],
    ]);
  });

  it('답을 잃은 되돌리기도 서버의 마스크가 그 단계 그대로이면 저장된 것이다', async () => {
    const step = { ...drawn(1), edit: { ...drawn(1).edit, strokes: [], pngBase64: 'png' } };
    h.api = { saveMask: () => Promise.reject(lost()) };
    holding(1, 2);
    const save = maskHook('p', vi.fn());
    expect(await save.mutateAsync(step)).toMatchObject({ mask: { revision: 2 } });
    holding(2, 2);
    await expect(save.mutateAsync(step)).rejects.toMatchObject({ code: 'revision_conflict' });
  });

  it('되돌리기 위에 그린 획은 답을 잃은 되돌리기에 저절로 이어 붙이지 않는다', async () => {
    const step = { ...drawn(1), edit: { ...drawn(1).edit, strokes: [], pngBase64: 'png' } };
    h.api = { saveMask: () => Promise.reject(lost()), getDataset: () => Promise.reject(lost()) };
    const save = maskHook('p', vi.fn());
    await expect(save.mutateAsync(step)).rejects.toMatchObject({ code: 'mask_unknown' });
    const put = vi.fn(() => Promise.reject(new ApiError('revision_conflict', '')));
    h.api.saveMask = put;
    holding(1, 2);
    await expect(save.mutateAsync(drawn(2))).rejects.toMatchObject({
      code: 'mask_stored_before',
      message: segmentation.storedBefore,
    });
    expect(put).toHaveBeenCalledTimes(1);
  });

  it('다시 저장의 보내기와 그 뒤의 읽기는 합쳐 한 번의 한도다', async () => {
    const first = await unread('목록');
    h.api.saveMask = () =>
      new Promise((_, no) => setTimeout(() => no(lost()), REREAD_LIMIT_MS - 2000));
    h.api.getDataset = never;
    const again = watch(first.save.mutateAsync(attempt));
    await almost();
    expect(again.ended).toBe(false);
    await resendOver();
    expect(again.error).toMatchObject({ code: 'mask_unknown' });
  });

  it('다른 사진을 저장해도 답을 잃은 사진의 저장은 처음 보낸 것이 되지 않는다', async () => {
    const first = await unread('목록');
    h.api.saveMask = async () => ({ mask: { revision: 1 }, readiness: {} });
    await first.save.mutateAsync({ ...attempt, photoId: 'b' });
    h.api.saveMask = never;
    h.api.getDataset = never;
    const again = watch(first.save.mutateAsync(attempt));
    await almost();
    await resendOver();
    expect(again.error).toMatchObject({ code: 'mask_unknown' });
  });

  it('되돌리기처럼 획이 없는 저장은 다시 저장이 아니라 다시 불러오기를 권한다', async () => {
    const { act } = await unread('목록', { ...attempt, drawing: undefined });
    expect(act.error).toMatchObject({ code: 'mask_unknown', message: segmentation.unknownStep });
  });

  it('다시 불러오기도 같은 시간에 끝나고, 늦은 답은 목록에 넣지 않고 따로 준다', async () => {
    let answer!: (found: Dataset) => void;
    h.api = { getDataset: () => new Promise((done) => (answer = done)) };
    const late = vi.fn();
    const act = watch(reloadHook('p', late).mutateAsync('a'));
    await almost();
    expect(act.ended).toBe(false);
    await soon();
    expect(act.error).toMatchObject({ code: 'reload_unanswered' });
    answer(stored);
    await vi.advanceTimersByTimeAsync(0);
    expect(late).toHaveBeenCalledWith('a', stored);
    expect(qc.getQueryData(keys.dataset('p'))).toBeUndefined();
  });

  it('저장하기 전에 남기는 되돌리기 단계의 읽기가 답하지 않아도 정한 시간 뒤에 저장을 보낸다', async () => {
    vi.stubGlobal('fetch', never);
    const info = { maskUrl: '/mask', classes: [], reviewed: false, revision: 1 };
    const history = historyHook(
      'a',
      info as unknown as Parameters<typeof historyHook>[1],
      {} as Parameters<typeof historyHook>[2],
      () => undefined,
      () => undefined,
      () => undefined,
    );
    const act = watch(history.capture());
    await almost();
    expect(act.ended).toBe(false);
    await soon();
    expect(act).toMatchObject({ ended: true, value: null });
  });
});
