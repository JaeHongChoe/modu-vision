import { beforeEach, afterEach, describe, expect, it, vi } from 'vitest';
import type * as React from 'react';
import type * as Api from '../../api';
import { ApiError } from '../../api';
import { emptyDraft, loadDraft, readSlot, type ReadingDraft } from '../../domain/reading';
import { DraftSaveLine } from './DraftSaveLine';
import { SAVE_DELAY_MS, toServer, useDraft as openDraft, type DraftSync } from './useDraft';
import { readingDraftSync as RS } from '../../messages.editorFrame';
import { hashKey } from '@tanstack/react-query';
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
    clear: () => update({ regions: [] }),
    /** 다른 창이 칸을 바꾸었다고 브라우저가 알린다 */
    notice: () =>
      page.dispatchEvent(Object.assign(new Event('storage'), { key: 'mv-reading-draft:p' })),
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

/** 이 브라우저에 보내지 않은 채 남은 내용 */
const waiting = () =>
  readSlot('p', storage)
    .unsent.map((e) => ids(e.draft))
    .sort();

describe('여러 창과 저장 공간 (Q13, Q14, Q15)', () => {
  /** 서버를 읽지 못하는 창을 열어 하나씩 그린다 */
  async function offline(...names: string[]) {
    world.down = true;
    const pages = names.map(() => open());
    await soon();
    pages.forEach((page, i) => page.draw(names[i]!));
    return pages;
  }

  it('세 창에서 그린 것이 모두 남고, 보기만 해서는 지워지지 않으며, 고른 것만 저장된다', async () => {
    const all = ['first a', 'first b', 'first c'];
    const pages = await offline('a', 'b', 'c');
    pages.forEach((page) => page.close());
    expect(waiting()).toEqual(all);
    world.down = false;
    const again = open();
    await later();
    expect(again.sync().state).toBe('choose');
    expect(words(again)).toContain(RS.chooseOthers(2, [2, 2], 1));
    const seen = [ids(again.draft())];
    for (let i = 0; i < 2; i++) {
      again.view(0);
      seen.push(ids(again.draft()));
      honest(again);
      expect(waiting()).toEqual(all);
    }
    expect(seen.sort()).toEqual(all);
    expect(ids(world.server!.draft)).toBe('first');
    // 고르지 않고 떠나면 다시 묻는다
    again.close();
    await later();
    expect(waiting()).toEqual(all);
    const last = open();
    await later();
    expect(last.sync()).toMatchObject({ state: 'choose', others: [{}, {}] });
    while (ids(last.draft()) !== 'first a') last.view(0);
    last.choose('mine');
    await later();
    expect(last.sync().state).toBe('saved');
    expect(ids(world.server!.draft)).toBe('first a');
    expect(waiting()).toEqual([]);
  });

  it('고르는 동안 더 그린 것도 남고, 서버의 초안을 고르면 나머지가 지워진다', async () => {
    (await offline('a', 'b')).forEach((page) => page.close());
    world.down = false;
    const again = open();
    await later();
    again.draw('more');
    expect(waiting()).toEqual(['first a', 'first b more']);
    again.choose('server');
    await later();
    expect(ids(again.draft())).toBe('first');
    expect(waiting()).toEqual([]);
    expect(ids(world.server!.draft)).toBe('first');
  });

  it('한 창만 먼저 연결되어도 다른 창에서 그린 것은 남고, 그 창은 고를 때까지 기다린다', async () => {
    const [a, b] = await offline('a', 'b');
    world.down = false;
    a!.retry();
    await later();
    expect(a!.sync().state).toBe('choose');
    a!.choose('mine');
    await later();
    expect(ids(world.server!.draft)).toBe('first a');
    // 열려 있는 창에는 아직 보내지 않은 내용이 있으므로 다시 남긴다
    b!.notice();
    honest(b!);
    expect(waiting()).toEqual(['first b']);
    b!.retry();
    await later();
    expect(b!.sync().state).toBe('choose');
    expect([ids(b!.draft()), ids(world.server!.draft)]).toEqual(['first b', 'first a']);
  });

  it('거의 같은 때에 남긴 다른 창이 칸을 덮으면 다시 남긴다', async () => {
    const [a, b] = await offline('a', 'b');
    const only = readSlot('p', storage).unsent[0]!;
    world.data.set(
      'mv-reading-draft:p',
      JSON.stringify({ ...only.draft, unsent: { revision: only.revision, writer: only.writer } }),
    );
    expect(waiting()).toEqual(['first b']);
    a!.notice();
    b!.notice();
    expect(waiting()).toEqual(['first a', 'first b']);
  });

  it('두 창의 내용이 같으면 묻지 않는다', async () => {
    world.down = true;
    const pages = [open(), open()];
    await soon();
    pages.forEach((page) => page.clear());
    pages.forEach((page) => page.close());
    world.down = false;
    const again = open();
    await later();
    expect(again.sync().state).toBe('saved');
    expect(ids(world.server!.draft)).toBe('');
    expect(waiting()).toEqual([]);
  });

  it('저장 공간이 다시 생기면 다시 저장할 때 이 브라우저에 남고 그때부터 남았다고 한다', async () => {
    const page = open();
    await soon();
    world.full = world.down = true;
    page.draw('a');
    honest(page);
    expect(words(page)).toContain(RS.savingOnlyHere);
    await later();
    expect(page.sync()).toMatchObject({ state: 'failed', kept: false });
    world.full = false;
    page.retry();
    await later();
    expect(page.sync()).toMatchObject({ state: 'failed', kept: true });
    page.close();
    world.down = false;
    const again = open();
    await later();
    expect(ids(world.server!.draft)).toBe('first a');
    expect(again.sync().state).toBe('saved');
  });

  it('저장 공간이 없으면 서버를 읽는 동안과 고르는 동안에도 이 화면에만 있다고 알린다', async () => {
    const page = open();
    world.full = true;
    page.draw('a');
    expect(page.sync().state).toBe('loading');
    expect(words(page)).toContain(RS.loadingOnlyHere);
    write(toServer({ ...first, regions: [region('other')] }));
    await later();
    expect(page.sync()).toMatchObject({ state: 'choose', kept: false });
    expect(words(page)).toContain(RS.chooseLost);
  });

  it('저장 공간이 차서 남기지 못해도 다른 창이 남긴 것은 그대로다', async () => {
    const [a, b] = await offline('a', 'b');
    world.full = true;
    b!.draw('more');
    honest(b!);
    expect(waiting()).toEqual(['first a', 'first b']);
    a!.close();
  });

  it('이전 버전이 남긴 보내지 않은 초안을 읽고, 시작한 판이 서버와 같을 때만 묻지 않고 저장한다', async () => {
    const old = { ...first, regions: [region('first'), region('old')] };
    const sent = [hashKey([toServer({ ...first, regions: [] })])];
    const start = world.server!.revision;
    const put = () =>
      world.data.set(
        'mv-reading-draft:p',
        JSON.stringify({ ...old, unsent: { revision: start, sent } }),
      );
    put();
    const page = open();
    await later();
    expect(page.sync().state).toBe('saved');
    expect(ids(world.server!.draft)).toBe('first old');
    page.close();
    // 이전 버전은 서버의 내용이 보낸 것과 같으면 본인의 것으로 보았다
    write(toServer({ ...first, regions: [] }));
    put();
    const again = open();
    await later();
    expect(again.sync().state).toBe('choose');
    expect(ids(again.draft())).toBe('first old');
  });

  describe('닫은 화면의 답이 늦을 때', () => {
    /** 첫 저장이 서버에 닿았지만 답이 오기 전에 화면을 닫는다 */
    async function late(more: boolean) {
      let finish!: () => void;
      site.putRegionDraft.mockImplementationOnce(async (_, _rev, draft) => {
        const saved = write(draft);
        await new Promise<void>((resolve) => (finish = resolve));
        return saved;
      });
      const page = open();
      await soon();
      page.draw('a');
      await later();
      if (more) page.draw('b');
      page.close();
      return () => finish();
    }

    it('서버가 이 브라우저에 답한 판이면 그 뒤에 그린 것을 묻지 않고 저장한다', async () => {
      const finish = await late(true);
      finish();
      await soon();
      const again = open();
      await later();
      expect(again.sync().state).toBe('saved');
      expect(ids(world.server!.draft)).toBe('first a b');
      expect(waiting()).toEqual([]);
    });

    it('답을 받지 못한 판이면 묻고, 고를 때까지 둘 다 남는다', async () => {
      await late(true);
      const again = open();
      await later();
      expect(again.sync().state).toBe('choose');
      expect([ids(again.draft()), ids(world.server!.draft)]).toEqual(['first a b', 'first a']);
    });

    it('이어받은 화면이 그린 뒤에 온 답은 옛 내용을 되살리지도 새 내용을 덮지도 않는다', async () => {
      const finish = await late(true);
      world.down = true;
      const again = open();
      await soon();
      again.draw('c');
      finish();
      await later();
      expect(waiting()).toEqual(['first a b c']);
      honest(again);
      // 닫은 화면이 받은 답으로 시작한 판을 안다
      world.down = false;
      again.retry();
      await later();
      expect(again.sync().state).toBe('saved');
      expect(ids(world.server!.draft)).toBe('first a b c');
    });
  });

  it('보낸 것과 같은 내용이 서버에 있어도 답을 받지 못했으면 그 위에 이어서 저장하지 않는다', async () => {
    const page = open();
    await soon();
    site.putRegionDraft.mockImplementationOnce(async (_, _rev, draft) => {
      // 보낸 것은 닿지 않았고 다른 기기가 같은 내용을 저장했다
      page.draw('mine');
      write(draft);
      throw new ApiError('unreachable', '연결 안 됨');
    });
    page.clear();
    await later();
    expect(page.sync().state).toBe('choose');
    expect([ids(page.draft()), ids(world.server!.draft)]).toEqual(['mine', '']);
  });
});
