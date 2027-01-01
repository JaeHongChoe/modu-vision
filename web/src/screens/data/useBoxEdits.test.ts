import type * as React from 'react';
import type * as Query from '@tanstack/react-query';
import { MutationObserver, QueryClient } from '@tanstack/react-query';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/**
 * 화면 없이 훅을 돌린다. 칸마다 상태·ref·효과를 순서대로 두고, 상태나 사진 목록이 바뀌면 다시 그린 뒤 의존값이 바뀐
 * 효과를 부른다. 저장과 다시 읽기는 제품의 훅(api/hooks.ts)과 실제 QueryClient를 그대로 지난다.
 */
const h = vi.hoisted(() => ({
  slots: [] as { value?: unknown; deps?: readonly unknown[]; undo?: unknown }[],
  at: 0,
  effects: [] as (() => void)[],
  redraw: () => {},
  qc: null as unknown,
  api: null as unknown,
}));
vi.mock('react', async (load) => {
  const slot = () => (h.slots[h.at++] ??= {});
  const same = (a?: readonly unknown[], b?: readonly unknown[]) =>
    !!a && !!b && a.length === b.length && a.every((v, i) => Object.is(v, b[i]));
  const state = (first: unknown) => {
    const s = slot();
    if (!('value' in s)) s.value = typeof first === 'function' ? first() : first;
    return s;
  };
  const memo = (make: () => unknown, deps?: readonly unknown[]) => {
    const s = slot();
    if (!same(s.deps, deps)) Object.assign(s, { value: make(), deps });
    return s.value;
  };
  return {
    ...(await load<typeof React>()),
    useState: (first: unknown) => {
      const s = state(first);
      const set = (next: unknown) => {
        s.value = typeof next === 'function' ? next(s.value) : next;
        h.redraw();
      };
      return [s.value, set];
    },
    useReducer: (reduce: (v: unknown, a?: unknown) => unknown, first: unknown) => {
      const s = state(first);
      const send = (action?: unknown) => {
        s.value = reduce(s.value, action);
        h.redraw();
      };
      return [s.value, send];
    },
    useRef: (first: unknown) => state({ current: first }).value,
    useMemo: memo,
    useCallback: (call: unknown, deps: readonly unknown[]) => memo(() => call, deps),
    useEffect: (run: () => unknown, deps?: readonly unknown[]) => {
      const s = slot();
      if (same(s.deps, deps)) return;
      s.deps = deps;
      h.effects.push(() => {
        if (typeof s.undo === 'function') s.undo();
        s.undo = run();
      });
    },
  };
});
vi.mock('@tanstack/react-query', async (load) => ({
  ...(await load<typeof Query>()),
  useQueryClient: () => h.qc,
  useMutation: (options: Query.MutationObserverOptions) => ({
    mutateAsync: (v: void) => new MutationObserver(h.qc as QueryClient, options).mutate(v),
  }),
}));
vi.mock('../../api/context', () => ({ useApi: () => h.api }));
vi.mock('../TeamSession', () => ({ useAccount: () => null }));

import {
  ApiError,
  keys,
  useReloadInTime as reloadHook,
  type Annotation,
  type Box,
  type DetectionDataset,
} from '../../api';
import { REREAD_LIMIT_MS } from '../../domain/within';
import { detection as M } from '../../messages';
import { saveState as S } from '../../messages.editor';
import { SAVE_DELAY_MS, useBoxEdits as hook } from './useBoxEdits';

const box = (id: string, x: number): Box => ({ id, cls: '긁힘', x, y: 10, w: 20, h: 20 });
const mine = [box('mine', 10)];
const others = [box('other', 50)];
const lost = () => new ApiError('unreachable', '연결 끊김');
const FULL = '공간 부족';

/** 사진 두 장(a, b)이 있는 서버. 리비전이 다르면 저장을 거절한다. */
function site() {
  const photos = ['a', 'b'].map((id) => ({
    id,
    file: `${id}.png`,
    url: '',
    original: { url: '', width: 240, height: 160 },
  }));
  const server = {
    saved: {
      a: { reviewed: false, revision: 0, boxes: [] },
      b: { reviewed: false, revision: 0, boxes: [] },
    } as Record<string, Annotation>,
    /** 받은 저장 요청의 사진과 리비전 */
    puts: [] as string[],
    /** 서버가 받아들인 저장의 수 */
    writes: 0,
    /** 다음 저장들이 겪을 일. 비면 그대로 저장한다. */
    fate: [] as (
      | 'lost'
      | 'arrived, answer lost'
      | 'invalid_box'
      | 'full'
      | Promise<void>
      /** 붙잡혀 있다가 저장하고, 저장되었다고 답한다 */
      | { answeredAfter: Promise<void> }
    )[],
    /** 읽기를 붙잡는다. 답의 내용은 요청한 때의 것이다. */
    holding: false,
    held: [] as (() => void)[],
    readFails: false,
  };
  const snapshot = (): DetectionDataset => ({
    kind: 'detection',
    photos,
    classes: ['긁힘'],
    annotations: structuredClone(server.saved),
  });
  const api = {
    async saveAnnotation(_: string, photo: { id: string }, sent: Annotation) {
      server.puts.push(`${photo.id}${sent.revision}`);
      const fate = server.fate.shift();
      if (fate === 'lost') throw lost();
      if (fate === 'full') throw new ApiError('disk_nearly_full', FULL);
      if (fate === 'invalid_box') throw new ApiError('invalid_box', '종류를 확인하십시오.');
      if (fate instanceof Promise) await fate;
      const answers = typeof fate === 'object' && 'answeredAfter' in fate;
      if (answers) await fate.answeredAfter;
      if (server.saved[photo.id]!.revision !== sent.revision)
        throw new ApiError('revision_conflict', '다른 편집자');
      const annotation = structuredClone({ ...sent, revision: sent.revision! + 1 });
      server.saved[photo.id] = annotation;
      server.writes++;
      if (fate && !answers) throw lost();
      return { annotation: structuredClone(annotation) };
    },
    async getDataset() {
      const answer = snapshot();
      if (server.readFails) throw lost();
      if (server.holding) await new Promise<void>((go) => server.held.push(go));
      return answer;
    },
  };
  return { server, api, snapshot };
}

function open() {
  const { server, api, snapshot } = site();
  const qc = new QueryClient();
  const key = keys.dataset('p');
  qc.setQueryData(key, snapshot());
  h.slots = [];
  h.effects = [];
  h.qc = qc;
  h.api = api;
  let edits!: ReturnType<typeof hook>;
  let reload!: ReturnType<typeof reloadHook>;
  const draw = () => {
    h.at = 0;
    edits = hook({
      projectId: 'p',
      dataset: qc.getQueryData<DetectionDataset>(key)!,
      stripDirection: true,
      say: () => {},
    });
    reload = reloadHook('p', edits.readLate);
    for (const run of h.effects.splice(0)) run();
  };
  let asked = false;
  h.redraw = () => {
    if (asked) return;
    asked = true;
    queueMicrotask(() => {
      asked = false;
      draw();
    });
  };
  qc.getQueryCache().subscribe(() => h.redraw());
  draw();
  return {
    server,
    get edits() {
      return edits;
    },
    status: (id = 'a') => edits.statusFor(id),
    onScreen: (id = 'a') => qc.getQueryData<DetectionDataset>(key)!.annotations[id],
    /** 화면의 `다시 불러오기` (DetectionEditor의 onRetry) */
    reload: async () => {
      await reload.mutateAsync('a');
      edits.clearError('a');
      await soon();
    },
    release: async () => {
      server.holding = false;
      for (const go of server.held.splice(0)) go();
      await soon();
    },
  };
}
type Page = ReturnType<typeof open>;

const soon = () => vi.advanceTimersByTimeAsync(0);
const limit = () => vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS);

/** 박스를 그려 저장을 보냈고, 그 답을 잃은 뒤의 읽기가 붙잡혀 있다. */
async function drawn(fate: Page['server']['fate'][number]) {
  const page = open();
  page.server.fate = [fate];
  page.server.holding = true;
  page.edits.change('a', mine);
  await vi.advanceTimersByTimeAsync(SAVE_DELAY_MS);
  expect(page.status().kind).toBe('saving');
  expect(page.server.puts).toEqual(['a0']);
  return page;
}
const unconfirmed = { kind: 'error', photoId: 'a', message: S.unknown, code: 'unreachable' };
/** 저장하지 못한 때와 같은 상태: 변경이 남고, 저장도 확인도 되지 않았다. */
function unsaved(page: Page) {
  expect(page.edits.hasChanges('a')).toBe(true);
  expect(page.edits.boxesOf('a')).toEqual(mine);
  expect(page.edits.reviewedOf('a')).toBe(false);
  expect(page.edits.conflicted('a')).toBe(false);
}
function savedOnce(page: Page) {
  expect(page.status()).toMatchObject({ kind: 'saved', revision: 1 });
  expect(page.edits.hasChanges('a')).toBe(false);
  expect(page.edits.boxesOf('a')).toEqual(mine);
  expect(page.server.saved.a).toMatchObject({ revision: 1, boxes: mine });
  expect(page.server.writes).toBe(1);
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal('window', new EventTarget());
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('저장의 답을 잃은 뒤의 읽기', () => {
  it('답이 없으면 정한 시간에 저장하지 못한 상태가 되고 스스로 다시 보내지 않는다', async () => {
    expect(REREAD_LIMIT_MS).toBeLessThan(10_000);
    const page = await drawn('lost');
    await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS - 1);
    expect(page.status().kind).toBe('saving');
    await vi.advanceTimersByTimeAsync(1);
    expect(page.status()).toMatchObject(unconfirmed);
    unsaved(page);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(page.server.puts).toEqual(['a0']);
  });

  it('불량 없음도 확인으로 세지 않는다', async () => {
    const page = open();
    page.server.fate = ['lost'];
    page.server.holding = true;
    const done = page.edits.confirm('a', 'none');
    await limit();
    expect(await done).toBe(false);
    expect(page.status()).toMatchObject(unconfirmed);
    expect(page.edits.reviewedOf('a')).toBe(false);
    expect(await page.edits.flush('a')).toBe(true);
    expect(page.server.puts).toEqual(['a0', 'a0']);
    expect(page.server.saved.a).toMatchObject({ reviewed: true, revision: 1 });
  });

  it('읽지 못해도 같은 상태다', async () => {
    const page = open();
    page.server.fate = ['lost'];
    page.server.readFails = true;
    page.edits.change('a', mine);
    await vi.advanceTimersByTimeAsync(SAVE_DELAY_MS);
    expect(page.status()).toMatchObject(unconfirmed);
    unsaved(page);
  });

  it('제때 읽어 저장되지 않은 것을 알면 전처럼 서버에 닿지 못한 까닭을 말한다', async () => {
    const page = await drawn('lost');
    await page.release();
    expect(page.status()).toMatchObject({ kind: 'error', message: '연결 끊김' });
    unsaved(page);
  });

  it('(a) 답이 끝내 없고 다시 저장이 저장된다', async () => {
    const page = await drawn('lost');
    await limit();
    expect(await page.edits.flush('a')).toBe(true);
    await soon();
    expect(page.server.puts).toEqual(['a0', 'a0']);
    savedOnce(page);
  });

  it('(b1) 첫 저장이 닿아 다시 저장이 거절되면 한 번 저장된 것으로 끝난다', async () => {
    const page = await drawn('arrived, answer lost');
    await limit();
    expect(page.status()).toMatchObject(unconfirmed);
    page.server.holding = false; // 첫 읽기는 끝내 답이 없다. 거절된 뒤의 읽기는 답한다.
    expect(await page.edits.flush('a')).toBe(true);
    await soon();
    expect(page.server.puts).toEqual(['a0', 'a0']);
    savedOnce(page);
  });

  /** 첫 저장이 닿았고, 다시 저장이 거절된 뒤의 읽기도 답이 없다. */
  async function refusedUnread(edit = mine) {
    const page = await drawn('arrived, answer lost');
    await limit();
    if (edit !== mine) page.edits.change('a', edit);
    const retry = page.edits.flush('a');
    await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS - 1);
    expect(page.status().kind).toBe('saving');
    await vi.advanceTimersByTimeAsync(1);
    expect(await retry).toBe(false);
    expect(page.status()).toMatchObject({
      code: 'annotation_reload_failed',
      message: M.reloadFailed,
    });
    expect(page.edits.boxesOf('a')).toEqual(edit);
    expect(page.edits.hasChanges('a')).toBe(true);
    expect(page.server.puts).toEqual(['a0', 'a0']);
    return page;
  }

  it('(b2) 거절된 뒤의 읽기도 답이 없으면 같은 시간에 다시 불러오기가 나오고, 늦은 답이 저장을 보인다', async () => {
    const page = await refusedUnread();
    await page.release();
    savedOnce(page);
    expect(page.server.puts).toEqual(['a0', 'a0']);
  });

  it('(b2) 다시 불러오기가 읽으면 한 번 저장된 것으로 끝난다', async () => {
    const page = await refusedUnread();
    page.server.holding = false;
    await page.reload();
    savedOnce(page);
    expect(page.server.puts).toEqual(['a0', 'a0']);
  });

  it('다시 불러오기도 답이 없으면 같은 시간에 끝나 다시 누를 수 있고, 문장은 남으며, 늦은 답이 저장을 보인다', async () => {
    const page = await refusedUnread();
    const failed = page.status();
    let ended = false;
    const again = page.reload().catch(() => (ended = true));
    await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS - 1);
    expect(ended).toBe(false);
    await vi.advanceTimersByTimeAsync(1);
    await again;
    expect(ended).toBe(true);
    expect(page.status()).toEqual(failed);
    unsaved(page);

    // 앞의 두 읽기는 끝내 답이 없다. 단추가 시작한 읽기만 늦게 답한다.
    page.server.held.at(-1)!();
    await soon();
    savedOnce(page);
  });

  it.each(['늦은 답', '다시 불러오기'])(
    '(b2) 그 사이에 더 고쳤어도 내 첫 저장을 충돌로 보지 않고 이어서 저장한다 (%s)',
    async (how) => {
      const more = [...mine, box('more', 60)];
      const page = await refusedUnread(more);
      if (how === '늦은 답') await page.release();
      else {
        page.server.holding = false;
        await page.reload();
      }
      await soon();
      expect(page.status()).toMatchObject({ kind: 'saved', revision: 2 });
      expect(page.edits.boxesOf('a')).toEqual(more);
      expect(page.server.saved.a).toMatchObject({ revision: 2, boxes: more });
      expect(page.server.puts).toEqual(['a0', 'a0', 'a1']);
    },
  );

  it('(c) 다시 저장하기 전에 늦은 답이 첫 저장을 보이면 저장됨이 된다', async () => {
    const page = await drawn('arrived, answer lost');
    await limit();
    expect(page.status()).toMatchObject(unconfirmed);
    await page.release();
    savedOnce(page);
    await vi.advanceTimersByTimeAsync(60_000);
    expect(page.server.puts).toEqual(['a0']);
  });

  it.each(['lost', 'arrived, answer lost'] as const)(
    '(d) 다시 저장하는 중에 온 늦은 답은 끼어들지 않는다 (첫 저장: %s)',
    async (first) => {
      const page = await drawn(first);
      await limit();
      let answer!: () => void;
      page.server.fate = [new Promise<void>((go) => (answer = go))];
      const retry = page.edits.flush('a');
      await page.release();
      expect(page.status().kind).toBe('saving');
      expect(page.onScreen()).toMatchObject({ revision: 0, boxes: [] });
      answer();
      expect(await retry).toBe(true);
      await soon();
      expect(page.server.puts).toEqual(['a0', 'a0']);
      savedOnce(page);
    },
  );

  it('다시 저장한 뒤에 온 저장 전의 답은 두 사진의 저장을 덮지 않는다', async () => {
    const page = await drawn('lost');
    await limit();
    await page.edits.flush('a');
    page.edits.change('b', others);
    await vi.advanceTimersByTimeAsync(SAVE_DELAY_MS);
    await page.release();
    expect(page.onScreen('a')).toMatchObject({ revision: 1, boxes: mine });
    expect(page.onScreen('b')).toMatchObject({ revision: 1, boxes: others });
    expect(page.server.puts).toEqual(['a0', 'a0', 'b0']);
  });

  it('늦은 답이 첫 저장을 보여도 그 사이에 저장한 다른 사진은 그대로다', async () => {
    const page = await drawn('arrived, answer lost');
    await limit();
    page.edits.change('b', others);
    await vi.advanceTimersByTimeAsync(SAVE_DELAY_MS);
    await page.release();
    expect(page.status('a')).toMatchObject({ kind: 'saved', revision: 1 });
    expect(page.onScreen('b')).toMatchObject({ revision: 1, boxes: others });
    expect(page.server.puts).toEqual(['a0', 'b0']);
  });

  it('늦은 답에 다른 사람의 박스가 있으면 그대로 두고, 다시 저장할 때 충돌로 알린다', async () => {
    const page = open();
    page.server.fate = ['lost'];
    page.server.holding = true;
    page.server.saved.a = { reviewed: true, revision: 1, boxes: others };
    page.edits.change('a', mine);
    await vi.advanceTimersByTimeAsync(SAVE_DELAY_MS);
    await limit();
    await page.release();
    expect(page.status()).toMatchObject(unconfirmed);
    unsaved(page);
    expect(await page.edits.flush('a')).toBe(false);
    await soon();
    expect(page.status()).toMatchObject({ code: 'revision_conflict', message: M.conflict });
    expect(page.edits.boxesOf('a')).toEqual(others);
    expect(page.server.writes).toBe(0);
  });
});

it('종류를 거절한 뒤의 읽기도 같은 시간만 기다리고, 늦은 답은 아무것도 바꾸지 않는다', async () => {
  const page = await drawn('invalid_box');
  await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS - 1);
  expect(page.status().kind).toBe('saving');
  await vi.advanceTimersByTimeAsync(1);
  const refused = { kind: 'error', photoId: 'a', code: 'invalid_box' };
  expect(page.status()).toMatchObject({ ...refused, message: '종류를 확인하십시오.' });
  unsaved(page);
  await page.release();
  expect(page.status()).toMatchObject(refused);
  unsaved(page);
  expect(page.server.puts).toEqual(['a0']);
  expect(await page.edits.flush('a')).toBe(true);
  await soon();
  savedOnce(page);
});

describe('답을 잃은 뒤 다시 보낸 저장', () => {
  /** 답을 잃었고, 다시 저장한 요청의 답은 go를 부를 때까지 오지 않는다. */
  async function resent(none = false) {
    const page = open();
    let go!: () => void;
    const answer = new Promise<void>((done) => (go = done));
    page.server.fate = ['lost', { answeredAfter: answer }];
    page.server.holding = true;
    if (none) void page.edits.confirm('a', 'none');
    else {
      page.edits.change('a', mine);
      await vi.advanceTimersByTimeAsync(SAVE_DELAY_MS);
    }
    await limit();
    expect(page.status()).toMatchObject({ ...unconfirmed, unconfirmed: true });
    expect(page.edits.unconfirmed).toBe(true);
    void page.edits.flush('a');
    await vi.advanceTimersByTimeAsync(REREAD_LIMIT_MS - 1);
    expect(page.status().kind).toBe('saving');
    expect(page.server.puts).toEqual(['a0', 'a0']);
    // 보내기가 한도에 끝난 뒤의 읽기는 남은 시간(0)만 기다린다. 가짜 시계는 그것을 다음 1ms에 부른다.
    await vi.advanceTimersByTimeAsync(2);
    return { page, go };
  }

  it.each([false, true])(
    '정한 시간에 끝나 다시 확인하지 못했다고 말하고, 또 누를 수 있다 (불량 없음: %s)',
    async (none) => {
      const { page } = await resent(none);
      expect(page.status()).toMatchObject({ ...unconfirmed, unconfirmed: true });
      expect(page.edits.reviewedOf('a')).toBe(false);
      void page.edits.flush('a');
      await limit();
      expect(page.server.puts).toEqual(['a0', 'a0', 'a0']);
      expect(page.edits.boxesOf('a')).toEqual(none ? [] : mine);
    },
  );

  it('늦게 저장되었다고 답하면 저장됨이 되고, 그 사이의 변경과 되돌리기는 남는다', async () => {
    const { page, go } = await resent();
    go();
    await soon();
    savedOnce(page);
    expect(page.edits.unconfirmed).toBe(false);
    expect(page.edits.canUndo('a')).toBe(true);
  });

  it('늦은 답이 온 때에 더 그린 박스는 새 리비전 위에 그대로 있고 이어서 저장된다', async () => {
    const { page, go } = await resent();
    page.edits.change('a', [...mine, box('more', 40)]);
    page.edits.undo('a');
    go();
    await soon();
    expect(page.edits.boxesOf('a')).toEqual(mine);
    expect(page.edits.canRedo('a')).toBe(true);
    expect(page.edits.redo('a')).toBe(true);
    await vi.advanceTimersByTimeAsync(SAVE_DELAY_MS);
    expect(page.server.saved.a).toMatchObject({ boxes: [...mine, box('more', 40)] });
  });

  it('늦은 답은 그 뒤에 저장한 새 박스를 덮지 않는다', async () => {
    const { page, go } = await resent();
    void page.edits.flush('a');
    await soon();
    savedOnce(page);
    const newer = [...mine, box('more', 40)];
    page.edits.change('a', newer);
    await vi.advanceTimersByTimeAsync(SAVE_DELAY_MS);
    expect(page.status()).toMatchObject({ kind: 'saved', revision: 2 });
    go();
    await soon();
    expect(page.edits.boxesOf('a')).toEqual(newer);
    expect(page.onScreen()).toMatchObject({ revision: 2 });
  });
});

describe('답을 잃은 뒤 다시 보낸 저장이 거절될 때', () => {
  /** 첫 저장의 답과 그 뒤의 읽기를 잃었고, 다시 보낸 저장은 거절되었다. */
  async function refused(first: 'lost' | 'arrived, answer lost', readable: boolean) {
    const page = open();
    page.server.fate = [first, 'full'];
    page.server.readFails = true;
    page.edits.change('a', mine);
    await vi.advanceTimersByTimeAsync(SAVE_DELAY_MS);
    expect(page.status()).toMatchObject(unconfirmed);
    page.server.readFails = !readable;
    await page.edits.flush('a');
    await soon();
    expect(page.server.puts).toEqual(['a0', 'a0']);
    return page;
  }

  it('다시 읽어 첫 저장이 있으면 저장됨으로 끝난다', async () => {
    savedOnce(await refused('arrived, answer lost', true));
  });

  it('다시 읽어 첫 저장이 없으면 거절된 까닭만 말한다', async () => {
    const page = await refused('lost', true);
    expect(page.status()).toMatchObject({ kind: 'error', message: FULL });
    expect(page.edits.unconfirmed).toBe(false);
    unsaved(page);
  });

  it.each(['arrived, answer lost', 'lost'] as const)(
    '읽지 못하면 거절된 것은 나중 저장이고 첫 저장은 모른다고 말하며, 읽은 뒤에 정한다 (첫 저장: %s)',
    async (first) => {
      const page = await refused(first, false);
      const asks = { message: S.refusedUnknown(FULL), refusal: FULL, unconfirmed: true };
      expect(page.status()).toMatchObject(asks);
      expect(page.edits.unread).toBe(true);
      unsaved(page);
      await page.edits.settle('a');
      expect(page.status()).toMatchObject(asks);
      page.server.readFails = false;
      await page.edits.settle('a');
      await soon();
      expect(page.server.puts).toEqual(['a0', 'a0']);
      if (first === 'lost') {
        expect(page.status()).toMatchObject({ kind: 'error', message: FULL });
        expect(page.edits.unconfirmed).toBe(false);
        unsaved(page);
      } else savedOnce(page);
    },
  );
});

/** 내 저장의 답이 붙잡힌 사이에 다른 사람이 같은 사진을 저장했고, 그 목록을 읽은 뒤에 내 답이 왔다 (R822). */
describe('다른 사람의 저장보다 늦게 온 내 저장의 답', () => {
  async function overtaken(theirs: Annotation) {
    let go = () => {};
    const page = open();
    page.server.fate = [{ answeredAfter: new Promise<void>((resolve) => (go = resolve)) }];
    page.edits.change('a', mine);
    await vi.advanceTimersByTimeAsync(SAVE_DELAY_MS);
    // 목록에는 이미 다른 사람의 저장(2번)이 있다. 내 저장(1번)의 답은 그 뒤에 온다.
    (h.qc as QueryClient).setQueryData<DetectionDataset>(keys.dataset('p'), (d) => ({
      ...d!,
      annotations: { ...d!.annotations, a: theirs },
    }));
    await soon();
    go();
    await soon();
    page.server.saved.a = structuredClone(theirs);
    return page;
  }
  const theirs = (reviewed = false): Annotation => ({ reviewed, revision: 2, boxes: others });

  it('목록에는 새것이 남고, 화면은 내 박스를 그대로 두며 확인한 사진으로 보이지 않는다', async () => {
    const page = await overtaken(theirs(true));
    expect(page.onScreen()).toMatchObject({ revision: 2, boxes: others });
    expect(page.edits.boxesOf('a')).toEqual(mine);
    expect(page.edits.behind('a')).toBe(true);
    expect(page.edits.reviewedOf('a')).toBe(false);
    page.edits.showStored('a');
    await soon();
    expect(page.edits.boxesOf('a')).toEqual(others);
    expect(page.edits.reviewedOf('a')).toBe(true);
  });

  it('이어서 확인하면 저장하지 않고 충돌로 말한 뒤 바뀐 박스를 보인다', async () => {
    const page = await overtaken(theirs());
    await page.edits.confirm('a', 'boxes');
    await soon();
    expect(page.server.puts).toEqual(['a0', 'a1']);
    expect(page.edits.conflicted('a')).toBe(true);
    expect(page.edits.boxesOf('a')).toEqual(others);
    expect(page.server.saved.a).toMatchObject({ revision: 2, reviewed: false });
  });

  it('박스가 같으면 말할 것이 없으므로 서버의 상태를 보인다', async () => {
    const page = await overtaken({ reviewed: true, revision: 2, boxes: mine });
    expect(page.edits.behind('a')).toBe(false);
    expect(page.edits.reviewedOf('a')).toBe(true);
  });
});
