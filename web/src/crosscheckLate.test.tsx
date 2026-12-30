import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type * as Api from './api';
import { ApiError } from './api';
import { readingDraftSync as RS } from './messages.editorFrame';
import { DraftSaveLine } from './screens/reading/DraftSaveLine';
import {
  draftWorld,
  ids,
  OLD_KEY,
  region,
  RETRIED_MS,
  SAVED_MS,
  withRegions,
  type DraftWindow,
} from './screens/reading/draftWorld';
import { sendBeforeSignOut, windowDraft, type DraftSync } from './screens/reading/windowDraft';

// Q13-Q27 were found in a slot of localStorage that every window wrote. The rule now: the server's draft is the
// only copy more than one window reads, and a window keeps what it has not sent for itself alone. Each case below
// repeats the finding's events and shows what the rule makes of them.
let { world, write, open, server } = draftWorld();
beforeEach(() => {
  vi.useFakeTimers();
  ({ world, write, open, server } = draftWorld());
  write(withRegions('first'));
});
afterEach(() => vi.useRealTimers());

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
async function windows(n: number) {
  const all = Array.from({ length: n }, () => open());
  await soon();
  return all as [DraftWindow, DraftWindow, DraftWindow];
}

it('Q13 연결이 끊긴 두 창은 저마다 그린 것을 가지고, 다시 연결되면 늦은 창이 묻는다', async () => {
  const [a, b] = await windows(2);
  world.down = true;
  a.draw('left');
  await later();
  b.draw('right');
  await later();
  for (const w of [a, b]) expect(words(w)).toContain(RS.failed);
  expect(world.local.size).toBe(0);
  world.down = false;
  a.page.retry();
  await soon();
  b.page.retry();
  await soon();
  expect([a.sync().state, server()]).toEqual(['saved', 'first left']);
  expect([b.sync().state, b.ids()]).toEqual(['question', 'first right']);
});

it('Q13 닫은 창의 늦은 답은 다른 창의 보내지 않은 내용에 닿지 않는다', async () => {
  const [a, b] = await windows(2);
  world.silent = true;
  a.draw('first-save');
  await later();
  await a.close();
  Object.assign(world, { silent: false, down: true });
  b.draw('later');
  await later();
  expect([b.sync().state, b.ids()]).toEqual(['failed', 'first later']);
  world.down = false;
  await retried();
  expect([b.sync().state, b.ids(), server()]).toEqual([
    'question',
    'first later',
    'first first-save',
  ]);
});

it('Q14 창의 저장소까지 가득 차면 다시 불러와도 사라진다고 미리 알린다', async () => {
  const [w] = await windows(1);
  world.full = world.down = true;
  w.draw('lost');
  expect(words(w)).toContain(RS.notHeld);
  await later();
  expect(words(w)).toContain(RS.failed);
  expect(words(w)).toContain(RS.notHeld);
});

it('Q15 보내지 못한 내용과 같은 새 서버 판이 있어도 그 위에 이어서 저장하지 않고 묻는다', async () => {
  const [w] = await windows(1);
  world.down = true;
  w.clear();
  await later();
  w.draw('mine');
  await later();
  write(withRegions());
  world.down = false;
  const again = await w.reload();
  await later();
  expect([again.sync().state, again.ids(), server()]).toEqual(['question', 'mine', '']);
});

it('Q18 고르는 동안에는 고칠 수 없고, 저장소가 가득 찼다가 돌아와도 떠나기 전에 묻는다', async () => {
  const [w] = await windows(1);
  write(withRegions('other'));
  w.draw('mine');
  await later();
  world.full = true;
  w.draw('quota-edit');
  w.page.show('server');
  await soon();
  world.full = false;
  w.draw('other-edit');
  w.page.show('mine');
  expect(w.ids()).toBe('first mine');
  // 떠나기 전에 묻는 조건은 unsent 하나다. 고를 때까지 풀리지 않는다
  expect(w.sync()).toMatchObject({ state: 'question', unsent: true });
  const again = await w.reload();
  await soon();
  expect([again.sync().state, again.ids(), server()]).toEqual(['question', 'first mine', 'other']);
});

it('Q19 다른 창이 같은 내용을 저장해도 실패한 창의 시작 판은 바뀌지 않는다', async () => {
  const [a, b] = await windows(2);
  world.down = true;
  a.clear();
  await later();
  a.draw('older');
  await later();
  world.down = false;
  b.clear();
  await soon();
  await vi.advanceTimersByTimeAsync(700);
  expect([b.sync().state, server()]).toEqual(['saved', '']);
  const again = await a.reload();
  await later();
  expect([again.sync().state, again.ids(), server()]).toEqual(['question', 'older', '']);
});

it('Q20 서버의 초안을 고른 뒤에 다른 창의 지우기가 묻지 않고 되살아나지 않는다', async () => {
  const [a, b] = await windows(2);
  world.down = true;
  a.draw('extra');
  b.clear();
  await later();
  world.down = false;
  write(withRegions('first', 'server'));
  a.page.retry();
  await soon();
  a.page.choose('server');
  await soon();
  expect([a.sync().state, a.ids()]).toEqual(['saved', 'first server']);
  // 고른 창은 다른 창에 아무것도 알리지 않는다. 다른 창은 서버에 보낼 때 묻는다
  await retried();
  expect([b.sync().state, server()]).toEqual(['question', 'first server']);
  await b.close();
  const [again] = await windows(1);
  expect([again.sync().state, again.ids(), server()]).toEqual([
    'saved',
    'first server',
    'first server',
  ]);
});

it('Q21 서버의 초안은 고를 때 새로 읽고, 그 사이 바뀌었으면 바뀐 것을 보이고 다시 묻는다', async () => {
  const [w] = await windows(1);
  write(withRegions('other'));
  w.draw('mine');
  await later();
  write(withRegions('latest'));
  w.page.choose('server');
  await soon();
  expect(w.sync()).toMatchObject({
    state: 'question',
    question: { side: 'server', changed: true },
  });
  expect(words(w)).toContain(RS.changed);
  expect(w.ids()).toBe('latest');
  w.page.choose('server');
  await soon();
  expect([w.sync().state, w.ids(), server()]).toEqual(['saved', 'latest', 'latest']);
});

it('Q22 이전 버전의 창이 옛 자리에 계속 써도 새 창에 보이는 것은 바뀌지 않는다', async () => {
  const [w] = await windows(1);
  const old = JSON.stringify({ ...withRegions('old'), base: null });
  world.down = true;
  w.draw('mine');
  await later();
  const seen = w.page.get();
  world.local.set(OLD_KEY, old);
  await soon();
  expect(w.page.get()).toBe(seen);
  world.down = false;
  await retried();
  // 화면을 닫았다가 같은 창에서 다시 열어도 옛 자리는 다시 읽지 않는다
  w.page.close();
  w.page.open();
  await soon();
  expect([w.sync().state, w.ids(), server()]).toEqual(['saved', 'first mine', 'first mine']);
  expect(world.local.get(OLD_KEY)).toBe(old);
});

it('Q23 보기만 해서는 사라진다는 말이 새로 생기지 않는다', async () => {
  const [w] = await windows(1);
  write(withRegions('other'));
  w.draw('mine');
  await later();
  const before = words(w);
  world.full = true;
  w.page.show('server');
  await soon();
  w.page.show('mine');
  expect(words(w)).toBe(before);
  expect(before).not.toContain('사라집니다');
});

let shown: DraftSync;
async function renderTrain(sync: DraftSync) {
  shown = sync;
  const api = await import('./api');
  const router = await import('react-router-dom');
  const idle = () => ({});
  vi.doMock('./api', () => ({
    ...api,
    useReadingPhotos: () => ({ data: [{ id: 'p', name: '사진', width: 100, height: 100 }] }),
    useReaders: idle,
    useReaderCatalogue: idle,
    useCreateReader: idle,
    useMarkStep: idle,
    useReader: idle,
    useTranscript: idle,
  }));
  vi.doMock('react-router-dom', () => ({ ...router, useNavigate: () => vi.fn() }));
  vi.doMock('./screens/reading/ReaderTools', () => ({ ReaderTools: () => null }));
  vi.doMock('./screens/reading/useDraft', () => ({
    useDraft: () => [
      withRegions('first'),
      vi.fn(),
      { sync: shown, retry: vi.fn(), choose: vi.fn(), show: vi.fn() },
    ],
  }));
  try {
    const { ReadingTrain } = await import('./screens/reading/ReadingTrain');
    const project = { id: 'p', name: '예시', reached: ['train'] } as Api.Project;
    return renderToStaticMarkup(createElement(ReadingTrain, { project }));
  } finally {
    vi.doUnmock('./api');
    vi.doUnmock('react-router-dom');
    vi.doUnmock('./screens/reading/ReaderTools');
    vi.doUnmock('./screens/reading/useDraft');
  }
}

it('Q24 학습에서도 사진과 이름표와 같은 저장 상태와 단추를 보인다', async () => {
  const [w] = await windows(1);
  expect(await renderTrain(w.sync())).toContain(words(w));
  world.down = true;
  w.draw('offline');
  expect(await renderTrain(w.sync())).toContain(RS.saving);
  await later();
  const failed = await renderTrain(w.sync());
  expect(failed).toContain(words(w));
  expect(failed).toContain(RS.retry);
  world.down = false;
  write(withRegions('other'));
  await retried();
  const asked = await renderTrain(w.sync());
  expect(asked).toContain(RS.question);
  expect(asked).toContain('inert');
  expect(asked).toContain(RS.chooseFirst);
});

it('Q25 로그인이 끝나 화면이 닫혀도 같은 사람이 돌아오면 저장소가 가득 찼어도 이어서 쓴다', async () => {
  let server = { revision: 'r1', draft: withRegions('first'), expiresAt: null };
  let expired = false;
  const site = {
    getRegionDraft: async () => server,
    putRegionDraft: async (_: string, _revision: string | null, draft: object) => {
      if (expired) throw new ApiError('session_expired', '로그인이 필요합니다.');
      return (server = { ...server, revision: 'r2', draft: draft as typeof server.draft });
    },
  };
  const visit = (owner: string) => {
    const d = windowDraft(site, { projectId: 'q25', owner, own: () => true });
    d.open();
    return d;
  };
  const mine = visit('one');
  await soon();
  mine.update((d) => ({ ...d, regions: [...d.regions, region('interrupted')] }));
  expired = true;
  mine.signedOut();
  mine.close();
  await retried();
  expect(await sendBeforeSignOut()).not.toBeNull();
  // 다른 계정에는 보이지 않는다
  const other = visit('two');
  await soon();
  expect(ids(other.get().draft)).toBe('first');
  other.close();
  expired = false;
  const again = visit('one');
  expect(ids(again.get().draft)).toBe('first interrupted');
  await soon();
  expect([again.get().sync.state, ids(server.draft)]).toEqual(['saved', 'first interrupted']);
});

it('Q26 읽는 사이 다른 창이 그린 것은 보지 못한 화면이 올리지도 덮지도 않는다', async () => {
  world.server = null;
  let finish!: () => void;
  world.readDelay = new Promise((resolve) => (finish = resolve));
  const a = open();
  await soon();
  world.readDelay = null;
  const b = open();
  await soon();
  world.down = true;
  b.draw('unseen');
  await later();
  finish();
  await soon();
  expect([a.sync().state, a.ids(), server()]).toEqual(['saved', '', '']);
  world.down = false;
  a.draw('later');
  await vi.advanceTimersByTimeAsync(700);
  expect(server()).toBe('later');
  await retried();
  expect([b.sync().state, b.ids(), server()]).toEqual(['question', 'unseen', 'later']);
});

it('Q27 고르는 동안 두 초안이 같아지면 더 묻지 않는다', async () => {
  const [w] = await windows(1);
  write(withRegions('other'));
  w.draw('mine');
  await later();
  // 고르는 동안 이쪽은 고칠 수 없다. 서버의 초안이 이쪽과 같아졌다
  w.clear();
  expect(w.ids()).toBe('first mine');
  write(withRegions('first', 'mine'));
  w.page.show('server');
  await soon();
  expect([w.sync().state, w.ids()]).toEqual(['saved', 'first mine']);
});

it('계정과 프로젝트를 바꾸어도 보내지 않은 내용이 섞이지 않는다', async () => {
  const { readUnsent, writeUnsent } = await import('./domain/reading');
  const data = new Map<string, string>();
  const storage = {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
  const mine = { draft: withRegions('first'), base: 'r1' };
  expect(writeUnsent('p', mine, storage, 'one')).toBe(true);
  expect(readUnsent('q', storage, 'one')).toBeNull();
  expect(readUnsent('p', storage, 'two')).toBeNull();
  expect(readUnsent('p', storage, 'one')).toEqual(mine);
});

it('사진과 만들기 모두 다음 프로젝트에서는 새 화면을 연다', async () => {
  let projectId = 'p';
  const api = await import('./api');
  const router = await import('react-router-dom');
  vi.doMock('./api', () => ({
    ...api,
    useProject: (id: string) => ({ data: { id, task: 'reading' } }),
  }));
  vi.doMock('react-router-dom', () => ({ ...router, useParams: () => ({ projectId }) }));
  try {
    const { DataScreen } = await import('./screens/data/DataScreen');
    const { TrainScreen } = await import('./screens/TrainScreen');
    const keys = () => [DataScreen().key, TrainScreen({ onDataReady: vi.fn() }).key];
    expect(keys()).toEqual(['p', 'p']);
    projectId = 'q';
    expect(keys()).toEqual(['q', 'q']);
  } finally {
    vi.doUnmock('./api');
    vi.doUnmock('react-router-dom');
  }
});

it('같은 사진에서 정답을 고른 창이 저장해도 다른 창이 그린 영역은 남고 묻는다', async () => {
  const [data, train] = await windows(2);
  data.draw('visible');
  train.page.update({ answerRegionIds: ['first'], calibration: [{ photoId: 'p', texts: ['A'] }] });
  train.page.flush();
  await soon();
  await later();
  expect(world.server?.draft.calibration?.[0]?.texts).toEqual(['A']);
  expect(data.sync()).toMatchObject({
    state: 'question',
    question: { differs: ['regions', 'answers'] },
  });
  expect(data.ids()).toBe('first visible');
});
