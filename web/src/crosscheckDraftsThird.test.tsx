import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { RegionDraftState } from './api/reading';
import type * as SessionApi from './api/session';
import { ApiError } from './api/types';
import { emptyDraft, readUnsent, writeUnsent, type ReadingDraft } from './domain/reading';
import { DraftSaveLine } from './screens/reading/DraftSaveLine';
import { isLocked, toServer, WindowDraft, type DraftApi } from './screens/reading/windowDraft';

function store() {
  const data = new Map<string, string>();
  return {
    data,
    full: false,
    get length() {
      return data.size;
    },
    key: (i: number) => [...data.keys()][i] ?? null,
    getItem: (k: string) => data.get(k) ?? null,
    setItem(k: string, v: string) {
      if (this.full) throw new Error('QuotaExceededError');
      data.set(k, v);
    },
    removeItem: (k: string) => void data.delete(k),
  };
}

function gate() {
  let finish!: () => void;
  const wait = new Promise<void>((resolve) => {
    finish = resolve;
  });
  return { wait, finish };
}

const drawing = (id: string): ReadingDraft => ({
  ...emptyDraft(),
  referencePhotoId: 'photo',
  regions: [{ id, box: [2, 3, 12, 13], rule: {} }],
});
const name = (d: WindowDraft) => d.get().draft.regions[0]?.id;
const words = (d: WindowDraft) =>
  renderToStaticMarkup(
    createElement(DraftSaveLine, {
      sync: d.get().sync,
      retry: d.retry,
      choose: d.choose,
      show: d.show,
    }),
  );

function setup() {
  let n = 0;
  const state = (id: string | null): RegionDraftState => ({
    revision: id ? String(++n) : null,
    draft: id ? toServer(drawing(id)) : null,
    expiresAt: null,
  });
  const s = {
    server: state('start'),
    read: Promise.resolve(),
    put: Promise.resolve(),
    refused: false,
    down: false,
    calls: [] as string[],
    stores: { unsent: store(), old: store() },
    replace: (id: string | null) => void (s.server = state(id)),
    saved: () => s.server.draft?.regions?.[0]?.id,
  };
  const api: DraftApi = {
    async getRegionDraft() {
      const snapshot = s.server;
      await s.read;
      if (s.down) throw new ApiError('unreachable', '연결 안 됨');
      return snapshot;
    },
    async putRegionDraft(project, revision, draft) {
      s.calls.push(project + '/' + (draft.regions?.[0]?.id ?? 'clear'));
      await s.put;
      if (s.down) throw new ApiError('unreachable', '연결 안 됨');
      if (s.refused) throw new ApiError('http-403', '저장할 수 없습니다.');
      if (revision !== s.server.revision) throw new ApiError('revision_conflict', '변경됨');
      return (s.server = { draft, revision: String(++n), expiresAt: null });
    },
  };
  const open = async (owner?: string, projectId = 'p', own = () => true) => {
    const d = new WindowDraft(api, { projectId, owner, own }, s.stores);
    d.open();
    await d.settled();
    return d;
  };
  return { s, api, open };
}

async function conflict() {
  const { s, open } = setup();
  const d = await open();
  s.replace('other');
  d.update(drawing('mine'));
  d.flush();
  await d.settled();
  return { s, d };
}

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it('Q28 서버 보기의 답이 오기 전에 누른 선택으로 새 판을 확정하지 않는다', async () => {
  const { s, d } = await conflict();
  s.replace('unseen');
  const read = gate();
  s.read = read.wait;
  d.show('server');
  await vi.advanceTimersByTimeAsync(0);
  const shown = name(d);
  d.choose('server');
  read.finish();
  await d.settled();
  console.info('Q28', shown, name(d), d.get().sync.state, s.stores.unsent.length);
  expect(d.get().sync.question?.mine.regions[0]?.id).toBe('mine');
});

it('Q29 서버 쪽을 고를 때 기한이 지났으면 이 창의 초안을 보내지 않는다', async () => {
  const { s, d } = await conflict();
  s.calls.length = 0;
  s.replace(null);
  d.choose('server');
  await d.settled();
  console.info('Q29', s.calls, s.saved(), d.get().sync.state);
  expect(s.calls).toEqual([]);
});

it('판이 다르면 고치지 못하고 한 번의 선택으로 그 뒤 바뀐 판을 덮지 않는다', async () => {
  const { s, d } = await conflict();
  expect(isLocked(d.get().sync)).toBe(true);
  d.update(drawing('blocked'));
  s.replace('new');
  d.choose('server');
  await d.settled();
  expect(d.get().sync.question).toMatchObject({ changed: true, mine: drawing('mine') });
  d.choose('server');
  await d.settled();
  d.flush();
  await d.settled();
  expect([name(d), s.saved(), s.stores.unsent.length, s.calls.length]).toEqual([
    'new',
    'new',
    0,
    1,
  ]);
});

async function documentFor(session: ReturnType<typeof store>) {
  vi.resetModules();
  const target = new EventTarget();
  vi.stubGlobal('window', target);
  vi.stubGlobal('sessionStorage', session);
  vi.stubGlobal('localStorage', store());
  const mod = await import('./screens/reading/windowDraft');
  return {
    ...mod,
    target,
    warns: () => !target.dispatchEvent(new Event('beforeunload', { cancelable: true })),
  };
}

const place = { projectId: 'p', owner: 'one', own: () => true };

it('Q30 저장소가 나중에 가득 차도 취소한 지우기를 다시 불러와 보내지 않는다', async () => {
  const { s, api, open } = setup();
  const d = await open('one');
  s.down = true;
  d.update({ regions: [] });
  s.stores.unsent.full = true;
  d.update(drawing('start'));
  d.flush();
  await d.settled();
  const last = [name(d), d.get().sync.held];
  d.signedOut();
  d.close();
  const doc = await documentFor(s.stores.unsent);
  s.down = false;
  doc.wakeDrafts(api, place);
  await doc.windowDraft(api, place).settled();
  console.info('Q30', last, s.calls, s.saved());
  expect(s.saved()).toBe('start');
});

it('Q31 서버가 거절한 내용을 화면을 옮기는 것만으로 다시 보내지 않는다', async () => {
  const { api, open } = setup();
  const d = await open();
  const put = vi
    .spyOn(api, 'putRegionDraft')
    .mockRejectedValue(new ApiError('draft_too_large', '큼'));
  d.update(drawing('oversize'));
  d.flush();
  await d.settled();
  const state = d.get().sync.state;
  d.close();
  await d.settled();
  console.info('Q31', state, put.mock.calls.length);
  expect(put).toHaveBeenCalledTimes(1);
});

it('저장 중에는 고르는 질문이 없고 연속 요청과 후속 편집은 한 번씩 순서대로 쓴다', async () => {
  const { s, open } = setup();
  const d = await open();
  const put = gate();
  s.put = put.wait;
  d.update(drawing('one'));
  d.flush();
  await vi.advanceTimersByTimeAsync(0);
  expect(d.get().sync.question).toBeNull();
  d.update(drawing('two'));
  d.flush();
  d.flush();
  expect(s.calls).toEqual(['p/one']);
  put.finish();
  await d.settled();
  expect([s.calls, s.saved(), s.stores.unsent.length]).toEqual([['p/one', 'p/two'], 'two', 0]);
});

it('만료 뒤 저장 공간이 없어도 같은 문서에서 본인만 자기 프로젝트를 이어 쓴다', async () => {
  const { s, api } = setup();
  const session = store();
  session.full = true;
  const doc = await documentFor(session);
  const d = doc.windowDraft(api, place);
  d.open();
  await d.settled();
  d.update(drawing('memory'));
  doc.target.dispatchEvent(new Event('mv-expired'));
  d.close();
  doc.wakeDrafts(api, { owner: 'two', own: () => true });
  await vi.advanceTimersByTimeAsync(31000);
  expect(s.calls).toEqual([]);
  expect(name(doc.windowDraft(api, { ...place, projectId: 'q' }))).toBeUndefined();
  expect(name(doc.windowDraft(api, { ...place, owner: 'two' }))).toBeUndefined();
  expect(doc.warns()).toBe(true);
  doc.wakeDrafts(api, place);
  await d.settled();
  expect([s.calls, doc.warns()]).toEqual([['p/memory'], false]);
});

it('Q32 보내는 중과 고르는 중에도 닫으면 이 창의 변경이 사라진다고 알린다', async () => {
  const { s, open } = setup();
  const d = await open();
  s.replace('other');
  d.update(drawing('mine'));
  const saving = words(d);
  d.flush();
  await d.settled();
  const question = words(d);
  console.info('Q32', saving, question);
  expect([saving, question].every((line) => line.includes('창을 닫으면'))).toBe(true);
});

it('Q33 로그아웃 응답을 기다리며 새로 그린 영역까지 묻지 않고 버리지 않는다', async () => {
  const { api, s } = setup();
  const doc = await documentFor(s.stores.unsent);
  const d = doc.windowDraft(api, place);
  d.open();
  await d.settled();
  const answer = gate();
  const redirect = vi.fn();
  const session = vi.fn(async () => {
    await answer.wait;
    return { logged_out: true };
  });
  vi.doMock('./api/session', async () => ({
    ...(await vi.importActual<typeof SessionApi>('./api/session')),
    session,
  }));
  vi.doMock('./screens/signInKeeping', () => ({
    leave: vi.fn(),
    tellOtherTabs: vi.fn(),
    openToday: redirect,
  }));
  try {
    const { useAccountAction } = await import('./screens/AccountActions');
    let logout!: () => Promise<void>;
    function Menu() {
      const { run } = useAccountAction(vi.fn());
      logout = () => run('logout');
      return null;
    }
    renderToStaticMarkup(createElement(Menu));
    const done = logout();
    await vi.advanceTimersByTimeAsync(0);
    s.stores.unsent.full = true;
    d.update(drawing('late'));
    const before = doc.warns();
    answer.finish();
    await done;
    console.info('Q33', session.mock.calls.length, before, redirect.mock.calls.length, doc.warns());
    expect(redirect.mock.calls.length === 0 || doc.warns()).toBe(true);
  } finally {
    vi.doUnmock('./api/session');
    vi.doUnmock('./screens/signInKeeping');
  }
});

it('Q34 새 창에 복사된 옛 편집을 그 창에서 보지도 않고 전송하지 않는다', async () => {
  const { s, api, open } = setup();
  const original = await open('one');
  original.update({ regions: [] });
  // Model a new tab populated with a copy of its opener's session storage.
  const copy = store();
  s.stores.unsent.data.forEach((v, k) => copy.setItem(k, v));
  original.update(drawing('start'));
  const child = await documentFor(copy);
  child.wakeDrafts(api, place);
  await child.windowDraft(api, place).settled();
  console.info('Q34', name(original), s.saved(), s.calls);
  expect(s.saved()).toBe('start');
});

it('Q35 일시적으로 본인 확인이 안 된 뒤 연결이 돌아오면 예고한 대로 다시 보낸다', async () => {
  const { s, open } = setup();
  let ready = true;
  const d = await open('one', 'p', () => ready);
  ready = false;
  d.update(drawing('waiting'));
  d.flush();
  await d.settled();
  const message = words(d);
  ready = true;
  d.reconnected();
  await vi.advanceTimersByTimeAsync(31000);
  console.info('Q35', message, s.calls, d.get().sync.state);
  expect(s.saved()).toBe('waiting');
});

it('다른 계정은 깨우지 않고 저장이 거절되면 남겨 두되 반복하지 않는다', async () => {
  const { s, api } = setup();
  const session = store();
  writeUnsent('p', { draft: drawing('edit') }, session, 'one');
  const doc = await documentFor(session);
  const { ApiError: ResponseError } = await import('./api/types');
  const put = vi.spyOn(api, 'putRegionDraft');
  put.mockRejectedValue(new ResponseError('http-403', '저장할 수 없습니다.'));
  doc.wakeDrafts(api, { owner: 'two', own: () => true });
  await vi.advanceTimersByTimeAsync(0);
  expect(put).not.toHaveBeenCalled();
  doc.wakeDrafts(api, place);
  await vi.advanceTimersByTimeAsync(31000);
  // 2026-12-30의 결정: 찾은 초안은 본인이 고른 뒤에만 보낸다 (reading-drafts-2026-12-30.md, 규칙 1)
  expect(put).not.toHaveBeenCalled();
  doc.windowDraft(api, place).choose('mine');
  await vi.advanceTimersByTimeAsync(31000);
  expect(put).toHaveBeenCalledTimes(1);
  expect(doc.windowDraft(api, place).get().sync.state).toBe('refused');
  expect(readUnsent('p', session, 'one')?.draft.regions[0]?.id).toBe('edit');
  expect(s.saved()).toBe('start');
});

const legacy = 'mv-reading-draft:p';

it('Q36 옛 사본의 첫 초안이 서버와 같아도 함께 남은 다른 영역을 버리지 않는다', async () => {
  const { s, open } = setup();
  s.stores.old.setItem(
    legacy,
    JSON.stringify({
      ...drawing('start'),
      unsent: { revision: '1', writer: 'a' },
      others: [{ revision: '1', writer: 'b', draft: drawing('only-copy') }],
    }),
  );
  const d = await open();
  const left = [name(d), s.saved(), s.stores.old.getItem(legacy)];
  console.info('Q36', d.get().sync.state, left);
  expect(left.join(' ')).toContain('only-copy');
});

it('Q37 첫 창에서 버린 옛 사본을 둘째 창에서 다시 사용하도록 권하지 않는다', async () => {
  const { s, open, api } = setup();
  s.stores.old.setItem(legacy, JSON.stringify({ ...drawing('old'), unsent: {} }));
  const a = await open();
  const b = new WindowDraft(
    api,
    { projectId: 'p', own: () => true },
    {
      old: s.stores.old,
      unsent: store(),
    },
  );
  b.open();
  await b.settled();
  a.choose('server');
  await a.settled();
  b.close();
  b.open();
  await b.settled();
  console.info('Q37', s.stores.old.length, a.get().sync.state, b.get().sync.state, name(b));
  expect(b.get().sync.question?.old).not.toBe(true);
});

it('첫 읽기 전에는 옛 사본을 건드리지 않고 본인 사본만 보이며 나중에 쓴 것은 보존한다', async () => {
  const { s, open } = setup();
  const key = 'mv-reading-draft:team/one/p';
  s.stores.old.setItem(legacy, JSON.stringify(drawing('local')));
  s.stores.old.setItem(key, JSON.stringify(drawing('own')));
  const other = await open('two');
  expect(name(other)).toBe('start');
  s.down = true;
  const d = await open('one');
  d.update(drawing('early'));
  expect([d.get().sync.state, name(d), s.stores.old.length]).toEqual(['unread', undefined, 2]);
  s.down = false;
  d.retry();
  await d.settled();
  expect([d.get().sync.question?.old, name(d)]).toEqual([true, 'own']);
  const later = JSON.stringify(drawing('later'));
  s.stores.old.setItem(key, later);
  d.choose('server');
  await d.settled();
  expect(s.stores.old.getItem(key)).toBe(later);
  expect(s.stores.old.length).toBe(2);
});
