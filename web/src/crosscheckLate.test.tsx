import { beforeEach, afterEach, expect, it, vi } from 'vitest';
import type * as React from 'react';
import type * as Api from './api';
import { ApiError } from './api';
import { emptyDraft, loadDraft, type ReadingDraft } from './domain/reading';
import { DraftSaveLine } from './screens/reading/DraftSaveLine';
import {
  SAVE_DELAY_MS,
  toServer,
  useDraft as openDraft,
  type DraftSync,
} from './screens/reading/useDraft';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

// 훅의 첫 효과를 바로 실행하고 상태를 칸에 둔다. 저장 형식, 저장소 키, 상태 전이는 제품 코드를 쓴다.
const { slots, site } = vi.hoisted(() => ({
  slots: { on: false, at: 0, cells: [] as { current: unknown }[], close: [] as unknown[] },
  site: { getRegionDraft: vi.fn(), putRegionDraft: vi.fn() },
}));
vi.mock('./api', async (load) => ({
  ...(await load<typeof Api>()),
  useApi: () => ({ site }),
}));
vi.mock('./screens/TeamSession', () => ({ useAccount: () => undefined }));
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

beforeEach(async () => {
  vi.useFakeTimers();
  vi.stubGlobal('localStorage', storage);
  Object.assign(world, { data: new Map(), full: false, down: false, server: null });
  site.getRegionDraft.mockReset().mockImplementation(async () => {
    if (world.down) throw new ApiError('http-503', '연결 안 됨');
    return { revision: null, draft: null, ...world.server };
  });
  site.putRegionDraft.mockReset().mockImplementation(async (_, revision, draft) => {
    if (world.down) throw new ApiError('unreachable', '연결 안 됨');
    if (revision !== (world.server?.revision ?? null))
      throw new ApiError('revision_conflict', '초안이 바뀌었습니다.');
    return write(draft);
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

// The hook harness follows useDraft.cases.test.ts. Each open owns its own hooks and window.
it('Q13 두 탭이 오프라인에서 함께 그린 영역은 둘 다 남아야 한다', async () => {
  world.down = true;
  const a = open();
  const b = open();
  await soon();
  a.draw('left');
  b.draw('right');
  const shown = [words(a), words(b)];
  a.close();
  b.close();
  world.down = false;
  const again = open();
  await later();
  const both = [ids(again.draft()), ids(world.server?.draft), ...world.data.values()].join(' ');
  console.info(
    'Q13 tabs',
    shown.map((line) => line.includes('저장됨')),
    ids(again.draft()),
  );
  expect({ left: both.includes('left'), right: both.includes('right'), shown }).toMatchObject({
    left: true,
    right: true,
  });
});

it('Q13 닫은 탭의 저장 답이 다른 탭의 보내지 않은 영역을 덮지 않는다', async () => {
  const a = open();
  const b = open();
  await soon();
  let finish!: () => void;
  site.putRegionDraft.mockImplementationOnce(async (_, _rev, draft) => {
    const saved = write(draft);
    await new Promise<void>((resolve) => {
      finish = resolve;
    });
    return saved;
  });
  a.draw('first-save');
  await later();
  a.close();
  world.down = true;
  b.draw('later');
  await later();
  b.close();
  await soon();
  finish();
  await soon();
  console.info('Q13 reply', ids(loadDraft('p', storage)));
  expect(ids(loadDraft('p', storage))).toContain('later');
});

it('Q14 브라우저가 가득 차고 저장 중 떠나면 사라질 영역은 미리 알린다', async () => {
  const page = open();
  await soon();
  world.full = world.down = true;
  page.draw('lost');
  const shown = words(page);
  page.close();
  await later();
  world.full = world.down = false;
  const again = open();
  await later();
  console.info('Q14', shown, ids(again.draft()));
  expect([shown, ids(again.draft())].join(' ')).toMatch(/사라집니다|lost/);
});

it('Q15 전송하지 못한 내용과 같은 새 서버 판도 덮기 전에 묻는다', async () => {
  const page = open();
  await soon();
  world.down = true;
  page.clear();
  const shared = toServer(page.draft());
  await later();
  page.draw('mine');
  await later();
  page.close();
  await soon();
  // No PUT reached the server. Another device saved the same first change.
  write(shared);
  world.down = false;
  const again = open();
  await later();
  console.info('Q15', again.sync().state, ids(world.server?.draft));
  expect([again.sync().state, ids(world.server?.draft)]).toEqual(['choose', '']);
});

it('서버가 다른 내용으로 바뀌면 선택을 기다린다', async () => {
  world.down = true;
  const page = open();
  await soon();
  page.draw('mine');
  page.close();
  write(toServer({ ...first, regions: [region('other')] }));
  world.down = false;
  const again = open();
  await later();
  expect([again.sync().state, ids(world.server?.draft)]).toEqual(['choose', 'other']);
  again.choose('server');
  expect(ids(again.draft())).toBe('other');
});

async function pendingTabs(...names: string[]) {
  world.down = true;
  const tabs = names.map(() => open());
  await soon();
  tabs.forEach((tab, i) => tab.draw(names[i]!));
  tabs.forEach((tab) => tab.close());
  world.down = false;
  const picker = open();
  await later();
  return picker;
}

it.fails('Q18 저장 공간이 돌아와도 선택하지 않은 초안의 수정이 남는다', async () => {
  const picker = await pendingTabs('a', 'b');
  world.full = true;
  picker.draw('quota-edit');
  picker.view(0);
  world.full = false;
  picker.draw('other-edit');
  const warned = picker.sync().kept === false;
  picker.close();
  const again = open();
  await later();
  const left = [ids(again.draft()), ids(world.server?.draft), ...world.data.values()].join(' ');
  console.info('Q18', warned, left.includes('quota-edit'), left.includes('other-edit'));
  expect(warned || left.includes('quota-edit')).toBe(true);
});

it.fails(
  'Q19 다른 창이 같은 내용을 저장한 답으로 실패한 창의 시작 판을 바꾸지 않는다',
  async () => {
    const a = open();
    const b = open();
    await soon();
    world.down = true;
    a.clear();
    await later();
    a.draw('older');
    await later();
    a.close();
    await soon();
    world.down = false;
    b.clear();
    await later();
    const confirmed = [b.sync().state, ids(world.server?.draft)];
    b.close();
    const again = open();
    await later();
    const result = [again.sync().state, ids(world.server?.draft)];
    console.info('Q19', confirmed, result);
    expect([confirmed, result]).toEqual([
      ['saved', ''],
      ['choose', ''],
    ]);
  },
);

const notifySlot = (target: Window) =>
  target.dispatchEvent(Object.assign(new Event('storage'), { key: 'mv-reading-draft:p' }));

it.fails('Q20 서버 초안을 골랐으면 다른 창에서 버린 지우기가 되살아나지 않는다', async () => {
  world.down = true;
  const a = open();
  const b = open();
  const bWindow = window;
  await soon();
  a.draw('extra');
  b.clear();
  world.down = false;
  a.retry();
  await later();
  const asked = a.sync().state;
  a.choose('server');
  const chosen = [a.sync().state, ids(a.draft())];
  notifySlot(bWindow);
  b.close();
  a.close();
  const again = open();
  await later();
  console.info('Q20', asked, chosen, again.sync().state, ids(world.server?.draft));
  expect(ids(world.server?.draft)).toBe('first');
});

it.fails(
  'Q21 서버의 초안을 고를 때 그 사이 바뀐 서버 내용을 저장됨으로 잘못 알리지 않는다',
  async () => {
    const picker = await pendingTabs('a', 'b');
    write(toServer({ ...first, regions: [region('latest')] }));
    picker.choose('server');
    await later();
    console.info('Q21', words(picker), ids(picker.draft()), ids(world.server?.draft));
    const current = ids(picker.draft()) === ids(world.server?.draft);
    expect(picker.sync().state !== 'saved' || current).toBe(true);
  },
);

it.fails('Q22 갱신 전부터 열어 둔 창이 저장해도 다른 두 초안이 남는다', async () => {
  const picker = await pendingTabs('a', 'b');
  picker.close();
  const before = world.data.get('mv-reading-draft:p');
  // b8c357bfea^ saveDraft, writing a confirmed copy from an already open old page.
  storage.setItem('mv-reading-draft:p', JSON.stringify({ ...first, base: world.server?.revision }));
  const again = open();
  await later();
  console.info('Q22', before?.includes('"others"'), again.sync().state, ids(again.draft()));
  expect(again.sync().state).toBe('choose');
});

it.fails('Q23 이미 보관된 두 초안을 보기만 하면 떠날 때 사라진다고 하지 않는다', async () => {
  const picker = await pendingTabs('a', 'b');
  world.full = true;
  picker.view(0);
  const message = words(picker);
  picker.close();
  world.full = false;
  const again = open();
  await later();
  const choices = again.sync();
  const kept = [ids(again.draft()), ...(choices.state === 'choose' ? choices.others.map(ids) : [])];
  console.info('Q23', message, kept);
  expect(message).not.toContain('사라집니다');
});

async function renderTrain(sync: DraftSync) {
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
    useDraft: () => [first, vi.fn(), { sync, retry: vi.fn(), choose: vi.fn(), view: vi.fn() }],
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

it.fails('Q24 만들기에서도 서버에 저장하지 못하면 다시 저장을 제공한다', async () => {
  const p = open();
  await soon();
  world.down = true;
  p.draw('offline');
  await later();
  const line = words(p);
  const html = await renderTrain(p.sync());
  console.info('Q24', p.sync(), line, html.includes('reading-train'), html.includes('다시 저장'));
  expect(html).toContain('다시 저장');
});

it.fails(
  'Q25 만료로 화면이 바로 닫혀도 같은 사람이 돌아왔을 때 변경을 복구할 수 있다',
  async () => {
    const p = open();
    await soon();
    world.full = true;
    p.draw('interrupted');
    // TeamSession drops children on expiry. No pagehide or router navigation.
    site.putRegionDraft.mockRejectedValue(new ApiError('session_required', '로그인이 필요합니다.'));
    slots.close.forEach((dispose) => (dispose as (() => void) | undefined)?.());
    await later();
    world.full = false;
    const again = open();
    await later();
    console.info('Q25', p.sync(), ids(again.draft()));
    expect(ids(again.draft())).toContain('interrupted');
  },
);

const serverIds = () => ids(world.server?.draft);

it.fails('Q26 읽는 사이 다른 창이 그린 것을 보지 못한 화면이 저장한 뒤 덮지 않는다', async () => {
  world.server = null;
  let finish!: () => void;
  site.getRegionDraft.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = () => resolve({ revision: null, draft: null });
      }),
  );
  const a = open();
  world.down = true;
  const b = open();
  await soon();
  b.draw('unseen');
  b.close();
  world.down = false;
  finish();
  await later();
  const initial = [a.sync().state, ids(a.draft()), serverIds()];
  a.draw('later');
  await later();
  const left = [serverIds(), ...world.data.values()].join(' ');
  console.info('Q26', initial, a.sync().state, serverIds(), left.includes('unseen'));
  expect(left).toContain('unseen');
});

it('세 창의 서로 다른 영역 수와 보기 순서가 맞고 고르기 전에 닫아도 남는다', async () => {
  world.down = true;
  const tabs = [open(), open(), open()];
  await soon();
  tabs.forEach((tab, i) => {
    for (let j = 0; j <= i; j++) tab.draw('extra-' + i + '-' + j);
    tab.close();
  });
  world.down = false;
  const picker = open();
  await later();
  expect(words(picker)).toContain('이 화면에 4개, 남아 있는 초안에 3개, 2개, 서버에 1개');
  picker.view(1);
  expect(words(picker)).toContain('이 화면에 2개, 남아 있는 초안에 3개, 4개, 서버에 1개');
  picker.close();
  const again = open();
  await later();
  expect(words(again)).toContain('이 화면에 2개, 남아 있는 초안에 4개, 3개, 서버에 1개');
});

it('계정과 프로젝트를 바꾸어도 보관한 초안과 선택 목록이 섞이지 않는다', async () => {
  const { writeSlot, readSlot } = await import('./domain/reading');
  const pending = { unsent: [{ draft: first }, { draft: emptyDraft() }] };
  expect(writeSlot('p', pending, storage, 'one')).toBe(true);
  expect(readSlot('q', storage, 'one').unsent).toEqual([]);
  expect(readSlot('p', storage, 'two').unsent).toEqual([]);
  expect(readSlot('p', storage, 'one')).toEqual(pending);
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

it.fails('Q27 고르는 동안 양쪽을 똑같이 비우면 서로 다르다고 하지 않는다', async () => {
  world.down = true;
  const p = open();
  await soon();
  p.draw('extra');
  p.close();
  world.down = false;
  write(toServer({ ...first, regions: [] }));
  const picker = open();
  await later();
  picker.clear();
  const equal = JSON.stringify(toServer(picker.draft())) === JSON.stringify(world.server?.draft);
  console.info('Q27', equal, words(picker));
  expect(words(picker)).not.toContain('서버의 초안과 다릅니다');
});

it('같은 사진에서 만들기의 정답을 고를 때 사진 화면이 더 그린 영역도 남는다', async () => {
  world.down = true;
  const data = open();
  const dataWindow = window;
  const trainWindow = Object.assign(new EventTarget(), { setTimeout, clearTimeout });
  vi.stubGlobal('window', trainWindow);
  slots.cells = [];
  slots.close = [];
  slots.at = 0;
  slots.on = true;
  const [, update, actions] = openDraft('p');
  slots.on = false;
  await soon();
  data.draw('visible');
  update({ answerRegionIds: ['first'], calibration: [{ photoId: 'p', texts: ['A'] }] });
  world.down = false;
  actions.retry();
  await later();
  expect((slots.cells[1]!.current as DraftSync).state).toBe('choose');
  data.draw('after-question');
  actions.choose('mine');
  await later();
  notifySlot(dataWindow);
  data.retry();
  await later();
  expect(world.server?.draft.calibration?.[0]?.texts).toEqual(['A']);
  expect(data.sync().state).toBe('choose');
  expect(ids(data.draft())).toBe('first visible after-question');
});
