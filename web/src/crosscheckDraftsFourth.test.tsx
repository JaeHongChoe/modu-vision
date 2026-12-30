import { createElement, type ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ApiError } from './api/types';
import { writeUnsent } from './domain/reading';
import { readingDraftSync as RS } from './messages.editorFrame';
import { DraftSaveLine } from './screens/reading/DraftSaveLine';
import { draftWorld, OLD_KEY, withRegions, type DraftWindow } from './screens/reading/draftWorld';

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const line = (w: DraftWindow) =>
  renderToStaticMarkup(
    createElement(DraftSaveLine, {
      sync: w.sync(),
      show: w.page.show,
      retry: w.page.retry,
      choose: w.page.choose,
    }),
  );

async function conflict() {
  const setup = draftWorld();
  setup.write(withRegions('start'));
  const w = setup.open();
  await w.page.settled();
  setup.write(withRegions('other'));
  w.draw('local');
  w.page.flush();
  await w.page.settled();
  return { ...setup, w };
}

it('Q23 보기 전후 닫기 경고만 있고 다시 불러오기 경고는 없다', async () => {
  const { w, world } = await conflict();
  const before = line(w);
  expect(before).toContain(RS.origin.mine.differs);
  expect(before).toContain(RS.closeUnanswered);
  expect(before).not.toContain(RS.notHeld);
  world.full = true;
  w.page.show('server');
  await w.page.settled();
  w.page.show('mine');
  expect(w.sync().held).toBe(true);
  expect(line(w)).toBe(before);
});

it('Q30 새 내용이 들어가지 않으면 앞서 남긴 지우기도 그 자리에서 없어진다', async () => {
  const { world, open, write } = draftWorld();
  write(withRegions('start'));
  const w = open();
  await w.page.settled();
  w.clear();
  expect(w.session.size).toBe(1);
  world.full = true;
  w.draw('start');
  expect(w.sync().held).toBe(false);
  expect(w.session.size).toBe(0);
});

it('Q38 누른 자리에서 포인터를 놓으면 변경을 보내지 않는다', async () => {
  const origin = [10, 10, 25, 25] as [number, number, number, number];
  const drag = { kind: 'move', id: 'a', origin, start: [14, 15], current: [14, 15] };
  vi.doMock('react', () => ({
    useState: () => [drag, vi.fn()],
    useRef: () => ({ current: null }),
  }));
  try {
    const { RegionCanvas } = await import('./screens/reading/RegionCanvas');
    const onChange = vi.fn();
    const render = () =>
      RegionCanvas({
        src: '',
        width: 100,
        height: 100,
        regions: [{ id: 'a', box: origin, rule: {} }],
        selected: 'a',
        onSelect: vi.fn(),
        onChange,
      }) as ReactElement<{ onPointerUp: () => void }>;
    render().props.onPointerUp();
    expect(onChange).not.toHaveBeenCalled();
    drag.current = [15, 15];
    render().props.onPointerUp();
    expect(onChange).toHaveBeenCalledOnce();
  } finally {
    vi.doUnmock('react');
  }
});

it.fails('Q40 다음 옛 초안을 고르던 중 다시 불러와도 버린 것을 또 묻지 않는다', async () => {
  const { world, open, write } = draftWorld();
  write(withRegions('server'));
  world.local.set(
    OLD_KEY,
    JSON.stringify({ ...withRegions('a'), unsent: {}, others: [{ draft: withRegions('b') }] }),
  );
  const w = open();
  await w.page.settled();
  w.page.choose('server');
  await w.page.settled();
  const next = w.ids();
  const again = await w.reload();
  await again.page.settled();
  console.info('Q40', next, again.ids());
  expect(again.ids()).toBe('b');
});

it.fails('Q44 서버 초안이 만료되어 다시 물은 뒤 다시 불러와도 답을 기다린다', async () => {
  const { w, world, server } = await conflict();
  world.server = null;
  w.page.choose('server');
  await w.page.settled();
  const expired = w.sync().question?.expired;
  const again = await w.reload();
  await again.page.settled();
  console.info('Q44', expired, again.sync().state, server());
  expect(server()).toBe('');
});

function session() {
  const data = new Map<string, string>();
  return {
    data,
    get length() {
      return data.size;
    },
    key: (n: number) => [...data.keys()][n] ?? null,
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
    removeItem: (k: string) => void data.delete(k),
  };
}

async function documentWith(storage: ReturnType<typeof session>) {
  vi.resetModules();
  const target = new EventTarget();
  vi.stubGlobal('window', target);
  vi.stubGlobal('sessionStorage', storage);
  vi.stubGlobal(
    'BroadcastChannel',
    class extends EventTarget {
      postMessage() {}
    },
  );
  const mod = await import('./screens/reading/windowDraft');
  return { ...mod, target };
}

const place = { projectId: 'p', own: () => true };

it.fails('Q39 답이 늦은 다른 창을 이미 닫혔다고 단정하지 않는다', async () => {
  const storage = session();
  writeUnsent('p', { base: null, by: 'sleeping', draft: withRegions('a') }, storage);
  const doc = await documentWith(storage);
  const { open, write, world } = draftWorld();
  write(withRegions('server'));
  const d = doc.windowDraft(open().page.api, place);
  d.open();
  await vi.advanceTimersByTimeAsync(1100);
  const q = d.get().sync.question;
  console.info('Q39', q?.from, world.puts, RS.origin.copy.differs);
  expect(q && RS.origin[q.from].differs).not.toContain('닫힌');
});

it.fails('Q45 다른 문서로 떠난 뒤 복제한 창도 따라온 내용을 몰래 보내지 않는다', async () => {
  const storage = session();
  const first = await documentWith(storage);
  const { open, write, world, server } = draftWorld();
  write(withRegions('start'));
  const api = open().page.api;
  const d = first.windowDraft(api, place);
  d.open();
  await d.settled();
  world.down = true;
  d.update(withRegions());
  first.target.dispatchEvent(new Event('pagehide'));
  await d.settled();
  const copy = session();
  storage.data.forEach((v, k) => copy.setItem(k, v));
  const left = copy.getItem('mv-reading-window')?.startsWith('left:');
  const child = await documentWith(copy);
  world.down = false;
  child.wakeDrafts(api, place);
  await child.windowDraft(api, place).settled();
  console.info('Q45', left, world.puts, server());
  expect(server()).toBe('start');
});

it.fails('Q46 앞서 보낸 내용의 거절을 그 뒤 고친 초안에 붙이지 않는다', async () => {
  const { open, write, server } = draftWorld();
  write(withRegions('start'));
  const w = open();
  await w.page.settled();
  let refuse!: () => void;
  vi.spyOn(w.page.api!, 'putRegionDraft').mockImplementationOnce(
    () =>
      new Promise((_, reject) => {
        refuse = () => reject(new ApiError('draft_too_large', '큼'));
      }),
  );
  w.page.update(withRegions('oversize'));
  w.page.flush();
  await vi.advanceTimersByTimeAsync(0);
  w.page.update(withRegions('smaller'));
  refuse();
  await vi.advanceTimersByTimeAsync(31000);
  console.info('Q46', w.ids(), w.sync().state, server());
  expect(server()).toBe('smaller');
});
