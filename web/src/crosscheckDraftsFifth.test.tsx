import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { readUnsent, writeUnsent } from './domain/reading';
import { draftWorld, ids, OLD_KEY, withRegions } from './screens/reading/draftWorld';

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function storage() {
  const data = new Map<string, string>();
  return {
    get length() {
      return data.size;
    },
    key: (i: number) => [...data.keys()][i] ?? null,
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
    removeItem: (k: string) => void data.delete(k),
  };
}

const place = { projectId: 'p', own: () => true };

async function documentFor(session: ReturnType<typeof storage>) {
  vi.resetModules();
  const target = new EventTarget();
  vi.stubGlobal('window', target);
  vi.stubGlobal('sessionStorage', session);
  const mod = await import('./screens/reading/windowDraft');
  return {
    ...mod,
    hide: () => target.dispatchEvent(Object.assign(new Event('pagehide'), { persisted: true })),
    back: () => target.dispatchEvent(Object.assign(new Event('pageshow'), { persisted: true })),
    online: () => target.dispatchEvent(new Event('online')),
  };
}

it.fails('Q48 떠날 때 시작한 본인 확인이 뒤로 가기 뒤에 끝나면 보내기 전에 묻는다', async () => {
  const { open, write, server, world } = draftWorld();
  write(withRegions('start'));
  const m = await documentFor(storage());
  let resolve!: (ok: boolean) => void;
  const waiting = new Promise<boolean>((done) => {
    resolve = done;
  });
  let delayed = false;
  const d = m.windowDraft(open().page.api, { ...place, own: () => (delayed ? waiting : true) });
  d.open();
  await d.settled();
  d.update(withRegions('mine'));
  delayed = true;
  m.hide();
  await vi.advanceTimersByTimeAsync(0);
  const before = world.puts;
  m.back();
  delayed = false;
  resolve(true);
  await d.settled();
  console.info('Q48', before, world.puts, server(), d.get().sync.state);
  expect([world.puts, server()]).toEqual([0, 'start']);
});

it.fails('Q49 되살린 문서가 같은 창의 다음 문서에 남긴 영역을 확인 없이 덮지 않는다', async () => {
  const { open, write, world, server } = draftWorld();
  write(withRegions('start'));
  const session = storage();
  const api = open().page.api;
  const a = await documentFor(session);
  const first = a.windowDraft(api, place);
  first.open();
  await first.settled();
  a.hide();
  const b = await documentFor(session);
  const second = b.windowDraft(api, place);
  second.open();
  await second.settled();
  world.down = true;
  second.update(withRegions('later'));
  b.hide();
  await second.settled();
  const stored = () => ids(readUnsent('p', session)?.draft);
  const before = stored();
  world.down = false;
  a.back();
  await first.settled();
  const seen = first.get().sync.state;
  if (!a.isLocked(first.get().sync)) first.update(withRegions('earlier'));
  first.flush();
  await first.settled();
  console.info('Q49', before, seen, stored(), server());
  expect([stored(), server()]).toEqual(['later', 'start']);
});

it('복원한 창이 오프라인에서 깨어나도 저장된 사본은 본인에게만 먼저 묻는다', async () => {
  const { open, write, world, server } = draftWorld();
  write(withRegions('server'));
  const session = storage();
  writeUnsent('p', { draft: withRegions('survivor') }, session, 'one');
  const m = await documentFor(session);
  const api = open().page.api;
  m.wakeDrafts(api, { ...place, owner: 'other' });
  expect(m.windowDraft(api, { ...place, owner: 'other' }).get().sync.unsent).toBe(false);
  world.down = true;
  const owner = { ...place, owner: 'one' };
  m.wakeDrafts(api, owner);
  const d = m.windowDraft(api, owner);
  await d.settled();
  expect(ids(d.get().draft)).toBe('survivor');
  expect(m.isLocked(d.get().sync)).toBe(true);
  world.down = false;
  m.online();
  await d.settled();
  d.open();
  await d.settled();
  expect([d.get().sync.state, world.puts, server()]).toEqual(['question', 0, 'server']);
  d.choose('mine');
  await d.settled();
  expect([world.puts, server()]).toEqual([1, 'survivor']);
});

it('다른 창에서 옛 자리에 쓴 새 영역을 앞 질문의 답으로 보내지 않는다', async () => {
  const { open, write, world, server } = draftWorld();
  write(withRegions('server'));
  const old = (s: string) => JSON.stringify({ ...withRegions(s), unsent: {} });
  world.local.set(OLD_KEY, old('old'));
  const w = open();
  await w.page.settled();
  expect(w.ids()).toBe('old');
  world.local.set(OLD_KEY, old('new'));
  w.page.choose('mine');
  await w.page.settled();
  expect([world.puts, server(), world.local.get(OLD_KEY)]).toEqual([0, 'server', old('new')]);
});
