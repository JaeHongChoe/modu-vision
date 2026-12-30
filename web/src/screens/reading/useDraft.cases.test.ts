import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest';
import type * as React from 'react';
import type * as Api from '../../api';
import { ApiError } from '../../api';
import { emptyDraft, loadDraft, type ReadingDraft } from '../../domain/reading';
import { DraftSaveLine } from './DraftSaveLine';
import { SAVE_DELAY_MS, toServer, useDraft as openDraft, type DraftSync } from './useDraft';
import { readingDraftSync as RS } from '../../messages.editorFrame';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

// 훅의 첫 효과를 바로 실행하고 상태를 칸에 둔다. 저장 형식, 저장소 키, 상태 전이는 제품 코드를 쓴다.
const { slots, site } = vi.hoisted(() => ({
  slots: { on: false, at: 0, cells: [] as { current: unknown }[], close: [] as unknown[] },
  site: { getRegionDraft: vi.fn(), putRegionDraft: vi.fn() },
}));
vi.mock('../../api', async (load) => ({
  ...(await load<typeof Api>()),
  useApi: () => ({ site }),
}));
vi.mock('../TeamSession', () => ({ useAccount: () => undefined }));
vi.mock('react', async (load) => {
  const react = await load<typeof React>();
  const cell = (initial: unknown) => (slots.cells[slots.at++] ??= { current: initial });
  return {
    ...react,
    useState(initial: unknown) {
      if (!slots.on) return react.useState(initial);
      const own = cell(typeof initial === 'function' ? initial() : initial);
      return [
        own.current,
        (v: unknown) => {
          own.current = typeof v === 'function' ? v(own.current) : v;
        },
      ];
    },
    useRef: (initial: unknown) => (slots.on ? cell(initial) : react.useRef(initial)),
    useCallback: (fn: () => void, deps: unknown[]) => (slots.on ? fn : react.useCallback(fn, deps)),
    useEffect(effect: () => unknown, deps: unknown[]) {
      if (slots.on) slots.close.push(effect());
      else react.useEffect(effect as () => void, deps);
    },
  };
});

/** 서버 하나, 브라우저 하나. 화면은 여러 번 열고 닫는다. */
const world = {
  data: new Map<string, string>(),
  full: false,
  down: false,
  /** 저장은 닿았지만 답이 오지 않는다 */
  silent: false,
  server: null as { revision: string; draft: ReturnType<typeof toServer> } | null,
  n: 0,
};
const storage = {
  getItem: (key: string) => world.data.get(key) ?? null,
  setItem(key: string, value: string) {
    if (world.full) throw new Error('QuotaExceededError');
    world.data.set(key, value);
  },
};
const write = (draft: ReturnType<typeof toServer>) =>
  (world.server = { revision: `r${++world.n}`, draft });

const region = (id: string) => ({ id, rule: {}, box: null });
const first: ReadingDraft = { ...emptyDraft(), referencePhotoId: 'p', regions: [region('first')] };
const ids = (d: { regions?: { id: string }[] } | null | undefined) =>
  (d?.regions ?? []).map((r) => r.id).join(' ');

function open() {
  slots.cells = [];
  slots.close = [];
  const page = new EventTarget();
  vi.stubGlobal('window', Object.assign(page, { setTimeout, clearTimeout }));
  const hook = () => {
    slots.at = 0;
    slots.on = true;
    try {
      return openDraft('p');
    } finally {
      slots.on = false;
    }
  };
  const [, update, actions] = hook();
  const cells = slots.cells;
  const close = [...slots.close];
  return {
    ...actions,
    draw: (id: string) => update((d) => ({ ...d, regions: [...d.regions, region(id)] })),
    fill: () => update({ referencePhotoId: 'auto' }, { automatic: true }),
    draft: () => cells[0]!.current as ReadingDraft,
    sync: () => cells[1]!.current as DraftSync,
    close: () => {
      page.dispatchEvent(new Event('pagehide'));
      close.forEach((f) => (f as (() => void) | undefined)?.());
    },
  };
}
const soon = () => vi.advanceTimersByTimeAsync(0);
const later = () => vi.advanceTimersByTimeAsync(SAVE_DELAY_MS * 4);
const words = (page: ReturnType<typeof open>) =>
  renderToStaticMarkup(
    createElement(DraftSaveLine, {
      draft: page.draft(),
      sync: page.sync(),
      retry: page.retry,
      choose: page.choose,
    }),
  );

/** 화면이 저장됐다고 한 내용은 말한 곳에 있다. */
function honest(page: ReturnType<typeof open>) {
  const sync = page.sync();
  const mine = ids(page.draft());
  const here = ids(loadDraft('p', storage));
  if (sync.state === 'saved') expect(ids(world.server?.draft)).toBe(mine);
  if ('kept' in sync && sync.kept && (sync.state !== 'local' || sync.at)) expect(here).toBe(mine);
  if ('kept' in sync && !sync.kept) {
    expect(sync.state === 'local' && sync.at).toBeFalsy();
    expect(words(page)).toContain('사라집니다');
    expect(words(page)).not.toContain('저장됨');
  }
}

beforeEach(async () => {
  vi.useFakeTimers();
  vi.stubGlobal('localStorage', storage);
  Object.assign(world, { data: new Map(), full: false, down: false, silent: false, server: null });
  site.getRegionDraft.mockReset().mockImplementation(async () => {
    if (world.down) throw new ApiError('http-503', '연결 안 됨');
    return { revision: null, draft: null, ...world.server };
  });
  site.putRegionDraft.mockReset().mockImplementation(async (_, revision, draft) => {
    if (world.down) throw new ApiError('unreachable', '연결 안 됨');
    if (revision !== (world.server?.revision ?? null))
      throw new ApiError('revision_conflict', '초안이 바뀌었습니다.');
    const saved = write(draft);
    return world.silent ? new Promise(() => {}) : saved;
  });
  // 영역 하나가 서버와 이 브라우저에 있다
  write(toServer(first));
  const page = open();
  await soon();
  expect(page.sync().state).toBe('saved');
  page.close();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('영역 초안: 서버, 브라우저 저장 공간, 변경 수, 닫은 때', () => {
  const cases = ['읽힘', '읽지 못함', '저장 중 끊김'].flatMap((server) =>
    [true, false].flatMap((room) =>
      [1, 2].flatMap((edits) =>
        ['답 전', '답 뒤'].map((closed) => ({ server, room, edits, closed })),
      ),
    ),
  );
  it.each(cases)(
    '서버 $server, 브라우저 저장 $room, 변경 $edits번, $closed에 닫음',
    async ({ server, room, edits, closed }) => {
      if (server === '읽지 못함') world.down = true;
      const page = open();
      await soon();
      honest(page);
      if (server === '저장 중 끊김') world.down = true;
      world.full = !room;
      if (closed === '답 전') world.silent = true;
      page.draw('second');
      honest(page);
      let all = 'first second';
      if (edits === 2) {
        await vi.advanceTimersByTimeAsync(SAVE_DELAY_MS);
        page.draw('third');
        honest(page);
        all += ' third';
      }
      if (closed === '답 뒤') await later();
      honest(page);
      const warned = words(page).includes('사라집니다');
      page.close();
      await later();
      Object.assign(world, { down: false, silent: false, full: false });
      const again = open();
      await later();
      honest(again);
      const found = again.sync().state === 'choose' ? ids(again.draft()) : ids(world.server!.draft);
      // 바꾼 것이 모두 남아 있거나, 떠나면 사라진다고 말했다
      if (found !== all) {
        expect(room).toBe(false);
        // 답을 기다리는 동안에는 ‘저장하는 중’이다. 저장했다고 한 적은 없다
        if (!warned) expect(closed).toBe('답 전');
      }
      if (server === '읽힘' && closed === '답 뒤') expect(found).toBe(all);
    },
  );

  it('서버를 읽지 못한 동안 그린 영역은 다시 열면 서버로 이어서 저장된다', async () => {
    world.down = true;
    const page = open();
    await soon();
    page.draw('second');
    expect(page.sync()).toMatchObject({ state: 'local', kept: true, again: true });
    page.close();
    world.down = false;
    const again = open();
    await later();
    expect(again.sync().state).toBe('saved');
    expect(ids(world.server!.draft)).toBe('first second');
  });

  it('읽지 못한 화면에서 다시 저장을 누르면 이어서 저장된다', async () => {
    world.down = true;
    const page = open();
    await soon();
    page.draw('second');
    world.down = false;
    page.retry();
    await later();
    expect(page.sync().state).toBe('saved');
    expect(ids(world.server!.draft)).toBe('first second');
  });

  it.each(['mine', 'server'] as const)(
    '그 사이 다른 곳에서 바뀌었으면 사람이 고를 때까지 둘 다 남는다: %s',
    async (which) => {
      world.down = true;
      const page = open();
      await soon();
      page.draw('mine');
      page.close();
      world.down = false;
      write(toServer({ ...first, regions: [region('first'), region('a'), region('b')] }));
      for (let visit = 0; visit < 2; visit++) {
        const look = open();
        await later();
        expect(look.sync().state).toBe('choose');
        expect(words(look)).toContain(RS.choose(2, 3));
        look.close();
        await later();
        expect(ids(loadDraft('p', storage))).toBe('first mine');
        expect(ids(world.server!.draft)).toBe('first a b');
      }
      const again = open();
      await later();
      again.draw('more');
      await later();
      expect(ids(world.server!.draft)).toBe('first a b');
      again.choose(which);
      await later();
      expect(again.sync().state).toBe('saved');
      const kept = which === 'mine' ? 'first mine more' : 'first a b';
      expect(ids(world.server!.draft)).toBe(kept);
      expect(ids(again.draft())).toBe(kept);
      expect(ids(loadDraft('p', storage))).toBe(kept);
    },
  );

  it('열어 둔 화면의 저장이 다른 곳의 변경과 겹쳐도 그린 것을 버리지 않고 묻는다', async () => {
    const page = open();
    await soon();
    write(toServer({ ...first, regions: [region('other')] }));
    page.draw('mine');
    await later();
    expect(page.sync()).toMatchObject({ state: 'choose', kept: true });
    expect(ids(page.draft())).toBe('first mine');
  });

  it('표시가 없는 이전 버전의 사본 위에서 그렸으면 묻는다', async () => {
    world.data.set('mv-reading-draft:p', JSON.stringify(first));
    world.down = true;
    const page = open();
    await soon();
    page.draw('mine');
    page.close();
    world.down = false;
    const again = open();
    await later();
    expect(again.sync().state).toBe('choose');
  });

  it('기한이 지나 서버의 초안이 지워졌으면 묻지 않고 저장한다', async () => {
    const page = open();
    await soon();
    world.server = null;
    page.draw('mine');
    await later();
    expect(page.sync().state).toBe('saved');
    expect(ids(world.server!.draft)).toBe('first mine');
  });

  it('화면이 채운 기준 사진은 사람의 변경으로 남지 않는다', async () => {
    world.data.clear();
    world.down = true;
    const page = open();
    await soon();
    page.fill();
    page.close();
    world.down = false;
    const again = open();
    await later();
    expect(again.sync()).toMatchObject({ state: 'saved' });
    expect(ids(again.draft())).toBe('first');
  });

  it('초안을 받지 않는 서버에서는 다시 저장을 권하지 않는다', async () => {
    site.getRegionDraft.mockRejectedValue(new ApiError('session_required', '로그인하십시오.'));
    const page = open();
    await soon();
    page.draw('second');
    expect(page.sync()).toMatchObject({ state: 'local', kept: true, again: false });
    expect(words(page)).not.toContain(RS.retry);
  });
});
