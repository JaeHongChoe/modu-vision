import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../api/types';
import { emptyDraft, writeUnsent } from '../../domain/reading';
import { readingDraftSync as RS } from '../../messages.editorFrame';
import { DraftSaveLine } from './DraftSaveLine';
import {
  draftWorld,
  ids,
  OLD_KEY,
  region,
  RETRIED_MS,
  SAVED_MS,
  withRegions,
  type DraftWindow,
} from './draftWorld';
import { isLocked, SAVE_DELAY_MS, type toServer } from './windowDraft';

const first = withRegions('first');
let { world, write, open, server } = draftWorld();
beforeEach(() => {
  vi.useFakeTimers();
  ({ world, write, open, server } = draftWorld());
  write(first);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const soon = () => vi.advanceTimersByTimeAsync(0);
const later = () => vi.advanceTimersByTimeAsync(SAVED_MS);
const retried = () => vi.advanceTimersByTimeAsync(RETRIED_MS);
const words = (w: DraftWindow) =>
  renderToStaticMarkup(
    createElement(DraftSaveLine, {
      sync: w.sync(),
      retry: w.page.retry,
      choose: w.page.choose,
      show: w.page.show,
    }),
  );
async function opened(...args: Parameters<typeof open>) {
  const w = open(...args);
  await soon();
  return w;
}
/** 연결이 끊긴 채 그린 창 */
async function offline(...names: string[]) {
  const w = await opened();
  world.down = true;
  names.forEach(w.draw);
  await later();
  return w;
}

/** 화면이 말한 것은 사실이다. */
function honest(w: DraftWindow) {
  const { state, unsent, held } = w.sync();
  if (state === 'saved') expect(server()).toBe(w.ids());
  if (state !== 'question') expect(unsent && state === 'saved').toBe(false);
  expect(w.session.size > 0).toBe(unsent && held);
  if (unsent) expect(words(w)).not.toContain('서버에 저장됨');
  if (unsent && !held) expect(words(w)).toContain(RS.notHeld);
  // 이전 버전의 자리에는 쓰지 않는다
  expect(world.local.size).toBe(0);
}

describe('한 창: 서버, 창의 저장소, 변경 수, 떠난 때', () => {
  const cases = ['닿음', '닿지 않음', '답이 없음'].flatMap((reach) =>
    [true, false].flatMap((room) =>
      [1, 2].flatMap((edits) =>
        ['다시 불러옴', '닫음'].map((left) => ({ reach, room, edits, left })),
      ),
    ),
  );
  it.each(cases)(
    '서버에 $reach, 창의 저장소 $room, 변경 $edits번, $left',
    async ({ reach, room, edits, left }) => {
      const w = await opened();
      honest(w);
      world.down = reach === '닿지 않음';
      world.silent = reach === '답이 없음';
      world.full = !room;
      w.draw('second');
      honest(w);
      if (edits === 2) {
        await vi.advanceTimersByTimeAsync(SAVE_DELAY_MS);
        w.draw('third');
        honest(w);
      }
      const all = w.ids();
      await later();
      honest(w);
      const { unsent, held } = w.sync();
      expect(unsent).toBe(reach !== '닿음');
      const again = left === '닫음' ? (await w.close(), null) : await w.reload();
      Object.assign(world, { down: false, silent: false, full: false });
      const next = again ?? open();
      await retried();
      honest(next);
      // 남았다고 한 창의 다시 불러오기에서는 바꾼 것이 모두 서버에 저장된다
      if (!unsent) expect(server()).toBe(all);
      else if (again && held) {
        if (next.sync().state === 'question') next.page.choose('mine');
        await later();
        expect(server()).toBe(all);
      }
    },
  );
});

describe('서버의 초안을 읽기 전', () => {
  it('읽지 못하면 고칠 수 없고, 스스로 다시 읽은 뒤에 고칠 수 있다', async () => {
    world.down = true;
    const w = open();
    expect(w.sync().state).toBe('reading');
    await soon();
    expect(w.sync().state).toBe('unread');
    expect(isLocked(w.sync())).toBe(true);
    expect(words(w)).toContain(RS.unread);
    expect(words(w)).toContain(RS.readAgain);
    w.draw('early');
    expect([w.ids(), w.sync().unsent]).toEqual(['', false]);
    world.down = false;
    await retried();
    expect([w.sync().state, w.ids()]).toEqual(['saved', 'first']);
    w.draw('second');
    await later();
    expect(server()).toBe('first second');
  });

  // 2026-12-30의 결정: 다시 불러온 창은 스스로 이어 보내지 않고 한 번 묻는다 (reading-drafts-2026-12-30.md, 규칙 1)
  it('다시 불러온 창의 보내지 않은 내용은 서버를 읽지 못해도 보이고, 읽은 뒤에 묻는다', async () => {
    const again = await (await offline('a')).reload();
    await soon();
    expect([again.ids(), again.sync().state, isLocked(again.sync())]).toEqual([
      'first a',
      'unread',
      true,
    ]);
    expect(words(again)).toContain(RS.waiting);
    world.down = false;
    await retried();
    expect([again.sync().state, again.ids(), server()]).toEqual(['question', 'first a', 'first']);
    again.page.choose('mine');
    await soon();
    expect([again.sync().state, server()]).toEqual(['saved', 'first a']);
  });

  it('화면이 채운 기준 사진만으로는 저장할 것이 생기지 않는다', async () => {
    world.server = null;
    const w = await opened();
    w.page.update({ referencePhotoId: 'auto' }, { automatic: true });
    await later();
    expect([w.sync().state, w.sync().unsent, world.puts]).toEqual(['saved', false, 0]);
  });
});

describe('보내지 못한 때', () => {
  it('이 창에만 있다고 알리고, 간격을 두고 스스로 다시 보낸다', async () => {
    const w = await offline('a');
    expect(w.sync()).toMatchObject({ state: 'failed', unsent: true, held: true });
    expect(words(w)).toContain(RS.failed);
    expect(words(w)).toContain(RS.retry);
    const before = world.puts;
    await vi.advanceTimersByTimeAsync(120_000);
    expect(world.puts - before).toBeGreaterThan(3);
    expect(world.puts - before).toBeLessThan(10);
    world.down = false;
    await retried();
    expect([w.sync().state, server(), w.session.size]).toEqual(['saved', 'first a', 0]);
  });

  it('다시 저장을 누르거나 연결이 돌아오면 바로 보낸다', async () => {
    for (const act of ['retry', 'reconnected'] as const) {
      const w = await offline(act);
      world.down = false;
      w.page[act]();
      await soon();
      expect(w.sync().state).toBe('saved');
      expect(server()).toContain(act);
      await w.close();
    }
  });

  it('서버가 내용을 받지 않으면 까닭을 알리고 다시 바꿀 때까지 보내지 않는다', async () => {
    const w = await opened();
    world.refuse = new ApiError('draft_too_large', '초안이 너무 큽니다.');
    w.draw('a');
    await retried();
    expect(world.puts).toBe(1);
    expect(words(w)).toContain(RS.rejected('초안이 너무 큽니다.'));
    world.refuse = null;
    w.draw('b');
    await later();
    expect(server()).toBe('first a b');
  });

  it.each(['session_required', 'forbidden'])(
    '이 로그인으로 초안을 저장할 수 없으면 까닭을 말하고 다시 시도하지 않는다: %s',
    async (code) => {
      world.refuse = new ApiError(code, '거절');
      const w = await opened();
      expect(isLocked(w.sync())).toBe(false);
      w.draw('a');
      await retried();
      expect(world.puts).toBe(0);
      expect(w.sync()).toMatchObject({ state: 'refused', unsent: true });
      expect(words(w)).toContain(RS.refused);
      expect(words(w)).not.toContain('<button');
    },
  );

  // 2026-12-30의 결정: 다시 불러온 창은 스스로 이어 보내지 않고 한 번 묻는다 (reading-drafts-2026-12-30.md, 규칙 1)
  it('받지 않은 내용은 다시 불러와도 보내지 않고, 사용하기로 고르면 보낸다', async () => {
    const w = await opened();
    world.refuse = new ApiError('draft_too_large', '초안이 너무 큽니다.');
    w.draw('a');
    await later();
    world.refuse = null;
    const again = await w.reload();
    await retried();
    expect([world.puts, again.sync().state, again.ids()]).toEqual([1, 'question', 'first a']);
    again.page.choose('mine');
    await soon();
    expect([server(), again.sync().state]).toEqual(['first a', 'saved']);
  });

  it('기한이 지나 서버의 초안이 지워졌으면 묻지 않고 저장한다', async () => {
    const w = await opened();
    world.server = null;
    w.draw('mine');
    await later();
    expect([w.sync().state, server()]).toEqual(['saved', 'first mine']);
  });
});

describe('두 창', () => {
  it('늦은 창의 저장은 거절되고, 고를 때까지 아무것도 보내지 않는다', async () => {
    const [a, b] = [await opened(), await opened()];
    a.draw('a');
    await later();
    b.draw('b');
    await later();
    expect(b.sync()).toMatchObject({ state: 'question', unsent: true });
    expect(b.sync().question).toMatchObject({ side: 'mine', differs: ['regions'], old: false });
    expect([b.ids(), server()]).toEqual(['first b', 'first a']);
    expect(words(b)).toContain(RS.origin.mine.differs);
    expect(words(b)).toContain(RS.differs([RS.parts.regions]));
    expect(words(b)).toContain(RS.origin.mine.side(2));
    expect(words(b)).toContain(RS.server(2));
    const puts = world.puts;
    b.draw('more');
    await retried();
    expect([b.ids(), server(), world.puts]).toEqual(['first b', 'first a', puts]);
    expect([a.sync().state, a.ids()]).toEqual(['saved', 'first a']);
  });

  it.each(['mine', 'server'] as const)('고른 초안만 남는다: %s', async (side) => {
    const w = await opened();
    write(withRegions('other'));
    w.draw('mine');
    await later();
    w.page.choose(side);
    await later();
    const kept = side === 'mine' ? 'first mine' : 'other';
    expect([w.sync().state, w.ids(), server(), w.session.size]).toEqual(['saved', kept, kept, 0]);
  });

  it('고르기 전에 다시 불러오면 다시 묻고 둘 다 남아 있다', async () => {
    const w = await opened();
    write(withRegions('other'));
    w.draw('mine');
    await later();
    const again = await w.reload();
    await soon();
    expect([again.sync().state, again.ids(), server()]).toEqual([
      'question',
      'first mine',
      'other',
    ]);
  });

  it('서버의 초안은 볼 때마다 새로 읽고, 읽지 못하면 그렇게 알린다', async () => {
    const w = await opened();
    write(withRegions('other'));
    w.draw('mine');
    await later();
    w.page.show('server');
    await soon();
    expect([w.ids(), w.sync().question?.changed]).toEqual(['other', false]);
    w.page.show('mine');
    expect(w.ids()).toBe('first mine');
    write(withRegions('newer'));
    w.page.show('server');
    await soon();
    expect([w.ids(), w.sync().question?.changed]).toEqual(['newer', true]);
    world.down = true;
    w.page.choose('server');
    await soon();
    expect(w.sync()).toMatchObject({ state: 'question', question: { unread: true } });
    expect(words(w)).toContain(RS.serverUnread);
  });

  it('서버의 쪽을 새로 읽는 동안에는 고를 수 없다', async () => {
    const w = await opened();
    write(withRegions('other'));
    w.draw('mine');
    await later();
    let finish!: () => void;
    world.readDelay = new Promise((resolve) => (finish = resolve));
    w.page.show('server');
    expect(w.sync().question?.busy).toBe(true);
    expect(words(w).match(/disabled/g)).toHaveLength(2);
    const puts = world.puts;
    w.page.choose('mine');
    w.page.choose('server');
    finish();
    await later();
    expect([w.sync().state, w.ids(), world.puts]).toEqual(['question', 'other', puts]);
    expect(w.sync().question?.busy).toBe(false);
  });

  it.each(['mine', 'server'] as const)(
    '고르는 사이 서버의 초안이 기한으로 지워졌으면 보내지 않고 알린 뒤 다시 묻는다: %s',
    async (side) => {
      const w = await opened();
      write(withRegions('other'));
      w.draw('mine');
      await later();
      world.server = null;
      const puts = world.puts;
      w.page.choose('server');
      await retried();
      expect([world.puts, w.sync().state, w.ids()]).toEqual([puts, 'question', 'first mine']);
      expect(words(w)).toContain(RS.expired);
      expect(words(w)).toContain(RS.discard);
      expect(words(w)).not.toContain(RS.useServer);
      w.page.choose(side);
      await later();
      expect([server(), w.ids()]).toEqual(
        side === 'mine' ? ['first mine', 'first mine'] : ['', ''],
      );
      expect([w.sync().state, w.session.size]).toEqual(['saved', 0]);
    },
  );

  it('이 창의 초안을 고르는 사이 서버가 또 바뀌었으면 덮지 않고 다시 묻는다', async () => {
    const w = await opened();
    write(withRegions('other'));
    w.draw('mine');
    await later();
    write(withRegions('newer'));
    w.page.choose('mine');
    await later();
    expect(w.sync()).toMatchObject({ state: 'question', question: { changed: true } });
    expect(server()).toBe('newer');
  });
});

describe('이전 버전이 localStorage에 남긴 사본', () => {
  const put = (more: object = {}, name = 'old') =>
    world.local.set(OLD_KEY, JSON.stringify({ ...withRegions(name), ...more }));

  it.each(['mine', 'server'] as const)('서버에 초안이 없으면 한 번 묻는다: %s', async (side) => {
    world.server = null;
    put();
    const w = await opened();
    expect(w.sync()).toMatchObject({ state: 'question', unsent: false });
    expect(words(w)).toContain(RS.origin.old.alone);
    expect(words(w)).toContain(RS.discard);
    w.page.choose(side);
    await later();
    expect([w.ids(), server()]).toEqual(side === 'mine' ? ['old', 'old'] : ['', '']);
    expect(world.local.size).toBe(0);
  });

  it.each(['mine', 'server'] as const)(
    '보내지 않은 사본이 서버의 초안과 다르면 묻는다: %s',
    async (side) => {
      put({ unsent: { revision: 'r0', writer: 'w', sent: [] } });
      const w = await opened();
      expect(words(w)).toContain(RS.origin.old.differs);
      expect(words(w)).toContain(RS.origin.old.side(1));
      expect([w.ids(), server()]).toEqual(['old', 'first']);
      w.page.choose(side);
      await later();
      expect(server()).toBe(side === 'mine' ? 'old' : 'first');
      expect([w.ids(), world.local.size]).toEqual([server(), 0]);
    },
  );

  it('사본에 든 초안을 하나씩 묻고, 모두 답할 때까지 사본을 지우지 않는다', async () => {
    const others = ['b', '', 'first', 'c'].map((name) => ({
      draft: name ? withRegions(name) : emptyDraft(),
      revision: 'r0',
      writer: name,
    }));
    put({ unsent: { revision: 'r0', writer: 'a' }, others }, 'a');
    const w = await opened();
    expect([w.ids(), w.sync().state]).toEqual(['a', 'question']);
    w.page.choose('server');
    await soon();
    // 비어 있는 것과 서버와 같은 것은 묻지 않는다
    expect([w.ids(), w.sync().state, world.local.size]).toEqual(['b', 'question', 1]);
    w.page.choose('mine');
    await later();
    expect([server(), w.ids(), w.sync().state, world.local.size]).toEqual([
      'b',
      'c',
      'question',
      1,
    ]);
    // 답하지 않고 다시 불러와도 남은 것이 사라지지 않는다
    const again = await w.reload();
    await soon();
    expect([again.sync().state, world.local.size]).toEqual(['question', 1]);
    for (let i = 0; i < 5 && again.sync().question; i++) {
      again.page.choose('server');
      await soon();
    }
    expect([server(), again.ids(), again.sync().state, world.local.size]).toEqual([
      'b',
      'b',
      'saved',
      0,
    ]);
  });

  it.each(['mine', 'server'] as const)(
    '다른 창에서 이미 처리한 사본은 골라도 적용하지 않고 알린다: %s',
    async (side) => {
      put();
      const w = await opened();
      expect(w.sync().question?.old).toBe(true);
      world.local.clear();
      w.page.choose(side);
      await later();
      expect([w.ids(), server(), w.sync().state, world.puts]).toEqual([
        'first',
        'first',
        'saved',
        0,
      ]);
      expect(words(w)).toContain(RS.gone);
      w.draw('next');
      expect(words(w)).not.toContain(RS.gone);
    },
  );

  it('서버가 받았다고 적혔거나 서버와 같은 사본은 묻지 않고 지운다', async () => {
    for (const make of [() => put({ base: 'r0' }), () => put({}, 'first')]) {
      make();
      const w = await opened();
      expect([w.sync().state, w.ids(), world.local.size]).toEqual(['saved', 'first', 0]);
      await w.close();
    }
  });

  it('서버를 읽지 못한 동안에는 보이지도 지워지지도 않는다', async () => {
    put();
    world.down = true;
    const w = await opened();
    expect([w.ids(), w.sync().state, world.local.size]).toEqual(['', 'unread', 1]);
    world.down = false;
    await retried();
    expect(w.sync().state).toBe('question');
  });

  // 2026-12-30의 결정: 다시 불러온 창은 스스로 이어 보내지 않고 한 번 묻는다 (reading-drafts-2026-12-30.md, 규칙 1)
  it('고른 사본은 서버에 저장된 뒤에 지운다. 그 전에 다시 불러오면 한 번 묻는다', async () => {
    world.server = null;
    put();
    const w = await opened();
    world.down = true;
    w.page.choose('mine');
    await later();
    expect([w.sync().state, world.local.size]).toEqual(['failed', 1]);
    const again = await w.reload();
    world.down = false;
    await retried();
    expect([again.sync().state, server(), world.local.size]).toEqual(['question', '', 1]);
    again.page.choose('mine');
    await soon();
    expect([again.sync().state, server(), world.local.size]).toEqual(['saved', 'old', 0]);
  });

  it('고른 뒤 다시 불러와 버린 초안은 사본에서 또 묻지 않는다', async () => {
    put();
    const w = await opened();
    world.down = true;
    w.page.choose('mine');
    await later();
    const again = await w.reload();
    world.down = false;
    await retried();
    again.page.choose('server');
    await soon();
    expect([again.sync().state, server(), world.local.size, again.session.size]).toEqual([
      'saved',
      'first',
      0,
      0,
    ]);
  });

  it('팀 서버에서는 작성자가 없는 사본을 보이지도 지우지도 않는다', async () => {
    put();
    const w = await opened(undefined, { owner: 'one' });
    expect([w.sync().state, w.ids(), world.local.size]).toEqual(['saved', 'first', 1]);
  });
});

it('보관 기한이 7일보다 적게 남았을 때만 언제까지인지 알린다', async () => {
  const day = 24 * 60 * 60 * 1000;
  const shown = async (days: number) => {
    world.expiresAt = new Date(Date.now() + days * day).toISOString();
    return words(await opened());
  };
  expect(await shown(8)).toContain(RS.savedNote);
  const soonGone = await shown(6);
  expect(soonGone).toContain('까지 보관됩니다');
  expect(soonGone).not.toContain(RS.savedNote);
});

describe('문서가 가진 초안들', () => {
  const unsentKey = 'mv-reading-unsent:p';
  /** 창 하나. 다시 불러오기는 같은 저장소로 모듈을 새로 읽는 것이다 */
  async function load(session: Map<string, string>) {
    vi.resetModules();
    const target = new EventTarget();
    vi.stubGlobal('window', target);
    vi.stubGlobal('sessionStorage', {
      getItem: (k: string) => session.get(k) ?? null,
      setItem: (k: string, v: string) => void session.set(k, v),
      removeItem: (k: string) => void session.delete(k),
      key: (i: number) => [...session.keys()][i] ?? null,
      get length() {
        return session.size;
      },
    });
    vi.stubGlobal('localStorage', undefined);
    const m = await import('./windowDraft');
    const asks = () => {
      const e = new Event('beforeunload', { cancelable: true });
      target.dispatchEvent(e);
      return e.defaultPrevented;
    };
    return { ...m, target, asks };
  }
  const api = {
    getRegionDraft: async () => ({ revision: null, draft: null, expiresAt: null, ...world.server }),
    putRegionDraft: async (
      _: string,
      revision: string | null,
      draft: ReturnType<typeof toServer>,
    ) => {
      world.puts++;
      if (world.down) throw new Error('연결 안 됨');
      if (revision !== (world.server?.revision ?? null))
        throw new ApiError('revision_conflict', '');
      world.server = { revision: `r${++world.n}`, draft };
      return { ...world.server, expiresAt: null };
    },
  };
  const place = { projectId: 'p', own: () => true };

  it('보내지 않은 것이 있는 동안에만 문서를 떠나기 전에 묻고, 화면을 옮겨도 남는다', async () => {
    const m = await load(new Map());
    const d = m.windowDraft(api, place);
    d.open();
    await soon();
    expect(m.asks()).toBe(false);
    world.down = true;
    d.update({ regions: [region('a')] });
    expect(m.asks()).toBe(true);
    d.close();
    await later();
    expect(m.asks()).toBe(true);
    const back = m.windowDraft(api, place);
    back.open();
    expect(ids(back.get().draft)).toBe('a');
    world.down = false;
    m.target.dispatchEvent(new Event('online'));
    await soon();
    expect([server(), m.asks()]).toEqual(['a', false]);
  });

  // 2026-12-30의 결정: 다시 불러온 창은 스스로 이어 보내지 않고 한 번 묻는다 (reading-drafts-2026-12-30.md, 규칙 1)
  it('창의 저장소에서 찾은 것은 어느 계정의 로그인으로도 스스로 보내지 않고, 본인에게만 묻는다', async () => {
    const session = new Map<string, string>();
    const m = await load(session);
    const draft = withRegions('kept');
    writeUnsent('p', { draft }, sessionStorage, 'one');
    m.wakeDrafts(api, { owner: 'two', own: () => true });
    m.wakeDrafts(api, { own: () => true });
    await soon();
    expect(m.asks()).toBe(false);
    const kept = () => [...session.keys()].filter((k) => k.startsWith('mv-reading-unsent')).length;
    expect([server(), kept()]).toEqual(['first', 1]);
    m.wakeDrafts(api, { owner: 'one', own: () => true });
    await retried();
    expect([server(), kept(), m.asks(), world.puts]).toEqual(['first', 1, true, 0]);
    const d = m.windowDraft(api, { ...place, owner: 'one' });
    d.open();
    await soon();
    d.choose('mine');
    await soon();
    expect([server(), kept()]).toEqual(['kept', 0]);
  });

  it('로그인이 끝나면 보내지 않고, 같은 계정이 돌아오면 이어서 보낸다', async () => {
    const m = await load(new Map());
    const d = m.windowDraft(api, { ...place, owner: 'one' });
    d.open();
    await soon();
    d.update({ regions: [region('a')] });
    m.target.dispatchEvent(new Event('mv-expired'));
    d.close();
    await retried();
    expect([world.puts, m.asks()]).toEqual([0, true]);
    m.wakeDrafts(api, { owner: 'one', own: () => true });
    await soon();
    expect(server()).toBe('a');
  });

  it('로그아웃하기 전에 먼저 보내고, 남으면 이 창에 남는지 답한다', async () => {
    const session = new Map<string, string>();
    const m = await load(session);
    const d = m.windowDraft(api, place);
    d.open();
    await soon();
    d.update({ regions: [region('a')] });
    expect(await m.sendBeforeSignOut()).toBeNull();
    expect(server()).toBe('a');
    world.down = true;
    d.update({ regions: [region('b')] });
    expect(await m.sendBeforeSignOut()).toEqual({ held: true });
    expect(session.has(unsentKey)).toBe(true);
    expect(m.draftsHeld()).toBe(true);
    m.releaseDrafts();
    expect(m.asks()).toBe(false);
  });

  it('창의 저장소를 쓸 수 없으면 문서를 다시 읽어도 되는 상태가 아니다', async () => {
    const m = await load(new Map());
    expect(m.draftsHeld()).toBe(true);
    vi.stubGlobal('sessionStorage', undefined);
    const d = m.windowDraft(api, place);
    d.open();
    await soon();
    world.down = true;
    d.update({ regions: [region('a')] });
    expect(m.draftsHeld()).toBe(false);
    expect(await m.sendBeforeSignOut()).toEqual({ held: false });
    world.down = false;
    m.wakeDrafts(api, { own: () => true });
    await soon();
    expect([server(), m.draftsHeld()]).toEqual(['a', true]);
  });

  it('창의 저장소가 거절한 초안이 있을 때만, 답하기 전에는 다른 계정이나 사내 계정으로 보내지 않는다', async () => {
    const session = new Map<string, string>();
    const m = await load(session);
    const { useDraftLoss } = await import('../AccountActions');
    let ask!: ReturnType<typeof useDraftLoss>['ask'];
    renderToStaticMarkup(
      createElement(() => {
        ask = useDraftLoss().ask;
        return null;
      }),
    );
    const answered = async (...args: Parameters<typeof ask>) => {
      const went = vi.fn();
      void ask(...args).then(went);
      await retried();
      return went.mock.calls;
    };
    const d = m.windowDraft(api, place);
    d.open();
    await soon();
    world.down = true;
    d.update({ regions: [region('a')] });
    expect([m.unheldDrafts(), await answered('account')]).toEqual([0, [[true]]]);
    vi.spyOn(session, 'set').mockImplementation(() => {
      throw new Error('QuotaExceededError');
    });
    d.update({ regions: [region('b')] });
    expect(m.unheldDrafts()).toBe(1);
    expect([await answered('account'), await answered('company')]).toEqual([[], []]);
    // 같은 사람이 비밀번호로 돌아오면 이 문서의 메모리에서 이어진다
    expect(await answered('account', true)).toEqual([[true]]);
  });

  it('누구의 로그인인지 거듭 확인하지 못하면 멈추고, 눌러야 한다고 알린다', async () => {
    const m = await load(new Map());
    let own = true;
    const d = m.windowDraft(api, { ...place, own: () => own });
    const line = () =>
      renderToStaticMarkup(
        createElement(DraftSaveLine, {
          sync: d.get().sync,
          retry: d.retry,
          choose: d.choose,
          show: d.show,
        }),
      );
    d.open();
    await soon();
    own = false;
    d.update({ regions: [region('a')] });
    await later();
    expect(line()).toContain(RS.byItself);
    await vi.advanceTimersByTimeAsync(90_000);
    expect(line()).toContain(RS.byHand.failed);
    expect(line()).toContain(RS.retry);
    expect(line()).not.toContain(RS.byItself);
    own = true;
    await vi.advanceTimersByTimeAsync(90_000);
    expect(world.puts).toBe(0);
    d.retry();
    await soon();
    expect([server(), d.get().sync.state]).toEqual(['a', 'saved']);
  });

  it('로그아웃을 누른 때부터 편집기를 잠그고, 거절되면 다시 연다', async () => {
    const m = await load(new Map());
    const d = m.windowDraft(api, place);
    d.open();
    await soon();
    m.lockForSignOut(true);
    expect([m.isLocked(d.get().sync), m.settledContent(d.get().sync)]).toEqual([true, true]);
    m.lockForSignOut(false);
    expect(m.isLocked(d.get().sync)).toBe(false);
    m.lockForSignOut(true);
    m.releaseAfterSignOut();
    expect(m.asks()).toBe(false);
  });

  describe('찾은 것', () => {
    /** 창 하나가 그리고 저장하지 못했다. 그때의 sessionStorage를 다른 문서가 찾는다 */
    async function maker() {
      const session = new Map<string, string>();
      const m = await load(session);
      const d = m.windowDraft(api, place);
      d.open();
      await soon();
      world.down = true;
      d.update({ regions: [region('a')] });
      await later();
      return { m, d, session };
    }

    describe.each(['다시 불러온 창', '남긴 창이 열린 채 복제한 창', '떠난 뒤에 복제한 창'])(
      '%s',
      (how) => {
        it.each(['mine', 'server'] as const)(
          '편집기에서 묻고, 고른 뒤에만 보낸다: %s',
          async (side) => {
            const { m, d, session } = await maker();
            if (how !== '남긴 창이 열린 채 복제한 창')
              m.target.dispatchEvent(new Event('pagehide'));
            await soon();
            const found = how === '다시 불러온 창' ? session : new Map(session);
            d.signedOut();
            world.down = false;
            const puts = world.puts;
            const again = await load(found);
            again.wakeDrafts(api, { own: () => true });
            await retried();
            const c = again.windowDraft(api, place);
            expect([world.puts - puts, server(), again.asks()]).toEqual([0, 'first', true]);
            c.open();
            await retried();
            expect(c.get().sync).toMatchObject({ state: 'question', question: { from: 'copy' } });
            expect([ids(c.get().draft), world.puts - puts]).toEqual(['a', 0]);
            c.choose(side);
            await soon();
            expect(server()).toBe(side === 'mine' ? 'a' : 'first');
            expect([c.get().sync.state, found.has(unsentKey), again.asks()]).toEqual([
              'saved',
              false,
              false,
            ]);
          },
        );
      },
    );

    /** 브라우저가 문서를 넣어 두거나(pagehide) 되살린다(pageshow) */
    const stored = (m: { target: EventTarget }, name: 'pagehide' | 'pageshow') =>
      m.target.dispatchEvent(Object.assign(new Event(name), { persisted: true }));

    it('브라우저가 넣어 둔 문서는 아무것도 보내지 않고, 돌아오면 다시 불러와 묻는다', async () => {
      const { m, d, session } = await maker();
      const reload = vi.fn();
      Object.assign(m.target, { location: { reload } });
      const puts = world.puts;
      stored(m, 'pagehide');
      world.down = false;
      await retried();
      m.target.dispatchEvent(new Event('online'));
      d.retry();
      await retried();
      expect([world.puts - puts, reload.mock.calls.length]).toEqual([0, 0]);
      stored(m, 'pageshow');
      // 다시 불러오는 동안 브라우저가 묻지 않고, 그 사이에 그린 것도 받지 않는다
      d.update({ regions: [region('late')] });
      d.choose('mine');
      await retried();
      expect([reload.mock.calls.length, m.asks(), ids(d.get().draft)]).toEqual([1, false, 'a']);
      const again = await load(session);
      const c = again.windowDraft(api, place);
      c.open();
      await retried();
      expect([world.puts - puts, server(), c.get().sync.state]).toEqual([0, 'first', 'question']);
      c.choose('mine');
      await soon();
      expect([server(), c.get().sync.state]).toEqual(['a', 'saved']);
    });

    it('보내지 않은 것이 없는 문서도 돌아오면 다시 불러온다', async () => {
      const m = await load(new Map());
      const reload = vi.fn();
      Object.assign(m.target, { location: { reload } });
      m.windowDraft(api, place).open();
      await soon();
      stored(m, 'pagehide');
      stored(m, 'pageshow');
      expect(reload).toHaveBeenCalledTimes(1);
    });

    it('넣어 둔 뒤에 온 저장의 답은 다음 문서가 창의 저장소에 남긴 것을 지우지 않는다', async () => {
      const session = new Map<string, string>();
      const m = await load(session);
      let answer!: () => void;
      const held = new Promise<void>((done) => {
        answer = done;
      });
      const slow: typeof api = {
        ...api,
        putRegionDraft: async (...args) => {
          const saved = await api.putRegionDraft(...args);
          await held;
          return saved;
        },
      };
      const d = m.windowDraft(slow, place);
      d.open();
      await soon();
      d.update({ regions: [region('a')] });
      d.flush();
      await soon();
      expect(server()).toBe('a');
      stored(m, 'pagehide');
      const next = session.get(unsentKey)!.replaceAll('"a"', '"b"');
      session.set(unsentKey, next);
      answer();
      await retried();
      expect(session.get(unsentKey)).toBe(next);
    });

    it('초안을 받지 않는 로그인에서 이어서 고쳤어도 다시 받게 되면 묻는다', async () => {
      const w = await offline('a');
      const again = await w.reload();
      world.refuse = new ApiError('forbidden', '거절');
      world.down = false;
      await retried();
      expect(again.sync().state).toBe('refused');
      again.draw('b');
      world.refuse = null;
      again.page.close();
      again.page.open();
      await later();
      expect([again.sync().state, again.ids(), server()]).toEqual([
        'question',
        'first a b',
        'first',
      ]);
    });
  });
});
